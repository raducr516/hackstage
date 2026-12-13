"""People in the picture (card A9, step 1): RT-DETRv2 R18 (Apache-2.0, plan 6.4)
on the small copy of a source (640 px, the analysis never reads the archive at
full size), at 5 frames per second on the window of a clip.

The frames are taken on a fixed grid of the source's own time (every 0.2 s), so
two windows that overlap share their frames, and every frame's people are kept
in the evening's database (`people`): an edit made again from the same data
reads the same boxes (the same data gives the same edit, card A7). The model is
loaded from the local Hugging Face cache only, once per process.

A box is `[x0, y0, x1, y1, score]`, normalised to the picture (0..1), rounded to
1e-4; only the class "person" of COCO is kept. When a face is found in the
upper part of a person's box (YuNet, OpenCV), the box goes on with the face and
how open its mouth is: `[..., fx0, fy0, fx1, fy1, fscore, open]` (the head the
crop must keep whole, and who is singing).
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
INPUT = 512           # the model's square input: 512 instead of the checkpoint's 640, measured on
                      # BYAM: 25-29 ms a frame on the Mac's GPU instead of 44, boxes within 1 % of
                      # the width (block A9: the reframing must stay under 8 s per 20 s clip)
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
    here in torch (preprocessor_config.json: resize to a square, bilinear, rescale
    by 1/255, no normalisation); the square is INPUT, not 640."""
    global _model
    with _lock:
        if _model is None:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            import torch
            from transformers import RTDetrV2ForObjectDetection
            # anchors made once for the input size (the checkpoint leaves them to every call)
            net = RTDetrV2ForObjectDetection.from_pretrained(MODEL_ID, local_files_only=True,
                                                             anchor_image_size=[INPUT, INPUT])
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
        x = torch.nn.functional.interpolate(x, size=(INPUT, INPUT), mode="bilinear",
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


_face_file = Path("models/face_detection_yunet_2023mar.onnx")
_face_cache = Path.home() / ".cache"
FACE_MODEL = _face_cache / "greffier" / _face_file
if not FACE_MODEL.is_file() and (_face_cache / "grefier" / _face_file).is_file():
    FACE_MODEL = _face_cache / "grefier" / _face_file
FACE_MODEL = Path(os.environ.get("GREFFIER_FACE_MODEL", FACE_MODEL))
FACE_SCALE = 2          # faces are looked for on the small copy enlarged twice (small faces of a wide shot)
_faces = None


def face_model():
    """YuNet (OpenCV, model MIT; opencv-python-headless Apache-2.0), from the local
    file only (FACE_MODEL); None when the file is missing (faces are then unknown)."""
    global _faces
    with _lock:
        if _faces is None:
            if not FACE_MODEL.exists():
                _faces = False
            else:
                import cv2
                _faces = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (FRAME_W * FACE_SCALE,
                                                   FRAME_H * FACE_SCALE), 0.6, 0.3, 50)
        return _faces or None


def mouth_open(gray: np.ndarray, f: np.ndarray) -> float | None:
    """How open the mouth is: the share of dark pixels (under 45 % of the face's
    median brightness) between the mouth corners. A singing mouth shows its dark
    inside; a closed one does not. Per frame, so it needs no neighbour frames.
    A9T: a hidden mouth is unknown (None), never singing: a face turned away (the
    corners closer than 27 % of the face's width) or a dark band between the nose
    and the mouth (a microphone, a moustache) cannot be read."""
    x, y, w, h = (float(v) for v in f[:4])
    nx, ny = float(f[8]), float(f[9])
    rmx, rmy, lmx, lmy = (float(v) for v in f[10:14])
    mw = abs(lmx - rmx)
    cy = (rmy + lmy) / 2
    x0, x1 = int(min(rmx, lmx) + 0.15 * mw), int(max(rmx, lmx) - 0.15 * mw)
    y0, y1 = int(cy - 0.08 * h), int(cy + 0.12 * h)
    patch = gray[max(y0, 0):max(y1, 1), max(x0, 0):max(x1, 1)]
    face = gray[int(y + 0.3 * h):int(y + 0.6 * h), int(x + 0.2 * w):int(x + 0.8 * w)]
    if patch.size < 4 or face.size < 4 or w <= 0 or mw / w < 0.27:
        return None
    dark = 0.45 * float(np.median(face))
    lip = gray[max(int(ny + 0.25 * (cy - ny)), 0):max(int(ny + 0.75 * (cy - ny)), 1),
               max(x0, 0):max(x1, 1)]
    if lip.size >= 4 and float((lip < dark).mean()) > 0.3:
        return None
    return round(float((patch < dark).mean()), 3)


