"""Block A9T: calmer cuts and who is performing (tests without models or API calls)."""
from __future__ import annotations

import subprocess

import pytest

from engine.core import contract as c
from engine.core import db
from engine.signals import people as pp


def _source():
    return c.Source(id="cam1", name="Camera 1", input_kind="file", uri="x.mp4", angle="unknown",
                    rights="own", start_position_s=0, offset_s=0.0, sync_confidence=0,
                    sync_state="locked", capture_state="running", width=1280, height=720)


def _conn(tmp_path, spans):
    conn = db.connect(tmp_path / "g.db")
    for i, (a, b) in enumerate(spans):
        conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, start_t, "
                     "end_t, file) VALUES ('cam1','proxy',?,?,?,?,?,?)",
                     (i, a, b, a, b, f"sources/cam1/proxy/{i:06d}.ts"))
    return conn


class _Run:
    def __init__(self, code, frames):
        self.returncode = code
        self.stdout = b"\0" * (pp.FRAME_W * pp.FRAME_H * 3 * frames)
        self.stderr = b"Invalid data found when processing input"


def test_review_a9_no3_failed_ffmpeg_raises_and_caches_nothing(tmp_path, monkeypatch):
    """Review A9, no. 3: a failed ffmpeg run, or one that gives fewer frames than
    asked, is an error with a reason; nothing is detected or stored from it."""
    conn = _conn(tmp_path, [(0, 1), (1, 2), (2, 3), (3, 4)])
    monkeypatch.setattr(pp, "detect", lambda frames: [[] for _ in frames])
    monkeypatch.setattr(pp, "with_faces", lambda frame, boxes: boxes)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Run(1, 0))
    with pytest.raises(pp.PeopleError, match="codul 1"):
        pp.people(conn, tmp_path, _source(), 1.0, 3.0)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Run(0, 4))  # 11 asked for
    with pytest.raises(pp.PeopleError, match="4 cadre din 11"):
        pp.people(conn, tmp_path, _source(), 1.0, 3.0)
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Run(0, 11))
    assert len(pp.people(conn, tmp_path, _source(), 1.0, 3.0)) == 11


def test_review_a9_no3_a_hole_in_the_small_copy_is_said_not_filled(tmp_path, monkeypatch):
    """A hole in the proxy (2-3 s missing) is not grabbed across (ffmpeg would fill it
    with other frames): those times are left out and the journal is told once."""
    conn = _conn(tmp_path, [(0, 1), (1, 2), (3, 4), (4, 5), (5, 6)])
    calls, notes = [], []
    monkeypatch.setattr(pp, "detect", lambda frames: [[] for _ in frames])
    monkeypatch.setattr(pp, "with_faces", lambda frame, boxes: boxes)

    def run(cmd, **k):
        calls.append(cmd)
        vf = cmd[cmd.index("-vf") + 1]
        a = float(vf.split("start_time=")[1].split(":")[0])
        b = float(vf.split(":end=")[1].split(",")[0]) - 0.2
        return _Run(0, int(round((b - a) / 0.2)) + 1)
    monkeypatch.setattr(subprocess, "run", run)
    got = pp.people(conn, tmp_path, _source(), 0.0, 6.0, note=notes.append)
    assert len(calls) == 2  # one run before the hole, one after
    assert not any(2.05 < t < 2.95 for t in got)
    assert len(notes) == 1 and "copia mică lipsește" in notes[0]


# ---------------------------------------------------------------- Claude's table of the cameras

import json as _json
from types import SimpleNamespace

from engine.edit import vision


ANSWER = {  # AQ: the dense shape (a state per performer and instant; per view what it shows)
    "performers": [{"id": "A", "looks": "bărbatul cu părul lung"}, {"id": "B", "looks": "bărbatul cu șapcă"}],
    "states": [{"i": 0, "performer": "B", "state": "singing"}, {"i": 0, "performer": "A", "state": "mouth_closed"}]
    + [{"i": i, "performer": p, "state": st} for i in (1, 2) for p, st in (("A", "singing"), ("B", "mouth_closed"))],
    "views": [
        {"camera": "cam1", "i": i, "shows": "both", "who": ["A", "B"], "face_visible": True,
         "face_whole": True, "crops": ["A", "B"]} for i in range(3)
    ] + [
        {"camera": "cam3", "i": i, "shows": "face", "who": ["A"], "face_visible": True,
         "face_whole": True, "crops": []} for i in range(3)
    ] + [{"camera": "cam4", "i": i, "shows": "hands_on_instrument", "who": [], "face_visible": False,
          "face_whole": False, "crops": []} for i in range(3)],
}


