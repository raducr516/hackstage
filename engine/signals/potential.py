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


def music_parts(raw: dict, cfg: dict) -> dict[str, float]:
    """Block A8U: the music's parts of the curve from one second's raw change
    values (`rise_db`, `onset_ratio`, `bright_db`, `above_usual_db`; None = not
    known yet). What any concert recording has: no audience needed."""
    m = cfg.get("music", {})

    def val(k):
        v = raw.get(k)
        return None if v is None else float(v)
    out = {"rise": 0.0, "onset": 0.0, "bright": 0.0}
    rise, onset, bright, above = (val(k) for k in ("rise_db", "onset_ratio", "bright_db",
                                                   "above_usual_db"))
    if rise is not None and (above is None or above >= -m.get("under_usual_db", 1.0)):
        out["rise"] = min(m.get("rise_max", 8.0),
                          max(0.0, (rise - m.get("rise_from_db", 2.0)) / m.get("rise_db_per_unit", 2.0)))
    if rise is not None and rise < -m.get("fall_db", 3.0):
        return out  # the sound falls (a pause, the end of a song): nothing enters
    if onset is not None:
        out["onset"] = min(m.get("onset_max", 3.0), max(0.0, (onset - 1.0) / m.get("onset_per_unit", 0.15)))
    if bright is not None:
        out["bright"] = min(m.get("bright_max", 1.0),
                            max(0.0, (bright - m.get("bright_from_db", 2.0)) / m.get("bright_db_per_unit", 2.0)))
    return out
