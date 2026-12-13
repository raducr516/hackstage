"""Sync process: `python -m engine.sync <watch|status|align|pair> ...`.

  watch                 measure offsets during the evening (the capture starts it)
  status                offset, confidence and state of every source
  align <file>          where a given file sounds in the reference's archive
  pair <ref> <file>...  offsets of whole files against the first (no evening needed)
The data directory is GREFFIER_DATA (default data/evening).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from engine.capture.evening import Evening
from engine.sync import core
from engine.sync.live import SyncWatcher, align_file


def pair(paths: list[str], max_lag_s: float | None, window_s: float | None) -> dict:
    """Offsets of every file against the first (whole files, or windows of
    `window_s` along the first file to see the drift), plus pairwise closure."""
    t0 = time.monotonic()
    sounds = [core.decode(p) for p in paths]
    envs = [core.onset_envelope(s) for s in sounds]
    out = {"files": paths, "against_first": [], "pairs": [], "windows": []}
    for i in range(1, len(paths)):
        m = core.match(envs[0], envs[i], None if max_lag_s is None else -max_lag_s, max_lag_s)
        out["against_first"].append({"file": paths[i], "offset_s": round(m.lag_s, 4),
                                     "confidence": m.confidence})
    for i in range(1, len(paths)):
        for j in range(i + 1, len(paths)):
            m = core.match(envs[i], envs[j], None if max_lag_s is None else -max_lag_s, max_lag_s)
            out["pairs"].append({"a": i, "b": j, "offset_s": round(m.lag_s, 4),
                                 "confidence": m.confidence})
    if window_s:
        w = int(window_s * core.RATE)
        for i in range(1, len(paths)):
            for start in range(0, len(envs[i]) - w + 1, w):
                m = core.match(envs[0], envs[i][start:start + w], inside=True)
                if m:
                    out["windows"].append({"file": i, "at_s": start / core.RATE,
                                           "offset_s": round(m.lag_s - start / core.RATE, 4),
                                           "confidence": m.confidence})
    out["seconds"] = round(time.monotonic() - t0, 2)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.sync")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("watch")
    sub.add_parser("status")
    al = sub.add_parser("align")
    al.add_argument("file")
    pr = sub.add_parser("pair")
    pr.add_argument("files", nargs="+")
    pr.add_argument("--max-lag", type=float)
    pr.add_argument("--window", type=float)
    args = ap.parse_args(argv)

    if args.cmd == "pair":
        print(json.dumps(pair(args.files, args.max_lag, args.window), ensure_ascii=False, indent=1))
        return 0
    ev = Evening()
    if args.cmd == "watch":
        try:
            w = SyncWatcher(ev)
            from engine.core import warm  # A15: waits with the others for the capture
            warm.hold(ev, "sync")
            print(json.dumps(w.run(), ensure_ascii=False))
            from engine.core import heartbeat
            heartbeat.done(ev.conn, "sync")
        finally:  # review A3, no. 2: no stale pid for the next evening to signal
            ev.clear_sync_pid(os.getpid())
        return 0
    if args.cmd == "status":
        for s in ev.sources():
            role = " (referința)" if s.sync_reference else ""
            print(f"{s.id}{role}: decalaj {s.offset_s:+.3f} s, încredere {s.sync_confidence:g}, "
                  f"{getattr(s.sync_state, 'value', s.sync_state)}")
        return 0
    if args.cmd == "align":
        out = align_file(ev, args.file)
        if out is None:
            print("Nu există o sursă de referință cu sunet în seara curentă.", file=sys.stderr)
            return 2
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out["found"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
