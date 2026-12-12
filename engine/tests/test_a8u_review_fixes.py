"""Block A8U, the review fixes on the road from a source to a clip. Every test
here failed on the code of `a8` before its fix:
- review A8, no. 1: a failure outside ClipError (poster, verification timeout,
  missing program) no longer kills the render process; the main ffmpeg run has
  a time bound;
- review A8, no. 4: an edit that ends exactly where the archive ends is
  rendered, not refused for half a frame of rounding;
- review A7, no. 1: a moment after the end of the reference sound (or over a
  hole in it) does not crash the brain; the edit keeps to continuous sound;
- review A7, no. 3: the edit's inputs are read in one snapshot of the database.
"""
from __future__ import annotations

import json
import subprocess
import time

import pytest

from engine.core import contract as c
from engine.core import db
from engine.journal import store as journal_store


# ---------------------------------------------------------------- review A8, no. 1


def _edited_moments(ev, n=2):
    from engine.tests.test_render_edit import edit
    with db.write(ev.conn):
        for i in range(n):
            mid = f"moment-{i + 1:04d}"
            m = {"id": mid, "status": "edited", "score_total": 80.0, "confidence": 0.9,
                 "start_t": 10.0 * i, "peak_t": 10.0 * i + 5, "end_t": 10.0 * i + 9, "reason": "x"}
            ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                            (mid, i + 1, i + 1, json.dumps(m)))
            ed = edit([10.0 * i, 10.0 * i + 9], ["a"]).model_copy(
                update={"id": f"edit-{i + 1:04d}", "moment_id": mid})
            ev.conn.execute("INSERT INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                            (ed.id, mid, i + 1, ed.model_dump_json()))


@pytest.mark.parametrize("failure", [
    subprocess.CalledProcessError(1, ["ffmpeg", "-i", "final.mp4", "poster.jpg"]),
    subprocess.TimeoutExpired(["ffprobe", "final.mp4"], 60),
    FileNotFoundError(2, "No such file or directory", "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"),
])
def test_a_failure_outside_clip_error_is_retried_then_dropped_and_the_process_goes_on(
        tmp_path, monkeypatch, failure):
    from engine.capture.evening import Evening
    from engine.render import edit as render_edit
    from engine.render import live as render_live
    ev = Evening(tmp_path / "ev")
    _edited_moments(ev)
    rendered = []

    def fake(conn, root, ed, m, sources, prof, now_t=None, clip_id=None, check=None):
        if ed.id == "edit-0001":
            raise failure
        rendered.append(ed.id)
        raise render_live.ClipError("oprit aici de test")
    monkeypatch.setattr(render_edit, "render_edit", fake)
    monkeypatch.setattr(render_live, "RETRY_S", 0.0)
    r = render_live.Renderer(ev)
    for _ in range(8):  # on a8 the first step raised out of the process
        r.step()
    assert r.failures["edit-0001"][0] == render_live.RETRIES
    assert rendered, "the next edit never got its turn"
    row = json.loads(ev.conn.execute("SELECT data FROM moments WHERE id='moment-0001'").fetchone()[0])
    assert row["status"] == "dropped" and row["reason"].startswith("Clipul nu a ieșit: "), row
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("se reîncearcă" in t for t in text), text
    assert store_free(ev)


def store_free(ev) -> bool:
    from engine.queue import store
    return store.render_busy(ev.conn) is None


def test_a_stuck_ffmpeg_is_stopped_and_the_render_fails_with_a_reason(tmp_path, monkeypatch):
    """The main run is bounded: an ffmpeg that never ends is killed."""
    from engine.render import edit as render_edit
    from engine.render.clip import ClipError, Span
    from engine.tests.test_render_edit import edit
    stuck = tmp_path / "ffmpeg"
    stuck.write_text("#!/bin/sh\nexec sleep 600\n")
    stuck.chmod(0o755)
    ed = edit([10.0, 12.0], ["a"])
    monkeypatch.setattr(render_edit, "check_render_tools", lambda: str(stuck))
    monkeypatch.setattr(render_edit, "RUN_TIMEOUT_MIN_S", 1.5)
    monkeypatch.setattr(render_edit, "RUN_TIMEOUT_PER_S", 0.1)
    from engine.capture.evening import Evening, make_source
    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "a", "uri": "a.mp4", "offset_s": 0.0})
    plan = render_edit.CutPlan(src, Span([tmp_path / "x.ts"], 10.0, 12.0), 60, 0, None)
    monkeypatch.setattr(render_edit, "plan_cuts", lambda *a: ([plan], plan.span, [0, 60]))
    t = time.monotonic()
    with pytest.raises(ClipError, match="nu a terminat"):
        render_edit.render_edit(ev.conn, ev.root, ed, {"end_t": 12.0, "peak_t": 11.0}, [src],
                                _label(), clip_id="clip-0001")
    assert time.monotonic() - t < 15
    assert not list((ev.root / "clips").glob(".tmp-*"))


def _label():
    from engine.core.fixtures import load_profiles
    return {p.id: p for p in load_profiles()}["label"]


# ---------------------------------------------------------------- review A8, no. 4


