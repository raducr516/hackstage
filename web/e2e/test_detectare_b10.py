"""B10 „Gata când”: spațiul Detectare.

Fișa: pe proba de 10 minute, fiecare fază are un vârf vizibil în cel puțin un semnal și linia de
jurnal care îl explică. Proba de 10 minute nu există pe laptopul lui B (`~/hackstage-date` lipsește),
deci testul construiește o seară SINTETICĂ de 10 minute, cu forma seriilor din contract (0.6.0-0.10.0:
semnale pe sursa de referință la 0,1 s și 1 s, mișcare și lumină pe fiecare cameră la 0,25 s, curba
seri la 0,5 s, fără public măsurabil) și o împinge ca `hello` live. Când proba reală există,
`test_real_probe_if_available` rulează aceeași verificare pe starea unui server live (GREFFIER_DETECT_URL).

Mai verifică: exemplele din `fixtures/` (rânduri, vârfuri, jurnal, scorul în timp, căutarea),
stările lipsă și aspectul la 1920 × 1080 și 1440 × 900 (fără text suprapus, fără derulare orizontală).
"""
from __future__ import annotations

import json
import math
import os
import urllib.request

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path  # noqa: F401
from test_screens_b7 import SCREEN_HEALTH_JS, SOLID_YELLOW_JS

RESOLUTIONS = [(1920, 1080), (1440, 900)]


def _open(p, width=1920, height=1080):
    browser = p.chromium.launch(executable_path=chrome_path())
    page = browser.new_page(viewport={"width": width, "height": height})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return browser, page, errors


READY_JS = ("() => { const s = window.__greffier?.getState().state; return !!s && s.moments.length === 2"
            " && s.journal.length === 40 && !!s.figures && s.clock.now_t >= 170; }")
DIAG_JS = r"""() => { const g = window.__greffier?.getState(); const s = g?.state;
  return { link: g?.link ?? null, lastError: g?.lastError ?? null, hasState: !!s,
    moments: s?.moments.length ?? null, journal: s?.journal.length ?? null, now_t: s?.clock.now_t ?? null,
    figures: !!s?.figures, url: location.href }; }"""


def _wait_replay(page, app_url):  # noqa: F811
    page.goto(app_url + "/detectare")
    try:
        page.wait_for_function(READY_JS, timeout=20000)
    except Exception as exc:  # nu ascunde: spune în ce stare a rămas pagina
        raise AssertionError(f"reluarea exemplului nu s-a terminat în 20 s: {page.evaluate(DIAG_JS)}") from exc
    page.wait_for_selector("[data-testid=signal-row]")
    page.wait_for_timeout(200)


def _row_peaks(page, moment_id: str) -> list[str]:
    return page.evaluate(
        "(id) => [...document.querySelectorAll(`[data-testid=row-peak][data-moment-id='${id}']`)]"
        ".map(e => e.getAttribute('data-row'))", moment_id)


# ---------------------------------------------------------------- seara sintetică de 10 minute

SIX_PEAKS = [(62, "surge"), (148, "entry"), (231, "drop"), (318, "surge"), (405, "entry"), (532, "drop")]
EIGHT_PEAKS = [(40, "surge"), (110, "entry"), (180, "drop"), (250, "surge"), (320, "entry"), (390, "drop"),
               (460, "surge"), (545, "entry")]


