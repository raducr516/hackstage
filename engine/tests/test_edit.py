"""Card A7, the edit on the beats: the "Gata când" lines on synthetic coverage
(the last one, the probe's moment, is measured by tools/measure_edit.py)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from engine.core import contract as c
from engine.core.fixtures import load_profiles
from engine.edit.plan import EditError, EditInput, Rhythm, Shot, SourceInfo, load_config, regie_cuts
from engine.edit.plan import plan as _plan

FRAME = 1 / 30
RULES = {p.id: p.rules.model_dump() for p in load_profiles()}


def plan(inp, cfg=None):
    """Card A7 / A9 behaviour (cuts on beats, the virtual camera as its own cut): the
    calmer cut of A9T off. The A9T rules have their own tests (test_a9t.py)."""
    base = load_config()
    base["calm"] = {**base.get("calm", {}), "enabled": False}
    return _plan(inp, cfg or base)


def grid(bpm: float, t0: float, t1: float, phase: float = 0.25) -> Rhythm:
    period = 60.0 / bpm
    beats = [round(phase + i * period, 4) for i in range(int((t1 - phase) / period) + 1)]
    return Rhythm(beats=beats, downbeats=beats[::4], tempo=bpm)


def mix(end: float = 200.0) -> SourceInfo:
    return SourceInfo(id="mix", name="Mixul", angle="unknown", reference=True, has_video=False,
                      archive=[(0.0, end)])


def cam(sid: str, angle: str, end: float = 200.0, **kw) -> SourceInfo:
    return SourceInfo(id=sid, name=sid, angle=angle, archive=[(0.0, end)], **kw)


def moment(start: float, peak: float, end: float, kind: str = "crowd_roar") -> dict:
    return {"id": "moment-0001", "kind": kind, "start_t": start, "peak_t": peak, "end_t": end}


def three_angles(**kw) -> EditInput:
    sources = [mix(), cam("cam-wide", "wide"), cam("cam-close", "closeup"),
               cam("cam-crowd", "crowd")]
    shots = [Shot(id=f"{s.id}-0001", source_id=s.id, start_t=0.0, end_t=200.0, angle=s.angle)
             for s in sources[1:]]
    args = dict(moment=moment(100.1, 108.3, 121.7), profile_id="label", rules=RULES["label"],
                sources=sources, shots=shots, rhythm=grid(120, 0, 200), audio_source_id="mix")
    args.update(kw)
    return EditInput(**args)


def on_beat(t: float, beats: list[float]) -> bool:
    return min(abs(t - b) for b in beats) <= FRAME


def at(edit: c.Edit, t: float) -> c.Cut:
    return next(x for x in edit.cuts if x.start_t <= t < x.end_t)


# ---------------------------------------------------------------- line 1


def test_three_simultaneous_angles_cut_on_the_beats():
    inp = three_angles()
    ed = plan(inp)
    beats, downs = inp.rhythm.beats, inp.rhythm.downbeats
    assert on_beat(ed.clip_start_t, downs), ed.clip_start_t
    assert on_beat(ed.clip_end_t, downs), ed.clip_end_t
    # A14: an automatic clip lasts at most 20 s: the moment's 21,6 s window loses its
    # first bar, the end stays
    assert ed.clip_start_t <= 102.1 + 0.2 and ed.clip_end_t >= 121.7 - 0.05
    assert 15 <= ed.clip_end_t - ed.clip_start_t <= 20.05
    for x in ed.cuts:
        assert on_beat(x.start_t, beats) and on_beat(x.end_t, beats), x
        n = round((x.end_t - x.start_t) / 0.5)
        assert 2 <= n <= 8, (n, x)
        assert x.reason and not x.borrowed
    assert len({x.angle for x in ed.cuts}) >= 2
    after = next(b for b in beats if b > 108.3)
    assert at(ed, after).angle == "crowd", [(x.start_t, x.angle) for x in ed.cuts]
    assert at(ed, 108.3).angle == "closeup"
    assert ed.tempo_bpm == 120.0 and ed.audio_source_id == "mix"


def test_the_same_data_gives_the_same_edit():
    assert plan(three_angles()).model_dump_json() == plan(three_angles()).model_dump_json()


def test_fast_tempo_is_halved_for_the_lengths():
    ed = plan(three_angles(rhythm=grid(240, 0, 200)))
    assert ed.tempo_bpm == 120.0
    for x in ed.cuts:
        assert 2 <= round((x.end_t - x.start_t) / 0.5) <= 8, x


def test_reasons_are_romanian_sentences_from_the_deciding_term():
    ed = plan(three_angles())
    texts = [x.reason for x in ed.cuts]
    assert any(t.startswith("la o bătaie după vârf, sala răspunde: publicul") for t in texts), texts
    assert any(t.startswith("vârful, chiar când sala urlă: prim-planul") for t in texts), texts


# ---------------------------------------------------------------- line 2


def broadcast_input() -> EditInput:
    """One edited source: the director's shots in succession, irregular lengths."""
    pattern = [("wide", 3.3), ("closeup", 5.1), ("crowd", 2.7), ("closeup", 6.4), ("aerial", 4.2),
               ("wide", 3.9), ("closeup", 2.3), ("other", 1.6), ("closeup", 7.1), ("crowd", 3.4),
               ("medium", 4.6), ("wide", 2.9)]
    shots, t, i = [], 0.0, 0
    while t < 300:
        angle, length = pattern[i % len(pattern)]
        shots.append(Shot(id=f"tv-{i + 1:04d}", source_id="tv", start_t=round(t, 3),
                          end_t=round(min(300.0, t + length), 3),
                          angle="closeup" if angle == "medium" else angle, confidence=0.8))
        t += length
        i += 1
    tv = SourceInfo(id="tv", name="Transmisia", angle="broadcast", reference=True,
                    archive=[(0.0, 300.0)])
    return EditInput(moment=moment(150.3, 158.0, 172.0), profile_id="ugc", rules=RULES["ugc"],
                     sources=[tv], shots=shots, rhythm=grid(128, 0, 300, phase=0.11),
                     audio_source_id="tv")


