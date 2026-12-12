"""The evening's state in SQLite (WAL). Processes write rows; the server only reads.

One database per evening, at <data_dir>/greffier.db. Every table can be rebuilt
from what is on disk plus the preset, so a restart never loses anything.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def evening_path(root: Path) -> Path:
    """Open existing evenings in place, keeping SQLite and its WAL together."""
    current = root / "greffier.db"
    previous = root / "grefier.db"
    return previous if not current.exists() and previous.is_file() else current


SCHEMA = """
CREATE TABLE IF NOT EXISTS evening (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    data TEXT NOT NULL,          -- Source as JSON (contract)
    media TEXT NOT NULL,         -- 'av' or 'audio'
    pid INTEGER,                 -- the source's ffmpeg
    updated_seq INTEGER NOT NULL DEFAULT 0,
    -- sync fields live in their own columns: only the sync process writes them
    -- (Evening.set_sync), so the capture rewriting `data` never undoes a lock
    offset_s REAL,
    sync_confidence REAL,
    sync_state TEXT,
    sync_reference INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS segments (
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    track TEXT NOT NULL,         -- archive | proxy | audio
    idx INTEGER NOT NULL,
    source_start REAL NOT NULL,  -- seconds in the source file
    source_end REAL NOT NULL,
    start_t REAL NOT NULL,       -- show clock = source time + offset_s
    end_t REAL NOT NULL,
    file TEXT NOT NULL,          -- path relative to the data dir
    UNIQUE (source_id, track, idx)
);
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    created_seq INTEGER NOT NULL,
    updated_seq INTEGER NOT NULL, -- grows on every change; the server sends clip.updated
    data TEXT NOT NULL            -- Clip as JSON (contract)
);
CREATE TABLE IF NOT EXISTS shots (
    id TEXT PRIMARY KEY,         -- <source_id>-<nnnn>
    source_id TEXT NOT NULL,
    source_start REAL NOT NULL,  -- source time; start_t/end_t follow the offset (set_sync)
    source_end REAL NOT NULL,
    start_t REAL NOT NULL,
    end_t REAL NOT NULL,
    angle TEXT NOT NULL,
    confidence REAL NOT NULL,
    open INTEGER NOT NULL DEFAULT 0,   -- the source's current shot, still growing
    thumbnail TEXT,
    updated_seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS signal_chunks (
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    source_t0 REAL NOT NULL,     -- source time of the first value
    dt REAL NOT NULL,
    data TEXT NOT NULL           -- {name: [values]}
);
CREATE TABLE IF NOT EXISTS beats (     -- A5: committed beats, in source time
    source_id TEXT NOT NULL,
    source_t REAL NOT NULL,
    downbeat INTEGER NOT NULL,
    PRIMARY KEY (source_id, source_t)
);
CREATE TABLE IF NOT EXISTS beat_windows (  -- A5: one row per committed stretch
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    source_start REAL NOT NULL,
    source_end REAL NOT NULL,
    tempo REAL,
    rhythm INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS moments (    -- A6: Moment as JSON (contract), written by the brain
    id TEXT PRIMARY KEY,
    created_seq INTEGER NOT NULL,
    updated_seq INTEGER NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS edits (      -- A7: Edit as JSON (contract), written by the brain
    id TEXT PRIMARY KEY,
    moment_id TEXT NOT NULL,
    created_seq INTEGER NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS markers (    -- A6: "Asta!" presses, on the show clock
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    t REAL NOT NULL,
    created_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    handled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS editor_calls (  -- A6: one row per Redactor answer (any mode)
    n INTEGER PRIMARY KEY,
    mode TEXT NOT NULL,          -- local | recorded | live
    made_by TEXT NOT NULL,       -- local | editor
    t REAL NOT NULL,             -- show clock when asked
    created_epoch REAL NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read INTEGER NOT NULL DEFAULT 0,
    cache_write INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    latency_s REAL,
    ok INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS heartbeats (  -- A13: one row per supervised process (engine/core/heartbeat.py)
    name TEXT PRIMARY KEY,
    pid INTEGER,
    state TEXT NOT NULL,        -- running | done | failed
    beat_epoch REAL NOT NULL,
    lag_s REAL,
    message TEXT NOT NULL DEFAULT '',
    restarts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS journal (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL           -- JournalLine as JSON, without seq
);
CREATE TABLE IF NOT EXISTS people (     -- A9: people detected on a source's small copy
    source_id TEXT NOT NULL,
    source_ms INTEGER NOT NULL,          -- source time of the frame, ms, on the 0.2 s grid
    data TEXT NOT NULL,                  -- JSON list of [x0, y0, x1, y1, score], normalised
    PRIMARY KEY (source_id, source_ms)
);
CREATE TABLE IF NOT EXISTS uploads (    -- A12: Upload as JSON (contract), in arrival order
    id TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (     -- A12: events the WebSocket sends as they are written
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_requests (  -- A11: ChatRequest as JSON, with the worker's state
    id TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    data TEXT NOT NULL,
    pid INTEGER
);
CREATE TABLE IF NOT EXISTS chat_replies (   -- A11: ChatReply as JSON, in the order written
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    data TEXT NOT NULL
);
"""


SYNC_COLUMNS = {"offset_s": "REAL", "sync_confidence": "REAL", "sync_state": "TEXT",
                "sync_reference": "INTEGER NOT NULL DEFAULT 0"}


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None,
                           check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(sources)")}
    for name, kind in SYNC_COLUMNS.items():  # an evening database from before A3
        if name not in have:
            conn.execute(f"ALTER TABLE sources ADD COLUMN {name} {kind}")
    return conn


@contextmanager
def snapshot(conn: sqlite3.Connection):
    """One read transaction: every query inside sees the same committed state
    (WAL keeps it while writers go on). Keep it short and never await inside."""
    conn.execute("BEGIN")
    try:
        yield conn
    finally:
        conn.execute("COMMIT")


@contextmanager
def write(conn: sqlite3.Connection):
    """One write transaction, taken at once (BEGIN IMMEDIATE)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def get_meta(conn: sqlite3.Connection, key: str, default=None):
    row = conn.execute("SELECT value FROM evening WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_meta(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute("INSERT INTO evening(key, value) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, json.dumps(value)))
