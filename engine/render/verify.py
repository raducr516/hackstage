"""The check a clip must pass before it enters the queue (card A2, step 5).

Video and sound present, 1080 x 1920, duration within one output frame
(1/30 s) of the request for both streams, and the first second not black.
Returns the problems in Romanian; an empty list means the clip passes.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from engine.capture.media import ffmpeg_bin, ffprobe_bin

# a frame is black when almost all its pixels are dark (like ffmpeg's blackdetect:
# pixel threshold 0.10 of the range, picture ratio 0.98)
DARK_LEVEL = 16 + 0.10 * 219
DARK_SHARE = 0.98


def _probe(path: Path) -> dict:
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-count_packets", "-show_streams", "-show_format",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout)


def first_second_black(path: Path, fps: int = 30) -> bool:
    w, h = 36, 64
    raw = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
         "-t", "1", "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
        capture_output=True, timeout=60, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8)
    n = frames.size // (w * h)
    if n == 0:
        return True
    frames = frames[: n * w * h].reshape(n, w * h)
    dark = (frames < DARK_LEVEL).mean(axis=1) >= DARK_SHARE
    return bool(dark.all())


GAP_DB = -80.0      # a 20 ms window this quiet is a hole, not music (a hall is never this quiet)
GAP_MIN_S = 0.1     # card A8: the sound has no gaps; a hole this long fails the clip
EDGE_S = 0.1        # the 80 ms fades at both ends are not holes


def sound_gaps(path: Path, rate: int = 16000) -> list[tuple[float, float]]:
    """Stretches of (near) digital silence of at least GAP_MIN_S inside the clip:
    what `apad` puts where the archive had no sound."""
    raw = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(path),
         "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
        capture_output=True, timeout=60, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    win = rate // 50
    n = len(x) // win
    if n == 0:
        return [(0.0, 0.0)]
    rms = np.sqrt((x[: n * win].reshape(n, win).astype(float) ** 2).mean(axis=1) + 1e-20)
    quiet = 20 * np.log10(rms) < GAP_DB
    gaps, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            a, b = i * win / rate, j * win / rate
            a2, b2 = max(a, EDGE_S), min(b, n * win / rate - EDGE_S)
            if b2 - a2 >= GAP_MIN_S - 1e-9:
                gaps.append((round(a, 3), round(b, 3)))
            i = j
        else:
            i += 1
    return gaps


def check_clip(path: Path, duration_s: float, width: int, height: int, fps: int,
               check_first_second: bool = True, check_sound_gaps: bool = False) -> list[str]:
    if not path.is_file() or path.stat().st_size == 0:
        return ["fișierul lipsește"]
    try:
        info = _probe(path)
    except RuntimeError as exc:
        return [f"fișierul nu se poate citi ({exc})"]
    streams = info.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    problems = []
    frame = 1.0 / fps
    if not video:
        problems.append("nu are imagine")
    else:
        v = video[0]
        if (v.get("width"), v.get("height")) != (width, height):
            problems.append(f"are {v.get('width')} × {v.get('height')}, nu {width} × {height}")
        n = int(v.get("nb_read_packets") or 0)
        if abs(n / fps - duration_s) > frame + 1e-6:
            problems.append(f"imaginea are {n} cadre ({n / fps:.3f} s), "
                            f"nu {duration_s:.3f} s")
    if not audio:
        problems.append("nu are sunet")
    else:
        a_dur = float(audio[0].get("duration") or 0)
        # A12: AAC comes in 1024-sample frames (21.3 ms at 48 kHz), more than one frame
        # of a 60 fps picture; the sound may end up to one of them early
        rate = float(audio[0].get("sample_rate") or 48000)
        if abs(a_dur - duration_s) > max(frame, 1024 / rate) + 1e-6:
            problems.append(f"sunetul are {a_dur:.3f} s, nu {duration_s:.3f} s")
    if check_first_second and video and first_second_black(path, fps):
        problems.append("prima secundă e neagră")
    if check_sound_gaps and audio:
        gaps = sound_gaps(path)
        if gaps:
            a0, b0 = gaps[0]
            problems.append(f"sunetul are {len(gaps)} goluri (primul {a0:.2f}–{b0:.2f} s)")
    return problems
