"""Block AS: the evening's sound. Fast tests on small generated recordings (ffmpeg,
a few seconds each), no API: a separate sound input is used for the alignment and
in the clips; without one, the clip's sound is one camera's over every picture cut,
the journal names it, and a clipped camera loses to a quieter clean one."""
from __future__ import annotations

import json
import subprocess
import time

import numpy as np
import pytest

from engine.capture import sound
from engine.core import contract as c
from engine.core import db

SECONDS = 12


@pytest.fixture(autouse=True)
def _fast_capture(monkeypatch):
    from engine.capture import uploads
    monkeypatch.setattr(uploads, "CAPTURE_RATE", 1000.0)


def _ff(*args):
    from engine.capture.media import ffmpeg_bin
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def _recording(path, seed: int, gain: float = 0.25, clip: float | None = None, video=True):
    """Pink noise of its own seed (so each recording's sound can be told apart), with
    a small test picture; `clip`: the sound is driven into int16 clipping."""
    af = f"volume={gain}"
    if clip:
        af = f"volume={clip},aformat=sample_fmts=s16"
    args = []
    if video:
        args += ["-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={SECONDS}"]
    args += ["-f", "lavfi", "-i", f"anoisesrc=color=pink:seed={seed}:sample_rate=48000:"
                                   f"amplitude=0.5:duration={SECONDS}", "-af", af]
    if video:
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac", "-b:a", "192k", "-shortest", str(path)]
    _ff(*args)
    return path


def _add(ev, sid: str, path, *, reference=False, offset=0.0, name=None):
    """A source captured from `path` as the capture process does (segments + index)."""
    from engine.capture.evening import make_source
    from engine.capture.uploads import capture_file
    media = "av" if path.suffix == ".mp4" else "a"
    src = make_source({"id": sid, "name": name or sid, "uri": str(path), "offset_s": offset})
    src.sync_reference = reference
    src.sync_state = "locked"
    src.capture_state = "ended"
    src.has_audio = True
    if media == "av":
        src.width, src.height, src.fps = 320, 180, 30.0
    capture_file(ev, src, path, media)
    ev.save_source(src, media=media)
    return src


def _evening(tmp_path, cams: dict, mix=None):
    from engine.capture.evening import Evening
    ev = Evening(tmp_path / "ev")
    for i, (sid, kw) in enumerate(cams.items()):
        _add(ev, sid, _recording(tmp_path / f"{sid}.mp4", **kw), reference=(i == 0 and mix is None))
    if mix is not None:
        _add(ev, "mix", _recording(tmp_path / "mix.m4a", video=False, **mix), reference=True)
    with db.write(ev.conn):
        db.set_meta(ev.conn, "preset", {"name": "test AS"})
        db.set_meta(ev.conn, "started_epoch", time.time() - SECONDS)
        db.set_meta(ev.conn, "stopped_epoch", time.time())
    return ev


def _journal(ev):
    return [json.loads(r["data"])["text"] for r in ev.conn.execute("SELECT data FROM journal")]


# ---------------------------------------------------------------- the measure


def test_distortion_weighs_more_than_loudness():
    rng = np.random.default_rng(3)
    x = (rng.standard_normal(16000 * 20) * 0.08).astype(np.float32)
    clean, loud = sound.stats(x), sound.stats(np.clip(x * 9, -1, 1))
    assert loud.level_db > clean.level_db + 10  # louder...
    assert loud.clip_pct > 5 and clean.clip_pct < 1.0
    assert clean.score > loud.score + sound.MARGIN  # ...and still loses
    # a limiter well under full scale is distortion too
    limited = sound.stats(np.clip(x * 3, -0.5, 0.5))
    assert limited.clip_pct > 0.5 and clean.score > limited.score


def test_the_journal_text_gives_the_numbers_in_plain_words():
    m = sound.Measure(-18.24, -3.0, 0.0, -40.0, 21.4, 21.4)
    assert m.words() == ("nivel -18,2 dB, distorsiune 0,00% din eșantioane, "
                         "muzica peste zgomot 21,4 dB")


# ---------------------------------------------------------------- the choice


class _Fake:
    def __init__(self, scores):
        self.scores = scores

    def __call__(self, src, a, b):
        s = self.scores[src.id]
        return sound.Measure(-20.0, -3.0, 0.0, -45.0, s, s)


