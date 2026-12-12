"""The Redactor (card A6, steps 4-10): Claude reads the evening's journal as
text and answers with the moments, in a fixed JSON form.

Only text leaves the laptop (plan 6.5): the journal, the candidates, the
person's instructions, what was cut, approved and rejected. Never picture or
sound.

Three modes (`Cost.mode`, env GREFIER_EDITOR):
- `local`: no call. The local score answers in the Redactor's form, its texts
  written from templates (step 10), and the answer is saved as a recording;
- `recorded` (default): answer n of this preset is read from
  ~/hackstage-date/redactor/<preset>/call-<n>.json; a missing one is made
  locally and saved, as in `local`;
- `live`: a real call. Allowed only with decision D8 = "da" (GREFIER_D8=da)
  and ANTHROPIC_API_KEY in the environment; otherwise the mode falls back to
  `recorded` with a line saying why. On 12 Dec D8 is not "da": no code path,
  test or session calls the API.

The request follows the `claude-api` skill (read at 12:49, 12 Dec): model
`claude-opus-5-5` (D3), `output_config.effort` set explicitly (`low`),
`output_config.format` a JSON schema (structured outputs), no tools and no
forced tool choice, no sampling parameters, automatic caching (top-level
`cache_control`) plus one breakpoint at the end of the fixed part (the
system block), the server-side refusal fallback (`fallbacks: "default"`, beta
`server-side-fallback-2026-07-01`, which the skill asks for by default on this
model), and the stop reason checked (`end_turn` only; `refusal`, `max_tokens`
and anything else reject the answer). The key is read only from the
environment.

Prices (skill table, cached 2026-11-03, read on 12 Dec): Opus 5.5 $4 / MTok in,
$20 / MTok out, cache reads $0.20 / MTok, 5-minute cache writes 1.25 x input.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from engine.core import contract as c

MODEL = "claude-opus-5-5"
EFFORT = "low"
MAX_TOKENS = 16000
TIMEOUT_S = 20.0          # step 7: after this the local decision goes on (real time)
GATHER_S = 5.0            # triggers within this (show clock) go in one call
ROUTINE_S = 45.0          # a routine call when the journal has new lines
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PRICES = {MODEL: {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}}
CAP_TOTAL_USD, CAP_HOUR_USD = 60.0, 6.0  # D3
RECORDINGS = Path(os.environ.get("GREFIER_RECORDINGS",
                                 str(Path.home() / "hackstage-date" / "redactor")))

ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["moments"],
    "properties": {"moments": {"type": "array", "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["start_t", "peak_t", "end_t", "status", "kind", "subject", "score",
                     "confidence", "reason", "top_text", "post_text", "safety_flags"],
        "properties": {
            "start_t": {"type": "number"},
            "peak_t": {"type": "number"},
            "end_t": {"type": "number"},
            "status": {"type": "string", "enum": ["ready", "pending"]},
            "kind": {"type": "string"},
            "subject": {"type": "string"},
            "score": {"type": "object", "additionalProperties": False,
                      "required": ["hook", "strength", "clarity", "reaction", "quality"],
                      "properties": {k: {"type": "number"} for k in
                                     ("hook", "strength", "clarity", "reaction", "quality")}},
            "confidence": {"type": "number"},
            "reason": {"type": "string"},
            "top_text": {"type": "string"},
            "post_text": {"type": "string"},
            "safety_flags": {"type": "array", "items": {"type": "string"}},
        }}}},
}

SYSTEM_TEMPLATE = """Ești Redactorul aplicației Grefier: urmărești o seară de concert prin jurnalul ei scris și alegi fazele care merită un clip vertical de 10-35 de secunde, pus pe rețele cât încă se cântă.

Ce primești. Jurnalul serii, linie cu linie: timpul pe ceasul serii (secunde de la începutul serii), felul liniei (sunet, muzică, scenă, vorbă, marcaj, sistem), sursa sau unghiul și un text scurt cu valori. Jurnalul doar crește; liniile vechi nu se schimbă. După jurnal vine partea care se schimbă: candidații găsiți de detectorul local (cu fereastra, vârful, scorul local și motivul lui), consemnele omului, ce s-a tăiat deja în clipuri, ce a aprobat și ce a respins omul. Nu primești imagine și nici sunet: judeci doar din text.

