"""B1 „Gata când”: spațiul Montaj pe serverul în mod exemplu, la 1920 × 1080, fără text suprapus.

Pornește serverul exemplu (reluare rapidă a evenimentelor) și Vite pe porturi libere,
deschide /montaj în Chrome headless (Playwright) și face o singură captură în data/screens/.
Rulare: .venv/bin/python -m pytest web/e2e -q
"""
from __future__ import annotations

import glob
import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
SHOTS = ROOT / "data" / "screens"
FIX = ROOT / "fixtures"


def fixture(name: str):
    return json.loads((FIX / f"{name}.json").read_text())


def program_clip_expected() -> dict:
    """Clipul pe care Program îl arată singur: cel mai nou care nu se randează și nu e respins."""
    clips = fixture("clips")
    viewable = [c for c in clips if c["status"] not in ("rendering", "rejected")]
    return (viewable or clips)[-1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, timeout: float = 30) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(url)


def chrome_path() -> str | None:
    if os.environ.get("GREFFIER_CHROME"):
        return os.environ["GREFFIER_CHROME"]
    found = sorted(glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/"
        "chrome-headless-shell-mac-arm64/chrome-headless-shell")))
    # fără cache: Chromium-ul implicit al Playwright (None)
    return found[-1] if found else None


@pytest.fixture(scope="module")
def app_url():
    api, ui = free_port(), free_port()
    env = {**os.environ, "GREFFIER_PORT": str(api), "GREFFIER_MODE": "example",
           "GREFFIER_REPLAY_INTERVAL_S": "0.02"}
    server = subprocess.Popen([str(ROOT / "run")], env=env, cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    vite = subprocess.Popen(["npx", "vite", "--port", str(ui), "--strictPort", "--host", "127.0.0.1"],
                            cwd=WEB, env={**os.environ, "VITE_GREFFIER_URL": f"http://127.0.0.1:{api}"},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_http(f"http://127.0.0.1:{api}/api/health")
        wait_http(f"http://127.0.0.1:{ui}/")
        yield f"http://127.0.0.1:{ui}"
    finally:
        for p in (vite, server):
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()


# Perechi de elemente cu text ale căror dreptunghiuri vizibile se suprapun (tăiate la
# containerele cu derulare), plus text care iese din propria cutie fără „truncate”.
OVERLAP_JS = r"""
() => {
  const root = document.querySelector('main');
  const leaves = [];
  const bad = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
  for (let el = walker.currentNode; el; el = walker.nextNode()) {
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    let r = el.getBoundingClientRect();
    let vis = { l: r.left, t: r.top, r: r.right, b: r.bottom };
    let cut = null;
    const ellipsis = !!el.closest('.truncate');
    for (let p = el.parentElement; p; p = p.parentElement) {
      const ps = getComputedStyle(p);
      if (ps.overflow !== 'visible' || ps.overflowX !== 'visible' || ps.overflowY !== 'visible') {
        const q = p.getBoundingClientRect();
        const next = { l: Math.max(vis.l, q.left), t: Math.max(vis.t, q.top), r: Math.min(vis.r, q.right), b: Math.min(vis.b, q.bottom) };
        // un părinte cu overflow hidden/clip (nu derulare) care taie din text: text pierdut
        const scrolls = /(auto|scroll)/.test(ps.overflow + ps.overflowX + ps.overflowY);
        const lost = (vis.r - vis.l) - (next.r - next.l) > 1 || (vis.b - vis.t) - (next.b - next.t) > 1;
        if (!scrolls && lost && !ellipsis && next.r - next.l >= 1 && next.b - next.t >= 1) cut = cut || p;
        vis = next;
      }
    }
    if (vis.r - vis.l < 1 || vis.b - vis.t < 1) continue;
    const text = el.textContent.trim().slice(0, 40);
    if (cut) bad.push(`tăiat de părinte: "${text}"`);
    leaves.push({ el, vis, text });
  }
  for (let i = 0; i < leaves.length; i++) {
    const a = leaves[i];
    if (!a.el.classList.contains('truncate') && a.el.scrollWidth > a.el.clientWidth + 1 && getComputedStyle(a.el).overflow !== 'visible')
      bad.push(`iese din cutie: "${a.text}"`);
    for (let j = i + 1; j < leaves.length; j++) {
      const b = leaves[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const w = Math.min(a.vis.r, b.vis.r) - Math.max(a.vis.l, b.vis.l);
      const h = Math.min(a.vis.b, b.vis.b) - Math.max(a.vis.t, b.vis.t);
      if (w > 2 && h > 2) bad.push(`"${a.text}" peste "${b.text}" (${w.toFixed(0)}×${h.toFixed(0)})`);
    }
  }
  // derulare orizontală într-un panou: ceva nu încape pe lățime
  for (const el of root.querySelectorAll('*')) {
    const st = getComputedStyle(el);
    if (/(auto|scroll)/.test(st.overflowX) && el.scrollWidth > el.clientWidth + 1)
      bad.push(`derulare orizontală (${el.scrollWidth}>${el.clientWidth}): "${el.textContent.trim().slice(0, 30)}"`);
  }
  for (const c of root.querySelectorAll('button, a, label'))
    if (c.scrollWidth > c.clientWidth + 1) bad.push(`control tăiat: "${c.textContent.trim()}"`);
  return { count: leaves.length, bad };
}
"""


def test_montaj_1920(app_url):
    pw = pytest.importorskip("playwright.sync_api")
    exe = chrome_path()
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")

        # evenimentele exemplu s-au aplicat: 3 surse, 3 clipuri, montajul cu 8 cadre
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
        for panel in ("panel-sources", "panel-program", "panel-why", "panel-clips", "panel-timeline"):
            assert page.get_by_test_id(panel).is_visible(), panel
        assert page.locator("[data-testid^=monitor-]").count() == 3
        assert page.get_by_test_id("sync-badge").filter(has_text="caută").count() == 1
        # valorile vin din fixtures/, nu scrise de mână
        expected = program_clip_expected()
        moment = next(m for m in fixture("moments") if m["id"] == expected["moment_id"])
        program = page.get_by_test_id("panel-program")
        assert program.get_attribute("data-clip-id") == expected["id"]
        assert page.get_by_test_id("score-total").inner_text().replace("\n", "") == f"{round(moment['score_total'])}/100"
        parts = page.get_by_test_id("score-parts").locator("li")
        assert parts.count() == 5
        maxes = {"hook": 25, "strength": 25, "clarity": 20, "reaction": 15, "quality": 15}
        for i, key in enumerate(maxes):
            got = parts.nth(i).locator("span.tabular").inner_text().replace("\n", "")
            assert got == f"{round(moment['score'][key])}/{maxes[key]}", (key, got)
        conf = f"{moment['confidence']:.2f}".replace(".", ",")
        assert page.get_by_test_id("confidence").inner_text().startswith(conf)
        assert page.get_by_label("Zone rezervate").is_checked()
        assert page.get_by_test_id("approve").is_enabled()
        box = page.locator("[data-testid=panel-program] .aspect-\\[9\\/16\\]").bounding_box()
        assert box and abs(box["width"] / box["height"] - 9 / 16) < 0.01

        # Aprobă cu tasta A (în mod exemplu, doar pe ecran): același clip, aprobat în ambele panouri
        cid = expected["id"]
        page.keyboard.press("a")
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'aprobat'")
        assert program.get_attribute("data-clip-id") == cid
        row = page.locator(f"[data-testid=clip-row][data-clip-id={cid}]")
        assert row.get_by_test_id("clip-row-status").inner_text() == "aprobat"
        assert page.locator("[data-testid=clip-row-status]", has_text="aprobat").count() == 1
        assert page.get_by_test_id("approve").inner_text().strip() == "Aprobat"
        assert page.get_by_test_id("approve").is_disabled()
        # tasta ținută (repeat) nu respinge: R cu repeat=true e ignorat
        page.evaluate("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'r', repeat: true}))")
        page.wait_for_timeout(100)
        assert page.get_by_test_id("clip-status").inner_text() == "aprobat"
        # pe ecran nu apar ID-uri interne, „±0,00 s” sau trimiteri la blocuri
        body = page.locator("main").inner_text()
        for bad in ("clip-000", "±", "B4"):
            assert bad not in body, bad

        page.wait_for_timeout(300)
        result = page.evaluate(OVERLAP_JS)
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / "montaj-1920x1080.png"))
        browser.close()

    assert not errors, errors
    assert result["count"] > 50
    assert not result["bad"], "\n".join(result["bad"])


