"""B8 „Gata când”: pagina de telefon (/telefon), cod QR scanabil în TopBar, flux vertical 390×844,
drepturi (own / written_consent / organizer_preview), date vii (MP4 local + WS + REST),
descărcare cross-origin prin fetch+Blob, sincronizare telefon ↔ laptop prin server HTTP+WS real,
poartă de cod scurt pe context separat (fără WS înainte de deblocare), și teste QR (v1–v7, ECI 26 UTF-8, overflow).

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
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from playwright.sync_api import expect, sync_playwright

from test_montaj import ROOT, SHOTS, WEB, app_url, chrome_path, fixture, free_port, wait_http  # noqa: F401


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
        os.environ.get("GREFFIER_FFMPEG"),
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
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, format, *args):
        return


def _start_media_server(directory: Path):
    port = free_port()
    handler = functools.partial(_CorsHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{port}"


def _build_live_state() -> dict:
    """Construiește o stare validă de tip `live` din fixtures/ pentru serverul HTTP+WS din test."""
    clock = fixture("clock")
    clock["mode"] = "live"
    clock["now_t"] = 142.5
    return {
        "contract_version": "0.8.0",
        "clock": clock,
        "sources": fixture("sources"),
        "segments": fixture("segments"),
        "shots": fixture("shots"),
        "journal": fixture("journal"),
        "moments": fixture("moments"),
        "edits": fixture("edits"),
        "clips": fixture("clips"),
        "beats": fixture("beats"),
        "signals": fixture("signals"),
        "chat": fixture("chat"),
        "cost": fixture("cost"),
        "processes": fixture("processes"),
        "figures": fixture("figures"),
    }


def _start_live_sync_server():
    """Server local FastAPI HTTP+WS care sincronizează mai multe contexte de browser prin WebSocket real."""
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    live_state = _build_live_state()
    sockets: set[WebSocket] = set()
    seq_box = {"seq": 500}
    recorded: dict[str, list] = {"ws_keys": [], "api_keys": [], "markers": [], "approvals": []}

    async def broadcast(ev: dict) -> None:
        dead: list[WebSocket] = []
        raw = json.dumps(ev)
        for ws in list(sockets):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            sockets.discard(ws)

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        recorded["ws_keys"].append(ws.query_params.get("k"))
        sockets.add(ws)
        await ws.send_text(json.dumps({
            "type": "hello",
            "seq": seq_box["seq"],
            "t": live_state["clock"]["now_t"],
            "data": live_state,
        }))
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            sockets.discard(ws)

    @app.post("/api/clips/{clip_id}/approve")
    async def approve(clip_id: str, request: Request):
        recorded["api_keys"].append(request.headers.get("x-greffier-key"))
        recorded["approvals"].append(clip_id)
        target = next((c for c in live_state["clips"] if c["id"] == clip_id), None)
        assert target is not None
        target["status"] = "approved"
        seq_box["seq"] += 1
        await broadcast({
            "type": "clip.updated",
            "seq": seq_box["seq"],
            "t": live_state["clock"]["now_t"],
            "data": target,
        })
        return target

    @app.post("/api/markers", status_code=202)
    async def create_marker(request: Request):
        recorded["api_keys"].append(request.headers.get("x-greffier-key"))
        body = await request.json()
        recorded["markers"].append(body)
        seq_box["seq"] += 1
        line = {
            "seq": seq_box["seq"],
            "t": float(body.get("t", live_state["clock"]["now_t"])),
            "source_id": None,
            "kind": "marker",
            "text": body.get("note", "Asta!"),
            "detail": {},
        }
        live_state["journal"].append(line)
        await broadcast({
            "type": "journal.appended",
            "seq": seq_box["seq"],
            "t": line["t"],
            "data": line,
        })
        return {"marker_id": f"m-{seq_box['seq']}", "t": line["t"]}

    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_http(f"http://127.0.0.1:{port}/api/health")
    return server, f"http://127.0.0.1:{port}", recorded


def test_phone_vertical_feed_rights_and_screens(app_url):
    """1. Flux vertical mobil (390×844), deep-link ?clip=, drepturi, ergonomie, zero suprapuneri + capturi."""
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
            "() => (window.__greffier?.getState().state?.clips.length ?? 0) >= 3",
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
            "() => (window.__greffier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-counter\"]')?.textContent?.trim() === '1 / 3'",
            timeout=5000,
        )

        # Header mobil: ← are 44×44 px, nu există buton duplicat de chat sus, badge-ul e pe dock jos
        back_box = page.locator('[data-testid="phone-back-montaj"]').bounding_box()
        assert back_box is not None and back_box["width"] >= 44 and back_box["height"] >= 44
        assert page.locator('[data-testid="phone-header-chat-btn"]').count() == 0

        slide2 = page.locator('[data-testid="phone-slide"][data-clip-id="clip-0002"]')
        assert slide2.locator('[data-testid="phone-clip-score"]').inner_text().strip() == "84"
        assert slide2.locator('[data-testid="phone-ai-disclosure"]').inner_text().strip() == "Montat automat cu AI"
        reason_el = slide2.locator('[data-testid="phone-clip-reason"]')
        assert len(reason_el.inner_text().strip()) > 10

        # Ordinea butoanelor pentru degetul mare: [Salvează] [Respinge] [Aprobă (dreapta)]
        save_box = slide2.locator('[data-testid="phone-save-btn"]').bounding_box()
        rej_box = slide2.locator('[data-testid="phone-reject-btn"]').bounding_box()
        app_box = slide2.locator('[data-testid="phone-approve-btn"]').bounding_box()
        assert save_box and rej_box and app_box
        assert save_box["x"] < rej_box["x"] < app_box["x"]

        # Zero suprapuneri / butoane tăiate la 390×844
        bad = page.evaluate(PHONE_OVERLAP_JS)
        assert bad == [], f"Probleme layout mobil: {bad}"

        # Captura 1: pagina de telefon 390×844
        page.screenshot(path=str(SHOTS / "telefon-390x844.png"))

        # Verificăm drepturile + că inserarea unui clip nou la început NU schimbă brusc clipul activ (ID, nu index!)
        page.evaluate(
            """() => {
              const store = window.__greffier.getState();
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

        # Clipul activ a rămas clip-0002 (acum pe poziția 3 / 5) și a apărut pilula „Clip nou gata”
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-slide\"][data-active=\"true\"]')?.getAttribute('data-clip-id') === 'clip-0002'",
            timeout=3000,
        )
        assert page.locator('[data-testid="phone-new-clip-pill"]').is_visible()

        consent_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-consent"]')
        assert consent_slide.locator('[data-testid="phone-save-btn"]').count() == 1

        org_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-org"]')
        assert org_slide.locator('[data-testid="phone-save-btn"]').count() == 0
        assert org_slide.locator('[data-testid="phone-preview-only"]').inner_text().strip() == "Doar previzualizare"

        # Deschide chatul: subtitlu „Despre: …”, 3 chip-uri rapide, X 44×44, buton „Vezi clipul” jos în bulă
        page.locator('[data-testid="phone-chat-open"]').click()
        drawer = page.locator('[data-testid="phone-chat-drawer"]')
        drawer.wait_for(state="visible", timeout=3000)
        assert drawer.locator('[data-testid="phone-chat-subtitle"]').inner_text().startswith("Despre:")
        assert drawer.locator('[data-testid="phone-chat-chip"]').count() == 3
        close_box = drawer.locator('[data-testid="phone-chat-close"]').bounding_box()
        assert close_box is not None and close_box["width"] >= 44 and close_box["height"] >= 44
        assert drawer.locator('[data-testid="phone-chat-request"]').count() >= 1
        assert drawer.locator('[data-testid="phone-chat-reply"]').count() >= 1
        bad_chat = page.evaluate(PHONE_OVERLAP_JS)
        assert bad_chat == [], f"Probleme layout chat mobil: {bad_chat}"
        page.screenshot(path=str(SHOTS / "telefon-chat-390x844.png"))

        browser.close()


