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

Block A8U, no measurable audience (`Snapshot.audience` false, see detect.py):
the reaction is 0 out of 0 and its 15 points are spread over the other four in
proportion (x 100/85: hook 29.41, strength 29.41, clarity 23.53, quality
17.65), so the score still runs to 100; `score_max` carries the maxima and
`hall_measured` the rule's answer. The cause of a moment without the hall is
the music: the part of the curve that weighs most around the peak (`surge`
the level rises and stays up, `entry` denser attacks or a brighter sound, such
as an instrument coming in, `drop`), and the reason names it with its figures.
A reason mentions the hall only when the hall's reaction is in the score.
"""
from __future__ import annotations

import numpy as np

from engine.moments.detect import CAUSE_LEVEL_DEV, REACTION_DEV, REACTION_FIXED, Moment, Snapshot
from engine.signals import potential as pot

ANGLE_WORDS = {"wide": "scena, plan larg", "closeup": "prim-plan pe scenă", "crowd": "publicul",
               "aerial": "vedere de sus", "medium": "plan mediu pe scenă", "other": "imagine fără scenă"}

TOP_TEXTS = {"crowd_roar": "Aici a explodat sala", "drop": "Drop-ul piesei",
             "surge": "Momentul în care urcă totul", "entry": "Aici intră ceva nou",
             "marker": "Momentul serii"}
PARTS = ("hook", "strength", "clarity", "reaction", "quality")
MUSIC_RAW = ("rise_db", "onset_ratio", "bright_db", "above_usual_db")


def maxima(rules: dict, audience: bool) -> dict[str, float]:
    """The maximum of every part (A8U): the profile's weights, and without a
    measurable audience the reaction's points spread over the other four."""
    w = {k: float((rules.get("weights") or {}).get(k, d)) for k, d in
         zip(PARTS, (25.0, 25.0, 20.0, 15.0, 15.0))}
    if audience:
        return w
    rest = sum(v for k, v in w.items() if k != "reaction")
    total = sum(w.values())
    return {k: (0.0 if k == "reaction" else round(v * total / rest, 2)) for k, v in w.items()}


def music_at(snap: Snapshot, a: float, b: float) -> dict:
    """The music's parts of the curve (weighted) and their raw figures, at their
    largest in [a, b] (A8U)."""
    cfg = snap.cfg or pot.load_config()
    w = cfg.get("weights", {})
    raw = {k: snap.sec_window(k, a, b) for k in MUSIC_RAW}
    n = max((len(v) for v in raw.values()), default=0)
    best = {"rise": 0.0, "onset": 0.0, "bright": 0.0}
    figs = {"rise_db": 0.0, "onset_ratio": 1.0, "bright_db": 0.0}
    for i in range(n):
        one = {k: (float(v[i]) if i < len(v) and np.isfinite(v[i]) else None) for k, v in raw.items()}
        parts = pot.music_parts(one, cfg)
        for k, fig in (("rise", "rise_db"), ("onset", "onset_ratio"), ("bright", "bright_db")):
            x = w.get(k, 0.0) * parts[k]
            if x > best[k]:
                best[k], figs[fig] = x, one[fig] if one[fig] is not None else figs[fig]
    return {**best, **figs}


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
    # reaction: the hall, from 4 s before the peak to the end (or longer while pending);
    # without a measurable audience it is 0 out of 0 (A8U)
    until = max(b, reaction_until or b)
    devs = snap.sec_window("crowd_dev", peak - 4, until)
    cheer = snap.sec_window("cheer", peak - 4, until)
    dev = float(devs.max()) if len(devs) else 0.0
    fixed = float(cheer.max()) if (len(cheer) and not snap.baseline) else 0.0
    audience = snap.audience_at(b)  # review A8U, no. 3: the audience known at the moment's end
    if not audience:
        dev, fixed = 0.0, 0.0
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
    # the parts on the plan's scale, then on this moment's maxima (A8U)
    raw = {"hook": hook / 25, "strength": strength / 25, "clarity": clarity / 20,
           "reaction": reaction / 15, "quality": quality / 15}
    mx = maxima(rules, audience)
    m.score = {k: round(float(raw[k] * mx[k]), 2) for k in PARTS}
    m.score_max = mx
    m.hall_measured = bool(audience)
    # the cause, for the kind, the reason and the confidence
    lvl = snap.sec_window("level_dev", peak - 4, peak + 2)
    lvl_dev = float(lvl.max()) if len(lvl) else 0.0
    drop = next((d for d in snap.drops if a <= d <= peak + 2), None)
    mus = music_at(snap, peak - 3, peak + 1)
    w_level = (snap.cfg or {}).get("weights", {}).get("level", 0.4)
    music_dev = mus["rise"] + mus["onset"] + mus["bright"] + w_level * max(lvl_dev, 0.0)
    if m.origin == "marker":
        kind, cause_dev = "marker", max(dev, 3.0)
    elif reacted and dev >= REACTION_DEV:
        kind, cause_dev = "crowd_roar", dev
    elif drop is not None:
        kind, cause_dev = "drop", max(dev, 3.0)
    elif mus["rise"] > 0 or mus["onset"] + mus["bright"] > 0:
        kind = "surge" if mus["rise"] >= mus["onset"] + mus["bright"] else "entry"
        cause_dev = music_dev
    elif lvl_dev >= CAUSE_LEVEL_DEV:
        kind, cause_dev = "surge", lvl_dev
    else:
        kind, cause_dev = ("crowd_roar" if reacted else "surge"), max(dev, lvl_dev, music_dev)
    conf = clip01(0.4 + 0.12 * cause_dev)
    if reacted and dev < REACTION_DEV:  # the hall judged on the fixed threshold
        conf = min(conf, 0.3)
    if m.origin == "marker":
        conf = max(conf, 0.7)
    m.confidence = round(conf, 3)
    m.kind = kind
    m.cause = {"reaction": reacted, "crowd_dev": round(dev, 2), "level_dev": round(lvl_dev, 2),
               "drop": drop, "fixed_cheer": round(fixed, 2), "hall_in_score": reaction > 0,
               "rise_db": round(mus["rise_db"], 1), "onset_ratio": round(mus["onset_ratio"], 2),
               "bright_db": round(mus["bright_db"], 1), "rise": round(mus["rise"], 2),
               "onset": round(mus["onset"], 2), "bright": round(mus["bright"], 2)}
    angle = _angle_at(snap, peak)
    m.subject = ANGLE_WORDS.get(angle, "scena")
    m.reason = reason_for(m)
    m.top_text = TOP_TEXTS.get(kind, "Momentul serii")
    m.post_text = f"{m.top_text}, la {mmss(peak)}. Montat automat cu AI."
    m.safety_flags = []