def test_the_choice_is_stable_without_a_measured_reason(tmp_path):
    ev = _evening(tmp_path, {"cam1": {"seed": 1}, "cam2": {"seed": 2}})
    # cameras that sound alike: the one the clock follows, said so in the journal
    assert sound.choose(ev, 1.0, 9.0, "cam1", _Fake({"cam1": 10.0, "cam2": 12.0})) == "cam1"
    assert "sună la fel de bine" in _journal(ev)[-1]
    # clearly better is a reason to move
    assert sound.choose(ev, 1.0, 9.0, "cam1", _Fake({"cam1": 10.0, "cam2": 20.0})) == "cam2"
    # a little better is not: the evening keeps its sound
    assert sound.choose(ev, 1.0, 9.0, "cam1", _Fake({"cam1": 24.0, "cam2": 20.0})) == "cam2"
    assert sound.choose(ev, 1.0, 9.0, "cam1", _Fake({"cam1": 30.0, "cam2": 20.0})) == "cam1"
    lines = [t for t in _journal(ev) if "Fără intrare de sunet" in t]
    assert len(lines) == 3 and "„cam1”" in lines[-1] and "clar mai bine" in lines[-1]
    st = sound.current(ev.conn)
    assert st["source_id"] == "cam1" and st["kind"] == "camera"
    c.EveningSound.model_validate(st)


def test_a_camera_with_clipped_sound_loses_to_a_quieter_clean_one(tmp_path):
    ev = _evening(tmp_path, {"loud": {"seed": 1, "clip": 12.0}, "clean": {"seed": 2, "gain": 0.15}})
    got = {s.id: sound._measure(ev, s, 6.0, 11.0) for s in ev.sources()}  # past the first segment
    assert got["loud"].level_db > got["clean"].level_db
    assert got["loud"].clip_pct > 1.0 > got["clean"].clip_pct
    assert sound.choose(ev, 1.0, 10.0, "loud") == "clean"
    line = [t for t in _journal(ev) if "Fără intrare de sunet" in t][-1]
    assert "„clean”" in line and "distorsiune" in line and "„loud”" in line


def test_a_separate_sound_input_is_the_clock_and_the_clips_sound(tmp_path):
    from engine.capture.evening import reference_id
    from engine.edit import data as edit_data
    # the preset: the sound-only source is the reference (a file, or a device marked so)
    assert reference_id({"sources": [{"id": "c", "uri": "c.mp4"}, {"id": "m", "uri": "m.wav"}]}) == "m"
    assert reference_id({"sources": [{"id": "c", "uri": "c.mp4"},
                                     {"id": "d", "uri": ":1", "input_kind": "device",
                                      "sound_input": True}]}) == "d"
    ev = _evening(tmp_path, {"cam1": {"seed": 1}, "cam2": {"seed": 2}}, mix={"seed": 9})
    assert next(s for s in ev.sources() if s.sync_reference).id == "mix"
    assert sound.choose(ev, 1.0, 9.0, "mix") == "mix"
    assert sound.current(ev.conn)["kind"] == "input"
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, "
                        "angle, confidence, open, updated_seq) VALUES ('cam1-0000','cam1',0,?,0,?,"
                        "'wide',0.9,0,1)", (SECONDS, SECONDS))
    inp = edit_data.gather(ev, {"id": "moment-0001", "start_t": 2.0, "peak_t": 5.0, "end_t": 9.0})
    assert inp.audio_source_id == "mix"


def test_a_device_command_without_picture_and_the_device_list():
    from engine.capture.command import build_command, input_args
    from engine.capture.evening import parse_devices
    assert input_args("device", ":1", 0, 1) == ["-f", "avfoundation", "-i", ":1"]
    cmd = build_command("ffmpeg", "device", ":1", 0, 1, __import__("pathlib").Path("/x"), "a")
    assert "0:v:0" not in cmd and "videotoolbox" not in cmd
    text = ("[AVFoundation indev @ 0x1] AVFoundation video devices:\n"
            "[AVFoundation indev @ 0x1] [0] Camera Alpha\n"
            "[AVFoundation indev @ 0x1] AVFoundation audio devices:\n"
            "[AVFoundation indev @ 0x1] [0] Mixer USB In\n"
            "[AVFoundation indev @ 0x1] [1] Built-in Input\n")
    assert parse_devices(text) == [{"index": 0, "name": "Mixer USB In"},
                                   {"index": 1, "name": "Built-in Input"}]


# ---------------------------------------------------------------- the clip itself


def _decode(path, rate=16000):
    from engine.capture.media import ffmpeg_bin
    out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-i", str(path),
                          "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32)


def _match(clip, src, t_clip, t_src, rate=16000, win=0.4, search=0.08):
    """Best normalised correlation of the clip's window at t_clip with the source's
    sound around t_src (± search), and the lag found."""
    n, s = int(win * rate), int(search * rate)
    a = clip[int(t_clip * rate): int(t_clip * rate) + n]
    best = (0.0, 0)
    for lag in range(-s, s + 1, 4):
        i = int(t_src * rate) + lag
        if i < 0 or i + n > src.size or a.size < n:
            continue
        b = src[i:i + n]
        r = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        best = max(best, (r, lag))
    return best


