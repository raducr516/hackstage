"""The top text of a clip (card A10, step 3; decision D8 "da"): written by the
Redactor (Claude, through the one client of the application and its ledger, use
`editor`), once per automatic clip, while the clip is cut. Only text leaves the
laptop (plan 6.5): the song, artist and event of the preset, the moment's kind
and reason, its music journal lines, never a picture or a sound. AM: the text
reads like a post of the artist's team: never a person by looks, never the
clapperboard or the making of the recording, the evening's names when it has them.

With calls off, no key, the cap, a timeout, a refusal or an answer that does not
fit (empty, longer than 60 characters, a character the font cannot draw), the
clip gets the local text: what the application already knows. Never an exception,
never an empty text. A change of style or text never comes here.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

from engine.render.fonts import font

MAX_CHARS = 60
TIMEOUT_S = 15.0
MAX_TOKENS = 2000
GENERIC = {"", "Momentul serii"}

SCHEMA = {
    "type": "object",
    "properties": {"top_text": {"type": "string"}},
    "required": ["top_text"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ești Redactorul aplicației Greffier, care face singură clipuri verticale de 15–35 de secunde "
    "dintr-un concert, pentru TikTok și Instagram. Scrii textul de sus al unui clip, așa cum l-ar "
    "scrie echipa artistului într-o postare: o singură frază scurtă, în română corectă, cu "
    "diacritice (ș, ț, ă, î, â), despre muzică și despre moment. Reguli: cel mult 45 de caractere "
    "(niciodată peste 60); fără ghilimele, fără emoji, fără hashtag-uri, fără punct la final; fără "
    "superlative goale („incredibil”, „epic”). Sub textul tău, banda de jos arată deja piesa și "
    "locul (sau artistul și evenimentul): textul de sus nu le repetă, ci spune ce se întâmplă în "
    "acest moment al muzicii (ce urcă, ce intră, ce se schimbă, cum răspunde sala). Nu inventa "
    "nume, locuri sau fapte. Nu descrie niciodată un "
    "om după cum arată: fără păr, haine, căciulă sau șapcă, barbă, corp, vârstă (nu „omul cu…”, "
    "nu „tipul cu…”). Când nu ai un nume pentru un om, vorbește despre muzică și despre moment, nu "
    "despre oameni. Nu pomeni niciodată clacheta, filmarea, camerele, dubla sau cum s-a făcut "
    "înregistrarea. Exemple de ton (doar pentru ton; nu copia și nu relua cuvintele lor, scrie "
    "fraza ta din datele clipului): „Aici urcă totul”, „Refrenul care ridică sala”, "
    "„Vocea preia conducerea”. "
    "Întorci doar obiectul JSON cerut."
)

# AM: what the top text never says (the people's remark at 19:20): a person by looks,
# or the making of the recording. Matched on lower case, diacritics folded.
LOOKS = (r"\b(omul|omu|tipul|tipa|fata|baiatul|barbatul|femeia|domnul|doamna|individul|"
         r"tanarul|tanara|batranul|cel|cea|ala|aia)\s+(cu|in|din)\b",
         r"\bpar(ul|ului)?\b", r"\bplete\b", r"\bchel\w*", r"\bbarb(a|os|oasa|ii|ă)\b",
         r"\bmustat\w*", r"\bcaciul\w*", r"\bsapc\w*", r"\bpalari\w*", r"\bfes\b",
         r"\bcamas\w*", r"\btricou\w*", r"\bgeac\w*", r"\bhain\w*", r"\bpulover\w*",
         r"\bblug\w*", r"\bochelari\w*", r"\btatuaj\w*", r"\bblond\w*", r"\bbrunet\w*",
         r"\broscat\w*", r"\bcarunt\w*", r"\binalt(ul|a)?\b", r"\bscund\w*", r"\bgras\w*",
         r"\bslab(ul|a)\b", r"\bbarbos\w*", r"\bvarst\w*", r"\btanar\w*", r"\bbatran\w*",
         r"\bcorp(ul)?\b", r"\bin negru\b", r"\bin alb\b", r"\bgri\b",
         # AF (review AM no. 5): a musician's role by looks, and any "in/cu <colour>"
         r"\b(solist|chitarist|basist|tobosar|cantaret|vocalist|pianist|clapar|violonist|"
         r"saxofonist|trompetist|muzician|artist)\w*\s+(cu|in|din)\s+(?!sala|scena|public|"
         r"club|concert|piesa|refren)",
         r"\b(in|cu)\s+(rosu|rosie|rosii|negru|neagra|alb|alba|albastr\w*|verde|verzi|galben\w*|"
         r"maro|mov|roz|portocali\w*|violet\w*|bej|kaki|auri\w*|argint\w*)\b")
MAKING = (r"\bclachet\w*", r"\bclaquet\w*", r"\bclapet\w*", r"\bslate\b", r"\bdubl(a|e|ei)\b",
          r"\btake\s*\d", r"\btake-ul\w*", r"\bfilm(are|area|arii|at|am|eaza)\b", r"\binregistr\w*", r"\bcamer(a|ei|e|ele)\b",
          r"\bcadr(u|ul|ele)\b", r"\bregi(e|zor\w*)\b", r"\bplatou\w*", r"\bactiune\b",
          r"\bmontaj\w*")
_FOLD = str.maketrans("ăâîșşțţĂÂÎȘŞȚŢ", "aaissttAAISSTT")


def breaks_rule(text: str) -> str | None:
    """AM: why a top text may not be used (a person by looks, the making of the
    recording), or None."""
    t = (text or "").translate(_FOLD).lower()
    for pat in LOOKS:
        if re.search(pat, t):
            return "descrie un om după cum arată"
    for pat in MAKING:
        if re.search(pat, t):
            return "pomenește filmarea sau clacheta"
    # AF: "mark" (the slate call) only in lower case, so a name such as Mark Knopfler passes
    if re.search(r"\bmark\b", (text or "").translate(_FOLD)):
        return "pomenește filmarea sau clacheta"
    return None


# AC: words that carry nothing beyond the names of the band under the top text
FILLER = {"live", "la", "din", "de", "in", "cu", "si", "pe", "the", "at", "of", "a", "and", "un",
          "o", "sesiune", "sesiunea", "concert", "concertul", "piesa", "melodia", "versiune",
          "versiunea", "acustic", "acustica", "unplugged", "session"}


def restates_band(text: str, preset: dict | None) -> str | None:
    """AC: why a top text only repeats the name band shown right under it (the
    piece or artist and the place), or None. The band already carries them, so the
    top text must say something of its own: at least two words beyond the names
    and fillers, and not the piece and the place together."""
    p = preset or {}
    fold = lambda x: re.sub(r"\s+", " ", (x or "").translate(_FOLD).lower()).strip()  # noqa: E731
    t = fold(text)
    who = [fold(p.get(k)) for k in ("song", "artist") if fold(p.get(k))]
    event = fold(p.get("event"))
    where = [x for x in {event, fold(event.split(",")[0]), fold(p.get("place") or p.get("venue")),
                         fold(p.get("city"))} if x]
    hit_who = any(n in t for n in who)
    hit_where = any(n in t for n in where)
    rest = t
    for n in sorted(who + where, key=len, reverse=True):
        rest = rest.replace(n, " ")
    words = [w for w in re.findall(r"[a-z0-9]+", rest) if w not in FILLER]
    if (hit_who or hit_where) and len(words) < 2:
        return "doar repetă banda de jos (piesa și locul)"
    if hit_who and hit_where:
        return "repetă piesa și locul din banda de jos"
    return None


def names(preset: dict | None) -> dict[str, str]:
    """The evening's own names, as the preset has them: artist, piece, place."""
    p = preset or {}
    event = (p.get("event") or "").strip()
    place = (p.get("place") or p.get("venue") or p.get("city") or event.split(",")[0]).strip()
    out = {"artist": (p.get("artist") or "").strip(), "song": (p.get("song") or "").strip(),
           "place": place}
    return {k: v for k, v in out.items() if v and not breaks_rule(v)}


