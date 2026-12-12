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
    have = {r[0] for r in conn.execute("SELECT json_extract(data, '$.edit_id') FROM clips")}
    out = []
    for r in conn.execute("SELECT e.data AS e, m.data AS m FROM edits e JOIN moments m "
                          "ON m.id = e.moment_id ORDER BY e.created_seq"):
        ed, m = c.Edit.model_validate_json(r["e"]), json.loads(r["m"])
        if ed.id not in have and m.get("status") == "edited":
            out.append((ed, m))
    return out


class Renderer:
    def __init__(self, ev: Evening):
        self.ev = ev
        self.profiles = {p.id: p for p in load_profiles()}
        self.failures: dict[str, tuple[int, float]] = {}  # edit id -> (tries, monotonic)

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
        try:
            from engine.render.edit import render_edit
            prof = self.profiles.get(ed.profile_id, self.profiles["label"])
            clip = render_edit(conn, self.ev.root, ed, m, self.ev.sources(), prof,
                               now_t=self.ev.now_t, clip_id=clip_id)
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


def main_watch() -> None:
    ev = Evening()
    me = os.getpid()
    try:
        Renderer(ev).run()
    finally:
        ev.clear_worker_pid("render", me)
