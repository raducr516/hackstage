"""Block A6: moments and the Redactor (fast tests, synthetic signals, no models,
no API). The figures on footage come from `tools/measure_moments.py`; ./smoke
checks the live path (C2)."""
from __future__ import annotations

import json
import os
import time

import numpy as np
import pytest

from engine.core import contract as c
from engine.core import db
from engine.journal import store as journal_store
from engine.moments import detect, editor, score
from engine.signals import potential as pot

CFG = pot.load_config()
RULES = {"min_len_s": 15.0, "max_len_s": 35.0, "edit_min_score": 50.0}


def curve(end: float, crowd=lambda t: 0.0, level=lambda t: 0.0, flash=lambda t: 0.0):
    """The A5 curve from its parts, at 0.5 s, plus the 1 s series."""
    ts = np.arange(0, end, detect.DT)
    p = np.array([pot.combine({"crowd": crowd(t), "level": level(t), "flash": flash(t)}, CFG)
                  for t in ts])
    f = np.array([flash(t) for t in ts])
    sec_t = np.arange(0, end, 1.0)
    sec = {"crowd_dev": np.array([crowd(t) for t in sec_t]),
           "level_dev": np.array([level(t) for t in sec_t]),
           "cheer": np.array([0.6 if crowd(t) > 2 else 0.01 for t in sec_t]),
           "music": np.full(len(sec_t), 0.5), "speech": np.zeros(len(sec_t)),
           "level_1s": np.full(len(sec_t), -18.0)}
    return p, f, sec


def hall(t: float) -> float:
    """A constructed hall peak: up from 132 s, 12 deviations at 134-139, calm at ~145 s."""
    if 132 <= t < 134:
        return 6.0 * (t - 132)
    if 134 <= t < 140:
        return 12.0
    if 140 <= t < 146:
        return 12.0 * (1 - (t - 140) / 6)
    return 0.0


def run_live(p, f, sec, end, step=2.0, shots=(), markers=None, rules=RULES):
    """The detector fed as the live process sees it: the data grows by `step`."""
    det = detect.Detector(rules, scorer=score.score)
    markers = dict(markers or {})
    for now in np.arange(step, end + step, step):
        n = int(min(now, end) / detect.DT)
        ns = int(min(now, end))
        snap = detect.Snapshot(now_t=float(now), pot=p[:n], flash=f[:n],
                               sec={k: v[:ns] for k, v in sec.items()}, shots=list(shots),
                               archive=(0.0, min(float(now), end)), cfg=CFG,
                               markers=[(i, t) for i, t in markers.items() if now - step < t <= now],
                               ended=now >= end)
        det.update(snap)
    return det


def test_one_ready_moment_on_the_constructed_hall_that_ends_after_the_calm():
    p, f, sec = curve(180, crowd=hall)
    shots = [(0.0, 125.0, "wide"), (125.5, 150.0, "closeup"), (150.0, 180.0, "wide")]
    det = run_live(p, f, sec, 180, shots=shots)
    ready = [m for m in det.moments if m.status == "ready"]
    assert len(ready) == 1 and len(det.moments) == 1, [(m.id, m.status) for m in det.moments]
    m = ready[0]
    calm = next(t for t in np.arange(m.peak_t, 180, 0.5) if p[int(t / 0.5)] < detect.LOW)
    assert m.peak_t - m.start_t >= 3.0 and m.end_t >= calm, (m.start_t, m.peak_t, m.end_t, calm)
    assert m.start_t == 125.5  # the shot boundary 6-12 s before the peak
    assert m.kind == "crowd_roar" and m.origin == "local" and m.total >= 70
    assert m.reason.startswith("Sala a urcat cu 12,0 abateri") and "Montat automat cu AI" in m.post_text
    c.Moment(**score.to_contract(m))  # the contract accepts it


