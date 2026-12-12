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


ANSWER = {
    "performers": [{"id": "A", "looks": "bărbatul cu părul lung"}, {"id": "B", "looks": "bărbatul cu șapcă"}],
    "instants": [{"i": 0, "singer": "B"}, {"i": 1, "singer": "A"}, {"i": 2, "singer": "A"}],
    "views": [
        {"camera": "cam1", "i": i, "shows": "both", "people": ["A", "B"], "face_whole": True,
         "singer_third": "centre", "singer_face": 1 if i else 2} for i in range(3)
    ] + [
        {"camera": "cam3", "i": i, "shows": "singer" if i else "other_performer", "people": ["A"],
         "face_whole": True, "singer_third": "centre" if i else "none", "singer_face": 1 if i else 0}
        for i in range(3)
    ] + [{"camera": "cam4", "i": i, "shows": "hands_on_instrument", "people": [], "face_whole": False,
          "singer_third": "none", "singer_face": 0} for i in range(3)],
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
    monkeypatch.delenv("GREFIER_NO_CALLS", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")
    conn = db.connect(tmp_path / "g.db")
    srcs = [_source().model_copy(update={"id": k, "name": k}) for k in ("cam1", "cam3", "cam4")]
    faces = {"cam1": {0: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)],
                      1: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)],
                      2: [(0.30, 0.1, 0.38, 0.25), (0.6, 0.1, 0.68, 0.25)]},
             "cam3": {0: [], 1: [], 2: []}, "cam4": {0: [], 1: [], 2: []}}
    monkeypatch.setattr(vision, "pictures", lambda conn, root, cams, times, n: (
        [{"type": "text", "text": "x"}, {"type": "image", "source": {}}], faces))
    monkeypatch.setattr(vision, "instants", lambda a, b, every, most: [90.0, 92.0, 94.0])
    fake = _FakeClient()
    monkeypatch.setattr(vision, "client", lambda: fake)
    return conn, srcs, fake, tmp_path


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
    monkeypatch.setenv("GREFIER_NO_CALLS", "1")
    assert vision.look(conn, root, "moment-0001", srcs, 0, 10) is None
    monkeypatch.delenv("GREFIER_NO_CALLS")
    monkeypatch.setenv("GREFIER_VISION", "0")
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
