"""B14 Finisajul pe proiector: 1920×1080 (și 1440×900), spațiere, stări goale, erori, taste rapide și fullscreen."""
from __future__ import annotations

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_screens_b7 import SCREEN_HEALTH_JS, SOLID_YELLOW_JS

ALL_ROUTES = [
    ("/montaj", "montaj"),
    ("/detectare", "detectare"),
    ("/subtitrari", "subtitrari"),
    ("/livrare", "livrare"),
    ("/perete", "perete"),
    ("/setari", "setari"),
    ("/cifre", "cifre"),
]

# Injectează Fullscreen API determinist în headless Chromium (controlabil prin window.__fsAllow).
MOCK_FULLSCREEN_INIT_JS = r"""
(() => {
  window.__fsAllow = true;
  window.__fsDocCalls = 0;
  let fsEl = null;
  Object.defineProperty(document, 'fullscreenElement', {
    configurable: true,
    get: () => fsEl,
  });
  Element.prototype.requestFullscreen = function() {
    if (this === document.documentElement) window.__fsDocCalls += 1;
    if (!window.__fsAllow) {
      return Promise.reject(new DOMException('Fullscreen blocked', 'NotAllowedError'));
    }
    fsEl = this;
    document.dispatchEvent(new Event('fullscreenchange'));
    return Promise.resolve();
  };
  document.exitFullscreen = function() {
    fsEl = null;
    document.dispatchEvent(new Event('fullscreenchange'));
    return Promise.resolve();
  };
})();
"""


@pytest.mark.parametrize("width,height", [(1920, 1080), (1440, 900)])
def test_projector_layout_all_routes_b14(app_url, width: int, height: int):  # noqa: F811
    """Verifică spațierea, alinierea, font ≥ 13px, TopBar și regula accentului pe toate cele 7 spații."""
    pw = pytest.importorskip("playwright.sync_api")
    SHOTS.mkdir(parents=True, exist_ok=True)
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": width, "height": height})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(300)

        for route, slug in ALL_ROUTES:
            page.goto(app_url + route)
            page.wait_for_selector("main", timeout=10000)
            if route == "/montaj":
                page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=15000)
            elif route == "/subtitrari":
                page.wait_for_selector("[data-testid=subtitles-apply]", timeout=15000)
            page.wait_for_timeout(250)

            ov = page.evaluate(OVERLAP_JS)
            hl = page.evaluate(SCREEN_HEALTH_JS)
            if width == 1920:
                page.screenshot(path=str(SHOTS / f"b14-{slug}-{width}x{height}.png"))
            assert not ov["bad"], f"{route} {width}x{height} overlap:\n" + "\n".join(ov["bad"])
            assert not hl["bad"], f"{route} {width}x{height} health:\n" + "\n".join(hl["bad"])

            yellow = page.evaluate(SOLID_YELLOW_JS)
            if route == "/montaj":
                assert len(yellow) == 1 and yellow[0]["testid"] == "approve", yellow
            elif route == "/subtitrari":
                assert len(yellow) == 1 and yellow[0]["testid"] == "subtitles-apply", yellow
            elif route in ("/detectare", "/livrare", "/cifre"):
                assert yellow == [], f"{route} {width}x{height}: {yellow}"

        browser.close()
    assert not errors, errors


