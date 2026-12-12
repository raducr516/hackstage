"""Brain process: `python -m engine.moments watch` (the capture starts it;
GREFFIER_BRAIN=0 leaves it out). The data directory is GREFFIER_DATA."""
from __future__ import annotations

import argparse


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.moments")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("watch")
    args = ap.parse_args(argv)
    if args.cmd == "watch":
        from engine.moments.live import main_watch
        main_watch()
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
