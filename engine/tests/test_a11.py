"""A11: the chat and the recuts. No test calls the API (Claude's understanding
runs on the fake client of test_aw)."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from engine.chat import ops, rules
from engine.chat import store as chat_store
from engine.core import claude
from engine.core import contract as c
from engine.core import db
from engine.tests.test_aw import FakeClient, live  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
STORED = ROOT / "data" / "ac-four-b"


# ---------------------------------------------------------------- rules (no network)

@pytest.mark.parametrize("text,want", [
    ("fă-l mai scurt", {"op": "recut", "shorter": True}),
    ("fa-l mai scurt", {"op": "recut", "shorter": True}),
    ("la jumătate", {"op": "recut", "half": True}),
    ("doar 10 secunde", {"op": "recut", "shorten_to_s": 10.0}),
    ("începe cu două secunde mai devreme", {"op": "recut", "shift_start_s": -2.0}),
    ("incepe cu 3 secunde mai tarziu", {"op": "recut", "shift_start_s": 3.0}),
    ("mai mult din cadrul larg", {"op": "recut", "more_angles": ["wide"]}),
    ("mai putin prim-plan", {"op": "recut", "less_angles": ["closeup"]}),
    ("mai mult public", {"op": "recut", "more_angles": ["crowd"]}),
    ("mai mult din camera de pe telefon", {"op": "recut", "more_sources": ["mobile"]}),
    ("mai mult pe solist", {"op": "recut", "focus": "singer"}),
    ("fără cadre împrumutate", {"op": "recut", "borrowed": False}),
    ("fara cadre imprumutate", {"op": "recut", "borrowed": False}),
    ("pune stilul UGC", {"op": "style", "style_id": "ugc"}),
    ("de acum, mai mult cadru larg", {"op": "standing", "more_angles": ["wide"]}),
    ("unde a intrat vocea?", {"op": "find", "what": "voice"}),
    ("care e cel mai tare moment?", {"op": "find", "what": "loudest"}),
])
def test_basic_wordings_are_understood_by_rules(text, want):
    assert rules.parse(text, ["label", "ugc"]) == want


def test_other_wordings_go_to_claude():
    assert rules.parse("fă-l să înceapă pe chitaristul din stânga și ține-l mai mult pe solist") is None
    assert rules.parse("fă-l mai frumos") is None


# ---------------------------------------------------------------- the window (pure)

DOWNS = [round(80 + 2.2 * k, 3) for k in range(20)]


def test_shorter_keeps_the_peak_and_lands_on_bar_starts():
    a, b, _ = ops.new_window({"half": True}, 87.6, 105.2, 95.0, 0.0, 300.0, DOWNS, 2.2)
    assert a in DOWNS and b in DOWNS and a <= 95.0 <= b
    assert abs((b - a) - 8.8) < 1.2


def test_the_start_moves_earlier_on_a_bar_start_and_the_end_stays():
    a, b, what = ops.new_window({"shift_start_s": -2.0}, 88.8, 105.2, 95.0, 0.0, 300.0, DOWNS, 2.2)
    assert a == 86.6 and b == 105.2 and "mai devreme" in what


def test_a_window_that_cannot_be_met_says_why():
    with pytest.raises(ops.CannotDo, match="arhivă"):
        ops.new_window({"shift_start_s": -10.0}, 87.6, 105.2, 95.0, 85.0, 300.0, DOWNS, 2.2)
    with pytest.raises(ops.CannotDo, match="secunde"):
        ops.new_window({"shorten_to_s": 2.0}, 87.6, 105.2, 95.0, 0.0, 300.0, DOWNS, 2.2)


# ---------------------------------------------------------------- the store, the route, a restart

def _evening(tmp_path, monkeypatch):
    from engine.capture.evening import Evening
    root = tmp_path / "ev"
    ev = Evening(root)
    db.set_meta(ev.conn, "started_at", "2026-12-12T23:00:00+02:00")
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    return ev


def test_the_route_answers_at_once_and_the_request_is_in_the_state(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import engine.server.live as live_mod
    from engine.server.app import create_app
    ev = _evening(tmp_path, monkeypatch)
    started = []

    class P:
        pid = 999999

    cl = TestClient(create_app("live"))
    monkeypatch.setattr(live_mod.subprocess, "Popen", lambda args, **k: started.append(args) or P())
    assert cl.post("/api/chat", json={}).status_code == 422
    assert cl.post("/api/chat", json={"text": "x", "clip_id": "clip-0404"}).status_code == 404
    r = cl.post("/api/chat", json={"text": "fă-l mai scurt"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["request"]["id"] == "chat-0001"
    assert body["request"]["text"] == "fă-l mai scurt" and body["request"]["created_at"]
    assert started and started[0][-2:] == ["run", "chat-0001"]
    st = cl.get("/api/state").json()
    assert st["chat"]["requests"][0]["id"] == "chat-0001"
    assert st["chat"]["replies"][0]["status"] == "working"
    assert cl.get("/api/chat").json()["replies"][0]["request_id"] == "chat-0001"
    kinds = [k for _, k, _ in __import__("engine.capture.uploads", fromlist=["x"]).events_after(ev.conn, 0)]
    assert kinds == ["chat.request", "chat.reply"]
    c.Chat.model_validate(st["chat"])


def test_a_request_left_working_by_a_restart_ends_failed(tmp_path, monkeypatch):
    ev = _evening(tmp_path, monkeypatch)
    req, _ = chat_store.add_request(ev.conn, "fă-l mai scurt", None, None, "lucrez")
    chat_store.set_worker(ev.conn, req.id, 999999)  # a worker that no longer runs
    assert chat_store.recover(ev.conn) == [req.id]
    last = chat_store.chat(ev.conn).replies[-1]
    assert last.status == "failed" and "repornit" in last.text
    assert chat_store.recover(ev.conn) == []  # once


def test_not_understood_without_a_key_lists_what_can_be_asked(tmp_path, monkeypatch):
    from engine.chat.__main__ import run
    ev = _evening(tmp_path, monkeypatch)
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    req, _ = chat_store.add_request(ev.conn, "fă-l mai frumos", None, None, "lucrez")
    assert run(ev, req.id) == 0
    last = chat_store.chat(ev.conn).replies[-1]
    assert last.status == "failed" and last.text.startswith("Nu am înțeles") and "mai scurt" in last.text
    assert any("nu a fost înțeleasă" in j.text for j in __import__(
        "engine.journal.store", fromlist=["x"]).lines(ev.conn))


def test_claude_chooses_the_operation_through_the_schema(live, tmp_path, monkeypatch):  # noqa: F811
    from engine.chat import understand
    ev = _evening(tmp_path, monkeypatch)
    live.answer = {"op": "recut", "shorten_to_s": None, "half": False, "shift_start_s": None,
                   "more_angles": [], "less_angles": [], "more_sources": [], "less_sources": [],
                   "focus": "singer", "open_on": "A", "borrowed": None, "max_shots": None,
                   "style_id": None, "what": None, "explanation": "Începe pe A."}
    op, said, info = understand.ask(ev, "fă-l să înceapă pe chitaristul din stânga", None, ["label", "ugc"])
    assert op == {"op": "recut", "focus": "singer", "open_on": "A"} and said == "Începe pe A."
    req = live.calls[0]
    assert req["output_config"]["format"]["schema"] == understand.SCHEMA
    assert claude.spent()[3].get("chat", 0) > 0  # the one ledger, use "chat"
    live.answer = {**live.answer, "op": "unknown"}
    assert understand.ask(ev, "ceva", None, ["label"])[0] is None


def test_an_evening_instruction_weights_the_later_edits(tmp_path, monkeypatch):
    from engine.edit.data import standing_wish
    ev = _evening(tmp_path, monkeypatch)
    ops.standing(ev, {"op": "standing", "more_angles": ["wide"]}, "chat-0001")
    assert standing_wish(ev.conn) == {"more_angles": ["wide"]}
    ops.standing(ev, {"op": "standing", "less_angles": ["wide"]}, "chat-0002")
    assert standing_wish(ev.conn) == {"less_angles": ["wide"]}


def test_the_journal_search_finds_where_the_voice_came_in(tmp_path, monkeypatch):
    ev = _evening(tmp_path, monkeypatch)
    for t, kind, text in [(12.0, "music", "0:12 Muzica a pornit."), (45.0, "music", "0:45 Se cântă cu vocea."),
                          (70.0, "music", "1:10 Vocea s-a oprit.")]:
        ev.conn.execute("INSERT INTO journal(data) VALUES (?)", (json.dumps(
            {"t": t, "kind": kind, "source_id": None, "text": text, "values": {}, "confidence": 1.0}),))
    text, _ = ops.find(ev, "voice", "chat-0001")
    assert "0:45" in text


# ---------------------------------------------------------------- backlog rows

def test_two_writers_never_share_an_edit_id(tmp_path):
    """A7 no. 2: the chat's recuts run beside the brain; with two connections writing
    at once every edit gets its own id and both are stored (a plain INSERT: a
    repeated id fails instead of replacing the first edit)."""
    from engine.capture.evening import Evening
    from engine.edit import data as edit_data
    root = tmp_path / "ev"
    Evening(root)
    got, errors = [], []

    def writer(n):
        try:
            ev = Evening(root)
            for _ in range(n):
                eid = edit_data.next_edit_id(ev.conn)
                ed = c.Edit(id=eid, moment_id="moment-0001", profile_id="label", audio_source_id="mix",
                            clip_start_t=0.0, clip_end_t=10.0, cuts=[_cut(start_t=0.0, end_t=10.0)])
                edit_data.save_edit(ev, ed)
                got.append(eid)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    ts = [threading.Thread(target=writer, args=(10,)) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors
    ev = Evening(root)
    ids = [r[0] for r in ev.conn.execute("SELECT id FROM edits")]
    assert len(ids) == 20 and len(set(got)) == 20
    ed = c.Edit(id=ids[0], moment_id="moment-0001", profile_id="label", audio_source_id="mix",
                clip_start_t=0.0, clip_end_t=10.0, cuts=[_cut(start_t=0.0, end_t=10.0)])
    with pytest.raises(sqlite3.IntegrityError):
        edit_data.save_edit(ev, ed)


def _cut(**kw):
    base = dict(source_id="cam1", start_t=10.0, end_t=12.0, angle="wide", beats=4, borrowed=False,
                crop=[], visibility=1.0, reason="x")
    return c.Cut(**{**base, **kw})


def test_a_rejected_borrowed_insert_is_banned_by_its_picture():
    """AW no. 4: a borrowed insert the judge objected to cannot come back unchanged."""
    from engine.edit.data import forbid_entry, same_as, unchanged
    from engine.edit.plan import Cand, Planner, Shot, SourceInfo
    x = _cut(borrowed=True, picture_start_t=40.0, angle="crowd")
    f = forbid_entry(x)
    assert f == ("cam1", 40.0, 42.0, None, "picture")
    again = _cut(borrowed=True, picture_start_t=40.5, start_t=20.0, end_t=22.0, angle="crowd")
    assert same_as(again, *f)
    assert not same_as(_cut(start_t=40.0, end_t=42.0), *f)  # the camera's own picture is not banned
    ed = c.Edit(id="e", moment_id="m", profile_id="ugc", audio_source_id="mix", clip_start_t=20.0,
                clip_end_t=22.0, cuts=[again])
    assert unchanged(ed, [f])
    p = Planner.__new__(Planner)
    p.inp = type("I", (), {"forbidden": [f]})()
    src = SourceInfo(id="cam1", name="c", angle="wide", offset_s=0, sync_state="locked", sync_confidence=9,
                     reference=False, has_video=True, width=1920, height=1080, archive=[(0, 300)])
    borrowed = Cand(key="borrow:s1", src=src, shot=Shot(id="s1", source_id="cam1", start_t=39.0, end_t=44.0,
                                                         angle="crowd", confidence=0.9))
    assert p.forbidden_at(borrowed, 20.0, 22.0)
    assert not p.forbidden_at(Cand(key="cam1", src=src), 40.0, 42.0)
    assert p.own_forbidden() == set()


def test_the_reason_for_review_is_written_whole():
    """C4: why a clip is "de văzut", on the clip and in the journal."""
    from engine.core.fixtures import load_profiles
    from engine.render.edit import review_reason
    prof = {p.id: p for p in load_profiles()}["label"]
    why = review_reason({"score_total": 62.3, "confidence": 0.9}, prof)
    assert why == "scorul fazei, 62,3, e sub pragul de 70"
    assert review_reason({"score_total": 80, "confidence": 0.9}, prof) is None
    assert "review_reason" in c.Clip.model_fields


def test_the_cost_mode_says_live_when_calls_are_real(tmp_path, monkeypatch):
    """C6b: an evening with paid requests says `live`, whatever the Redactor's mode."""
    from engine.moments import live as brain
    ev = _evening(tmp_path, monkeypatch)
    monkeypatch.setattr(claude, "spent", lambda evening=None: (1.0, 0.5, 3, {"vision": 1.0}))
    assert brain.cost_state(ev.conn, mode="recorded").mode == "live"
    monkeypatch.setattr(claude, "spent", lambda evening=None: (0.0, 0.0, 0, {}))
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    assert brain.cost_state(ev.conn, mode="recorded").mode == "recorded"


