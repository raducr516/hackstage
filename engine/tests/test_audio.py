"""Block A5 "Gata când" on constructed sound (no footage needed): the hall peak
path, beats in windows against the whole file, "no rhythm", the drop, the
journal, and the live process through the database and the server.

The festival footage with an audience is not here yet, and the cinestudy
material has none (AST: cheering/applause/crowd <= 0.001 on all of it); a
synthesized applause is not recognised by AST either. So the hall test feeds a
stand-in classifier that reports cheering over a known stretch; everything
after the classifier (usual level from the past only, deviations, journal,
latency) is the real code.
"""
from __future__ import annotations

import time

import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

from engine.capture import indexer
from engine.capture.evening import Evening, make_source
from engine.signals import analyze as an
from engine.signals import models
from engine.tests import music
from engine.tests.test_sync import write_audio_track

SR = an.SR
needs_beats = pytest.mark.skipif(not models.beat_checkpoint().exists(),
                                 reason="ponderile beat_this nu sunt în cache")


@pytest.fixture(scope="module")
def song():
    return music.analysis_sound(music.encode(music.wav("audio-a-150s.wav", 150, seed=11),
                                             "audio-a-128k.m4a", ["-c:a", "aac", "-b:a", "128k"]))


class FakeAst:
    """Stands in for AST: music all along, cheering over [peak_from, peak_to)
    (by the end second of each 5 s window, which it counts itself)."""

    def __init__(self, peak_from: float, peak_to: float, first_end: float = an.AST_WINDOW_S,
                 music_off: tuple[float, float] | None = None, seed: int = 0):
        self.next_end, self.a, self.b, self.music_off = first_end, peak_from, peak_to, music_off
        self.rng = np.random.default_rng(seed)

    def __call__(self, windows):
        n = len(windows)
        ends = self.next_end + np.arange(n)
        self.next_end += n
        cheer = 0.002 + 0.002 * self.rng.random(n)
        # the window ending at e covers [e-5, e): it hears the hall from a + 1 s on
        cheer = np.where((ends >= self.a + 1) & (ends - an.AST_WINDOW_S < self.b), 0.6, cheer)
        mus = np.full(n, 0.6)
        if self.music_off:
            mus = np.where((ends > self.music_off[0] + 2) & (ends < self.music_off[1] + 3), 0.02, mus)
        return {"music": mus, "speech": np.full(n, 0.05), "cheer": cheer, "singing": np.full(n, 0.05)}


def run(x, classify=None, track_beats=None, piece_s=2.0, saved=None):
    a = an.AudioAnalyzer(classify, track_beats, saved=saved)
    ups = []
    step = int(piece_s * SR)
    for i in range(0, len(x), step):
        ups.append((min(i + step, len(x)) / SR, a.feed(i / SR, x[i:i + step])))
    ups.append((len(x) / SR, a.finish()))
    return a, ups


def slow_series(ups, name):
    t0 = next(u.slow_t0 for _, u in ups if u.slow_t0 is not None)
    return t0, np.array([v for _, u in ups for v in u.slow.get(name, [])], dtype=float)


# ---------------------------------------------------------------- the hall peak


def test_hall_peak_is_2_5_deviations_and_in_the_journal_within_6_s(song):
    peak = 120.0
    a, ups = run(song, FakeAst(peak, peak + 8))
    lines = [(ready, j) for ready, u in ups for j in u.journal if j["reason"] == "crowd"]
    assert len(lines) == 1, lines
    ready, line = lines[0]
    assert line["values"]["crowd_dev"] >= 2.5 and line["confidence"] >= 0.6, line
    assert peak <= line["t"] <= peak + 3, line
    # at real speed: the piece holding it is complete `ready` s into the sound,
    # the process looks every 0.5 s, plus its own work on that piece (measured)
    work = time.perf_counter()
    b = an.AudioAnalyzer(FakeAst(peak, peak + 8))
    for i in range(0, int(ready * SR), 2 * SR):
        work = time.perf_counter()
        b.feed(i / SR, song[i:i + 2 * SR])
    latency = ready - peak + 0.5 + (time.perf_counter() - work)
    assert latency <= 6.0, latency
    assert "Sala a urcat cu" in line["text"] and line["text"].startswith("2:0"), line


def test_usual_level_comes_only_from_the_past(song):
    """Two sounds equal up to second 100, different after: every deviation up
    to 100 s is the same."""
    _, ups1 = run(song, FakeAst(120, 128))
    _, ups2 = run(song, FakeAst(101, 140, seed=0))
    t0, d1 = slow_series(ups1, "crowd_dev")
    _, d2 = slow_series(ups2, "crowd_dev")
    upto = int(100 - t0)
    assert np.allclose(np.nan_to_num(d1[:upto]), np.nan_to_num(d2[:upto]))
    assert not np.allclose(np.nan_to_num(d1[upto + 5:upto + 30]), np.nan_to_num(d2[upto + 5:upto + 30]))