# B2: regula decalajului (contract 0.4.0), insigna prinsă cu decalaj, referința,
# butonul „Taie ultimele 20 s” (în mod exemplu nu cheamă serverul).
OFFSET_JS = r"""
() => {
  const st = window.__greffier.getState();
  const src = st.state.sources.find(s => !s.sync_reference && s.sync_state !== 'locked') || st.state.sources[0];
  for (const [i, track] of [[0, 'archive'], [1, 'proxy']])
    st.apply({ type: 'segment.added', seq: 9990 + i, t: 0, data: { source_id: src.id, index: 900 + i,
               start_t: 10 + i, end_t: 12 + i, file: '/media/x.ts', track } });
  const s1 = window.__greffier.getState().state;
  const before = s1.segments.filter(g => g.source_id === src.id).map(g => [g.start_t, g.end_t]);
  const other = s1.segments.filter(g => g.source_id !== src.id).map(g => g.start_t);
  st.apply({ type: 'source.updated', seq: 9999, t: 0,
             data: { ...src, offset_s: src.offset_s + 2.5, sync_state: 'locked', sync_confidence: 12 } });
  const s2 = window.__greffier.getState().state;
  const after = s2.segments.filter(g => g.source_id === src.id).map(g => [g.start_t, g.end_t]);
  // un segment sosit după decalajul nou are deja timpii noi: nu se mai mută
  st.apply({ type: 'segment.added', seq: 9998, t: 0, data: { source_id: src.id, index: 950,
             start_t: 40, end_t: 42, file: '/media/y.ts', track: 'proxy' } });
  const late = window.__greffier.getState().state.segments.find(g => g.source_id === src.id && g.index === 950);
  const other2 = s2.segments.filter(g => g.source_id !== src.id).map(g => g.start_t);
  return { id: src.id, before, after, late: [late.start_t, late.end_t], same: JSON.stringify(other) === JSON.stringify(other2) };
}
"""