def synthetic_evening(peaks=SIX_PEAKS) -> dict:
    """10 minute, 3 camere, sunetul serii pe cam1, faze din muzică (implicit 6; fără public măsurabil)."""
    dur = 600.0

    def bump(t: float, width: float) -> float:
        return sum(math.exp(-((t - p) / width) ** 2) for p, _ in peaks)

    def wobble(t: float, k: float) -> float:
        return 0.5 * (math.sin(t * k) + math.sin(t * k * 2.3 + 1.1)) * 0.5

    ref = "cam1"
    series = []
    n = int(dur / 0.5)
    series.append({"name": "potential", "unit": "0..1", "t0": 0.0, "dt": 0.5, "source_id": None,
                   "values": [round(min(1, 0.18 + 0.05 * wobble(i * 0.5, 0.21) + 0.62 * bump(i * 0.5, 4.5)), 4)
                              for i in range(n)]})
    series.append({"name": "level", "unit": "dBFS", "t0": 0.0, "dt": 0.1, "source_id": ref,
                   "values": [round(-24 + 2 * wobble(i * 0.1, 1.7) + 12 * bump(i * 0.1, 6), 2)
                              for i in range(int(dur / 0.1))]})
    series.append({"name": "level_1s", "unit": "dBFS", "t0": 0.0, "dt": 1.0, "source_id": ref,
                   "values": [round(-24 + 1.5 * wobble(i, 0.4) + 12 * bump(i, 6), 2) for i in range(int(dur))]})
    # fără public: uralele AST stau aproape de zero, cu o valoare lipsă (null) ca în live
    series.append({"name": "cheer", "unit": "0..1", "t0": 0.0, "dt": 1.0, "source_id": ref,
                   "values": [None if i == 10 else round(0.003 + 0.002 * abs(wobble(i, 0.9)), 4)
                              for i in range(int(dur))]})
    for k, cam in enumerate(["cam1", "cam2", "cam3"]):
        off = [0.0, 3.7, 5.2][k]
        m = int((dur - off) / 0.25)
        series.append({"name": "motion", "unit": "x mediana secvenței", "t0": off, "dt": 0.25, "source_id": cam,
                       "values": [round(1 + 0.3 * wobble(off + i * 0.25, 0.8 + k) + (0.9 * bump(off + i * 0.25, 3) if k == 1 else 0), 3)
                                  for i in range(m)]})
        series.append({"name": "light", "unit": "0..1", "t0": off, "dt": 0.25, "source_id": cam,
                       "values": [round(0.35 + 0.05 * wobble(off + i * 0.25, 0.3), 3) for i in range(m)]})

    journal = [{"seq": 0, "t": 0.0, "kind": "system", "source_id": None, "angle": None,
                "text": "Seara a pornit: 3 surse", "values": {}, "confidence": 1.0, "source_t": None}]
    seq = 1
    for t in range(15, int(dur), 23):  # scene obișnuite, departe de vârfuri
        if all(abs(t - p) > 12 for p, _ in peaks):
            journal.append({"seq": seq, "t": float(t), "kind": "scene", "source_id": "cam2", "angle": "wide",
                            "text": f"Cadru larg pe scenă la {t // 60}:{t % 60:02d}", "values": {},
                            "confidence": 0.8, "source_t": float(t)})
            seq += 1
    moments = []
    expected = {}
    for k, (p, kind) in enumerate(peaks):
        text = f"{p // 60}:{p % 60:02d} Nivelul urcă cu 11,8 dB față de cele 8 s dinainte"
        if kind == "entry":
            text = f"{p // 60}:{p % 60:02d} Intră un sunet nou: atacurile se îndesesc (×1,4)"
        if kind == "drop":
            text = f"{p // 60}:{p % 60:02d} Basul cade, apoi revine pe drop"
        journal.append({"seq": seq, "t": p - 1.2, "kind": "music", "source_id": ref, "angle": None, "text": text,
                        "values": {"rise_db": 11.8}, "confidence": 0.9, "source_t": p - 1.2})
        seq += 1
        mid = f"moment-{k + 1:04d}"
        expected[mid] = text
        journal.append({"seq": seq, "t": p + 6.0, "kind": "system", "source_id": None, "angle": None,
                        "text": f"Fază detectată: {kind} la {p // 60}:{p % 60:02d}", "values": {"score": 70.0},
                        "confidence": 1.0, "source_t": None})
        seq += 1
        mx = {"hook": 29.41, "strength": 29.41, "clarity": 23.53, "reaction": 0.0, "quality": 17.65}
        moments.append({
            "id": mid, "kind": kind, "start_t": p - 10.0, "peak_t": float(p), "end_t": p + 12.0,
            "status": "edited", "subject": "", "score": {"hook": 22.0, "strength": 21.0, "clarity": 17.0,
                                                           "reaction": 0.0, "quality": 12.0},
            "score_total": 72.0, "confidence": 0.7, "reason": f"La {p // 60}:{p % 60:02d} nivelul urcă și rămâne sus.",
            "top_text": "", "post_text": "Montat automat cu AI.", "safety_flags": [], "origin": "local",
            "created_at": "2026-12-12T23:10:00Z", "score_max": mx, "hall_measured": False,
        })
    journal.sort(key=lambda j: j["seq"])
    sources = [{"id": c, "name": n, "input_kind": "file", "uri": f"{c}.mp4", "angle": "wide",
                "rights": "written_consent", "start_position_s": 0.0, "offset_s": o, "sync_confidence": 9.0,
                "sync_state": "locked", "sync_reference": c == ref, "avoid_regions": [], "capture_state": "ended",
                "has_audio": True, "message": "", "proxy_url": None, "continuous": c != "cam2"}
               for c, n, o in (("cam1", "Camera 1", 0.0), ("cam2", "Camera 2", 3.7), ("cam3", "Camera 3", 5.2))]
    return {"series": series, "journal": journal, "moments": moments, "sources": sources, "dur": dur,
            "expected": expected}


