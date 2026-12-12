"""B9 Spațiul Subtitrări: textele clipului, subtitrările pe timp, Label și UGC alături.

Verifică (după recenzia Astra B9):
1. Regulile timpilor (`web/src/lib/subtitles.ts`, importat direct prin Vite): replici în clip după
   rotunjire, intervale de vorbire strict în clip, fără suprapuneri și fără text inventat din jurnal,
   loc liber pentru „Adaugă o replică”, probleme semnalate înainte de aplicare.
2. Layout la 1920×1080 și 1440×900; geometria reală a textelor lungi (titlu de trei rânduri, bandă,
   cuvânt lung, marcajul organizatorului) în ambele stiluri și la ambele scări: fiecare element există,
   nu intră în zonele rezervate, nu se suprapune cu altul și nu iese din cadru. Un titlu prea lung
   blochează aplicarea.
3. WebSocket: `clip.updated` reîncarcă direct câmpurile neatinse, păstrează editările locale, semnalează
   conflictul; un clip nou nu mută selecția cât există editări; editările rămân pe clip la schimbarea lui.
4. Aplicarea în mod live: răspuns întârziat, dublu-clic (un singur POST), comenzi blocate cât e o cerere
   în curs, `202` înseamnă „se randează”, succes doar la `clip.updated` cu textele trimise;
   `404 not_found` = clip inexistent, `404` fără corp și `405` = doar local, `422` = mesajul serverului;
   schimbarea serii în timpul cererii nu lasă urme.
5. Redarea comună pe MP4 real: nicio replică înainte de timpul ei, măsurare repetată a decalajului,
   decalaj provocat și recuperat, pauză, reluare, final comun, sursă schimbată; stilul cu `202` +
   `clip.updated` și `404` fără corp.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_program_b6 import _make_mp4
from test_screens_b7 import RESOLUTIONS, SCREEN_HEALTH_JS, SOLID_YELLOW_JS
from test_timeline import _serve_file_with_ranges

ROOT = Path(__file__).resolve().parents[2]
SAFE_ZONES_PATH = ROOT / "profiles" / "zones" / "safe-zones.json"

TEXT_IDS = ("top-text", "name-band", "subtitle", "ai-mark", "watermark")


def _rects_intersect(a: dict, b: dict, tol: float = 0.5) -> bool:
    return (
        a["x"] < b["x"] + b["width"] - tol
        and a["x"] + a["width"] > b["x"] + tol
        and a["y"] < b["y"] + b["height"] - tol
        and a["y"] + a["height"] > b["y"] + tol
    )


def _open(page, app_url):  # noqa: F811
    page.goto(app_url + "/subtitrari")
    page.wait_for_selector("[data-testid=page-subtitrari]", timeout=15000)
    page.wait_for_function(
        "document.querySelectorAll('[data-testid=clip-selector] option').length === 3",
        timeout=20000,
    )
    # Ultimul eveniment din exemplu este figures.updated.
    page.wait_for_function("window.__greffier.getState().state?.figures.sources === 3", timeout=15000)


def _update_current(page, overrides: dict, seq: int, kind: str = "clip.updated") -> str:
    """Trimite un eveniment pentru clipul selectat, cu câmpurile date; întoarce id-ul clipului."""
    return page.evaluate(
        r"""
        ([over, seq, kind]) => {
          const g = window.__greffier.getState();
          const curId = g.selectedClipId || g.state.clips[g.state.clips.length - 1].id;
          const base = g.state.clips.find(c => c.id === curId);
          if (!g.selectedClipId) g.selectClip(curId);
          const data = { ...base, ...over, texts: { ...base.texts, ...(over.texts || {}) } };
          g.apply({ type: kind, seq, t: 140, data });
          return data.id;
        }
        """,
        [overrides, seq, kind],
    )


def _go_live(page, seq: int) -> None:
    page.evaluate(
        """(seq) => { const g = window.__greffier.getState();
        g.apply({ type: 'clock', seq, t: 150, data: { ...g.state.clock, mode: 'live' } }); }""",
        seq,
    )


def _note(page) -> str:
    loc = page.get_by_test_id("subtitles-note")
    return loc.inner_text() if loc.count() else ""


def _assert_texts_geometry(page, variant: str, expected: tuple[str, ...]) -> None:
    """Fiecare text așteptat există, stă în cadru, nu intră în zonele rezervate și nu atinge alt text."""
    zones_union = json.loads(SAFE_ZONES_PATH.read_text())["union"]
    frame = page.get_by_test_id(f"preview-frame-{variant}").bounding_box()
    assert frame and frame["width"] > 0 and frame["height"] > 0
    fw, fh = frame["width"], frame["height"]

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

    boxes = {}
    for name in TEXT_IDS:
        loc = page.get_by_test_id(f"preview-{name}-{variant}")
        if name not in expected:
            assert loc.count() == 0, f"{name} nu trebuia afișat în {variant}"
            continue
        assert loc.count() == 1, f"lipsește preview-{name}-{variant}"
        box = loc.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0, name
        # în cadru
        assert box["x"] >= frame["x"] - 0.5 and box["y"] >= frame["y"] - 0.5, (name, box, frame)
        assert box["x"] + box["width"] <= frame["x"] + fw + 0.5, (name, box, frame)
        assert box["y"] + box["height"] <= frame["y"] + fh + 0.5, (name, box, frame)
        for zname, zbox in zone_boxes.items():
            assert not _rects_intersect(box, zbox), f"{name}/{variant} intră în zona {zname}: {box} vs {zbox}"
        boxes[name] = box
    names = list(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert not _rects_intersect(boxes[a], boxes[b]), f"{a} peste {b} în {variant}: {boxes[a]} {boxes[b]}"


# ---------------------------------------------------------------------------
# 1. Regulile timpilor (puncte 3, 6, 7, 8)
# ---------------------------------------------------------------------------

def test_subtitles_timing_rules_b9(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page()
        page.goto(app_url + "/subtitrari")
        page.wait_for_selector("[data-testid=page-subtitrari]", timeout=15000)
        r = page.evaluate(r"""
        async () => {
          const m = await import('/src/lib/subtitles.ts');
          const clip = { id: 'c', duration_s: 10, start_t: 10, end_t: 20, subtitles: null,
                         texts: { top_text: '', name_band: '', post_text: '' }, style_id: 'plain' };
          const journal = [9.6, 11, 11.2, 15.5, 20.4].map((t, i) => ({
            seq: i + 1, t, kind: 'speech', text: `${Math.floor(t)}s Se vorbește (fără muzică).` }));
          return {
            edge: m.cuesForApi([{ id: 'a', start_s: 9.94, end_s: 10.0, text: 'x' }], 10),
            startAt10: m.cuesForApi([{ id: 'b', start_s: 10, end_s: 10.2, text: 'y' }], 10),
            odd: m.cuesForApi([{ id: 'c', start_s: 3, end_s: 9.97, text: 'z' }], 9.97),
            derivedNoSubs: m.deriveClipSubtitles(clip),
            intervals: m.speechIntervals(clip, null, journal),
            slotFull: m.findFreeSlot([{ id: '1', start_s: 0, end_s: 4, text: 'a' },
                                      { id: '2', start_s: 4, end_s: 9.8, text: 'b' }], 10, 9.9),
            slotFallback: m.findFreeSlot([{ id: '1', start_s: 0, end_s: 3, text: 'a' },
                                          { id: '2', start_s: 7, end_s: 10, text: 'b' }], 10, 9.5),
            slotEnd: m.findFreeSlot([{ id: '1', start_s: 0, end_s: 3, text: 'a' }], 10, 9.8),
            issues: m.cueIssues([{ id: '1', start_s: 2, end_s: 5, text: 'a' },
                                 { id: '2', start_s: 1, end_s: 2.5, text: ' ' }], 10).map(i => i.text),
            sorted: m.cuesForApi([{ id: 'z', start_s: 5, end_s: 6, text: 'b' },
                                  { id: 'y', start_s: 1, end_s: 2, text: 'a' }], 10).map(c => c.id),
            active0: m.activeCueAt([{ id: '1', start_s: 15, end_s: 18, text: 'a' }], 0),
            activeEnd: m.activeCueAt([{ id: '1', start_s: 1, end_s: 2, text: 'a' },
                                      { id: '2', start_s: 2, end_s: 3, text: 'b' }], 2)?.id,
            style: [m.styleVariantOf('plain'), m.styleVariantOf('label'), m.styleVariantOf('ugc-v1')],
          };
        }
        """)
        browser.close()

    # 6: nicio replică după capătul clipului, nici după rotunjire
    for cue in r["edge"] + r["startAt10"]:
        assert cue["end_s"] <= 10 and cue["start_s"] <= 9.5 and cue["end_s"] - cue["start_s"] >= 0.5 - 1e-9, cue
    assert r["odd"][0]["end_s"] <= 9.97, r["odd"]
    # 3: fără clip.subtitles nu se inventează replici din jurnal
    assert r["derivedNoSubs"] == []
    # 7: intervale strict în [10, 20), unite (11 și 11,2), fără suprapuneri, fără text
    assert r["intervals"] == [{"start_s": 1.0, "end_s": 4.2}, {"start_s": 5.5, "end_s": 8.5}], r["intervals"]
    # 8: niciun loc liber -> null; altfel primul gol liber, nu ultima secundă
    assert r["slotFull"] is None
    assert r["slotFallback"] == {"start_s": 3.0, "end_s": 5.5}, r["slotFallback"]
    assert r["slotEnd"] == {"start_s": 3.0, "end_s": 5.5}, r["slotEnd"]
    assert "Replica 1 e goală." in r["issues"] and "Replicile 1 și 2 se suprapun." in r["issues"], r["issues"]
    assert r["sorted"] == ["y", "z"]
    # 15: nicio replică afișată înainte de timpul ei; capătul final exclus
    assert r["active0"] is None
    assert r["activeEnd"] == "2"
    assert r["style"] == [None, "label", "ugc"]


# ---------------------------------------------------------------------------
# 2. Layout și geometria textelor (puncte 9, 17)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_subtitrari_layout_and_safe_zones_b9(app_url, width: int, height: int):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    SHOTS.mkdir(parents=True, exist_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        _open(page, app_url)

        # clip.updated fără editări locale: câmpurile se reîncarcă direct, fără schimbarea clipului
        _update_current(page, {
            "style_id": "label",
            "texts": {
                "top_text": "Când a picat drop-ul în sală",
                "name_band": "Subcarpați · Scena Mare",
                "post_text": "Drop-ul serii. Montat automat cu AI.",
            },
            "subtitles": [
                {"id": "cue-1", "start_s": 0.0, "end_s": 3.4, "text": "Ce faceți, București? Ridicați mâinile!"},
                {"id": "cue-2", "start_s": 4.2, "end_s": 7.5, "text": "Acum vine refrenul cel mare!"},
            ],
        }, 99100)
        page.wait_for_function(
            "document.querySelectorAll('[data-testid=subtitle-row]').length === 2", timeout=5000,
        )
        assert page.get_by_test_id("input-top-text").input_value() == "Când a picat drop-ul în sală"
        assert page.get_by_test_id("input-name-band").input_value() == "Subcarpați · Scena Mare"
        assert "Montat automat cu AI" in page.get_by_test_id("input-post-text").input_value()
        assert "00:04,2 – 00:07,5" in page.get_by_test_id("subtitles-list").inner_text()
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        label_box = page.get_by_test_id("preview-frame-label").bounding_box()
        ugc_box = page.get_by_test_id("preview-frame-ugc").bounding_box()
        assert label_box and ugc_box
        assert ugc_box["x"] > label_box["x"] + label_box["width"] - 2, (label_box, ugc_box)
        assert abs(label_box["width"] / label_box["height"] - 9 / 16) < 0.03
        assert abs(ugc_box["width"] / ugc_box["height"] - 9 / 16) < 0.03

        normal = ("top-text", "name-band", "subtitle", "ai-mark")
        _assert_texts_geometry(page, "label", normal)
        _assert_texts_geometry(page, "ugc", normal)

        yellow = page.evaluate(SOLID_YELLOW_JS)
        assert len(yellow) == 1 and yellow[0]["testid"] == "subtitles-apply", yellow

        body_text = page.locator("body").inner_text()
        for forbidden in ("B8", "B9", "B10", "B11", "clip-000", "—", "testare", "sincronizat"):
            assert forbidden not in body_text, f"Text intern pe ecran: {forbidden}"

        ov = page.evaluate(OVERLAP_JS)
        hl = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / f"subtitrari-{width}x{height}.png"))
        assert not ov["bad"], f"/subtitrari {width}x{height}:\n" + "\n".join(ov["bad"])
        assert not hl["bad"], f"/subtitrari health {width}x{height}:\n" + "\n".join(hl["bad"])

        # Texte lungi + marcajul organizatorului, în ambele stiluri și la ambele scări
        _update_current(page, {
            "rights": "organizer_preview",
            "texts": {
                "top_text": "Toată sala a cântat refrenul cu trupa, de la primul rând",
                "name_band": "Orchestra Română de Tineret · Scena Mare",
            },
            "subtitles": [
                {"id": "cue-1", "start_s": 0.0, "end_s": 3.4, "text": "Mulțumim, București! Extraordinar!"},
                {"id": "cue-2", "start_s": 4.2, "end_s": 7.5, "text": "Acum vine refrenul cel mare!"},
            ],
        }, 99101)
        page.wait_for_function(
            "document.querySelector('[data-testid=input-top-text]').value.startsWith('Toată sala')", timeout=5000,
        )
        page.wait_for_timeout(200)
        long_all = normal + ("watermark",)
        for scale in ("screen", "phone"):
            page.get_by_test_id(f"scale-{scale}").click()
            page.wait_for_timeout(250)
            assert page.get_by_test_id("preview-frame-label").get_attribute("data-scale") == scale
            assert page.get_by_test_id("preview-fit-warning").count() == 0, (
                scale, page.get_by_test_id("preview-fit-warning").inner_text())
            _assert_texts_geometry(page, "label", long_all)
            _assert_texts_geometry(page, "ugc", long_all)
            ov = page.evaluate(OVERLAP_JS)
            assert not ov["bad"], f"texte lungi {scale} {width}x{height}:\n" + "\n".join(ov["bad"])
            hl = page.evaluate(SCREEN_HEALTH_JS)
            assert not hl["bad"], f"texte lungi {scale} {width}x{height}:\n" + "\n".join(hl["bad"])

        # Cuvânt prea lung pentru un rând la scara telefon: avertisment, aplicarea blocată
        page.get_by_test_id("cue-text").first.fill("Neconstituționalitatea întâmplărilor")
        page.wait_for_selector("[data-testid=preview-fit-warning]", timeout=3000)
        assert "prea lung" in page.get_by_test_id("preview-fit-warning").inner_text()
        assert page.get_by_test_id("subtitles-apply").is_disabled()
        page.get_by_test_id("cue-text").first.fill("Mulțumim, București!")
        page.wait_for_function("!document.querySelector('[data-testid=preview-fit-warning]')", timeout=3000)
        assert not page.get_by_test_id("subtitles-apply").is_disabled()

        # Titlu mult prea lung: avertisment, aplicarea blocată
        page.get_by_test_id("input-top-text").fill("Un titlu mult prea lung pentru clip " * 6)
        page.wait_for_selector("[data-testid=preview-fit-warning]", timeout=3000)
        assert page.get_by_test_id("top-text-warning").is_visible()
        assert page.get_by_test_id("subtitles-apply").is_disabled()
        page.get_by_test_id("scale-screen").click()

        browser.close()
    assert not errors, errors


# ---------------------------------------------------------------------------
# 3. WebSocket și editări nesalvate (puncte 1, 2, 16)
# ---------------------------------------------------------------------------

def test_subtitrari_ws_updates_keep_drafts_b9(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        _open(page, app_url)

        clip_id = _update_current(page, {
            "texts": {"top_text": "Titlul inițial", "name_band": "Banda inițială"},
            "subtitles": [{"id": "s1", "start_s": 0.5, "end_s": 2.5, "text": "Prima variantă"}],
        }, 99400)
        page.wait_for_function(
            "document.querySelector('[data-testid=input-top-text]').value === 'Titlul inițial'", timeout=3000,
        )

        # editare locală pe banda cu numele
        page.get_by_test_id("input-name-band").fill("Banda corectată de om")
        assert not page.get_by_test_id("subtitles-apply").is_disabled()

        # A10 trimite titlu și subtitrări noi: câmpurile neatinse se actualizează, banda locală rămâne
        _update_current(page, {
            "texts": {"top_text": "Titlul de la server", "name_band": "Banda inițială"},
            "subtitles": [{"id": "s1", "start_s": 0.5, "end_s": 2.5, "text": "Transcrierea nouă"}],
        }, 99401)
        page.wait_for_function(
            "document.querySelector('[data-testid=input-top-text]').value === 'Titlul de la server'", timeout=3000,
        )
        assert page.get_by_test_id("cue-text").first.input_value() == "Transcrierea nouă"
        assert page.get_by_test_id("input-name-band").input_value() == "Banda corectată de om"
        assert page.get_by_test_id("subtitles-conflict").count() == 0

        # A10 schimbă și banda: conflict semnalat, editarea locală păstrată
        _update_current(page, {"texts": {"name_band": "Banda nouă de la server"}}, 99402)
        page.wait_for_selector("[data-testid=subtitles-conflict]", timeout=3000)
        assert "Banda cu numele" in page.get_by_test_id("subtitles-conflict").inner_text()
        assert page.get_by_test_id("input-name-band").input_value() == "Banda corectată de om"

        # un clip nou gata nu mută selecția cât există editări nesalvate
        page.evaluate(r"""
        () => {
          const g = window.__greffier.getState();
          const base = g.state.clips[0];
          g.apply({ type: 'clip.created', seq: 99403, t: 141,
                    data: { ...base, id: 'clip-nou-ws', status: 'ready', subtitles: null } });
        }
        """)
        page.wait_for_timeout(300)
        assert page.get_by_test_id("clip-selector").input_value() == clip_id
        assert page.get_by_test_id("input-name-band").input_value() == "Banda corectată de om"

        # schimbarea manuală a clipului și revenirea păstrează editarea
        page.get_by_test_id("clip-selector").select_option("clip-nou-ws")
        page.wait_for_timeout(200)
        assert page.get_by_test_id("input-name-band").input_value() != "Banda corectată de om"
        page.get_by_test_id("clip-selector").select_option(clip_id)
        page.wait_for_timeout(200)
        assert page.get_by_test_id("input-name-band").input_value() == "Banda corectată de om"
        assert page.get_by_test_id("subtitles-conflict").count() == 1

        # Resetează: ia versiunea serverului, conflictul dispare
        page.get_by_test_id("subtitles-reset").click()
        assert page.get_by_test_id("input-name-band").input_value() == "Banda nouă de la server"
        assert page.get_by_test_id("subtitles-conflict").count() == 0
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        # fără editări, un clip nou gata mută din nou selecția
        page.evaluate(r"""
        () => {
          const g = window.__greffier.getState();
          g.selectClip(null);
          const base = g.state.clips[0];
          g.apply({ type: 'clip.created', seq: 99404, t: 142,
                    data: { ...base, id: 'clip-nou-2', status: 'ready', subtitles: null } });
        }
        """)
        page.wait_for_function(
            "document.querySelector('[data-testid=clip-selector]').value === 'clip-nou-2'", timeout=3000,
        )
        browser.close()
    assert not errors, errors


# ---------------------------------------------------------------------------
# 4. Aplicarea în mod live (puncte 4, 5, 11, 14, 19, 20)
# ---------------------------------------------------------------------------

def test_subtitrari_edit_and_apply_b9(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        _open(page, app_url)

        assert page.get_by_test_id("subtitles-apply").is_disabled()

        # replică nouă: goală, cu placeholder; aplicarea e blocată până are text
        page.get_by_test_id("add-cue").click()
        assert page.get_by_test_id("subtitle-row").count() == 1
        cue = page.get_by_test_id("cue-text").first
        assert cue.input_value() == ""
        assert cue.get_attribute("placeholder")
        assert "Replica 1 e goală." in page.get_by_test_id("subtitles-issues").inner_text()
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        new_top = "Și toți cântă împreună fără oprire"
        new_cue = "Mulțumim din suflet, țară întreagă!"
        page.get_by_test_id("input-top-text").fill(new_top)
        cue.fill(new_cue)
        assert page.get_by_test_id("subtitles-issues").count() == 0
        page.get_by_test_id("cue-jump").first.click()
        assert page.get_by_test_id("preview-top-text-label").inner_text().strip() == new_top
        assert page.get_by_test_id("preview-top-text-ugc").inner_text().strip().lower() == new_top.lower()
        assert "Mulțumim" in page.get_by_test_id("preview-subtitle-label").inner_text()

        # 1. Mod exemplu: doar local
        page.get_by_test_id("subtitles-apply").click()
        page.wait_for_selector("[data-testid=subtitles-note]", timeout=5000)
        assert "doar aici" in _note(page)
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        # 2. Mod live; cererile sunt ținute până le răspundem din test
        _go_live(page, 99200)
        pending: list = []
        payloads: list[dict] = []

        def hold(route):
            payloads.append(json.loads(route.request.post_data or "{}"))
            pending.append(route)

        page.route("**/api/clips/*/texts", hold)
        page.route("**/api/clips/*/style", hold)

        def wait_requests(n: int) -> None:
            for _ in range(100):
                if len(pending) >= n:
                    return
                page.wait_for_timeout(50)
            raise AssertionError(f"așteptam {n} cereri, am {len(pending)}")

        # Doar stilul alternativ poate fi ales după randare, indiferent de clipul selectat.
        active = "ugc" if page.get_by_test_id("active-style-badge-ugc").is_visible() else "label"
        other = "label" if active == "ugc" else "ugc"
        assert page.get_by_test_id(f"active-style-badge-{active}").is_visible()
        assert page.get_by_test_id(f"choose-style-{other}").is_enabled()

        # 2a. dublu-clic: un singur POST; ambele comenzi blocate cât durează cererea
        page.get_by_test_id("input-top-text").fill("Corectat pe server cu ș și ț")
        page.get_by_test_id("subtitles-apply").dblclick()
        wait_requests(1)
        page.wait_for_timeout(300)
        assert len(pending) == 1, len(pending)
        assert page.get_by_test_id("subtitles-apply").is_disabled()
        assert page.get_by_test_id("choose-style-ugc").is_disabled()
        assert page.get_by_test_id("choose-style-label").is_disabled()
        body = payloads[0]
        assert body["top_text"] == "Corectat pe server cu ș și ț"
        assert "style_id" not in body
        assert body["subtitles"][0]["text"] == new_cue
        assert all(c["end_s"] <= 30 for c in body["subtitles"])

        # 202 fără clip: „se randează”, nu succes; comenzile rămân blocate
        pending.pop().fulfill(status=202, content_type="application/json", body=json.dumps({"ok": True}))
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('se randează')",
            timeout=5000,
        )
        assert page.get_by_test_id("subtitles-apply").is_disabled()
        assert page.get_by_test_id("choose-style-ugc").is_disabled()

        # clip.updated cu alt conținut: încă se așteaptă
        _update_current(page, {"status": "ready"}, 99201)
        page.wait_for_timeout(200)
        assert "se randează" in _note(page)

        # clip.updated cu textele trimise: succes, cu timpul măsurat
        _update_current(page, {
            "status": "ready",
            "texts": {"top_text": body["top_text"], "name_band": body["name_band"], "post_text": body["post_text"]},
            "subtitles": body["subtitles"],
        }, 99202)
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('în clip')",
            timeout=5000,
        )
        assert page.get_by_test_id("subtitles-apply").is_disabled()  # nimic nesalvat
        assert page.get_by_test_id(f"choose-style-{active}").is_disabled()
        assert page.get_by_test_id(f"choose-style-{other}").is_enabled()

        # 2b. 404 not_found = clipul nu există: eroare, editarea rămâne
        page.get_by_test_id("input-top-text").fill("Clip dispărut")
        page.get_by_test_id("subtitles-apply").click()
        wait_requests(1)
        pending.pop().fulfill(status=404, content_type="application/json",
                              body=json.dumps({"error": {"code": "not_found", "message": "Clipul nu există."}}))
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('nu mai există')",
            timeout=5000,
        )
        assert page.get_by_test_id("input-top-text").input_value() == "Clip dispărut"
        assert not page.get_by_test_id("subtitles-apply").is_disabled()

        # 2c. 404 fără corp (rută lipsă) și 405: doar local
        for status, text in ((404, "Fallback 404"), (405, "Fallback 405")):
            page.get_by_test_id("input-top-text").fill(text)
            page.get_by_test_id("subtitles-apply").click()
            wait_requests(1)
            pending.pop().fulfill(status=status, body="")
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('doar aici')",
                timeout=5000,
            )
            assert page.get_by_test_id("subtitles-apply").is_disabled()
            assert page.get_by_test_id("preview-top-text-label").inner_text().strip() == text

        # 2d. 422: mesajul serverului
        page.get_by_test_id("input-top-text").fill("Cerere respinsă")
        page.get_by_test_id("subtitles-apply").click()
        wait_requests(1)
        pending.pop().fulfill(status=422, content_type="application/json",
                              body=json.dumps({"error": {"code": "invalid_request", "message": "Replica iese din clip."}}))
        page.wait_for_function(
            "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('Replica iese din clip.')",
            timeout=5000,
        )
        assert page.get_by_test_id("input-top-text").input_value() == "Cerere respinsă"

        # 2e. seară nouă în timpul cererii: cererea se anulează, nicio notă, nicio schimbare
        page.get_by_test_id("subtitles-apply").click()
        wait_requests(1)
        page.evaluate("""() => { const g = window.__greffier.getState();
          g.apply({ type: 'clock', seq: 99210, t: 1, data: { ...g.state.clock, started_at: '2026-12-13T20:00:00+02:00' } }); }""")
        page.wait_for_timeout(200)
        route = pending.pop()
        try:
            route.fulfill(status=202, content_type="application/json", body="{}")
        except Exception:
            pass
        page.wait_for_timeout(300)
        assert _note(page) == ""
        # editările serii vechi s-au golit; câmpul arată clipul din stare
        assert page.get_by_test_id("input-top-text").input_value() == "Fallback 405"
        assert page.get_by_test_id("subtitles-apply").is_disabled()

        browser.close()
    assert not errors, errors


# ---------------------------------------------------------------------------
# 5. Redarea comună și stilul (puncte 10, 15, 18, 19)
# ---------------------------------------------------------------------------

SYNC_JS = r"""
() => {
  const v1 = document.querySelector('[data-testid=preview-video-label]');
  const v2 = document.querySelector('[data-testid=preview-video-ugc]');
  return { t1: v1.currentTime, t2: v2.currentTime, p1: v1.paused, p2: v2.paused, e1: v1.ended, e2: v2.ended,
           src1: v1.currentSrc, src2: v2.currentSrc };
}
"""


def test_subtitrari_style_switch_and_sync_video_b9(app_url, tmp_path):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    mp4 = _make_mp4(tmp_path, "subtitrari-sync.mp4", duration_s=8, color="#1f2937")
    srv, mp4_url = _serve_file_with_ranges(mp4)

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            _open(page, app_url)
            _go_live(page, 99300)

            page.evaluate(
                r"""
                ([url]) => {
                  const g = window.__greffier.getState();
                  const base = g.state.clips[0];
                  g.apply({ type: 'clip.created', seq: 99301, t: 160, data: {
                    ...base, id: 'clip-sync-mp4', style_id: 'label', rights: 'organizer_preview',
                    duration_s: 8.0, files: { clean: url, final: url, poster: null },
                    texts: { top_text: 'Refrenul de final', name_band: 'Formația Live',
                             post_text: 'Momentul serii. Montat automat cu AI.' },
                    subtitles: [
                      { id: 'c1', start_s: 0.5, end_s: 3.0, text: 'Prima replică din clip' },
                      { id: 'c2', start_s: 4.5, end_s: 7.2, text: 'A doua replică după refren' },
                    ],
                    status: 'ready' } });
                }
                """,
                [mp4_url],
            )
            page.wait_for_function(
                "(() => { const a = document.querySelector('[data-testid=preview-video-label]'); const b = document.querySelector('[data-testid=preview-video-ugc]'); return a && b && a.readyState >= 2 && b.readyState >= 2; })()",
                timeout=10000,
            )
            assert page.get_by_test_id("preview-watermark-label").is_visible()
            assert page.get_by_test_id("preview-watermark-ugc").is_visible()
            assert "nodownload" in (page.get_by_test_id("preview-video-label").get_attribute("controlsList") or "")

            # 15: la secunda 0, în pauză, prima replică (de la 0,5 s) nu apare încă
            assert page.get_by_test_id("preview-subtitle-label").count() == 0
            assert page.get_by_test_id("preview-subtitle-ugc").count() == 0
            assert page.get_by_test_id("sync-state").inner_text().strip() == "Pauză"

            # salt la a doua replică
            page.get_by_test_id("cue-jump").nth(1).click()
            page.wait_for_function(
                "(() => { const a = document.querySelector('[data-testid=preview-video-label]'); const b = document.querySelector('[data-testid=preview-video-ugc]'); return Math.abs(a.currentTime - 4.5) < 0.25 && Math.abs(b.currentTime - 4.5) < 0.25; })()",
                timeout=5000,
            )
            assert page.get_by_test_id("subtitle-row").nth(1).get_attribute("data-active") == "true"
            assert "A doua" in page.get_by_test_id("preview-subtitle-label").inner_text()

            # 18: redare, măsurare repetată
            page.get_by_test_id("sync-play-toggle").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=sync-state]')?.textContent?.trim() === 'Redare comună'",
                timeout=3000,
            )
            for _ in range(5):
                page.wait_for_timeout(120)
                s = page.evaluate(SYNC_JS)
                assert not s["p1"] and not s["p2"], s
                assert abs(s["t1"] - s["t2"]) < 0.15, s

            # decalaj provocat de 1 s pe UGC: recuperat
            page.evaluate("() => { const b = document.querySelector('[data-testid=preview-video-ugc]'); b.currentTime = Math.min(7.5, b.currentTime + 1.0); }")
            page.wait_for_timeout(600)
            s = page.evaluate(SYNC_JS)
            assert abs(s["t1"] - s["t2"]) < 0.15, s

            # pauză: ambele oprite pe același timp
            page.get_by_test_id("sync-play-toggle").click()
            page.wait_for_timeout(200)
            s = page.evaluate(SYNC_JS)
            assert s["p1"] and s["p2"], s
            assert abs(s["t1"] - s["t2"]) < 0.15, s
            assert page.get_by_test_id("sync-state").inner_text().strip() == "Pauză"

            # reluare până la final: final comun, butonul revine la „Redă”
            page.get_by_test_id("sync-play-toggle").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=sync-play-toggle]')?.textContent?.includes('Redă')",
                timeout=6000,
            )
            s = page.evaluate(SYNC_JS)
            assert s["p1"] and s["p2"], s
            assert s["t1"] > 7.7 and s["t2"] > 7.7, s

            # sursă schimbată, aceeași durată: ambele elemente urmează sursa nouă și redau împreună
            new_url = mp4_url + "?v=2"
            _update_current(page, {"files": {"clean": new_url, "final": new_url, "poster": None}}, 99302)
            page.wait_for_function(
                "(() => { const a = document.querySelector('[data-testid=preview-video-label]'); const b = document.querySelector('[data-testid=preview-video-ugc]'); return a && b && a.currentSrc.includes('v=2') && b.currentSrc.includes('v=2') && a.readyState >= 2 && b.readyState >= 2; })()",
                timeout=10000,
            )
            page.get_by_test_id("cue-jump").first.click()
            page.wait_for_timeout(200)
            page.get_by_test_id("sync-play-toggle").click()
            page.wait_for_timeout(700)
            s = page.evaluate(SYNC_JS)
            assert not s["p1"] and not s["p2"], s
            assert s["t1"] > 0.9 and abs(s["t1"] - s["t2"]) < 0.15, s
            page.get_by_test_id("sync-play-toggle").click()

            # stil: 202 = se randează, comenzile blocate; succes la clip.updated cu stilul cerut
            pending: list = []
            calls: list[dict] = []

            def hold(route):
                calls.append(json.loads(route.request.post_data or "{}"))
                pending.append(route)

            page.route("**/api/clips/*/style", hold)
            page.get_by_test_id("choose-style-ugc").click()
            for _ in range(60):
                if pending:
                    break
                page.wait_for_timeout(50)
            assert calls == [{"style_id": "ugc"}]
            assert page.get_by_test_id("choose-style-ugc").is_disabled()
            pending.pop().fulfill(status=202, content_type="application/json", body="{}")
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-note]')?.textContent?.includes('se randează')",
                timeout=5000,
            )
            assert "Label" in page.get_by_test_id("subtitles-clip-style").inner_text()
            _update_current(page, {"style_id": "ugc"}, 99303)
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-clip-style]')?.textContent?.includes('UGC')",
                timeout=5000,
            )
            assert "UGC" in _note(page)
            assert page.get_by_test_id("active-style-badge-ugc").is_visible()

            # 404 fără corp: doar local
            page.get_by_test_id("choose-style-label").click()
            for _ in range(60):
                if pending:
                    break
                page.wait_for_timeout(50)
            pending.pop().fulfill(status=404, body="")
            page.wait_for_function(
                "document.querySelector('[data-testid=subtitles-clip-style]')?.textContent?.includes('Label')",
                timeout=5000,
            )
            assert "doar aici" in _note(page)
            assert calls == [{"style_id": "ugc"}, {"style_id": "label"}]

            browser.close()
    finally:
        srv.shutdown()
    assert not errors, errors