# AM: the local text by the moment's kind, with the names the evening has (the
# kind's lines first, then the general ones), varied by the moment's number
TEMPLATES = {
    "surge": ["{song}: aici urcă totul", "Aici urcă totul în {song}", "{artist} urcă totul în {song}",
              "{song} prinde aripi aici", "{artist}, {song}: momentul în care urcă totul"],
    "drop": ["Drop-ul din {song}", "{artist}, {song}: vine drop-ul", "{song}, live la {place}: drop-ul"],
    "crowd_roar": ["Sala explodează la {song}", "{place} cântă {song}", "{artist} la {place}: sala explodează"],
    "entry": ["Aici intră ceva nou în {song}", "{artist}: {song} prinde viață", "{song}, live la {place}"],
    "singalong": ["Toată sala cântă {song}", "{place} cântă {song} cu {artist}"],
    "": ["{song}, live la {place}", "{artist} live: {song}", "{artist} la {place}", "{song}, live"],
}
STOCK = {"Aici a explodat sala", "Drop-ul piesei", "Momentul în care urcă totul", "Aici intră ceva nou",
         "Momentul serii"}


def local_text(moment: dict, preset: dict | None) -> str:
    """What the application already knows (AM): the moment's own text when it is
    its own (not the stock line of its kind) and keeps the rule, else a line of the
    moment's kind with the evening's names (artist, piece, place), else the stock line."""
    own = (moment.get("top_text") or "").strip()
    if own and own not in GENERIC and own not in STOCK and fit(own) and not breaks_rule(own):
        return fit(own)
    have = names(preset)
    num = int((re.findall(r"\d+", str(moment.get("id") or "")) or ["0"])[-1])
    for pool in (TEMPLATES.get(moment.get("kind") or "", []), TEMPLATES[""]):
        got = []
        for tpl in pool:
            keys = re.findall(r"{(\w+)}", tpl)
            if keys and all(k in have for k in keys):
                t = fit(tpl.format(**have))
                if t and not breaks_rule(t) and not restates_band(t, preset):
                    got.append(t)
        if got:  # varied by the moment's number, so two moments of a kind differ
            return got[(num - 1) % len(got)]
    return fit(own) if own and not breaks_rule(own) else "Momentul serii"


