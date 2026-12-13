"""The archive's timestamps against the source's own time (card A8, measured
on BYAM): the MPEG-TS muxer of the capture moves every timestamp of a source by
the same amount when the file starts with negative ones (B-frames: video dts
at -41.7 ms in the test cameras; an AAC priming packet at -21.3 ms in the
probe), and a sound-only source re-encoded to AAC carries the encoder's 1024
priming samples (21.3 ms at 48 kHz). The segment lists, the index and the sync
(which hears the analysis WAV, written without a shift) are in the source's own
time; only the pts inside the archive files are moved. Without this the
picture of a camera came 20 ms after the desk mix in the clip.

`archive_shift` = archive pts - source time, per source, measured once from the
first archive segment and the source file, kept in the evening's meta.
"""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

from engine.core import contract as c
from engine.core import db

AAC_PRIMING = 1024


def _start(path: Path, kind: str) -> tuple[float | None, int | None]:
    from engine.capture.media import ffprobe_bin
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", f"{kind}:0",
                          "-show_entries", "stream=start_time,sample_rate", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, timeout=30).stdout.strip()
    parts = [p for p in out.splitlines()[0].split(",")] if out else []
    try:
        if kind == "a":  # csv order: sample_rate, start_time
            return float(parts[1]), int(parts[0])
        return float(parts[0]), None
    except (IndexError, ValueError):
        return None, None


def measure_shift(conn: sqlite3.Connection, root: Path, source: c.Source) -> float:
    from engine.capture.evening import resolve_uri
    row = conn.execute("SELECT file, source_start FROM segments WHERE source_id=? AND track='archive' "
                       "ORDER BY idx LIMIT 1", (source.id,)).fetchone()
    media = conn.execute("SELECT media FROM sources WHERE id=?", (source.id,)).fetchone()
    if row is None or source.input_kind != "file":
        return 0.0
    seg = Path(root) / row["file"]
    src = Path(resolve_uri(source.uri))
    if media is not None and media["media"] == "av":
        if source.start_position_s:  # seeking in: no negative timestamps, no shift
            return 0.0
        a, _ = _start(seg, "v")
        b, _ = _start(src, "v")
        return round(a - b, 6) if a is not None and b is not None else 0.0
    a, rate = _start(seg, "a")  # sound only, re-encoded: the muxer's shift plus the priming
    b, _ = _start(src, "a")
    if a is None or not rate:
        return 0.0
    # review A8, no. 2: with -copyts the first archive packet sits at the file's own
    # time of the capture start (file start + start position) minus the encoder's
    # priming; the muxer adds the priming back only when that would be negative
    # (start position 0). Measured with ffmpeg 9.1 on a WAV with clicks: captured
    # from 0 s, the click at 2.000 s decodes at 2.0213 (shift +21.3 ms); captured from
    # 60 s, the click at 62.000 s decodes at 62.0000 (shift 0, first packet at
    # 59.9787 s). The old formula counted the 60 s a second time.
    pos = float(source.start_position_s or 0.0)
    return round(a - (b or 0.0) - pos + AAC_PRIMING / rate, 6)


def archive_shift(conn: sqlite3.Connection, root: Path, source: c.Source) -> float:
    """Cached per evening (meta `archive_shift`); 0 until the first segment exists."""
    known = db.get_meta(conn, "archive_shift") or {}
    if source.id in known:
        return float(known[source.id])
    has = conn.execute("SELECT 1 FROM segments WHERE source_id=? AND track='archive' LIMIT 1",
                       (source.id,)).fetchone()
    if not has:
        return 0.0
    try:
        d = measure_shift(conn, root, source)
    except Exception:  # noqa: BLE001  unreadable file or footage elsewhere: no correction, not kept
        return 0.0
    # review AS no. 2: inside a read snapshot (the edit gathers its data in one) the
    # cache is written through a connection of its own, never in the snapshot
    own = conn.in_transaction
    try:
        wc = db.connect(db.evening_path(root)) if own else conn
    except Exception:  # noqa: BLE001  not kept; the measured shift is still right
        return d
    try:
        with db.write(wc):
            known = db.get_meta(wc, "archive_shift") or {}
            known[source.id] = d
            db.set_meta(wc, "archive_shift", known)
    except Exception:  # noqa: BLE001  measured again next time
        pass
    finally:
        if own:
            wc.close()
    return d
