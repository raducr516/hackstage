"""The edit read from and written to the evening's database (card A7).

`make_edit(ev, moment_id)` is the entry point: it gathers the moment, the
sources (offset, sync, archive coverage), the shots, the beats of the
reference and the profile, plans the edit and returns it; `save_edit` stores it
in `edits` and marks the moment `edited`; `edits(conn)` reads them back.
"""
from __future__ import annotations

import json
import sys
import os
import sqlite3
import time

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.core import db
from engine.core.fixtures import load_profiles
from engine.edit.plan import EditError, EditInput, Rhythm, Shot, SourceInfo, plan
from engine.journal import store as journal_store
from engine.signals import people as people_mod

JOIN_S = 0.02  # archive segments this close are one continuous span


def merge_spans(spans) -> list[tuple[float, float]]:
    """Intervals joined where they touch (within JOIN_S), in time order."""
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + JOIN_S:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def archive_spans(conn: sqlite3.Connection, source_id: str) -> list[tuple[float, float]]:
    return merge_spans((r["start_t"], r["end_t"]) for r in conn.execute(
        "SELECT start_t, end_t FROM segments WHERE source_id=? AND track='archive'", (source_id,)))


def read_rhythm(conn: sqlite3.Connection, source_id: str, a: float, b: float) -> Rhythm:
    """The reference's beats on the show clock, the tempo of the stretches with
    rhythm around [a, b] (the latest one otherwise), the stretches without rhythm."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    rows = conn.execute("SELECT source_t, downbeat FROM beats WHERE source_id=? ORDER BY source_t",
                        (source_id,)).fetchall()
    wins = conn.execute("SELECT source_start, source_end, tempo, rhythm FROM beat_windows "
                        "WHERE source_id=? ORDER BY source_start", (source_id,)).fetchall()
    near = [w["tempo"] for w in wins if w["rhythm"] and w["tempo"]
            and w["source_end"] + off > a and w["source_start"] + off < b]
    every = [w["tempo"] for w in wins if w["rhythm"] and w["tempo"]]
    tempo = sorted(near)[len(near) // 2] if near else (every[-1] if every else None)
    return Rhythm(beats=[r["source_t"] + off for r in rows],
                  downbeats=[r["source_t"] + off for r in rows if r["downbeat"]],
                  tempo=tempo,
                  no_rhythm=[(w["source_start"] + off, w["source_end"] + off) for w in wins
                             if not w["rhythm"]])


def read_vocal(conn: sqlite3.Connection, source_id: str, least: float) -> list[tuple[float, float]]:
    """A9: the stretches (show clock) in which a voice is heard: AST's "singing"
    of the reference at 1 value per second, the value at T describing the 5 s
    before; a value of at least `least` puts the voice over [T - 4, T - 1]."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    spans = []
    for r in conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=? "
                          "ORDER BY source_t0", (source_id,)):
        vals = json.loads(r["data"]).get("singing")
        if not vals:
            continue
        for i, v in enumerate(vals):
            if v is not None and v >= least:
                t = r["source_t0"] + i * r["dt"] + off
                spans.append((t - 4.0, t - 1.0))
    return merge_spans(spans)


def read_talk(conn: sqlite3.Connection, source_id: str, speech_min: float = 0.5,
              music_max: float = 0.2) -> list[tuple[float, float]]:
    """AC: the stretches (show clock) without music in which someone speaks (a slate
    call, talk before the song). AST's `music` and `speech` of the reference come
    1 value per second, the value at T describing the 5 s before: a run of values
    without music from T1 to T2 covers [T1 - 5, T2], and it counts as talk when
    one of its values has speech. The music starts after T2."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    vals = []
    for r in conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=? "
                          "ORDER BY source_t0", (source_id,)):
        d = json.loads(r["data"])
        speech, music = d.get("speech"), d.get("music")
        if not speech or not music:
            continue
        for i, (sp, mu) in enumerate(zip(speech, music)):
            if sp is not None and mu is not None:
                vals.append((r["source_t0"] + i * r["dt"] + off, float(mu), float(sp)))
    vals.sort()
    spans, run = [], []
    for t, mu, sp in vals + [(float("inf"), 1.0, 0.0)]:
        if mu <= music_max and (not run or t - run[-1][0] <= 1.5):
            run.append((t, sp))
            continue
        if run and any(x >= speech_min for _, x in run):
            spans.append((run[0][0] - 5.0, run[-1][0]))
        run = [(t, sp)] if mu <= music_max else []
    return spans


def read_level(conn: sqlite3.Connection, source_id: str, a: float, b: float) -> list[tuple[float, float]]:
    """A9T: the reference's level (dBFS every 0.1 s) on the show clock over [a, b]."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    out = []
    for r in conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=? AND dt < 0.5 "
                          "AND source_t0 BETWEEN ? AND ? ORDER BY source_t0",
                          (source_id, a - off - 5, b - off + 5)):
        vals = json.loads(r["data"]).get("level")
        for i, v in enumerate(vals or []):
            t = r["source_t0"] + i * r["dt"] + off
            if v is not None and a <= t <= b:
                out.append((round(t, 2), float(v)))
    return out


