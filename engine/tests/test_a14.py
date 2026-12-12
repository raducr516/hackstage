"""Block A14: the review findings of a13 (nr. 1, 2, 5) and the defects of the
long run (a clip on the slate, too long, one shot, a cut face, repeated texts).
Fast tests, synthetic data, no API."""
from __future__ import annotations

import json
import time

import numpy as np

from engine.core import db
from engine.moments import detect


# ---------------------------------------------------------------- review a13, nr. 1


def test_a_restarted_brain_keeps_its_moments_ids_and_scan_position(tmp_path, monkeypatch):
    """After a restart the detector numbered moments from zero again and scanned the
    whole curve from its start: the first trigger got `moment-0001`, overwrote an
    edited marker moment of that id and inherited its clip. Now the persisted
    moments, the id counter and the scan position come back."""
    monkeypatch.setenv("GREFFIER_PEOPLE", "0")
    from engine.moments import live as brain_live
    from engine.tests.test_moments import _evening, hall

    def two(t):  # the hall twice: 30-45 s and 134-146 s
        return hall(t) or hall(t - 104.0)
    ev = _evening(tmp_path, crowd=two)
    with db.write(ev.conn):  # the evening was at 60 s when the brain first ran
        db.set_meta(ev.conn, "started_epoch", time.time() - 60.0)
        db.set_meta(ev.conn, "stopped_epoch", None)
        ev.conn.execute("DELETE FROM signal_chunks")
        from engine.tests.test_moments import curve
        p, _, sec = curve(60.0, crowd=two)
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('',0,0.5,?)",
                        (json.dumps({"potential": p.tolist()}),))
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('proba',0,1,?)",
                        (json.dumps({k: v.tolist() for k, v in sec.items()}),))
    b = brain_live.Brain(ev, mode="local")
    b.step()
    first = {r["id"]: json.loads(r["data"]) for r in ev.conn.execute("SELECT id, data FROM moments")}
    assert list(first) == ["moment-0001"], first
    # a person's marker made it a marker moment, it was edited and got a clip
    with db.write(ev.conn):
        d = first["moment-0001"]
        d.update(origin="marker", status="edited")
        ev.conn.execute("UPDATE moments SET data=? WHERE id='moment-0001'", (json.dumps(d),))
    # the brain restarts; the evening goes on to 180 s with a second peak at 134-146 s
    with db.write(ev.conn):
        ev.conn.execute("DELETE FROM signal_chunks")
        p, _, sec = curve(180.0, crowd=two)
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('',0,0.5,?)",
                        (json.dumps({"potential": p.tolist()}),))
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('proba',0,1,?)",
                        (json.dumps({k: v.tolist() for k, v in sec.items()}),))
        db.set_meta(ev.conn, "started_epoch", time.time() - 200.0)
    b2 = brain_live.Brain(ev, mode="local")
    assert b2.det.n >= 1 and any(m.id == "moment-0001" for m in b2.det.moments)
    b2.step()
    rows = {r["id"]: json.loads(r["data"]) for r in ev.conn.execute("SELECT id, data FROM moments")}
    assert rows["moment-0001"]["origin"] == "marker" and rows["moment-0001"]["status"] == "edited"
    assert abs(rows["moment-0001"]["start_t"] - first["moment-0001"]["start_t"]) < 1e-6
    new = [k for k in rows if k != "moment-0001"]
    assert new == ["moment-0002"], rows.keys()  # the second peak only, not the first again
    assert rows["moment-0002"]["peak_t"] > 120.0


# ---------------------------------------------------------------- review a13, nr. 2


def _two_recordings(tmp_path):
    """An evening whose playlist changed recording at 180 s: part 1 had `proba` as
    its sound reference (0-180 s), part 2 has `p2-mix` (from 180 s)."""
    from engine.capture.evening import make_source
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path)
    old = ev.source("proba")
    old.sync_reference = False
    ev.save_source(old, media="av")
    new = make_source({"id": "p2-mix", "uri": "m.wav", "offset_s": 180.0})
    new.sync_reference, new.capture_state = True, "running"
    ev.save_source(new, media="audio")
    with db.write(ev.conn):  # as advance_playlist does
        ev.conn.execute("UPDATE sources SET sync_reference=0 WHERE id='proba'")
        db.set_meta(ev.conn, "playlist", {
            "items": ["a.json", "b.json"], "index": 1, "count": 2, "pass": 1, "repeat": False,
            "current_ids": ["p2-mix"],
            "starts": [{"k": 1, "t": 0.0, "pass": 1, "name": "a", "ref": "proba"},
                       {"k": 2, "t": 180.0, "pass": 1, "name": "b", "ref": "p2-mix"}]})
    return ev


