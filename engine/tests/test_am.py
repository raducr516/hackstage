"""Block AM, "Unirea": the review findings on the joined renderer (reviews/aj.md
no. 1, 2, 3; reviews/a10.md no. 3) and the judgement not paid twice on a retry.
Fake judges and fake renders only; no test calls the API."""
from __future__ import annotations

import subprocess

import pytest

from engine.core import contract as c
from engine.core import db
from engine.judge.compare import better
from engine.judge.config import load_config
from engine.tests.test_aw import _cuts, _evening, _fake_render, _good, _verdict_on_cut, live  # noqa: F401


def _setup(tmp_path, monkeypatch, render=None):
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made, plans = [], []
    monkeypatch.setattr(render_edit, "render_edit", render(made) if render else _fake_render(made))

    def make_edit(ev_, moment_id, timings=None, forbidden=None, **kw):
        plans.append(forbidden)
        old = edit_data.edits(ev_.conn)[0]
        cuts = [x.model_copy(update={"source_id": "b"}) for x in old.cuts]  # another camera
        return old.model_copy(update={"cuts": cuts})
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    monkeypatch.setattr(rl, "RETRY_S", 0.0)
    return ev, made, plans, rl, edit_data.edits(ev.conn)[0]


def _judges(r, monkeypatch, verdicts, calls):
    it = iter(verdicts)

    def judge(tmp, ed, clip_id):
        calls.append(ed.id)
        return next(it)
    monkeypatch.setattr(r, "_judge", judge)


# ------------------------------------------------- review AJ no. 1 (+ AW no. 1, A10 no. 3)


def test_aj_no1_a_failed_redo_render_leaves_the_first_render_in_the_queue(tmp_path, monkeypatch):
    """ffmpeg fails on the redo: the verified first render enters at once (kept, not
    rendered again), with the first verdict; no fresh job, no `-r-r`, one judgement."""
    def render(made):
        fake = _fake_render(made)

        def r(conn, root, ed, *a, **k):
            if ed.id.endswith("-r"):
                made.append(ed)
                raise subprocess.CalledProcessError(1, ["ffmpeg"])
            return fake(conn, root, ed, *a, **k)
        return r
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch, render)
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [_verdict_on_cut(1, "face_cut")], calls)
    clip = r.step()
    assert clip is not None and clip.edit_id == first.id
    assert [e.id for e in made] == [first.id, first.id + "-r"]        # the first not rendered again
    assert clip.judge.verdict == "redo" and clip.judge.attempt == 1
    assert "nu a ieșit" in clip.judge.reason and clip.status == c.ClipStatus.review
    assert calls == [first.id] and len(plans) == 1
    from engine.edit import data as edit_data
    assert [e.id for e in edit_data.edits(ev.conn)] == [first.id, first.id + "-r"]
    r2 = rl.Renderer(ev, judge=True)                                   # a restart changes nothing
    assert r2.step() is None and rl.edits_without_clip(ev.conn) == []


def test_aj_no1_bringing_back_the_first_survives_a_failure_and_a_restart(tmp_path, monkeypatch):
    """The redo is not better; bringing the first render back fails once: the retry,
    in a restarted renderer, brings it back without rendering or judging the redo again."""
    from engine.render import edit as render_edit
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch)
    real_adopt = render_edit.adopt_kept
    fail = {"left": 1}

    def adopt(*a, **k):
        if fail["left"]:
            fail["left"] -= 1
            raise OSError(28, "No space left on device")
        return real_adopt(*a, **k)
    monkeypatch.setattr(render_edit, "adopt_kept", adopt)
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [_verdict_on_cut(1, "face_cut"), _verdict_on_cut(1, "body_only")], calls)
    assert r.step() is None                                            # bringing back failed
    r2 = rl.Renderer(ev, judge=True)
    _judges(r2, monkeypatch, [], calls)                                # no judgement allowed now
    clip = r2.step()
    assert clip is not None and clip.edit_id == first.id and clip.judge.attempt == 1
    assert calls == [first.id, first.id + "-r"]
    assert [e.id for e in made] == [first.id, first.id + "-r"]
    assert rl.Renderer(ev, judge=True).step() is None and rl.edits_without_clip(ev.conn) == []


