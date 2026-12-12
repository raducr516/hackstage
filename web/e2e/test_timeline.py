"""B4 „Gata când” + reparații B4: cronologia pe canvas în modurile „seara” și „clipul”,
poziția blocurilor și pixelii reali (DPR 1 și DPR 2), potrivirea 1:1 a măsurilor cu „De ce așa”,
clic pe cameră fără salt pe altă cameră, seek real pe MP4 cu cap de redare viu, benchmark real
pe 10 minute de date prin wheel/drag + rAF și captura `data/screens/cronologie-clip-1920x1080.png`.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture, free_port  # noqa: F401


def _serve_file_with_ranges(file_path: Path):
    """Mini server HTTP cu suport Range + CORS pentru <video> local din tmp_path."""
    data = file_path.read_bytes()
    size = len(data)
    port = free_port()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):
            rng = self.headers.get("Range")
            if rng:
                m = re.match(r"bytes=(\d+)-(\d*)", rng)
                if m:
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                    end = min(end, size - 1)
                    chunk = data[start : end + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(chunk)
                    return
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{port}/{file_path.name}"


def test_timeline_positions_interactions_and_clip_mode(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    shots_fix = {s["id"]: s for s in fixture("shots")}
    edit_fix = fixture("edits")[0]

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")

        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_function(
            "window.__timeline && window.__timeline.getState().hits.filter(h => h.kind === 'shot').length === 12"
            " && window.__timeline.getState().hits.filter(h => h.kind === 'phase').length === 2",
            timeout=20000,
        )

        # 1. Modul „seara”: poziția fiecărui bloc de secvență corespunde exact timpilor lui
        st = page.evaluate("window.__timeline.getState()")
        assert st["mode"] == "evening"
        v = st["view"]
        shot_hits = [h for h in st["hits"] if h["kind"] == "shot"]
        assert len(shot_hits) == len(shots_fix)
        for h in shot_hits:
            s = shots_fix[h["id"]]
            assert abs(h["t0"] - s["start_t"]) < 1e-6
            assert abs(h["t1"] - s["end_t"]) < 1e-6
            assert abs(h["x0"] - (s["start_t"] - v["t0"]) * v["pps"]) < 1e-3
            assert abs(h["x1"] - (s["end_t"] - v["t0"]) * v["pps"]) < 1e-3

        # 2. Clic pe o secvență a unei camere (src-close, shot-06) la t = 90.0 s
        #    (unde montajul folosește src-wide în cut[4]) NU trebuie să sară la src-wide;
        #    dar la t = 83.0 s (unde montajul folosește src-close în cut[1]) sare exact la cut[1].
        box = page.get_by_test_id("timeline-canvas").bounding_box()
        assert box
        shot6 = next(h for h in shot_hits if h["id"] == "shot-06")
        x_at_90 = (90.0 - v["t0"]) * v["pps"]
        y_shot6 = (shot6["y0"] + shot6["y1"]) / 2
        page.mouse.click(box["x"] + x_at_90, box["y"] + y_shot6)
        page.wait_for_timeout(80)
        assert page.evaluate("window.__grefier.getState().programSeek") is None

        x_at_83 = (83.0 - v["t0"]) * v["pps"]
        page.mouse.click(box["x"] + x_at_83, box["y"] + y_shot6)
        page.wait_for_timeout(80)
        seek_after = page.evaluate("window.__grefier.getState().programSeek")
        assert seek_after is not None and seek_after["cutIndex"] == 1

        # 3. Zoom + și Tot schimbă scara și păstrează poziția exactă față de timp
        pps_before = v["pps"]
        page.get_by_test_id("timeline-zoom-in").click()
        page.wait_for_timeout(80)
        st_zoom = page.evaluate("window.__timeline.getState()")
        assert st_zoom["view"]["pps"] > pps_before * 1.3
        for h in (x for x in st_zoom["hits"] if x["kind"] == "shot"):
            zv = st_zoom["view"]
            assert abs(h["x0"] - (h["t0"] - zv["t0"]) * zv["pps"]) < 1e-3
            assert abs(h["x1"] - (h["t1"] - zv["t0"]) * zv["pps"]) < 1e-3
        page.get_by_test_id("timeline-fit").click()
        page.wait_for_timeout(80)

        # 4. Clic pe o fază o selectează (inclusiv una fără clip încă, mom-0002)
        st = page.evaluate("window.__timeline.getState()")
        phase2 = next(h for h in st["hits"] if h["kind"] == "phase" and h["id"] == "mom-0002")
        page.mouse.click(box["x"] + (phase2["x0"] + phase2["x1"]) / 2, box["y"] + (phase2["y0"] + phase2["y1"]) / 2)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0002"

        phase1 = next(h for h in st["hits"] if h["kind"] == "phase" and h["id"] == "mom-0001")
        page.mouse.click(box["x"] + (phase1["x0"] + phase1["x1"]) / 2, box["y"] + (phase1["y0"] + phase1["y1"]) / 2)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0001"

        # 5. Modul „clipul”: arată montajul de exemplu (8 cadre) cu poziția exactă pe măsuri
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_function("window.__timeline.getState().mode === 'clip'", timeout=5000)
        page.wait_for_timeout(150)

        st_clip = page.evaluate("window.__timeline.getState()")
        cv = st_clip["view"]
        cut_hits = [h for h in st_clip["hits"] if h["kind"] == "cut"]
        assert len(cut_hits) == len(edit_fix["cuts"])
        for h in cut_hits:
            idx = h["block"]["cutIndex"]
            c = edit_fix["cuts"][idx]
            assert abs(h["t0"] - c["start_t"]) < 1e-6
            assert abs(h["t1"] - c["end_t"]) < 1e-6
            assert abs(h["x0"] - (c["start_t"] - cv["t0"]) * cv["pps"]) < 1e-3
            assert abs(h["x1"] - (c["end_t"] - cv["t0"]) * cv["pps"]) < 1e-3

        # 6. Potrivire 1:1 a măsurilor între rigla modului Clipul și tabelul „De ce așa”
        ruler_bars = st_clip["rulerBars"]
        assert ruler_bars, "rigla modului clip nu are măsuri"
        why_bars = page.evaluate(
            "[...document.querySelectorAll('[data-testid=why-row]')].map(r => Number(r.children[1].textContent.trim()))"
        )
        assert len(why_bars) == len(edit_fix["cuts"])
        for idx, cut in enumerate(edit_fix["cuts"]):
            nearest = min(ruler_bars, key=lambda b: abs(b["t"] - cut["start_t"]))
            assert abs(nearest["t"] - cut["start_t"]) <= 0.05
            assert nearest["bar"] == why_bars[idx], (idx, nearest, why_bars[idx])

        # 7. Clic pe un cadru (al 5-lea, index 4: drop-ul la 89,25 s) îl arată în Program și exact pe rândul 4
        cut4 = next(h for h in cut_hits if h["block"]["cutIndex"] == 4)
        page.mouse.click(box["x"] + (cut4["x0"] + cut4["x1"]) / 2, box["y"] + (cut4["y0"] + cut4["y1"]) / 2)
        page.wait_for_timeout(100)
        expected_offset = edit_fix["cuts"][4]["start_t"] - edit_fix["clip_start_t"]
        assert page.get_by_test_id("program-monitor").get_attribute("data-seek-s") == f"{expected_offset:.2f}"
        active_indices = page.evaluate(
            "[...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0)"
        )
        assert active_indices == [4]

        # 8. Verificarea de suprapuneri/tăieri în panourile de sus și jos după 72% / 28% + captura mod „clipul”
        result = page.evaluate(OVERLAP_JS)
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "cronologie-clip-1920x1080.png"))

        # 9. State: signals.appended (cu gol și suprapunere) și selectClip pe clip la comandă golește faza
        store_check = page.evaluate(r"""
        () => {
          const g = window.__grefier.getState();
          // signals.appended: serie nouă, apoi continuare cu gol, apoi suprapunere
          g.apply({ type: 'signals.appended', seq: 91001, t: 0, data: {
            series: [{ name: 'test_sig', unit: 'u', t0: 10, dt: 0.5, values: [1, 2, 3], source_id: 'src-wide' }]
          }});
          g.apply({ type: 'signals.appended', seq: 91002, t: 0, data: {
            series: [{ name: 'test_sig', unit: 'u', t0: 12.5, dt: 0.5, values: [6, 7], source_id: 'src-wide' }]
          }});
          g.apply({ type: 'signals.appended', seq: 91003, t: 0, data: {
            series: [{ name: 'test_sig', unit: 'u', t0: 10.5, dt: 0.5, values: [20, 30], source_id: 'src-wide' }]
          }});
          const sig = window.__grefier.getState().state.signals.series.find(x => x.name === 'test_sig');
          // selectClip pe un clip fără moment_id golește selectedMomentId
          const customClip = window.__grefier.getState().state.clips.find(c => !c.moment_id);
          g.selectClip(customClip ? customClip.id : null);
          const afterCustomMoment = window.__grefier.getState().selectedMomentId;
          return {
            t0: sig.t0,
            len: sig.values.length,
            vals: sig.values.map(v => Number.isNaN(v) ? null : v),
            hasCustom: !!customClip,
            afterCustomMoment,
          };
        }
        """)
        assert store_check["t0"] == 10
        assert store_check["vals"] == [1, 20, 30, None, None, 6, 7]
        if store_check["hasCustom"]:
            assert store_check["afterCustomMoment"] is None

        browser.close()

    assert not errors, errors
    assert not result["bad"], "\n".join(result["bad"])


@pytest.mark.parametrize("dpr", [1, 2])
def test_timeline_canvas_geometry_dpr(app_url, dpr):  # noqa: F811
    """Verifică pixelii reali desenați pe canvas (piste verticale + liniile de măsură din riglă) la DPR 1 și DPR 2."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=dpr)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_function(
            "window.__timeline && window.__timeline.getState().hits.filter(h => h.kind === 'shot').length === 12",
            timeout=20000,
        )

        # trecem în modul Clipul ca să verificăm atât pixelii pistelor (wide, closeup), cât și alinierea la măsuri
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_function("window.__timeline.getState().mode === 'clip'", timeout=5000)
        page.wait_for_timeout(150)

        px_check = page.evaluate(r"""
        () => {
          const dpr = window.devicePixelRatio;
          const st = window.__timeline.getState();
          const canvas = document.querySelector('[data-testid=timeline-canvas]');
          const ctx = canvas.getContext('2d');
          const sample = (cssX, cssY) => {
            const px = Math.min(canvas.width - 1, Math.max(0, Math.round(cssX * dpr)));
            const py = Math.min(canvas.height - 1, Math.max(0, Math.round(cssY * dpr)));
            return [...ctx.getImageData(px, py, 1, 1).data];
          };
          const wideCut = st.hits.find(h => h.kind === 'cut' && h.block.angle === 'wide');
          const closeCut = st.hits.find(h => h.kind === 'cut' && h.block.angle === 'closeup');
          const rulerRow = st.rows.find(r => r.kind === 'ruler');
          const bar = st.rulerBars.find(b => b.t >= st.scene.start && b.t <= st.scene.end);
          const barX = Math.round((bar.t - st.view.t0) * st.view.pps);
          return {
            dpr,
            cw: canvas.width,
            ch: canvas.height,
            expW: Math.round(st.width * dpr),
            expH: Math.round(st.height * dpr),
            // eșantionăm în jumătatea dreaptă a blocului ca să evităm textul „8 b” din stânga
            wideRgb: sample(wideCut.x0 + (wideCut.x1 - wideCut.x0) * 0.75, (wideCut.y0 + wideCut.y1) / 2),
            closeRgb: sample(closeCut.x0 + (closeCut.x1 - closeCut.x0) * 0.75, (closeCut.y0 + closeCut.y1) / 2),
            barTickRgb: sample(barX, rulerRow.y + rulerRow.h - 7),
            barBgRgb: sample(barX + 12, rulerRow.y + rulerRow.h - 7),
          };
        }
        """)
        browser.close()

    assert not errors, errors
    assert px_check["dpr"] == dpr
    assert px_check["cw"] == px_check["expW"]
    assert px_check["ch"] == px_check["expH"]
    # wide = #338ced (51, 140, 237), closeup = #00a888 (0, 168, 136)
    assert all(abs(a - b) <= 12 for a, b in zip(px_check["wideRgb"][:3], (51, 140, 237))), px_check["wideRgb"]
    assert all(abs(a - b) <= 12 for a, b in zip(px_check["closeRgb"][:3], (0, 168, 136))), px_check["closeRgb"]
    # linia de măsură din riglă: #3f3f44 (63, 63, 68), fundalul panoului: #1a1a1c (26, 26, 28)
    assert all(abs(a - b) <= 12 for a, b in zip(px_check["barTickRgb"][:3], (63, 63, 68))), px_check["barTickRgb"]
    assert all(abs(a - b) <= 12 for a, b in zip(px_check["barBgRgb"][:3], (26, 26, 28))), px_check["barBgRgb"]


