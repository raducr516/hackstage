"""B6 „Gata când” + reparații B6 (Astra + Neon):
Program pe clipul real, selector comun Program/WhyTable/Timeline cu gardă clip.edit_id === edit.id,
clic/tastatură pe rând (inclusiv Edit fără Clip și cadru borrowed) → salt în <video> și evidențiere
verificată pe pixelii canvasului, sincronizare inversă la redare (traversare reală de graniță cu 0 seek-uri,
pauză și secunda 0), tranziție rendering → ready cu același URL, auto-încărcare ready/review,
reconectare hello + protecția selecției manuale, stări render running/stopped/failed,
și Aprobă/Respinge izolate pe (clipId, startedAt) cu dublu-submit și WS autoritar.
"""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture  # noqa: F401
from test_timeline import _serve_file_with_ranges


def _make_mp4(tmp_path, name: str = "final.mp4", duration_s: int = 16, color: str = "#1e3a8a"):
    ffmpeg = os.environ.get("GREFFIER_FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg lipsește")
    mp4 = tmp_path / name
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s=180x320:d={duration_s}:r=25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(mp4),
        ],
        check=True,
    )
    return mp4


def _wait_replay_done(page) -> None:
    """Așteaptă explicit finalizarea reluării exemplului (fără pauze fixe)."""
    page.wait_for_function(
        "window.__greffier && window.__greffier.getState().state !== null"
        " && window.__greffier.getState().state.clips.length === 3"
        " && window.__greffier.getState().state.moments.length === 2"
        " && window.__greffier.getState().state.edits.length === 1"
        " && window.__greffier.getState().state.clock.now_t >= 180"
        " && document.querySelectorAll('[data-testid=why-row]').length === 8"
        " && window.__timeline && window.__timeline.getState().hits.length > 0",
        timeout=20000,
    )