SYNTH_KEYS = ("series", "journal", "moments", "sources", "dur")

PUSH_SYNTH_JS = r"""
(ev) => {
  const g = window.__greffier.getState();
  const base = g.state;
  const st = { ...base, clock: { ...base.clock, mode: 'live', now_t: ev.dur, started_at: '2026-12-12T23:00:00Z' },
    sources: ev.sources, segments: [], shots: [], journal: ev.journal, moments: ev.moments, edits: [], clips: [],
    beats: [], signals: { series: ev.series } };
  g.apply({ type: 'hello', seq: 0, t: ev.dur, data: st });
}
"""


def _check_every_moment(page, expected: dict[str, str]) -> dict[str, list[str]]:
    """Fișa B10: fiecare fază are un vârf vizibil în cel puțin un semnal și linia de jurnal care îl explică."""
    found = {}
    for mid, line_text in expected.items():
        page.click(f"[data-testid=moment-chip][data-moment-id='{mid}']")
        page.wait_for_selector(f"[data-testid=peak-card][data-moment-id='{mid}']", timeout=5000)
        page.wait_for_timeout(80)
        rows = _row_peaks(page, mid)
        assert rows, f"{mid}: niciun semnal nu are vârf vizibil"
        jl = page.get_by_test_id("peak-journal-line").inner_text()
        assert line_text in jl, f"{mid}: linia de jurnal {jl!r} nu e {line_text!r}"
        found[mid] = rows
    return found


def test_ten_minute_evening_every_moment_has_peak_and_line(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    ev = synthetic_evening()
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _wait_replay(page, app_url)
        page.evaluate(PUSH_SYNTH_JS, {k: ev[k] for k in ("series", "journal", "moments", "sources", "dur")})
        page.wait_for_selector("[data-testid=moment-chip][data-moment-id='moment-0006']")
        page.get_by_test_id("span-5").click()
        found = _check_every_moment(page, ev["expected"])
        # vârfurile vin din curbă și din energia muzicii; mișcarea e înfășurătoarea celor 3 camere
        assert all("potential" in r and "music" in r for r in found.values()), found
        # sala fără public (uralele ~0,003) e plată: nu face vârfuri false
        assert all("hall" not in r for r in found.values()), found
        assert "cel mai mare din 3 camere" in page.locator("[data-testid=signal-row][data-row=motion]").inner_text()
        hall = page.locator("[data-testid=signal-row][data-row=hall]").inner_text()
        assert "cheer" in hall and "nu are public măsurabil" in hall, hall
        # oamenii de pe scenă: nicio serie și nicio linie cu people → stare lipsă, nu grafic inventat
        assert page.locator("[data-testid=signal-row][data-row=people]").get_attribute("data-missing") == "1"
        # faza veche: fereastra se mută pe ea, apoi „Înapoi la acum” revine la ultimele 5 minute
        page.click("[data-testid=moment-chip][data-moment-id='moment-0001']")
        title = page.get_by_test_id("detect-signals").locator("h2").inner_text()
        assert "00:00" in title or "00:" in title, title
        page.get_by_test_id("detect-back-live").click()
        assert "10:00" in page.get_by_test_id("detect-signals").locator("h2").inner_text()
        # scorul în timp: trei actualizări live ale fazei 6 → grafic cu 4 puncte
        page.evaluate(r"""
        () => { const g = window.__greffier.getState(); const m = g.state.moments.find(x => x.id === 'moment-0006');
          [[601, 74, 'edited'], [603, 81, 'edited'], [606, 86, 'edited']].forEach(([t, s, st], i) =>
            g.apply({ type: 'moment.updated', seq: 900 + i, t, data: { ...m, score_total: s, status: st } })); }
        """)
        page.click("[data-testid=moment-chip][data-moment-id='moment-0006']")
        hist = page.get_by_test_id("score-history")
        assert hist.get_attribute("data-points") == "4"
        assert hist.locator("svg circle").count() == 4, "graficul scorului nu s-a desenat"
        assert "De la 72 la 86" in hist.inner_text()
        assert "nemăsurată" in page.get_by_test_id("detect-score").inner_text()
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "detectare-10min-1920x1080.png"))
        ov = page.evaluate(OVERLAP_JS)
        assert not ov["bad"], "\n".join(ov["bad"])
        browser.close()
    assert not errors, errors


