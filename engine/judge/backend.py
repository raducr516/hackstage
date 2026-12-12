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
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from . import ledger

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


def load_dotenv_key(root: Path) -> None:
    """ANTHROPIC_API_KEY (and GREFIER_D8) from a git-ignored .env at the root of
    the work copy, only if not already set and only if calls are not switched
    off. The key is never printed or logged."""
    from engine.moments import editor

    if os.environ.get(editor.NO_CALLS_ENV):
        return
    env = root / ".env"
    if not env.is_file():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        if k in ("ANTHROPIC_API_KEY", "GREFIER_D8") and not os.environ.get(k):
            os.environ[k] = v.strip().strip("'\"")


class ClaudeBackend:
    name = "claude"

    def __init__(self, cfg: dict[str, Any], conn=None) -> None:
        from engine.moments import editor

        self.cfg = cfg
        self.model = cfg.get("model", editor.MODEL)
        self.conn = conn
        self._client = None
        self._lock = threading.Lock()

    def available(self) -> tuple[bool, str]:
        from engine.moments import editor
        from .config import ROOT

        load_dotenv_key(ROOT)
        ok, why = editor.live_allowed()
        if not ok:
            return False, why
        over = ledger.over_cap(self.conn)
        if over:
            return False, over
        return True, ""

    def estimate_s(self, n_frames: int) -> float:
        return float(self.cfg["estimate_base_s"]) + float(self.cfg["estimate_frame_s"]) * n_frames

    def build_request(self, frames: list[Frame]) -> dict[str, Any]:
        """Keyword arguments of `client.beta.messages.create` (skill claude-api,
        read 12 Dec 16:45): effort set explicitly, no thinking parameter (always on
        for this model), no sampling parameters, no tools, structured output,
        server-side refusal fallback."""
        from engine.moments import editor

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
            "betas": [editor.FALLBACK_BETA],
            "fallbacks": "default",
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self.cfg["effort"],
                              "format": {"type": "json_schema", "schema": SCHEMA}},
        }

    def ask(self, frames: list[Frame], timeout_s: float) -> Answer:
        from engine.moments import editor

        ok, why = self.available()
        if not ok:
            raise BackendError(why)
        if timeout_s <= 1:
            raise BackendError("nu a mai rămas timp pentru întrebare")
        req = self.build_request(frames)
        import anthropic  # the official SDK (plan 6.4)

        with self._lock:
            if self._client is None:
                self._client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
            client = self._client
        t0 = time.monotonic()
        try:
            resp = client.with_options(timeout=timeout_s, max_retries=0).beta.messages.create(**req)
        except anthropic.APITimeoutError as e:
            ledger.record(self.conn, {}, 0.0, time.monotonic() - t0, False, "timeout")
            raise BackendError(f"Claude nu a răspuns în {timeout_s:.0f} s") from e
        except anthropic.RateLimitError as e:
            ledger.record(self.conn, {}, 0.0, time.monotonic() - t0, False, "429")
            raise BackendError("limita de cereri a API-ului (429)") from e
        except anthropic.APIStatusError as e:
            ledger.record(self.conn, {}, 0.0, time.monotonic() - t0, False, f"http {e.status_code}")
            raise BackendError(f"API-ul a răspuns cu eroarea {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            ledger.record(self.conn, {}, 0.0, time.monotonic() - t0, False, "connection")
            raise BackendError("fără legătură cu API-ul") from e
        latency = time.monotonic() - t0
        usage: dict[str, int] = {}
        try:
            u = resp.usage
            usage = {"input_tokens": getattr(u, "input_tokens", 0) or 0,
                     "output_tokens": getattr(u, "output_tokens", 0) or 0,
                     "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
                     "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0}
        except Exception:
            pass
        cost = editor.cost_usd(usage) if usage else 0.0
        try:
            raw, _ = editor.parse_response(resp)  # stop_reason first: refusal etc. rejected
            answers = normalise(raw, len(frames))
        except (editor.EditorError, BackendError) as e:
            ledger.record(self.conn, usage, cost, latency, False, str(e)[:120])
            raise BackendError(str(e)) from e
        ledger.record(self.conn, usage, cost, latency, True, f"{len(frames)} cadre")
        return Answer(answers, usage, cost, latency)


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


def warm_up(cfg: dict[str, Any], conn=None) -> tuple[bool, str]:
    """Ready the backend before the first clip: checks the switches and builds
    the client. Sends no request (a request would cost money). Never raises."""
    try:
        b = shared_backend(cfg, conn)
        ok, why = b.available()
        if ok and isinstance(b, ClaudeBackend) and b._client is None:
            import anthropic

            b._client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        return ok, why
    except Exception as e:
        return False, str(e)[:120]
