"""AFE: festival footage. One performer who moves is followed in a vertical crop;
a flat (log) picture gets a normal look; takes that share no sound with the evening
are fill footage, used for short cutaways. All synthetic, no API call."""
from __future__ import annotations

import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from engine.core import contract as c
from engine.edit import reframe as rf
from engine.tests.test_a12 import _received, live  # noqa: F401  (the fixture)


# ---------------------------------------------------------------- 1. one moving performer


def _moving_performer(seconds=12.0, step=0.2, seed=1):
    """A close shot from a handheld camera: one large person whose box jumps by up to
    0.15 of the width between frames, a face found in two frames out of three, and a
    stray box of the detector beside him now and then."""
    rng = np.random.default_rng(seed)
    out = {}
    for k in range(int(seconds / step) + 1):
        t = round(k * step, 3)
        cx = 0.5 + 0.22 * math.sin(t * 1.3) + rng.uniform(-0.07, 0.07)
        w = 0.3 + 0.25 * abs(math.sin(t * 0.7))
        box = [cx - w / 2, 0.08, cx + w / 2, 0.99, 0.9]
        if k % 3:
            fx = cx + rng.uniform(-0.02, 0.02)
            box += [fx - 0.045, 0.12, fx + 0.045, 0.3, 0.85, 0.1]
        boxes = [box]
        if k % 5 == 0:  # a stray, smaller box at the edge
            boxes.append([0.0, 0.3, 0.12, 0.98, 0.55])
        out[t] = boxes
    return out


def test_one_moving_performer_is_one_track_and_followed_whole():
    ppl = _moving_performer()
    trs = rf.tracks(ppl, 0.0, 12.0)
    times = sorted(ppl)
    main = max(trs, key=lambda tr: rf.presence(tr, times))
    assert rf.presence(main, times) >= 0.95
    fr = rf.frame_cut(ppl, 0.0, 12.0, "medium", 1.0, 3840, 2160)
    assert fr.subject == "one"
    assert fr.visibility >= 0.6, fr.visibility  # not sent to the letterboxed frame
    from engine.edit.data import face_held
    assert face_held(ppl, fr.keys, fr.w, 0.0, 12.0) >= 0.75
    # smooth: within the limits of the reframing for a close subject (CLOSE_FOLLOW times
    # the usual ones), and no back-and-forth jitter: the crop turns rarely
    v, acc = rf.speed_and_accel(fr.keys)
    assert v <= rf.CLOSE_FOLLOW * rf.DEFAULTS["max_speed"] + 1e-3
    assert acc <= rf.CLOSE_FOLLOW * rf.DEFAULTS["max_accel"] + 0.05
    xs = [k[1] for k in fr.keys]
    steps = [b - a for a, b in zip(xs, xs[1:]) if abs(b - a) > 1e-4]
    turns = sum(1 for a, b in zip(steps, steps[1:]) if a * b < 0)
    assert turns <= 12 / 2, turns  # at most one change of direction every 2 s


def test_the_old_tracking_split_him_in_pieces():
    """The rule that matters: without the dominant-person track the same data falls
    apart into many short tracks (the reason the festival clip was letterboxed)."""
    ppl = _moving_performer()
    times = sorted(ppl)
    old = rf.DOMINANT
    try:
        rf.DOMINANT = 2.0  # never dominant: the joining of A9 alone
        trs = rf.tracks(ppl, 0.0, 12.0)
    finally:
        rf.DOMINANT = old
    assert max(rf.presence(tr, times) for tr in trs) < 0.9


def test_a_crowd_label_with_one_large_person_is_a_performer_shot():
    ppl = _moving_performer()
    assert rf.dominant(ppl, 0.0, 12.0)
    # two musicians side by side in a wide shot: nobody dominates
    two = {round(k * 0.2, 3): [[0.2, 0.4, 0.35, 0.95, 0.9], [0.6, 0.42, 0.74, 0.96, 0.9]]
           for k in range(30)}
    assert not rf.dominant(two, 0.0, 6.0)
    # a crowd at the barrier: many small heads
    crowd = {round(k * 0.2, 3): [[x, 0.5, x + 0.08, 0.9, 0.7] for x in np.arange(0.0, 0.9, 0.1)]
             for k in range(30)}
    assert not rf.dominant(crowd, 0.0, 6.0)