class _FakeClient:
    def __init__(self, stop="end_turn", answer=ANSWER):
        self.calls, self.stop, self.answer = [], stop, answer
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def with_options(self, **_):
        return self

    def _create(self, **req):
        self.calls.append(req)
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=_json.dumps(self.answer))],
                               usage=SimpleNamespace(input_tokens=9000, output_tokens=1200,
                                                     cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture
def seeing(tmp_path, monkeypatch):
    """A connection, sources and pictures without files; the API replaced by a fake."""
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no real client")))
    monkeypatch.delenv("GREFFIER_NO_CALLS", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")
    conn = db.connect(tmp_path / "g.db")
    srcs = [_source().model_copy(update={"id": k, "name": k}) for k in ("cam1", "cam3", "cam4")]
    faces = {"cam1": {0: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)],
                      1: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)],
                      2: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)]},
             "cam3": {0: [], 1: [], 2: []}, "cam4": {0: [], 1: [], 2: []}}
    monkeypatch.setattr(vision, "pictures", lambda conn, root, cams, times, n: (
        [[{"type": "text", "text": "x"}, {"type": "image", "source": {}}] for _ in times], faces,
        [{"type": "text", "text": "REFERENCE"}, {"type": "image", "source": {}}]))
    monkeypatch.setattr(vision, "instants", lambda a, b, every, most: [90.0, 92.0, 94.0])
    fake = _FakeClient()
    from engine.core import claude
    monkeypatch.setenv("GREFFIER_D8", "da")
    monkeypatch.setenv("GREFFIER_LEDGER", str(tmp_path / "ledger.db"))
    monkeypatch.setattr(claude, "make_client", lambda: fake)
    monkeypatch.setattr(claude, "_BLOCKED", None)
    claude.reset_client()
    yield conn, srcs, fake, tmp_path
    claude.reset_client()


def test_vision_one_request_per_moment_stored_and_reused(seeing):
    conn, srcs, fake, root = seeing
    notes = []
    got = vision.look(conn, root, "moment-0002", srcs, 89.0, 95.0, note=notes.append)
    assert got is not None and len(fake.calls) == 1
    req = fake.calls[0]
    assert req["model"] == "claude-opus-5-5" and req["output_config"]["effort"] == "low"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "thinking" not in req and "temperature" not in req and "tool_choice" not in req
    assert req["fallbacks"] == "default" and vision.FALLBACK_BETA in req["betas"]
    assert "Claude a privit camerele" in notes[0] and "bărbatul cu părul lung" in notes[0]
    again = vision.look(conn, root, "moment-0002", srcs, 89.0, 95.0)
    assert again == got and len(fake.calls) == 1  # the same data: no second call
    assert vision.spent(conn)[0] == pytest.approx(9000 * 4 / 1e6 + 1200 * 20 / 1e6)


def test_vision_never_calls_without_permission(seeing, monkeypatch):
    conn, srcs, fake, root = seeing
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    assert vision.look(conn, root, "moment-0001", srcs, 0, 10) is None
    monkeypatch.delenv("GREFFIER_NO_CALLS")
    monkeypatch.setenv("GREFFIER_VISION", "0")
    assert vision.look(conn, root, "moment-0001", srcs, 0, 10) is None
    monkeypatch.delenv("GREFFIER_VISION")
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    monkeypatch.setenv("GREFFIER_VISION_ALLOWED", "1")  # the measuring tool's switch: never in a test
    assert vision.look(conn, root, "moment-0001", srcs, 0, 10) is None
    assert fake.calls == []