Ce întorci. O listă de faze, care poate fi goală. Pentru fiecare: start_t, peak_t, end_t pe ceasul serii, cu start_t <= peak_t <= end_t; fereastra începe cu 6-12 secunde înaintea vârfului, ca să prindă cauza, și se termină după ce sala se liniștește. Starea: "ready" dacă faza e gata de montat, "pending" dacă reacția sălii încă n-a venit. kind (de exemplu crowd_roar, drop, singalong, speech, marker), subject (ce se vede, pe scurt), scorul pe cinci părți, confidence între 0 și 1, reason (o singură propoziție în română, cu diacritice, care spune de ce), top_text (textul de sus al clipului, cel mult 40 de caractere), post_text (textul postării; se termină cu „Montat automat cu AI.”), safety_flags (de exemplu "minor_in_frame", "injury", "explicit_language"; listă goală dacă nu e nimic).

Cântarul scorului (plan 6.5). hook 0-25: primele două secunde ale clipului țin privirea. strength 0-25: forța momentului. clarity 0-20: se înțelege fără context. reaction 0-15: reacția sălii. quality 0-15: imaginea și sunetul. Suma e scorul total. Un clip cu scor de cel puțin {ready_min_score:g} și încredere de cel puțin {ready_min_confidence:g} intră în coadă ca „gata”; sub ele, ca „de văzut”. Fazele cu scor sub {edit_min_score:g} nu se montează: nu le propune.

Profilul „{profile_name}”: clipul are între {min_len_s:g} și {max_len_s:g} secunde, ținta {target_len_s:g}; ponderile părților: {weights}. Cadre împrumutate din alte surse: {borrowed}.

Cum citești jurnalul. O linie arată așa: „134.0 sound proba - | 2:14 Sala a urcat cu 12,0 abateri | crowd_dev=12”. Primul număr e timpul serii, apoi felul, sursa, unghiul (sau „-”), textul și valorile. „Abateri” înseamnă de câte ori trece valoarea peste variația obișnuită a ultimelor 90 de secunde: 2-3 abateri e o mișcare, peste 6 e o explozie. „Cădere” e basul care revine după câteva secunde de pauză (drop). Liniile de scenă spun când se schimbă unghiul imaginii (larg, prim-plan, public, aerian) și când apar salturi de mișcare sau de lumină. Liniile de sistem spun ce face aplicația (o sursă s-a sincronizat, un clip e gata) și nu sunt faze.