def test_the_clip_keeps_one_cameras_sound_across_every_picture_cut(tmp_path):
    """Four picture cuts over three cameras; the clip's sound matches the chosen
    camera's own sound continuously, the same lag before and after every cut."""
    from engine.edit import data as edit_data
    from engine.render import edit as re_
    from engine.render.edit import build_edit_command, plan_cuts
    ev = _evening(tmp_path, {"cam1": {"seed": 1, "clip": 12.0}, "cam2": {"seed": 2, "gain": 0.12},
                             "cam3": {"seed": 3, "clip": 6.0}})
    with db.write(ev.conn):
        for sid in ("cam1", "cam2", "cam3"):
            ev.conn.execute("INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, "
                            "angle, confidence, open, updated_seq) VALUES (?,?,0,?,0,?,'wide',0.9,0,1)",
                            (f"{sid}-0000", sid, SECONDS, SECONDS))
    moment = {"id": "moment-0001", "start_t": 1.0, "peak_t": 5.0, "end_t": 10.0}
    heard = edit_data.gather(ev, moment).audio_source_id
    assert heard == "cam2"  # the quiet clean one, not the first (the clock) nor the loud ones
    # review AS no. 3: the gathering only guesses; the choice is kept on the clip's bounds
    assert sound.choose(ev, 1.0, 10.0, "cam1") == "cam2"
    assert any("„cam2”" in t and "Fără intrare de sunet" in t for t in _journal(ev))
    bounds, order = [2.0, 3.6, 5.2, 6.8, 8.4, 9.6], ["cam1", "cam3", "cam1", "cam2", "cam3"]
    cuts = [c.Cut(source_id=s, start_t=a, end_t=b, angle="wide", beats=2, visibility=1.0,
                  crop=[c.CropKey(t=a, cx=0.5, cy=0.5, w=0.316)])
            for s, a, b in zip(order, bounds, bounds[1:])]
    edit = c.Edit(id="edit-0001", moment_id="moment-0001", profile_id="label",
                  clip_start_t=bounds[0], clip_end_t=bounds[-1], audio_source_id=heard, cuts=cuts)
    by_id = {s.id: s for s in ev.sources()}
    plans, span, ks = plan_cuts(ev.conn, ev.root, edit, by_id)
    work = tmp_path / "render"
    work.mkdir()
    (work / "overlay.ass").write_text("")
    from engine.capture.media import ffmpeg_bin
    subprocess.run(build_edit_command(ffmpeg_bin(), plans, span, ks[-1]), cwd=work, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    clip = _decode(work / "clean.mp4")
    own = {sid: _decode(tmp_path / f"{sid}.mp4") for sid in ("cam1", "cam2", "cam3")}
    lags = []
    for cut_t in bounds[1:-1]:
        for side in (-0.5, 0.1):  # just before and just after the picture cut
            t = cut_t + side - bounds[0]
            r, lag = _match(clip, own["cam2"], t, cut_t + side)
            others = max(_match(clip, own[o], t, cut_t + side)[0] for o in ("cam1", "cam3"))
            assert r > 0.8 > others + 0.3, (cut_t, side, r, others)
            lags.append(lag)
    assert max(lags) - min(lags) <= 8, lags  # one continuous run: no jump at any cut (0,5 ms)
    assert re_ is not None


@pytest.mark.parametrize("kind", ["input", "camera"])
def test_the_state_names_the_evenings_sound(tmp_path, kind):
    from engine.core.fixtures import load_state
    assert load_state().sound.kind == c.SoundKind.camera
    cams = {"cam1": {"seed": 1}}
    ev = _evening(tmp_path, cams, mix={"seed": 9} if kind == "input" else None)
    got = c.EveningSound.model_validate(sound.current(ev.conn))
    assert got.kind == kind


def test_the_choice_is_recorded_from_inside_the_edits_read_snapshot(tmp_path):
    """The edit gathers its data in a read snapshot; the choice is written anyway
    (an own connection), not lost to „database is locked”."""
    ev = _evening(tmp_path, {"cam1": {"seed": 1}, "cam2": {"seed": 2}})
    with db.snapshot(ev.conn):
        assert sound.choose(ev, 1.0, 9.0, "cam1", _Fake({"cam1": 5.0, "cam2": 20.0})) == "cam2"
    assert sound.current(ev.conn)["source_id"] == "cam2"
    assert "„cam2”" in _journal(ev)[-1]