def test_fixtures_peaks_journal_search_and_pick(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _wait_replay(page, app_url)
        assert page.locator("[data-testid=signal-row]").count() == 6
        found = _check_every_moment(page, {"mom-0001": "Drop", "mom-0002": "Cântat în cor, vârf"})
        # lumina e plată în fereastra fazei 2 (fulgerul e la 1:10): niciun vârf fals pe ea
        assert "light" not in found["mom-0002"] and "light" in found["mom-0001"], found
        # oamenii de pe scenă: punctele din jurnal (values.people), cu nota că vin din jurnal
        people = page.locator("[data-testid=signal-row][data-row=people]")
        assert people.get_attribute("data-missing") == "0" and "cadre pe scenă" in people.inner_text()
        # doar cadrele pe scenă (seq 12, 14, 19, 28); publicul (seq 11: 41, seq 33: 60) nu e „pe scenă”
        dots = sorted(float(v) for v in people.locator("[data-testid=dot]").evaluate_all("els => els.map(e => e.dataset.v)"))
        assert dots == [1.0, 1.0, 2.0, 5.0], dots
        # scorul fazei 1 în timp: detectată (104) → montată (110), același scor
        page.click("[data-testid=moment-chip][data-moment-id='mom-0001']")
        hist = page.get_by_test_id("score-history")
        assert hist.get_attribute("data-points") == "2"
        assert hist.locator("svg circle").count() == 2
        assert "a rămas 84" in hist.inner_text() and "detectată → montată" in hist.inner_text()
        # faza 2 are o singură valoare: starea lipsă, fără grafic inventat
        page.click("[data-testid=moment-chip][data-moment-id='mom-0002']")
        assert page.get_by_test_id("score-single").is_visible()
        # căutarea: fără diacritice, pe mai multe cuvinte, pe oră; și filtrul de tip
        search = page.get_by_test_id("journal-search")
        search.fill("cantat cor")
        lines = page.locator("[data-testid=journal-line]")
        assert lines.count() == 1 and "Cântat în cor" in lines.first.inner_text()
        assert page.locator("[data-testid=journal-line] mark").count() >= 2
        search.fill("1:32")
        assert lines.count() >= 1 and all("1:32" in t for t in lines.all_inner_texts())
        search.fill("")
        page.get_by_test_id("journal-kind").select_option("marker")
        assert lines.count() == 1 and "Asta!" in lines.first.inner_text()
        page.get_by_test_id("journal-kind").select_option("all")
        search.fill("zzz-nimic")
        assert page.get_by_test_id("journal-none").is_visible()
        search.fill("")
        assert page.get_by_test_id("journal-count").inner_text().startswith("40 din 40")
        card = page.get_by_test_id("peak-card")
        # clic pe o linie din fază: rămâne linia exactă (nu „Drop”, mai aproape de vârf) și faza ei
        page.locator("[data-testid=journal-line][data-seq='27']").click()
        assert page.get_by_test_id("peak-journal-line").get_attribute("data-seq") == "27"
        assert card.get_attribute("data-in-moment") == "mom-0001"
        assert "în faza 01:32" in page.get_by_test_id("pick-moment").inner_text()
        assert "nu e fază" not in card.inner_text() and "în afara fazelor" not in card.inner_text()
        assert "+0,4 s de vârful ei" in page.get_by_test_id("peak-journal-relation").inner_text()
        page.locator("[data-testid=journal-line][data-seq='26']").click()  # „Drop”, la 01:32 în fază
        assert page.get_by_test_id("peak-journal-line").get_attribute("data-seq") == "26"
        assert card.get_attribute("data-in-moment") == "mom-0001"
        page.get_by_test_id("pick-moment").click()  # din linie la fază
        assert card.get_attribute("data-moment-id") == "mom-0001"
        # faza: linia de lângă vârf e numită apropiere în timp, nu cauză
        assert "nu cauză dovedită" in page.get_by_test_id("peak-journal-relation").inner_text()
        # clic pe o linie din afara fazelor → linia aleasă, în afara fazelor
        page.locator("[data-testid=journal-line][data-seq='21']").click()
        assert page.get_by_test_id("pick-no-moment").is_visible()
        assert page.get_by_test_id("peak-journal-line").get_attribute("data-seq") == "21"
        # clic pe grafic în afara fazelor → vârful local al rândului
        plot = page.locator("[data-testid=signal-plot][data-row=light]")
        box = plot.bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.06, box["y"] + box["height"] / 2)
        assert "la 00:" in page.locator("[data-testid=signal-row][data-row=light] [data-testid=row-value]").inner_text()
        page.mouse.click(box["x"] + box["width"] * 0.06, box["y"] + box["height"] / 2)
        assert page.get_by_test_id("pick-peak").count() == 1
        assert "Vârf: lumina" in card.inner_text()
        rel = page.get_by_test_id("peak-journal-relation").inner_text()
        assert "nu cauză dovedită" in rel and "nu spune că linia a produs vârful de lumina" in rel, rel
        browser.close()
    assert not errors, errors


