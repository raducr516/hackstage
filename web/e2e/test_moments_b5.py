"""B5 „Gata când” + reparații B5 & contract 0.7.0 (A6):
Cartonașul fazei, lista fazelor serii, sincronizare la deschidere, selecție automată la
moment.created, butonul „Asta!” + tasta M (dublu-clic, POST /api/markers {t, note} 202/422/409/405,
schimbare de seară, marcaje locale separate de journal), faza în așteptare în cronologie,
fallback Sunet (filtrare serii goale + prioritate sync_reference) și timp scurs exact/progresiv.

Rulare: .venv/bin/python -m pytest web/e2e/test_moments_b5.py -q
"""
from __future__ import annotations

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture  # noqa: F401


def test_moments_list_card_sync_and_elapsed(app_url):  # noqa: F811
    """1. La deschidere: Fazele serii și Cronologia au exact aceeași fază activă (mom-0002);
    barele sub 70 nu folosesc accent galben; timpul scurs e exact și crește progresiv;
    captura montaj-faza-1920x1080.png fără suprapuneri sau tăieri."""
    pw = pytest.importorskip("playwright.sync_api")
    moments_fix = {m["id"]: m for m in fixture("moments")}

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")

        page.wait_for_function(
            "document.querySelectorAll('[data-testid=clip-row]').length === 3"
            " && document.querySelectorAll('[data-testid=moment-row]').length === 2"
            " && window.__greffier.getState().state?.clock.now_t >= 180"
            " && window.__timeline && window.__timeline.getState().hits.length > 0",
            timeout=20000,
        )

        # Sincronizare exactă la deschidere (fără niciun clic manual): ambele sunt pe mom-0002
        card = page.get_by_test_id("moment-card")
        assert card.is_visible()
        assert card.get_attribute("data-moment-id") == "mom-0002"
        assert page.evaluate("window.__timeline.getState().activeMomentId") == "mom-0002"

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

        m2 = moments_fix["mom-0002"]
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "în așteptare"
        assert card.get_by_test_id("moment-card-score").inner_text().replace("\n", "") == "68/100"
        parts = card.get_by_test_id("moment-card-parts").locator("li")
        assert parts.count() == 5
        maxes = {"hook": 25, "strength": 25, "clarity": 20, "reaction": 15, "quality": 15}
        for i, key in enumerate(maxes):
            got = parts.nth(i).locator("span.tabular").inner_text().replace("\n", "")
            assert got == f"{round(m2['score'][key])}/{maxes[key]}", (key, got)
            # scor 68 < 70: bara e neutră (bg-ink-soft/65), nu galbenă
            bar_cls = parts.nth(i).locator("div > div").get_attribute("class") or ""
            assert "bg-ink-soft/65" in bar_cls

        conf_el = card.get_by_test_id("moment-card-confidence")
        assert "0,55" in conf_el.inner_text()
        assert "text-warn" in (conf_el.get_attribute("class") or "")
        assert m2["reason"] in card.get_by_test_id("moment-card-reason").inner_text()
        assert "local" in card.get_by_test_id("moment-card-origin").inner_text()

        # Timp scurs exact pe fixtures: started_at 21:30:00 + 180s = 21:33:00; mom-0002 created_at 21:32:30 -> acum 30 s
        assert card.get_by_test_id("moment-card-elapsed").inner_text().strip() == "acum 30 s"

        # Fără text suprapus sau tăiat la 1920×1080 + captura dedicată
        overlap = page.evaluate(OVERLAP_JS)
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "montaj-faza-1920x1080.png"))

        # Timp scurs progresiv când ceasul serii avansează
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          st.apply({ type: 'clock', seq: 9010, t: 195, data: { ...st.state.clock, now_t: 195 } });
        }""")
        page.wait_for_function(
            "document.querySelector('[data-testid=moment-card-elapsed]')?.textContent?.trim() === 'acum 45 s'",
            timeout=3000,
        )
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          st.apply({ type: 'clock', seq: 9011, t: 215, data: { ...st.state.clock, now_t: 215 } });
        }""")
        page.wait_for_function(
            "document.querySelector('[data-testid=moment-card-elapsed]')?.textContent?.trim() === 'acum 1m 05s'",
            timeout=3000,
        )

        # Clic pe mom-0001 selectează faza în ambele panouri, aduce clipul în Program și colorează barele cu accent
        rows.nth(1).click()
        page.wait_for_timeout(80)
        assert page.evaluate("window.__greffier.getState().selectedMomentId") == "mom-0001"
        assert page.evaluate("window.__timeline.getState().activeMomentId") == "mom-0001"
        assert card.get_attribute("data-moment-id") == "mom-0001"
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "montată"
        assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") in ("clip-0001", "clip-0002")
        bar_cls_high = card.get_by_test_id("moment-card-parts").locator("li").nth(0).locator("div > div").get_attribute("class") or ""
        assert "bg-accent/80" in bar_cls_high

        browser.close()

    assert not errors, errors
    assert not overlap["bad"], "\n".join(overlap["bad"])