def beats_until(conn: sqlite3.Connection, source_id: str) -> float | None:
    """Show time up to which the beats are committed (they come ~7,5 s late)."""
    off = journal_store.offsets(conn).get(source_id, 0.0)
    end = conn.execute("SELECT MAX(source_end) FROM beat_windows WHERE source_id=?",
                       (source_id,)).fetchone()[0]
    return None if end is None else end + off


def profile_of(conn: sqlite3.Connection) -> c.Profile:
    want = (db.get_meta(conn, "preset") or {}).get("profile", "label")
    profiles = {p.id: p for p in load_profiles()}
    return profiles.get(want, profiles["label"])


def gather(ev: Evening, moment: dict, edit_id: str = "edit-0001", profile_id: str | None = None) -> EditInput:
    conn = ev.conn
    media = {r["id"]: r["media"] for r in conn.execute("SELECT id, media FROM sources")}
    sources = []
    from engine.capture.evening import reference_at
    known = {s.id for s in ev.sources()}
    # review a13, nr. 2: the sound of the recording that played at the moment's peak
    # (an edit or a chat re-cut of an earlier recording after the playlist moved on)
    at = reference_at(conn, float(moment.get("peak_t", moment.get("start_t", 0.0))))
    at = at if at in known else None
    for s in ev.sources():
        sources.append(SourceInfo(
            id=s.id, name=s.name, angle=getattr(s.angle, "value", s.angle),
            offset_s=s.offset_s, sync_state=getattr(s.sync_state, "value", s.sync_state),
            sync_confidence=s.sync_confidence,
            reference=(s.id == at) if at is not None else s.sync_reference,
            has_video=media.get(s.id) == "av" and s.capture_state != "refused",
            width=s.width, height=s.height, archive=archive_spans(conn, s.id),
            continuous=bool(getattr(s, "continuous", False)),
            fill=bool(getattr(s, "fill", False)), recorded_at=getattr(s, "recorded_at", None),
            avoid_regions=[r.model_dump(mode="json") for r in (s.avoid_regions or [])]))
    ref = next((s for s in sources if s.reference), None)
    if ref is not None and ref.fill:  # AFE: never the clock (a preset that marked it so)
        ref = None
    if ref is None:
        raise EditError("seara nu are o sursă de referință pentru sunet")
    from engine.capture import sound
    try:  # AS: the clip's sound, one recording over the whole clip
        # a first guess on the moment: the planner bounds the clip by its sound; the
        # choice is made again on the clip's final bounds (make_edit, final_sound)
        heard = sound.choose(ev, float(moment["start_t"]), float(moment["end_t"]), ref.id,
                             record=False)
    except Exception as exc:  # noqa: BLE001  never lose a clip over the sound choice
        print(f"sunet: {type(exc).__name__}: {exc}", file=sys.stderr)
        heard = ref.id
    shots = [Shot(id=r["id"], source_id=r["source_id"], start_t=r["start_t"], end_t=r["end_t"],
                  angle=r["angle"], confidence=r["confidence"])
             for r in conn.execute(  # A12: never a removed source's
                 "SELECT * FROM shots WHERE source_id IN (SELECT id FROM sources) "
                 "ORDER BY source_id, start_t")]
    prof = profile_of(conn)
    if profile_id:  # A10: a clip remade for another profile
        prof = {p.id: p for p in load_profiles()}.get(profile_id, prof)
    from engine.edit.plan import load_config
    least = (load_config().get("performer") or {}).get("vocal_min", 0.07)
    return EditInput(moment=moment, profile_id=prof.id, rules=prof.rules.model_dump(),
                     sources=sources, shots=shots,
                     rhythm=read_rhythm(conn, ref.id, moment["start_t"], moment["end_t"]),
                     audio_source_id=heard, started_at=db.get_meta(conn, "started_at"),
                     edit_id=edit_id, vocal=read_vocal(conn, ref.id, least),
                     level=read_level(conn, ref.id, moment["start_t"] - 30, moment["end_t"] + 45),
                     talk=read_talk(conn, ref.id),
                     other_ok=(sum(1 for s in sources if s.has_video and not s.fill) == 1
                               or db.get_meta(conn, "last_resort") == moment.get("id")))


