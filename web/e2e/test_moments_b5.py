"""B5 „Gata când”: Cartonașul fazei, lista fazelor serii, butonul „Asta!” (plus tasta M),
faza în așteptare marcată discret în cronologie și actualizările de contract 0.6.0.

Rulare: .venv/bin/python -m pytest web/e2e/test_moments_b5.py -q
"""
from __future__ import annotations

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture  # noqa: F401


def test_moments_list_card_and_pending_selection(app_url):  # noqa: F811
    """1. Pe modul exemplu: lista fazelor arată ambele faze; selectarea fazei pending (fără clip)
    îi afișează cartonașul complet și generează captura montaj-faza-1920x1080.png fără suprapuneri."""
    pw = pytest.importorskip("playwright.sync_api")
    moments_fix = {m["id"]: m for m in fixture("moments")}

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")

        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_function("document.querySelectorAll('[data-testid=moment-row]').length === 2", timeout=20000)

        # Lista fazelor: cele mai noi sus (mom-0002 apoi mom-0001)
        rows = page.get_by_test_id("moment-row")
        assert rows.count() == 2
        assert rows.nth(0).get_attribute("data-moment-id") == "mom-0002"
        assert rows.nth(1).get_attribute("data-moment-id") == "mom-0001"

        text_0 = rows.nth(0).inner_text()
        text_1 = rows.nth(1).inner_text()
        assert "Tot publicul a cântat" in text_0
        assert "68" in text_0
        assert "în așteptare" in text_0
        assert "local" in text_0
        assert "Când a picat drop-ul" in text_1
        assert "84" in text_1
        assert "montată" in text_1

        # Selectăm faza pending (mom-0002, fără clip) prin clic în listă
        rows.nth(0).click()
        page.wait_for_timeout(80)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0002"

        card = page.get_by_test_id("moment-card")
        assert card.is_visible()
        assert card.get_attribute("data-moment-id") == "mom-0002"
        m2 = moments_fix["mom-0002"]
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "în așteptare"
        assert card.get_by_test_id("moment-card-score").inner_text().replace("\n", "") == "68/100"
        parts = card.get_by_test_id("moment-card-parts").locator("li")
        assert parts.count() == 5
        maxes = {"hook": 25, "strength": 25, "clarity": 20, "reaction": 15, "quality": 15}
        for i, key in enumerate(maxes):
            got = parts.nth(i).locator("span.tabular").inner_text().replace("\n", "")
            assert got == f"{round(m2['score'][key])}/{maxes[key]}", (key, got)

        conf_el = card.get_by_test_id("moment-card-confidence")
        assert "0,55" in conf_el.inner_text()
        assert "text-warn" in (conf_el.get_attribute("class") or "")
        assert m2["reason"] in card.get_by_test_id("moment-card-reason").inner_text()
        assert "local" in card.get_by_test_id("moment-card-origin").inner_text()

        # Timpul scurs: lizibil, fără valori absurde („acum 30 s” pe fixtures la now_t=180)
        elapsed = card.get_by_test_id("moment-card-elapsed").inner_text().strip()
        assert elapsed.startswith("acum "), elapsed
        assert "ani" not in elapsed and "zile" not in elapsed

        # safety_flags vizibil când nu e gol
        flags = card.get_by_test_id("moment-card-flags")
        assert flags.is_visible()
        assert flags.inner_text().strip() != ""

        # Fără text suprapus sau tăiat la 1920×1080 + captura dedicată
        overlap = page.evaluate(OVERLAP_JS)
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "montaj-faza-1920x1080.png"))

        # Clic pe mom-0001 selectează faza și aduce clipul ei în Program
        rows.nth(1).click()
        page.wait_for_timeout(80)
        assert page.evaluate("window.__grefier.getState().selectedMomentId") == "mom-0001"
        assert card.get_attribute("data-moment-id") == "mom-0001"
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "montată"
        assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") in ("clip-0001", "clip-0002")

        browser.close()

    assert not errors, errors
    assert not overlap["bad"], "\n".join(overlap["bad"])


