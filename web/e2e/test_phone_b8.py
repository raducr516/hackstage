"""B8 „Gata când”: pagina de telefon (/telefon), cod QR scanabil în TopBar, flux vertical 390×844,
drepturi (own / written_consent / organizer_preview), date vii (MP4 local + WS + REST), Asta!, chat și cod scurt.

Rulare: .venv/bin/python -m pytest web/e2e/test_phone_b8.py -q
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from test_montaj import ROOT, SHOTS, app_url, chrome_path, free_port  # noqa: F401


PHONE_OVERLAP_JS = r"""
() => {
  const root = document.querySelector('main');
  if (!root) return ['lipsește <main>'];
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const bad = [];
  const leaves = [];

  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
  for (let el = walker.currentNode; el; el = walker.nextNode()) {
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || Number(st.opacity) === 0) continue;
    const r = el.getBoundingClientRect();
    // Ignorăm slide-urile din afara viewport-ului (snap vertical).
    if (r.bottom <= 0 || r.top >= vh || r.right <= 0 || r.left >= vw) continue;
    if (r.width < 1 || r.height < 1) continue;

    // Verificăm să nu iasă orizontal din ecranul mobil.
    if (r.left < -1 || r.right > vw + 1) {
      bad.push(`ieșit din viewport: "${el.textContent.trim().slice(0, 35)}" (${Math.round(r.left)}..${Math.round(r.right)} vs ${vw})`);
    }
    const text = el.textContent.trim().slice(0, 40);
    leaves.push({ el, vis: { l: r.left, t: r.top, r: r.right, b: r.bottom }, text });
  }

  for (let i = 0; i < leaves.length; i++) {
    for (let j = i + 1; j < leaves.length; j++) {
      const a = leaves[i], b = leaves[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      // Dacă un element e într-un dialog modal deschis și celălalt e în spatele lui, nu comparăm.
      const aModal = !!a.el.closest('[role="dialog"]');
      const bModal = !!b.el.closest('[role="dialog"]');
      if (aModal !== bModal) continue;
      const ix = Math.min(a.vis.r, b.vis.r) - Math.max(a.vis.l, b.vis.l);
      const iy = Math.min(a.vis.b, b.vis.b) - Math.max(a.vis.t, b.vis.t);
      if (ix > 2 && iy > 2) {
        bad.push(`suprapunere: "${a.text}" <-> "${b.text}"`);
      }
    }
  }

  // Niciun buton vizibil tăiat la marginile viewport-ului.
  for (const btn of root.querySelectorAll('button, a')) {
    const st = getComputedStyle(btn);
    if (st.display === 'none' || st.visibility === 'hidden') continue;
    const r = btn.getBoundingClientRect();
    if (r.bottom <= 0 || r.top >= vh || r.width < 1 || r.height < 1) continue;
    if (r.left < -1 || r.right > vw + 1 || r.top < -1 || r.bottom > vh + 1) {
      bad.push(`buton tăiat: "${(btn.textContent || btn.getAttribute('aria-label') || '').trim().slice(0, 30)}"`);
    }
  }

  return bad;
}
"""


def _find_ffmpeg() -> str:
    for cand in (
        os.environ.get("GREFIER_FFMPEG"),
        "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg",
        "/opt/homebrew/bin/ffmpeg",
        shutil.which("ffmpeg"),
    ):
        if cand and Path(cand).exists():
            return cand
    pytest.skip("ffmpeg lipsește")


def _make_vertical_mp4(path: Path) -> None:
    ffmpeg = _find_ffmpeg()
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            str(path),
        ],
        check=True,
    )


def _decode_qr_png_with_vision(png_path: Path) -> str:
    """Decodifică efectiv imaginea PNG a codului QR prin motorul Apple Vision (același ca pe iPhone)."""
    swift = shutil.which("swift")
    if not swift:
        pytest.skip("swift lipsește pentru decodarea Vision")
    code = r"""
import Foundation
import Vision
import ImageIO

