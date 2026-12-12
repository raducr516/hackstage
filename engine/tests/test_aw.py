"""Block AW, "Legarea ultimului cuvânt": the one client and its ledger (review AV
no. 2, review A9T no. 2), the judge's one deadline (review AV no. 4), the
real-call test's own opt-in (review AV no. 1), Claude's stored answers of one
evening only (review A9T no. 1), a whole answer checked before it is kept
(review A9T no. 3), the redo of a clip in the render process, and the
advisory defect read from the answer about who sings. No test calls the API:
the SDK client is a fake everywhere."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine.core import claude
from engine.core import contract as c
from engine.core import db
from engine.edit import vision
from engine.judge import judge_clip
from engine.judge.config import load_config
from engine.tests.test_judge import EDIT, OK_FACE, Fake, ans, clip_dir  # noqa: F401  (fixture)


class FakeClient:
    """The SDK's client, faked: records every request, answers with `answer`."""

    def __init__(self, answer=None, stop="end_turn", sleep=0.0, usage=(1000, 200), during=None):
        self.answer = answer if answer is not None else {"frames": []}
        self.stop, self.sleep, self.usage, self.during = stop, sleep, usage, during
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def with_options(self, **_):
        return self

    def _create(self, **req):
        self.calls.append(req)
        if self.during:
            self.during()
        if self.sleep:
            time.sleep(self.sleep)
        return SimpleNamespace(
            stop_reason=self.stop,
            content=[SimpleNamespace(type="text", text=json.dumps(self.answer))],
            usage=SimpleNamespace(input_tokens=self.usage[0], output_tokens=self.usage[1],
                                  cache_read_input_tokens=0, cache_creation_input_tokens=0))


@pytest.fixture
def live(tmp_path, monkeypatch):
    """Calls switched on (D8 "da", a fake key), a fresh ledger, a fake client."""
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no real client")))
    monkeypatch.delenv("GREFFIER_NO_CALLS", raising=False)
    monkeypatch.setenv("GREFFIER_D8", "da")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")
    monkeypatch.setenv("GREFFIER_LEDGER", str(tmp_path / "ledger.db"))
    monkeypatch.setattr(claude, "_BLOCKED", None)
    fake = FakeClient()
    monkeypatch.setattr(claude, "make_client", lambda: fake)
    claude.reset_client()
    yield fake
    claude.reset_client()


REQ = {"model": claude.MODEL, "max_tokens": 1000, "system": "x",
       "messages": [{"role": "user", "content": [{"type": "text", "text": "y"}]}]}


# ---------------------------------------------------------------- the one ledger (review AV no. 2)


def test_vision_and_judge_spend_add_up_in_one_ledger_under_one_cap(live, monkeypatch):
    live.answer = {"ok": True}
    claude.request("vision", REQ, 10)
    claude.request("judge", REQ, 10)
    total, _, n, per = claude.spent()
    one = claude.cost_usd({"input_tokens": 1000, "output_tokens": 200})
    assert n == 2 and total == pytest.approx(2 * one)
    assert per == {"vision": pytest.approx(one), "judge": pytest.approx(one)}
    # the cap applies to the sum: room for one more request of either use, not two
    monkeypatch.setattr(claude, "CAP_TOTAL_USD", 2 * one + claude.estimate_usd(REQ) + 1e-6)
    claude.request("judge", REQ, 10)
    with pytest.raises(claude.ClaudeError, match="plafonul"):
        claude.request("vision", REQ, 10)
    assert len(live.calls) == 3


def test_the_amount_is_reserved_before_the_request_leaves(live):
    seen = {}
    live.answer = {"ok": True}
    live.during = lambda: seen.update(spent=claude.spent()[0])
    claude.request("judge", REQ, 10)
    assert seen["spent"] == pytest.approx(claude.estimate_usd(REQ))   # reserved while in flight
    assert claude.spent()[0] == pytest.approx(claude.cost_usd({"input_tokens": 1000,
                                                              "output_tokens": 200}))


