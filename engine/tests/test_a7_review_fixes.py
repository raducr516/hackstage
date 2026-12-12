"""Review fixes taken at the start of block A7 (reviews/a5.md 1, 2, 4).
Each test fails on the code of tag a6."""
from __future__ import annotations

import os
import time

import pytest

from engine.capture.evening import Evening
from engine.tests.test_a3_review_fixes import preset_file

# ---------------------------------------------------------------- a5 nr. 1


def _foreign(tmp_path, name: str):
    root = tmp_path / "al-omului"
    (root / name).mkdir(parents=True)
    (root / name / "poza.jpg").write_bytes(b"a omului")
    return root


@pytest.mark.parametrize("name", ["sources", "shots", "clips"])
def test_two_starts_in_a_row_leave_an_unmarked_folder_untouched(tmp_path, name):
    """The first start used to make a Greffier database there, so the second one
    adopted the folder and wiped it. Ownership is decided before anything is
    written: both starts refuse, and nothing of ours appears in the folder."""
    root = _foreign(tmp_path, name)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="nu e un dosar de date Greffier"):
            Evening(root).start(preset_file(tmp_path))
    assert (root / name / "poza.jpg").read_bytes() == b"a omului"
    assert sorted(x.name for x in root.iterdir()) == [name]


def test_two_server_starts_leave_an_unmarked_folder_untouched(tmp_path, monkeypatch):
    """The live server sweeps `clips/.tmp-*` when it starts: on a folder that is
    not ours it must refuse before the sweep, on every start."""
    from engine.server.app import create_app
    root = _foreign(tmp_path, "clips")
    tmp = root / "clips" / ".tmp-vacanta"
    tmp.mkdir()
    (tmp / "film.mp4").write_bytes(b"a omului")
    old = time.time() - 3600
    os.utime(tmp, (old, old))
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    for _ in range(2):
        with pytest.raises(RuntimeError, match="nu e un dosar de date Greffier"):
            create_app("live")
    assert (tmp / "film.mp4").read_bytes() == b"a omului"
    assert sorted(x.name for x in root.iterdir()) == ["clips"]


def test_a_protected_folder_gets_no_database(tmp_path, monkeypatch):
    from engine.capture import evening as evening_mod
    footage = tmp_path / "hackstage-date"
    footage.mkdir()
    monkeypatch.setattr(evening_mod, "FOOTAGE_ROOT", footage)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="filmări"):
            Evening(footage / "seara")
    assert not (footage / "seara").exists()


# ---------------------------------------------------------------- a5 nr. 4


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_an_unreadable_sound_segment_is_skipped_and_noted(tmp_path, damage):
    """One indexed WAV that cannot be read used to stop the sound analysis for
    good, and the end of the capture then dropped every segment after it."""
    import json

    import numpy as np

    from engine.capture import indexer
    from engine.capture.evening import make_source
    from engine.signals.live import AudioWatcher
    from engine.sync import core
    from engine.tests.test_sync import write_audio_track

    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "mix", "uri": "mix.wav", "offset_s": 0.0})
    src.capture_state, src.sync_reference, src.sync_state = "running", True, "locked"
    ev.save_source(src, media="audio")
    rng = np.random.default_rng(3)
    sound = (0.1 * rng.standard_normal(40 * core.SR)).astype(np.float32)
    write_audio_track(ev.root, "mix", sound)
    bad = ev.root / "sources" / "mix" / "audio" / "000005.wav"
    if damage == "missing":
        bad.unlink()
    else:
        bad.write_bytes(b"nu e wav")
    indexer.index_source(ev.conn, ev.root, "mix", 0.0, final=True)
    w = AudioWatcher(ev, None, None, use_models=False)
    for _ in range(10):
        w.step()
    src.capture_state = "ended"
    ev.save_source(src, media="audio")
    for _ in range(5):
        w.step()
    assert w.done
    lines = [json.loads(r["data"]) for r in ev.conn.execute("SELECT data FROM journal")]
    gap = [x for x in lines if "segmentul 5" in x["text"]]
    assert len(gap) == 1 and gap[0]["kind"] == "system", lines
    ends = [r["source_t0"] + r["dt"] * len(json.loads(r["data"])["level"])
            for r in ev.conn.execute("SELECT source_t0, dt, data FROM signal_chunks "
                                     "WHERE source_id='mix'") if "level" in json.loads(r["data"])]
    assert max(ends) >= 38.0, ends


# ---------------------------------------------------------------- a5 nr. 2


def test_a_locked_source_that_switches_to_unrelated_sound_is_lost(tmp_path):
    """Locked at +1,37 s, then at 100 s the camera's sound becomes another song.
    Old sound that still matches used to reset the count of low measurements
    (the search through 600 s of history), so the source never became lost.
    After the loss it must not lock again on that old sound either."""
    import json

    import numpy as np

    from engine.sync import core
    from engine.tests import music
    from engine.tests.test_sync import run_evening, two_source_evening

    song = music.wav("sync-a-240s.wav", 240, seed=1)
    ref = music.analysis_sound(music.encode(song, "sync-a-192k.m4a",
                                            ["-c:a", "aac", "-b:a", "192k"]))
    copy = music.analysis_sound(music.encode(song, "sync-a-shift+1.37-64k.m4a",
                                             ["-ss", "1.37", "-c:a", "aac", "-b:a", "64k"]))
    other = music.analysis_sound(music.encode(music.wav("sync-b-240s.wav", 240, seed=2),
                                              "sync-b-128k.m4a", ["-c:a", "aac", "-b:a", "128k"]))
    cut = 100 * core.SR
    cam = np.concatenate([copy[:cut], other[cut:len(copy)]])
    ev = two_source_evening(tmp_path, ref, cam)
    states = []
    w = None
    for until in (60, 200):
        w = run_evening(ev, ref, cam, until) if w is None else _go_on(w, ev, ref, cam, 70, until)
        states.append(ev.source("cam2").sync_state)
    assert states[0] == "locked", states
    src = ev.source("cam2")
    assert src.sync_state == "lost" and abs(src.offset_s - 1.37) <= 0.020, src
    lines = [json.loads(r["data"])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    lost = [x for x in lines if "pierdut" in x]
    assert len(lost) == 1 and not [x for x in lines[lines.index(lost[0]):] if "prins" in x], lines


def _go_on(w, ev, ref, cam, start_s, until_s, step_s=10.0):
    from engine.capture import indexer
    from engine.tests.test_sync import write_audio_track
    t = start_s
    while t <= until_s:
        write_audio_track(ev.root, "mix", ref, t)
        write_audio_track(ev.root, "cam2", cam, t)
        for sid in ("mix", "cam2"):
            indexer.index_source(ev.conn, ev.root, sid, ev.source(sid).offset_s, final=True)
        w.step(now_t=t)
        t += step_s
    return w
