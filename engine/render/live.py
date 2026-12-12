"""The render process (card A8, step 4; plan 6.1 "randarea"): the automatic
road from an edit to the queue. It reads the `edits` the brain writes and
renders every edit that has no clip yet, one at a time, the "gata" ones (score
and confidence over the profile's thresholds) before the "de văzut" ones. A
clip on demand (A2) and this process share one render slot (`render_job` in
the evening's meta), so there is never more than one render.

A render that fails is tried again (RETRIES times, RETRY_S apart, real time);
after the last try the failure is in the journal and the moment becomes
`dropped` with the reason, so a moment never stays without a clip silently
(review A7, no. 4). The capture starts it (GREFIER_RENDER=0 leaves it out);
it ends after the evening when nothing is left to render.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.core import db
from engine.core.fixtures import load_profiles
from engine.queue import store
from engine.render.clip import ClipError, _Interrupted

RETRIES = 3
RETRY_S = 3.0


def failure_text(exc: BaseException) -> str:
    """A Romanian reason for the journal and the moment, whatever failed."""
    import subprocess
    if isinstance(exc, ClipError):
        return str(exc)
    if isinstance(exc, subprocess.TimeoutExpired):
        prog = Path(str(exc.cmd[0] if isinstance(exc.cmd, (list, tuple)) else exc.cmd)).name
        return f"{prog} nu a terminat în {exc.timeout:g} s".replace(".", ",")
    if isinstance(exc, subprocess.CalledProcessError):
        prog = Path(str(exc.cmd[0] if isinstance(exc.cmd, (list, tuple)) else exc.cmd)).name
        return f"{prog} a ieșit cu codul {exc.returncode}"
    if isinstance(exc, FileNotFoundError):
        return f"lipsește un fișier sau un program: {exc.filename or exc}"
    if isinstance(exc, OSError):
        return f"eroare de sistem: {exc.strerror or exc}"
    return f"eroare neașteptată ({type(exc).__name__}: {exc})"[:300]


def edits_without_clip(conn) -> list[tuple[c.Edit, dict]]:
    """Edits still to render. AW: an edit replaced by its redo (`<id>-r`) and a
    moment that already has its clip are not rendered again."""
    have = {r[0] for r in conn.execute("SELECT json_extract(data, '$.edit_id') FROM clips")}
    done = {r[0] for r in conn.execute("SELECT json_extract(data, '$.moment_id') FROM clips")}
    ids = {r[0] for r in conn.execute("SELECT id FROM edits")}
    out = []
    for r in conn.execute("SELECT e.data AS e, m.data AS m FROM edits e JOIN moments m "
                          "ON m.id = e.moment_id ORDER BY e.created_seq"):
        ed, m = c.Edit.model_validate_json(r["e"]), json.loads(r["m"])
        if (ed.id not in have and ed.moment_id not in done and ed.id + REDO_SUFFIX not in ids
                and m.get("status") == "edited"):
            out.append((ed, m))
    return out


# ---------------------------------------------------------------- the last word (AW)

REDO_SUFFIX = "-r"
VERDICTS = {"bun": "good", "de refăcut": "redo", "necontrolat": "unchecked"}
WORDS = {"good": "bun", "redo": "de refăcut", "unchecked": "necontrolat"}


class Redo(Exception):
    """The first judgement asked for a redo and a new plan exists: this render is dropped."""

    def __init__(self, edit: c.Edit, first: c.ClipJudge):
        super().__init__("de refăcut")
        self.edit, self.first = edit, first


class KeepFirst(Redo):
    """AJ, do no harm: the redone render is not better than the first; it is dropped
    and the first edit enters the queue, with the first judgement."""

    def __init__(self, edit: c.Edit, first: c.ClipJudge, status):
        super().__init__(edit, first)
        self.status = status


def first_status(v: dict, cfg: dict):
    """AJ: the first render entering after a redo goes to a person only for a hard
    defect left in it (a cut face, nobody or only clothing, a slate, broken sound)."""
    from engine.judge.judge import needs_person
    return c.ClipStatus.review if needs_person(v, cfg) else None


def judge_bounded(clip_dir: Path, edit: c.Edit, voice, cfg: dict, evening: str | None,
                  clip_ref: str) -> dict:
    """The judge on the rendered clip, never longer than its budget (+1 s for the
    thread), never an exception. It runs in a thread without the database: a judge
    still running after the budget is abandoned, and its answer is never used."""
    import threading
    from engine.judge import judge_clip
    from engine.judge.backend import shared_backend
    box: dict = {}
    budget = float(cfg["budget_s"])

    def run():
        try:
            b = shared_backend(cfg, None)
            b.ref, b.evening = clip_ref, evening
            box["v"] = judge_clip(clip_dir, edit.model_dump(mode="json"), voice=voice, cfg=cfg,
                                  backend=b)
        except BaseException as exc:  # noqa: BLE001
            box["v"] = {"verdict": "necontrolat", "reasons": [], "replace_cuts": [],
                        "reason": f"Clipul nu a fost controlat: eroare ({type(exc).__name__})."}

    t = threading.Thread(target=run, daemon=True, name="judge")
    t0 = time.monotonic()
    t.start()
    t.join(budget + 1.0)
    if t.is_alive() or "v" not in box:
        return {"verdict": "necontrolat", "reasons": [], "replace_cuts": [],
                "reason": f"Clipul nu a fost controlat: timpul de {budget:g} s s-a terminat.".replace(".", ",", 1),
                "elapsed_s": round(time.monotonic() - t0, 2)}
    return box["v"]


def safe(check):
    """No exception of the last word stops a clip (AW): anything but a redo makes
    the clip pass unchecked."""
    def run(tmp: Path):
        try:
            return check(tmp)
        except Redo:
            raise
        except Exception as exc:  # noqa: BLE001
            return (to_judge({"verdict": "necontrolat", "reason": f"Clipul nu a fost controlat: "
                              f"eroare ({type(exc).__name__})."}, 1), None, {})
    return run


def to_judge(v: dict, attempt: int, **extra) -> c.ClipJudge:
    from engine.capture.evening import now_iso
    return c.ClipJudge(verdict=VERDICTS.get(v.get("verdict"), "unchecked"),
                       reason=v.get("reason") or "", reasons=list(v.get("reasons") or []),
                       replace_cuts=list(v.get("replace_cuts") or []), attempt=attempt,
                       model=v.get("model"), elapsed_s=max(0.0, float(v.get("elapsed_s") or 0.0)),
                       cost_usd=max(0.0, float(v.get("cost_usd") or 0.0)), checked_at=now_iso(),
                       **extra)


class Renderer:
    def __init__(self, ev: Evening, judge: bool | None = None):
        self.ev = ev
        self.profiles = {p.id: p for p in load_profiles()}
        self.failures: dict[str, tuple[int, float]] = {}  # edit id -> (tries, monotonic)
        self.judging = judge_enabled() if judge is None else judge
        self.backend = None  # tests: a fake judge backend

    # -------------------------------------------------------- the last word (AW)
    def judge_cfg(self) -> dict:
        from engine.judge.config import load_config
        return load_config()

    def _voice(self, ed: c.Edit, cfg: dict):
        from engine.judge.judge import voice_for
        try:
            return voice_for(self.ev.conn, ed.model_dump(mode="json"), cfg["voice_min_singing"])
        except Exception:  # noqa: BLE001
            return None

    def _judge(self, tmp: Path, ed: c.Edit, clip_id: str) -> dict:
        cfg = self.judge_cfg()
        voice = self._voice(ed, cfg)
        evening = db.get_meta(self.ev.conn, "started_at")
        if self.backend is not None:  # tests
            from engine.judge import judge_clip
            try:
                return judge_clip(tmp, ed.model_dump(mode="json"), voice=voice, cfg=cfg,
                                  backend=self.backend)
            except Exception as exc:  # noqa: BLE001
                return {"verdict": "necontrolat", "reasons": [], "replace_cuts": [],
                        "reason": f"Clipul nu a fost controlat: {type(exc).__name__}."}
        return judge_bounded(tmp, ed, voice, cfg, evening, clip_id)

    def _event(self, ed: c.Edit, clip_id: str | None, j: c.ClipJudge) -> None:
        """`clip.judged` (contract 0.13.0): kept in the evening's meta, sent by the server."""
        conn = self.ev.conn
        with db.write(conn):
            got = db.get_meta(conn, "judgements") or []
            got.append(c.ClipJudged(moment_id=ed.moment_id, edit_id=ed.id, clip_id=clip_id,
                                    judge=j).model_dump(mode="json"))
            db.set_meta(conn, "judgements", got)

    def _say(self, text: str) -> None:
        with db.write(self.ev.conn):
            self.ev.journal(text.replace("..", "."))

    def check_first(self, ed: c.Edit, m: dict, clip_id: str):
        def check(tmp: Path):
            t0 = time.monotonic()
            v = self._judge(tmp, ed, clip_id)
            self.first_v = {**getattr(self, "first_v", {}), ed.moment_id: v}  # AJ: kept for the comparison
            j = to_judge(v, 1)
            took = round(time.monotonic() - t0, 2)
            if j.verdict != "redo":
                self._event(ed, clip_id, j)
            line = (f"Ultimul cuvânt pentru clipul fazei {ed.moment_id}: {WORDS[j.verdict]}, "
                    f"{took:g} s".replace(".", ",") + (f", {j.cost_usd:.3f} $".replace(".", ",")
                                                         if j.cost_usd else ""))
            if j.verdict == "unchecked":
                self._say(line + f" ({j.reason.removeprefix('Clipul nu a fost controlat: ').rstrip('.')}). "
                          "Clipul trece necontrolat.")
                return j, None, {"judge": took}
            if j.verdict == "good":
                self._say(line + "." + (f" {' '.join(j.reasons)}" if j.reasons else ""))
                return j, None, {"judge": took}
            # de refăcut: one new plan in which the named cuts are not used as they were
            from engine.edit.data import crop_w, unchanged
            forbidden = [(ed.cuts[i].source_id, ed.cuts[i].start_t, ed.cuts[i].end_t,
                          crop_w(ed.cuts[i]) if ed.cuts[i].widened else None)
                         for i in j.replace_cuts if 0 <= i < len(ed.cuts)]
            if not forbidden:  # only the sound: no cut to replace
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + " Nu e un cadru de înlocuit; "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e."))
                return j, status, {"judge": took}
            t1 = time.monotonic()
            try:
                new = self.replan(ed, forbidden)
            except Exception as exc:  # noqa: BLE001  no new plan: the first clip, to be looked at
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + f" Planul nou nu s-a putut face "
                          f"({type(exc).__name__}: {exc}); "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e."))
                return j, status, {"judge": took}
            if unchanged(new, forbidden):  # one edited picture, already at its widest
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + " Nimic nu poate înlocui aceste cadre "
                          "(o singură imagine acolo, deja cât se poate de largă); "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e."))
                return j, status, {"judge": took}
            from engine.edit import data as edit_data
            edit_data.save_edit(self.ev, new, reframe_s=getattr(self, "replan_s", None))
            self._say(line + ": " + " ".join(j.reasons) + f" Se cere un plan nou ({new.id}), fără "
                      f"cadrele {', '.join(str(i + 1) for i in j.replace_cuts)} așa cum erau.")
            self._event(ed, None, j)
            redo = Redo(new, j.model_copy(update={"elapsed_s": took}))
            redo.replan_s = time.monotonic() - t1
            raise redo
        return safe(check)

    def replan(self, ed: c.Edit, forbidden: list[tuple]) -> c.Edit:
        from engine.edit import data as edit_data
        t0 = time.monotonic()
        timings: dict = {}
        new = edit_data.make_edit(self.ev, ed.moment_id, timings=timings, forbidden=forbidden)
        new = new.model_copy(update={"id": ed.id + REDO_SUFFIX})
        self.replan_s = round(time.monotonic() - t0, 2)
        return new

    def check_second(self, first_ed: c.Edit, ed: c.Edit, first: c.ClipJudge, clip_id: str,
                     redo_s: float):
        def check(tmp: Path):
            t0 = time.monotonic()
            replaced = [c.ReplacedCut(index=i, source_id=first_ed.cuts[i].source_id,
                                      start_t=first_ed.cuts[i].start_t, end_t=first_ed.cuts[i].end_t,
                                      reason="; ".join(r for r in first.reasons
                                                       if r.startswith(f"Cadrul {i + 1} ")))
                        for i in first.replace_cuts if 0 <= i < len(first_ed.cuts)]
            v = self._judge(tmp, ed, clip_id)
            took = round(time.monotonic() - t0, 2)
            # AJ, do no harm: the redone render enters only if it is better than the first
            from engine.judge.compare import better
            cfg = self.judge_cfg()
            v1 = (getattr(self, "first_v", {}) or {}).get(ed.moment_id)
            ok, why = better(v1, v, cfg) if v1 else (True, "")
            if not ok:
                status = first_status(v1, cfg)
                kept = first.model_copy(update={
                    "reason": f"{first.reason} Refacerea nu a fost mai bună ({why}); "
                              "a intrat primul clip, neschimbat.",
                    "elapsed_s": round(first.elapsed_s + took, 2),
                    "cost_usd": round(first.cost_usd + float(v.get("cost_usd") or 0.0), 6)})
                self._event(first_ed, clip_id, kept)
                self._say(f"Ultimul cuvânt pentru planul nou al fazei {ed.moment_id}: "
                          f"{WORDS[VERDICTS.get(v.get('verdict'), 'unchecked')]}, {took:g} s".replace(".", ",")
                          + (": " + " ".join(v.get("reasons") or []) if v.get("reasons") else "")
                          + f" Nu e mai bun decât primul ({why}). Intră primul clip, neschimbat"
                          + (", „de văzut”." if status else "."))
                raise KeepFirst(first_ed, kept, status)
            j = to_judge(v, 2, replaced=replaced, first_verdict="redo", first_reasons=first.reasons)
            j = j.model_copy(update={"elapsed_s": round(first.elapsed_s + took, 2),
                                     "cost_usd": round(first.cost_usd + j.cost_usd, 6)})
            self._event(ed, clip_id, j)
            status = None
            line = (f"Ultimul cuvânt pentru planul nou al fazei {ed.moment_id}: {WORDS[j.verdict]}, "
                    f"{took:g} s".replace(".", ","))
            if j.verdict == "redo":
                status = c.ClipStatus.review
                self._say(line + ": " + " ".join(j.reasons) + " Clipul intră „de văzut”, cu motivele.")
            elif j.verdict == "unchecked":
                self._say(line + f" ({j.reason.removeprefix('Clipul nu a fost controlat: ').rstrip('.')}). "
                          "Clipul trece necontrolat.")
            else:
                self._say(line + ".")
            return j, status, {"judge": round(first.elapsed_s + took, 2), "redo": round(redo_s, 2)}
        return safe(check)

    def keep_first(self, ed: c.Edit, kept: tuple):
        """AJ: the check of the first edit rendered again after a redo that was not
        better: no new judgement; the first verdict is written next to the clip."""
        v1 = (getattr(self, "first_v", {}) or {}).get(ed.moment_id)

        def check(tmp: Path):
            try:
                from engine.judge.judge import clip_file, file_sha256, store_path
                p = clip_file(tmp)
                sha = file_sha256(p)
                if v1 is not None:
                    store_path(tmp, sha).write_text(json.dumps(
                        dict(v1, file=p.name, sha256=sha, kept_first=True), ensure_ascii=False,
                        indent=1), encoding="utf-8")
            except Exception:  # noqa: BLE001  the record is a courtesy; the clip goes on
                pass
            return kept
        return check

    def queue(self) -> list[tuple[c.Edit, dict]]:
        """What waits to be rendered, in render order: "gata" first, then "de văzut"."""
        from engine.render.edit import grade
        todo = []
        for ed, m in edits_without_clip(self.ev.conn):
            n, last = self.failures.get(ed.id, (0, -1e9))
            if n >= RETRIES or time.monotonic() - last < RETRY_S:
                continue
            prof = self.profiles.get(ed.profile_id, self.profiles["label"])
            todo.append((grade(m, prof) != c.ClipStatus.ready, ed, m))
        todo.sort(key=lambda x: x[0])  # stable: in the order the edits were made
        return [(ed, m) for _, ed, m in todo]

    def step(self) -> c.Clip | None:
        todo = self.queue()
        if not todo:
            return None
        ed, m = todo[0]
        conn = self.ev.conn
        if store.render_busy(conn) is not None:
            return None  # a clip on demand is rendering: wait for the slot
        clip_id = store.next_clip_id(conn)
        if store.claim_render(conn, clip_id, os.getpid()) is not None:
            return None  # a clip on demand is rendering: wait for the slot
        from engine.render.edit import render_edit
        prof = self.profiles.get(ed.profile_id, self.profiles["label"])
        try:
            try:
                clip = render_edit(conn, self.ev.root, ed, m, self.ev.sources(), prof,
                                   now_t=self.ev.now_t, clip_id=clip_id,
                                   check=self.check_first(ed, m, clip_id) if self.judging else None)
            except Redo as redo:  # AW: one new plan, rendered and judged again
                first_ed, ed = ed, redo.edit
                redo_s = getattr(redo, "replan_s", 0.0)
                try:
                    clip = render_edit(conn, self.ev.root, ed, m, self.ev.sources(), prof,
                                       now_t=self.ev.now_t, clip_id=clip_id,
                                       check=self.check_second(first_ed, ed, redo.first, clip_id, redo_s))
                except KeepFirst as keep:  # AJ: the redo was not better: the first edit enters
                    ed = keep.edit
                    kept = (keep.first, keep.status, {"judge": keep.first.elapsed_s,
                                                      "redo": round(redo_s, 2)})
                    clip = render_edit(conn, self.ev.root, ed, m, self.ev.sources(), prof,
                                       now_t=self.ev.now_t, clip_id=clip_id,
                                       check=self.keep_first(ed, kept))
        except _Interrupted:
            raise
        except Exception as exc:  # noqa: BLE001
            # review A8, no. 1: a poster that does not come out, a verification
            # that times out, a missing program or a full disk are failures of
            # this clip, not of the process: retried, then the moment is dropped
            # with the reason, and the later edits still get their clips
            self._failed(ed, m, failure_text(exc))
            return None
        finally:
            store.release_render(conn, clip_id)
        status = "gata" if clip.status == c.ClipStatus.ready else "de văzut"
        lat = clip.timings_s.get("latency")
        with db.write(conn):
            self.ev.journal(
                f"Clipul fazei {ed.moment_id} e în coadă ({status}): {clip.id}, {clip.duration_s:g} s, "
                f"{len(ed.cuts)} cadre, randat în {clip.timings_s['total']:g} s".replace(".", ",")
                + (f", la {lat:g} s după sfârșitul fazei.".replace(".", ",") if lat is not None else "."),
                render_s=clip.timings_s["total"], latency_s=lat if lat is not None else -1)
        return clip

    def _failed(self, ed: c.Edit, m: dict, why: str) -> None:
        n = self.failures.get(ed.id, (0, 0.0))[0] + 1
        self.failures[ed.id] = (n, time.monotonic())
        conn = self.ev.conn
        with db.write(conn):
            if n < RETRIES:
                self.ev.journal(f"Clipul fazei {ed.moment_id} nu a ieșit ({why}); se reîncearcă.")
                return
            self.ev.journal(f"Clipul fazei {ed.moment_id} nu a ieșit după {n} încercări: {why}")
            row = conn.execute("SELECT data FROM moments WHERE id=?", (ed.moment_id,)).fetchone()
            if row is not None:
                d = json.loads(row["data"])
                d["status"], d["reason"] = "dropped", f"Clipul nu a ieșit: {why}"
                seq = conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM moments").fetchone()[0]
                conn.execute("UPDATE moments SET data=?, updated_seq=? WHERE id=?",
                             (json.dumps(d, ensure_ascii=False), seq, ed.moment_id))

    def done(self) -> bool:
        """The evening is over, the brain has stopped and nothing is left."""
        ev = self.ev
        sources = ev.sources()
        over = bool(sources) and all(s.capture_state in ("ended", "failed", "refused") for s in sources)
        return over and ev.worker_pid("brain") is None and not self.queue() and \
            not any(self.failures.get(ed.id, (0, 0))[0] < RETRIES for ed, _ in edits_without_clip(ev.conn))

    def run(self, interval_s: float = 0.5) -> None:
        while True:
            if db.get_meta(self.ev.conn, "started_epoch") is None:
                return
            clip = self.step()
            if clip is None:
                if self.done():
                    return
                time.sleep(interval_s)


def enabled() -> bool:
    return os.environ.get("GREFIER_RENDER", "1") != "0"


def judge_enabled() -> bool:
    """AW: the last word runs on every automatic clip unless GREFIER_JUDGE=0. Without
    calls (GREFIER_NO_CALLS, no key, D8 not "da", the cap) every clip passes as
    "necontrolat" at once, without a request."""
    return os.environ.get("GREFIER_JUDGE", "1") != "0"


def main_watch() -> None:
    ev = Evening()
    me = os.getpid()
    try:
        from engine.core import claude
        ok, why = claude.warm_up()  # AW: the one client ready before the first clip
        with db.write(ev.conn):
            ev.journal("Ultimul cuvânt: pornit (Claude privește fiecare clip automat)." if ok else
                       f"Ultimul cuvânt: fără cereri ({why}); clipurile trec necontrolate.")
        Renderer(ev).run()
    finally:
        ev.clear_worker_pid("render", me)