def test_timeline_video_seek_and_live_playhead(app_url, tmp_path):  # noqa: F811
    """Seek real pe un MP4 mic generat cu ffmpeg (în tmp_path): verifică seeked, video.currentTime,
    mișcarea capului de redare în timpul redării și indexul exact al rândului activ din „De ce așa”."""
    pw = pytest.importorskip("playwright.sync_api")
    ffmpeg = os.environ.get("GREFIER_FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg lipsește")

    mp4 = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#1e3a8a:s=180x320:d=15:r=25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(mp4),
        ],
        check=True,
    )
    srv, mp4_url = _serve_file_with_ranges(mp4)
    edit_fix = fixture("edits")[0]

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(app_url + "/montaj")
            page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
            page.wait_for_timeout(1800)  # așteptăm să termine reluarea exemplului

            # atașăm MP4-ul local la clipul din Program
            page.evaluate(
                """(url) => {
                  const g = window.__grefier.getState();
                  const clip = g.state.clips.find(c => c.edit_id === 'edit-0001');
                  g.apply({ type: 'clip.updated', seq: 95001, t: 0, data: { ...clip, files: { ...clip.files, final: url } } });
                  g.selectClip(clip.id);
                }""",
                mp4_url,
            )
            page.wait_for_selector("[data-testid=program-video]", timeout=10000)
            page.wait_for_function(
                "document.querySelector('[data-testid=program-video]').readyState >= 1",
                timeout=10000,
            )

            # trecem în modul Clipul și dăm clic pe cadrul cu index 2 (85.5 s → offset 7.5 s în clip)
            page.get_by_test_id("timeline-mode-clip").click()
            page.wait_for_function("window.__timeline.getState().mode === 'clip'", timeout=5000)
            page.wait_for_timeout(120)

            page.evaluate(
                """() => {
                  window.__seekedCount = 0;
                  const v = document.querySelector('[data-testid=program-video]');
                  v.addEventListener('seeked', () => { window.__seekedCount++; });
                }"""
            )
            st = page.evaluate("window.__timeline.getState()")
            box = page.get_by_test_id("timeline-canvas").bounding_box()
            assert box
            cut2 = next(h for h in st["hits"] if h["kind"] == "cut" and h["block"]["cutIndex"] == 2)
            page.mouse.click(box["x"] + (cut2["x0"] + cut2["x1"]) / 2, box["y"] + (cut2["y0"] + cut2["y1"]) / 2)
            page.wait_for_function("window.__seekedCount >= 1", timeout=5000)
            page.wait_for_timeout(100)

            expected_offset = edit_fix["cuts"][2]["start_t"] - edit_fix["clip_start_t"]
            after_seek = page.evaluate(
                """() => ({
                  currentTime: document.querySelector('[data-testid=program-video]').currentTime,
                  playhead: window.__timeline.getState().playhead,
                  activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
                })"""
            )
            assert abs(after_seek["currentTime"] - expected_offset) < 0.25, after_seek
            assert abs(after_seek["playhead"] - edit_fix["cuts"][2]["start_t"]) < 0.25, after_seek
            assert after_seek["activeRows"] == [2], after_seek

            # pornim redarea reală și verificăm că playhead-ul urmărește video.currentTime
            page.evaluate(
                """async () => {
                  const v = document.querySelector('[data-testid=program-video]');
                  v.muted = true;
                  await v.play();
                }"""
            )
            page.wait_for_timeout(650)
            playing = page.evaluate(
                """() => ({
                  paused: document.querySelector('[data-testid=program-video]').paused,
                  currentTime: document.querySelector('[data-testid=program-video]').currentTime,
                  playhead: window.__timeline.getState().playhead,
                })"""
            )
            assert not playing["paused"]
            assert playing["currentTime"] > after_seek["currentTime"] + 0.3, (after_seek, playing)
            assert playing["playhead"] > after_seek["playhead"] + 0.3, (after_seek, playing)
            assert abs(playing["playhead"] - (edit_fix["clip_start_t"] + playing["currentTime"])) < 0.25, playing
            browser.close()
    finally:
        srv.shutdown()

    assert not errors, errors


