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
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .backend import Answer, Backend, BackendError, Frame, shared_backend
from .config import load_config
from .frames import extract, extract_after, frame_times
from .rules import REASONS, end_extension, frame_defects
from .sound import check_sound, read_audio

GOOD, REDO, UNCHECKED = "bun", "de refăcut", "necontrolat"
QUESTIONS_VERSION = 4  # the closed questions asked; stored answers of another version are not reused
# 4 (AC): eyes need room to every edge (top included), edge_cuts_face for any edge
# 3 (AJ): face_complete / face_cut (face whole, not head whole), blur; head_cut, face_split, headless_torso gone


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
               store_dir: str | Path | None = None, conn=None,
               after: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The verdict on one rendered clip and its edit. Never raises.

    End-check: `after` lists points of the evening right after the clip's end
    ({"dt": seconds after the end, "file": archive segment, "pts": its timestamp});
    when given (and `end_check` is on), small frames of them go in the same request
    with one more question, and `out["end_check"]` holds the answer and the
    extension the rule asks for. Anything missing leaves the verdict as before."""
    t0 = time.monotonic()
    out: dict[str, Any] = {"verdict": UNCHECKED, "reason": "", "cuts": [], "sound": None,
                           "replace_cuts": [], "reasons": []}
    try:
        return _judge(clip, edit, voice, cfg, backend, store_dir, conn, t0, out, after)
    except Exception as e:  # the caller never gets an exception
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked(f"eroare internă ({type(e).__name__}: {str(e)[:120]})", out)


class _Late(Exception):
    """The judge's one deadline has passed (review AV no. 4)."""


