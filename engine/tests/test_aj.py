"""Block AJ, "Ultimul cuvânt nu strică": the judge's rule follows the people's
taste (face complete, not head whole; hands on an instrument a short good
detail), the same picture gets the same answer, the redo enters only when it is
better, and what may replace an objected cut. No test calls the API."""
from __future__ import annotations

import pytest

from engine.core import contract as c
from engine.judge import GOOD, REDO, judge_clip
from engine.judge.compare import better
from engine.judge.config import load_config
from engine.judge.rules import frame_defects
from engine.tests.test_aw import _cuts, _evening, _fake_render, _good, _verdict_on_cut
from engine.tests.test_judge import EDIT, Fake, ans, clip_dir  # noqa: F401  (fixture)

# the cam3 close-up at 1:35 (both eyes, nose, open mouth and chin in the picture,
# hair and the top of the head cut by the frame), as the new questions answer it
CLOSE_UP = ans(face_complete=True, face_cut=False, shows="face", singing=True)


# ------------------------------------------------------------------ step 1, the rule


def test_a_tight_close_up_with_the_top_of_the_head_cut_is_good(clip_dir, tmp_path):
    assert frame_defects(CLOSE_UP, True) == []
    verdicts = []
    for k in range(5):
        fb = Fake({0: ans(shows="several_people"), 1: CLOSE_UP, 2: ans(shows="several_people")})
        v = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path / f"s{k}")
        verdicts.append(v["verdict"])
    assert verdicts == [GOOD] * 5


@pytest.mark.parametrize("answers,cut_s,expected", [
    (ans(face_complete=False, shows="clothing_or_body"), 3.0, ["body_only"]),   # only a shirt
    (ans(face_complete=False, shows="blur"), 3.0, ["body_only"]),               # unreadable blur
    (ans(face_complete=False, shows="hair"), 3.0, ["body_only"]),               # only hair
    (ans(face_complete=False, shows="hands_on_instrument"), 4.0, []),           # hands, short
    (ans(face_complete=False, shows="hands_on_instrument"), 4.4, []),           # two bars at 110 BPM
    (ans(face_complete=False, shows="hands_on_instrument"), 7.0, ["hands_long"]),
    (ans(face_complete=False, face_cut=True, shows="face"), 3.0, ["face_cut"]),  # an eye or the chin out
])
def test_shirt_and_blur_stay_defects_short_hands_do_not(answers, cut_s, expected):
    assert frame_defects(answers, None, cut_s=cut_s) == expected


def test_hands_on_a_short_cut_make_no_redo(clip_dir, tmp_path):
    fb = Fake({1: ans(face_complete=False, shows="hands_on_instrument")})   # cut 2 lasts 3 s
    v = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path)
    assert v["verdict"] == GOOD and v["cuts"][1]["defects"] == []
    fb = Fake({1: ans(face_complete=False, shows="clothing_or_body")})
    v = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path / "b")
    assert v["verdict"] == REDO and v["replace_cuts"] == [1]


# ------------------------------------------------------------------ step 2, same picture, same answer


def test_the_same_picture_is_asked_once(clip_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("GREFFIER_JUDGE_ANSWERS", str(tmp_path / "answers.db"))
    fb = Fake({1: CLOSE_UP})
    fb.name = "claude"  # the answer book is used for the real backend only
    v1 = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path / "a")
    n = len(fb.calls)
    assert n == 1
    fb.per_cut = {1: ans(face_complete=False, shows="clothing_or_body")}  # would now answer otherwise
    v2 = judge_clip(clip_dir, EDIT, cfg=load_config(), backend=fb, store_dir=tmp_path / "b")
    assert len(fb.calls) == n                     # nothing asked again: same JPEGs
    assert v2["verdict"] == v1["verdict"] == GOOD and v2["frames_known"] == v2["frames_asked"]


# ------------------------------------------------------------------ step 3, do no harm


def _run(tmp_path, monkeypatch, verdicts, new_source="b"):
    from engine.edit import data as edit_data
    from engine.render import edit as render_edit
    from engine.render import live as rl
    ev = _evening(tmp_path)
    made = []
    monkeypatch.setattr(render_edit, "render_edit", _fake_render(made))

    def make_edit(ev_, moment_id, timings=None, forbidden=None, **kw):
        old = edit_data.edits(ev_.conn)[0]
        cuts = list(old.cuts)
        cuts[1] = cuts[1].model_copy(update={"source_id": new_source})
        return old.model_copy(update={"cuts": cuts})
    monkeypatch.setattr(edit_data, "make_edit", make_edit)
    r = rl.Renderer(ev, judge=True)
    it = iter(verdicts)
    monkeypatch.setattr(r, "_judge", lambda tmp, ed, clip_id: next(it))
    first = edit_data.edits(ev.conn)[0]
    return r.step(), made, first, rl, ev