let path = CommandLine.arguments[1]
let url = URL(fileURLWithPath: path)
guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let cgImg = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    fputs("ERR: load image\n", stderr)
    exit(2)
}
let req = VNDetectBarcodesRequest()
req.symbologies = [.qr]
let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
try handler.perform([req])
if let obs = req.results?.first as? VNBarcodeObservation, let payload = obs.payloadStringValue {
    print(payload)
    exit(0)
}
fputs("ERR: no qr detected\n", stderr)
exit(1)
"""
    res = subprocess.run(
        [swift, "-", str(png_path)],
        input=code,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert res.returncode == 0, f"Decodarea QR cu Apple Vision a eșuat: {res.stderr}"
    return res.stdout.strip()


class _CorsHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def log_message(self, format, *args):
        return


def _start_media_server(directory: Path):
    port = free_port()
    handler = functools.partial(_CorsHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{port}"


def test_phone_vertical_feed_rights_and_screens(app_url):
    """1. Flux vertical mobil (390×844), deep-link ?clip=, drepturi și zero suprapuneri + capturi."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            has_touch=True,
            is_mobile=True,
        )
        page = ctx.new_page()

        # Deep-link ?clip=clip-0001 sare direct pe clip-0001
        page.goto(f"{app_url}/telefon?clip=clip-0001", wait_until="networkidle")
        page.wait_for_function(
            "() => (window.__grefier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )

        slides = page.locator('[data-testid="phone-slide"]')
        assert slides.count() == 3

        # Counter arată că suntem pe slide-ul 2 / 3 (clip-0002 e cel mai nou vizibil, clip-0001 al doilea)
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-counter\"]')?.textContent?.trim() === '2 / 3'",
            timeout=5000,
        )

        # Deep-link ?clip=clip-0002 deschide direct pe clip-0002
        page.goto(f"{app_url}/telefon?clip=clip-0002", wait_until="networkidle")
        page.wait_for_function(
            "() => (window.__grefier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-counter\"]')?.textContent?.trim() === '1 / 3'",
            timeout=5000,
        )

        slide2 = page.locator('[data-testid="phone-slide"][data-clip-id="clip-0002"]')
        assert slide2.locator('[data-testid="phone-clip-score"]').inner_text().strip() == "84"
        assert slide2.locator('[data-testid="phone-ai-disclosure"]').inner_text().strip() == "Montat automat cu AI"
        reason_el = slide2.locator('[data-testid="phone-clip-reason"]')
        assert len(reason_el.inner_text().strip()) > 10
        # Clip `own` are buton „Salvează”
        assert slide2.locator('[data-testid="phone-save-btn"]').is_visible()
        assert slide2.locator('[data-testid="phone-approve-btn"]').is_visible()
        assert slide2.locator('[data-testid="phone-reject-btn"]').is_visible()

        # Zero suprapuneri / butoane tăiate la 390×844
        bad = page.evaluate(PHONE_OVERLAP_JS)
        assert bad == [], f"Probleme layout mobil: {bad}"

        # Captura 1: pagina de telefon 390×844
        page.screenshot(path=str(SHOTS / "telefon-390x844.png"))

        # Verificăm drepturile: written_consent -> are Salvează; organizer_preview -> FĂRĂ Salvează + Doar previzualizare
        page.evaluate(
            """() => {
              const store = window.__grefier.getState();
              const base = store.state.clips[0];
              store.apply({
                type: 'clip.created',
                seq: 901,
                t: 150,
                data: { ...base, id: 'clip-consent', rights: 'written_consent', status: 'ready' },
              });
              store.apply({
                type: 'clip.created',
                seq: 902,
                t: 151,
                data: { ...base, id: 'clip-org', rights: 'organizer_preview', status: 'ready' },
              });
            }"""
        )

        consent_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-consent"]')
        assert consent_slide.locator('[data-testid="phone-save-btn"]').count() == 1

        org_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-org"]')
        assert org_slide.locator('[data-testid="phone-save-btn"]').count() == 0
        assert org_slide.locator('[data-testid="phone-preview-only"]').inner_text().strip() == "Doar previzualizare"

        # Deschide chatul și capturează telefon-chat-390x844.png
        page.locator('[data-testid="phone-chat-open"]').click()
        drawer = page.locator('[data-testid="phone-chat-drawer"]')
        drawer.wait_for(state="visible", timeout=3000)
        assert drawer.locator('[data-testid="phone-chat-request"]').count() >= 1
        assert drawer.locator('[data-testid="phone-chat-reply"]').count() >= 1
        bad_chat = page.evaluate(PHONE_OVERLAP_JS)
        assert bad_chat == [], f"Probleme layout chat mobil: {bad_chat}"
        page.screenshot(path=str(SHOTS / "telefon-chat-390x844.png"))

        browser.close()