def fit(text: str, font_name: str = "Archivo-ExtraBold.ttf") -> str | None:
    """The text cleaned, or None when it cannot be used as a top text."""
    t = re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip().strip("\"'„”«»").strip()
    t = t.rstrip(".")
    if not 3 <= len(t) <= MAX_CHARS or "#" in t:
        return None
    f = font(font_name)
    if not f.has(t) or not font("ArchivoBlack-Regular.ttf").has(t.upper()):
        return None
    return t


def context(conn: sqlite3.Connection, moment: dict, preset: dict | None, duration: float) -> str:
    p = preset or {}
    have = names(preset)
    lines = [
        f"Piesa: {have.get('song') or 'nenumită în date'}",
        f"Artistul: {have.get('artist') or 'nenumit în date'}",
        f"Locul sau evenimentul: {p.get('event') or have.get('place') or 'nenumit în date'}",
        f"Felul momentului: {moment.get('kind', '')}",
        f"De ce e un moment (motivul aplicației): {moment.get('reason', '')}",
        f"Banda de jos (se vede deja sub textul tău; nu o repeta): {band(preset) or 'nimic'}",
        f"Textul local, de îmbunătățit: {local_text(moment, preset)}",
        f"Durata clipului: {duration:.0f} s",
    ]
    used = used_texts(conn, moment.get("id", ""))
    if used:  # A14: the top texts of one evening repeated one formula
        lines.append("Textele de sus deja folosite în această seară (nu le relua formula, începutul "
                     "sau verbele; alege alt unghi: alt instrument, vocea, ritmul, un detaliu al "
                     "piesei, sala):\n" + "\n".join(f"- {t}" for t in used))
    # AM: no description of the performers (looks) and nothing about the making of
    # the recording leaves: the Redactor writes about the music and the moment
    try:
        rows = conn.execute("SELECT data FROM journal ORDER BY seq").fetchall()
        got = []
        for r in rows:
            d = json.loads(r[0])
            if d.get("kind") in ("music", "sound") and not breaks_rule(d.get("text", "")) and \
                    moment.get("start_t", 0) - 2 <= d.get("t", -1e9) <= moment.get("end_t", 0) + 2:
                got.append(f"{d.get('t', 0):.0f} s, {d.get('kind')}: {d.get('text', '')}")
        if got:
            lines.append("Jurnalul momentului:\n" + "\n".join(got[-12:]))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)