def test_missing_states(app_url):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p)
        _wait_replay(page, app_url)
        page.evaluate(r"""
        () => { const g = window.__greffier.getState(); const s = g.state;
          g.apply({ type: 'hello', seq: 0, t: 0, data: { ...s, clock: { ...s.clock, mode: 'live', now_t: 12, started_at: '2026-12-13T00:00:00Z' },
            journal: [], moments: [], signals: { series: [] }, shots: [], clips: [], edits: [] } }); }
        """)
        page.wait_for_selector("[data-testid=detect-no-signals]")
        assert page.locator("[data-testid=row-missing]").count() == 6
        # jurnal care numără doar publicul: oamenii de pe scenă rămân „lipsă”, nu se inventează din public
        page.evaluate(r"""
        () => { const g = window.__greffier.getState();
          [[3, 'crowd', 'Cadru pe public', 41], [6, null, 'Mulțime', 30]].forEach(([t, angle, text, n], i) =>
            g.apply({ type: 'journal.appended', seq: 500 + i, t, data: { seq: 500 + i, t, kind: 'scene', source_id: 'src-tv',
              angle, text, values: { people: n }, confidence: 0.8, source_t: t } })); }
        """)
        people = page.locator("[data-testid=signal-row][data-row=people]")
        assert people.get_attribute("data-missing") == "1"
        assert "doar în cadre de public" in people.inner_text()
        page.evaluate(r"""
        () => { const g = window.__greffier.getState(); const s = g.state;
          g.apply({ type: 'hello', seq: 0, t: 0, data: { ...s, journal: [] } }); }
        """)
        assert page.get_by_test_id("peak-empty").is_visible()
        assert page.get_by_test_id("score-empty").is_visible()
        assert "Jurnalul e gol" in page.get_by_test_id("journal-list").inner_text()
        assert "niciuna" in page.get_by_test_id("moment-chips").inner_text()
        ov = page.evaluate(OVERLAP_JS)
        assert not ov["bad"], "\n".join(ov["bad"])
        page.screenshot(path=str(SHOTS / "detectare-gol-1440x900.png"))
        browser.close()
    assert not errors, errors


@pytest.mark.parametrize("width,height", RESOLUTIONS)
def test_layout(app_url, width, height):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    ev = synthetic_evening()
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p, width, height)
        _wait_replay(page, app_url)
        page.click("[data-testid=moment-chip][data-moment-id='mom-0001']")
        for name in ("exemplu", "10min"):
            if name == "10min":
                page.evaluate(PUSH_SYNTH_JS, {k: ev[k] for k in ("series", "journal", "moments", "sources", "dur")})
                page.wait_for_selector("[data-testid=moment-chip][data-moment-id='moment-0006']")
                page.click("[data-testid=moment-chip][data-moment-id='moment-0005']")
            page.wait_for_timeout(150)
            ov = page.evaluate(OVERLAP_JS)
            hl = page.evaluate(SCREEN_HEALTH_JS)
            assert page.evaluate(SOLID_YELLOW_JS) == []
            page.screenshot(path=str(SHOTS / f"detectare-{name}-{width}x{height}.png"))
            assert not ov["bad"], f"{name} {width}x{height}:\n" + "\n".join(ov["bad"])
            assert not hl["bad"], f"{name} {width}x{height}:\n" + "\n".join(hl["bad"])
            # graficele au înălțime de citit de la 2 m
            heights = page.evaluate("[...document.querySelectorAll('[data-testid=signal-row]')].map(e => e.getBoundingClientRect().height)")
            assert min(heights) >= 52, heights
        browser.close()
    assert not errors, errors


