"""B11: Livrare, Setări, Starea surselor, „Adaugă o cameră” și fluxul „Trimite o filmare” pe telefon.

Verifică:
- numele serii din contract 0.12.0 (`ShowClock.name`) în bara de sus, fără suprapuneri la 1440×900 și 1920×1080;
- Livrare: coada pe stări, etichetele de drepturi, blocarea descărcării și excluderea din kit pentru
  „material organizator: doar previzualizare”, kitul serii doar cu clipuri aprobate și permise + texte, QR;
- Setări: profil (ponderi, praguri, lungimi, cadre împrumutate), stil, plafon și moduri de cost; fără
  succes fictiv când serverul nu are ruta (404);
- Starea surselor: decalaj, încredere, derivă (din jurnal) și goluri de captură (din segmente);
- Dialog „Adaugă o cameră” (desktop) și „Trimite o filmare” (telefon, 390×844) după contract 0.12.0 §10,
  cu drepturi, progres, aliniere, dublură (`same_picture`), confirmare (`added`) și eșec (`refused` / 404);
- fără jargon tehnic în interfață; capturi desktop 1440×900, 1920×1080 și mobil 390×844.
"""
from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_screens_b7 import SCREEN_HEALTH_JS

ROOT = Path(__file__).resolve().parents[2]
RESOLUTIONS = [(1920, 1080), (1440, 900)]

READY_JS = (
    "() => { const s = window.__greffier?.getState().state; return !!s && s.moments.length === 2"
    " && s.clips.length === 4 && s.clock.now_t >= 170; }"
)

JARGON = (
    "A10", "A11", "A12", "A13", "B11", "404", "405", "HTTP", "JSON", "WebSocket",
    "endpoint", "fixtures", "contract", "offset_s", "sync_confidence", "drift_ms",
    "source_id", "upload_id", "organizer_preview", "written_consent", "same_picture",
    "borrowed_shots", "ready_min_score",
)


def _fixture(name: str):
    return json.loads((ROOT / "fixtures" / f"{name}.json").read_text())


def _open(p, width=1920, height=1080):
    browser = p.chromium.launch(executable_path=chrome_path())
    page = browser.new_page(viewport={"width": width, "height": height})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return browser, page, errors


def _no_jargon(page, selector="main"):
    text = page.locator(selector).inner_text()
    found = [w for w in JARGON if w in text]
    assert not found, f"jargon tehnic în interfață ({selector}): {found}"


def _push_state(page, patch: dict):
    page.evaluate(
        """(patch) => {
          const g = window.__greffier.getState();
          const base = g.state;
          const next = {
            ...base,
            ...patch,
            clock: { ...base.clock, ...(patch.clock || {}) },
            cost: { ...base.cost, ...(patch.cost || {}) },
          };
          g.apply({ type: 'hello', seq: 0, t: next.clock.now_t, data: next });
        }""",
        patch,
    )
    page.wait_for_timeout(120)


def test_topbar_evening_name_and_tabs(app_url):  # noqa: F811
    """Numele serii (`clock.name`, 0.12.0) apare în bara de sus, iar fila Setări încape la 1440 și 1920."""
    clock_fx = _fixture("clock")
    with sync_playwright() as p:
        for w, h in RESOLUTIONS:
            browser, page, errors = _open(p, w, h)
            try:
                page.goto(app_url + "/montaj")
                page.wait_for_function(READY_JS, timeout=20000)
                name_el = page.get_by_test_id("evening-name")
                assert name_el.inner_text().strip() == clock_fx["name"]
                assert page.get_by_role("link", name="Setări").is_visible()
                assert page.get_by_role("link", name="Livrare").is_visible()

                # Schimbare live de nume prin eveniment `clock`
                page.evaluate(
                    """() => {
                      const g = window.__greffier.getState();
                      g.apply({
                        type: 'clock', seq: 99, t: g.state.clock.now_t,
                        data: { ...g.state.clock, name: 'Before You Accuse Me: trei camere și mixul' }
                      });
                    }""",
                )
                assert "Before You Accuse Me" in name_el.inner_text()

                overlaps = page.evaluate(OVERLAP_JS)
                assert not overlaps["bad"], f"suprapuneri în bara de sus la {w}×{h}: {overlaps}"
                health = page.evaluate(SCREEN_HEALTH_JS)
                assert not health["bad"], f"probleme de sănătate ecran la {w}×{h}: {health}"
                assert not errors
            finally:
                browser.close()


