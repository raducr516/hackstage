"""AF: review fixes (prompt examples, letters across chunks, ...)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _preset_names() -> set[str]:
    """Song, artist, venue and preset-title names of every preset (read, never hard-coded)."""
    names: set[str] = set()
    for f in sorted((ROOT / "presets").glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        for key in ("song", "artist"):
            if p.get(key):
                names.add(str(p[key]))
        if p.get("event"):
            names.add(str(p["event"]).split(",")[0])
        if p.get("name") and ":" in p["name"]:
            names.add(p["name"].split(":")[0])
    return {n.strip().lower() for n in names if len(n.strip()) >= 4}


def test_no_engine_text_names_a_song_or_venue_of_the_presets():
    names = _preset_names()
    assert names, "the presets must name at least one song or venue"
    hits = []
    for f in sorted((ROOT / "engine").rglob("*.py")):
        if "tests" in f.parts:
            continue
        text = f.read_text(encoding="utf-8").lower()
        for n in names:
            if n in text:
                hits.append(f"{f.relative_to(ROOT)}: {n}")
    assert not hits, hits


def test_prompt_examples_are_not_reused():
    from engine.render import toptext
    from engine.edit import vision
    assert "nu copia" in toptext.SYSTEM.lower() or "nu relua" in toptext.SYSTEM.lower()
    # the looks example describes no performer of our footage
    assert "părul lung" not in vision.SYSTEM


def _chunk(idx, perf, sing):
    """A checked chunk: `perf` = [(letter, looks, ref_face)], `sing` = the letter singing."""
    from engine.edit import vision
    letters = [p for p, _, _ in perf]
    answer = {"performers": [{"id": p, "looks": lk, "ref_face": r} for p, lk, r in perf],
              "states": [{"i": i, "performer": p, "state": "singing" if p == sing else "mouth_closed"}
                         for i in idx for p in letters],
              "views": [{"camera": "cam1", "i": i, "shows": "face", "who": [sing], "face_visible": True,
                         "face_whole": True, "crops": [sing]} for i in idx]}
    return vision.reconcile(vision.check(answer, ["cam1"], idx))


def test_swapped_letters_between_chunks_are_reconciled_by_the_reference_position():
    from engine.edit import vision
    # chunk 1: the left man (reference face 1) sings, called A; chunk 2 swaps the letters
    # and calls the same left man B: after reconciling, both chunks say A sings
    one = _chunk([0, 1], [("A", "stânga", 1), ("B", "dreapta", 2)], "A")
    two = _chunk([2, 3], [("B", "stânga", 1), ("A", "dreapta", 2)], "B")
    d = vision.derive([one, two], [0.0, 1.0, 2.0, 3.0], {"cam1": {}})
    assert [x["singer"] for x in d["instants"]] == ["A", "A", "A", "A"]
    assert {v["i"]: v["who"] for v in d["views"]} == {0: ["A"], 1: ["A"], 2: ["A"], 3: ["A"]}
    assert {p["id"]: p["looks"] for p in d["performers"]} == {"A": "stânga", "B": "dreapta"}


def test_an_ambiguous_chunk_is_rejected():
    import pytest
    from engine.edit import vision
    with pytest.raises(vision.VisionError):  # two letters claim the same reference face
        _chunk([0], [("A", "x", 1), ("B", "y", 1)], "A")
    with pytest.raises(vision.VisionError):  # a performer outside the reference takes face 1's letter
        _chunk([0], [("A", "x", 0), ("B", "y", 1)], "A")


def test_an_answer_without_the_position_field_is_kept_as_it_is():
    from engine.edit import vision
    answer = {"performers": [{"id": "B", "looks": "x"}],
              "states": [{"i": 0, "performer": "B", "state": "singing"}],
              "views": [{"camera": "cam1", "i": 0, "shows": "face", "who": ["B"], "face_visible": True,
                         "face_whole": True, "crops": ["B"]}]}
    part = vision.reconcile(vision.check(answer, ["cam1"], [0]))
    assert part["states"][0]["performer"] == "B" and part["views"][0]["who"] == ["B"]


from engine.tests.test_a9t import seeing  # noqa: E402,F401  the fixture


def test_one_slow_chunk_does_not_hold_planning_and_the_ledger_settles(seeing, monkeypatch):
    import threading
    import time
    from engine.edit import vision
    from engine.core import claude
    conn, srcs, fake, root = seeing
    base = vision.config()
    monkeypatch.setattr(vision, "config", lambda: {**base, "chunk": 1, "parallel": 3, "deadline_s": 0.6})
    inner, n, lock = fake._create, [0], threading.Lock()

    def slow(**req):
        with lock:
            n[0] += 1
            k = n[0]
        if k == 2:
            time.sleep(2.5)  # one chunk far past the step's deadline
        idx = req["output_config"]["format"]["schema"]["properties"]["states"]["items"]["properties"]["i"]["enum"]
        whole = fake.answer
        part = {**whole, "states": [x for x in whole["states"] if x["i"] in idx],
                "views": [v for v in whole["views"] if v["i"] in idx]}
        r = inner(**req)
        r.content[0].text = json.dumps(part)
        return r
    fake.beta.messages.create = slow
    t0 = time.monotonic()
    got = vision.look(conn, root, "moment-0009", srcs, 89.0, 95.0)
    assert time.monotonic() - t0 < 2.0
    assert got is not None  # the chunks that came in time are used
    time.sleep(2.8)  # the abandoned request finishes in its thread and is settled
    with claude._ledger() as led:
        states = [r[0] for r in led.execute("SELECT state FROM requests").fetchall()]
    assert len(states) == 3 and "reserved" not in states


def test_the_looks_filter_rejects_colours_and_roles_by_looks_and_keeps_real_names():
    from engine.render import toptext
    for bad in ("Solistul în roșu pornește refrenul", "Chitaristul cu șapcă intră",
                "Basista în albastru ține ritmul"):
        assert toptext.breaks_rule(bad), bad
    for good in ("Mark Knopfler, live", "Take Five, live la club", "Aici urcă totul",
                 "Refrenul care ridică sala"):
        assert toptext.breaks_rule(good) is None, good
    for bad in ("Take 2 pornește", "După take-ul doi", "la mark, piesa pornește"):
        assert toptext.breaks_rule(bad), bad


def _rendering_clip(tmp_path, monkeypatch):
    from engine.capture.evening import Evening
    from engine.core import contract as c
    from engine.queue import store
    root = tmp_path / "ev"
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    ev = Evening(root)
    clip = c.Clip(id="clip-0001", moment_id=None, edit_id=None, profile_id="label", style_id="label",
                  files=c.ClipFiles(clean="/media/clips/clip-0001/clean.mp4",
                                    final="/media/clips/clip-0001/final.mp4"),
                  status="ready", rights="own", texts=c.ClipTexts(top_text="Un text"),
                  duration_s=4.0, text_rev=1, created_at="2026-12-12T18:00:00+02:00")
    store.add_clip(ev.conn, clip)
    store.mark_text(ev.conn, "clip-0001", "rendering", rev=1)
    return ev


def test_an_interrupted_text_render_ends_failed(tmp_path, monkeypatch):
    import types
    import pytest
    from engine.queue import store
    from engine.render import __main__ as cli
    from engine.render import text as text_layer
    ev = _rendering_clip(tmp_path, monkeypatch)

    def stop(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(text_layer, "apply", stop)
    args = types.SimpleNamespace(id="clip-0001", texts=None, style="ugc", rev=2)
    with pytest.raises(KeyboardInterrupt):
        cli.run_text(ev, args)
    clip = store.get_clip(ev.conn, "clip-0001")
    assert clip.text_state == "failed" and clip.text_error


def test_a_text_render_left_rendering_is_recovered_on_server_start(tmp_path, monkeypatch):
    from engine.queue import store
    ev = _rendering_clip(tmp_path, monkeypatch)
    assert store.recover_text(ev.conn) == ["clip-0001"]
    clip = store.get_clip(ev.conn, "clip-0001")
    assert clip.text_state == "failed" and clip.text_error
    assert store.recover_text(ev.conn) == []


def test_two_writers_never_get_the_same_edit_id(tmp_path, monkeypatch):
    from engine.capture.evening import Evening
    from engine.core import db
    from engine.edit import data as edit_data
    root = tmp_path / "ev"
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    ev = Evening(root)
    other = db.connect(root / "greffier.db") if (root / "greffier.db").exists() else None
    if other is None:
        other = db.connect(next(root.glob("*.db")))
    a = edit_data.next_edit_id(ev.conn)
    b = edit_data.next_edit_id(other)  # neither has saved its edit yet
    assert a != b
