"""Block A4, step 0: review A2, nos. 2 and 1 (the slow half of no. 1 is
`test_render_live.test_server_cleans_up_after_killed_worker`).

Each test fails on the code before the fix.
"""
from __future__ import annotations

import os
import signal
import subprocess
import time

import pytest

from engine.capture import indexer
from engine.queue import store
from engine.render.clip import ClipError, archive_span
from engine.tests.test_a3_review_fixes import evening_with_source, fake_track


# ---- no. 2: consecutive numbers but a hole in time


def test_hole_between_neighbour_segments_refuses_the_clip(tmp_path):
    ev = evening_with_source(tmp_path / "ev")
    fake_track(ev.root, "cam2", "archive", [(16.0, 18.0), (18.0, 20.0), (20.0, 22.0),
                                            (24.0, 26.0), (26.0, 28.0)])
    indexer.index_source(ev.conn, ev.root, "cam2", 0.0, final=True)
    src = ev.source("cam2")
    with pytest.raises(ClipError, match="gol"):
        archive_span(ev.conn, ev.root, src, 20.0, 26.0)
    # either side of the hole still works
    assert len(archive_span(ev.conn, ev.root, src, 16.0, 22.0).files) == 3
    assert len(archive_span(ev.conn, ev.root, src, 24.0, 28.0).files) == 2


# ---- no. 1: the sweep never signals a process that is not ours


def _dead_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def test_sweep_does_not_kill_a_stranger_with_a_reused_pid(tmp_path):
    stranger = subprocess.Popen(["sleep", "30"])
    try:
        for i, ff_file in enumerate([f"{stranger.pid}",  # pid alone: cannot prove it is ours
                                     f"{stranger.pid}\nSat Jan  1 00:00:00 2000\n"]):
            tmp = store.clips_dir(tmp_path) / f"{store.TMP_PREFIX}clip-{i:04d}"
            tmp.mkdir(parents=True)
            (tmp / "worker.pid").write_text(f"{_dead_pid()}")
            (tmp / "ffmpeg.pid").write_text(ff_file)
            assert store.sweep_temp(tmp_path) == [tmp.name]
            assert not tmp.exists()
            time.sleep(0.1)
            assert stranger.poll() is None, "the sweep killed a process that was not ours"
    finally:
        stranger.kill()
        stranger.wait()


def test_sweep_stops_our_own_leftover_ffmpeg(tmp_path):
    ours = subprocess.Popen(["sleep", "30"])
    try:
        tmp = store.clips_dir(tmp_path) / f"{store.TMP_PREFIX}clip-0001"
        tmp.mkdir(parents=True)
        (tmp / "worker.pid").write_text(f"{_dead_pid()}\n")
        store.write_pid(tmp / "ffmpeg.pid", ours.pid)
        assert store.sweep_temp(tmp_path) == [tmp.name]
        assert ours.wait(timeout=3) == -signal.SIGKILL
    finally:
        if ours.poll() is None:
            ours.kill()


def test_sweep_keeps_the_folder_of_a_live_worker(tmp_path):
    tmp = store.clips_dir(tmp_path) / f"{store.TMP_PREFIX}clip-0001"
    tmp.mkdir(parents=True)
    store.write_pid(tmp / "worker.pid", os.getpid())
    assert store.sweep_temp(tmp_path) == []
    assert tmp.exists()


# ---- review A3, no. 2: same defect for the sync worker's stored pid


def test_new_evening_does_not_signal_a_stranger_with_the_old_sync_pid(tmp_path):
    from engine.core import db
    from engine.core.procs import process_stamp
    ev = evening_with_source(tmp_path / "ev")
    stranger = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        for stored in (stranger.pid, {"pid": stranger.pid, "started": "Sat Jan  1 00:00:00 2000"}):
            db.set_meta(ev.conn, "sync_pid", stored)
            assert ev.sync_pid() is None
            ev._stop_sync(timeout_s=0.2)
            time.sleep(0.1)
            assert stranger.poll() is None, "a new evening signalled a process that was not ours"
        db.set_meta(ev.conn, "sync_pid", {"pid": stranger.pid,
                                          "started": process_stamp(stranger.pid)})
        assert ev.sync_pid() == stranger.pid  # ours: it is stopped
        ev._stop_sync(timeout_s=2)
        assert process_stamp(stranger.pid) is None  # (sync_pid reaps our child itself)
        assert db.get_meta(ev.conn, "sync_pid") is None
    finally:
        if stranger.poll() is None:
            stranger.kill()


def test_sync_worker_clears_its_pid_on_exit(tmp_path):
    from engine.core import db
    from engine.sync.__main__ import main
    ev = evening_with_source(tmp_path / "ev")
    db.set_meta(ev.conn, "sync_pid", {"pid": os.getpid(), "started": "x"})
    os.environ["GREFFIER_DATA"] = str(ev.root)
    try:
        assert main(["watch"]) == 0  # no evening started: returns at once
    finally:
        del os.environ["GREFFIER_DATA"]
    assert db.get_meta(ev.conn, "sync_pid") is None
