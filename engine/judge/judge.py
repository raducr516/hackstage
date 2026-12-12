"""The last word on a finished clip (block AV).

`judge_clip(clip, edit)` looks at frames of the rendered clip, asks the backend
closed questions about them, and decides by rule:

- "bun": nothing wrong was seen (advisory remarks may be listed);
- "de refăcut": at least one defect of full weight; `replace_cuts` names the
  cuts to replace (with every defect found in them, advisory included) and
  `reasons` says why, in Romanian, for the screen;
- "necontrolat": the clip could not be checked (no key, calls switched off,
  cap reached, timeout, refusal, broken answer, any error). The caller lets
  the clip pass. Nothing here ever raises to the caller.

The verdict (other than "necontrolat") is stored next to the clip, keyed by
the SHA-256 of the clip file, and returned again for the same file.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from .backend import Backend, BackendError, Frame, shared_backend
from .config import load_config
from .frames import extract, frame_times
from .rules import REASONS, frame_defects
from .sound import check_sound, read_audio

GOOD, REDO, UNCHECKED = "bun", "de refăcut", "necontrolat"
QUESTIONS_VERSION = 2  # the closed questions asked; stored answers of another version are not reused


def _fmt(t: float) -> str:
    return f"{t:.1f}".replace(".", ",")


def clip_file(clip: str | Path) -> Path:
    """The file to judge: the clip without the text layer (clean.mp4) when there is one."""
    p = Path(clip)
    if p.is_dir():
        for name in ("clean.mp4", "final.mp4"):
            if (p / name).is_file():
                return p / name
        raise FileNotFoundError(f"în {p} nu e niciun clip")
    return p


def file_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def store_path(store_dir: Path, sha: str) -> Path:
    return store_dir / f"judge-{sha[:16]}.json"


def edit_cuts(edit: dict[str, Any]) -> list[dict[str, Any]]:
    """The edit's cuts in clip time (seconds from the start of the clip)."""
    t0 = float(edit["clip_start_t"])
    out = []
    for i, c in enumerate(edit["cuts"]):
        out.append({"index": i, "source_id": c.get("source_id"), "angle": c.get("angle"),
                    "start": round(float(c["start_t"]) - t0, 3),
                    "end": round(float(c["end_t"]) - t0, 3)})
    return out


def plan_frames(cuts: list[dict], cfg: dict, n_max: int) -> list[tuple[int, float]]:
    """(cut index, clip time) to look at: one per cut first (longest cuts first
    when not all fit), then the extra frames of long cuts, within n_max."""
    per_cut = {c["index"]: frame_times(c["start"], c["end"], cfg) for c in cuts}
    order = sorted(cuts, key=lambda c: -(c["end"] - c["start"]))
    chosen = [(c["index"], per_cut[c["index"]][0]) for c in order][:max(0, n_max)]
    for c in order:
        for t in per_cut[c["index"]][1:]:
            if len(chosen) < n_max:
                chosen.append((c["index"], t))
    return sorted(chosen, key=lambda x: (x[0], x[1]))


def _unchecked(why: str, base: dict[str, Any]) -> dict[str, Any]:
    base.update(verdict=UNCHECKED, reason=f"Clipul nu a fost controlat: {why}.",
                replace_cuts=[], reasons=[])
    return base


def judge_clip(clip: str | Path, edit: dict[str, Any], voice: list[bool | None] | None = None,
               cfg: dict[str, Any] | None = None, backend: Backend | None = None,
               store_dir: str | Path | None = None, conn=None) -> dict[str, Any]:
    """The verdict on one rendered clip and its edit. Never raises."""
    t0 = time.monotonic()
    out: dict[str, Any] = {"verdict": UNCHECKED, "reason": "", "cuts": [], "sound": None,
                           "replace_cuts": [], "reasons": []}
    try:
        return _judge(clip, edit, voice, cfg, backend, store_dir, conn, t0, out)
    except Exception as e:  # the caller never gets an exception
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked(f"eroare internă ({type(e).__name__}: {str(e)[:120]})", out)