def test_moment_created_auto_appears_c2(app_url):  # noqa: F811
    """2. La sosirea unui moment.created nou (simulând C2), faza apare singură în listă
    și în cartonaș, cu scor, origine Redactor și motiv, fără interacțiune manuală."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=moment-row]').length === 2", timeout=20000)

        # Fără selecție manuală: un moment.created nou apare automat în cartonaș și sus în listă
        page.evaluate("""() => {
          const st = window.__grefier.getState();
          st.apply({
            type: 'moment.created',
            seq: 9001,
            t: 165,
            data: {
              id: 'mom-c2',
              kind: 'crowd_roar',
              start_t: 155,
              peak_t: 162,
              end_t: 172,
              status: 'ready',
              subject: 'bisul publicului',
              score: { hook: 21, strength: 22, clarity: 17, reaction: 14, quality: 12 },
              score_total: 86,
              confidence: 0.84,
              reason: 'Toată sala scandează la unison după ultimul acord.',
              top_text: 'Sala cere bis',
              post_text: 'Bis live. Montat automat cu AI.',
              safety_flags: [],
              origin: 'editor',
              created_at: '2026-12-12T21:32:48+02:00',
            },
          });
        }""")
        page.wait_for_function(
            "document.querySelector('[data-testid=moment-card]')?.getAttribute('data-moment-id') === 'mom-c2'",
            timeout=5000,
        )

        rows = page.get_by_test_id("moment-row")
        assert rows.count() == 3
        assert rows.nth(0).get_attribute("data-moment-id") == "mom-c2"

        card = page.get_by_test_id("moment-card")
        assert "Sala cere bis" in card.inner_text()
        assert card.get_by_test_id("moment-card-score").inner_text().replace("\n", "") == "86/100"
        assert "Toată sala scandează" in card.get_by_test_id("moment-card-reason").inner_text()
        assert "Redactor" in card.get_by_test_id("moment-card-origin").inner_text()
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "gata"

        browser.close()
    assert not errors, errors


def test_asta_button_hotkey_and_live_fallback(app_url):  # noqa: F811
    """3. Butonul „Asta!” și tasta M: în mod exemplu adaugă marcaj local imediat;
    în mod live face POST /api/markers (201 așteaptă WS fără dublură; 404 cade pe marcaj local)."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        # așteptăm să se termine reluarea exemplu ca un clock ulterior să nu suprascrie modul live simulat
        page.wait_for_function(
            "window.__grefier && window.__grefier.getState().state?.clock.now_t >= 180"
            " && window.__timeline && window.__timeline.getState().hits.length > 0",
            timeout=20000,
        )

        before_markers = page.evaluate(
            "window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length"
        )
        # Clic pe butonul „Asta!” în mod exemplu
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function(
            f"window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length === {before_markers + 1}",
            timeout=5000,
        )
        assert "Mod exemplu" in page.get_by_test_id("asta-note").inner_text()

        # Tasta M adaugă încă un marcaj, iar repeat=true e ignorat
        page.keyboard.press("m")
        page.wait_for_function(
            f"window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length === {before_markers + 2}",
            timeout=5000,
        )
        page.evaluate("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'm', repeat: true}))")
        page.wait_for_timeout(100)
        assert page.evaluate(
            "window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length"
        ) == before_markers + 2

        # Marcajele apar pe cronologie (hits kind === 'marker')
        page.wait_for_function(
            f"window.__timeline.getState().hits.filter(h => h.kind === 'marker').length === {before_markers + 2}",
            timeout=5000,
        )

        # Mod live simulat: POST /api/markers -> 201 (nu adaugă dublură local) vs 404 (fallback local)
        page.evaluate("""() => {
          const st = window.__grefier.getState();
          st.apply({ type: 'clock', seq: 9100, t: 185, data: { ...st.state.clock, mode: 'live', now_t: 185 } });
          window.__markerCalls = [];
          window.__markerStatus = 201;
          const origFetch = window.fetch.bind(window);
          window.fetch = async (url, init) => {
            if (String(url).includes('/api/markers')) {
              window.__markerCalls.push(JSON.parse(init?.body || '{}'));
              return new Response(JSON.stringify({ ok: true }), {
                status: window.__markerStatus,
                headers: { 'content-type': 'application/json' },
              });
            }
            return origFetch(url, init);
          };
        }""")
        count_before_live = page.evaluate(
            "window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length"
        )
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function("window.__markerCalls.length === 1", timeout=5000)
        page.wait_for_timeout(120)
        # 201: așteaptă WS, fără dublură locală
        assert page.evaluate(
            "window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length"
        ) == count_before_live
        call0 = page.evaluate("window.__markerCalls[0]")
        assert call0 == {"t": 185, "text": "Asta!"}

        # 404 fallback: adaugă marcaj local + nota discretă
        page.evaluate("window.__markerStatus = 404;")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function(
            f"window.__grefier.getState().state.journal.filter(j => j.kind === 'marker').length === {count_before_live + 1}",
            timeout=5000,
        )
        assert "A6" in page.get_by_test_id("asta-note").inner_text()

        browser.close()
    assert not errors, errors