def test_a_strobe_without_the_hall_gives_no_moment():
    """Card A6 and plan 6.6: flashes never make a moment, even with the music
    moving under them (level 3 deviations: the curve reaches HIGH with the flashes)."""
    strobe = lambda t: 1.0 if 60 <= t < 120 else 0.0  # noqa: E731
    level = lambda t: 3.0 if 60 <= t < 120 else 0.0  # noqa: E731
    p, f, sec = curve(180, level=level, flash=strobe)
    assert p[int(90 / 0.5)] >= detect.HIGH  # without the guard this would trigger
    det = run_live(p, f, sec, 180)
    assert det.moments == []


def test_a_marker_anywhere_gives_a_marker_moment_at_once():
    p, f, sec = curve(180)  # nothing happens in the signals
    det = detect.Detector(RULES, scorer=score.score)
    snap = detect.Snapshot(now_t=50.0, pot=p[:100], flash=f[:100],
                           sec={k: v[:50] for k, v in sec.items()}, archive=(0.0, 50.0), cfg=CFG,
                           markers=[(1, 49.0)])
    changed = det.update(snap)  # the same pass that reads the marker
    assert [(m.origin, m.status) for m in changed] == [("marker", "detected")]
    det2 = run_live(p, f, sec, 180, markers={1: 49.0})
    (m,) = det2.moments
    assert m.origin == "marker" and m.status == "ready" and m.start_t <= m.peak_t - 6


def test_a_moment_at_the_edge_of_the_recording_is_shortened():
    early = lambda t: 10.0 if 2 <= t < 8 else 0.0  # noqa: E731
    p, f, sec = curve(60, crowd=early)
    det = run_live(p, f, sec, 60)
    (m,) = det.moments
    assert m.start_t == 0.0 and m.peak_t >= 2.0 and m.end_t - m.start_t >= RULES["min_len_s"]


def test_overlapping_candidates_are_merged():
    two = lambda t: 10.0 if (100 <= t < 103 or 104 <= t < 108) else 0.0  # noqa: E731
    p, f, sec = curve(150, crowd=two)
    det = run_live(p, f, sec, 150)
    live = [m for m in det.moments if m.status != "dropped" or not m.reason.startswith("Unită")]
    assert len(live) == 1, [(m.id, m.status, m.start_t, m.end_t) for m in det.moments]
    assert len(det.triggers) == 2  # two triggers, one moment


def test_a_level_surge_without_the_hall_waits_then_is_judged_on_the_music():
    """Block A9 (the people's premise): a moment the hall ignores no longer
    expires; after a minute it is judged on the music alone."""
    surge = lambda t: 8.0 if 50 <= t < 56 else 0.0  # noqa: E731
    p, f, sec = curve(150, level=surge)
    det = detect.Detector(RULES, scorer=score.score)
    seen = []
    for now in np.arange(2, 150, 2.0):
        n, ns = int(now / 0.5), int(now)
        det.update(detect.Snapshot(now_t=float(now), pot=p[:n], flash=f[:n],
                                   sec={k: v[:ns] for k, v in sec.items()},
                                   archive=(0.0, float(now)), cfg=CFG))
        seen.append(det.moments[0].status if det.moments else None)
    assert "pending" in seen and "expired" not in seen, seen
    assert seen[-1] in ("ready", "dropped"), seen
    assert det.moments[0].hall_measured is False


# ---------------------------------------------------------------- the Redactor


def _profile() -> c.Profile:
    from engine.core.fixtures import load_profiles
    return {p.id: p for p in load_profiles()}["label"]


def _walk(schema, path="$"):
    yield path, schema
    for k, v in schema.get("properties", {}).items():
        yield from _walk(v, f"{path}.{k}")
    if "items" in schema:
        yield from _walk(schema["items"], f"{path}[]")