def test_the_planner_reads_the_people_over_a_crowd_label():
    from engine.edit.plan import Cand, EditInput, Planner, Rhythm, Shot, SourceInfo
    src = SourceInfo(id="cam1", name="Camera", angle="unknown", reference=True, width=2560,
                     height=1440, archive=[(0.0, 60.0)], continuous=True)
    shot = Shot(id="s1", source_id="cam1", start_t=0.0, end_t=60.0, angle="crowd", confidence=0.6)
    inp = EditInput(moment={"id": "m", "start_t": 0, "peak_t": 6, "end_t": 12}, profile_id="label",
                    rules={}, sources=[src], shots=[shot], rhythm=Rhythm(), audio_source_id="cam1",
                    edit_id="edit-0001")
    inp.people = {"cam1": _moving_performer()}
    p = Planner(inp)
    assert p.look(Cand(key="cam1", src=src), 2.0, 6.0)[0] == "medium"
    inp.people = {"cam1": {}}
    assert Planner(inp).look(Cand(key="cam1", src=src), 2.0, 6.0)[0] == "crowd"


# ---------------------------------------------------------------- 2. the flat picture


def _frames(lo, hi, sat, n=4):
    rng = np.random.default_rng(0)
    out = []
    for _ in range(n):
        y = rng.uniform(lo, hi, (90, 160))
        tint = rng.uniform(-sat, sat, (90, 160, 3))
        out.append((np.clip(y[..., None] + tint, 0, 1) * 255).astype(np.uint8))
    return out


def test_a_flat_picture_is_corrected_and_a_normal_one_left_alone():
    from engine.render import look
    flat = look.measure_frames(_frames(0.27, 0.69, 0.03))
    assert look.is_flat(flat)
    corr = look.correction(flat)
    assert corr and 1.0 < corr["gain"] <= look.MAX_GAIN and 1.0 <= corr["saturation"] <= look.MAX_SAT
    f = look.filter_for(corr)
    assert f.startswith("colorlevels=") and "eq=saturation=" in f
    # a normal (studio) picture: deep blacks, colour
    normal = look.measure_frames(_frames(0.0, 0.8, 0.15))
    assert not look.is_flat(normal) and look.correction(normal) is None
    # dark but colourful (a narrow spread, real blacks): left alone too
    dark = look.measure_frames(_frames(0.0, 0.45, 0.15))
    assert look.correction(dark) is None


def test_the_render_draws_the_correction_only_on_the_flat_source():
    from pathlib import Path
    from engine.render import edit as re_
    from engine.render.clip import Span
    a = c.Source(id="log", name="log", input_kind="file", uri="x", angle="unknown", rights="own",
                 start_position_s=0, offset_s=0, sync_confidence=99, sync_state="locked",
                 capture_state="ended", width=1920, height=1080)
    b = a.model_copy(update={"id": "std", "name": "std"})
    span = Span([Path("a.ts")], 0.0, 2.0)
    cuts = [re_.CutPlan(a, span, 50, 0, (606, 1080, 600, 0)),
            re_.CutPlan(b, span, 50, 50, (606, 1080, 600, 0))]
    cmd = re_.build_edit_command("ffmpeg", cuts, span, 100, looks={"log": "colorlevels=rimin=0.2"})
    fc = cmd[cmd.index("-filter_complex") + 1]
    v0 = next(p for p in fc.split(";") if p.endswith("[v0]"))
    v1 = next(p for p in fc.split(";") if p.endswith("[v1]"))
    assert "colorlevels" in v0 and "colorlevels" not in v1


