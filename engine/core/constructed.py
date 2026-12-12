"""Constructed cases for footage that lacks them (cards A4-A6): a hall peak
reported by the classifier and a synthetic strobe on the picture. They are
named in the preset as data, `"constructed": {"hall": [A, B], "strobe": [A, B]}`
(seconds of source time), so a measured evening runs through exactly the same
processes as a real one. A real evening's preset has no `constructed`.

- hall: the real AST runs; cheering is reported at 0.6 for every 5 s window
  that ends inside (A + 1, B + 5], as `tools/measure_audio.py --peak` does;
- strobe: every third analysis frame (4 per second) between A and B is lit
  almost white, as `tools/measure_shots.py --strobe` does.
"""
from __future__ import annotations

import numpy as np

HALL_CHEER = 0.6


def spans(preset: dict | None) -> dict[str, tuple[float, float]]:
    out = {}
    for k, v in ((preset or {}).get("constructed") or {}).items():
        if k in ("hall", "strobe") and isinstance(v, (list, tuple)) and len(v) == 2:
            out[k] = (float(v[0]), float(v[1]))
    return out


class HallClassifier:
    """The real classifier, except that cheering is reported over the span. The
    analyzer asks one window per second, in order, the first ending at 5 s."""

    def __init__(self, real, span: tuple[float, float], window_s: float, first_end: float):
        self.real, self.span, self.window_s, self.next_end = real, span, window_s, first_end

    def __call__(self, windows):
        out = self.real(windows)
        ends = self.next_end + np.arange(len(windows))
        self.next_end += len(windows)
        a, b = self.span
        hit = (ends >= a + 1) & (ends <= b + self.window_s)
        out["cheer"] = np.where(hit, HALL_CHEER, out["cheer"])
        return out


def strobe(times: np.ndarray, frames: np.ndarray, span: tuple[float, float]) -> np.ndarray:
    k = np.rint(times * 4).astype(int)
    hit = (times >= span[0]) & (times < span[1]) & (k % 3 == 0)
    if not hit.any():
        return frames
    frames = frames.copy()
    frames[hit] = (frames[hit] * 0.25 + 255 * 0.75).astype(np.uint8)
    return frames