def standing_wish(conn: sqlite3.Connection) -> dict:
    """A11: the evening's standing instruction from the chat (meta `chat_standing`):
    the angle and performer weights every later edit of the evening is planned with."""
    got = db.get_meta(conn, "chat_standing") or {}
    return {k: v for k, v in got.items() if k in ("more_angles", "less_angles", "more_sources",
                                                 "less_sources", "focus", "borrowed") and v}


def moment_row(conn: sqlite3.Connection, moment_id: str) -> dict:
    row = conn.execute("SELECT data FROM moments WHERE id=?", (moment_id,)).fetchone()
    if row is None:
        raise EditError(f"faza {moment_id} nu există")
    return json.loads(row["data"])


def next_edit_id(conn: sqlite3.Connection) -> str:
    """AF (review A10 no. 1): an edit id is taken in one write transaction (a
    counter in the evening's meta, never below the edits already stored), so two
    writers never get the same id, even before either has saved its edit."""
    def take() -> str:
        rows = [r[0] for r in conn.execute("SELECT id FROM edits").fetchall()]
        nums = [int(x.rsplit("-", 1)[1]) for x in rows if x.rsplit("-", 1)[-1].isdigit()]
        n = max([int(db.get_meta(conn, "edit_seq") or 0), len(rows), *nums]) + 1
        db.set_meta(conn, "edit_seq", n)
        return f"edit-{n:04d}"
    if conn.in_transaction:
        return take()
    with db.write(conn):
        return take()


PLAN_STEP_S = 1.0   # A9: people for the plan, 1 frame per second on every source (plan 6.5)
SEND_BACK_ROUNDS = 3  # A9: plan, draw the trajectories, send back the cuts not seen whole, again
LAST_TIMINGS: dict = {}  # A9: the timings of the last make_edit in this process (the brain reads them)


def people_enabled() -> bool:
    return os.environ.get("GREFFIER_PEOPLE", "1") != "0"


def crop_w(x: c.Cut) -> float | None:
    return max(k.w for k in x.crop) if x.crop else None


def forbid_entry(x: c.Cut) -> tuple:
    """AW: what the judge's objection to a cut bans in the redo: the source's own
    picture over the cut, or (AW no. 4, A11) a borrowed insert's picture interval."""
    if x.borrowed and x.picture_start_t is not None:
        p0 = float(x.picture_start_t)
        return (x.source_id, p0, p0 + (x.end_t - x.start_t), None, "picture")
    return (x.source_id, x.start_t, x.end_t, crop_w(x) if x.widened else None)


def same_as(x: c.Cut, sid: str, a: float, b: float, w0: float | None = None,
            kind: str | None = None) -> bool:
    """AW: a cut that shows the source's own picture over most of [a, b] (or over
    more than a second of it) in the same framing as the cut the judge objected
    to (`w0`, its widest crop; None: the standard framing): the cut "as it was".
    AW no. 4 (A11): for a borrowed insert (`kind` "picture"), a borrowed cut whose
    picture overlaps the objected picture interval by more than 0.3 s."""
    if kind == "picture":
        if not x.borrowed or x.source_id != sid or x.picture_start_t is None:
            return False
        p0 = float(x.picture_start_t)
        return min(p0 + x.end_t - x.start_t, b) - max(p0, a) > 0.3
    if x.borrowed or x.source_id != sid:
        return False
    ov = min(x.end_t, b) - max(x.start_t, a)
    if ov <= min(1.0, 0.5 * (b - a)):
        return False
    if not x.widened:
        return True
    w = crop_w(x)
    return w0 is not None and w is not None and abs(w - w0) < 0.02


def unchanged(edit: c.Edit, forbidden) -> bool:
    """AW: every cut the judge objected to is still there as it was (nothing could change it)."""
    return bool(forbidden) and all(any(same_as(x, *f) for x in edit.cuts) for f in forbidden)


def _plan_or_unbanned(inp) -> c.Edit:
    """AW: the plan with the judge's ban; when nothing else covers the clip, without it."""
    try:
        return plan(inp)
    except EditError:
        if not inp.forbidden:
            raise
        inp.forbidden = None
        return plan(inp)


def keep_out(edit: c.Edit, inp, forbidden: list[tuple[str, float, float]] | None,
             hints: list[dict] | None = None) -> c.Edit:
    """AW: a cut the plan could not replace (one camera, an edited broadcast, the
    only picture there) is shown in the wider framing: never as it was."""
    if not forbidden:
        return edit
    force = {i for i, x in enumerate(edit.cuts)
             if not x.borrowed and any(same_as(x, *f) for f in forbidden)}
    # AJ: the wider framing over a blurred copy never opens a clip: an objected
    # opening cut that nothing could replace stays as it was (the first render then
    # enters, "do no harm", unless the rest of the new plan is better)
    force.discard(0)
    if not force:
        return edit
    from engine.edit.plan import load_config
    least = (load_config().get("virtual") or {}).get("visible_min", 0.6)
    # an objected cut that was already widened is widened further (x1.3, up to the full width)
    wider = {i: min(1.0, (crop_w(edit.cuts[i]) or 0.0) * 1.3) for i in force if edit.cuts[i].widened}
    return widen(edit, hints or [{} for _ in edit.cuts], inp, least, force=force, at_least=wider)