def _judge(clip, edit, voice, cfg, backend, store_dir, conn, t0, out, after=None) -> dict[str, Any]:
    cfg = cfg or load_config()
    budget = float(cfg["budget_s"])
    deadline = t0 + budget  # one deadline over frames, sound and the request (review AV no. 4)

    def left() -> float:
        r = deadline - time.monotonic()
        if r <= 0:
            raise _Late()
        return r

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

    cuts = edit_cuts(edit)
    out["clip_start_t"] = float(edit["clip_start_t"])
    out["cuts"] = [dict(c, frames=[], defects=[], reasons=[], checked=False) for c in cuts]

    if stored is None:
        backend = backend or shared_backend(cfg, conn)
        out.update(backend=backend.name, model=getattr(backend, "model", None),
                   frame_size=[cfg["frame_width"], cfg["frame_height"]], budget_s=budget)
        ok, why = backend.available()
        if not ok:  # no call: nothing else is done either
            out["elapsed_s"] = round(time.monotonic() - t0, 2)
            return _unchecked(why, out)

    try:
        # the sound, no model
        try:
            out["sound"] = check_sound(read_audio(str(path), left()), cfg)
        except subprocess.TimeoutExpired:
            raise _Late() from None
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
            if stored.get("end_check"):
                out["end_check"] = stored["end_check"]
            return _decide(out, cuts, plan, answers, voice, cfg, t0, sp, store=False)

        # how many frames fit in what is left of the budget
        room = left() - float(cfg["extract_reserve_s"])
        n_max = int(cfg["max_frames"])
        while n_max > 0 and backend.estimate_s(n_max) > room:
            n_max -= 1
        if n_max == 0:
            out["elapsed_s"] = round(time.monotonic() - t0, 2)
            return _unchecked("bugetul de timp nu ajunge nici pentru un cadru", out)
        plan = plan_frames(cuts, cfg, n_max)
        # end-check: the frames after the end go along only when they fit in what is
        # left (the clip's own frames are never fewer for them)
        look = bool(cfg.get("end_check") and after and getattr(backend, "looks_after", False))
        if look and backend.estimate_s(n_max + len(after) + 1) > room:
            look = False
            out["end_check"] = {"asked": False, "why": "bugetul de timp"}

        with tempfile.TemporaryDirectory(prefix="judge-") as d:
            try:
                paths = extract(str(path), [t for _, t in plan], int(cfg["frame_width"]),
                                int(cfg["frame_height"]), Path(d), timeout_s=left())
            except subprocess.TimeoutExpired:
                raise _Late() from None
            frames = [Frame(ci, p) for (ci, _), p in zip(plan, paths)]
            after_frames = []
            if look:
                after_frames = extract_after(after, int(cfg.get("after_width", 360)),
                                             Path(d) / "after", timeout_s=min(left(), 4.0))
                if len(after_frames) < int(cfg.get("after_min_frames", 2)):
                    out["end_check"] = {"asked": False, "why": "cadrele de după nu s-au putut citi"}
                    after_frames = []
            # AJ: the same picture gets the same answer: answers are kept by the
            # content of the small JPEG sent, and only pictures never seen are asked
            book = answer_book(cfg) if getattr(backend, "name", "") == "claude" else None
            shas = [hashlib.sha256(Path(f.path).read_bytes()).hexdigest() for f in frames]
            known = book.get(shas) if book is not None else {}
            todo = [i for i, h in enumerate(shas) if h not in known]
            if after_frames:
                # the clip's last frames go along as context, even when already known
                last_cut = max(ci for ci, _ in plan)
                todo = sorted(set(todo) | {i for i, (ci, _) in enumerate(plan) if ci == last_cut})
            if todo:
                try:
                    if after_frames:
                        asked = backend.ask([frames[i] for i in todo], left(), after=after_frames)
                    else:
                        asked = backend.ask([frames[i] for i in todo], left())
                except BackendError as e:
                    out["elapsed_s"] = round(time.monotonic() - t0, 2)
                    return _unchecked(str(e), out)
                if len(asked.answers) != len(todo):
                    out["elapsed_s"] = round(time.monotonic() - t0, 2)
                    return _unchecked("răspunsul nu are câte un rând pentru fiecare cadru", out)
            else:
                asked = Answer([], {}, 0.0, 0.0)
            fresh = dict(zip((shas[i] for i in todo), asked.answers))
            if after_frames:
                got = getattr(asked, "after", None)
                out["end_check"] = ({"asked": True, **got, "extend_s": end_extension(got, cfg)}
                                    if got else {"asked": False, "why": "răspunsul nu are câmpul"})
            fresh = {h: a for h, a in fresh.items() if h not in known}
            ans = Answer([known.get(h) or fresh[h] for h in shas], asked.usage, asked.cost_usd,
                         asked.latency_s)
            out["frames_known"] = len(frames) - len(todo)
        left()  # an answer that came after the deadline is dropped
        if book is not None and fresh:
            book.put(fresh)
    except _Late:
        out["elapsed_s"] = round(time.monotonic() - t0, 2)
        return _unchecked(f"timpul de {budget:g} s s-a terminat".replace(".", ","), out)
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
        d = frame_defects(a, v, cut_s=cut["end"] - cut["start"],
                          hands_max_s=float(cfg.get("hands_max_s", 4.5)))
        cut["frames"].append({"t": round(t, 2), "answers": a, "defects": d})
        cut["checked"] = True
        for code in d:
            if code not in cut["defects"]:
                cut["defects"].append(code)
    # AJ: a face at the edge of the picture in one frame of a cut, whole in as many
    # other frames of the same cut, is a moving close-up on the border, not a cut
    # face: the cut is judged by its frames together (the answer that a careful
    # person would give twice)
    # AC: ... unless the face stays cut: two frames in a row of the same cut (about
    # two seconds with `frame_every_s`) with the face cut is a face leaving the shot
    for cut in out["cuts"]:
        if "face_cut" in cut["defects"] and face_cut_forgiven(cut["frames"]):
            cut["defects"].remove("face_cut")
            cut["face_cut_overruled"] = 1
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
    out["needs_person"] = needs_person(out, cfg)
    out["elapsed_s"] = round(time.monotonic() - t0, 2)
    out["questions_version"] = QUESTIONS_VERSION
    if store and out["verdict"] != UNCHECKED:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            out["store_error"] = True
    return out


def face_cut_forgiven(frames: list[dict[str, Any]]) -> bool:
    """AJ: a face cut in one frame of a cut and whole in as many others is a close-up
    moving on the border. AC: not when two frames in a row are cut. A14: nor when the
    face is cut in two or more frames of the cut anywhere (clip-0004 of the long run:
    a tight close-up with the face at the left edge most of the time, two of seven
    frames answered cut, not next to each other, and judged "bun")."""
    n_cut = sum(1 for f in frames if "face_cut" in f["defects"])
    n_whole = sum(1 for f in frames if f["answers"].get("face_complete"))
    return 0 < n_cut < 2 and n_whole >= n_cut and not _cut_in_a_row(frames)


