"""Generated music for the sync tests: drums on a 120 BPM grid (repetitive on
purpose: false peaks one bar away), a bass line and random melody notes.
Different seeds give unrelated songs at the same tempo. Files go to
data/test-sources/ (ignored by git) and are made once.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from engine.capture.media import ffmpeg_bin
from engine.sync.core import SR, decode

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "test-sources"
GEN_SR = 48000
BEAT = 0.5  # 120 BPM


def song(seconds: float, seed: int, sr: int = GEN_SR) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    out = np.zeros(n + sr, dtype=np.float64)

    def add(at_s: float, sound: np.ndarray) -> None:
        i = int(at_s * sr)
        if i < n:
            out[i:i + len(sound)] += sound[: len(out) - i]

    def tone(freq: float, dur: float, decay: float, harmonics: int = 3) -> np.ndarray:
        t = np.arange(int(dur * sr)) / sr
        s = sum(np.sin(2 * np.pi * freq * (h + 1) * t) / (h + 1) for h in range(harmonics))
        return s * np.exp(-t / decay)

    def noise(dur: float, decay: float, hp: bool) -> np.ndarray:
        x = rng.standard_normal(int(dur * sr))
        if hp:
            x = np.diff(x, prepend=0.0)
        return x * np.exp(-np.arange(len(x)) / sr / decay)

    scale = 220.0 * 2 ** (np.array([0, 2, 3, 5, 7, 8, 10, 12, 14, 15]) / 12)
    for b in range(int(seconds / BEAT)):
        t = b * BEAT
        add(t, 0.9 * rng.uniform(0.6, 1.0) * tone(55, 0.25, 0.06, 1))  # kick
        if b % 2 == 1 and rng.random() < 0.9:
            add(t, 0.35 * rng.uniform(0.6, 1.0) * noise(0.15, 0.04, False))  # snare
        for h in (0, 0.25):
            if rng.random() < 0.6:
                add(t + h, 0.12 * noise(0.05, 0.01, True))  # hi-hat
        if b % 4 == 0:
            add(t, 0.3 * tone(scale[rng.integers(0, 5)] / 4, 1.9, 0.8, 2))  # bass
        for q in range(4):
            if rng.random() < 0.35:  # melody, off the grid by a few ms
                at = t + q * BEAT / 4 + rng.normal(0, 0.004)
                add(max(at, 0), 0.25 * rng.uniform(0.3, 1.0)
                    * tone(scale[rng.integers(0, len(scale))], rng.uniform(0.1, 0.6), 0.15))
    out = out[:n]
    return (0.5 * out / np.max(np.abs(out))).astype(np.float32)


def wav(name: str, seconds: float, seed: int) -> Path:
    path = SOURCES / name
    if not path.exists():
        SOURCES.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("tmp-" + name)
        sf.write(str(tmp), song(seconds, seed), GEN_SR, subtype="PCM_16", format="WAV")
        tmp.rename(path)
    return path


def encode(src: Path, name: str, args: list[str]) -> Path:
    """Re-encode `src` (e.g. AAC at another bit rate, shifted with -ss or adelay)."""
    path = SOURCES / name
    if not path.exists():
        tmp = path.with_name("tmp-" + name)
        subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                        *args, str(tmp)], check=True, timeout=300)
        tmp.rename(path)
    return path


def analysis_sound(path: Path) -> np.ndarray:
    """As the capture would hear it: 16 kHz mono."""
    return decode(path)


__all__ = ["song", "wav", "encode", "analysis_sound", "SR"]
