"""What every camera shows, asked of Claude before a moment is planned (block A9T,
decision of the people at 16:55, D8 "da").

AQ (19:20): the table is dense. An instant about every second across the
window (at most 24), up to 3 enlarged faces per frame, a closed state per
performer and instant (singing, mouth closed, head down, turned away, unknown)
and per camera and instant what it shows (a face and whose, both performers,
hands on an instrument, nothing usable; whether the face is seen). The moment is
asked in a few requests of `chunk` instants sent at once, each with the same
reference picture, so the letters agree. The stored answer keeps the A9T shape
too (`derive`), which the planner and the judge read.

Before AQ: one request per moment. For a handful of instants across the moment's window
(every `every_s`, at most `max_instants`), every synced camera sends a small
frame and enlarged crops of the faces found in it (YuNet on the full-size
archive frame: a mouth cannot be read at thumbnail size). Every picture is
labelled with its camera and instant. Claude answers closed questions in a fixed
JSON form (structured outputs): per camera and instant what it shows (the
person singing, another performer, both, hands on an instrument, nothing
usable), whether the face would be whole in a vertical window, and on which
third of the frame the singing person is; per instant who sings (a performer
named by a short visual description), nobody, or unknown.

The answer is stored with the moment (`vision` table), so the same data gives the
same edit and a re-edit makes no second call. Only small frames leave the laptop,
no sound (plan 6.5 lets text out; the people widened it to these frames at 16:55).

No call, and the local measure instead (`vision_allowed`): with GREFFIER_NO_CALLS
(tests, ./smoke, the measuring tools), without a key, over the cost cap of D3,
when `config/edit.json` turns it off. A timeout, a refusal or a malformed answer
is the same local fallback, with a line in the journal; never an exception.

The request follows the `claude-api` skill (read at 16:57, 12 Dec): model
`claude-opus-5-5` (named in config/edit.json), thinking left out (it cannot be
disabled on this model), `output_config.effort` set explicitly, the answer as
`output_config.format` (a JSON schema), no sampling parameters, no forced tool
choice, the server-side refusal fallback (`fallbacks: "default"`, beta
`server-side-fallback-2026-07-01`), and `stop_reason` checked before the content
is read. This module is small on purpose: the last-word check on `work-v`
writes a client of the same kind, and a later block joins the two.
"""
from __future__ import annotations

import base64
import json
import math
import os
import sqlite3
import subprocess
import time
from pathlib import Path

import numpy as np

from engine.core import contract as c
from engine.core import db

ROOT = Path(__file__).resolve().parents[2]
from engine.core import claude  # AW: the one client, switches, ledger, model and effort
from engine.core.claude import FALLBACK_BETA

CLAIM_S = 60.0               # a claim older than this is taken over (its process died)
SHOWS = ["singer", "other_performer", "both", "hands_on_instrument", "nothing_usable"]
KINDS = ["face", "both", "hands_on_instrument", "nothing_usable"]  # AQ: what a frame shows, asked
STATES = ["singing", "mouth_closed", "head_down", "turned_away", "unknown"]  # AQ: per performer
NOT_SINGING = ("mouth_closed", "head_down", "turned_away")
THIRDS = ["left", "centre", "right", "none"]
PERFORMERS = ["A", "B", "C", "D"]
FULL_W, FULL_H = 1280, 720   # frames are read at this size (YuNet's input, A9)
SMALL_W = 384                # the whole frame sent at this width (AQ: 480 -> 384, many more frames)
FACE_PX = 192                # an enlarged face crop (AQ: 224 -> 192)
HOLD_S = 4.5                 # an instant without an answer keeps the singer named this near

SCHEMA_TABLE = """
CREATE TABLE IF NOT EXISTS vision (     -- A9T: Claude's table of the cameras, one per moment
    moment_id TEXT PRIMARY KEY,
    created_epoch REAL NOT NULL,
    cost_usd REAL NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);
"""

SYSTEM = """You help an automatic video editor cut a short vertical clip from a live music performance filmed by one or more synced cameras.

First you receive a reference picture: one camera's frame with the faces found in it enlarged. The performers are named by letter from left to right as they stand in that reference picture (face 1 = A, face 2 = B, ...). Keep these letters for the same people in every camera; a performer not in the reference gets the next free letter.

Then, for consecutive instants about a second apart, you receive one small frame from every camera, each followed by enlarged crops of the faces found in it. Every picture is labelled with its camera and instant. Look closely at the mouths in the face crops, in every camera that shows a face: a person singing has the mouth open at the microphone, in shapes that change from instant to instant; a microphone in front of a mouth can hide it in one camera while another camera shows it clearly.

Answer only what the pictures show; never guess.

1. performers: every performer's letter, ref_face (the number of this performer's face in the reference picture, counted left to right from 1; 0 when the performer is not in the reference picture) and a short visual description in Romanian (hair, hat, shirt), for example "omul cu pălăria neagră și haina verde" (an invented example: describe the people you see, never copy it).
2. states: for every instant and every performer, one of:
   - "singing": the mouth is open at a microphone, singing;
   - "mouth_closed": the face is seen and the mouth is closed (playing, listening);
   - "head_down": the head is bowed, the face hidden by the head or the hair;
   - "turned_away": the face is turned away from every camera;
   - "unknown": no camera shows enough of this performer's face at this instant to tell.
3. views: for every camera and instant, what the frame shows:
   - shows: "face" (one performer's face is the main subject: a close or medium shot), "both" (two or more performers in the frame, the wide view of the stage), "hands_on_instrument" (a close detail of hands playing an instrument, no face as subject), "nothing_usable" (blurred, black, a card, only a shirt or the top of a head, nobody);
   - who: the letters of the performers this frame shows (for hands: whose hands, if you can tell, else empty);
   - face_visible: true when the face of the main subject (for "both": of at least one performer) is seen with its eyes, not hidden by hair, not bowed down, not turned away; false otherwise;
   - face_whole: if a vertical 9:16 window, as tall as the frame, were cut around the main subject's face, would the face be whole: both eyes and from the eyebrows to the chin, not cut by any edge of the frame? Hair cut at the top is fine. false when no face is visible;
   - crops: for every enlarged face crop of this camera and instant, in order, the letter of the performer it shows, or "none" (not a performer, or cannot tell)."""


