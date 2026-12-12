"""Block A1: the start-up check, the ffmpeg command and the indexer.

The long run (three sources at x4, server restart, Chrome playback) is in
test_capture_live.py and is marked `slow`.
"""
from __future__ import annotations

import json
import time

import pytest

from engine.capture import indexer
from engine.capture.command import build_command
from engine.capture.evening import Evening, make_source
from engine.capture.media import probe
from engine.core import contract as c
from engine.tests import media_sources as ms


def test_probe_accepts_h264_cfr_with_sound():
    r = probe(str(ms.main_source()))
    assert r.ok and r.media == "av", r.message
    assert (r.width, r.height, round(r.fps)) == (1280, 720, 30) and r.has_audio


def test_probe_accepts_sound_only_source():
    r = probe(str(ms.audio_only_source()))
    assert r.ok and r.media == "audio" and r.has_audio


@pytest.mark.parametrize("make, words", [
    (ms.av1_source, "AV1"),
    (ms.silent_source, "nu are sunet"),
    (ms.vfr_source, "număr variabil de cadre"),
])
def test_probe_refuses_with_a_clear_message(make, words):
    r = probe(str(make()))
    assert not r.ok
    assert words in r.message and "tools/" in r.message


def test_missing_file_is_refused(tmp_path):
    r = probe(str(tmp_path / "nu-exista.mp4"))
    assert not r.ok and "nu există" in r.message


def test_start_refuses_bad_sources_and_runs_nothing(tmp_path):
    preset = tmp_path / "p.json"
    preset.write_text(json.dumps({"name": "refuz", "speed": 4, "sources": [
        {"id": "av1", "uri": str(ms.av1_source())},
        {"id": "mut", "uri": str(ms.silent_source())},
    ]}))
    ev = Evening(tmp_path / "ev")
    sources = ev.start(preset)
    assert [s.capture_state for s in sources] == ["refused", "refused"]
    assert "AV1" in sources[0].message and "sunet" in sources[1].message
    assert ev.running_pids() == {}
    lines = ev.conn.execute("SELECT data FROM journal").fetchall()
    assert len(lines) == 2


def test_sound_only_source_is_captured(tmp_path):
    preset = tmp_path / "p.json"
    preset.write_text(json.dumps({"name": "pupitru", "speed": 4, "sources": [
        {"id": "desk", "name": "Mixul de la pupitru", "uri": str(ms.audio_only_source())}]}))
    ev = Evening(tmp_path / "ev")
    (src,) = ev.start(preset)
    assert src.capture_state == "running"
    ev.watch(interval_s=0.2)  # 20 s file at x4: about 5 s
    (src,) = ev.sources()
    assert src.capture_state == "ended"
    assert indexer.coverage(ev.conn, "desk", "audio") > 19
    assert indexer.coverage(ev.conn, "desk", "archive") > 19


def test_command_writes_three_tracks(tmp_path):
    cmd = build_command("ffmpeg", "file", "in.mp4", 120, 4, tmp_path)
    s = " ".join(cmd)
    assert "-readrate 4" in s and "-ss 120.000" in s and "-copyts" in s
    assert s.count("-f segment") == 3
    assert "-c copy" in s and "scale=640:-2,fps=25" in s and "-ar 16000" in s
    # the other input kinds go through the same command with another input
    dev = build_command("ffmpeg", "device", "0:0", 0, 1, tmp_path)
    assert "avfoundation" in dev and dev.count("segment") == 3


def test_default_offset_puts_start_position_at_show_zero():
    src = make_source({"id": "cam2", "uri": "x.mp4", "start_position_s": 120})
    assert src.offset_s == -120 and src.proxy_url == "/media/sources/cam2/proxy.m3u8"
    src = make_source({"id": "cam3", "uri": "x.mp4", "start_position_s": 5, "offset_s": 1.37})
    assert src.offset_s == 1.37
    c.Source.model_validate(src.model_dump())