def test_a10_no3_after_a_restart_the_comparison_still_has_the_whole_first_verdict(tmp_path, monkeypatch):
    """The renderer dies after the replacement edit is saved: the restarted one
    judges the redo and compares it with the stored first verdict; a worse redo
    (the face shot traded for a shirt) never enters."""
    from engine.render.clip import _Interrupted
    state = {"die": True}

    def render(made):
        fake = _fake_render(made)

        def r(conn, root, ed, *a, **k):
            if ed.id.endswith("-r") and state["die"]:
                state["die"] = False
                raise _Interrupted()
            return fake(conn, root, ed, *a, **k)
        return r
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch, render)
    # A14: a slate on cut 0 now lets a slate-free redo in (test_a14); the face-trade
    # rule is checked with another hard defect on cut 0
    first_v = dict(_verdict_on_cut(0, "empty"), cuts=_cuts({0: "empty"}, face={1: True}))
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [first_v], calls)
    with pytest.raises(_Interrupted):
        r.step()
    rec = db.get_meta(ev.conn, "redos")[first.id + "-r"]
    assert rec["first_v"]["cuts"][1]["frames"]                         # the whole first verdict
    second_v = dict(_good(), cuts=_cuts({}, face={0: True, 1: False, 2: True}))
    for f in second_v["cuts"][1]["frames"]:
        f["answers"]["shows"] = "hands_on_instrument"
    r2 = rl.Renderer(ev, judge=True)                                   # nothing in memory
    _judges(r2, monkeypatch, [second_v], calls)
    clip = r2.step()
    assert clip is not None and clip.edit_id == first.id and clip.judge.verdict == "redo"
    assert len(plans) == 1 and calls == [first.id, first.id + "-r"]


def test_a10_no3_the_replacement_edit_and_its_record_are_one_transaction(tmp_path, monkeypatch):
    """If the redo's record cannot be written, the replacement edit is not there
    either (no edit `-r` without its attempt and first verdict)."""
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch)
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [_verdict_on_cut(1, "face_cut")], calls)

    def broken(*a, **k):
        raise RuntimeError("disk")
    monkeypatch.setattr(r, "_remember_redo", broken)
    r.step()
    from engine.edit import data as edit_data
    ids = [e.id for e in edit_data.edits(ev.conn)]
    assert first.id + "-r" not in ids
    assert first.id + "-r" not in (db.get_meta(ev.conn, "redos") or {})


# ------------------------------------------------------------------ review AJ no. 2


def _split_redo():
    """The redo of a 3-6 s face shot: 3-4.5 s face, 4.5-6 s hands (cuts of 1.5 s)."""
    cuts = _cuts({}, face={0: True, 2: True})
    a = cuts[0]["frames"][0]["answers"]
    face = dict(a, face_complete=True, shows="face")
    hands = dict(a, face_complete=False, shows="hands_on_instrument")
    mid = [{"index": 1, "start": 3.0, "end": 4.5, "defects": [],
            "frames": [{"t": 3.75, "answers": face, "defects": []}]},
           {"index": 2, "start": 4.5, "end": 6.0, "defects": [],
            "frames": [{"t": 5.25, "answers": hands, "defects": []}]}]
    last = dict(cuts[2], index=3)
    return dict(_good(), cuts=[cuts[0]] + mid + [last])


def test_aj_no2_a_face_shot_is_not_traded_for_half_face_half_hands(tmp_path, monkeypatch):
    # A14: a slate on cut 0 now lets a slate-free redo in (test_a14); the face-trade
    # rule is checked with another hard defect on cut 0
    first_v = dict(_verdict_on_cut(0, "empty"), cuts=_cuts({0: "empty"}, face={1: True}))
    second_v = _split_redo()
    ok, why = better(first_v, second_v, load_config())
    assert not ok and "fără față" in why
    # all face: the same redo is better (the slate is gone, the face shot kept)
    whole = _split_redo()
    whole["cuts"][2]["frames"][0]["answers"] = dict(whole["cuts"][1]["frames"][0]["answers"])
    assert better(first_v, whole, load_config())[0]
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch)
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [first_v, second_v], calls)
    clip = r.step()
    assert calls == [first.id, first.id + "-r"]                        # the redo was judged
    assert clip.edit_id == first.id and clip.judge.verdict == "redo" and "fără față" in clip.judge.reason