def test_phone_live_video_blob_download_play_rejection_and_chat(app_url, tmp_path):
    """2. Date vii: redare reală MP4 (paused=false, currentTime avansează, oprire slide anterior,
    refuz video.play()), descărcare cross-origin prin fetch+Blob, organizer_preview watermark,
    Aprobă/Respinge, Asta! sus și chat REST/WS."""
    mp4_a = tmp_path / "clip-own.mp4"
    mp4_b = tmp_path / "clip-org.mp4"
    _make_vertical_mp4(mp4_a)
    shutil.copyfile(mp4_a, mp4_b)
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
                accept_downloads=True,
            )
            page = ctx.new_page()

            def handle_approve(route):
                approve_calls.append(route.request.url)
                clip_id = route.request.url.split("/api/clips/")[1].split("/")[0]
                body = page.evaluate(
                    "(id) => window.__greffier.getState().state.clips.find(c => c.id === id)",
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
            page.wait_for_function(
                """() => {
                  const st = window.__greffier?.getState().state;
                  return st && st.clips.length >= 3 && st.journal.length >= 40 && st.chat.replies.length >= 1 && st.clock.now_t >= 179;
                }""",
                timeout=15000,
            )

            # Trecem în mod live și injectăm 2 clipuri MP4 reale: clip-own-mp4 (`own`) și clip-org-mp4 (`organizer_preview`)
            own_url = f"{media_base}/clip-own.mp4"
            org_url = f"{media_base}/clip-org.mp4"
            page.evaluate(
                """([ownUrl, orgUrl]) => {
                  const store = window.__greffier.getState();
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
                      id: 'clip-own-mp4',
                      status: 'ready',
                      rights: 'own',
                      files: { clean: null, final: ownUrl, poster: null },
                    },
                  });
                  store.apply({
                    type: 'clip.created',
                    seq: 912,
                    t: 142.6,
                    data: {
                      ...base,
                      id: 'clip-org-mp4',
                      status: 'ready',
                      rights: 'organizer_preview',
                      files: { clean: null, final: orgUrl, poster: null },
                    },
                  });
                }""",
                [own_url, org_url],
            )

            # Sărim pe clip-org-mp4 (cel mai nou) și verificăm redarea reală + protecția organizer_preview + watermark
            page.locator('[data-testid="phone-new-clip-pill"]').click()
            org_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-org-mp4"]')
            org_video = org_slide.locator('[data-testid="phone-video"]')
            org_video.wait_for(state="visible", timeout=4000)

            # Watermark „folosit doar la HACKSTAGE” + nodownload + disablePiP + contextmenu blocat + fără Salvează
            assert org_slide.locator('[data-testid="phone-preview-watermark"]').inner_text().strip() == "folosit doar la HACKSTAGE"
            assert org_slide.locator('[data-testid="phone-save-btn"]').count() == 0
            props = org_video.evaluate(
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

            # Redare reală: paused === false și currentTime avansează
            page.wait_for_function(
                """() => {
                  const v = document.querySelector('[data-clip-id="clip-org-mp4"] video');
                  return v && v.readyState >= 2 && v.videoWidth === 360 && v.videoHeight === 640 && !v.paused;
                }""",
                timeout=8000,
            )
            t1 = org_video.evaluate("(v) => v.currentTime")
            page.wait_for_timeout(450)
            t2 = org_video.evaluate("(v) => v.currentTime")
            assert t2 > t1, f"currentTime nu a avansat ({t1} -> {t2})"

            # Schimbăm slide-ul pe clip-own-mp4 -> clip-org-mp4 se oprește (paused === true), clip-own-mp4 pornește
            page.evaluate(
                """() => {
                  const feed = document.querySelector('[data-testid="phone-feed"]');
                  const target = document.querySelector('[data-clip-id="clip-own-mp4"]');
                  feed.scrollTo({ top: target.offsetTop, behavior: 'instant' });
                }"""
            )
            page.wait_for_function(
                """() => {
                  const prev = document.querySelector('[data-clip-id="clip-org-mp4"] video');
                  const cur = document.querySelector('[data-clip-id="clip-own-mp4"] video');
                  return prev && prev.paused && cur && !cur.paused;
                }""",
                timeout=5000,
            )

            # Descărcare reală cross-origin (5173 ≠ media_base) prin fetch + Blob -> eveniment `download` în Playwright
            own_slide = page.locator('[data-testid="phone-slide"][data-clip-id="clip-own-mp4"]')
            with page.expect_download(timeout=5000) as dl_info:
                own_slide.locator('[data-testid="phone-save-btn"]').click()
            dl = dl_info.value
            assert dl.suggested_filename == "clip-own-mp4.mp4"
            saved_path = tmp_path / "downloaded.mp4"
            dl.save_as(str(saved_path))
            assert saved_path.stat().st_size == mp4_a.stat().st_size

            # Comutare sunet + gestionarea refuzului video.play()
            own_video = own_slide.locator('[data-testid="phone-video"]')
            sound_btn = own_slide.locator('[data-testid="phone-sound-btn"]')
            assert sound_btn.get_attribute("aria-pressed") == "false"
            sound_btn.click()
            assert sound_btn.get_attribute("aria-pressed") == "true"
            assert own_video.evaluate("(v) => v.muted") is False

            # Simulăm refuzul browserului pe video.play() -> apare butonul „Pornește redarea” și sunetul nu se preface activ
            page.evaluate(
                """() => {
                  const v = document.querySelector('[data-clip-id="clip-own-mp4"] video');
                  v.__origPlay = v.play.bind(v);
                  v.play = () => Promise.reject(new DOMException('Autoplay blocked', 'NotAllowedError'));
                }"""
            )
            sound_btn.click()  # re-declanșează efectul de redare cu play() blocat
            own_slide.locator('[data-testid="phone-play-btn"]').wait_for(state="visible", timeout=3000)
            assert sound_btn.get_attribute("aria-pressed") == "false"
            # Restaurăm play() și apăsăm butonul de pornire
            page.evaluate(
                """() => {
                  const v = document.querySelector('[data-clip-id="clip-own-mp4"] video');
                  v.play = v.__origPlay;
                }"""
            )
            own_slide.locator('[data-testid="phone-play-btn"]').click()
            own_slide.locator('[data-testid="phone-play-btn"]').wait_for(state="hidden", timeout=3000)

            # Aprobă -> POST /api/clips/clip-own-mp4/approve -> actualizare < 1 s
            t_approve = time.monotonic()
            own_slide.locator('[data-testid="phone-approve-btn"]').click()
            page.wait_for_function(
                """() => document.querySelector('[data-clip-id="clip-own-mp4"]')?.getAttribute('data-status') === 'approved'""",
                timeout=1000,
            )
            assert (time.monotonic() - t_approve) < 1.0
            assert len(approve_calls) == 1

            # Respinge cu 409 -> afișează mesajul serverului
            own_slide.locator('[data-testid="phone-reject-btn"]').click()
            note_el = own_slide.locator('[data-testid="phone-clip-note"]')
            note_el.wait_for(state="visible", timeout=2000)
            assert "deja trimis" in note_el.inner_text()
            assert len(reject_calls) == 1

            # Butonul mare „Asta!” -> 2 clicuri rapide = 1 POST, toast-ul apare SUS (fără să acopere Aprobă/Respinge)
            asta_btn = page.locator('[data-testid="phone-asta-btn"]')
            asta_btn.click()
            asta_btn.click()
            asta_note = page.locator('[data-testid="phone-asta-note"]')
            asta_note.wait_for(state="visible", timeout=2000)
            assert "Marcat!" in asta_note.inner_text()
            note_box = asta_note.bounding_box()
            approve_box = own_slide.locator('[data-testid="phone-approve-btn"]').bounding_box()
            assert note_box and approve_box and note_box["y"] + note_box["height"] < approve_box["y"] - 100
            assert len(marker_calls) == 1

            # Chat live (200) + localChatRequests păstrat la reconectare WS (hello același started_at) + fallback 404
            page.locator('[data-testid="phone-chat-open"]').click()
            drawer = page.locator('[data-testid="phone-chat-drawer"]')
            drawer.wait_for(state="visible", timeout=2000)
            drawer.locator('[data-testid="phone-chat-chip"]').nth(1).click()  # „Mai mult public”
            assert drawer.locator('[data-testid="phone-chat-input"]').input_value() == "Mai mult public"
            drawer.locator('[data-testid="phone-chat-send"]').click()
            page.wait_for_function(
                """() => [...document.querySelectorAll('[data-testid="phone-chat-request"]')].some(el => el.textContent.includes('Mai mult public'))""",
                timeout=2000,
            )
            assert len(chat_calls) == 1

            # Simulăm reconectare WS (hello cu același started_at) -> cererea din localChatRequests rămâne!
            page.evaluate(
                """() => {
                  const st = window.__greffier.getState().state;
                  window.__greffier.getState().apply({ type: 'hello', seq: 920, t: 144, data: st });
                }"""
            )
            assert any(
                "Mai mult public" in el.inner_text()
                for el in drawer.locator('[data-testid="phone-chat-request"]').all()
            )

            # Fallback 404 (A11)
            chat_mode["status"] = 404
            drawer.locator('[data-testid="phone-chat-input"]').fill("Încă un test local")
            drawer.locator('[data-testid="phone-chat-send"]').click()
            chat_note = drawer.locator('[data-testid="phone-chat-note"]')
            chat_note.wait_for(state="visible", timeout=2000)
            assert "A11" in chat_note.inner_text()

            browser.close()
    finally:
        srv.shutdown()


def test_two_contexts_real_ws_sync():
    """3. Două contexte independente (telefon + laptop) legate la același server HTTP+WS local:
    aprobarea pe telefon ajunge pe laptop prin WS în < 1 s, iar „Asta!” ajunge ca marcaj pe laptop."""
    server, api_base, recorded = _start_live_sync_server()
    ui_port = free_port()
    vite = subprocess.Popen(
        ["npx", "vite", "--port", str(ui_port), "--strictPort", "--host", "127.0.0.1"],
        cwd=WEB,
        env={**os.environ, "VITE_GREFFIER_URL": api_base},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    exe = chrome_path()
    try:
        wait_http(f"http://127.0.0.1:{ui_port}/")
        ui_url = f"http://127.0.0.1:{ui_port}"
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            laptop_ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            phone_ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)

            laptop_page = laptop_ctx.new_page()
            phone_page = phone_ctx.new_page()

            laptop_page.goto(f"{ui_url}/montaj", wait_until="networkidle")
            phone_page.goto(f"{ui_url}/telefon?clip=clip-0002", wait_until="networkidle")

            laptop_page.wait_for_function(
                "() => window.__greffier?.getState().link === 'open' && (window.__greffier.getState().state?.clips.length ?? 0) >= 3",
                timeout=10000,
            )
            phone_page.wait_for_function(
                "() => window.__greffier?.getState().link === 'open' && (window.__greffier.getState().state?.clips.length ?? 0) >= 3",
                timeout=10000,
            )

            # Aprobă pe telefon -> ajunge pe laptop prin WS real în < 1 s (fără injectare în store!)
            t0 = time.monotonic()
            slide2 = phone_page.locator('[data-testid="phone-slide"][data-clip-id="clip-0002"]')
            slide2.locator('[data-testid="phone-approve-btn"]').click()

            laptop_page.wait_for_function(
                """() => {
                  const st = window.__greffier?.getState().state;
                  return st?.clips.find(c => c.id === 'clip-0002')?.status === 'approved';
                }""",
                timeout=1000,
            )
            assert (time.monotonic() - t0) < 1.0
            assert laptop_page.locator('[data-testid="approve"]').inner_text().strip() == "Aprobat"
            assert "clip-0002" in recorded["approvals"]

            # Apasă „Asta!” pe telefon -> ajunge ca marcaj în jurnalul laptopului prin WS real în < 1 s
            journal_before = laptop_page.evaluate(
                "() => window.__greffier.getState().state.journal.filter(j => j.kind === 'marker').length"
            )
            t1 = time.monotonic()
            phone_page.locator('[data-testid="phone-asta-btn"]').click()
            laptop_page.wait_for_function(
                f"() => window.__greffier.getState().state.journal.filter(j => j.kind === 'marker').length > {journal_before}",
                timeout=1000,
            )
            assert (time.monotonic() - t1) < 1.0
            assert len(recorded["markers"]) == 1
            assert recorded["markers"][0]["note"] == "Asta!"

            browser.close()
    finally:
        vite.terminate()
        try:
            vite.wait(5)
        except subprocess.TimeoutExpired:
            vite.kill()
        server.should_exit = True


def test_qr_dialog_code_gate_separate_context_and_1440_topbar(app_url, tmp_path):
    """4. TopBar [QR] Telefon (1920×1080 + 1440×900 fără scroll), dialog QR (origini invalide,
    alfabet, clipboard error, VITE_PHONE_CODE blocat), link „Pe telefon” cu ?k=, și poartă cod scurt
    pe context separat (fără WS înainte de deblocare, deep-link ?clip= aplicat abia după deblocare)."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()

        # 4a. Desktop 1440×900: TopBar cu „[QR] Telefon” NU produce scroll orizontal
        ctx_1440 = browser.new_context(viewport={"width": 1440, "height": 900})
        page_1440 = ctx_1440.new_page()
        page_1440.goto(f"{app_url}/montaj", wait_until="networkidle")
        page_1440.wait_for_function(
            "() => (window.__greffier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )
        assert page_1440.locator('[data-testid="topbar-qr-btn"]').inner_text().strip() == "Telefon"
        overflow_1440 = page_1440.evaluate(
            """() => {
              const tb = document.querySelector('[data-testid="topbar"]');
              return {
                docOverflow: document.documentElement.scrollWidth - window.innerWidth,
                topbarOverflow: tb ? tb.scrollWidth - tb.clientWidth : 0,
              };
            }"""
        )
        assert overflow_1440["docOverflow"] <= 0, f"Scroll orizontal document la 1440×900: {overflow_1440}"
        assert overflow_1440["topbarOverflow"] <= 0, f"Scroll orizontal TopBar la 1440×900: {overflow_1440}"
        ctx_1440.close()

        # 4b. Desktop 1920×1080: dialog QR + decodare Apple Vision + origini invalide + clipboard error + link Program
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = ctx.new_page()
        page.goto(f"{app_url}/montaj", wait_until="networkidle")
        page.wait_for_function(
            "() => (window.__greffier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )

        page.locator('[data-testid="topbar-qr-btn"]').click()
        dialog = page.locator('[data-testid="phone-qr-dialog"]')
        dialog.wait_for(state="visible", timeout=3000)

        # Indiciul de hotspot apare pe 127.0.0.1, fără referință internă „art. 5.8”
        hint_text = dialog.locator('[data-testid="phone-hotspot-hint"]').inner_text()
        assert "hotspot" in hint_text.lower()
        assert "5.8" not in hint_text

        # Nu trimitem telefonul către propriul loopback, nici la editare manuală.
        origin = dialog.get_by_test_id("phone-origin-input")
        for local in ("http://127.0.0.1:5174", "http://localhost:5174", "http://[::1]:5174"):
            origin.fill(local)
            assert dialog.get_by_test_id("phone-qr-svg").count() == 0
            assert dialog.get_by_test_id("phone-copy-url").is_disabled()

        # Origine invalidă -> eroare clară
        dialog.locator('[data-testid="phone-origin-input"]').fill("http://bad host:99999")
        dialog.locator('[data-testid="phone-origin-error"]').wait_for(state="visible", timeout=2000)

        # Schimbăm la IP de hotspot valid -> avertismentul portocaliu dispare imediat!
        dialog.locator('[data-testid="phone-origin-input"]').fill("http://172.20.10.2:5173")
        assert dialog.locator('[data-testid="phone-hotspot-hint"]').count() == 0

        # Alfabet strict: 0/O/1/I sunt eliminate din codul scurt
        dialog.locator('[data-testid="phone-code-input"]').fill("H0A1C8O8I")
        assert dialog.locator('[data-testid="phone-code-input"]').input_value() == "HAC88"
        dialog.locator('[data-testid="phone-code-input"]').fill("HACK88")

        expected_url = "http://172.20.10.2:5173/telefon?k=HACK88"
        assert dialog.locator('[data-testid="phone-full-url"]').inner_text().strip() == expected_url

        # Captura desktop 1920×1080 cu dialogul QR mărit
        page.screenshot(path=str(SHOTS / "montaj-qr-1920x1080.png"))

        # Decodăm QR-ul cu Apple Vision
        qr_svg = dialog.locator('[data-testid="phone-qr-svg"]')
        qr_png = tmp_path / "qr-updated.png"
        qr_svg.screenshot(path=str(qr_png))
        assert _decode_qr_png_with_vision(qr_png) == expected_url

        # Eșec clipboard -> afișează eroare, selectează textul și NU raportează „Adresă copiată”
        page.evaluate(
            """() => {
              Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: { writeText: () => Promise.reject(new Error('denied')) },
              });
            }"""
        )
        dialog.locator('[data-testid="phone-copy-url"]').click()
        dialog.locator('[data-testid="phone-copy-error"]').wait_for(state="visible", timeout=2000)
        assert "copiată" not in dialog.locator('[data-testid="phone-copy-url"]').inner_text().lower()

        dialog.locator('[data-testid="phone-qr-close"]').click()

        # Linkul „Pe telefon” din Program transmite `?k=HACK88`
        phone_href = page.locator('a:has-text("Pe telefon")').get_attribute("href")
        assert phone_href is not None and "k=HACK88" in phone_href and "clip=" in phone_href
        ctx.close()

        # 4c. Context complet separat (localStorage gol!) cu VITE_PHONE_CODE simulat („HACK88”):
        #     - PhoneQrDialog blochează editarea/regenerarea și arată „Cod fixat din mediu”
        #     - /telefon?clip=clip-0001 (fără ?k=) cere codul și NU pornește WS înainte de deblocare
        #     - după deblocare, WS pornește (cu ?k=HACK88) și deep-linkul ?clip=clip-0001 se aplică!
        env_ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
        env_ctx.add_init_script("window.__greffierEnvPhoneCode = 'HACK88';")
        env_desktop = env_ctx.new_page()
        env_desktop.goto(f"{app_url}/montaj", wait_until="networkidle")
        env_desktop.locator('[data-testid="topbar-qr-btn"]').click()
        env_dialog = env_desktop.locator('[data-testid="phone-qr-dialog"]')
        env_dialog.wait_for(state="visible", timeout=3000)
        assert env_dialog.locator('[data-testid="phone-code-env-badge"]').inner_text().strip() == "Cod fixat din mediu"
        assert env_dialog.locator('[data-testid="phone-code-input"]').is_disabled()
        assert env_dialog.locator('[data-testid="phone-code-regen"]').is_disabled()
        env_ctx.close()

        phone_ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            has_touch=True,
            is_mobile=True,
        )
        phone_ctx.add_init_script("window.__greffierEnvPhoneCode = 'HACK88';")
        phone_page = phone_ctx.new_page()

        ws_urls: list[str] = []
        phone_page.on("websocket", lambda ws: ws_urls.append(ws.url) if "/ws" in ws.url else None)

        # Fără ?k= (doar ?clip=clip-0001) pe un telefon nou -> cere obligatoriu codul, ZERO WS!
        phone_page.goto(f"{app_url}/telefon?clip=clip-0001", wait_until="networkidle")
        gate = phone_page.locator('[data-testid="phone-code-gate"]')
        gate.wait_for(state="visible", timeout=3000)
        phone_page.wait_for_timeout(400)
        assert len(ws_urls) == 0, f"WS a pornit înainte de validarea codului: {ws_urls}"

        # Cod greșit -> eroare, tot ZERO WS!
        gate.locator('[data-testid="phone-gate-input"]').fill("GRESIT")
        gate.locator('[data-testid="phone-gate-submit"]').click()
        gate.locator('[data-testid="phone-gate-error"]').wait_for(state="visible", timeout=2000)
        assert len(ws_urls) == 0

        # Cod corect -> deblochează, pornește WS cu ?k=HACK88 și aplică deep-linkul ?clip=clip-0001!
        gate.locator('[data-testid="phone-gate-input"]').fill("HACK88")
        gate.locator('[data-testid="phone-gate-submit"]').click()
        phone_page.locator('[data-testid="phone-feed"]').wait_for(state="visible", timeout=3000)
        phone_page.wait_for_function(
            "() => (window.__greffier?.getState().state?.clips.length ?? 0) >= 3",
            timeout=15000,
        )
        assert len(ws_urls) >= 1 and "k=HACK88" in ws_urls[0]
        phone_page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-counter\"]')?.textContent?.trim() === '2 / 3'",
            timeout=5000,
        )

        phone_ctx.close()
        browser.close()


def test_qr_versions_eci26_utf8_and_overflow(app_url, tmp_path):
    """5. Teste `qr.ts`: limitele versiunilor 1–7, UTF-8 cu diacritice (ECI 26) decodat prin Apple Vision, și overflow."""
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 600, "height": 600})
        page = ctx.new_page()
        page.goto(f"{app_url}/montaj", wait_until="networkidle")
        page.wait_for_function("() => !!window.__greffierQr", timeout=10000)

        # Limitele versiunilor 1–7 (ASCII: dataCodewords - 2 = 14, 26, 42, 62, 84, 106, 122)
        boundaries = page.evaluate(
            """() => {
              const { generateQr } = window.__greffierQr;
              const cases = [
                [14, 1], [15, 2],
                [26, 2], [27, 3],
                [42, 3], [43, 4],
                [62, 4], [63, 5],
                [84, 5], [85, 6],
                [106, 6], [107, 7],
                [122, 7],
              ];
              return cases.map(([len, expected]) => ({
                len,
                expected,
                actual: generateQr('A'.repeat(len)).version,
              }));
            }"""
        )
        for item in boundaries:
            assert item["actual"] == item["expected"], f"Versiune QR greșită pentru {item}"

        # Overflow (> 122 octeți ASCII și > 121 octeți UTF-8 cu ECI 26)
        overflows = page.evaluate(
            """() => {
              const { generateQr } = window.__greffierQr;
              const check = (text) => {
                try { generateQr(text); return false; } catch { return true; }
              };
              return {
                ascii123: check('A'.repeat(123)),
                utf8_121_ok: !check('ă' + 'A'.repeat(119)),  // 2 + 119 = 121 octeți -> încape în v7 cu ECI 26
                utf8_122_overflow: check('ă' + 'A'.repeat(120)), // 2 + 120 = 122 octeți -> overflow cu ECI 26
              };
            }"""
        )
        assert overflows == {"ascii123": True, "utf8_121_ok": True, "utf8_122_overflow": True}

        # UTF-8 cu diacritice românești (ECI 26): randat în SVG și decodat real cu Apple Vision!
        utf8_payload = "http://172.20.10.2:5173/telefon?k=HACK88&nota=fază-țâșăî"
        page.evaluate(
            """(payload) => {
              const { generateQr, qrSvgPath } = window.__greffierQr;
              const m = generateQr(payload);
              const s = qrSvgPath(m, 4);
              document.body.innerHTML = `<div style="background:#fff;padding:16px;display:inline-block"><svg id="test-qr-utf8" viewBox="${s.viewBox}" width="320" height="320" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#ffffff"/><path d="${s.path}" fill="#000000"/></svg></div>`;
            }""",
            utf8_payload,
        )
        utf8_png = tmp_path / "qr-utf8-eci26.png"
        page.locator("#test-qr-utf8").screenshot(path=str(utf8_png))
        decoded_utf8 = _decode_qr_png_with_vision(utf8_png)
        assert decoded_utf8 == utf8_payload

        browser.close()


def test_qr_sync_between_topbar_and_livrare_b8(app_url):
    """6. Regresie: sincronizare adresă manuală și cod între dialogul TopBar, cardul/linkul Livrare și dialogul Livrare;
    fără trimitere cod vechi la /__phone, fără resetare la rerandare, fără persistență a adresei automate."""
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        phone_req_codes: list[str] = []
        page.route(
            "**/__phone",
            lambda route: (
                phone_req_codes.append(route.request.headers.get("x-phone-code", "")),
                route.fulfill(status=200, content_type="text/plain", body="http://10.0.0.42:55555"),
            ),
        )

        page.goto(f"{app_url}/livrare", wait_until="networkidle")
        page.wait_for_selector('[data-testid="delivery-qr-card"]', timeout=15000)

        # 1. Deschide din TopBar, schimbă adresa manuală și codul, închide
        page.get_by_test_id("topbar-qr-btn").click()
        page.wait_for_selector('[data-testid="phone-qr-dialog"]', timeout=5000)
        expect(page.get_by_test_id("phone-origin-input")).to_have_value("http://10.0.0.42:55555")
        page.get_by_test_id("phone-origin-input").fill("http://192.168.1.23:8080")
        page.get_by_test_id("phone-code-input").fill("ABCDE2")
        expect(page.get_by_test_id("phone-full-url")).to_have_text("http://192.168.1.23:8080/telefon?k=ABCDE2")
        page.get_by_test_id("phone-qr-close").click()
        assert page.get_by_test_id("phone-qr-dialog").count() == 0

        # 2. Cardul și linkul din Livrare reflectă imediat noua adresă și noul cod
        card = page.get_by_test_id("delivery-qr-card")
        assert "ABCDE2" in card.inner_text()
        qr_aria = page.get_by_test_id("delivery-qr-svg").get_attribute("aria-label") or ""
        assert "http://192.168.1.23:8080/telefon?k=ABCDE2" in qr_aria, qr_aria
        phone_href = page.get_by_test_id("delivery-open-phone").get_attribute("href") or ""
        assert phone_href.endswith("/telefon?k=ABCDE2"), phone_href

        # 3. Deschide dialogul din Livrare: vede exact aceeași adresă și același cod
        page.get_by_test_id("delivery-open-qr").click()
        page.wait_for_selector('[data-testid="phone-qr-dialog"]', timeout=5000)
        assert page.get_by_test_id("phone-origin-input").input_value() == "http://192.168.1.23:8080"
        assert page.get_by_test_id("phone-code-input").input_value() == "ABCDE2"
        expect(page.get_by_test_id("phone-full-url")).to_have_text("http://192.168.1.23:8080/telefon?k=ABCDE2")
        assert (page.get_by_test_id("phone-open-link").get_attribute("href") or "").endswith("/telefon?k=ABCDE2")

        # 4. Rerandarea părintelui NU resetează textul editat în dialog
        page.get_by_test_id("phone-code-input").fill("")
        page.evaluate(
            """() => {
              const s = window.__greffier.getState().state;
              if (s) window.__greffier.setState({ state: { ...s, clock: { ...s.clock, now_t: s.clock.now_t + 1 } } });
            }"""
        )
        page.wait_for_timeout(120)
        assert page.get_by_test_id("phone-code-input").input_value() == ""

        # 5. Schimbă codul la ZZZZZ9 și șterge adresa manuală -> la redeschiderea TopBar, /__phone primește doar ZZZZZ9
        page.get_by_test_id("phone-code-input").fill("ZZZZZ9")
        page.get_by_test_id("phone-origin-input").fill("")
        page.get_by_test_id("phone-qr-close").click()

        phone_req_codes.clear()
        page.get_by_test_id("topbar-qr-btn").click()
        page.wait_for_selector('[data-testid="phone-qr-dialog"]', timeout=5000)
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"phone-origin-input\"]')?.value === 'http://10.0.0.42:55555'",
            timeout=5000,
        )
        assert phone_req_codes and all(c == "ZZZZZ9" for c in phone_req_codes), phone_req_codes
        assert page.get_by_test_id("phone-code-input").input_value() == "ZZZZZ9"
        # Adresa automată temporară NU este persistată în localStorage
        assert page.evaluate("() => localStorage.getItem('greffier.phone.origin')") is None

        browser.close()
    assert not errors, errors


def test_qr_sync_without_local_storage_b8(app_url):
    """7. Regresie: fără localStorage disponibil, /livrare nu intră în buclă de randare,
    iar codul și adresa manuală rămân stabile și sincronizate în memorie între dialoguri și card."""
    exe = chrome_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script('Object.defineProperty(window,"localStorage",{get(){throw Error("unavailable")}})')

        page.goto(f"{app_url}/livrare", wait_until="networkidle")
        page.wait_for_selector('[data-testid="delivery-qr-card"]', timeout=15000)
        assert not errors, errors

        page.get_by_test_id("topbar-qr-btn").click()
        page.wait_for_selector('[data-testid="phone-qr-dialog"]', timeout=5000)
        page.get_by_test_id("phone-origin-input").fill("http://192.168.1.23:8080")
        page.get_by_test_id("phone-code-input").fill("ABCDE2")
        page.get_by_test_id("phone-qr-close").click()

        card = page.get_by_test_id("delivery-qr-card")
        assert "ABCDE2" in card.inner_text()
        assert "http://192.168.1.23:8080/telefon?k=ABCDE2" in (
            page.get_by_test_id("delivery-qr-svg").get_attribute("aria-label") or ""
        )
        assert (page.get_by_test_id("delivery-open-phone").get_attribute("href") or "").endswith("/telefon?k=ABCDE2")

        page.get_by_test_id("delivery-open-qr").click()
        page.wait_for_selector('[data-testid="phone-qr-dialog"]', timeout=5000)
        assert page.get_by_test_id("phone-origin-input").input_value() == "http://192.168.1.23:8080"
        assert page.get_by_test_id("phone-code-input").input_value() == "ABCDE2"

        browser.close()
    assert not errors, errors