def test_the_correction_is_measured_once_and_journalled(tmp_path):
    from engine.capture.evening import Evening, make_source
    from engine.core import db
    from engine.render import look
    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "cam1", "name": "Camera", "uri": "x.mp4"})
    ev.save_source(src)
    calls = []

    def fake_grab(ffmpeg, files, a, b, n=look.FRAMES):
        calls.append(1)
        return _frames(0.27, 0.69, 0.03)
    old = look.grab
    look.grab = fake_grab
    try:
        cp = SimpleNamespace(source=src, span=SimpleNamespace(files=[], src_start=0, src_end=2))
        got = look.looks_for(ev.conn, "ffmpeg", [cp, cp])
        again = look.looks_for(ev.conn, "ffmpeg", [cp])
    finally:
        look.grab = old
    assert got["cam1"].startswith("colorlevels") and again == got and len(calls) == 1
    lines = [json.loads(r[0])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert sum("e plată" in x for x in lines) == 1
    assert ev.source("cam1").picture_corrected


# ---------------------------------------------------------------- 3. fill footage


def _fill_input(fill_shots, rec_main="2026-08-19T21:53:38Z", rec=None, tempo=None):
    from engine.edit.plan import EditInput, Rhythm, Shot, SourceInfo
    main = SourceInfo(id="cam1", name="main", angle="unknown", reference=True, width=2560,
                      height=1440, archive=[(0.0, 80.0)], continuous=True, recorded_at=rec_main)
    sources, shots = [main], []
    for k, (angle, length) in enumerate(fill_shots):
        sid = f"fill{k + 1}"
        sources.append(SourceInfo(id=sid, name=sid, angle="unknown", width=1440, height=2560,
                                  archive=[(0.0, length)], continuous=True, fill=True,
                                  recorded_at=(rec or {}).get(sid), sync_state="searching"))
        shots.append(Shot(id=f"sh{k}", source_id=sid, start_t=0.0, end_t=length, angle=angle,
                          confidence=0.7))
    beats = [i * 0.6 for i in range(140)] if tempo else []
    return EditInput(moment={"id": "moment-0001", "start_t": 40, "peak_t": 48, "end_t": 60},
                     profile_id="label", rules={}, sources=sources, shots=shots,
                     rhythm=Rhythm(beats=beats, downbeats=beats[::4], tempo=tempo),
                     audio_source_id="cam1", edit_id="edit-0001")


def _edit(a=45.0, b=61.0, cuts=None, tempo=None):
    cuts = cuts or [(a, 48.0), (48.0, b)]
    return c.Edit(id="edit-0001", moment_id="moment-0001", profile_id="label", tempo_bpm=tempo,
                  clip_start_t=a, clip_end_t=b, audio_source_id="cam1",
                  cuts=[c.Cut(start_t=x, end_t=y, source_id="cam1", angle="medium", beats=4,
                              visibility=0.9, shot=i + 1,
                              crop=[c.CropKey(t=x, cx=0.4, cy=0.5, w=0.3164),
                                    c.CropKey(t=y, cx=0.6, cy=0.5, w=0.3164)])
                        for i, (x, y) in enumerate(cuts)])


def test_a_fill_cutaway_is_short_not_first_and_over_the_main_sound():
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    notes = []
    ed = fill.insert(None, _edit(), inp, {}, note=notes.append, people_of=lambda s, a, b: {})
    fills = [x for x in ed.cuts if x.source_id == "fill1"]
    assert len(fills) == 1
    f = fills[0]
    L = ed.clip_end_t - ed.clip_start_t
    assert ed.cuts[0].source_id == "cam1" and f.start_t - ed.clip_start_t >= fill.FIRST_FREE_S
    assert fill.MIN_S <= f.end_t - f.start_t <= min(fill.MAX_S, fill.MAX_SHARE * L) + 1e-6
    assert f.borrowed and f.picture_start_t is not None and f.picture_start_t >= fill.MARGIN_S
    assert ed.audio_source_id == "cam1"  # the sound stays the main take's
    # the clip is still whole and contiguous
    assert ed.cuts[0].start_t == ed.clip_start_t and ed.cuts[-1].end_t == ed.clip_end_t
    assert all(abs(x.end_t - y.start_t) < 1e-6 for x, y in zip(ed.cuts, ed.cuts[1:]))
    assert notes and "fill1" in notes[0] and "umplutură" in notes[0]
    # upright fill footage: the crop is the whole (portrait) picture
    assert f.crop[0].w == pytest.approx(1.0)


def test_no_fill_shot_with_a_performer_close_or_labelled_close():
    from engine.edit import fill
    inp = _fill_input([("closeup", 9.0), ("crowd", 9.0)])
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: _moving_performer())
    assert all(not x.source_id.startswith("fill") for x in ed.cuts)
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: {})
    assert {x.source_id for x in ed.cuts} == {"cam1", "fill2"}


