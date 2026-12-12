"""The second step of understanding a chat request (card A11): Claude chooses the
operation and its parameters in an answer constrained by a JSON schema.

Only text leaves: the request, the clip's cuts, the evening's cameras and the
performers as Claude's table of the cameras described them (letters and looks,
where each one is in each camera). One request, through the one client
(engine/core/claude.py, use `chat`, the one ledger). Without a key, with calls
off, at the cap, on a timeout or a broken answer: None, and the reply says the
request was not understood and lists what can be asked.
"""
from __future__ import annotations

import json

from engine.chat.rules import HELP

TIMEOUT_S = 25.0
MAX_TOKENS = 1500


def _null(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


ANGLES = {"type": "array", "items": {"type": "string", "enum": ["wide", "medium", "closeup", "crowd"]}}
SCHEMA = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": ["recut", "style", "standing", "find", "unknown"]},
        "shorten_to_s": _null({"type": "number"}),
        "half": {"type": "boolean"},
        "shift_start_s": _null({"type": "number"}),
        "more_angles": ANGLES,
        "less_angles": ANGLES,
        "more_sources": {"type": "array", "items": {"type": "string"}},
        "less_sources": {"type": "array", "items": {"type": "string"}},
        "focus": _null({"type": "string"}),
        "open_on": _null({"type": "string"}),
        "borrowed": _null({"type": "boolean"}),
        "max_shots": _null({"type": "integer"}),
        "style_id": _null({"type": "string"}),
        "what": _null({"type": "string", "enum": ["voice", "loudest"]}),
        "explanation": {"type": "string"},
    },
    "required": ["op", "shorten_to_s", "half", "shift_start_s", "more_angles", "less_angles",
                 "more_sources", "less_sources", "focus", "open_on", "borrowed", "max_shots",
                 "style_id", "what", "explanation"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ești asistentul de montaj al aplicației Greffier, care face clipuri verticale dintr-un concert "
    "filmat cu mai multe camere. Un om îți scrie în română o cerere despre un clip sau despre toată "
    "seara. Alegi o singură operație și parametrii ei, în forma cerută. Operațiile: "
    "`recut` (un montaj nou al aceluiași moment: `shorten_to_s` lungimea dorită în secunde, `half` "
    "la jumătate, `shift_start_s` mutarea începutului în secunde, negativ = mai devreme; "
    "`more_angles`/`less_angles` dintre wide, medium, closeup, crowd; `more_sources`/`less_sources` "
    "id-uri de camere din listă; `focus` litera interpretului pe care stă imaginea mai mult sau "
    "\"singer\" pentru cel care cântă; `open_on` litera interpretului pe care începe clipul; "
    "`borrowed` true/false pentru cadre împrumutate din alt moment; `max_shots` numărul maxim de "
    "cadre); `style` (`style_id` din listă: doar textul de pe clip); `standing` (un consemn pentru "
    "toate montajele de acum înainte, cu aceiași parametri de unghi, cameră, focus, împrumut); "
    "`find` (`what`: voice = unde a intrat vocea, loudest = cel mai tare moment); `unknown` când "
    "cererea nu se potrivește cu nimic de aici. Folosește doar literele interpreților și camerele "
    "din context; „stânga” și „dreapta” se citesc după poziția din imagine (x de la 0 la 1, 0 = "
    "stânga). Câmpurile nefolosite: null, false sau listă goală. `explanation`: o frază scurtă în "
    "română, cu diacritice, despre ce ai înțeles."
)


def context(ev, clip, styles: list[str]) -> str:
    from engine.chat.ops import edit_of
    from engine.edit.vision import Table, stored
    conn = ev.conn
    out = {"styles": styles}
    ed = edit_of(conn, clip.edit_id) if clip else None
    if clip is not None:
        out["clip"] = {"id": clip.id, "duration_s": clip.duration_s, "style": clip.style_id}
    if ed is not None:
        out["clip"]["cuts"] = [{"camera": x.source_id, "angle": str(x.angle), "from_s": round(x.start_t - ed.clip_start_t, 1),
                                "to_s": round(x.end_t - ed.clip_start_t, 1), "borrowed": x.borrowed}
                               for x in ed.cuts]
    shots = conn.execute("SELECT source_id, angle, SUM(end_t - start_t) AS s FROM shots "
                         "GROUP BY source_id, angle").fetchall()
    out["cameras"] = []
    for s in ev.sources():
        angles = {r["angle"]: round(r["s"]) for r in shots if r["source_id"] == s.id}
        if angles:
            out["cameras"].append({"id": s.id, "name": s.name, "seconds_by_angle": angles})
    have = stored(conn, clip.moment_id) if clip is not None and clip.moment_id else None
    if have and ed is not None:
        vt = Table(have)
        a, b = ed.clip_start_t, ed.clip_end_t
        out["performers"] = [{"letter": k, "looks": v} for k, v in sorted(vt.looks.items())]
        where = []
        for cam in sorted(vt.cameras):
            for p in sorted(vt.looks):
                x = vt.performer_x(cam, p, a, b)
                if x is not None:
                    where.append({"camera": cam, "letter": p, "x": round(x, 2)})
        out["where"] = where
        out["who_sings"] = vt.who_sings(a, b)
    return json.dumps(out, ensure_ascii=False)


def build_request(text: str, ctx: str) -> dict:
    from engine.core import claude
    return {
        "model": claude.MODEL,
        "max_tokens": MAX_TOKENS,
        "betas": [claude.FALLBACK_BETA],
        "fallbacks": "default",
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": f"Contextul (JSON): {ctx}"},
            {"type": "text", "text": f"Cererea omului: {text}"}]}],
        "output_config": {"effort": claude.EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def to_op(ans: dict) -> dict | None:
    """The answer as the rules' operation dict (only the fields that say something)."""
    op = ans.get("op")
    if op not in ("recut", "style", "standing", "find"):
        return None
    out: dict = {"op": op}
    for k in ("shorten_to_s", "shift_start_s", "focus", "open_on", "borrowed", "max_shots",
              "style_id", "what"):
        if ans.get(k) is not None and ans.get(k) != "":
            out[k] = ans[k]
    if ans.get("half"):
        out["half"] = True
    for k in ("more_angles", "less_angles", "more_sources", "less_sources"):
        if ans.get(k):
            out[k] = list(ans[k])
    if op == "style" and not out.get("style_id"):
        return None
    if op == "find" and not out.get("what"):
        return None
    if op in ("recut", "standing") and len(out) == 1:
        return None
    return out


def ask(ev, text: str, clip, styles: list[str], ref: str | None = None) -> tuple[dict | None, str, dict]:
    """(operation or None, why not / Claude's explanation, {cost_usd, seconds})."""
    from engine.core import claude, db
    ok, why = claude.allowed("chat")
    if not ok:
        return None, why, {}
    try:
        r = claude.request("chat", build_request(text, context(ev, clip, styles)), TIMEOUT_S, ref=ref,
                           evening=db.get_meta(ev.conn, "started_at"))
    except claude.ClaudeError as exc:
        return None, str(exc), {}
    op = to_op(r.answer if isinstance(r.answer, dict) else {})
    info = {"cost_usd": round(r.cost_usd, 4), "seconds": round(r.latency_s, 2)}
    return op, str((r.answer or {}).get("explanation", "")), info


__all__ = ["ask", "to_op", "context", "SCHEMA", "HELP"]
