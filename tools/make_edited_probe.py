"""The stand-in edited probe (block A4): a 3-minute "broadcast" cut from the
four BYAM cameras, aligned with the offsets block A3 measured, over one
continuous sound track (the mix), plus its truth file.

    .venv/bin/python -m tools.make_edited_probe [presets/proba-montata-provizorie.json]

The cut list is in the preset (data, no media). Cut times are snapped to the
output frame grid (23.976 fps) before cutting, and the truth file carries the
snapped times. Video and truth are written to ~/hackstage-date/ (GREFFIER_MEDIA),
never into the repository.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

from engine.capture.media import ffmpeg_bin
from engine.capture.evening import resolve_uri

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "presets" / "proba-montata-provizorie.json"
FPS = Fraction(24000, 1001)


def plan(spec: dict) -> list[dict]:
    """Shots with frame-exact start/end on the probe clock and their source time."""
    dur = spec["duration_s"]
    n_total = round(dur * FPS)
    rows = spec["shots"]
    starts = [round(r[0] * FPS) for r in rows] + [n_total]
    out = []
    for k, r in enumerate(rows):
        cam, angle = r[1], r[2]
        n0, n1 = starts[k], starts[k + 1]
        t0 = float(n0 / FPS)
        src = r[3] if len(r) > 3 else spec["mix_start_s"] + t0 - spec["cameras"][cam]["offset_s"]
        out.append({"start_s": round(t0, 4), "end_s": round(float(n1 / FPS), 4),
                    "frames": n1 - n0, "camera": cam, "angle": angle,
                    "source_s": round(src, 4)})
    return out


def truth_doc(spec: dict, shots: list[dict], video: str) -> dict:
    return {
        "format": "greffier-truth/1",
        "video": video,
        "duration_s": round(float(round(spec["duration_s"] * FPS) / FPS), 4),
        "made_by": "tools/make_edited_probe.py (probă provizorie, tăieturi alese de agentul A)",
        "note": spec.get("note", ""),
        "shots": [{"start_s": s["start_s"], "angle": s["angle"], "source": s["camera"],
                   "source_s": s["source_s"]} for s in shots],
    }


def build(spec_path: Path = DEFAULT) -> tuple[Path, Path]:
    spec = json.loads(Path(spec_path).read_text())
    shots = plan(spec)
    out = Path(resolve_uri(spec["output"]))
    truth = Path(resolve_uri(spec["truth"]))
    args = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    chains = []
    for i, s in enumerate(shots):
        cam = Path(resolve_uri(spec["cameras"][s["camera"]]["uri"]))
        args += ["-ss", f"{s['source_s']:.4f}", "-i", str(cam)]
        chains.append(f"[{i}:v:0]trim=end_frame={s['frames']},setpts=PTS-STARTPTS,"
                      f"fps={FPS.numerator}/{FPS.denominator},setsar=1[v{i}]")
    mix = Path(resolve_uri(spec["mix"]))
    dur = float(round(spec["duration_s"] * FPS) / FPS)
    args += ["-ss", f"{spec['mix_start_s']:.4f}", "-t", f"{dur:.4f}", "-i", str(mix)]
    a = len(shots)
    fc = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(a)) + \
        f"concat=n={a}:v=1:a=0[v]"
    args += ["-filter_complex", fc, "-map", "[v]", "-map", f"{a}:a:0",
             "-c:v", "h264_videotoolbox", "-b:v", "6M", "-g", "48", "-profile:v", "high",
             "-r", f"{FPS.numerator}/{FPS.denominator}", "-fps_mode", "cfr",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-t", f"{dur:.4f}", "-movflags", "+faststart", str(out)]
    t0 = time.monotonic()
    subprocess.run(args, check=True)
    truth.write_text(json.dumps(truth_doc(spec, shots, spec["output"]), ensure_ascii=False,
                                indent=1) + "\n", encoding="utf-8")
    print(f"proba montată: {out} ({len(shots)} secvențe, {dur:.1f} s) în "
          f"{time.monotonic() - t0:.1f} s; adevărul: {truth}")
    return out, truth


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