def test_b6_c3_full_pipeline_autoload_and_states(app_url, tmp_path):  # noqa: F811
    """1. Drumul complet C3, stări render (stopped/failed/running), Edit fără Clip,
    cadru borrowed cu seek real, tranziție rendering → ready cu același URL,
    clip la comandă fără moștenire de Edit, clip review auto-încărcat,
    reconectare hello și protecția selecției manuale."""
    pw = pytest.importorskip("playwright.sync_api")
    mp4_1 = _make_mp4(tmp_path, "clip-b6-1.mp4", duration_s=16, color="#1e3a8a")
    mp4_2 = _make_mp4(tmp_path, "clip-b6-2.mp4", duration_s=16, color="#065f46")
    srv1, mp4_url_1 = _serve_file_with_ranges(mp4_1)
    srv2, mp4_url_2 = _serve_file_with_ranges(mp4_2)

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(app_url + "/montaj")
            _wait_replay_done(page)

            # Pornim o seară live goală (fără faze, montaje sau clipuri)
            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              const base = g.state;
              g.apply({
                type: 'hello', seq: 0, t: 60,
                data: {
                  ...base,
                  clock: { mode: 'live', now_t: 60, speed: 1, started_at: '2026-12-12T22:00:00+02:00' },
                  moments: [],
                  edits: [],
                  clips: [],
                  journal: [],
                  processes: base.processes.map(pr => pr.name === 'render' ? { ...pr, state: 'stopped', message: '' } : pr),
                },
              });
            }""")
            page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 0", timeout=5000)

            # 1a. Sosește moment.created (ready, scor >= 50) → Program arată „Se montează…”
            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              g.apply({
                type: 'moment.created', seq: 1, t: 95,
                data: {
                  id: 'mom-live-1',
                  kind: 'drop',
                  start_t: 80.0,
                  peak_t: 89.0,
                  end_t: 96.0,
                  status: 'ready',
                  subject: 'Explozia la refren',
                  score: { hook: 20, strength: 22, clarity: 16, reaction: 13, quality: 13 },
                  score_total: 84,
                  confidence: 0.91,
                  reason: 'Sala a urcat cu 9,4 abateri la refren.',
                  top_text: 'Explozia la refren',
                  post_text: 'Explozia la refren. Montat automat cu AI.',
                  safety_flags: [],
                  origin: 'local',
                  created_at: '2026-12-12T22:01:35+02:00',
                },
              });
            }""")
            page.wait_for_selector("[data-testid=program-work-state]", timeout=5000)
            assert "Se montează" in page.get_by_test_id("program-work-state").inner_text()

            # 1b. Sosește edit.created (cu render stopped → „În așteptarea randării”, apoi failed → „Randare oprită / eșuată”,
            #     apoi running → „Se randează…”). Clic în WhyTable și Timeline pe Edit fără Clip sincronizează panourile.
            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              g.apply({
                type: 'edit.created', seq: 2, t: 96,
                data: {
                  id: 'edit-live-1',
                  moment_id: 'mom-live-1',
                  profile_id: 'label',
                  tempo_bpm: 120.0,
                  clip_start_t: 80.0,
                  clip_end_t: 96.0,
                  audio_source_id: 'src-wide',
                  cuts: [
                    { start_t: 80.0, end_t: 84.0, source_id: 'src-wide', angle: 'wide', beats: 8, borrowed: false, crop: [], visibility: 0.8, reason: 'deschidere largă' },
                    { start_t: 84.0, end_t: 88.0, source_id: 'src-close', angle: 'closeup', beats: 8, borrowed: false, crop: [], visibility: 0.9, reason: 'solistul pe refren' },
                    { start_t: 88.0, end_t: 92.0, source_id: 'src-wide', angle: 'crowd', beats: 8, borrowed: true, crop: [], visibility: 0.85, reason: 'reacția publicului' },
                    { start_t: 92.0, end_t: 96.0, source_id: 'src-close', angle: 'closeup', beats: 8, borrowed: false, crop: [], visibility: 0.9, reason: 'încheiere pe solist' },
                  ],
                },
              });
            }""")
            page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 4", timeout=5000)
            work_el = page.get_by_test_id("program-work-state")
            assert work_el.get_attribute("data-work-phase") == "waiting"
            assert "În așteptarea randării" in work_el.inner_text()

            # Proces render failed → „Randare oprită / eșuată” cu mesajul lui
            page.evaluate(r"""() => {
              window.__greffier.getState().apply({
                type: 'process.updated', seq: 3, t: 96.5,
                data: { name: 'render', state: 'failed', pid: null, heartbeat_at: '2026-12-12T22:01:36+02:00', lag_s: null, message: 'ffmpeg a ieșit cu cod 1' },
              });
            }""")
            page.wait_for_function(
                "document.querySelector('[data-testid=program-work-state]')?.getAttribute('data-work-phase') === 'failed'",
                timeout=5000,
            )
            failed_txt = work_el.inner_text()
            assert "Randare oprită / eșuată" in failed_txt
            assert "ffmpeg a ieșit cu cod 1" in failed_txt

            # Clic pe rândul 2 (borrowed) în WhyTable cât NU există clip → sincronizează Timeline (Clipul) + cut-info
            page.locator("[data-testid=why-row]").nth(2).click()
            page.wait_for_function("window.__timeline.getState().mode === 'clip'", timeout=5000)
            page.wait_for_function("window.__timeline.getState().highlightedCutId === 'edit-live-1#2'", timeout=5000)
            assert abs(page.evaluate("window.__timeline.getState().playhead") - 88.0) < 0.1
            assert page.locator("[data-testid=program-video]").count() == 0

            # Clic direct pe cadrul 1 în Timeline pe Edit fără Clip → sincronizează WhyTable la rândul 1
            page.wait_for_function(
                "window.__timeline.getState().hits.some(h => h.kind === 'cut' && h.block.cutIndex === 1)",
                timeout=5000,
            )
            tl_box = page.get_by_test_id("timeline-canvas").bounding_box()
            assert tl_box
            cut1 = page.evaluate("window.__timeline.getState().hits.find(h => h.kind === 'cut' && h.block.cutIndex === 1)")
            assert cut1 is not None
            page.mouse.click(tl_box["x"] + (cut1["x0"] + cut1["x1"]) / 2, tl_box["y"] + (cut1["y0"] + cut1["y1"]) / 2)
            page.wait_for_function(
                "document.querySelectorAll('[data-testid=why-row]')[1]?.dataset.active === 'true'",
                timeout=5000,
            )
            assert page.evaluate("window.__timeline.getState().highlightedCutId") == "edit-live-1#1"

            # Proces render running → „Se randează…” fără ID intern
            page.evaluate(r"""() => {
              window.__greffier.getState().apply({
                type: 'process.updated', seq: 4, t: 97,
                data: { name: 'render', state: 'running', pid: 5001, heartbeat_at: '2026-12-12T22:01:37+02:00', lag_s: null, message: 'clip-0010 în lucru' },
              });
            }""")
            page.wait_for_function(
                "document.querySelector('[data-testid=program-work-state]')?.getAttribute('data-work-phase') === 'rendering'",
                timeout=5000,
            )
            borrowed = page.get_by_test_id("borrowed")
            assert borrowed.count() == 1
            assert "împrumutat · 22:01:28" in borrowed.first.inner_text()
            work_txt = work_el.inner_text()
            assert "Se randează" in work_txt
            assert "clip-0010" not in work_txt

            # 1c. Sosește clip.created (ready, MP4 #1) → se încarcă automat în Program;
            #     eticheta „Montat automat cu AI” e curată (fără „· ”), iar clic pe cadrul borrowed face seek real
            page.evaluate(
                """(url) => {
                  const g = window.__greffier.getState();
                  g.apply({
                    type: 'process.updated', seq: 5, t: 99,
                    data: { name: 'render', state: 'idle', pid: 5001, heartbeat_at: '2026-12-12T22:01:39+02:00', lag_s: null, message: '' },
                  });
                  g.apply({
                    type: 'clip.created', seq: 6, t: 99,
                    data: {
                      id: 'clip-live-1',
                      moment_id: 'mom-live-1',
                      edit_id: 'edit-live-1',
                      source_id: null,
                      start_t: null,
                      end_t: null,
                      profile_id: 'label',
                      style_id: 'plain',
                      files: { clean: null, final: url, poster: null },
                      status: 'ready',
                      rights: 'written_consent',
                      texts: { top_text: 'Explozia la refren', post_text: 'Explozia la refren. Montat automat cu AI.', name_band: '' },
                      duration_s: 16.0,
                      width: 1080,
                      height: 1920,
                      timings_s: { total: 2.7 },
                      created_at: '2026-12-12T22:01:39+02:00',
                    },
                  });
                }""",
                mp4_url_1,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-1'",
                timeout=5000,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=program-video]')?.readyState >= 1",
                timeout=10000,
            )
            ai_txt = page.get_by_test_id("ai-disclosure").inner_text().strip()
            assert ai_txt == "Montat automat cu AI", ai_txt

            # Salt efectiv pe cadrul borrowed: true (rândul 2 → offset 88 - 80 = 8.0 s)
            page.locator("[data-testid=why-row]").nth(2).click()
            page.wait_for_function(
                "Math.abs((document.querySelector('[data-testid=program-video]')?.currentTime ?? -1) - 8.0) < 0.25",
                timeout=5000,
            )
            assert page.evaluate("window.__timeline.getState().highlightedCutId") == "edit-live-1#2"

            # 1d. Clip la comandă (edit_id: null) care intră în rendering cu URL deja prezent (mp4_url_2),
            #     apoi trece în ready păstrând ACELAȘI URL: <video> se reîncarcă pe mp4_url_2, listenerii se atașează,
            #     și WhyTable NU moștenește edit-live-1!
            page.evaluate(
                """(url2) => {
                  const g = window.__greffier.getState();
                  g.apply({
                    type: 'process.updated', seq: 7, t: 105,
                    data: { name: 'render', state: 'running', pid: 5001, heartbeat_at: '2026-12-12T22:01:45+02:00', lag_s: null, message: 'clip-0011 în lucru' },
                  });
                  g.apply({
                    type: 'clip.created', seq: 8, t: 105,
                    data: {
                      id: 'clip-live-2',
                      moment_id: null,
                      edit_id: null,
                      source_id: 'src-wide',
                      start_t: 85.0,
                      end_t: 101.0,
                      profile_id: 'label',
                      style_id: 'plain',
                      files: { clean: null, final: url2, poster: null },
                      status: 'rendering',
                      rights: 'own',
                      texts: { top_text: 'Clip la comandă', post_text: 'Montat automat cu AI.', name_band: '' },
                      duration_s: 16.0,
                      width: 1080,
                      height: 1920,
                      timings_s: {},
                      created_at: '2026-12-12T22:01:45+02:00',
                    },
                  });
                }""",
                mp4_url_2,
            )
            page.wait_for_selector("[data-testid=program-bg-work]", timeout=5000)
            bg_txt = page.get_by_test_id("program-bg-work").inner_text()
            assert "Se randează: clip #11" in bg_txt and "… ·" not in bg_txt, bg_txt
            assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-live-1"

            # Selectăm clip-live-2 cât e încă rendering (video ascuns de fgWork), apoi trece în ready cu ACELAȘI URL
            page.locator("[data-testid=clip-row][data-clip-id=clip-live-2]").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=program-work-state]')?.getAttribute('data-work-phase') === 'rendering'",
                timeout=5000,
            )
            assert page.locator("[data-testid=why-row]").count() == 0  # clip la comandă: NU moștenește edit-live-1

            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              const c2 = g.state.clips.find(c => c.id === 'clip-live-2');
              g.apply({
                type: 'process.updated', seq: 9, t: 108,
                data: { name: 'render', state: 'idle', pid: 5001, heartbeat_at: '2026-12-12T22:01:48+02:00', lag_s: null, message: '' },
              });
              g.apply({ type: 'clip.updated', seq: 10, t: 108, data: { ...c2, status: 'ready' } });
            }""")
            page.wait_for_function(
                "(u) => { const v = document.querySelector('[data-testid=program-video]'); return v && v.src === u && v.readyState >= 1; }",
                arg=mp4_url_2,
                timeout=10000,
            )
            # Verificăm că listenerii pe noul <video> (după rendering → ready cu același URL) raportează poziția în Timeline
            page.evaluate(r"""async () => {
              const v = document.querySelector('[data-testid=program-video]');
              v.currentTime = 4.2;
              await new Promise(res => v.addEventListener('seeked', res, { once: true }));
            }""")
            page.wait_for_function("Math.abs(window.__timeline.getState().playhead - 89.2) < 0.25", timeout=5000)
            assert page.locator("[data-testid=why-row]").count() == 0

            # 1e. Clip nou cu status 'review' → se auto-încarcă în Program
            page.evaluate(
                """(url1) => {
                  const g = window.__greffier.getState();
                  g.apply({
                    type: 'clip.created', seq: 11, t: 112,
                    data: {
                      id: 'clip-live-3',
                      moment_id: 'mom-live-1',
                      edit_id: 'edit-live-1',
                      source_id: null,
                      start_t: null,
                      end_t: null,
                      profile_id: 'label',
                      style_id: 'plain',
                      files: { clean: null, final: url1, poster: null },
                      status: 'review',
                      rights: 'written_consent',
                      texts: { top_text: 'De văzut rapid', post_text: 'Montat automat cu AI.', name_band: '' },
                      duration_s: 16.0,
                      width: 1080,
                      height: 1920,
                      timings_s: { total: 2.1 },
                      created_at: '2026-12-12T22:01:52+02:00',
                    },
                  });
                }""",
                mp4_url_1,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-3'",
                timeout=5000,
            )
            page.wait_for_function(
                "(u) => { const v = document.querySelector('[data-testid=program-video]'); return v && v.src === u && v.readyState >= 1; }",
                arg=mp4_url_1,
                timeout=10000,
            )

            # 1f. Fază nouă mom-live-2 cu edit-live-2 (fără clip):
            #     cât clip-live-3 e activ, WhyTable rămâne pe edit-live-1 (NU afișează edit-live-2 peste video-ul lui clip-live-3);
            #     când utilizatorul selectează mom-live-2, Program arată starea de lucru (nu clip-live-3) și WhyTable trece pe edit-live-2!
            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              g.apply({
                type: 'moment.created', seq: 12, t: 120,
                data: {
                  id: 'mom-live-2',
                  kind: 'singalong',
                  start_t: 110.0,
                  peak_t: 116.0,
                  end_t: 122.0,
                  status: 'ready',
                  subject: 'Refrenul doi',
                  score: { hook: 19, strength: 20, clarity: 15, reaction: 13, quality: 12 },
                  score_total: 79,
                  confidence: 0.85,
                  reason: 'Publicul a cântat refrenul doi.',
                  top_text: 'Refrenul doi',
                  post_text: 'Refrenul doi.',
                  safety_flags: [],
                  origin: 'local',
                  created_at: '2026-12-12T22:02:00+02:00',
                },
              });
              g.apply({
                type: 'edit.created', seq: 13, t: 121,
                data: {
                  id: 'edit-live-2',
                  moment_id: 'mom-live-2',
                  profile_id: 'label',
                  tempo_bpm: 120.0,
                  clip_start_t: 110.0,
                  clip_end_t: 122.0,
                  audio_source_id: 'src-wide',
                  cuts: [
                    { start_t: 110.0, end_t: 116.0, source_id: 'src-wide', angle: 'wide', beats: 12, borrowed: false, crop: [], visibility: 0.8, reason: 'deschidere refren doi' },
                    { start_t: 116.0, end_t: 122.0, source_id: 'src-close', angle: 'closeup', beats: 12, borrowed: false, crop: [], visibility: 0.9, reason: 'final refren doi' },
                  ],
                },
              });
            }""")
            page.wait_for_function("document.querySelectorAll('[data-testid=moment-row]').length === 2", timeout=5000)
            # Clipul clip-live-3 e încă activ → WhyTable păstrează cele 4 cadre ale lui edit-live-1 (NU 2 ale lui edit-live-2!)
            assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-live-3"
            assert page.locator("[data-testid=why-row]").count() == 4

            # Utilizatorul selectează explicit mom-live-2 → Program trece pe starea de lucru (fără video vechi), WhyTable pe 2 cadre
            page.locator("[data-testid=moment-row][data-moment-id=mom-live-2]").click()
            page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 2", timeout=5000)
            assert page.locator("[data-testid=program-video]").count() == 0
            assert page.get_by_test_id("program-work-state").get_attribute("data-work-phase") == "waiting"

            # 1g. Reconectare hello (același started_at) cu selecție auto → actualizează la clip mai nou;
            #     selecția manuală e protejată la reluarea clip.created pentru un clip deja văzut și la hello!
            page.evaluate(
                """(url2) => {
                  const g = window.__greffier.getState();
                  // revenim la selecție automată pe clip-live-3
                  g.selectClip(null);
                  const cur = g.state;
                  const c4 = {
                    id: 'clip-live-4',
                    moment_id: 'mom-live-2',
                    edit_id: 'edit-live-2',
                    source_id: null,
                    start_t: null,
                    end_t: null,
                    profile_id: 'label',
                    style_id: 'plain',
                    files: { clean: null, final: url2, poster: null },
                    status: 'ready',
                    rights: 'own',
                    texts: { top_text: 'Refrenul doi', post_text: 'Montat automat cu AI.', name_band: '' },
                    duration_s: 12.0,
                    width: 1080,
                    height: 1920,
                    timings_s: { total: 1.9 },
                    created_at: '2026-12-12T22:02:05+02:00',
                  };
                  g.apply({ type: 'hello', seq: 14, t: 125, data: { ...cur, clips: [...cur.clips, c4] } });
                }""",
                mp4_url_2,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-4'",
                timeout=5000,
            )
            # Selectăm manual clip-live-1, apoi reluăm clip.created pentru clip-live-4 (deja văzut) și un hello identic
            page.locator("[data-testid=clip-row][data-clip-id=clip-live-1]").click()
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-1'",
                timeout=5000,
            )
            page.evaluate(r"""() => {
              const g = window.__greffier.getState();
              const c4 = g.state.clips.find(c => c.id === 'clip-live-4');
              g.apply({ type: 'clip.created', seq: 15, t: 126, data: c4 });
              g.apply({ type: 'hello', seq: 16, t: 126, data: g.state });
            }""")
            page.wait_for_timeout(100)
            assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-live-1"
            assert page.evaluate("window.__greffier.getState().selectionSource") == "manual"

            browser.close()
    finally:
        srv1.shutdown()
        srv2.shutdown()

    assert not errors, errors


def test_b6_why_table_click_keyboard_timeline_and_playback_sync(app_url, tmp_path):  # noqa: F811
    """2. Clic și Enter pe rând din „De ce așa” → Cronologia trece pe Clipul, evidențiază cadrul
    (verificat pe pixelii canvasului), <video>.currentTime sare exact; apoi redarea pornește ÎNAINTE
    de granița dintre cadre și traversează granița cu 0 seek-uri, plus sincronizare la pauză și la secunda 0."""
    pw = pytest.importorskip("playwright.sync_api")
    mp4 = _make_mp4(tmp_path, "clip-sync.mp4", duration_s=30)
    srv, mp4_url = _serve_file_with_ranges(mp4)
    edit_fix = fixture("edits")[0]

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(app_url + "/montaj")
            _wait_replay_done(page)

            # Atașăm MP4-ul real la clipul montat și ne asigurăm că Cronologia e pe „Seara”
            page.evaluate(
                """(url) => {
                  const g = window.__greffier.getState();
                  const clip = g.state.clips.find(c => c.edit_id === 'edit-0001');
                  g.apply({ type: 'clip.updated', seq: 96001, t: 0, data: { ...clip, files: { ...clip.files, final: url } } });
                  g.selectClip(clip.id);
                }""",
                mp4_url,
            )
            page.wait_for_function("document.querySelector('[data-testid=program-video]')?.readyState >= 1", timeout=10000)
            assert page.evaluate("window.__timeline.getState().mode") == "evening"

            page.evaluate(r"""() => {
              window.__seeked = 0;
              document.querySelector('[data-testid=program-video]').addEventListener('seeked', () => { window.__seeked++; });
            }""")

            # 2a. Clic pe rândul 4 (drop-ul: start_t 89.25 → offset 11.25 s) + verificare pixeli galbeni pe canvas
            page.locator("[data-testid=why-row]").nth(4).click()
            page.wait_for_function("window.__seeked >= 1", timeout=5000)
            page.wait_for_function(
                "window.__timeline.getState().mode === 'clip' && window.__timeline.getState().highlightedCutId === 'edit-0001#4'",
                timeout=5000,
            )
            page.evaluate("window.__timeline.paintNow()")

            expected_4 = edit_fix["cuts"][4]["start_t"] - edit_fix["clip_start_t"]
            st4 = page.evaluate(r"""() => {
              const c = document.querySelector('[data-testid=timeline-canvas]');
              const ctx = c.getContext('2d');
              const dpr = window.devicePixelRatio || 1;
              const tl = window.__timeline.getState();
              const countAccent = (idx) => {
                const h = tl.hits.find(x => x.kind === 'cut' && x.block.cutIndex === idx);
                if (!h) return 0;
                const x0 = Math.max(0, Math.floor((h.x0 - 2) * dpr));
                const y0 = Math.max(0, Math.floor((h.y0 - 2) * dpr));
                const w = Math.max(1, Math.min(c.width - x0, Math.ceil((h.x1 - h.x0 + 4) * dpr)));
                const hh = Math.max(1, Math.min(c.height - y0, Math.ceil((h.y1 - h.y0 + 4) * dpr)));
                const data = ctx.getImageData(x0, y0, w, hh).data;
                let n = 0;
                for (let i = 0; i < data.length; i += 4) {
                  // accent #f2d24b = (242, 210, 75)
                  if (data[i] > 210 && data[i + 1] > 180 && data[i + 2] < 120) n++;
                }
                return n;
              };
              return {
                currentTime: document.querySelector('[data-testid=program-video]').currentTime,
                tl,
                accent4: countAccent(4),
                accent0: countAccent(0),
                activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
              };
            }""")
            assert abs(st4["currentTime"] - expected_4) < 0.25, st4
            assert st4["tl"]["mode"] == "clip"
            assert abs(st4["tl"]["playhead"] - edit_fix["cuts"][4]["start_t"]) < 0.25, st4["tl"]
            assert st4["activeRows"] == [4], st4
            assert st4["accent4"] > 40 and st4["accent0"] == 0, (st4["accent4"], st4["accent0"])

            # 2b. Navigare cu tastatura (Enter pe rândul 2: 85.5 s → offset 7.5 s)
            row2 = page.locator("[data-testid=why-row]").nth(2)
            row2.focus()
            page.keyboard.press("Enter")
            page.wait_for_function("window.__seeked >= 2", timeout=5000)
            page.wait_for_function("window.__timeline.getState().highlightedCutId === 'edit-0001#2'", timeout=5000)

            expected_2 = edit_fix["cuts"][2]["start_t"] - edit_fix["clip_start_t"]
            st2 = page.evaluate(r"""() => ({
              currentTime: document.querySelector('[data-testid=program-video]').currentTime,
              playhead: window.__timeline.getState().playhead,
              activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
            })""")
            assert abs(st2["currentTime"] - expected_2) < 0.25, st2
            assert abs(st2["playhead"] - edit_fix["cuts"][2]["start_t"]) < 0.25, st2
            assert st2["activeRows"] == [2], st2

            # 2c. Traversare reală de graniță în timpul redării:
            #     pornim cu ~0,8 s ÎNAINTE de granița dintre cadrul 2 și 3 (granița e la 87.375 - 78.0 = 9.375 s),
            #     verificăm că suntem încă în cadrul 2 înainte de play(), apoi redăm peste graniță cu 0 seek-uri!
            boundary = edit_fix["cuts"][3]["start_t"] - edit_fix["clip_start_t"]
            start_before = boundary - 0.8
            page.evaluate(
                """async (t0) => {
                  const v = document.querySelector('[data-testid=program-video]');
                  v.muted = true;
                  v.currentTime = t0;
                  await new Promise(res => v.addEventListener('seeked', res, { once: true }));
                }""",
                start_before,
            )
            page.wait_for_function(
                "[...document.querySelectorAll('[data-testid=why-row]')][2]?.dataset.active === 'true'"
                " && window.__timeline.getState().highlightedCutId === 'edit-0001#2'",
                timeout=5000,
            )
            page.evaluate(r"""async () => {
              const v = document.querySelector('[data-testid=program-video]');
              window.__seeksDuringPlay = 0;
              v.addEventListener('seeking', () => { window.__seeksDuringPlay++; });
              await v.play();
            }""")
            page.wait_for_function(
                "(b) => { const v = document.querySelector('[data-testid=program-video]');"
                " return v.currentTime > b + 0.08"
                "   && [...document.querySelectorAll('[data-testid=why-row]')][3]?.dataset.active === 'true'"
                "   && window.__timeline.getState().highlightedCutId === 'edit-0001#3'; }",
                arg=boundary,
                timeout=5000,
            )
            assert page.evaluate("window.__seeksDuringPlay") == 0

            # 2d. Sincronizare unificată la PAUZĂ: după pause() în cadrul 3, Timeline NU revine la ultimul seek (cadrul 2)
            page.evaluate("document.querySelector('[data-testid=program-video]').pause()")
            page.wait_for_function("document.querySelector('[data-testid=program-video]').paused", timeout=3000)
            paused_st = page.evaluate(r"""() => ({
              currentTime: document.querySelector('[data-testid=program-video]').currentTime,
              tl: window.__timeline.getState(),
              activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
            })""")
            assert paused_st["activeRows"] == [3], paused_st
            assert paused_st["tl"]["highlightedCutId"] == "edit-0001#3", paused_st["tl"]
            assert abs(paused_st["tl"]["playhead"] - (edit_fix["clip_start_t"] + paused_st["currentTime"])) < 0.15

            # 2e. Sincronizare unificată la secunda 0 (în pauză): ambele panouri arată cadrul 0 și playhead la început
            page.evaluate(r"""async () => {
              const v = document.querySelector('[data-testid=program-video]');
              v.currentTime = 0;
              await new Promise(res => v.addEventListener('seeked', res, { once: true }));
            }""")
            page.wait_for_function(
                "[...document.querySelectorAll('[data-testid=why-row]')][0]?.dataset.active === 'true'"
                " && window.__timeline.getState().highlightedCutId === 'edit-0001#0'",
                timeout=5000,
            )
            zero_st = page.evaluate(r"""() => ({
              playhead: window.__timeline.getState().playhead,
              activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
            })""")
            assert zero_st["activeRows"] == [0], zero_st
            assert abs(zero_st["playhead"] - edit_fix["clip_start_t"]) < 0.05, zero_st

            # 2f. Verificare suprapuneri / tăieri la 1920x1080
            result = page.evaluate(OVERLAP_JS)
            browser.close()
    finally:
        srv.shutdown()

    assert not errors, errors
    assert not result["bad"], "\n".join(result["bad"])


def test_b6_approve_reject_live_shortcuts_and_errors(app_url):  # noqa: F811
    """3. Aprobă / Respinge cu tastele A și R pe server live simulat:
    POST /approve și /reject, erori 409/404, dublu-submit, WS autoritar peste HTTP întârziat
    și izolare pe (clipId, startedAt) la schimbarea clipului / serii în timpul unei cereri întârziate."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        _wait_replay_done(page)

        page.evaluate(r"""() => {
          const g = window.__greffier.getState();
          g.apply({ type: 'clock', seq: 0, t: 0, data: { ...g.state.clock, mode: 'live' } });
          window.__calls = [];
          window.__nextResp = null;
          window.__deferred = {};
          const orig = window.fetch;
          window.fetch = (url, opts) => {
            const u = String(url);
            if (opts && opts.method === 'POST' && /\/api\/clips\/[^/]+\/(approve|reject)$/.test(u)) {
              window.__calls.push(u);
              const m = u.match(/\/api\/clips\/([^/]+)\/(approve|reject)$/);
              const clipId = m[1];
              if (window.__deferred[clipId]) {
                const slot = window.__deferred[clipId];
                delete window.__deferred[clipId];
                return new Promise((resolve) => { slot.resolve = resolve; });
              }
              if (window.__nextResp) {
                const { status, body } = window.__nextResp;
                window.__nextResp = null;
                return Promise.resolve(new Response(JSON.stringify(body), {
                  status,
                  headers: { 'content-type': 'application/json' },
                }));
              }
              const clip = window.__greffier.getState().state.clips.find(c => c.id === clipId);
              const updated = { ...clip, status: m[2] === 'approve' ? 'approved' : 'rejected' };
              return Promise.resolve(new Response(JSON.stringify(updated), {
                status: 200,
                headers: { 'content-type': 'application/json' },
              }));
            }
            return orig(url, opts);
          };
        }""")

        # 3a. Tasta A pe clip-0002 → POST /api/clips/clip-0002/approve → aprobat în Program și ClipList
        assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-0002"
        page.keyboard.press("a")
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'aprobat'", timeout=5000)
        assert page.locator("[data-testid=clip-row][data-clip-id=clip-0002]").get_by_test_id("clip-row-status").inner_text() == "aprobat"
        assert page.get_by_test_id("approve").inner_text().strip() == "Aprobat"
        assert page.get_by_test_id("approve").is_disabled()

        # 3b. Selectăm clip-0001 și apăsăm R → POST /api/clips/clip-0001/reject → respins în ambele panouri
        page.locator("[data-testid=clip-row][data-clip-id=clip-0001]").click()
        page.wait_for_function("document.querySelector('[data-testid=panel-program]').getAttribute('data-clip-id') === 'clip-0001'", timeout=5000)
        page.keyboard.press("r")
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'respins'", timeout=5000)
        assert page.locator("[data-testid=clip-row][data-clip-id=clip-0001]").get_by_test_id("clip-row-status").inner_text() == "respins"

        # 3c. Erori 409 / 404 afișează mesajul serverului fără să blocheze butoanele
        for status, code, msg in (
            (409, "invalid_state", "Clipul a fost deja trimis."),
            (404, "not_found", "Clipul nu există."),
        ):
            page.evaluate(
                "(cfg) => { window.__nextResp = cfg; }",
                {"status": status, "body": {"error": {"code": code, "message": msg}}},
            )
            page.get_by_test_id("approve").click()
            page.wait_for_function(
                "(m) => document.querySelector('[data-testid=program-note]')?.textContent === m",
                arg=msg,
                timeout=5000,
            )
            assert page.get_by_test_id("approve").is_enabled()

        # 3d. Dublu-submit + WS autoritar peste HTTP întârziat:
        #     resetăm clip-0002 la ready, ținem POST-ul în zbor, dăm dublu-submit → 1 singur POST;
        #     între timp WS îl trece în rejected; când răspunsul HTTP 200 (approved) sosește, rămâne rejected!
        page.evaluate(r"""() => {
          const g = window.__greffier.getState();
          const c2 = g.state.clips.find(c => c.id === 'clip-0002');
          g.apply({ type: 'clip.updated', seq: 97001, t: 0, data: { ...c2, status: 'ready' } });
          g.selectClip('clip-0002');
          window.__calls = [];
          window.__slot2 = {};
          window.__deferred['clip-0002'] = window.__slot2;
        }""")
        page.wait_for_function("document.querySelector('[data-testid=panel-program]').getAttribute('data-clip-id') === 'clip-0002'", timeout=5000)
        page.evaluate(r"""() => {
          const btn = document.querySelector('[data-testid=approve]');
          btn.click();
          btn.click();
          window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' }));
        }""")
        page.wait_for_function("window.__calls.length === 1 && typeof window.__slot2.resolve === 'function'", timeout=5000)
        assert page.evaluate("window.__calls.length") == 1

        # WS sosește înainte de răspunsul HTTP întârziat
        page.evaluate(r"""() => {
          const g = window.__greffier.getState();
          const c2 = g.state.clips.find(c => c.id === 'clip-0002');
          g.apply({ type: 'clip.updated', seq: 97002, t: 0, data: { ...c2, status: 'rejected' } });
          window.__slot2.resolve(new Response(JSON.stringify({ ...c2, status: 'approved' }), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          }));
        }""")
        page.wait_for_timeout(120)
        assert page.get_by_test_id("clip-status").inner_text().strip() == "respins"

        # 3e. Izolare pe (clipId, startedAt): cerere întârziată pe clip-0002 NU blochează butoanele pe clip-0001
        #     și eroarea ei 409 NU apare pe clip-0001 (nici în seara următoare)!
        page.evaluate(r"""() => {
          const g = window.__greffier.getState();
          const c1 = g.state.clips.find(c => c.id === 'clip-0001');
          const c2 = g.state.clips.find(c => c.id === 'clip-0002');
          g.apply({ type: 'clip.updated', seq: 97003, t: 0, data: { ...c1, status: 'ready' } });
          g.apply({ type: 'clip.updated', seq: 97004, t: 0, data: { ...c2, status: 'ready' } });
          g.selectClip('clip-0002');
          window.__slotDelay = {};
          window.__deferred['clip-0002'] = window.__slotDelay;
        }""")
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'gata'", timeout=5000)
        page.get_by_test_id("approve").click()
        page.wait_for_function("typeof window.__slotDelay.resolve === 'function'", timeout=5000)

        # Schimbăm pe clip-0001 cât cererea lui clip-0002 e încă în zbor
        page.locator("[data-testid=clip-row][data-clip-id=clip-0001]").click()
        page.wait_for_function("document.querySelector('[data-testid=panel-program]').getAttribute('data-clip-id') === 'clip-0001'", timeout=5000)
        assert page.get_by_test_id("approve").is_enabled()

        # Putem aproba clip-0001 imediat!
        page.get_by_test_id("approve").click()
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'aprobat'", timeout=5000)

        # Acum cererea întârziată a lui clip-0002 eșuează cu 409 → eroarea NU apare pe clip-0001
        page.evaluate(r"""() => {
          window.__slotDelay.resolve(new Response(JSON.stringify({
            error: { code: 'invalid_state', message: 'Eroare întârziată doar pentru clip-0002.' },
          }), { status: 409, headers: { 'content-type': 'application/json' } }));
        }""")
        page.wait_for_timeout(120)
        assert page.locator("[data-testid=program-note]").count() == 0

        # În seara următoare (alt started_at), eroarea din seara veche nu apare nici pe clip-0002
        page.evaluate(r"""() => {
          const g = window.__greffier.getState();
          g.apply({
            type: 'hello', seq: 97010, t: 10,
            data: { ...g.state, clock: { ...g.state.clock, started_at: '2026-12-13T21:00:00+02:00' } },
          });
          g.selectClip('clip-0002');
        }""")
        page.wait_for_function("document.querySelector('[data-testid=panel-program]').getAttribute('data-clip-id') === 'clip-0002'", timeout=5000)
        assert page.locator("[data-testid=program-note]").count() == 0

        browser.close()

    assert not errors, errors