def with_faces(frame: np.ndarray, boxes: list[list[float]]) -> list[list[float]]:
    """Every person box gets its face, when one is found in its upper part:
    [x0, y0, x1, y1, score, fx0, fy0, fx1, fy1, fscore, open] (normalised; `open`
    is mouth_open or -1 when it cannot be measured)."""
    det = face_model()
    if det is None or not boxes:
        return boxes
    import cv2
    big = cv2.resize(frame, (FRAME_W * FACE_SCALE, FRAME_H * FACE_SCALE), interpolation=cv2.INTER_LINEAR)
    _, found = det.detect(cv2.cvtColor(big, cv2.COLOR_RGB2BGR))
    if found is None:
        return boxes
    gray = cv2.cvtColor(big, cv2.COLOR_RGB2GRAY).astype(np.float32)
    W, H = big.shape[1], big.shape[0]
    out = [list(b) for b in boxes]
    for f in sorted(found, key=lambda f: -float(f[2] * f[3])):
        fx0, fy0 = float(f[0]) / W, float(f[1]) / H
        fx1, fy1 = fx0 + float(f[2]) / W, fy0 + float(f[3]) / H
        cx, cy = (fx0 + fx1) / 2, (fy0 + fy1) / 2
        inside = [b for b in out if len(b) == 5 and b[0] <= cx <= b[2]
                  and b[1] - 0.05 <= cy <= b[1] + 0.6 * (b[3] - b[1])]
        if not inside:
            continue
        b = min(inside, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        m = mouth_open(gray, f)
        b += [round(fx0, 4), round(fy0, 4), round(fx1, 4), round(fy1, 4), round(float(f[14]), 3),
              -1.0 if m is None else m]
    return out


def warm() -> None:
    """Load both models and run them once on a black frame (the GPU compiles its
    kernels on the first call), so the first edit of an evening does not pay it."""
    try:
        frame = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8)
        detect([frame])
        with_faces(frame, [[0.1, 0.1, 0.4, 0.9, 0.9]])
    except Exception:  # noqa: BLE001  the edit will say why when it needs them
        pass


def grid(src_a: float, src_b: float, step: float = STEP_S) -> list[int]:
    """Source times (ms) of the frames on the fixed grid inside [src_a, src_b]."""
    k0 = int(math.ceil(src_a / step - 1e-9))
    k1 = int(math.floor(src_b / step + 1e-9))
    return [int(round(k * step * 1000)) for k in range(k0, k1 + 1)]


class PeopleError(Exception):
    """The frames of a source could not be read (Romanian message); nothing is cached."""


def _runs(rows, times_ms: list[int]) -> tuple[list[tuple[list, list[int]]], list[int]]:
    """The wanted times grouped by the contiguous run of proxy segments that covers
    them (review A9, no. 3: a hole in the small copy must not be filled by ffmpeg
    with other frames), and the times no segment covers."""
    runs: list[list] = []
    for r in rows:
        if runs and r["source_start"] <= runs[-1][-1]["source_end"] + 0.05:
            runs[-1].append(r)
        else:
            runs.append([r])
    out, uncovered = [], []
    for t in times_ms:
        x = t / 1000
        k = next((i for i, run in enumerate(runs)
                  if run[0]["source_start"] - 0.02 <= x <= run[-1]["source_end"] + 0.02), None)
        if k is None:
            uncovered.append(t)
            continue
        if not out or out[-1][0] is not runs[k]:
            out.append((runs[k], []))
        out[-1][1].append(t)
    return out, uncovered