def test_moment_created_auto_appears_after_manual_selection(app_url):  # noqa: F811
    """2. Chiar după o selecție manuală anterioară, un moment.created nou (non-dropped/expired)
    mută automat atât cartonașul cât și cronologia pe noua fază (C2); o fază dropped nu fură selecția."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function(
            "document.querySelectorAll('[data-testid=moment-row]').length === 2"
            " && window.__greffier.getState().state?.clock.now_t >= 180",
            timeout=20000,
        )

        # Selecție manuală anterioară pe mom-0001
        page.get_by_test_id("moment-row").nth(1).click()
        page.wait_for_timeout(80)
        assert page.get_by_test_id("moment-card").get_attribute("data-moment-id") == "mom-0001"
        assert page.evaluate("window.__timeline.getState().activeMomentId") == "mom-0001"

        # Sosire moment.created nou (status: ready) -> sar amândouă pe mom-c2
        page.evaluate("""() => {
          const st = window.__greffier.getState();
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
            "document.querySelector('[data-testid=moment-card]')?.getAttribute('data-moment-id') === 'mom-c2'"
            " && window.__timeline.getState().activeMomentId === 'mom-c2'",
            timeout=5000,
        )

        rows = page.get_by_test_id("moment-row")
        assert rows.count() == 3
        assert rows.nth(0).get_attribute("data-moment-id") == "mom-c2"

        card = page.get_by_test_id("moment-card")
        # În lista compactă se vede motivul. Titlul și scorul apar la Detalii.
        assert card.get_by_test_id("moment-card-reason").is_visible()
        page.get_by_test_id("panel-moments").get_by_role("button", name="Detalii").click()
        assert card.get_by_test_id("moment-card-score").is_visible()
        assert "Sala cere bis" in card.inner_text()
        assert card.get_by_test_id("moment-card-score").inner_text().replace("\n", "") == "86/100"
        assert "Toată sala scandează" in card.get_by_test_id("moment-card-reason").inner_text()
        assert "Redactor" in card.get_by_test_id("moment-card-origin").inner_text()
        assert card.get_by_test_id("moment-card-status").inner_text().strip() == "gata"

        # Un moment.created cu status dropped nu fură selecția
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          st.apply({
            type: 'moment.created',
            seq: 9002,
            t: 175,
            data: {
              id: 'mom-drop',
              kind: 'surge',
              start_t: 170,
              peak_t: 173,
              end_t: 178,
              status: 'dropped',
              subject: 'zgomot',
              score: { hook: 8, strength: 8, clarity: 6, reaction: 4, quality: 5 },
              score_total: 31,
              confidence: 0.35,
              reason: 'Sub prag.',
              top_text: 'Sub prag',
              post_text: '',
              safety_flags: [],
              origin: 'local',
              created_at: '2026-12-12T21:32:55+02:00',
            },
          });
        }""")
        page.wait_for_timeout(80)
        assert card.get_attribute("data-moment-id") == "mom-c2"
        assert page.evaluate("window.__timeline.getState().activeMomentId") == "mom-c2"

        browser.close()
    assert not errors, errors


def test_asta_button_hotkey_and_live_contract_070(app_url):  # noqa: F811
    """3. Asta! și tasta M: dublu-clic/deduplicare, marcaje locale separate de state.journal
    (nu blochează journal.appended), POST /api/markers {t, note} în live (202 cu WS înainte și după,
    422/409 eroare fără marcaj fals, 405 fallback), și schimbarea serii ignoră răspunsul întârziat."""
    pw = pytest.importorskip("playwright.sync_api")

    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function(
            "window.__greffier && window.__greffier.getState().state?.clock.now_t >= 180"
            " && window.__timeline && window.__timeline.getState().hits.length > 0",
            timeout=20000,
        )

        journal_len_0 = page.evaluate("window.__greffier.getState().state.journal.length")
        server_markers_0 = page.evaluate(
            "window.__greffier.getState().state.journal.filter(j => j.kind === 'marker').length"
        )

        # Dublu-clic rapid pe Asta! + tasta M imediat în mod exemplu -> un singur marcaj local
        page.get_by_test_id("mark-asta").dblclick()
        page.keyboard.press("m")
        page.wait_for_function("window.__greffier.getState().localMarkers.length === 1", timeout=3000)
        page.wait_for_timeout(120)
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == 1
        # state.journal rămâne neatins!
        assert page.evaluate("window.__greffier.getState().state.journal.length") == journal_len_0
        assert "Mod exemplu" in page.get_by_test_id("asta-note").inner_text()

        # După fereastra de deduplicare (400 ms), tasta M adaugă al doilea marcaj; repeat=true e ignorat
        page.wait_for_timeout(450)
        page.keyboard.press("m")
        page.wait_for_function("window.__greffier.getState().localMarkers.length === 2", timeout=3000)
        page.evaluate("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'm', repeat: true}))")
        page.wait_for_timeout(80)
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == 2
        assert page.evaluate("window.__greffier.getState().state.journal.length") == journal_len_0

        # Marcajele locale apar pe cronologie și NU blochează evenimentele journal.appended reale
        page.wait_for_function(
            f"window.__timeline.getState().hits.filter(h => h.kind === 'marker').length === {server_markers_0 + 2}",
            timeout=5000,
        )
        next_seq = page.evaluate("Math.max(...window.__greffier.getState().state.journal.map(j => j.seq)) + 1")
        page.evaluate(f"""() => {{
          window.__greffier.getState().apply({{
            type: 'journal.appended', seq: {next_seq}, t: 181,
            data: {{ seq: {next_seq}, t: 181, kind: 'system', source_id: null, angle: null,
                    text: 'Linie reală după marcaj local', values: {{}}, confidence: 1, source_t: null }},
          }});
        }}""")
        assert page.evaluate(
            f"window.__greffier.getState().state.journal.some(j => j.seq === {next_seq})"
        ) is True

        # --- Mod live simulat: POST /api/markers {t, note} conform contract 0.7.0 ---
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          st.apply({ type: 'clock', seq: 9100, t: 185, data: { ...st.state.clock, mode: 'live', now_t: 185 } });
          window.__markerCalls = [];
          window.__markerHandler = null;
          const origFetch = window.fetch.bind(window);
          window.fetch = async (url, init) => {
            if (String(url).includes('/api/markers')) {
              const body = JSON.parse(init?.body || '{}');
              window.__markerCalls.push(body);
              return window.__markerHandler(body, init);
            }
            return origFetch(url, init);
          };
        }""")

        # 3a. 202 cu WS care vine ÎNAINTE de răspunsul HTTP + dublu-clic în zbor -> un singur POST, fără dublură
        page.wait_for_timeout(450)
        page.evaluate("""() => {
          window.__markerHandler = () => new Promise((resolve) => {
            window.__resolveMarker = () => resolve(new Response(
              JSON.stringify({ marker_id: 'mk-0001', t: 185 }),
              { status: 202, headers: { 'content-type': 'application/json' } },
            ));
          });
        }""")
        local_before = page.evaluate("window.__greffier.getState().localMarkers.length")
        page.get_by_test_id("mark-asta").click()
        page.keyboard.press("m")  # blocat sincron cât cererea e în zbor
        page.wait_for_function("window.__markerCalls.length === 1", timeout=3000)
        # WS moment.created sosește înainte de răspunsul 202
        page.evaluate("""() => {
          window.__greffier.getState().apply({
            type: 'moment.created', seq: 9101, t: 185,
            data: {
              id: 'moment-0003', kind: 'marker', start_t: 175, peak_t: 185, end_t: 195,
              status: 'ready', subject: 'Asta!',
              score: { hook: 18, strength: 18, clarity: 15, reaction: 12, quality: 10 },
              score_total: 73, confidence: 0.9, reason: 'Marcat de operator.',
              top_text: 'Asta!', post_text: 'Montat automat cu AI.', safety_flags: [],
              origin: 'marker', created_at: '2026-12-12T21:33:05+02:00',
            },
          });
          window.__resolveMarker();
        }""")
        page.wait_for_function(
            "document.querySelector('[data-testid=asta-note]')?.textContent?.trim() === 'Marcaj trimis'",
            timeout=3000,
        )
        assert page.evaluate("window.__markerCalls.length") == 1
        assert page.evaluate("window.__markerCalls[0]") == {"t": 185, "note": "Asta!"}
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == local_before

        # 3b. 202 cu WS journal.appended care vine DUPĂ răspunsul HTTP -> fără dublură locală
        page.wait_for_timeout(450)
        page.evaluate("""() => {
          window.__markerHandler = () => Promise.resolve(new Response(
            JSON.stringify({ marker_id: 'mk-0002', t: 185 }),
            { status: 202, headers: { 'content-type': 'application/json' } },
          ));
        }""")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function("window.__markerCalls.length === 2", timeout=3000)
        page.wait_for_timeout(60)
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == local_before
        assert page.get_by_test_id("asta-note").inner_text().strip() == "Marcaj trimis"

        # 3c. 422 invalid_request -> mesajul serverului, fără marcaj fals
        page.wait_for_timeout(450)
        page.evaluate("""() => {
          window.__markerHandler = () => Promise.resolve(new Response(
            JSON.stringify({ error: { code: 'invalid_request', message: 'Timpul marcajului e în viitor.' } }),
            { status: 422, headers: { 'content-type': 'application/json' } },
          ));
        }""")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function(
            "document.querySelector('[data-testid=asta-note]')?.textContent?.includes('viitor')",
            timeout=3000,
        )
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == local_before

        # 3d. 409 invalid_state -> mesajul serverului, fără marcaj fals
        page.wait_for_timeout(450)
        page.evaluate("""() => {
          window.__markerHandler = () => Promise.resolve(new Response(
            JSON.stringify({ error: { code: 'invalid_state', message: 'Nu rulează nicio seară.' } }),
            { status: 409, headers: { 'content-type': 'application/json' } },
          ));
        }""")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function(
            "document.querySelector('[data-testid=asta-note]')?.textContent?.includes('nicio seară')",
            timeout=3000,
        )
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == local_before

        # 3e. 405 -> fallback local în localMarkers (NU în state.journal)
        page.wait_for_timeout(450)
        journal_before_405 = page.evaluate("window.__greffier.getState().state.journal.length")
        page.evaluate("""() => {
          window.__markerHandler = () => Promise.resolve(new Response(
            JSON.stringify({ error: { code: 'http_405', message: 'Method Not Allowed' } }),
            { status: 405, headers: { 'content-type': 'application/json' } },
          ));
        }""")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function(
            f"window.__greffier.getState().localMarkers.length === {local_before + 1}",
            timeout=3000,
        )
        assert page.evaluate("window.__greffier.getState().state.journal.length") == journal_before_405

        # 3f. Schimbare de seară (started_at nou) cu răspuns HTTP întârziat ignorat
        page.wait_for_timeout(450)
        page.evaluate("""() => {
          window.__markerHandler = () => new Promise((resolve) => {
            window.__resolveStale = () => resolve(new Response(
              JSON.stringify({ error: { code: 'http_405', message: 'Old' } }),
              { status: 405, headers: { 'content-type': 'application/json' } },
            ));
          });
        }""")
        page.get_by_test_id("mark-asta").click()
        page.wait_for_function("window.__markerCalls.length === 6", timeout=3000)
        # Vine hello cu altă seară (alt started_at)
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          st.apply({
            type: 'hello', seq: 9200, t: 10,
            data: {
              ...st.state,
              clock: { ...st.state.clock, mode: 'live', now_t: 10, started_at: '2026-12-13T21:30:00+02:00' },
            },
          });
        }""")
        page.wait_for_function("window.__greffier.getState().localMarkers.length === 0", timeout=3000)
        # Răspunsul întârziat din seara veche se rezolvă acum -> trebuie ignorat complet
        page.evaluate("window.__resolveStale();")
        page.wait_for_timeout(120)
        assert page.evaluate("window.__greffier.getState().localMarkers.length") == 0
        assert page.get_by_test_id("asta-note").count() == 0

        browser.close()
    assert not errors, errors


def test_timeline_pending_style_and_signals_fallback(app_url):  # noqa: F811
    """4 & 5. Faza pending are stil discret distinct în cronologie; contract 0.6.0:
    source.updated mută t pe liniile de jurnal cu source_t și pe beats;
    pista Sunet filtrează seriile goale (values: []) și prioritizează sync_reference."""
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

        # 4. Diferență vizuală între faza edited (mom-0001) și pending (mom-0002) pe canvas
        page.evaluate("window.__greffier.getState().selectMoment('mom-0001');")
        page.wait_for_function("window.__timeline.getState().activeMomentId === 'mom-0001'", timeout=3000)
        diff = page.evaluate("""() => {
          window.__timeline.paintNow();
          const st = window.__timeline.getState();
          const canvas = document.querySelector('[data-testid=timeline-canvas]');
          const ctx = canvas.getContext('2d');
          const dpr = window.devicePixelRatio || 1;
          const sample = (id) => {
            const h = st.hits.find(x => x.kind === 'phase' && x.id === id);
            const x = Math.round((h.x0 + 8) * dpr);
            const y = Math.round((h.y1 - 6) * dpr);
            const px = ctx.getImageData(x, y, 1, 1).data;
            return { status: h.status, r: px[0], g: px[1], b: px[2] };
          };
          return { edited: sample('mom-0001'), pending: sample('mom-0002') };
        }""")
        assert diff["edited"]["status"] == "edited"
        assert diff["pending"]["status"] == "pending"
        assert (diff["edited"]["r"] - diff["edited"]["b"]) > (diff["pending"]["r"] - diff["pending"]["b"]) + 4

        # 5a. Contract 0.6.0: source.updated mută t pe liniile de jurnal cu source_t (păstrând ordinea seq) și pe beats
        shift_res = page.evaluate("""() => {
          const st = window.__greffier.getState();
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
          const s2 = window.__greffier.getState().state;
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

        # 5b. Fallback Sunet: loudness cu values: [] e ignorat; sursa sync_reference are prioritate
        #     (chiar dacă altă sursă are level_1s, iar referința are doar level)
        page.evaluate("""() => {
          const st = window.__greffier.getState();
          const sources = st.state.sources.map((s, idx) => ({ ...s, sync_reference: idx === 1 }));
          const otherId = sources[0].id;
          const refId = sources[1].id;
          const nextState = {
            ...st.state,
            sources,
            signals: {
              series: [
                ...st.state.signals.series.filter(s => !['loudness', 'level_1s', 'level'].includes(s.name)),
                { name: 'loudness', unit: 'LUFS', t0: 0, dt: 1, source_id: null, values: [] },
                { name: 'level_1s', unit: 'dBFS', t0: 0, dt: 1, source_id: otherId,
                  values: Array.from({ length: 180 }, () => -20) },
                { name: 'level', unit: 'dBFS', t0: 0, dt: 0.5, source_id: refId,
                  values: Array.from({ length: 360 }, () => -10) },
              ],
            },
          };
          st.apply({ type: 'hello', seq: 9600, t: 180, data: nextState });
        }""")
        page.wait_for_function("window.__timeline.getState().scene?.loudness?.name === 'level'", timeout=5000)
        sound_res = page.evaluate("""() => {
          window.__timeline.paintNow();
          const tl = window.__timeline.getState();
          const soundRow = tl.rows.find(r => r.kind === 'sound');
          const canvas = document.querySelector('[data-testid=timeline-canvas]');
          const ctx = canvas.getContext('2d');
          const dpr = window.devicePixelRatio || 1;
          const x = Math.round((tl.width / 2) * dpr);
          const y = Math.round((soundRow.y + soundRow.h / 2 - 4) * dpr);
          // Un pas al undei include o bară de 2 px și un spațiu de 1 px.
          const strip = ctx.getImageData(x, y, Math.ceil(3 * dpr), 1).data;
          let painted = 0;
          for (let i = 0; i < strip.length; i += 4) {
            if (strip[i] > 80 && strip[i+1] > 80) painted++;
          }
          return {
            name: tl.scene.loudness?.name ?? null,
            source_id: tl.scene.loudness?.source_id ?? null,
            ref_id: window.__greffier.getState().state.sources.find(s => s.sync_reference)?.id ?? null,
            painted, dpr,
          };
        }""")
        assert sound_res["name"] == "level"
        assert sound_res["source_id"] == sound_res["ref_id"]
        assert sound_res["painted"] >= 2 * sound_res["dpr"]

        browser.close()
    assert not errors, errors
