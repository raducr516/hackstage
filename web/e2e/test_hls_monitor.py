"""B2: un monitor redă o listă HLS ca a copiei mici (timpii sursei păstrați, listă EVENT
fără sfârșit) prin hls.js și arată ora cadrului din segmentele `proxy`.

Serverul lui A în mod live cere ffmpeg-full; aici lista o face ffmpeg-ul de pe PATH și o
servește un server HTTP mic, iar starea live se pune direct în depozit.
Rulare: .venv/bin/python -m pytest web/e2e -q
"""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_montaj import ROOT, app_url, chrome_path  # noqa: F401  (fixture)

FFMPEG = os.environ.get("GREFIER_TEST_FFMPEG") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"


class Cors(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def hls_url():
    if not Path(FFMPEG).exists():
        pytest.skip("lipsește ffmpeg")
    d = ROOT / "data" / "e2e-hls" / "cam1"
    shutil.rmtree(d.parent, ignore_errors=True)
    (d / "proxy").mkdir(parents=True)
    # 12 s, 640 px, 25 c/s, segmente de 1 s, timpii sursei de la 100 s (ca -copyts)
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=12",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12", "-c:v", "libx264", "-g", "25",
                    "-c:a", "aac", "-output_ts_offset", "100", "-f", "hls", "-hls_time", "1",
                    "-hls_list_size", "0", "-hls_playlist_type", "event",
                    "-hls_segment_filename", str(d / "proxy" / "%06d.ts"), str(d / "full.m3u8")], check=True)
    # lista de pe server, fără ENDLIST: captura merge încă
    text = (d / "full.m3u8").read_text().replace("#EXT-X-ENDLIST\n", "")
    text = "\n".join(("proxy/" + ln if ln.endswith(".ts") else ln) for ln in text.splitlines()) + "\n"
    (d / "proxy.m3u8").write_text(text)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Cors, directory=str(d.parent)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/cam1/proxy.m3u8"
    srv.shutdown()


def test_monitor_plays_hls(app_url, hls_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    exe = chrome_path()
    if not exe:
        pytest.skip("lipsește Chrome headless din cache-ul Playwright")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(500)  # reluarea exemplelor s-a terminat
        # starea unei seri live: o cameră prinsă la +3,71 s, segmentele copiei mici pe ceasul serii
        page.evaluate("""([url]) => {
          const st = window.__grefier.getState();
          const base = st.state;
          const src = { ...base.sources.find(s => s.id === 'src-close'), id: 'cam1', name: 'Camera 1',
                        capture_state: 'running', proxy_url: url, sync_reference: false,
                        sync_state: 'locked', offset_s: 3.71, sync_confidence: 16, message: '', width: 640 };
          const segments = Array.from({ length: 12 }, (_, i) => (
            { source_id: 'cam1', index: i, start_t: 3.71 + i, end_t: 4.71 + i,
              file: `/media/sources/cam1/proxy/${String(i).padStart(6, '0')}.ts`, track: 'proxy' }));
          st.apply({ type: 'hello', seq: 0, t: 15, data: { ...base, sources: [src], segments,
                     clock: { mode: 'live', now_t: 15.7, speed: 1, started_at: '2026-12-12T21:00:00+02:00' } } });
        }""", [hls_url])
        mon = page.get_by_test_id("monitor-cam1")
        mon.locator("video").wait_for(state="visible", timeout=15000)
        page.wait_for_function("(() => { const v = document.querySelector('[data-testid=monitor-cam1] video');"
                               " return v && v.currentTime > 0.2; })()", timeout=15000)
        t0 = page.evaluate("document.querySelector('[data-testid=monitor-cam1] video').currentTime")
        page.wait_for_timeout(1500)
        t1 = page.evaluate("document.querySelector('[data-testid=monitor-cam1] video').currentTime")
        page.wait_for_timeout(600)
        frame = mon.get_by_test_id("frame-time").inner_text()
        assert mon.get_by_test_id("sync-badge").inner_text() == "prinsă +3,71 s"
        browser.close()
    assert not errors, errors
    print(f"\nHLS: t0={t0:.2f} t1={t1:.2f} ora={frame}")
    # hls.js pune primul segment la 0 (nu la 100 s, timpul sursei) și redă
    assert 0 <= t0 < 12 and t1 > t0, (t0, t1)
    # ora cadrului: 21:00:03,71 + poziția, deci între 21:00:03 și 21:00:16
    assert "21:00:03" <= frame <= "21:00:16", frame
