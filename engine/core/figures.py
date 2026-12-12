"""The evening's figures (card A13), from its own records only.

Used by the server (`State.figures`) and by `tools/figures.py --data <folder>`.
Times of clips are on the show clock; "per hour" means per hour of show time
(at speed 1 the same as the wall clock). On a playlist evening the first pass
of the list ends where its second pass starts.
"""
from __future__ import annotations

import sqlite3
import time

from engine.core import db
from engine.core import heartbeat as hb

GAP_S = 0.05  # a hole between two segments longer than this counts as lost capture


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 2)


def capture_losses(conn: sqlite3.Connection) -> tuple[float, int]:
    """(seconds of capture lost, missing segments) over every source and track.
    A missing segment is an index absent between the first and the last indexed;
    lost seconds are the holes in each source's archive between its segments."""
    missing = 0
    for r in conn.execute("SELECT source_id, track, MIN(idx) AS a, MAX(idx) AS b, COUNT(*) AS n "
                          "FROM segments GROUP BY source_id, track"):
        missing += int(r["b"] - r["a"] + 1 - r["n"]) + int(r["a"])
    lost = 0.0
    prev: dict[str, float] = {}
    for r in conn.execute("SELECT source_id, source_start, source_end FROM segments "
                          "WHERE track='archive' ORDER BY source_id, idx"):
        end = prev.get(r["source_id"])
        if end is not None and r["source_start"] - end > GAP_S:
            lost += r["source_start"] - end
        prev[r["source_id"]] = r["source_end"]
    return round(lost, 2), missing


def compute(conn: sqlite3.Connection, clips: list | None = None) -> dict:
    """Every figure of A13 as a dict (None where there is nothing to measure yet)."""
    from engine.queue import store
    clips = store.list_clips(conn) if clips is None else clips
    started = db.get_meta(conn, "started_epoch")
    speed = float(db.get_meta(conn, "speed", 1) or 1)
    end_epoch = db.get_meta(conn, "stopped_epoch") or time.time()
    wall_s = max(0.0, end_epoch - started) if started else 0.0
    show_s = wall_s * speed
    auto = [x for x in clips if x.moment_id]
    pl = db.get_meta(conn, "playlist")
    first_end = None
    if isinstance(pl, dict):
        second = [s["t"] for s in pl.get("starts", []) if s.get("pass", 1) >= 2]
        first_end = min(second) if second else None
    first_s = first_end if first_end is not None else show_s
    first = [x for x in auto if (x.end_t or 0) <= first_s]
    lats = [x.timings_s["latency"] for x in auto if "latency" in x.timings_s]
    work = [(x.end_t or 0, x.timings_s["total"]) for x in auto if "total" in x.timings_s]
    early = [w for t, w in work if t <= 600]
    late = [w for t, w in work if t >= show_s - 600] if show_s > 1200 else []
    lost_s, missing = capture_losses(conn)
    cost = None
    evening = db.get_meta(conn, "started_at")
    if evening:
        try:
            from engine.core import claude
            cost = claude.spent(evening)[0]
        except Exception:  # noqa: BLE001  a ledger that cannot be read: no cost figure
            cost = None
    restarts = {n: int(r.get("restarts") or 0) for n, r in hb.rows(conn).items()}
    hours = show_s / 3600
    return {
        "show_s": round(show_s, 1), "wall_s": round(wall_s, 1), "speed": speed,
        "clips": len(auto),
        "clips_per_hour": round(len(auto) / hours, 1) if hours > 0 else None,
        "first_pass_s": round(first_s, 1) if first_s else None,
        "clips_first_pass": len(first),
        "clips_per_hour_first_pass": round(len(first) / (first_s / 3600), 1) if first_s else None,
        "median_clip_latency_s": _pct(lats, 0.5), "p90_clip_latency_s": _pct(lats, 0.9),
        "capture_lost_s": lost_s, "missing_segments": missing,
        "work_per_clip_first_10min_s": round(sum(early) / len(early), 2) if early else None,
        "work_per_clip_last_10min_s": round(sum(late) / len(late), 2) if late else None,
        "claude_usd": None if cost is None else round(cost, 4),
        "claude_usd_per_hour": (round(cost / (wall_s / 3600), 4)
                                if cost is not None and wall_s > 0 else None),
        "claude_usd_per_clip": round(cost / len(auto), 4) if cost is not None and auto else None,
        "restarts": restarts,
    }