def used_texts(conn: sqlite3.Connection, moment_id: str, most: int = 12) -> list[str]:
    """A14: the top texts this evening's clips already carry (Claude's and the local
    ones), newest last, without the moment's own; at most `most`."""
    from engine.core import db
    out: list[str] = []
    try:
        for (data,) in conn.execute("SELECT data FROM clips ORDER BY created_seq"):
            d = json.loads(data)
            t = ((d.get("texts") or {}).get("top_text") or "").strip()
            if t and d.get("moment_id") != moment_id and t not in out:
                out.append(t)
    except Exception:  # noqa: BLE001  no clips table yet: nothing used
        pass
    evening = db.get_meta(conn, "started_at")
    for mid, k in (db.get_meta(conn, "top_texts") or {}).items():
        t = (k.get("top_text") or "").strip()
        if mid != moment_id and k.get("evening") == evening and t and t not in out:
            out.append(t)
    return out[-most:]


def same_opening(text: str, used: list[str]) -> str | None:
    """A14: the used text whose first word (folded, at least 3 letters) is the text's
    first word, or None ("După liniște…", "După o scurtă respirație…")."""
    def first(t):
        w = re.findall(r"[a-z]+", (t or "").translate(_FOLD).lower())
        return w[0] if w and len(w[0]) >= 3 else None
    mine = first(text)
    return next((u for u in used if mine and first(u) == mine), None)


def band(preset: dict | None) -> str:
    from engine.render.text import band_text
    return band_text(preset)