def test_livrare_queue_rights_kit_and_qr(app_url):  # noqa: F811
    """Livrare: coadă pe stări, drepturi, kit doar clipuri aprobate și permise + texte, QR și capturi."""
    base_clips = _fixture("clips")
    clips_mixed = [
        {**base_clips[0], "id": "clip-own", "status": "approved", "rights": "own",
         "texts": {**base_clips[0]["texts"], "top_text": "Drop-ul propriu", "post_text": "Drop-ul serii. Montat automat cu AI."}},
        {**base_clips[1], "id": "clip-consent", "status": "approved", "rights": "written_consent",
         "texts": {**base_clips[1]["texts"], "top_text": "Solo chitară", "post_text": "Cu acord scris. Montat automat cu AI."}},
        {**base_clips[0], "id": "clip-org", "status": "approved", "rights": "organizer_preview",
         "texts": {**base_clips[0]["texts"], "top_text": "Cadru organizator", "post_text": "Nu intră în kit."}},
        {**base_clips[1], "id": "clip-ready", "status": "ready", "rights": "own"},
        {**base_clips[2], "id": "clip-rend", "status": "rendering", "rights": "own"},
    ]

    with sync_playwright() as p:
        for w, h in RESOLUTIONS:
            browser, page, errors = _open(p, w, h)
            try:
                page.goto(app_url + "/montaj")
                page.wait_for_function(READY_JS, timeout=20000)
                page.get_by_role("link", name="Livrare").click()
                page.wait_for_selector("[data-testid=space-Livrare]")

                _push_state(page, {"clips": clips_mixed})

                # Toate 5 clipurile în coadă
                assert page.locator("[data-testid=delivery-clip-card]").count() == 5

                # Filtrare după stare
                page.get_by_test_id("delivery-filter-approved").click()
                assert page.locator("[data-testid=delivery-clip-card]").count() == 3
                page.get_by_test_id("delivery-filter-all").click()

                # Clipul organizatorului NU are buton de descărcare și afișează blocajul
                org_card = page.locator("[data-testid=delivery-clip-card][data-clip-id=clip-org]")
                assert org_card.locator("[data-testid=delivery-download-btn]").count() == 0
                assert org_card.get_by_test_id("delivery-rights-block").is_visible()

                # Clipul propriu ARE buton de descărcare
                own_card = page.locator("[data-testid=delivery-clip-card][data-clip-id=clip-own]")
                assert own_card.locator("[data-testid=delivery-download-btn]").count() == 1

                # Kitul serii are STRICT cele 2 clipuri aprobate și permise (own + written_consent)
                kit_items = page.locator("[data-testid=delivery-kit-item]")
                assert kit_items.count() == 2
                kit_ids = [kit_items.nth(i).get_attribute("data-clip-id") for i in range(2)]
                assert set(kit_ids) == {"clip-own", "clip-consent"}
                assert page.get_by_test_id("delivery-kit-blocked-note").is_visible()
                assert "Montat automat cu AI" in page.get_by_test_id("delivery-kit").inner_text()

                # QR existent funcționează din Livrare
                assert page.get_by_test_id("delivery-qr-card").is_visible()
                page.get_by_test_id("delivery-open-qr").click()
                assert page.get_by_test_id("phone-qr-dialog").is_visible()
                page.get_by_test_id("phone-qr-close").click()

                _no_jargon(page)
                health = page.evaluate(SCREEN_HEALTH_JS)
                assert not health["bad"], f"probleme ecran la {w}×{h}: {health}"
                overlaps = page.evaluate(OVERLAP_JS)
                assert not overlaps["bad"], f"suprapuneri la {w}×{h}: {overlaps}"
                assert not errors

                page.screenshot(path=str(SHOTS / f"livrare-{w}x{h}.png"))
            finally:
                browser.close()