TEN_MIN_BENCH_JS = r"""
() => {
  const g = window.__grefier.getState();
  const base = g.state;
  const angles = ['wide', 'closeup', 'crowd', 'aerial'];
  const shots = [];
  for (let i = 0; i < 160; i++) {
    const t0 = i * 3.75;
    shots.push({
      id: `shot-10m-${i}`,
      source_id: i % 2 === 0 ? 'src-wide' : 'src-close',
      start_t: t0,
      end_t: t0 + 3.75,
      angle: angles[i % angles.length],
      confidence: 0.9,
      thumbnail: null,
      open: false,
    });
  }
  const moments = [];
  for (let i = 0; i < 6; i++) {
    const s = 45 + i * 95;
    moments.push({
      ...base.moments[0],
      id: `mom-10m-${i}`,
      start_t: s,
      peak_t: s + 14,
      end_t: s + 30,
      top_text: `Faza ${i + 1}`,
    });
  }
  const potVals = Array.from({ length: 1200 }, (_, i) => 0.25 + 0.65 * Math.abs(Math.sin(i / 35)));
  const loudVals = Array.from({ length: 1200 }, (_, i) => -22 + 12 * Math.sin(i / 18));
  const beats = [];
  const downbeats = [];
  const step = 60 / 128;
  for (let i = 0; i * step <= 600; i++) {
    const t = i * step;
    beats.push(t);
    if (i % 4 === 0) downbeats.push(t);
  }
  const next = {
    ...base,
    clock: { ...base.clock, now_t: 600 },
    shots,
    moments,
    beats: [{ source_id: 'src-wide', window: { start_t: 0, end_t: 600 }, tempo_bpm: 128, beats, downbeats, no_rhythm: [] }],
    signals: {
      series: [
        { name: 'potential', unit: '0..1', t0: 0, dt: 0.5, values: potVals, source_id: null },
        { name: 'loudness', unit: 'LUFS', t0: 0, dt: 0.5, values: loudVals, source_id: null },
      ],
    },
  };
  g.apply({ type: 'hello', seq: 0, t: 600, data: next });
}
"""


