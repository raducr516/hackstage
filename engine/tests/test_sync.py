"""Block A3 "Gata când" on generated music (no footage needed).

The shifted copies follow the sign of the contract: a copy missing the first
1.37 s has offset +1.37; a copy with 2.5 s of silence in front has -2.50.
"""
from __future__ import annotations

import json

import numpy as np
import pytest
import soundfile as sf

from engine.capture import indexer
from engine.capture.evening import Evening, make_source
from engine.sync import core
from engine.sync.live import ALIGN_FOUND, SyncWatcher, align_file, align_samples
from engine.tests import music


@pytest.fixture(scope="module")
def song_a():
    return music.wav("sync-a-240s.wav", 240, seed=1)


@pytest.fixture(scope="module")
def ref_a(song_a):
    return music.analysis_sound(music.encode(song_a, "sync-a-192k.m4a",
                                             ["-c:a", "aac", "-b:a", "192k"]))


@pytest.mark.parametrize("shift, args", [
    (+1.37, ["-ss", "1.37", "-c:a", "aac", "-b:a", "64k"]),
    (-2.50, ["-af", "adelay=2500:all=1", "-c:a", "aac", "-b:a", "64k"]),
])
def test_shifted_recoded_copy_is_found_within_20_ms(song_a, ref_a, shift, args):
    copy = music.analysis_sound(music.encode(song_a, f"sync-a-shift{shift:+.2f}-64k.m4a", args))
    m = core.offset_between(ref_a, copy)
    assert m is not None and m.confidence >= core.LOCK_CONFIDENCE, m
    assert abs(m.lag_s - shift) <= 0.020, m