def test_setari_profiles_cost_and_source_health(app_url):  # noqa: F811
    """Setări: profil, stil, cost/moduri (fără succes fictiv la 404), starea surselor (decalaj, derivă, goluri)."""
    sources_fx = _fixture("sources")
    segments_with_gap = [
        {"source_id": "src-close", "index": 0, "start_t": 0.0, "end_t": 10.0, "file": "/media/sources/src-close/archive/0.ts", "track": "archive"},
        {"source_id": "src-close", "index": 1, "start_t": 16.0, "end_t": 26.0, "file": "/media/sources/src-close/archive/1.ts", "track": "archive"},
        {"source_id": "src-wide", "index": 0, "start_t": 0.0, "end_t": 10.0, "file": "/media/sources/src-wide/archive/0.ts", "track": "archive"},
        {"source_id": "src-wide", "index": 1, "start_t": 10.0, "end_t": 20.0, "file": "/media/sources/src-wide/archive/1.ts", "track": "archive"},
    ]
    journal_with_drift = [
        {"seq": 900, "t": 175.0, "kind": "system", "source_id": "src-close", "angle": None,
         "text": "Deriva sursei Cameră scenă: +52,4 ms.", "values": {"drift_ms": 52.4}, "confidence": 1.0, "source_t": None},
    ]

    with sync_playwright() as p:
        for w, h in RESOLUTIONS:
            browser, page, errors = _open(p, w, h)
            try:
                page.goto(app_url + "/montaj")
                page.wait_for_function(READY_JS, timeout=20000)
                page.get_by_role("link", name="Setări").click()
                page.wait_for_selector("[data-testid=space-Setari]")

                _push_state(page, {
                    "sources": sources_fx,
                    "segments": segments_with_gap,
                    "journal": journal_with_drift,
                })

                # Profiluri din contract (Label și UGC)
                assert page.get_by_test_id("profile-select-label").is_visible()
                assert page.get_by_test_id("profile-select-ugc").is_visible()

                # Schimbare profil la UGC + aplicare împotriva serverului fără rută (404) -> mesaj onest, NU aplicat fals
                page.get_by_test_id("profile-select-ugc").click()
                assert page.get_by_test_id("profile-borrowed-shots").is_checked()
                page.get_by_test_id("profile-apply-btn").click()
                banner = page.get_by_test_id("profile-banner")
                banner.wait_for(state="visible", timeout=5000)
                assert "nu permite încă" in banner.inner_text().lower()
                assert page.get_by_test_id("profile-draft-badge").is_visible()

                # Schimbare mod cost împotriva serverului fără rută (404) -> modul activ rămâne cel al serverului
                page.get_by_test_id("cost-mode-recorded").click()
                page.get_by_test_id("cost-apply-btn").click()
                c_banner = page.get_by_test_id("cost-banner")
                c_banner.wait_for(state="visible", timeout=5000)
                assert "nu permite încă" in c_banner.inner_text().lower()
                assert "Scor local" in page.get_by_test_id("cost-active-mode").inner_text()

                # Starea surselor: decalaj, încredere, derivă și goluri de captură
                close_card = page.locator("[data-testid=source-health-card][data-source-id=src-close]")
                assert "+1,37 s" in close_card.get_by_test_id("source-health-offset").inner_text()
                assert "6,8" in close_card.get_by_test_id("source-health-confidence").inner_text()
                assert "+52,4 ms" in close_card.get_by_test_id("source-health-drift").inner_text()
                assert "1 (6,0 s)" in close_card.get_by_test_id("source-health-gaps").inner_text()
                assert "00:10–00:16" in close_card.get_by_test_id("source-health-gap-list").inner_text()

                wide_card = page.locator("[data-testid=source-health-card][data-source-id=src-wide]")
                assert "fără goluri" in wide_card.get_by_test_id("source-health-gaps").inner_text()

                _no_jargon(page)
                health = page.evaluate(SCREEN_HEALTH_JS)
                assert not health["bad"], f"probleme ecran la {w}×{h}: {health}"
                overlaps = page.evaluate(OVERLAP_JS)
                assert not overlaps["bad"], f"suprapuneri la {w}×{h}: {overlaps}"
                assert not errors

                page.screenshot(path=str(SHOTS / f"setari-{w}x{h}.png"))
            finally:
                browser.close()


