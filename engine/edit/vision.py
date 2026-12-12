"""What every camera shows, asked of Claude before a moment is planned (block A9T,
decision of the people at 16:55, D8 "da").

One request per moment. For a handful of instants across the moment's window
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

No call, and the local measure instead (`vision_allowed`): with GREFIER_NO_CALLS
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
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PRICES = {"claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}}
SHOWS = ["singer", "other_performer", "both", "hands_on_instrument", "nothing_usable"]
THIRDS = ["left", "centre", "right", "none"]
PERFORMERS = ["A", "B", "C", "D"]
FULL_W, FULL_H = 1280, 720   # frames are read at this size (YuNet's input, A9)
SMALL_W = 480                # the whole frame sent at this width
FACE_PX = 224                # an enlarged face crop
HOLD_S = 4.5                 # an instant without an answer keeps the singer named this near

SCHEMA_TABLE = """
CREATE TABLE IF NOT EXISTS vision (     -- A9T: Claude's table of the cameras, one per moment
    moment_id TEXT PRIMARY KEY,
    created_epoch REAL NOT NULL,
    cost_usd REAL NOT NULL DEFAULT 0,
    data TEXT NOT NULL
);
"""

SYSTEM = """You help an automatic video editor cut a short vertical clip from a live music performance filmed by several synced cameras.

You receive, for a few instants of the same short moment, one small frame from every camera, each followed by enlarged crops of the faces found in it. Every picture is labelled with its camera and instant. Look closely at the mouths in the face crops: a person singing has the mouth open in shapes that change from instant to instant; a microphone in front of a mouth hides it.

Answer only what the pictures show. When you cannot tell who sings at an instant, say "unknown"; never guess.

1. performers: name each distinct performer you see across all cameras with a letter (A, B, ...) and a short visual description in Romanian (hair, hat, shirt), for example "bărbatul cu părul lung și cămașa albă cu dungi". The same person keeps the same letter in every camera.
2. instants: for each instant, who sings: the performer's letter, "nobody" if nobody is singing, or "unknown".
3. views: for each camera and instant:
   - shows: "singer" (the person singing at that instant is the main subject), "other_performer" (the main subject is a performer who is not singing), "both" (the singer and the other performers are all visible and recognisable), "hands_on_instrument" (a close detail of hands playing, no face as subject), "nothing_usable" (blurred, black, a card, only a shirt or the top of a head, nobody).
   - people: the letters of the performers whose face is visible.
   - face_whole: if a vertical 9:16 window, as tall as the frame, were cut around the main subject's face, would the face be whole: both eyes and from the eyebrows to the chin, not cut by any edge of the frame? Hair cut at the top is fine. false when no face is visible.
   - singer_third: on which third of the frame (left, centre, right) the singing person's face is, or "none" if the singer is not visible in this frame.
   - singer_face: the number of the enlarged face crop of this camera and instant that shows the singer (1, 2, ...), or 0 if none of them does."""


def config() -> dict:
    from engine.edit.plan import load_config
    return {**{"enabled": True, "model": "claude-opus-5-5", "effort": "low", "timeout_s": 30.0,
               "every_s": 2.0, "max_instants": 9, "faces_per_frame": 2, "max_tokens": 16000},
            **(load_config().get("vision") or {})}


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_TABLE)


# ---------------------------------------------------------------- when a call is allowed


def api_key() -> str | None:
    """ANTHROPIC_API_KEY from the environment, else from the work copy's `.env`
    (git-ignored). Never printed or logged."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.strip().partition("=")
            if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
                return v.strip().strip('"').strip("'")
    return None


def spent(conn: sqlite3.Connection) -> tuple[float, float]:
    """Dollars spent by this evening's calls (the Redactor's and these), total and
    in the last hour (D3: 60 $ in total, 6 $ per hour)."""
    from engine.moments.live import spent as evening_spent
    ensure_table(conn)
    try:
        return evening_spent(conn)
    except sqlite3.OperationalError:  # an evening without the Redactor's table
        t = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM vision").fetchone()[0]
        h = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM vision WHERE created_epoch > ?",
                         (time.time() - 3600,)).fetchone()[0]
        return float(t), float(h)


