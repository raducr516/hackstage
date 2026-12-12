"""Card A9, reframing on the subject, and the virtual camera. Pure logic on
synthetic people, plus one real ffmpeg run: the render follows the whole
trajectory (block A8 used only the first key). The figures on the footage are
measured by tools/measure_reframe.py."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from engine.core import contract as c
from engine.core.fixtures import load_profiles
from engine.edit import reframe as rf
from engine.edit.plan import EditInput, Rhythm, Shot, SourceInfo, load_config
from engine.edit.plan import plan as _plan

RULES = {p.id: p.rules.model_dump() for p in load_profiles()}
CFG = load_config()


def plan(inp, cfg=None):
    """Card A7 / A9 behaviour (cuts on beats, the virtual camera as its own cut): the
    calmer cut of A9T off. The A9T rules have their own tests (test_a9t.py)."""
    base = load_config()
    base["calm"] = {**base.get("calm", {}), "enabled": False}
    return _plan(inp, cfg or base)


def person(cx: float, w: float, top: float, open_: float | None = 0.0, face: bool = True):
    """A person's box with its face (the head at the top, as wide as 0.4 of the
    shoulders) and how open its mouth is."""
    box = [cx - w / 2, top, cx + w / 2, 0.95, 0.9]
    if face:
        fw = 0.4 * w
        fh = fw * 16 / 9 * 1.2
        box += [cx - fw / 2, top + 0.02, cx + fw / 2, top + 0.02 + fh, 0.9,
                -1.0 if open_ is None else open_]
    return box


def walking(a: float, b: float, x0: float, speed: float, w: float = 0.12, top: float = 0.15,
            others: list[float] = (), open_: float = 0.0, others_open: float = 0.0,
            face: bool = True) -> dict[float, list[list[float]]]:
    """A person walking at `speed` (widths/s) from x0, detected 5 times a second,
    plus seated people at fixed centres."""
    out = {}
    for k in range(int(round((b - a) / 0.2)) + 1):
        t = round(a + 0.2 * k, 3)
        cx = x0 + speed * (t - a)
        boxes = [person(cx, w, top, open_, face)]
        boxes += [person(o, w, 0.2, others_open, face) for o in others]
        out[t] = boxes
    return out


# ---------------------------------------------------------------- the card's lines


def test_the_subject_stays_in_the_middle_60_percent_and_the_limits_hold():
    ppl = walking(10.0, 20.0, 0.3, 0.06)  # 0.06 widths/s, slower than the crop may pan
    fr = rf.frame_cut(ppl, 10.0, 20.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    assert fr.subject == "one" and fr.inside >= 0.95, fr.inside
    v, acc = rf.speed_and_accel(fr.keys)
    assert v <= CFG["reframe"]["max_speed"] + 1e-6 and acc <= CFG["reframe"]["max_accel"] + 1e-6
    assert fr.visibility >= 0.95


def test_a_fast_subject_is_followed_within_the_limits_and_a_still_one_does_not_move_the_crop():
    fast = walking(10.0, 16.0, 0.2, 0.3)
    fr = rf.frame_cut(fast, 10.0, 16.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    v, acc = rf.speed_and_accel(fr.keys)
    assert v <= CFG["reframe"]["max_speed"] + 1e-6 and acc <= CFG["reframe"]["max_accel"] + 1e-6
    still = walking(10.0, 16.0, 0.7, 0.0)
    for t in still:  # detection jitter of 1 % of the width stays inside the dead zone
        still[t][0][0] += 0.01 * np.sin(7 * t)
        still[t][0][2] += 0.01 * np.sin(7 * t)
    fr = rf.frame_cut(still, 10.0, 16.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    assert len(rf.compress(fr.keys)) == 2, fr.keys


def test_without_the_subject_for_over_a_second_the_crop_drifts_back_to_the_centre():
    ppl = walking(10.0, 20.0, 0.8, 0.0)
    for t in list(ppl):
        if t >= 15.0:
            ppl[t] = []
    fr = rf.frame_cut(ppl, 10.0, 20.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    xs = [x for _, x, _ in fr.keys]
    assert abs(xs[0] - 0.8) < 0.05 and abs(xs[-1] - 0.5) < 0.01
    v, acc = rf.speed_and_accel(fr.keys)
    assert v <= CFG["reframe"]["max_speed"] + 1e-6 and acc <= CFG["reframe"]["max_accel"] + 1e-6


def test_a_tighter_framing_keeps_the_head_in_the_top_third_and_whole():
    ppl = walking(10.0, 14.0, 0.33, 0.0, w=0.22, top=0.17)
    fr = rf.frame_cut(ppl, 10.0, 14.0, "medium", 1.5, 1280, 720, CFG["reframe"])
    w, h = fr.w, fr.h
    assert abs(h - 1 / 1.5) < 1e-6 and abs(w - 0.3164 / 1.5) < 1e-3
    _, x, y = fr.keys[0]
    top = y - h / 2
    hx0, hy0, hx1, hy1 = rf.head(ppl[10.0][0], 1280 / 720)
    assert top <= hy0 and (hy0 + hy1) / 2 - top <= h / 3  # whole, in the top third
    assert fr.visibility == 1.0


def test_two_people_too_far_apart_for_the_crop_give_one_subject_and_a_group_that_fits_is_framed_whole():
    apart = walking(10.0, 14.0, 0.33, 0.0, w=0.2, others=[0.63])
    fr = rf.frame_cut(apart, 10.0, 14.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    assert fr.subject == "one" and fr.visibility == 1.0
    close = walking(10.0, 14.0, 0.45, 0.0, w=0.1, others=[0.57])
    fr = rf.frame_cut(close, 10.0, 14.0, "wide", 1.0, 1280, 720, CFG["reframe"])
    assert fr.subject == "group" and abs(fr.keys[0][1] - 0.51) < 0.02


def test_the_magnification_limit_follows_the_source_resolution():
    vc = CFG["virtual"]
    lim = rf.zoom_limit(vc, 1280, 720)  # 720p: the standard crop is 2.67x already
    assert abs(lim - 3.5 / (1920 / 720)) < 1e-6 and abs(rf.magnification(lim, 720) - 3.5) < 1e-6
    assert rf.zoom_limit(vc, 1920, 1080) == vc["max_extra_zoom"] == 1.5  # conservative (the people)
    assert rf.magnification(rf.zoom_limit(vc, 3840, 2160), 2160) < 1.8


# ---------------------------------------------------------------- the virtual camera in the edit


def grid(bpm: float, t0: float, t1: float) -> Rhythm:
    period = 60.0 / bpm
    beats = [round(0.25 + i * period, 4) for i in range(int((t1 - 0.25) / period) + 1)]
    return Rhythm(beats=beats, downbeats=beats[::4], tempo=bpm)


def one_camera(with_people=True, **kw) -> EditInput:
    cam = SourceInfo(id="cam1", name="Camera 1", angle="unknown", reference=True,
                     archive=[(0.0, 200.0)], continuous=True)
    shots = [Shot(id="cam1-0001", source_id="cam1", start_t=0.0, end_t=200.0, angle="wide")]
    ppl = {"cam1": walking(80.0, 120.0, 0.33, 0.0, w=0.22, top=0.17, others=[0.63])} if with_people else None
    args = dict(moment={"id": "moment-0001", "kind": "surge", "start_t": 88.2, "peak_t": 95.0,
                        "end_t": 103.2},
                profile_id="label", rules=RULES["label"], sources=[cam], shots=shots,
                rhythm=grid(110, 0, 200), audio_source_id="cam1", people=ppl)
    args.update(kw)
    return EditInput(**args)


def test_one_camera_gets_several_cuts_with_virtual_framings_on_bar_starts():
    inp = one_camera()
    ed = plan(inp)
    assert len(ed.cuts) >= 3, [(x.start_t, x.virtual) for x in ed.cuts]
    virt = [x for x in ed.cuts if x.virtual]
    assert virt and all(x.source_id == "cam1" for x in ed.cuts)
    downs = inp.rhythm.downbeats
    for x in ed.cuts[1:]:
        assert min(abs(x.start_t - d) for d in downs) <= 1 / 30, x.start_t  # on bar starts
    lim = rf.zoom_limit(CFG["virtual"], 1280, 720)
    for x in virt:
        assert 1.0 < x.zoom <= lim + 1e-6 and x.crop[0].w < 0.3
        assert "camera virtuală" in x.reason and "aceluiași cadru" in x.reason
        assert "o singură cameră" in x.reason, x.reason
    assert ed.clip_end_t - ed.clip_start_t > 10
    c.Edit.model_validate(ed.model_dump())


def test_without_people_one_camera_stays_one_cut_as_before():
    ed = plan(one_camera(with_people=False))
    assert len(ed.cuts) == 1 and not ed.cuts[0].virtual


def test_with_good_real_angles_the_virtual_camera_does_not_win():
    cams = [SourceInfo(id=f"cam{i}", name=f"Camera {i}", angle="unknown", archive=[(0.0, 200.0)],
                       continuous=True) for i in (1, 3)]
    mix = SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                     archive=[(0.0, 200.0)])
    shots = [Shot(id="cam1-0001", source_id="cam1", start_t=0, end_t=200, angle="wide"),
             Shot(id="cam3-0001", source_id="cam3", start_t=0, end_t=200, angle="closeup")]
    ppl = {"cam1": walking(80.0, 120.0, 0.33, 0.0, w=0.22, top=0.17, others=[0.63]),
           "cam3": walking(80.0, 120.0, 0.5, 0.0, w=0.4, top=0.2)}
    inp = one_camera(sources=[mix] + cams, shots=shots, audio_source_id="mix", people=ppl)
    ed = plan(inp)
    assert not any(x.virtual for x in ed.cuts), [(x.source_id, x.virtual) for x in ed.cuts]
    assert {x.source_id for x in ed.cuts} == {"cam1", "cam3"}


def test_when_the_real_close_up_loses_its_subject_the_virtual_camera_steps_in():
    """The close-up camera shows nobody from 92 to 100 s (the musician left its
    frame): its cuts there fail the visibility score, the wide camera's virtual
    framing takes their place, and its reason says why."""
    cams = [SourceInfo(id=f"cam{i}", name=f"Camera {i}", angle="unknown", archive=[(0.0, 200.0)],
                       continuous=True) for i in (1, 3)]
    mix = SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                     archive=[(0.0, 200.0)])
    shots = [Shot(id="cam1-0001", source_id="cam1", start_t=0, end_t=200, angle="wide"),
             Shot(id="cam3-0001", source_id="cam3", start_t=0, end_t=200, angle="medium")]
    close = walking(80.0, 120.0, 0.5, 0.0, w=0.5, top=0.05)
    for t in close:
        if 90.0 <= t <= 102.0:
            close[t] = []
    ppl = {"cam1": walking(80.0, 120.0, 0.33, 0.0, w=0.22, top=0.17, others=[0.63]), "cam3": close}
    ed = plan(one_camera(sources=[mix] + cams, shots=shots, audio_source_id="mix", people=ppl))
    virt = [x for x in ed.cuts if x.virtual]
    assert virt, [(x.source_id, x.start_t, x.end_t, x.virtual) for x in ed.cuts]
    assert all(x.start_t < 102.0 and x.end_t > 90.0 for x in virt)
    assert any("nu poate ține capul întreg" in x.reason or "nicio altă cameră" in x.reason
               for x in virt), [x.reason for x in virt]


def test_the_same_people_give_the_same_edit():
    assert plan(one_camera()).model_dump_json() == plan(one_camera()).model_dump_json()


# ---------------------------------------------------------------- the render follows the trajectory


def test_the_render_follows_the_whole_trajectory(tmp_path):
    """A white bar moves across a 1280 x 720 picture at 120 px/s; the crop's keys
    follow it. On a8u the crop stayed on the first key and the bar left the
    middle of the clip; now it stays within a few pixels of the middle."""
    from engine.capture.media import ffmpeg_bin, ffprobe_bin
    from engine.render import edit as re_
    from engine.render.clip import Span
    src = tmp_path / "bar.ts"
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=1280x720:r=30:d=5", "-f", "lavfi", "-i",
                    "color=c=white:s=40x720:r=30:d=5", "-filter_complex",
                    "[0][1]overlay=x='300+120*t':y=0:shortest=1",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-f", "mpegts", str(src)],
                   check=True, capture_output=True, timeout=60)
    keys = [c.CropKey(t=10.0 + k * 0.2, cx=(320 + 120 * k * 0.2) / 1280, cy=0.5, w=0.3164)
            for k in range(21)]  # show time 10 = file time 0 (the cut starts there)
    box, move = re_.crop_track(keys, 1280, 720, 10.0)
    assert move is not None
    start = float(subprocess.run([ffprobe_bin(), "-v", "error",
                                  "-show_entries", "stream=start_time", "-of", "csv=p=0", str(src)],
                                 capture_output=True, text=True).stdout.split()[0])
    from types import SimpleNamespace  # A10: a source with its size takes the 1/3-pixel road
    cp = re_.CutPlan(SimpleNamespace(width=1280, height=720), Span([src], start, start + 4.0), 120, 0,
                     box, move)
    sound = Span([src], start, start + 4.0)
    cmd = re_.build_edit_command(ffmpeg_bin(), [cp], sound, 120)
    cmd = [x for x in cmd]
    fc = cmd[cmd.index("-filter_complex") + 1]
    fc = fc.replace(f"[1:a:0]", "anullsrc=r=48000:cl=stereo[asil];[asil]")
    cmd[cmd.index("-filter_complex") + 1] = fc
    cmd = cmd[:cmd.index("-filter_complex")][:-2] + cmd[cmd.index("-filter_complex"):]  # no sound input
    (tmp_path / "overlay.ass").write_text("[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n")
    subprocess.run(cmd, cwd=tmp_path, check=True, capture_output=True, timeout=120)
    raw = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(tmp_path / "clean.mp4"),
                          "-vf", "scale=108:192,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, timeout=60).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 192, 108)
    assert len(frames) == 120
    centres = [float(np.argmax(f[96].astype(float))) for f in frames[::10]]
    off = [abs(x - 54) for x in centres]
    assert max(off) <= 5, centres  # within 5 of 108 columns: 50 px of 1080
    # A10 (review 19:00): the window moves on every frame, no stair steps: the bar's
    # sub-pixel centre (weighted, full width) moves less than 2 output pixels per frame
    full = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(tmp_path / "clean.mp4"),
                           "-vf", "crop=1080:8:0:956,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True, timeout=60).stdout
    rows = np.frombuffer(full, dtype=np.uint8).reshape(-1, 8, 1080).mean(axis=1)
    xs = np.arange(1080)
    cen = [(r * xs).sum() / max(r.sum(), 1) for r in rows.astype(float)]
    assert max(abs(b - a) for a, b in zip(cen[1:-1], cen[2:])) < 2.0


# ---------------------------------------------------------------- the people's rules (block A9)


def test_a_close_shot_whose_window_cannot_hold_the_head_fails_and_the_shirt_alone_too():
    w, h = rf.crop_size(1.0, 1280, 720)
    big_face = person(0.5, 0.9, 0.0)  # the face 0.36 of the width: with its hair wider than the crop
    assert not rf.holdable(big_face, w, h, 16 / 9)
    shirt = person(0.5, 0.8, 0.0, face=False)  # a large person, no face: hair, a shirt or a back
    assert not rf.holdable(shirt, w, h, 16 / 9)
    ppl = {round(10 + 0.2 * k, 3): [shirt] for k in range(21)}
    fr = rf.frame_cut(ppl, 10.0, 14.0, "closeup", 1.0, 1280, 720, CFG["reframe"])
    assert fr.visibility == 0.0
    ok = person(0.7, 0.5, 0.2)
    ppl = {round(10 + 0.2 * k, 3): [ok] for k in range(21)}
    fr = rf.frame_cut(ppl, 10.0, 14.0, "closeup", 1.0, 1280, 720, CFG["reframe"])
    assert fr.visibility == 1.0 and abs(fr.keys[0][1] - 0.7) < 0.05  # on the face, not the box


def test_the_singer_is_the_wide_shots_subject_and_a_silent_close_up_stays_short():
    """Two men in the wide shot; the one on the right sings (his mouth opens while
    the voice is heard). The close camera is on the one who does not sing."""
    cams = [SourceInfo(id=f"cam{i}", name=f"Camera {i}", angle="unknown", archive=[(0.0, 200.0)],
                       continuous=True) for i in (1, 3)]
    mix = SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                     archive=[(0.0, 200.0)])
    shots = [Shot(id="cam1-0001", source_id="cam1", start_t=0, end_t=200, angle="wide"),
             Shot(id="cam3-0001", source_id="cam3", start_t=0, end_t=200, angle="closeup")]
    ppl = {"cam1": walking(80.0, 120.0, 0.33, 0.0, w=0.22, top=0.17, others=[0.63],
                           open_=0.0, others_open=0.5),
           "cam3": walking(80.0, 120.0, 0.5, 0.0, w=0.4, top=0.2, open_=0.0)}
    inp = one_camera(sources=[mix] + cams, shots=shots, audio_source_id="mix", people=ppl,
                     vocal=[(80.0, 120.0)])
    ed = plan(inp)
    wide = [x for x in ed.cuts if x.source_id == "cam1" and not x.virtual]
    assert wide and all(abs(x.crop[0].cx - 0.63) < 0.05 for x in wide), [x.crop[0].cx for x in wide]
    silent = [x.end_t - x.start_t for x in ed.cuts if x.source_id == "cam3"]
    assert all(d <= 3.0 for d in silent), silent
    singer = sum(x.end_t - x.start_t for x in ed.cuts
                 if x.source_id == "cam1" and abs(x.crop[0].cx - 0.63) < 0.05)
    assert singer >= 0.7 * (ed.clip_end_t - ed.clip_start_t)