def test_add_angle_dialog_contract_and_404(app_url, tmp_path):  # noqa: F811
    """Dialog „Adaugă o cameră” (desktop): fără istoric sau selector de drepturi, eșec onest pe 404, flux contractual §10."""
    uploads_fx = _fixture("uploads")
    events_fx = _fixture("upload_events")
    sample_file = tmp_path / "unghi-balcon.mp4"
    sample_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 1024)

    with sync_playwright() as p:
        for w, h in RESOLUTIONS:
            browser, page, errors = _open(p, w, h)
            try:
                page.goto(app_url + "/montaj")
                page.wait_for_function(READY_JS, timeout=20000)
                page.get_by_test_id("montaj-add-angle-btn").click()
                dialog = page.get_by_test_id("add-angle-dialog")
                dialog.wait_for(state="visible")

                assert "Adaugă o cameră" in dialog.inner_text()
                assert dialog.locator("input[type=radio]").count() == 0
                assert dialog.get_by_test_id("add-angle-history").count() == 0
                assert page.get_by_test_id("add-angle-submit").is_disabled()
                page.get_by_test_id("add-angle-file").set_input_files(str(sample_file))
                assert page.get_by_test_id("add-angle-submit").is_enabled()

                # 1. Server live fără A12 (404): eroare onestă, fără succes fictiv
                page.get_by_test_id("add-angle-submit").click()
                err_box = page.get_by_test_id("add-angle-error")
                err_box.wait_for(state="visible", timeout=5000)
                assert "nu este pornită încă" in err_box.inner_text().lower()

                # 2. Flux contractual complet (POST 201 + PUT 202 + evenimentele din fixtures/upload_events.json)
                captured_post = {}

                def handle_uploads(route):
                    req = route.request
                    if req.method == "POST":
                        captured_post["body"] = req.post_data_json
                        route.fulfill(
                            status=201,
                            content_type="application/json",
                            body=json.dumps({
                                "upload_id": "upload-0001",
                                "put_url": "/api/uploads/upload-0001/file",
                                "max_bytes": 4_000_000_000,
                            }),
                        )
                    else:
                        route.continue_()

                def handle_put(route):
                    route.fulfill(
                        status=202,
                        content_type="application/json",
                        body=json.dumps(events_fx[5]["data"]),  # checking
                    )

                page.route("**/api/uploads", handle_uploads)
                page.route("**/api/uploads/upload-0001/file", handle_put)

                page.get_by_test_id("add-angle-select").select_option("wide")
                page.get_by_test_id("add-angle-name").fill("Balconul din stânga")
                page.get_by_test_id("add-angle-submit").click()

                active = page.get_by_test_id("add-angle-active-result")
                active.wait_for(state="visible", timeout=5000)
                assert captured_post["body"]["origin"] == "desktop"
                assert captured_post["body"]["rights"] == "own"
                assert captured_post["body"]["angle"] == "wide"

                # Redăm evenimentele contractuale pentru upload-0001 (aligned -> added) + toate stările din fixtures/uploads.json
                page.evaluate(
                    """({ events, uploads }) => {
                      const g = window.__greffier.getState();
                      for (const ev of events) g.apply(ev);
                      for (const u of uploads) {
                        if (u.id !== 'upload-0001') {
                          g.apply({ type: 'upload.updated', seq: 200, t: 170, data: u });
                        }
                      }
                    }""",
                    {"events": events_fx, "uploads": uploads_fx},
                )
                page.wait_for_timeout(150)

                # Verificăm confirmarea (`added`), dublura (`same_picture`) și refuzul (`refused`)
                assert "+84,60 s" in active.inner_text()
                assert "7,4" in active.inner_text()
                assert active.get_by_test_id("upload-added-detail").is_visible()

                assert dialog.get_by_test_id("upload-item").count() == 1
                close = dialog.get_by_role("button", name="Închide încărcarea")
                assert close.count() == 0
                for item in uploads_fx[2:4]:
                    page.evaluate("""u => window.__greffier.getState().apply({
                        type: 'upload.updated', seq: 202, t: 170, data: {...u, id: 'upload-0001'}
                    })""", item)
                    if item["status"] == "same_picture":
                        assert "0,97" in active.get_by_test_id("upload-duplicate-detail").inner_text()
                assert "refuzat" in active.inner_text().lower()
                page.route("**/api/uploads/upload-0001", lambda r: r.fulfill(json={"upload_id": "upload-0001"}))
                with page.expect_request("**/api/uploads/upload-0001") as req:
                    close.click()
                assert req.value.method == "DELETE"
                active.wait_for(state="detached")
                assert close.count() == 0

                _no_jargon(page, "[data-testid=add-angle-dialog]")
                assert not errors

                page.screenshot(path=str(SHOTS / f"adauga-unghi-{w}x{h}.png"))
            finally:
                browser.close()