def test_one_edited_source_keeps_the_directors_cuts_and_borrows_once():
    inp = broadcast_input()
    ed = plan(inp)
    regie = regie_cuts(inp)["tv"]
    shots = {s.id: s for s in inp.shots}
    inner = [x.start_t for x in ed.cuts[1:]]
    own = [t for t in inner if min(abs(t - r) for r in regie) > 1 / 60]
    for t in own:
        assert min(abs(t - r) for r in regie) >= 0.5 - 1e-3, t
    borrowed = [x for x in ed.cuts if x.borrowed]
    assert borrowed, [(x.start_t, x.angle) for x in ed.cuts]
    seen = []
    for x in borrowed:
        assert x.angle in ("crowd", "wide", "aerial"), x
        a, b = x.picture_start_t, x.picture_start_t + (x.end_t - x.start_t)
        assert b <= ed.clip_start_t or a >= ed.clip_end_t, x  # from outside the clip
        assert abs((a + b) / 2 - 158.0) <= 90, x
        holder = [s for s in shots.values() if s.start_t <= a + 1e-6 and b <= s.end_t + 1e-6]
        assert holder and holder[0].angle == x.angle, x  # one shot of the director, no cut inside
        assert all(b <= p or a >= q for p, q in seen), (x, seen)  # never the same picture twice
        seen.append((a, b))
    for x in ed.cuts:
        assert x.angle != "other"
        if not x.borrowed:  # the live picture never shows a non-scene shot
            assert all(s.angle != "other" or s.end_t <= x.start_t or s.start_t >= x.end_t
                       for s in inp.shots), x


def test_label_profile_never_borrows():
    inp = broadcast_input()
    inp.profile_id, inp.rules = "label", RULES["label"]
    ed = plan(inp)
    assert not any(x.borrowed for x in ed.cuts)
    regie = regie_cuts(inp)["tv"]
    for x in ed.cuts[1:]:  # only the director cuts
        assert min(abs(x.start_t - r) for r in regie) <= 1 / 60, x


# ---------------------------------------------------------------- lines 3 and 4