def test_concurrent_requests_cannot_pass_the_cap_together(live, monkeypatch):
    live.answer = {"ok": True}
    live.sleep = 0.3
    monkeypatch.setattr(claude, "CAP_TOTAL_USD", 1.5 * claude.estimate_usd(REQ))
    errors = []

    def one():
        try:
            claude.request("judge", REQ, 10)
        except claude.ClaudeError as e:
            errors.append(str(e))
    ts = [threading.Thread(target=one) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(live.calls) == 1 and len(errors) == 1 and "plafonul" in errors[0]


def test_a_failed_ledger_write_blocks_every_further_call(live, monkeypatch):
    live.answer = {"ok": True}
    real = claude._ledger

    def broken():
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(claude, "settle", lambda *a, **k: (claude._block("decontare: disk"), 0.0)[1])
    claude.request("judge", REQ, 10)          # sent; its settlement could not be written
    assert len(live.calls) == 1
    ok, why = claude.allowed("vision")
    assert not ok and "registrul" in why
    with pytest.raises(claude.ClaudeError):
        claude.request("vision", REQ, 10)
    assert len(live.calls) == 1
    # a reservation that cannot be written: nothing leaves either
    monkeypatch.setattr(claude, "_BLOCKED", None)
    monkeypatch.setattr(claude, "_ledger", broken)
    with pytest.raises(claude.ClaudeError):
        claude.request("judge", REQ, 10)
    assert len(live.calls) == 1
    monkeypatch.setattr(claude, "_ledger", real)


def test_no_call_without_the_switches(live, monkeypatch):
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    assert not claude.allowed("judge")[0]
    monkeypatch.setenv(claude.OPT_IN_ENV, "1")   # the measuring tool's typed switch: never in pytest
    assert not claude.allowed("judge")[0]
    monkeypatch.delenv("GREFFIER_NO_CALLS")
    monkeypatch.setenv("GREFFIER_D8", "nu")
    assert "D8" in claude.allowed("judge")[1]
    monkeypatch.setenv("GREFFIER_D8", "da")
    monkeypatch.setenv("GREFFIER_JUDGE", "0")
    assert not claude.allowed("judge")[0] and claude.allowed("vision")[0]
    assert live.calls == []


def test_a_late_answer_is_dropped_and_still_counted(live):
    live.answer = {"ok": True}
    live.sleep = 1.3
    with pytest.raises(claude.ClaudeError, match="după termen"):
        claude.request("judge", REQ, 10, deadline=time.monotonic() + 1.1)
    assert claude.spent()[0] == pytest.approx(claude.cost_usd({"input_tokens": 1000,
                                                              "output_tokens": 200}))


# ---------------------------------------------------------------- one deadline (review AV no. 4)


def test_slow_frame_extraction_is_cut_by_the_one_deadline(clip_dir, tmp_path, monkeypatch):
    from engine.judge import judge as jj
    given = {}

    def slow_extract(clip, times, w, h, out_dir, timeout_s=60.0):
        given["timeout"] = timeout_s
        time.sleep(min(timeout_s, 5.0))
        raise subprocess.TimeoutExpired(["ffmpeg"], timeout_s)
    monkeypatch.setattr(jj, "extract", slow_extract)
    t0 = time.monotonic()
    v = judge_clip(clip_dir, EDIT, cfg=load_config(budget_s=2.5, estimate_base_s=0.1,
                                                   estimate_frame_s=0.01, extract_reserve_s=0.1),
                   backend=Fake(), store_dir=tmp_path)
    took = time.monotonic() - t0
    assert v["verdict"] == "necontrolat" and "timpul" in v["reason"]
    assert given["timeout"] <= 2.5 and took < 3.0


def test_an_answer_after_the_budget_is_dropped(clip_dir, tmp_path):
    class Late(Fake):
        def ask(self, frames, timeout_s):
            time.sleep(timeout_s + 0.3)
            return super().ask(frames, timeout_s)
    late = Late({0: ans(slate=True)})
    v = judge_clip(clip_dir, EDIT, cfg=load_config(budget_s=2.0, estimate_base_s=0.1,
                                                   estimate_frame_s=0.01, extract_reserve_s=0.1),
                   backend=late, store_dir=tmp_path)
    assert late.calls and v["verdict"] == "necontrolat" and "timpul" in v["reason"]
    assert not list(tmp_path.glob("judge-*.json"))


def test_the_renderer_is_never_held_past_the_budget(clip_dir, monkeypatch):
    from engine.judge import backend as jb
    from engine.render import live as rl

    class Hang(Fake):
        def ask(self, frames, timeout_s):
            time.sleep(30)
    monkeypatch.setattr(jb, "shared_backend", lambda cfg, conn=None: Hang())
    from engine.tests.test_render_edit import edit
    ed = edit([100.0, 102.0, 105.0, 106.0], ["cam1", "cam3", "cam4"])
    t0 = time.monotonic()
    v = rl.judge_bounded(clip_dir, ed, None, load_config(budget_s=1.5), None, "clip-0001")
    assert v["verdict"] == "necontrolat" and time.monotonic() - t0 < 2.8


# ---------------------------------------------------------------- the real-call test (review AV no. 1)


def test_the_real_call_test_asks_for_the_opt_in_itself(monkeypatch):
    from engine.tests import test_judge
    called = []
    monkeypatch.setattr(test_judge, "judge_clip", lambda *a, **k: called.append(1))
    no = SimpleNamespace(config=SimpleNamespace(invocation_params=SimpleNamespace(
        args=("-m", "slow", "--noconftest"))))
    with pytest.raises(pytest.skip.Exception):
        test_judge.test_real_call_on_the_slate_clip(Path("/nonexistent"), no)
    assert called == []


# ---------------------------------------------------------------- Claude's table of the cameras (review A9T)


def _answer(views_extra=None, drop=None):
    """AQ: the shape one request answers in (a state per performer and instant)."""
    views = [{"camera": "cam1", "i": i, "shows": "face", "who": ["A"], "face_visible": True,
              "face_whole": True, "crops": ["A"]} for i in range(3)]
    if drop:
        del views[1][drop]
    return {"performers": [{"id": "A", "looks": "părul lung"}],
            "states": [{"i": i, "performer": "A", "state": "singing"} for i in range(3)], "views": views}


@pytest.fixture
def seeing(live, tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "2026-12-12T18:00:00+02:00")
    from engine.tests.test_a9t import _source
    src = _source()
    monkeypatch.setattr(vision, "pictures", lambda conn, root, cams, times, n: (
        [[{"type": "text", "text": "x"}, {"type": "image", "source": {}}] for _ in times],
        {"cam1": {0: [], 1: [], 2: []}}, []))
    monkeypatch.setattr(vision, "instants", lambda a, b, every, most: [1.0, 3.0, 5.0])
    return conn, [src], live, tmp_path


def test_a9t_no3_an_incomplete_answer_is_not_kept_and_its_cost_is_counted(seeing):
    conn, srcs, fake, root = seeing
    fake.answer = _answer(drop="shows")
    notes = []
    assert vision.look(conn, root, "moment-0001", srcs, 0, 6, note=notes.append) is None
    assert vision.stored(conn, "moment-0001") is None
    assert "măsura locală" in notes[0]
    total, _, n, _ = claude.spent()
    assert n == 1 and total == pytest.approx(claude.cost_usd({"input_tokens": 1000,
                                                              "output_tokens": 200}))


def test_a9t_no1_an_answer_of_another_evening_is_never_used(seeing):
    conn, srcs, fake, root = seeing
    fake.answer = _answer()
    assert vision.look(conn, root, "moment-0001", srcs, 0, 6) is not None
    assert len(fake.calls) == 1
    db.set_meta(conn, "started_at", "2026-12-12T19:00:00+02:00")   # another evening, same folder
    assert vision.stored(conn, "moment-0001") is None
    assert vision.look(conn, root, "moment-0001", srcs, 0, 6) is not None
    assert len(fake.calls) == 2


def test_a9t_no1_a_new_evening_clears_the_answers(tmp_path):
    from engine.capture.evening import Evening
    ev = Evening(tmp_path / "ev")
    vision.ensure_table(ev.conn)
    ev.conn.execute("INSERT INTO vision(moment_id, created_epoch, cost_usd, data) VALUES "
                    "('moment-0001', 0, 0, '{}')")
    ev.reset()
    assert ev.conn.execute("SELECT COUNT(*) FROM vision").fetchone()[0] == 0


def test_a9t_no2_one_claim_per_moment(seeing):
    conn, srcs, fake, root = seeing
    assert vision.claim(conn, "moment-0002") == "mine"
    assert vision.claim(conn, "moment-0002") == "busy"   # a re-edit at the same time: no second request
    fake.answer = _answer()
    vision.release(conn, "moment-0002")
    assert vision.look(conn, root, "moment-0002", srcs, 0, 6) is not None
    assert vision.claim(conn, "moment-0002") == "done"
    assert len(fake.calls) == 1


# ---------------------------------------------------------------- the planner: a cut not used as it was


def test_a_forbidden_cut_is_replaced_or_widened():
    from engine.edit.data import _plan_or_unbanned, keep_out, same_as
    from engine.tests.test_a9t import _three, _vision_three
    from engine.tests.test_edit import plan
    first = plan(_three(_vision_three()))
    x = first.cuts[1]
    forbidden = [(x.source_id, x.start_t, x.end_t)]
    inp = _three(_vision_three(), forbidden=forbidden)
    again = keep_out(_plan_or_unbanned(inp), inp, forbidden)
    assert not any(same_as(y, *forbidden[0]) for y in again.cuts)
    # one camera: nothing can replace it, so it is shown wider
    one = _three(_vision_three())
    one.sources = [s for s in one.sources if s.id in ("mix", "cam1")]
    one.shots = [s for s in one.shots if s.source_id == "cam1"]
    ed = plan(one)
    y = ed.cuts[1]  # AJ: a cut inside the clip (the first shot is never widened)
    one.forbidden = [(y.source_id, y.start_t, y.end_t)]
    banned = list(one.forbidden)
    out = keep_out(_plan_or_unbanned(one), one, banned)
    # AJ: never the strip over a blur for the opening cut; elsewhere it is widened
    assert not any(same_as(z, *banned[0]) for z in out.cuts[1:])
    assert any(z.widened for z in out.cuts) and not out.cuts[0].widened


# ---------------------------------------------------------------- the render process


def _evening(tmp_path):
    from engine.capture.evening import Evening
    from engine.tests.test_render_edit import edit
    ev = Evening(tmp_path / "ev")
    m = {"id": "moment-0001", "status": "edited", "score_total": 80.0, "confidence": 0.9,
         "start_t": 0.0, "peak_t": 5.0, "end_t": 9.0, "reason": "x"}
    ed = edit([0.0, 3.0, 6.0, 9.0], ["a", "a", "a"])
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                        ("moment-0001", 1, 1, json.dumps(m)))
        ev.conn.execute("INSERT INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                        (ed.id, "moment-0001", 1, ed.model_dump_json()))
    return ev


def _fake_render(made):
    from engine.queue import store

    def fake(conn, root, ed, m, sources, prof, now_t=None, clip_id=None, check=None):
        tmp = Path(root) / f"tmp-{ed.id}"
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "clean.mp4").write_bytes(b"not a video")
        made.append(ed)
        try:
            judged, status, extra = check(tmp) if check else (None, None, {})
        except BaseException as exc:  # AM: as render_edit, a render dropped for a redo is kept
            if getattr(exc, "keep_to", None) is not None:
                from engine.render.edit import keep_render
                keep_render(tmp, Path(exc.keep_to), c.Clip(
                    id=clip_id, moment_id=ed.moment_id, edit_id=ed.id, profile_id="label",
                    style_id="plain", files=c.ClipFiles(), status="ready", rights="own",
                    texts=c.ClipTexts(top_text="", post_text=""), duration_s=9.0,
                    timings_s={"total": 1.0}, created_at="2026-12-12T18:00:00+02:00"))
            raise
        clip = c.Clip(id=clip_id, moment_id=ed.moment_id, edit_id=ed.id, profile_id="label",
                      style_id="plain", files=c.ClipFiles(), status=status or "ready", rights="own",
                      texts=c.ClipTexts(top_text="", post_text=""), duration_s=9.0,
                      timings_s={"total": 1.0, **extra}, judge=judged,
                      created_at="2026-12-12T18:00:00+02:00")
        store.add_clip(conn, clip)
        return clip
    return fake


