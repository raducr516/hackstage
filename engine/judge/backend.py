"""Backends that answer the closed questions about the frames of one clip.

A backend has one job: given the chosen frames of a clip (in cut order, each
labelled with its cut number), return the closed answers for every frame. The
verdict never comes from the backend; the rule in rules.py decides from the
answers, and the model's overall opinion is never asked for.

`ClaudeBackend` sends one request per clip to Claude (decision of 12 Dec,
16:38): only small JPEG frames of the finished clip leave the laptop, never
sound, source files or file names. It reuses the Redactor's switches, prices,
cap and response check by import (engine/moments/editor.py, engine/moments/live.py).
Any other backend (for example a local model) implements `ask` the same way.
"""
from __future__ import annotations

import base64
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


SHOWS = ("face", "hands_on_instrument", "instrument", "several_people",
         "whole_person", "clothing_or_body", "hair", "blur", "background", "slate")
BOOL_KEYS = ("slate", "person", "face", "eyes_inside", "mouth_chin_inside", "edge_cuts_face",
             "singing")

# AJ: the questions follow the people's taste and the planner's rule (A9T): a face
# is whole when both eyes, the mouth and the chin are inside the picture and no
# side edge crosses it; hair or the top of the head cut by the frame does not
# matter. Each question is about one visible fact, asked positively, so that a
# careful person gives the same answer twice. The schema is built from BOOL_KEYS.
SYSTEM = (
    "You check frames cut from a finished vertical (9:16) concert video, before it is posted. "
    "For every frame, answer closed questions about what is visible; describe only what you see. "
    "The main face is the largest human face in the frame, if any. Questions, per frame:\n"
    "- slate: is a film clapperboard (slate) or another film-production object (a crew member's "
    "equipment held in front of the lens) visible, even partly?\n"
    "- person: is any person visible, even partly?\n"
    "- face: is at least part of a human face (eyes, nose or mouth) visible?\n"
    "- eyes_inside: are both eyes of the main face inside the picture? Open or closed eyes, eyes "
    "under hair or in shadow, and the far eye hidden by the turn of the head in a profile all "
    "count as inside, and so does an eye close to an edge. Answer false when an edge of the "
    "picture (top, left or right) cuts through an eye, when an eye lies beyond an edge, or when "
    "there is no face.\n"
    "- mouth_chin_inside: are the mouth and the chin of the main face inside the picture? False "
    "when there is no face.\n"
    "- edge_cuts_face: does any edge of the picture (left, right or top) cut through the eyes, "
    "the nose or the mouth of the main face, so that part of them is outside the picture? A face "
    "close to an edge but whole does not count. A cheek, an ear, the jaw or hair touching or "
    "crossing an edge does not count; hair, the forehead or the top of the head cut by the top "
    "edge is normal for a close-up and does not count either, as long as the eyes are below it.\n"
    "- shows: what the frame mainly shows. face: a close shot whose main subject is one face. "
    "hands_on_instrument: a close shot of hands playing an instrument. instrument: an instrument "
    "without hands. several_people: two or more people. whole_person: one person seen from "
    "further away (head and body). clothing_or_body: only clothing or a body, no face. hair: "
    "only hair or the back or top of a head, no face. blur: an image so blurred or dark that "
    "you cannot tell what it shows at all (a shallow-focus shot in which a person, hands or an "
    "instrument can still be recognised is not blur). background: no person, only the room. slate: a clapperboard.\n"
    "- singing: is a person singing at a microphone with the mouth open?\n"
    "Answer for every frame, in the order given, with its frame number."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "frames": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "frame": {"type": "integer"},
                    **{k: {"type": "boolean"} for k in BOOL_KEYS if k != "singing"},
                    "shows": {"type": "string", "enum": list(SHOWS)},
                    "singing": {"type": "boolean"},
                },
                "required": ["frame", *BOOL_KEYS, "shows"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["frames"],
    "additionalProperties": False,
}


# The look past the end (block end-check): asked only when frames from the seconds
# after the clip's end are sent along, in the same request. The per-frame questions
# above are not changed; these frames are never answered as frames of the clip.
AFTER_TEXT = (
    "The frames marked \"after the end of the clip\" come from the same camera in the "
    "seconds right after the clip ends; they are NOT part of the clip: do not list them in "
    "\"frames\". Look at the clip's last frames and at those after-frames, then answer once "
    "in \"after_end\": ends_mid_action: is the clip cut while something more than plain "
    "performing is going on, a distinct action or an interaction (a gesture in mid-air, a "
    "jump, a walk or run towards the audience, something waved, thrown, handed over or "
    "caught, an exchange with the audience or with another performer), and do the "
    "after-frames show that same thing still going on or reaching its finish? False when the "
    "people only keep singing, rapping, playing or dancing as before, with nothing else "
    "happening: that has no finish to wait for. False when the clip's last frames already "
    "show a point of rest, or the after-frames show something unrelated. continues_s: about "
    "how many seconds after the end of the clip it is over (0 when ends_mid_action is false; "
    "when it is still going on in the last after-frame, the time of that frame). what: at "
    "most eight words in Romanian saying what it is (empty when nothing)."
)

