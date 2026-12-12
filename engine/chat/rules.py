"""The first step of understanding a chat request (card A11): simple rules, no network.

`parse(text)` returns an operation dict, or None when the wording is not one the
rules know (then Claude is asked, engine/chat/understand.py). Romanian, with or
without diacritics. The operation's shape is the same one Claude answers in:

  {"op": "recut", ...}  a new edit of the clip's moment:
      shorten_to_s (seconds), half (bool), shorter (bool: about two thirds),
      shift_start_s (negative: earlier), more_angles / less_angles (wide, medium,
      closeup, crowd), more_sources / less_sources (source ids, or "mobile"),
      focus ("singer" or a performer's letter), open_on (a letter),
      borrowed (true / false), max_shots
  {"op": "style", "style_id": "ugc"}      only the text layer, in a new clip
  {"op": "standing", <the recut weights>}  every later edit of the evening
  {"op": "find", "what": "voice" | "loudest"}  a moment in the journal
"""
from __future__ import annotations

import re
import unicodedata

NUMBERS = {"o": 1, "un": 1, "una": 1, "unu": 1, "doua": 2, "doi": 2, "trei": 3, "patru": 4,
           "cinci": 5, "sase": 6, "sapte": 7, "opt": 8, "noua": 9, "zece": 10,
           "doisprezece": 12, "douasprezece": 12, "cincisprezece": 15, "douazeci": 20,
           "treizeci": 30}

ANGLE_WORDS = [  # (regex on the plain text, angle)
    (r"\b(cadr\w* larg\w*|plan\w* larg\w*|larg\w*|wide|de ansamblu|ansamblu)\b", "wide"),
    (r"\b(prim[- ]?plan\w*|close[- ]?up\w*|de aproape|aproape)\b", "closeup"),
    (r"\b(plan\w* mediu|mediu)\b", "medium"),
    (r"\b(public\w*|sala|salii|spectator\w*|audient\w*|oamenii din sala|multime\w*)\b", "crowd"),
]


