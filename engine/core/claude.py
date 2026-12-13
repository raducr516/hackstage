"""The one Claude client of the application (block AW): one key loader, one set
of switches, one spend ledger, one place for the model name and effort.

Three uses call the API through here: the Redactor (`editor`, A6), Claude
looking at the cameras before a moment is planned (`vision`, A9T) and the last
word on a finished clip (`judge`, AV). Each builds its own request; this module
decides whether it may leave, sends it and counts what it cost.

The switches, in order (`allowed`):
- a failed write of the ledger in this process blocks every further call;
- `GREFFIER_NO_CALLS=1` (tests, ./smoke, the measuring tools) blocks every call,
  unless a measuring tool was given `--calls` on its command line (it sets
  `GREFFIER_CALLS_OPT_IN=1`; never inside pytest);
- `GREFFIER_D8` must be "da" (from the environment, or from the work copy's
  git-ignored `.env`);
- `ANTHROPIC_API_KEY` from the environment, else from `.env`; never printed,
  never logged, never stored;
- the use's own switch (`GREFFIER_VISION=0`, `GREFFIER_JUDGE=0`, `GREFFIER_EDITOR`).

The ledger (review AV no. 2, review A9T no. 2): one SQLite file for the whole
work copy (`data/ledger.db`, `GREFFIER_LEDGER` to move it), not the evening's
database, so a new evening does not reset the project's spend (D3: 60 $ in
total, 6 $ per hour). Before a request leaves, its worst cost (images and text
in, `max_tokens` out) is reserved in one write transaction that also checks
the cap; the row is settled with the real cost after the answer, or kept at
the reserved amount when the answer never came (a timeout may still be
billed). A reservation that cannot be written means no request; a settlement
that cannot be written blocks every further request of the process.

The request follows the `claude-api` skill: `client.beta.messages.create`,
`output_config.effort` set explicitly, no `thinking` parameter, no sampling
parameters, `output_config.format` with a JSON schema, `stop_reason` checked
before the content, the server-side refusal fallback, `max_retries=0` and the
caller's timeout.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

MODEL = "claude-opus-5-5"
EFFORT = "low"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PRICES = {MODEL: {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}}
CAP_TOTAL_USD, CAP_HOUR_USD = 90.0, 90.0  # D3, ridicat la 18:11: tot creditul (90 $), fără limită pe oră
NO_CALLS_ENV = "GREFFIER_NO_CALLS"
OPT_IN_ENV = "GREFFIER_CALLS_OPT_IN"
USES = ("editor", "vision", "judge", "chat")  # A11: the chat's understanding
IMAGE_TOKENS = 1600       # the most one image can cost in input tokens (reservation)
TEXT_TOKENS = 4000        # system text and labels (reservation)

# A15: no internet. Before each request (and at the demo's start) a short check of
# the connection; when it fails, or a request passes CALL_LIMIT_S, the process goes
# on with the answers recorded at a rehearsal (`./demo pastreaza`), else the local
# decision. The state of the connection is shared through <GREFFIER_DATA>/net.json,
# so the server shows it in the top bar (Cost.offline).
_h = os.environ.get("GREFFIER_NET_HOST", "api.anthropic.com:443")  # a closed port forces the check to fail
NET_HOST = (_h.rsplit(":", 1)[0], int(_h.rsplit(":", 1)[1]) if ":" in _h else 443)
NET_TIMEOUT_S = 2.0
NET_TTL_S = 10.0          # a check is good for this long in one process
OFFLINE_HOLD_S = 60.0     # after a failed check or a slow call: no request for this long
CALL_LIMIT_S = 20.0       # card A15: a call past 20 s goes to the recorded answers
OFFLINE_ENV = "GREFFIER_OFFLINE"   # "1": the evening runs on recorded answers from the start
_NET: dict = {}

_BLOCKED: str | None = None
_LOCK = threading.Lock()
_CLIENT = None


class ClaudeError(Exception):
    """No usable answer. `.usage` holds what the request reported, if anything."""

    def __init__(self, message: str, usage: dict | None = None):
        super().__init__(message)
        self.usage = usage or {}


# ---------------------------------------------------------------- key and switches


def _dotenv() -> dict[str, str]:
    env = ROOT / ".env"
    out: dict[str, str] = {}
    if not env.is_file():
        return out
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        if k == "GREFIER_D8":
            out.setdefault("GREFFIER_D8", v.strip().strip("'\""))
        if k in ("ANTHROPIC_API_KEY", "GREFFIER_D8"):
            out[k] = v.strip().strip("'\"")
    return out


def _calls_off() -> bool:
    if not os.environ.get(NO_CALLS_ENV):
        return False
    opted = os.environ.get(OPT_IN_ENV) == "1" or os.environ.get("GREFFIER_VISION_ALLOWED") == "1"
    return not opted or "PYTEST_CURRENT_TEST" in os.environ


def api_key() -> str | None:
    """The key, from the environment, else from `.env`; None while calls are off."""
    if _calls_off():
        return None
    return os.environ.get("ANTHROPIC_API_KEY") or _dotenv().get("ANTHROPIC_API_KEY") or None


def d8() -> bool:
    v = os.environ.get("GREFFIER_D8") or ("" if _calls_off() else _dotenv().get("GREFFIER_D8", ""))
    return v.lower() == "da"


def use_enabled(use: str) -> bool:
    if use == "vision":
        return os.environ.get("GREFFIER_VISION", "1") != "0"
    if use == "judge":
        return os.environ.get("GREFFIER_JUDGE", "1") != "0"
    return True


def allowed(use: str) -> tuple[bool, str]:
    """(True, "") when a request of this use may leave now (the cap is checked
    again, atomically, by the reservation); else (False, Romanian reason).
    A15: with GREFFIER_OFFLINE=1 a request is allowed without key or D8: it never
    leaves, `request()` answers from the rehearsal's recordings or refuses."""
    if forced_offline() and not _calls_off() and not _BLOCKED and use_enabled(use):
        return True, ""
    if _BLOCKED:
        return False, f"registrul de cheltuieli nu a putut fi scris ({_BLOCKED}); niciun apel până la repornire"
    if _calls_off():
        return False, "rularea aceasta (teste, testul scurt, măsurare) nu cheamă API-ul"
    if not d8():
        return False, "decizia D8 nu e „da” (GREFFIER_D8): niciun apel plătit"
    if not api_key():
        return False, "lipsește cheia ANTHROPIC_API_KEY"
    if not use_enabled(use):
        return False, f"apelurile „{use}” sunt oprite din configurare"
    total, hour = spent()[:2]
    if total >= CAP_TOTAL_USD:
        return False, f"plafonul total de {CAP_TOTAL_USD:.0f} $ e atins ({total:.2f} $)"
    if hour >= CAP_HOUR_USD:
        return False, f"plafonul de {CAP_HOUR_USD:.0f} $ pe oră e atins ({hour:.2f} $)"
    return True, ""