def _music_words(c: dict, lead: bool = True) -> list[str]:
    """What the music did, with its figures (A8U)."""
    out = []
    if c.get("rise", 0) > 0 and lead:
        out.append(f"nivelul urcă cu {num(c['rise_db'])} dB față de cele 8 s dinainte și rămâne sus")
    if c.get("onset", 0) >= 0.3:
        out.append(f"atacurile se îndesesc (×{num(c['onset_ratio'], 2)})")
    if c.get("bright", 0) > 0:
        out.append(f"sunetul devine mai strălucitor (+{num(c['bright_db'])} dB în înalte)")
    return out


def reason_for(m: Moment) -> str:
    """One sentence, from templates (step 10). The hall is named only when its
    reaction is in the score (A8U)."""
    c = m.cause
    at = mmss(m.peak_t)
    tail = f"; curba ajunge la {num(m.peak_pot, 2)}"
    hall = c.get("hall_in_score") and c.get("reaction")
    if m.kind == "marker":
        tail = tail if m.peak_pot >= 0.25 else "; semnalele nu arată nimic deosebit acolo"
        extra = f", sala a urcat cu {num(c['crowd_dev'])} abateri" if hall else ""
        words = _music_words(c)
        if words and m.peak_pot >= 0.25:
            extra += "; acolo " + ", ".join(words)
        return f"Marcat „Asta!” de om la {at}{extra}{tail}."
    if m.kind == "crowd_roar":
        if c.get("crowd_dev", 0) >= REACTION_DEV:
            return f"Sala a urcat cu {num(c['crowd_dev'])} abateri la {at}{tail}."
        return f"Urale la {at} (nivelul obișnuit al sălii nu e încă știut){tail}."
    r = f", iar sala răspunde cu {num(c['crowd_dev'])} abateri" if hall else ""
    if m.kind == "drop":
        return f"Basul revine după cădere la {at}{r}{tail}."
    if m.kind == "entry":
        words = _music_words(c, lead=False) or ["se schimbă sunetul"]
        if c.get("rise", 0) > 0:
            words.append(f"nivelul urcă cu {num(c['rise_db'])} dB")
        return f"La {at} intră ceva nou în muzică: {', '.join(words)}{r}{tail}."
    words = _music_words(c)
    if words:
        if c.get("rise_db", 0) >= 12:
            words[0] = f"muzica pornește în forță: nivelul urcă cu {num(c['rise_db'])} dB"
            return f"La {at} {', '.join(words)}{r}{tail}."
        return f"La {at} {', '.join(words)}{r}{tail}."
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
            "origin": m.origin, "created_at": m.created_at,
            **({"score_max": m.score_max} if m.score_max else {}),
            **({"hall_measured": m.hall_measured} if m.hall_measured is not None else {})}


def checked(m: Moment) -> tuple[dict | None, str]:
    """Review A8U, no. 1: the contract's Moment, validated; a moment whose score
    lands outside its bounds must never stop the brain. A part over its maximum
    (or under 0) is clamped to `score_max` and the clamp is reported; a moment
    that still does not validate is left out, with the reason. Returns (the
    validated dict or None, a Romanian note; empty when nothing was wrong)."""
    from pydantic import ValidationError

    from engine.core import contract as c
    d = to_contract(m)
    try:
        return c.Moment(**d).model_dump(mode="json"), ""
    except ValidationError as e:
        first = str(e.errors()[0].get("msg", e))[:160]
    mx = m.score_max or {k: v for k, v in zip(PARTS, (25.0, 25.0, 20.0, 15.0, 15.0))}
    parts = {k: round(min(max(float(d["score"].get(k, 0.0)), 0.0), float(mx.get(k, 0.0))), 2)
             for k in PARTS}
    fixed = {**d, "score": parts, "score_total": round(sum(parts.values()), 2)}
    try:
        out = c.Moment(**fixed).model_dump(mode="json")
    except ValidationError as e:
        return None, (f"Faza {m.id} nu se poate scrie ({str(e.errors()[0].get('msg', e))[:160]}); "
                      f"lăsată deoparte, creierul merge mai departe.")
    m.score = parts
    return out, f"Faza {m.id}: scorul ieșea din limite ({first}); părțile au fost aduse la maxim."


def window_mean(x: np.ndarray) -> float:
    return float(x.mean()) if len(x) else 0.0
