"""The clip queue in the evening's database (card A2, steps 5 and 6).

A clip enters only after its file passed the check and was renamed into
place, so the queue never holds a half-made clip. Clip ids come from a
counter in the database. Unfinished renders leave a temporary folder
`clips/.tmp-<id>/` that `sweep_temp` removes (and kills its ffmpeg).
"""
from __future__ import annotations

import os
import shutil
import signal
import sqlite3
import subprocess
import time
from pathlib import Path

from engine.core import contract as c
from engine.core import db
from engine.core.procs import process_stamp, same_process  # noqa: F401  (used by the server)

TMP_PREFIX = ".tmp-"


def clips_dir(root: Path) -> Path:
    return Path(root) / "clips"


def next_clip_id(conn: sqlite3.Connection) -> str:
    conn.execute("BEGIN IMMEDIATE")
    try:
        n = int(db.get_meta(conn, "next_clip", 1))
        db.set_meta(conn, "next_clip", n + 1)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return f"clip-{n:04d}"


def _next_seq(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM clips").fetchone()[0]


def add_clip(conn: sqlite3.Connection, clip: c.Clip) -> None:
    seq = _next_seq(conn)
    conn.execute("INSERT INTO clips(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                 (clip.id, seq, seq, clip.model_dump_json()))


def list_clips(conn: sqlite3.Connection) -> list[c.Clip]:
    rows = conn.execute("SELECT data FROM clips ORDER BY created_seq").fetchall()
    return [c.Clip.model_validate_json(r["data"]) for r in rows]


def clip_versions(conn: sqlite3.Connection) -> dict[str, int]:
    return {r["id"]: r["updated_seq"] for r in conn.execute("SELECT id, updated_seq FROM clips")}


def get_clip(conn: sqlite3.Connection, clip_id: str) -> c.Clip | None:
    row = conn.execute("SELECT data FROM clips WHERE id=?", (clip_id,)).fetchone()
    return c.Clip.model_validate_json(row["data"]) if row else None


DECIDABLE = {c.ClipStatus.ready, c.ClipStatus.review, c.ClipStatus.approved,
             c.ClipStatus.rejected}


def set_status(conn: sqlite3.Connection, clip_id: str, status: c.ClipStatus) -> c.Clip | None:
    """Approve or reject; returns None if the clip does not exist.
    Raises ValueError when the clip is in a state that cannot be decided."""
    clip = get_clip(conn, clip_id)
    if clip is None:
        return None
    if clip.status not in DECIDABLE:
        raise ValueError(getattr(clip.status, "value", clip.status))
    clip = clip.model_copy(update={"status": status})
    conn.execute("UPDATE clips SET data=?, updated_seq=? WHERE id=?",
                 (clip.model_dump_json(), _next_seq(conn), clip_id))
    return clip


def write_pid(path: Path, pid: int) -> None:
    """Pid file: the pid and its start time, so nobody signals a stranger later."""
    Path(path).write_text(f"{pid}\n{process_stamp(pid) or ''}\n")


def _read_pid(path: Path) -> tuple[int | None, str | None]:
    try:
        lines = path.read_text().splitlines()
        return int(lines[0].strip()), (lines[1].strip() if len(lines) > 1 else "") or None
    except (OSError, ValueError, IndexError):
        return None, None


def sweep_temp(root: Path) -> list[str]:
    """Remove the temporary folders of renders whose worker is gone
    (killed mid-way); stop their ffmpeg first, but only if the pid still names
    the ffmpeg we started (same start time). Returns the removed names."""
    removed = []
    base = clips_dir(root)
    if not base.is_dir():
        return removed
    for tmp in base.glob(TMP_PREFIX + "*"):
        if same_process(*_read_pid(tmp / "worker.pid")):
            continue
        if not (tmp / "worker.pid").exists() and time.time() - tmp.stat().st_mtime < 10:
            continue  # a worker that just made its folder and has not written its pid yet
        ff, stamp = _read_pid(tmp / "ffmpeg.pid")
        if same_process(ff, stamp):
            try:
                os.kill(ff, signal.SIGKILL)
            except ProcessLookupError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
        removed.append(tmp.name)
    return removed


def render_busy(conn: sqlite3.Connection) -> dict | None:
    """The render job in the meta row, if its process still runs and its clip is
    not in the queue yet (one render at a time, card A8 step 4)."""
    job = db.get_meta(conn, "render_job")
    if not job:
        return None
    try:
        os.waitpid(job["pid"], os.WNOHANG)  # reap it if it is our child
    except ChildProcessError:
        pass
    stamp = job.get("started")
    alive = same_process(job["pid"], stamp) if stamp else process_stamp(job["pid"]) is not None
    if not alive or get_clip(conn, job["clip_id"]) is not None or job.get("done"):
        return None
    return job


def renders_in_progress(root: Path, conn: sqlite3.Connection | None = None) -> list[str]:
    """A13 (review A3 no. 3): what is being rendered now: the job holding the render
    slot and every temporary folder whose worker still runs (clips, text layers)."""
    out = []
    if conn is not None:
        job = render_busy(conn)
        if job is not None:
            out.append(str(job.get("clip_id")))
    base = clips_dir(root)
    if base.is_dir():
        for tmp in base.glob(TMP_PREFIX + "*"):
            if same_process(*_read_pid(tmp / "worker.pid")):
                out.append(tmp.name[len(TMP_PREFIX):])
    return sorted(set(out))


def claim_render(conn: sqlite3.Connection, clip_id: str, pid: int) -> dict | None:
    """Take the single render slot for `clip_id` in one write transaction.
    Returns None when taken, or the job that holds it."""
    with db.write(conn):
        if db.get_meta(conn, "closing"):  # A13 (review A3 no. 3): a new evening is starting
            return {"clip_id": None, "pid": None, "closing": True}
        busy = render_busy(conn)
        if busy is not None:
            return busy
        db.set_meta(conn, "render_job", {"clip_id": clip_id, "pid": pid,
                                         "started": process_stamp(pid)})
    return None


def release_render(conn: sqlite3.Connection, clip_id: str) -> None:
    with db.write(conn):
        job = db.get_meta(conn, "render_job")
        if job and job.get("clip_id") == clip_id:
            db.set_meta(conn, "render_job", None)


def update_clip(conn: sqlite3.Connection, clip: c.Clip) -> None:
    """A10: a clip whose text layer changed (style, texts, state); clip.updated follows."""
    conn.execute("UPDATE clips SET data=?, updated_seq=? WHERE id=?",
                 (clip.model_dump_json(), _next_seq(conn), clip.id))


def mark_text(conn: sqlite3.Connection, clip_id: str, state: str, error: str | None = None,
              rev: int | None = None) -> c.Clip | None:
    """A10: the text layer's state (`rendering`, `failed`, `idle`) and revision."""
    clip = get_clip(conn, clip_id)
    if clip is None:
        return None
    upd = {"text_state": state, "text_error": error}
    if rev is not None:
        upd["text_rev"] = rev
    clip = clip.model_copy(update=upd)
    update_clip(conn, clip)
    return clip


def set_text_job(conn: sqlite3.Connection, clip_id: str, pid: int) -> None:
    """A13 (review AF no. 1): the worker of a clip's text layer, by pid and start time."""
    with db.write(conn):
        jobs = db.get_meta(conn, "text_jobs") or {}
        jobs[clip_id] = {"pid": pid, "started": process_stamp(pid)}
        db.set_meta(conn, "text_jobs", jobs)


def recover_text(conn: sqlite3.Connection) -> list[str]:
    """AF (review A10 no. 2): on server start, a text layer left "rendering" (its
    process killed or the machine stopped) ends "failed", so the clip can be
    restyled again; the previous final.mp4 stays. A13 (review AF no. 1): only a job
    proven abandoned (its worker, same pid and start time, no longer runs), all in
    one transaction; a worker still running keeps its layer and nobody else starts one."""
    out = []
    with db.write(conn):
        jobs = db.get_meta(conn, "text_jobs") or {}
        for clip in list_clips(conn):
            if clip.text_state != "rendering":
                continue
            job = jobs.get(clip.id) or {}
            if same_process(job.get("pid"), job.get("started")):
                continue
            mark_text(conn, clip.id, "failed", "Stratul de text a fost întrerupt; încearcă din nou.")
            jobs.pop(clip.id, None)
            out.append(clip.id)
        db.set_meta(conn, "text_jobs", jobs)
    return out