def build_request(ctx: str) -> dict:
    from engine.core import claude
    return {
        "model": claude.MODEL,
        "max_tokens": MAX_TOKENS,
        "betas": [claude.FALLBACK_BETA],
        "fallbacks": "default",
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [{"type": "text", "text": ctx}]}],
        "output_config": {"effort": claude.EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def wanted(preset: dict | None) -> bool:
    """A preset with `"top_text": false` asks for clips without the line of text on
    the picture: the name band (performer and event) is the only text left."""
    return (preset or {}).get("top_text") is not False


def write(conn: sqlite3.Connection, moment: dict, preset: dict | None, duration: float,
          ref: str | None = None) -> dict:
    """{top_text, top_origin, top_local, cost_usd, seconds, why?}. Never raises."""
    t0 = time.monotonic()
    if not wanted(preset):  # nothing to write, so nothing is asked either
        return {"top_text": "", "top_origin": "local", "top_local": "", "cost_usd": 0.0, "seconds": 0.0,
                "why": "presetul cere clipuri fără text de sus"}
    local = local_text(moment, preset)
    out = {"top_text": local, "top_origin": "local", "top_local": local, "cost_usd": 0.0}
    try:
        from engine.core import claude
        from engine.core import db
        ok, why = claude.allowed("editor")
        if not ok:
            out["why"] = why
            return out
        kept = (db.get_meta(conn, "top_texts") or {}).get(moment.get("id", ""))
        if (kept and kept.get("evening") == db.get_meta(conn, "started_at") and fit(kept.get("top_text", ""))
                and not breaks_rule(kept.get("top_text", ""))
                and not restates_band(kept.get("top_text", ""), preset)):
            # one request per moment: a redone clip or another profile reuses the text
            out.update(top_text=kept["top_text"], top_origin=kept.get("top_origin", "claude"), reused=True)
            return out
        ctx = context(conn, moment, preset, duration)
        evening = db.get_meta(conn, "started_at")
        deadline = time.monotonic() + TIMEOUT_S
        out["cost_usd"] = 0.0
        for attempt in (1, 2):
            r = claude.request("editor", build_request(ctx), TIMEOUT_S, ref=ref, evening=evening,
                               deadline=deadline)
            got = fit(str((r.answer or {}).get("top_text", "")))
            out["cost_usd"] = round(out["cost_usd"] + (r.cost_usd or 0.0), 6)
            out["usage"] = r.usage
            if got is None:
                claude.reject(r, "textul de sus nu se potrivește (gol, prea lung sau litere fără font)")
                out["why"] = "răspunsul nu se potrivește"
                return out
            broken = breaks_rule(got)
            if broken:  # AM: a person by looks or the clapperboard: the local text instead
                claude.reject(r, f"textul de sus {broken}")
                out["why"] = f"răspunsul {broken}: „{got}”"
                return out
            again = restates_band(got, preset)
            twin = same_opening(got, used_texts(conn, moment.get("id", "")))
            if not again and (not twin or attempt == 2 or time.monotonic() >= deadline - 1.0):
                break  # A14: a second answer that still opens alike is kept
            if not again:
                # A14: the texts of one evening repeated one formula: one more request
                out["attempts"] = attempt
                ctx += (f"\nRăspunsul tău de dinainte, „{got}”, începe la fel ca „{twin}”, "
                        "un text deja folosit în seara aceasta. Scrie o frază care începe altfel "
                        "și spune altceva despre acest moment al muzicii.")
                continue
            # AC: a text that only repeats the band under it: one more request, then local
            claude.reject(r, f"textul de sus {again}")
            out["why"] = f"răspunsul {again}: „{got}”"
            out["attempts"] = attempt
            if attempt == 2 or time.monotonic() >= deadline - 1.0:
                return out
            ctx += (f"\nRăspunsul tău de dinainte, „{got}”, {again}. Banda arată deja asta. "
                    "Scrie altă frază, despre ce se întâmplă în acest moment al muzicii.")
        out.pop("why", None)
        out.update(top_text=got, top_origin="claude")
        with db.write(conn):
            kept = db.get_meta(conn, "top_texts") or {}
            kept[moment.get("id", "")] = {"top_text": got, "top_origin": "claude", "evening": evening,
                                          "cost_usd": r.cost_usd}
            db.set_meta(conn, "top_texts", kept)
        return out
    except Exception as exc:  # noqa: BLE001  any failure: the local text
        out["why"] = f"{type(exc).__name__}: {exc}"[:200]
        return out
    finally:
        out["seconds"] = round(time.monotonic() - t0, 2)


class Writer:
    """`write` in a thread, started before the cut, read after it (the request
    runs while ffmpeg works). `result(wait)` gives the local text when the thread
    is not done in time."""

    def __init__(self, conn_path, moment: dict, preset: dict | None, duration: float, ref: str | None):
        self.moment, self.preset, self.duration, self.ref = moment, preset, duration, ref
        self.local = local_text(moment, preset) if wanted(preset) else ""
        self._out: dict | None = None
        self._path = conn_path
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        from engine.core import db
        conn = db.connect(self._path) if self._path and Path(self._path).is_file() else None
        try:
            if conn is None:
                self._out = {"top_text": self.local, "top_origin": "local", "top_local": self.local}
                return
            self._out = write(conn, self.moment, self.preset, self.duration, self.ref)
        finally:
            if conn is not None:
                conn.close()

    def result(self, wait_s: float) -> dict:
        self._t.join(max(wait_s, 0.0))
        if self._out is None:
            return {"top_text": self.local, "top_origin": "local", "top_local": self.local,
                    "why": "Redactorul nu a răspuns la timp"}
        return self._out
