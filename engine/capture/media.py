"""ffmpeg location, probing and the start-up check of a source (card A1, step 2)."""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

DEFAULT_FFMPEG = "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"

PREP_HINT = "Pregătiți fișierul cu unealta din tools/ (blocul B0): H.264 cu AAC și număr constant de cadre."


def ffmpeg_bin() -> str:
    """ffmpeg-full is keg-only; never fall back to the ffmpeg on PATH."""
    return os.environ.get("GREFFIER_FFMPEG", DEFAULT_FFMPEG)


def ffprobe_bin() -> str:
    return str(Path(ffmpeg_bin()).with_name("ffprobe"))


def _ffprobe_json(args: list[str]) -> dict:
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-of", "json", *args],
        capture_output=True, text=True, timeout=60,
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "ffprobe failed")
    return json.loads(out.stdout or "{}")


@dataclass
class ProbeResult:
    """What the start-up check needs to know about one input."""

    ok: bool
    media: str = "av"  # "av" (video with sound) or "audio" (sound only)
    message: str = ""  # Romanian, empty when ok
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool = False
    duration_s: float | None = None
    video_codec: str | None = None
    problems: list[str] = field(default_factory=list)


def _rate(text: str | None) -> float | None:
    try:
        r = Fraction(text or "0/0")
    except (ValueError, ZeroDivisionError):
        return None
    return float(r) if r else None


def _is_variable_rate(path: str, start_s: float, nominal_fps: float) -> bool:
    """Look at ~4 s of video timestamps; CFR means every frame step is the same."""
    data = _ffprobe_json([
        "-select_streams", "v:0", "-read_intervals", f"{start_s}%+4",
        "-show_entries", "packet=pts_time", path,
    ])
    pts = sorted(float(p["pts_time"]) for p in data.get("packets", []) if p.get("pts_time"))
    if len(pts) < 10:
        return False
    steps = [b - a for a, b in zip(pts, pts[1:])]
    nominal = 1.0 / nominal_fps
    # a CFR file has steps equal to the nominal step up to timestamp rounding
    off = [s for s in steps if abs(s - nominal) > 0.25 * nominal]
    return len(off) > 0.02 * len(steps)


def probe(path: str, start_s: float = 0.0, check_vfr: bool = True) -> ProbeResult:
    """Accept: H.264 + audio at a constant frame rate, or a sound-only source."""
    if not Path(path).is_file():
        return ProbeResult(ok=False, message=f"Fișierul nu există: {path}.",
                           problems=["missing"])
    try:
        data = _ffprobe_json(["-show_streams", "-show_format", path])
    except Exception as exc:  # unreadable container
        return ProbeResult(ok=False, message=f"Fișierul nu se poate citi ({exc}). {PREP_HINT}",
                           problems=["unreadable"])
    streams = data.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    try:
        duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None

    if not video:
        if not audio:
            return ProbeResult(ok=False, message=f"Sursa nu are nici imagine, nici sunet. {PREP_HINT}",
                               problems=["no_streams"])
        return ProbeResult(ok=True, media="audio", has_audio=True, duration_s=duration)

    v = video[0]
    res = ProbeResult(
        ok=True, media="av", width=v.get("width"), height=v.get("height"),
        fps=_rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate")),
        has_audio=bool(audio), duration_s=duration, video_codec=v.get("codec_name"),
    )
    problems, words = [], []
    if v.get("codec_name") != "h264":
        problems.append("codec")
        words.append(f"imaginea e în {str(v.get('codec_name', '?')).upper()}, nu în H.264")
    if not audio:
        problems.append("no_audio")
        words.append("nu are sunet")
    r, avg = _rate(v.get("r_frame_rate")), _rate(v.get("avg_frame_rate"))
    vfr = bool(r and avg and abs(r - avg) / r > 0.01)
    if not vfr and check_vfr and res.fps and "codec" not in problems:
        vfr = _is_variable_rate(path, start_s, res.fps)
    if vfr:
        problems.append("vfr")
        words.append("are număr variabil de cadre pe secundă")
    if problems:
        res.ok = False
        res.problems = problems
        res.message = "Sursa e refuzată: " + ", ".join(words) + ". " + PREP_HINT
    return res