def _cuts(defects: dict[int, str], face: dict[int, bool] | None = None):
    """The judge's per-cut record (AJ: the comparison reads it), cuts of 3 s from 0."""
    face = face or {}
    out = []
    for k in range(3):
        d = [defects[k]] if k in defects else []
        a = {"slate": False, "person": True, "face_complete": face.get(k, not d), "face_cut": False,
             "singing": True, "shows": "face" if face.get(k, not d) else "clothing_or_body"}
        out.append({"index": k, "start": 3.0 * k, "end": 3.0 * k + 3.0, "defects": d,
                    "frames": [{"t": 3.0 * k + 1.5, "answers": a, "defects": d}]})
    return out


def _verdict_on_cut(i, code="body_only"):
    return {"verdict": "de refăcut", "replace_cuts": [i], "reason": "De refăcut: 1 probleme.",
            "reasons": [f"Cadrul {i + 1} (a, 3,0–6,0 s): în cadru se văd doar haine, păr sau o "
                        "imagine neclară, fără față."], "elapsed_s": 0.1, "cost_usd": 0.02,
            "model": claude.MODEL, "clip_start_t": 0.0, "cuts": _cuts({i: code}), "sound": {"defects": []}}


def _good():
    return {"verdict": "bun", "replace_cuts": [], "reasons": [], "reason": "Bun.", "elapsed_s": 0.1,
            "clip_start_t": 0.0, "cuts": _cuts({}), "sound": {"defects": []}}


