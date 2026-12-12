"""Load the example data in fixtures/ and profiles/ as contract objects."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from engine.core import contract as c

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"
PROFILES = ROOT / "profiles"

# file stem -> (model, is_list)
FIXTURE_MODELS: dict[str, tuple[type[BaseModel], bool]] = {
    "clock": (c.ShowClock, False),
    "sources": (c.Source, True),
    "segments": (c.Segment, True),
    "shots": (c.Shot, True),
    "journal": (c.JournalLine, True),
    "moments": (c.Moment, True),
    "edits": (c.Edit, True),
    "clips": (c.Clip, True),
    "beats": (c.Beats, True),
    "signals": (c.Signals, False),
    "chat": (c.Chat, False),
    "cost": (c.Cost, False),
    "processes": (c.ProcessStatus, True),
    "figures": (c.Figures, False),
    "events": (c.Event, True),
}


def _read(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def load_profiles() -> list[c.Profile]:
    return [
        c.Profile.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(PROFILES.glob("*.json"))
    ]


def load_state() -> c.State:
    data = {name: _read(name) for name in FIXTURE_MODELS if name != "events"}
    return c.State.model_validate(
        {
            "contract_version": c.CONTRACT_VERSION,
            **data,
            "profiles": [p.model_dump() for p in load_profiles()],
        }
    )


def load_events() -> list[c.Event]:
    """The example replay: a `hello` snapshot, then the stored events."""
    state = load_state()
    hello = c.Event(type="hello", seq=0, t=0.0, data=state.model_dump(mode="json"))
    return [hello] + [c.Event.model_validate(e) for e in _read("events")]