def test_indexer_is_idempotent_and_reads_late_lines(tmp_path):
    from engine.core import db
    conn = db.connect(tmp_path / "g.db")
    d = tmp_path / "sources" / "s" / "archive"
    d.mkdir(parents=True)
    for i in range(1, 5):
        (d / f"{i:06d}.ts").write_bytes(b"x")
    (d / "list.csv").write_text("000001.ts,2.0,4.1\n000002.ts,4.1,6.0\n")
    assert indexer.index_source(conn, tmp_path, "s", 1.5) == 2
    assert indexer.index_source(conn, tmp_path, "s", 1.5) == 0
    with (d / "list.csv").open("a") as fh:
        fh.write("000003.ts,6.0,8.2\n000004.ts,8.2")  # last line still being written
    assert indexer.index_source(conn, tmp_path, "s", 1.5) == 1
    # 000004.ts has no successor yet: only a finished source takes it
    with (d / "list.csv").open("a") as fh:
        fh.write(",10.0\n")
    assert indexer.index_source(conn, tmp_path, "s", 1.5) == 0
    assert indexer.index_source(conn, tmp_path, "s", 1.5, final=True) == 1
    row = conn.execute("SELECT start_t, end_t FROM segments WHERE idx=3").fetchone()
    assert (row["start_t"], row["end_t"]) == (7.5, 9.7)
    assert indexer.gaps(conn, "s", "archive") == []


def test_a_source_that_falls_stops_alone(tmp_path):
    """Plan 6.6: its coverage stops, the rest goes on, the gap is in the journal."""
    import os
    import signal
    import subprocess

    preset = tmp_path / "p.json"
    preset.write_text(json.dumps({"name": "cădere", "speed": 4, "sources": [
        {"id": "a", "uri": str(ms.main_source())},
        {"id": "b", "uri": str(ms.main_source()), "start_position_s": 60}]}))
    ev = Evening(tmp_path / "ev")
    ev.start(preset)
    try:
        time.sleep(4)
        ev.index_once()
        sh_pid = ev.running_pids()["b"]
        ff = subprocess.run(["pgrep", "-P", str(sh_pid)], capture_output=True, text=True)
        os.kill(int(ff.stdout.split()[0]), signal.SIGKILL)  # ffmpeg dies, not a clean stop
        time.sleep(1.5)
        ev.index_once()
        states = {s.id: s for s in ev.sources()}
        assert states["b"].capture_state == "failed" and "a căzut" in states["b"].message
        assert states["a"].capture_state == "running"
        texts = [json.loads(r["data"])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
        assert any("a căzut" in t for t in texts)
        covered = indexer.coverage(ev.conn, "a", "proxy")
        time.sleep(2)
        ev.index_once()
        assert indexer.coverage(ev.conn, "a", "proxy") > covered
    finally:
        ev.stop()


def test_live_server_reads_the_evening(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from engine.server.app import create_app

    preset = tmp_path / "p.json"
    preset.write_text(json.dumps({"name": "scurt", "speed": 4, "sources": [
        {"id": "desk", "uri": str(ms.audio_only_source())},
        {"id": "av1", "uri": str(ms.av1_source())}]}))
    ev = Evening(tmp_path / "ev")
    ev.start(preset)
    ev.watch(interval_s=0.2)
    monkeypatch.setenv("GREFFIER_DATA", str(tmp_path / "ev"))
    cl = TestClient(create_app("live"))
    assert cl.get("/api/health").json()["mode"] == "live"
    state = c.State.model_validate(cl.get("/api/state").json())
    assert [s.capture_state for s in state.sources] == ["ended", "refused"]
    assert state.clock.name == "scurt"  # 0.12.0: the evening's name, from the preset
    assert state.uploads == []  # 0.12.0: planned (A12), empty in live
    assert state.segments and all(s.file.startswith("/media/sources/desk/") for s in state.segments)
    audio = cl.get("/api/segments", params={"track": "audio"}).json()
    r = cl.get(audio[0]["file"])
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert cl.get("/media/sources/desk/audio/..%2F..%2F..%2Fgreffier.db").status_code == 404
    assert any("refuzată" in j.text for j in state.journal)
    with cl.websocket_connect("/ws") as ws:
        hello = c.Event.model_validate(ws.receive_json())
        assert hello.type == "hello"
        c.State.model_validate(hello.data)


def test_reopen_evening_before_rename(tmp_path):
    """Keep reading the original file instead of starting an empty database."""
    root = tmp_path / "concert"
    ev = Evening(root)
    ev.conn.execute("INSERT INTO evening(key,value) VALUES ('before_rename','123')")
    ev.conn.commit()
    ev.close()
    (root / "greffier.db").rename(root / "grefier.db")
    (root / ".greffier-data").rename(root / ".grefier-data")
    reopened = Evening(root)
    try:
        assert reopened.conn.execute("SELECT value FROM evening WHERE key='before_rename'").fetchone()[0] == "123"
        assert not (root / "greffier.db").exists()
    finally:
        reopened.close()
