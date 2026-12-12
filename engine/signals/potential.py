"""The viral-potential curve (card A5, step 7): 2 values per second on the show
clock, a weighted sum of the deviations, squashed to 0..1. The weights live in
config/potential.json, not in code.

Parts (each >= 0): `crowd` (hall index, deviations above its usual level),
`level` (level of the sound, deviations above usual), `crowd_motion` (motion
above the shot's usual on sources whose current shot is a crowd shot, A4),
`flash` (largest flash of any source, 0..1, times `flash_scale`), `drop`
(`drop_value` for `drop_hold_s` after a drop).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "config" / "potential.json"
DT = 0.5


def load_config(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))


def combine(parts: dict[str, float], cfg: dict) -> float:
    s = 0.0
    for k, w in cfg["weights"].items():
        x = parts.get(k, 0.0)
        if k == "flash":
            x *= cfg.get("flash_scale", 1.0)
        s += w * max(0.0, x)
    return round(1.0 - math.exp(-s / cfg.get("scale", 4.0)), 4)
