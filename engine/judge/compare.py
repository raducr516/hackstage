"""AJ, "do no harm": is the redone clip better than the first, by the judge's own count?

"Aplicația editează și AI-ul își dă ultimul cuvânt": the last word may improve a
clip or leave it alone, never make it worse. The redone render enters the queue
only when, against the first render:

- it has fewer hard defects (or as many) and a lighter total weight of defects;
- no face shot of the first render (a complete face, not the advisory "mouth
  closed while someone sings") is replaced by pictures without a complete face;
- it was checked at all (a second judgement "necontrolat" proves nothing);
- AM: both judgements cover every cut and the sound (a part-judged redo never
  wins), and every replacement cut over a face shot shows a complete face.

Otherwise the first render enters, with the verdict and reasons of the first
judgement. Works on the judge's full verdict dicts (`judge_clip`).
"""
from __future__ import annotations

from typing import Any

from .judge import UNCHECKED

OVERLAP_S = 0.1  # AM: a cut that touches a face shot for less than this is not over it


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


def coverage_gap(v: dict[str, Any]) -> str:
    """AM (review AJ no. 3): why a verdict does not cover the whole clip ("" when it
    does): a cut not looked at, or a sound check that failed."""
    cuts = v.get("cuts") or []
    if not cuts:
        return "niciun cadru văzut"
    unseen = [c.get("index", k) for k, c in enumerate(cuts) if not c.get("frames")]
    unseen += [i for i in v.get("unchecked_cuts") or [] if i not in unseen]
    if unseen:
        return f"cadre nevăzute: {', '.join(str(i + 1) for i in sorted(unseen))}"
    sound = v.get("sound")
    if not isinstance(sound, dict) or sound.get("error"):
        return "sunetul nu a fost verificat"
    return ""


def better(first: dict[str, Any], second: dict[str, Any], cfg: dict[str, Any],
           equal_ok: bool = False) -> tuple[bool, str]:
    """(the second render may enter, why not in Romanian). `equal_ok` (end-check: a
    clip only made longer): as many and as heavy defects are enough."""
    if second.get("verdict") == UNCHECKED or not second.get("cuts"):
        return False, "clipul refăcut nu a putut fi controlat"
    # AM (review AJ no. 3): unseen cuts are not cuts without defects; a comparison
    # where either side was judged only in part proves nothing, the first enters
    gap = coverage_gap(second)
    if gap:
        return False, f"clipul refăcut a fost controlat doar în parte ({gap})"
    gap = coverage_gap(first)
    if gap:
        return False, f"primul clip a fost controlat doar în parte ({gap}); comparația nu e sigură"
    # A14: a shot refused for a slate (a film-production object in the picture) is never
    # shown again: a redo without the slate enters when it has no more hard defects,
    # even if it lost a face shot (the long run kept the slate in 3 of 8 clips that way)
    def slate(v):
        return any("slate" in (cut.get("defects") or []) for cut in v.get("cuts") or [])
    if slate(first) and not slate(second):
        h1, _ = tally(first, cfg)
        h2, _ = tally(second, cfg)
        if h2 <= h1:
            return True, ""
    # AM (review AJ no. 2): every cut of the redo that overlaps a face shot of the
    # first must itself show a complete face; one whole face somewhere is not enough
    t2 = float(second.get("clip_start_t") or 0.0)
    for a, b in face_shots(first):
        for cut in second.get("cuts") or []:
            s, e = t2 + float(cut["start"]), t2 + float(cut["end"])
            if min(b, e) - max(a, s) <= OVERLAP_S:
                continue
            if not any(f["answers"].get("face_complete") for f in cut.get("frames") or []):
                return False, "un prim-plan cu fața întreagă ar fi fost înlocuit de un cadru fără față"
    h1, w1 = tally(first, cfg)
    h2, w2 = tally(second, cfg)
    if h2 <= h1 and w2 < w1 - 1e-9:
        return True, ""
    if equal_ok and h2 <= h1 and w2 <= w1 + 1e-9:
        return True, ""
    return False, (f"clipul refăcut nu are defecte mai puține și mai ușoare ({h2} grele, "
                   f"greutatea {w2:g}, față de {h1} și {w1:g})").replace(".", ",")