def test_phone_upload_flow_mobile(app_url, tmp_path):  # noqa: F811
    """Fluxul „Trimite o filmare” pe telefon (390×844): drepturi „al nostru”, 404 onest, dublură/refuz/adăugat."""
    uploads_fx = _fixture("uploads")
    events_fx = _fixture("upload_events")
    sample_file = tmp_path / "IMG_4480.MOV"
    sample_file.write_bytes(b"\x00\x00\x00\x18ftypqt  " + b"1" * 1024)

    with sync_playwright() as p:
        browser, page, errors = _open(p, 390, 844)
        try:
            page.goto(app_url + "/telefon")
            page.wait_for_function(READY_JS, timeout=20000)

            page.get_by_test_id("phone-upload-open").click()
            drawer = page.get_by_test_id("phone-upload-drawer")
            drawer.wait_for(state="visible")

            assert page.get_by_test_id("phone-upload-rights-check").count() == 0
            assert page.get_by_test_id("phone-upload-submit").is_disabled()
            page.get_by_test_id("phone-upload-file").set_input_files(str(sample_file))
            assert page.get_by_test_id("phone-upload-submit").is_enabled()

            # 404 real -> eroare onestă
            page.get_by_test_id("phone-upload-submit").click()
            err = page.get_by_test_id("phone-upload-error")
            err.wait_for(state="visible", timeout=5000)
            assert "nu este pornită încă" in err.inner_text().lower()

            # Mock contractual POST 201 + PUT 202 + evenimente de telefon din fixtures/upload_events.json
            captured = {}

            def handle_uploads(route):
                if route.request.method == "POST":
                    captured["body"] = route.request.post_data_json
                    route.fulfill(
                        status=201,
                        content_type="application/json",
                        body=json.dumps({
                            "upload_id": "upload-0004",
                            "put_url": "/api/uploads/upload-0004/file",
                            "max_bytes": 4_000_000_000,
                        }),
                    )
                else:
                    route.continue_()

            def handle_put(route):
                route.fulfill(
                    status=202,
                    content_type="application/json",
                    body=json.dumps({**events_fx[9]["data"], "status": "checking", "message": "Primit. Se verifică."}),
                )

            page.route("**/api/uploads", handle_uploads)
            page.route("**/api/uploads/upload-0004/file", handle_put)

            page.get_by_test_id("phone-upload-name").fill("Telefonul lui Andrei")
            page.get_by_test_id("phone-upload-submit").click()
            page.get_by_test_id("phone-upload-active").wait_for(state="visible", timeout=5000)

            assert captured["body"]["origin"] == "phone"
            assert captured["body"]["rights"] == "own"

            # Empingem stările de telefon din contract (refused, aligned, uploading)
            page.evaluate(
                """({ events, uploads }) => {
                  const g = window.__greffier.getState();
                  for (const ev of events) {
                    if (ev.data.id === 'upload-0004' || ev.data.upload_id === 'upload-0004') g.apply(ev);
                  }
                  for (const u of uploads) {
                    if (u.origin === 'phone' && u.id !== 'upload-0004') {
                      g.apply({ type: 'upload.updated', seq: 210, t: 175, data: u });
                    }
                  }
                }""",
                {"events": events_fx, "uploads": uploads_fx},
            )
            page.wait_for_timeout(150)

            active = page.get_by_test_id("phone-upload-active")
            assert "refuzat" in active.inner_text().lower()
            assert "nu se potrivește" in active.inner_text().lower()
            assert drawer.locator("[data-testid=phone-upload-item]").count() >= 2

            _no_jargon(page, "[data-testid=phone-upload-drawer]")
            overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert overflow <= 1, f"overflow orizontal pe mobil: {overflow}"
            assert not errors

            page.screenshot(path=str(SHOTS / "telefon-filmare-390x844.png"))
        finally:
            browser.close()