AFTER_SCHEMA = {
    "type": "object",
    "properties": {"ends_mid_action": {"type": "boolean"}, "continues_s": {"type": "number"},
                   "what": {"type": "string"}},
    "required": ["ends_mid_action", "continues_s", "what"],
    "additionalProperties": False,
}


def schema_with_after() -> dict[str, Any]:
    return {**SCHEMA, "properties": {**SCHEMA["properties"], "after_end": AFTER_SCHEMA},
            "required": ["frames", "after_end"]}


def normalise_after(raw: Any) -> dict[str, Any] | None:
    """The answer about the seconds after the end, or None when it is missing or
    not well formed (then the clip goes on as if the question was not asked)."""
    a = raw.get("after_end") if isinstance(raw, dict) else None
    if not isinstance(a, dict):
        return None
    mid, sec = a.get("ends_mid_action"), a.get("continues_s")
    if not isinstance(mid, bool) or isinstance(sec, bool) or not isinstance(sec, (int, float)):
        return None
    what = a.get("what") if isinstance(a.get("what"), str) else ""
    return {"ends_mid_action": mid, "continues_s": max(0.0, float(sec)),
            "what": " ".join(what.split())[:80]}


class BackendError(Exception):
    """The backend could not answer (no key, switch off, cap, timeout, refusal...)."""


@dataclass
class Frame:
    cut: int          # cut index in the edit (0-based)
    path: Path        # small JPEG of the finished clip


@dataclass
class Answer:
    answers: list[dict[str, Any]]           # one per frame, same order
    usage: dict[str, int] = field(default_factory=dict)
    cost_usd: float = 0.0
    latency_s: float = 0.0
    after: dict[str, Any] | None = None     # the look past the end, when it was asked


class Backend(Protocol):
    name: str
    model: str

    def available(self) -> tuple[bool, str]:
        """Can it answer now? (False, Romanian reason) when not; never calls out."""

    def ask(self, frames: list[Frame], timeout_s: float) -> Answer:
        """Closed answers for the frames; raise BackendError on any failure."""

    def estimate_s(self, n_frames: int) -> float:
        """Expected seconds for one request of n frames."""


def normalise(raw: Any, n: int) -> list[dict[str, Any]]:
    """Check the answer exactly before it decides anything (A13, review AW no. 5):
    one object per frame 1..n, each frame once, integer indices (not booleans),
    every yes/no a real boolean and `shows` one of the allowed values. Anything
    else is BackendError (the caller rejects the answer; its cost stays counted)."""
    items = raw.get("frames") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise BackendError("răspunsul nu are lista de cadre")
    by_num: dict[int, dict] = {}
    for it in items:
        num = it.get("frame") if isinstance(it, dict) else None
        if not isinstance(num, int) or isinstance(num, bool):
            raise BackendError("un cadru din răspuns nu are număr întreg")
        if not 1 <= num <= n:
            raise BackendError(f"răspunsul descrie cadrul {num}, care nu a fost trimis")
        if num in by_num:
            raise BackendError(f"răspunsul descrie cadrul {num} de două ori")
        bad = [k for k in BOOL_KEYS if k in it and not isinstance(it[k], bool)]
        if bad:
            raise BackendError(f"cadrul {num} are răspunsuri care nu sunt da sau nu: {', '.join(bad)}")
        if "shows" in it and it["shows"] not in SHOWS:
            raise BackendError(f"cadrul {num} are o valoare necunoscută la „shows”")
        by_num[num] = it
    out = []
    for i in range(1, n + 1):
        it = by_num.get(i)
        if it is None:
            raise BackendError(f"răspunsul nu are cadrul {i} din {n}")
        missing = [k for k in (*BOOL_KEYS, "shows") if k not in it]
        if missing:  # AJ: a missing answer is never read as "no"
            raise BackendError(f"cadrul {i} nu are răspuns la {', '.join(missing)}")
        a = {k: bool(it.get(k)) for k in BOOL_KEYS}
        whole = a["face"] and a["eyes_inside"] and a["mouth_chin_inside"] and not a["edge_cuts_face"]
        a["face_complete"] = whole           # AJ: the rule reads these two
        a["face_cut"] = a["face"] and not whole
        shows = it.get("shows")
        a["shows"] = shows if shows in SHOWS else ("whole_person" if a["person"] else "background")
        out.append(a)
    return out


