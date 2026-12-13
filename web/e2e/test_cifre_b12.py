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

READY_JS = ("() => { const s = window.__greffier?.getState().state; return !!s && s.moments.length === 2"
            " && s.clips.length === 4 && s.clock.now_t >= 170; }")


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


def py_peaks(intervals: list[dict], duration: float, n: int = 3) -> list[tuple[float, float, float]]:
    """Regula vârfurilor, scrisă separat de interfață: platouri lipite cu aceeași valoare, strict peste fiecare
    vecin (golul = 0, inclusiv până la marginea filmării; marginea atinsă nu e vecin; fără niciun vecin nu e
    vârf), intensitate peste 0."""
    runs: list[list[float]] = []
    for iv in intervals:
        if runs and abs(iv["start_s"] - runs[-1][1]) <= 1e-3 and iv["intensity"] == runs[-1][2]:
            runs[-1][1] = iv["end_s"]
        else:
            runs.append([iv["start_s"], iv["end_s"], iv["intensity"]])
    out = []
    for k, (a, b, v) in enumerate(runs):
        nb = []
        if k > 0:
            nb.append(runs[k - 1][2] if abs(a - runs[k - 1][1]) <= 1e-3 else 0.0)
        elif a > 1e-3:
            nb.append(0.0)
        if k < len(runs) - 1:
            nb.append(runs[k + 1][2] if abs(runs[k + 1][0] - b) <= 1e-3 else 0.0)
        elif b < duration - 1e-3:
            nb.append(0.0)
        if v > 0 and nb and all(v > x for x in nb):
            out.append((a, b, v))
    return sorted(out, key=lambda p: (-p[2], p[0]))[:n]


def _expected_hits(offset: float) -> int:
    """Calculul de mână, independent de interfață: primele 3 vârfuri, intersectate cu fazele care nu sunt lăsate."""
    rep = json.loads(REPLAYED.read_text())
    peaks = [{"start_s": a, "end_s": b} for a, b, _ in py_peaks(rep["intervals"], rep["duration_s"])]
    moments = [m for m in _fixture("moments") if m["status"] != "dropped"]
    return sum(any(m["start_t"] < p["end_s"] + offset and m["end_t"] > p["start_s"] + offset for m in moments)
               for p in peaks)


JARGON = ("A13", "B12", "Figures", "timings_s", "fixtures", "docs/", "cifre.md", "contract", "moment_id", "mom-")


def _no_jargon(page):
    text = page.locator("main").inner_text()
    found = [w for w in JARGON if w in text]
    assert not found, f"nume interne pe pagina juriului: {found}"


PUSH_JS = r"""
(o) => {
  const g = window.__greffier.getState();
  const b = g.state;
  const st = { ...b, ...o.state, clock: { ...b.clock, ...(o.clock || {}) } };
  g.apply({ type: 'hello', seq: 0, t: st.clock.now_t, data: st });
}
"""


def _moment(mid: str, start: float, peak: float, end: float, status: str) -> dict:
    m = dict(_fixture("moments")[0])
    m.update({"id": mid, "start_t": start, "peak_t": peak, "end_t": end, "status": status})
    return m


