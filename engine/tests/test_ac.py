"""Block AC: clip quality on footage the application was not tuned on."""
from __future__ import annotations

import json

from engine.judge import GOOD, REDO, judge_clip
from engine.judge.config import load_config
from engine.judge.frames import frame_times
from engine.tests.test_judge import Fake, ans, clip_dir  # noqa: F401  (fixture)

ONE_CUT = {"clip_start_t": 100.0, "clip_end_t": 106.0, "audio_source_id": "mix", "cuts": [
    {"source_id": "cam3", "angle": "closeup", "start_t": 100.0, "end_t": 106.0}]}
WHOLE = ans(face_complete=True, face_cut=False, shows="face")
CUT = ans(face_complete=False, face_cut=True, shows="face")


class InTime(Fake):
    """Answers frame by frame, in time order (the judge asks a cut's frames by time)."""

    def __init__(self, seq):
        super().__init__()
        self.seq = seq

    def ask(self, frames, timeout_s):
        got = super().ask(frames, timeout_s)
        assert len(frames) == len(self.seq)
        got.answers[:] = [dict(a) for a in self.seq]
        return got


# ------------------------------------------------------------------ step 1: the judge


def test_a_long_close_up_is_looked_at_over_its_whole_length():
    cfg = load_config()
    ts = sorted(frame_times(0.0, 16.1, cfg))
    assert ts[0] < 0.5 and ts[-1] > 15.5
    assert max(b - a for a, b in zip(ts, ts[1:])) <= 3.0


def test_a_face_that_leaves_the_shot_is_a_cut_face(clip_dir, tmp_path):
    """The man leans out of a held close-up for its second half: whole in the first
    three frames, cut in the last two; the old majority rule let it pass."""
    cfg = load_config(frame_every_s=1.5)
    v = judge_clip(clip_dir, ONE_CUT, cfg=cfg, backend=InTime([WHOLE, WHOLE, WHOLE, CUT, CUT]),
                   store_dir=tmp_path)
    assert v["verdict"] == REDO
    assert v["cuts"][0]["defects"] == ["face_cut"]
    assert "fața" in v["reasons"][0]


def test_one_frame_at_the_edge_inside_a_whole_close_up_still_passes(clip_dir, tmp_path):
    cfg = load_config(frame_every_s=1.5)
    v = judge_clip(clip_dir, ONE_CUT, cfg=cfg, backend=InTime([WHOLE, WHOLE, CUT, WHOLE, WHOLE]),
                   store_dir=tmp_path)
    assert v["verdict"] == GOOD and v["cuts"][0]["defects"] == []


# ------------------------------------------------------------------ step 3: local evidence only


def _local_planner(mouth_a: float, mouth_b: float, vision=None):
    """Two performers side by side in one wide camera, a voice for 20 s, no table
    from Claude: A at the left, B (larger) at the right."""
    from types import SimpleNamespace

    from engine.edit.plan import Planner, SourceInfo, load_config

    def box(x0, x1, mouth):
        return [x0, 0.2, x1, 0.95, 0.9, x0 + 0.03, 0.25, x1 - 0.03, 0.45, 0.9, mouth]
    people = {"cam1": {float(t): [box(0.25, 0.40, mouth_a), box(0.55, 0.75, mouth_b)]
                       for t in range(0, 21)}}
    src = SourceInfo(id="cam1", name="Camera 1", angle="wide", continuous=True)
    p = Planner.__new__(Planner)
    p.cfg = load_config()
    p.inp = SimpleNamespace(vision=vision, vocal=[(0.0, 20.0)], people=people, sources=[src])
    p.tracks_of, p.singers, p.wide_subject = {}, {}, {}
    p.window_ = (0.0, 20.0)
    p.calm = None
    return p, src


def test_unclear_local_measure_prefers_the_view_of_everyone():
    """The silent man's beard measures a little open (0.10), the singer's mouth hidden
    by the microphone measures shut: the local measure names nobody clearly."""
    from engine.edit.plan import Cand
    p, src = _local_planner(0.02, 0.10)
    assert p.singer_of(src) is None
    wide = Cand(key="cam1", src=src)
    close_b = Cand(key="virt:cam1:1", src=src, virtual=True, track=1, zoom=2.0)
    assert p.performer(wide, "wide", 4.0, 8.0) == 0.0
    short = p.performer(close_b, "closeup", 4.0, 8.0)
    held = p.performer(close_b, "closeup", 4.0, 12.0)
    assert 0.0 < short < held          # a short detail at most, never held
    assert p.hold_all(wide, "wide", 4.0, 12.0)


def test_a_clear_local_singer_keeps_the_close_up():
    from engine.edit.plan import Cand
    p, src = _local_planner(0.02, 0.30)
    assert p.singer_of(src) == 1
    close_b = Cand(key="virt:cam1:1", src=src, virtual=True, track=1, zoom=2.0)
    assert p.performer(close_b, "closeup", 4.0, 12.0) == 0.0
    assert not p.hold_all(Cand(key="cam1", src=src), "wide", 4.0, 12.0)


# ------------------------------------------------------------------ step 4: the top text