def make_edit(ev: Evening, moment_id: str, timings: dict | None = None,
              forbidden: list[tuple[str, float, float]] | None = None,
              stored_only: bool = False, profile_id: str | None = None,
              edit_id: str | None = None, wish: dict | None = None) -> c.Edit:
    """The edit of one moment (`_make_edit`), its sound chosen on the clip's final
    bounds (review AS no. 3)."""
    edit = _make_edit(ev, moment_id, timings, forbidden, stored_only, profile_id, edit_id, wish)
    length = edit.clip_end_t - edit.clip_start_t
    if length < MIN_CLIP_S - 1e-6:  # AFE: never queue a clip too short to watch
        raise EditError(f"clipul ar avea doar {length:.1f} s, sub {MIN_CLIP_S:.0f} s; nu intră în "
                        "coadă".replace(".", ",", 1))
    return final_sound(ev, edit)


MIN_CLIP_S = 6.0  # AFE: the shortest clip that may reach the queue


def final_sound(ev: Evening, edit: c.Edit) -> c.Edit:
    """Review AS no. 3: the clip's sound is chosen against the clip itself (the planner
    caps it, a chat re-cut moves it), not against the moment: a sound input that covers
    the clip but not the whole moment is still the clip's sound. Recorded (meta and
    journal) only here. Never loses the edit."""
    from engine.capture import sound
    from engine.capture.evening import reference_at
    try:
        known = {s.id: s for s in ev.sources()}
        peak = (edit.clip_start_t + edit.clip_end_t) / 2
        try:
            row = moment_row(ev.conn, edit.moment_id)
            peak = float(row.get("peak_t", peak))
        except Exception:  # noqa: BLE001
            pass
        at = reference_at(ev.conn, peak)
        ref = at if at in known else next((s.id for s in known.values() if s.sync_reference),
                                          edit.audio_source_id)
        heard = sound.choose(ev, edit.clip_start_t, edit.clip_end_t, ref)
    except Exception as exc:  # noqa: BLE001
        print(f"sunet: {type(exc).__name__}: {exc}", file=sys.stderr)
        return edit
    return edit if heard == edit.audio_source_id else edit.model_copy(update={"audio_source_id": heard})