def test_timeline_10_minutes_smooth(app_url):  # noqa: F811
    """Benchmark real pe 10 minute de date: zoom cu rotița + drag real cu mouse-ul,
    măsurând intervalele reale între cadre prin requestAnimationFrame."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("window.__timeline && window.__timeline.getState().width > 500", timeout=20000)

        page.evaluate(TEN_MIN_BENCH_JS)
        page.wait_for_function("window.__timeline.getState().scene.end >= 600", timeout=5000)
        page.wait_for_timeout(120)

        box = page.get_by_test_id("timeline-canvas").bounding_box()
        assert box
        cx = box["x"] + box["width"] * 0.5
        cy = box["y"] + box["height"] * 0.5
        view_before = page.evaluate("window.__timeline.getState().view")

        # pornim măsurarea intervalelor reale rAF
        page.evaluate(r"""
        () => {
          window.__rafDts = [];
          window.__rafRunning = true;
          let last = performance.now();
          const tick = (now) => {
            window.__rafDts.push(now - last);
            last = now;
            if (window.__rafRunning) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        }
        """)

        # zoom cu rotița + derulare orizontală cu wheel + tragere reală cu mouse-ul
        page.mouse.move(cx, cy)
        for _ in range(6):
            page.mouse.wheel(0, -140)
            page.wait_for_timeout(20)
        for _ in range(6):
            page.mouse.wheel(120, 0)
            page.wait_for_timeout(20)
        page.mouse.move(cx + 220, cy)
        page.mouse.down()
        page.mouse.move(cx - 260, cy, steps=18)
        page.mouse.up()
        page.wait_for_timeout(60)

        stats = page.evaluate(r"""
        () => {
          window.__rafRunning = false;
          const dts = window.__rafDts.slice(1).sort((a, b) => a - b);
          const st = window.__timeline.getState();
          return {
            frames: dts.length,
            medianMs: dts.length ? dts[Math.floor(dts.length / 2)] : 999,
            p95Ms: dts.length ? dts[Math.floor(dts.length * 0.95)] : 999,
            view: st.view,
            lastHits: st.hits.length,
          };
        }
        """)
        browser.close()

    assert not errors, errors
    assert stats["lastHits"] > 0
    assert stats["view"]["pps"] > view_before["pps"] * 1.5, (view_before, stats["view"])
    assert stats["view"]["t0"] != view_before["t0"]
    assert stats["frames"] >= 10, stats
    assert stats["medianMs"] < 35.0, stats
    assert stats["p95Ms"] < 80.0, stats