def config() -> dict:
    from engine.edit.plan import load_config
    return {**{"enabled": True, "model": claude.MODEL, "effort": claude.EFFORT, "timeout_s": 30.0,
               "every_s": 1.0, "max_instants": 24, "faces_per_frame": 3, "max_tokens": 16000,
               "chunk": 5, "parallel": 5, "deadline_s": 25.0},
            **(load_config().get("vision") or {}),
            "model": claude.MODEL, "effort": claude.EFFORT}  # AW: one place for both


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_TABLE)


# ---------------------------------------------------------------- when a call is allowed


def api_key() -> str | None:
    """AW: the one key loader (engine/core/claude.py)."""
    return claude.api_key()


def spent(conn: sqlite3.Connection) -> tuple[float, float]:
    """AW: the one ledger (the project's spend, every use)."""
    return claude.spent()[:2]


def vision_allowed(conn: sqlite3.Connection) -> tuple[bool, str]:
    cfg = config()
    if not cfg.get("enabled", True):
        return False, "privirea lui Claude asupra camerelor e oprită din configurare"
    ok, why = claude.allowed("vision")
    if not ok and "configurare" in why:
        return False, "privirea lui Claude asupra camerelor e oprită din configurare"
    return ok, why


# ---------------------------------------------------------------- the pictures


def instants(a: float, b: float, every: float, most: int) -> list[float]:
    """Show times across [a, b]: every `every` s from a + every/2, at most `most`."""
    n = max(1, min(most, int(math.floor((b - a) / every))))
    step = (b - a) / n
    return [round(a + step * (k + 0.5), 2) for k in range(n)]