def _judge(clip, edit, voice, cfg, backend, store_dir, conn, t0, out) -> dict[str, Any]:
    cfg = cfg or load_config()
    path = clip_file(clip)
    sha = file_sha256(path)
    out.update(file=path.name, sha256=sha)
    store_dir = Path(store_dir) if store_dir else path.parent
    sp = store_path(store_dir, sha)
    stored = None
    if sp.is_file():
        try:
            stored = json.loads(sp.read_text(encoding="utf-8"))
            if (stored.get("questions_version") != QUESTIONS_VERSION
                    or stored.get("frame_size") != [cfg["frame_width"], cfg["frame_height"]]):
                stored = None
        except (OSError, json.JSONDecodeError):
            stored = None

    budget = float(cfg["budget_s"])
    weights = cfg["weights"]
    cuts = edit_cuts(edit)
    out["cuts"] = [dict(c, frames=[], defects=[], reasons=[], checked=False) for c in cuts]

    # the sound, no model
    try:
        out["sound"] = check_sound(read_audio(str(path)), cfg)
    except Exception as e:
        out["sound"] = {"defects": [], "error": str(e)[:120]}

    if stored is not None:
        # same file: the answers already given are used again, so the verdict is
        # the same (the rule still sees the caller's voice and the configuration)
        plan = [(f["cut"], f["t"]) for f in stored["asked"]]
        answers = [f["answers"] for f in stored["asked"]]
        for k in ("backend", "model", "frame_size", "frames_asked", "usage", "cost_usd", "request_s"):
            out[k] = stored.get(k)
        out.update(budget_s=budget, from_store=True)
        return _decide(out, cuts, plan, answers, voice, cfg, t0, sp, store=False)

    backend = backend or shared_backend(cfg, conn)
    out.update(backend=backend.name, model=getattr(backend, "model", None),
               frame_size=[cfg["frame_width"], cfg["frame_height"]], budget_s=budget)
    ok, why = backend.available()
    if not ok:
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked(why, out)

    # how many frames fit in the budget
    left = budget - (time.monotonic() - t0) - float(cfg["extract_reserve_s"])
    n_max = int(cfg["max_frames"])
    while n_max > 0 and backend.estimate_s(n_max) > left:
        n_max -= 1
    if n_max == 0:
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked("bugetul de timp nu ajunge nici pentru un cadru", out)
    plan = plan_frames(cuts, cfg, n_max)

    with tempfile.TemporaryDirectory(prefix="judge-") as d:
        paths = extract(str(path), [t for _, t in plan], int(cfg["frame_width"]),
                        int(cfg["frame_height"]), Path(d))
        frames = [Frame(ci, p) for (ci, _), p in zip(plan, paths)]
        remaining = budget - (time.monotonic() - t0)
        try:
            ans = backend.ask(frames, remaining)
        except BackendError as e:
            out["elapsed_s"] = round(time.monotonic() - t0, 2)
            return _unchecked(str(e), out)
    if len(ans.answers) != len(frames):
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked("răspunsul nu are câte un rând pentru fiecare cadru", out)
    out.update(frames_asked=len(frames), usage=ans.usage, cost_usd=ans.cost_usd,
               request_s=round(ans.latency_s, 2))

    return _decide(out, cuts, plan, ans.answers, voice, cfg, t0, sp, store=True)


def _decide(out, cuts, plan, answers, voice, cfg, t0, sp, store: bool) -> dict[str, Any]:
    weights = cfg["weights"]
    out["asked"] = [{"cut": ci, "t": round(t, 2), "answers": a} for (ci, t), a in zip(plan, answers)]
    # the rule
    for (ci, t), a in zip(plan, answers):
        cut = out["cuts"][ci]
        v = voice[ci] if voice and ci < len(voice) else None
        d = frame_defects(a, v)
        cut["frames"].append({"t": round(t, 2), "answers": a, "defects": d})
        cut["checked"] = True
        for code in d:
            if code not in cut["defects"]:
                cut["defects"].append(code)
    hard = False
    for cut in out["cuts"]:
        cut["reasons"] = [REASONS[c] for c in cut["defects"]]
        if any(weights.get(c, 1.0) >= float(cfg["redo_min_weight"]) for c in cut["defects"]):
            hard = True
    sound_defects = (out["sound"] or {}).get("defects", [])
    if any(weights.get(c, 1.0) >= float(cfg["redo_min_weight"]) for c in sound_defects):
        hard = True

    reasons = []
    for cut in out["cuts"]:
        if cut["defects"]:
            reasons.append(f"Cadrul {cut['index'] + 1} ({cut['source_id']}, "
                           f"{_fmt(cut['start'])}–{_fmt(cut['end'])} s): " + "; ".join(cut["reasons"]) + ".")
    for code in sound_defects:
        reasons.append(f"Sunetul: {REASONS[code]}.")
    unchecked_cuts = [c["index"] for c in out["cuts"] if not c["checked"]]
    out["reasons"] = reasons
    out["unchecked_cuts"] = unchecked_cuts
    if hard:
        out["verdict"] = REDO
        out["replace_cuts"] = [c["index"] for c in out["cuts"] if c["defects"]]
        out["reason"] = f"De refăcut: {len(reasons)} probleme."
    elif unchecked_cuts:
        out["verdict"] = UNCHECKED
        out["reason"] = (f"Clipul nu a fost controlat: în timpul dat s-au văzut doar "
                         f"{len(cuts) - len(unchecked_cuts)} din {len(cuts)} cadre.")
    else:
        out["verdict"] = GOOD
        out["reason"] = "Bun." + (" Observații: " + " ".join(reasons) if reasons else "")
    out["elapsed_s"] = round(time.monotonic() - t0, 2)
    out["questions_version"] = QUESTIONS_VERSION
    if store and out["verdict"] != UNCHECKED:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            out["store_error"] = True
    return out


def voice_from_signals(conn, edit: dict[str, Any], min_singing: float = 0.1) -> list[bool | None]:
    """Per cut: is a voice singing, from the evening's AST `singing` signal of the
    edit's sound source (None where the signal does not cover the cut)."""
    src = edit.get("audio_source_id")
    row = conn.execute("SELECT offset_s FROM sources WHERE id=?", (src,)).fetchone()
    off = float(row[0]) if row and row[0] is not None else 0.0
    vals: list[tuple[float, float]] = []
    for r in conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=?", (src,)):
        data = json.loads(r[2])
        for i, v in enumerate(data.get("singing", [])):
            # the value at t describes the 5 s before t (CONTRACT, signals)
            vals.append((float(r[0]) + i * float(r[1]) + off, float(v)))
    out: list[bool | None] = []
    for c in edit["cuts"]:
        a, b = float(c["start_t"]), float(c["end_t"])
        inside = [v for t, v in vals if a < t <= b + 2.5]
        out.append(max(inside) >= min_singing if inside else None)
    return out