def test_the_fill_take_recorded_closest_in_time_comes_first():
    from engine.edit import fill
    rec = {"fill1": "2026-08-19T21:29:21Z", "fill2": "2026-08-19T21:53:14Z",
           "fill3": "2026-08-19T21:57:10Z"}
    inp = _fill_input([("crowd", 9.0), ("aerial", 9.0), ("crowd", 9.0)], rec=rec)
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: {})
    assert [x.source_id for x in ed.cuts if x.source_id.startswith("fill")] == ["fill2"]


def test_no_fill_when_there_is_no_room_or_no_fill_take():
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    short = _edit(45.0, 51.0, cuts=[(45.0, 51.0)])
    assert fill.insert(None, short, inp, {}, people_of=lambda s, a, b: {}) == short
    plain = _fill_input([])
    assert fill.insert(None, _edit(), plain, {}, people_of=lambda s, a, b: {}) == _edit()


def test_the_planner_never_takes_fill_footage_as_a_camera():
    from engine.edit.plan import Planner
    inp = _fill_input([("crowd", 80.0)])
    inp.rules = {"borrowed_shots": True}
    keys = {cd.key for cd in Planner(inp).candidates(45.0, 61.0)}
    assert keys == {"cam1"}


def test_fill_is_kept_in_meta_and_never_the_clock(tmp_path):
    from engine.capture.evening import Evening, make_source, reference_id
    ev = Evening(tmp_path / "ev")
    for spec in ({"id": "drone", "uri": "d.mp4", "fill": True}, {"id": "cam1", "uri": "c.mp4"}):
        ev.save_source(make_source(spec))
    assert reference_id({"sources": [{"id": "drone", "fill": True}, {"id": "cam1"}]}) == "cam1"
    assert ev.source("drone").fill and not ev.source("cam1").fill
    assert ev.mark_fill("cam1", "sunetul ei nu se găsește în sunetul serii")
    assert not ev.mark_fill("cam1", "din nou")
    assert ev.source("cam1").fill
    lines = [json.loads(r[0])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert sum("umplutură" in x for x in lines) == 1


def test_the_sync_makes_an_unaligned_ended_take_fill_footage(tmp_path):
    from engine.capture.evening import Evening, make_source
    from engine.core import db
    from engine.sync.live import ENDED_TRIES, SyncWatcher
    ev = Evening(tmp_path / "ev")
    ref = make_source({"id": "cam1", "uri": "c.mp4"})
    ref.sync_reference, ref.capture_state = True, "ended"
    other = make_source({"id": "crowd", "uri": "x.mp4"})
    other.capture_state = "ended"
    mute = make_source({"id": "drone", "uri": "d.mp4"})
    mute.capture_state, mute.has_audio = "ended", False
    for s in (ref, other, mute):
        ev.save_source(s)
    db.set_meta(ev.conn, "started_epoch", 1.0)
    w = SyncWatcher(ev)
    w.measure = lambda src, r: (3.0, 1.1, 100.0)  # its sound is nowhere in the evening's
    # while the evening's own sound still comes, nothing is judged (a take of a later
    # moment of the same recording is not in it yet)
    with db.write(ev.conn):
        ev.save_source(ref.model_copy(update={"capture_state": "running"}))
    for k in range(ENDED_TRIES + 1):
        w.step(now_t=50.0 + 20 * k, force=True)
    assert not ev.source("crowd").fill
    with db.write(ev.conn):
        ev.save_source(ref)
    w.tracks.clear()
    for k in range(ENDED_TRIES):
        w.step(now_t=100.0 + 20 * k, force=True)
    assert ev.source("drone").fill and ev.source("crowd").fill and not ev.source("cam1").fill
    # a take whose sound cannot be measured yet (too short, or the evening's sound not in)
    # is not judged
    late = make_source({"id": "late", "uri": "l.mp4"})
    late.capture_state = "ended"
    ev.save_source(late)
    w.measure = lambda src, r: None
    for k in range(ENDED_TRIES + 1):
        w.step(now_t=200.0 + 20 * k, force=True)
    assert not ev.source("late").fill


def test_an_upload_without_shared_sound_is_added_as_fill(live):  # noqa: F811
    from engine.capture import uploads as u
    _, ev = live
    up = _received(ev, "drona.mp4", lavfi=["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                                           "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                           "-metadata", "creation_time=2026-08-19T21:50:30Z"])
    got = u.process(ev, up.id)
    assert got.status == "added" and got.fill, got.message
    src = ev.source(got.source_id)
    assert src.fill and src.recorded_at and src.recorded_at.startswith("2026-08-19T21:50")
    assert src.sync_state == "searching"


def test_the_measure_reads_frames_from_an_archive_with_its_own_times(tmp_path):
    """The archive keeps the source time in its pts (-copyts): the frames are read
    at those times, in one pass, and a flat picture made from a test pattern is told."""
    import subprocess
    from engine.capture.media import ffmpeg_bin
    from engine.render import look
    ts = tmp_path / "000000.ts"
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=25:duration=6", "-vf",
                    "eq=contrast=0.45:saturation=0.08:brightness=0.08", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-output_ts_offset", "40", "-f", "mpegts", str(ts)],
                   check=True, timeout=60)
    frames = look.grab(ffmpeg_bin(), [ts], 41.0, 45.0)
    assert len(frames) >= 4
    m = look.measure_frames(frames)
    assert look.is_flat(m), m