def vision_allowed(conn: sqlite3.Connection) -> tuple[bool, str]:
    from engine.moments import editor
    cfg = config()
    if os.environ.get(editor.NO_CALLS_ENV) and not (
            os.environ.get("GREFIER_VISION_ALLOWED") == "1" and "PYTEST_CURRENT_TEST" not in os.environ):
        # tests and ./smoke never call; a measuring run may, only with --vision typed
        return False, "rularea aceasta (teste, testul scurt, măsurare) nu cheamă API-ul"
    if not cfg.get("enabled", True) or os.environ.get("GREFIER_VISION", "1") == "0":
        return False, "privirea lui Claude asupra camerelor e oprită din configurare"
    if not api_key():
        return False, "lipsește cheia ANTHROPIC_API_KEY"
    total, hour = spent(conn)
    if total >= editor.CAP_TOTAL_USD or hour >= editor.CAP_HOUR_USD:
        return False, f"plafonul de cost e atins ({total:.2f} $ în total, {hour:.2f} $ în ultima oră)"
    return True, ""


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


def pictures(conn: sqlite3.Connection, root: Path, sources: list[c.Source], times: list[float],
             faces_per_frame: int) -> tuple[list[dict], dict]:
    """The request's content blocks (labels and images) and what was sent
    (camera -> instant index -> face boxes), for the answer's reading."""
    import cv2
    blocks: list[dict] = []
    sent: dict = {}
    frames = {s.id: grab_full(conn, root, s, times) for s in sources}
    for i, t in enumerate(times):
        for s in sources:
            fr = frames[s.id].get(t)
            if fr is None:
                continue
            small = cv2.resize(fr, (SMALL_W, int(SMALL_W * FULL_H / FULL_W)), interpolation=cv2.INTER_AREA)
            boxes = faces_of(fr, faces_per_frame)
            sent.setdefault(s.id, {})[i] = boxes
            blocks.append({"type": "text", "text": f"camera {s.id} (\"{s.name}\"), instant {i} "
                                                    f"(t = {t:.1f} s): the whole frame"})
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": jpeg(small)}})
            for k, box in enumerate(boxes):
                x = (box[0] + box[2]) / 2
                blocks.append({"type": "text", "text": f"camera {s.id}, instant {i}: face {k + 1} of "
                                                        f"{len(boxes)} from the left, enlarged (its centre "
                                                        f"at {x * 100:.0f} % of the frame's width)"})
                blocks.append({"type": "image", "source": {"type": "base64",
                                                           "media_type": "image/jpeg",
                                                           "data": jpeg(face_crop(fr, box), 85)}})
    return blocks, sent


# ---------------------------------------------------------------- the request


def answer_schema(cameras: list[str], n: int) -> dict:
    return {
        "type": "object", "additionalProperties": False,
        "required": ["performers", "instants", "views"],
        "properties": {
            "performers": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["id", "looks"],
                "properties": {"id": {"type": "string", "enum": PERFORMERS},
                               "looks": {"type": "string"}}}},
            "instants": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["i", "singer"],
                "properties": {"i": {"type": "integer", "enum": list(range(n))},
                               "singer": {"type": "string",
                                          "enum": PERFORMERS + ["nobody", "unknown"]}}}},
            "views": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["camera", "i", "shows", "people", "face_whole", "singer_third",
                             "singer_face"],
                "properties": {
                    "camera": {"type": "string", "enum": cameras},
                    "i": {"type": "integer", "enum": list(range(n))},
                    "shows": {"type": "string", "enum": SHOWS},
                    "people": {"type": "array", "items": {"type": "string", "enum": PERFORMERS}},
                    "face_whole": {"type": "boolean"},
                    "singer_third": {"type": "string", "enum": THIRDS},
                    "singer_face": {"type": "integer", "enum": [0, 1, 2, 3]}}}},
        },
    }


