"""B9 Spațiul Subtitrări: lista textelor clipului + subtitrări pe timp + comparare Label vs UGC.

Verifică:
1. Layout curat la 1920×1080 și 1440×900: clipul, textele (top_text, name_band, post_text),
   lista de subtitrări cu timpii lor, ambele stiluri (Label și UGC) side-by-side, SafeZones vizibile,
   niciun text suprapus nu intră în zonele rezervate, OVERLAP_JS + SCREEN_HEALTH_JS curate,
   font ≥ 13 px și un singur buton galben plin („Aplică textele”).
2. Editare pe loc a unui cuvânt (top_text + replică cu timp, inclusiv diacritice ș ț ă î â):
   actualizare instant pe ambele cadre, aplicare în mod exemplu și în mod live (POST /api/clips/<id>/texts:
   200 + clip.updated, 404 fallback A10, 409 eroare).
3. Comutare stil (Label ↔ UGC via POST /api/clips/<id>/style, 200 și 404 fallback), redare sincronizată
   pe MP4 local generat cu ffmpeg, salt la o replică din listă și colțul organizer_preview.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_program_b6 import _make_mp4
from test_screens_b7 import RESOLUTIONS, SCREEN_HEALTH_JS, SOLID_YELLOW_JS, _rects_intersect
from test_timeline import _serve_file_with_ranges

ROOT = Path(__file__).resolve().parents[2]
SAFE_ZONES_PATH = ROOT / "profiles" / "zones" / "safe-zones.json"


def _assert_texts_inside_safe_zones(page, variant: str) -> None:
    """Verifică faptul că niciun text suprapus pe cadrul 9:16 nu intersectează cele 5 zone rezervate."""
    zones_union = json.loads(SAFE_ZONES_PATH.read_text())["union"]
    frame_box = page.get_by_test_id(f"preview-frame-{variant}").bounding_box()
    assert frame_box and frame_box["width"] > 0 and frame_box["height"] > 0
    fw, fh = frame_box["width"], frame_box["height"]

    sz = page.get_by_test_id(f"safe-zones-{variant}")
    assert sz.is_visible()
    zone_boxes = {
        name: sz.locator(f"[data-zone={name}]").bounding_box()
        for name in ("top", "bottom", "left", "right", "right-column")
    }
    assert all(zone_boxes.values()), zone_boxes
    assert abs(zone_boxes["top"]["height"] / fh - zones_union["top"]) < 0.015
    assert abs(zone_boxes["bottom"]["height"] / fh - zones_union["bottom"]) < 0.015
    assert abs(zone_boxes["left"]["width"] / fw - zones_union["left"]) < 0.015
    assert abs(zone_boxes["right-column"]["width"] / fw - zones_union["right_column"]["right"]) < 0.015

    for tid in (
        f"preview-top-text-{variant}",
        f"preview-name-band-{variant}",
        f"preview-subtitle-{variant}",
        f"preview-ai-mark-{variant}",
        f"preview-watermark-{variant}",
    ):
        loc = page.get_by_test_id(tid)
        if loc.count() == 0:
            continue
        box = loc.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0, tid
        for zname, zbox in zone_boxes.items():
            assert not _rects_intersect(box, zbox), (
                f"{tid} intersectează zona {zname}: {box} vs {zbox}"
            )


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_subtitrari_layout_and_safe_zones_b9(app_url, width: int, height: int):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    SHOTS.mkdir(parents=True, exist_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(app_url + "/subtitrari")
        page.wait_for_selector("[data-testid=page-subtitrari]", timeout=15000)
        page.wait_for_function(
            "document.querySelectorAll('[data-testid=clip-selector] option').length === 3",
            timeout=20000,
        )
        page.wait_for_timeout(300)

        # Injectăm subtitrări realiste + bandă cu numele pe clipul activ ca să verificăm toate straturile și captura
        page.evaluate(r"""
        () => {
          const g = window.__grefier.getState();
          const curId = g.selectedClipId || g.state.clips[1]?.id || g.state.clips[0]?.id;
          const base = g.state.clips.find(c => c.id === curId) || g.state.clips[0];
          g.apply({
            type: 'clip.updated',
            seq: 99100,
            t: 140,
            data: {
              ...base,
              texts: {
                ...base.texts,
                top_text: 'Când a picat drop-ul în sală',
                name_band: 'Subcarpați · Scena Mare',
                post_text: 'Drop-ul serii. Montat automat cu AI.',
              },
              subtitles: [
                { id: 'cue-1', start_s: 0.0, end_s: 3.4, text: 'Ce faceți, București? Ridicați mâinile!' },
                { id: 'cue-2', start_s: 4.2, end_s: 7.5, text: 'Acum vine refrenul cel mare!' },
              ],
            },
          });
          g.selectClip(base.id);
        }
        """)
        # Forțăm resincronizarea draftului schimbând scurt sau verificând că există câmpurile
        page.wait_for_timeout(200)
        # Re-selectăm alt clip apoi înapoi ca draftul să încarce noile câmpuri ale clipului
        page.evaluate(r"""
        () => {
          const g = window.__grefier.getState();
          const clips = g.state.clips;
          const curId = g.selectedClipId || clips[0].id;
          const other = clips.find(c => c.id !== curId);
          if (other) g.selectClip(other.id);
          setTimeout(() => g.selectClip(curId), 20);
        }
        """)
        page.wait_for_function(
            "document.querySelectorAll('[data-testid=subtitle-row]').length === 2",
            timeout=5000,
        )
        page.wait_for_timeout(150)

        # Verifică textele și subtitrările afișate
        assert page.get_by_test_id("input-top-text").input_value() == "Când a picat drop-ul în sală"
        assert page.get_by_test_id("input-name-band").input_value() == "Subcarpați · Scena Mare"
        assert "Montat automat cu AI" in page.get_by_test_id("input-post-text").input_value()
        assert "00:04,2 – 00:07,5" in page.get_by_test_id("subtitles-list").inner_text()

        # Ambele cadre 9:16 (Label și UGC) sunt vizibile alături, cu SafeZones și niciun text în zonele rezervate
        label_box = page.get_by_test_id("preview-frame-label").bounding_box()
        ugc_box = page.get_by_test_id("preview-frame-ugc").bounding_box()
        assert label_box and ugc_box
        assert ugc_box["x"] > label_box["x"] + label_box["width"] - 2, (label_box, ugc_box)
        assert abs(label_box["width"] / label_box["height"] - 9 / 16) < 0.03
        assert abs(ugc_box["width"] / ugc_box["height"] - 9 / 16) < 0.03

        _assert_texts_inside_safe_zones(page, "label")
        _assert_texts_inside_safe_zones(page, "ugc")

        # Un singur buton galben plin pe ecran = Aplică textele
        yellow = page.evaluate(SOLID_YELLOW_JS)
        assert len(yellow) == 1 and yellow[0]["testid"] == "subtitles-apply", yellow

        # Zero texte interne
        body_text = page.locator("body").inner_text()
        for forbidden in ("B8", "B9", "B10", "B11", "clip-000"):
            assert forbidden not in body_text, f"Text intern pe ecran: {forbidden}"

        # Zero suprapuneri, zero tăieri, zero scroll orizontal, font ≥ 13px
        ov = page.evaluate(OVERLAP_JS)
        hl = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"subtitrari-{width}x{height}.png"))
        assert not ov["bad"], f"/subtitrari {width}x{height}:\n" + "\n".join(ov["bad"])
        assert not hl["bad"], f"/subtitrari health {width}x{height}:\n" + "\n".join(hl["bad"])

        # Comutare Scară telefon ↔ Scară ecran + avertisment > 60 caractere
        page.get_by_test_id("scale-phone").click()
        assert page.get_by_test_id("preview-frame-label").get_attribute("data-scale") == "phone"
        _assert_texts_inside_safe_zones(page, "label")
        _assert_texts_inside_safe_zones(page, "ugc")
        page.get_by_test_id("scale-screen").click()
        assert page.get_by_test_id("preview-frame-label").get_attribute("data-scale") == "screen"

        page.get_by_test_id("input-top-text").fill("A" * 65)
        assert page.get_by_test_id("top-text-warning").is_visible()

        browser.close()
    assert not errors, errors


def test_subtitrari_edit_and_apply_b9(app_url):  # noqa: F811
    """Verifică editarea pe loc (cu diacritice ș ț ă î â), actualizarea instantă pe ambele stiluri
    și aplicarea în mod exemplu + live (200, 404 fallback, 409 eroare)."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(app_url + "/subtitrari")
        page.wait_for_function(
            "document.querySelectorAll('[data-testid=clip-selector] option').length === 3",
            timeout=20000,
        )
        page.wait_for_timeout(1200)

        # Inițial „Aplică textele” e dezactivat (fără modificări nesalvate)
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        # Adăugăm o replică (în fixtures clipul nu are speech în interval → stare goală + buton Adaugă replică)
        page.get_by_test_id("add-cue").click()
        assert page.get_by_test_id("subtitle-row").count() == 1

        # Edităm textul de sus și replica cu diacritice românești (ș ț ă î â)
        new_top = "Și toți cântă împreună fără oprire"
        new_cue = "Mulțumim din suflet, țară întreagă!"
        page.get_by_test_id("input-top-text").fill(new_top)
        page.get_by_test_id("cue-text").first.fill(new_cue)

        # Previzualizarea ambelor stiluri se actualizează instant (UGC afișează uppercase)
        assert page.get_by_test_id("preview-top-text-label").inner_text().strip() == new_top
        assert page.get_by_test_id("preview-top-text-ugc").inner_text().strip().lower() == new_top.lower()
        assert "Mulțumim" in page.get_by_test_id("preview-subtitle-label").inner_text()
        assert "mulțumim" in page.get_by_test_id("preview-subtitle-ugc").inner_text().lower()

        # 1. Mod exemplu: Aplică textele actualizează clipul local imediat
        assert not page.get_by_test_id("subtitles-apply").is_disabled()
        page.get_by_test_id("subtitles-apply").click()
        page.wait_for_selector("[data-testid=subtitles-note]", timeout=5000)
        assert "Mod exemplu" in page.get_by_test_id("subtitles-note").inner_text()
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        # 2. Trecem în mod live și testăm POST /api/clips/<id>/texts: 200, 404 fallback, 409 eroare
        page.evaluate(r"""
        () => {
          const g = window.__grefier.getState();
          g.apply({ type: 'clock', seq: 99200, t: 150, data: { ...g.state.clock, mode: 'live' } });
        }
        """)

        posted_payloads: list[dict] = []
        mode = {"status": 200}

        def handle_texts(route):
            body = json.loads(route.request.post_data or "{}")
            posted_payloads.append(body)
            if mode["status"] == 200:
                clip_id = route.request.url.split("/api/clips/")[1].split("/texts")[0]
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "id": clip_id,
                        "moment_id": "mom-0001",
                        "edit_id": "edit-0001",
                        "source_id": None,
                        "start_t": None,
                        "end_t": None,
                        "profile_id": "label",
                        "style_id": body["style_id"],
                        "files": {"clean": None, "final": None, "poster": None},
                        "status": "ready",
                        "rights": "own",
                        "texts": {
                            "top_text": body["top_text"],
                            "name_band": body["name_band"],
                            "post_text": body["post_text"],
                        },
                        "subtitles": body["subtitles"],
                        "duration_s": 30.0,
                        "width": 1080,
                        "height": 1920,
                        "timings_s": {},
                        "created_at": "2026-12-12T21:32:11+02:00",
                    }),
                )
            elif mode["status"] == 404:
                route.fulfill(
                    status=404,
                    content_type="application/json",
                    body=json.dumps({"error": {"code": "not_found", "message": "Rută inexistentă"}}),
                )
            else:
                route.fulfill(
                    status=409,
                    content_type="application/json",
                    body=json.dumps({"error": {"code": "render_busy", "message": "Se randează deja alt clip"}}),
                )

        page.route("**/api/clips/*/texts", handle_texts)

        # 2a. 200 OK
        page.get_by_test_id("input-top-text").fill("Corectat pe server cu ș și ț")
        page.get_by_test_id("subtitles-apply").click()
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('aplicate')",
            timeout=5000,
        )
        assert len(posted_payloads) == 1
        assert posted_payloads[0]["top_text"] == "Corectat pe server cu ș și ț"
        assert posted_payloads[0]["subtitles"][0]["text"] == new_cue

        # 2b. 404 fallback (până la A10)
        mode["status"] = 404
        page.get_by_test_id("input-top-text").fill("Fallback local A10")
        page.get_by_test_id("subtitles-apply").click()
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('local')",
            timeout=5000,
        )
        assert len(posted_payloads) == 2

        # 2c. 409 eroare (păstrează draftul, arată mesajul serverului)
        mode["status"] = 409
        page.get_by_test_id("input-top-text").fill("Conflict randare")
        page.get_by_test_id("subtitles-apply").click()
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('Se randează deja alt clip')",
            timeout=5000,
        )
        assert page.get_by_test_id("input-top-text").input_value() == "Conflict randare"
        assert not page.get_by_test_id("subtitles-apply").is_disabled()

        browser.close()
    assert not errors, errors