def grab_full(conn: sqlite3.Connection, root: Path, source: c.Source, times: list[float]
              ) -> dict[float, np.ndarray]:
    """Full-size frames (1280 x 720) of the archive at the given show times, one
    short ffmpeg run per time on the archive segment that holds it (each starts
    on a key frame), four at a time. A time the archive does not cover, or a run
    that fails, is left out."""
    from concurrent.futures import ThreadPoolExecutor
    from engine.capture.media import ffmpeg_bin
    size = FULL_W * FULL_H * 3

    def one(t: float):
        st = t - source.offset_s
        row = conn.execute(
            "SELECT file FROM segments WHERE source_id=? AND track='archive' AND source_start <= ? "
            "AND source_end > ? ORDER BY idx LIMIT 1", (source.id, st, st)).fetchone()
        if row is None:
            return t, None
        cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-copyts",
               "-i", str((Path(root) / row["file"]).resolve()), "-an",
               "-vf", f"trim=start={max(st - 0.02, 0):.4f},scale={FULL_W}:{FULL_H},format=rgb24",
               "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        try:
            run = subprocess.run(cmd, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return t, None
        if run.returncode != 0 or len(run.stdout) < size:
            return t, None
        return t, np.frombuffer(run.stdout, dtype=np.uint8, count=size).reshape(FULL_H, FULL_W, 3)
    rows = [(t,) for t in times]
    with ThreadPoolExecutor(max_workers=4) as pool:
        got = list(pool.map(lambda r: one(*r), rows))
    return {t: fr for t, fr in got if fr is not None}


def grab_batch(conn: sqlite3.Connection, root: Path, source: c.Source, times: list[float]
               ) -> dict[float, np.ndarray]:
    """AQ: the same frames in one ffmpeg run per camera: the archive segments over
    the window read as one stream, and one frame kept at each show time (the frame
    whose time is within half a frame of it). When the count does not come out
    right (a hole, another frame rate), the one-run-per-time way above."""
    from engine.capture.media import ffmpeg_bin
    if not times:
        return {}
    fps = float(getattr(source, "fps", None) or 0) or 24000 / 1001
    half = 0.5 / fps
    st = [t - source.offset_s for t in times]
    rows = conn.execute(
        "SELECT file, source_start, source_end FROM segments WHERE source_id=? AND track='archive' "
        "AND source_end > ? AND source_start < ? ORDER BY idx", (source.id, min(st) - 0.1, max(st) + 0.1)
    ).fetchall()
    if not rows or any(b["source_start"] > a["source_end"] + 0.05 for a, b in zip(rows, rows[1:])):
        return grab_full(conn, root, source, times)
    files = "|".join(str((Path(root) / r["file"]).resolve()) for r in rows)
    pick = "+".join(f"between(t,{x - half:.4f},{x + half - 1e-4:.4f})" for x in st)
    size = FULL_W * FULL_H * 3
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-copyts",
           "-i", f"concat:{files}", "-an",
           "-vf", f"select='{pick}',scale={FULL_W}:{FULL_H},format=rgb24",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        run = subprocess.run(cmd, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return grab_full(conn, root, source, times)
    if run.returncode != 0 or len(run.stdout) != size * len(times):
        return grab_full(conn, root, source, times)
    return {t: np.frombuffer(run.stdout, dtype=np.uint8, count=size, offset=k * size).reshape(FULL_H, FULL_W, 3)
            for k, t in enumerate(times)}


def faces_of(frame: np.ndarray, most: int) -> list[tuple[float, float, float, float]]:
    """The largest faces (YuNet), as (x0, y0, x1, y1) normalised, left to right."""
    from engine.signals import people as pp
    det = pp.face_model()
    if det is None:
        return []
    import cv2
    _, found = det.detect(cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
    if found is None:
        return []
    keep = sorted((f for f in found if float(f[14]) >= 0.7), key=lambda f: -float(f[2] * f[3]))[:most]
    W, H = frame.shape[1], frame.shape[0]
    out = [(float(f[0]) / W, float(f[1]) / H, float(f[0] + f[2]) / W, float(f[1] + f[3]) / H)
           for f in keep]
    return sorted(out, key=lambda b: b[0])


def jpeg(img: np.ndarray, quality: int = 80) -> str:
    import cv2
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR),
                           [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return base64.standard_b64encode(buf.tobytes()).decode("ascii")


def face_crop(frame: np.ndarray, box) -> np.ndarray:
    import cv2
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    side = 1.8 * max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    a, b = int(max(cx - side / 2, 0)), int(min(cx + side / 2, W))
    t, u = int(max(cy - side / 2, 0)), int(min(cy + side / 2, H))
    return cv2.resize(frame[t:u, a:b], (FACE_PX, FACE_PX), interpolation=cv2.INTER_CUBIC)


def _labelled(text: str, img: np.ndarray, quality: int = 80) -> list[dict]:
    return [{"type": "text", "text": text},
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": jpeg(img, quality)}}]


def pictures(conn: sqlite3.Connection, root: Path, sources: list[c.Source], times: list[float],
             faces_per_frame: int) -> tuple[list[list[dict]], dict, list[dict]]:
    """AQ: the pictures of every instant (one list of content blocks per instant:
    every camera's small frame and its enlarged faces, labelled), what was sent
    (camera -> instant index -> face boxes), and the reference blocks: the frame
    with the most faces (ties: the earliest, then the first camera), its faces
    enlarged; the performers are lettered left to right as they stand there, so
    the requests of one moment, sent in parallel, use the same letters."""
    import cv2
    per: list[list[dict]] = [[] for _ in times]
    sent: dict = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:  # AQ: one run per camera, the cameras at once
        frames = dict(zip([s.id for s in sources],
                          pool.map(lambda s: grab_batch(conn, root, s, times), sources)))
    best = None  # (faces, -i, -camera order), camera, i, frame, boxes
    for i, t in enumerate(times):
        for n, s in enumerate(sources):
            fr = frames[s.id].get(t)
            if fr is None:
                continue
            small = cv2.resize(fr, (SMALL_W, int(SMALL_W * FULL_H / FULL_W)), interpolation=cv2.INTER_AREA)
            boxes = faces_of(fr, faces_per_frame)
            sent.setdefault(s.id, {})[i] = boxes
            key = (len(boxes), -i, -n)
            if best is None or key > best[0]:
                best = (key, s, i, fr, boxes)
            per[i] += _labelled(f"camera {s.id} (\"{s.name}\"), instant {i} (t = {t:.1f} s): "
                                f"the whole frame, {len(boxes)} enlarged face crop(s) follow", small)
            for k, box in enumerate(boxes):
                x = (box[0] + box[2]) / 2
                per[i] += _labelled(f"camera {s.id}, instant {i}: crop {k + 1} of {len(boxes)} from the "
                                    f"left (its centre at {x * 100:.0f} % of the frame's width)",
                                    face_crop(fr, box), 85)
    ref: list[dict] = []
    if best is not None:
        _, s, i, fr, boxes = best
        small = cv2.resize(fr, (SMALL_W, int(SMALL_W * FULL_H / FULL_W)), interpolation=cv2.INTER_AREA)
        ref += _labelled(f"REFERENCE picture: camera {s.id}, instant {i}. Its {len(boxes)} face(s), left "
                         f"to right, are performers " + ", ".join(PERFORMERS[:len(boxes)] or ["(none found: "
                         "letter the performers left to right as they stand here)"]) + ".", small)
        for k, box in enumerate(boxes[:len(PERFORMERS)]):
            ref += _labelled(f"REFERENCE: performer {PERFORMERS[k]}", face_crop(fr, box), 85)
    return per, sent, ref


# ---------------------------------------------------------------- the request


def answer_schema(cameras: list[str], idx: list[int]) -> dict:
    """AQ: per performer and instant a closed state; per camera and instant what it shows."""
    return {
        "type": "object", "additionalProperties": False,
        "required": ["performers", "states", "views"],
        "properties": {
            "performers": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["id", "ref_face", "looks"],
                "properties": {"id": {"type": "string", "enum": PERFORMERS},
                               "ref_face": {"type": "integer",
                                            "enum": list(range(len(PERFORMERS) + 1))},
                               "looks": {"type": "string"}}}},
            "states": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["i", "performer", "state"],
                "properties": {"i": {"type": "integer", "enum": idx},
                               "performer": {"type": "string", "enum": PERFORMERS},
                               "state": {"type": "string", "enum": STATES}}}},
            "views": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["camera", "i", "shows", "who", "face_visible", "face_whole", "crops"],
                "properties": {
                    "camera": {"type": "string", "enum": cameras},
                    "i": {"type": "integer", "enum": idx},
                    "shows": {"type": "string", "enum": KINDS},
                    "who": {"type": "array", "items": {"type": "string", "enum": PERFORMERS}},
                    "face_visible": {"type": "boolean"},
                    "face_whole": {"type": "boolean"},
                    "crops": {"type": "array", "items": {"type": "string", "enum": PERFORMERS + ["none"]}}}}},
        },
    }


