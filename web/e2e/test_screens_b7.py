"""B7 Verificarea pe ecran mare (1920 × 1080 și 1440 × 900) + aliniere contract 0.8.0 și zone rezervate.

Rulează capturi Playwright ale tuturor celor 4 spații la ambele rezoluții, verifică suprapunerile,
controalele tăiate, scroll-ul orizontal, font-size ≥ 13 px, „Aprobă” singurul buton galben plin,
zonele rezervate reale (union TikTok + Reels) și contractul 0.8.0 (picture_start_t, tempo_bpm: null).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
SAFE_ZONES_PATH = ROOT / "profiles" / "zones" / "safe-zones.json"

# Verifică <header> (TopBar) + document horizontal overflow + font-size >= 13px pe tot textul vizibil.
SCREEN_HEALTH_JS = r"""
() => {
  const bad = [];
  if (document.documentElement.scrollWidth > window.innerWidth + 1) {
    bad.push(`scroll orizontal pe pagină: ${document.documentElement.scrollWidth} > ${window.innerWidth}`);
  }
  const header = document.querySelector('header');
  if (header) {
    const hr = header.getBoundingClientRect();
    if (header.scrollWidth > header.clientWidth + 1) {
      bad.push(`TopBar depășește lățimea: ${header.scrollWidth} > ${header.clientWidth}`);
    }
    for (const child of header.querySelectorAll('a, button, span')) {
      const r = child.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      if (r.right > hr.right + 1.5 || r.left < hr.left - 1.5) {
        bad.push(`TopBar element ieșit din bară: "${child.textContent.trim().slice(0, 30)}"`);
      }
      if (r.bottom > hr.bottom + 2) {
        bad.push(`TopBar element rupt pe două rânduri: "${child.textContent.trim().slice(0, 30)}"`);
      }
    }
  }
  // Niciun text vizibil sub 13 px (în header sau main)
  for (const root of [header, document.querySelector('main')].filter(Boolean)) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    for (let el = walker.currentNode; el; el = walker.nextNode()) {
      const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
      if (!own) continue;
      const st = getComputedStyle(el);
      if (st.visibility === 'hidden' || st.display === 'none') continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const fs = parseFloat(st.fontSize);
      if (Number.isFinite(fs) && fs < 12.9) {
        bad.push(`font sub 13px (${fs.toFixed(1)}px): "${el.textContent.trim().slice(0, 30)}"`);
      }
    }
  }
  return { bad };
}
"""

# Verifică că „Aprobă” este singurul buton/link galben plin (rgb(242, 210, 75)) de pe ecran.
SOLID_YELLOW_JS = r"""
() => {
  const hits = [];
  for (const el of document.querySelectorAll('button, a')) {
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    if (st.backgroundColor === 'rgb(242, 210, 75)') {
      hits.push({ testid: el.getAttribute('data-testid'), text: el.textContent.trim() });
    }
  }
  return hits;
}
"""

ROUTES = [
    ("/montaj", "montaj"),
    ("/detectare", "detectare"),
    ("/subtitrari", "subtitrari"),
    ("/livrare", "livrare"),
]

RESOLUTIONS = [
    (1920, 1080),
    (1440, 900),
]


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_all_screens_b7(app_url, width: int, height: int):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    SHOTS.mkdir(parents=True, exist_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 1. /montaj (Seara + Clipul)
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
        page.wait_for_timeout(300)

        # Aprobă este singurul buton galben plin
        yellow = page.evaluate(SOLID_YELLOW_JS)
        assert len(yellow) == 1 and yellow[0]["testid"] == "approve", yellow

        ov = page.evaluate(OVERLAP_JS)
        hl = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"montaj-{width}x{height}.png"))
        assert not ov["bad"], f"/montaj Seara {width}x{height}:\n" + "\n".join(ov["bad"])
        assert not hl["bad"], f"/montaj Seara health {width}x{height}:\n" + "\n".join(hl["bad"])

        # Comută cronologia pe modul Clipul
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_timeout(250)
        ov_clip = page.evaluate(OVERLAP_JS)
        hl_clip = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"cronologie-clip-{width}x{height}.png"))
        assert not ov_clip["bad"], f"/montaj Clipul {width}x{height}:\n" + "\n".join(ov_clip["bad"])
        assert not hl_clip["bad"], f"/montaj Clipul health {width}x{height}:\n" + "\n".join(hl_clip["bad"])

        # 2. Celelalte 3 spații (/detectare, /subtitrari, /livrare)
        for route, slug in ROUTES[1:]:
            page.goto(app_url + route)
            page.wait_for_selector("main h1", timeout=10000)
            page.wait_for_timeout(150)
            body_text = page.locator("body").inner_text()
            for forbidden in ("B8", "B9", "B10", "B11", "B4", "clip-000"):
                assert forbidden not in body_text, f"{route} conține text intern: {forbidden}"
            ov_r = page.evaluate(OVERLAP_JS)
            hl_r = page.evaluate(SCREEN_HEALTH_JS)
            page.screenshot(path=str(SHOTS / f"{slug}-{width}x{height}.png"))
            assert not ov_r["bad"], f"{route} {width}x{height}:\n" + "\n".join(ov_r["bad"])
            assert not hl_r["bad"], f"{route} health {width}x{height}:\n" + "\n".join(hl_r["bad"])

        browser.close()
    assert not errors, errors


def test_contract_080_and_safe_zones_b7(app_url):  # noqa: F811
    """Verifică safe-zones reale (union), picture_start_t pe cadre împrumutate și tempo_bpm: null."""
    pw = pytest.importorskip("playwright.sync_api")
    zones_union = json.loads(SAFE_ZONES_PATH.read_text())["union"]

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
        page.wait_for_timeout(1800)  # așteaptă sfârșitul reluării exemplului

        # 1. Zone rezervate reale în Program (union TikTok + Instagram Reels)
        monitor_box = page.get_by_test_id("program-monitor").bounding_box()
        assert monitor_box and monitor_box["width"] > 0 and monitor_box["height"] > 0
        mw, mh = monitor_box["width"], monitor_box["height"]

        top_box = page.locator("[data-testid=safe-zones] [data-zone=top]").bounding_box()
        bot_box = page.locator("[data-testid=safe-zones] [data-zone=bottom]").bounding_box()
        left_box = page.locator("[data-testid=safe-zones] [data-zone=left]").bounding_box()
        right_box = page.locator("[data-testid=safe-zones] [data-zone=right]").bounding_box()
        rcol_box = page.locator("[data-testid=safe-zones] [data-zone=right-column]").bounding_box()
        assert all((top_box, bot_box, left_box, right_box, rcol_box))

        assert abs(top_box["height"] / mh - zones_union["top"]) < 0.01
        assert abs(bot_box["height"] / mh - zones_union["bottom"]) < 0.01
        assert abs(left_box["width"] / mw - zones_union["left"]) < 0.01
        assert abs(right_box["width"] / mw - zones_union["right"]) < 0.01
        assert abs(rcol_box["width"] / mw - zones_union["right_column"]["right"]) < 0.01
        rcol_top_frac = (rcol_box["y"] - monitor_box["y"]) / mh
        rcol_bot_frac = (monitor_box["y"] + mh - (rcol_box["y"] + rcol_box["height"])) / mh
        assert abs(rcol_top_frac - zones_union["right_column"]["from_top"]) < 0.01
        assert abs(rcol_bot_frac - zones_union["bottom"]) < 0.01

        # 2. Cadru împrumutat (borrowed: true) cu picture_start_t != start_t
        # și montaj fără ritm (tempo_bpm: null): WhyTable arată ora din picture_start_t și „–” la Bătăi,
        # iar cronologia în modul Clipul desenează secunde („… s”), nu bătăi („… b”).
        page.evaluate(r"""
        () => {
          window.__canvasTexts = [];
          const origFillText = CanvasRenderingContext2D.prototype.fillText;
          CanvasRenderingContext2D.prototype.fillText = function(text, x, y, maxW) {
            window.__canvasTexts.push(String(text));
            return origFillText.call(this, text, x, y, maxW);
          };
          const g = window.__grefier.getState();
          const baseClip = g.state.clips.find(c => c.edit_id) || g.state.clips[0];
          const baseEdit = g.state.edits[0];
          const newEdit = {
            ...baseEdit,
            id: 'edit-b7-norhythm',
            moment_id: baseClip.moment_id || baseEdit.moment_id,
            tempo_bpm: null,
            clip_start_t: 100.0,
            clip_end_t: 112.5,
            cuts: [
              {
                ...baseEdit.cuts[0],
                start_t: 100.0,
                end_t: 106.5,
                beats: 6.5,
                borrowed: false,
                reason: 'vorbire pe scenă',
              },
              {
                ...baseEdit.cuts[0],
                angle: 'crowd',
                start_t: 106.5,
                end_t: 112.5,
                beats: 6.0,
                borrowed: true,
                picture_start_t: 25.0,
                offset_s: 1.37,
                reason: 'public împrumutat din minutul 0',
              },
            ],
          };
          g.apply({ type: 'edit.created', seq: 99001, t: 120, data: newEdit });
          g.apply({
            type: 'clip.created',
            seq: 99002,
            t: 120,
            data: { ...baseClip, id: 'clip-b7-norhythm', edit_id: 'edit-b7-norhythm', status: 'ready', duration_s: 12.5 },
          });
        }
        """)
        page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 2", timeout=5000)

        # Verifică WhyTable: tempo_bpm: null -> Bătăi = „–” (nu „6,5” / „6”)
        rows = page.get_by_test_id("why-row")
        assert rows.nth(0).locator("td").nth(3).inner_text().strip() == "–"
        assert rows.nth(1).locator("td").nth(3).inner_text().strip() == "–"

        # Verifică borrowed badge folosește picture_start_t (25 s), NU start_t (106,5 s)
        expected_pic_clock = page.evaluate("""
        () => {
          const started = window.__grefier.getState().state.clock.started_at;
          const d = new Date(Date.parse(started) + 25 * 1000);
          return d.toLocaleTimeString('ro-RO', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
        }
        """)
        borrowed_text = page.get_by_test_id("borrowed").inner_text().strip()
        assert expected_pic_clock in borrowed_text, (borrowed_text, expected_pic_clock)

        # Comută cronologia pe Clipul și verifică etichetele din canvas („6,5 s”, „6,0 s”, fără „b”)
        page.evaluate("window.__canvasTexts = []")
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_timeout(250)
        texts = page.evaluate("window.__canvasTexts")
        assert any("6,5 s" in t for t in texts), texts
        assert any("6,0 s" in t for t in texts), texts
        assert not any(t.endswith(" b") for t in texts), texts

        browser.close()
    assert not errors, errors