@pytest.mark.parametrize("second", ["redo", "good"])
def test_a_redo_makes_one_new_plan_without_the_cut_then_enters_to_be_seen(tmp_path, monkeypatch, second):
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made, plans = [], []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))

    def make_edit(ev_, moment_id, timings=None, forbidden=None, **kw):
        plans.append(forbidden)
        old = edit_data.edits(ev_.conn)[0]
        cuts = list(old.cuts)
        cuts[1] = cuts[1].model_copy(update={"source_id": "b"})  # another camera there
        return old.model_copy(update={"cuts": cuts})
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    r = rl.Renderer(ev, judge=True)
    first = edit_data.edits(ev.conn)[0]
    assert len(first.cuts) >= 2
    answers = iter([_verdict_on_cut(1)] + ([_verdict_on_cut(1)] if second == "redo" else [_good()]))
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: next(answers))
    clip = r.step()
    assert clip is not None
    assert plans == [[(first.cuts[1].source_id, first.cuts[1].start_t, first.cuts[1].end_t, None)]]
    assert made[1].id == first.id + "-r"                              # exactly one new plan
    assert made[1].cuts[1].source_id != first.cuts[1].source_id     # not used as it was
    if second == "redo":
        # AJ, do no harm: the redo is not better (the same defect): the first render
        # enters, unchanged, with the first judgement, for a person (a hard defect);
        # AM: the kept first render enters, without a third render
        assert [e.id for e in made] == [first.id, first.id + "-r"]
        assert clip.edit_id == first.id and clip.status == c.ClipStatus.review
        assert clip.judge.verdict == "redo" and clip.judge.attempt == 1
        assert clip.judge.reasons and "doar haine" in clip.judge.reasons[0]
        assert "nu a fost mai bună" in clip.judge.reason
    else:
        assert [e.id for e in made] == [first.id, first.id + "-r"]
        assert clip.judge.attempt == 2 and clip.judge.first_verdict == "redo"
        assert clip.judge.replaced[0].index == 1 and "doar haine" in clip.judge.replaced[0].reason
        assert clip.status == c.ClipStatus.ready and clip.judge.verdict == "good"
    assert r.step() is None and rl.edits_without_clip(ev.conn) == []   # no third attempt
    got = db.get_meta(ev.conn, "judgements")
    assert [j["clip_id"] for j in got] == [None, clip.id]
    c.ClipJudged.model_validate(got[0])
    texts = [r_["text"] for r_ in ev.conn.execute("SELECT data FROM journal").fetchall()
             and [json.loads(x["data"]) for x in ev.conn.execute("SELECT data FROM journal")]]
    assert any("Ultimul cuvânt" in t for t in texts)