def build_request(blocks: list[dict], cameras: list[str], times: list[float], cfg: dict) -> dict:
    intro = (f"The moment has {len(times)} instants (0 to {len(times) - 1}) and "
             f"{len(cameras)} camera(s): {', '.join(cameras)}. Answer for every camera and every "
             "instant you were shown.")
    return {
        "model": cfg["model"],
        "max_tokens": int(cfg["max_tokens"]),
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [{"type": "text", "text": intro}, *blocks]}],
        "output_config": {"effort": cfg["effort"],
                          "format": {"type": "json_schema", "schema": answer_schema(cameras, len(times))}},
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
    }


def cost_usd(usage: dict, model: str) -> float:
    p = PRICES.get(model, PRICES["claude-opus-5-5"])
    return round((usage.get("input_tokens", 0) * p["input"] + usage.get("output_tokens", 0) * p["output"]
                  + usage.get("cache_read_input_tokens", 0) * p["cache_read"]
                  + usage.get("cache_creation_input_tokens", 0) * p["cache_write"]) / 1e6, 6)


class VisionError(Exception):
    """No usable answer (Romanian message)."""


def client():
    """The SDK client (replaced by a fake in the tests; no test calls the API)."""
    import anthropic
    return anthropic.Anthropic(api_key=api_key())


def call(request: dict, timeout_s: float) -> tuple[dict, dict]:
    """One request. Returns (answer, usage); raises VisionError on a refusal, a cut
    answer, a timeout or anything else (the caller falls back to the local measure)."""
    import anthropic
    try:
        resp = client().with_options(timeout=timeout_s, max_retries=0).beta.messages.create(**request)
    except anthropic.APITimeoutError:
        raise VisionError(f"Claude nu a răspuns în {timeout_s:.0f} s") from None
    except anthropic.APIStatusError as exc:
        raise VisionError(f"API-ul a răspuns cu {exc.status_code}") from None
    except anthropic.APIConnectionError:
        raise VisionError("nu există legătură cu API-ul") from None
    u = getattr(resp, "usage", None)
    usage = {k: int(getattr(u, k, 0) or 0) for k in
             ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    if resp.stop_reason == "refusal":
        raise VisionError("Claude a refuzat cererea", usage)
    if resp.stop_reason != "end_turn":
        raise VisionError(f"răspunsul s-a oprit la „{resp.stop_reason}”", usage)
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), None)
    if not text:
        raise VisionError("răspunsul nu are text", usage)
    try:
        return json.loads(text), usage
    except json.JSONDecodeError:
        raise VisionError("răspunsul nu e JSON valid", usage) from None


def check(answer: dict, cameras: list[str], n: int) -> dict:
    """Keep the views and instants that name a known camera and instant."""
    views = [v for v in answer.get("views", []) if v.get("camera") in cameras and 0 <= v.get("i", -1) < n]
    inst = [x for x in answer.get("instants", []) if 0 <= x.get("i", -1) < n]
    if not views:
        raise VisionError("răspunsul nu descrie nicio cameră")
    return {"performers": answer.get("performers", []), "instants": inst, "views": views}


# ---------------------------------------------------------------- per moment


