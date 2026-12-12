"""Block A6, step 0: review A4, nos. 4, 2 and 5, and review A5, no. 3.

Each test fails on the code before the fix (checked on a copy of `a5`).
"""
from __future__ import annotations

import json
import os
import stat
import time

import numpy as np
import pytest

from engine.shots import analyze as an
from engine.shots.frames import FPS
from engine.tests.test_shots import H, W, analyzer, run

# ---- review A4, no. 4: motion is normalised inside the shot it belongs to


def _static_then_moving(cut_s: float = 6.0, end_s: float = 14.0):
    """A still wide shot, then a crowd shot that moves all the time (every frame
    differs a lot from the one before), cut at `cut_s`."""
    rng = np.random.default_rng(1)
    t = np.arange(0, end_s, 1 / FPS)
    frames = np.zeros((len(t), H, W, 3), np.uint8)
    for k, x in enumerate(t):
        if x < cut_s:
            frames[k] = 50 + rng.integers(0, 2, (H, W, 3))       # scene 1, almost still
        else:
            base = np.full((H, W, 3), 130, np.int16)             # scene 3, a moving crowd
            base[..., 1:] = rng.integers(0, 120, (H, W, 2))      # red stays 130: same scene id
            frames[k] = base.astype(np.uint8)
    return t, frames


def test_a_moving_shot_after_a_still_one_makes_no_false_motion_peak():
    t, f = _static_then_moving()
    sa = analyzer()
    motion, times, lines = [], [], []
    for i in range(0, len(t), 7):
        up = sa.feed(t[i:i + 7], f[i:i + 7])
        motion += list(up.motion)
        times += list(up.t)
        lines += up.journal
    up = sa.finish()
    motion += list(up.motion)
    times += list(up.t)
    lines += up.journal
    assert times == pytest.approx(list(t)), "every frame gets its signals once, in order"
    assert not [j for j in lines if j["type"] == "motion"], lines
    after = [m for x, m in zip(times, motion) if x >= 6.25]
    assert max(after) < an.MOTION_JUMP, max(after)  # the crowd's own usual motion is ~1


def test_a_real_motion_jump_inside_one_shot_is_still_seen():
    rng = np.random.default_rng(2)
    t = np.arange(0, 12, 1 / FPS)
    frames = np.zeros((len(t), H, W, 3), np.uint8)
    for k, x in enumerate(t):
        spread = 60 if 7.0 <= x < 9.0 else 2
        img = np.full((H, W, 3), 50, np.int16)
        img[..., 1:] += rng.integers(0, spread, (H, W, 2))
        frames[k] = img.astype(np.uint8)
    sa = analyzer()
    lines = []
    for i in range(0, len(t), 5):
        lines += sa.feed(t[i:i + 5], frames[i:i + 5]).journal
    lines += sa.finish().journal
    jumps = [j for j in lines if j["type"] == "motion"]
    assert len(jumps) == 1 and 6.75 <= jumps[0]["t"] <= 7.5, jumps


# ---- review A4, no. 2: a proxy that does not decode never skips a batch silently


def test_read_frames_raises_when_ffmpeg_fails(tmp_path):
    from engine.shots.frames import FrameReadError, read_frames
    with pytest.raises(FrameReadError, match="nu s-a putut citi"):
        list(read_frames(str(tmp_path / "missing.mp4")))
    bad = tmp_path / "bad.ts"
    bad.write_bytes(b"\x00" * 4000)
    with pytest.raises(FrameReadError):
        list(read_frames(str(bad)))


def test_read_frames_gives_up_on_a_hung_ffmpeg(tmp_path, monkeypatch):
    """A decoder that hangs (or floods stderr) cannot stall the analysis: stderr
    goes to a file, and the read has a deadline."""
    from engine.shots.frames import FrameReadError, read_frames
    fake = tmp_path / "ffmpeg"
    fake.write_text("#!/bin/sh\nyes 'o linie de eroare lungă, scrisă la nesfârșit' >&2 &\n"
                    "sleep 30\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("GREFFIER_FFMPEG", str(fake))
    t0 = time.monotonic()
    with pytest.raises(FrameReadError, match="limita"):
        list(read_frames(str(tmp_path / "x.mp4"), timeout_s=1.0))
    assert time.monotonic() - t0 < 5


def test_watcher_does_not_advance_past_a_batch_that_failed(tmp_path):
    from engine.capture import indexer
    from engine.core import db
    from engine.journal import store as journal_store
    from engine.shots import live
    from engine.tests.test_a3_review_fixes import evening_with_source, fake_track
    ev = evening_with_source(tmp_path / "ev")
    src = ev.source("cam2")
    src.angle = "wide"  # declared: no CLIP needed for this test
    ev.save_source(src)
    fake_track(ev.root, "cam2", "proxy", [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0)])
    indexer.index_source(ev.conn, ev.root, "cam2", 0.0, final=True)
    w = live.ShotsWatcher(ev)
    w.step()  # the proxy files are empty: ffmpeg cannot decode them
    st = w.states["cam2"]
    assert st.next_idx == 0, "the batch was skipped although nothing was decoded"
    assert ev.conn.execute("SELECT COUNT(*) FROM signal_chunks").fetchone()[0] == 0
    for _ in range(live.MAX_READ_FAILURES - 1):
        w.step()
    assert st.next_idx == 1, "after the retries only the first segment is given up"
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("copia mică" in x.lower() and "sărit" in x for x in text), text
    prog = db.get_meta(ev.conn, "shots_progress")["cam2"]
    assert prog["next_idx"] == 1


