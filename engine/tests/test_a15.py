"""Card A15: the demo's start (models before the first frame), reset, no internet,
backup clips from a rehearsal. All fast, no API, no footage."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time

import pytest
from engine.tests.test_a12 import live  # noqa: F401  (fixture)

from engine.capture.evening import Evening
from engine.core import claude, db
from engine.core import contract as c
from engine.core import warm
from engine.queue import store


# ---------------------------------------------------------------- the held start


def test_hold_returns_at_once_without_a_held_evening(tmp_path):
    ev = Evening(tmp_path / "ev")
    called = []
    assert warm.hold(ev, "shots", lambda: called.append(1)) is None
    assert called == []


def test_hold_loads_the_models_then_waits_for_the_capture(tmp_path):
    ev = Evening(tmp_path / "ev")
    db.set_meta(ev.conn, "hold", True)
    loaded = []

    def release_later():
        while warm.ready(ev.conn, ["shots"]) != ["shots"]:
            time.sleep(0.02)
        time.sleep(0.2)
        conn = db.connect(db.evening_path(ev.root))
        db.set_meta(conn, "hold", False)
        conn.close()
    t = threading.Thread(target=release_later)
    t.start()
    t0 = time.monotonic()
    took = warm.hold(ev, "shots", lambda: loaded.append(1))
    t.join()
    assert loaded == [1] and took is not None
    assert time.monotonic() - t0 >= 0.2  # it waited for the release
    assert db.get_meta(ev.conn, "warm_shots") is not None


def test_a_held_evening_starts_its_capture_only_at_release(tmp_path, monkeypatch):
    ev = Evening(tmp_path / "ev")
    started = []
    monkeypatch.setattr(Evening, "_start_sources", lambda self, specs, speed, t0: started.append(specs))
    for name in ("_spawn_sync", "_spawn_shots", "_spawn_audio", "_spawn_brain", "_spawn_render"):
        monkeypatch.setattr(Evening, name, lambda self: None)
    preset = tmp_path / "p.json"
    preset.write_text(json.dumps({"name": "x", "speed": 1, "sources": [
        {"id": "cam1", "uri": "nu-exista.mp4", "input_kind": "file"}]}))
    db.set_meta(ev.conn, "warm_shots", 1.0)  # from an older evening
    ev.start(preset, hold=True)
    assert started == [] and db.get_meta(ev.conn, "hold") is True
    assert db.get_meta(ev.conn, "warm_shots") is None
    before = db.get_meta(ev.conn, "started_epoch")
    time.sleep(0.05)
    ev.release()
    assert len(started) == 1 and started[0][0]["id"] == "cam1"
    assert db.get_meta(ev.conn, "hold") is False
    assert db.get_meta(ev.conn, "started_epoch") > before  # show time 0 is the release


# ---------------------------------------------------------------- no internet


@pytest.fixture
def evening_dir(tmp_path, monkeypatch):
    root = tmp_path / "ev"
    Evening(root).close()
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    monkeypatch.setenv("GREFFIER_REHEARSAL", str(tmp_path / "rep"))
    monkeypatch.delenv("GREFFIER_OFFLINE", raising=False)
    return root


def test_a_failed_check_is_shared_with_the_other_processes(evening_dir, monkeypatch):
    monkeypatch.setattr(claude, "_probe", lambda: (False, "fără legătură cu api (test)"))
    ok, why = claude.online(fresh=True)
    assert not ok and "test" in why
    net = json.loads((evening_dir / "net.json").read_text())
    assert net["online"] is False and net["until_epoch"] > time.time()
    # another process (empty cache, a probe that would pass) still sees it down
    claude._NET.clear()
    monkeypatch.setattr(claude, "_probe", lambda: (True, ""))
    assert claude.online()[0] is False
    # the server's state says so for the top bar, without any network check
    from engine.moments.live import cost_state
    ev = Evening(evening_dir)
    cost = cost_state(ev.conn)
    assert cost.offline and cost.mode == "recorded" and "repetiție" in cost.offline_reason


def _req(text: str) -> dict:
    return {"system": "S", "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


def _record(tmp_path, use: str, ref: str, req: dict, answer: dict) -> None:
    folder = tmp_path / "rep" / "raspunsuri" / use / ref
    folder.mkdir(parents=True, exist_ok=True)
    fp = claude.fingerprint(req)
    (folder / f"{fp}.json").write_text(json.dumps({"answer": answer, "fingerprint": fp,
                                                   "usage": {"input_tokens": 9}}))


def test_forced_offline_needs_no_key_and_answers_from_the_rehearsal(evening_dir, monkeypatch, tmp_path):
    monkeypatch.setenv("GREFFIER_OFFLINE", "1")
    monkeypatch.setattr(claude, "_calls_off", lambda: False)
    monkeypatch.setattr(claude, "d8", lambda: False)
    assert claude.allowed("vision") == (True, "")
    _record(tmp_path, "judge", "clip-0001", _req("judecă clipul 1"), {"verdict": "bun"})
    monkeypatch.setattr(claude, "reserve", lambda *a, **k: pytest.fail("no request may leave"))
    r = claude.request("judge", _req("judecă clipul 1"), 30, ref="clip-0001")
    assert r.answer == {"verdict": "bun"} and r.recorded and r.cost_usd == 0
    claude.reject(r, "nu se potrivește")  # no ledger row: nothing to write, no error
    with pytest.raises(claude.ClaudeError, match="niciun răspuns de la repetiție"):
        claude.request("judge", _req("judecă clipul 2"), 30, ref="clip-0002")


def test_a_recording_answers_only_the_request_it_was_made_for(evening_dir, monkeypatch, tmp_path):
    """Review a15a no. 3: after a reset, another first chat question does not get the
    rehearsal's first answer; the journal says why the local decision goes on."""
    monkeypatch.setenv("GREFFIER_OFFLINE", "1")
    monkeypatch.setattr(claude, "_calls_off", lambda: False)
    _record(tmp_path, "chat", "clip-0001", _req("fă-l mai scurt"), {"op": "shorter"})
    with pytest.raises(claude.ClaudeError, match="altă cerere"):
        claude.request("chat", _req("pune mai mult public"), 30, ref="clip-0001")
    from engine.journal import store as journal_store
    ev = Evening(evening_dir)
    assert any("altă cerere" in x.text for x in journal_store.lines(ev.conn))
    assert claude.request("chat", _req("fă-l mai scurt"), 30, ref="clip-0001").answer == {"op": "shorter"}


