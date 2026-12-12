"""Index what ffmpeg has finished writing (card A1, step 4).

ffmpeg's segment muxer appends `file,start,end` to <track>/list.csv when a
segment is closed, with times taken from the packets actually written. The
indexer re-reads those lists, so it can be stopped and restarted at any time
without losing a segment: whatever appeared meanwhile is picked up on the
next pass. Row inserts are idempotent.
"""
from __future__ import annotations

import csv
import sqlite3
import subprocess
from pathlib import Path

from engine.capture.command import TRACKS
from engine.capture.media import ffprobe_bin


def _probe_format(path: Path, entry: str) -> float | None:
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", f"format={entry}",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, timeout=30,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


def read_list(track_dir: Path) -> list[tuple[int, str, float, float]]:
    """(index, file name, source start, source end) for every closed segment."""
    lst = track_dir / "list.csv"
    if not lst.exists():
        return []
    rows = []
    with lst.open(newline="") as fh:
        for rec in csv.reader(fh):
            if len(rec) != 3:
                continue  # a line being written right now
            name, start, end = rec
            try:
                rows.append((int(Path(name).stem), name, float(start), float(end)))
            except ValueError:
                continue
    return rows


def index_source(conn: sqlite3.Connection, data_dir: Path, source_id: str,
                 offset_s: float, final: bool = False) -> int:
    """Insert the new segments of one source; returns how many were added.

    ffmpeg writes the list line just before it closes the file, so while the
    source runs a segment counts as finished only once the next file exists.
    `final` (the source's ffmpeg has exited) takes the last one too.
    """
    added = 0
    for track in TRACKS:
        track_dir = data_dir / "sources" / source_id / track
        known = {r[0] for r in conn.execute(
            "SELECT idx FROM segments WHERE source_id=? AND track=?", (source_id, track))}
        for idx, name, start, end in read_list(track_dir):
            if idx in known:
                continue
            path = track_dir / name
            if not final and not path.with_name(f"{idx + 1:06d}{path.suffix}").exists():
                continue
            if idx == 0:
                # the muxer reports 0 as the first start; the file knows better.
                # WAV has no timestamps: count back the file's length from its end.
                if path.suffix == ".wav":
                    dur = _probe_format(path, "duration")
                    start = end - dur if dur else start
                else:
                    start = _probe_format(path, "start_time") or start
            if end <= start:
                continue
            # the offset is read inside the INSERT: if the sync process changed it
            # since `offset_s` was read, the new segment still gets the current one
            conn.execute(
                "INSERT OR IGNORE INTO segments(source_id, track, idx, source_start, "
                "source_end, start_t, end_t, file) SELECT ?,?,?,?,?, ? + o, ? + o, ? FROM "
                "(SELECT COALESCE((SELECT offset_s FROM sources WHERE id=?), ?) AS o)",
                (source_id, track, idx, start, end, start, end,
                 str(path.relative_to(data_dir)), source_id, offset_s),
            )
            added += 1
    return added


def gaps(conn: sqlite3.Connection, source_id: str, track: str) -> list[tuple[float, float]]:
    """Holes between consecutive indexed segments, as (end, next start) pairs."""
    rows = conn.execute(
        "SELECT idx, start_t, end_t FROM segments WHERE source_id=? AND track=? ORDER BY idx",
        (source_id, track)).fetchall()
    out = []
    for a, b in zip(rows, rows[1:]):
        if b["idx"] != a["idx"] + 1 or b["start_t"] - a["end_t"] > 1e-6:
            out.append((a["end_t"], b["start_t"]))
    return out


def coverage(conn: sqlite3.Connection, source_id: str, track: str) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(end_t - start_t), 0) AS s FROM segments "
        "WHERE source_id=? AND track=?", (source_id, track)).fetchone()
    return float(row["s"])