def test_a_speech_moment_without_beats_gives_a_valid_edit():
    inp = three_angles(moment=moment(50.0, 58.0, 72.0, kind="speech"),
                       rhythm=Rhythm(no_rhythm=[(0.0, 200.0)]))
    ed = plan(inp)
    c.Edit.model_validate(ed.model_dump())
    assert ed.tempo_bpm is None
    # A14: at most 20 s (calm.auto_max_s): the 22 s window keeps its end and the peak
    assert ed.clip_start_t == 52.0 and ed.clip_end_t == 72.0
    for x in ed.cuts:
        rel = x.start_t - ed.clip_start_t
        assert abs(rel - round(rel)) < 1e-3, x  # one-second slots
        assert x.end_t - x.start_t >= 1.0


def test_no_rhythm_on_a_broadcast_cuts_on_shot_boundaries():
    inp = broadcast_input()
    inp.rhythm = Rhythm(no_rhythm=[(0.0, 300.0)])
    ed = plan(inp)
    regie = regie_cuts(inp)["tv"]
    assert ed.tempo_bpm is None
    for x in ed.cuts[1:]:
        rel = x.start_t - ed.clip_start_t
        on_second = abs(rel - round(rel)) < 1e-3
        on_shot = min(abs(x.start_t - r) for r in regie) <= 1 / 60
        assert on_second or on_shot, x
        if not on_shot:
            assert min(abs(x.start_t - r) for r in regie) >= 0.5 - 1e-3, x


def test_a_moment_five_seconds_from_the_start_gives_a_shorter_edit():
    inp = three_angles(moment=moment(0.0, 5.0, 13.5))
    ed = plan(inp)
    assert ed.clip_start_t >= 0.0 and ed.clip_start_t <= 5.0 - 1
    assert ed.clip_end_t - ed.clip_start_t < RULES["label"]["min_len_s"]
    assert on_beat(ed.clip_start_t, inp.rhythm.downbeats)


def test_a_capture_that_starts_late_clamps_the_clip():
    inp = three_angles(moment=moment(2.0, 9.0, 24.0))
    for s in inp.sources:
        s.archive = [(4.6, 200.0)]
    ed = plan(inp)
    assert ed.clip_start_t >= 4.6 and ed.clip_end_t >= 24.0 - 0.05


def test_no_picture_at_all_is_an_error_in_romanian():
    inp = three_angles()
    inp.sources = [mix()]
    with pytest.raises(EditError, match="arhivă"):
        plan(inp)


# ---------------------------------------------------------------- backlog A0, no. 5


def _cut(a: float, b: float) -> dict:
    return {"source_id": "s", "start_t": a, "end_t": b, "angle": "wide", "beats": 2,
            "visibility": 0.5}


@pytest.mark.parametrize("cuts", [
    [],                                            # empty
    [_cut(0, 1.0), _cut(1.05, 2.0)],               # a 50 ms gap
    [_cut(0, 1.05), _cut(1.0, 2.0)],               # a 50 ms overlap
    [_cut(0, 1.0), _cut(1.0, 1.01), _cut(1.01, 2.0)],  # shorter than a frame
])
def test_edit_validation_refuses_empty_gaps_and_overlaps(cuts):
    with pytest.raises(ValidationError):
        c.Edit(id="e", moment_id="m", profile_id="label", clip_start_t=0, clip_end_t=2.0,
               audio_source_id="s", cuts=cuts)
    c.Edit(id="e", moment_id="m", profile_id="label", clip_start_t=0, clip_end_t=2.0,
           audio_source_id="s", cuts=[_cut(0, 1.0), _cut(1.0, 2.0)])


# ---------------------------------------------------------------- through the brain and the server


def _evening_with_coverage(tmp_path, monkeypatch):
    """The A6 test evening (constructed hall, one source, ended) plus shots in
    succession and beats at 120 BPM in the database."""
    from engine.core import db
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path, shot=False)
    pattern = [("wide", 6.1), ("closeup", 4.3), ("crowd", 5.2), ("closeup", 7.4)]
    t, i, rows = 0.0, 0, []
    while t < 180:
        angle, length = pattern[i % len(pattern)]
        rows.append((f"proba-{i + 1:04d}", "proba", t, min(180.0, t + length), angle))
        t, i = t + length, i + 1
    beats = [0.25 + 0.5 * k for k in range(359)]
    with db.write(ev.conn):
        for sid, src, a, b, angle in rows:
            ev.conn.execute("INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, "
                            "angle, confidence, open, updated_seq) VALUES (?,?,?,?,?,?,?,0.9,0,1)",
                            (sid, src, a, b, a, b, angle))
        ev.conn.executemany("INSERT INTO beats(source_id, source_t, downbeat) VALUES ('proba',?,?)",
                            [(x, int(k % 4 == 0)) for k, x in enumerate(beats)])
        ev.conn.execute("INSERT INTO beat_windows(source_id, source_start, source_end, tempo, rhythm) "
                        "VALUES ('proba', 0, 180, 120.0, 1)")
    monkeypatch.setenv("GREFFIER_DATA", str(ev.root))
    return ev