def stored(conn: sqlite3.Connection, moment_id: str) -> dict | None:
    ensure_table(conn)
    row = conn.execute("SELECT data FROM vision WHERE moment_id=?", (moment_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def look(conn: sqlite3.Connection, root: Path, moment_id: str, sources: list[c.Source],
         a: float, b: float, note=None) -> dict | None:
    """Claude's table of the cameras for one moment: the stored one, else one new
    request (when allowed), else None (the local measure decides). `note(text)`
    writes to the journal."""
    have = stored(conn, moment_id)
    if have is not None:
        return have
    ok, why = vision_allowed(conn)
    if not ok:
        return None
    cfg = config()
    cams = [s for s in sources if s.capture_state != "refused"]
    if not cams:
        return None
    times = instants(a, b, float(cfg["every_s"]), int(cfg["max_instants"]))
    t0 = time.monotonic()
    usage: dict = {}
    try:
        blocks, sent = pictures(conn, root, cams, times, int(cfg["faces_per_frame"]))
        if not sent:
            raise VisionError("nicio cameră nu are imagine în fereastra fazei")
        ids = [s.id for s in cams if s.id in sent]
        req = build_request(blocks, ids, times, cfg)
        t_req = time.monotonic()
        try:
            answer, usage = call(req, float(cfg["timeout_s"]))
        except VisionError as exc:
            usage = exc.args[1] if len(exc.args) > 1 else {}
            raise
        table = check(answer, ids, len(times))
    except VisionError as exc:
        _record(conn, moment_id, None, usage, cfg["model"], time.monotonic() - t0, str(exc.args[0]))
        if note:
            note(f"Camerele fazei {moment_id} nu au putut fi privite de Claude ({exc.args[0]}); "
                 "decide măsura locală.")
        return None
    except Exception as exc:  # noqa: BLE001  never stops the edit
        if note:
            note(f"Camerele fazei {moment_id} nu au putut fi privite de Claude "
                 f"({type(exc).__name__}: {exc}); decide măsura locală.")
        return None
    secs = time.monotonic() - t0
    data = {"moment_id": moment_id, "times": times, "cameras": ids, "faces": sent, **table,
            "model": cfg["model"], "effort": cfg["effort"], "usage": usage,
            "cost_usd": cost_usd(usage, cfg["model"]), "seconds": round(secs, 2),
            "request_s": round(time.monotonic() - t_req, 2),
            "images": sum(1 for x in blocks if x["type"] == "image")}
    data = json.loads(json.dumps(data, ensure_ascii=False))  # as it is read back (string keys)
    _record(conn, moment_id, data, usage, cfg["model"], secs, None)
    if note:
        n_in = usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
        note(f"Claude a privit camerele fazei {moment_id}: {data['images']} imagini, "
             f"{n_in} + {usage.get('output_tokens', 0)} tokeni, "
             f"{data['cost_usd']:.3f} $, {secs:.1f} s; ".replace(".", ",") + describe(data) + ".")
    return data


def _record(conn, moment_id, data, usage, model, secs, error) -> None:
    """A good answer is kept with the moment; a failed request only counts its cost."""
    cost = cost_usd(usage or {}, model)
    ensure_table(conn)
    with db.write(conn):
        if data is not None:
            conn.execute("INSERT OR REPLACE INTO vision(moment_id, created_epoch, cost_usd, data) "
                         "VALUES (?,?,?,?)", (moment_id, time.time(), cost,
                                              json.dumps(data, ensure_ascii=False)))
        elif cost > 0:
            conn.execute("INSERT OR REPLACE INTO vision(moment_id, created_epoch, cost_usd, data) "
                         "VALUES (?,?,?,?)", (f"{moment_id}:failed:{time.time():.0f}", time.time(),
                                              cost, json.dumps({"error": error, "usage": usage})))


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
        # held over a phrase: an instant where Claude could not tell (a breath between
        # lines, a bowed head) keeps the singer named at the nearest instant within
        # HOLD_S; "nobody" stays nobody
        self.said = said
        self.singer = {}
        for i, t in enumerate(self.times):
            w = said.get(i, "unknown")
            if w == "unknown":
                named = [(abs(self.times[j] - t), j) for j, x in said.items()
                         if x in PERFORMERS and abs(self.times[j] - t) <= HOLD_S]
                if named:
                    w = said[min(named)[1]]
            self.singer[i] = w
        self.view: dict[tuple[str, int], dict] = {(v["camera"], v["i"]): v for v in data.get("views", [])}
        self.cameras = set(data.get("cameras", []))
        self.faces = data.get("faces") or {}

    def near(self, a: float, b: float) -> list[int]:
        """The instants inside [a - 1, b + 1], else the nearest one."""
        got = [i for i, t in enumerate(self.times) if a - 1.0 <= t <= b + 1.0]
        if got:
            return got
        mid = (a + b) / 2
        return [min(range(len(self.times)), key=lambda i: abs(self.times[i] - mid))]

    def views(self, sid: str, a: float, b: float) -> list[dict]:
        return [self.view[(sid, i)] for i in self.near(a, b) if (sid, i) in self.view]

    def who_sings(self, a: float, b: float) -> str:
        """The performer singing over [a, b] (held over the phrase: the most named
        among the instants in it), "nobody" or "unknown"."""
        said = [self.singer.get(i, "unknown") for i in self.near(a, b)]
        named = [w for w in said if w in PERFORMERS]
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
