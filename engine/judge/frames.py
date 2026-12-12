"""Which frames to look at, and cutting them out of the rendered clip."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from engine.capture.media import ffmpeg_bin, ffprobe_bin

FPS = 30


def frame_times(start: float, end: float, cfg: dict[str, Any]) -> list[float]:
    """Clip times to look at inside one cut, away from its edges: the middle
    first, then (long cuts only) points spread from the cut's start to its end.

    AC: a long close-up can lose the face for half its length (a performer who
    leans out of a held frame); with `frame_every_s` the extra points cover the
    whole cut about that often (up to `max_frames_per_cut` in all), instead of
    only its middle third."""
    length = end - start
    margin = min(float(cfg["edge_margin_s"]), length / 4)
    lo, hi = start + margin, end - margin
    mid = start + length / 2
    times = [mid]
    per_cut = int(cfg["max_frames_per_cut"])
    if length >= float(cfg["long_cut_s"]) and per_cut > 1:
        every = float(cfg.get("frame_every_s") or 0.0)
        if every > 0:
            n = max(2, min(per_cut - 1, 1 + int((hi - lo) / every + 1e-9)))
            grid = [lo + i * (hi - lo) / (n - 1) for i in range(n)]
            times += [t for t in grid if abs(t - mid) > every / 2][: per_cut - 1]
        else:
            extra = [start + length / 3, start + 2 * length / 3]
            times += extra[: per_cut - 1]
    return [min(hi, max(lo, t)) for t in times]


def clip_rate(clip) -> float:
    """The clip's own frame rate (A10: clips keep their sources' rate, e.g. 24000/1001)."""
    try:
        out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", str(clip)],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        a, b = out.split("/")
        return float(a) / float(b)
    except Exception:  # noqa: BLE001
        return float(FPS)


def extract(clip: str, times: list[float], width: int, height: int, out_dir: Path,
            timeout_s: float = 60.0) -> list[Path]:
    """One JPEG per time (nearest output frame), scaled to width x height, in one ffmpeg pass."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = clip_rate(clip)
    nums = sorted({max(0, int(round(t * fps))) for t in times})
    expr = "+".join(f"eq(n\\,{n})" for n in nums)
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", clip, "-an",
                    "-vf", f"select='{expr}',scale={width}:{height}",
                    "-fps_mode", "passthrough", "-q:v", "3",
                    str(out_dir / "f%03d.jpg")], check=True, timeout=max(0.1, timeout_s))
    got = sorted(out_dir.glob("f*.jpg"))
    by_num = dict(zip(nums, got))
    paths = []
    for t in times:
        p = by_num.get(max(0, int(round(t * fps))))
        if p is None:
            raise RuntimeError(f"cadrul de la {t:.2f} s nu s-a putut scoate din clip")
        paths.append(p)
    return paths
