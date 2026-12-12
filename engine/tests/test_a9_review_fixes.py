"""Block A9, step 0: the review fixes. Every test here failed on the code of
`a8u` before its fix:
- review A8U, no. 1: on the UGC profile without an audience a strong moment's
  strength (29.69) passed the contract's fixed bound (29.42) and the brain
  stopped at validation; now the bounds follow the profile's maxima in both
  audience states, and a score outside them can never stop the brain;
- review A8U, no. 3: a crowd shot analysed in a late batch made a music moment
  that had already ended wait for a reaction; each moment is judged on the
  audience known at its own end;
- the people's premise (block A9): with an audience, a music moment the hall
  ignores no longer expires: it is judged on the music and becomes a clip;
- review A7, no. 5: a stretch without rhythm inside a rhythmic clip no longer
  makes one long cut over several of the director's cuts;
- review A8, no. 2: a sound-only source started in the middle of its file no
  longer gets its start position counted twice in the archive shift.
"""
from __future__ import annotations

import csv
import json
import sqlite3
import subprocess

import numpy as np
import pytest
import soundfile as sf

from engine.core import contract as c
from engine.core.fixtures import load_profiles
from engine.moments import detect, score
from engine.tests.test_a8u import RULES, band, evening_of

PROFILES = {p.id: p.rules.model_dump() for p in load_profiles()}


# ---------------------------------------------------------------- review A8U, no. 1


@pytest.mark.parametrize("profile", ["label", "ugc"])
@pytest.mark.parametrize("audience", [False, True])
def test_a_strong_moment_validates_on_both_profiles_in_both_audience_states(profile, audience):
    rules = PROFILES[profile]
    mx = score.maxima(rules, audience)
    m = detect.Moment(id="moment-0001", origin="local", trigger_t=10, start_t=5, peak_t=12,
                      end_t=25, kind="surge", reason="x", created_at="2026-12-12T15:00:00+02:00")
    m.score = {k: round(0.99 * mx[k], 2) for k in score.PARTS}  # potential 0.99 and the rest full
    m.score_max, m.hall_measured, m.status = mx, audience, "ready"
    out = c.Moment(**score.to_contract(m))
    assert abs(out.score_max.total - 100) < 0.05
    if profile == "ugc" and not audience:
        assert out.score.strength > 29.42 and out.score.hook > 29.42  # 31.25 and 37.5 at most