def test_an_edit_of_the_earlier_recording_uses_that_recordings_sound(tmp_path):
    """After the playlist changed recording, the edit of a moment of the earlier one
    took the new mix as its sound and failed (the new mix does not cover it)."""
    from engine.edit import data as edit_data
    ev = _two_recordings(tmp_path)
    moment = {"id": "moment-0001", "start_t": 125.0, "peak_t": 136.0, "end_t": 146.0}
    inp = edit_data.gather(ev, moment)
    assert inp.audio_source_id == "proba"
    assert [s.id for s in inp.sources if s.reference] == ["proba"]
    later = {"id": "moment-0002", "start_t": 190.0, "peak_t": 200.0, "end_t": 210.0}
    assert edit_data.gather(ev, later).audio_source_id == "p2-mix"


def test_the_playlist_records_each_recordings_reference():
    from engine.capture import evening
    import inspect
    src = inspect.getsource(evening.Evening.advance_playlist) + inspect.getsource(evening.Evening)
    assert '"ref"' in src  # each start says whose sound it is


# ---------------------------------------------------------------- review a13, nr. 5


def test_state_and_the_figures_tool_give_the_same_latency_median(tmp_path, monkeypatch):
    """The API took the upper middle (60 and 110 s -> 110 s), the tool interpolated
    (85 s): the 90-second acceptance flipped. Both use `compute()` now."""
    from types import SimpleNamespace

    from engine.core import figures
    from engine.server.live import LiveView
    view = LiveView(tmp_path / "ev")
    fake = [SimpleNamespace(id=f"clip-{i}", moment_id=f"moment-{i}", status="ready", end_t=10.0 * i,
                            timings_s={"latency": lat, "total": 5.0}) for i, lat in ((1, 60.0), (2, 110.0))]
    monkeypatch.setattr(LiveView, "clips", lambda self: fake)
    got = view.figures([], [])
    want = figures.compute(view.ev.conn, fake)["median_clip_latency_s"]
    assert want == 85.0 and got.median_clip_latency_s == want


# ---------------------------------------------------------------- defect 1: the slate


def _talk_then_song(end=80.0, music_from=20):
    """Talk without music (a slate call) from 0 to `music_from`, the level already up;
    then the song, with a surge at 26-32 s."""
    from engine.tests.test_moments import curve
    level = lambda t: 9.0 if 26 <= t < 32 else 0.5  # noqa: E731
    p, f, sec = curve(end, level=level)
    ts = np.arange(0, end, 1.0)
    sec["music"] = np.array([0.01 if t < music_from else 0.6 for t in ts])
    sec["speech"] = np.array([0.8 if t < music_from else 0.05 for t in ts])
    return p, f, sec


def test_a_moment_window_never_opens_on_talk_before_the_music():
    """Live path: the curve was over LOW from the recording's first second (the slate
    call), so the moment's window opened there, 17 s before the music; the planner's
    15-second rule did not move it. The detector now starts the window where the
    music comes in."""
    from engine.tests.test_moments import run_live
    p, f, sec = _talk_then_song()
    # a shot boundary inside the talk, 11 s before the peak: the window used to open there
    det = run_live(p, f, sec, 80.0, shots=[(0.0, 17.0, "wide"), (17.0, 80.0, "wide")])
    live = [m for m in det.moments if m.status != "dropped"]
    assert live, [(m.id, m.status, m.start_t) for m in det.moments]
    for m in live:
        assert m.start_t >= 18.9, (m.id, m.start_t, m.peak_t, m.end_t)
        assert m.end_t - m.start_t <= 20.0 + 1e-6, (m.start_t, m.end_t)


def test_no_subtitle_for_speech_before_the_music(tmp_path):
    """The clip of the second song carried "Marker! Take two." as a subtitle."""
    from engine.signals import speech
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path)
    ts = list(range(0, 60))
    data = {"music": [0.01 if t < 20 or 40 <= t < 50 else 0.6 for t in ts],
            "speech": [0.8 if t < 20 or 40 <= t < 50 else 0.05 for t in ts]}
    with db.write(ev.conn):
        ev.conn.execute("DELETE FROM signal_chunks")
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('proba',0,1,?)",
                        (json.dumps(data),))
    got = speech.stretches(ev.conn, "proba", 0.0, 0.0, 60.0)
    assert all(a >= 20.0 for a, _ in got), got   # the talk before the song: no subtitle
    assert any(40.0 <= a < 50.0 for a, _ in got), got  # talk after the music still gets one


