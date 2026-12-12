"""Block A4: shots, angles, video signals (fast tests, no CLIP: a fake embedding
reads the scene from the pixels). The figures on real footage come from
`tools/measure_shots.py`; ./smoke checks the live process end to end."""
from __future__ import annotations

import json

import numpy as np
import pytest

from engine.core import contract as c
from engine.shots import analyze as an
from engine.shots.frames import FPS
from engine.tests.test_a3_review_fixes import evening_with_source

H, W = 32, 56
D = 8


def fake_embed(frames: np.ndarray) -> np.ndarray:
    """Scene id = the red value // 40 (0..6): one axis per scene, plus a little noise."""
    rng = np.random.default_rng(0)
    out = np.zeros((len(frames), D), np.float32)
    for i, f in enumerate(frames):
        out[i, int(f[..., 0].mean()) // 40] = 1.0
    out += rng.normal(0, 0.01, out.shape).astype(np.float32)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def classes_for(scene_to_class: dict[int, str]) -> np.ndarray:
    """Class embeddings: class k points at the scenes mapped to it."""
    m = np.zeros((len(an.CLASSES), D), np.float32)
    for scene, name in scene_to_class.items():
        m[an.CLASSES.index(name), scene] = 1.0
    m[np.linalg.norm(m, axis=1) == 0, D - 1] = 1.0
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def video(spans: list[tuple[float, int]], end: float, flashes=()) -> tuple[np.ndarray, np.ndarray]:
    """4 fps frames; spans = [(start_s, scene)], flashes = frame times made white."""
    t = np.arange(0, end, 1 / FPS)
    frames = np.zeros((len(t), H, W, 3), np.uint8)
    for k, x in enumerate(t):
        scene = [s for a, s in spans if a <= x + 1e-9][-1]
        frames[k] = 40 * scene + 10
    for x in flashes:
        frames[int(round(x * FPS))] = 250
    return t, frames


def run(sa: an.ShotAnalyzer, t, frames, chunk: int = 7) -> list[an.Shot]:
    shots = []
    for i in range(0, len(t), chunk):
        shots += sa.feed(t[i:i + chunk], frames[i:i + chunk]).closed
    return shots + sa.finish().closed


def analyzer(**kw) -> an.ShotAnalyzer:
    return an.ShotAnalyzer(embed=fake_embed,
                           classes=classes_for({1: "wide", 2: "closeup", 3: "crowd",
                                                4: "other"}), **kw)


def test_cuts_are_found_where_the_picture_changes():
    t, f = video([(0, 1), (4.1, 2), (9.6, 3), (12.0, 1)], 18)
    shots = run(analyzer(), t, f)
    assert [round(s.start, 2) for s in shots][1:] == pytest.approx([4.1, 9.6, 12.0], abs=0.25)
    assert [s.angle for s in shots] == ["wide", "closeup", "crowd", "wide"]
    assert shots[-1].end == pytest.approx(18.0, abs=0.01)
    assert all(s.confidence > 0.5 for s in shots)


def test_a_strobe_makes_no_boundary_at_each_flash():
    """Card A4, step 2: one sample that jumps and comes back is not a cut."""
    flashes = [x for x in np.arange(0.5, 15, 0.75)]  # every third frame, 20 flashes
    t, f = video([(0, 1), (8.0, 2)], 15, flashes=flashes)
    shots = run(analyzer(), t, f)
    assert len(shots) == 2, [(s.start, s.end) for s in shots]
    assert shots[1].start == pytest.approx(8.0, abs=0.25)


def test_shots_are_at_least_one_and_a_half_seconds():
    t, f = video([(0, 1), (3.0, 2), (4.0, 3), (8.0, 1)], 12)
    shots = run(analyzer(), t, f)
    assert all(s.end - s.start >= an.MIN_SHOT_S - 1e-9 for s in shots)
    assert len(shots) == 3


def test_other_angle_for_a_graphic():
    t, f = video([(0, 1), (5.0, 4)], 9)
    assert [s.angle for s in run(analyzer(), t, f)] == ["wide", "other"]


def test_declared_angle_skips_classification_and_splits_on_capture_holes():
    def no_clip(frames):
        raise AssertionError("CLIP must not run for a declared angle")
    t, f = video([(0, 1), (4.0, 2)], 10)
    keep = (t < 5) | (t >= 7)  # a 2 s hole in the capture
    sa = an.ShotAnalyzer(embed=no_clip, declared_angle="closeup")
    shots = run(sa, t[keep], f[keep])
    assert [(s.start, round(s.end, 2), s.angle) for s in shots] == [
        (0.0, 5.0, "closeup"), (7.0, 10.0, "closeup")]


def test_signals_are_four_per_second_and_exclude_the_bottom_band():
    t, f = video([(0, 1)], 4)
    f[:, -2:, :, :] = 255  # a bright promo band at the very bottom: excluded
    f[9] = 250             # one flash
    sa = an.ShotAnalyzer(embed=fake_embed, classes=classes_for({1: "wide"}))
    a, b = sa.feed(t, f), sa.finish()  # A6: signals wait until the boundaries are known
    up = an.Update(t=np.r_[a.t, b.t], motion=np.r_[a.motion, b.motion],
                   light=np.r_[a.light, b.light], flash=np.r_[a.flash, b.flash],
                   warm=np.r_[a.warm, b.warm], journal=a.journal + b.journal)
    assert len(up.t) == len(up.light) == len(up.motion) == len(up.flash) == len(up.warm) == 16
    assert up.light[0] == pytest.approx(50 / 255, abs=0.01)  # the band does not count
    assert up.flash[9] > 0.5 and up.flash[8] == 0
    assert [j["type"] for j in up.journal].count("light") == 1


def test_avoid_regions_are_masked():
    f = np.full((1, 100, 100, 3), 200, np.uint8)
    out = an.mask_frames(f, [c.Region(kind="logo", x=0.8, y=0.0, w=0.2, h=0.2)])
    assert out.shape[1] == 88  # bottom band
    assert (out[0, :20, 80:] == 128).all() and (out[0, 50, 50] == 200).all()


def test_journal_lines_are_rate_limited_and_motion_is_not_a_cut():
    t, f = video([(0, 1), (5.0, 2)], 10)
    sa = analyzer()
    lines = []
    for i in range(0, len(t), 5):
        lines += sa.feed(t[i:i + 5], f[i:i + 5]).journal
    lines += sa.finish().journal
    kinds = [j["type"] for j in lines]
    assert "motion" not in kinds  # the cut is a one-frame spike
    assert kinds.count("angle") == 2
    angle_t = [j["t"] for j in lines if j["type"] == "angle"]
    assert angle_t == pytest.approx([0.0, 5.0], abs=0.25)


# ---- the evening: shots follow the offset like segments; the server serves them


def _shot_row(ev, sid="cam2-0001", start=10.0, end=14.0, off=0.0):
    ev.conn.execute(
        "INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, angle, "
        "confidence, open, thumbnail, updated_seq) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (sid, "cam2", start, end, start + off, end + off, "wide", 0.9, 0, None, 1))


def test_offset_change_moves_shots(tmp_path):
    ev = evening_with_source(tmp_path / "ev")
    _shot_row(ev)
    ev.set_sync("cam2", offset_s=1.37, confidence=9, state="locked")
    r = ev.conn.execute("SELECT start_t, end_t, updated_seq FROM shots").fetchone()
    assert (r["start_t"], r["end_t"]) == pytest.approx((11.37, 15.37))
    assert r["updated_seq"] > 1  # the server sends shot.updated


def test_server_serves_shots_signals_and_thumbnails(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    ev = evening_with_source(tmp_path / "ev", offset=2.0)
    _shot_row(ev, off=2.0)
    ev.conn.execute("UPDATE shots SET thumbnail='/media/shots/cam2-0001.jpg'")
    (ev.root / "shots").mkdir()
    (ev.root / "shots" / "cam2-0001.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    for t0, vals in ((10.0, [0.1, 0.2]), (11.0, [0.3])):
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES "
                        "(?,?,?,?)", ("cam2", t0, 0.25, json.dumps({"light": vals})))
    monkeypatch.setenv("GREFFIER_DATA", str(ev.root))
    monkeypatch.setenv("GREFFIER_MODE", "live")
    from engine.server.app import create_app
    client = TestClient(create_app(mode="live"))
    shots = client.get("/api/shots").json()
    assert shots[0]["start_t"] == 12.0 and shots[0]["thumbnail"].endswith(".jpg")
    assert client.get(shots[0]["thumbnail"]).status_code == 200
    sig = client.get("/api/signals").json()["series"]
    light = [s for s in sig if s["name"] == "light"][0]
    assert light["source_id"] == "cam2" and light["t0"] == 12.0
    assert light["values"] == [0.1, 0.2, 0.0, 0.0, 0.3]  # hole filled, on the 0.25 s grid
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["data"]["shots"][0]["id"] == "cam2-0001"
        ev.conn.execute("INSERT INTO shots(id, source_id, source_start, source_end, start_t, "
                        "end_t, angle, confidence, open, thumbnail, updated_seq) VALUES "
                        "('cam2-0002','cam2',14,15,16,17,'closeup',0.5,1,NULL,2)")
        kinds = set()
        for _ in range(6):
            m = ws.receive_json()
            kinds.add((m["type"], m["data"].get("id")))
            if ("shot.added", "cam2-0002") in kinds:
                break
        assert ("shot.added", "cam2-0002") in kinds