def test_real_probe_if_available():
    """Proba de 10 minute pe un server live (de ex. laptopul lui Cristi): GREFFIER_DETECT_URL=http://<ip>:8701.
    Verifică pe date, cu aceleași funcții ca interfața (vârf în top 20 % și linie în -8 s/+4 s)."""
    url = os.environ.get("GREFFIER_DETECT_URL")
    if not url:
        pytest.skip("proba de 10 minute nu e pe acest laptop; setați GREFFIER_DETECT_URL la serverul live")
    state = json.loads(urllib.request.urlopen(url.rstrip("/") + "/api/state", timeout=10).read())
    moments = [m for m in state["moments"] if m["status"] != "dropped"]
    assert moments, "seara nu are faze"
    kinds = {"sound", "music", "marker", "scene", "speech"}
    for m in moments:
        lines = [j for j in state["journal"] if j["kind"] in kinds and m["peak_t"] - 8 <= j["t"] <= m["peak_t"] + 4]
        assert lines, f"{m['id']}: nicio linie de jurnal lângă vârf"
        ok = False
        for s in state["signals"]["series"]:
            vals = [(s["t0"] + i * s["dt"], v) for i, v in enumerate(s["values"]) if isinstance(v, (int, float))]
            win = [v for t, v in vals if m["peak_t"] - 150 <= t <= m["peak_t"] + 150]
            ins = [v for t, v in vals if m["start_t"] <= t <= m["end_t"]]
            if len(win) >= 3 and ins and max(win) > min(win):
                top = max(ins)
                if sum(1 for v in win if v < top) / len(win) >= 0.8:
                    ok = True
                    break
        assert ok, f"{m['id']}: niciun semnal cu vârf vizibil"


def test_eight_moments_all_reachable(app_url):  # noqa: F811
    """Peste 6 faze: banda arată ultimele 6, iar lista „toate fazele” ajunge la oricare, cu centrare."""
    pw = pytest.importorskip("playwright.sync_api")
    ev = synthetic_evening(EIGHT_PEAKS)
    with pw.sync_playwright() as p:
        browser, page, errors = _open(p, 1440, 900)
        _wait_replay(page, app_url)
        page.evaluate(PUSH_SYNTH_JS, {k: ev[k] for k in SYNTH_KEYS})
        page.wait_for_selector("[data-testid=moment-chip][data-moment-id='moment-0008']")
        assert page.locator("[data-testid=moment-chip]").count() == 6
        sel = page.get_by_test_id("moment-select")
        ids = sel.locator("option").evaluate_all("els => els.map(e => e.value).filter(Boolean)")
        assert ids == [f"moment-{i:04d}" for i in range(1, 9)], ids
        title = page.get_by_test_id("detect-signals").locator("h2")
        for mid, center in (("moment-0001", 40), ("moment-0002", 110)):
            sel.select_option(mid)
            card = page.get_by_test_id("peak-card")
            assert card.get_attribute("data-moment-id") == mid
            assert sel.input_value() == mid
            # fereastra de 3 minute se centrează pe vârf (lipită de 0 la început)
            a = max(0, center - 90)
            assert title.inner_text().endswith(f"{a // 60:02d}:{a % 60:02d}–{(a + 180) // 60:02d}:{(a + 180) % 60:02d}"), title.inner_text()
            assert _row_peaks(page, mid), f"{mid}: fără vârf vizibil"
            assert ev["expected"][mid] in page.get_by_test_id("peak-journal-line").inner_text()
        ov = page.evaluate(OVERLAP_JS)
        hl = page.evaluate(SCREEN_HEALTH_JS)
        page.screenshot(path=str(SHOTS / "detectare-8faze-1440x900.png"))
        assert not ov["bad"], "\n".join(ov["bad"])
        assert not hl["bad"], "\n".join(hl["bad"])
        browser.close()
    assert not errors, errors
