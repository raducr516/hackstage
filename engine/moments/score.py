"""The local score (card A6, step 3) and the texts written from templates
(step 10: without paid calls the local score answers in the Redactor's form).

Five parts, as in plan 6.5, from the signals inside the moment's window:
- hook (0-25): the first two seconds. Half of it is fixed for a clean start
  (a shot boundary or a bar start), the rest is how high the curve already is
  there against its peak;
- strength (0-25): the curve's peak (0..1) times 25;
- clarity (0-20): music rather than talk, and picture that is not "other";
- reaction (0-15): the hall's peak in deviations (6 deviations = all 15), from
  4 s before the peak to the end; while the usual level is unknown (first 90 s,
  nothing saved), the cheering probability over 0.30 counts, at low confidence;
- quality (0-15): the archive covers the window, the sound level is sane
  (-35..-1 dBFS), the picture is not "other".
Confidence: 0.4 + 0.12 per deviation of the cause (at most 1); 0.3 when the
cause is the hall judged without its usual level; at least 0.7 for a marker.
"""
from __future__ import annotations

import numpy as np

from engine.moments.detect import CAUSE_LEVEL_DEV, REACTION_DEV, REACTION_FIXED, Moment, Snapshot

ANGLE_WORDS = {"wide": "scena, plan larg", "closeup": "prim-plan pe scenă", "crowd": "publicul",
               "aerial": "vedere de sus", "medium": "plan mediu pe scenă", "other": "imagine fără scenă"}

TOP_TEXTS = {"crowd_roar": "Aici a explodat sala", "drop": "Drop-ul care a ridicat sala",
             "surge": "Momentul în care urcă totul", "marker": "Momentul serii"}


