"""Card A13: supervisor, playlist, figures, and the backlog rows taken in A13."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from engine.capture.evening import Evening
from engine.core import db
from engine.queue import store


def _sleeper(seconds: float) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({seconds})"])


# ---------------------------------------------------------------- backlog A3 nr. 3


def test_a_new_evening_waits_for_the_clip_being_rendered(tmp_path, monkeypatch):
    """A new evening used to move the render's temporary folder away and empty the
    tables while the clip was being made; now it waits for that render."""
    monkeypatch.setenv("GREFFIER_RENDER_WAIT_S", "5")
    ev = Evening(tmp_path / "ev")
    worker = _sleeper(1.0)
    tmp = store.clips_dir(ev.root) / (store.TMP_PREFIX + "clip-0001")
    tmp.mkdir(parents=True)
    store.write_pid(tmp / "worker.pid", worker.pid)
    assert store.claim_render(ev.conn, "clip-0001", worker.pid) is None
    t0 = time.time()
    ev.reset()
    took = time.time() - t0
    worker.wait()
    assert took >= 0.8  # it waited for the worker
    assert not db.get_meta(ev.conn, "closing")


def test_a_new_evening_is_refused_while_a_render_does_not_end(tmp_path, monkeypatch):
    monkeypatch.setenv("GREFFIER_RENDER_WAIT_S", "0.5")
    ev = Evening(tmp_path / "ev")
    worker = _sleeper(30)
    try:
        tmp = store.clips_dir(ev.root) / (store.TMP_PREFIX + "clip-0002")
        tmp.mkdir(parents=True)
        store.write_pid(tmp / "worker.pid", worker.pid)
        with pytest.raises(RuntimeError, match="randează"):
            ev.reset()
        assert tmp.is_dir()  # nothing moved or deleted
        assert not db.get_meta(ev.conn, "closing")
    finally:
        worker.kill()
        worker.wait()


def test_no_render_starts_while_an_evening_closes(tmp_path):
    ev = Evening(tmp_path / "ev")
    db.set_meta(ev.conn, "closing", True)
    assert store.claim_render(ev.conn, "clip-0003", os.getpid()) is not None
    db.set_meta(ev.conn, "closing", False)
    assert store.claim_render(ev.conn, "clip-0003", os.getpid()) is None


# ---------------------------------------------------------------- backlog A8 nr. 3


def test_a_render_that_cannot_start_frees_the_slot(tmp_path, monkeypatch):
    """If the render process of a request cannot start (no log, no process), the
    server used to keep the render slot and block every later render."""
    from fastapi.testclient import TestClient

    from engine.server import live as live_mod
    from engine.server.app import create_app
    from engine.tests.test_a10 import _clip
    ev, _ = _clip(tmp_path, monkeypatch)
    store.update_clip(ev.conn, store.get_clip(ev.conn, "clip-0001").model_copy(
        update={"moment_id": "moment-0001", "edit_id": "edit-0001"}))
    db.set_meta(ev.conn, "started_at", "2026-12-12T23:00:00+02:00")
    cl = TestClient(create_app("live"))

    def boom(*a, **k):
        raise OSError("nu pornește")
    monkeypatch.setattr(live_mod.subprocess, "Popen", boom)
    r = cl.post("/api/clips/clip-0001/profile", json={"profile_id": "ugc"})
    assert r.status_code == 500, r.text
    assert store.render_busy(ev.conn) is None
    assert store.claim_render(ev.conn, "clip-0099", os.getpid()) is None  # the slot is free


# ---------------------------------------------------------------- backlog AW nr. 5


def _frame(i, **over):
    from engine.judge.backend import BOOL_KEYS
    it = {"frame": i, "shows": "face", **{k: False for k in BOOL_KEYS}}
    it.update(over)
    return it


@pytest.mark.parametrize("frames", [
    [_frame(1), _frame(1), _frame(2)],           # the same frame twice
    [_frame(1), _frame(2), _frame(3)],           # a frame that was not sent
    [_frame(True), _frame(2)],                   # a bool is not an index
    [_frame(1, person="false"), _frame(2)],      # a string is not a yes/no
    [_frame(1, shows="dance"), _frame(2)],       # a value outside the list
    [_frame(1), "cadrul 2"],                     # an item that is not an object
])
def test_the_judges_answer_is_checked_exactly(frames):
    from engine.judge.backend import BackendError, normalise
    with pytest.raises(BackendError):
        normalise({"frames": frames}, 2)


def test_a_well_formed_judges_answer_passes():
    from engine.judge.backend import normalise
    out = normalise({"frames": [_frame(2, person=True), _frame(1)]}, 2)
    assert [a["person"] for a in out] == [False, True]


def _view(cam, i, **over):
    v = {"camera": cam, "i": i, "shows": "face", "who": [], "face_visible": False,
         "face_whole": False, "crops": []}
    v.update(over)
    return v


def _vision_answer(views, states=()):
    return {"performers": [{"id": "A", "ref_face": 1, "looks": "cămașă albă"}],
            "states": list(states), "views": views}


@pytest.mark.parametrize("views,states", [
    ([_view("cam1", 0), _view("cam1", 0), _view("cam2", 0)], []),        # one view twice
    ([_view("cam1", 0), _view("cam2", 0), _view("cam9", 0)], []),        # a camera not asked
    ([_view("cam1", 0)], []),                                            # a sent frame not covered
    ([_view("cam1", 0), _view("cam2", False)], []),                      # a bool instant
    ([_view("cam1", 0), _view("cam2", 0)],
     [{"i": 0, "performer": "A", "state": "singing"}] * 2),              # one state twice
])
def test_the_cameras_answer_is_checked_exactly(views, states):
    from engine.edit.vision import KINDS, STATES, VisionError, check
    assert "face" in KINDS and "singing" in STATES
    with pytest.raises(VisionError):
        check(_vision_answer(views, states), ["cam1", "cam2"], [0], sent={"cam1": {0: []}, "cam2": {0: []}})


def test_a_well_formed_cameras_answer_passes():
    from engine.edit.vision import check
    got = check(_vision_answer([_view("cam1", 0), _view("cam2", 0)],
                               [{"i": 0, "performer": "A", "state": "singing"}]),
                ["cam1", "cam2"], [0], sent={"cam1": {0: []}, "cam2": {0: []}})
    assert len(got["views"]) == 2


# ---------------------------------------------------------------- backlog AQ nr. 2

from engine.tests.test_a9t import seeing  # noqa: E402,F401  the fixture


def test_no_second_full_batch_after_every_chunk_failed(seeing, monkeypatch):
    """When every chunk of a moment failed, the reservation used to be deleted, so
    planning again sent a whole new batch for the same moment."""
    from engine.edit import vision
    conn, srcs, fake, root = seeing
    inner, calls = fake._create, [0]

    def broken(**req):
        calls[0] += 1
        r = inner(**req)
        r.content[0].text = json.dumps({"performers": [], "states": [], "views": "nimic"})
        return r
    fake.beta.messages.create = broken
    assert vision.look(conn, root, "moment-0007", srcs, 89.0, 95.0) is None
    first = calls[0]
    assert first >= 1
    assert vision.look(conn, root, "moment-0007", srcs, 89.0, 95.0) is None
    assert calls[0] == first  # the local measure decides; no new request
    assert vision.stored(conn, "moment-0007") is None


# ---------------------------------------------------------------- backlog AF nr. 1


def test_a_text_render_still_running_survives_a_server_restart(tmp_path, monkeypatch):
    """A server restart used to mark as failed the text layer of a worker that was
    still running; only a job proven abandoned is recovered now."""
    from engine.tests.test_a10 import _clip
    ev, _ = _clip(tmp_path, monkeypatch)
    store.mark_text(ev.conn, "clip-0001", "rendering", rev=1)
    worker = _sleeper(30)
    try:
        store.set_text_job(ev.conn, "clip-0001", worker.pid)
        assert store.recover_text(ev.conn) == []
        assert store.get_clip(ev.conn, "clip-0001").text_state == "rendering"
    finally:
        worker.kill()
        worker.wait()
    assert store.recover_text(ev.conn) == ["clip-0001"]
    assert store.get_clip(ev.conn, "clip-0001").text_state == "failed"


# ---------------------------------------------------------------- the supervisor


def _journal(ev):
    return [json.loads(r["data"])["text"] for r in ev.conn.execute("SELECT data FROM journal")]


def test_a_killed_worker_is_restarted_once_with_one_journal_line(tmp_path, monkeypatch):
    import signal as sig

    from engine.core import heartbeat as hb
    from engine.core import supervisor as sv
    monkeypatch.setattr(sv, "worker_args", lambda name: [sys.executable, "-c", "import time; time.sleep(30)"])
    monkeypatch.setattr(sv, "MIN_GAP_S", 0.0)
    ev = Evening(tmp_path / "ev")
    sup = sv.Supervisor(ev, ["brain"])
    sup.start_missing()
    first = ev.worker_pid("brain")
    assert first and sup.check() == []
    os.killpg(first, sig.SIGKILL)
    deadline = time.time() + 5
    while ev.worker_pid("brain") and time.time() < deadline:
        time.sleep(0.05)
    t0 = time.time()
    got = sup.check()
    assert len(got) == 1 and got[0][0] == "brain" and time.time() - t0 < 2
    second = ev.worker_pid("brain")
    assert second and second != first
    assert sum("„creierul” s-a oprit și a fost repornit" in x for x in _journal(ev)) == 1
    assert hb.rows(ev.conn)["brain"]["restarts"] == 1
    # a worker that finished its work on its own is left alone
    os.killpg(second, sig.SIGKILL)
    while ev.worker_pid("brain") and time.time() < deadline + 5:
        time.sleep(0.05)
    hb.done(ev.conn, "brain")
    assert sup.check() == []
    sup.stopping = False


def test_a_stuck_worker_is_killed_and_restarted(tmp_path, monkeypatch):
    from engine.core import heartbeat as hb
    from engine.core import supervisor as sv
    monkeypatch.setattr(sv, "worker_args", lambda name: [sys.executable, "-c", "import time; time.sleep(30)"])
    monkeypatch.setattr(sv, "MIN_GAP_S", 0.0)
    monkeypatch.setattr(sv, "STUCK_S", 0.5)
    ev = Evening(tmp_path / "ev")
    sup = sv.Supervisor(ev, ["render"])
    sup.start_missing()
    first = ev.worker_pid("render")
    time.sleep(0.7)  # no beat from its loop
    sup.check()  # killed
    deadline = time.time() + 5
    while ev.worker_pid("render") == first and time.time() < deadline:
        time.sleep(0.05)
    got = sup.check()
    assert got and ev.worker_pid("render") not in (None, first)
    assert any("nu a mai dat semn" in x for x in _journal(ev))
    os.killpg(ev.worker_pid("render"), 9)
    assert hb.rows(ev.conn)["render"]["restarts"] == 1


def test_reduction_steps_go_on_in_order_and_come_off(tmp_path):
    from engine.core import heartbeat as hb
    from engine.core import supervisor as sv
    ev = Evening(tmp_path / "ev")
    sup = sv.Supervisor(ev, [])

    def lag(v):
        with db.write(ev.conn):
            ev.conn.execute("INSERT OR REPLACE INTO heartbeats(name, pid, state, beat_epoch, lag_s) "
                            "VALUES ('shots', 1, 'running', ?, ?)", (time.time(), v))
    lag(12.0)
    assert sup.reduce(now=100.0) is None          # not yet held for 5 s
    assert sup.reduce(now=106.0) == 1
    assert sup.reduce(now=112.0) is None          # 20 s between two changes
    assert sup.reduce(now=127.0) == 2
    assert sup.reduce(now=160.0) is None          # never past the last step
    lag(1.0)
    assert sup.reduce(now=161.0) is None
    assert sup.reduce(now=222.0) == 1
    assert hb.reduction_level(ev.conn) == 1
    lines = _journal(ev)
    assert any("un cadru la două secunde" in x for x in lines)
    assert any("recunoașterea vorbirii se oprește" in x for x in lines)
    assert any("prins din urmă" in x for x in lines)


# ---------------------------------------------------------------- playlist and figures


def test_a_playlist_preset_names_presets_and_ids_stay_unique():
    from engine.capture.evening import item_path, item_specs, load_preset
    pl = load_preset(item_path("presets/proba-lunga.json"))
    assert pl["repeat"] and pl["min_length_s"] >= 3720
    items = [load_preset(item_path(p)) for p in pl["playlist"]]
    ids = [s["id"] for k, it in enumerate(items * 2, start=1) for s in item_specs(it, k)]
    assert len(ids) == len(set(ids))


def test_a_playlist_is_not_over_between_two_recordings(tmp_path):
    from engine.capture.evening import capture_over, make_source, playlist_pending
    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "p1-mix", "uri": "mix.wav"})
    src.capture_state = "ended"
    ev.save_source(src, media="audio")
    db.set_meta(ev.conn, "playlist", {"done": False})
    assert playlist_pending(ev.conn) and not capture_over(ev.conn, ev.sources())
    db.set_meta(ev.conn, "playlist", {"done": True})
    assert capture_over(ev.conn, ev.sources())


def test_figures_count_lost_capture_and_missing_segments(tmp_path):
    from engine.core.figures import capture_losses, compute
    ev = Evening(tmp_path / "ev")
    rows = [("cam1", "archive", 0, 0.0, 2.0), ("cam1", "archive", 1, 2.0, 4.0),
            ("cam1", "archive", 3, 6.5, 8.0), ("cam1", "proxy", 0, 0.0, 1.0)]
    for sid, track, idx, a, b in rows:
        ev.conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, start_t, "
                        "end_t, file) VALUES (?,?,?,?,?,?,?,?)", (sid, track, idx, a, b, a, b, "x"))
    assert capture_losses(ev.conn) == (2.5, 1)
    f = compute(ev.conn)
    assert f["missing_segments"] == 1 and f["clips"] == 0 and f["clips_per_hour"] is None


def test_the_sound_analysis_jumps_to_the_present_when_far_behind(tmp_path, monkeypatch):
    """Segment ends do not fall on whole seconds (92.0096 s): the jump must still find
    the segment to resume from."""
    from engine.capture.evening import make_source
    from engine.signals.live import AudioWatcher
    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "mix", "uri": "mix.wav", "offset_s": 0.0})
    src.capture_state, src.sync_reference, src.sync_state = "running", True, "locked"
    ev.save_source(src, media="audio")
    for i in range(47):
        a = 2.0 * i + 0.0096
        ev.conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, start_t, "
                        "end_t, file) VALUES ('mix','audio',?,?,?,?,?,'x')", (i, a, a + 2.0, a, a + 2.0))
    monkeypatch.setattr(ev, "now_t", lambda: 200.0)
    w = AudioWatcher(ev, None, None, use_models=False)
    w.analyzer, w.ref_id, w.next_idx = object(), "mix", 10
    assert w._catch_up(ev.source("mix")) is True and w.next_idx == 46
    assert any("Analiza sunetului rămăsese" in x for x in _journal(ev))