def test_a_rejected_face_then_a_rejected_replacement_the_first_render_enters(tmp_path, monkeypatch):
    first_v = _verdict_on_cut(1, "face_cut")
    second_v = _verdict_on_cut(1, "body_only")        # the replacement: only a shirt
    clip, made, first, rl, ev = _run(tmp_path, monkeypatch, [first_v, second_v])
    # AM: the verified first render was kept and enters as it is, without a third render
    assert [e.id for e in made] == [first.id, first.id + "-r"]
    assert clip.edit_id == first.id and made[0] == first       # the first plan, unchanged
    assert clip.judge.verdict == "redo" and clip.judge.attempt == 1
    assert clip.judge.reasons == first_v["reasons"]            # the first judgement's reasons
    assert clip.status == c.ClipStatus.review                  # a cut face is left: a person looks
    assert r_none(rl, ev)


def r_none(rl, ev) -> bool:
    return rl.Renderer(ev, judge=True).step() is None and rl.edits_without_clip(ev.conn) == []


def test_a_face_shot_is_never_traded_for_a_shot_without_a_face(tmp_path, monkeypatch):
    # first: a slate on cut 0, a complete face on cut 1; the redo fixes the slate but
    # puts hands where the face was: by the count it is lighter, still not better
    # A14: a slate on cut 0 now lets a slate-free redo in (test_a14); the face-trade
    # rule is checked with another hard defect on cut 0
    first_v = dict(_verdict_on_cut(0, "empty"), cuts=_cuts({0: "empty"}, face={1: True}))
    second_v = dict(_good(), cuts=_cuts({}, face={0: True, 1: False, 2: True}))
    for f in second_v["cuts"][1]["frames"]:
        f["answers"]["shows"] = "hands_on_instrument"
    ok, why = better(first_v, second_v, load_config())
    assert not ok and "fără față" in why
    clip, made, first, *_ = _run(tmp_path, monkeypatch, [first_v, second_v], new_source="a")
    assert clip.edit_id == first.id and clip.judge.verdict == "redo"


def test_advisory_defects_alone_do_not_send_a_clip_to_a_person(tmp_path, monkeypatch):
    first_v = _verdict_on_cut(1, "hands_long")
    second_v = _verdict_on_cut(1, "hands_long")
    clip, made, first, *_ = _run(tmp_path, monkeypatch, [first_v, second_v])
    assert clip.edit_id == first.id and clip.status == c.ClipStatus.ready


def test_a_better_redo_enters():
    cfg = load_config()
    assert better(_verdict_on_cut(1, "body_only"), _good(), cfg)[0]
    assert not better(_verdict_on_cut(1, "body_only"), _verdict_on_cut(2, "empty"), cfg)[0]
    assert not better(_verdict_on_cut(1), dict(_good(), verdict="necontrolat"), cfg)[0]


# ------------------------------------------------------------------ step 4, what replaces a cut


def _table(singer: str, cam1_unusable: int, cam3: str, times):
    from engine.edit import vision
    n = len(times)
    data = {"times": times, "cameras": ["cam1", "cam3", "cam4"],
            "faces": {"cam1": {str(i): [[0.30, 0.1, 0.36, 0.22], [0.6, 0.1, 0.66, 0.22]]
                               for i in range(n)}},
            "performers": [{"id": "A", "looks": "părul lung"}, {"id": "B", "looks": "șapca"}],
            "instants": [{"i": i, "singer": singer} for i in range(n)], "views": []}
    for i in range(n):
        bad = i < cam1_unusable
        data["views"] += [
            {"camera": "cam1", "i": i, "shows": "nothing_usable" if bad else "both",
             "people": [] if bad else ["A", "B"], "face_whole": not bad, "singer_third": "centre",
             "singer_face": 1},
            {"camera": "cam3", "i": i, "shows": cam3, "people": ["A"], "face_whole": True,
             "singer_third": "centre" if cam3 == "singer" else "none",
             "singer_face": 1 if cam3 == "singer" else 0},
            {"camera": "cam4", "i": i, "shows": "hands_on_instrument", "people": ["A"],
             "face_whole": False, "singer_third": "none", "singer_face": 0}]
    return vision.Table(data)


