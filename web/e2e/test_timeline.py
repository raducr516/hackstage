"""B4 „Gata când”: cronologia pe canvas în modurile „seara” și „clipul”, poziția blocurilor
comparată cu timpii lor, clic pe fază / cadru, derulare fluentă pe 10 minute de date
și captura `data/screens/cronologie-clip-1920x1080.png`.
"""
from __future__ import annotations

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture  # noqa: F401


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

        # 2. Zoom + și Tot schimbă scara și păstrează poziția exactă față de timp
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

        # 3. Clic pe o fază o selectează (inclusiv una fără clip încă, mom-0002)
        st = page.evaluate("window.__timeline.getState()")
        box = page.get_by_test_id("timeline-canvas").bounding_box()
        assert box
        phase2 = next(h for h in st["hits"] if h["kind"] == "phase" and h["id"] == "mom-0002")
        page.mouse.click(box["x"] + (phase2["x0"] + phase2["x1"]) / 2, box["y"] + (phase2["y0"] + phase2["y1"]) / 2)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0002"

        phase1 = next(h for h in st["hits"] if h["kind"] == "phase" and h["id"] == "mom-0001")
        page.mouse.click(box["x"] + (phase1["x0"] + phase1["x1"]) / 2, box["y"] + (phase1["y0"] + phase1["y1"]) / 2)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0001"

        # 4. Modul „clipul”: arată montajul de exemplu (8 cadre) cu poziția exactă pe măsuri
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

        # 5. Clic pe un cadru (al 5-lea, index 4: drop-ul la 89,25 s) îl arată în Program
        cut4 = next(h for h in cut_hits if h["block"]["cutIndex"] == 4)
        page.mouse.click(box["x"] + (cut4["x0"] + cut4["x1"]) / 2, box["y"] + (cut4["y0"] + cut4["y1"]) / 2)
        page.wait_for_timeout(100)
        expected_offset = edit_fix["cuts"][4]["start_t"] - edit_fix["clip_start_t"]
        assert page.get_by_test_id("program-monitor").get_attribute("data-seek-s") == f"{expected_offset:.2f}"
        assert page.locator("[data-testid=why-row][data-active=true]").count() == 1

        # Captura în modul „clipul” + verificarea de suprapuneri
        result = page.evaluate(OVERLAP_JS)
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "cronologie-clip-1920x1080.png"))
        browser.close()

    assert not errors, errors
    assert not result["bad"], "\n".join(result["bad"])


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

SCROLL_BENCH_JS = r"""
() => {
  const tl = window.__timeline;
  const w = tl.getState().width;
  const pps = w / 60; // fereastră de 60 s pe 10 minute
  const times = [];
  for (let step = 0; step < 30; step++) {
    const t0 = step * 18;
    const a = performance.now();
    tl.setView({ t0, pps });
    times.push(performance.now() - a);
  }
  times.sort((a, b) => a - b);
  return {
    count: times.length,
    medianMs: times[Math.floor(times.length / 2)],
    maxMs: times[times.length - 1],
    lastHits: tl.getState().hits.length,
  };
}
"""


def test_timeline_10_minutes_smooth(app_url):  # noqa: F811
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
        stats = page.evaluate(SCROLL_BENCH_JS)
        browser.close()

    assert not errors, errors
    assert stats["lastHits"] > 0
    assert stats["medianMs"] < 16.0, stats
    assert stats["maxMs"] < 50.0, stats
