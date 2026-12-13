"""Sound process: `python -m engine.signals <watch|file> ...`.

  watch          the live process (the capture starts it; GREFFIER_AUDIO=0 leaves it out)
  file MEDIA     audio signals, beats and journal lines of one file, as JSON
The data directory is GREFFIER_DATA (default data/evening).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from engine.capture.evening import Evening, resolve_uri


def analyse_file(path, piece_s: float = 2.0, classify=None, track_beats=None,
                 use_models: bool = True) -> dict:
    """The live analyzer fed with `piece_s` pieces of a whole file (or of 16 kHz
    samples), as the capture
    would give them. Returns signals, beats, windows, journal lines and timings."""
    import time

    import numpy as np

    from engine.signals import analyze as an
    from engine.sync.core import SR, decode
    if use_models:
        from engine.signals import models
        classify = classify or models.ast()
        track_beats = track_beats or models.beats()
    x = np.asarray(path, np.float32) if isinstance(path, np.ndarray) else decode(path)
    a = an.AudioAnalyzer(classify, track_beats)
    out = {"beats": [], "windows": [], "journal": [], "drops": [], "slow": {}, "fast": {},
           "piece_s": [], "duration_s": len(x) / SR}
    step = int(piece_s * SR)
    for i in range(0, len(x) + step, step):
        t = time.perf_counter()
        up = a.feed(i / SR, x[i:i + step]) if i < len(x) else a.finish()
        out["piece_s"].append(time.perf_counter() - t)
        out["beats"] += up.beats
        out["windows"] += up.windows
        out["drops"] += up.drops
        out["journal"] += [{**j, "ready_t": min((i + step) / SR, len(x) / SR)} for j in up.journal]
        for key, t0, data in (("slow", up.slow_t0, up.slow), ("fast", up.fast_t0, up.fast)):
            for k, v in data.items():
                out[key].setdefault(k, []).extend(v)
            if t0 is not None:
                out.setdefault(key + "_t0", t0)
    out["usual_levels"] = a.usual_levels()
    out["piece_s"] = [round(v, 4) for v in out["piece_s"]]
    out["beats_whole"] = None
    if track_beats is not None:
        b, d = track_beats(x)
        out["beats_whole"] = [float(v) for v in b]
        out["downbeats_whole"] = [float(v) for v in d]
    out["audio"] = np.asarray(x)  # for the caller; not JSON
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.signals")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("watch")
    f = sub.add_parser("file")
    f.add_argument("media")
    args = ap.parse_args(argv)
    if args.cmd == "watch":
        from engine.signals.live import AudioWatcher
        ev = Evening()
        try:
            w = AudioWatcher(ev)
            from engine.core import warm  # A15: the sound models ready before the first frame

            def _load():
                from engine.signals import models
                w.classify = w.classify or models.ast()
                w.track_beats = w.track_beats or models.beats()
            warm.hold(ev, "audio", _load)
            w.run()
            from engine.core import heartbeat
            heartbeat.done(ev.conn, "audio")
        finally:  # no stale pid for the next evening to signal
            ev.clear_worker_pid("audio", os.getpid())
        return 0
    if args.cmd == "file":
        out = analyse_file(resolve_uri(args.media))
        out.pop("audio")
        json.dump({k: out[k] for k in ("duration_s", "beats", "windows", "journal", "drops",
                                       "usual_levels")}, sys.stdout, ensure_ascii=False, indent=1)
        print()
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