# ---------------------------------------------------------------- defect 2: 32 s


def test_an_automatic_clip_is_at_most_20_s():
    """A moment merged from two triggers covered 32 s, and the clip took all of it.
    An automatic clip stays within `calm.auto_max_s` (20 s) around the peak; a
    window a person asked for in the chat is kept as asked."""
    from engine.edit.plan import plan
    from engine.tests.test_a9t import _three, _vision_three
    m = {"id": "moment-0003", "kind": "surge", "start_t": 72.0, "peak_t": 95.0, "end_t": 104.0}
    ed = plan(_three(_vision_three(), moment=m))
    assert ed.clip_end_t - ed.clip_start_t <= 20.0 + 1e-6, (ed.clip_start_t, ed.clip_end_t)
    assert ed.clip_start_t <= 95.0 - 6.0 and ed.clip_end_t >= 95.0 + 2.0
    asked = plan(_three(_vision_three(), moment=m, wish={"window": [72.0, 104.0]}))
    assert asked.clip_end_t - asked.clip_start_t > 25.0


# ---------------------------------------------------------------- the coordinator: cost


def test_the_figures_tool_and_the_state_read_the_same_evening_cost(tmp_path, monkeypatch):
    """While the long run went on, `tools.figures` said 12,04 $ and the state 9,27 $; at
    the end both 9,85 $. A request in flight is counted by its reservation (an upper
    bound, ~0,55 $ for a camera batch that really costs ~0,05 $). The evening's spend
    is what the finished requests cost, the same function in both places; the cap
    keeps counting the reservations."""
    from engine.core import claude, figures
    from engine.moments.live import cost_state
    from engine.tests.test_moments import _evening
    monkeypatch.setenv("GREFFIER_LEDGER", str(tmp_path / "ledger.db"))
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    ev = _evening(tmp_path)
    with db.write(ev.conn):
        db.set_meta(ev.conn, "started_at", "2026-12-13T00:00:23+02:00")
    done = claude.reserve("vision", 0.55, "moment-0001", "2026-12-13T00:00:23+02:00")
    claude.settle(done, {"input_tokens": 10000, "output_tokens": 1000}, True, 3.0, "")
    claude.reserve("vision", 0.55, "moment-0002", "2026-12-13T00:00:23+02:00")  # in flight
    tool = figures.compute(ev.conn, [])["claude_usd"]
    state = cost_state(ev.conn, "live").evening_spent_usd
    assert tool == state, (tool, state)
    assert tool < 0.5  # the request in flight is not counted at its reservation
    assert claude.spent()[0] > 0.55  # the cap still sees it


# ---------------------------------------------------------------- defect 4: the cut face


def _frames(flags):
    return [{"t": 0.4 + 2.36 * i, "defects": ["face_cut"] if cut else [],
             "answers": {"face_complete": not cut}} for i, cut in enumerate(flags)]


def test_a_face_cut_in_two_frames_of_a_cut_is_not_forgiven():
    """clip-0004: frames 1 and 3 of 7 answered "cut", the rest "whole": it was judged
    bun. One frame cut among whole ones stays forgiven (AJ)."""
    from engine.judge.judge import face_cut_forgiven
    assert not face_cut_forgiven(_frames([1, 0, 1, 0, 0, 0, 0]))
    assert face_cut_forgiven(_frames([1, 0, 0]))
    assert not face_cut_forgiven(_frames([0, 1, 1, 0]))


def test_a_side_of_head_detection_does_not_steer_the_crop():
    """cam3 of the second song: the face detector alternates between the face
    (x 0.50-0.73, face score 0.89) and the side of the head (0.68-0.89, 0.65); the
    crop followed both and the face was cut by the left edge. An unsure face next to
    a sure one of the same person within a second takes the sure one's place."""
    from engine.signals.people import steady_faces
    body = [0.24, 0.01, 0.99, 0.99, 0.94]
    sure = body + [0.50, 0.10, 0.73, 0.58, 0.89, -1.0]
    side = body + [0.68, 0.0, 0.89, 0.50, 0.65, -1.0]
    ppl = {10.0: [list(sure)], 10.2: [list(side)], 10.4: [list(sure)], 13.0: [list(side)]}
    got = steady_faces(ppl)
    assert got[10.2][0][5:9] == sure[5:9]
    assert got[13.0][0][5:9] == side[5:9]  # no sure face near it: kept as found
    assert ppl[10.2][0][5:9] == side[5:9]  # the input is not changed