def test_subtitrari_style_switch_and_sync_video_b9(app_url, tmp_path):  # noqa: F811
    """Verifică comutarea Label ↔ UGC (POST /api/clips/<id>/style, 200 și 404 fallback),
    sincronizarea reală a redării între ambele cadre 9:16 pe MP4 generat cu ffmpeg,
    saltul la o replică din listă și colțul organizer_preview."""
    pw = pytest.importorskip("playwright.sync_api")
    mp4 = _make_mp4(tmp_path, "subtitrari-sync.mp4", duration_s=8, color="#1f2937")
    srv, mp4_url = _serve_file_with_ranges(mp4)

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            page.goto(app_url + "/subtitrari")
            page.wait_for_function(
                "document.querySelectorAll('[data-testid=clip-selector] option').length === 3",
                timeout=20000,
            )
            page.wait_for_timeout(1200)

            # Injectăm mod live + clip organizer_preview cu MP4 real și 2 replici
            page.evaluate(
                r"""
                ([url]) => {
                  const g = window.__grefier.getState();
                  g.apply({ type: 'clock', seq: 99300, t: 160, data: { ...g.state.clock, mode: 'live' } });
                  const base = g.state.clips[0];
                  g.apply({
                    type: 'clip.created',
                    seq: 99301,
                    t: 160,
                    data: {
                      ...base,
                      id: 'clip-sync-mp4',
                      style_id: 'label',
                      rights: 'organizer_preview',
                      duration_s: 8.0,
                      files: { clean: url, final: url, poster: null },
                      texts: {
                        top_text: 'Refrenul de final',
                        name_band: 'Formația Live',
                        post_text: 'Momentul serii. Montat automat cu AI.',
                      },
                      subtitles: [
                        { id: 'c1', start_s: 0.5, end_s: 3.0, text: 'Prima replică din clip' },
                        { id: 'c2', start_s: 4.5, end_s: 7.2, text: 'A doua replică după refren' },
                      ],
                      status: 'ready',
                    },
                  });
                }
                """,
                [mp4_url],
            )
            page.wait_for_function(
                "(() => { const v1 = document.querySelector('[data-testid=preview-video-label]'); const v2 = document.querySelector('[data-testid=preview-video-ugc]'); return v1 && v2 && v1.readyState >= 1 && v2.readyState >= 1; })()",
                timeout=10000,
            )

            # Pe organizer_preview ambele previzualizări afișează colțul „folosit doar la HACKSTAGE” și nodownload
            assert page.get_by_test_id("preview-watermark-label").is_visible()
            assert page.get_by_test_id("preview-watermark-ugc").is_visible()
            assert "nodownload" in (page.get_by_test_id("preview-video-label").get_attribute("controlsList") or "")
            assert "nodownload" in (page.get_by_test_id("preview-video-ugc").get_attribute("controlsList") or "")

            # Salt la a doua replică (4,5 s): ambele <video> sar exact la ~4,5 s și replica devine activă
            page.get_by_test_id("cue-jump").nth(1).click()
            page.wait_for_function(
                "(() => { const v1 = document.querySelector('[data-testid=preview-video-label]'); const v2 = document.querySelector('[data-testid=preview-video-ugc]'); return Math.abs(v1.currentTime - 4.5) < 0.25 && Math.abs(v2.currentTime - 4.5) < 0.25; })()",
                timeout=5000,
            )
            assert page.get_by_test_id("subtitle-row").nth(1).get_attribute("data-active") == "true"
            assert "A doua" in page.get_by_test_id("preview-subtitle-label").inner_text()
            assert "a doua" in page.get_by_test_id("preview-subtitle-ugc").inner_text().lower()

            # Redare sincronizată: ambele video-uri avansează sincron
            page.get_by_test_id("sync-play-toggle").click()
            page.wait_for_timeout(900)
            times = page.evaluate(r"""
            () => {
              const v1 = document.querySelector('[data-testid=preview-video-label]');
              const v2 = document.querySelector('[data-testid=preview-video-ugc]');
              return { t1: v1.currentTime, t2: v2.currentTime, p1: v1.paused, p2: v2.paused };
            }
            """)
            assert not times["p1"] and not times["p2"], times
            assert times["t1"] > 4.7 and times["t2"] > 4.7, times
            assert abs(times["t1"] - times["t2"]) < 0.35, times
            page.get_by_test_id("sync-play-toggle").click()

            # Comutare stil Label → UGC (200) și UGC → Label (404 fallback)
            style_calls: list[dict] = []
            style_status = {"code": 200}

            def handle_style(route):
                body = json.loads(route.request.post_data or "{}")
                style_calls.append(body)
                if style_status["code"] == 200:
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))
                else:
                    route.fulfill(
                        status=404,
                        content_type="application/json",
                        body=json.dumps({"error": {"code": "not_found", "message": "Lipsește"}}),
                    )

            page.route("**/api/clips/*/style", handle_style)

            page.get_by_test_id("choose-style-ugc").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-clip-style]')?.textContent?.includes('UGC')",
                timeout=5000,
            )
            assert style_calls == [{"style_id": "ugc"}]
            assert page.get_by_test_id("active-style-badge-ugc").is_visible()

            style_status["code"] = 404
            page.get_by_test_id("choose-style-label").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-clip-style]')?.textContent?.includes('Label')",
                timeout=5000,
            )
            assert style_calls == [{"style_id": "ugc"}, {"style_id": "label"}]
            assert "serverul nu aplică încă" in page.get_by_test_id("subtitles-note").inner_text().lower()

            browser.close()
    finally:
        srv.shutdown()
    assert not errors, errors
