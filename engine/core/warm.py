"""The held start of an evening (card A15, step 2: the models loaded before the first frame).

`Evening.start(..., hold=True)` writes everything an evening needs except the
capture, sets the meta `hold`, and spawns the workers. Each worker calls
`hold(ev, name, load)` before its loop: it loads its models, writes
`warm_<name>` (seconds it took) and beats while it waits. The supervisor waits
until every worker it spawned is warm (or a time limit), then
`Evening.release()` starts the capture: the first frame finds the models ready.
Without `hold` in the meta, `hold()` returns at once (every older path).
"""
from __future__ import annotations

import time

from engine.core import db
from engine.core import heartbeat as hb

POLL_S = 0.1


def held(conn) -> bool:
    return bool(db.get_meta(conn, "hold", False))


def hold(ev, name: str, load=None) -> float | None:
    """Load the models (if the evening is held), say so, wait for the capture.
    Returns the load time, or None when the evening was not held."""
    if not held(ev.conn):
        return None
    t0 = time.monotonic()
    if load is not None:
        try:
            load()
        except Exception as exc:  # noqa: BLE001  the worker's own path reports it later
            print(f"{name}: încărcarea modelelor: {exc}", flush=True)
    took = round(time.monotonic() - t0, 2)
    with db.write(ev.conn):
        db.set_meta(ev.conn, f"warm_{name}", took)
    while held(ev.conn):
        hb.beat(ev.conn, name, message=f"gata în {took:g} s; așteaptă pornirea capturii")
        time.sleep(POLL_S)
    return took


def ready(conn, names: list[str]) -> list[str]:
    """The workers in `names` that are warm."""
    return [n for n in names if db.get_meta(conn, f"warm_{n}") is not None]