# ---- review A4, no. 5: the card's figures are a gate, in the tool and in the short test


def _figures(found=0.9, false=0.03, angle=0.95, seconds=9.0) -> dict:
    return {"video": "p.mp4", "analysed": "copia mică", "truth": "p.adevar.json",
            "threshold": 0.15, "true_cuts": 100, "found_cuts": 100, "matched": int(found * 100),
            "found": found, "false": false, "angle": angle, "angle_by_class": {},
            "analysis_s": seconds, "model_load_s": 2.0, "duration_s": 180.0, "shots": []}


@pytest.mark.parametrize("bad", [dict(found=0.84), dict(false=0.16), dict(angle=0.79),
                                 dict(seconds=35.5)])
def test_measure_shots_fails_below_the_card(monkeypatch, bad):
    from tools import measure_shots
    monkeypatch.setattr(measure_shots, "run", lambda *a, **k: _figures(**bad))
    assert measure_shots.main(["p.mp4", "p.adevar.json"]) == 1
    monkeypatch.setattr(measure_shots, "run", lambda *a, **k: _figures())
    assert measure_shots.main(["p.mp4", "p.adevar.json"]) == 0


def _truth(path, video: str, cuts=(10.0, 20.0, 30.0, 40.0)) -> None:
    shots = [{"start_s": 0.0, "angle": "wide"}] + [
        {"start_s": c, "angle": "closeup" if i % 2 == 0 else "wide"} for i, c in enumerate(cuts)]
    path.write_text(json.dumps({"format": "greffier-truth/1", "video": video, "duration_s": 50.0,
                                "shots": shots}))


def test_short_test_compares_with_the_card_and_the_probes_own_truth(tmp_path, monkeypatch):
    from tools import smoke_c1
    probe = tmp_path / "proba-adevarata.mp4"
    probe.write_bytes(b"")
    truth = tmp_path / "proba-adevarata.adevar.json"
    _truth(truth, "proba-adevarata.mp4")
    monkeypatch.setenv("GREFFIER_PROBE", str(probe))
    spec = {"probe": {"uri": "alta.mp4", "truth": "alta.adevar.json"}}
    assert smoke_c1.probe_truth(spec, probe) == truth  # GREFFIER_PROBE has its own truth
    good = [{"start_t": a, "end_t": b, "angle": g} for a, b, g in
            [(0, 10, "wide"), (10, 20, "closeup"), (20, 30, "wide"), (30, 40, "closeup"),
             (40, 50, "wide")]]
    smoke_c1.check_truth(good, truth)
    three_of_four = [good[0], {**good[1], "end_t": 30}, *good[3:]]  # 75 % of the cuts
    with pytest.raises(AssertionError, match="85"):
        smoke_c1.check_truth(three_of_four, truth)
    _truth(truth, "alt-video.mp4")
    with pytest.raises(AssertionError, match="nu e al probei"):
        smoke_c1.probe_truth(spec, probe)


# ---- review A5, no. 3: the curve takes the picture of every source, by evening time


def _evening_for_curve(root):
    from engine.capture.evening import Evening, make_source
    ev = Evening(root)
    for spec, ref in (({"id": "proba", "uri": "p.mp4", "offset_s": 0.0}, True),
                      ({"id": "cam9", "uri": "c.mp4", "offset_s": -60.0}, False)):
        src = make_source(spec)
        src.sync_reference = ref
        src.capture_state = "running"
        ev.save_source(src)
    return ev


def _flash_chunk(ev, source_id: str, source_t0: float, n: int = 8, flash: float = 0.8):
    ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES (?,?,?,?)",
                    (source_id, source_t0, 0.25, json.dumps({
                        "motion": [1.0] * n, "light": [0.5] * n, "flash": [flash] * n,
                        "warm": [0.0] * n})))


def _curve(ev) -> dict[float, float]:
    from engine.signals import live as slive
    w = slive.AudioWatcher(ev, use_models=False)
    w.ref_id = "proba"
    w.parts = {i: {"crowd": 0.0, "level": 0.0} for i in range(0, 40)}
    w.audio_end_show = 40.0
    w._potential(final=True)
    out = {}
    for r in ev.conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=''"):
        for i, v in enumerate(json.loads(r["data"])["potential"]):
            out[round(r["source_t0"] + i * r["dt"], 2)] = v
    return out


def test_the_reference_broadcast_feeds_the_curve(tmp_path):
    """An edited broadcast is one source, so it is the reference: its flashes count."""
    ev = _evening_for_curve(tmp_path / "ev")
    _flash_chunk(ev, "proba", 10.0)
    pot = _curve(ev)
    assert pot[10.0] > 0.1 and pot[30.0] == 0.0, (pot[10.0], pot[30.0])


def test_a_camera_with_a_large_negative_offset_feeds_the_curve(tmp_path):
    ev = _evening_for_curve(tmp_path / "ev")
    _flash_chunk(ev, "cam9", 85.0)  # source second 85 = show second 25 (offset -60 s)
    pot = _curve(ev)
    assert pot[25.0] > 0.1 and pot[10.0] == 0.0, (pot[25.0], pot[10.0])
