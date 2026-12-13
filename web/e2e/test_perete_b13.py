"""B13: Peretele de clipuri (/perete).

Verifică:
- grila 9:16, filtrare după stare, sortare după timp și scor, contoare generate/aprobate;
- selecție, previzualizare, navigare rapidă (butoane și săgeți), revenire în Montaj;
- actualizare live prin evenimente WebSocket (`clip.created`, `clip.updated`);
- redare video reală și thumbnail-uri reale în mod live, fără montarea `<video>` pe toate cardurile;
- drepturile de export (`organizer_preview` blochează descărcarea, `own`/`written_consent` o permit);
- stările fără clipuri, fără server (offline) și separarea datelor demonstrative vs. live;
- mod ecran complet pentru proiector;
- layout și performanță cu 1, 10 și 54 de clipuri sintetice la 1920×1080 și 1440×900;
- fără jargon tehnic în interfață; capturi reale pentru inspecție și prezentare.
"""
from __future__ import annotations

import functools
import http.server
import json
import shutil
import socketserver
import subprocess
import threading
from datetime import datetime, timedelta, timezone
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
    "A10", "A11", "A12", "A13", "B13", "404", "405", "HTTP", "JSON", "WebSocket",
    "endpoint", "fixtures", "contract", "offset_s", "sync_confidence", "source_id",
    "organizer_preview", "written_consent", "ready_min_score", "clip-00",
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
          };
          g.apply({ type: 'hello', seq: 0, t: next.clock.now_t, data: next });
        }""",
        patch,
    )
    page.wait_for_timeout(120)


def _make_synthetic_clips(count: int, base_clip: dict, base_moment: dict, poster_url: str | None = None, video_url: str | None = None):
    statuses = ["approved", "ready", "review", "approved", "ready", "rejected", "rendering", "sent"]
    rights_cycle = ["written_consent", "own", "organizer_preview", "written_consent"]
    titles = [
        "Drop-ul refrenului principal",
        "Publicul cântă cu luminile sus",
        "Solo de chitară pe scenă",
        "Explozia de pe strofa a doua",
        "Intrarea tobelor și basului",
        "Momentul acustic în prim-plan",
        "Finalul piesei cu ovații",
        "Urcare de energie pe scenă",
    ]
    start_dt = datetime(2026, 12, 12, 21, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    clips = []
    moments = []
    for i in range(count):
        status = statuses[i % len(statuses)]
        rights = rights_cycle[i % len(rights_cycle)]
        cid = f"wall-clip-{i + 1:03d}"
        mid = f"wall-mom-{i + 1:03d}"
        created = (start_dt + timedelta(seconds=i * 45)).isoformat()
        score_val = 52 + ((i * 11) % 45)  # 52..96
        title = f"{titles[i % len(titles)]} #{i + 1}"

        mom = {
            **base_moment,
            "id": mid,
            "status": "edited",
            "top_text": title,
            "score_total": score_val,
            "score": {
                "hook": min(25, round(score_val * 0.25, 1)),
                "strength": min(25, round(score_val * 0.25, 1)),
                "clarity": min(20, round(score_val * 0.20, 1)),
                "reaction": min(15, round(score_val * 0.15, 1)),
                "quality": min(15, round(score_val * 0.15, 1)),
            },
            "created_at": created,
        }
        moments.append(mom)

        clip = {
            **base_clip,
            "id": cid,
            "moment_id": mid if i % 9 != 8 else None,  # câteva clipuri la comandă fără scor
            "edit_id": None,
            "status": status,
            "rights": rights,
            "duration_s": 14 + (i % 19),
            "created_at": created,
            "files": {
                "clean": None,
                "final": None if status == "rendering" else video_url,
                "poster": None if status == "rendering" else poster_url,
            },
            "texts": {
                **base_clip["texts"],
                "top_text": title,
                "post_text": f"{title}. Montat automat cu AI.",
            },
        }
        clips.append(clip)
    return clips, moments


def _start_media_server(directory: Path):
    class _CorsHandler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            super().end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    handler = functools.partial(_CorsHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{port}"


def _make_demo_media(tmp_path: Path):
    ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    mp4 = tmp_path / "clip.mp4"
    poster = tmp_path / "poster.jpg"
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=25:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",
            str(mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(mp4), "-frames:v", "1", "-q:v", "4", str(poster),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return mp4, poster


def test_perete_filter_sort_preview_montaj_and_live_ws(app_url):  # noqa: F811
    """Filtrare, sortare (timp/scor), previzualizare, navigare, revenire în Montaj și actualizare live WS."""
    base_clips = _fixture("clips")
    base_moments = _fixture("moments")

    with sync_playwright() as p:
        browser, page, errors = _open(p, 1920, 1080)
        try:
            page.goto(app_url + "/perete")
            page.wait_for_function(READY_JS, timeout=20000)

            # Proveniență demonstrativă vizibilă pe fixtures
            prov = page.get_by_test_id("wall-provenance")
            assert prov.get_attribute("data-origin") == "example"
            assert "Date demonstrative" in prov.inner_text()

            # Contoare pe cele 3 clipuri de exemplu (1 ready, 1 review, 1 rendering)
            assert "2" in page.get_by_test_id("wall-count-generated").inner_text()
            assert "0" in page.get_by_test_id("wall-count-approved").inner_text()
            assert page.get_by_test_id("wall-tile").count() == 3
            assert page.locator("[data-testid='wall-grid'] video").count() == 0

            # Filtrare după stare
            page.get_by_test_id("wall-filter-ready").click()
            assert page.get_by_test_id("wall-tile").count() == 1
            page.get_by_test_id("wall-filter-rendering").click()
            assert page.get_by_test_id("wall-tile").count() == 1
            assert "Se randează" in page.get_by_test_id("wall-tile").first.inner_text()
            page.get_by_test_id("wall-filter-all").click()
            assert page.get_by_test_id("wall-tile").count() == 3

            # Sortare după scor descrescător și timp
            page.get_by_test_id("wall-sort-select").select_option("score_desc")
            first_score = page.get_by_test_id("wall-tile-score").first.inner_text().strip()
            assert first_score == "84"

            page.get_by_test_id("wall-sort-select").select_option("oldest")
            oldest_id = page.get_by_test_id("wall-tile").first.get_attribute("data-clip-id")
            page.get_by_test_id("wall-sort-select").select_option("newest")
            newest_id = page.get_by_test_id("wall-tile").first.get_attribute("data-clip-id")
            assert oldest_id != newest_id

            # Actualizare live prin WebSocket (`clip.created` + `clip.updated`)
            new_clip = {
                **base_clips[0],
                "id": "clip-ws-live",
                "moment_id": None,
                "status": "ready",
                "rights": "own",
                "created_at": "2026-12-12T22:05:00+02:00",
                "texts": {**base_clips[0]["texts"], "top_text": "Moment nou live WS"},
            }
            page.evaluate(
                """(clip) => {
                  window.__greffier.getState().apply({
                    type: 'clip.created', seq: 500, t: 185, data: clip
                  });
                }""",
                new_clip,
            )
            page.wait_for_timeout(120)
            assert page.get_by_test_id("wall-tile").count() == 4
            assert "3" in page.get_by_test_id("wall-count-generated").inner_text()

            page.evaluate(
                """(clip) => {
                  window.__greffier.getState().apply({
                    type: 'clip.updated', seq: 501, t: 186, data: { ...clip, status: 'approved' }
                  });
                }""",
                new_clip,
            )
            page.wait_for_timeout(120)
            assert "1" in page.get_by_test_id("wall-count-approved").inner_text()

            # Deschidere previzualizare + navigare rapidă (ArrowRight / ArrowLeft)
            page.get_by_test_id("wall-tile").first.click()
            modal = page.get_by_test_id("wall-preview-modal")
            assert modal.is_visible()
            first_title = page.get_by_test_id("preview-title").inner_text()
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(80)
            assert page.get_by_test_id("preview-title").inner_text() != first_title
            page.keyboard.press("ArrowLeft")
            page.wait_for_timeout(80)
            assert page.get_by_test_id("preview-title").inner_text() == first_title

            # Mod ecran complet (proiector)
            page.keyboard.press("Escape")
            page.wait_for_timeout(80)
            assert modal.count() == 0
            page.get_by_test_id("wall-fullscreen-btn").click()
            assert page.get_by_test_id("perete-page").get_attribute("data-fullscreen") == "true"
            page.keyboard.press("Escape")
            assert page.get_by_test_id("perete-page").get_attribute("data-fullscreen") == "false"

            # Revenire la clipul respectiv în Montaj
            page.get_by_test_id("wall-tile").first.click()
            page.get_by_test_id("preview-open-montaj-btn").click()
            page.wait_for_url("**/montaj")
            selected_in_store = page.evaluate("() => window.__greffier.getState().selectedClipId")
            assert selected_in_store == "clip-ws-live"

            assert not errors
        finally:
            browser.close()


def test_perete_live_playback_thumbnails_and_rights(app_url, tmp_path):  # noqa: F811
    """Thumbnail-uri reale, redare video în previzualizare și respectarea drepturilor de export."""
    _, _ = _make_demo_media(tmp_path)
    httpd, media_base = _start_media_server(tmp_path)
    base_clips = _fixture("clips")
    base_moments = _fixture("moments")

    poster_url = f"{media_base}/poster.jpg"
    video_url = f"{media_base}/clip.mp4"

    live_clips = [
        {
            **base_clips[0],
            "id": "clip-own-ok",
            "moment_id": base_moments[0]["id"],
            "status": "approved",
            "rights": "own",
            "created_at": "2026-12-12T22:10:00+02:00",
            "files": {"clean": None, "final": video_url, "poster": poster_url},
            "texts": {**base_clips[0]["texts"], "top_text": "Refren aprobat (al nostru)"},
        },
        {
            **base_clips[1],
            "id": "clip-org-lock",
            "moment_id": base_moments[1]["id"],
            "status": "ready",
            "rights": "organizer_preview",
            "created_at": "2026-12-12T22:05:00+02:00",
            "files": {"clean": None, "final": video_url, "poster": poster_url},
            "texts": {**base_clips[1]["texts"], "top_text": "Previzualizare organizator"},
        },
    ]

    with sync_playwright() as p:
        browser, page, errors = _open(p, 1920, 1080)
        try:
            page.goto(app_url + "/perete")
            page.wait_for_function(READY_JS, timeout=20000)

            _push_state(page, {
                "clock": {"mode": "live", "name": "Seara live — verificare redare"},
                "clips": live_clips,
            })

            # Proveniență live
            assert page.get_by_test_id("wall-provenance").get_attribute("data-origin") == "live"
            # Thumbnail real încărcat (naturalWidth > 0) și niciun <video> în grilă
            page.wait_for_function(
                "() => Array.from(document.querySelectorAll('[data-testid=\"wall-grid\"] img')).every((i) => i.complete && i.naturalWidth > 0)",
                timeout=10000,
            )
            assert page.locator("[data-testid='wall-grid'] video").count() == 0

            # Clip cu drepturi „al nostru”: redare reală + buton Descarcă activ
            page.locator("[data-clip-id='clip-own-ok']").click()
            vid = page.get_by_test_id("preview-video")
            assert vid.is_visible()
            page.wait_for_function(
                "() => { const v = document.querySelector('[data-testid=\"preview-video\"]'); return !!v && v.readyState >= 2; }",
                timeout=10000,
            )
            assert page.get_by_test_id("preview-download-btn").is_visible()
            assert page.get_by_test_id("preview-rights-blocked").count() == 0

            # Captură cu previzualizarea deschisă
            page.screenshot(path=str(SHOTS / "perete-preview-1920x1080.png"))

            # Navigare la clipul organizer_preview: descărcare blocată, controlsList restricționat
            page.get_by_test_id("preview-next-btn").click()
            page.wait_for_timeout(120)
            assert page.get_by_test_id("preview-rights-blocked").is_visible()
            assert page.get_by_test_id("preview-download-btn").count() == 0
            assert page.get_by_test_id("preview-download-disabled").is_disabled()
            controls_list = page.get_by_test_id("preview-video").get_attribute("controlslist") or ""
            assert "nodownload" in controls_list

            _no_jargon(page)
            assert not errors
        finally:
            browser.close()
            httpd.shutdown()


def test_perete_empty_and_offline_states(app_url):  # noqa: F811
    """Stări goale (0 clipuri) și offline (fără server)."""
    with sync_playwright() as p:
        browser, page, errors = _open(p, 1440, 900)
        try:
            page.goto(app_url + "/perete")
            page.wait_for_function(READY_JS, timeout=20000)

            # 0 clipuri
            _push_state(page, {"clock": {"mode": "live"}, "clips": []})
            assert page.get_by_test_id("wall-empty-state").is_visible()
            assert "Nu există clipuri generate încă" in page.get_by_test_id("wall-empty-state").inner_text()
            _no_jargon(page)

            # Fără server (state = null)
            page.evaluate(
                """() => {
                  window.__greffier.setState({ state: null, link: 'closed', lastError: 'Serverul nu răspunde.' });
                }""",
            )
            page.wait_for_timeout(100)
            assert page.get_by_test_id("wall-offline-state").is_visible()
            assert page.get_by_test_id("wall-provenance").get_attribute("data-origin") == "offline"
            _no_jargon(page)
            assert not errors
        finally:
            browser.close()


def test_perete_layout_1_10_54_clips_both_resolutions(app_url, tmp_path):  # noqa: F811
    """Verifică layoutul cu 1, 10 și 54 de clipuri sintetice la 1920×1080 și 1440×900 + capturi."""
    _, _ = _make_demo_media(tmp_path)
    httpd, media_base = _start_media_server(tmp_path)
    base_clip = _fixture("clips")[0]
    base_moment = _fixture("moments")[0]
    poster_url = f"{media_base}/poster.jpg"
    video_url = f"{media_base}/clip.mp4"

    with sync_playwright() as p:
        try:
            for w, h in RESOLUTIONS:
                browser, page, errors = _open(p, w, h)
                try:
                    page.goto(app_url + "/perete")
                    page.wait_for_function(READY_JS, timeout=20000)

                    for n in (1, 10, 54):
                        clips, moments = _make_synthetic_clips(
                            n, base_clip, base_moment, poster_url=poster_url, video_url=video_url,
                        )
                        _push_state(page, {
                            "clock": {"mode": "live", "name": f"Festival — {n} clipuri sintetice"},
                            "clips": clips,
                            "moments": moments,
                        })
                        assert page.get_by_test_id("wall-tile").count() == n
                        # Nu pornim videoclipuri în grilă nici cu 54 de clipuri
                        assert page.locator("[data-testid='wall-grid'] video").count() == 0

                        # Verificăm aspectul 9:16 pe primul card
                        ratio = page.evaluate(
                            """() => {
                              const el = document.querySelector('[data-testid="wall-tile"] > div');
                              if (!el) return 0;
                              const r = el.getBoundingClientRect();
                              return r.width / r.height;
                            }""",
                        )
                        assert abs(ratio - 9 / 16) < 0.03, f"raport 9:16 greșit: {ratio}"

                        overlaps = page.evaluate(OVERLAP_JS)
                        assert not overlaps["bad"], f"suprapuneri la n={n}, {w}×{h}: {overlaps}"
                        health = page.evaluate(SCREEN_HEALTH_JS)
                        assert not health["bad"], f"sănătate ecran la n={n}, {w}×{h}: {health}"
                        _no_jargon(page)

                        if n in (10, 54):
                            page.wait_for_timeout(350)
                            page.screenshot(path=str(SHOTS / f"perete-{n}clipuri-{w}x{h}.png"))

                    assert not errors
                finally:
                    browser.close()
        finally:
            httpd.shutdown()