def test_a_close_performer_gets_no_tighter_virtual_camera_and_short_slots_read_around():
    """The plan's people come at 1 frame per second: a 2 s slot is judged with its
    neighbourhood; a person already as tall as a close shot gets no virtual zoom (it
    would show only parts of him)."""
    from engine.edit.plan import Cand, EditInput, Planner, Rhythm, Shot, SourceInfo
    src = SourceInfo(id="cam1", name="Camera", angle="unknown", reference=True, width=2560,
                     height=1440, archive=[(0.0, 60.0)], continuous=True)
    shot = Shot(id="s1", source_id="cam1", start_t=0.0, end_t=60.0, angle="crowd", confidence=0.6)
    inp = EditInput(moment={"id": "m", "start_t": 0, "peak_t": 6, "end_t": 12}, profile_id="label",
                    rules={}, sources=[src], shots=[shot], rhythm=Rhythm(), audio_source_id="cam1",
                    edit_id="edit-0001")
    every = _moving_performer()
    inp.people = {"cam1": {t: b for t, b in every.items() if abs(t - round(t)) < 1e-6}}
    p = Planner(inp)
    assert p.look(Cand(key="cam1", src=src), 4.0, 6.0)[0] == "medium"
    offered = p.virtuals(0.0, 12.0)  # sets the window the tracks are read on
    trs = p.tracks_for("cam1")
    main = max(trs, key=lambda tr: tr.width)
    assert all(cd.track != main.id for cd in offered)