def test_a_score_outside_its_bounds_is_clamped_and_logged_and_the_brain_goes_on(tmp_path):
    from engine.capture.evening import Evening
    from engine.moments.live import Brain
    ev = Evening(tmp_path / "ev")
    brain = Brain(ev, mode="local")
    rules = PROFILES["ugc"]
    mx = score.maxima(rules, False)
    bad = detect.Moment(id="moment-0001", origin="local", trigger_t=10, start_t=5, peak_t=12,
                        end_t=25, kind="surge", reason="x", status="ready",
                        created_at="2026-12-12T15:00:00+02:00")
    bad.score = {**{k: mx[k] for k in score.PARTS}, "strength": mx["strength"] + 3.0}
    bad.score_max, bad.hall_measured = mx, False
    good = detect.Moment(id="moment-0002", origin="local", trigger_t=40, start_t=35, peak_t=42,
                         end_t=55, kind="surge", reason="y", status="ready",
                         created_at="2026-12-12T15:00:00+02:00")
    good.score = {k: 0.5 * mx[k] for k in score.PARTS}
    good.score_max, good.hall_measured = mx, False
    brain._write([bad, good])  # on a8u: ValidationError, the brain process stopped
    rows = {r["id"]: json.loads(r["data"]) for r in ev.conn.execute("SELECT id, data FROM moments")}
    assert set(rows) == {"moment-0001", "moment-0002"}
    assert rows["moment-0001"]["score"]["strength"] == mx["strength"]
    lines = [json.loads(r[0])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert any("moment-0001" in t and "limite" in t for t in lines), lines
    brain._write([bad])  # logged once, not at every pass
    lines2 = [json.loads(r[0])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert len(lines2) == len(lines)


# ---------------------------------------------------------------- the audience: A8U no. 3 and the expiry


def _rise_with_audience(since: float | None):
    snap = evening_of(band(150.0, louder_from=100.0))
    snap.audience, snap.audience_since = True, since
    snap.ended, snap.now_t = False, 150.0  # the window has closed, the minute has not passed
    return snap


def test_a_moment_is_judged_on_the_audience_known_at_its_own_end():
    """The crowd shot (or the cheering run) comes after the moment's end, in a
    late batch: the moment is judged without an audience, as it was then."""
    snap = _rise_with_audience(since=140.0)
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    (m,) = d.moments
    assert m.end_t < 140.0
    assert m.status == "ready", m.status  # on a8u: pending, waiting for a hall not measurable then
    assert m.hall_measured is False and m.score_max["reaction"] == 0.0


def test_how_the_engine_knows_since_when_the_evening_has_an_audience():
    from engine.moments.live import audience_since
    assert audience_since({}, [], np.zeros(5)) is None
    assert audience_since({"audience": True}, [], np.zeros(0)) == 0.0
    assert audience_since({}, [(0.0, 5.0, "wide"), (120.0, 130.0, "crowd")], np.zeros(3)) == 120.0
    assert audience_since({}, [], np.array([0.0, 0.2, 0.16, 0.3, 0.0]), cheer_t0=10.0) == 13.0


def test_a_music_moment_the_hall_ignores_becomes_a_clip_on_its_own_merits():
    snap = _rise_with_audience(since=0.0)
    d = detect.Detector(RULES, scorer=score.score)
    d.update(snap)
    (m,) = d.moments
    assert m.status == "pending" and m.hall_measured is True  # the hall is there: wait for it
    snap.now_t = m.peak_t + detect.PENDING_EXPIRE_S + 1.0
    changed = d.update(snap)
    assert [x.id for x in changed] == [m.id]
    # on a8u: "expired". Now judged on the music alone, as without an audience
    assert m.status == "ready", (m.status, m.total)
    assert m.hall_measured is False and m.score_max["reaction"] == 0.0
    assert m.total >= RULES["edit_min_score"]
    assert "judecată pe muzică" in m.reason, m.reason
    out = c.Moment(**score.to_contract(m))
    assert out.status == c.MomentStatus.ready


def test_a_weak_moment_the_hall_ignores_is_dropped_not_expired():
    m = detect.Moment(id="moment-0001", origin="local", trigger_t=10, start_t=5, peak_t=12,
                      end_t=25, status="pending")
    snap = detect.Snapshot(now_t=80.0, audience=True)
    d = detect.Detector(RULES, scorer=lambda mm, s, r: mm.score.update(
        {k: 1.0 for k in score.PARTS}))
    d.moments.append(m)
    d.update(snap)
    assert m.status == "dropped"


# ---------------------------------------------------------------- review A7, no. 5


def test_a_stretch_without_rhythm_keeps_every_directors_cut():
    from engine.edit.plan import EditInput, Rhythm, Shot, SourceInfo, plan
    period = 0.5
    beats = [round(0.25 + i * period, 4) for i in range(400)]
    beats = [b for b in beats if not 110.0 < b < 118.0]  # no rhythm from 110 to 118 s
    rhythm = Rhythm(beats=beats, downbeats=beats[::4], tempo=120.0, no_rhythm=[(110.0, 118.0)])
    shots, t, i = [], 0.0, 0
    while t < 200:
        shots.append(Shot(id=f"tv-{i + 1:04d}", source_id="tv", start_t=t, end_t=t + 2.0,
                          angle=("closeup", "wide")[i % 2], confidence=0.9))
        t, i = t + 2.0, i + 1
    tv = SourceInfo(id="tv", name="Transmisia", angle="broadcast", reference=True,
                    archive=[(0.0, 200.0)])
    inp = EditInput(moment={"id": "moment-0001", "kind": "surge", "start_t": 100.3,
                            "peak_t": 106.0, "end_t": 119.7},
                    profile_id="label", rules=PROFILES["label"], sources=[tv], shots=shots,
                    rhythm=rhythm, audio_source_id="tv")
    ed = plan(inp)
    bounds = [x.start_t for x in ed.cuts[1:]]
    inside = [s.start_t for s in shots if ed.clip_start_t + 0.01 < s.start_t < ed.clip_end_t - 0.01]
    lost = [t for t in inside if min(abs(t - b) for b in bounds) > 0.002]
    assert not lost, (lost, [(x.start_t, x.end_t, x.angle) for x in ed.cuts])
    for x in ed.cuts:  # every cut lies inside one of the director's shots
        sh = [s for s in shots if s.start_t < x.end_t - 0.01 and s.end_t > x.start_t + 0.01]
        assert len(sh) == 1, (x.start_t, x.end_t, [s.id for s in sh])
        assert x.angle == sh[0].angle


# ---------------------------------------------------------------- review A8, no. 2


@pytest.mark.slow
@pytest.mark.parametrize("position", [0.0, 8.0])
def test_a_sound_only_source_started_mid_file_gets_the_true_archive_shift(tmp_path, position):
    """A WAV with a click every 2 s at known times, captured as a sound-only
    source (the capture's own command, archive in AAC): the measured shift must
    put the click where it decodes in the archive, from 0 s and from 8 s."""
    from engine.capture.command import build_command
    from engine.capture.media import ffmpeg_bin, ffprobe_bin
    from engine.render.shift import measure_shift
    sr = 48000
    x = np.zeros(sr * 14, dtype=np.float32)
    for t in range(0, 14, 2):
        x[int((t + 0.5) * sr):int((t + 0.5) * sr) + 48] = 0.9
    wav = tmp_path / "mix.wav"
    sf.write(wav, x, sr)
    out = tmp_path / "src"
    for tr in ("archive", "audio"):
        (out / tr).mkdir(parents=True)
    cmd = build_command(ffmpeg_bin(), "file", str(wav), position, 200.0, out, media="audio")
    subprocess.run(cmd, check=True, capture_output=True, timeout=60)
    rows = list(csv.reader(open(out / "archive" / "list.csv")))
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE segments(source_id, track, idx, file, source_start)")
    conn.execute("CREATE TABLE sources(id, media)")
    conn.execute("INSERT INTO sources VALUES ('mix', 'audio')")
    for k, (name, s0, _) in enumerate(rows):
        conn.execute("INSERT INTO segments VALUES ('mix', 'archive', ?, ?, ?)",
                     (k, f"src/archive/{name}", float(s0)))
    src = c.Source(id="mix", name="Mixul", input_kind="file", uri=str(wav), angle="unknown",
                   rights="own", start_position_s=position, offset_s=-position,
                   sync_confidence=0, sync_state="locked", capture_state="ended")
    shift = measure_shift(conn, tmp_path, src)
    # where the click at 8.5 s (or 0.5 s) of the file really is in the archive
    files = "|".join(str(out / "archive" / r[0]) for r in rows)
    probe = subprocess.run([ffmpeg_bin(), "-v", "error", "-copyts", "-i", f"concat:{files}",
                            "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                           capture_output=True, timeout=60).stdout
    y = np.frombuffer(probe, dtype=np.float32)
    first = subprocess.run([ffprobe_bin(), "-v", "error",
                            "-select_streams", "a:0", "-show_entries", "frame=pts_time",
                            "-read_intervals", "%+#1", "-of", "csv=p=0", f"concat:{files}"],
                           capture_output=True, text=True, timeout=30).stdout.split()[0]
    click = float(first) + int(np.argmax(np.abs(y) > 0.3)) / sr
    true_t = position + 0.5
    assert abs((click - true_t) - shift) < 0.001, (shift, click - true_t)