def plain(text: str) -> str:
    """Lower case, no diacritics (ș, ş -> s; ț, ţ -> t; ă, â -> a; î -> i), straight quotes."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.replace("„", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def number(t: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)", t)
    if m:
        return float(m.group(1).replace(",", "."))
    for w in re.findall(r"[a-z]+", t):
        if w in NUMBERS and w not in ("o", "un"):
            return float(NUMBERS[w])
    if re.search(r"\b(o|un) (secunda|sec)\b", t):
        return 1.0
    return None


def seconds_in(t: str) -> float | None:
    """A number followed by seconds ("2 secunde", "doua secunde", "10 s")."""
    m = re.search(r"(\d+(?:[.,]\d+)?|[a-z]+)\s*(secunde|secunda|sec|s)\b", t)
    if not m:
        return None
    w = m.group(1)
    if re.fullmatch(r"\d+(?:[.,]\d+)?", w):
        return float(w.replace(",", "."))
    return float(NUMBERS[w]) if w in NUMBERS else None


def angles_in(t: str) -> list[str]:
    out = []
    for rx, angle in ANGLE_WORDS:
        if re.search(rx, t) and angle not in out:
            out.append(angle)
    if "crowd" in out and "wide" in out and not re.search(r"\b(larg|wide|ansamblu)", t):
        out.remove("wide")
    return out


def sources_in(t: str) -> list[str]:
    """Cameras named in the request: "camera 2", "cam2", the mobile one."""
    out = [f"cam{n}" for n in re.findall(r"\bcam(?:era)?\s*(\d+)\b", t)]
    if re.search(r"\b(mobil\w*|telefon\w*)\b", t):
        out.append("mobile")
    return out


def _weights(t: str) -> dict:
    """more / less of an angle or a camera, an emphasis on the singer."""
    op: dict = {}
    less = bool(re.search(r"\b(mai putin|fara|nu mai|scoate|deloc)\b", t))
    more = bool(re.search(r"\b(mai mult|mai multe|mai des|tine-l|tine|pune|vreau|accent)\b", t))
    angles = angles_in(t)
    srcs = sources_in(t)
    if angles and (less or more):
        op["less_angles" if less else "more_angles"] = angles
    if srcs and (less or more):
        op["less_sources" if less else "more_sources"] = srcs
    if re.search(r"\b(solist\w*|cel care canta|cine canta|cantaret\w*|vocalist\w*|pe voce)\b", t) and \
            not re.search(r"\b(stang|drept|chitarist|basist|toboșar|tobosar)\w*", t):
        op["focus"] = "singer"
    return op


def parse(text: str, styles: list[str] | None = None) -> dict | None:
    t = plain(text)
    if not t:
        return None
    # a moment in the journal
    if re.search(r"\b(unde|cand|la ce minut|in ce moment)\b.*\b(intrat|intra|incepe|porneste)\b.*\bvoce", t) \
            or re.search(r"\bintrarea vocii\b", t):
        return {"op": "find", "what": "voice"}
    if re.search(r"\b(cel mai tare|cel mai puternic|cel mai bun|cel mai intens)\b.*\bmoment", t) or \
            re.search(r"\bmomentul cel mai (tare|puternic|intens)\b", t):
        return {"op": "find", "what": "loudest"}
    # a style: only the text layer
    m = re.search(r"\bstil\w*\s+(\w+)", t)
    if m or re.search(r"\b(ugc|label)\b", t) and re.search(r"\b(stil|pune|fa-l|treci)\b", t):
        known = [s.lower() for s in (styles or ["label", "ugc"])]
        word = next((w for w in re.findall(r"[a-z0-9]+", t) if w in known), None)
        if word:
            return {"op": "style", "style_id": word}
        if m:
            return {"op": "style", "style_id": m.group(1)}
    standing = bool(re.search(r"\b(de acum( inainte| incolo)?|de-acum|toata seara|tot restul serii|"
                              r"in continuare|pentru toata seara|de aici inainte|mereu)\b", t))
    # borrowed shots
    if re.search(r"\bimprumut\w*", t):
        on = not re.search(r"\b(fara|nu|scoate|scoti|deloc)\b", t)
        return {"op": "standing" if standing else "recut", "borrowed": on}
    if standing:
        w = _weights(t)
        return {"op": "standing", **w} if w else None
    # the start moved earlier or later, on a beat
    if re.search(r"\b(incep\w*|porneasca|porneste|start\w*|inceputul)\b", t) and \
            re.search(r"\bmai (devreme|tarziu|incolo|repede)\b|\binainte\b|\bdupa\b", t):
        s = seconds_in(t) or number(t) or 2.0
        later = bool(re.search(r"\bmai (tarziu|incolo)\b|\bdupa\b", t))
        return {"op": "recut", "shift_start_s": round(s if later else -s, 3)}
    # shorter
    if re.search(r"\b(mai scurt\w*|scurteaza\w*|scurtez\w*|taie-l|taie din el|mai pe scurt)\b", t):
        if re.search(r"\b(jumatate|injumatat\w*)\b", t):
            return {"op": "recut", "half": True}
        s = seconds_in(t)
        if s:
            return {"op": "recut", "shorten_to_s": s}
        return {"op": "recut", "shorter": True}
    if re.search(r"\b(la jumatate|injumatat\w*)\b", t):
        return {"op": "recut", "half": True}
    m = re.search(r"\b(doar|numai|maxim|cel mult) (\d+(?:[.,]\d+)?|[a-z]+) (secunde|secunda|sec|s)\b", t)
    if m:
        s = seconds_in(t)
        if s:
            return {"op": "recut", "shorten_to_s": s}
    w = _weights(t)
    if w and not re.search(r"\b(si|apoi|dar)\b.*\b(incep|start|deschid)", t):
        return {"op": "recut", **w}
    return None


HELP = ("Poți cere, de exemplu: „fă-l mai scurt”, „la jumătate”, „doar 10 secunde”, "
        "„începe cu două secunde mai devreme”, „mai mult din cadrul larg”, „mai puțin prim-plan”, "
        "„mai mult public”, „mai mult pe solist”, „fără cadre împrumutate”, „pune stilul UGC”, "
        "„de acum, mai mult cadru larg” (pentru toată seara), „unde a intrat vocea?”, "
        "„care e cel mai tare moment?”.")