def test_the_request_has_the_shape_the_skill_documents():
    """Step 5, checked without sending anything (D8 is not "da")."""
    lines = [c.JournalLine(seq=1, t=12.0, kind="sound", text="0:12 Sala a urcat cu 3,0 abateri.",
                           values={"crowd_dev": 3.0}, confidence=1.0)]
    req = editor.build_request(_profile(), lines, editor.Tail(now_t=20.0))
    assert set(req) == {"model", "max_tokens", "betas", "fallbacks", "cache_control", "system",
                        "messages", "output_config"}
    assert req["model"] == "claude-opus-5-5"
    assert req["output_config"]["effort"] == "low"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert req["cache_control"] == {"type": "ephemeral"}            # automatic caching
    assert req["system"][-1]["cache_control"] == {"type": "ephemeral"}  # end of the fixed part
    assert req["betas"] == ["server-side-fallback-2026-07-01"] and req["fallbacks"] == "default"
    for banned in ("temperature", "top_p", "top_k", "tool_choice", "tools", "thinking"):
        assert banned not in req
    for path, node in _walk(req["output_config"]["format"]["schema"]):
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False, path
            assert set(node["required"]) == set(node["properties"]), path
    # the fixed part is over the 512-token minimum the skill gives for Opus 5.5
    assert len(req["system"][0]["text"]) > 2600
    content = req["messages"][0]["content"]
    assert "0:12 Sala a urcat" in content[0]["text"] and "acum_t" in content[1]["text"]
    json.dumps(req)  # it is plain JSON: the recordings hold it as it is


class _Usage:
    input_tokens, output_tokens = 1200, 300
    cache_read_input_tokens, cache_creation_input_tokens = 900, 0


class _Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class _Resp:
    def __init__(self, stop, text='{"moments": []}', details=None):
        self.stop_reason, self.content, self.usage = stop, [_Block(text)], _Usage()
        self.stop_details = details


def test_the_stop_reason_is_checked_before_the_content():
    answer, usage = editor.parse_response(_Resp("end_turn"))
    assert answer == {"moments": []} and usage["cache_read_input_tokens"] == 900
    for stop in ("refusal", "max_tokens", "pause_turn"):
        with pytest.raises(editor.EditorError):
            editor.parse_response(_Resp(stop))
    assert editor.cost_usd(usage) == pytest.approx((1200 * 4 + 300 * 20 + 900 * 0.2) / 1e6)


def test_no_call_leaves_without_decision_d8(monkeypatch):
    monkeypatch.delenv(editor.NO_CALLS_ENV, raising=False)  # D8 alone must stop it too
    monkeypatch.delenv("GREFFIER_D8", raising=False)
    from engine.core import claude
    monkeypatch.setattr(claude, "_dotenv", lambda: {})  # a work copy's own .env may say D8=da
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-not-a-real-key")
    with pytest.raises(editor.EditorError, match="D8"):
        editor.call_live({"model": editor.MODEL})
    from engine.moments.live import resolve_mode
    monkeypatch.setenv("GREFFIER_EDITOR", "live")
    assert resolve_mode()[0] == "recorded"


# ---------------------------------------------------------------- the brain on a database