def forced_offline() -> bool:
    return os.environ.get(OFFLINE_ENV) == "1"


def net_path() -> Path | None:
    d = os.environ.get("GREFFIER_DATA")
    return Path(d) / "net.json" if d else None


def net_state() -> dict | None:
    """What the processes of this evening last found (None: nothing written)."""
    p = net_path()
    if p is None or not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_net(online: bool, why: str, hold_s: float = 0.0) -> None:
    p = net_path()
    if p is None or not p.parent.is_dir():
        return
    now = time.time()
    old = net_state() or {}
    since = old.get("since_epoch") if old.get("online") == online else now
    data = {"online": online, "why": why, "since_epoch": since or now, "checked_epoch": now,
            "until_epoch": now + hold_s if not online else None}
    try:
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _probe() -> tuple[bool, str]:
    """One short TCP connection to the API host, in a thread (DNS has no timeout)."""
    import socket
    box: dict = {}

    def go():
        try:
            socket.create_connection(NET_HOST, timeout=NET_TIMEOUT_S).close()
            box["ok"] = True
        except OSError as exc:
            box["err"] = type(exc).__name__
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(NET_TIMEOUT_S + 0.5)
    if box.get("ok"):
        return True, ""
    return False, f"fără legătură cu {NET_HOST[0]} ({box.get('err', 'nu a răspuns în timp')})"


