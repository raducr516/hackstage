"""B12: pagina Cifre.

Verifică: fila „Cifre” din bara de sus; cifrele din contract arătate exact cum vin din `fixtures/figures.json`;
cifrele calculate în interfață (cu n); originea datelor (exemple inventate / live / fără stare); graficul
suprapunerii cu harta „cele mai reluate momente” pe exemplul din repo (`docs/adevar/exemplu.reluate.json`,
care se declară inventat), cu numărul de vârfuri acoperite calculat de mână mai jos; fișierul respins;
stările fără date (fără stare, seară live goală); aspectul la 1920 × 1080 și 1440 × 900.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_screens_b7 import SCREEN_HEALTH_JS

ROOT = Path(__file__).resolve().parents[2]
REPLAYED = ROOT / "docs" / "adevar" / "exemplu.reluate.json"
RESOLUTIONS = [(1920, 1080), (1440, 900)]

READY_JS = ("() => { const s = window.__grefier?.getState().state; return !!s && s.moments.length === 2"
            " && s.clips.length === 3 && s.clock.now_t >= 170; }")


def _fixture(name: str):
    return json.loads((ROOT / "fixtures" / f"{name}.json").read_text())


def _ro(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def _open(p, width=1920, height=1080):
    browser = p.chromium.launch(executable_path=chrome_path())
    page = browser.new_page(viewport={"width": width, "height": height})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return browser, page, errors


def _ready(page, app_url):  # noqa: F811
    page.goto(app_url + "/montaj")
    page.wait_for_function(READY_JS, timeout=20000)
    page.get_by_role("link", name="Cifre").click()
    page.wait_for_selector("[data-testid=space-Cifre]")
    page.evaluate("() => sessionStorage.clear()")
    page.wait_for_timeout(150)


def _tile(page, key: str):
    return page.locator(f"[data-testid=fig-tile][data-key={key}]")


def _expected_hits(offset: float) -> int:
    """Calculul de mână, independent de interfață: primele 3 intervale după intensitate, intersectate cu fazele."""
    rep = json.loads(REPLAYED.read_text())
    peaks = sorted(rep["intervals"], key=lambda i: (-i["intensity"], i["start_s"]))[:3]
    moments = _fixture("moments")
    return sum(any(m["start_t"] < p["end_s"] + offset and m["end_t"] > p["start_s"] + offset for m in moments)
               for p in peaks)


def _health(page) -> list[str]:
    return page.evaluate(OVERLAP_JS)["bad"] + page.evaluate(SCREEN_HEALTH_JS)["bad"]


def test_contract_figures_and_derived(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    figs = _fixture("figures")
    clips = _fixture("clips")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        origin = page.get_by_test_id("figures-origin")
        assert origin.get_attribute("title") == "example" and "inventate" in origin.inner_text()
        for key in ("sources", "shots", "journal_lines", "moments", "clips_ready", "clips_review", "clips_approved"):
            assert _tile(page, key).get_attribute("data-source") == "contract", key
            assert str(figs[key]) in _tile(page, key).inner_text(), key
        for key in ("journal_lag_s", "median_clip_latency_s", "median_render_s"):
            assert f"{_ro(figs[key])} s" in _tile(page, key).inner_text(), key
        # calculate în interfață, cu n
        lat = [c["timings_s"]["latency"] for c in clips if "latency" in c["timings_s"]]
        tot = [c["timings_s"]["total"] for c in clips if "total" in c["timings_s"]]
        p90 = sorted(lat)[max(1, -(-9 * len(lat) // 10)) - 1]
        t = _tile(page, "latency_p90").inner_text()
        assert f"{_ro(p90)} s" in t and f"n = {len(lat)}" in t and "prea puține" in t, t
        t = _tile(page, "work_mean").inner_text()
        assert f"{_ro(sum(tot) / len(tot))} s" in t and f"n = {len(tot)}" in t, t
        per_hour = sum(1 for c in clips if c.get("moment_id")) / (_fixture("clock")["now_t"] / 3600)
        assert _ro(per_hour) in _tile(page, "clips_per_hour").inner_text()
        assert _tile(page, "latency_p90").get_attribute("data-source") == "derived"
        # ce lipsește de la A13 e spus, nu inventat
        assert page.get_by_test_id("a13-item").count() >= 5
        assert "Secunde de captură pierdute" in page.get_by_test_id("a13-missing").inner_text()
        # fără hartă: stare lipsă explicită, fazele tot apar
        assert page.get_by_test_id("overlap-body").get_attribute("data-replayed-kind") == "none"
        assert page.get_by_test_id("replayed-missing").is_visible()
        assert page.locator("[data-testid=moment-span]").count() == 2
        assert page.locator("[data-testid=replayed-bar]").count() == 0
        assert page.get_by_test_id("hits-summary").count() == 0
        assert not errors, errors
        browser.close()


def test_overlap_with_example_map(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    rep = json.loads(REPLAYED.read_text())
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        page.get_by_test_id("replayed-input").set_input_files(str(REPLAYED))
        page.wait_for_selector("[data-testid=hits-summary]")
        body = page.get_by_test_id("overlap-body")
        # exemplul din repo se declară inventat: insigna și nota o spun
        assert body.get_attribute("data-replayed-kind") == "example"
        assert "inventat" in page.get_by_test_id("replayed-status").inner_text()
        assert "nu e un rezultat" in page.get_by_test_id("hits-summary").inner_text()
        assert page.locator("[data-testid=replayed-bar]").count() == len(rep["intervals"])
        ranks = sorted(page.locator("[data-testid=replayed-bar][data-rank]:not([data-rank=''])").evaluate_all(
            "els => els.map(e => e.getAttribute('data-rank'))"))
        assert ranks == ["1", "2", "3"], ranks
        exp = _expected_hits(0.0)
        assert page.get_by_test_id("hits-summary").get_attribute("data-hits") == str(exp)
        assert f"{exp} din 3 vârfuri" in page.get_by_test_id("hits-summary").inner_text()
        assert page.locator("[data-testid=peak-hit-row]").count() == 3
        assert page.locator("[data-testid=peak-hit-row][data-hit='1']").count() == exp
        # decalajul mută harta pe ceasul serii; la +200 s nicio fază nu mai e atinsă
        page.get_by_test_id("replayed-offset").fill("200")
        page.wait_for_timeout(100)
        assert page.get_by_test_id("hits-summary").get_attribute("data-hits") == str(_expected_hits(200.0)) == "0"
        page.get_by_test_id("replayed-offset").fill("0")
        # indicatorul la trecerea cu mouse-ul
        page.locator("[data-testid=moment-span]").first.hover()
        assert "scor" in page.get_by_test_id("overlap-tip").inner_text()
        # harta rămâne după navigare (sessionStorage), apoi se poate scoate
        page.get_by_role("link", name="Montaj").click()
        page.get_by_role("link", name="Cifre").click()
        page.wait_for_selector("[data-testid=hits-summary]")
        page.get_by_test_id("replayed-clear").click()
        assert body.get_attribute("data-replayed-kind") == "none"
        assert not errors, errors
        browser.close()


def test_rejected_file_and_real_map(app_url, tmp_path):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    bad = tmp_path / "rau.reluate.json"
    bad.write_text(json.dumps({"format": "grefier-replayed/1", "duration_s": 100,
                               "intervals": [{"start_s": 10, "end_s": 30, "intensity": 0.5},
                                             {"start_s": 20, "end_s": 40, "intensity": 0.9}]}))
    real = tmp_path / "real.reluate.json"  # formă de fișier real: fără „exemplu” în notă sau adresă
    real.write_text(json.dumps({"format": "grefier-replayed/1", "video": "x.mp4", "duration_s": 180,
                                "url": "https://example.org/v", "accessed": "2026-12-12", "note": "",
                                "intervals": [{"start_s": 85, "end_s": 95, "intensity": 1.0}]}))
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        page.get_by_test_id("replayed-input").set_input_files(str(bad))
        page.wait_for_selector("[data-testid=replayed-error]")
        assert page.get_by_test_id("overlap-body").get_attribute("data-replayed-kind") == "error"
        assert "suprapuneri" in page.get_by_test_id("replayed-error").inner_text()
        assert page.locator("[data-testid=replayed-bar]").count() == 0
        page.get_by_test_id("replayed-input").set_input_files(str(real))
        page.wait_for_selector("[data-testid=hits-summary]")
        assert page.get_by_test_id("overlap-body").get_attribute("data-replayed-kind") == "real"
        assert "nu e un rezultat" not in page.get_by_test_id("hits-summary").inner_text()
        assert page.get_by_test_id("hits-summary").get_attribute("data-hits") == "1"
        assert page.locator("[data-testid=peak-hit-row]").count() == 1
        assert not errors, errors
        browser.close()


EMPTY_LIVE_JS = r"""
() => {
  const g = window.__grefier.getState();
  const b = g.state;
  const st = { ...b, clock: { ...b.clock, mode: 'live', now_t: 12 }, moments: [], clips: [], edits: [], journal: [],
    figures: { sources: 0, shots: 0, journal_lines: 0, moments: 0, clips_ready: 0, clips_review: 0, clips_approved: 0,
      journal_lag_s: null, median_clip_latency_s: null, median_render_s: null } };
  g.apply({ type: 'hello', seq: 0, t: 12, data: st });
}
"""


def test_states_without_data(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        for width, height in RESOLUTIONS:
            browser, page, errors = _open(p, width, height)
            _ready(page, app_url)
            page.evaluate(EMPTY_LIVE_JS)
            page.wait_for_selector("[data-testid=moments-missing]")
            assert page.get_by_test_id("figures-origin").get_attribute("title") == "live"
            for key in ("median_clip_latency_s", "median_render_s", "journal_lag_s", "latency_p90", "work_mean", "clips_per_hour"):
                assert _tile(page, key).get_attribute("data-source") == "missing", key
                assert "lipsește" in _tile(page, key).inner_text(), key
            assert page.locator("[data-testid=moment-span]").count() == 0
            bad = _health(page)
            page.screenshot(path=str(SHOTS / f"cifre-gol-live-{width}x{height}.png"))
            assert not bad, bad
            # fără stare deloc
            page.evaluate("() => window.__grefier.setState({ state: null })")
            page.wait_for_selector("[data-testid=figures-missing]")
            assert page.get_by_test_id("figures-origin").get_attribute("title") == "none"
            assert page.locator("[data-testid=fig-tile]").count() == 0
            bad = _health(page)
            page.screenshot(path=str(SHOTS / f"cifre-fara-stare-{width}x{height}.png"))
            assert not bad, bad
            assert not errors, errors
            browser.close()


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_layout(app_url, width, height):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p, width, height)
        _ready(page, app_url)
        bad = _health(page)
        page.screenshot(path=str(SHOTS / f"cifre-exemplu-{width}x{height}.png"))
        assert not bad, bad
        page.get_by_test_id("replayed-input").set_input_files(str(REPLAYED))
        page.wait_for_selector("[data-testid=hits-summary]")
        # graficul ocupă lățimea lui și nu iese din panou
        box = page.get_by_test_id("overlap-chart").bounding_box()
        panel = page.get_by_test_id("overlap").bounding_box()
        assert box["width"] > 400 and box["x"] + box["width"] <= panel["x"] + panel["width"] + 1
        bad = _health(page)
        page.screenshot(path=str(SHOTS / f"cifre-harta-exemplu-{width}x{height}.png"))
        assert not bad, bad
        assert not errors, errors
        browser.close()
