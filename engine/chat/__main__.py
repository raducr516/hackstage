"""The chat worker: `python -m engine.chat run <request id>` (card A11).

The server writes the request with a `working` reply and starts this process; it
understands the request (rules, then Claude), does the operation and writes the
final reply (`done` or `failed`). The data directory is GREFFIER_DATA.
"""
from __future__ import annotations

import signal
import sys
import time

from engine.capture.evening import Evening
from engine.chat import ops, rules
from engine.chat import store as chat_store
from engine.core import db


def describe_op(op: dict) -> str:
    keys = [k for k in op if k != "op"]
    return op["op"] + (" " + ", ".join(f"{k}={op[k]}" for k in keys) if keys else "")


def run(ev: Evening, rid: str) -> int:
    from engine.render.text import styles
    conn = ev.conn
    req = chat_store.get_request(conn, rid)
    if req is None:
        print(f"Cererea {rid} nu există.", file=sys.stderr)
        return 2
    t0 = time.monotonic()
    known_styles = sorted(styles())
    clip = ops.target_clip(conn, req.clip_id, req.moment_id)
    op = rules.parse(req.text, known_styles)
    how = "reguli"
    said = ""
    if op is None:
        from engine.chat import understand
        op, said, info = understand.ask(ev, req.text, clip, known_styles, ref=rid)
        how = "Claude" + (f", {info['cost_usd']:.3f} $, {info['seconds']:.1f} s".replace(".", ",") if info else "")
        if op is None:
            why = said or "cererea nu se potrivește cu nicio operație"
            with db.write(conn):
                ev.journal(f"Chat {rid}: „{req.text}” nu a fost înțeleasă ({why}).")
                chat_store.reply(conn, rid, f"Nu am înțeles cererea. {rules.HELP}", "none", None, "failed")
            return 0
    with db.write(conn):
        ev.journal(f"Chat {rid}: „{req.text}”"
                   + (f" (pentru {clip.id})" if clip is not None and op["op"] in ("recut", "style") else "")
                   + f" → {describe_op(op)} ({how}).")
    prefix = f"Am înțeles: {said} " if said and how.startswith("Claude") else ""
    try:
        if op["op"] in ("recut", "style"):
            if clip is None:
                raise ops.CannotDo("Nu e niciun clip al unei faze în coadă pe care să-l schimb.")
            if op["op"] == "style":
                text, cid = ops.restyle(ev, clip, str(op.get("style_id", "")).lower(), rid)
                action = "restyle"
            else:
                text, cid = ops.recut(ev, clip, op, rid)
                action = "recut"
        elif op["op"] == "standing":
            text, cid, action = ops.standing(ev, op, rid), None, "none"
        elif op["op"] == "find":
            text, cid = ops.find(ev, op.get("what", "loudest"), rid)
            action = "none"
        else:
            raise ops.CannotDo(f"Nu am înțeles cererea. {rules.HELP}")
    except ops.CannotDo as exc:
        with db.write(conn):
            ev.journal(f"Chat {rid}: nu se poate: {exc}"[:500])
            chat_store.reply(conn, rid, prefix + str(exc), "none", None, "failed")
        return 0
    except BaseException as exc:  # noqa: BLE001  any failure: said, the clip unchanged
        why = f"{type(exc).__name__}: {exc}" if isinstance(exc, Exception) else "lucrul a fost întrerupt"
        with db.write(conn):
            ev.journal(f"Chat {rid}: nu a ieșit ({why})."[:500])
            chat_store.reply(conn, rid, f"Nu a ieșit: {why}. Clipul a rămas cum era.", "none", None, "failed")
        if not isinstance(exc, Exception):
            raise
        return 2
    chat_store.reply(conn, rid, prefix + text, action, cid, "done")
    print(f"{rid}: {action} {cid} în {time.monotonic() - t0:.1f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] != "run":
        print("folosire: python -m engine.chat run <id cerere>", file=sys.stderr)
        return 2

    def _stop(*_):  # a SIGTERM ends the request "failed", never "working"
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, _stop)
    return run(Evening(), argv[1])


if __name__ == "__main__":
    sys.exit(main())
