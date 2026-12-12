"""Build the labelled frame set for the judge (block AV).

Cuts vertical 9:16 windows out of the cinestudy footage and the stand-in probe,
on purpose in good and bad places, and writes them as small JPEGs under
~/hackstage-date/judge-truth/frames/ (never in git). The labels live next to them
in labels.json; they are written by a person (or an agent) after looking at the
contact sheets made by `sheets`.

    .venv/bin/python -m tools.judge_truth make      # frames from PICKS
    .venv/bin/python -m tools.judge_truth sheets    # numbered contact sheets
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from engine.capture.media import ffmpeg_bin

TRUTH_DIR = Path.home() / "hackstage-date" / "judge-truth"
FOOTAGE = Path.home() / "hackstage-date"

VIDEOS = {
    "b1": "cinestudy/BYAM cam 1_1.mp4",
    "b2": "cinestudy/BYAM cam 2_1.mp4",
    "b3": "cinestudy/BYAM cam 3_1.mp4",
    "b4": "cinestudy/BYAM cam 4_1.mp4",
    "c1": "cinestudy/Camino Fuente Cam 1_1.mp4",
    "c2": "cinestudy/Camino Fuente Cam 2_1.mp4",
    "c3": "cinestudy/Camino Fuente Cam 3_1.mp4",
    "c4": "cinestudy/Camino Fuente Cam 4_1.mp4",
    "p": "proba-montata-provizorie.mp4",
}

# (video, time in the file, centre of the 9:16 window as a fraction of the width)
PICKS: list[tuple[str, float, float]] = [
    # the slate in the first seconds
    ("b1", 1.5, 0.5), ("b1", 1.5, 0.8), ("b1", 3.0, 0.8), ("b1", 4.0, 0.9),
    ("b2", 0.5, 0.3), ("b2", 0.5, 0.5), ("b2", 1.5, 0.4), ("b3", 0.3, 0.3),
    ("b3", 0.3, 0.6), ("b4", 0.5, 0.5), ("b4", 1.5, 0.5), ("c1", 1.0, 0.2),
    ("c1", 1.0, 0.5),
    # wide
    ("b1", 60, 0.3), ("b1", 60, 0.5), ("b1", 60, 0.7), ("b1", 60, 0.9),
    ("b1", 150, 0.5), ("c1", 60, 0.3), ("c1", 60, 0.5), ("c1", 60, 0.7),
    ("c1", 140, 0.9),
    # one musician, medium
    ("b2", 60, 0.35), ("b2", 60, 0.6), ("b2", 60, 0.85), ("b2", 120, 0.4),
    ("b2", 120, 0.1), ("b2", 200, 0.75),
    # close shot of the singer
    ("b3", 30, 0.5), ("b3", 30, 0.15), ("b3", 30, 0.85), ("b3", 90, 0.5),
    ("b3", 90, 0.2), ("b3", 90, 0.9), ("b3", 150, 0.5), ("b3", 150, 0.75),
    ("b3", 200, 0.3),
    # the moving camera: hands, shirt, faces
    ("b4", 10, 0.5), ("b4", 40, 0.5), ("b4", 70, 0.5), ("b4", 80, 0.3),
    ("b4", 80, 0.7), ("b4", 100, 0.5), ("b4", 120, 0.5), ("b4", 135, 0.5),
    ("b4", 170, 0.5), ("b4", 200, 0.5), ("b4", 200, 0.8), ("b4", 215, 0.5),
    # Camino, other cameras
    ("c2", 40, 0.3), ("c2", 40, 0.5), ("c2", 40, 0.7), ("c2", 120, 0.5),
    ("c3", 50, 0.25), ("c3", 50, 0.5), ("c3", 50, 0.75), ("c3", 120, 0.5),
    ("c3", 120, 0.85), ("c4", 40, 0.3), ("c4", 40, 0.5), ("c4", 40, 0.7),
    ("c4", 100, 0.5), ("c4", 150, 0.6),
    # the stand-in probe (an edited programme), centred like the render does
    ("p", 20, 0.5), ("p", 50, 0.5), ("p", 80, 0.5), ("p", 110, 0.5),
    ("p", 140, 0.5), ("p", 165, 0.5),
]

OUT_W, OUT_H = 540, 960


def frame_id(video: str, t: float, cx: float) -> str:
    return f"{video}-{t:06.1f}-{int(round(cx * 100)):02d}"


def cut_frame(video: str, t: float, cx: float, dst: Path) -> None:
    src = FOOTAGE / VIDEOS[video]
    # 9:16 window of the full height, centre cx, clamped inside the picture
    crop = (f"crop=ih*9/16:ih:"
            f"'max(0,min(iw-ih*9/16,{cx}*iw-ih*9/32))':0,"
            f"scale={OUT_W}:{OUT_H}")
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{t:.3f}",
                    "-i", str(src), "-frames:v", "1", "-vf", crop,
                    "-q:v", "3", str(dst)], check=True)


def make() -> None:
    frames = TRUTH_DIR / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for video, t, cx in PICKS:
        dst = frames / f"{frame_id(video, t, cx)}.jpg"
        if not dst.exists():
            cut_frame(video, t, cx, dst)
    print(f"{len(PICKS)} cadre în {frames}")


def sheets(out_dir: Path, per_sheet: int = 16) -> None:
    """Small contact sheets (8 x 2 frames of 108 x 192), in file-name order; the
    order is printed so that tile k of sheet n is frame n * 16 + k."""
    files = sorted((TRUTH_DIR / "frames").glob("*.jpg"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in range(0, len(files), per_sheet):
        chunk = files[s:s + per_sheet]
        args = []
        for f in chunk:
            args += ["-i", str(f)]
        scaled = "".join(f"[{i}]scale=108:192[s{i}];" for i in range(len(chunk)))
        cols = 8
        layout = "|".join(f"{(i % cols) * 108}_{(i // cols) * 192}" for i in range(len(chunk)))
        inputs = "".join(f"[s{i}]" for i in range(len(chunk)))
        path = out_dir / f"sheet-{s // per_sheet:02d}.jpg"
        flt = (scaled + inputs + f"xstack=inputs={len(chunk)}:layout={layout}:fill=black"
               if len(chunk) > 1 else "[0]scale=108:192")
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", *args, "-filter_complex", flt,
                        "-frames:v", "1", str(path)], check=True)
        print(path, [f"{s + i}:{f.stem}" for i, f in enumerate(chunk)])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["make", "sheets"])
    ap.add_argument("--out", default=str(TRUTH_DIR / "sheets"))
    a = ap.parse_args()
    if a.cmd == "make":
        make()
    else:
        sheets(Path(a.out))


if __name__ == "__main__":
    main()