class _Client:
    """A fake SDK client whose answer comes after `delay` seconds (or raises `exc`)."""

    def __init__(self, delay=0.0, exc=None):
        self.delay, self.exc, self.timeout = delay, exc, None

    def with_options(self, timeout, max_retries):
        self.timeout = timeout
        return self

    @property
    def beta(self):
        return self

    @property
    def messages(self):
        return self

    def create(self, **req):
        time.sleep(self.delay)
        if self.exc is not None:
            raise self.exc
        from types import SimpleNamespace as NS
        return NS(stop_reason="end_turn", content=[NS(type="text", text='{"late": true}')],
                  usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                           cache_creation_input_tokens=0))


def _no_ledger(monkeypatch, settled):
    monkeypatch.setattr(claude, "allowed", lambda use: (True, ""))
    monkeypatch.setattr(claude, "reserve", lambda *a, **k: 7)
    monkeypatch.setattr(claude, "settle", lambda row, usage, ok, *a, **k: settled.append(ok) or 0.0)
    monkeypatch.setattr(claude, "reject", lambda reply, why: settled.append(why))


def test_a_slow_call_goes_to_the_recordings_and_marks_the_evening(evening_dir, monkeypatch, tmp_path):
    import anthropic
    import httpx
    settled = []
    _no_ledger(monkeypatch, settled)
    fake = _Client(exc=anthropic.APITimeoutError(request=httpx.Request("POST", "https://x")))
    monkeypatch.setattr(claude, "client", lambda: fake)
    _record(tmp_path, "vision", "moment-0001", _req("camerele"), {"table": [1]})
    r = claude.request("vision", _req("camerele"), 60, ref="moment-0001")
    assert fake.timeout == claude.CALL_LIMIT_S  # never waits past 20 s
    assert r.recorded and r.answer == {"table": [1]}
    assert json.loads((evening_dir / "net.json").read_text())["online"] is False


