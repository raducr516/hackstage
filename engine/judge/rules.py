"""The rule: closed answers about one frame -> defects with a Romanian reason.

The model's own overall opinion is never asked for and never used.

AJ (the people's taste, 12 Dec, 18:13): a face is judged whole the way the
planner judges it (A9T): both eyes, the nose, the mouth and the chin inside the
picture and no side edge through the face; hair or the top of the head cut by
the frame is a normal tight close-up. Hands on an instrument are a good detail
while short. Only clothing, only hair or an unreadable blur stay defects.
"""
from __future__ import annotations

from typing import Any

REASONS = {
    "slate": "în imagine e o clachetă sau alt obiect de filmare",
    "face_cut": "fața omului din cadru e tăiată de marginea imaginii (un ochi, gura sau bărbia "
                "în afara imaginii, ori marginea laterală prin față)",
    "body_only": "în cadru se văd doar haine, păr sau o imagine neclară, fără față",
    "hands_long": "detaliul de mâini pe instrument ține prea mult",
    "empty": "în cadru nu e nimeni, doar fundal",
    "not_singing": "prim-plan pe un om cu gura închisă cât se cântă (orientativ)",
    "starts_before_music": "clipul începe înainte de muzică: primele secunde sunt mult mai încete",
    "clipped": "sunetul e saturat (tăiat la maxim)",
    "silent": "clipul e aproape fără sunet",
    # answers of an older version of the questions (kept readable, never produced now)
    "head_cut": "omul din cadru are capul tăiat de marginea imaginii",
}

HANDS_MAX_S = 4.5  # hands on an instrument: a good detail up to about 4 s (two bars at 110 BPM)


def frame_defects(a: dict[str, Any], voice: bool | None = None, cut_s: float | None = None,
                  hands_max_s: float = HANDS_MAX_S) -> list[str]:
    """Defect codes for one frame's answers. `voice`: the caller says a voice is
    heard in this cut (None = unknown, no advisory check). `cut_s`: the length of
    the cut the frame comes from (None = unknown, a hands detail is not timed)."""
    out: list[str] = []
    shows = a.get("shows")
    if a.get("slate") or shows == "slate":
        out.append("slate")
    if a.get("face_complete"):
        if voice and shows == "face" and not a.get("singing"):
            out.append("not_singing")
        return out
    if a.get("face_cut") or shows == "face":
        out.append("face_cut")      # a face, but an eye, the mouth or the chin is out, or a side edge
    elif shows in ("clothing_or_body", "hair", "blur"):
        out.append("body_only")
    elif shows == "hands_on_instrument":
        if cut_s is not None and cut_s > hands_max_s + 1e-6:
            out.append("hands_long")
    elif shows in ("instrument", "whole_person", "several_people"):
        pass
    elif "slate" not in out:
        out.append("empty")
    return out


def end_extension(after: dict[str, Any] | None, cfg: dict[str, Any]) -> float:
    """End-check: by how many seconds the clip's end should move later (0 = not at
    all), from the answer about the seconds after the end: the time until the action
    comes to rest plus a small margin, at most `max_extend_s`; under `min_extend_s`
    it is not worth a redo."""
    if not after or not after.get("ends_mid_action"):
        return 0.0
    try:
        sec = float(after.get("continues_s") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if sec <= 0:
        return 0.0
    ext = min(float(cfg.get("max_extend_s", 6.0)), sec + float(cfg.get("end_margin_s", 0.5)))
    return round(ext, 2) if ext >= float(cfg.get("min_extend_s", 1.0)) - 1e-9 else 0.0
