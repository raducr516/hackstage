"""The top text of a clip (card A10, step 3; decision D8 "da"): written by the
Redactor (Claude, through the one client of the application and its ledger, use
`editor`), once per automatic clip, while the clip is cut. Only text leaves the
laptop (plan 6.5): the song, artist and event of the preset, the moment's kind,
reason and subject, its journal lines, and Claude's earlier description of the
performers (A9T), never a picture or a sound.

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
    "Ești Redactorul aplicației Grefier, care face singură clipuri verticale de 15–35 de secunde "
    "dintr-un concert, pentru TikTok și Instagram. Scrii textul de sus al unui clip: o singură "
    "frază scurtă, în română corectă, cu diacritice (ș, ț, ă, î, â), care îl face pe cel care "
    "derulează să se oprească. Reguli: cel mult 45 de caractere (niciodată peste 60); fără "
    "ghilimele, fără emoji, fără hashtag-uri, fără punct la final; nu inventa nume, locuri sau fapte "
    "care nu sunt în datele primite (dacă artistul nu e numit, nu îi da un nume; poți descrie omul "
    "cum e descris în date); fără superlative goale („incredibil”, „epic”); nu repeta titlul piesei "
    "decât dacă ajută. Spune ce se întâmplă în moment (de exemplu cine cântă, ce intră, ce urcă). "
    "Numește oamenii firesc, după rol sau după un semn ușor de văzut: „solistul”, „omul cu șapcă”, "
    "„chitaristul cu părul lung”; niciodată o haină sau un obiect ca subiect („cămașa cântă” e greșit). "
    "Exemple de ton: „Solistul cu părul lung prinde refrenul”, „Aici intră a doua chitară”, "
    "„Doi oameni, o chitară, sala tace”. "
    "Întorci doar obiectul JSON cerut."
)


def local_text(moment: dict, preset: dict | None) -> str:
    """What the application already knows: the moment's own text (from its kind),
    else the song or the artist, else a plain line."""
    p = preset or {}
    own = (moment.get("top_text") or "").strip()
    who = p.get("song") or p.get("artist") or ""
    if own and own not in GENERIC:
        text = own
    elif who:
        text = f"{who}, live"
    else:
        text = own or "Momentul serii"
    return fit(text) or "Momentul serii"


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
    lines = [
        f"Piesa: {p.get('song') or 'necunoscută'}",
        f"Artistul: {p.get('artist') or 'nenumit în date'}",
        f"Evenimentul: {p.get('event') or 'necunoscut'}",
        f"Felul momentului: {moment.get('kind', '')}",
        f"Ce se vede: {moment.get('subject', '')}",
        f"De ce e un moment (motivul aplicației): {moment.get('reason', '')}",
        f"Textul local, de îmbunătățit: {local_text(moment, preset)}",
        f"Durata clipului: {duration:.0f} s",
    ]
    try:
        from engine.edit import vision
        seen = vision.stored(conn, moment["id"])
    except Exception:  # noqa: BLE001
        seen = None
    if seen:
        who = "; ".join(f"{x.get('id')}: {x.get('looks', '')}" for x in seen.get("performers") or [])
        if who:
            lines.append(f"Interpreții (descriși de Claude din cadre): {who}")
        sing = [x.get("singer") for x in seen.get("instants") or [] if x.get("singer")]
        if sing:
            lines.append("Cine cântă, în ordine, la câteva clipe din moment: " + ", ".join(sing))
    try:
        rows = conn.execute("SELECT data FROM journal ORDER BY seq").fetchall()
        got = []
        for r in rows:
            d = json.loads(r[0])
            if d.get("kind") in ("music", "sound", "speech", "scene") and \
                    moment.get("start_t", 0) - 2 <= d.get("t", -1e9) <= moment.get("end_t", 0) + 2:
                got.append(f"{d.get('t', 0):.0f} s, {d.get('kind')}: {d.get('text', '')}")
        if got:
            lines.append("Jurnalul momentului:\n" + "\n".join(got[-12:]))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)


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


def write(conn: sqlite3.Connection, moment: dict, preset: dict | None, duration: float,
          ref: str | None = None) -> dict:
    """{top_text, top_origin, top_local, cost_usd, seconds, why?}. Never raises."""
    t0 = time.monotonic()
    local = local_text(moment, preset)
    out = {"top_text": local, "top_origin": "local", "top_local": local, "cost_usd": 0.0}
    try:
        from engine.core import claude
        from engine.core import db
        kept = (db.get_meta(conn, "top_texts") or {}).get(moment.get("id", ""))
        if kept and kept.get("evening") == db.get_meta(conn, "started_at") and fit(kept.get("top_text", "")):
            # one request per moment: a redone clip or another profile reuses the text
            out.update(top_text=kept["top_text"], top_origin=kept.get("top_origin", "claude"), reused=True)
            return out
        ok, why = claude.allowed("editor")
        if not ok:
            out["why"] = why
            return out
        req = build_request(context(conn, moment, preset, duration))
        evening = db.get_meta(conn, "started_at")
        r = claude.request("editor", req, TIMEOUT_S, ref=ref, evening=evening,
                           deadline=time.monotonic() + TIMEOUT_S)
        got = fit(str((r.answer or {}).get("top_text", "")))
        out["cost_usd"] = r.cost_usd
        out["usage"] = r.usage
        if got is None:
            claude.reject(r, "textul de sus nu se potrivește (gol, prea lung sau litere fără font)")
            out["why"] = "răspunsul nu se potrivește"
            return out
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
        self.local = local_text(moment, preset)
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