def test_live_rules_b2(app_url):
    pw = pytest.importorskip("playwright.sync_api")
    exe = chrome_path()
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)

        # referința (src-wide în exemple) are insigna „referință”, fără raport
        assert page.get_by_test_id("sync-badge").filter(has_text="referință").count() == 1

        r = page.evaluate(OFFSET_JS)
        assert r["before"], "sursa nu are segmente în exemple"
        assert len(r["after"]) == len(r["before"])
        assert all(abs(a[0] - b[0] - 2.5) < 1e-6 and abs(a[1] - b[1] - 2.5) < 1e-6
                   for a, b in zip(r["after"], r["before"]))
        assert r["late"] == [40, 42]
        assert r["same"]
        badge = page.get_by_test_id(f"monitor-{r['id']}").get_by_test_id("sync-badge")
        assert badge.inner_text().startswith("prinsă +")

        page.get_by_test_id("cut-last").click()
        assert page.get_by_test_id("cut-note").inner_text() == "Doar pe serverul live"
        browser.close()
    assert not errors, errors


# Recenzia B2: „Taie ultimele 20 s” pe un POST simulat (fetch înlocuit în pagină), în mod live:
# 202 + dublu-clic, clip.created înainte și după răspuns, eșecul randării din jurnal, 409, 422.
CUT_STUB_JS = r"""
() => {
  const g = window.__greffier.getState();
  g.apply({ type: 'clock', seq: 0, t: 0, data: { ...g.state.clock, mode: 'live' } });
  window.__posts = 0; window.__pending = [];
  const orig = window.fetch;
  window.fetch = (url, opts) => {
    if (opts && opts.method === 'POST' && String(url).endsWith('/api/clips')) {
      window.__posts++;
      return new Promise((res) => window.__pending.push(res));
    }
    return orig(url, opts);
  };
  window.__reply = (status, body) => window.__pending.shift()(
    new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
  window.__clip = (id) => {
    const s = window.__greffier.getState();
    s.apply({ type: 'clip.created', seq: 0, t: 0, data: { ...s.state.clips[0], id, status: 'ready' } });
  };
  window.__journal = (seq, text) => window.__greffier.getState().apply({ type: 'journal.appended', seq, t: 0,
    data: { seq, t: 0, kind: 'system', text, values: {}, confidence: 1 } });
}
"""