def test_nothing_can_replace_the_cut_no_second_render_and_to_be_seen(tmp_path, monkeypatch):
    """One edited picture already at its widest: the new plan is the same, so the
    first clip enters "de văzut" with the reasons, without a second render."""
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made = []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))
    monkeypatch.setattr(edit_data, "make_edit",
                        lambda ev_, mid, timings=None, forbidden=None, **kw: edit_data.edits(ev_.conn)[0])
    r = rl.Renderer(ev, judge=True)
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: _verdict_on_cut(1))
    clip = r.step()
    assert len(made) == 1 and clip.status == c.ClipStatus.review
    assert clip.judge.verdict == "redo" and clip.judge.attempt == 1 and clip.judge.reasons
    assert [e.id for e in edit_data.edits(ev.conn)] == ["edit-0001"]


def test_without_calls_every_clip_passes_unchecked_and_nothing_leaves(tmp_path, monkeypatch):
    import anthropic
    from engine.render import edit as render_edit
    from engine.render import live as rl
    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no client")))
    monkeypatch.setattr(claude, "make_client",
                        lambda: (_ for _ in ()).throw(AssertionError("no client")))
    claude.reset_client()
    ev = _evening(tmp_path)
    made = []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))
    for env in ({"GREFFIER_NO_CALLS": "1"}, {"GREFFIER_NO_CALLS": "", "GREFFIER_D8": "da",
                                            "ANTHROPIC_API_KEY": ""}):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        monkeypatch.setattr(claude, "_dotenv", lambda: {})
        ev.conn.execute("DELETE FROM clips")
        clip = rl.Renderer(ev, judge=True).step()
        assert clip.judge.verdict == "unchecked" and clip.status == c.ClipStatus.ready
        assert clip.judge.attempt == 1
    assert claude.spent()[2] == 0


