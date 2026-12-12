"""AJ, "do no harm": is the redone clip better than the first, by the judge's own count?

"Aplicația editează și AI-ul își dă ultimul cuvânt": the last word may improve a
clip or leave it alone, never make it worse. The redone render enters the queue
only when, against the first render:

- it has fewer hard defects (or as many) and a lighter total weight of defects;
- no face shot of the first render (a complete face, not the advisory "mouth
  closed while someone sings") is replaced by pictures without a complete face;
- it was checked at all (a second judgement "necontrolat" proves nothing).

Otherwise the first render enters, with the verdict and reasons of the first
judgement. Works on the judge's full verdict dicts (`judge_clip`).
"""
from __future__ import annotations

from typing import Any

from .judge import UNCHECKED


def tally(v: dict[str, Any], cfg: dict[str, Any]) -> tuple[int, float]:
    """(hard defects, total weight): every defect of every cut, plus the sound."""
    weights = cfg["weights"]
    hard_min = float(cfg["redo_min_weight"])
    codes = [d for cut in v.get("cuts") or [] for d in cut.get("defects") or []]
    codes += list((v.get("sound") or {}).get("defects") or [])
    hard = sum(1 for d in codes if float(weights.get(d, 1.0)) >= hard_min)
    return hard, round(sum(float(weights.get(d, 1.0)) for d in codes), 6)


def _abs_frames(v: dict[str, Any]) -> list[tuple[float, dict, list]]:
    """(evening time, answers) of every frame looked at."""
    t0 = float(v.get("clip_start_t") or 0.0)
    return [(t0 + float(f["t"]), f["answers"], f.get("defects") or [])
            for cut in v.get("cuts") or [] for f in cut.get("frames") or []]


def face_shots(v: dict[str, Any]) -> list[tuple[float, float]]:
    """Evening-time spans of the cuts that showed a complete face (not one marked
    "mouth closed while someone sings")."""
    t0 = float(v.get("clip_start_t") or 0.0)
    out = []
    for cut in v.get("cuts") or []:
        if any(f["answers"].get("face_complete") and f["answers"].get("shows") == "face"
               and "not_singing" not in (f.get("defects") or []) for f in cut.get("frames") or []):
            out.append((t0 + float(cut["start"]), t0 + float(cut["end"])))
    return out


def better(first: dict[str, Any], second: dict[str, Any], cfg: dict[str, Any]) -> tuple[bool, str]:
    """(the second render may enter, why not in Romanian)."""
    if second.get("verdict") == UNCHECKED or not second.get("cuts"):
        return False, "clipul refăcut nu a putut fi controlat"
    frames2 = _abs_frames(second)
    for a, b in face_shots(first):
        inside = [x for x in frames2 if a - 1e-6 <= x[0] <= b + 1e-6]
        if not any(ans.get("face_complete") for _, ans, _ in inside):
            return False, "un prim-plan cu fața întreagă ar fi fost înlocuit de un cadru fără față"
    h1, w1 = tally(first, cfg)
    h2, w2 = tally(second, cfg)
    if h2 <= h1 and w2 < w1 - 1e-9:
        return True, ""
    return False, (f"clipul refăcut nu are defecte mai puține și mai ușoare ({h2} grele, "
                   f"greutatea {w2:g}, față de {h1} și {w1:g})").replace(".", ",")
