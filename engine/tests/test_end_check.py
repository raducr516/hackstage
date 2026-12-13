"""End-check: the look past the clip's end, in the same request as the judge's
frames. The rule (how much later the end moves), the request (frames marked as
after the end, never counted as frames of the clip, one more structured answer),
every way out that leaves the clip as before, and the single redo that carries the
later end. No test calls the API: the backends are fakes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine.core import contract as c
from engine.core import db
from engine.judge import judge_clip
from engine.judge.backend import (SCHEMA, Answer, ClaudeBackend, Frame, normalise_after,
                                  schema_with_after)
from engine.judge.config import load_config
from engine.judge.rules import end_extension
from engine.tests.test_aw import _evening, _fake_render, _good
from engine.tests.test_judge import EDIT, OK_FACE, Fake, ans, clip_dir  # noqa: F401  (fixture)

CFG = {"max_extend_s": 6.0, "end_margin_s": 0.5, "min_extend_s": 1.0}


# ---------------------------------------------------------------- the rule


@pytest.mark.parametrize("answer,expected", [
    (None, 0.0),
    ({"ends_mid_action": False, "continues_s": 4.0, "what": ""}, 0.0),
    ({"ends_mid_action": True, "continues_s": 0.0, "what": "x"}, 0.0),
    ({"ends_mid_action": True, "continues_s": 0.3, "what": "x"}, 0.0),   # under min_extend_s
    ({"ends_mid_action": True, "continues_s": 3.0, "what": "x"}, 3.5),   # + the margin
    ({"ends_mid_action": True, "continues_s": 20.0, "what": "x"}, 6.0),  # at most max_extend_s
])
def test_the_extension_is_the_rest_time_plus_a_margin_capped(answer, expected):
    assert end_extension(answer, CFG) == pytest.approx(expected)


def test_a_missing_or_broken_answer_is_no_answer():
    assert normalise_after({"frames": []}) is None
    assert normalise_after({"after_end": {"ends_mid_action": "yes", "continues_s": 2}}) is None
    assert normalise_after({"after_end": {"ends_mid_action": True, "continues_s": True}}) is None
    got = normalise_after({"after_end": {"ends_mid_action": True, "continues_s": 2, "what": " merge  spre public "}})
    assert got == {"ends_mid_action": True, "continues_s": 2.0, "what": "merge spre public"}


# ---------------------------------------------------------------- the request


def test_the_request_marks_the_after_frames_and_asks_one_more_question(tmp_path, monkeypatch):
    jpg = tmp_path / "a.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    b = ClaudeBackend(load_config())
    plain = b.build_request([Frame(0, jpg)])
    assert plain["output_config"]["format"]["schema"] == SCHEMA       # unchanged without them
    assert not any("after the end" in x.get("text", "") for x in plain["messages"][0]["content"])
    req = b.build_request([Frame(0, jpg), Frame(1, jpg)], after=[(1.5, jpg), (3.5, jpg)])
    content = req["messages"][0]["content"]
    texts = [x["text"] for x in content if x["type"] == "text"]
    assert sum(1 for x in content if x["type"] == "image") == 4
    assert [t for t in texts if t.startswith("After the end of the clip")] == [
        "After the end of the clip, picture 1 (+1.5 s, not a frame of the clip):",
        "After the end of the clip, picture 2 (+3.5 s, not a frame of the clip):"]
    assert texts[-1] == "Answer for all 2 frames."                     # only the clip's frames
    assert req["output_config"]["format"]["schema"] == schema_with_after()
    assert req["system"] == plain["system"]                           # the cached part is the same
    assert str(tmp_path) not in json.dumps(req)                       # no file names leave


class Looks(Fake):
    """A fake backend that can look past the end."""
    looks_after = True

    def __init__(self, after=None, **kw):
        super().__init__(**kw)
        self.after_answer = after
        self.after_seen = []

    def ask(self, frames, timeout_s, after=None):
        got = super().ask(frames, timeout_s)
        self.after_seen.append(list(after or []))
        return Answer(got.answers, got.usage, got.cost_usd, got.latency_s,
                      after=self.after_answer if after else None)


def after_points(clip_dir):
    f = str(Path(clip_dir) / "clean.mp4")
    return [{"dt": 1.5, "file": f, "pts": 1.0}, {"dt": 3.5, "file": f, "pts": 3.0},
            {"dt": 5.5, "file": f, "pts": 5.0}]


def test_the_after_frames_go_in_the_same_request_and_are_never_frames_of_the_clip(clip_dir, tmp_path):
    fb = Looks({"ends_mid_action": True, "continues_s": 3.0, "what": "merge spre public"},
               per_cut={1: ans(slate=True, shows="slate")})
    v = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path,
                   after=after_points(clip_dir))
    assert len(fb.calls) == 1 and len(fb.after_seen[0]) == 3          # one request
    assert all(f.cut in (0, 1, 2) for f in fb.calls[0])
    assert sum(len(cut["frames"]) for cut in v["cuts"]) == len(fb.calls[0])
    assert v["verdict"] == "de refăcut" and v["replace_cuts"] == [1]  # the frame rule as before
    assert v["end_check"]["asked"] and v["end_check"]["extend_s"] == pytest.approx(3.5)
    # the same file again: the stored verdict keeps the answer, no new request
    v2 = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path,
                    after=after_points(clip_dir))
    assert len(fb.calls) == 1 and v2["end_check"]["extend_s"] == pytest.approx(3.5)


@pytest.mark.parametrize("case", ["off", "no_points", "unreadable", "no_field", "plain_backend",
                                  "short_budget"])
def test_every_way_out_leaves_the_clip_as_before(clip_dir, tmp_path, case):
    cfg = load_config()
    after = after_points(clip_dir)
    fb = Looks({"ends_mid_action": True, "continues_s": 3.0, "what": "x"})
    if case == "off":
        cfg["end_check"] = False
    elif case == "no_points":
        after = None
    elif case == "unreadable":
        after = [dict(p, file=str(tmp_path / "missing.ts")) for p in after]
    elif case == "no_field":
        fb = Looks(None)
    elif case == "plain_backend":
        fb = Fake()
    elif case == "short_budget":
        cfg.update(budget_s=10.0, estimate_base_s=0.0, extract_reserve_s=0.0)
        fb = Looks({"ends_mid_action": True, "continues_s": 3.0, "what": "x"}, est=0.5)
        # 18 frames x 0.5 s = 9 s fit; three more after the end do not
    v = judge_clip(clip_dir, EDIT, cfg=cfg, backend=fb, store_dir=tmp_path, after=after)
    assert v["verdict"] == "bun"
    assert float((v.get("end_check") or {}).get("extend_s") or 0.0) == 0.0
    if case in ("off", "no_points", "plain_backend", "unreadable", "short_budget"):
        assert not any(getattr(fb, "after_seen", [[]])[0]) if hasattr(fb, "after_seen") else True


# ---------------------------------------------------------------- the single redo


def _with_end(v, extend_s, what="artistul merge spre public"):
    return dict(v, end_check={"asked": True, "ends_mid_action": True, "continues_s": extend_s - 0.5,
                              "what": what, "extend_s": extend_s})


def test_a_good_clip_that_ends_mid_action_is_redone_once_with_a_later_end(tmp_path, monkeypatch):
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made, wishes = [], []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))

    def make_edit(ev_, moment_id, timings=None, forbidden=None, wish=None, **kw):
        wishes.append((forbidden, wish))
        old = edit_data.edits(ev_.conn)[0]
        end = float(wish["window"][1])
        cuts = list(old.cuts)
        cuts[-1] = cuts[-1].model_copy(update={"end_t": end})
        return old.model_copy(update={"cuts": cuts, "clip_end_t": end})
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    r = rl.Renderer(ev, judge=True)
    first = edit_data.edits(ev.conn)[0]
    seen = []

    def judge(tmp, ed, clip_id):
        seen.append(ed.id)
        return _with_end(_good(), 3.5)          # the second judgement says the same: never used
    monkeypatch.setattr(r, "_judge", judge)
    clip = r.step()
    assert seen == [first.id, first.id + "-r"] and len(made) == 2         # one redo, no third
    forbidden, wish = wishes[0]
    assert forbidden is None and wish["window"] == [first.clip_start_t, first.clip_end_t + 3.5]
    assert wish["end_snap_max"] == pytest.approx(first.clip_end_t + 6.0)
    assert clip.edit_id == first.id + "-r" and clip.status == c.ClipStatus.ready
    assert clip.judge.attempt == 2 and clip.judge.first_verdict == "good"
    assert "l-am prelungit cu 3,5 s" in clip.judge.reason
    texts = [json.loads(x["data"])["text"] for x in ev.conn.execute("SELECT data FROM journal")]
    assert any("Clipul se oprea în mijlocul acțiunii (artistul merge spre public): l-am prelungit "
               "cu 3,5 s." in t for t in texts)
    assert r.step() is None


def test_the_whole_clip_never_passes_the_hard_maximum(tmp_path):
    from engine.render import live as rl
    ev = _evening(tmp_path)
    r = rl.Renderer(ev, judge=True)
    from engine.tests.test_render_edit import edit
    long = edit([0.0, 10.0, 24.0], ["a", "a"])
    got = r.extension(long, _with_end(_good(), 6.0))
    assert got["window"] == [0.0, 26.0] and got["top"] == 26.0
    assert r.extension(edit([0.0, 10.0, 26.0], ["a", "a"]), _with_end(_good(), 6.0)) is None
    assert r.extension(long.model_copy(update={"id": "edit-0001-r"}), _with_end(_good(), 6.0)) is None
    assert r.extension(long, dict(_good(), verdict="necontrolat", end_check={"extend_s": 3})) is None


def test_no_later_footage_the_good_clip_enters_at_once(tmp_path, monkeypatch):
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made = []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))
    monkeypatch.setattr(edit_data, "make_edit",
                        lambda ev_, mid, timings=None, forbidden=None, **kw: edit_data.edits(ev_.conn)[0])
    r = rl.Renderer(ev, judge=True)
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: _with_end(_good(), 3.5))
    clip = r.step()
    assert len(made) == 1 and clip.edit_id == "edit-0001" and clip.status == c.ClipStatus.ready
    assert clip.judge.verdict == "good" and clip.judge.attempt == 1


def test_after_points_only_for_a_first_edit_with_the_check_on(tmp_path):
    from engine.render import live as rl
    from engine.tests.test_render_edit import edit
    ev = _evening(tmp_path)
    r = rl.Renderer(ev, judge=True)
    ed = edit([0.0, 3.0, 9.0], ["a", "a"])
    assert r.after_points(ed, dict(load_config(), end_check=False)) is None
    assert r.after_points(ed.model_copy(update={"id": "edit-0001-r"}), load_config()) is None
    assert r.after_points(ed, load_config()) is None      # nothing recorded after the end


def test_after_frames_are_read_on_the_segment_own_timestamps(tmp_path):
    """An archive segment starts at its source time, not at 0 (the live run's first
    try sent nothing because the timestamps were shifted to 0)."""
    import subprocess
    from engine.capture.media import ffmpeg_bin
    from engine.judge.frames import extract_after
    seg = tmp_path / "000011.ts"
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=320x180:rate=25:duration=2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-output_ts_offset", "22.0", "-f", "mpegts", str(seg)],
                   check=True)
    got = extract_after([{"dt": 1.5, "file": str(seg), "pts": 22.5},
                         {"dt": 3.5, "file": str(seg), "pts": 99.0}], 160, tmp_path / "out")
    assert [dt for dt, _ in got] == [1.5]                 # the point past the segment is left out
    assert got[0][1].stat().st_size > 0