def test_the_cutaway_covers_the_stretch_where_the_performer_shows_no_face():
    """Where the main take shows its performer without a face (a jump takes the head
    out of the frame), the cutaway goes there rather than after the peak."""
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    ppl = {}
    for k in range(0, 81):
        t = round(45.0 + 0.2 * k, 3)
        box = [0.3, 0.1, 0.7, 0.99, 0.9]
        if not 55.0 <= t <= 58.0:
            box += [0.45, 0.15, 0.55, 0.32, 0.9, 0.1]
        ppl[t] = [box]
    inp.people = {"cam1": ppl}
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: {})
    f = next(x for x in ed.cuts if x.source_id == "fill1")
    assert f.start_t < 58.0 and f.end_t > 55.0, (f.start_t, f.end_t)
    assert fill.faceless(ppl, f.start_t, f.end_t) >= 0.5


def test_the_cutaway_may_grow_to_cover_a_stretch_where_the_tracker_lost_him():
    """Weak frames are also those whose crop does not hold the performer's face (the
    tracker let go); a longer weak stretch gets a longer cutaway, within the cap."""
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    ppl = {}
    for k in range(0, 81):
        t = round(45.0 + 0.2 * k, 3)
        fx = 0.85 if 53.0 <= t <= 56.6 else 0.5  # the face far right, the crop stays left
        ppl[t] = [[fx - 0.2, 0.1, fx + 0.15, 0.99, 0.9, fx - 0.04, 0.15, fx + 0.04, 0.3, 0.9, 0.1]]
    inp.people = {"cam1": ppl}
    ed = _edit()
    ed = ed.model_copy(update={"cuts": [x.model_copy(update={"crop": [
        c.CropKey(t=x.start_t, cx=0.5, cy=0.5, w=0.3164), c.CropKey(t=x.end_t, cx=0.5, cy=0.5, w=0.3164)]})
        for x in ed.cuts]})
    got = fill.insert(None, ed, inp, {}, people_of=lambda s, a, b: {})
    f = next(x for x in got.cuts if x.source_id == "fill1")
    assert f.end_t - f.start_t > fill.MAX_S  # longer than an ordinary cutaway
    assert f.end_t - f.start_t <= fill.WEAK_MAX_S + 1e-6
    assert f.start_t < 56.6 and f.end_t > 53.0


def test_one_performer_is_never_put_in_the_small_letterboxed_frame():
    """The wider window over a blurred copy is for several performers who do not fit
    in one vertical crop; one performer (even one who stretches an arm up and is not
    seen whole for a moment) keeps the full-height crop that follows him."""
    from engine.edit import data
    src = SimpleNamespace(id="cam1", width=2560, height=1440)
    one = {round(k * 0.2, 3): [[0.4, 0.2, 0.6, 0.98, 0.9]] for k in range(60)}
    two = {round(k * 0.2, 3): [[0.05, 0.3, 0.2, 0.98, 0.9], [0.75, 0.3, 0.92, 0.98, 0.9]]
           for k in range(60)}
    ed = _edit(0.0, 10.0, cuts=[(0.0, 10.0)])
    hints = [{"measured": True}]
    low = ed.model_copy(update={"cuts": [ed.cuts[0].model_copy(update={"visibility": 0.3})]})
    for ppl, widened in ((one, False), (two, True)):
        inp = SimpleNamespace(sources=[src], people={"cam1": ppl}, vision=None)
        got = data.widen(low, hints, inp, 0.6)
        assert got.cuts[0].widened is widened