def test_a_trickling_answer_is_cut_by_our_own_clock(evening_dir, monkeypatch, tmp_path):
    """Review a15a no. 4: an answer still coming at the limit is not waited for; it is
    settled when it comes, and never used."""
    settled = []
    _no_ledger(monkeypatch, settled)
    monkeypatch.setattr(claude, "CALL_LIMIT_S", 1.0)
    monkeypatch.setattr(claude, "client", lambda: _Client(delay=2.0))
    _record(tmp_path, "judge", "clip-0001", _req("judecă"), {"verdict": "bun"})
    t0 = time.monotonic()
    r = claude.request("judge", _req("judecă"), 30, ref="clip-0001")
    assert time.monotonic() - t0 < 1.8  # did not wait for the 2 s answer
    assert r.recorded and r.answer == {"verdict": "bun"}
    assert json.loads((evening_dir / "net.json").read_text())["online"] is False
    time.sleep(1.5)
    assert True in settled and any(isinstance(x, str) and "nu se folosește" in x for x in settled)


def test_answers_are_kept_only_when_the_demo_asks(evening_dir, monkeypatch):
    req = _req("camerele fazei 2")
    key = claude._key("vision", "moment-0002", req)
    claude._save_answer(key, {"a": 1}, {"input_tokens": 5}, 3.2)
    assert not (evening_dir / "raspunsuri").exists()
    monkeypatch.setenv("GREFFIER_KEEP_ANSWERS", "1")
    claude._save_answer(key, {"a": 1}, {"input_tokens": 5}, 3.2)
    f = evening_dir / "raspunsuri" / "vision" / "moment-0002" / f"{claude.fingerprint(req)}.json"
    assert json.loads(f.read_text())["answer"] == {"a": 1}
    assert claude.fingerprint(req) != claude.fingerprint(_req("camerele fazei 3"))


def test_the_rehearsal_median_latency(evening_dir, tmp_path):
    assert claude.rehearsal_latency() is None
    for k, lat in enumerate((3.0, 14.0, 20.0), 1):
        d = tmp_path / "rep" / "raspunsuri" / "judge" / f"clip-{k}"
        d.mkdir(parents=True)
        (d / "001.json").write_text(json.dumps({"answer": {}, "request_latency_s": lat}))
    assert claude.rehearsal_latency() == 14.0


def test_hygiene_catches_a_recorded_answer(tmp_path):
    from engine.tests.hygiene import find_violations
    name = "data/repetitie/raspunsuri/vision/moment-0001/001.json"
    assert find_violations(tmp_path, [name])
    f = tmp_path / "x" / "001.json"
    f.parent.mkdir()
    f.write_text(json.dumps({"answer": {}, "usage": {"input_tokens": 12}, "request_latency_s": 2.0}))
    assert find_violations(tmp_path, ["x/001.json"])


# ---------------------------------------------------------------- backup clips


def _clip(ev, cid: str, status: str = "ready", moment: str | None = "moment-0001") -> c.Clip:
    d = ev.root / "clips" / cid
    d.mkdir(parents=True)
    (d / "final.mp4").write_bytes(b"not really a video")
    (d / "poster.jpg").write_bytes(b"jpg")
    clip = c.Clip(id=cid, moment_id=moment, edit_id="edit-0001" if moment else None,
                  profile_id="label", style_id="label",
                  files=c.ClipFiles(final=f"/media/clips/{cid}/final.mp4"), status=status, rights="own",
                  texts=c.ClipTexts(top_text="Un text"), duration_s=15.0,
                  timings_s={"total": 9.0, "latency": 80.0}, created_at="2026-12-13T05:00:00+02:00")
    with db.write(ev.conn):
        store.add_clip(ev.conn, clip)
    return clip