def _make_edit(ev: Evening, moment_id: str, timings: dict | None = None,
               forbidden: list[tuple[str, float, float]] | None = None,
               stored_only: bool = False, profile_id: str | None = None,
               edit_id: str | None = None, wish: dict | None = None) -> c.Edit:
    """The entry point (card A7): the edit of one moment, from what the database holds.
    Review A7, no. 3: every input (moment, sources and their offsets, archive,
    shots, beats) is read in one read transaction, so a sync update between two
    reads cannot pair an old offset with shots already moved by the new one.

    A9: the people in the picture. The plan's window is found first; the people of
    every source with picture are detected there at 1 frame per second (they make
    the virtual camera's candidates and the visibility of every shot), the edit is
    planned, then every cut's crop is drawn again from the people at 5 frames per
    second on that cut. Detections are kept in the evening's `people` table, so the
    same data gives the same edit. A detection that fails leaves centred crops and
    a line in the journal; it never stops the edit. `timings["reframe"]` gets the
    seconds the people and the trajectories took."""
    from engine.edit.plan import Planner
    eid = edit_id or next_edit_id(ev.conn)  # AF: taken in its own write, before the snapshot
    if ev.conn.in_transaction:
        inp = gather(ev, moment_row(ev.conn, moment_id), eid, profile_id)
    else:
        with db.snapshot(ev.conn):
            inp = gather(ev, moment_row(ev.conn, moment_id), eid, profile_id)
    inp.forbidden = forbidden
    wish = {**(standing_wish(ev.conn) if wish is None else {}), **(wish or {})}
    if wish:  # A11: what a person asked for in the chat (or the evening's standing instruction)
        if wish.get("borrowed") is not None:
            inp.rules = {**inp.rules, "borrowed_shots": bool(wish["borrowed"])}
        inp.wish = wish
    if not people_enabled():
        return keep_out(_plan_or_unbanned(inp), inp, forbidden)
    t0 = time.monotonic()
    by_id = {s.id: s for s in ev.sources()}
    try:
        a, b = Planner(inp).window()
        # A9T: Claude's table of the cameras (stored with the moment; one request per moment)
        from engine.edit import vision
        seen = vision.look(ev.conn, ev.root, moment_id,
                           [by_id[s.id] for s in inp.sources if s.has_video and s.id in by_id
                            and not s.fill],
                           a, b, note=lambda text: _note(ev, text), stored_only=stored_only)
        inp.vision = vision.Table(seen) if seen else None
        if timings is not None and seen:
            timings["vision"] = seen.get("seconds")
        t0 = time.monotonic()  # the reframing's own time, without the request
        inp.people = {}
        for s in inp.sources:
            if s.has_video and s.id in by_id and not s.fill:
                inp.people[s.id] = people_mod.people(ev.conn, ev.root, by_id[s.id], a - 0.5, b + 0.5,
                                                     offset_s=s.offset_s, step=PLAN_STEP_S,
                                                     note=lambda text: _note(ev, text))
    except EditError:
        raise
    except Exception as exc:  # noqa: BLE001  no people: centred crops, the edit goes on
        _note(ev, f"Oamenii din imagine nu s-au putut detecta ({type(exc).__name__}: {exc}); "
                  "decupajul rămâne centrat.")
        inp.people = None
        return keep_out(_plan_or_unbanned(inp), inp, forbidden)
    from engine.edit.plan import load_config
    least = (load_config().get("virtual") or {}).get("visible_min", 0.6)
    inp.sent_back = []
    for _ in range(SEND_BACK_ROUNDS):
        planner = Planner(inp)
        try:
            edit = planner.plan()
        except EditError as exc:
            if not inp.forbidden and inp.vision is not None:
                # AFE: Claude saw nothing it could name (a back-lit performer far away,
                # a dark crowd): an evening never ends without a clip for that; the plan
                # is made again on the picture alone (the people boxes, the labels)
                _note(ev, f"Montajul fazei {moment_id} se face fără tabelul lui Claude ({exc}): "
                          "decupajul urmărește oamenii găsiți în imagine.")
                inp.vision = None
                planner = Planner(inp)
                edit = planner.plan()
            elif not inp.forbidden:
                raise
            else:
                inp.forbidden = None
                planner = Planner(inp)
                edit = planner.plan()
        try:
            edit = refine(ev, edit, planner.hints, inp, by_id)
        except Exception as exc:  # noqa: BLE001  the 1-per-second trajectories stay
            _note(ev, f"Traiectoria decupajului la 5 cadre pe secundă nu s-a putut face "
                      f"({type(exc).__name__}: {exc}); rămâne cea de la 1 cadru pe secundă.")
            break
        # card A9, step 6: a cut whose subject is whole under 60 % of the time (measured
        # on its 5-per-second trajectory) is sent back: the plan pays for it there and
        # shortens or replaces it. A detail without a person (visibility unknown) stays.
        back = [(h["key"], x.start_t, x.end_t) for x, h in zip(edit.cuts, planner.hints)
                if h.get("measured") and x.visibility < least]
        if not back:
            break
        inp.sent_back = inp.sent_back + back
    # review A9, no. 1 and A9T point 4: no cut below the threshold is saved. One the
    # plan could not replace (an edited broadcast, a single camera, three rounds
    # spent) is shown in a wider window of the same frame over a blurred copy of it
    edit = widen(edit, planner.hints, inp, least,
                 force={i for i, h in enumerate(planner.hints) if h.get("hold_all")} or None,
                 why_forced="nu se știe sigur cine cântă, deci planul larg îi arată pe toți")
    edit = keep_out(edit, inp, forbidden, planner.hints)
    try:  # AFE: a short cutaway to fill footage (a take that shares no sound)
        from engine.edit import fill as fill_mod
        inp.refused = forbidden  # what the judge refused, even when the plan had to drop the ban
        edit = fill_mod.insert(ev, edit, inp, by_id, note=lambda text: _note(ev, text))
    except Exception as exc:  # noqa: BLE001  never lose the edit over a cutaway
        _note(ev, f"Imaginea de umplutură nu s-a putut pune ({type(exc).__name__}: {exc}).")
    took = round(time.monotonic() - t0, 2)
    LAST_TIMINGS["reframe"] = took
    if timings is not None:
        timings["reframe"] = took
    return edit


