"""Block AQ: the picture follows what happens (a dense table of who sings and what
every camera shows, about an instant a second; the planner reads it instant by
instant). No test makes a call."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine.core import db
from engine.edit import vision
from engine.edit.plan import Shot, SourceInfo, plan
from engine.tests.test_a9t import RULES, EditInput, _grid, _people

TRUTH = json.loads((Path(__file__).with_name("byam_truth.json")).read_text(encoding="utf-8"))
LOOKS = [{"id": "A", "looks": "bărbatul cu părul lung"}, {"id": "B", "looks": "bărbatul cu șapcă"}]


def test_derive_names_the_singer_nobody_or_unknown_and_keeps_the_old_shape():
    times = [1.0, 2.0, 3.0]
    part = {"performers": LOOKS,
            "states": [{"i": 0, "performer": "A", "state": "head_down"},
                       {"i": 0, "performer": "B", "state": "mouth_closed"},
                       {"i": 1, "performer": "A", "state": "singing"},
                       {"i": 1, "performer": "B", "state": "mouth_closed"},
                       {"i": 2, "performer": "A", "state": "unknown"},
                       {"i": 2, "performer": "B", "state": "mouth_closed"}],
            "views": [{"camera": "c1", "i": i, "shows": "both", "who": ["A", "B"], "face_visible": True,
                       "face_whole": True, "crops": ["A", "B"]} for i in range(3)]
            + [{"camera": "c3", "i": i, "shows": "face", "who": ["A"], "face_visible": i == 1,
                "face_whole": True, "crops": ["A"]} for i in range(3)]}
    faces = {"c1": {i: [(0.2, 0.1, 0.3, 0.3), (0.7, 0.1, 0.8, 0.3)] for i in range(3)},
             "c3": {i: [(0.4, 0.1, 0.6, 0.5)] for i in range(3)}}
    d = vision.derive([part], times, faces)
    assert [x["singer"] for x in d["instants"]] == ["nobody", "A", "unknown"]
    v = {(x["camera"], x["i"]): x for x in d["views"]}
    assert v[("c3", 1)]["shows"] == "singer" and v[("c3", 0)]["shows"] == "other_performer"
    assert v[("c1", 1)]["singer_face"] == 1 and v[("c1", 1)]["singer_third"] == "left"
    assert v[("c3", 0)]["face_visible"] is False and v[("c3", 0)]["kind"] == "face"
    t = vision.Table({**d, "times": times, "cameras": ["c1", "c3"], "faces": faces})
    assert t.dense and t.hidden("c3", 0.8, 1.2) == 1.0 and t.worth("c3", 1.8, 2.2) == 1.0


def _dense(times, sings, cams):
    """A dense table: `sings(t)` -> letter or None; `cams` -> {camera: f(t, singer) -> view}."""
    states, views = [], []
    for i, t in enumerate(times):
        w = sings(t)
        for p in ("A", "B"):
            states.append({"i": i, "performer": p, "state": "singing" if p == w else "mouth_closed"})
        for cam, f in cams.items():
            views.append({"camera": cam, "i": i, **f(t, w)})
    faces = {"cam1": {str(i): [[0.30, 0.1, 0.36, 0.22], [0.6, 0.1, 0.66, 0.22]] for i in range(len(times))}}
    d = vision.derive([{"performers": LOOKS, "states": states, "views": views}], times,
                      {k: {int(i): v for i, v in b.items()} for k, b in faces.items()})
    return vision.Table({**d, "times": times, "cameras": list(cams), "faces": faces})


def _input(table, cams, moment, vocal):
    mix = SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                     archive=[(0.0, 200.0)])
    srcs = [SourceInfo(id=k, name=k, angle="unknown", archive=[(0.0, 200.0)], continuous=True)
            for k, _ in cams]
    shots = [Shot(id=f"{k}-0001", source_id=k, start_t=0, end_t=200, angle=a) for k, a in cams]
    lo, hi = moment["start_t"] - 10, moment["end_t"] + 10
    ppl = {k: (_people(lo, hi, [0.33, 0.63]) if a == "wide" else _people(lo, hi, [0.5], w=0.8, top=0.05))
           for k, a in cams}
    return EditInput(moment=moment, profile_id="label", rules=RULES["label"], sources=[mix] + srcs,
                     shots=shots, rhythm=_grid(110, 0, 200), audio_source_id="mix", people=ppl,
                     vision=table, vocal=vocal)


def _on(ed, t):
    return next(x for x in ed.cuts if x.start_t <= t < x.end_t)


def _shots(ed):
    return len({x.shot for x in ed.cuts})


def test_the_picture_follows_the_singer_and_leaves_a_bowed_head():
    """Shaped like 1:35: A sings 93-98 and 103-105, nobody between (A's head bowed);
    cam3 is A's close camera, cam4 hands, cam2 B's close camera (mouth closed)."""
    times = [86.5 + k for k in range(20)]
    sings = lambda t: "A" if (93 <= t < 99 or 103 <= t < 106) else None  # noqa: E731
    face = lambda who: lambda t, w: {"shows": "face", "who": [who], "face_whole": True,  # noqa: E731
                                      "face_visible": who != "A" or w == "A", "crops": [who]}
    cams = {"cam1": lambda t, w: {"shows": "both", "who": ["A", "B"], "face_visible": True,
                                  "face_whole": True, "crops": ["A", "B"]},
            "cam2": face("B"), "cam3": face("A"),
            "cam4": lambda t, w: {"shows": "hands_on_instrument", "who": ["B"], "face_visible": False,
                                  "face_whole": False, "crops": []}}
    tab = _dense(times, sings, cams)
    inp = _input(tab, [("cam1", "wide"), ("cam2", "medium"), ("cam3", "closeup"), ("cam4", "closeup")],
                 {"id": "moment-0002", "kind": "surge", "start_t": 87.5, "peak_t": 95.0, "end_t": 105.0},
                 [(92.5, 99.0), (102.5, 106.0)])
    ed = plan(inp)
    assert 2 <= _shots(ed) <= 4
    assert _on(ed, ed.clip_start_t + 0.5).source_id != "cam3"   # no bowed head to open
    sung = [t / 10 for t in range(930, 990)] + [t / 10 for t in range(1030, int(ed.clip_end_t * 10))]
    on = sum(1 for t in sung if _on(ed, t).source_id in ("cam3", "cam1"))
    assert on / len(sung) >= 0.9
    assert sum(1 for t in sung if _on(ed, t).source_id == "cam3") / len(sung) >= 0.5  # his close-up
    # no long stretch of the bowed head on screen
    run = best = 0.0
    t = ed.clip_start_t
    while t < ed.clip_end_t:
        bowed = _on(ed, t).source_id == "cam3" and sings(t) is None
        run = run + 0.1 if bowed else 0.0
        best = max(best, run)
        t += 0.1
    assert best <= 2.3, ed.cuts
    # the same data, the same edit
    assert plan(_input(tab, [("cam1", "wide"), ("cam2", "medium"), ("cam3", "closeup"), ("cam4", "closeup")],
                       inp.moment, inp.vocal)).cuts == ed.cuts


def test_a_fourth_camera_gives_the_singer_his_own_close_shot():
    """Shaped like 0:16: B sings 16-27 and only cam2 shows his face close; cam3 shows A,
    mouth closed. The clip holds B, from the wide camera and his own."""
    times = [12.0 + k for k in range(16)]
    sings = lambda t: "B" if t >= 16 else None  # noqa: E731
    cams = {"cam1": lambda t, w: {"shows": "both", "who": ["A", "B"], "face_visible": True,
                                  "face_whole": True, "crops": ["A", "B"]},
            "cam2": lambda t, w: {"shows": "face", "who": ["B"], "face_visible": True, "face_whole": True,
                                  "crops": ["B"]},
            "cam3": lambda t, w: {"shows": "face", "who": ["A"], "face_visible": True, "face_whole": True,
                                  "crops": ["A"]}}
    tab = _dense(times, sings, cams)
    inp = _input(tab, [("cam1", "wide"), ("cam2", "medium"), ("cam3", "closeup")],
                 {"id": "moment-0001", "kind": "surge", "start_t": 12.0, "peak_t": 20.0, "end_t": 27.0},
                 [(16.0, 28.0)])
    ed = plan(inp)
    used = {x.source_id for x in ed.cuts}
    assert {"cam1", "cam2"} <= used and "cam3" not in [_on(ed, t + 0.5).source_id for t in range(16, 27)
                                                       if t + 0.5 < ed.clip_end_t]
    assert 2 <= _shots(ed) <= 4


# ---------------------------------------------------------------- the truth, on the stored answers


def _stored_tables():
    root = Path(__file__).resolve().parents[2] / "data"
    got = []
    for d in sorted(root.glob("aq-*/greffier.db")):
        conn = db.connect(d)
        try:
            for mid in ("moment-0001", "moment-0002"):
                data = vision.stored(conn, mid)
                # the four-camera evenings (a close camera on each performer); on one wide
                # camera the table is weaker (STATE-A, AQ), and is not held to these marks
                if data and "states" in data and len(data.get("cameras", [])) >= 4:
                    t = vision.Table(data)
                    if t.dense:
                        got.append(t)
        finally:
            conn.close()
    return got


def test_the_dense_table_against_the_truth_on_the_stored_answers():
    """The people's reading, second by second (byam_truth.json); on the stored answers
    of the AQ evenings on this laptop (data/ is not in git), skipped elsewhere: the
    right singer (or nobody) at 18 of 20 seconds of 86-105 and 13 of 16 of 12-27,
    never the wrong man."""
    from tools.measure_follow import read_truth, table_vs_truth
    tabs = _stored_tables()
    if not tabs:
        pytest.skip("no stored AQ answers on this machine")
    performers, secs = read_truth(TRUTH)
    for t in tabs:
        r = table_vs_truth(t, performers, secs)
        assert r["wrong_man"] == 0, r["rows"]
        if r["seconds"] >= 15:
            span = {x["s"] for x in r["rows"]}
            need = 18 if 95 in span else 13
            assert r["right"] >= need * r["seconds"] / (20 if 95 in span else 16) - 0.01, r["rows"]
