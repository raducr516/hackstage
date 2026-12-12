"""Block A8U: the application is universal. Moments come from what any concert
recording has (the music, motion on stage); the hall adds when it is there and
costs nothing when it is not; the edit never needs an audience shot; one
camera alone gives a clip that says there was no other angle."""
from __future__ import annotations

import json

import numpy as np
import pytest

from engine.core import contract as c
from engine.core import db
from engine.edit.plan import EditInput, Rhythm, Shot, SourceInfo, plan
from engine.moments import detect, score
from engine.moments.live import has_audience
from engine.signals import analyze as an
from engine.signals import potential as pot

SR = an.SR
RULES = {"min_len_s": 15.0, "max_len_s": 35.0, "edit_min_score": 50.0,
         "weights": {"hook": 25, "strength": 25, "clarity": 20, "reaction": 15, "quality": 15}}


# ---------------------------------------------------------------- generated music


def band(seconds: float, louder_from: float | None = None, quiet_from: float | None = None,
         seed: int = 3) -> np.ndarray:
    """Drums and a bass on a 120 BPM grid at a steady level. From `louder_from`
    the band plays 8 dB louder with hi-hats on every 16th (denser, brighter
    attacks: an instrument coming in). From `quiet_from` a pause: faint room noise."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    kick = np.sin(2 * np.pi * 60 * np.arange(int(0.25 * SR)) / SR) * np.exp(-np.arange(int(0.25 * SR)) / (0.06 * SR))
    hat = rng.standard_normal(int(0.04 * SR)) * np.exp(-np.arange(int(0.04 * SR)) / (0.008 * SR))
    hat = np.diff(hat, prepend=0.0)  # high-passed
    for k in range(int(seconds / 0.5)):
        i = int(k * 0.5 * SR)
        x[i:i + len(kick)] += 0.5 * kick[:n - i]
        if k % 2:
            x[i:i + len(hat)] += 0.2 * hat[:n - i]
    x += 0.15 * np.sin(2 * np.pi * 110 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t))
    if louder_from is not None:
        m = t >= louder_from
        x[m] *= 10 ** (8 / 20)
        for k in range(int(louder_from / 0.125), int(seconds / 0.125)):
            i = int(k * 0.125 * SR)
            x[i:i + len(hat)] += 0.6 * hat[:n - i]
    if quiet_from is not None:
        m = t >= quiet_from
        x[m] = 0.003 * rng.standard_normal(int(m.sum()))
    return (0.3 * x / np.max(np.abs(x))).astype(np.float32)


def evening_of(x: np.ndarray, cheer: float = 0.0):
    """The live analyzer fed in 2 s pieces (no AST, no beats), the curve built from
    its parts as the sound process builds it, and a snapshot for the detector."""
    cfg = pot.load_config()

    def classify(windows):
        k = len(windows)
        return {"music": np.full(k, 0.6), "speech": np.zeros(k), "cheer": np.full(k, cheer),
                "singing": np.zeros(k)}
    a = an.AudioAnalyzer(classify, None)
    slow: dict[str, list] = {}
    t0 = None
    for i in range(0, len(x), 2 * SR):
        up = a.feed(i / SR, x[i:i + 2 * SR])
        if up.slow_t0 is not None:
            t0 = up.slow_t0 if t0 is None else t0
            for k, v in up.slow.items():
                slow.setdefault(k, []).extend(v)
    parts = {}
    for i in range(len(slow["level_dev"])):
        raw = {k: slow[k][i] for k in ("rise_db", "onset_ratio", "bright_db", "above_usual_db")}
        parts[int(round(t0 + i))] = {"crowd": slow["crowd_dev"][i] or 0.0,
                                     "level": slow["level_dev"][i] or 0.0, **pot.music_parts(raw, cfg)}
    end = len(x) / SR
    ts = np.arange(t0, end - 1.0, 0.5)
    p = np.array([pot.combine(parts.get(int(np.floor(tt)), {}), cfg) for tt in ts])
    sec = {k: np.array([0.0 if v is None else v for v in slow[k]], float) for k in slow}
    snap = detect.Snapshot(now_t=end + 60, pot_t0=float(ts[0]), pot=p, flash=np.zeros(len(p)),
                           sec_t0=t0, sec=sec, shots=[(0.0, end, "wide")], archive=(0.0, end),
                           ended=True, cfg=cfg,
                           audience=has_audience({}, [], sec.get("cheer", np.zeros(0))))
    return snap


def detected(snap):
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    return [m for m in d.moments if m.status != "dropped" or m.reason.startswith("Unită") is False]


# ---------------------------------------------------------------- moments from the music


def test_steady_music_with_no_change_gives_no_moment():
    snap = evening_of(band(150.0))
    assert not snap.audience
    assert float(snap.pot.max()) < detect.HIGH
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    assert d.moments == []


def test_a_pause_after_steady_music_gives_no_moment():
    snap = evening_of(band(150.0, quiet_from=90.0))
    assert float(snap.pot.max()) < detect.LOW  # room noise after the music is not "something new"
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    assert d.moments == [], [(m.peak_t, m.reason) for m in d.moments]


def test_the_music_rising_without_an_audience_makes_a_ready_moment_scored_to_100():
    snap = evening_of(band(150.0, louder_from=100.0))
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    (m,) = d.moments
    assert m.status == "ready" and 100.0 <= m.peak_t <= 106.0, (m.peak_t, m.status)
    assert m.kind in ("surge", "entry")
    # no measurable audience: the reaction is 0 of 0, its 15 points spread over the rest
    assert m.hall_measured is False and m.score["reaction"] == 0.0
    assert m.score_max["reaction"] == 0.0 and abs(sum(m.score_max.values()) - 100.0) < 0.05
    assert m.score_max["hook"] > 25.0
    out = c.Moment.model_validate(score.to_contract(m))
    assert abs(out.score.total - out.score_total) < 0.01 and out.score_max.reaction == 0
    # the reason names what happened, with its figures, and never the hall
    assert "dB" in m.reason and "sal" not in m.reason.lower(), m.reason
    assert m.reason.startswith(f"La {score.mmss(m.peak_t)}"), m.reason


def test_the_hall_adds_when_it_is_there_and_is_named_only_then():
    """The same rise with a measurable hall that does not react: the reaction is
    in the scale (25/25/20/15/15), the moment waits for it, nothing names the hall."""
    snap = evening_of(band(150.0, louder_from=100.0))
    snap.audience = True
    snap.ended, snap.now_t = False, 150.0  # A9: while it waits (after a minute: judged on the music)
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    (m,) = d.moments
    assert m.hall_measured is True and m.score_max == {"hook": 25.0, "strength": 25.0,
                                                       "clarity": 20.0, "reaction": 15.0,
                                                       "quality": 15.0}
    assert "sal" not in m.reason.lower(), m.reason


def test_how_the_engine_knows_the_evening_has_an_audience():
    assert not has_audience({}, [], np.array([0.0, 0.2, 0.2, 0.0, 0.3]))
    assert has_audience({}, [], np.array([0.0, 0.2, 0.16, 0.3, 0.0]))
    assert has_audience({}, [(0.0, 5.0, "wide"), (5.0, 9.0, "crowd")], np.zeros(3))
    assert has_audience({"audience": True}, [], np.zeros(0))


def test_a_strobe_alone_still_gives_no_moment_without_an_audience():
    snap = evening_of(band(150.0))
    snap.flash = np.where((np.arange(len(snap.pot)) % 3) == 0, 1.0, 0.0)
    cfg = snap.cfg
    snap.pot = np.array([pot.combine({"flash": f}, cfg) for f in snap.flash])
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    assert d.moments == []


# ---------------------------------------------------------------- the edit without an audience


def grid(bpm, a, b):
    beats = list(np.arange(a + 0.11, b, 60.0 / bpm))
    return Rhythm(beats=[round(x, 3) for x in beats], downbeats=[round(x, 3) for x in beats[::4]],
                  tempo=float(bpm))


def stage_only(kind="surge", reaction=0.0):
    srcs = [SourceInfo(id=i, name=n, angle=a, reference=(i == "cam1"), archive=[(0.0, 240.0)])
            for i, n, a in (("cam1", "Camera 1", "wide"), ("cam3", "Camera 3", "closeup"),
                            ("cam4", "Camera 4", "medium"))]
    m = {"id": "moment-0001", "kind": kind, "start_t": 87.5, "peak_t": 95.0, "end_t": 102.5,
         "score": {"hook": 14.7, "strength": 16.4, "clarity": 17.5, "reaction": reaction,
                   "quality": 17.6}}
    return EditInput(moment=m, profile_id="label", rules={"min_len_s": 15, "max_len_s": 35,
                                                          "borrowed_shots": False},
                     sources=srcs, shots=[], rhythm=grid(109, 0, 240), audio_source_id="cam1")


def test_without_an_audience_shot_the_edit_works_and_never_names_the_hall():
    ed = plan(stage_only())
    c.Edit.model_validate(ed.model_dump())
    assert len({x.source_id for x in ed.cuts}) >= 2
    for x in ed.cuts:
        assert "sal" not in x.reason.lower() and "public" not in x.reason.lower(), x.reason
    after = next(x for x in ed.cuts if x.start_t > 95.0)
    assert after.angle == "wide", [(x.start_t, x.angle) for x in ed.cuts]  # the stage seen wide


def test_a_single_camera_gives_one_cut_that_says_there_was_no_other_angle():
    cam = SourceInfo(id="cam1", name="Camera 1", angle="unknown", continuous=True, reference=True,
                     archive=[(0.0, 240.0)])
    shots = [Shot(id="cam1-0001", source_id="cam1", start_t=0.0, end_t=120.0, angle="wide",
                  confidence=0.6),
             Shot(id="cam1-0002", source_id="cam1", start_t=120.0, end_t=240.0, angle="closeup",
                  confidence=0.5)]
    inp = stage_only()
    inp.sources, inp.shots = [cam], shots
    inp.moment = {**inp.moment, "start_t": 110.0, "peak_t": 118.0, "end_t": 126.0}
    ed = plan(inp)
    assert len(ed.cuts) == 1, [(x.start_t, x.end_t, x.reason) for x in ed.cuts]
    assert "o singură cameră, fără alt unghi" in ed.cuts[0].reason, ed.cuts[0].reason
    assert "regia" not in ed.cuts[0].reason


# ---------------------------------------------------------------- separate cameras (x4 latency)


def test_a_separate_camera_is_labelled_now_and_then_not_cut_twice_a_second():
    """CLIP looks at one frame every 2 s (a quarter of a broadcast's work); a
    zoom from wide to close-up held for longer than 6 s changes the label once."""
    from engine.shots import analyze as sa
    calls = []
    wide, close = np.eye(4)[0], np.eye(4)[1]

    def embed(frames):
        calls.append(len(frames))
        return np.array([close if f[0, 0, 0] > 100 else wide for f in frames], float)
    classes = np.stack([np.eye(4)[k] for k in range(4)])
    a = sa.ShotAnalyzer(embed=embed, classes=classes, continuous=True)
    shots, n_frames = [], 0
    for b in range(15):  # 60 s at 4 fps, in 4 s batches; the zoom at 30 s
        times = np.arange(b * 16, (b + 1) * 16) / 4.0
        frames = np.zeros((16, 64, 64, 3), np.uint8)
        frames[times >= 30.0] = 200
        n_frames += 16
        up = a.feed(times, frames)
        shots += up.closed
    shots += a.finish().closed
    assert sum(calls) <= n_frames // 8 + 1  # one look every 2 s
    assert len(shots) == 2, [(s.start, s.end, s.angle) for s in shots]
    assert shots[0].start == 0.0 and 29.0 <= shots[1].start <= 32.0
    assert shots[0].angle != shots[1].angle
