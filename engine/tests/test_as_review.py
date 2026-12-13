"""Review AS (Codex), the regression on the demo preset: the desk mix of a preset
(a sound file marked `sync_reference`) must be the clips' sound. Fast tests on small
generated recordings started through the evening's own startup path; no API."""
from __future__ import annotations

import json
import time

import pytest

from engine.capture import sound
from engine.core import db
from engine.tests.test_as import SECONDS, _evening, _fast_capture, _journal, _recording  # noqa: F401


def _moment(ev, a=2.0, peak=6.0, b=10.0):
    m = {"id": "moment-0001", "kind": "song_peak", "start_t": a, "peak_t": peak, "end_t": b,
         "status": "detected", "score": 1.0}
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                        (m["id"], 1, 1, json.dumps(m)))
    return m


def _started(tmp_path, specs):
    """An evening whose sources go through Evening._start_sources (the startup path a
    preset takes: probe, media kind, capture command), captured fast and indexed."""
    from engine.capture.evening import Evening
    ev = Evening(tmp_path / "ev")
    with db.write(ev.conn):
        db.set_meta(ev.conn, "preset", {"name": "test", "sources": specs})
        db.set_meta(ev.conn, "started_epoch", time.time() - SECONDS)
    ev._start_sources(specs, 64.0, 0.0)
    t_end = time.monotonic() + 30
    while ev.running_pids() and time.monotonic() < t_end:
        ev.index_once()
        time.sleep(0.1)
    ev.index_once()
    ev.index_once()
    with db.write(ev.conn):
        db.set_meta(ev.conn, "stopped_epoch", time.time())
    return ev


@pytest.mark.parametrize("suffix,marked", [(".m4a", {}), (".mka", {"sync_reference": True})])
def test_a_preset_sound_file_gives_the_clips_sound_from_the_startup_path(tmp_path, monkeypatch,
                                                                         suffix, marked):
    """No. 1: the sound file of a preset (a desk mix) is stored as sound-only, the
    selector sees it, the clip takes it, and GET /api/sound says `input`. A source
    marked `sync_reference` with no picture is the sound input even when its suffix
    marks nothing (.mka)."""
    cam = _recording(tmp_path / "cam1.mp4", seed=1)
    mix = _recording(tmp_path / f"mix{suffix}", seed=1, video=False) if suffix == ".m4a" else None
    if mix is None:
        from engine.tests.test_as import _ff
        mix = tmp_path / f"mix{suffix}"
        _ff("-f", "lavfi", "-i", f"anoisesrc=color=pink:seed=1:sample_rate=48000:amplitude=0.5:"
                                 f"duration={SECONDS}", "-af", "volume=0.25", "-c:a", "aac", str(mix))
    specs = [{"id": "cam1", "name": "Camera 1", "uri": str(cam), "angle": "wide"},
             {"id": "mix", "name": "Mixul", "uri": str(mix), **marked}]
    if not marked:
        specs[1]["sync_reference"] = True
    ev = _started(tmp_path, specs)
    media = {r["id"]: r["media"] for r in ev.conn.execute("SELECT id, media FROM sources")}
    assert media == {"cam1": "av", "mix": "a"}
    _moment(ev)
    monkeypatch.setenv("GREFFIER_PEOPLE", "0")
    from engine.edit import data
    ed = data.make_edit(ev, "moment-0001")
    assert ed.audio_source_id == "mix"
    assert sound.current(ev.conn)["kind"] == "input"
    monkeypatch.setenv("GREFFIER_DATA", str(ev.root))
    monkeypatch.setenv("GREFFIER_UPLOAD_PROCESS", "0")
    from fastapi.testclient import TestClient
    from engine.server.app import create_app
    got = TestClient(create_app("live")).get("/api/sound").json()
    assert got["source_id"] == "mix" and got["kind"] == "input"


def test_the_first_edit_measures_every_camera_through_make_edit(tmp_path, monkeypatch):
    """No. 2: on the first automatic edit the archive shift of the cameras is not
    cached yet; measuring it inside the edit's read snapshot used to fail silently
    and leave those cameras out. Through make_edit, with the real measurement."""
    ev = _evening(tmp_path, {"cam1": {"seed": 1}, "cam2": {"seed": 2},
                             "cam3": {"seed": 3, "clip": 30.0}})
    with db.write(ev.conn):
        db.set_meta(ev.conn, "archive_shift", None)
        for src in ev.sources():  # separate cameras with a known angle (a picture to plan on)
            ev.save_source(src.model_copy(update={"angle": "wide"}))
    _moment(ev)
    monkeypatch.setenv("GREFFIER_PEOPLE", "0")
    from engine.edit import data
    ed = data.make_edit(ev, "moment-0001")
    choice = db.get_meta(ev.conn, "sound_choice")
    assert set(choice["measures"]) == {"cam1", "cam2", "cam3"}, choice
    assert ed.audio_source_id != "cam3"  # the clipped one loses
    assert set(db.get_meta(ev.conn, "archive_shift") or {}) >= {"cam1", "cam2", "cam3"}


def test_the_shift_is_cached_from_inside_a_read_snapshot(tmp_path):
    from engine.render.shift import archive_shift
    ev = _evening(tmp_path, {"cam1": {"seed": 1}})
    with db.write(ev.conn):
        db.set_meta(ev.conn, "archive_shift", None)
    src = ev.source("cam1")
    with db.snapshot(ev.conn):
        d = archive_shift(ev.conn, ev.root, src)
    assert (db.get_meta(ev.conn, "archive_shift") or {}).get("cam1") == d


def test_the_sound_is_chosen_on_the_clip_not_on_the_moment(tmp_path):
    """No. 3: a sound input that covers the final clip but not the whole moment."""
    ev = _evening(tmp_path, {"cam1": {"seed": 1}})
    from engine.tests.test_as import _add
    _add(ev, "mix", _recording(tmp_path / "late.m4a", seed=1, video=False), offset=4.0)
    with db.write(ev.conn):
        ev.conn.execute("UPDATE sources SET sync_reference=0 WHERE id='mix'")
    # the mix covers 4-16 s: not the moment 1-11, but the clip 5-11
    assert sound.choose(ev, 1.0, 11.0, "cam1", record=False) != "mix"
    from engine.core import contract as c
    from engine.edit import data
    _moment(ev, 1.0, 6.0, 11.0)
    ed = c.Edit(id="edit-0001", moment_id="moment-0001", profile_id="label", tempo_bpm=None,
                clip_start_t=5.0, clip_end_t=11.0, audio_source_id="cam1",
                cuts=[c.Cut(start_t=5.0, end_t=11.0, source_id="cam1", angle="wide", beats=6,
                            visibility=0.9)])
    assert data.final_sound(ev, ed).audio_source_id == "mix"
    assert any("intrarea de sunet" in t for t in _journal(ev))