def test_empty_states_projector_b14(app_url):  # noqa: F811
    """Verifică stările goale pe 1920×1080 fără suprapuneri și fără erori de consolă."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        # Ultimul eveniment din exemplu este figures.updated.
        page.wait_for_function("window.__greffier.getState().state?.figures.sources === 3", timeout=15000)

        def apply_empty_state() -> None:
            page.evaluate(r"""
            () => {
              const s = window.__greffier.getState().state;
              const emptyState = {
                ...s,
                sources: [],
                segments: [],
                shots: [],
                beats: [],
                signals: { series: [] },
                journal: [],
                moments: [],
                edits: [],
                clips: [],
                profiles: [],
                figures: {
                  ...s.figures,
                  sources: 0, shots: 0, journal_lines: 0, moments: 0,
                  clips_ready: 0, clips_review: 0, clips_approved: 0,
                  journal_lag_s: null, median_clip_latency_s: null, median_render_s: null,
                },
              };
              window.__greffier.setState({ state: emptyState, selectedClipId: null, selectedMomentId: null });
            }
            """)

        # /montaj gol
        apply_empty_state()
        page.wait_for_timeout(200)
        assert page.get_by_test_id("error-boundary").count() == 0, (
            page.get_by_test_id("error-boundary-message").inner_text()
            if page.get_by_test_id("error-boundary").count() > 0 else "error-boundary"
        )
        page.wait_for_selector("[data-testid=sources-empty]", timeout=5000)
        assert page.get_by_test_id("clips-empty").is_visible()
        assert page.get_by_test_id("why-empty").is_visible()
        assert page.get_by_test_id("moments-empty").is_visible()
        assert not page.evaluate(OVERLAP_JS)["bad"]
        assert not page.evaluate(SCREEN_HEALTH_JS)["bad"]

        # Navighează prin taste rapide ca starea goală din store să rămână în SPA
        for key, testid in [
            ("4", "delivery-empty-queue"),
            ("6", "setari-empty-profile"),
        ]:
            page.keyboard.press(key)
            page.wait_for_selector(f"[data-testid={testid}]", timeout=5000)
            assert not page.evaluate(OVERLAP_JS)["bad"]
            assert not page.evaluate(SCREEN_HEALTH_JS)["bad"]

        # Celelalte spații goale: Detectare (2), Subtitrări (3), Perete (5), Cifre (7)
        for key in ("2", "3", "5", "7"):
            page.keyboard.press(key)
            page.wait_for_timeout(150)
            assert not page.evaluate(OVERLAP_JS)["bad"]
            assert not page.evaluate(SCREEN_HEALTH_JS)["bad"]

        browser.close()
    assert not errors, errors


def test_error_states_and_boundary_b14(app_url):  # noqa: F811
    """Verifică bannerul de conexiune căzută, bannerul de proces căzut și ErrorBoundary."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(800)

        # 1. Server deconectat -> LinkBanner cu buton „Reîncearcă acum”
        page.evaluate(r"""
        () => window.__greffier.setState({
          link: 'closed',
          lastError: 'Serverul nu răspunde (http://127.0.0.1:8701). Reîncerc…',
        })
        """)
        page.wait_for_selector("[data-testid=link-banner]", timeout=5000)
        assert page.get_by_test_id("link-retry-btn").is_visible()

        # 2. Reconectat, dar proces căzut -> process-error-banner
        page.evaluate(r"""
        () => {
          const s = window.__greffier.getState().state;
          const procs = s.processes.map((p, i) => i === 0 ? { ...p, state: 'failed', message: 'disc plin' } : p);
          window.__greffier.setState({ link: 'open', lastError: null, state: { ...s, processes: procs } });
        }
        """)
        page.wait_for_selector("[data-testid=process-error-banner]", timeout=5000)
        assert "disc plin" in page.get_by_test_id("process-error-banner").inner_text()

        # 3. Eroare neașteptată în randarea unei rute -> ErrorBoundary prinde fără să șteargă TopBar
        page.evaluate(r"""
        () => {
          const s = window.__greffier.getState().state;
          window.__savedStateB14 = s;
          // Corupem `figures` pe /cifre ca să declanșăm ErrorBoundary în randarea rutei
          window.__greffier.setState({ state: { ...s, figures: null } });
        }
        """)
        page.keyboard.press("7")
        page.wait_for_selector("[data-testid=error-boundary]", timeout=5000)
        assert page.get_by_test_id("topbar").is_visible()
        assert page.get_by_test_id("error-boundary-retry").is_visible()

        # Reparăm starea și apăsăm „Reîncarcă ecranul”
        page.evaluate("() => window.__greffier.setState({ state: window.__savedStateB14 })")
        page.get_by_test_id("error-boundary-retry").click()
        page.wait_for_selector("[data-testid=fig-tile]", timeout=5000)

        browser.close()


