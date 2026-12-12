"""Block A2, quick tests: the tool check, the text layer, the archive span, the queue."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine.core import contract as c
from engine.core import db
from engine.queue import store
from engine.render import clip as rc
from engine.render.tools import RenderToolsError, _check, check_render_tools

ROOT = Path(__file__).resolve().parents[2]


def source(**kw) -> c.Source:
    base = dict(id="cam1", name="Camera 1", input_kind="file", uri="x.mp4", angle="wide",
                rights="organizer_preview", start_position_s=10, offset_s=-10.0,
                sync_confidence=0, sync_state="searching", capture_state="running")
    return c.Source(**{**base, **kw})


def test_render_tools_ok_with_ffmpeg_full():
    assert check_render_tools().endswith("ffmpeg")


def test_render_tools_refuse_missing_binary(tmp_path):
    with pytest.raises(RenderToolsError, match="Lipsește ffmpeg-full"):
        _check(str(tmp_path / "ffmpeg"))


@pytest.mark.skipif(not Path("/opt/homebrew/bin/ffmpeg").exists(), reason="no PATH ffmpeg")
def test_render_tools_refuse_ffmpeg_without_libass():
    """The ffmpeg on PATH has no libass: the check must say what to install."""
    out = subprocess.run([sys.executable, "-m", "engine.render", "check"], cwd=ROOT,
                         env={**os.environ, "GREFFIER_FFMPEG": "/opt/homebrew/bin/ffmpeg"},
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 3
    assert "subtitles" in out.stderr and "brew install ffmpeg-full" in out.stderr


def test_live_server_stops_without_render_tools(tmp_path):
    out = subprocess.run(
        [sys.executable, "-c", "import engine.server.app"], cwd=ROOT, capture_output=True,
        text=True, timeout=30,
        env={**os.environ, "GREFFIER_MODE": "live", "GREFFIER_DATA": str(tmp_path / "ev"),
             "GREFFIER_FFMPEG": str(tmp_path / "nu-exista")})
    assert out.returncode == 3, out.stderr
    assert "Greffier nu pornește" in out.stderr and "ffmpeg-full" in out.stderr


def test_overlay_has_ai_mark_and_preview_corner():
    ass = rc.overlay_ass(20.0, "organizer_preview")
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "montat automat cu AI" in ass and "folosit doar la HACKSTAGE" in ass
    assert "0:00:21.00" in ass
    own = rc.overlay_ass(20.0, "own")
    assert "montat automat cu AI" in own and "HACKSTAGE" not in own


def _conn_with_segments(tmp_path, spans):
    conn = db.connect(tmp_path / "greffier.db")
    for i, (a, b) in enumerate(spans):
        conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, "
                     "start_t, end_t, file) VALUES ('cam1','archive',?,?,?,?,?,?)",
                     (i, a, b, a - 10, b - 10, f"sources/cam1/archive/{i:06d}.ts"))
    return conn


def test_archive_span_uses_source_time(tmp_path):
    conn = _conn_with_segments(tmp_path, [(9.9, 12.0), (12.0, 14.5), (14.5, 16.0), (16.0, 19.0)])
    span = rc.archive_span(conn, tmp_path, source(), 3.0, 5.5)  # source 13.0-15.5
    assert [p.name for p in span.files] == ["000001.ts", "000002.ts"]
    assert (span.src_start, span.src_end) == (13.0, 15.5)
    # a later offset change (A3) moves the show times but the cut stays in source time
    span = rc.archive_span(conn, tmp_path, source(offset_s=-8.0), 3.0, 5.5)
    assert [p.name for p in span.files] == ["000000.ts", "000001.ts"]


def test_archive_span_refuses_what_is_not_archived(tmp_path):
    conn = _conn_with_segments(tmp_path, [(10.0, 12.0), (12.0, 14.0)])
    with pytest.raises(rc.ClipError, match="nu e încă în arhiva"):
        rc.archive_span(conn, tmp_path, source(), 2.0, 6.0)
    with pytest.raises(rc.ClipError, match="gol"):
        rc.archive_span(conn, tmp_path, source(), 3.0, 3.0)


def test_default_interval_is_last_20_s(tmp_path):
    conn = _conn_with_segments(tmp_path, [(10.0, 20.0), (20.0, 40.0)])
    start, end = rc.default_interval(conn, source())
    assert end == pytest.approx(30.0, abs=0.01) and end - start == pytest.approx(20.0)


def test_build_command_cuts_exact_frames():
    span = rc.Span([Path("/a/000001.ts"), Path("/a/000002.ts")], 13.0, 33.0)
    cmd = rc.build_command("/ff", span)
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "trim=end_frame=600" in graph and "fps=30:start_time=0" in graph
    assert "setpts=PTS-13.000000/TB" in graph and "subtitles=f=overlay.ass" in graph
    assert "h264_videotoolbox" in cmd and "+faststart" in cmd
    assert cmd[cmd.index("-i") + 1] == "concat:/a/000001.ts|/a/000002.ts"


def _clip(cid: str) -> c.Clip:
    return c.Clip(id=cid, source_id="cam1", start_t=0, end_t=20, profile_id="label",
                  style_id="plain", files=c.ClipFiles(), status="ready",
                  rights="organizer_preview", texts=c.ClipTexts(), duration_s=20,
                  created_at="2026-12-12T11:00:00+02:00")


def test_queue_ids_status_and_versions(tmp_path):
    conn = db.connect(tmp_path / "greffier.db")
    a, b = store.next_clip_id(conn), store.next_clip_id(conn)
    assert (a, b) == ("clip-0001", "clip-0002")
    store.add_clip(conn, _clip(a))
    v1 = store.clip_versions(conn)[a]
    assert store.set_status(conn, a, c.ClipStatus.approved).status == "approved"
    assert store.clip_versions(conn)[a] > v1
    assert store.set_status(conn, "clip-9999", c.ClipStatus.rejected) is None
    conn.execute("UPDATE clips SET data=? WHERE id=?",
                 (_clip(a).model_copy(update={"status": "sent"}).model_dump_json(), a))
    with pytest.raises(ValueError):
        store.set_status(conn, a, c.ClipStatus.rejected)


def test_sweep_removes_temp_of_dead_worker_only(tmp_path):
    base = store.clips_dir(tmp_path)
    dead, alive = base / ".tmp-clip-0001", base / ".tmp-clip-0002"
    for d in (dead, alive):
        d.mkdir(parents=True)
        (d / "final.mp4").write_bytes(b"half")
    sleeper = subprocess.Popen(["sleep", "30"])
    store.write_pid(alive / "worker.pid", os.getpid())  # pid + start time (review A2, no. 1)
    (dead / "worker.pid").write_text("999999")
    store.write_pid(dead / "ffmpeg.pid", sleeper.pid)
    try:
        assert store.sweep_temp(tmp_path) == [dead.name]
        assert not dead.exists() and alive.exists()
        assert sleeper.wait(timeout=5) != 0  # its ffmpeg was stopped
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