def build_request(ref: list[dict], per: list[list[dict]], cameras: list[str], times: list[float],
                  idx: list[int], cfg: dict) -> dict:
    """One request for the instants `idx` of the moment (AQ: a moment is asked in a
    few parallel requests of `chunk` instants; the reference picture is the same in
    every one)."""
    intro = (f"The moment's instants here: {', '.join(str(i) for i in idx)} "
             f"(t = {', '.join(f'{times[i]:.1f}' for i in idx)} s), about a second apart, and "
             f"{len(cameras)} camera(s): {', '.join(cameras)}. Answer a state for every performer at "
             "every instant, and a view for every camera at every instant you were shown.")
    blocks = [b for i in idx for b in per[i]]
    return {
        "model": cfg["model"],
        "max_tokens": int(cfg["max_tokens"]),
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [{"type": "text", "text": intro}, *ref, *blocks]}],
        "output_config": {"effort": cfg["effort"],
                          "format": {"type": "json_schema", "schema": answer_schema(cameras, idx)}},
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
    }


def cost_usd(usage: dict, model: str) -> float:
    return claude.cost_usd(usage, model)


class VisionError(Exception):
    """No usable answer (Romanian message)."""


def _index(x, idx) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x in idx


def check(answer: dict, cameras: list[str], idx: list[int], sent: dict | None = None) -> dict:
    """The whole answer of one request, checked before anything is stored (review
    A9T no. 3): every view, state and performer must carry every field with an
    allowed value; one that does not makes the answer unusable. A13 (review AW
    no. 5): exactly, too: integer instants (not booleans), no camera or instant that
    was not asked, no view or state twice, and, with `sent` ({camera: {instant: …}}),
    a view for every frame that was sent."""
    if not isinstance(answer, dict):
        raise VisionError("răspunsul nu e un obiect")
    perf, states, views = answer.get("performers"), answer.get("states"), answer.get("views")
    if not isinstance(perf, list) or not isinstance(states, list) or not isinstance(views, list):
        raise VisionError("răspunsului îi lipsește o parte (interpreți, stări sau camere)")
    for p in perf:
        if not (isinstance(p, dict) and p.get("id") in PERFORMERS and isinstance(p.get("looks"), str)):
            raise VisionError("un interpret din răspuns nu are literă sau descriere")
        r = p.get("ref_face")
        if r is not None and (isinstance(r, bool) or r not in range(len(PERFORMERS) + 1)):
            raise VisionError("un interpret din răspuns are o poziție greșită în imaginea de referință")
    seen_states = set()
    for x in states:
        if not (isinstance(x, dict) and _index(x.get("i"), idx) and x.get("performer") in PERFORMERS
                and x.get("state") in STATES):
            raise VisionError("o stare din răspuns nu e întreagă")
        if (x["i"], x["performer"]) in seen_states:
            raise VisionError(f"starea interpretului {x['performer']} la clipa {x['i']} apare de două ori")
        seen_states.add((x["i"], x["performer"]))
    good = []
    seen = set()
    for v in views:
        if not isinstance(v, dict):
            raise VisionError("o cameră din răspuns nu e descrisă")
        if v.get("camera") not in cameras or not _index(v.get("i"), idx):
            raise VisionError(f"răspunsul descrie camera {v.get('camera')} la clipa {v.get('i')}, "
                              "care nu a fost cerută")
        if (v["camera"], v["i"]) in seen:
            raise VisionError(f"camera {v['camera']} la clipa {v['i']} apare de două ori")
        seen.add((v["camera"], v["i"]))
        if (v.get("shows") not in KINDS or not isinstance(v.get("who"), list)
                or any(p not in PERFORMERS for p in v["who"])
                or not isinstance(v.get("face_visible"), bool) or not isinstance(v.get("face_whole"), bool)
                or not isinstance(v.get("crops"), list) or any(p not in PERFORMERS + ["none"] for p in v["crops"])):
            raise VisionError(f"camera {v.get('camera')} la clipa {v.get('i')} nu are toate câmpurile")
        good.append(v)
    if not good:
        raise VisionError("răspunsul nu descrie nicio cameră")
    if sent is not None:
        missing = [(cam, i) for cam in cameras for i in idx if i in (sent.get(cam) or {})
                   and (cam, i) not in seen]
        if missing:
            cam, i = missing[0]
            raise VisionError(f"răspunsul nu descrie camera {cam} la clipa {i}, deși cadrul a fost trimis")
    return {"performers": perf, "states": states, "views": good}


def reference_faces(ref: list[dict]) -> int:
    """How many faces the reference picture names (one labelled block each)."""
    return sum(1 for b in ref if b.get("type") == "text"
               and str(b.get("text", "")).startswith("REFERENCE: performer"))


def reconcile(part: dict, n_faces: int | None = None) -> dict:
    """AF (review AQ no. 4): a chunk's letters put onto the letters fixed by the
    reference picture. A performer whose `ref_face` is k > 0 is letter k (A, B, ...)
    in every chunk, so chunks that swapped A and B agree again. A chunk whose mapping
    is ambiguous (two letters on one reference face, or a performer outside the
    reference taking a reference face's letter) raises VisionError and its instants
    go to the local measure. An answer without `ref_face` (stored before AF) is kept
    as it is. A12 (review AF, Codex): with `n_faces` (the faces in the reference
    picture) a position beyond them is refused, and the reference letters are
    reserved in every chunk: a performer outside the reference may not hold one."""
    perf = part["performers"]
    if not any("ref_face" in p for p in perf):
        return part
    if not all(isinstance(p.get("ref_face"), int) for p in perf):
        raise VisionError("nu toți interpreții au poziția din imaginea de referință")
    if len({p["id"] for p in perf}) != len(perf):
        raise VisionError("o literă e dată la doi interpreți")
    if n_faces is not None:
        if any(p["ref_face"] > n_faces for p in perf):
            raise VisionError("un interpret are o poziție care nu există în imaginea de referință")
        reserved = set(PERFORMERS[:n_faces])
        if any(p["ref_face"] == 0 and p["id"] in reserved for p in perf):
            raise VisionError("un interpret din afara imaginii de referință are litera unei fețe din ea")
    to: dict[str, str] = {}
    for p in perf:
        if p["ref_face"] > 0:
            to[p["id"]] = PERFORMERS[p["ref_face"] - 1]
    # performers outside the reference, and letters used but not described, keep theirs
    used = {x["performer"] for x in part["states"]} | {q for v in part["views"] for q in v["who"]} \
        | {q for v in part["views"] for q in v["crops"] if q != "none"} | {p["id"] for p in perf}
    for q in used:
        to.setdefault(q, q)
    if len(set(to.values())) != len(to):
        raise VisionError("literele interpreților nu se potrivesc cu imaginea de referință")
    if all(k == v for k, v in to.items()):
        return part
    m = lambda q: to.get(q, q)  # noqa: E731
    return {"performers": [{**p, "id": m(p["id"])} for p in perf],
            "states": [{**x, "performer": m(x["performer"])} for x in part["states"]],
            "views": [{**v, "who": [m(q) for q in v["who"]], "crops": [m(q) for q in v["crops"]]}
                      for v in part["views"]]}