def online(fresh: bool = False) -> tuple[bool, str]:
    """(True, "") when requests may try the network now; else (False, Romanian reason).
    Forced off by GREFFIER_OFFLINE=1; off while another process of the evening found
    the network down or a call too slow (net.json, OFFLINE_HOLD_S); otherwise a short
    check, kept NET_TTL_S in this process."""
    if forced_offline():
        return False, "pornit pe răspunsurile de la repetiție (GREFFIER_OFFLINE=1)"
    now = time.time()
    shared = net_state()
    if shared and not shared.get("online") and (shared.get("until_epoch") or 0) > now:
        return False, str(shared.get("why") or "fără internet")
    if not fresh and _NET.get("at", 0) > now - NET_TTL_S:
        return _NET["ok"], _NET["why"]
    ok, why = _probe()
    _NET.update(at=now, ok=ok, why=why)
    if not ok or (shared and not shared.get("online")) or shared is None:
        _write_net(ok, why, OFFLINE_HOLD_S)
    return ok, why


def mark_offline(why: str) -> None:
    _NET.update(at=time.time(), ok=False, why=why)
    _write_net(False, why, OFFLINE_HOLD_S)


# ---------------------------------------------------------------- recorded answers


def answers_dir() -> Path | None:
    """Where this evening keeps its answers for `./demo pastreaza` (only when the
    demo asks for it, GREFFIER_KEEP_ANSWERS=1); never in git (data/ is ignored and
    tests/hygiene.py catches a `raspunsuri/` path)."""
    if os.environ.get("GREFFIER_KEEP_ANSWERS") != "1" or not os.environ.get("GREFFIER_DATA"):
        return None
    return Path(os.environ["GREFFIER_DATA"]) / "raspunsuri"


def rehearsal_dir() -> Path:
    return Path(os.environ.get("GREFFIER_REHEARSAL") or ROOT / "data" / "repetitie") / "raspunsuri"


def fingerprint(req: dict) -> str:
    """What a request asks, stable across evenings (review a15a no. 3): its system
    text and every text block, in order (images are left out: they are the frames
    the text names)."""
    import hashlib
    parts = [json.dumps(req.get("system", ""), ensure_ascii=False, sort_keys=True)]
    for m in req.get("messages", []):
        content = m.get("content")
        if isinstance(content, str):
            parts.append(content)
            continue
        for blk in content or []:
            if blk.get("type") == "text":
                parts.append(blk.get("text", ""))
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:20]


def _key(use: str, ref: str | None, req: dict) -> tuple[str, str, str]:
    """(folder, file stem, fingerprint): one folder per use and moment/clip; the
    file is named after what the request asks."""
    import re
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", ref or "fara-ref")[:80]
    fp = fingerprint(req)
    return f"{use}/{safe}", fp, fp


def _save_answer(key: tuple[str, str, str], answer: dict, usage: dict, latency: float) -> None:
    d = answers_dir()
    if d is None:
        return
    try:
        folder = d / key[0]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{key[1]}.json").write_text(json.dumps(
            {"answer": answer, "usage": usage, "request_latency_s": round(latency, 2), "model": MODEL,
             "fingerprint": key[2]}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def recorded(key: tuple[str, str, str]) -> tuple[dict | None, bool]:
    """(the rehearsal's answer to this request or None, whether answers for this
    use and moment/clip exist for other requests). A15 (review a15 no. 3): with
    GREFFIER_NO_RECORDINGS=1 (./demo, answers kept from another preset) nothing is recorded."""
    if os.environ.get("GREFFIER_NO_RECORDINGS") == "1":
        return None, False
    folder = rehearsal_dir() / key[0]
    p = folder / f"{key[1]}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("fingerprint", key[2]) == key[2]:
            return data["answer"], False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None, folder.is_dir() and any(folder.glob("*.json"))