def test_backup_clips_survive_a_new_evening_with_their_label(tmp_path, monkeypatch):
    monkeypatch.setenv("GREFFIER_REHEARSAL", str(tmp_path / "rep"))
    from tools import rehearsal
    ev = Evening(tmp_path / "ev")
    _clip(ev, "clip-0001", "ready")
    _clip(ev, "clip-0002", "approved")
    _clip(ev, "clip-0003", "rejected")
    got = rehearsal.save(ev.root, keep=2)
    assert got["clips"] == ["clip-0002", "clip-0001"]  # approved first; rejected never
    ev.reset()  # a new evening: the old queue is gone
    assert store.list_clips(ev.conn) == []
    assert rehearsal.load_backups(ev) == 2
    clips = store.list_clips(ev.conn)
    assert [x.id for x in clips] == ["repetitie-01", "repetitie-02"]
    assert all(x.rehearsal and x.moment_id is None and x.timings_s == {} for x in clips)
    assert (ev.root / "clips" / "repetitie-01" / "final.mp4").is_file()
    assert clips[0].files.final == "/media/clips/repetitie-01/final.mp4"
    from engine.core import figures
    assert figures.compute(ev.conn)["clips"] == 0  # a backup clip is not this evening's work
    assert rehearsal.load_backups(ev) == 0  # never twice


# ---------------------------------------------------------------- reset


def test_clear_keeps_the_marker_and_nothing_else(tmp_path):
    from tools import demo
    ev = Evening(tmp_path / "ev")
    _clip(ev, "clip-0001")
    (ev.root / "demo.log").write_text("x")
    ev.close()
    demo.mark_owned(ev.root)
    demo.clear(ev.root)
    assert sorted(x.name for x in ev.root.iterdir()) == [".greffier-data", ".greffier-demo"]


def test_reset_never_empties_another_evening_or_the_rehearsal(tmp_path, monkeypatch, capsys):
    """Review a15a no. 1: GREFFIER_DATA pointed at an older evening (not made by
    ./demo), or holding the rehearsal's folder: one sentence, nothing deleted."""
    from tools import demo
    ev = Evening(tmp_path / "older")
    _clip(ev, "clip-0001")
    ev.close()
    monkeypatch.setenv("GREFFIER_DATA", str(ev.root))
    monkeypatch.setenv("GREFFIER_REHEARSAL", str(tmp_path / "rep"))
    assert demo.cmd_reset() == 1
    assert "nu a fost făcut de ./demo" in capsys.readouterr().err
    assert (ev.root / "clips" / "clip-0001" / "final.mp4").is_file()
    assert demo.cmd_start("presets/demo.json", offline=True) == 2
    assert (ev.root / "clips" / "clip-0001" / "final.mp4").is_file()
    mine = tmp_path / "demo"
    monkeypatch.setenv("GREFFIER_DATA", str(mine))
    monkeypatch.setenv("GREFFIER_REHEARSAL", str(mine / "repetitie"))
    assert demo.cmd_reset() == 1
    assert "se suprapun" in capsys.readouterr().err


def test_clear_leaves_what_an_evening_does_not_write(tmp_path):
    from tools import demo
    root = tmp_path / "demo"
    demo.mark_owned(root)
    ev = Evening(root)
    _clip(ev, "clip-0001")
    ev.close()
    (root / "notele-mele.txt").write_text("x")
    assert demo.clear(root) == ["notele-mele.txt"]
    assert sorted(x.name for x in root.iterdir()) == [".greffier-data", ".greffier-demo", "notele-mele.txt"]


