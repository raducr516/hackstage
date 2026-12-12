"""Heartbeats of an evening's processes (card A13).

Every long-lived process (the capture's indexer, sync, shots, audio, the brain,
the render worker, the server) writes one row here at most once a second from
its own work loop, so a process that hangs stops beating even if it is alive.
The supervisor (engine/core/supervisor.py) reads the rows: a process whose pid
is gone, or whose beat is older than STUCK_S, is restarted. A process that
finished its work on its own writes state 'done' and is left alone.
"""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timezone

from engine.core import db


MIN_INTERVAL_S = 1.0
_last: dict[str, float] = {}


def ensure(conn: sqlite3.Connection) -> None:
    """The table is in the evening's schema (engine/core/db.py); kept for callers."""
    return None


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).astimezone().isoformat(timespec="seconds")


def beat(conn: sqlite3.Connection, name: str, lag_s: float | None = None, message: str | None = None,
         state: str = "running", force: bool = False) -> None:
    """One beat; skipped if this process beat less than a second ago (unless `force`).
    Never raises: a busy database only delays the beat."""
    now = time.time()
    if not force and now - _last.get(name, 0.0) < MIN_INTERVAL_S:
        return
    _last[name] = now
    try:
        ensure(conn)
        with db.write(conn):
            conn.execute(
                "INSERT INTO heartbeats(name, pid, state, beat_epoch, lag_s, message) "
                "VALUES (?,?,?,?,?,COALESCE(?, '')) ON CONFLICT(name) DO UPDATE SET pid=excluded.pid, "
                "state=excluded.state, beat_epoch=excluded.beat_epoch, lag_s=excluded.lag_s, "
                "message=COALESCE(?, heartbeats.message)",
                (name, os.getpid(), state, now, None if lag_s is None else round(float(lag_s), 2),
                 message, message))
    except sqlite3.Error:
        pass


def done(conn: sqlite3.Connection, name: str, message: str = "a terminat") -> None:
    """The process ended its work on its own; the supervisor does not restart it."""
    beat(conn, name, message=message, state="done", force=True)


def rows(conn: sqlite3.Connection) -> dict[str, dict]:
    try:
        return {r["name"]: dict(r) for r in conn.execute("SELECT * FROM heartbeats")}
    except sqlite3.Error:
        return {}


def count_restart(conn: sqlite3.Connection, name: str, pid: int, message: str,
                  add: int = 1) -> None:
    """The supervisor started `pid` for `name` (a restart when `add` is 1)."""
    ensure(conn)
    now = time.time()
    with db.write(conn):
        conn.execute(
            "INSERT INTO heartbeats(name, pid, state, beat_epoch, message, restarts) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET pid=excluded.pid, "
            "state='running', beat_epoch=excluded.beat_epoch, message=excluded.message, "
            "restarts=heartbeats.restarts + ?", (name, pid, "running", now, message, add, add))


def reduction_level(conn: sqlite3.Connection) -> int:
    """A13: how many reduction steps are on (0 = none): 1 continuous person detection at
    one frame every two seconds, 2 also speech recognition off. Set by the supervisor."""
    try:
        return int(db.get_meta(conn, "reduction", 0) or 0)
    except (sqlite3.Error, TypeError, ValueError):
        return 0


def clear(conn: sqlite3.Connection) -> None:
    ensure(conn)
    conn.execute("DELETE FROM heartbeats")
    db.set_meta(conn, "reduction", 0)