def test_a_rejected_close_up_is_replaced_by_the_wide_shot_not_by_hands():
    """1:35: the close-up on cam3 forbidden; cam4 shows hands. The wide shot of the
    performer takes its place, never the hands nor the strip over a blur."""
    from engine.edit.data import _plan_or_unbanned, keep_out
    from engine.edit.plan import plan
    from engine.tests.test_a9t import _three
    tab = _table("A", 0, "singer", [89.0, 91.0, 93.0, 95.0, 97.0, 99.0, 101.0, 103.0])
    first = plan(_three(tab))
    banned = [(x.source_id, x.start_t, x.end_t) for x in first.cuts if x.source_id == "cam3"]
    assert banned
    inp = _three(tab, forbidden=banned)
    again = keep_out(_plan_or_unbanned(inp), inp, banned)
    for sid, a, b in banned:
        over = [x for x in again.cuts if x.end_t > a + 0.05 and x.start_t < b - 0.05]
        assert over and all(x.source_id == "cam1" and not x.widened for x in over), again.cuts


def test_a_redo_never_opens_on_the_strip_and_prefers_the_wide_shot():
    """0:16: the clip opened on cam4 (a detail); cam1 has nothing usable in its first
    seconds, cam3 shows the one who is not singing. The redone clip opens on the
    wide shot of the singer (later), never on cam4 widened over a blur nor on cam3."""
    from engine.edit.data import _plan_or_unbanned, keep_out
    from engine.edit.plan import plan
    from engine.tests.test_a9t import _three
    kw = dict(moment={"id": "moment-0001", "kind": "surge", "start_t": 12.0, "peak_t": 20.0,
                      "end_t": 27.0}, vocal=[(12.0, 30.0)])
    tab = _table("B", 2, "other_performer", [13.0, 15.0, 17.0, 19.0, 21.0, 23.0, 25.0, 27.0])
    first = plan(_three(tab, **kw))
    assert first.cuts[0].source_id == "cam4"
    banned = [(first.cuts[0].source_id, first.cuts[0].start_t, first.cuts[0].end_t)]
    inp = _three(tab, forbidden=banned, **kw)
    again = keep_out(_plan_or_unbanned(inp), inp, banned)
    assert again.cuts[0].source_id == "cam1" and again.cuts[0].angle == "wide"
    assert not again.cuts[0].widened
    assert "cam4" not in {x.source_id for x in again.cuts}  # the rejected camera, nowhere else
    assert "cam3" not in {x.source_id for x in again.cuts}  # nor the one who is not singing
    assert again.clip_end_t - again.clip_start_t >= 8.0


def test_the_schema_asks_exactly_the_questions_the_rule_reads():
    from engine.judge.backend import BOOL_KEYS, SCHEMA, BackendError, normalise
    item = SCHEMA["properties"]["frames"]["items"]
    assert set(item["properties"]) == {"frame", "shows", *BOOL_KEYS} == set(item["required"])
    raw = {"frame": 1, "slate": False, "person": True, "face": True, "eyes_inside": True,
           "mouth_chin_inside": True, "edge_cuts_face": False, "singing": True, "shows": "face"}
    a = normalise({"frames": [raw]}, 1)[0]
    assert a["face_complete"] and not a["face_cut"] and frame_defects(a) == []
    a = normalise({"frames": [dict(raw, edge_cuts_face=True)]}, 1)[0]
    assert frame_defects(a) == ["face_cut"]
    a = normalise({"frames": [dict(raw, mouth_chin_inside=False)]}, 1)[0]
    assert frame_defects(a) == ["face_cut"]
    with pytest.raises(BackendError):   # a missing answer is never read as "no"
        normalise({"frames": [{k: v for k, v in raw.items() if k != "eyes_inside"}]}, 1)


def test_a_close_up_whole_in_one_frame_and_at_the_edge_in_the_other_is_not_a_cut_face(clip_dir, tmp_path):
    """1:35: the close-up's frame at 8,0 s is whole, the one at 8,8 s has an eye at
    the edge; the cut is judged by its frames together (EDIT's cut 2 lasts 3 s, so
    the long-cut setting gives it two frames here)."""
    cfg = load_config(long_cut_s=2.5, frame_every_s=0, max_frames_per_cut=2)

    class TwoAnswers(Fake):
        def ask(self, frames, timeout_s):
            got = super().ask(frames, timeout_s)
            seen = 0
            for f, a in zip(frames, got.answers):
                if f.cut == 1:
                    if seen:
                        a.update(face_complete=False, face_cut=True)
                    seen += 1
            return got
    v = judge_clip(clip_dir, EDIT, cfg=cfg, backend=TwoAnswers({1: dict(CLOSE_UP)}),
                   store_dir=tmp_path)
    assert len(v["cuts"][1]["frames"]) == 2
    assert v["verdict"] == GOOD and v["cuts"][1]["defects"] == []
    # cut in both frames: a cut face
    fb = Fake({1: ans(face_complete=False, face_cut=True, shows="face")})
    v = judge_clip(clip_dir, EDIT, cfg=cfg, backend=fb, store_dir=tmp_path / "b")
    assert v["verdict"] == REDO and v["cuts"][1]["defects"] == ["face_cut"]