def test_phone_live_video_decide_asta_and_chat(app_url, tmp_path):
    """2. Date vii: MP4 local + sunet + protecție organizer_preview + Aprobă/Respinge + Asta! + chat REST/WS."""
    mp4 = tmp_path / "clip-live.mp4"
    _make_vertical_mp4(mp4)
    srv, media_base = _start_media_server(tmp_path)

    approve_calls: list[str] = []
    reject_calls: list[str] = []
    marker_calls: list[dict] = []
    chat_calls: list[dict] = []

    exe = chrome_path()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            ctx = browser.new_context(
                viewport={"width": 390, "height": 844},
                has_touch=True,
                is_mobile=True,
            )
            page = ctx.new_page()

            def handle_approve(route):
                approve_calls.append(route.request.url)
                clip_id = route.request.url.split("/api/clips/")[1].split("/")[0]
                body = page.evaluate(
                    "(id) => window.__grefier.getState().state.clips.find(c => c.id === id)",
                    clip_id,
                )
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({**body, "status": "approved"}),
                )

            def handle_reject(route):
                reject_calls.append(route.request.url)
                route.fulfill(
                    status=409,
                    content_type="application/json",
                    body=json.dumps({"error": {"code": "invalid_state", "message": "Clipul a fost deja trimis."}}),
                )

            def handle_markers(route):
                payload = json.loads(route.request.post_data or "{}")
                marker_calls.append(payload)
                route.fulfill(
                    status=202,
                    content_type="application/json",
                    body=json.dumps({"marker_id": "m-1", "t": payload.get("t", 0)}),
                )

            chat_mode = {"status": 200}

            def handle_chat(route):
                payload = json.loads(route.request.post_data or "{}")
                chat_calls.append(payload)
                if chat_mode["status"] == 404:
                    route.fulfill(
                        status=404,
                        content_type="application/json",
                        body=json.dumps({"error": {"code": "not_found", "message": "Not found"}}),
                    )
                    return
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "id": "chat-live-1",
                        "text": payload["text"],
                        "clip_id": payload.get("clip_id"),
                        "moment_id": payload.get("moment_id"),
                        "created_at": "2026-12-12T21:40:00+02:00",
                    }),
                )

            page.route("**/api/clips/*/approve", handle_approve)
            page.route("**/api/clips/*/reject", handle_reject)
            page.route("**/api/markers", handle_markers)
            page.route("**/api/chat", handle_chat)

            page.goto(f"{app_url}/telefon", wait_until="networkidle")
            # Așteptăm finalul reluării din modul exemplu ca să nu mai vină evenimente `clock` vechi.
            page.wait_for_function(
                """() => {
                  const st = window.__grefier?.getState().state;
                  return st && st.clips.length >= 3 && st.journal.length >= 40 && st.chat.replies.length >= 1 && st.clock.now_t >= 179;
                }""",
                timeout=15000,
            )

            # Trecem starea în mod live și injectăm un clip nou gata cu MP4 local real
            t0 = time.monotonic()
            video_url = f"{media_base}/clip-live.mp4"
            page.evaluate(
                """(videoUrl) => {
                  const store = window.__grefier.getState();
                  const cur = store.state;
                  store.apply({
                    type: 'clock',
                    seq: 910,
                    t: 142.5,
                    data: { ...cur.clock, mode: 'live', now_t: 142.5 },
                  });
                  const base = cur.clips[0];
                  store.apply({
                    type: 'clip.created',
                    seq: 911,
                    t: 142.5,
                    data: {
                      ...base,
                      id: 'clip-live-mp4',
                      status: 'ready',
                      rights: 'organizer_preview',
                      files: { clean: null, final: videoUrl, poster: null },
                    },
                  });
                }""",
                video_url,
            )

            live_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-live-mp4"]')
            live_slide.wait_for(state="attached", timeout=1000)
            assert (time.monotonic() - t0) < 1.0

            # Verificăm protecția organizer_preview pe <video>: nodownload, disablePictureInPicture, contextmenu blocat
            live_video = live_slide.locator('[data-testid="phone-video"]')
            live_video.wait_for(state="visible", timeout=3000)
            props = live_video.evaluate(
                """(v) => {
                  const ev = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
                  v.dispatchEvent(ev);
                  return {
                    controlsList: v.getAttribute('controlsList') || '',
                    disablePiP: !!v.disablePictureInPicture,
                    ctxPrevented: ev.defaultPrevented,
                  };
                }"""
            )
            assert "nodownload" in props["controlsList"]
            assert props["disablePiP"] is True
            assert props["ctxPrevented"] is True

            # Redare reală MP4 + comutare sunet
            page.wait_for_function(
                """() => {
                  const v = document.querySelector('[data-clip-id="clip-live-mp4"] video');
                  return v && v.readyState >= 2 && v.videoWidth === 360 && v.videoHeight === 640;
                }""",
                timeout=8000,
            )
            sound_btn = live_slide.locator('[data-testid="phone-sound-btn"]')
            assert sound_btn.get_attribute("aria-pressed") == "false"
            sound_btn.click()
            assert sound_btn.get_attribute("aria-pressed") == "true"
            assert live_video.evaluate("(v) => v.muted") is False

            # Aprobă -> POST /api/clips/clip-live-mp4/approve -> actualizare < 1 s
            t_approve = time.monotonic()
            live_slide.locator('[data-testid="phone-approve-btn"]').click()
            page.wait_for_function(
                """() => document.querySelector('[data-clip-id="clip-live-mp4"]')?.getAttribute('data-status') === 'approved'""",
                timeout=1000,
            )
            assert (time.monotonic() - t_approve) < 1.0
            assert len(approve_calls) == 1
            assert live_slide.locator('[data-testid="phone-approve-btn"]').inner_text().strip() == "Aprobat"

            # Respinge cu 409 -> afișează mesajul serverului
            live_slide.locator('[data-testid="phone-reject-btn"]').click()
            note_el = live_slide.locator('[data-testid="phone-clip-note"]')
            note_el.wait_for(state="visible", timeout=2000)
            assert "deja trimis" in note_el.inner_text()
            assert len(reject_calls) == 1

            # Butonul mare „Asta!” -> 2 clicuri rapide = 1 POST /api/markers {t, note: "Asta!"}
            asta_btn = page.locator('[data-testid="phone-asta-btn"]')
            asta_btn.click()
            asta_btn.click()
            page.locator('[data-testid="phone-asta-note"]').wait_for(state="visible", timeout=2000)
            assert "Marcat!" in page.locator('[data-testid="phone-asta-note"]').inner_text()
            assert len(marker_calls) == 1
            assert marker_calls[0]["note"] == "Asta!"
            assert abs(marker_calls[0]["t"] - 142.5) < 0.01

            # Chat live (200) + chat.reply pe WS + fallback 404
            page.locator('[data-testid="phone-chat-open"]').click()
            drawer = page.locator('[data-testid="phone-chat-drawer"]')
            drawer.wait_for(state="visible", timeout=2000)
            drawer.locator('[data-testid="phone-chat-input"]').fill("Mai mult public la final")
            drawer.locator('[data-testid="phone-chat-send"]').click()
            page.wait_for_function(
                """() => [...document.querySelectorAll('[data-testid="phone-chat-request"]')].some(el => el.textContent.includes('Mai mult public la final'))""",
                timeout=2000,
            )
            assert len(chat_calls) == 1
            assert chat_calls[0]["text"] == "Mai mult public la final"

            # Primim chat.reply pe WS
            page.evaluate(
                """() => {
                  window.__grefier.getState().apply({
                    type: 'chat.reply',
                    seq: 912,
                    t: 143.0,
                    data: {
                      request_id: 'chat-live-1',
                      text: 'Am adăugat 4 bătăi cu publicul la final.',
                      action: 'recut',
                      clip_id: 'clip-live-mp4',
                      status: 'done',
                      created_at: '2026-12-12T21:40:02+02:00',
                    },
                  });
                }"""
            )
            page.wait_for_function(
                """() => [...document.querySelectorAll('[data-testid="phone-chat-reply"]')].some(el => el.textContent.includes('Am adăugat 4 bătăi cu publicul la final.'))""",
                timeout=2000,
            )

            # Fallback 404 (ruta serverului vine la A11)
            chat_mode["status"] = 404
            drawer.locator('[data-testid="phone-chat-input"]').fill("Încă un test local")
            drawer.locator('[data-testid="phone-chat-send"]').click()
            chat_note = drawer.locator('[data-testid="phone-chat-note"]')
            chat_note.wait_for(state="visible", timeout=2000)
            assert "A11" in chat_note.inner_text()

            browser.close()
    finally:
        srv.shutdown()


