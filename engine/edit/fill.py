"""AFE: fill footage as short cutaways.

A take that shares no sound with the evening (another moment of the night, or a
drone with no sound track) cannot be placed on the show clock, but its picture
is still worth a few seconds: the crowd, hands in the air, the view from above.
After the plan, up to MAX_CUTS short cutaways to such takes (each from another
take, another kind of picture first) may replace parts of the clip's cuts; the sound under it stays the main take's (block AS: one recording for
the whole clip). The rules:

- only a shot where nobody is seen singing or speaking to camera: its label is
  crowd, aerial or wide (never a close or medium shot), and no single large
  person dominates its picture (reframe.dominant, at 1 frame per second);
- never the first shot, never in the clip's first FIRST_FREE_S seconds, at least
  MIN_KEEP_S of the host cut on each side, and together at most MAX_SHARE of the clip;
- after the peak when it fits (the crowd's answer), on beats when the clip has
  them;
- the take recorded closest in time to the moment comes first (the files' own
  recording times, `recorded_at`; a take without one comes last);
- the journal says which shot of which file was used.
"""
from __future__ import annotations

import bisect
from datetime import datetime, timedelta
from pathlib import Path

from engine.core import contract as c
from engine.edit import reframe as rf

MAX_SHARE = 0.25     # of the clip's length, all cutaways together
MAX_CUTS = 2         # cutaways per clip, each from another take
MIN_S, MAX_S = 1.5, 3.0  # a cutaway's length
FIRST_FREE_S = 3.0   # no cutaway this early in the clip
MIN_KEEP_S = 2.0     # the host cut keeps at least this on each side
MARGIN_S = 0.5       # picture kept clear of the fill shot's own edges
ANGLES = ("crowd", "aerial", "wide")
WEAK_MAX_S = 4.0     # a cutaway over a weak stretch of the main picture may be this long ...
WEAK_SHARE = 0.3     # ... and all cutaways together this share of the clip then
TRIED = 4            # fill shots checked for people, at most, per edit