# ------------------------------------------------------------------ Claude


class ClaudeBackend:
    """The judge's request, sent through the one client of the application
    (engine/core/claude.py, block AW): its switches, key, ledger, model and effort."""
    name = "claude"
    looks_after = True  # can send frames from after the clip's end in the same request

    def __init__(self, cfg: dict[str, Any], conn=None) -> None:
        from engine.core import claude

        self.cfg = cfg
        self.model = claude.MODEL
        self.effort = claude.EFFORT
        self.conn = conn
        self.ref: str | None = None   # the clip being judged (for the ledger)

    def available(self) -> tuple[bool, str]:
        from engine.core import claude

        return claude.allowed("judge")

    def estimate_s(self, n_frames: int) -> float:
        return float(self.cfg["estimate_base_s"]) + float(self.cfg["estimate_frame_s"]) * n_frames

    def build_request(self, frames: list[Frame], after: list[tuple[float, Path]] | None = None
                      ) -> dict[str, Any]:
        """Keyword arguments of `client.beta.messages.create` (skill claude-api,
        read 12 Dec 16:45): effort set explicitly, no thinking parameter (always on
        for this model), no sampling parameters, no tools, structured output,
        server-side refusal fallback."""
        from engine.core import claude

        content: list[dict[str, Any]] = []
        for i, f in enumerate(frames, 1):
            data = base64.standard_b64encode(Path(f.path).read_bytes()).decode("ascii")
            content.append({"type": "text", "text": f"Frame {i} (cut {f.cut + 1}):"})
            content.append({"type": "image", "source": {"type": "base64",
                                                        "media_type": "image/jpeg", "data": data}})
        for k, (dt, p) in enumerate(after or [], 1):
            data = base64.standard_b64encode(Path(p).read_bytes()).decode("ascii")
            content.append({"type": "text", "text": f"After the end of the clip, picture {k} "
                                                    f"(+{dt:.1f} s, not a frame of the clip):"})
            content.append({"type": "image", "source": {"type": "base64",
                                                        "media_type": "image/jpeg", "data": data}})
        if after:
            content.append({"type": "text", "text": AFTER_TEXT})
        content.append({"type": "text", "text": f"Answer for all {len(frames)} frames."})
        return {
            "model": self.model,
            "max_tokens": int(self.cfg["max_tokens"]),
            "betas": [claude.FALLBACK_BETA],
            "fallbacks": "default",
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self.effort,
                              "format": {"type": "json_schema",
                                         "schema": schema_with_after() if after else SCHEMA}},
        }

    def ask(self, frames: list[Frame], timeout_s: float,
            after: list[tuple[float, Path]] | None = None) -> Answer:
        """`timeout_s` is what is left of the judge's budget: it is also the
        request's hard deadline (a later answer is dropped)."""
        from engine.core import claude
        from engine.core import db

        deadline = time.monotonic() + timeout_s
        evening = getattr(self, "evening", None)
        if evening is None and self.conn is not None:
            try:
                evening = db.get_meta(self.conn, "started_at")
            except Exception:  # noqa: BLE001
                evening = None
        req = self.build_request(frames, after)
        try:
            r = claude.request("judge", req, timeout_s, ref=self.ref, evening=evening, deadline=deadline)
        except claude.ClaudeError as e:
            raise BackendError(str(e)) from None
        try:
            answers = normalise(r.answer, len(frames))
        except BackendError as e:
            claude.reject(r, str(e))
            raise
        return Answer(answers, r.usage, r.cost_usd, r.latency_s,
                      after=normalise_after(r.answer) if after else None)


def make_backend(cfg: dict[str, Any], conn=None) -> Backend:
    kind = cfg.get("backend", "claude")
    if kind == "claude":
        return ClaudeBackend(cfg, conn)
    raise BackendError(f"backend necunoscut: {kind}")


_SHARED: dict[tuple, Backend] = {}
_SHARED_LOCK = threading.Lock()


def shared_backend(cfg: dict[str, Any], conn=None) -> Backend:
    """One backend per process, model and database, kept between clips (the
    HTTP client and its connection stay open: the first clip of the evening
    does not pay for them twice)."""
    key = (cfg.get("backend", "claude"), cfg.get("model"), cfg.get("effort"),
           cfg.get("max_tokens"), id(conn))
    with _SHARED_LOCK:
        b = _SHARED.get(key)
        if b is None:
            b = make_backend(cfg, conn)
            _SHARED[key] = b
        return b


def warm_up(cfg: dict[str, Any] | None = None, conn=None) -> tuple[bool, str]:
    """Ready the one client before the first clip (engine/core/claude.py): checks
    the switches and builds it. Sends no request (a request would cost). Never raises."""
    from engine.core import claude

    return claude.warm_up()