def _cut_in_a_row(frames: list[dict[str, Any]]) -> bool:
    """Two frames next to each other in time, both with the face cut."""
    flags = ["face_cut" in f["defects"] for f in sorted(frames, key=lambda f: f["t"])]
    return any(a and b for a, b in zip(flags, flags[1:]))


def needs_person(v: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """AJ: a clip goes to a person ("de văzut") only for a hard defect left in it
    (`review_defects`: a cut face, nobody or only clothing, a slate, broken sound),
    never for advisory remarks alone."""
    hard = set(cfg.get("review_defects") or ())
    return any(d in hard for cut in v.get("cuts") or [] for d in cut.get("defects") or []) or \
        any(d in hard for d in ((v.get("sound") or {}).get("defects") or []))


class AnswerBook:
    """AJ: the answers given to each small JPEG, by the SHA-256 of its bytes and the
    version of the questions, in one SQLite file next to the spend ledger: the same
    picture is never asked twice, so it never gets two verdicts."""

    def __init__(self, path: Path):
        import sqlite3
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), timeout=5.0, check_same_thread=False)
        self.conn.execute("CREATE TABLE IF NOT EXISTS answers (sha TEXT, version INTEGER, "
                          "size TEXT, data TEXT, PRIMARY KEY (sha, version, size))")
        self.conn.commit()
        self.size = ""

    def get(self, shas: list[str]) -> dict[str, dict]:
        out = {}
        for h in set(shas):
            r = self.conn.execute("SELECT data FROM answers WHERE sha=? AND version=? AND size=?",
                                  (h, QUESTIONS_VERSION, self.size)).fetchone()
            if r is not None:
                out[h] = json.loads(r[0])
        return out

    def put(self, got: dict[str, dict]) -> None:
        try:
            with self.conn:
                for h, a in got.items():
                    self.conn.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?,?)",
                                      (h, QUESTIONS_VERSION, self.size, json.dumps(a)))
        except Exception:  # noqa: BLE001  a lost answer is asked again next time
            pass


_BOOKS: dict[str, AnswerBook] = {}


def answer_book(cfg: dict[str, Any]) -> AnswerBook | None:
    """The answer book of this work copy (`GREFFIER_JUDGE_ANSWERS`, or next to the
    ledger), None when switched off (`answer_book: false`, or the variable "0")."""
    import os
    env = os.environ.get("GREFFIER_JUDGE_ANSWERS")
    if env == "0" or not cfg.get("answer_book", True):
        return None
    try:
        if env:
            path = Path(env)
        else:
            from engine.core import claude
            lp = claude.ledger_path()
            path = lp.with_name(lp.stem + "-judge-answers.db")
        key = str(path)
        if key not in _BOOKS:
            _BOOKS[key] = AnswerBook(path)
        book = _BOOKS[key]
        book.size = f"{cfg['frame_width']}x{cfg['frame_height']}"
        return book
    except Exception:  # noqa: BLE001  no book: every picture is asked
        return None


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


def voice_for(conn, edit: dict[str, Any], min_singing: float = 0.1) -> list[bool | None]:
    """Per cut, for the advisory "a close shot of a person not singing" (AW): the
    answer Claude gave before the moment was planned (A9T, who sings when, stored
    with the moment) decides first, so the two answers never contradict each
    other: a cut whose camera shows the person singing gets False (no advisory),
    a cut that shows another performer while someone sings gets True. Where that
    answer says nothing (no answer, unknown singer), the AST signal decides."""
    try:
        voice = voice_from_signals(conn, edit, min_singing)
    except Exception:  # noqa: BLE001
        voice = [None] * len(edit.get("cuts", []))
    try:
        from engine.edit import vision
        data = vision.stored(conn, edit.get("moment_id") or "")
        if not data:
            return voice
        table = vision.Table(data)
        out = list(voice)
        for i, c in enumerate(edit["cuts"]):
            if c.get("borrowed") or c.get("source_id") not in table.cameras:
                continue
            shows = table.sings_in(c["source_id"], float(c["start_t"]), float(c["end_t"]))
            if shows is True:
                out[i] = False
            elif shows is False:
                out[i] = True
        return out
    except Exception:  # noqa: BLE001  the signal stays
        return voice