def test_an_edit_ending_exactly_at_the_end_of_the_archive_is_rendered(tmp_path):
    """20.020 s rounds to 601 frames (20.033 s); the archive ends at the edit's
    end. On a8 the plan asked for 13 ms more than the archive has and failed."""
    from engine.capture.evening import Evening, make_source
    from engine.render import edit as render_edit
    from engine.tests.test_render_edit import edit
    ev = Evening(tmp_path / "ev")
    for sid in ("a", "m"):
        src = make_source({"id": sid, "uri": f"{sid}.mp4", "offset_s": 0.0})
        ev.save_source(src, media="av")
    with db.write(ev.conn):
        for sid in ("a", "m"):
            for i in range(60):
                ev.conn.execute(
                    "INSERT INTO segments(source_id, track, idx, source_start, source_end, start_t, "
                    "end_t, file) VALUES (?, 'archive', ?, ?, ?, ?, ?, ?)",
                    (sid, i, 2.0 * i, 2.0 * i + 2, 2.0 * i, 2.0 * i + 2, f"{sid}/{i:06d}.ts"))
        db.set_meta(ev.conn, "archive_shift", {"a": 0.0, "m": 0.0})
    ed = edit([99.98, 110.0, 120.0], ["a", "a"]).model_copy(update={"audio_source_id": "m"})
    srcs = {s.id: s for s in ev.sources()}
    cuts, sound, ks = render_edit.plan_cuts(ev.conn, ev.root, ed, srcs)
    assert ks[-1] == 601
    assert abs(sound.src_end - (99.98 + 601 / 30)) < 1e-6  # the sound is asked to the last frame
    assert cuts[-1].frames == ks[-1] - ks[1]
    # a real lack of coverage (more than half a frame) is still refused
    late = edit([99.98, 110.0, 120.2], ["a", "a"]).model_copy(update={"audio_source_id": "m"})
    with pytest.raises(render_edit.ClipError):
        render_edit.plan_cuts(ev.conn, ev.root, late, srcs)
    # the short last frame is absorbed in the render: the picture repeats its last frame
    cmd = render_edit.build_edit_command("ffmpeg", cuts, sound, ks[-1])
    assert cmd[cmd.index("-filter_complex") + 1].count("tpad=stop_mode=clone") == len(cuts)


def _stage_only():
    from engine.edit.plan import EditInput, Rhythm, SourceInfo
    beats = [round(0.11 + k * 60.0 / 109, 3) for k in range(int(240 * 109 / 60))]
    srcs = [SourceInfo(id=i, name=n, angle=a, reference=(i == "cam1"), archive=[(0.0, 240.0)])
            for i, n, a in (("cam1", "Camera 1", "wide"), ("cam3", "Camera 3", "closeup"))]
    m = {"id": "moment-0001", "kind": "surge", "start_t": 87.5, "peak_t": 95.0, "end_t": 102.5}
    return EditInput(moment=m, profile_id="label", rules={"min_len_s": 15, "max_len_s": 35,
                                                          "borrowed_shots": False},
                     sources=srcs, shots=[], rhythm=Rhythm(beats=beats, downbeats=beats[::4],
                                                           tempo=109.0),
                     audio_source_id="cam1")


# ---------------------------------------------------------------- review A7, no. 1


def test_a_moment_after_the_end_of_the_reference_sound_is_refused_not_a_crash():
    inp = _stage_only()
    inp.sources[0].archive = [(0.0, 90.0)]  # the reference's sound ends at 90 s
    inp.moment = {**inp.moment, "start_t": 100.0, "peak_t": 108.0, "end_t": 120.0, "kind": "speech"}
    from engine.edit.plan import EditError, plan
    with pytest.raises(EditError, match="sunetul serii"):
        plan(inp)


def test_a_hole_in_the_reference_sound_bounds_the_clip():
    from engine.edit.plan import plan
    inp = _stage_only()
    inp.sources[0].archive = [(0.0, 91.0), (93.0, 240.0)]  # a 2 s hole before the peak
    ed = plan(inp)
    assert ed.clip_start_t >= 93.0 - 1e-6, ed.clip_start_t
    assert ed.clip_end_t <= 240.0


# ---------------------------------------------------------------- review A7, no. 3


def test_the_edit_inputs_are_read_in_one_snapshot(tmp_path, monkeypatch):
    """A sync update lands between the read of the sources and the read of the
    shots: with one snapshot the edit sees the old offset with the old shots."""
    import sqlite3

    from engine.capture.evening import Evening
    from engine.edit import data as edit_data
    from engine.tests.test_edit import _evening_with_coverage
    ev = _evening_with_coverage(tmp_path, monkeypatch)
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                        ("moment-0001", 1, 1, json.dumps(
                            {"id": "moment-0001", "kind": "surge", "start_t": 120.0, "peak_t": 128.0,
                             "end_t": 140.0, "status": "ready", "score": {}})))
    other = sqlite3.connect(str(ev.root / "greffier.db"), isolation_level=None)
    real_sources = Evening.sources
    seen = {}

    def sources_then_resync(self):
        out = real_sources(self)
        if not seen:
            seen["offset"] = out[0].offset_s
            other.execute("BEGIN IMMEDIATE")
            other.execute("UPDATE sources SET offset_s = COALESCE(offset_s, 0) + 5")
            other.execute("UPDATE shots SET start_t = start_t + 5, end_t = end_t + 5")
            other.execute("UPDATE segments SET start_t = start_t + 5, end_t = end_t + 5")
            other.execute("COMMIT")
        return out
    monkeypatch.setattr(Evening, "sources", sources_then_resync)
    captured = {}
    real_plan = edit_data.plan

    def keep(inp):
        captured["inp"] = inp
        return real_plan(inp)
    monkeypatch.setattr(edit_data, "plan", keep)
    edit_data.make_edit(ev, "moment-0001")
    inp = captured["inp"]
    first = min(s.start_t for s in inp.shots)
    assert first == pytest.approx(0.0), first  # the shots as they were with the old offset
    assert inp.sources[0].offset_s == pytest.approx(seen["offset"])
    assert inp.sources[0].archive[0][0] == pytest.approx(0.0)
    other.close()
