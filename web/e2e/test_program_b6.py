"""B6 „Gata când”: Program pe clipul real, „De ce așa” din montajul real,
clic/tastatură pe rând → salt în <video> și evidențiere în cronologie,
sincronizare inversă la redare, cadre împrumutate, stări „Se montează…” / „Se randează…”,
auto-încărcare clip gata și Aprobă / Respinge cu tastele A și R pe server live simulat.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from test_montaj import OVERLAP_JS, SHOTS, app_url, chrome_path, fixture  # noqa: F401
from test_timeline import _serve_file_with_ranges


def _make_mp4(tmp_path, name: str = "final.mp4", duration_s: int = 16):
    ffmpeg = os.environ.get("GREFIER_FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg lipsește")
    mp4 = tmp_path / name
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=#1e3a8a:s=180x320:d={duration_s}:r=25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(mp4),
        ],
        check=True,
    )
    return mp4


def test_b6_c3_full_pipeline_autoload_and_states(app_url, tmp_path):  # noqa: F811
    """1. Drumul complet fază → montaj → randare → auto-încărcare în Program (cu MP4 real),
    inclusiv „Se montează…”, „Se randează…”, cadru împrumutat și eticheta „Montat automat cu AI”."""
    pw = pytest.importorskip("playwright.sync_api")
    mp4 = _make_mp4(tmp_path, "clip-b6.mp4", duration_s=16)
    srv, mp4_url = _serve_file_with_ranges(mp4)

    try:
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(app_url + "/montaj")
            page.wait_for_function("window.__grefier && window.__grefier.getState().state !== null", timeout=20000)
            page.wait_for_timeout(1800)  # așteptăm reluarea exemplului ca să nu suprascrie starea live simulată

            # Pornim o seară live goală (fără faze, montaje sau clipuri)
            page.evaluate(r"""() => {
              const g = window.__grefier.getState();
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
                  processes: base.processes.map(pr => pr.name === 'render' ? { ...pr, state: 'idle', message: '' } : pr),
                },
              });
            }""")
            page.wait_for_timeout(100)
            assert page.locator("[data-testid=clip-row]").count() == 0

            # 1a. Sosește moment.created (ready, scor >= 50) → Program arată „Se montează…”
            page.evaluate(r"""() => {
              const g = window.__grefier.getState();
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

            # 1b. Sosește edit.created (cu un cadru borrowed: true) → „De ce așa” arată cadrele reale
            #     și insigna „împrumutat · HH:MM:SS”, iar Program arată „Se randează…”
            page.evaluate(r"""() => {
              const g = window.__grefier.getState();
              g.apply({
                type: 'process.updated', seq: 2, t: 96,
                data: { name: 'render', state: 'running', pid: 5001, heartbeat_at: '2026-12-12T22:01:36+02:00', lag_s: null, message: 'clip-0010 în lucru' },
              });
              g.apply({
                type: 'edit.created', seq: 3, t: 96,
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
            borrowed = page.get_by_test_id("borrowed")
            assert borrowed.count() == 1
            # 22:00:00 + 88s = 22:01:28
            assert "împrumutat · 22:01:28" in borrowed.first.inner_text()
            work_txt = page.get_by_test_id("program-work-state").inner_text()
            assert "Se randează" in work_txt
            assert "clip-0010" not in work_txt  # ID intern curățat

            # 1c. Sosește clip.created (ready, cu MP4 real) → se încarcă automat în Program fără niciun clic
            page.evaluate(
                """(url) => {
                  const g = window.__grefier.getState();
                  g.apply({
                    type: 'process.updated', seq: 4, t: 99,
                    data: { name: 'render', state: 'idle', pid: 5001, heartbeat_at: '2026-12-12T22:01:39+02:00', lag_s: null, message: '' },
                  });
                  g.apply({
                    type: 'clip.created', seq: 5, t: 99,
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
                mp4_url,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-1'",
                timeout=5000,
            )
            page.wait_for_selector("[data-testid=program-video]", timeout=10000)
            page.wait_for_function(
                "document.querySelector('[data-testid=program-video]').readyState >= 1",
                timeout=10000,
            )
            assert "Montat automat cu AI" in page.get_by_test_id("ai-disclosure").inner_text()

            # 1d. Cât utilizatorul se uită la clip-live-1, sosește un clip în randare în fundal →
            #     Program păstrează clip-live-1 și arată banda discretă de fundal, apoi auto-încarcă la trecerea în ready
            page.evaluate(r"""() => {
              const g = window.__grefier.getState();
              g.apply({
                type: 'process.updated', seq: 6, t: 105,
                data: { name: 'render', state: 'running', pid: 5001, heartbeat_at: '2026-12-12T22:01:45+02:00', lag_s: null, message: 'clip-0011 în lucru' },
              });
              g.apply({
                type: 'clip.created', seq: 7, t: 105,
                data: {
                  id: 'clip-live-2',
                  moment_id: null,
                  edit_id: null,
                  source_id: 'src-wide',
                  start_t: 85.0,
                  end_t: 101.0,
                  profile_id: 'label',
                  style_id: 'plain',
                  files: { clean: null, final: null, poster: null },
                  status: 'rendering',
                  rights: 'own',
                  texts: { top_text: 'Clip nou', post_text: 'Montat automat cu AI.', name_band: '' },
                  duration_s: 16.0,
                  width: 1080,
                  height: 1920,
                  timings_s: {},
                  created_at: '2026-12-12T22:01:45+02:00',
                },
              });
            }""")
            page.wait_for_selector("[data-testid=program-bg-work]", timeout=5000)
            assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-live-1"
            assert "Se randează" in page.get_by_test_id("program-bg-work").inner_text()

            # Trecerea clip-live-2 din rendering → ready îl auto-încarcă în Program
            page.evaluate(
                """(url) => {
                  const g = window.__grefier.getState();
                  const c2 = g.state.clips.find(c => c.id === 'clip-live-2');
                  g.apply({
                    type: 'clip.updated', seq: 8, t: 108,
                    data: { ...c2, status: 'ready', files: { clean: null, final: url, poster: null } },
                  });
                }""",
                mp4_url,
            )
            page.wait_for_function(
                "document.querySelector('[data-testid=panel-program]')?.getAttribute('data-clip-id') === 'clip-live-2'",
                timeout=5000,
            )
            # O aprobare/respingere pe clip-live-1 (alt clip) NU schimbă selecția curentă (clip-live-2)
            page.evaluate(r"""() => {
              const g = window.__grefier.getState();
              const c1 = g.state.clips.find(c => c.id === 'clip-live-1');
              g.apply({ type: 'clip.updated', seq: 9, t: 109, data: { ...c1, status: 'approved' } });
            }""")
            page.wait_for_timeout(100)
            assert page.get_by_test_id("panel-program").get_attribute("data-clip-id") == "clip-live-2"

            browser.close()
    finally:
        srv.shutdown()

    assert not errors, errors


def test_b6_why_table_click_keyboard_timeline_and_playback_sync(app_url, tmp_path):  # noqa: F811
    """2. Clic și Enter pe rând din „De ce așa” → Cronologia trece pe Clipul, evidențiază cadrul,
    <video>.currentTime sare exact la offsetS; apoi redarea video actualizează rândul activ fără buclă de seek."""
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
            page.wait_for_function("document.querySelectorAll('[data-testid=why-row]').length === 8", timeout=20000)
            page.wait_for_timeout(1800)

            # Atașăm MP4-ul real la clipul montat și ne asigurăm că Cronologia e pe „Seara”
            page.evaluate(
                """(url) => {
                  const g = window.__grefier.getState();
                  const clip = g.state.clips.find(c => c.edit_id === 'edit-0001');
                  g.apply({ type: 'clip.updated', seq: 96001, t: 0, data: { ...clip, files: { ...clip.files, final: url } } });
                  g.selectClip(clip.id);
                }""",
                mp4_url,
            )
            page.wait_for_selector("[data-testid=program-video]", timeout=10000)
            page.wait_for_function("document.querySelector('[data-testid=program-video]').readyState >= 1", timeout=10000)
            assert page.evaluate("window.__timeline.getState().mode") == "evening"

            page.evaluate(r"""() => {
              window.__seeked = 0;
              document.querySelector('[data-testid=program-video]').addEventListener('seeked', () => { window.__seeked++; });
            }""")

            # 2a. Clic pe rândul 4 (drop-ul: start_t 89.25 → offset 11.25 s)
            page.locator("[data-testid=why-row]").nth(4).click()
            page.wait_for_function("window.__seeked >= 1", timeout=5000)
            page.wait_for_function("window.__timeline.getState().mode === 'clip'", timeout=5000)
            page.wait_for_timeout(120)

            expected_4 = edit_fix["cuts"][4]["start_t"] - edit_fix["clip_start_t"]
            st4 = page.evaluate(r"""() => ({
              currentTime: document.querySelector('[data-testid=program-video]').currentTime,
              tl: window.__timeline.getState(),
              activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
            })""")
            assert abs(st4["currentTime"] - expected_4) < 0.25, st4
            assert st4["tl"]["mode"] == "clip"
            assert abs(st4["tl"]["playhead"] - edit_fix["cuts"][4]["start_t"]) < 0.25, st4["tl"]
            assert st4["activeRows"] == [4], st4

            # 2b. Navigare cu tastatura (Enter pe rândul 2: 85.5 s → offset 7.5 s)
            row2 = page.locator("[data-testid=why-row]").nth(2)
            row2.focus()
            page.keyboard.press("Enter")
            page.wait_for_function("window.__seeked >= 2", timeout=5000)
            page.wait_for_timeout(100)

            expected_2 = edit_fix["cuts"][2]["start_t"] - edit_fix["clip_start_t"]
            st2 = page.evaluate(r"""() => ({
              currentTime: document.querySelector('[data-testid=program-video]').currentTime,
              playhead: window.__timeline.getState().playhead,
              activeRows: [...document.querySelectorAll('[data-testid=why-row]')].map((r, i) => r.dataset.active === 'true' ? i : -1).filter(i => i >= 0),
            })""")
            assert abs(st2["currentTime"] - expected_2) < 0.25, st2
            assert abs(st2["playhead"] - edit_fix["cuts"][2]["start_t"]) < 0.25, st2
            assert st2["activeRows"] == [2], st2

            # 2c. Sincronizare inversă la redare: pornim de lângă granița dintre cadrul 2 și 3 (offset 9.1 s,
            #     cadrul 3 începe la 87.375 - 78.0 = 9.375 s) și verificăm că rândul activ trece la 3 fără buclă de seek
            page.evaluate(r"""async () => {
              const v = document.querySelector('[data-testid=program-video]');
              v.muted = true;
              v.currentTime = 9.1;
              await new Promise(res => v.addEventListener('seeked', res, { once: true }));
              window.__seeksDuringPlay = 0;
              v.addEventListener('seeking', () => { window.__seeksDuringPlay++; });
              await v.play();
            }""")
            page.wait_for_function(
                "[...document.querySelectorAll('[data-testid=why-row]')][3]?.dataset.active === 'true'",
                timeout=5000,
            )
            seeks_during_play = page.evaluate("window.__seeksDuringPlay")
            assert seeks_during_play == 0, f"buclă de seek detectată: {seeks_during_play}"

            # 2d. Verificare suprapuneri / tăieri la 1920x1080
            page.evaluate("document.querySelector('[data-testid=program-video]').pause()")
            result = page.evaluate(OVERLAP_JS)
            browser.close()
    finally:
        srv.shutdown()

    assert not errors, errors
    assert not result["bad"], "\n".join(result["bad"])


def test_b6_approve_reject_live_shortcuts_and_errors(app_url):  # noqa: F811
    """3. Aprobă / Respinge cu tastele A și R pe server live simulat: POST /approve și /reject,
    actualizare în Program și ClipList, eroare 409 / 404 fără blocarea butoanelor."""
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome_path())
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(app_url + "/montaj")
        page.wait_for_function("document.querySelectorAll('[data-testid=clip-row]').length === 3", timeout=20000)
        page.wait_for_timeout(1800)

        page.evaluate(r"""() => {
          const g = window.__grefier.getState();
          g.apply({ type: 'clock', seq: 0, t: 0, data: { ...g.state.clock, mode: 'live' } });
          window.__calls = [];
          window.__nextResp = null;
          const orig = window.fetch;
          window.fetch = (url, opts) => {
            const u = String(url);
            if (opts && opts.method === 'POST' && /\/api\/clips\/[^/]+\/(approve|reject)$/.test(u)) {
              window.__calls.push(u);
              if (window.__nextResp) {
                const { status, body } = window.__nextResp;
                window.__nextResp = null;
                return Promise.resolve(new Response(JSON.stringify(body), {
                  status,
                  headers: { 'content-type': 'application/json' },
                }));
              }
              const m = u.match(/\/api\/clips\/([^/]+)\/(approve|reject)$/);
              const clip = window.__grefier.getState().state.clips.find(c => c.id === m[1]);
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
        assert any(u.endswith("/api/clips/clip-0002/approve") for u in page.evaluate("window.__calls"))

        # 3b. Selectăm clip-0001 și apăsăm R → POST /api/clips/clip-0001/reject → respins în ambele panouri
        page.locator("[data-testid=clip-row][data-clip-id=clip-0001]").click()
        page.wait_for_function("document.querySelector('[data-testid=panel-program]').getAttribute('data-clip-id') === 'clip-0001'", timeout=5000)
        page.keyboard.press("r")
        page.wait_for_function("document.querySelector('[data-testid=clip-status]').textContent === 'respins'", timeout=5000)
        assert page.locator("[data-testid=clip-row][data-clip-id=clip-0001]").get_by_test_id("clip-row-status").inner_text() == "respins"
        assert page.get_by_test_id("reject").inner_text().strip() == "Respins"
        assert any(u.endswith("/api/clips/clip-0001/reject") for u in page.evaluate("window.__calls"))

        # 3c. Eroare 409 / 404 afișează mesajul serverului fără să blocheze butoanele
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

        browser.close()

    assert not errors, errors