def test_vision_refusal_falls_back_without_exception(seeing, monkeypatch):
    conn, srcs, fake, root = seeing
    fake.stop = "refusal"
    notes = []
    assert vision.look(conn, root, "moment-0003", srcs, 0, 10, note=notes.append) is None
    assert "refuzat" in notes[0] and "măsura locală" in notes[0]
    assert vision.stored(conn, "moment-0003") is None  # a refusal is not kept as an answer


def test_vision_table_reads_who_sings_and_where(seeing):
    conn, srcs, fake, root = seeing
    t = vision.Table(vision.look(conn, root, "m", srcs, 89.0, 95.0))
    assert t.who_sings(91.5, 94.5) == "A"         # held over the phrase
    assert t.singer_x("cam1", 91.5, 94.5) == pytest.approx(0.34)   # face 1: the left man
    assert t.shows("cam3", 91.5, 94.5) == "singer"
    assert t.shows("cam4", 89, 95) == "hands_on_instrument"


# ---------------------------------------------------------------- who is performing: the truth points

# The people's reading of the BYAM evening (mix clock), not a measurement: the
# coordinator's reading of camera 1 at 16:55 (faces enlarged), confirmed by the person
# who listened to the A9 clips. Between 16 and 28 s the man with the cap (right) sings
# and the long-haired man's mouth stays closed; at 94, 97 and 103 s the long-haired man
# (left) sings, bowed between lines at 90 and 100 s. The singer changes during the song.
BYAM_TRUTH = {"right_sings": (16.0, 28.0), "left_sings_at": (94.0, 97.0, 103.0)}


def _table_like_claude():
    """A table shaped like Claude's real answers on the BYAM evening (12 Dec, 17:03):
    'unknown' between lines, the long-haired man named at 97.4 and 104.0 s; the cap
    at 9.1, 15.5, 17.6 and 19.8 s."""
    looks = [{"id": "A", "looks": "bărbatul cu părul lung"}, {"id": "B", "looks": "bărbatul cu șapcă"}]
    t135 = [88.6, 90.79, 92.99, 95.18, 97.38, 99.57, 101.77, 103.96]
    s135 = ["unknown", "unknown", "unknown", "unknown", "A", "unknown", "unknown", "A"]
    t016 = [9.07, 11.21, 13.36, 15.5, 17.64, 19.79, 21.93, 24.07, 26.21]
    s016 = ["B", "unknown", "unknown", "B", "B", "B", "unknown", "unknown", "B"]

    def table(times, said):
        faces = {"cam1": {str(i): [[0.30, 0.1, 0.38, 0.25], [0.6, 0.1, 0.68, 0.25]] for i in range(len(times))}}
        views = [{"camera": "cam1", "i": i, "shows": "both", "people": ["A", "B"], "face_whole": True,
                  "singer_third": "centre", "singer_face": (1 if w == "A" else 2 if w == "B" else 0)}
                 for i, w in enumerate(said)]
        return vision.Table({"times": times, "performers": looks, "cameras": ["cam1"], "faces": faces,
                             "instants": [{"i": i, "singer": w} for i, w in enumerate(said)],
                             "views": views})
    return table(t135, s135), table(t016, s016)


def test_the_truth_points_who_sings_with_the_answer_held_over_a_phrase():
    t135, t016 = _table_like_claude()
    for t in BYAM_TRUTH["left_sings_at"]:
        assert t135.who_sings(t - 0.5, t + 0.5) == "A", t   # the long-haired man
        assert t135.singer_x("cam1", t - 0.5, t + 0.5) < 0.5  # on the left of camera 1
    a, b = BYAM_TRUTH["right_sings"]
    for t in range(int(a), int(b)):
        assert t016.who_sings(t, t + 1) in ("B", "unknown"), t  # never the long-haired man
        x = t016.singer_x("cam1", t, t + 1)
        assert x is None or x > 0.5


