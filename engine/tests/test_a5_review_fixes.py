"""Review fixes taken at the start of block A5 (reviews/a3.md 4, 1, 5;
reviews/a4.md 1 and 3). Each test fails on the code of tag a4."""
from __future__ import annotations

import json

import pytest

from engine.capture import indexer
from engine.capture.evening import Evening
from engine.sync import core
from engine.sync.live import SyncWatcher
from engine.tests import music
from engine.tests.test_sync import two_source_evening, write_audio_track

# ---------------------------------------------------------------- a3 nr. 4

SONG_S = 330


@pytest.fixture(scope="module")
def long_song():
    return music.wav("sync-d-330s.wav", SONG_S, seed=7)


@pytest.fixture(scope="module")
def long_ref(long_song):
    return music.analysis_sound(music.encode(long_song, "sync-d-192k.m4a",
                                             ["-c:a", "aac", "-b:a", "192k"]))


def ahead_copy(song, ahead_s: float):
    """A camera started `ahead_s` seconds further into the song than the mix:
    its offset is +ahead_s, and its live edge sounds what the mix plays later."""
    return music.analysis_sound(music.encode(song, f"sync-d-ahead{ahead_s:.0f}-64k.m4a",
                                             ["-ss", f"{ahead_s}", "-c:a", "aac", "-b:a", "64k"]))


def lock_time(tmp_path, ref, cam, until_s: float, step_s: float = 10.0):
    """Both captured from show second 0, measured every 10 s: (show second of the
    lock or None, final source)."""
    ev = two_source_evening(tmp_path, ref, cam)
    w, t, locked_at = SyncWatcher(ev), step_s, None
    while t <= until_s:
        write_audio_track(ev.root, "mix", ref, t)
        write_audio_track(ev.root, "cam2", cam, t)
        for sid in ("mix", "cam2"):
            indexer.index_source(ev.conn, ev.root, sid, ev.source(sid).offset_s, final=True)
        w.step(now_t=t)
        if locked_at is None and ev.source("cam2").sync_state == "locked":
            locked_at = t
        t += step_s
    return locked_at, ev.source("cam2")


@pytest.mark.parametrize("ahead_s, until_s", [(15, 80), (60, 130)])
def test_a_source_ahead_of_the_reference_locks(tmp_path, long_song, long_ref, ahead_s, until_s):
    locked_at, src = lock_time(tmp_path, long_ref, ahead_copy(long_song, ahead_s), until_s)
    assert locked_at is not None, src
    assert abs(src.offset_s - ahead_s) <= 0.020, src
    assert src.sync_confidence >= core.LOCK_CONFIDENCE


@pytest.mark.slow
def test_a_source_120_s_ahead_locks(tmp_path, long_song, long_ref):
    locked_at, src = lock_time(tmp_path, long_ref, ahead_copy(long_song, 120), 190)
    assert locked_at is not None and abs(src.offset_s - 120) <= 0.020, src


# ---------------------------------------------------------------- a3 nr. 1, a4 nr. 1


@pytest.mark.parametrize("name", ["sources", "shots", "clips"])
def test_new_evening_refuses_an_unmarked_folder_holding_only_one_of_our_names(tmp_path, name):
    """Every path that deletes or moves at the start of an evening: `sources/`
    and `shots/` are wiped, `clips/` is moved to previous/."""
    from engine.tests.test_a3_review_fixes import preset_file
    root = tmp_path / "al-omului"
    (root / name).mkdir(parents=True)
    (root / name / "poza.jpg").write_bytes(b"a omului")
    with pytest.raises(RuntimeError, match="nu e un dosar de date Greffier"):
        Evening(root).start(preset_file(tmp_path))
    assert (root / name / "poza.jpg").read_bytes() == b"a omului"


def test_an_unmarked_folder_from_before_the_marker_is_adopted(tmp_path):
    """A data directory made before A3 (our database, our names, no marker)."""
    from engine.tests.test_a3_review_fixes import preset_file
    root = tmp_path / "evening"
    Evening(root).close()
    (root / ".greffier-data").unlink()
    (root / "sources" / "cam1").mkdir(parents=True)
    Evening(root).start(preset_file(tmp_path))
    assert not (root / "sources" / "cam1").exists() and (root / ".greffier-data").exists()


# ---------------------------------------------------------------- a3 nr. 5


def test_http_state_comes_from_one_snapshot(tmp_path, monkeypatch):
    """The sync process commits a new offset while GET /api/state is being read
    (after the sources, before the segments): the answer must not mix them."""
    from engine.capture.evening import Evening as Ev
    from engine.server import live
    from engine.tests.test_a3_review_fixes import _insert_segment, live_client

    client, root = live_client.__wrapped__(tmp_path, monkeypatch)
    _insert_segment(root, 0)
    original = live.LiveView.journal
    calls = {"n": 0}

    def journal_then_sync(self):
        out = original(self)
        calls["n"] += 1
        if calls["n"] == 1:
            Ev(root).set_sync("cam2", offset_s=60.0, state="locked")
        return out

    monkeypatch.setattr(live.LiveView, "journal", journal_then_sync)
    st = client.get("/api/state").json()
    off = {s["id"]: s["offset_s"] for s in st["sources"]}["cam2"]
    seg = st["segments"][0]
    assert calls["n"] == 1
    assert abs(seg["start_t"] - (0.0 + off)) < 1e-6, (off, seg)


# ---------------------------------------------------------------- a4 nr. 3


def test_a_scene_line_follows_its_source_when_the_offset_changes(tmp_path):
    """Noted at source second 10 before the sync, it reads at show second 70
    after a +60 s lock; a system line keeps its own time."""
    from engine.capture.evening import make_source
    from engine.journal import store as journal_store
    from engine.server.live import LiveView

    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "cam2", "uri": "x.mp4"})
    ev.save_source(src)
    journal_store.append(ev.conn, "scene", "Unghi nou: larg.", t=10.0, source_id="cam2",
                         source_t=10.0, angle="wide", confidence=0.8)
    ev.journal("Sursa a pornit.", "cam2")
    ev.set_sync("cam2", offset_s=60.0, state="locked")
    view = LiveView(tmp_path / "ev")
    scene, system = view.journal()
    assert scene.t == 70.0 and scene.source_t == 10.0, scene
    assert system.source_t is None and system.t < 5, system
