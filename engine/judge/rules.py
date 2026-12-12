"""The rule: closed answers about one frame -> defects with a Romanian reason.

The model's own overall opinion is never asked for and never used.
"""
from __future__ import annotations

from typing import Any

REASONS = {
    "slate": "în imagine e o clachetă sau alt obiect de filmare",
    "head_cut": "omul din cadru are capul tăiat de marginea imaginii",
    "body_only": "în cadru se văd doar haine, corp sau păr, fără față",
    "empty": "în cadru nu e nimeni, doar fundal",
    "not_singing": "prim-plan pe un om cu gura închisă cât se cântă (orientativ)",
    "starts_before_music": "clipul începe înainte de muzică: primele secunde sunt mult mai încete",
    "clipped": "sunetul e saturat (tăiat la maxim)",
    "silent": "clipul e aproape fără sunet",
}

GOOD_SHOWS = {"hands_on_instrument", "instrument", "several_people"}


def frame_defects(a: dict[str, Any], voice: bool | None = None) -> list[str]:
    """Defect codes for one frame's answers. `voice`: the caller says a voice is
    heard in this cut (None = unknown, no advisory check)."""
    out: list[str] = []
    shows = a.get("shows")
    if a.get("slate") or shows == "slate":
        out.append("slate")
    # `face_split` is asked but not used: it fired on good close-ups (measured)
    if a.get("face_visible"):
        if voice and shows == "face" and not a.get("singing"):
            out.append("not_singing")
        return out
    if shows in ("clothing_or_body", "hair") or a.get("headless_torso"):
        out.append("body_only")
    elif shows == "several_people":
        if a.get("head_cut"):     # several people, no whole face, a head cut by the edge
            out.append("head_cut")
        # otherwise a wide shot of several people is good
    elif a.get("head_cut"):
        out.append("head_cut")
    elif shows in ("hands_on_instrument", "instrument", "whole_person"):
        pass
    elif shows == "face":
        out.append("head_cut")    # a face, but not a whole one
    elif "slate" not in out:
        out.append("empty")
    return out