# ---------------------------------------------------------------- defect 3: one shot


def _instrumental_table(times):
    from engine.edit import vision
    views = []
    for i in range(len(times)):
        views += [{"camera": "cam1", "i": i, "shows": "both", "people": ["A", "B"], "face_whole": True,
                   "singer_third": "none", "singer_face": 0},
                  {"camera": "cam3", "i": i, "shows": "other_performer", "people": ["B"],
                   "face_whole": True, "singer_third": "none", "singer_face": 0},
                  {"camera": "cam4", "i": i, "shows": "hands_on_instrument", "people": ["A"],
                   "face_whole": False, "singer_third": "none", "singer_face": 0}]
    faces = {"cam1": {str(i): [[0.30, 0.1, 0.36, 0.22], [0.6, 0.1, 0.66, 0.22]] for i in range(len(times))}}
    return vision.Table({"times": times, "cameras": ["cam1", "cam3", "cam4"], "faces": faces,
                         "performers": [{"id": "A", "looks": "părul lung"}, {"id": "B", "looks": "șapca"}],
                         "instants": [{"i": i, "singer": "none"} for i in range(len(times))],
                         "views": views})


def test_an_instrumental_clip_with_three_cameras_has_more_than_one_shot():
    """clip-0004/0005 of the long run: 15-16 s on one camera while nobody sang,
    although the wide camera showed both players: a second camera counted as worth
    a cut only when it showed the singer."""
    from engine.edit.plan import plan
    from engine.tests.test_a9t import _shots, _three
    tab = _instrumental_table([89.0, 91.0, 93.0, 95.0, 97.0, 99.0, 101.0, 103.0])
    ed = plan(_three(tab, vocal=[]))
    assert 2 <= len(_shots(ed)) <= 4, [(x.source_id, x.start_t, x.end_t) for x in ed.cuts]


def test_a_player_or_the_hands_are_worth_a_cut_only_while_nobody_sings():
    from engine.edit.plan import Planner
    from engine.tests.test_a9t import _three
    tab = _instrumental_table([89.0, 91.0, 93.0, 95.0, 97.0, 99.0, 101.0, 103.0])
    quiet = Planner(_three(tab, vocal=[]))
    sung = Planner(_three(tab, vocal=[(80.0, 110.0)]))
    assert quiet.worth_a_cut("other_performer", 90.0, 92.0)
    assert quiet.worth_a_cut("hands_on_instrument", 90.0, 92.0)
    assert not sung.worth_a_cut("other_performer", 90.0, 92.0)
    assert sung.worth_a_cut("singer", 90.0, 92.0) and not quiet.worth_a_cut("nothing_usable", 90.0, 92.0)


def test_a_one_shot_edit_says_why_in_the_journal(tmp_path, monkeypatch):
    """Each clip has 2-4 shots, or the journal says why it has one."""
    monkeypatch.setenv("GREFFIER_PEOPLE", "0")
    from engine.journal import store as journal_store
    from engine.moments import live as brain_live
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path)  # one camera
    b = brain_live.Brain(ev, mode="local")
    b.step()
    from engine.edit import data as edit_data
    eds = edit_data.edits(ev.conn)
    assert eds and len({x.shot for x in eds[0].cuts}) == 1
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("un singur cadru" in t for t in text), text


def test_a_redo_without_the_slate_enters_even_if_it_loses_a_face_shot():
    """Moment-0003 and its repeats: the redo removed the slate, but the comparison kept
    the first render (with the slate) because a close-up with a whole face was
    replaced. A shot refused for a slate is never shown again: the slate-free redo
    enters when it has no more hard defects."""
    from engine.judge.compare import better
    from engine.judge.config import load_config
    from engine.tests.test_aw import _cuts, _good, _verdict_on_cut
    first_v = dict(_verdict_on_cut(0, "slate"), cuts=_cuts({0: "slate"}, face={1: True}))
    second_v = dict(_good(), cuts=_cuts({}, face={0: True, 1: False, 2: True}))
    for f in second_v["cuts"][1]["frames"]:
        f["answers"]["shows"] = "hands_on_instrument"
    ok, why = better(first_v, second_v, load_config())
    assert ok, why


# ---------------------------------------------------------------- defect 5: one formula


