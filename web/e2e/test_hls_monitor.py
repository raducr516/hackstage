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

FFMPEG = os.environ.get("GREFFIER_TEST_FFMPEG") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"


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
    # captura încheiată: aceeași listă cu ENDLIST
    (d / "ended.m3u8").write_text(text + "#EXT-X-ENDLIST\n")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Cors, directory=str(d.parent)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/cam1/proxy.m3u8"
    srv.shutdown()


def test_monitor_plays_hls(app_url, hls_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(2500)  # reluarea exemplelor s-a terminat
        live_evening(page, hls_url, "running")
        mon = page.get_by_test_id("monitor-cam1")
        mon.locator("video").wait_for(state="visible", timeout=15000)
        page.wait_for_function("(() => { const v = document.querySelector('[data-testid=monitor-cam1] video');"
                               " return v && v.currentTime > 0.2; })()", timeout=15000)
        t0 = page.evaluate("document.querySelector('[data-testid=monitor-cam1] video').currentTime")
        page.wait_for_timeout(1500)
        t1 = page.evaluate("document.querySelector('[data-testid=monitor-cam1] video').currentTime")
        page.wait_for_timeout(600)
        frame, pos = read_frame(page)
        assert mon.get_by_test_id("sync-badge").inner_text() == "prinsă +3,71 s"
        browser.close()
    assert not errors, errors
    print(f"\nHLS: t0={t0:.2f} t1={t1:.2f} ora={frame} poz={pos:.2f}")
    # hls.js pune primul segment la 0 (nu la 100 s) și pornește lângă marginea live
    # (12 s de listă, 2 segmente de 1 s în urmă), nu de la început
    assert 12 - 4 <= t0 < 12 and t1 > t0, (t0, t1)
    # ora cadrului = 21:00:00 + 3,71 (decalajul) + poziția, ±1 s
    assert abs(hms(frame) - (21 * 3600 + 3.71 + pos)) <= 1, (frame, pos)


def hms(text: str) -> int:
    h, m, s = (int(x) for x in text.split(":"))
    return h * 3600 + m * 60 + s


def read_frame(page) -> tuple[str, float]:
    return page.evaluate("""() => [
      document.querySelector('[data-testid=monitor-cam1] [data-testid=frame-time]').textContent,
      document.querySelector('[data-testid=monitor-cam1] video').currentTime]""")


def live_evening(page, url: str, capture_state: str) -> None:
    """Starea unei seri live: o cameră prinsă la +3,71 s, segmentele copiei mici pe ceasul serii."""
    page.evaluate("""([url, cs]) => {
          const st = window.__greffier.getState();
          const base = st.state;
          const src = { ...base.sources.find(s => s.id === 'src-close'), id: 'cam1', name: 'Camera 1',
                        capture_state: cs, proxy_url: url, sync_reference: false,
                        sync_state: 'locked', offset_s: 3.71, sync_confidence: 16, message: '', width: 640 };
          const segments = Array.from({ length: 12 }, (_, i) => (
            { source_id: 'cam1', index: i, start_t: 3.71 + i, end_t: 4.71 + i,
              file: `/media/sources/cam1/proxy/${String(i).padStart(6, '0')}.ts`, track: 'proxy' }));
          st.apply({ type: 'hello', seq: 0, t: 15, data: { ...base, sources: [src], segments,
                     clock: { mode: 'live', now_t: 15.7, speed: 1, started_at: '2026-12-12T21:00:00+02:00' } } });
        }""", [url, capture_state])


def test_monitor_ended_shows_last_frame(app_url, hls_url):  # noqa: F811
    """Recenzia B2: sursa încheiată (ENDLIST) pornește pe ultimul cadru, nu de la început."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(2500)
        live_evening(page, hls_url.replace("proxy.m3u8", "ended.m3u8"), "ended")
        page.get_by_test_id("monitor-cam1").locator("video").wait_for(state="visible", timeout=15000)
        page.wait_for_function("(() => { const v = document.querySelector('[data-testid=monitor-cam1] video');"
                               " return v && v.readyState >= 2; })()", timeout=15000)
        page.wait_for_timeout(1000)
        frame, pos = read_frame(page)
        browser.close()
    assert pos > 11, pos
    assert abs(hms(frame) - (21 * 3600 + 3.71 + 12)) <= 1, frame


def test_monitor_retries_until_list_exists(app_url, hls_url):  # noqa: F811
    """Recenzia B2: lista lipsește la început (captura abia pornește); playerul reîncearcă la 3 s."""
    pw = pytest.importorskip("playwright.sync_api")
    late = ROOT / "data" / "e2e-hls" / "cam1" / "late.m3u8"
    late.unlink(missing_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(2500)
        live_evening(page, hls_url.replace("proxy.m3u8", "late.m3u8"), "running")
        mon = page.get_by_test_id("monitor-cam1")
        page.wait_for_timeout(1500)
        assert mon.locator("video").evaluate("v => v.readyState") == 0
        late.write_text((late.parent / "proxy.m3u8").read_text())
        page.wait_for_function("(() => { const v = document.querySelector('[data-testid=monitor-cam1] video');"
                               " return v && v.currentTime > 0.2; })()", timeout=15000)
        browser.close()
