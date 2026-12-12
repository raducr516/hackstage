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
from pathlib import Path

from engine.core import contract as c
from engine.core import db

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


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def sweep_temp(root: Path) -> list[str]:
    """Remove the temporary folders of renders whose worker is gone
    (killed mid-way); stop their ffmpeg first. Returns the removed names."""
    removed = []
    base = clips_dir(root)
    if not base.is_dir():
        return removed
    for tmp in base.glob(TMP_PREFIX + "*"):
        if _alive(_read_pid(tmp / "worker.pid")):
            continue
        ff = _read_pid(tmp / "ffmpeg.pid")
        if _alive(ff):
            try:
                os.kill(ff, signal.SIGKILL)
            except ProcessLookupError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
        removed.append(tmp.name)
    return removed