def test_first_90_s_use_the_saved_level_or_a_fixed_threshold_with_low_confidence(song):
    _, ups = run(song[:60 * SR], FakeAst(30, 36))
    (line,) = [j for _, u in ups for j in u.journal if j["reason"] == "crowd"]
    assert line["confidence"] <= 0.4 and "prag fix" in line["text"], line
    saved = {"crowd": {"median": 0.003, "spread": 0.001}}
    _, ups = run(song[:60 * SR], FakeAst(30, 36), saved=saved)
    (line,) = [j for _, u in ups for j in u.journal if j["reason"] == "crowd"]
    assert line["values"]["crowd_dev"] >= 2.5 and line["confidence"] >= 0.6, line


# ---------------------------------------------------------------- beats


@pytest.fixture(scope="module")
def tracker():
    return models.beats() if models.beat_checkpoint().exists() else None


@needs_beats
def test_beats_in_30_s_windows_match_the_whole_file(song, tracker):
    _, ups = run(song, FakeAst(999, 999), tracker)
    beats = np.array([t for _, u in ups for t, _ in u.beats])
    whole, _ = tracker(song)
    near = np.array([np.min(np.abs(whole - t)) for t in beats])
    assert len(beats) >= 0.9 * len(whole)
    assert (near <= 0.050).mean() >= 0.90, (near <= 0.050).mean()
    assert abs(an.tempo_of(beats) - 120.0) <= 1.0, an.tempo_of(beats)
    downs = [t for _, u in ups for t, d in u.beats if d]
    gaps = np.round(np.diff(downs) / 0.5)
    assert (gaps == 4).mean() >= 0.9, gaps  # the bar keeps counting across windows


@needs_beats
def test_a_stretch_without_music_is_marked_no_rhythm(song, tracker):
    x = song.copy()
    rng = np.random.default_rng(3)
    x[60 * SR:90 * SR] = 0.003 * rng.standard_normal(30 * SR)  # a pause: room tone only
    _, ups = run(x, FakeAst(999, 999, music_off=(60, 90)), tracker)
    wins = [w for _, u in ups for w in u.windows]
    quiet = [w for w in wins if not w["rhythm"]]
    assert quiet and all(w["start"] >= 52 and w["end"] <= 100 for w in quiet), wins
    covered = sum(min(w["end"], 90) - max(w["start"], 60) for w in quiet if w["end"] > 60)
    assert covered >= 15, wins
    beats = [t for _, u in ups for t, _ in u.beats]
    assert not [t for t in beats if 62 <= t <= 88]
    texts = [j["text"] for _, u in ups for j in u.journal]
    assert any("Fără ritm" in t for t in texts), texts


# ---------------------------------------------------------------- the drop


def test_drop_after_4_s_of_low_bass(song):
    x = song.copy()
    hp = butter(4, 250, btype="high", fs=SR, output="sos")
    x[100 * SR:106 * SR] = sosfiltfilt(hp, x[100 * SR:106 * SR]).astype(np.float32)
    _, ups = run(x, FakeAst(999, 999))
    drops = [t for _, u in ups for t in u.drops]
    assert len(drops) == 1 and 106 <= drops[0] <= 107, drops
    _, ups = run(song, FakeAst(999, 999))
    assert not [t for _, u in ups for t in u.drops]


# ---------------------------------------------------------------- live, through the database


def test_live_process_writes_signals_beats_journal_and_potential(tmp_path, song, tracker):
    from engine.server.live import LiveView
    from engine.signals.live import AudioWatcher

    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "mix", "uri": "mix.wav", "offset_s": 0.0})
    src.capture_state, src.sync_reference, src.sync_state = "running", True, "locked"
    ev.save_source(src, media="audio")
    w = AudioWatcher(ev, FakeAst(120, 128), tracker, use_models=False)
    for t in range(10, 151, 10):
        write_audio_track(ev.root, "mix", song, t)
        indexer.index_source(ev.conn, ev.root, "mix", 0.0, final=True)
        while w.step():
            pass
    src.capture_state = "ended"
    ev.save_source(src, media="audio")
    w.step()
    assert w.done
    st = LiveView(tmp_path / "ev").state()
    names = {(s.name, s.source_id) for s in st.signals.series}
    for n in ("level", "flux", "bass", "mid", "high", "music", "crowd", "crowd_dev"):
        assert (n, "mix") in names, n
    pot = next(s for s in st.signals.series if s.name == "potential")
    assert pot.source_id is None and pot.dt == 0.5 and len(pot.values) >= 2 * 140
    peak = pot.values[int((123 - pot.t0) / 0.5)]
    calm = np.median(pot.values)
    assert peak > calm + 0.3, (peak, calm)
    crowd = [j for j in st.journal if j.kind == "sound" and "Sala" in j.text]
    assert crowd and crowd[0].source_t is not None and crowd[0].source_id == "mix"
    if tracker is not None:
        (b,) = st.beats
        assert b.source_id == "mix" and abs(b.tempo_bpm - 120) <= 1 and len(b.beats) > 250
        assert b.downbeats and set(b.downbeats) <= set(b.beats)