def test_the_truth_points_on_the_stored_answers_of_an_evening():
    """The real answers Claude gave on a BYAM evening, read only from the evening named
    explicitly by GREFFIER_A9T_DATA (its folder); skipped otherwise. Block AFE: the
    fast tests no longer depend on whatever evenings lie in data/, and no stored model
    answer is kept in the repository."""
    import os
    from pathlib import Path
    where = os.environ.get("GREFFIER_A9T_DATA")
    if not where:
        pytest.skip("no evening named in GREFFIER_A9T_DATA")
    conn = db.connect(db.evening_path(Path(where).expanduser()))
    got = []
    try:
        for mid in ("moment-0001", "moment-0002"):
            data = vision.stored(conn, mid)
            if data and "cam1" in data.get("cameras", []) and "cam3" in data.get("cameras", []):
                got.append(vision.Table(data))
    finally:
        conn.close()
    if not got:
        pytest.skip("the evening has no stored three-camera answers")
    for t in got:
        span = (t.times[0], t.times[-1])
        for x in BYAM_TRUTH["left_sings_at"]:
            if span[0] - 1 <= x <= span[1] + 1:
                who = t.who_sings(x - 0.5, x + 0.5)  # AQ: the letter is found by the looks
                assert who in t.looks and t.looks[who].count("păr"), x
        a, b = BYAM_TRUTH["right_sings"]
        for x in range(int(a), int(b)):
            if span[0] - 1 <= x <= span[1] + 1:
                who = t.who_sings(x, x + 1)
                assert who == "unknown" or "păr" not in t.looks.get(who, ""), x


def test_the_local_fallback_a_hidden_mouth_is_unknown_never_singing():
    """Block A9's local measure stays the fallback, corrected: a microphone (a dark band
    between the nose and the mouth) or a face turned away gives None, not 'open'."""
    import numpy as np
    gray = np.full((200, 200), 200.0, dtype=np.float32)
    # YuNet row: x, y, w, h, eyes (4), nose (2), mouth corners (4), score
    f = np.array([50, 40, 100, 120, 80, 80, 120, 80, 100, 110, 80, 135, 120, 135, 0.9], dtype=np.float32)
    gray[128:150, 90:112] = 20.0  # an open mouth: dark between the corners
    assert pp.mouth_open(gray, f) > 0.3
    gray[112:128, 80:120] = 20.0  # a microphone in front: dark above the mouth too
    assert pp.mouth_open(gray, f) is None
    side = f.copy()
    side[12] = side[10] + 20  # the mouth corners close together: a face turned away
    assert pp.mouth_open(np.full((200, 200), 200.0, dtype=np.float32), side) is None


# ---------------------------------------------------------------- calmer cuts

from engine.edit.plan import EditInput, Rhythm, Shot, SourceInfo, load_config, plan  # noqa: E402
from engine.core.fixtures import load_profiles  # noqa: E402

RULES = {p.id: p.rules.model_dump() for p in load_profiles()}


def _grid(bpm, t0, t1, phase=0.25):
    period = 60.0 / bpm
    beats = [round(phase + i * period, 4) for i in range(int((t1 - phase) / period) + 1)]
    return Rhythm(beats=beats, downbeats=beats[::4], tempo=bpm)


def _person(cx, w=0.22, top=0.17, face=True):
    box = [cx - w / 2, top, cx + w / 2, 0.95, 0.9]
    if face:
        fw = 0.4 * w
        box += [cx - fw / 2, top + 0.02, cx + fw / 2, top + 0.02 + fw * 16 / 9 * 1.2, 0.9, 0.0]
    return box


def _people(a, b, xs, **kw):
    return {round(a + 0.2 * k, 3): [_person(x, **kw) for x in xs] for k in range(int((b - a) / 0.2) + 1)}