# ------------------------------------------------------------------ review AJ no. 3


def test_aj_no3_a_partly_judged_redo_never_wins(tmp_path, monkeypatch):
    cfg = load_config()
    first_v = dict(_verdict_on_cut(0, "face_cut"),
                   cuts=_cuts({0: "face_cut", 1: "body_only"}))           # two defects
    part = dict(_verdict_on_cut(0, "face_cut"), cuts=_cuts({0: "face_cut"}))
    part["cuts"][2]["frames"] = []                                         # one defect, cut 3 unseen
    part["unchecked_cuts"] = [2]
    ok, why = better(first_v, part, cfg)
    assert not ok and "doar în parte" in why
    no_sound = dict(_good(), sound={"defects": [], "error": "ffmpeg"})     # the sound check failed
    assert not better(first_v, no_sound, cfg)[0]
    first_part = dict(first_v, unchecked_cuts=[2])
    first_part["cuts"] = [dict(x) for x in first_v["cuts"]]
    first_part["cuts"][2] = dict(first_part["cuts"][2], frames=[])
    assert not better(first_part, _good(), cfg)[0]                        # nor a part-judged first
    assert better(first_v, _good(), cfg)[0]                               # whole coverage: it may
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch)
    r = rl.Renderer(ev, judge=True)
    calls: list = []
    _judges(r, monkeypatch, [first_v, part], calls)
    clip = r.step()
    assert calls == [first.id, first.id + "-r"]
    assert clip.edit_id == first.id and "doar în parte" in clip.judge.reason


# ------------------------------------------------- A10's last note: no second payment on a retry


@pytest.fixture(scope="module")
def ntsc_clip(tmp_path_factory):
    """A 9 s clip at 24000/1001 (the sources' rate since A10), with sound."""
    from engine.capture.media import ffmpeg_bin
    d = tmp_path_factory.mktemp("ntsc")
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=24000/1001:duration=9",
                    "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=9",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(d / "clean.mp4")], check=True)
    return d / "clean.mp4"


def test_a_render_failing_after_the_judgement_reads_the_stored_answers(tmp_path, monkeypatch, ntsc_clip):
    """The text layer fails after the judge looked: the retry extracts the same
    frames of the 24000/1001 clip and reads the answers kept by image content,
    asking nothing again."""
    import shutil
    from engine.judge.frames import clip_rate
    from engine.tests.test_judge import Fake
    monkeypatch.setenv("GREFFIER_JUDGE_ANSWERS", str(tmp_path / "answers.db"))
    state = {"fail": True}

    def render(made):
        fake = _fake_render(made)

        def r(conn, root, ed, m, sources, prof, now_t=None, clip_id=None, check=None, **k):
            from pathlib import Path
            tmp = Path(root) / f"real-{ed.id}"
            tmp.mkdir(parents=True, exist_ok=True)
            shutil.copy(ntsc_clip, tmp / "clean.mp4")
            if state["fail"]:
                state["fail"] = False
                check(tmp)
                shutil.rmtree(tmp)
                raise RuntimeError("Stratul de text: libass")
            got = check(tmp)
            return fake(conn, root, ed, m, sources, prof, now_t=now_t, clip_id=clip_id,
                        check=lambda _t: got)
        return r
    ev, made, plans, rl, first = _setup(tmp_path, monkeypatch, render)
    assert abs(clip_rate(ntsc_clip) - 24000 / 1001) < 1e-6
    fb = Fake()
    fb.name = "claude"
    r = rl.Renderer(ev, judge=True)
    r.backend = fb
    assert r.step() is None
    assert len(fb.calls) == 1
    asked = [f.cut for f in fb.calls[0]]
    assert sorted(set(asked)) == [0, 1, 2]                 # every cut looked at, inside its own cut
    clip = r.step()
    assert clip is not None and clip.judge.verdict == "good"
    assert len(fb.calls) == 1                              # nothing asked or paid again


# ------------------------------------------------------------------ step 3, the top text


@pytest.mark.parametrize("text", [
    "Omul cu părul lung împinge totul mai sus", "Omul cu căciulă gri pornește în forță",
    "După claquetă, piesa pornește în forță", "Aici urcă totul, iar omul cu părul lung preia",
    "Bărbatul cu șapcă duce refrenul singur", "Tipul în cămașă albă prinde refrenul",
    "Solistul cu barbă ridică sala", "A doua dublă, aceeași energie"])