def accepted(cid: str) -> dict:
    return {"clip_id": cid, "source_id": "src-wide", "start_t": 0, "end_t": 20, "status": "rendering"}


def test_cut_button_b2(app_url):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        # reluarea exemplului (82 de evenimente la 0,02 s) trebuie să se termine: altfel un
        # `clock` venit după stub readuce modul exemplu
        page.wait_for_timeout(2500)
        page.evaluate(CUT_STUB_JS)
        btn, note = page.get_by_test_id("cut-last"), page.get_by_test_id("cut-note")
        program = page.get_by_test_id("panel-program")

        # 1. dublu-clic: un singur POST; 202, apoi clip.created după răspuns
        btn.dblclick()
        page.wait_for_timeout(100)
        assert page.evaluate("window.__posts") == 1
        assert btn.is_disabled() and note.inner_text() == "Se randează clipul…"
        page.evaluate("window.__reply(202, %s)" % json.dumps(accepted("clip-0100")))
        page.wait_for_timeout(100)
        assert btn.is_disabled()  # 202 nu încheie cererea: abia clip.created
        page.evaluate("window.__clip('clip-0100')")
        page.wait_for_function("!document.querySelector('[data-testid=cut-last]').disabled")
        assert note.count() == 0
        assert program.get_attribute("data-clip-id") == "clip-0100"

        # 2. clip.created înainte de răspunsul HTTP
        btn.click()
        page.evaluate("window.__clip('clip-0101')")
        page.evaluate("window.__reply(202, %s)" % json.dumps(accepted("clip-0101")))
        page.wait_for_function("!document.querySelector('[data-testid=cut-last]').disabled")
        assert program.get_attribute("data-clip-id") == "clip-0101"

        # 3. randarea cade după 202: linia din jurnal deblochează butonul și arată motivul
        btn.click()
        page.evaluate("window.__reply(202, %s)" % json.dumps(accepted("clip-0102")))
        page.wait_for_timeout(100)
        assert btn.is_disabled()
        page.evaluate("window.__journal(90001, 'Clipul la comandă nu a ieșit: arhiva e prea scurtă')")
        page.wait_for_function("!document.querySelector('[data-testid=cut-last]').disabled")
        assert "arhiva e prea scurtă" in note.inner_text()

        # 4. 409 și 422: mesajul serverului, butonul liber
        for status, code, msg in ((409, "render_busy", "Se randează deja un clip."),
                                  (422, "invalid_request", "Sursa nu are imagine.")):
            btn.click()
            page.evaluate("window.__reply(%d, %s)" % (status, json.dumps({"error": {"code": code, "message": msg}})))
            page.wait_for_function("!document.querySelector('[data-testid=cut-last]').disabled")
            assert note.inner_text() == msg
        assert page.evaluate("window.__posts") == 5
        browser.close()
    assert not errors, errors