def refine(ev: Evening, edit: c.Edit, hints: list[dict], inp: EditInput,
           by_id: dict[str, c.Source]) -> c.Edit:
    """Every cut's crop drawn again from the people at 5 frames per second (card
    A9, step 1: 5 per second on the clip's window), on the cut's own picture."""
    from engine.edit.plan import crop_keys, load_config
    from engine.edit import reframe as rf
    from engine.core import contract as c
    cfg = load_config().get("reframe")
    info = {s.id: s for s in inp.sources}
    cuts = []
    for x, hint in zip(edit.cuts, hints):
        s = info[x.source_id]
        shift = hint.get("shift", 0.0)
        if still(inp.people.get(x.source_id) or {}, x.start_t + shift, x.end_t + shift, cfg):
            # everyone in the picture sat still at 1 frame per second (one person to the
            # next within the dead zone, nobody missing): 5 per second would draw the
            # same still crop; the plan's framing and visibility stay (saves the time)
            hint["measured"] = x.visibility is not None and hint.get("seen1") is not None
            vis = face_vis(inp.people.get(x.source_id) or {}, x, hint, shift, x.visibility)
            if vis is not None and vis != x.visibility:
                hint["measured"] = True
                x = x.model_copy(update={"visibility": vis})
            cuts.append(x)
            continue
        ppl = people_mod.people(ev.conn, ev.root, by_id[x.source_id], x.start_t + shift - 0.2,
                                x.end_t + shift + 0.2, offset_s=s.offset_s,
                                note=lambda text: _note(ev, text))
        vocal = [t for t in ppl if any(a <= t <= b for a, b in (inp.vocal or []))]
        move = hint.get("move")
        if move is not None:  # A9T: a piece of a held shot with the virtual camera moving
            tight = rf.frame_piece(ppl, x.start_t, x.end_t, hint["tight_angle"], hint["zoom_to"],
                                   s.width, s.height, cfg, hint.get("subject_cx_tight"), 0.0, vocal)
            if move == "tight":
                fr = tight
            else:
                wide = rf.frame_piece(ppl, x.start_t, x.end_t, hint["angle"], 1.0, s.width, s.height,
                                      cfg, hint.get("subject_cx"), 0.0, vocal)
                f0, f1 = (wide, tight) if move == "push_in" else (tight, wide)
                keys = rf.blend(f0, f1, x.start_t, x.end_t)
                vis = [v for v in (wide.visibility, tight.visibility) if v is not None]
                hint["measured"] = bool(vis)
                cuts.append(x.model_copy(update={
                    "crop": [c.CropKey(t=t, cx=cx, cy=cy, w=w) for t, cx, cy, w in keys],
                    "visibility": round(min(vis), 3) if vis else x.visibility}))
                continue
        else:
            fr = rf.frame_piece(ppl, x.start_t, x.end_t, hint["angle"], hint["zoom"], s.width, s.height,
                                cfg, hint.get("subject_cx"), shift, vocal)
        vis = round(fr.visibility, 3) if fr.visibility is not None else x.visibility
        vis = face_vis(ppl, x, hint, shift, vis, fr)
        vt = inp.vision
        if vt is not None and x.source_id in vt.cameras:
            told = vt.face_whole(x.source_id, x.start_t, x.end_t)
            if vt.shows(x.source_id, x.start_t, x.end_t) == "hands_on_instrument":
                vis = max(vis or 0.0, 0.9)  # A9T: hands on an instrument, a good short shot
            elif told is not None and hint["angle"] in ("closeup", "medium") and fr.visibility is None:
                vis = round(told, 3)  # A9T: no frames measured here: Claude's eyes
        hint["measured"] = fr.visibility is not None
        cuts.append(x.model_copy(update={"crop": crop_keys(fr), "visibility": vis}))
    return edit.model_copy(update={"cuts": cuts})


FACE_WINDOW_S = 0.0  # AC: every place the face was seen this close in time must fit the crop
FACE_HELD_MIN = 0.75  # AC: a close shot holds its face whole in at least this share of its frames


def face_vis(ppl: dict, x, hint: dict, shift: float, vis, fr=None):
    """AC: a close shot must hold its face whole inside the crop for the whole cut
    (the crop follows smoothly); where it does not in FACE_HELD_MIN of the frames
    (the face moves faster than the crop may follow, or the detector jumps between
    the face and the side of the head), the cut's visibility drops below the
    threshold, so the plan replaces it or the cut is widened."""
    from engine.edit.plan import load_config
    if not (hint.get("angle") in ("closeup", "medium") or hint.get("virtual")):
        return vis
    if fr is not None:
        keys, w = fr.keys, fr.w
    elif x.crop:
        keys, w = [(k.t, k.cx, k.cy) for k in x.crop], x.crop[0].w
    else:
        return vis
    held = face_held(ppl, keys, w, x.start_t + shift, x.end_t + shift, shift)
    if held is None or held >= FACE_HELD_MIN:
        return vis
    least = float((load_config().get("virtual") or {}).get("visible_min", 0.6))
    return round(min(vis if vis is not None else 1.0, held * least / FACE_HELD_MIN), 3)


