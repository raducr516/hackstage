"""Capture process: `python -m engine.capture <start|watch|stop|status> ...`.

  start <preset> [--speed 4]   start the evening and index until it ends
  start <preset> --detach      start ffmpeg only; run `watch` separately
  watch                        (re)attach the indexer to a running evening
  stop                         stop every source cleanly
  status                       list the sources and what is indexed
The data directory is GREFFIER_DATA (default data/evening).
"""
from __future__ import annotations

import argparse
import signal
import sys

from engine.capture import indexer
from engine.capture.evening import Evening


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.capture")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("start")
    st.add_argument("preset")
    st.add_argument("--speed", type=float)
    st.add_argument("--detach", action="store_true")
    sub.add_parser("watch")
    sub.add_parser("stop")
    sub.add_parser("status")
    args = ap.parse_args(argv)

    ev = Evening()
    if args.cmd == "start":
        try:
            sources = ev.start(args.preset, args.speed)
        except (RuntimeError, ValueError) as exc:
            print(f"Seara nu a pornit: {exc}", file=sys.stderr)
            return 2
        for s in sources:
            print(f"{s.id}: {s.capture_state} {s.message}".rstrip())
        if args.detach:
            return 0
    if args.cmd in ("start", "watch"):
        def _stop(*_):
            ev.stop()
            sys.exit(0)
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        ev.watch()
        from engine.core import heartbeat
        heartbeat.done(ev.conn, "capture")
        return 0
    if args.cmd == "stop":
        ev.stop()
        return 0
    if args.cmd == "status":
        print(f"ceasul serii: {ev.now_t():.1f} s, viteza x{ev.speed():g}")
        for s in ev.sources():
            cov = {t: indexer.coverage(ev.conn, s.id, t) for t in ("archive", "proxy", "audio")}
            print(f"{s.id} [{s.capture_state}] {s.name}: arhivă {cov['archive']:.1f} s, "
                  f"copie mică {cov['proxy']:.1f} s, sunet {cov['audio']:.1f} s; "
                  f"{s.proxy_url or ''} {s.message}".rstrip())
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
