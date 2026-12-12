"""Block A10, step 0: the review of block AW, findings 1 and 3 (reviews/aw.md)."""
from __future__ import annotations

from engine.core import contract as c
from engine.core import db
from engine.tests.test_aw import (_evening, _fake_render, _verdict_on_cut, live, seeing,  # noqa: F401
                                  FakeClient)


def test_aw_no1_a_failed_second_render_is_resumed_through_the_second_check(tmp_path, monkeypatch):
    """The second render fails, the renderer restarts: never a third plan, never
    `-r-r`. AM (review AJ no. 1): the verified first render enters at once."""
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made, plans = [], []
    fake = _fake_render(made)
    fail_once = {"left": 1}

    def render(conn, root, ed, *a, **k):
        if ed.id.endswith("-r") and fail_once["left"]:
            fail_once["left"] -= 1
            made.append(ed)
            raise RuntimeError("ffmpeg picat")
        return fake(conn, root, ed, *a, **k)
    monkeypatch.setattr(render_edit, "render_edit", render)

    def make_edit(ev_, moment_id, timings=None, forbidden=None, **kw):
        plans.append(forbidden)
        old = edit_data.edits(ev_.conn)[0]
        cuts = list(old.cuts)
        cuts[1] = cuts[1].model_copy(update={"source_id": "b"})
        return old.model_copy(update={"cuts": cuts})
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    first = edit_data.edits(ev.conn)[0]
    r = rl.Renderer(ev, judge=True)
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: _verdict_on_cut(1))
    # AM (review AJ no. 1): the second render failed, so the kept first render enters
    clip = r.step()
    assert clip is not None and clip.edit_id == first.id
    assert clip.judge.attempt == 1 and clip.judge.verdict == "redo"
    assert clip.status == c.ClipStatus.review
    monkeypatch.setattr(rl, "RETRY_S", 0.0)
    r2 = rl.Renderer(ev, judge=True)             # the renderer restarted
    calls = []

    def judge(tmp, ed, clip_id):
        calls.append(ed.id)
        return _verdict_on_cut(1)
    monkeypatch.setattr(r2, "_judge", judge)
    assert r2.step() is None and rl.edits_without_clip(ev.conn) == []
    assert len(plans) == 1                       # one new plan only
    assert [e.id for e in edit_data.edits(ev.conn)] == [first.id, first.id + "-r"]
    assert calls == []                           # nothing judged again


def test_aw_no1_a_replacement_never_asks_for_another_plan(tmp_path, monkeypatch):
    """Even through the first check (no stored attempt), an edit that is already a
    replacement enters "de văzut" instead of making `-r-r`."""
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    old = edit_data.edits(ev.conn)[0]
    with db.write(ev.conn):
        ev.conn.execute("DELETE FROM edits")
    edit_data.save_edit(ev, old.model_copy(update={"id": old.id + "-r"}))
    made = []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))
    monkeypatch.setattr(edit_data, "make_edit", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("no third plan")))
    r = rl.Renderer(ev, judge=True)
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: _verdict_on_cut(1))
    clip = r.step()
    assert clip is not None and clip.status == c.ClipStatus.review
    assert [e.id for e in edit_data.edits(ev.conn)] == [old.id + "-r"]


def test_aw_no3_the_redo_plans_without_a_new_camera_request(seeing, monkeypatch):
    """No stored camera answer (the first request timed out): the redo's plan
    uses the local measure and sends nothing."""
    from engine.edit import vision
    conn, srcs, fake, root = seeing
    fake.calls.clear() if hasattr(fake, "calls") else None
    got = vision.look(conn, root, "moment-0001", srcs, 0.0, 6.0, stored_only=True)
    assert got is None
    assert not getattr(fake, "calls", [])
    from engine.core import claude
    assert claude.spent()[2] == 0               # no row in the ledger: nothing left


def test_aw_no3_replan_asks_make_edit_for_the_stored_answer_only(tmp_path, monkeypatch):
    from engine.edit import data as edit_data
    from engine.render import live as rl
    ev = _evening(tmp_path)
    seen = {}

    def make_edit(ev_, moment_id, timings=None, forbidden=None, **kw):
        seen.update(kw)
        return edit_data.edits(ev_.conn)[0]
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    r = rl.Renderer(ev, judge=True)
    r.replan(edit_data.edits(ev.conn)[0], [("a", 3.0, 6.0, None)])
    assert seen.get("stored_only") is True