def test_a_crowd_take_fills_the_crop_over_its_faces_and_is_never_letterboxed():
    from engine.edit import data
    # a crowd at the barrier: nine people, the faces packed on the right
    crowd = {}
    for k in range(50):
        t = round(k * 0.2, 3)
        boxes = []
        for i, x in enumerate([0.05, 0.15, 0.25, 0.55, 0.62, 0.69, 0.76, 0.83, 0.9]):
            box = [x - 0.04, 0.3, x + 0.04, 0.95, 0.8]
            if x > 0.5:
                box += [x - 0.02, 0.32, x + 0.02, 0.42, 0.8, 0.1]
            boxes.append(box)
        crowd[t] = boxes
    fr = rf.frame_cut(crowd, 0.0, 9.8, "crowd", 1.0, 2560, 1440)
    assert fr.subject == "none" and fr.keys[0][1] > 0.6  # over the faces, not the middle
    src = SimpleNamespace(id="cam1", width=2560, height=1440)
    ed = _edit(0.0, 10.0, cuts=[(0.0, 10.0)])
    low = ed.model_copy(update={"cuts": [ed.cuts[0].model_copy(update={"visibility": 0.3,
                                                                        "angle": "wide"})]})
    inp = SimpleNamespace(sources=[src], people={"cam1": crowd}, vision=None)
    assert not data.widen(low, [{"measured": True}], inp, 0.6).cuts[0].widened


def test_fill_shots_are_named_by_what_they_show():
    from engine.edit import fill
    few = {round(k * 0.5, 2): [[0.2, 0.4, 0.4, 0.9, 0.8], [0.6, 0.4, 0.8, 0.9, 0.8]] for k in range(10)}
    many = {round(k * 0.5, 2): [[x, 0.5, x + 0.08, 0.9, 0.7] for x in (0.1, 0.3, 0.5, 0.7)]
            for k in range(10)}
    assert fill.seen_as("aerial", few, 0, 5) == "other"   # people at a desk is not a drone view
    assert fill.seen_as("aerial", {}, 0, 5) == "aerial"
    assert fill.seen_as("wide", many, 0, 5) == "crowd"
    # an "other" fill shot is used only when nothing else is left
    inp = _fill_input([("aerial", 9.0), ("crowd", 9.0)],
                      rec={"fill1": "2026-08-19T21:53:30Z", "fill2": "2026-08-19T21:00:00Z"})
    ed = fill.insert(None, _edit(), inp, {},
                     people_of=lambda s, a, b: few if s.id == "fill1" else many)
    used = [x.source_id for x in ed.cuts if x.source_id.startswith("fill")]
    assert used[0] == "fill2"


# ---------------------------------------------------------------- 4. more clips from a long take


def test_a_short_evening_gives_another_clip_from_a_stretch_no_moment_covers():
    from engine.tests.test_a12 import _detector, _quiet_evening
    det = _detector()
    snap = _quiet_evening(True)
    first = det.last_resort(snap)
    first.status = "edited"
    m = det.another(snap)
    assert m is not None
    assert m.end_t <= first.start_t - 2.0 + 1e-6 or m.start_t >= first.end_t + 2.0 - 1e-6
    assert m.end_t - m.start_t >= 12.0 - 1e-6
    # nothing while a moment is still waiting
    m.status = "ready"
    assert det.another(snap) is None


def test_the_clip_ends_on_the_performer_and_a_refused_fill_picture_is_not_offered_again():
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0), ("crowd", 9.0)])
    ppl = {}
    for k in range(0, 81):
        t = round(45.0 + 0.2 * k, 3)
        box = [0.3, 0.1, 0.7, 0.99, 0.9]
        if t < 58.5:  # the performer leaves at the end: no face
            box += [0.45, 0.15, 0.55, 0.32, 0.9, 0.1]
        ppl[t] = [box]
    inp.people = {"cam1": ppl}
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: {})
    assert ed.cuts[-1].source_id == "cam1" and ed.cuts[0].source_id == "cam1"
    assert ed.clip_end_t <= 59.0  # the faceless end is cut off: the clip ends on him
    first = next(x for x in ed.cuts if x.source_id.startswith("fill"))
    p0 = first.picture_start_t
    inp.forbidden = [(first.source_id, p0, p0 + first.end_t - first.start_t, None, "picture")]
    again = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: {})
    for x in again.cuts:
        if x.source_id == first.source_id:
            assert min(x.picture_start_t + x.end_t - x.start_t, p0 + first.end_t - first.start_t) \
                - max(x.picture_start_t, p0) <= 0.2