def grab(conn: sqlite3.Connection, root: Path, source: c.Source, times_ms: list[int]
         ) -> dict[int, np.ndarray]:
    """Frames of the small copy at the given source times (nearest frame), one
    ffmpeg run per contiguous run of proxy segments. Review A9, no. 3: a run that
    fails, or gives fewer frames than asked, raises PeopleError (nothing of it is
    used or cached); times no segment covers are left out (`people` says so)."""
    if not times_ms:
        return {}
    s, e = times_ms[0] / 1000, times_ms[-1] / 1000
    rows = conn.execute(
        "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
        "AND track='proxy' AND source_end > ? AND source_start < ? ORDER BY idx",
        (source.id, s - 0.5, e + 0.5)).fetchall()
    out: dict[int, np.ndarray] = {}
    runs, _ = _runs(rows, times_ms)
    for run, ts in runs:
        out.update(_grab_run(root, source, run, ts))
    return out


def _grab_run(root: Path, source: c.Source, rows, times_ms: list[int]) -> dict[int, np.ndarray]:
    from engine.capture.media import ffmpeg_bin
    e = times_ms[-1] / 1000
    files = "|".join(str((Path(root) / r["file"]).resolve()) for r in rows)
    step = STEP_S
    t0 = times_ms[0] / 1000
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-copyts",
           "-i", f"concat:{files}", "-an",
           "-vf", f"trim=start={max(t0 - step, 0):.4f}:end={e + step:.4f},"
                  f"fps={1 / step:g}:start_time={t0:.4f}:round=near,"
                  f"scale={FRAME_W}:{FRAME_H},format=rgb24",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-fps_mode", "passthrough", "-"]
    try:
        run = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise PeopleError(f"ffmpeg nu a terminat cadrele sursei „{source.name}” "
                          f"({t0:.1f}–{e:.1f} s din sursă) în 120 s") from None
    if run.returncode != 0:
        err = run.stderr.decode(errors="replace").strip()[-200:]
        raise PeopleError(f"ffmpeg a ieșit cu codul {run.returncode} la cadrele sursei "
                          f"„{source.name}” ({t0:.1f}–{e:.1f} s din sursă): {err}")
    raw = run.stdout
    size = FRAME_W * FRAME_H * 3
    n = len(raw) // size
    expected = int(round((times_ms[-1] - times_ms[0]) / (step * 1000))) + 1
    # AFE: a frame or two short at the end of a take (the last frame of the file) is
    # not a mismatch: the frames that came are used; more missing is refused
    if n < expected - SHORT_OK:
        raise PeopleError(f"ffmpeg a dat {n} cadre din {expected} pentru sursa „{source.name}” "
                          f"({t0:.1f}–{e:.1f} s din sursă); detecția de acolo nu se folosește")
    # the output is every 0.2 s from the first time asked; keep the times asked for
    # (a plan asks for one frame a second, the trajectory for all of them)
    want = set(times_ms)
    out = {}
    for k in range(n):
        t = int(round(times_ms[0] + k * step * 1000))
        if t in want:
            out[t] = np.frombuffer(raw, dtype=np.uint8, count=size, offset=k * size
                                   ).reshape(FRAME_H, FRAME_W, 3)
    return out


SHORT_OK = 2  # AFE: frames that may be missing at the end of a grab


