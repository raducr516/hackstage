"""Shots process: `python -m engine.shots <watch|file> ...`.

  watch          the live process (the capture starts it; GREFFIER_SHOTS=0 leaves it out)
  file VIDEO     shots and angles of one video file, printed as JSON
The data directory is GREFFIER_DATA (default data/evening).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from engine.capture.evening import Evening, resolve_uri


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.shots")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("watch")
    f = sub.add_parser("file")
    f.add_argument("video")
    args = ap.parse_args(argv)
    if args.cmd == "watch":
        from engine.shots.live import ShotsWatcher
        ev = Evening()
        try:
            w = ShotsWatcher(ev)
            from engine.core import warm  # A15: the image model ready before the first frame
            warm.hold(ev, "shots", w._ensure_model)
            w.run()
            from engine.core import heartbeat
            heartbeat.done(ev.conn, "shots")
        finally:  # no stale pid for the next evening to signal
            ev.clear_worker_pid("shots", os.getpid())
        return 0
    if args.cmd == "file":
        from engine.shots import analyze as an
        from engine.shots.frames import read_frames
        from engine.shots.model import encoder
        enc = encoder()
        sa = an.ShotAnalyzer(embed=enc.images, classes=an.class_embeddings(enc))
        shots = []
        for times, frames in read_frames(resolve_uri(args.video)):
            shots += sa.feed(times, frames).closed
        shots += sa.finish().closed
        json.dump([{"start": round(s.start, 3), "end": round(s.end, 3), "angle": s.angle,
                    "confidence": round(s.confidence, 3)} for s in shots], sys.stdout, indent=1)
        print()
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