def mmss(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def num(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def _shot_share(snap: Snapshot, a: float, b: float, good: bool = True) -> float | None:
    """Share of [a, b] covered by shots that are not `other` (good) or that are."""
    if b <= a or not snap.shots:
        return None
    cov = 0.0
    for s, e, angle in snap.shots:
        if (angle != "other") == good:
            cov += max(0.0, min(b, e) - max(a, s))
    return clip01(cov / (b - a))


def _angle_at(snap: Snapshot, t: float) -> str | None:
    for s, e, angle in snap.shots:
        if s <= t < e:
            return angle
    return None


def score(m: Moment, snap: Snapshot, rules: dict, reaction_until: float | None = None) -> None:
    a, b, peak = m.start_t, m.end_t, m.peak_t
    # hook
    first = max([snap.pot_at(a + k * 0.5) for k in range(4)] or [0.0])
    on_edge = any(abs(s - a) <= 0.3 for s, _, _ in snap.shots) or \
        any(abs(float(x) - a) <= 0.1 for x in snap.downbeats)
    hook = 25 * clip01(0.25 + 0.25 * on_edge + 0.5 * clip01(first / max(m.peak_pot, 0.05)))
    strength = 25 * clip01(m.peak_pot)
    # clarity
    music = snap.sec_window("music", a, b)
    speech = snap.sec_window("speech", a, b)
    good = _shot_share(snap, a, b)
    clarity = 20 * clip01(0.5 * (float(music.mean()) if len(music) else 0.5)
                          + 0.2 * (1 - (float(speech.mean()) if len(speech) else 0.0))
                          + 0.3 * (good if good is not None else 0.5))
    # reaction: the hall, from 4 s before the peak to the end (or longer while pending)
    until = max(b, reaction_until or b)
    devs = snap.sec_window("crowd_dev", peak - 4, until)
    cheer = snap.sec_window("cheer", peak - 4, until)
    dev = float(devs.max()) if len(devs) else 0.0
    fixed = float(cheer.max()) if (len(cheer) and not snap.baseline) else 0.0
    reaction = 15 * clip01(max(dev / 6.0, fixed if fixed >= REACTION_FIXED else 0.0))
    reacted = dev >= REACTION_DEV or fixed >= REACTION_FIXED
    # quality
    cover = 1.0
    if snap.archive is not None:
        cover = clip01((min(b, snap.archive[1]) - max(a, snap.archive[0])) / max(b - a, 1e-3))
    lev = snap.sec_window("level_1s", a, b)
    level_ok = float(((lev > -35) & (lev < -1)).mean()) if len(lev) else 0.5
    bad = _shot_share(snap, a, b, good=False)
    quality = 15 * clip01(0.5 * cover + 0.3 * level_ok + 0.2 * (1 - (bad or 0.0)))
    m.score = {k: round(float(v), 2) for k, v in (("hook", hook), ("strength", strength),
                                                    ("clarity", clarity), ("reaction", reaction),
                                                    ("quality", quality))}
    # the cause, for the kind, the reason and the confidence
    lvl = snap.sec_window("level_dev", peak - 4, peak + 2)
    lvl_dev = float(lvl.max()) if len(lvl) else 0.0
    drop = next((d for d in snap.drops if a <= d <= peak + 2), None)
    if m.origin == "marker":
        kind, cause_dev = "marker", max(dev, 3.0)
    elif reacted and dev >= REACTION_DEV:
        kind, cause_dev = "crowd_roar", dev
    elif drop is not None:
        kind, cause_dev = "drop", max(dev, 3.0)
    elif lvl_dev >= CAUSE_LEVEL_DEV:
        kind, cause_dev = "surge", lvl_dev
    else:
        kind, cause_dev = ("crowd_roar" if reacted else "surge"), max(dev, lvl_dev)
    conf = clip01(0.4 + 0.12 * cause_dev)
    if reacted and dev < REACTION_DEV:  # the hall judged on the fixed threshold
        conf = min(conf, 0.3)
    if m.origin == "marker":
        conf = max(conf, 0.7)
    m.confidence = round(conf, 3)
    m.kind = kind
    m.cause = {"reaction": reacted, "crowd_dev": round(dev, 2), "level_dev": round(lvl_dev, 2),
               "drop": drop, "fixed_cheer": round(fixed, 2)}
    angle = _angle_at(snap, peak)
    m.subject = ANGLE_WORDS.get(angle, "scena")
    m.reason = reason_for(m)
    m.top_text = TOP_TEXTS.get(kind, "Momentul serii")
    m.post_text = f"{m.top_text}, la {mmss(peak)}. Montat automat cu AI."
    m.safety_flags = []


def reason_for(m: Moment) -> str:
    """One sentence, from templates (step 10)."""
    c = m.cause
    at = mmss(m.peak_t)
    tail = f"; curba ajunge la {num(m.peak_pot, 2)}"
    if m.kind == "marker":
        tail = tail if m.peak_pot >= 0.25 else "; semnalele nu arată nimic deosebit acolo"
        extra = f", sala a urcat cu {num(c['crowd_dev'])} abateri" if c.get("reaction") else ""
        return f"Marcat „Asta!” de om la {at}{extra}{tail}."
    if m.kind == "crowd_roar":
        if c.get("crowd_dev", 0) >= REACTION_DEV:
            return f"Sala a urcat cu {num(c['crowd_dev'])} abateri la {at}{tail}."
        return f"Urale la {at} (nivelul obișnuit al sălii nu e încă știut){tail}."
    if m.kind == "drop":
        r = (f", iar sala răspunde cu {num(c['crowd_dev'])} abateri" if c.get("reaction")
             else ", fără reacția sălii încă")
        return f"Basul revine după cădere la {at}{r}{tail}."
    r = (f", iar sala răspunde cu {num(c['crowd_dev'])} abateri" if c.get("reaction")
         else ", fără reacția sălii încă")
    return f"Muzica urcă cu {num(c.get('level_dev', 0.0))} abateri la {at}{r}{tail}."


def to_contract(m: Moment) -> dict:
    """The contract's Moment as a dict (validated by the caller)."""
    parts = m.score or {"hook": 0, "strength": 0, "clarity": 0, "reaction": 0, "quality": 0}
    return {"id": m.id, "kind": m.kind or ("marker" if m.origin == "marker" else "candidate"),
            "start_t": round(m.start_t, 3), "peak_t": round(m.peak_t, 3),
            "end_t": round(max(m.end_t, m.peak_t), 3), "status": m.status, "subject": m.subject,
            "score": parts, "score_total": round(sum(parts.values()), 2),
            "confidence": round(m.confidence, 3),
            "reason": m.reason or "Curba de potențial a trecut de prag; fereastra e încă deschisă.",
            "top_text": m.top_text, "post_text": m.post_text, "safety_flags": list(m.safety_flags),
            "origin": m.origin, "created_at": m.created_at}


def window_mean(x: np.ndarray) -> float:
    return float(x.mean()) if len(x) else 0.0