def test_the_top_text_request_lists_the_texts_used_this_evening(tmp_path):
    """The long run's top texts repeated "După pauză/liniște…, … pornește în forță"."""
    from engine.render import toptext
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path)
    with db.write(ev.conn):
        db.set_meta(ev.conn, "started_at", "2026-12-13T00:00:23+02:00")
        db.set_meta(ev.conn, "top_texts", {
            "moment-0001": {"top_text": "După pauză, piesa pornește în forță", "top_origin": "claude",
                            "evening": "2026-12-13T00:00:23+02:00"},
            "moment-0002": {"top_text": "Sunetul se aprinde și nu mai coboară", "top_origin": "claude",
                            "evening": "2026-12-13T00:00:23+02:00"},
            "moment-0009": {"top_text": "Text din altă seară", "evening": "2026-12-12T20:00:00+02:00"}})
    ctx = toptext.context(ev.conn, {"id": "moment-0003", "kind": "surge", "reason": "x",
                                    "start_t": 10, "end_t": 30}, {"song": "S"}, 16.0)
    assert "După pauză, piesa pornește în forță" in ctx and "nu mai coboară" in ctx
    assert "alt unghi" in ctx and "altă seară" not in ctx


def test_a_moment_of_talk_alone_is_not_cut():
    """Live replay of the second song: the slate's clap (loud, no music) made a moment
    of 0-15 s, all talk, closed before the music came in. Without music in its window
    and without a reaction of the hall, a moment is dropped with the reason."""
    from engine.tests.test_moments import curve, run_live
    level = lambda t: 16.0 if 6 <= t < 12 else (0.5 if t < 20 else 1.0)  # noqa: E731
    p, f, sec = curve(60.0, level=level)
    ts = np.arange(0, 60.0, 1.0)
    sec["music"] = np.array([0.01 if t < 20 else 0.6 for t in ts])
    sec["speech"] = np.array([0.8 if t < 20 else 0.05 for t in ts])
    det = run_live(p, f, sec, 60.0)
    talk = [m for m in det.moments if m.peak_t < 18.0]
    assert talk and all(m.status == "dropped" for m in talk), \
        [(m.id, m.status, m.start_t, m.peak_t, m.end_t) for m in det.moments]
    assert "muzică" in talk[0].reason


from engine.tests.test_aw import live  # noqa: E402,F401  (fixture)


def test_a_top_text_that_opens_like_an_earlier_one_gets_one_more_request(live, tmp_path):  # noqa: F811
    """Live replay of the second song: "După liniște, muzica izbucnește în forță", then
    "După o scurtă respirație, piesa își ia avânt", although the request listed the
    first. An answer that opens with the same word as a text of the evening gets one
    more request, which says so."""
    from engine.render import toptext
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "2026-12-13T01:22:24+02:00")
    db.set_meta(conn, "top_texts", {"moment-0002": {
        "top_text": "După liniște, muzica izbucnește în forță", "top_origin": "claude",
        "evening": "2026-12-13T01:22:24+02:00"}})
    answers = iter([{"top_text": "După o scurtă respirație, piesa își ia avânt"},
                    {"top_text": "Chitara preia conducerea"}])
    orig = live._create

    def create(**req):
        live.answer = next(answers)
        return orig(**req)
    live.beta.messages.create = create
    moment = {"id": "moment-0004", "kind": "surge", "top_text": "", "reason": "Muzica urcă.",
              "start_t": 0, "peak_t": 5, "end_t": 9}
    out = toptext.write(conn, moment, {"song": "Camino"}, 15.0)
    assert len(live.calls) == 2
    assert "începe la fel" in json.dumps(live.calls[1], ensure_ascii=False)
    assert out["top_text"] == "Chitara preia conducerea"


# ---------------------------------------------------------------- review a13, nr. 3


def test_a_removed_camera_stays_renderable_for_edits_already_planned(tmp_path):
    """A camera removed after an edit was planned and before it was rendered made the
    saved edit fail three times and dropped its moment, although its archive was
    still there. The render keeps the removed source's description."""
    from engine.capture.evening import make_source, remove_source
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path)
    cam = make_source({"id": "cam2", "uri": "c2.mp4", "offset_s": 1.5})
    cam.capture_state = "ended"
    ev.save_source(cam, media="av")
    remove_source(ev, "cam2")
    assert "cam2" not in {s.id for s in ev.sources()}          # gone for new plans
    kept = {s.id: s for s in ev.render_sources()}
    assert "cam2" in kept and kept["cam2"].offset_s == 1.5        # still there for the render