def test_stop_finds_the_one_shot_workers(tmp_path):
    """Review a15a no. 2: a render, a text layer and a chat request recorded by the
    evening are stopped too, and checked gone before anything is cleared."""
    from engine.chat import store as chat_store
    from engine.core.procs import process_stamp
    from tools import demo
    ev = Evening(tmp_path / "ev")
    ps = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
          for _ in range(3)]
    try:
        db.set_meta(ev.conn, "render_job", {"clip_id": "clip-0001", "pid": ps[0].pid,
                                            "started": process_stamp(ps[0].pid)})
        store.set_text_job(ev.conn, "clip-0002", ps[1].pid)
        req, _ = chat_store.add_request(ev.conn, "fă-l mai scurt", None, None, "primit")
        chat_store.set_worker(ev.conn, req.id, ps[2].pid)
        found = {w for w, _, _ in demo.recorded_pids(ev.root)}
        assert {"randarea clip-0001", "textul clip-0002", f"chatul {req.id}"} <= found
        assert demo.stop(ev.root, quiet=True) == []
        assert all(p.wait(timeout=5) is not None for p in ps)
    finally:
        for p in ps:
            if p.poll() is None:
                p.kill()
            p.wait()


def test_clear_refuses_a_folder_that_is_not_ours(tmp_path):
    from tools import demo
    other = tmp_path / "altceva"
    other.mkdir()
    (other / "important.txt").write_text("x")
    with pytest.raises((RuntimeError, demo.Refused)):
        demo.clear(other)
    assert (other / "important.txt").is_file()


def test_stop_ends_only_recorded_processes(tmp_path):
    from engine.core.procs import process_stamp
    from tools import demo
    ev = Evening(tmp_path / "ev")
    mine = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        db.set_meta(ev.conn, "brain_pid", {"pid": mine.pid, "started": process_stamp(mine.pid)})
        # a capture pid whose command does not name this folder (a reused pid): left alone
        ev.conn.execute("INSERT INTO sources(id, position, data, media, pid, updated_seq) "
                        "VALUES ('cam1', 0, '{}', 'av', ?, 0)", (stranger.pid,))
        left = demo.stop(ev.root, quiet=True)
        assert left == []
        assert mine.wait(timeout=5) is not None
        assert stranger.poll() is None
    finally:
        for p in (mine, stranger):
            if p.poll() is None:
                p.kill()
            p.wait()


def test_start_refuses_with_a_plain_sentence(tmp_path, monkeypatch, capsys):
    from tools import demo
    monkeypatch.setenv("GREFFIER_DATA", str(tmp_path / "ev"))
    assert demo.cmd_start("presets/nu-exista.json", offline=True) == 2
    assert "Nu găsesc presetul" in capsys.readouterr().err
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"name": "x", "sources": [{"id": "cam1", "uri": "/nu/exista/cam1.mp4"}]}))
    assert demo.cmd_start(str(p), offline=True) == 2
    assert "Lipsește filmarea" in capsys.readouterr().err
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    monkeypatch.setenv("GREFFIER_PORT", str(s.getsockname()[1]))
    monkeypatch.setattr(demo, "check_preset", lambda arg: p)
    try:
        assert demo.cmd_start(str(p), offline=True) == 2
        assert "e ocupat" in capsys.readouterr().err
    finally:
        s.close()


def test_the_demo_preset_chains_a_second_song():
    from engine.capture.evening import item_path, load_preset
    p = load_preset("presets/demo.json")
    assert len(p["playlist"]) == 2 and p["repeat"] and p["min_length_s"] >= 600
    first = load_preset(item_path(p["playlist"][0]))
    assert first["usual_levels"] and len(first["sources"]) == 5
    assert len({s["start_position_s"] for s in first["sources"]}) == 1


# ---------------------------------------------------------------- backlog: "copia mică lipsește"