from engine.tests.test_aw import live  # noqa: E402,F401  (fixture)

BAND_PRESET = {"song": "Before You Accuse Me", "event": "cinestudy, sesiune live"}
TEXT_MOMENT = {"id": "moment-0002", "kind": "surge", "top_text": "Momentul în care urcă totul",
               "reason": "Muzica urcă.", "start_t": 0, "peak_t": 5, "end_t": 9}


def test_a_top_text_that_only_restates_the_band_is_caught():
    from engine.render.toptext import restates_band
    p = BAND_PRESET
    assert restates_band("Before You Accuse Me, live la cinestudy", p)
    assert restates_band("Before You Accuse Me live", p)
    assert restates_band("Before You Accuse Me prinde avânt la cinestudy", p)  # piece and place
    assert restates_band("Refrenul care ridică sala", p) is None
    assert restates_band("Vocea preia Before You Accuse Me", p) is None
    assert restates_band("Live la cinestudy", {"song": "", "event": ""}) is None  # no band names


def test_the_request_has_no_fill_in_example_and_shows_the_band():
    from engine.render import toptext
    assert "[piesa]" not in toptext.SYSTEM and "[locul]" not in toptext.SYSTEM
    assert "banda de jos" in toptext.SYSTEM.lower()


def test_one_more_request_then_the_local_text(live, tmp_path):  # noqa: F811
    from engine.core import db
    from engine.render import toptext
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "2026-12-12T22:00:00+02:00")
    live.answer = {"top_text": "Before You Accuse Me, live la cinestudy"}
    out = toptext.write(conn, TEXT_MOMENT, BAND_PRESET, 15.0)
    assert len(live.calls) == 2                          # at most one extra request
    assert "repetă" in json.dumps(live.calls[1], ensure_ascii=False)
    assert out["top_origin"] == "local" and out["top_text"] == toptext.local_text(TEXT_MOMENT, BAND_PRESET)
    assert not toptext.restates_band(out["top_text"], BAND_PRESET)


def test_the_second_answer_is_used_when_it_says_what_happens(live, tmp_path):  # noqa: F811
    from engine.core import db
    from engine.render import toptext
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "2026-12-12T22:00:00+02:00")
    answers = iter([{"top_text": "Before You Accuse Me, live la cinestudy"},
                    {"top_text": "Vocea intră și totul urcă"}])
    orig = live._create

    def create(**req):
        live.answer = next(answers)
        return orig(**req)
    live.beta.messages.create = create
    out = toptext.write(conn, TEXT_MOMENT, BAND_PRESET, 15.0)
    assert len(live.calls) == 2
    assert out["top_origin"] == "claude" and out["top_text"] == "Vocea intră și totul urcă"


# ------------------------------------------------------------------ step 2: the face stays in the crop


def _face(fx0, fx1):
    return [0.25, 0.0, 0.99, 1.0, 0.9, fx0, 0.1, fx1, 0.5, 0.9, 0.05]


def test_a_face_the_crop_cannot_hold_sends_the_cut_back():
    """A held close-up whose face detection jumps between the face and the side of
    the head (or a face leaving faster than the crop follows): the crop at 0.6-0.92
    does not hold every place the face was seen within a second."""
    from engine.edit.data import face_held
    keys = [(0.0, 0.76, 0.5), (10.0, 0.76, 0.5)]
    steady = {t / 5: [_face(0.66, 0.84)] for t in range(0, 51)}
    jumping = {t / 5: [_face(0.52, 0.70) if (t // 3) % 2 else _face(0.72, 0.90)] for t in range(0, 51)}
    assert face_held(steady, keys, 0.3164, 0.0, 10.0) == 1.0
    assert face_held(jumping, keys, 0.3164, 0.0, 10.0) < 0.6
    assert face_held({}, keys, 0.3164, 0.0, 10.0) is None


# ------------------------------------------------------------------ step 6: talk before the music


def test_a_clip_opening_on_talk_starts_where_the_talk_ends():
    from types import SimpleNamespace

    from engine.edit.plan import Planner, Rhythm
    p = Planner.__new__(Planner)
    p.cfg, p.calm = {}, {"talk_max_s": 10.0}
    p.m = {"peak_t": 22.0}
    p.inp = SimpleNamespace(talk=[(1.0, 7.0)], level=[], rhythm=Rhythm(tempo=None, beats=[], downbeats=[], no_rhythm=[]),
                            rules={"min_len_s": 15.0, "max_len_s": 35.0})
    assert p.talk_end(5.08) == 7.0
    assert p.talk_end(8.0) is None           # the window starts after the talk
    start, end = p.music_start(5.08, 32.0, 0.0, 60.0, False, (5.08, 32.0))
    assert start == 7.0 and abs((end - start) - (32.0 - 5.08)) < 1e-6
    # with rhythm: the first bar start from the end of the talk on
    p.inp.rhythm = Rhythm(tempo=120.0, beats=[], downbeats=[6.5, 7.4, 9.4], no_rhythm=[])
    assert p.music_start(5.08, 32.0, 0.0, 60.0, True, (5.08, 32.0))[0] == 7.4
