"""Block A3, step 0: reviews A1 (nos. 1, 3, 4) and A2 (nos. 3, 4).

Each test fails on the code before the fix.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from engine.capture import indexer
from engine.capture import evening as evening_mod
from engine.capture.evening import Evening, make_source
from engine.core import contract as c
from engine.core import db
from engine.queue import store
from engine.render.clip import archive_span
from engine.tests import media_sources as ms


def fake_track(root: Path, source_id: str, track: str, spans: list[tuple[float, float]],
               ext: str = "ts") -> None:
    """A segment list as ffmpeg writes it, with empty files (the indexer does not read them)."""
    d = root / "sources" / source_id / track
    d.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, (a, b) in enumerate(spans):
        (d / f"{i:06d}.{ext}").write_bytes(b"")
        lines.append(f"{i:06d}.{ext},{a},{b}")
    (d / "list.csv").write_text("\n".join(lines) + "\n")


def evening_with_source(root: Path, offset: float = 0.0) -> Evening:
    ev = Evening(root)
    src = make_source({"id": "cam2", "uri": "x.mp4", "offset_s": offset})
    src.capture_state = "running"
    ev.save_source(src)
    return ev


# ---- review A1, no. 3: indexed segments follow an offset change


def test_offset_change_moves_indexed_segments_without_a_gap(tmp_path):
    ev = evening_with_source(tmp_path / "ev")
    spans = [(2.0 * i + 0.5, 2.0 * i + 2.5) for i in range(6)]
    fake_track(ev.root, "cam2", "archive", spans[:3])
    indexer.index_source(ev.conn, ev.root, "cam2", 0.0)  # 0 and 1 (2 is still open)
    ev.set_sync("cam2", offset_s=1.37, confidence=9.0, state="locked")
    fake_track(ev.root, "cam2", "archive", spans)
    indexer.index_source(ev.conn, ev.root, "cam2", 0.0, final=True)
    rows = ev.conn.execute("SELECT source_start, start_t FROM segments WHERE source_id='cam2' "
                           "ORDER BY idx").fetchall()
    assert len(rows) == 6
    assert all(abs(r["start_t"] - (r["source_start"] + 1.37)) < 1e-9 for r in rows)
    assert indexer.gaps(ev.conn, "cam2", "archive") == []
    src = ev.source("cam2")
    assert (src.offset_s, src.sync_state, src.sync_confidence) == (1.37, "locked", 9.0)
    # the clip for [5, 8] on the show clock is cut from [3.63, 6.63] in the source
    span = archive_span(ev.conn, ev.root, src, 5.0, 8.0)
    assert abs(span.src_start - 3.63) < 1e-9 and len(span.files) == 3


def test_indexer_with_a_stale_offset_still_writes_the_current_one(tmp_path):
    ev = evening_with_source(tmp_path / "ev")
    ev.set_sync("cam2", offset_s=-2.5, confidence=7.0, state="locked")
    fake_track(ev.root, "cam2", "audio", [(0.0, 2.0), (2.0, 4.0)], ext="wav")
    # the watcher read the source (offset 0) before the sync wrote -2.5
    indexer.index_source(ev.conn, ev.root, "cam2", 0.0, final=True)
    starts = [r[0] for r in ev.conn.execute("SELECT start_t FROM segments ORDER BY idx")]
    assert starts == [-2.5, -0.5]


def test_capture_rewriting_a_source_keeps_the_sync_result(tmp_path):
    ev = evening_with_source(tmp_path / "ev")
    stale = ev.source("cam2")
    ev.set_sync("cam2", offset_s=1.37, confidence=8.0, state="locked")
    stale.capture_state = "ended"
    ev.save_source(stale)  # the watcher saves the copy it read before the lock
    src = ev.source("cam2")
    assert src.capture_state == "ended" and src.offset_s == 1.37 and src.sync_state == "locked"


# ---- review A1, no. 1: a new evening deletes only what is its own


def preset_file(tmp_path: Path) -> Path:
    p = tmp_path / "preset.json"
    p.write_text(json.dumps({"name": "refuz", "sources": [
        {"id": "av1", "uri": str(ms.av1_source())}]}))  # refused at start: no ffmpeg runs
    return p


def test_new_evening_refuses_a_directory_that_is_not_ours(tmp_path):
    foreign = tmp_path / "filmari"
    foreign.mkdir()
    (foreign / "concert.mp4").write_bytes(b"nu se sterge")
    with pytest.raises(RuntimeError, match="nu e un dosar de date Greffier"):
        Evening(foreign).start(preset_file(tmp_path))
    assert (foreign / "concert.mp4").read_bytes() == b"nu se sterge"


def test_new_evening_refuses_the_footage_folder_even_with_a_marker(tmp_path, monkeypatch):
    footage = tmp_path / "hackstage-date"
    inside = footage / "evening"
    inside.mkdir(parents=True)
    (footage / "cam.mp4").write_bytes(b"x")
    monkeypatch.setattr(evening_mod, "FOOTAGE_ROOT", footage)
    for root in (inside, footage, tmp_path):
        (root / evening_mod.MARKER).write_text("")
        with pytest.raises(RuntimeError, match="filmări"):
            Evening(root).start(preset_file(tmp_path))
    assert (footage / "cam.mp4").exists()


def test_new_evening_keeps_clips_and_foreign_files_and_the_database(tmp_path):
    root = tmp_path / "ev"
    ev = evening_with_source(root)
    fake_track(root, "cam2", "archive", [(0, 2), (2, 4)])
    indexer.index_source(ev.conn, root, "cam2", 0.0, final=True)
    (root / "clips" / "clip-0001").mkdir(parents=True)
    (root / "clips" / "clip-0001" / "final.mp4").write_bytes(b"clip")
    store.next_clip_id(ev.conn)
    db.set_meta(ev.conn, "started_at", "2026-12-12T11:00:00+02:00")
    (root / "notite.txt").write_text("al omului")
    server_conn = db.connect(root / "greffier.db")  # a live server already connected

    ev.start(preset_file(tmp_path))

    assert (root / "notite.txt").read_text() == "al omului"
    kept = root / "previous" / "2026-12-12T11-00-00+02-00"
    assert (kept / "clips" / "clip-0001" / "final.mp4").read_bytes() == b"clip"
    assert not (root / "sources" / "cam2").exists()
    assert [r["id"] for r in server_conn.execute("SELECT id FROM sources")] == ["av1"]
    assert server_conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 0
    assert store.next_clip_id(ev.conn) == "clip-0002"  # numbers keep counting


# ---- reviews A1 no. 4 and A2 no. 4: hello and cursor from one snapshot


@pytest.fixture
def live_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    root = tmp_path / "ev"
    ev = evening_with_source(root)
    db.set_meta(ev.conn, "started_at", "2026-12-12T11:00:00+02:00")
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    from engine.server.app import create_app
    return TestClient(create_app("live")), root


def _insert_segment(root: Path, idx: int) -> None:
    conn = sqlite3.connect(str(root / "greffier.db"), isolation_level=None)
    conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, start_t,"
                 " end_t, file) VALUES ('cam2','archive',?,?,?,?,?,?)",
                 (idx, 2.0 * idx, 2.0 * idx + 2, 2.0 * idx, 2.0 * idx + 2, f"sources/cam2/{idx}"))
    conn.close()


def _insert_clip(root: Path, clip_id: str) -> None:
    conn = db.connect(root / "greffier.db")
    clip = c.Clip(id=clip_id, source_id="cam2", start_t=0, end_t=2, profile_id="label",
                  style_id="plain", files=c.ClipFiles(final=f"/media/clips/{clip_id}/final.mp4"),
                  status="ready", rights="own", texts=c.ClipTexts(), duration_s=2,
                  timings_s={"total": 1.0}, created_at="2026-12-12T11:00:00+02:00")
    store.add_clip(conn, clip)
    conn.close()


def _collect(ws, seconds: int = 3) -> list[dict]:
    out = []
    for _ in range(seconds * 2 + 1):  # one batch per 0.5 s poll, each ends with `clock`
        while True:
            ev = ws.receive_json()
            out.append(ev)
            if ev["type"] == "clock":
                break
    return out


def test_rows_committed_while_hello_is_built_are_not_lost(live_client, monkeypatch):
    from engine.server import live

    client, root = live_client
    original = live.LiveView.state
    calls = {"n": 0}

    def state_then_commit(self, track=None):
        st = original(self, track)
        calls["n"] += 1
        if calls["n"] == 1:  # another process commits right after hello was read
            _insert_segment(root, 0)
            _insert_clip(root, "clip-0007")
        return st

    monkeypatch.setattr(live.LiveView, "state", state_then_commit)
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        events = _collect(ws, 1)
    seen_segments = len(hello["data"]["segments"]) + sum(e["type"] == "segment.added" for e in events)
    seen_clip = any(x["id"] == "clip-0007" for x in hello["data"]["clips"]) or any(
        e["type"] == "clip.created" and e["data"]["id"] == "clip-0007" for e in events)
    assert seen_segments == 1 and seen_clip


def test_clip_added_between_poll_queries_does_not_drop_the_client(live_client, monkeypatch):
    from engine.server import live

    client, root = live_client
    original = store.clip_versions
    calls = {"n": 0}

    def versions_then_commit(conn):
        calls["n"] += 1
        if calls["n"] == 2:  # first poll: one clip lands before the versions are read
            _insert_clip(root, "clip-0008")
        v = original(conn)
        if calls["n"] == 2:  # ... and one after, before the clips are listed
            _insert_clip(root, "clip-0009")
        return v

    monkeypatch.setattr(live.store, "clip_versions", versions_then_commit)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        events = _collect(ws, 2)
    created = [e for e in events if e["type"] == "clip.created"]
    assert [e["data"]["id"] for e in created] == ["clip-0008", "clip-0009"]


def test_new_evening_sends_hello_again(live_client):
    client, root = live_client
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        conn = db.connect(root / "greffier.db")
        db.set_meta(conn, "started_at", "2026-12-12T12:00:00+02:00")
        conn.close()
        kinds = []
        for _ in range(10):
            kinds.append(ws.receive_json()["type"])
            if kinds[-1] == "hello":
                break
    assert kinds[-1] == "hello"


# ---- review A2, no. 3: the worker cuts with the offset the request was checked against


def test_clip_request_carries_the_offset_it_was_checked_with(live_client, monkeypatch):
    from engine.render import __main__ as render_main
    from engine.server import live

    client, root = live_client
    ev = Evening(root)
    for i in range(40):
        _insert_segment(root, i)  # archive 0..80 s, offset 0
    launched = {}

    class FakeProc:
        pid = 999999

    def fake_popen(cmd, **kw):
        launched["cmd"] = cmd
        return FakeProc()

    monkeypatch.setattr(live.subprocess, "Popen", fake_popen)
    r = client.post("/api/clips", json={"source_id": "cam2", "start_t": 40, "end_t": 60})
    assert r.status_code == 202
    ev.set_sync("cam2", offset_s=1.37, confidence=9, state="locked")  # before the worker starts

    seen = {}

    def fake_render(conn, root_, source, start_t, end_t, clip_id=None, **kw):
        seen["span"] = archive_span(conn, root_, source, start_t, end_t)
        raise render_main.ClipError("oprit în test")

    monkeypatch.setattr(render_main, "render_on_demand", fake_render)
    monkeypatch.setattr(render_main, "check_render_tools", lambda: "ffmpeg")
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    args = launched["cmd"][launched["cmd"].index("clip"):]
    assert render_main.main(args) == 2
    assert abs(seen["span"].src_start - 40.0) < 1e-6 and abs(seen["span"].src_end - 60.0) < 1e-6