def _three(vision_table=None, **kw):
    mix = SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                     archive=[(0.0, 200.0)])
    cams = [SourceInfo(id=k, name=k, angle="unknown", archive=[(0.0, 200.0)], continuous=True)
            for k in ("cam1", "cam3", "cam4")]
    shots = [Shot(id=f"{k}-0001", source_id=k, start_t=0, end_t=200, angle=a)
             for k, a in (("cam1", "wide"), ("cam3", "closeup"), ("cam4", "closeup"))]
    ppl = {"cam1": _people(80, 120, [0.33, 0.63]), "cam3": _people(80, 120, [0.5], w=0.8, top=0.05),
           "cam4": _people(80, 120, [0.5], w=0.8, top=0.05)}
    args = dict(moment={"id": "moment-0002", "kind": "surge", "start_t": 88.2, "peak_t": 95.0, "end_t": 103.2},
                profile_id="label", rules=RULES["label"], sources=[mix] + cams, shots=shots,
                rhythm=_grid(110, 0, 200), audio_source_id="mix", people=ppl, vision=vision_table,
                vocal=[(85.0, 110.0)])
    args.update(kw)
    return EditInput(**args)


def _vision_three():
    times = [89.0, 91.0, 93.0, 95.0, 97.0, 99.0, 101.0, 103.0]
    views = []
    for i in range(len(times)):
        views.append({"camera": "cam1", "i": i, "shows": "both", "people": ["A", "B"], "face_whole": True,
                      "singer_third": "centre", "singer_face": 1})
        views.append({"camera": "cam3", "i": i, "shows": "singer", "people": ["A"], "face_whole": True,
                      "singer_third": "centre", "singer_face": 1})
        views.append({"camera": "cam4", "i": i, "shows": "other_performer", "people": ["B"],
                      "face_whole": True, "singer_third": "none", "singer_face": 0})
    faces = {"cam1": {str(i): [[0.30, 0.1, 0.36, 0.22], [0.6, 0.1, 0.66, 0.22]] for i in range(len(times))}}
    return vision.Table({"times": times, "cameras": ["cam1", "cam3", "cam4"], "faces": faces,
                         "performers": [{"id": "A", "looks": "părul lung"}, {"id": "B", "looks": "șapca"}],
                         "instants": [{"i": i, "singer": "A"} for i in range(len(times))], "views": views})


def _shots(ed):
    out = []
    for x in ed.cuts:
        if out and out[-1][0] == x.shot:
            out[-1][2] = x.end_t
        else:
            out.append([x.shot, x.source_id, x.end_t, x.start_t])
    return out


def test_calm_three_cameras_two_to_four_shots_on_bar_starts_no_jump_cut():
    inp = _three(_vision_three())
    ed = plan(inp)
    shots = _shots(ed)
    assert 2 <= len(shots) <= 4, shots
    downs = inp.rhythm.downbeats
    for sh, nxt in zip(shots, shots[1:]):
        t = nxt[3]
        assert min(abs(t - d) for d in downs) <= 1 / 30, t          # a bar start
        assert sh[1] != nxt[1], shots                               # never the same camera
    bar = 4 * 60 / 110
    for sh in shots:
        assert sh[2] - sh[3] >= 2 * bar - 0.05 or sh in (shots[0], shots[-1]), shots
    assert ed.cuts[0].source_id == "cam1" and ed.cuts[0].angle == "wide"  # open on the wide shot
    assert "cam4" not in {x.source_id for x in ed.cuts}  # never on the one who is not singing
    assert plan(_three(_vision_three())).model_dump_json() == ed.model_dump_json()


def test_calm_one_camera_changes_framing_only_by_slow_moves():
    one = _three(_vision_three())
    one.sources = [s for s in one.sources if s.id in ("mix", "cam1")]
    one.shots = [s for s in one.shots if s.source_id == "cam1"]
    ed = plan(one)
    assert {x.shot for x in ed.cuts} == {1}, [(x.start_t, x.shot) for x in ed.cuts]
    moves = [x for x in ed.cuts if x.move]
    assert moves and all(x.end_t - x.start_t >= 2.0 - 1e-6 for x in moves)
    for a, b in zip(ed.cuts, ed.cuts[1:]):  # no jump: the framing at a boundary is continuous
        assert abs(a.crop[-1].w - b.crop[0].w) < 1e-3 and abs(a.crop[-1].cx - b.crop[0].cx) < 0.02, (a, b)
    tight = [x for x in ed.cuts if x.virtual and not x.move]
    assert tight and tight[0].crop[0].cx < 0.5  # on the singer (left)