def _write_map(tmp_path, name: str, duration: float, intervals: list[tuple[float, float, float]], note: str = "") -> Path:
    f = tmp_path / name
    f.write_text(json.dumps({"format": "greffier-replayed/1", "video": "x.mp4", "duration_s": duration,
                             "url": "https://example.org/v", "accessed": "2026-12-12", "note": note,
                             "intervals": [{"start_s": a, "end_s": b, "intensity": v} for a, b, v in intervals]}))
    return f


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
            assert _tile(page, key).get_attribute("data-source") == "server", key
            assert str(figs[key]) in _tile(page, key).inner_text(), key
        for key in ("journal_lag_s", "median_clip_latency_s", "median_render_s"):
            assert f"{_ro(figs[key])} s" in _tile(page, key).inner_text(), key
        # calculate în interfață, cu n
        lat = [c["timings_s"]["latency"] for c in clips if "latency" in c["timings_s"]]
        tot = [c["timings_s"]["total"] for c in clips if "total" in c["timings_s"]]
        p90 = sorted(lat)[max(1, -(-9 * len(lat) // 10)) - 1]
        t = _tile(page, "latency_p90").inner_text()
        assert f"{_ro(p90)} s" in t and f"pe {len(lat)} clip" in t and "prea puține" in t, t
        t = _tile(page, "work_mean").inner_text()
        assert f"{_ro(sum(tot) / len(tot))} s" in t and f"pe {len(tot)} clipuri" in t, t
        done = sum(1 for c in clips if c.get("moment_id") and c["status"] != "rendering")
        per_hour = done / (_fixture("clock")["now_t"] / 3600)
        t = _tile(page, "clips_per_hour").inner_text()
        assert _ro(per_hour) in t and f"{done} clipuri terminate" in t and "fără cele care se randează" in t, t
        assert _tile(page, "latency_p90").get_attribute("data-source") == "derived"
        # ce nu se măsoară încă e spus, nu inventat
        assert page.get_by_test_id("not-measured-item").count() >= 5
        assert "Secunde de înregistrare pierdute" in page.get_by_test_id("not-measured").inner_text()
        assert page.get_by_test_id("example-evening-warning").is_visible()
        _no_jargon(page)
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
        summary = page.get_by_test_id("hits-summary").inner_text()
        assert "nu e un rezultat" in summary and "harta e inventată" in summary and "seara de exemplu" in summary
        _no_jargon(page)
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
        # decalajul rămâne cu harta după navigare (aceeași seară)
        page.get_by_role("link", name="Montaj").click()
        page.get_by_role("link", name="Cifre").click()
        page.wait_for_selector("[data-testid=hits-summary]")
        assert page.get_by_test_id("replayed-offset").input_value() == "200"
        # alt fișier: decalajul începe de la 0
        page.get_by_test_id("replayed-input").set_input_files(str(REPLAYED))
        page.wait_for_timeout(150)
        assert page.get_by_test_id("replayed-offset").input_value() == "0"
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
    bad.write_text(json.dumps({"format": "greffier-replayed/1", "duration_s": 100,
                               "intervals": [{"start_s": 10, "end_s": 30, "intensity": 0.5},
                                             {"start_s": 20, "end_s": 40, "intensity": 0.9}]}))
    real = tmp_path / "real.reluate.json"  # formă de fișier real: fără „exemplu” în notă sau adresă
    real.write_text(json.dumps({"format": "greffier-replayed/1", "video": "x.mp4", "duration_s": 180,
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
        # fără „exemplu” în fișier: tot „sursă neverificată”, iar seara de exemplu e semnalată
        assert page.get_by_test_id("overlap-body").get_attribute("data-replayed-kind") == "file"
        assert "neverificată" in page.get_by_test_id("replayed-status").inner_text()
        summary = page.get_by_test_id("hits-summary").inner_text()
        assert "harta e inventată" not in summary and "fazele sunt din seara de exemplu" in summary, summary
        assert page.get_by_test_id("hits-summary").get_attribute("data-hits") == "1"
        assert page.locator("[data-testid=peak-hit-row]").count() == 1
        assert not errors, errors
        browser.close()


EMPTY_LIVE_JS = r"""
() => {
  const g = window.__greffier.getState();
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
            _no_jargon(page)
            bad = _health(page)
            page.screenshot(path=str(SHOTS / f"cifre-gol-live-{width}x{height}.png"))
            assert not bad, bad
            # fără stare deloc
            page.evaluate("() => window.__greffier.setState({ state: null })")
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


def test_regression_flat_zero_and_dropped(app_url, tmp_path):  # noqa: F811
    """Recenzia B12 nr. 1: 4 intervale lipite de 1 s cu intensitatea 0 și o fază lăsată pe [0, 4] dădeau 3/3."""
    pw = pytest.importorskip("playwright.sync_api")
    zero = _write_map(tmp_path, "zero.reluate.json", 4, [(0, 1, 0), (1, 2, 0), (2, 3, 0), (3, 4, 0)])
    flat = _write_map(tmp_path, "plat.reluate.json", 4, [(0, 2, 0.5), (2, 4, 0.5)])
    assert py_peaks(json.loads(zero.read_text())["intervals"], 4) == [] == py_peaks(json.loads(flat.read_text())["intervals"], 4)
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        page.evaluate(PUSH_JS, {"clock": {"now_t": 4}, "state": {"moments": [_moment("m-drop", 0, 2, 4, "dropped")]}})
        page.wait_for_selector("[data-testid=dropped-note]")
        assert page.locator("[data-testid=moment-span]").count() == 0
        for f in (zero, flat):
            page.get_by_test_id("replayed-input").set_input_files(str(f))
            page.wait_for_selector("[data-testid=no-peaks]")
            assert page.get_by_test_id("hits-summary").count() == 0
            assert page.locator("[data-testid=peak-label]").count() == 0
        # aceeași hartă plată, dar cu o fază activă: tot fără vârfuri, deci fără „3/3”
        page.evaluate(PUSH_JS, {"state": {"moments": [_moment("m-ok", 0, 2, 4, "ready"), _moment("m-drop", 0, 2, 4, "dropped")]}})
        page.wait_for_selector("[data-testid=moment-span]")
        assert page.locator("[data-testid=moment-span]").count() == 1
        assert page.get_by_test_id("no-peaks").is_visible()
        assert not errors, errors
        browser.close()


def test_regression_single_wide_peak_and_dropped_hit(app_url, tmp_path):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    # un singur vârf lat: platoul 10-50 s din două intervale lipite cu 1,0; marginile 0,2 nu sunt vârfuri
    wide = _write_map(tmp_path, "lat.reluate.json", 60, [(0, 10, 0.2), (10, 30, 1.0), (30, 50, 1.0), (50, 60, 0.2)])
    assert py_peaks(json.loads(wide.read_text())["intervals"], 60) == [(10, 50, 1.0)]
    # un vârf izolat de goluri (golul = 0)
    gaps = _write_map(tmp_path, "goluri.reluate.json", 60, [(20, 25, 0.4)])
    assert py_peaks(json.loads(gaps.read_text())["intervals"], 60) == [(20, 25, 0.4)]
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        # singura fază de pe vârf e lăsată: nu se numără
        page.evaluate(PUSH_JS, {"clock": {"now_t": 60}, "state": {"moments": [
            _moment("m-drop", 12, 20, 30, "dropped"), _moment("m-late", 52, 55, 58, "ready")]}})
        page.wait_for_selector("[data-testid=dropped-note]")
        page.get_by_test_id("replayed-input").set_input_files(str(wide))
        page.wait_for_selector("[data-testid=hits-summary]")
        summary = page.get_by_test_id("hits-summary")
        assert summary.get_attribute("data-peaks") == "1" and summary.get_attribute("data-hits") == "0"
        assert "0 din 1 vârf al hărții cade" in summary.inner_text()
        assert page.locator("[data-testid=peak-label]").count() == 1
        assert page.locator("[data-testid=replayed-bar][data-rank='1']").count() == 2
        assert page.locator("[data-testid=peak-hit-row]").count() == 1
        # aceeași fază, activă: vârful e acoperit
        page.evaluate(PUSH_JS, {"state": {"moments": [_moment("m-ok", 12, 20, 30, "edited")]}})
        page.wait_for_function("document.querySelector('[data-testid=hits-summary]')?.dataset.hits === '1'")
        page.get_by_test_id("replayed-input").set_input_files(str(gaps))
        page.wait_for_function("document.querySelector('[data-testid=hits-summary]')?.dataset.peaks === '1'")
        assert summary.get_attribute("data-hits") == "1"
        assert not errors, errors
        browser.close()


def test_regression_rendering_clip_not_counted(app_url):  # noqa: F811
    """Recenzia B12 nr. 2: un clip care se randează, la 60 s, dădea 60 de clipuri pe oră."""
    pw = pytest.importorskip("playwright.sync_api")
    clip = next(c for c in _fixture("clips") if c["status"] == "rendering")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        page.evaluate(PUSH_JS, {"clock": {"mode": "live", "now_t": 60}, "state": {"clips": [clip]}})
        page.wait_for_function("document.querySelector('[data-testid=fig-tile][data-key=clips_per_hour]')?.innerText.includes('0 clipuri')")
        t = _tile(page, "clips_per_hour").inner_text()
        assert "0,0" in t and "60,0" not in t and "fără cele care se randează" in t, t
        assert not errors, errors
        browser.close()


def test_regression_map_belongs_to_one_evening(app_url, tmp_path):  # noqa: F811
    """Recenzia B12 nr. 3: harta și decalajul rămân doar pentru seara în care s-au pus; live nu înseamnă verificat."""
    pw = pytest.importorskip("playwright.sync_api")
    f = _write_map(tmp_path, "seara.reluate.json", 180, [(85, 95, 1.0)])
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _ready(page, app_url)
        page.evaluate(PUSH_JS, {"clock": {"mode": "live", "started_at": "2026-12-12T22:00:00+02:00"}})
        page.wait_for_function("document.querySelector('[data-testid=figures-origin]')?.title === 'live'")
        origin = page.get_by_test_id("figures-origin").inner_text()
        assert "neverificate" in origin and "reale" not in origin, origin
        assert page.get_by_test_id("example-evening-warning").count() == 0
        page.get_by_test_id("replayed-input").set_input_files(str(f))
        page.wait_for_selector("[data-testid=hits-summary]")
        assert "nu sunt verificate" in page.get_by_test_id("hits-summary").inner_text()
        assert "neverificată" in page.get_by_test_id("replayed-status").inner_text()
        page.get_by_test_id("replayed-offset").fill("3")
        page.wait_for_timeout(100)
        _no_jargon(page)
        # aceeași seară, reconectare: harta și decalajul rămân
        page.evaluate(PUSH_JS, {"clock": {"now_t": 200}})
        page.wait_for_timeout(100)
        assert page.get_by_test_id("replayed-offset").input_value() == "3"
        # altă seară: harta și decalajul se scot, și din memoria filei
        page.evaluate(PUSH_JS, {"clock": {"started_at": "2026-12-12T23:30:00+02:00"}})
        page.wait_for_function("document.querySelector('[data-testid=overlap-body]')?.dataset.replayedKind === 'none'")
        assert page.get_by_test_id("replayed-offset").input_value() == "0"
        assert page.evaluate("() => sessionStorage.getItem('greffier.cifre.replayed')") is None
        assert not errors, errors
        browser.close()