def singers(states: list[dict], n: int) -> list[dict]:
    """AQ: who sings at each of n instants, from the states: the performer seen
    singing (two: the first letter, both kept in `all_singing`); "nobody" when every
    performer seen in the moment (a known state at least once: a letter given to a
    hand or a blur is not a performer) is seen not singing at that instant (mouth
    closed, head down, turned away); otherwise "unknown"."""
    by_i: dict[int, dict[str, str]] = {}
    for x in states:
        by_i.setdefault(x["i"], {})[x["performer"]] = x["state"]
    seen = sorted({x["performer"] for x in states if x["state"] != "unknown"})
    out = []
    for i in range(n):
        st = by_i.get(i, {})
        singing = sorted(p for p, v in st.items() if v == "singing")
        if singing:
            w = singing[0]
        elif seen and all(st.get(p) in NOT_SINGING for p in seen):
            w = "nobody"
        else:
            w = "unknown"
        out.append({"i": i, "singer": w, "all_singing": singing})
    return out


def derive(parts: list[dict], times: list[float], faces: dict) -> dict:
    """AQ: the answers of a moment's requests joined into the stored table, in the
    shape the planner and the judge read since A9T (`instants`: who sings at every
    instant; `views`: shows singer / other_performer / both / hands / nothing,
    people, face_whole, singer_third, singer_face), plus the new facts kept as
    they came (`states`; per view `kind`, `who`, `face_visible`, `crops`).
    An instant's singer: the performer seen singing (two: the one seen singing in
    more cameras' crops, then the first letter); "nobody" when every performer
    named in the moment is seen not singing (mouth closed, head down, turned
    away); otherwise "unknown"."""
    looks: dict[str, str] = {}
    for part in parts:
        for p in part["performers"]:
            looks.setdefault(p["id"], p["looks"])
    states = [x for part in parts for x in part["states"]]
    instants_ = singers(states, len(times))
    views = []
    for part in parts:
        for v in part["views"]:
            w = instants_[v["i"]]["singer"]
            kind, who = v["shows"], list(v["who"])
            if kind == "face":
                shows = "singer" if w in who else "other_performer"
            else:
                shows = kind
            boxes = ((faces.get(v["camera"]) or {}).get(v["i"]) or
                     (faces.get(v["camera"]) or {}).get(str(v["i"])) or [])
            crops = list(v["crops"])[:len(boxes)]
            k = next((n + 1 for n, p in enumerate(crops) if p == w), 0) if w in PERFORMERS else 0
            third = "none"
            if k:
                x = (boxes[k - 1][0] + boxes[k - 1][2]) / 2
                third = "left" if x < 1 / 3 else "right" if x > 2 / 3 else "centre"
            elif w in who and kind == "face":
                third = "centre"
            views.append({"camera": v["camera"], "i": v["i"], "shows": shows,
                          "people": who if kind in ("face", "both") else [],
                          "face_whole": v["face_whole"], "singer_third": third, "singer_face": k,
                          "kind": kind, "who": who, "face_visible": v["face_visible"], "crops": crops})
    perf = [{"id": p, "looks": looks.get(p, "")} for p in sorted(looks)]
    return {"performers": perf, "instants": instants_, "views": views, "states": states}


# ---------------------------------------------------------------- per moment


def evening_of(conn: sqlite3.Connection) -> str | None:
    return db.get_meta(conn, "started_at")


def stored(conn: sqlite3.Connection, moment_id: str) -> dict | None:
    """The answer kept for this moment of this evening (review A9T no. 1: an answer
    of another evening with the same moment id is never used)."""
    ensure_table(conn)
    row = conn.execute("SELECT data FROM vision WHERE moment_id=?", (moment_id,)).fetchone()
    if not row:
        return None
    data = json.loads(row["data"])
    if data.get("pending") or data.get("failed") or data.get("evening") != evening_of(conn):
        return None  # A13 (review AQ no. 2): a batch that failed whole is final, not a table
    return data


def claim(conn: sqlite3.Connection, moment_id: str) -> str:
    """Claim the moment's request atomically (review A9T no. 2): "mine" (go on),
    "done" (an answer is stored), "busy" (another process is asking now)."""
    ensure_table(conn)
    ev = evening_of(conn)
    with db.write(conn):
        row = conn.execute("SELECT created_epoch, data FROM vision WHERE moment_id=?",
                           (moment_id,)).fetchone()
        if row is not None:
            d = json.loads(row["data"])
            if d.get("evening") == ev:
                if not d.get("pending"):
                    return "done"
                if time.time() - row["created_epoch"] < CLAIM_S:
                    return "busy"
        conn.execute("INSERT OR REPLACE INTO vision(moment_id, created_epoch, cost_usd, data) "
                     "VALUES (?,?,0,?)", (moment_id, time.time(),
                                          json.dumps({"pending": True, "evening": ev, "pid": os.getpid()})))
    return "mine"


