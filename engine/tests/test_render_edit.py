"""Block A8: an edit rendered into a clip. Fast tests: the cumulative frame
boundaries (backlog A2, no. 5), the crop, the grade, the render order. The
slow tests (an edit of two generated sources whose every frame tells its source
by colour and its frame number by luma; the render process) are in
test_render_live.py, on the evening that module already captures."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from engine.core import contract as c
from engine.render import edit as re_

FPS = 30


def cut(src, a, b, **kw):
    return c.Cut(source_id=src, start_t=a, end_t=b, angle="wide", beats=2, visibility=1.0,
                 crop=[c.CropKey(t=a, cx=0.5, cy=0.5, w=0.316)], **kw)


def edit(bounds, sources, t0=None, **kw):
    t0 = bounds[0] if t0 is None else t0
    cuts = [cut(s, a, b) for s, a, b in zip(sources, bounds, bounds[1:])]
    return c.Edit(id="edit-0001", moment_id="moment-0001", profile_id="label",
                  clip_start_t=t0, clip_end_t=bounds[-1], audio_source_id="a", cuts=cuts, **kw)


def test_frame_counts_come_from_cumulative_boundaries():
    """Backlog A2, no. 5: 8 cuts over 30 s, each 3.75 s = 112.5 frames. Rounding
    each cut gives 8 x 112 = 896 or 8 x 113 = 904; the boundaries rounded
    from the clip start give exactly 900, and no boundary is off by more than half
    a frame from the edit's time."""
    b = [100.0 + 3.75 * i for i in range(9)]
    ed = edit(b, ["a", "b"] * 4)
    ks = re_.frame_bounds(ed)
    assert ks[-1] == 900 and sum(np.diff(ks)) == 900
    for k, t in zip(ks, b):
        assert abs(k / FPS - (t - b[0])) <= 0.5 / FPS + 1e-9
    per_cut = sum(round((y - x) * FPS) for x, y in zip(b, b[1:]))
    assert per_cut != 900  # the old way drifts


def test_boundaries_off_the_frame_grid_and_a_clip_start_off_it():
    b = [10.013, 11.37, 13.0071, 17.4449, 30.013]
    ks = re_.frame_bounds(edit(b, ["a", "b", "a", "b"]))
    assert ks == [0, round(1.357 * 30), round(2.9941 * 30), round(7.4319 * 30), 600]


def test_crop_box_is_9_16_inside_the_picture():
    assert re_.crop_box(c.CropKey(t=0, cx=0.5, cy=0.5, w=0.316), 1280, 720) == (404, 720, 438, 0)
    w, h, x, y = re_.crop_box(c.CropKey(t=0, cx=0.98, cy=0.5, w=0.316), 1280, 720)
    assert x + w <= 1280 and (w, h) == (404, 720)
    assert re_.crop_box(None, None, None) is None


def test_grade_follows_the_profile_thresholds():
    from engine.core.fixtures import load_profiles
    label = {p.id: p for p in load_profiles()}["label"]
    assert re_.grade({"score_total": 82.6, "confidence": 1.0}, label) == c.ClipStatus.ready
    assert re_.grade({"score_total": 48.4, "confidence": 0.76}, label) == c.ClipStatus.review
    assert re_.grade({"score_total": 75.0, "confidence": 0.5}, label) == c.ClipStatus.review


def test_the_render_queue_puts_ready_before_review(tmp_path):
    """Card A8, step 4: one render at a time, the "gata" ones first."""
    from engine.capture.evening import Evening
    from engine.core import db
    from engine.render.live import Renderer
    ev = Evening(tmp_path / "ev")
    with db.write(ev.conn):
        for i, (score, conf) in enumerate([(48.0, 0.8), (82.0, 0.9), (60.0, 0.9), (90.0, 0.7)]):
            mid = f"moment-{i + 1:04d}"
            m = {"id": mid, "status": "edited", "score_total": score, "confidence": conf,
                 "start_t": 10.0 * i, "peak_t": 10.0 * i + 5, "end_t": 10.0 * i + 9}
            ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                            (mid, i + 1, i + 1, json.dumps(m)))
            ed = edit([10.0 * i, 10.0 * i + 9], ["a"]).model_copy(
                update={"id": f"edit-{i + 1:04d}", "moment_id": mid})
            ev.conn.execute("INSERT INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                            (ed.id, mid, i + 1, ed.model_dump_json()))
    order = [ed.id for ed, _ in Renderer(ev).queue()]
    assert order == ["edit-0002", "edit-0004", "edit-0001", "edit-0003"]


def test_the_command_is_one_run_with_the_clean_file_and_faded_sound():
    span = lambda: re_.Span([Path("/x/000001.ts")], 10.0, 12.0)  # noqa: E731
    cuts = [re_.CutPlan(None, span(), 60, 0, (404, 720, 438, 0)),
            re_.CutPlan(None, span(), 60, 60, None)]
    cmd = re_.build_edit_command("ffmpeg", cuts, span(), 120)
    fc = cmd[cmd.index("-filter_complex") + 1]
    # A10: the run writes clean.mp4 only; final.mp4 is the text layer burnt over it
    assert cmd.count("-i") == 3 and cmd[-1] == "clean.mp4" and "final.mp4" not in cmd
    assert "concat=n=2:v=1:a=0" in fc and "trim=end_frame=60" in fc
    assert "afade=t=in:st=0:d=0.08" in fc and "afade=t=out:st=3.920000:d=0.08" in fc
    assert fc.count("subtitles=") == 0  # the clean file has no text