def test_the_brain_edits_a_ready_moment_and_the_server_sends_it(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from engine.edit import data as edit_data
    from engine.journal import store as journal_store
    from engine.moments import live as brain_live
    from engine.server.app import create_app
    ev = _evening_with_coverage(tmp_path, monkeypatch)
    cl = TestClient(create_app("live"))
    with cl.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        b = brain_live.Brain(ev, mode="recorded")
        b.step()
        got = None
        for _ in range(40):
            e = ws.receive_json()
            if e["type"] == "edit.created":
                got = e["data"]
                break
    assert got is not None
    ed = c.Edit.model_validate(got)
    (m,) = [x for x in c.State.model_validate(cl.get("/api/state").json()).moments
            if x.status != "dropped"]
    assert m.status == "edited" and ed.moment_id == m.id
    # A14: the clip lies in the moment's window, the peak inside, at most 20 s long
    assert ed.clip_start_t >= m.start_t - 0.05 and ed.clip_end_t >= m.end_t - 0.05
    assert ed.clip_start_t <= m.peak_t - 2.0 and ed.clip_end_t - ed.clip_start_t <= 20.05
    assert [x.model_dump() for x in edit_data.edits(ev.conn)] == [ed.model_dump()]
    assert cl.get("/api/edits").json()[0]["id"] == ed.id
    b.step()  # the brain keeps `edited` and does not edit twice
    assert len(edit_data.edits(ev.conn)) == 1
    assert [x for x in c.State.model_validate(cl.get("/api/state").json()).moments
            if x.id == m.id][0].status == "edited"
    lines = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any(t.startswith(f"Montajul fazei {m.id}:") and "BPM" in t for t in lines), lines
    from engine.edit.__main__ import main
    assert main(["show"]) == 0


def test_the_brain_waits_for_the_archive_past_the_moment(tmp_path, monkeypatch):
    """The archive is indexed 2-5 s late: an edit made before it reaches past the
    moment's end would be cut short (seen in the short test)."""
    import time as _time

    from engine.core import db
    from engine.edit import data as edit_data
    from engine.moments import live as brain_live
    ev = _evening_with_coverage(tmp_path, monkeypatch)
    src = ev.source("proba")
    src.capture_state = "running"
    ev.save_source(src)
    with db.write(ev.conn):
        db.set_meta(ev.conn, "started_epoch", _time.time() - 160)
        db.set_meta(ev.conn, "stopped_epoch", None)
        held = ev.conn.execute("SELECT * FROM segments WHERE track='archive' AND start_t >= 146"
                               ).fetchall()
        ev.conn.execute("DELETE FROM segments WHERE track='archive' AND start_t >= 146")
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    (m,) = [x for x in b.det.moments if x.status in ("ready", "edited")]
    assert m.status == "ready" and not edit_data.edits(ev.conn)
    with db.write(ev.conn):
        ev.conn.executemany("INSERT INTO segments(source_id, track, idx, source_start, source_end, "
                            "start_t, end_t, file) VALUES (?,?,?,?,?,?,?,?)",
                            [tuple(r)[1:] for r in held])
    b.step()
    (ed,) = edit_data.edits(ev.conn)
    assert ed.clip_end_t >= m.end_t - 0.05


def test_beats_that_stop_early_do_not_cut_the_reaction_short():
    inp = three_angles()
    inp.rhythm.beats = [b for b in inp.rhythm.beats if b <= 112.0]
    inp.rhythm.downbeats = [b for b in inp.rhythm.downbeats if b <= 112.0]
    ed = plan(inp)
    assert ed.clip_end_t >= 121.7 - 0.05, ed.clip_end_t
