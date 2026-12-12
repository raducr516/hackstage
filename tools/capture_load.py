"""Measure the CPU load of the capture: N sources at a given speed.

  .venv/bin/python -m tools.capture_load <video> [--sources 3] [--speed 1] [--seconds 30]
  .venv/bin/python -m tools.capture_load --preset presets/<p>.json [--speed 1]

Starts an evening in data/load/ (positions 0, 120, 240... s into the file),
samples `ps` once a second for the ffmpeg processes and the indexer, and
prints the mean and peak in "% of one core" and as share of the whole machine.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cpu_of(pids: list[int]) -> float:
    if not pids:
        return 0.0
    out = subprocess.run(["ps", "-o", "%cpu=", "-p", ",".join(map(str, pids))],
                         capture_output=True, text=True).stdout
    return sum(float(x) for x in out.split())


def children(pid: int) -> list[int]:
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
    return [int(x) for x in out.split()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?")
    ap.add_argument("--preset")
    ap.add_argument("--sources", type=int, default=3)
    ap.add_argument("--speed", type=float)
    ap.add_argument("--seconds", type=float, default=30)
    a = ap.parse_args()

    os.environ["GREFFIER_DATA"] = str(ROOT / "data" / "load")
    from engine.capture.evening import Evening

    if a.preset:
        preset = Path(a.preset)
    else:
        preset = ROOT / "data" / "load-preset.json"
        preset.parent.mkdir(exist_ok=True)
        preset.write_text(json.dumps({"name": "sarcină", "sources": [
            {"id": f"s{i + 1}", "uri": str(Path(a.video).resolve()), "start_position_s": 120 * i}
            for i in range(a.sources)]}))
    ev = Evening()
    sources = ev.start(preset, a.speed or 1)
    stop = threading.Event()
    watcher = threading.Thread(target=lambda: ev_watch(stop), daemon=True)
    watcher.start()
    samples = []
    t0 = time.monotonic()
    try:
        time.sleep(2)  # skip start-up
        while time.monotonic() - t0 < a.seconds:
            ff = [c for p in ev.running_pids().values() for c in children(p)]
            samples.append(cpu_of(ff) + cpu_of([os.getpid()]))
            time.sleep(1)
    finally:
        stop.set()
        ev.stop()
    from engine.capture import indexer
    for s in ev.sources():
        cov = {t: indexer.coverage(ev.conn, s.id, t) for t in ("proxy", "audio")}
        holes = max([b - x for t in cov for x, b in indexer.gaps(ev.conn, s.id, t)] or [0])
        print(f"{s.id}: {s.capture_state}, copie mică {cov['proxy']:.1f} s, "
              f"sunet {cov['audio']:.1f} s, cel mai mare gol {holes:.3f} s")
    ncpu = os.cpu_count() or 1
    n = sum(1 for s in sources if s.capture_state == "running")
    mean, peak = sum(samples) / len(samples), max(samples)
    print(f"{n} surse la x{a.speed or 1:g}, {len(samples)} probe: medie {mean:.0f}% "
          f"dintr-un nucleu (vârf {peak:.0f}%), adică {mean / ncpu:.1f}% din cele {ncpu} nuclee")
    return 0


def ev_watch(stop: threading.Event) -> None:
    from engine.capture.evening import Evening
    ev = Evening()
    while not stop.is_set():
        ev.index_once()
        time.sleep(0.5)


if __name__ == "__main__":
    sys.exit(main())
