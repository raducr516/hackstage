"""Two numeric checks on the clip's sound, no model.

- the clip begins before the music: the first second is far below the clip's own level;
- the sound is clipped (many samples at full scale) or near silent.
"""
from __future__ import annotations

import subprocess
from typing import Any

import numpy as np

from engine.capture.media import ffmpeg_bin

RATE = 48000


def read_audio(path: str, timeout_s: float = 30.0) -> np.ndarray:
    """The clip's sound as float32, shape (samples, channels); empty if none."""
    out = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", path, "-vn", "-ac", "2",
                          "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, timeout=max(0.1, timeout_s))
    if out.returncode != 0:
        raise RuntimeError(out.stderr.decode(errors="replace")[-200:])
    return np.frombuffer(out.stdout, dtype=np.float32).reshape(-1, 2)


def check_sound(x: np.ndarray, cfg: dict[str, Any]) -> dict[str, Any]:
    """Defect codes and the figures behind them, for one clip's samples."""
    sc = cfg["sound"]
    win = max(1, int(RATE * float(sc["window_s"])))
    res: dict[str, Any] = {"defects": []}
    if x.size == 0:
        res["defects"].append("silent")
        res["level_db"] = None
        return res
    mono = x.mean(axis=1)
    n = len(mono) // win
    rms = np.sqrt(np.mean(mono[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    level = float(np.median(db)) if n else -120.0
    first = max(1, int(float(sc["start_s"]) / float(sc["window_s"])))
    start = float(20 * np.log10(np.sqrt(np.mean(rms[:first] ** 2)) + 1e-9)) if n else -120.0
    clipped = float(np.mean(np.abs(x) >= float(sc["clipped_level"])))
    overall = float(20 * np.log10(np.sqrt(np.mean(mono ** 2)) + 1e-9))
    res.update(level_db=round(level, 1), start_db=round(start, 1),
               overall_dbfs=round(overall, 1), clipped_fraction=round(clipped, 5))
    if overall < float(sc["silent_dbfs"]):
        res["defects"].append("silent")
    elif start < level - float(sc["start_below_db"]):
        res["defects"].append("starts_before_music")
    if clipped > float(sc["clipped_fraction"]):
        res["defects"].append("clipped")
    return res
