"""The frame sheet of a clip (plan 7.1): one low-resolution frame from the middle
of every cut of its edit, side by side, to look at before a block is called done.

    .venv/bin/python -m tools.frame_sheet <clip.mp4> <edit.json | edit id> [--out sheet.png]
        [--data data/evening] [--width 144]

`edit.json` is a contract Edit (or {"edit": Edit}); an edit id is read from the
evening's database (`--data`). Under every frame: the cut's number, its source,
"V" for a virtual framing. The sheet stays out of git (data/ or a scratch folder).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from engine.capture.media import ffmpeg_bin
from engine.core import contract as c


def load_edit(arg: str, data: Path) -> c.Edit:
    p = Path(arg)
    if p.exists():
        d = json.loads(p.read_text())
        return c.Edit.model_validate(d.get("edit", d))
    from engine.core import db
    from engine.edit.data import edits
    conn = db.connect(data / "grefier.db")
    found = [e for e in edits(conn) if e.id == arg]
    if not found:
        raise SystemExit(f"montajul {arg} nu e în {data}")
    return found[-1]


def sheet(clip: Path, edit: c.Edit, out: Path, width: int = 144) -> Path:
    t0 = edit.clip_start_t
    with tempfile.TemporaryDirectory() as tmp:
        frames = []
        for i, x in enumerate(edit.cuts):
            at = (x.start_t + x.end_t) / 2 - t0
            f = Path(tmp) / f"{i:03d}.png"
            label = f"{i + 1} {x.source_id}{' V' if x.virtual else ''}"
            subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(clip),
                            "-frames:v", "1", "-vf",
                            f"scale={width}:-2,pad=iw:ih+18:0:0:black,"
                            f"drawtext=text='{label}':x=4:y=h-15:fontsize=12:fontcolor=white",
                            str(f)], check=True, capture_output=True, timeout=30)
            frames.append(f)
        cols = min(len(frames), 8)
        rows = (len(frames) + cols - 1) // cols
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-framerate", "1", "-i",
                        str(Path(tmp) / "%03d.png"), "-vf", f"tile={cols}x{rows}:padding=4:color=gray",
                        "-frames:v", "1", str(out)], check=True, capture_output=True, timeout=30)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("clip")
    ap.add_argument("edit")
    ap.add_argument("--out", default=None)
    ap.add_argument("--data", default="data/evening")
    ap.add_argument("--width", type=int, default=144)
    a = ap.parse_args()
    out = Path(a.out or Path(a.clip).with_suffix(".sheet.png"))
    print(sheet(Path(a.clip), load_edit(a.edit, Path(a.data)), out, a.width))


if __name__ == "__main__":
    main()