def test_the_advisory_reads_who_sings_from_the_stored_answer(tmp_path):
    from engine.judge.judge import voice_for
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "E")
    vision.ensure_table(conn)
    views = []
    for i in range(3):
        views.append({"camera": "cam3", "i": i, "shows": "singer", "people": ["A"], "face_whole": True,
                      "singer_third": "centre", "singer_face": 1})
        views.append({"camera": "cam4", "i": i, "shows": "other_performer", "people": ["B"],
                      "face_whole": True, "singer_third": "none", "singer_face": 0})
    data = {"evening": "E", "times": [1.0, 3.0, 5.0], "cameras": ["cam3", "cam4"], "faces": {},
            "performers": [{"id": "A", "looks": "a"}, {"id": "B", "looks": "b"}],
            "instants": [{"i": i, "singer": "A"} for i in range(3)], "views": views}
    conn.execute("INSERT INTO vision VALUES ('m', 0, 0, ?)", (json.dumps(data),))
    edit = {"moment_id": "m", "audio_source_id": "mix", "cuts": [
        {"source_id": "cam3", "start_t": 0.0, "end_t": 3.0},
        {"source_id": "cam4", "start_t": 3.0, "end_t": 6.0}]}
    assert voice_for(conn, edit) == [False, True]  # the singer's camera: no advisory; the other: yes