def test_remove_camera_and_ended_thumbnail(app_url):
    with sync_playwright() as p:
        browser, page, errors = _open(p, 1440, 900)
        try:
            page.goto(app_url + "/montaj")
            page.wait_for_function(READY_JS, timeout=20000)
            page.route("**/camera.svg*", lambda r: r.fulfill(
                content_type="image/svg+xml",
                body='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90"><rect width="160" height="90" fill="green"/></svg>'))
            camera = page.evaluate("""() => {
              const g = window.__greffier.getState(), s = g.state.sources[1];
              g.apply({type:'source.updated',seq:400,t:170,data:{...s,angle:'unknown',capture_state:'ended'}});
              g.apply({type:'shot.added',seq:401,t:170,data:{...g.state.shots[0],source_id:s.id,
                id:'test-shot',angle:'wide',end_t:999,thumbnail:'/camera.svg'}});
              return s.id;
            }""")
            monitor = page.get_by_test_id("monitor-" + camera)
            monitor.locator("img").wait_for()
            assert monitor.locator("img").evaluate("img => img.decode().then(() => img.naturalWidth)") == 160
            assert "02 larg" in monitor.inner_text()
            monitor.click()
            remove = monitor.get_by_role("button", name="Scoate camera")
            requests = []

            def handle(route):
                requests.append(route.request.method)
                if len(requests) == 1:
                    route.fulfill(status=409, json={"error": {"code": "invalid_state", "message": "Camera este referința."}})
                else:
                    route.fulfill(json={"source_id": camera})

            page.route("**/api/sources/" + camera, handle)
            page.once("dialog", lambda d: d.dismiss())
            remove.click()
            assert not requests
            page.on("dialog", lambda d: d.accept())
            remove.click()
            assert monitor.get_by_role("alert").inner_text() == "Camera este referința."
            remove.click()
            monitor.wait_for(state="detached", timeout=3000)
            assert requests == ["DELETE", "DELETE"]
            page.evaluate("""id => {
              const g = window.__greffier.getState();
              for (const source_id of [id,g.state.sources[0].id])
                g.apply({type:'source.removed',seq:410,t:171,data:{source_id}});
            }""", camera)
            assert page.locator(".cameras article").count() == 1
            # trei clipuri ale serii și clipul de rezervă al exemplului (0.20.0)
            assert page.get_by_test_id("clip-row").count() == 4
            assert not errors
        finally:
            browser.close()


def test_upload_removed_during_put(app_url):
    with sync_playwright() as p:
        browser, page, errors = _open(p)
        try:
            page.goto(app_url + "/montaj")
            page.wait_for_function(READY_JS, timeout=20000)
            page.route("**/api/uploads", lambda r: r.fulfill(status=201, json={
                "upload_id": "upload-0042", "put_url": "/api/uploads/upload-0042/file", "max_bytes": 1000,
            }))
            pending = []
            page.route("**/api/uploads/upload-0042/file", lambda r: pending.append(r))
            page.get_by_test_id("montaj-add-angle-btn").click()
            page.get_by_test_id("add-angle-file").set_input_files({
                "name": "camera.mp4", "mimeType": "video/mp4", "buffer": b"test",
            })
            with page.expect_request("**/api/uploads/upload-0042/file"):
                page.get_by_test_id("add-angle-submit").click()
            close = page.get_by_role("button", name="Închide încărcarea")
            close.wait_for(timeout=3000)
            page.evaluate("""() => window.__greffier.getState().apply({
                type: 'upload.removed', seq: 450, t: 170, data: {upload_id: 'upload-0042'}
            })""")
            close.wait_for(state="detached", timeout=3000)
            page.get_by_test_id("add-angle-uploading").wait_for(state="detached", timeout=3000)
            assert page.get_by_test_id("add-angle-submit").is_enabled()
            assert page.get_by_test_id("add-angle-error").count() == 0
            assert not errors
        finally:
            browser.close()