def _n(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _when(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None


def candidates(inp, need: float, at_t: float) -> list[tuple[float, object, float, float, str]]:
    """(time distance s, fill source, picture start, picture end, angle) of every fill
    shot long enough for `need` seconds, nearest recording time first."""
    main = next((s for s in inp.sources if s.id == inp.audio_source_id), None) or \
        next((s for s in inp.sources if s.reference), None)
    t_main = _when(getattr(main, "recorded_at", None))
    if t_main is not None:
        t_main = t_main + timedelta(seconds=at_t - (main.offset_s or 0.0))
    out = []
    fills = {s.id: s for s in inp.sources if s.fill and s.has_video}
    for sh in inp.shots:
        s = fills.get(sh.source_id)
        if s is None or sh.angle not in ANGLES:
            continue
        a, b = sh.start_t + MARGIN_S, sh.end_t - MARGIN_S
        if b - a < need or not s.covers(a, a + need):
            continue
        mid = a + (b - a - need) / 2
        t_fill = _when(s.recorded_at)
        if t_main is not None and t_fill is not None:
            dist = abs((t_fill + timedelta(seconds=mid - (s.offset_s or 0.0)) - t_main).total_seconds())
        else:
            dist = 1e9
        out.append((dist, s, round(mid, 3), round(mid + need, 3), sh.angle))
    # a fill take whose picture was never labelled (the analysis jumped to the present
    # on a busy laptop): its archive is offered unlabelled; its people decide (seen_as)
    for s in fills.values():
        labelled = [(sh.start_t, sh.end_t) for sh in inp.shots if sh.source_id == s.id]
        for x0, x1 in s.archive:
            free, cur = [], x0
            for a0, a1 in sorted(labelled):
                if a0 > cur:
                    free.append((cur, min(a0, x1)))
                cur = max(cur, a1)
            if cur < x1:
                free.append((cur, x1))
            for f0, f1 in free:
                a, b = f0 + MARGIN_S, f1 - MARGIN_S
                if b - a < need:
                    continue
                mid = a + (b - a - need) / 2
                t_fill = _when(s.recorded_at)
                dist = (abs((t_fill + timedelta(seconds=mid - (s.offset_s or 0.0)) - t_main).total_seconds())
                        if t_main is not None and t_fill is not None else 1e9)
                out.append((dist, s, round(mid, 3), round(mid + need, 3), "unlabelled"))
    out.sort(key=lambda x: (x[0], x[1].id, x[2]))
    return out


def _snap(ts: list[float], t: float, lo: float, hi: float) -> float:
    """The beat nearest t inside [lo, hi], else t."""
    inside = [x for x in ts if lo - 1e-6 <= x <= hi + 1e-6]
    return min(inside, key=lambda x: abs(x - t)) if inside else t


def weak_frames(ppl: dict | None, a: float, b: float, keys=None, w: float | None = None
                ) -> list[tuple[float, bool]]:
    """(time, weak) of the detection frames of [a, b] of the main picture. A frame is
    weak when its main person is a close shot without a face (a jump that takes the
    head out of the frame, a turned back: only a shirt or hair would show), or, with
    the cut's crop (`keys`, width `w`), when the crop does not hold that person's face
    (or, without a face, his middle): the tracker lost him."""
    out = []
    for t in sorted(x for x in (ppl or {}) if a - 1e-6 <= x <= b + 1e-6):
        big = [bx for bx in ppl[t] if bx[3] - bx[1] >= rf.BIG]
        if not big:
            out.append((t, False))
            continue
        faced = [bx for bx in big if rf.has_face(bx)]
        if not faced:
            out.append((t, True))
            continue
        if keys and w:
            cx, _ = rf.at([(k.t, k.cx, k.cy) for k in keys], t)
            main = max(faced, key=lambda bx: (bx[7] - bx[5]) * (bx[8] - bx[6]))
            inside = main[5] >= cx - w / 2 - 0.01 and main[7] <= cx + w / 2 + 0.01
            out.append((t, not inside))
            continue
        out.append((t, False))
    return out


def faceless(ppl: dict | None, a: float, b: float, keys=None, w: float | None = None) -> float:
    """The share of weak frames (weak_frames) in [a, b]."""
    fr = weak_frames(ppl, a, b, keys, w)
    return sum(1 for _, k in fr if k) / len(fr) if fr else 0.0


def place(edit: c.Edit, inp, budget: float | None = None, weak_budget: float | None = None,
          people: dict | None = None) -> tuple[int, float, float] | None:
    """(host cut index, start, end) of the cutaway, or None when the clip has no room.
    First where the main picture is weakest (weak_frames: the performer without a
    face, or out of the crop): the cutaway covers as much of that stretch as it can,
    up to WEAK_MAX_S (and `weak_budget`); otherwise just after the peak (the crowd's
    answer)."""
    L = edit.clip_end_t - edit.clip_start_t
    room = min(MAX_S, MAX_SHARE * L if budget is None else budget)
    weak_room = min(WEAK_MAX_S, WEAK_SHARE * L if weak_budget is None else weak_budget)
    if max(room, weak_room) < MIN_S:
        return None
    beats = sorted(inp.rhythm.beats or [])
    downs = sorted(inp.rhythm.downbeats or [])
    period = (60.0 / edit.tempo_bpm) if edit.tempo_bpm else None

    def whole(x: float) -> float:  # whole beats, at least MIN_S
        if period:
            n = max(1, int(x / period + 1e-6))
            return n * period if n * period >= MIN_S else x
        return x
    d = whole(room) if room >= MIN_S else 0.0
    peak = float(inp.moment.get("peak_t", edit.clip_start_t + L / 2))
    people = people if people is not None else (getattr(inp, "people", None) or {})
    weak_best, best = None, None
    for i, x in enumerate(edit.cuts):
        if x.borrowed:
            continue
        lo = max(x.start_t + MIN_KEEP_S, edit.clip_start_t + FIRST_FREE_S)
        top = x.end_t - MIN_KEEP_S
        ppl = people.get(x.source_id)
        frames = weak_frames(ppl, lo, top, x.crop, x.crop[0].w if x.crop else None)
        # a stretch the judge refused in the main picture is weak whatever the people say
        banned = [(f[1], f[2]) for f in ((getattr(inp, "refused", None) or getattr(inp, "forbidden", None)) or [])
                  if f[0] == x.source_id and (len(f) < 5 or f[4] != "picture")]
        if banned:
            frames = [(t, w or any(b0 - 1e-6 <= t <= b1 + 1e-6 for b0, b1 in banned))
                      for t, w in frames]
        step = (frames[1][0] - frames[0][0]) if len(frames) > 1 else 1.0
        if any(k for _, k in frames) and weak_room >= MIN_S:
            lengths = sorted({round(whole(v), 3) for v in
                              [MIN_S + 0.5 * k for k in range(int((weak_room - MIN_S) / 0.5) + 1)]
                              if v <= weak_room + 1e-6})
            for dd in lengths:
                k = 0
                starts = []
                while lo + 0.25 * k + dd <= top + 1e-6:
                    starts.append(lo + 0.25 * k)
                    k += 1
                for a in starts:
                    inside = [w for t, w in frames if a - 1e-6 <= t <= a + dd + 1e-6]
                    gain = step * (sum(inside) - 0.6 * (len(inside) - sum(inside)))
                    if gain > 0 and (weak_best is None or gain > weak_best[0] + 1e-9):
                        weak_best = (gain, i, round(a, 3), round(a + dd, 3))
        if d <= 0:
            continue
        hi = top - d
        if hi < lo:
            continue
        want = min(max(peak + 0.5, lo), hi)
        start = _snap(downs, want, lo, hi) if downs else want
        if start == want and beats:
            start = _snap(beats, want, lo, hi)
        score = abs(start - (peak + 0.5))
        if best is None or score < best[0]:
            best = (score, i, round(start, 3), round(start + d, 3))
    if weak_best is not None:
        return weak_best[1:]
    return None if best is None else best[1:]


def _used_elsewhere(ev, moment_id: str) -> list[tuple[str, float, float]]:
    """AFE: the fill pictures other moments' clips use (meta `fill_used`)."""
    if ev is None:
        return []
    from engine.core import db
    try:
        got = db.get_meta(ev.conn, "fill_used") or {}
    except Exception:  # noqa: BLE001
        return []
    return [(sid, float(a), float(b)) for mid, xs in got.items() if mid != moment_id
            for sid, a, b in xs]


def _remember(ev, moment_id: str, sid: str, a: float, b: float) -> None:
    if ev is None or ev.conn.in_transaction:
        return
    from engine.core import db
    try:
        with db.write(ev.conn):
            got = db.get_meta(ev.conn, "fill_used") or {}
            mine = [x for x in got.get(moment_id, []) if x[0] != sid]
            got[moment_id] = mine + [[sid, round(a, 3), round(b, 3)]]
            db.set_meta(ev.conn, "fill_used", got)
    except Exception:  # noqa: BLE001  not remembered: a later clip may reuse it
        pass


def seen_as(angle: str, ppl: dict, a: float, b: float) -> str:
    """AFE: what a fill shot shows, from its label and its people (so the journal's
    words match the picture): `crowd` with three or more people in a frame (or a
    crowd label with nobody found: a dark crowd); `aerial` from above with nobody
    found at that size (the people far below); `wide` a wide label with nobody close;
    `other` a few people (at work, at the desk) or nothing matching its label."""
    times = [t for t in (ppl or {}) if a - 1e-6 <= t <= b + 1e-6]
    counts = sorted(sum(1 for bx in ppl[t] if bx[3] - bx[1] >= rf.MIN_H) for t in times) or [0]
    n = counts[len(counts) // 2]
    if n >= 3:
        return "crowd"
    if n == 0 and angle in ("crowd", "aerial", "wide"):
        return angle
    return "other"  # also an unlabelled picture with fewer than three people


def _keys_in(keys: list[c.CropKey], a: float, b: float) -> list[c.CropKey]:
    """The crop keys of [a, b]: those inside, with the ends drawn where the line is."""
    if not keys:
        return []
    k3 = [(k.t, k.cx, k.cy) for k in keys]
    w = keys[0].w
    xa, ya = rf.at(k3, a)
    xb, yb = rf.at(k3, b)
    mid = [k for k in keys if a + 1e-6 < k.t < b - 1e-6]
    return [c.CropKey(t=round(a, 3), cx=round(xa, 4), cy=round(ya, 4), w=w), *mid,
            c.CropKey(t=round(b, 3), cx=round(xb, 4), cy=round(yb, 4), w=w)]


def insert(ev, edit: c.Edit, inp, by_id: dict, note=None, people_of=None) -> c.Edit:
    """Up to MAX_CUTS cutaways (each from another take, another kind first: the crowd,
    then the view from above), together at most MAX_SHARE of the clip."""
    if not any(s.fill and s.has_video for s in inp.sources):
        return edit
    main_people = _main_people(ev, edit, inp, by_id)
    # a compilation of takes (fill footage there): the clip opens on the performer
    edit = open_on_the_performer(edit, inp, main_people, note)
    edit = close_on_the_performer(edit, inp, main_people, note)
    L = edit.clip_end_t - edit.clip_start_t
    used: list[tuple[str, str]] = []
    for _ in range(MAX_CUTS):
        spent = sum(x.end_t - x.start_t for x in edit.cuts
                    if any(x.source_id == sid for sid, _ in used) and x.borrowed)
        budget = MAX_SHARE * L - spent
        weak_budget = WEAK_SHARE * L - spent
        if max(budget, weak_budget) < MIN_S:
            break
        new = _insert_one(ev, edit, inp, by_id, note, people_of, budget, used, weak_budget,
                          main_people)
        if new is edit:
            break
        edit = new
    return edit


OPEN_CHECK_S = 4.0   # how far the opening may move later
OPEN_MIN_S = 12.0    # the clip keeps at least this long (a clip of last resort's shortest)


def open_on_the_performer(edit: c.Edit, inp, people: dict, note=None) -> c.Edit:
    """AFE: a clip opens on a frame where the crop holds the performer's head: when
    its first second is mostly weak (weak_frames: the head out of the picture or out
    of the crop), the clip starts at the first second that is not, at most
    OPEN_CHECK_S later, when the clip stays long enough."""
    if not edit.cuts or edit.cuts[0].borrowed:
        return edit
    x = edit.cuts[0]
    ppl = people.get(x.source_id)
    w = x.crop[0].w if x.crop else None
    a0 = edit.clip_start_t

    def share(t0: float) -> float | None:
        fr = weak_frames(ppl, t0, t0 + 1.0, x.crop, w)
        return sum(1 for _, k in fr if k) / len(fr) if len(fr) >= 3 else None
    first = share(a0)
    if first is None or first < 0.5:
        return edit
    least = OPEN_MIN_S
    t = a0 + 0.2
    while t <= min(a0 + OPEN_CHECK_S, x.end_t - 1.0) + 1e-6:
        sh = share(t)
        if sh is not None and sh < 0.25:
            beats = [b for b in (inp.rhythm.beats or []) if t - 1e-6 <= b <= t + 0.7]
            t = beats[0] if beats else t  # on a beat when the clip has them
            if edit.clip_end_t - t < least - 1e-6:
                return edit
            t = round(t, 3)
            head = x.model_copy(update={
                "start_t": t, "crop": _keys_in(x.crop, t, x.end_t),
                "beats": round(x.beats * (x.end_t - t) / max(x.end_t - x.start_t, 1e-6), 2)})
            if note is not None:
                note(f"Clipul fazei {edit.moment_id} începe cu {t - a0:.1f} s mai târziu: în primele "
                     f"clipe decupajul nu ținea capul interpretului.".replace(".", ",", 1))
            return edit.model_copy(update={"clip_start_t": t, "cuts": [head, *edit.cuts[1:]]})
        t += 0.2
    return edit


def close_on_the_performer(edit: c.Edit, inp, people: dict, note=None) -> c.Edit:
    """AFE: a clip ends on the performer: when the last stretch of its last cut is
    weak (the performer leaves the crop or the picture at the end of a take, or the
    judge refused it), the clip ends where the crop last held him, at most
    CLOSE_CHECK_S earlier, when the clip stays long enough."""
    if not edit.cuts or edit.cuts[-1].borrowed:
        return edit
    x = edit.cuts[-1]
    ppl = people.get(x.source_id)
    w = x.crop[0].w if x.crop else None
    banned = [(f[1], f[2]) for f in ((getattr(inp, "refused", None) or getattr(inp, "forbidden", None)) or [])
              if f[0] == x.source_id and (len(f) < 5 or f[4] != "picture")]
    b0 = edit.clip_end_t
    least = OPEN_MIN_S
    refused = sum(max(0.0, min(q, x.end_t) - max(p, x.start_t)) for p, q in banned)
    if refused >= 0.8 * (x.end_t - x.start_t):
        # the judge refused the last shot as it was: the clip ends before it (and before
        # a cutaway just before it), when it stays long enough
        cuts = list(edit.cuts[:-1])
        while cuts and cuts[-1].borrowed:
            cuts.pop()
        if cuts and cuts[-1].end_t - edit.clip_start_t >= least - 1e-6:
            if note is not None:
                note(f"Clipul fazei {edit.moment_id} se încheie înaintea ultimului cadru, pe care "
                     "ultimul cuvânt nu l-a primit.")
            return edit.model_copy(update={"clip_end_t": cuts[-1].end_t, "cuts": cuts})
        return edit

    def share(t1: float) -> float | None:
        fr = weak_frames(ppl, t1 - 1.0, t1, x.crop, w)
        fr = [(t, k or any(p <= t <= q for p, q in banned)) for t, k in fr]
        return sum(1 for _, k in fr if k) / len(fr) if len(fr) >= 3 else None
    last = share(b0)
    if last is None or last < 0.5:
        return edit
    t = b0 - 0.2
    while t >= max(b0 - CLOSE_CHECK_S, x.start_t + 1.0) - 1e-6:
        sh = share(t)
        if sh is not None and sh < 0.25:
            beats = [b for b in (inp.rhythm.beats or []) if t - 0.7 <= b <= t + 1e-6]
            t = beats[-1] if beats else t
            if t - edit.clip_start_t < least - 1e-6:
                return edit
            t = round(t, 3)
            tail = x.model_copy(update={
                "end_t": t, "crop": _keys_in(x.crop, x.start_t, t),
                "beats": round(x.beats * (t - x.start_t) / max(x.end_t - x.start_t, 1e-6), 2)})
            if note is not None:
                note(f"Clipul fazei {edit.moment_id} se încheie cu {b0 - t:.1f} s mai devreme: la "
                     f"sfârșit decupajul nu mai ținea interpretul.".replace(".", ",", 1))
            return edit.model_copy(update={"clip_end_t": t, "cuts": [*edit.cuts[:-1], tail]})
        t -= 0.2
    return edit


CLOSE_CHECK_S = 5.0  # how far the end may move earlier


def _main_people(ev, edit: c.Edit, inp, by_id: dict) -> dict:
    """The people of the clip's own cuts at 5 frames per second (as the reframing drew
    them: read back from the evening's table), else the plan's 1 per second."""
    out = dict(getattr(inp, "people", None) or {})
    if ev is None:
        return out
    from engine.signals import people as people_mod
    for sid in {x.source_id for x in edit.cuts if not x.borrowed}:
        src = by_id.get(sid)
        if src is None:
            continue
        try:
            out[sid] = people_mod.people(ev.conn, ev.root, src, edit.clip_start_t, edit.clip_end_t)
        except Exception:  # noqa: BLE001  the plan's people stay
            pass
    return out


def _insert_one(ev, edit: c.Edit, inp, by_id: dict, note, people_of, budget: float,
                used: list, weak_budget: float | None = None, main_people: dict | None = None
                ) -> c.Edit:
    """The edit with one fill cutaway, or as it was (no fill take, no room, no shot
    without a performer). `people_of(src, a, b)` gives the people of a fill shot
    (injectable in tests); by default they are detected at 1 frame per second."""
    if not any(s.fill and s.has_video for s in inp.sources):
        return edit
    spot = place(edit, inp, budget, weak_budget, main_people)
    if spot is None:
        return edit
    i, a, b = spot
    need = b - a
    if people_of is None:
        from engine.signals import people as people_mod

        def people_of(s, p0, p1):
            src = by_id.get(s.id)
            if src is None:
                return {}
            return people_mod.people(ev.conn, ev.root, src, p0, p1, offset_s=s.offset_s, step=1.0)
    chosen = None
    got = [x for x in candidates(inp, need, a) if x[1].id not in {sid for sid, _ in used}]
    kinds = {k for _, k in used}
    elsewhere = _used_elsewhere(ev, edit.moment_id)

    def reused(x) -> bool:  # this picture is in another clip of the evening already
        return any(sid == x[1].id and min(x[3], q1) - max(x[2], q0) > 0.2 for sid, q0, q1 in elsewhere)
    # never a picture another clip of the evening shows; another kind of picture first,
    # then the nearest in time
    got = [x for x in got if not reused(x)]
    # a fill picture the judge refused in this clip is not offered again
    refused = [(f[0], f[1], f[2]) for f in ((getattr(inp, "refused", None) or getattr(inp, "forbidden", None)) or [])
               if len(f) >= 5 and f[4] == "picture"]
    got = [x for x in got if not any(sid == x[1].id and min(x[3], q1) - max(x[2], q0) > 0.2
                                     for sid, q0, q1 in refused)]
    got.sort(key=lambda x: (x[4] in kinds, x[0]))
    others = []
    for dist, s, p0, p1, angle in got[:TRIED]:
        try:
            ppl = people_of(s, p0, p1)
        except Exception:  # noqa: BLE001  not checked: not used
            continue
        if rf.dominant(ppl, p0, p1):
            continue  # someone close to the camera: maybe singing or speaking to it
        kind = seen_as(angle, ppl, p0, p1)
        if kind == "other":  # a few people at work, equipment: only when nothing else is left
            others.append((dist, s, p0, p1, kind, ppl))
            continue
        chosen = (dist, s, p0, p1, kind, ppl)
        break
    if chosen is None and others:
        chosen = others[0]
    if chosen is None:
        return edit
    dist, s, p0, p1, angle, ppl = chosen
    _remember(ev, edit.moment_id, s.id, p0, p1)
    used.append((s.id, angle))
    host = edit.cuts[i]
    w, _ = rf.crop_size(1.0, s.width, s.height)
    cx = rf.crowd_x(ppl, [t for t in ppl if p0 - 1e-6 <= t <= p1 + 1e-6], w) if ppl else 0.5
    keys = [c.CropKey(t=a, cx=cx, cy=0.5, w=round(w, 4)), c.CropKey(t=b, cx=cx, cy=0.5, w=round(w, 4))]
    file_name = Path(getattr(by_id.get(s.id), "uri", "") or s.name).name
    when = _when(s.recorded_at)
    at = f", filmat la {when.strftime('%H:%M:%S')}" if when else ""
    phrase = {"crowd": "publicul", "aerial": "vederea de sus", "wide": "planul larg",
              "other": "o imagine din jurul scenei"}[angle]
    fill_cut = c.Cut(start_t=a, end_t=b, source_id=s.id, angle=angle,
                     beats=round(need * (edit.tempo_bpm or 60) / 60, 2), borrowed=True,
                     crop=keys, visibility=0.7, picture_start_t=p0, offset_s=s.offset_s,
                     reason=f"imagine de umplutură: {phrase} din „{file_name}” "
                            f"({_n(p0)}–{_n(p1)} s din filmare{at}), peste sunetul "
                            f"înregistrării principale")
    before = host.model_copy(update={"end_t": a, "crop": _keys_in(host.crop, host.start_t, a),
                                     "beats": round(host.beats * (a - host.start_t) /
                                                    max(host.end_t - host.start_t, 1e-6), 2)})
    after = host.model_copy(update={"start_t": b, "crop": _keys_in(host.crop, b, host.end_t),
                                    "beats": round(host.beats * (host.end_t - b) /
                                                   max(host.end_t - host.start_t, 1e-6), 2),
                                    "transition": "cut", "transition_frames": 0})
    pieces = [p for p in (before, fill_cut, after) if p.end_t - p.start_t > 0.05]
    cuts = [*edit.cuts[:i], *pieces, *edit.cuts[i + 1:]]
    n = 0
    out = []
    prev = None
    for x in cuts:  # the shots numbered again (the host's two pieces are two shots now)
        n += 1 if (prev is None or x.shot is None or x.shot != prev.shot or x is fill_cut
                   or prev is fill_cut) else 0
        out.append(x.model_copy(update={"shot": n}))
        prev = x
    if note is not None:
        note(f"Montajul fazei {edit.moment_id}: un cadru de umplutură de {_n(need)} s la "
             f"{_n(a - edit.clip_start_t)} s în clip, {phrase} din „{file_name}” "
             f"({_n(p0)}–{_n(p1)} s din filmare{at}); sunetul rămâne al înregistrării "
             f"principale.")
    return edit.model_copy(update={"cuts": out})