def test_qr_dialog_real_decode_and_short_code_gate(app_url, tmp_path):
    """3. TopBar QR dialog (1920×1080) cu decodare reală Apple Vision + editare hotspot/cod + poartă cod scurt."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()

        # Desktop 1920×1080: deschide dialogul QR din TopBar
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = ctx.new_page()
        page.goto(f"{app_url}/montaj", wait_until="networkidle")
        page.wait_for_function(
            "() => (window.__grefier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )

        page.locator('[data-testid="topbar-qr-btn"]').click()
        dialog = page.locator('[data-testid="phone-qr-dialog"]')
        dialog.wait_for(state="visible", timeout=3000)

        # Indiciul de hotspot apare pe 127.0.0.1 / localhost
        assert "hotspot" in dialog.locator('[data-testid="phone-hotspot-hint"]').inner_text().lower()

        qr_svg = dialog.locator('[data-testid="phone-qr-svg"]')
        qr_svg.wait_for(state="visible", timeout=2000)
        initial_url = dialog.locator('[data-testid="phone-full-url"]').inner_text().strip()
        assert "/telefon?k=" in initial_url

        # Decodăm QR-ul inițial din PNG cu Apple Vision
        qr_png_1 = tmp_path / "qr-initial.png"
        qr_svg.screenshot(path=str(qr_png_1))
        decoded_1 = _decode_qr_png_with_vision(qr_png_1)
        assert decoded_1 == initial_url

        # Schimbăm IP-ul de hotspot și codul scurt -> URL și QR se actualizează pe loc
        dialog.locator('[data-testid="phone-origin-input"]').fill("http://172.20.10.2:5173")
        dialog.locator('[data-testid="phone-code-input"]').fill("HACK88")
        expected_url = "http://172.20.10.2:5173/telefon?k=HACK88"
        assert dialog.locator('[data-testid="phone-full-url"]').inner_text().strip() == expected_url

        # Captura desktop cu dialogul QR deschis
        page.screenshot(path=str(SHOTS / "montaj-qr-1920x1080.png"))

        # Decodăm noul QR cu Apple Vision -> trebuie să dea exact expected_url!
        qr_png_2 = tmp_path / "qr-updated.png"
        qr_svg.screenshot(path=str(qr_png_2))
        decoded_2 = _decode_qr_png_with_vision(qr_png_2)
        assert decoded_2 == expected_url

        # Verificăm poarta de cod scurt pe telefon (390×844) în același storage (codul HACK88 e salvat)
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{app_url}/telefon?k=GRESIT", wait_until="networkidle")
        gate = page.locator('[data-testid="phone-code-gate"]')
        gate.wait_for(state="visible", timeout=3000)

        # Cod greșit -> mesaj de eroare
        gate.locator('[data-testid="phone-gate-input"]').fill("NUESTE")
        gate.locator('[data-testid="phone-gate-submit"]').click()
        gate.locator('[data-testid="phone-gate-error"]').wait_for(state="visible", timeout=2000)

        # Cod corect -> deblochează fluxul imediat
        gate.locator('[data-testid="phone-gate-input"]').fill("HACK88")
        gate.locator('[data-testid="phone-gate-submit"]').click()
        page.locator('[data-testid="phone-feed"]').wait_for(state="visible", timeout=3000)

        browser.close()