def test_a_card_or_a_black_and_white_picture_is_never_corrected():
    from engine.render import look
    card = look.measure_frames([np.full((90, 160, 3), 87, np.uint8)] * 3)
    assert not look.is_flat(card)
    bw = look.measure_frames(_frames(0.25, 0.65, 0.0))
    assert not look.is_flat(bw)


def test_a_fill_take_never_labelled_is_still_offered_and_named_by_its_people():
    """On a busy laptop the picture analysis may jump past a short fill take: its
    archive is offered without a label, and its people name it."""
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    inp.shots = []  # nothing labelled
    many = {round(k * 0.5, 2): [[x, 0.5, x + 0.08, 0.9, 0.7] for x in (0.1, 0.3, 0.5, 0.7)]
            for k in range(20)}
    ed = fill.insert(None, _edit(), inp, {}, people_of=lambda s, a, b: many)
    f = [x for x in ed.cuts if x.source_id == "fill1"]
    assert f and f[0].angle == "crowd" and "publicul" in f[0].reason


def test_a_clip_on_demand_never_takes_a_fill_source(tmp_path):
    from engine.capture.evening import Evening, make_source
    from engine.render.__main__ import pick_source
    from engine.render.clip import ClipError
    ev = Evening(tmp_path / "ev")
    drone = make_source({"id": "drone", "uri": "d.mp4", "fill": True})
    cam = make_source({"id": "cam1", "uri": "c.mp4"})
    for s in (drone, cam):
        s.capture_state = "ended"
        ev.save_source(s, "av")
    assert pick_source(ev, None).id == "cam1"
    with pytest.raises(ClipError, match="umplutură"):
        pick_source(ev, "drone")


def test_a_fill_picture_used_by_another_clip_is_not_used_again(tmp_path):
    from engine.capture.evening import Evening
    from engine.core import db
    from engine.edit import fill
    ev = Evening(tmp_path / "ev")
    with db.write(ev.conn):
        db.set_meta(ev.conn, "fill_used", {"moment-0009": [["fill1", 0.0, 9.0]]})
    inp = _fill_input([("crowd", 9.0), ("crowd", 9.0)])
    ed = fill.insert(ev, _edit(), inp, {}, people_of=lambda s, a, b: {})
    used = {x.source_id for x in ed.cuts if x.source_id.startswith("fill")}
    assert used == {"fill2"}
    L = ed.clip_end_t - ed.clip_start_t
    assert sum(x.end_t - x.start_t for x in ed.cuts if x.borrowed) <= fill.MAX_SHARE * L + 1e-6


def test_a_compilation_clip_opens_on_a_frame_that_holds_the_performer():
    from engine.edit import fill
    inp = _fill_input([("crowd", 9.0)])
    ppl = {}
    for k in range(0, 81):
        t = round(45.0 + 0.2 * k, 3)
        box = [0.3, 0.1, 0.7, 0.99, 0.9]
        if t >= 46.6:  # the head is out of the picture for the first 1,6 s
            box += [0.45, 0.15, 0.55, 0.32, 0.9, 0.1]
        ppl[t] = [box]
    inp.people = {"cam1": ppl}
    notes = []
    ed = fill.insert(None, _edit(45.0, 61.0), inp, {}, note=notes.append,
                     people_of=lambda s, a, b: {})
    assert 46.0 <= ed.clip_start_t <= 47.0 and ed.cuts[0].start_t == ed.clip_start_t
    assert any("începe" in n for n in notes)


def test_a_clip_shorter_than_six_seconds_never_reaches_the_queue(monkeypatch):
    from engine.edit import data
    from engine.edit.plan import EditError
    short = _edit(45.0, 47.0, cuts=[(45.0, 47.0)])
    monkeypatch.setattr(data, "_make_edit", lambda *a, **k: short)
    with pytest.raises(EditError, match="sub 6 s"):
        data.make_edit(SimpleNamespace(), "moment-0001")
