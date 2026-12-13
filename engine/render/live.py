"""The render process (card A8, step 4; plan 6.1 "randarea"): the automatic
road from an edit to the queue. It reads the `edits` the brain writes and
renders every edit that has no clip yet, one at a time, the "gata" ones (score
and confidence over the profile's thresholds) before the "de văzut" ones. A
clip on demand (A2) and this process share one render slot (`render_job` in
the evening's meta), so there is never more than one render.

A render that fails is tried again (RETRIES times, RETRY_S apart, real time);
after the last try the failure is in the journal and the moment becomes
`dropped` with the reason, so a moment never stays without a clip silently
(review A7, no. 4). The capture starts it (GREFFIER_RENDER=0 leaves it out);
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
KEPT_PREFIX = ".kept-"  # AM: the verified first render, until the redo is chosen or not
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
                  clip_ref: str, after: list | None = None) -> dict:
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
                                  backend=b, after=after)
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

    def after_points(self, ed: c.Edit, cfg: dict) -> list[dict] | None:
        """End-check: the points after the clip's end to look at (`after_s`), in the
        archive of the take the clip ends on (the take of the clip's sound when the
        last shot is borrowed or fill footage). None when the check is off, the clip
        is already a redo, or fewer than `after_min_frames` points are recorded yet
        (nothing waits for the recording)."""
        if not cfg.get("end_check") or ed.id.endswith(REDO_SUFFIX) or not ed.cuts:
            return None
        try:
            from engine.render.clip import archive_span
            known = {s.id: s for s in self.ev.render_sources()}
            last = ed.cuts[-1]
            src = known.get(last.source_id)
            def picture(s):  # a source with picture has its size (contract Source)
                return s is not None and bool(getattr(s, "width", None))
            if not picture(src) or last.borrowed or getattr(src, "fill", False):
                src = known.get(ed.audio_source_id)
            if not picture(src):
                return None
            out = []
            for dt in cfg.get("after_s") or []:
                t = ed.clip_end_t + float(dt)
                try:
                    span = archive_span(self.ev.conn, self.ev.root, src, t, t + 0.1)
                except Exception:  # noqa: BLE001  not recorded (yet), or a hole
                    break
                out.append({"dt": float(dt), "file": str(span.files[0]), "pts": span.src_start})
            return out if len(out) >= int(cfg.get("after_min_frames", 2)) else None
        except Exception:  # noqa: BLE001  the clip goes on as before
            return None

    def _judge(self, tmp: Path, ed: c.Edit, clip_id: str) -> dict:
        cfg = self.judge_cfg()
        voice = self._voice(ed, cfg)
        after = self.after_points(ed, cfg)
        evening = db.get_meta(self.ev.conn, "started_at")
        if self.backend is not None:  # tests
            from engine.judge import judge_clip
            try:
                return judge_clip(tmp, ed.model_dump(mode="json"), voice=voice, cfg=cfg,
                                  backend=self.backend, after=after)
            except Exception as exc:  # noqa: BLE001
                return {"verdict": "necontrolat", "reasons": [], "replace_cuts": [],
                        "reason": f"Clipul nu a fost controlat: {type(exc).__name__}."}
        return judge_bounded(tmp, ed, voice, cfg, evening, clip_id, after)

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

    def extension(self, ed: c.Edit, v: dict) -> dict | None:
        """End-check: the later end the judge's answer asks for, or None. The start
        stays; the end moves by `extend_s` (already capped at `max_extend_s`), the
        whole clip at most `hard_max_s`; a first edit only (one extension per clip)."""
        ec = v.get("end_check") or {}
        ext = float(ec.get("extend_s") or 0.0)
        if ext <= 0 or ed.id.endswith(REDO_SUFFIX) or v.get("verdict") not in ("bun", "de refăcut"):
            return None
        cfg = self.judge_cfg()
        cap = ed.clip_start_t + float(cfg.get("hard_max_s", 26.0))
        target = min(ed.clip_end_t + ext, cap)
        if target <= ed.clip_end_t + 0.5:
            return None
        top = min(ed.clip_end_t + float(cfg.get("max_extend_s", 6.0)), cap)
        return {"window": [ed.clip_start_t, round(target, 3)], "top": round(top, 3),
                "extend_s": round(ext, 2), "what": str(ec.get("what") or ""),
                "continues_s": ec.get("continues_s")}

    @staticmethod
    def ext_text(what: str, seconds: float, done: bool) -> str:
        why = f" ({what})" if what else ""
        sec = f"{seconds:.1f}".replace(".", ",").replace(",0", "")
        return (f"Clipul se oprea în mijlocul acțiunii{why}: "
                + (f"l-am prelungit cu {sec} s." if done else f"se cere un plan prelungit cu {sec} s."))

    def check_first(self, ed: c.Edit, m: dict, clip_id: str):
        def check(tmp: Path):
            t0 = time.monotonic()
            v = self._judge(tmp, ed, clip_id)
            self.first_v = {**getattr(self, "first_v", {}), ed.moment_id: v}  # AJ: kept for the comparison
            j = to_judge(v, 1)
            took = round(time.monotonic() - t0, 2)
            ext = self.extension(ed, v)
            if j.verdict != "redo" and ext is None:
                self._event(ed, clip_id, j)
            line = (f"Ultimul cuvânt pentru clipul fazei {ed.moment_id}: {WORDS[j.verdict]}, "
                    f"{took:g} s".replace(".", ",") + (f", {j.cost_usd:.3f} $".replace(".", ",")
                                                         if j.cost_usd else ""))
            if j.verdict == "unchecked":
                self._say(line + f" ({j.reason.removeprefix('Clipul nu a fost controlat: ').rstrip('.')}). "
                          "Clipul trece necontrolat.")
                return j, None, {"judge": took}

            def as_today(note: str = ""):
                if j.verdict == "good":
                    if ext is not None:
                        self._event(ed, clip_id, j)
                    self._say(line + "." + (f" {' '.join(j.reasons)}" if j.reasons else "") + note)
                    return j, None, {"judge": took}
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + " Nu e un cadru de înlocuit; "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e.") + note)
                return j, status, {"judge": took}

            if j.verdict == "good" and ext is None:
                return as_today()
            # de refăcut: one new plan in which the named cuts are not used as they were
            # (end-check: and/or with the end moved later, through the same single redo)
            from engine.edit.data import forbid_entry, unchanged
            forbidden = [] if j.verdict == "good" else \
                [forbid_entry(ed.cuts[i]) for i in j.replace_cuts if 0 <= i < len(ed.cuts)]
            if ed.id.endswith(REDO_SUFFIX) or (not forbidden and ext is None):
                # only the sound, or (review AW no. 1) already a replacement: no further plan
                return as_today()
            t1 = time.monotonic()
            try:
                new = self.replan(ed, forbidden, ext)
            except Exception as exc:  # noqa: BLE001  no new plan: the first clip, to be looked at
                if not forbidden:
                    return as_today(f" Planul prelungit nu s-a putut face ({type(exc).__name__}).")
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + f" Planul nou nu s-a putut face "
                          f"({type(exc).__name__}: {exc}); "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e."))
                return j, status, {"judge": took}
            if ext is not None and new.clip_end_t <= ed.clip_end_t + 0.5:
                ext = None  # the recording does not reach further: no extension
                if not forbidden:
                    return as_today(" Clipul se oprea în mijlocul acțiunii, dar înregistrarea "
                                    "nu ajunge mai departe.")
            if unchanged(new, forbidden) and ext is None:  # one edited picture, already at its widest
                self._event(ed, clip_id, j)
                status = first_status(v, self.judge_cfg())
                self._say(line + ": " + " ".join(j.reasons) + " Nimic nu poate înlocui aceste cadre "
                          "(o singură imagine acolo, deja cât se poate de largă); "
                          + ("clipul intră „de văzut”." if status else "clipul intră așa cum e."))
                return j, status, {"judge": took}
            from engine.edit import data as edit_data
            # review AW no. 1, A10 no. 3: the attempt, the first verdict (whole, for the
            # comparison) and the replacement edit are written in one transaction, so a
            # failed second render or a restarted renderer resumes it through the
            # second check and the same comparison (never a third plan)
            first_j = j.model_copy(update={"elapsed_s": took})
            kept_dir = self.kept_dir(ed)
            if ext is not None:
                ext = dict(ext, extend_s=round(new.clip_end_t - ed.clip_end_t, 2))
            edit_data.save_edit(self.ev, new, reframe_s=getattr(self, "replan_s", None),
                                also=lambda conn: self._remember_redo(conn, new, ed, first_j, v,
                                                                      kept_dir, ext))
            said = line + (": " + " ".join(j.reasons) if j.verdict == "redo" else ".")
            if forbidden:
                said += (f" Se cere un plan nou ({new.id}), fără cadrele "
                         f"{', '.join(str(i + 1) for i in j.replace_cuts)} așa cum erau.")
            if ext is not None:
                said += " " + self.ext_text(ext["what"], ext["extend_s"], False)
            self._say(said)
            self._event(ed, None, j)
            redo = Redo(new, first_j)
            redo.replan_s = time.monotonic() - t1
            redo.keep_to = kept_dir  # AM: the verified first render waits there
            raise redo
        return safe(check)

    def kept_dir(self, first_ed: c.Edit) -> Path:
        from engine.queue import store as _store
        return _store.clips_dir(self.ev.root) / f"{KEPT_PREFIX}{first_ed.id}"

    def _remember_redo(self, conn, new: c.Edit, first_ed: c.Edit, first: c.ClipJudge,
                       v1: dict, kept: Path, extend: dict | None = None) -> None:
        """Inside the transaction that saves `new` (review A10 no. 3)."""
        redos = db.get_meta(conn, "redos") or {}
        redos[new.id] = {"first_edit": first_ed.model_dump(mode="json"),
                         "first": first.model_dump(mode="json"), "first_v": v1,
                         "kept": str(kept), "choice": None,
                         "replan_s": getattr(self, "replan_s", 0.0) or 0.0}
        if extend:  # end-check: the redo also moves the end later
            redos[new.id]["extend"] = extend
        db.set_meta(conn, "redos", redos)

    def redo_rec(self, edit_id: str) -> dict:
        return (db.get_meta(self.ev.conn, "redos") or {}).get(edit_id) or {}

    def _choose_first(self, redo_id: str, kept: c.ClipJudge, status) -> dict:
        """AM (review AJ no. 1): the choice "the first render enters" is written
        before the first render is brought back, so a retry or a restart brings it
        back again without a new render of the redo or a new judgement."""
        conn = self.ev.conn
        choice = {"judge": kept.model_dump(mode="json"),
                  "status": status.value if status is not None else None}
        with db.write(conn):
            redos = db.get_meta(conn, "redos") or {}
            if redo_id in redos:
                redos[redo_id]["choice"] = choice
                db.set_meta(conn, "redos", redos)
        return choice

    def redo_of(self, ed: c.Edit) -> tuple[c.Edit, c.ClipJudge, float] | None:
        """Review AW no. 1: (first edit, first verdict, replanning seconds) of a
        replacement edit, as kept when it was made; None for a first edit."""
        got = (db.get_meta(self.ev.conn, "redos") or {}).get(ed.id)
        if not got:
            return None
        return (c.Edit.model_validate(got["first_edit"]), c.ClipJudge.model_validate(got["first"]),
                float(got.get("replan_s") or 0.0))

    def replan(self, ed: c.Edit, forbidden: list[tuple], ext: dict | None = None) -> c.Edit:
        from engine.edit import data as edit_data
        t0 = time.monotonic()
        timings: dict = {}
        # review AW no. 3: the redo holds the only render slot, so it plans on the
        # stored camera answer or the local measure, never a new request
        wish = None
        if ext is not None:  # end-check: same start, the end later (on a bar start when there is rhythm)
            wish = {**edit_data.standing_wish(self.ev.conn), "window": list(ext["window"]),
                    "end_snap_max": ext["top"]}
        new = edit_data.make_edit(self.ev, ed.moment_id, timings=timings, forbidden=forbidden or None,
                                  stored_only=True, **({"wish": wish} if wish else {}))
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
            # AJ, do no harm: the redone render enters only if it is better than the first;
            # AM: the first verdict is read from the redo's record (it survives restarts),
            # and without it nothing proves the redo better
            from engine.judge.compare import better
            cfg = self.judge_cfg()
            v1 = self.redo_rec(ed.id).get("first_v") or \
                (getattr(self, "first_v", {}) or {}).get(ed.moment_id)
            ext = self.redo_rec(ed.id).get("extend")
            # end-check: a clip only made longer (its first verdict was good) enters when
            # it is not worse; one also redone for its frames must still be better
            ok, why = better(v1, v, cfg, equal_ok=bool(ext) and first.verdict == "good") if v1 \
                else (False, "primul verdict nu mai e păstrat")
            if not ok:
                status = first_status(v1, cfg) if v1 else c.ClipStatus.review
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
            j = to_judge(v, 2, replaced=replaced, first_verdict=first.verdict, first_reasons=first.reasons)
            if ext:
                j = j.model_copy(update={"reason": f"{j.reason} "
                                         + self.ext_text(ext.get("what") or "", float(ext["extend_s"]), True)})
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
            if ext:
                self._say(self.ext_text(ext.get("what") or "", float(ext["extend_s"]), True))
            return j, status, {"judge": round(first.elapsed_s + took, 2), "redo": round(redo_s, 2)}
        return safe(check)

    def keep_first(self, ed: c.Edit, kept: tuple, v1: dict | None = None):
        """AJ: the check of the first edit rendered again after a redo that was not
        better (AM: only when the kept first render is gone): no new judgement; the
        first verdict is written next to the clip."""
        v1 = v1 or (getattr(self, "first_v", {}) or {}).get(ed.moment_id)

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

    def _second(self, first_ed: c.Edit, new: c.Edit, first: c.ClipJudge, m: dict, prof,
                clip_id: str, redo_s: float) -> tuple[c.Clip, c.Edit]:
        """AW + AJ + AM: the replacement rendered and compared with the first; the
        first render enters when the redo is not better or does not come out (review
        AJ no. 1: a failed ffmpeg during the redo never makes a fresh job or `-r-r`)."""
        from engine.render.edit import render_edit
        conn = self.ev.conn
        rec = self.redo_rec(new.id)
        choice = rec.get("choice")
        if choice is None:
            try:
                return render_edit(conn, self.ev.root, new, m, self.ev.render_sources(), prof,
                                   now_t=self.ev.now_t, clip_id=clip_id,
                                   check=self.check_second(first_ed, new, first, clip_id,
                                                           redo_s)), new
            except KeepFirst as keep:  # AJ: the redo was not better: the first edit enters
                choice = self._choose_first(new.id, keep.first, keep.status)
            except _Interrupted:
                raise
            except Exception as exc:  # noqa: BLE001  the redo did not come out
                v1 = rec.get("first_v")
                status = first_status(v1, self.judge_cfg()) if v1 else c.ClipStatus.review
                why = failure_text(exc)
                kept = first.model_copy(update={
                    "reason": f"{first.reason} Refacerea nu a ieșit ({why}); "
                              "a intrat primul clip, neschimbat."})
                choice = self._choose_first(new.id, kept, status)
                self._event(first_ed, clip_id, kept)
                self._say(f"Planul nou al fazei {new.moment_id} nu a ieșit ({why}). Intră primul "
                          "clip, neschimbat" + (", „de văzut”." if status else "."))
        return self._bring_back(first_ed, new, choice, m, prof, clip_id, redo_s), first_ed

    def _bring_back(self, first_ed: c.Edit, new: c.Edit, choice: dict, m: dict, prof,
                    clip_id: str, redo_s: float) -> c.Clip:
        """The first render enters: the kept, verified one when it is there (no ffmpeg),
        else the first edit rendered again without a judgement."""
        from engine.render.edit import KEPT_FILE, adopt_kept, render_edit
        rec = self.redo_rec(new.id)
        kept_j = c.ClipJudge.model_validate(choice["judge"])
        status = c.ClipStatus(choice["status"]) if choice.get("status") else None
        extra = {"judge": kept_j.elapsed_s, "redo": round(redo_s, 2)}
        kd = Path(rec.get("kept") or self.kept_dir(first_ed))
        if (kd / KEPT_FILE).is_file():
            return adopt_kept(self.ev.conn, self.ev.root, kd, clip_id, kept_j, status, extra, m,
                              now_t=self.ev.now_t)
        return render_edit(self.ev.conn, self.ev.root, first_ed, m, self.ev.render_sources(), prof,
                           now_t=self.ev.now_t, clip_id=clip_id,
                           check=self.keep_first(first_ed, (kept_j, status, extra),
                                                 rec.get("first_v")))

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
        resumed = self.redo_of(ed) if self.judging else None
        queued = ed  # the edit the failures count on (AM: the replacement, once it exists)
        try:
            if resumed is not None:  # review AW no. 1: a replacement always gets the second check
                first_ed, first, redo_s = resumed
                clip, ed = self._second(first_ed, ed, first, m, prof, clip_id, redo_s)
            else:
                check = self.check_first(ed, m, clip_id) if self.judging else None
                try:
                    clip = render_edit(conn, self.ev.root, ed, m, self.ev.render_sources(), prof,
                                       now_t=self.ev.now_t, clip_id=clip_id, check=check)
                except Redo as redo:  # AW: one new plan, rendered and judged again
                    queued = redo.edit
                    clip, ed = self._second(ed, redo.edit, redo.first, m, prof, clip_id,
                                            getattr(redo, "replan_s", 0.0))
        except _Interrupted:
            raise
        except Exception as exc:  # noqa: BLE001
            # review A8, no. 1: a poster that does not come out, a verification
            # that times out, a missing program or a full disk are failures of
            # this clip, not of the process: retried, then the moment is dropped
            # with the reason, and the later edits still get their clips
            self._failed(queued, m, failure_text(exc))
            return None
        finally:
            store.release_render(conn, clip_id)
        status = "gata" if clip.status == c.ClipStatus.ready else "de văzut"
        lat = clip.timings_s.get("latency")
        with db.write(conn):
            self.ev.journal(
                f"Clipul fazei {ed.moment_id} e în coadă ({status}): {clip.id}, {clip.duration_s:g} s, "
                f"{len(ed.cuts)} cadre, randat în {clip.timings_s['total']:g} s".replace(".", ",")
                + (f", la {lat:g} s după sfârșitul fazei".replace(".", ",") if lat is not None else "")
                + (f"; de văzut fiindcă {clip.review_reason}." if clip.review_reason else "."),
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
        from engine.capture.evening import capture_over
        over = capture_over(ev.conn, sources)  # A13: not while a playlist has more to play
        return over and ev.worker_pid("brain") is None and not self.queue() and \
            not any(self.failures.get(ed.id, (0, 0))[0] < RETRIES for ed, _ in edits_without_clip(ev.conn))

    def run(self, interval_s: float = 0.5) -> None:
        from engine.core import heartbeat
        while True:
            if db.get_meta(self.ev.conn, "started_epoch") is None:
                return
            heartbeat.beat(self.ev.conn, "render")
            clip = self.step()
            if clip is None:
                if self.done():
                    return
                time.sleep(interval_s)


def enabled() -> bool:
    return os.environ.get("GREFFIER_RENDER", "1") != "0"


def judge_enabled() -> bool:
    """AW: the last word runs on every automatic clip unless GREFFIER_JUDGE=0. Without
    calls (GREFFIER_NO_CALLS, no key, D8 not "da", the cap) every clip passes as
    "necontrolat" at once, without a request."""
    return os.environ.get("GREFFIER_JUDGE", "1") != "0"


def main_watch() -> None:
    ev = Evening()
    me = os.getpid()
    try:
        from engine.core import claude
        ok, why = claude.warm_up()  # AW: the one client ready before the first clip
        with db.write(ev.conn):
            ev.journal("Ultimul cuvânt: pornit (Claude privește fiecare clip automat)." if ok else
                       f"Ultimul cuvânt: fără cereri ({why}); clipurile trec necontrolate.")
        r = Renderer(ev)
        from engine.core import warm  # A15: waits with the others for the capture
        warm.hold(ev, "render")
        r.run()
        from engine.core import heartbeat
        heartbeat.done(ev.conn, "render")
    finally:
        ev.clear_worker_pid("render", me)