def claim_state(conn: sqlite3.Connection, moment_id: str) -> str | None:
    """"pending", "failed", "done" or None for this moment of this evening."""
    ensure_table(conn)
    row = conn.execute("SELECT data FROM vision WHERE moment_id=?", (moment_id,)).fetchone()
    if not row:
        return None
    d = json.loads(row["data"])
    if d.get("evening") != evening_of(conn):
        return None
    return "pending" if d.get("pending") else "failed" if d.get("failed") else "done"


def release(conn: sqlite3.Connection, moment_id: str) -> None:
    with db.write(conn):
        conn.execute("DELETE FROM vision WHERE moment_id=? AND json_extract(data, '$.pending') = 1",
                     (moment_id,))


def look(conn: sqlite3.Connection, root: Path, moment_id: str, sources: list[c.Source],
         a: float, b: float, note=None, stored_only: bool = False) -> dict | None:
    """Claude's table of the cameras for one moment: the stored one, else one new
    request (when allowed), else None (the local measure decides). `note(text)`
    writes to the journal."""
    have = stored(conn, moment_id)
    if have is not None or stored_only:  # review AW no. 3: a redo never asks again
        return have
    ok, why = vision_allowed(conn)
    if not ok:
        return None
    cfg = config()
    cams = [s for s in sources if s.capture_state != "refused"]
    if not cams:
        return None
    got = claim(conn, moment_id)
    if got == "done":
        return stored(conn, moment_id)
    if got == "busy":  # another process asks for this moment now: its answer, or the local measure
        end = time.monotonic() + float(cfg["timeout_s"]) + 5.0
        while time.monotonic() < end:
            time.sleep(0.5)
            have = stored(conn, moment_id)
            if have is not None or claim_state(conn, moment_id) == "failed":
                return have
        return None
    times = instants(a, b, float(cfg["every_s"]), int(cfg["max_instants"]))
    t0 = time.monotonic()
    replies: list = []
    asked = False  # A13: once a batch went out, its failure is final for this moment
    try:
        per, sent, ref = pictures(conn, root, cams, times, int(cfg["faces_per_frame"]))
        if not sent:
            raise VisionError("nicio cameră nu are imagine în fereastra fazei")
        ids = [s.id for s in cams if s.id in sent]
        n_faces = reference_faces(ref)
        # AQ: one request per `chunk` instants, all sent at once (the same reference
        # picture in each), so a dense table still comes back in about one request's time
        size = max(1, int(cfg.get("chunk", len(times))))
        chunks = [list(range(k, min(k + size, len(times)))) for k in range(0, len(times), size)]
        t_req = time.monotonic()

        def ask(idx):
            req = build_request(ref, per, ids, times, idx, cfg)
            try:
                reply = claude.request("vision", req, float(cfg["timeout_s"]), ref=moment_id,
                                       evening=evening_of(conn))
            except claude.ClaudeError as exc:
                return None, None, str(exc)
            try:
                return reply, reconcile(check(reply.answer, ids, idx, sent), n_faces), None
            except VisionError as exc:
                claude.reject(reply, str(exc))  # its cost stays counted
                return reply, None, str(exc)
        from concurrent.futures import ThreadPoolExecutor, wait
        # AF (review AQ no. 1): one shared deadline on the whole step; a chunk not back
        # by then is left to finish in its thread (claude.request settles its ledger row
        # itself) or is never started, and its instants go to the local measure
        pool = ThreadPoolExecutor(max_workers=max(1, int(cfg.get("parallel", 4))))
        asked = True
        futs = [pool.submit(ask, idx) for idx in chunks]
        done, late = wait(futs, timeout=float(cfg.get("deadline_s", 25.0)))
        pool.shutdown(wait=False, cancel_futures=True)
        got = [f.result() if f in done else (None, None, "a depășit timpul pasului") for f in futs]
        if late and note:
            note(f"Claude nu a răspuns la timp pentru {len(late)} din {len(futs)} bucăți ale fazei "
                 f"{moment_id}; clipele lor rămân pe măsura locală.")
        replies = [r for r, _, _ in got if r is not None]
        parts = [t for _, t, _ in got if t is not None]
        errors = [e for _, _, e in got if e]
        if not parts:
            raise VisionError(errors[0] if errors else "niciun răspuns")
        table = derive(parts, times, sent)
    except VisionError as exc:
        if asked:  # review AQ no. 2: no second full batch for this moment
            _record(conn, moment_id, {"moment_id": moment_id, "evening": evening_of(conn),
                                      "failed": True, "reason": str(exc),
                                      "cost_usd": round(sum(r.cost_usd for r in replies), 5)})
        else:
            release(conn, moment_id)
        if note:
            note(f"Camerele fazei {moment_id} nu au putut fi privite de Claude ({exc}); "
                 "decide măsura locală.")
        return None
    except Exception as exc:  # noqa: BLE001  never stops the edit
        release(conn, moment_id)
        if note:
            note(f"Camerele fazei {moment_id} nu au putut fi privite de Claude "
                 f"({type(exc).__name__}: {exc}); decide măsura locală.")
        return None
    secs = time.monotonic() - t0
    usage: dict = {}
    for r in replies:
        for k, v in (r.usage or {}).items():
            usage[k] = usage.get(k, 0) + int(v or 0)
    images = sum(1 for blocks in per for x in blocks if x["type"] == "image")
    data = {"moment_id": moment_id, "evening": evening_of(conn), "times": times, "cameras": ids,
            "faces": sent, **table, "model": cfg["model"], "effort": cfg["effort"], "usage": usage,
            "cost_usd": round(sum(r.cost_usd for r in replies), 5), "seconds": round(secs, 2),
            "request_s": round(time.monotonic() - t_req, 2),
            "requests": len(chunks), "failed_requests": len(errors),
            "request_latency_s": [round(r.latency_s, 2) for r in replies],
            "images": images + len([x for x in ref if x["type"] == "image"]) * len(chunks)}
    data = json.loads(json.dumps(data, ensure_ascii=False))  # as it is read back (string keys)
    _record(conn, moment_id, data)
    if note:
        n_in = usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
        note(f"Claude a privit camerele fazei {moment_id}: {data['images']} imagini în "
             f"{len(chunks)} cereri, {n_in} + {usage.get('output_tokens', 0)} tokeni, "
             f"{data['cost_usd']:.3f} $, {secs:.1f} s; ".replace(".", ",") + describe(data) + ".")
    return data


