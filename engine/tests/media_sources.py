"""Test sources generated with ffmpeg at test time (test pattern + tone).

They live in data/test-sources/ (ignored by git) and are made once.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from engine.capture.media import ffmpeg_bin

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "test-sources"


def _make(name: str, args: list[str]) -> Path:
    out = SOURCES / name
    if out.exists() and out.stat().st_size > 0:
        return out
    SOURCES.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name("tmp-" + name)
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args, str(tmp)],
                   check=True, timeout=300)
    tmp.rename(out)
    return out


def pattern(seconds: int, size: str = "1280x720", rate: int = 30) -> list[str]:
    return ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}"]


def tone(seconds: int) -> list[str]:
    return ["-f", "lavfi", "-i", f"sine=frequency=440:beep_factor=4:sample_rate=48000:duration={seconds}"]


H264 = ["-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-pix_fmt", "yuv420p"]
AAC = ["-c:a", "aac", "-b:a", "128k"]


def main_source() -> Path:
    """400 s, H.264 + AAC, 30 fps CFR: enough for three positions 0/120/240 s."""
    return _make("main.mp4", [*pattern(400), *tone(400), *H264, *AAC, "-shortest",
                              "-movflags", "+faststart"])


def av1_source() -> Path:
    return _make("av1.mp4", [*pattern(4, "320x240"), *tone(4), "-c:v", "libsvtav1",
                             "-preset", "12", "-pix_fmt", "yuv420p", *AAC, "-shortest"])


def silent_source() -> Path:
    return _make("silent.mp4", [*pattern(4, "320x240"), *H264])


def vfr_source() -> Path:
    # 30 fps for 2 s, then 10 fps
    return _make("vfr.mp4", [*pattern(4, "320x240"), *tone(4),
                             "-vf", "setpts='if(lt(N,60),N/30,2+(N-60)/10)/TB'",
                             "-fps_mode", "passthrough", *H264, *AAC])


def audio_only_source() -> Path:
    return _make("desk.m4a", [*tone(20), *AAC])