def people(conn: sqlite3.Connection, root: Path, source: c.Source, a: float, b: float,
           offset_s: float | None = None, step: float = STEP_S, note=None
           ) -> dict[float, list[list[float]]]:
    """The people of `source` on the show-clock window [a, b], at 5 frames per
    second (or every `step`, a multiple of 0.2 s, on the same grid): {show time:
    boxes}. Frames already in `people` are read back; the others are grabbed,
    detected and stored. Review A9, no. 3: a failed grab raises PeopleError and
    caches nothing; times inside the window that no proxy segment covers are
    left out, and `note(text)` (the journal) is told once."""
    off = source.offset_s if offset_s is None else offset_s
    ensure_table(conn)
    want = grid(a - off, b - off, step)
    have = {r["source_ms"]: json.loads(r["data"]) for r in conn.execute(
        "SELECT source_ms, data FROM people WHERE source_id=? AND source_ms BETWEEN ? AND ?",
        (source.id, want[0] if want else 0, want[-1] if want else -1))} if want else {}
    missing = [t for t in want if t not in have]
    if missing:
        rows = conn.execute(
            "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
            "AND track='proxy' AND source_end > ? AND source_start < ? ORDER BY idx",
            (source.id, missing[0] / 1000 - 0.5, missing[-1] / 1000 + 0.5)).fetchall()
        _, uncovered = _runs(rows, missing)
        inner = [t for t in uncovered if want[0] + 1000 <= t <= want[-1] - 1000]
        # A15 (backlog): times before the source began or after it ended (a playlist's
        # recording that is over) are not a missing small copy: nothing to say
        span = conn.execute("SELECT MIN(source_start), MAX(source_end) FROM segments "
                            "WHERE source_id=? AND track='proxy'", (source.id,)).fetchone()
        if span and span[0] is not None:
            inner = [t for t in inner if span[0] * 1000 <= t <= span[1] * 1000]
        else:
            inner = []
        if inner and note is not None:
            note(f"„{source.name}”: copia mică lipsește la {inner[0] / 1000 + off:.1f}–"
                 f"{inner[-1] / 1000 + off:.1f} s; acolo oamenii nu sunt detectați.")
        missing = [t for t in missing if t not in set(uncovered)]
        frames = grab(conn, root, source, missing) if missing else {}
        keys = [t for t in missing if t in frames]
        boxes = [with_faces(frames[t], b) for t, b in zip(keys, detect([frames[t] for t in keys]))]
        new = dict(zip(keys, boxes))
        if new:
            with db.write(conn):
                conn.executemany("INSERT OR REPLACE INTO people(source_id, source_ms, data) "
                                 "VALUES (?,?,?)",
                                 [(source.id, t, json.dumps(v)) for t, v in new.items()])
        have.update(new)
    # A14: the face, not the side of the head, where the detector alternates
    return steady_faces({round(t / 1000 + off, 3): have[t] for t in want if t in have})


FACE_SURE = 0.8      # A14: a face found with this score or more is the person's face
FACE_NEAR_S = 1.0    # ... and stands for an unsure one of the same person this close in time


def steady_faces(ppl: dict[float, list[list[float]]], sure: float = FACE_SURE,
                 near_s: float = FACE_NEAR_S) -> dict[float, list[list[float]]]:
    """A14: the face detector can alternate, on one person, between the face (high
    score) and the side of the head (low score). An unsure face whose person had a
    sure face within `near_s` (the body box centre within 0.12 of the width) takes
    the nearest sure face's box, so the crop and the check of a whole face follow
    the face. A copy; boxes without a sure neighbour stay as found."""
    sures = [(t, b) for t, bs in ppl.items() for b in bs if len(b) >= 11 and b[9] >= sure]
    if not sures:
        return ppl
    out: dict[float, list[list[float]]] = {}
    for t, bs in ppl.items():
        row = []
        for b in bs:
            b = list(b)
            if len(b) >= 11 and b[9] < sure:
                cx = (b[0] + b[2]) / 2
                near = [(abs(u - t), f) for u, f in sures if abs(u - t) <= near_s + 1e-6
                        and abs((f[0] + f[2]) / 2 - cx) <= 0.12]
                if near:
                    f = min(near, key=lambda x: x[0])[1]
                    b[5:10] = f[5:10]
                    b[10] = -1.0  # the mouth was measured on the wrong box
            row.append(b)
        out[t] = row
    return out


def timed(fn, *args, **kw):
    t0 = time.monotonic()
    out = fn(*args, **kw)
    return out, time.monotonic() - t0