def rehearsal_latency() -> float | None:
    """The median latency of the rehearsal's recorded answers (card A15: above 12 s
    the demo runs on the recordings from the start), or None without any."""
    vals = []
    for p in rehearsal_dir().glob("*/*/*.json"):
        try:
            vals.append(float(json.loads(p.read_text(encoding="utf-8"))["request_latency_s"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2


def cost_usd(usage: dict, model: str = MODEL) -> float:
    p = PRICES.get(model, PRICES[MODEL])
    return round((usage.get("input_tokens", 0) * p["input"]
                  + usage.get("output_tokens", 0) * p["output"]
                  + usage.get("cache_read_input_tokens", 0) * p["cache_read"]
                  + usage.get("cache_creation_input_tokens", 0) * p["cache_write"]) / 1e6, 6)


# ---------------------------------------------------------------- the ledger


LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    use TEXT NOT NULL,            -- editor | vision | judge
    ref TEXT,                     -- the moment or clip it was for
    evening TEXT,                 -- the evening's start (started_at), when known
    created_epoch REAL NOT NULL,
    state TEXT NOT NULL,          -- reserved | done | failed
    reserved_usd REAL NOT NULL,
    cost_usd REAL,                -- the real cost (null while reserved)
    input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
    cache_read INTEGER DEFAULT 0, cache_write INTEGER DEFAULT 0,
    latency_s REAL, note TEXT
);
"""
SPEND = "CASE WHEN state='reserved' OR cost_usd IS NULL THEN reserved_usd ELSE cost_usd END"
# A14: what the finished requests cost (a request in flight counts 0, not its reservation):
# the evening's figure in the state and in tools/figures.py; the cap keeps SPEND
SETTLED = f"CASE WHEN state='reserved' THEN 0 ELSE {SPEND} END"


def ledger_path() -> Path:
    return Path(os.environ.get("GREFFIER_LEDGER") or ROOT / "data" / "ledger.db")


@contextmanager
def _ledger():
    p = ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(LEDGER_SCHEMA)
        yield conn
    finally:
        conn.close()


def spent(evening: str | None = None) -> tuple[float, float, int, dict[str, float]]:
    """(total $, last hour $, requests, $ per use) of the whole ledger; with
    `evening`, the total and per-use figures of that evening only (the cap is
    always on the whole ledger). A ledger that cannot be read counts as the cap.
    A14: an evening's total and per-use figures count what its finished requests
    cost; a request in flight is not counted at its reservation (an upper bound),
    so the state and tools/figures.py give the same, steady number while it runs."""
    try:
        with _ledger() as conn:
            where, args = ("WHERE evening=?", (evening,)) if evening else ("", ())
            what = SETTLED if evening else SPEND
            total, n = conn.execute(f"SELECT COALESCE(SUM({what}), 0), COUNT(*) FROM requests {where}",
                                    args).fetchone()
            hour = conn.execute(f"SELECT COALESCE(SUM({SPEND}), 0) FROM requests WHERE created_epoch > ?",
                                (time.time() - 3600,)).fetchone()[0]
            per = {u: float(v) for u, v in conn.execute(
                f"SELECT use, SUM({what}) FROM requests {where} GROUP BY use", args)}
        return float(total), float(hour), int(n), per
    except sqlite3.Error as exc:
        _block(f"citire: {exc}")
        return CAP_TOTAL_USD, CAP_HOUR_USD, 0, {}


def _block(why: str) -> None:
    global _BLOCKED
    _BLOCKED = why[:160]


def reserve(use: str, amount: float, ref: str | None = None, evening: str | None = None) -> int:
    """Reserve `amount` dollars for one request, atomically with the cap check.
    Returns the ledger row; raises ClaudeError when the cap would be passed or
    the ledger cannot be written (then nothing leaves)."""
    try:
        with _ledger() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                total = conn.execute(f"SELECT COALESCE(SUM({SPEND}), 0) FROM requests").fetchone()[0]
                hour = conn.execute(f"SELECT COALESCE(SUM({SPEND}), 0) FROM requests "
                                    "WHERE created_epoch > ?", (time.time() - 3600,)).fetchone()[0]
                if total + amount > CAP_TOTAL_USD:
                    raise ClaudeError(f"plafonul total de {CAP_TOTAL_USD:.0f} $ ar fi depășit "
                                      f"({total:.2f} $ cheltuiți)")
                if hour + amount > CAP_HOUR_USD:
                    raise ClaudeError(f"plafonul de {CAP_HOUR_USD:.0f} $ pe oră ar fi depășit "
                                      f"({hour:.2f} $ în ultima oră)")
                cur = conn.execute("INSERT INTO requests(use, ref, evening, created_epoch, state, "
                                   "reserved_usd) VALUES (?,?,?,?,?,?)",
                                   (use, ref, evening, time.time(), "reserved", round(amount, 6)))
                conn.execute("COMMIT")
                return int(cur.lastrowid)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    except sqlite3.Error as exc:
        _block(f"rezervare: {exc}")
        raise ClaudeError("registrul de cheltuieli nu a putut fi scris; cererea nu pleacă") from None


def settle(row: int, usage: dict | None, ok: bool, latency: float, note: str,
           keep_reserved: bool = False, model: str = MODEL) -> float:
    """The real cost of a reserved request (or the reserved amount kept, when the
    answer never came). A failed write blocks every further request."""
    usage = usage or {}
    cost = None if keep_reserved else cost_usd(usage, model)
    try:
        with _ledger() as conn:
            conn.execute("UPDATE requests SET state=?, cost_usd=COALESCE(?, reserved_usd), "
                         "input_tokens=?, output_tokens=?, cache_read=?, cache_write=?, latency_s=?, "
                         "note=? WHERE id=?",
                         ("done" if ok else "failed", cost, usage.get("input_tokens", 0),
                          usage.get("output_tokens", 0), usage.get("cache_read_input_tokens", 0),
                          usage.get("cache_creation_input_tokens", 0), round(latency, 2),
                          note[:200], row))
            got = conn.execute("SELECT cost_usd FROM requests WHERE id=?", (row,)).fetchone()
        return float(got[0]) if got else 0.0
    except sqlite3.Error as exc:
        _block(f"decontare: {exc}")
        return 0.0


def estimate_usd(request: dict) -> float:
    """The worst cost of a request: every image at its most tokens, the text, and
    `max_tokens` of output."""
    n_img, n_chars = 0, len(json.dumps(request.get("system", ""), ensure_ascii=False))
    for m in request.get("messages", []):
        content = m.get("content")
        if isinstance(content, str):
            n_chars += len(content)
            continue
        for b in content or []:
            if b.get("type") == "image":
                n_img += 1
            elif b.get("type") == "text":
                n_chars += len(b.get("text", ""))
    tokens_in = n_img * IMAGE_TOKENS + TEXT_TOKENS + n_chars // 2
    p = PRICES.get(request.get("model", MODEL), PRICES[MODEL])
    return round((tokens_in * p["input"] + int(request.get("max_tokens", 16000)) * p["output"]) / 1e6, 6)


# ---------------------------------------------------------------- the client


def make_client():
    """The SDK client (tests replace this; no test builds a real one)."""
    import anthropic
    return anthropic.Anthropic(api_key=api_key())


def client():
    """One client per process: the HTTP connection stays open between requests."""
    global _CLIENT
    with _LOCK:
        if _CLIENT is None:
            _CLIENT = make_client()
        return _CLIENT


def reset_client() -> None:
    global _CLIENT
    with _LOCK:
        _CLIENT = None


def warm_up() -> tuple[bool, str]:
    """Build the client when calls are allowed; sends nothing (a request costs). Never raises."""
    try:
        ok, why = allowed("judge")
        if ok:
            client()
        return ok, why
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"[:160]


@dataclass
class Reply:
    answer: dict
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    latency_s: float = 0.0
    row: int = 0
    recorded: bool = False  # A15: from the rehearsal's recordings, not a request


def _usage(resp) -> dict:
    u = getattr(resp, "usage", None)
    return {k: int(getattr(u, k, 0) or 0) for k in
            ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}


def request(use: str, req: dict, timeout_s: float, ref: str | None = None,
            evening: str | None = None, deadline: float | None = None) -> Reply:
    """One request of `use`: switches, reservation, the call, settlement, the
    answer read as JSON. `deadline` (time.monotonic) is a hard end: the request
    is not sent with less than 1 s left, and an answer that comes after it is
    dropped (its cost is still counted). Raises ClaudeError on any failure.
    A15: the call runs in a thread under our own wall clock (review a15a no. 4):
    at CALL_LIMIT_S the evening goes to the recordings even if the answer still
    trickles in; a late answer is settled in its thread and never used."""
    ok, why = allowed(use)
    if not ok:
        raise ClaudeError(why)
    key = _key(use, ref, req)
    up, nwhy = online()
    if not up:  # A15: no request leaves; the rehearsal's answer, else the local decision
        return _from_recording(key, nwhy)
    timeout_s = min(timeout_s, CALL_LIMIT_S)
    if deadline is not None:
        timeout_s = min(timeout_s, deadline - time.monotonic())
    if timeout_s < 1.0:
        raise ClaudeError("nu a mai rămas timp pentru cerere")
    row = reserve(use, estimate_usd(req), ref, evening)
    t0 = time.monotonic()
    box: dict = {}
    lock = threading.Lock()

    def run():
        try:
            out = _send(req, row, timeout_s, t0, deadline)
        except BaseException as exc:  # noqa: BLE001  handed to the caller (or dropped when late)
            out = exc
        with lock:
            box["out"] = out
            late = box.get("late", False)
        if late and isinstance(out, Reply):  # came after our wall clock: counted, not used
            reject(out, f"a venit după {CALL_LIMIT_S:g} s; nu se folosește")
    th = threading.Thread(target=run, daemon=True, name=f"claude-{use}")
    th.start()
    th.join(timeout_s + 0.25)
    with lock:
        out = box.get("out")
        if out is None:
            box["late"] = True
    if out is None:  # our own deadline passed
        if timeout_s >= CALL_LIMIT_S - 0.5:
            mark_offline(f"Claude nu a răspuns în {CALL_LIMIT_S:g} s")
            return _from_recording(key, f"Claude nu a răspuns în {CALL_LIMIT_S:g} s")
        raise ClaudeError(f"Claude nu a răspuns în {timeout_s:.0f} s")
    if isinstance(out, _Offline):
        if out.slow:
            mark_offline(f"Claude nu a răspuns în {CALL_LIMIT_S:g} s")
        else:
            mark_offline(out.why)
        return _from_recording(key, out.why)
    if isinstance(out, BaseException):
        raise out
    _save_answer(key, out.answer, out.usage, out.latency_s)
    return out


class _Offline(Exception):
    def __init__(self, why: str, slow: bool):
        super().__init__(why)
        self.why, self.slow = why, slow


def _send(req: dict, row: int, timeout_s: float, t0: float, deadline: float | None) -> Reply:
    """The call itself and its settlement (in the request's thread)."""
    import anthropic
    try:
        resp = client().with_options(timeout=timeout_s, max_retries=0).beta.messages.create(**req)
    except anthropic.APITimeoutError:
        settle(row, {}, False, time.monotonic() - t0, "timeout", keep_reserved=True)
        if timeout_s >= CALL_LIMIT_S - 0.5:  # A15: too slow; the next ones go to the recordings
            raise _Offline(f"Claude nu a răspuns în {timeout_s:.0f} s", True) from None
        raise ClaudeError(f"Claude nu a răspuns în {timeout_s:.0f} s") from None
    except anthropic.RateLimitError:
        settle(row, {}, False, time.monotonic() - t0, "429")
        raise ClaudeError("limita de cereri a API-ului (429)") from None
    except anthropic.APIStatusError as exc:
        settle(row, {}, False, time.monotonic() - t0, f"http {exc.status_code}")
        raise ClaudeError(f"API-ul a răspuns cu eroarea {exc.status_code}") from None
    except anthropic.APIConnectionError:
        settle(row, {}, False, time.monotonic() - t0, "connection", keep_reserved=True)
        raise _Offline("fără legătură cu API-ul", False) from None
    except Exception as exc:  # noqa: BLE001  anything else: kept at the reservation
        settle(row, {}, False, time.monotonic() - t0, f"{type(exc).__name__}", keep_reserved=True)
        raise ClaudeError(f"cererea a eșuat ({type(exc).__name__})") from None
    latency = time.monotonic() - t0
    usage = _usage(resp)
    model = req.get("model", MODEL)

    def fail(msg: str):
        settle(row, usage, False, latency, msg, model=model)
        raise ClaudeError(msg, usage)

    if deadline is not None and time.monotonic() > deadline:
        fail("răspunsul a venit după termen; nu se folosește")
    stop = getattr(resp, "stop_reason", None)
    if stop == "refusal":
        fail("Claude a refuzat cererea")
    if stop != "end_turn":
        fail(f"răspunsul s-a oprit la „{stop}”")
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), None)
    if not text:
        fail("răspunsul nu are text")
    try:
        answer = json.loads(text)
    except json.JSONDecodeError:
        fail("răspunsul nu e JSON valid")
    cost = settle(row, usage, True, latency, "ok", model=model)
    return Reply(answer, usage, cost, latency, row)


def _from_recording(key: tuple[str, str, str], why: str) -> Reply:
    """A15: the rehearsal's answer to this very request (free, no ledger row), or
    ClaudeError(why): none, or one recorded for another request (review a15a no. 3,
    said in the journal)."""
    answer, other = recorded(key)
    if answer is None:
        if other:
            _journal(f"Fără Claude ({why}): răspunsul de la repetiție pentru {key[0]} era la altă "
                     "cerere, deci nu se folosește; decide măsura locală.")
            raise ClaudeError(f"{why}; răspunsul de la repetiție era pentru altă cerere, "
                              "decide măsura locală")
        _journal(f"Fără Claude ({why}): niciun răspuns de la repetiție pentru {key[0]}; "
                 "decide măsura locală.")
        raise ClaudeError(f"{why}; niciun răspuns de la repetiție pentru {key[0]}, decide măsura locală")
    _journal(f"Fără Claude ({why}): răspunsul pentru {key[0]} vine de la repetiție (aceeași cerere).")
    return Reply(answer, {}, 0.0, 0.0, 0, recorded=True)


def _journal(text: str) -> None:
    """One system line in the evening's journal (best effort, never raises)."""
    d = os.environ.get("GREFFIER_DATA")
    if not d:
        return
    try:
        from engine.capture.evening import Evening
        from engine.core import db as _db
        ev = Evening(Path(d))
        try:
            with _db.write(ev.conn):
                ev.journal(text)
        finally:
            ev.close()
    except Exception:  # noqa: BLE001
        pass


def reject(reply: Reply, why: str) -> None:
    """The caller found the answer unusable after reading it: the row says so
    (its cost stays counted)."""
    if not reply.row:  # A15: a recorded answer has no ledger row
        return
    try:
        with _ledger() as conn:
            conn.execute("UPDATE requests SET state='failed', note=? WHERE id=?", (why[:200], reply.row))
    except sqlite3.Error as exc:
        _block(f"decontare: {exc}")