def face_held(ppl: dict, keys: list, w: float, a: float, b: float, shift: float = 0.0
              ) -> float | None:
    """AC: the share of the detection frames of [a, b] (picture time) at which the
    crop (keys in clip time, `shift` = picture minus clip time) holds the main
    face, together with every place that face was seen within FACE_WINDOW_S; None
    when no face was found."""
    from engine.edit import reframe as rf
    if not keys:
        return None
    k3 = [(k[0], k[1], k[2]) for k in keys]

    def main(t):
        fs = [bx for bx in ppl.get(t) or [] if len(bx) >= 11 and bx[7] > bx[5]]
        return max(fs, key=lambda bx: (bx[7] - bx[5]) * (bx[8] - bx[6])) if fs else None
    times = [t for t in sorted(ppl) if a - 1e-6 <= t <= b + 1e-6]
    found = {t: main(t) for t in times}
    found = {t: f for t, f in found.items() if f is not None}
    if not found:
        return None
    ok = 0
    for t in found:
        near = [f for u, f in found.items() if abs(u - t) <= FACE_WINDOW_S + 1e-6]
        lo, hi = min(f[5] for f in near), max(f[7] for f in near)
        cx, _ = rf.at(k3, t - shift)
        if lo >= cx - w / 2 - 1e-6 and hi <= cx + w / 2 + 1e-6:
            ok += 1
    return ok / len(found)


def widen(edit: c.Edit, hints: list[dict], inp, least: float, force: set[int] | None = None,
          at_least: dict[int, float] | None = None,
          why_forced: str = "ultimul cuvânt a respins cadrul așa cum era") -> c.Edit:
    """A9T, the wider framing: a cut whose face cannot be held whole in the 9:16
    window (measured visibility under `least`, or Claude saw the face cut or nothing
    usable in a close shot of an edited broadcast) gets a wider window of the same
    frame, as narrow as holds the subject's faces with a margin, up to the full
    width; the render puts it over a blurred and darkened copy of the frame."""
    from engine.edit.plan import load_config
    wc = load_config().get("widen") or {}
    if not wc.get("enabled", True) and not force:
        return edit
    info = {s.id: s for s in inp.sources}
    vt = inp.vision
    cuts = []
    for i, (x, h) in enumerate(zip(edit.cuts, hints)):
        s = info.get(x.source_id)
        bad = bool(h.get("measured")) and x.visibility < least and not x.move
        why = "chipul nu încape întreg în fereastra verticală"
        if force and i in force:  # AW: the last word objected and nothing could replace it
            bad, why = True, why_forced
        if vt is not None and s is not None and s.edited and x.source_id in vt.cameras \
                and x.angle in ("closeup", "medium"):
            shows = vt.shows(x.source_id, x.start_t, x.end_t)
            told = vt.face_whole(x.source_id, x.start_t, x.end_t)
            if shows == "nothing_usable" or (told is not None and told < 0.5):
                bad, why = True, ("Claude a văzut chipul tăiat sau nimic folosibil în fereastra "
                                  "verticală")
        if not bad or s is None or not s.width or not s.height or x.borrowed:
            cuts.append(x)
            continue
        std = min(1.0, s.height * 9 / 16 / s.width)
        ppl = (inp.people or {}).get(x.source_id) or {}
        if not several_apart(ppl, x.start_t, x.end_t, std) or x.angle in ("crowd", "aerial"):
            # AFE: the small window over a blurred copy is the weakest picture: only for
            # two or three performers who matter and stand too far apart for one crop.
            # One performer (close, distant or back-lit) is followed at full height, a
            # crowd fills any crop
            cuts.append(x)
            continue
        faces = [b for t, bs in ppl.items() if x.start_t - 0.5 <= t <= x.end_t + 0.5 for b in bs
                 if len(b) >= 11 and b[3] - b[1] >= 0.12]
        if faces:
            lo = min(b[5] for b in faces)
            hi = max(b[7] for b in faces)
            need = (hi - lo) * float(wc.get("face_margin", 1.6))
            cx = (lo + hi) / 2
        else:
            need, cx = 1.0, 0.5
        w = min(1.0, max(std * float(wc.get("min_gain", 1.4)), need))
        w = max(w, (at_least or {}).get(i, 0.0))
        cx = min(max(cx, w / 2), 1 - w / 2)
        keys = [c.CropKey(t=x.start_t, cx=round(cx, 4), cy=0.5, w=round(w, 4)),
                c.CropKey(t=x.end_t, cx=round(cx, 4), cy=0.5, w=round(w, 4))]
        cuts.append(x.model_copy(update={
            "move": None,
            "crop": keys, "widened": True, "visibility": max(x.visibility, least),
            "widened_reason": f"{why}; " + ("" if why == why_forced and why_forced.startswith("nu se știe")
                                             else "nimic nu poate înlocui cadrul aici, deci ") +
                              f"se arată mai larg "
                              f"(×{w / std:.2f} din lățimea ferestrei, peste aceeași imagine "
                              "estompată)".replace(".", ","),
            "reason": x.reason + "; arătat mai larg, peste aceeași imagine estompată"}))
    return edit.model_copy(update={"cuts": cuts})