def _record(conn, moment_id, data) -> None:
    """The answer kept with the moment (its cost is in the one ledger)."""
    ensure_table(conn)
    with db.write(conn):
        conn.execute("INSERT OR REPLACE INTO vision(moment_id, created_epoch, cost_usd, data) "
                     "VALUES (?,?,?,?)", (moment_id, time.time(), data.get("cost_usd", 0.0),
                                          json.dumps(data, ensure_ascii=False)))


def describe(data: dict) -> str:
    """Who sings, in Romanian, for the journal."""
    looks = {p["id"]: p["looks"] for p in data.get("performers", [])}
    who = [x["singer"] for x in sorted(data.get("instants", []), key=lambda x: x["i"])]
    named = [w for w in who if w in looks]
    if not named:
        return "nu se vede cine cântă"
    top = max(set(named), key=lambda w: (named.count(w), w))
    return f"cântă {looks[top]} ({named.count(top)} din {len(who)} clipe)"


# ---------------------------------------------------------------- the planner's reading


class Table:
    """The answer read as a table per source and time range."""

    def __init__(self, data: dict):
        self.times = data["times"]
        self.looks = {p["id"]: p["looks"] for p in data.get("performers", [])}
        said = {x["i"]: x["singer"] for x in data.get("instants", [])}
        if data.get("states"):  # AQ: the stored states are the facts; the singer is read from them
            said = {x["i"]: x["singer"] for x in singers(data["states"], len(self.times))}
        # AQ: a dense table (an instant about every second, with a state per performer)
        # is read as it is; the A9T one (every ~2 s) is held over a phrase as before
        steps = [b - a for a, b in zip(self.times, self.times[1:])]
        self.step = (sorted(steps)[len(steps) // 2] if steps else 2.0)
        self.dense = "states" in data and self.step <= 1.5
        hold = 1.5 if self.dense else HOLD_S
        # held over a phrase: an instant where Claude could not tell (a breath between
        # lines, a bowed head) keeps the singer named at the nearest instant within
        # `hold`; "nobody" stays nobody
        self.said = said
        self.singer = {}
        for i, t in enumerate(self.times):
            w = said.get(i, "unknown")
            if w == "unknown":
                named = [(abs(self.times[j] - t), j) for j, x in said.items()
                         if x in PERFORMERS and abs(self.times[j] - t) <= hold]
                if named:
                    w = said[min(named)[1]]
            self.singer[i] = w
        self.view: dict[tuple[str, int], dict] = {(v["camera"], v["i"]): v for v in data.get("views", [])}
        self.cameras = set(data.get("cameras", []))
        self.faces = data.get("faces") or {}
        self.states = data.get("states") or []

    def near(self, a: float, b: float) -> list[int]:
        """The instants inside [a - 1, b + 1] (dense: [a - 0.3, b + 0.3]), else the nearest one."""
        m = 0.3 if self.dense else 1.0
        got = [i for i, t in enumerate(self.times) if a - m <= t <= b + m]
        if got:
            return got
        mid = (a + b) / 2
        return [min(range(len(self.times)), key=lambda i: abs(self.times[i] - mid))]

    def views(self, sid: str, a: float, b: float) -> list[dict]:
        return [self.view[(sid, i)] for i in self.near(a, b) if (sid, i) in self.view]

    def covers(self, sid: str, a: float, b: float) -> bool:
        """A12 (review AQ no. 3, AF no. 2): a valid answer describes this camera at an
        instant of [a, b]. Where none does (a request that missed the deadline, or was
        refused), the planner scores and frames this camera as without the table."""
        return sid in self.cameras and bool(self.views(sid, a, b))

    def who_sings(self, a: float, b: float) -> str:
        """The performer singing over [a, b] (held over the phrase: the most named
        among the instants in it), "nobody" or "unknown"."""
        said = [self.singer.get(i, "unknown") for i in self.near(a, b)]
        named = [w for w in said if w in PERFORMERS]
        if self.dense and named and len(named) * 2 < len(said) and said.count("nobody") > len(named):
            return "nobody"  # AQ: a sung instant or two at the edge of a quiet bar
        if named:
            return max(set(named), key=lambda w: (named.count(w), w))
        if said and said.count("nobody") * 2 > len(said):
            return "nobody"
        return "unknown"

    def shows(self, sid: str, a: float, b: float) -> str | None:
        vs = self.views(sid, a, b)
        if not vs:
            return None
        kinds = [v["shows"] for v in vs]
        return max(set(kinds), key=lambda k: (kinds.count(k), -SHOWS.index(k)))

    def unusable(self, sid: str, a: float, b: float) -> bool:
        vs = self.views(sid, a, b)
        return bool(vs) and all(v["shows"] == "nothing_usable" for v in vs)

    def third(self, sid: str, a: float, b: float) -> str | None:
        ts = [v["singer_third"] for v in self.views(sid, a, b) if v["singer_third"] != "none"]
        return max(set(ts), key=lambda k: (ts.count(k), k)) if ts else None

    def singer_x(self, sid: str, a: float, b: float) -> float | None:
        """Where the singer's face is across this camera's frame over [a, b]: the
        centre of the face crop Claude named (median), else the third's centre."""
        def at(i):
            v = self.view.get((sid, i))
            if v is None:
                return None
            boxes = (self.faces.get(sid) or {}).get(str(i)) or (self.faces.get(sid) or {}).get(i) or []
            k = v.get("singer_face", 0)
            if self.said.get(i) not in PERFORMERS:
                return None  # Claude could not tell who sings here: its side means nothing
            if 1 <= k <= len(boxes):
                return (boxes[k - 1][0] + boxes[k - 1][2]) / 2
            if v["singer_third"] in ("left", "centre", "right"):
                return {"left": 1 / 6, "centre": 0.5, "right": 5 / 6}[v["singer_third"]]
            return None
        xs = [x for x in (at(i) for i in self.near(a, b)) if x is not None]
        if not xs:
            # the singer held over the phrase, between two lines: where the same singer
            # was seen in this camera at the nearest instants (a seated player stays put)
            who = self.who_sings(a, b)
            mid = (a + b) / 2
            same = sorted((abs(self.times[i] - mid), i) for i in range(len(self.times))
                          if self.said.get(i) == who and at(i) is not None)
            xs = [at(i) for _, i in same[:3]]
        return sorted(xs)[len(xs) // 2] if xs else None

    def face_whole(self, sid: str, a: float, b: float) -> float | None:
        vs = [v for v in self.views(sid, a, b) if v["shows"] in ("singer", "other_performer", "both")]
        return sum(1 for v in vs if v["face_whole"]) / len(vs) if vs else None

    def sings_in(self, sid: str, a: float, b: float) -> bool | None:
        """Does this camera show the singer over [a, b]? None: nobody sings / unknown."""
        who = self.who_sings(a, b)
        if who not in PERFORMERS:
            return None
        vs = self.views(sid, a, b)
        if not vs:
            return None
        # the held singer in the picture counts, even at an instant between two lines
        good = sum(1 for v in vs if v["shows"] in ("singer", "both") or who in v.get("people", []))
        return good * 2 >= len(vs)

    # ------------------------------------------------------------ AQ: the dense table

    def singing_at(self, i: int) -> str:
        """Who sings at instant i, as said (dense) or held (A9T)."""
        return self.singer.get(i, "unknown")

    def kind(self, v: dict) -> str:
        """What a view shows, in the AQ words (face / both / hands / nothing)."""
        if "kind" in v:
            return v["kind"]
        return "face" if v["shows"] in ("singer", "other_performer") else v["shows"]

    def hidden(self, sid: str, a: float, b: float) -> float:
        """The share of the instants of [a, b] at which this camera's main subject is a
        face that cannot be seen (bowed, hidden by hair, turned away)."""
        vs = self.views(sid, a, b)
        if not vs:
            return 0.0
        return sum(1 for v in vs if self.kind(v) == "face" and v.get("face_visible") is False) / len(vs)

    def worth(self, sid: str, a: float, b: float) -> float:
        """The share of the instants of [a, b] at which this camera shows something to
        look at: a visible face, hands playing, or the performers together."""
        vs = self.views(sid, a, b)
        if not vs:
            return 0.0
        def good(v):
            k = self.kind(v)
            return k == "hands_on_instrument" or (k in ("face", "both") and v.get("face_visible", True))
        return sum(1 for v in vs if good(v)) / len(vs)

    def per_instant(self, sid: str, a: float, b: float) -> list[tuple[str, dict]]:
        """(who sings, the view) at every instant of [a, b] this camera answered."""
        return [(self.singing_at(i), self.view[(sid, i)]) for i in self.near(a, b) if (sid, i) in self.view]

    def performer_x(self, sid: str, p: str, a: float, b: float) -> float | None:
        """Where performer p's face is across this camera over [a, b]: the median centre
        of the face crops Claude named as p (at the nearest instants when none in [a, b])."""
        def xs(idx):
            out = []
            for i in idx:
                v = self.view.get((sid, i))
                boxes = (self.faces.get(sid) or {}).get(str(i)) or (self.faces.get(sid) or {}).get(i) or []
                for k, q in enumerate((v or {}).get("crops") or []):
                    if q == p and k < len(boxes):
                        out.append((boxes[k][0] + boxes[k][2]) / 2)
            return out
        got = xs(self.near(a, b))
        if not got:
            mid = (a + b) / 2
            got = xs(sorted(range(len(self.times)), key=lambda i: abs(self.times[i] - mid))[:4])
        return sorted(got)[len(got) // 2] if got else None

    def visible_x(self, sid: str, a: float, b: float) -> float | None:
        """AQ, while nobody sings: where the performer most seen with the face visible
        (mouth closed or singing, not bowed or turned away) over [a, b] is in this camera."""
        idx = set(self.near(a, b))
        score: dict[str, int] = {}
        for x in self.states:
            if x["i"] in idx:
                score[x["performer"]] = score.get(x["performer"], 0) + (x["state"] in ("singing", "mouth_closed"))
        for p in sorted(score, key=lambda q: (-score[q], q)):
            if score[p] == 0:
                break
            x = self.performer_x(sid, p, a, b)
            if x is not None:
                return x
        return None

    def bowed_at(self, i: int) -> bool:
        """Is a performer's head bowed or turned away at instant i?"""
        return any(x["i"] == i and x["state"] in ("head_down", "turned_away") for x in self.states)

