"""The evening's journal, as stored and as read (card A5, step 6; review A4, no. 3).

A line about something heard or seen in a source (sound, music, scene) keeps
that source and the source time it happened at (`source_t`). Its show time is
not frozen when it is written: every reader (server, moment detection, text
export) resolves it as `source_t + the source's current offset`. So a scene
noted at source second 10 before the sync found +60 s reads at show second 70
afterwards, like its shot and its signals. Lines without `source_t` (system
lines: a source locked, a clip made) keep the show time they were written at.
The table only grows; nothing is rewritten.
"""
from __future__ import annotations

import json
import sqlite3

from engine.core import contract as c


def append(conn: sqlite3.Connection, kind: str, text: str, *, t: float,
           source_id: str | None = None, source_t: float | None = None,
           angle: str | None = None, values: dict | None = None,
           confidence: float = 1.0) -> None:
    """One line. With `source_t`, `t` is only the show time at writing (the
    reader recomputes it)."""
    line = {"t": round(float(t), 3), "kind": kind, "source_id": source_id, "text": text,
            "values": {k: float(v) for k, v in (values or {}).items()},
            "confidence": float(max(0.0, min(1.0, confidence)))}
    if angle is not None:
        line["angle"] = angle
    if source_t is not None:
        line["source_t"] = round(float(source_t), 3)
    conn.execute("INSERT INTO journal(data) VALUES (?)", (json.dumps(line, ensure_ascii=False),))


def offsets(conn: sqlite3.Connection) -> dict[str, float]:
    return {r["id"]: (r["offset_s"] if r["offset_s"] is not None
                      else json.loads(r["data"]).get("offset_s", 0.0))
            for r in conn.execute("SELECT id, data, offset_s FROM sources")}


def lines(conn: sqlite3.Connection, after_seq: int = 0) -> list[c.JournalLine]:
    """Journal lines after `after_seq`, in the order they were written, with
    show times resolved against the current offsets."""
    off = offsets(conn)
    out = []
    for r in conn.execute("SELECT seq, data FROM journal WHERE seq > ? ORDER BY seq", (after_seq,)):
        d = json.loads(r["data"])
        st = d.get("source_t")
        if st is not None and d.get("source_id") in off:
            d["t"] = round(st + off[d["source_id"]], 3)
        out.append(c.JournalLine(seq=r["seq"], **d))
    return out