def test_hotkeys_and_modal_isolation_b14(app_url):  # noqa: F811
    """Verifică 1–7, ?, J/K, blocarea A/R/M în spatele dialogurilor (Ajutor + QR) și păstrarea tastării în input."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(1200)

        # 1. J / K schimbă clipul selectat în Program
        first_clip = page.get_by_test_id("panel-program").get_attribute("data-clip-id")
        page.keyboard.press("j")
        page.wait_for_timeout(100)
        second_clip = page.get_by_test_id("panel-program").get_attribute("data-clip-id")
        assert second_clip and second_clip != first_clip, (first_clip, second_clip)
        page.keyboard.press("k")
        page.wait_for_timeout(100)
        assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == first_clip

        # 2. Dialogul „Taste rapide” (?) blochează A / R / M / J / 2 către Program și Timeline
        before_snapshot = page.evaluate(r"""
        () => {
          const g = window.__greffier.getState();
          return {
            clipStatuses: g.state.clips.map(c => `${c.id}:${c.status}`),
            journalLen: g.state.journal.length,
            selectedClipId: g.selectedClipId,
          };
        }
        """)
        page.keyboard.press("?")
        page.wait_for_selector("[data-testid=shortcuts-dialog]", timeout=5000)
        for leaked_key in ("a", "r", "m", "j", "2"):
            page.keyboard.press(leaked_key)
        page.wait_for_timeout(150)
        after_shortcuts = page.evaluate(r"""
        () => {
          const g = window.__greffier.getState();
          return {
            clipStatuses: g.state.clips.map(c => `${c.id}:${c.status}`),
            journalLen: g.state.journal.length,
            selectedClipId: g.selectedClipId,
          };
        }
        """)
        assert after_shortcuts == before_snapshot, (before_snapshot, after_shortcuts)
        assert page.url.endswith("/montaj")
        page.keyboard.press("Escape")
        assert page.get_by_test_id("shortcuts-dialog").count() == 0

        # 3. Dialogul QR blochează A / R / M, dar permite tastarea în câmpurile <input> din dialog
        page.get_by_test_id("topbar-qr-btn").click()
        page.wait_for_selector("[role=dialog][aria-modal=true]", timeout=5000)
        for leaked_key in ("a", "r", "m"):
            page.keyboard.press(leaked_key)
        page.wait_for_timeout(150)
        after_qr = page.evaluate(r"""
        () => {
          const g = window.__greffier.getState();
          return {
            clipStatuses: g.state.clips.map(c => `${c.id}:${c.status}`),
            journalLen: g.state.journal.length,
          };
        }
        """)
        assert after_qr["clipStatuses"] == before_snapshot["clipStatuses"]
        assert after_qr["journalLen"] == before_snapshot["journalLen"]

        # Tastarea într-un input din dialogul QR nu este blocată
        qr_input = page.locator("[role=dialog][aria-modal=true] input").first
        if qr_input.count() > 0:
            qr_input.click()
            page.keyboard.type("arm")
            assert "arm" in qr_input.input_value()
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)

        # 4. Tastele 1–7 navighează între toate cele 7 spații
        expected_routes = [
            ("2", "/detectare"),
            ("3", "/subtitrari"),
            ("4", "/livrare"),
            ("5", "/perete"),
            ("6", "/setari"),
            ("7", "/cifre"),
            ("1", "/montaj"),
        ]
        for key, path in expected_routes:
            page.keyboard.press(key)
            page.wait_for_timeout(80)
            actual = page.evaluate("() => ({ path: window.location.pathname, active: document.activeElement?.tagName, modal: document.querySelectorAll('[role=dialog][aria-modal=true]').length })")
            assert actual["path"] == path, f"key={key} expected={path} got={actual}"

        # 5. Într-un input de căutare (Detectare), tastele rapide sunt ignorate
        page.keyboard.press("2")
        page.wait_for_url("**/detectare", timeout=5000)
        search_input = page.locator("main input").first
        search_input.click()
        page.keyboard.type("1?f")
        assert search_input.input_value() == "1?f"
        assert "/detectare" in page.url
        assert page.get_by_test_id("shortcuts-dialog").count() == 0

        browser.close()
    assert not errors, errors


def test_fullscreen_and_perete_no_double_f_b14(app_url):  # noqa: F811
    """Verifică fullscreen nativ, refuzul sincer al API-ului, pornirea cu ?fullscreen=1 și lipsa F dublu în /perete."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        context.add_init_script(MOCK_FULLSCREEN_INIT_JS)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 1. Fullscreen nativ prin tasta F și prin butonul din TopBar
        page.goto(app_url + "/montaj")
        page.wait_for_selector("[data-testid=topbar-fullscreen-btn]", timeout=15000)
        assert page.get_by_test_id("workspace-root").get_attribute("data-fullscreen") == "false"

        page.keyboard.press("f")
        page.wait_for_function(
            "document.querySelector('[data-testid=workspace-root]')?.getAttribute('data-fullscreen') === 'true'",
            timeout=5000,
        )
        assert page.get_by_test_id("topbar-fullscreen-btn").get_attribute("aria-pressed") == "true"

        page.keyboard.press("f")
        page.wait_for_function(
            "document.querySelector('[data-testid=workspace-root]')?.getAttribute('data-fullscreen') === 'false'",
            timeout=5000,
        )

        # 2. Când Fullscreen API respinge, NU declarăm fals fullscreen și afișăm mesaj sincer
        page.evaluate("() => { window.__fsAllow = false; }")
        page.get_by_test_id("topbar-fullscreen-btn").click()
        page.wait_for_selector("[data-testid=fullscreen-error-banner]", timeout=5000)
        assert page.get_by_test_id("workspace-root").get_attribute("data-fullscreen") == "false"

        # 3. Pe /perete, tasta F NU declanșează document.documentElement.requestFullscreen (fără F dublu)
        page.evaluate("() => { window.__fsAllow = true; window.__fsDocCalls = 0; }")
        page.keyboard.press("5")
        page.wait_for_url("**/perete", timeout=5000)
        page.wait_for_selector("[data-testid=perete-page]", timeout=5000)
        page.keyboard.press("f")
        page.wait_for_timeout(150)
        assert page.get_by_test_id("perete-page").get_attribute("data-fullscreen") == "true"
        assert page.evaluate("() => window.__fsDocCalls") == 0
        page.keyboard.press("f")
        page.wait_for_timeout(150)
        assert page.get_by_test_id("perete-page").get_attribute("data-fullscreen") == "false"

        # 4. Pornire cu ?fullscreen=1 când browserul blochează cererea automată -> bara de pornire
        page2 = context.new_page()
        page2.add_init_script("window.__fsAllow = false;")
        page2.goto(app_url + "/montaj?fullscreen=1")
        page2.wait_for_selector("[data-testid=fullscreen-start-prompt]", timeout=15000)
        assert page2.get_by_test_id("workspace-root").get_attribute("data-fullscreen") == "false"

        # După ce utilizatorul apasă butonul și browserul permite -> intră pe tot ecranul și ascunde bara
        page2.evaluate("() => { window.__fsAllow = true; }")
        page2.get_by_test_id("fullscreen-start-btn").click()
        page2.wait_for_function(
            "document.querySelector('[data-testid=workspace-root]')?.getAttribute('data-fullscreen') === 'true'",
            timeout=5000,
        )
        assert page2.get_by_test_id("fullscreen-start-prompt").count() == 0

        browser.close()
    assert not errors, errors