def test_a_top_text_by_looks_or_about_the_slate_breaks_the_rule(text):
    from engine.render import toptext
    assert toptext.breaks_rule(text)


@pytest.mark.parametrize("text", ["Before You Accuse Me, live la cinestudy", "Refrenul care ridică sala",
                                  "Aici urcă totul", "Solistul prinde refrenul"])
def test_a_post_like_top_text_keeps_the_rule(text):
    from engine.render import toptext
    assert toptext.breaks_rule(text) is None


def test_claude_describing_a_person_by_looks_gets_the_local_text(live, tmp_path):  # noqa: F811
    from engine.render import toptext
    from engine.tests.test_a10 import MOMENT, PRESET, _conn
    live.answer = {"top_text": "Omul cu părul lung împinge totul mai sus"}
    conn = _conn(tmp_path)
    out = toptext.write(conn, MOMENT, PRESET, 15.0)
    assert out["top_origin"] == "local" and out["top_text"] == toptext.local_text(MOMENT, PRESET)
    assert "arată" in out["why"]
    req = live.calls[0]
    sent = req["messages"][0]["content"][0]["text"]
    assert "Before You Accuse Me" in sent and "descriși" not in sent    # names go, looks do not
    assert "după cum arată" in req["system"] and "clacheta" in req["system"]
    assert not (db.get_meta(conn, "top_texts") or {})                   # nothing kept to reuse


def test_the_local_text_uses_the_names_and_differs_between_moments():
    from engine.render import toptext
    preset = {"song": "Before You Accuse Me", "artist": None, "event": "cinestudy, sesiune live"}
    got = {toptext.local_text({"id": f"moment-000{i}", "kind": "surge",
                               "top_text": "Momentul în care urcă totul"}, preset) for i in (1, 2, 3)}
    assert len(got) == 3 and all("Before You Accuse Me" in t for t in got)
    assert all(toptext.breaks_rule(t) is None for t in got)
    assert toptext.local_text({"id": "moment-0001", "kind": "surge",
                               "top_text": "Momentul în care urcă totul"}, {}) == "Momentul în care urcă totul"
    with_artist = toptext.local_text({"id": "moment-0005", "kind": "surge"}, dict(preset, artist="Ana Pop"))
    assert "Before You Accuse Me" in with_artist


# ------------------------------------------------------------------ step 4, one text layout


@pytest.mark.parametrize("style_id", ["label", "ugc"])
def test_the_top_text_keeps_one_size_through_the_clip(style_id):
    """The 1:35 case: the wide shot leaves only the low place free, the close-up
    only the top place at a small size. The text may move at the cut, by position
    only: the same size in both cuts, no face covered."""
    import re
    from engine.render import text as T
    st = T.style_of(style_id)
    band = "Before You Accuse Me · cinestudy, sesiune live"
    text = "Before You Accuse Me: aici urcă totul"
    texts = c.ClipTexts(top_text=text, name_band=band)
    _, stack_top, _ = T.bottom_stack(st, band, "own")
    base, least = st["top_text"]["size"], st["top_text"]["min_size"]
    big = T._top_block(st, text, "top", base, stack_top)
    small = T._top_block(st, text, "top", least, stack_top)
    assert big.y1 > small.y1 + 2 * T.HEAD_MARGIN
    y_face = small.y1 + T.HEAD_MARGIN + 2
    views = [T.CutView(0, 3, heads=[(0, small.y0 - 40, 1080, small.y0 + 30)]),     # wide: a head up top
             T.CutView(3, 6, heads=[(0, y_face, 1080, stack_top)])]               # close-up: a big face
    lay = T.layout(st, texts, "own", 6.0, views)
    sizes = {int(x) for _, _, layer, e in lay.events if layer == 3
             for x in re.findall(r"\\fs(\d+)", e)}
    assert len(sizes) == 1, sizes
    assert lay.info.covered_faces == [] and lay.info.per_cut == ["low", "top"]
    # with a single free place the text never moves
    one = T.layout(st, texts, "own", 6.0, [views[1], T.CutView(6, 9, heads=[(300, 900, 700, 1100)])])
    assert one.info.top_slot == "top" and one.info.per_cut == []
