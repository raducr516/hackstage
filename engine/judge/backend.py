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
         "whole_person", "clothing_or_body", "hair", "background", "slate")
BOOL_KEYS = ("slate", "person", "face_visible", "head_cut", "face_split", "headless_torso", "singing")

SYSTEM = (
    "You check frames cut from a finished vertical (9:16) concert video, before it is posted. "
    "For every frame, answer closed questions about what is visible; describe only what you see. "
    "Questions, per frame:\n"
    "- slate: is a film clapperboard (slate) or another film-production object (a crew member's "
    "equipment held in front of the lens) visible, even partly?\n"
    "- person: is any person visible, even partly?\n"
    "- face_visible: is there at least one person whose eyes, nose and mouth are all visible inside "
    "the picture?\n"
    "- head_cut: is a person's head cut by the edge of the picture, so that only part of it shows "
    "(only the top of the head, half a face, only the chin)?\n"
    "- face_split: is a face split by the left or right edge of the picture, so that only one side "
    "of it (one eye) is inside?\n"
    "- headless_torso: is a person shown from the chest or shoulders up to the top edge of the "
    "picture, with the head cut off (a torso or shirt without the head)? A close-up of hands on "
    "an instrument is not a headless torso.\n"
    "- shows: what the frame mainly shows: face, hands_on_instrument, instrument, several_people, "
    "whole_person, clothing_or_body, hair, background or slate.\n"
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
                    "slate": {"type": "boolean"},
                    "person": {"type": "boolean"},
                    "face_visible": {"type": "boolean"},
                    "head_cut": {"type": "boolean"},
                    "face_split": {"type": "boolean"},
                    "headless_torso": {"type": "boolean"},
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
    """Check the answer covers frames 1..n and normalise the keys."""
    items = raw.get("frames") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise BackendError("răspunsul nu are lista de cadre")
    by_num: dict[int, dict] = {}
    for it in items:
        if isinstance(it, dict) and isinstance(it.get("frame"), int):
            by_num.setdefault(it["frame"], it)
    out = []
    for i in range(1, n + 1):
        it = by_num.get(i)
        if it is None:
            raise BackendError(f"răspunsul nu are cadrul {i} din {n}")
        a = {k: bool(it.get(k)) for k in BOOL_KEYS}
        shows = it.get("shows")
        a["shows"] = shows if shows in SHOWS else ("whole_person" if a["person"] else "background")
        out.append(a)
    return out


# ------------------------------------------------------------------ Claude


class ClaudeBackend:
    """The judge's request, sent through the one client of the application
    (engine/core/claude.py, block AW): its switches, key, ledger, model and effort."""
    name = "claude"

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

    def build_request(self, frames: list[Frame]) -> dict[str, Any]:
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
        content.append({"type": "text", "text": f"Answer for all {len(frames)} frames."})
        return {
            "model": self.model,
            "max_tokens": int(self.cfg["max_tokens"]),
            "betas": [claude.FALLBACK_BETA],
            "fallbacks": "default",
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self.effort,
                              "format": {"type": "json_schema", "schema": SCHEMA}},
        }

    def ask(self, frames: list[Frame], timeout_s: float) -> Answer:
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
        req = self.build_request(frames)
        try:
            r = claude.request("judge", req, timeout_s, ref=self.ref, evening=evening, deadline=deadline)
        except claude.ClaudeError as e:
            raise BackendError(str(e)) from None
        try:
            answers = normalise(r.answer, len(frames))
        except BackendError as e:
            claude.reject(r, str(e))
            raise
        return Answer(answers, r.usage, r.cost_usd, r.latency_s)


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