def _evening(tmp_path, end=180.0, crowd=hall, now=200.0, shot=True):
    from engine.capture.evening import Evening, make_source
    ev = Evening(tmp_path / "ev")
    src = make_source({"id": "proba", "uri": "p.mp4", "offset_s": 0.0})
    src.sync_reference, src.capture_state = True, "ended"
    ev.save_source(src, media="av")
    p, f, sec = curve(end, crowd=crowd)
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('',0,0.5,?)",
                        (json.dumps({"potential": p.tolist()}),))
        ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES ('proba',0,1,?)",
                        (json.dumps({k: v.tolist() for k, v in sec.items()}),))
        for i in range(int(end // 2)):
            ev.conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, "
                            "start_t, end_t, file) VALUES ('proba','archive',?,?,?,?,?,'x')",
                            (i, 2.0 * i, 2.0 * i + 2, 2.0 * i, 2.0 * i + 2))
        if shot:  # one wide shot over everything, so the moment's edit (A7) can be made
            ev.conn.execute("INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, "
                            "angle, confidence, open, updated_seq) VALUES ('proba-0000','proba',0,?,0,?,"
                            "'wide',0.9,0,1)", (end, end))
        db.set_meta(ev.conn, "preset", {"name": "test A6"})
        db.set_meta(ev.conn, "started_epoch", time.time() - now)
        db.set_meta(ev.conn, "stopped_epoch", time.time())
    return ev


def _moments(ev):
    return [c.Moment.model_validate_json(r["data"]) for r in
            ev.conn.execute("SELECT data FROM moments ORDER BY id")]


def test_without_network_the_moment_comes_out_local(tmp_path, monkeypatch):
    from engine.moments import live as brain_live
    ev = _evening(tmp_path)
    calls = []

    def no_network(request):
        calls.append(request)
        raise editor.EditorError("fără rețea")
    monkeypatch.setattr(editor, "call_live", no_network)
    b = brain_live.Brain(ev, mode="live")
    for _ in range(5):
        b.step()
        time.sleep(0.05)
    (m,) = [x for x in _moments(ev) if x.status != "dropped"]
    assert m.origin == "local" and m.status in ("ready", "edited") and len(calls) == 1
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("fără rețea" in x and "decizia locală" in x for x in text), text


def test_an_answer_with_a_time_in_the_future_is_refused_and_nothing_is_cut(tmp_path, monkeypatch):
    from engine.moments import live as brain_live
    monkeypatch.setenv("GREFFIER_LAST_RESORT", "0")  # A12: this ended evening has no moment on purpose
    ev = _evening(tmp_path, crowd=lambda t: 0.0, now=100.0)
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    item = {"start_t": 110.0, "peak_t": 118.0, "end_t": 135.0, "status": "ready",
            "kind": "crowd_roar", "subject": "scena", "score": {"hook": 20, "strength": 20,
            "clarity": 15, "reaction": 12, "quality": 12}, "confidence": 0.9, "reason": "x",
            "top_text": "x", "post_text": "x", "safety_flags": []}
    b.apply({"moments": [item]}, "editor", b.snap)
    assert _moments(ev) == []
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("timp din viitor" in x and "nu se taie nimic" in x for x in text), text
    ok = {**item, "start_t": 60.0, "peak_t": 68.0, "end_t": 85.0}  # the same, in the past
    b.apply({"moments": [ok]}, "editor", b.snap)
    (m,) = _moments(ev)
    assert m.origin == "editor" and m.start_t == 60.0


def test_two_triggers_within_five_seconds_make_one_call(tmp_path):
    from engine.moments import live as brain_live
    ev = _evening(tmp_path, crowd=lambda t: 0.0, now=100.0)
    b = brain_live.Brain(ev, mode="local")
    b.last_call_t = 1e9  # no routine call in this test
    b.det.triggers.append((10.0, "moment-0001"))
    b._schedule(detect.Snapshot(now_t=10.0))
    b.det.triggers.append((13.0, "moment-0002"))
    b._schedule(detect.Snapshot(now_t=13.0))
    assert b.n_calls == 0
    b._schedule(detect.Snapshot(now_t=15.1))
    b._schedule(detect.Snapshot(now_t=16.0))
    assert b.n_calls == 1
    rec = editor.load_recording("test A6", 1)
    assert rec["made_by"] == "local" and rec["request"]["model"] == "claude-opus-5-5"


def test_recordings_are_found_again_by_preset_and_call_number(tmp_path):
    from engine.moments import live as brain_live
    ev = _evening(tmp_path)
    b = brain_live.Brain(ev, mode="recorded")
    for _ in range(3):
        b.step()
    first = _moments(ev)
    n = b.n_calls
    assert n >= 1 and editor.load_recording("test A6", 1) is not None
    ev2 = _evening(tmp_path / "again")
    b2 = brain_live.Brain(ev2, mode="recorded")
    for _ in range(3):
        b2.step()
    assert [(m.start_t, m.end_t, m.status, m.reason) for m in _moments(ev2)] == \
        [(m.start_t, m.end_t, m.status, m.reason) for m in first]
    assert b2.n_calls == n  # the same calls, read back


# ---------------------------------------------------------------- needs a real call (D8)

needs_d8 = pytest.mark.real_call  # skipped unless `--real-calls` (conftest.py)


@needs_d8
def test_the_second_real_call_reads_from_the_cache():  # pragma: no cover - D8
    lines = [c.JournalLine(seq=i, t=float(i), kind="sound", text=f"0:{i:02d} linie", values={},
                           confidence=1.0) for i in range(1, 30)]
    req = editor.build_request(_profile(), lines, editor.Tail(now_t=30.0))
    editor.call_live(req)
    _, usage, _ = editor.call_live(req)
    assert usage["cache_read_input_tokens"] > 0


@needs_d8
def test_median_latency_of_ten_real_calls():  # pragma: no cover - D8
    req = editor.build_request(_profile(), [], editor.Tail(now_t=30.0))
    lat = sorted(editor.call_live(req)[2] for _ in range(10))
    print(f"mediana latenței: {lat[5]:.1f} s")
    assert lat[5] < 60


def test_a_recorded_answer_in_git_breaks_the_hygiene_rule(tmp_path):
    from engine.tests.hygiene import find_violations
    bad = find_violations(tmp_path, ["redactor/test-a6/call-0001.json", "x/call-0002.json"])
    assert len(bad) == 2 and all("răspuns înregistrat" in b for b in bad)
    assert find_violations(tmp_path, ["engine/moments/editor.py"]) == []


# ---------------------------------------------------------------- "Asta!" through the server


def test_asta_through_the_server_gives_a_marker_moment_within_ten_seconds(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from engine.moments import live as brain_live
    from engine.server.app import create_app
    ev = _evening(tmp_path, crowd=lambda t: 0.0, now=100.0)
    monkeypatch.setenv("GREFFIER_DATA", str(ev.root))
    monkeypatch.setenv("GREFFIER_LAST_RESORT", "0")  # A12: only the marker's moment here
    cl = TestClient(create_app("live"))
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    with cl.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        t0 = time.monotonic()
        r = cl.post("/api/markers", json={"t": 42.0, "note": "telefon"})
        assert r.status_code == 202 and r.json()["t"] == 42.0
        b.step()  # the brain's next pass (every 0.5 s live)
        got = None
        while got is None and time.monotonic() - t0 < 10:
            e = ws.receive_json()
            if e["type"] == "moment.created":
                got = e["data"]
        assert got is not None and got["origin"] == "marker", got
        assert got["start_t"] <= 42.0 - detect.MARKER_LAG_S <= got["end_t"]
        assert time.monotonic() - t0 < 10
    assert cl.post("/api/markers", json={"t": 500}).status_code == 422  # in the future
    assert cl.post("/api/markers", json={"t": "x"}).status_code == 422
    state = c.State.model_validate(cl.get("/api/state").json())
    assert state.figures.moments == 1 and state.cost.mode == "recorded"
    assert any(p.name == "brain" for p in state.processes)


def test_the_brain_keeps_a_moment_the_edit_marked(tmp_path):
    from engine.moments import live as brain_live
    ev = _evening(tmp_path)
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    (m,) = _moments(ev)
    with db.write(ev.conn):  # what A7 does when the edit is made
        ev.conn.execute("UPDATE moments SET data=? WHERE id=?",
                        (m.model_copy(update={"status": "edited"}).model_dump_json(), m.id))
    b._write([b.det.moments[0]])
    assert _moments(ev)[0].status == "edited"