def test_an_ended_recording_is_not_a_missing_small_copy(tmp_path, monkeypatch):
    """A playlist's camera that ended at 4 s, asked for 0-10 s by the next recording's
    edit: the times after its end are left out without a journal line; a hole inside
    its own span is still said."""
    import subprocess as sp
    from engine.signals import people as pp
    from engine.tests.test_a9t import _Run, _conn, _source
    monkeypatch.setattr(pp, "detect", lambda frames: [[] for _ in frames])
    monkeypatch.setattr(pp, "with_faces", lambda frame, boxes: boxes)

    def run(cmd, **k):
        vf = cmd[cmd.index("-vf") + 1]
        a = float(vf.split("start_time=")[1].split(":")[0])
        b = float(vf.split(":end=")[1].split(",")[0]) - 0.2
        return _Run(0, int(round((b - a) / 0.2)) + 1)
    monkeypatch.setattr(sp, "run", run)
    notes = []
    conn = _conn(tmp_path, [(0, 1), (1, 2), (2, 3), (3, 4)])
    got = pp.people(conn, tmp_path, _source(), 0.0, 10.0, note=notes.append)
    assert notes == [] and max(got) <= 4.0
    (tmp_path / "b").mkdir()
    conn = _conn(tmp_path / "b", [(0, 1), (3, 4)])
    pp.people(conn, tmp_path / "b", _source(), 0.0, 10.0, note=notes.append)
    assert len(notes) == 1 and "1.2–2.8" in notes[0].replace(",", ".")


# ---------------------------------------------------------------- backlog A13 no. 4


def test_two_puts_on_one_upload_write_one_file(live):
    """The upload is claimed before its body is read: while the first PUT streams,
    a second gets 409; the file appears only whole (rename of the part file)."""
    import asyncio
    import httpx
    from engine.capture import uploads as u
    from engine.tests.test_a12 import _announce
    cl, ev = live
    acc = _announce(cl, 10).json()
    app = cl.app
    seen = {}

    async def go():
        gate = asyncio.Event()

        async def slow():
            yield b"01234"
            await gate.wait()
            yield b"56789"
        tr = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=tr, base_url="http://t") as ac:
            first = asyncio.create_task(ac.put(acc["put_url"], content=slow()))
            await asyncio.sleep(0.2)
            up = u.load(ev.conn, acc["upload_id"])
            final = u.received_path(ev.root, up)
            seen["mid"] = final.exists()
            second = await ac.put(acc["put_url"], content=b"xxxxxxxxxx")
            gate.set()
            return (await first), second, final
    r1, r2, final = asyncio.run(go())
    assert r2.status_code == 409 and r1.status_code == 202
    assert seen["mid"] is False  # not published while it came
    assert final.read_bytes() == b"0123456789"


# ---------------------------------------------------------------- review a15 no. 3


def test_kept_answers_serve_only_the_preset_they_came_from(tmp_path, monkeypatch):
    """Answers kept at a rehearsal of preset A are used for A; started with preset B
    (or with no identity written), the evening runs with them switched off."""
    from tools import demo, rehearsal
    monkeypatch.setenv("GREFFIER_REHEARSAL", str(tmp_path / "rep"))
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    for p, name in ((a, "studio"), (b, "festival")):
        p.write_text(json.dumps({"name": name, "sources": [{"id": "cam1", "uri": f"{name}.mp4"}]}))
    ev = Evening(tmp_path / "ev")
    db.set_meta(ev.conn, "preset_path", str(a))
    _clip(ev, "clip-0001", "approved")
    (ev.root / "raspunsuri" / "judge" / "clip-0001").mkdir(parents=True)
    req = _req("Frame 1 (cut 1):")
    fp = claude.fingerprint(req)
    (ev.root / "raspunsuri" / "judge" / "clip-0001" / f"{fp}.json").write_text(
        json.dumps({"answer": {"verdict": "good"}, "fingerprint": fp}))
    ev.close()
    assert not demo.recordings_off(b)  # nothing kept yet
    rehearsal.save(ev.root)
    assert demo.recordings_off(a) is False
    assert demo.recordings_off(b) is True
    key = claude._key("judge", "clip-0001", req)
    assert claude.recorded(key)[0] == {"verdict": "good"}
    monkeypatch.setenv("GREFFIER_NO_RECORDINGS", "1")  # what ./demo sets for preset B
    assert claude.recorded(key) == (None, False)
    (tmp_path / "rep" / "preset.json").unlink()  # kept before the identity existed
    assert demo.recordings_off(a) is True