# ---------------------------------------------------------------- on a stored four-camera evening

def _stored(tmp_path) -> Path:
    if not (STORED / "greffier.db").is_file():
        pytest.skip("seara păstrată data/ac-four-b lipsește")
    root = tmp_path / "four"
    root.mkdir()
    src = sqlite3.connect(STORED / "greffier.db")
    dst = sqlite3.connect(root / "greffier.db")
    src.backup(dst)
    src.close()
    dst.close()
    for name in ("sources", "shots"):
        (root / name).symlink_to(STORED / name)
    (root / "clips").mkdir()
    shutil.copytree(STORED / "clips" / "clip-0002", root / "clips" / "clip-0002")
    (root / ".greffier-data").write_text((STORED / ".greffier-data").read_text())
    return root


@pytest.mark.slow
def test_recuts_on_the_stored_evening_are_new_clips_and_repeatable(tmp_path, monkeypatch):
    from engine.capture.evening import Evening
    from engine.queue import store as queue
    monkeypatch.setenv("GREFFIER_NO_CALLS", "1")
    monkeypatch.setenv("GREFFIER_PEOPLE", "1")
    root = _stored(tmp_path)
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    ev = Evening(root)
    old = queue.get_clip(ev.conn, "clip-0002")
    sha = hashlib.sha256((root / "clips" / "clip-0002" / "final.mp4").read_bytes()).hexdigest()
    t0 = time.monotonic()
    text, cid = ops.recut(ev, old, {"op": "recut", "shorter": True}, "chat-0001")
    assert time.monotonic() - t0 <= 30.0
    new = queue.get_clip(ev.conn, cid)
    assert new.judge is None and new.duration_s < old.duration_s and "fără ultimul cuvânt" in text
    first = ops.edit_of(ev.conn, new.edit_id)
    assert first.clip_start_t <= 95.0 <= first.clip_end_t
    _, cid2 = ops.recut(ev, old, {"op": "recut", "shorter": True}, "chat-0002")
    second = ops.edit_of(ev.conn, queue.get_clip(ev.conn, cid2).edit_id)
    assert ops.same_cuts(first, second)  # the same data and request give the same edit
    with pytest.raises(ops.CannotDo, match="publicul"):
        ops.recut(ev, old, {"op": "recut", "more_angles": ["crowd"]}, "chat-0003")
    assert hashlib.sha256((root / "clips" / "clip-0002" / "final.mp4").read_bytes()).hexdigest() == sha
    assert queue.get_clip(ev.conn, "clip-0002") == old


def test_the_websocket_sends_the_request_and_its_replies(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import engine.server.live as live_mod
    from engine.server.app import create_app
    ev = _evening(tmp_path, monkeypatch)
    cl = TestClient(create_app("live"))

    class P:
        pid = 999999
    monkeypatch.setattr(live_mod.subprocess, "Popen", lambda args, **k: P())
    with cl.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        rid = cl.post("/api/chat", json={"text": "fă-l mai scurt"}).json()["request"]["id"]
        chat_store.reply(ev.conn, rid, "Gata.", "recut", "clip-0002", "done")
        seen = []
        end = time.monotonic() + 5
        while time.monotonic() < end and len([k for k in seen if k == "chat.reply"]) < 2:
            ev_ = ws.receive_json()
            if ev_["type"].startswith("chat."):
                seen.append(ev_["type"])
                c.EVENT_PAYLOADS[ev_["type"]].model_validate(ev_["data"])
        assert seen == ["chat.request", "chat.reply", "chat.reply"]
