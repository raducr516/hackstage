"""People in the picture (card A9, step 1): RT-DETRv2 R18 (Apache-2.0, plan 6.4)
on the small copy of a source (640 px, the analysis never reads the archive at
full size), at 5 frames per second on the window of a clip.

The frames are taken on a fixed grid of the source's own time (every 0.2 s), so
two windows that overlap share their frames, and every frame's people are kept
in the evening's database (`people`): an edit made again from the same data
reads the same boxes (the same data gives the same edit, card A7). The model is
loaded from the local Hugging Face cache only, once per process.

A box is `[x0, y0, x1, y1, score]`, normalised to the picture (0..1), rounded to
1e-4; only the class "person" of COCO is kept.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from engine.core import contract as c
from engine.core import db

MODEL_ID = "PekingU/rtdetr_v2_r18vd"
STEP_S = 0.2          # 5 frames per second (plan 6.5: 5/s on the clip's window)
THRESHOLD = 0.5       # detection score kept
BATCH = 16
FRAME_W, FRAME_H = 640, 360  # the small copy (A1)

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (     -- A9: people detected on a source's small copy
    source_id TEXT NOT NULL,
    source_ms INTEGER NOT NULL,          -- source time of the frame, ms, on the 0.2 s grid
    data TEXT NOT NULL,                  -- JSON list of [x0, y0, x1, y1, score], normalised
    PRIMARY KEY (source_id, source_ms)
);
"""

_lock = threading.Lock()
_model = None


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def model():
    """(model, device, person class), loaded once per process from the local cache.
    The image processor of transformers needs PIL and torchvision, which the
    project does not install; its steps for this checkpoint are three and done
    here in torch (preprocessor_config.json: resize to 640 x 640 bilinear,
    rescale by 1/255, no normalisation)."""
    global _model
    with _lock:
        if _model is None:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            import torch
            from transformers import RTDetrV2ForObjectDetection
            net = RTDetrV2ForObjectDetection.from_pretrained(MODEL_ID, local_files_only=True)
            dev = "mps" if torch.backends.mps.is_available() else "cpu"
            net = net.to(dev).eval()
            person = next(int(k) for k, v in net.config.id2label.items() if v == "person")
            _model = (net, dev, person)
        return _model


def detect(frames: list[np.ndarray], threshold: float = THRESHOLD) -> list[list[list[float]]]:
    """The people of every frame (RGB uint8, H x W x 3). The picture is resized
    to the model's square without keeping its shape, so the normalised boxes
    the model gives are already normalised to the frame."""
    if not frames:
        return []
    import torch
    net, dev, person = model()
    out: list[list[list[float]]] = []
    for i in range(0, len(frames), BATCH):
        chunk = np.stack(frames[i:i + BATCH])
        x = torch.from_numpy(chunk).to(dev).permute(0, 3, 1, 2).float() / 255.0
        x = torch.nn.functional.interpolate(x, size=(640, 640), mode="bilinear",
                                            align_corners=False, antialias=False)
        with torch.no_grad():
            res = net(pixel_values=x)
        prob = res.logits.sigmoid()[:, :, person].float().cpu().numpy()
        cxcywh = res.pred_boxes.float().cpu().numpy()
        for k in range(len(chunk)):
            boxes = []
            for q in np.flatnonzero(prob[k] >= threshold):
                cx, cy, w, h = (float(v) for v in cxcywh[k, q])
                boxes.append([round(min(max(cx - w / 2, 0.0), 1.0), 4),
                              round(min(max(cy - h / 2, 0.0), 1.0), 4),
                              round(min(max(cx + w / 2, 0.0), 1.0), 4),
                              round(min(max(cy + h / 2, 0.0), 1.0), 4),
                              round(float(prob[k, q]), 3)])
            boxes.sort(key=lambda b: (b[0], b[1]))
            out.append(boxes)
    return out


def grid(src_a: float, src_b: float, step: float = STEP_S) -> list[int]:
    """Source times (ms) of the frames on the fixed grid inside [src_a, src_b]."""
    k0 = int(math.ceil(src_a / step - 1e-9))
    k1 = int(math.floor(src_b / step + 1e-9))
    return [int(round(k * step * 1000)) for k in range(k0, k1 + 1)]


def grab(conn: sqlite3.Connection, root: Path, source: c.Source, times_ms: list[int]
         ) -> dict[int, np.ndarray]:
    """Frames of the small copy at the given source times (nearest frame), one
    ffmpeg run over the proxy segments that cover them."""
    from engine.capture.media import ffmpeg_bin
    if not times_ms:
        return {}
    s, e = times_ms[0] / 1000, times_ms[-1] / 1000
    rows = conn.execute(
        "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
        "AND track='proxy' AND source_end > ? AND source_start < ? ORDER BY idx",
        (source.id, s - 0.5, e + 0.5)).fetchall()
    if not rows:
        return {}
    files = "|".join(str((Path(root) / r["file"]).resolve()) for r in rows)
    step = STEP_S
    t0 = times_ms[0] / 1000
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-copyts",
           "-i", f"concat:{files}", "-an",
           "-vf", f"trim=start={max(t0 - step, 0):.4f}:end={e + step:.4f},"
                  f"fps={1 / step:g}:start_time={t0:.4f}:round=near,"
                  f"scale={FRAME_W}:{FRAME_H},format=rgb24",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-fps_mode", "passthrough", "-"]
    raw = subprocess.run(cmd, capture_output=True, timeout=120).stdout
    size = FRAME_W * FRAME_H * 3
    n = len(raw) // size
    out = {}
    for k in range(min(n, len(times_ms))):
        out[times_ms[k]] = np.frombuffer(raw, dtype=np.uint8, count=size, offset=k * size
                                         ).reshape(FRAME_H, FRAME_W, 3)
    return out


def people(conn: sqlite3.Connection, root: Path, source: c.Source, a: float, b: float,
           offset_s: float | None = None, step: float = STEP_S) -> dict[float, list[list[float]]]:
    """The people of `source` on the show-clock window [a, b], at 5 frames per
    second (or every `step`, a multiple of 0.2 s, on the same grid): {show time:
    boxes}. Frames already in `people` are read back; the others are grabbed,
    detected and stored."""
    off = source.offset_s if offset_s is None else offset_s
    ensure_table(conn)
    want = grid(a - off, b - off, step)
    have = {r["source_ms"]: json.loads(r["data"]) for r in conn.execute(
        "SELECT source_ms, data FROM people WHERE source_id=? AND source_ms BETWEEN ? AND ?",
        (source.id, want[0] if want else 0, want[-1] if want else -1))} if want else {}
    missing = [t for t in want if t not in have]
    if missing:
        frames = grab(conn, root, source, missing)
        keys = [t for t in missing if t in frames]
        boxes = detect([frames[t] for t in keys])
        new = dict(zip(keys, boxes))
        if new:
            with db.write(conn):
                conn.executemany("INSERT OR REPLACE INTO people(source_id, source_ms, data) "
                                 "VALUES (?,?,?)",
                                 [(source.id, t, json.dumps(v)) for t, v in new.items()])
        have.update(new)
    return {round(t / 1000 + off, 3): have[t] for t in want if t in have}


def timed(fn, *args, **kw):
    t0 = time.monotonic()
    out = fn(*args, **kw)
    return out, time.monotonic() - t0
