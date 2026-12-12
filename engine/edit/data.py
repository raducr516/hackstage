"""The edit read from and written to the evening's database (card A7).

`make_edit(ev, moment_id)` is the entry point: it gathers the moment, the
sources (offset, sync, archive coverage), the shots, the beats of the
reference and the profile, plans the edit and returns it; `save_edit` stores it
in `edits` and marks the moment `edited`; `edits(conn)` reads them back.
"""
from __future__ import annotations

import json
import sqlite3

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.core import db
from engine.core.fixtures import load_profiles
from engine.edit.plan import EditError, EditInput, Rhythm, Shot, SourceInfo, plan
from engine.journal import store as journal_store

JOIN_S = 0.02  # archive segments this close are one continuous span


def merge_spans(spans) -> list[tuple[float, float]]:
    """Intervals joined where they touch (within JOIN_S), in time order."""
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + JOIN_S:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def archive_spans(conn: sqlite3.Connection, source_id: str) -> list[tuple[float, float]]:
    return merge_spans((r["start_t"], r["end_t"]) for r in conn.execute(
        "SELECT start_t, end_t FROM segments WHERE source_id=? AND track='archive'", (source_id,)))


def read_rhythm(conn: sqlite3.Connection, source_id: str, a: float, b: float) -> Rhythm:
    """The reference's beats on the show clock, the tempo of the stretches with
    rhythm around [a, b] (the latest one otherwise), the stretches without rhythm."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    rows = conn.execute("SELECT source_t, downbeat FROM beats WHERE source_id=? ORDER BY source_t",
                        (source_id,)).fetchall()
    wins = conn.execute("SELECT source_start, source_end, tempo, rhythm FROM beat_windows "
                        "WHERE source_id=? ORDER BY source_start", (source_id,)).fetchall()
    near = [w["tempo"] for w in wins if w["rhythm"] and w["tempo"]
            and w["source_end"] + off > a and w["source_start"] + off < b]
    every = [w["tempo"] for w in wins if w["rhythm"] and w["tempo"]]
    tempo = sorted(near)[len(near) // 2] if near else (every[-1] if every else None)
    return Rhythm(beats=[r["source_t"] + off for r in rows],
                  downbeats=[r["source_t"] + off for r in rows if r["downbeat"]],
                  tempo=tempo,
                  no_rhythm=[(w["source_start"] + off, w["source_end"] + off) for w in wins
                             if not w["rhythm"]])


def beats_until(conn: sqlite3.Connection, source_id: str) -> float | None:
    """Show time up to which the beats are committed (they come ~7,5 s late)."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    end = conn.execute("SELECT MAX(source_end) FROM beat_windows WHERE source_id=?",
                       (source_id,)).fetchone()[0]
    return None if end is None else end + off


def profile_of(conn: sqlite3.Connection) -> c.Profile:
    want = (db.get_meta(conn, "preset") or {}).get("profile", "label")
    profiles = {p.id: p for p in load_profiles()}
    return profiles.get(want, profiles["label"])


def gather(ev: Evening, moment: dict, edit_id: str = "edit-0001") -> EditInput:
    conn = ev.conn
    media = {r["id"]: r["media"] for r in conn.execute("SELECT id, media FROM sources")}
    sources = []
    for s in ev.sources():
        sources.append(SourceInfo(
            id=s.id, name=s.name, angle=getattr(s.angle, "value", s.angle),
            offset_s=s.offset_s, sync_state=getattr(s.sync_state, "value", s.sync_state),
            sync_confidence=s.sync_confidence, reference=s.sync_reference,
            has_video=media.get(s.id) == "av" and s.capture_state != "refused",
            width=s.width, height=s.height, archive=archive_spans(conn, s.id),
            continuous=bool(getattr(s, "continuous", False))))
    ref = next((s for s in sources if s.reference), None)
    if ref is None:
        raise EditError("seara nu are o sursă de referință pentru sunet")
    shots = [Shot(id=r["id"], source_id=r["source_id"], start_t=r["start_t"], end_t=r["end_t"],
                  angle=r["angle"], confidence=r["confidence"])
             for r in conn.execute("SELECT * FROM shots ORDER BY source_id, start_t")]
    prof = profile_of(conn)
    return EditInput(moment=moment, profile_id=prof.id, rules=prof.rules.model_dump(),
                     sources=sources, shots=shots,
                     rhythm=read_rhythm(conn, ref.id, moment["start_t"], moment["end_t"]),
                     audio_source_id=ref.id, started_at=db.get_meta(conn, "started_at"),
                     edit_id=edit_id)


def moment_row(conn: sqlite3.Connection, moment_id: str) -> dict:
    row = conn.execute("SELECT data FROM moments WHERE id=?", (moment_id,)).fetchone()
    if row is None:
        raise EditError(f"faza {moment_id} nu există")
    return json.loads(row["data"])


def next_edit_id(conn: sqlite3.Connection) -> str:
    n = conn.execute("SELECT COUNT(*) FROM edits").fetchone()[0]
    return f"edit-{n + 1:04d}"


def make_edit(ev: Evening, moment_id: str) -> c.Edit:
    """The entry point (card A7): the edit of one moment, from what the database holds.
    Review A7, no. 3: every input (moment, sources and their offsets, archive,
    shots, beats) is read in one read transaction, so a sync update between two
    reads cannot pair an old offset with shots already moved by the new one."""
    if ev.conn.in_transaction:
        inp = gather(ev, moment_row(ev.conn, moment_id), next_edit_id(ev.conn))
    else:
        with db.snapshot(ev.conn):
            inp = gather(ev, moment_row(ev.conn, moment_id), next_edit_id(ev.conn))
    return plan(inp)


def save_edit(ev: Evening, edit: c.Edit) -> None:
    """Store the edit and mark its moment `edited` (the brain keeps that status)."""
    conn = ev.conn
    with db.write(conn):
        seq = conn.execute("SELECT COALESCE(MAX(created_seq), 0) + 1 FROM edits").fetchone()[0]
        conn.execute("INSERT OR REPLACE INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                     (edit.id, edit.moment_id, seq, edit.model_dump_json()))
        row = conn.execute("SELECT data FROM moments WHERE id=?", (edit.moment_id,)).fetchone()
        if row is not None:
            d = json.loads(row["data"])
            d["status"] = "edited"
            useq = conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM moments").fetchone()[0]
            conn.execute("UPDATE moments SET data=?, updated_seq=? WHERE id=?",
                         (json.dumps(d, ensure_ascii=False), useq, edit.moment_id))


def edits(conn: sqlite3.Connection, after_seq: int = 0) -> list[c.Edit]:
    return [c.Edit.model_validate_json(r["data"]) for r in conn.execute(
        "SELECT data FROM edits WHERE created_seq > ? ORDER BY created_seq", (after_seq,))]


def edits_seq(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(MAX(created_seq), 0) FROM edits").fetchone()[0]


def edited_moments(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT moment_id FROM edits")}
