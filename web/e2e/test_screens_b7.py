"""B7 Verificarea pe ecran mare (1920 × 1080 și 1440 × 900) + aliniere contract 0.8.0 și zone rezervate.

Rulează capturi Playwright ale tuturor celor 4 spații la ambele rezoluții, verifică suprapunerile,
controalele tăiate, scroll-ul orizontal, font-size ≥ 13 px, „Aprobă” singurul buton galben plin,
zonele rezervate reale (union TikTok + Reels) pe MP4 real și contractul 0.8.0 (picture_start_t, tempo_bpm: null).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_program_b6 import _make_mp4
from test_timeline import _serve_file_with_ranges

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


def _rects_intersect(a: dict, b: dict, tol: float = 0.5) -> bool:
    return (
        a["x"] < b["x"] + b["width"] - tol
        and a["x"] + a["width"] > b["x"] + tol
        and a["y"] < b["y"] + b["height"] - tol
        and a["y"] + a["height"] > b["y"] + tol
    )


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

        # Aprobă este singurul buton galben plin (Seara)
        yellow = page.evaluate(SOLID_YELLOW_JS)
        assert len(yellow) == 1 and yellow[0]["testid"] == "approve", yellow

        # Etichetele de drepturi din Surse nu sunt trunchiate (la ambele rezoluții, inclusiv 1440×900)
        rights_trunc = page.evaluate(r"""
        () => [...document.querySelectorAll('[data-testid=source-rights]')].map(el => ({
          text: el.textContent.trim(),
          scrollWidth: el.scrollWidth,
          clientWidth: el.clientWidth,
        }))
        """)
        assert len(rights_trunc) == 3, rights_trunc
        for item in rights_trunc:
            assert item["scrollWidth"] <= item["clientWidth"] + 1, f"{width}x{height}: {item}"

        # În Fazele serii, motivul și „Fețe în prim-plan” sunt vizibile complet în cartonaș
        card_check = page.evaluate(r"""
        () => {
          const card = document.querySelector('[data-testid=moment-card]');
          const reason = document.querySelector('[data-testid=moment-card-reason]');
          const flags = document.querySelector('[data-testid=moment-card-flags]');
          if (!card || !reason || !flags) return { ok: false, reason: 'lipsesc elemente' };
          const cr = card.getBoundingClientRect();
          const rr = reason.getBoundingClientRect();
          const fr = flags.getBoundingClientRect();
          return {
            ok: rr.bottom <= cr.bottom + 1.5 && fr.bottom <= cr.bottom + 1.5 && flags.textContent.includes('Fețe în prim-plan'),
            cardBottom: cr.bottom,
            reasonBottom: rr.bottom,
            flagsBottom: fr.bottom,
            flagsText: flags.textContent.trim(),
          };
        }
        """)
        assert card_check["ok"], f"{width}x{height}: {card_check}"

        ov = page.evaluate(OVERLAP_JS)
        hl = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"montaj-{width}x{height}.png"))
        assert not ov["bad"], f"/montaj Seara {width}x{height}:\n" + "\n".join(ov["bad"])
        assert not hl["bad"], f"/montaj Seara health {width}x{height}:\n" + "\n".join(hl["bad"])

        # Comută cronologia pe modul Clipul
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_timeout(250)
        yellow_clip = page.evaluate(SOLID_YELLOW_JS)
        assert len(yellow_clip) == 1 and yellow_clip[0]["testid"] == "approve", yellow_clip
        ov_clip = page.evaluate(OVERLAP_JS)
        hl_clip = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"cronologie-clip-{width}x{height}.png"))
        assert not ov_clip["bad"], f"/montaj Clipul {width}x{height}:\n" + "\n".join(ov_clip["bad"])
        assert not hl_clip["bad"], f"/montaj Clipul health {width}x{height}:\n" + "\n".join(hl_clip["bad"])

        # 2. Celelalte 3 spații (/detectare, /subtitrari, /livrare): fără texte interne;
        #    /subtitrari (B9) are un singur buton galben plin („Aplică textele”), celelalte goale au zero.
        for route, slug in ROUTES[1:]:
            page.goto(app_url + route)
            page.wait_for_selector("main h1", timeout=10000)
            if route == "/subtitrari":
                page.wait_for_selector("[data-testid=subtitles-apply]", timeout=10000)
            page.wait_for_timeout(150)
            body_text = page.locator("body").inner_text()
            for forbidden in ("B8", "B9", "B10", "B11", "B4", "clip-000"):
                assert forbidden not in body_text, f"{route} conține text intern: {forbidden}"
            yellow_r = page.evaluate(SOLID_YELLOW_JS)
            if route == "/subtitrari":
                assert len(yellow_r) == 1 and yellow_r[0]["testid"] == "subtitles-apply", yellow_r
            else:
                assert yellow_r == [], f"{route} {width}x{height} are buton galben plin: {yellow_r}"
            ov_r = page.evaluate(OVERLAP_JS)
            hl_r = page.evaluate(SCREEN_HEALTH_JS)
            page.screenshot(path=str(SHOTS / f"{slug}-{width}x{height}.png"))
            assert not ov_r["bad"], f"{route} {width}x{height}:\n" + "\n".join(ov_r["bad"])
            assert not hl_r["bad"], f"{route} health {width}x{height}:\n" + "\n".join(hl_r["bad"])

        browser.close()
    assert not errors, errors


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_safe_zones_real_mp4_b7(app_url, tmp_path, width: int, height: int):  # noqa: F811
    """Verifică SafeZones pe MP4 real (ambele rezoluții): 4 margini, continuitatea coloanei TikTok,
    titlu lung fără intersecție cu zonele rezervate și ascunderea ghidajelor când lipsește video-ul."""
    pw = pytest.importorskip("playwright.sync_api")
    zones_union = json.loads(SAFE_ZONES_PATH.read_text())["union"]
    mp4 = _make_mp4(tmp_path, f"safe-zones-{width}x{height}.mp4", duration_s=4, color="#1e3a8a")
    srv, mp4_url = _serve_file_with_ranges(mp4)

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": width, "height": height})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(app_url + "/montaj")
            page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
            page.wait_for_timeout(1200)

            # 1. Când lipsește video-ul (fișierul nu e pe server), SafeZones sunt ascunse
            page.evaluate(r"""
            () => {
              const g = window.__grefier.getState();
              const baseClip = g.state.clips[0];
              g.apply({
                type: 'clip.created',
                seq: 98001,
                t: 120,
                data: { ...baseClip, id: 'clip-no-file', files: { clean: null, final: null, poster: null }, status: 'ready' },
              });
            }
            """)
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-no-file'",
                timeout=5000,
            )
            assert page.get_by_test_id("safe-zones").count() == 0

            # 2. Injectăm un clip cu MP4 real și un titlu foarte lung
            long_title = (
                "Un titlu foarte lung de concert care ar intra peste coloana TikTok "
                "dacă nu ar fi limitat în zona sigură reală a cadrului vertical"
            )
            page.evaluate(
                r"""
                ([url, title]) => {
                  const g = window.__grefier.getState();
                  const baseClip = g.state.clips.find(c => c.edit_id) || g.state.clips[0];
                  const baseMom = g.state.moments.find(m => m.id === baseClip.moment_id) || g.state.moments[0];
                  g.apply({
                    type: 'moment.updated',
                    seq: 98002,
                    t: 121,
                    data: { ...baseMom, top_text: title },
                  });
                  g.apply({
                    type: 'clip.created',
                    seq: 98003,
                    t: 121,
                    data: {
                      ...baseClip,
                      id: 'clip-real-mp4',
                      files: { ...baseClip.files, final: url, poster: null },
                      texts: { ...baseClip.texts, top_text: title },
                      status: 'ready',
                    },
                  });
                }
                """,
                [mp4_url, long_title],
            )
            page.wait_for_function(
                "(() => { const v = document.querySelector('[data-testid=program-video]'); return v && v.readyState >= 1; })()",
                timeout=10000,
            )
            assert page.get_by_test_id("safe-zones").is_visible()

            monitor_box = page.get_by_test_id("program-monitor").bounding_box()
            assert monitor_box and monitor_box["width"] > 0 and monitor_box["height"] > 0
            mw, mh = monitor_box["width"], monitor_box["height"]

            top_box = page.locator("[data-testid=safe-zones] [data-zone=top]").bounding_box()
            bot_box = page.locator("[data-testid=safe-zones] [data-zone=bottom]").bounding_box()
            left_box = page.locator("[data-testid=safe-zones] [data-zone=left]").bounding_box()
            right_box = page.locator("[data-testid=safe-zones] [data-zone=right]").bounding_box()
            rcol_box = page.locator("[data-testid=safe-zones] [data-zone=right-column]").bounding_box()
            assert all((top_box, bot_box, left_box, right_box, rcol_box))

            # Cele 4 margini
            assert abs(top_box["height"] / mh - zones_union["top"]) < 0.01
            assert abs(bot_box["height"] / mh - zones_union["bottom"]) < 0.01
            assert abs(left_box["width"] / mw - zones_union["left"]) < 0.01
            assert abs(right_box["width"] / mw - zones_union["right"]) < 0.01

            # Continuitatea coloanei TikTok: de la 43,75% (continuă exact sub zona dreapta sus) până la 65% (marginea zonei de jos), lățime 27,8%
            assert abs(rcol_box["width"] / mw - zones_union["right_column"]["right"]) < 0.01
            rcol_top_frac = (rcol_box["y"] - monitor_box["y"]) / mh
            rcol_end_frac = (rcol_box["y"] + rcol_box["height"] - monitor_box["y"]) / mh
            assert abs(rcol_top_frac - zones_union["right_column"]["from_top"]) < 0.01
            assert abs(rcol_end_frac - (1.0 - zones_union["bottom"])) < 0.01
            assert abs((right_box["y"] + right_box["height"]) - rcol_box["y"]) < 2.0
            assert abs((rcol_box["y"] + rcol_box["height"]) - bot_box["y"]) < 2.0

            # Titlul lung NU intersectează niciuna dintre cele 5 zone rezervate
            title_box = page.get_by_test_id("program-overlay-title").bounding_box()
            assert title_box and title_box["width"] > 0 and title_box["height"] > 0
            for name, zbox in (
                ("top", top_box),
                ("bottom", bot_box),
                ("left", left_box),
                ("right", right_box),
                ("right-column", rcol_box),
            ):
                assert not _rects_intersect(title_box, zbox), f"Titlul intersectează zona {name}: {title_box} vs {zbox}"

            # Debifarea „Zone rezervate” ascunde SafeZones
            page.get_by_label("Zone rezervate").uncheck()
            assert page.get_by_test_id("safe-zones").count() == 0

            browser.close()
    finally:
        srv.shutdown()
    assert not errors, errors


def test_contract_080_no_rhythm_b7(app_url):  # noqa: F811
    """Verifică picture_start_t pe cadre împrumutate și montaj fără ritm (tempo_bpm: null):
    WhyTable (Măsura = –, Bătăi = –), Cronologie (Timp, fără BPM/măsuri, blocuri în secunde, tooltip fără bătăi)."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
        page.wait_for_timeout(1800)  # așteaptă sfârșitul reluării exemplului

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

        # Verifică WhyTable: tempo_bpm: null -> Măsura = „–” și Bătăi = „–”
        rows = page.get_by_test_id("why-row")
        assert rows.nth(0).locator("td").nth(1).inner_text().strip() == "–"
        assert rows.nth(1).locator("td").nth(1).inner_text().strip() == "–"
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

        # Comută cronologia pe Clipul: fără BPM, fără linii de măsură, blocuri în secunde, tooltip cu secunde (nu bătăi)
        page.evaluate("window.__canvasTexts = []")
        page.get_by_test_id("timeline-mode-clip").click()
        page.wait_for_timeout(250)

        tracks_text = page.get_by_test_id("timeline-tracks").inner_text()
        assert "BPM" not in tracks_text, tracks_text
        assert "Timp" in tracks_text, tracks_text

        tl_state = page.evaluate("window.__timeline.getState()")
        assert tl_state["rulerBars"] == [], tl_state["rulerBars"]

        texts = page.evaluate("window.__canvasTexts")
        assert any("6,5 s" in t for t in texts), texts
        assert any("6,0 s" in t for t in texts), texts
        assert not any(t.endswith(" b") for t in texts), texts
        assert not any("măsura" in t for t in texts), texts

        # Hover pe primul cadru din cronologie → tooltip cu „6,5 s”, fără „bătăi”
        cut_hit = next(h for h in tl_state["hits"] if h["kind"] == "cut")
        canvas_box = page.get_by_test_id("timeline-canvas").bounding_box()
        assert canvas_box
        hx = canvas_box["x"] + (cut_hit["x0"] + cut_hit["x1"]) / 2
        hy = canvas_box["y"] + (cut_hit["y0"] + cut_hit["y1"]) / 2
        page.mouse.move(hx, hy)
        page.wait_for_selector("[data-testid=timeline-hover]", timeout=5000)
        hover_text = page.get_by_test_id("timeline-hover").inner_text().strip()
        assert "6,5 s" in hover_text, hover_text
        assert "bătăi" not in hover_text, hover_text

        browser.close()
    assert not errors, errors