def test_timeline_pending_style_and_contract_060(app_url):  # noqa: F811
    """4 & 5. Faza pending are stil discret distinct în cronologie; contract 0.6.0:
    source.updated mută t pe liniile de jurnal cu source_t (păstrând ordinea seq) și pe beats;
    pista Sunet folosește level_1s (dBFS) când loudness lipsește."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function(
            "window.__timeline && window.__timeline.getState().hits.filter(h => h.kind === 'phase').length === 2",
            timeout=20000,
        )

        # 4. Diferență vizuală între faza edited (mom-0001) și pending (mom-0002) pe canvas:
        #    deselectăm orice fază și comparăm pixelii de fundal (edited are accent cald mai vizibil decât pending)
        diff = page.evaluate("""() => {
          window.__grefier.getState().selectMoment(null);
          window.__timeline.paintNow();
          const st = window.__timeline.getState();
          const canvas = document.querySelector('[data-testid=timeline-canvas]');
          const ctx = canvas.getContext('2d');
          const dpr = window.devicePixelRatio || 1;
          const sample = (id) => {
            const h = st.hits.find(x => x.kind === 'phase' && x.id === id);
            // eșantionăm în partea de jos a blocului (sub eticheta de titlu și departe de peak_t)
            const x = Math.round((h.x0 + 8) * dpr);
            const y = Math.round((h.y1 - 6) * dpr);
            const px = ctx.getImageData(x, y, 1, 1).data;
            return { status: h.status, r: px[0], g: px[1], b: px[2] };
          };
          return { edited: sample('mom-0001'), pending: sample('mom-0002') };
        }""")
        assert diff["edited"]["status"] == "edited"
        assert diff["pending"]["status"] == "pending"
        # edited are tentă caldă (R > B cu diferență vizibilă), pending e neutru/discret
        assert (diff["edited"]["r"] - diff["edited"]["b"]) > (diff["pending"]["r"] - diff["pending"]["b"]) + 4

        # 5a. Contract 0.6.0: source.updated mută t pe liniile de jurnal cu source_t (păstrând ordinea seq) și pe beats
        shift_res = page.evaluate("""() => {
          const st = window.__grefier.getState();
          const src = st.state.sources[0];
          const oldOffset = src.offset_s;
          st.apply({
            type: 'journal.appended', seq: 9501, t: 20,
            data: { seq: 9501, t: 20, kind: 'scene', source_id: src.id, angle: 'wide',
                    text: 'Unghi nou', values: {}, confidence: 0.9, source_t: 20 - oldOffset },
          });
          st.apply({
            type: 'journal.appended', seq: 9502, t: 25,
            data: { seq: 9502, t: 25, kind: 'system', source_id: src.id, angle: null,
                    text: 'Fără source_t', values: {}, confidence: 1.0, source_t: null },
          });
          st.apply({
            type: 'beats.updated', seq: 9503, t: 25,
            data: {
              source_id: src.id,
              window: { start_t: 10, end_t: 40 },
              tempo_bpm: 120,
              beats: [10.5, 11.0, 11.5],
              downbeats: [10.5],
              no_rhythm: [{ start_t: 30, end_t: 35 }],
            },
          });
          st.apply({
            type: 'source.updated', seq: 9504, t: 26,
            data: { ...src, offset_s: oldOffset + 5.0 },
          });
          const s2 = window.__grefier.getState().state;
          const j1 = s2.journal.find(j => j.seq === 9501);
          const j2 = s2.journal.find(j => j.seq === 9502);
          const idx1 = s2.journal.findIndex(j => j.seq === 9501);
          const idx2 = s2.journal.findIndex(j => j.seq === 9502);
          const b = s2.beats.find(x => x.source_id === src.id);
          return {
            j1_t: j1.t,
            j2_t: j2.t,
            order_ok: idx1 < idx2,
            window: b.window,
            beats: b.beats,
            downbeats: b.downbeats,
            no_rhythm: b.no_rhythm,
          };
        }""")
        assert abs(shift_res["j1_t"] - 25.0) < 1e-6
        assert abs(shift_res["j2_t"] - 25.0) < 1e-6
        assert shift_res["order_ok"] is True
        assert shift_res["window"] == {"start_t": 15, "end_t": 45}
        assert shift_res["beats"] == [15.5, 16.0, 16.5]
        assert shift_res["downbeats"] == [15.5]
        assert shift_res["no_rhythm"] == [{"start_t": 35, "end_t": 40}]

        # 5b. Contract 0.6.0: pista Sunet acceptă level_1s (dBFS) când loudness lipsește
        page.evaluate("""() => {
          const st = window.__grefier.getState();
          const refId = st.state.sources.find(s => s.sync_reference)?.id || st.state.sources[0].id;
          const nextState = {
            ...st.state,
            signals: {
              series: [
                ...st.state.signals.series.filter(s => s.name !== 'loudness'),
                { name: 'level_1s', unit: 'dBFS', t0: 0, dt: 1, source_id: refId,
                  values: Array.from({ length: 180 }, () => -12) },
              ],
            },
          };
          st.apply({ type: 'hello', seq: 9600, t: 180, data: nextState });
        }""")
        page.wait_for_function("window.__timeline.getState().scene?.loudness?.name === 'level_1s'", timeout=5000)
        sound_res = page.evaluate("""() => {
          window.__timeline.paintNow();
          const tl = window.__timeline.getState();
          const soundRow = tl.rows.find(r => r.kind === 'sound');
          const canvas = document.querySelector('[data-testid=timeline-canvas]');
          const ctx = canvas.getContext('2d');
          const dpr = window.devicePixelRatio || 1;
          // pixel puțin deasupra liniei de mijloc din rândul Sunet: trebuie să fie colorat de anvelopă
          const x = Math.round((tl.width / 2) * dpr);
          const y = Math.round((soundRow.y + soundRow.h / 2 - 4) * dpr);
          const px = ctx.getImageData(x, y, 1, 1).data;
          return {
            name: tl.scene.loudness?.name ?? null,
            r: px[0], g: px[1], b: px[2],
          };
        }""")
        assert sound_res["name"] == "level_1s"
        # fundalul pistei e #202023 (32,32,35); anvelopa de sunet e mult mai deschisă (> 80)
        assert sound_res["r"] > 80 and sound_res["g"] > 80

        browser.close()
    assert not errors, errors