Reguli. Propune doar intervale care există deja în jurnal: niciun timp după ultima linie, niciun timp viitor. Nu propune o fază care se suprapune cu un clip deja tăiat. Aceeași fază propusă de două ori se recunoaște după interval: păstrează-i capetele dacă nu ai un motiv. Fulgerele și stroboscopul singure nu sunt o fază. O fază marcată de om („Asta!”) se păstrează. Dacă nu e nimic de propus, întoarce lista goală."""


def system_text(profile: c.Profile) -> str:
    r = profile.rules
    return SYSTEM_TEMPLATE.format(
        ready_min_score=r.ready_min_score, ready_min_confidence=r.ready_min_confidence,
        edit_min_score=r.edit_min_score, profile_name=profile.name, min_len_s=r.min_len_s,
        max_len_s=r.max_len_s, target_len_s=r.target_len_s,
        weights=json.dumps(r.weights.model_dump(), sort_keys=True),
        borrowed="da" if r.borrowed_shots else "nu")


def journal_text(lines: list[c.JournalLine]) -> str:
    out = []
    for j in lines:
        vals = " ".join(f"{k}={v:g}" for k, v in sorted(j.values.items()))
        who = j.source_id or "-"
        out.append(f"{j.t:.1f} {j.kind} {who} {j.angle or '-'} | {j.text}" + (f" | {vals}" if vals else ""))
    return "\n".join(out)


@dataclass
class Tail:
    """The short part that changes on every call."""
    now_t: float
    candidates: list[dict] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)
    cut: list[dict] = field(default_factory=list)       # clips made: {start_t, end_t, moment_id?}
    approved: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)

    def text(self) -> str:
        return json.dumps({"acum_t": round(self.now_t, 1), "candidati": self.candidates,
                           "consemne": self.instructions, "taiate": self.cut,
                           "aprobate": self.approved, "respinse": self.rejected},
                          ensure_ascii=False, sort_keys=True)


def build_request(profile: c.Profile, journal: list[c.JournalLine], tail: Tail) -> dict:
    """The keyword arguments of `client.beta.messages.create` (step 5). Built
    the same in every mode, so the recordings hold the exact request."""
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
        "cache_control": {"type": "ephemeral"},  # automatic caching for the growing part
        "system": [{"type": "text", "text": system_text(profile),
                    "cache_control": {"type": "ephemeral"}}],  # end of the fixed part
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Jurnalul serii până acum:\n" + journal_text(journal)},
            {"type": "text", "text": "Ce s-a schimbat (candidați, consemne, tăiate, aprobate, "
                                     "respinse):\n" + tail.text()},
        ]}],
        "output_config": {"effort": EFFORT,
                          "format": {"type": "json_schema", "schema": ANSWER_SCHEMA}},
    }


# ---------------------------------------------------------------- answers


class EditorError(RuntimeError):
    pass


def parse_response(resp) -> tuple[dict, dict]:
    """(answer, usage) from an SDK Message; checks the stop reason first."""
    stop = getattr(resp, "stop_reason", None)
    if stop == "refusal":
        det = getattr(resp, "stop_details", None)
        raise EditorError(f"Redactorul a refuzat ({getattr(det, 'category', None) or 'fără categorie'}).")
    if stop != "end_turn":
        raise EditorError(f"Răspuns neterminat (stop_reason={stop}).")
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), None)
    if text is None:
        raise EditorError("Răspunsul nu are text.")
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as exc:
        raise EditorError(f"Răspunsul nu e JSON: {exc}") from exc
    u = resp.usage
    usage = {"input_tokens": getattr(u, "input_tokens", 0) or 0,
             "output_tokens": getattr(u, "output_tokens", 0) or 0,
             "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
             "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0}
    return answer, usage


def cost_usd(usage: dict, model: str = MODEL) -> float:
    p = PRICES[model]
    return round((usage.get("input_tokens", 0) * p["input"]
                  + usage.get("output_tokens", 0) * p["output"]
                  + usage.get("cache_read_input_tokens", 0) * p["cache_read"]
                  + usage.get("cache_creation_input_tokens", 0) * p["cache_write"]) / 1e6, 6)


@dataclass
class Limits:
    """What the validation checks against (step 6)."""
    now_t: float
    archive: tuple[float, float] | None
    min_len_s: float
    max_len_s: float
    clips: list[tuple[float, float]]
    # continuous coverage (review A6, no. 2): picture of any source, sound of the reference
    picture: list[tuple[float, float]] | None = None
    sound: list[tuple[float, float]] | None = None


def covered(spans: list[tuple[float, float]] | None, a: float, b: float) -> bool:
    """[a, b] lies inside one continuous span (None: not checked)."""
    if spans is None:
        return True
    return any(x <= a + 1e-6 and b <= y + 1e-6 for x, y in spans)


def validate(item: dict, lim: Limits) -> tuple[c.ScoreParts | None, str | None]:
    """None, reason when the proposed moment must not be cut."""
    try:
        a, p, b = float(item["start_t"]), float(item["peak_t"]), float(item["end_t"])
    except (KeyError, TypeError, ValueError):
        return None, "timpi lipsă"
    if not all(math.isfinite(x) for x in (a, p, b)) or not a <= p <= b:
        return None, "timpi în altă ordine decât început ≤ vârf ≤ sfârșit"
    if b > lim.now_t + 1e-6:
        return None, f"timp din viitor ({b:.1f} s, acum {lim.now_t:.1f} s)".replace(".", ",")
    if lim.archive is None or a < lim.archive[0] - 1e-6 or b > lim.archive[1] + 1e-6:
        return None, "intervalul nu e pe disc"
    if not covered(lim.picture, a, b):
        return None, "imaginea are un gol în interval (arhiva nu e continuă)"
    if not covered(lim.sound, a, b):
        return None, "sunetul serii are un gol în interval (arhiva nu e continuă)"
    if not lim.min_len_s - 1e-6 <= b - a <= lim.max_len_s + 1e-6:
        return None, f"durata {b - a:.1f} s e în afara profilului".replace(".", ",")
    for ca, cb in lim.clips:
        if a < cb and b > ca:
            return None, "se suprapune cu un clip făcut"
    if item.get("status") not in ("ready", "pending"):
        return None, "stare necunoscută"
    try:
        parts = c.ScoreParts(**item["score"])
        conf = float(item["confidence"])
    except Exception:  # noqa: BLE001  pydantic or a missing key
        return None, "scor în afara cântarului"
    if not 0 <= conf <= 1:
        return None, "încredere în afara lui 0..1"
    std = c.ScoreWeights()  # the Redactor scores on the plan's scale (25/25/20/15/15)
    if any(getattr(parts, k) > getattr(std, k) + 1e-6 for k in
           ("hook", "strength", "clarity", "reaction", "quality")):
        return None, "scor în afara cântarului"
    return parts, None


# ---------------------------------------------------------------- recordings


def preset_slug(name: str) -> str:
    import unicodedata
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name.lower())
                    if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    return s[:60] or "seara"


def recording_path(preset_name: str, n: int) -> Path:
    return RECORDINGS / preset_slug(preset_name) / f"call-{n:04d}.json"


def load_recording(preset_name: str, n: int) -> dict | None:
    p = recording_path(preset_name, n)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_recording(preset_name: str, n: int, request: dict, answer: dict, made_by: str,
                   usage: dict | None = None) -> Path:
    p = recording_path(preset_name, n)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"preset": preset_name, "call": n, "made_by": made_by,
                               "request": request, "answer": answer, "usage": usage or {}},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return p


# ---------------------------------------------------------------- the live call


NO_CALLS_ENV = "GREFIER_NO_CALLS"


def offline_env(env: dict | None = None) -> dict:
    """The environment of a run that must never call the API (review A6, no. 1):
    the tests, ./smoke and the measuring tools. Recorded answers, no key, no D8,
    and a switch that `live_allowed` obeys before anything else; every process
    started from this environment inherits it."""
    out = dict(os.environ if env is None else env)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GREFIER_D8", "GREFIER_VISION_ALLOWED"):
        out.pop(k, None)
    out[NO_CALLS_ENV] = "1"
    out["GREFIER_EDITOR"] = "recorded"
    return out


def force_offline() -> None:
    """`offline_env` applied to this process (and so to its children)."""
    new = offline_env()
    for k in list(os.environ):
        if k not in new:
            del os.environ[k]
    os.environ.update(new)


def live_allowed() -> tuple[bool, str]:
    if os.environ.get(NO_CALLS_ENV):
        return False, "rularea aceasta (teste, testul scurt, măsurare) merge doar pe răspunsuri înregistrate"
    if os.environ.get("GREFIER_D8", "").lower() != "da":
        return False, "decizia D8 nu e „da”: niciun apel plătit"
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False, "lipsește ANTHROPIC_API_KEY în mediu"
    return True, ""


def call_live(request: dict) -> tuple[dict, dict, float]:
    """One real call (only when `live_allowed`). Returns answer, usage, latency."""
    ok, why = live_allowed()
    if not ok:
        raise EditorError(why)
    import anthropic  # noqa: PLC0415  only in live mode; not installed while D8 is "no"
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    t0 = time.monotonic()
    resp = client.with_options(timeout=TIMEOUT_S, max_retries=0).beta.messages.create(**request)
    answer, usage = parse_response(resp)
    return answer, usage, time.monotonic() - t0


class Pending:
    """A call in flight in a thread; the brain never waits for it (plan 6.1)."""

    def __init__(self, n: int, request: dict, started: float):
        self.n, self.request, self.started = n, request, started
        self.result: tuple | None = None
        self.error: str | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            self.result = call_live(self.request)
        except Exception as exc:  # noqa: BLE001  any failure: the local decision stands
            self.error = str(exc)

    @property
    def done(self) -> bool:
        return not self.thread.is_alive()
