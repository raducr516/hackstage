"""Block A1 "Gata când", measured on a real run (about 45 s).

Three sources (one generated file started at 0, 120 and 240 s) run at x4.
At ~8 s the server and the indexer are killed; 10 s later both come back.
At 30 s every source must have >= 100 s of small copy and of analysis sound
indexed, with no hole over 0.1 s, and the server must list every segment
that is on disk. Meanwhile headless Chrome plays the small copy (through hls.js).
Run alone with: .venv/bin/python -m pytest -q -m slow
"""
from __future__ import annotations

import glob
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from engine.capture import indexer
from engine.capture.evening import Evening
from engine.tests import media_sources as ms

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
pytestmark = pytest.mark.slow


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url: str):
    with urllib.request.urlopen(url, timeout=3) as r:
        return json.loads(r.read())


def wait_http(url: str, timeout: float = 15) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            get(url)
            return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(url)


def chrome_path() -> str | None:
    """Playwright's headless Chrome (Chrome for Testing: has H.264 and native HLS)."""
    if os.environ.get("GREFFIER_CHROME"):
        return os.environ["GREFFIER_CHROME"]
    found = sorted(glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/"
        "chrome-headless-shell-mac-arm64/chrome-headless-shell")))
    return found[-1] if found else None


HLS_JS = ROOT / "data" / "vendor" / "hls.min.js"
HLS_JS_VERSION = "1.7.5"  # Apache-2.0, plan 6.4; fetched at test time, not kept in git


def hls_js() -> Path:
    if not HLS_JS.exists():
        HLS_JS.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["npm", "pack", f"hls.js@{HLS_JS_VERSION}", "--silent"],
                       cwd=HLS_JS.parent, check=True, timeout=120)
        subprocess.run(["tar", "-xzf", f"hls.js-{HLS_JS_VERSION}.tgz", "-C", str(HLS_JS.parent),
                        "--strip-components", "2", "package/dist/hls.min.js"],
                       cwd=HLS_JS.parent, check=True)  # the archive is where npm pack wrote it
    return HLS_JS


def play_in_chrome(url: str, seconds: float = 4.0) -> tuple[float, float]:
    """Play the small copy as the interface will: hls.js in Chrome.

    Chrome's own HLS player also opens the playlist, but at x4 the list grows
    four times faster than it plays, Chrome jumps to the live edge and stops
    with a demuxer error; hls.js keeps up (STATE-A.md, A1).
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page()
        page.set_content('<video id="v" muted autoplay playsinline></video>')
        page.add_script_tag(path=str(hls_js()))
        page.evaluate("""url => { const v = document.getElementById('v');
            const h = new Hls(); h.loadSource(url); h.attachMedia(v); v.play(); }""", url)
        page.wait_for_function("document.getElementById('v').currentTime > 0", timeout=15000)
        t1 = page.evaluate("document.getElementById('v').currentTime")
        time.sleep(seconds)
        t2 = page.evaluate("document.getElementById('v').currentTime")
        browser.close()
    return t1, t2


def test_three_sources_x4_restart_and_chrome(tmp_path):
    main = ms.main_source()
    preset = tmp_path / "preset.json"
    preset.write_text(json.dumps({"name": "trei poziții", "speed": 4, "sources": [
        {"id": f"cam{i + 1}", "name": f"Camera {i + 1}", "uri": str(main),
         "angle": a, "start_position_s": 120 * i}
        for i, a in enumerate(["wide", "medium", "closeup"])]}))
    data = tmp_path / "ev"
    env = {**os.environ, "GREFFIER_DATA": str(data), "GREFFIER_MODE": "live"}
    port = free_port()
    base = f"http://127.0.0.1:{port}"

    def server():
        return subprocess.Popen(
            [PY, "-m", "uvicorn", "engine.server.app:app", "--host", "127.0.0.1",
             "--port", str(port)], cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def watcher():
        return subprocess.Popen([PY, "-m", "engine.capture", "watch"], cwd=ROOT, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    t0 = time.monotonic()
    out = subprocess.run([PY, "-m", "engine.capture", "start", str(preset), "--detach"],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    w, srv = watcher(), server()
    ev = Evening(data)
    try:
        wait_http(f"{base}/api/health")
        time.sleep(max(0.0, 8 - (time.monotonic() - t0)))
        before = len(get(f"{base}/api/segments"))
        # the server and the indexer go away for 10 s; ffmpeg keeps writing
        for p in (srv, w):
            p.send_signal(signal.SIGKILL)
            p.wait()
        time.sleep(10)
        assert len(ev.running_pids()) == 3, "ffmpeg must survive the server and the indexer"
        w, srv = watcher(), server()
        wait_http(f"{base}/api/health")

        t1, t2 = play_in_chrome(f"{base}/media/sources/cam2/proxy.m3u8")
        assert t2 > t1 + 1.0, f"Chrome playback did not advance: {t1} -> {t2}"

        time.sleep(max(0.0, 30 - (time.monotonic() - t0)))
        time.sleep(1.0)  # one indexer pass
        figures = []
        for sid in ("cam1", "cam2", "cam3"):
            for track in ("proxy", "audio"):
                cov = indexer.coverage(ev.conn, sid, track)
                figures.append(f"{sid}/{track} {cov:.1f} s")
                holes = [b - a for a, b in indexer.gaps(ev.conn, sid, track) if b - a > 0.1]
                assert cov >= 100, f"{sid}/{track}: only {cov:.1f} s indexed at 30 s"
                assert not holes, f"{sid}/{track}: holes {holes}"
        print(f"\nA1 la 30 s: {', '.join(figures)}; Chrome {t1:.2f} -> {t2:.2f} s")
        # nothing lost across the restart: the server lists every closed segment on disk
        on_disk = sum(len(indexer.read_list(data / "sources" / s / t))
                      for s in ("cam1", "cam2", "cam3") for t in ("archive", "proxy", "audio"))
        time.sleep(1.5)  # let the indexer see the lines read above
        listed = len(get(f"{base}/api/segments"))
        assert listed >= on_disk > before
        sources = get(f"{base}/api/sources")
        assert {s["capture_state"] for s in sources} == {"running"}
    finally:
        subprocess.run([PY, "-m", "engine.capture", "stop"], cwd=ROOT, env=env, timeout=30)
        for p in (srv, w):
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
    states = {s.capture_state for s in ev.sources()}
    assert states == {"ended"}, states
    ev.close()