def several_apart(ppl: dict, a: float, b: float, crop_w: float) -> bool:
    """AFE: two or three tall people (performers, not a crowd of four or more) are seen
    over most of [a, b] and stand too far apart for one vertical crop."""
    from engine.edit import reframe as rf
    if rf.dominant(ppl, a - 0.5, b + 0.5):
        return False
    times = [t for t in ppl if a - 0.5 <= t <= b + 0.5]
    if len(times) < 2:
        return False
    trs = rf.tracks(ppl, a - 0.5, b + 0.5)
    live = [tr for tr in trs if rf.presence(tr, times) >= 0.3 and tr.height >= 0.3]
    if not 2 <= len(live) <= 3:
        return False
    span = max(tr.cx + tr.width / 2 for tr in live) - min(tr.cx - tr.width / 2 for tr in live)
    return span > 0.92 * crop_w


def single_performer(ppl: dict, a: float, b: float, crop_w: float) -> bool:
    """AFE: the cut shows one performer: one person dominates the picture (a close
    shot), or a single person is seen in most frames and nobody else beside him is
    tall enough to be a performer."""
    from engine.edit import reframe as rf
    if rf.dominant(ppl, a - 0.5, b + 0.5):
        return True
    times = [t for t in ppl if a - 0.5 <= t <= b + 0.5]
    if len(times) < 2:
        return False
    trs = rf.tracks(ppl, a - 0.5, b + 0.5)
    live = [tr for tr in trs if rf.presence(tr, times) >= 0.3 and tr.height >= 0.3]
    return len(live) == 1


def still(ppl: dict, a: float, b: float, cfg: dict | None) -> bool:
    """The people of [a, b] (1 per second) did not move more than the dead zone,
    and the same number was there in every frame."""
    times = [t for t in sorted(ppl) if a - 0.5 <= t <= b + 0.5]
    if len(times) < 2:
        return False
    counts = {sum(1 for x in ppl[t] if x[3] - x[1] >= 0.12) for t in times}
    if len(counts) != 1 or counts == {0}:
        return False
    dz = (cfg or {}).get("dead_zone", 0.04)
    rows = [sorted((x[0] + x[2]) / 2 for x in ppl[t] if x[3] - x[1] >= 0.12) for t in times]
    return all(max(r[i] for r in rows) - min(r[i] for r in rows) < dz for i in range(len(rows[0])))


def _note(ev: Evening, text: str) -> None:
    with db.write(ev.conn):
        ev.journal(text)


def save_edit(ev: Evening, edit: c.Edit, reframe_s: float | None = None, also=None) -> None:
    """Store the edit and mark its moment `edited` (the brain keeps that status).
    A9: the seconds the reframing took go to the evening's meta `reframe_s`, from
    which the clip's `timings_s.reframe` is read by the render. AM (review A10
    no. 3): `also(conn)` runs in the same transaction (the redo's record)."""
    conn = ev.conn
    with db.write(conn):
        if also is not None:
            also(conn)
        if reframe_s is not None:
            took = db.get_meta(conn, "reframe_s") or {}
            took[edit.id] = reframe_s
            db.set_meta(conn, "reframe_s", took)
        seq = conn.execute("SELECT COALESCE(MAX(created_seq), 0) + 1 FROM edits").fetchone()[0]
        # A7 no. 2 (A11): a plain INSERT; two writers with the same id fail loudly
        # instead of the second silently replacing the first edit
        conn.execute("INSERT INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                     (edit.id, edit.moment_id, seq, edit.model_dump_json()))
        row = conn.execute("SELECT data FROM moments WHERE id=?", (edit.moment_id,)).fetchone()
        if row is not None:
            d = json.loads(row["data"])
            d["status"] = "edited"
            useq = conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM moments").fetchone()[0]
            conn.execute("UPDATE moments SET data=?, updated_seq=? WHERE id=?",
                         (json.dumps(d, ensure_ascii=False), useq, edit.moment_id))


def edits(conn: sqlite3.Connection, after_seq: int = 0) -> list[c.Edit]:
    return [c.Edit.model_validate_json(r["data"]) for r in conn.execute(
        "SELECT data FROM edits WHERE created_seq > ? ORDER BY created_seq", (after_seq,))]


def edits_seq(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COALESCE(MAX(created_seq), 0) FROM edits").fetchone()[0]


def edited_moments(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT moment_id FROM edits")}
