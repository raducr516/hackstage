"""What the judge's calls cost, counted against the project's cap (decision D3).

With the evening's database, every call is a row of `editor_calls` (the table
the Redactor's cost is summed from), with `made_by = 'judge'` and a negative
`n`, so the Redactor's numbering (MAX(n)) and its call count stay untouched
while the cap (60 $ in total, 6 $ per hour, engine/moments/editor.py) covers
both. Without a database (the tools), calls go to data/judge/ledger.jsonl.
GREFIER_JUDGE_MAX_REQUESTS caps the number of requests in that file.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from .config import ROOT

_LOCK = threading.Lock()


def ledger_path() -> Path:
    return Path(os.environ.get("GREFIER_JUDGE_LEDGER", ROOT / "data" / "judge" / "ledger.jsonl"))


def _file_rows() -> list[dict[str, Any]]:
    p = ledger_path()
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def spent(conn=None) -> tuple[float, float, int]:
    """(total $, last hour $, requests) on the ledger in use."""
    if conn is not None:
        from engine.moments.live import spent as evening_spent

        total, hour = evening_spent(conn)
        n = conn.execute("SELECT COUNT(*) FROM editor_calls WHERE made_by='judge'").fetchone()[0]
        return total, hour, int(n)
    rows = _file_rows()
    now = time.time()
    total = sum(r.get("cost_usd", 0.0) for r in rows)
    hour = sum(r.get("cost_usd", 0.0) for r in rows if r.get("epoch", 0) > now - 3600)
    return total, hour, len(rows)


def over_cap(conn=None) -> str:
    """'' when a call is allowed, else the Romanian reason."""
    from engine.moments import editor

    total, hour, n = spent(conn)
    if total >= editor.CAP_TOTAL_USD:
        return f"plafonul total de {editor.CAP_TOTAL_USD:.0f} $ e atins"
    if hour >= editor.CAP_HOUR_USD:
        return f"plafonul de {editor.CAP_HOUR_USD:.0f} $ pe oră e atins"
    cap_n = os.environ.get("GREFIER_JUDGE_MAX_REQUESTS")
    if conn is None and cap_n and n >= int(cap_n):
        return f"s-au făcut deja {n} cereri (limita {cap_n})"
    return ""


def record(conn, usage: dict[str, int], cost: float, latency: float, ok: bool, note: str) -> None:
    """One row per request sent (answered or not). Never raises."""
    try:
        with _LOCK:
            if conn is not None:
                from engine.core import db

                with db.write(conn):
                    n = conn.execute("SELECT COALESCE(MIN(n), 0) FROM editor_calls").fetchone()[0]
                    conn.execute(
                        "INSERT INTO editor_calls(n, mode, made_by, t, created_epoch, input_tokens, "
                        "output_tokens, cache_read, cache_write, cost_usd, latency_s, ok, note) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (min(n, 0) - 1, "live", "judge", 0.0, time.time(),
                         usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                         usage.get("cache_read_input_tokens", 0),
                         usage.get("cache_creation_input_tokens", 0), cost, latency, int(ok),
                         "ultimul cuvânt: " + note))
                return
            p = ledger_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"epoch": time.time(), "cost_usd": cost, "latency_s": round(latency, 2),
                                    "ok": ok, "note": note, **usage}, ensure_ascii=False) + "\n")
    except Exception:
        pass