def crowd_noise(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    pink = np.cumsum(white) * 0.02  # a red tilt, like a hall
    pink -= np.convolve(pink, np.ones(1600) / 1600, mode="same")
    x = white + pink
    return (x / np.std(x)).astype(np.float32)


def test_with_noise_on_top_error_stays_under_40_ms(song_a, ref_a):
    copy = music.analysis_sound(music.encode(song_a, "sync-a-shift+1.37-64k.m4a",
                                             ["-ss", "1.37", "-c:a", "aac", "-b:a", "64k"]))
    noisy = copy + np.std(copy) * crowd_noise(len(copy), 5)  # SNR 0 dB
    m = core.offset_between(ref_a, noisy)
    assert m is not None and abs(m.lag_s - 1.37) < 0.040, m


def test_20_s_extract_from_minute_7_is_found_at_420_s():
    long = music.wav("sync-c-540s.wav", 540, seed=3)
    ref = music.analysis_sound(music.encode(long, "sync-c-192k.m4a", ["-c:a", "aac", "-b:a", "192k"]))
    clip = music.analysis_sound(music.encode(long, "sync-c-420-20s-96k.m4a",
                                             ["-ss", "420", "-t", "20", "-c:a", "aac", "-b:a", "96k"]))
    out = align_samples(clip, ref, ref_t0_show=0.0)
    assert abs(out["start_t"] - 420.0) <= 0.05, out
    assert out["found"] and out["confidence"] >= ALIGN_FOUND, out
    assert abs(out["end_t"] - 440.0) <= 0.1


def test_unrelated_recordings_give_low_confidence(ref_a):
    other = music.analysis_sound(music.encode(music.wav("sync-b-240s.wav", 240, seed=2),
                                              "sync-b-128k.m4a", ["-c:a", "aac", "-b:a", "128k"]))
    m = core.offset_between(ref_a, other)
    assert m.confidence < core.LOST_CONFIDENCE, m
    # and a 30 s window searched inside the other song, as during the evening
    win = core.match(core.onset_envelope(ref_a), core.onset_envelope(other[60 * core.SR:90 * core.SR]),
                     inside=True)
    assert win.confidence < core.LOST_CONFIDENCE, win


# ---- the evening: sources indexed in pieces, measured every 10 s


def write_audio_track(root, source_id: str, sound: np.ndarray, upto_s: float | None = None) -> None:
    """2 s WAV pieces and their list, as the capture writes them."""
    d = root / "sources" / source_id / "audio"
    d.mkdir(parents=True, exist_ok=True)
    seg = 2 * core.SR
    n = len(sound) if upto_s is None else min(len(sound), int(upto_s * core.SR))
    lines = []
    for i in range(0, n // seg):
        name = f"{i:06d}.wav"
        if not (d / name).exists():
            sf.write(str(d / name), sound[i * seg:(i + 1) * seg], core.SR, subtype="PCM_16")
        lines.append(f"{name},{i * 2.0},{i * 2.0 + 2.0}")
    (d / "list.csv").write_text("\n".join(lines) + "\n")


def two_source_evening(tmp_path, ref_sound, other_sound):
    ev = Evening(tmp_path / "ev")
    for sid, is_ref in (("mix", True), ("cam2", False)):
        src = make_source({"id": sid, "uri": f"{sid}.wav"})
        src.capture_state = "running"
        if is_ref:
            src.sync_reference, src.sync_state = True, "locked"
        ev.save_source(src, media="audio")
    return ev


def run_evening(ev, ref_sound, other_sound, until_s: float, step_s: float = 10.0):
    w = SyncWatcher(ev)
    t = step_s
    while t <= until_s:
        write_audio_track(ev.root, "mix", ref_sound, t)
        write_audio_track(ev.root, "cam2", other_sound, t)
        for sid in ("mix", "cam2"):
            indexer.index_source(ev.conn, ev.root, sid, ev.source(sid).offset_s, final=True)
        w.step(now_t=t)
        t += step_s
    return w


def test_evening_locks_with_the_right_sign_and_moves_segments(tmp_path, song_a, ref_a):
    copy = music.analysis_sound(music.encode(song_a, "sync-a-shift+1.37-64k.m4a",
                                             ["-ss", "1.37", "-c:a", "aac", "-b:a", "64k"]))
    ev = two_source_evening(tmp_path, ref_a, copy)
    run_evening(ev, ref_a, copy, 60)
    src = ev.source("cam2")
    assert src.sync_state == "locked" and abs(src.offset_s - 1.37) <= 0.020, src
    assert src.sync_confidence >= core.LOCK_CONFIDENCE
    rows = ev.conn.execute("SELECT source_start, start_t FROM segments WHERE source_id='cam2'")
    assert all(abs(r["start_t"] - r["source_start"] - src.offset_s) < 1e-6 for r in rows)
    lines = [json.loads(r["data"])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert any("s-a prins" in x and "+1,37" in x for x in lines), lines


def test_evening_with_unrelated_source_keeps_searching_without_an_offset(tmp_path, ref_a):
    other = music.analysis_sound(music.encode(music.wav("sync-b-240s.wav", 240, seed=2),
                                              "sync-b-128k.m4a", ["-c:a", "aac", "-b:a", "128k"]))
    ev = two_source_evening(tmp_path, ref_a, other)
    run_evening(ev, ref_a, other, 90)
    src = ev.source("cam2")
    assert src.sync_state == "searching" and src.offset_s == 0.0, src
    assert src.sync_confidence < core.LOST_CONFIDENCE


def test_align_file_against_the_reference_archive(tmp_path, song_a, ref_a):
    ev = two_source_evening(tmp_path, ref_a, ref_a)
    write_audio_track(ev.root, "mix", ref_a)
    indexer.index_source(ev.conn, ev.root, "mix", 0.0, final=True)
    clip = music.encode(song_a, "sync-a-150-20s-96k.m4a",
                        ["-ss", "150", "-t", "20", "-c:a", "aac", "-b:a", "96k"])
    out = align_file(ev, clip)
    assert out["found"] and abs(out["start_t"] - 150.0) <= 0.05, out


def test_lock_needs_two_agreeing_and_lost_needs_three_low(tmp_path):
    from engine.sync.live import Track
    ev = two_source_evening(tmp_path, None, None)
    w, tr = SyncWatcher(ev), Track()
    feed = [(1.370, 9.0), (1.400, 9.0),  # 30 ms apart: no lock yet
            (1.401, 8.0),                # agrees with the previous one: locked at 1.401
            (5.0, 1.5), (7.0, 1.2),      # two low: still locked
            (3.0, 1.9)]                  # third low in a row: lost, offset kept
    states = []
    for i, (off, conf) in enumerate(feed):
        w.apply(ev.source("cam2"), tr, off, conf, at_t=10.0 * (i + 1))
        states.append(ev.source("cam2").sync_state)
    assert states == ["searching", "searching", "locked", "locked", "locked", "lost"]
    src = ev.source("cam2")
    assert src.offset_s == 1.401 and src.sync_confidence == 1.9
    w.apply(src, tr, 1.402, 7.0, at_t=70)
    w.apply(ev.source("cam2"), tr, 1.403, 7.5, at_t=80)  # two agreeing again: locked
    assert ev.source("cam2").sync_state == "locked"
