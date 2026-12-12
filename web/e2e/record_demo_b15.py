"""B15: Demo de rezervă local (<= 2 min) și capturi pentru README.

Rulează o repetiție automată a interfeței reale Greffier folosind exclusiv
date sintetice (`GREFFIER_MODE=example` + clipuri sintetice pentru Perete),
fără media reale și fără secrete.

Caracteristici de izolare:
- Pornește propriul server FastAPI (`GREFFIER_MODE=example`) pe un port liber.
- Pornește propriul Vite dev server pe un port liber.
- Folosește un browser Chromium izolat cu `--user-data-dir` temporar.
- Salvează MP4-ul exclusiv în afara repository-ului (`~/Movies/Greffier-B15/`).
- Salvează capturile PNG curate pentru README în `docs/demo/`.

Utilizare:
    .venv/bin/python web/e2e/record_demo_b15.py
    .venv/bin/python web/e2e/record_demo_b15.py --out ~/Movies/Greffier-B15/custom.mp4
    .venv/bin/python web/e2e/record_demo_b15.py --shots-only
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
DEMO_DOCS = ROOT / "docs" / "demo"
DEFAULT_OUT = Path.home() / "Movies" / "Greffier-B15" / "greffier-demo-rezerva-b15.mp4"
MAX_DURATION_S = 120.0
VIEWPORT = {"width": 1920, "height": 1080}
PHONE_VIEWPORT = {"width": 390, "height": 844}

READY_JS = (
    "() => { const s = window.__greffier?.getState()?.state;"
    " return !!s && s.moments.length >= 2 && s.clips.length >= 3 && s.clock.now_t >= 170; }"
)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, timeout: float = 35.0) -> None:
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                resp.read()
            return
        except OSError as exc:
            last_err = exc
            time.sleep(0.25)
    raise TimeoutError(f"Serverul nu a răspuns la {url}: {last_err}")


def chrome_path() -> str | None:
    if os.environ.get("GREFFIER_CHROME"):
        return os.environ["GREFFIER_CHROME"]
    found = sorted(
        glob.glob(
            os.path.expanduser(
                "~/Library/Caches/ms-playwright/chromium_headless_shell-*/"
                "chrome-headless-shell-mac-arm64/chrome-headless-shell"
            )
        )
    )
    return found[-1] if found else None


def stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def make_synthetic_wall_state(base_clip: dict, base_moment: dict, count: int = 12) -> dict:
    """Generează clipuri și faze 100% sintetice (fără URL-uri media reale) pentru /perete."""
    statuses = ["approved", "ready", "approved", "review", "ready", "approved", "rendering", "sent"]
    rights_cycle = ["own", "written_consent", "organizer_preview", "own"]
    titles = [
        "Drop-ul refrenului principal",
        "Publicul cântă cu luminile sus",
        "Solo de chitară pe scenă",
        "Explozia de pe strofa a doua",
        "Intrarea tobelor și basului",
        "Moment acustic în prim-plan",
        "Finalul piesei cu ovații",
        "Urcare de energie pe scenă",
    ]
    start_dt = datetime(2026, 12, 12, 21, 10, 0, tzinfo=timezone(timedelta(hours=2)))
    clips = []
    moments = []
    for i in range(count):
        status = statuses[i % len(statuses)]
        rights = rights_cycle[i % len(rights_cycle)]
        cid = f"sim-clip-{i + 1:03d}"
        mid = f"sim-mom-{i + 1:03d}"
        created = (start_dt + timedelta(seconds=i * 75)).isoformat()
        score_val = 64 + ((i * 9) % 33)  # 64..96
        title = f"{titles[i % len(titles)]} #{i + 1}"
        moments.append(
            {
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
        )
        clips.append(
            {
                **base_clip,
                "id": cid,
                "moment_id": mid,
                "status": status,
                "rights": rights,
                "duration_s": 16.0 + (i % 4) * 4.5,
                "files": {"clean": None, "final": None, "poster": None},
                "texts": {
                    "top_text": title,
                    "post_text": f"{title}. Montat automat cu AI (simulare).",
                    "name_band": "",
                },
                "created_at": created,
            }
        )
    return {"clips": clips, "moments": moments}


def inject_synthetic_wall(page: Page) -> None:
    fixtures_dir = ROOT / "fixtures"
    base_clip = json.loads((fixtures_dir / "clips.json").read_text(encoding="utf-8"))[0]
    base_moment = json.loads((fixtures_dir / "moments.json").read_text(encoding="utf-8"))[0]
    patch = make_synthetic_wall_state(base_clip, base_moment, count=12)
    page.evaluate(
        """(patch) => {
          const g = window.__greffier?.getState?.();
          if (!g || !g.state) return;
          const next = {
            ...g.state,
            clips: patch.clips,
            moments: patch.moments,
          };
          g.apply({ type: 'hello', seq: 0, t: next.clock.now_t, data: next });
        }""",
        patch,
    )
    page.wait_for_timeout(200)


# --- Overlay-uri pentru video (titluri scurte în română + marcaj clar de simulare) ---

OVERLAY_INIT_JS = r"""
() => {
  if (document.getElementById('b15-demo-overlay')) return;
  const style = document.createElement('style');
  style.id = 'b15-demo-style';
  style.textContent = `
    #b15-demo-overlay {
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 2147483647;
      font-family: "Archivo Variable", "Archivo", -apple-system, BlinkMacSystemFont, sans-serif;
    }
    #b15-sim-pill {
      position: fixed;
      top: 64px;
      right: 20px;
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 7px 14px;
      border-radius: 999px;
      background: rgba(15, 16, 20, 0.90);
      border: 1px solid rgba(250, 204, 21, 0.65);
      color: #facc15;
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      box-shadow: 0 8px 24px rgba(0,0,0,0.45);
    }
    #b15-sim-dot {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      background: #facc15;
    }
    #b15-lower-third {
      position: fixed;
      left: 32px;
      bottom: 28px;
      max-width: 860px;
      padding: 16px 22px;
      border-radius: 12px;
      background: rgba(14, 15, 19, 0.92);
      border-left: 5px solid #facc15;
      border-top: 1px solid rgba(255,255,255,0.10);
      border-right: 1px solid rgba(255,255,255,0.10);
      border-bottom: 1px solid rgba(255,255,255,0.10);
      box-shadow: 0 14px 36px rgba(0,0,0,0.55);
      opacity: 0;
      transform: translateY(10px);
      transition: opacity 260ms ease, transform 260ms ease;
    }
    #b15-lower-third.visible {
      opacity: 1;
      transform: translateY(0);
    }
    #b15-lt-kicker {
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.10em;
      text-transform: uppercase;
      color: #facc15;
      margin-bottom: 4px;
    }
    #b15-lt-title {
      font-size: 24px;
      font-weight: 800;
      color: #f5f5f7;
      line-height: 1.2;
    }
    #b15-lt-sub {
      margin-top: 5px;
      font-size: 16px;
      font-weight: 500;
      color: #c7cad1;
      line-height: 1.35;
    }
    #b15-card {
      position: fixed;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 64px;
      background: radial-gradient(circle at 25% 20%, #24262e 0%, #111216 70%);
      opacity: 0;
      transition: opacity 320ms ease;
    }
    #b15-card.visible {
      opacity: 1;
    }
    #b15-card-badge {
      padding: 8px 18px;
      border-radius: 999px;
      border: 1px solid rgba(250, 204, 21, 0.7);
      background: rgba(250, 204, 21, 0.12);
      color: #facc15;
      font-size: 15px;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      margin-bottom: 24px;
    }
    #b15-card-title {
      font-size: 62px;
      font-weight: 900;
      color: #f8f8fa;
      text-align: center;
      letter-spacing: -0.02em;
      line-height: 1.1;
      max-width: 1280px;
    }
    #b15-card-sub {
      margin-top: 22px;
      font-size: 26px;
      font-weight: 500;
      color: #c8ccd6;
      text-align: center;
      max-width: 1080px;
      line-height: 1.4;
    }
    #b15-card-meta {
      margin-top: 36px;
      font-size: 17px;
      font-weight: 600;
      color: #9ca3af;
      letter-spacing: 0.03em;
    }
  `;
  document.head.appendChild(style);

  const root = document.createElement('div');
  root.id = 'b15-demo-overlay';
  root.innerHTML = `
    <div id="b15-sim-pill"><span id="b15-sim-dot"></span><span>SIMULARE · DATE SINTETICE · FĂRĂ MEDIA REALE</span></div>
    <div id="b15-lower-third">
      <div id="b15-lt-kicker"></div>
      <div id="b15-lt-title"></div>
      <div id="b15-lt-sub"></div>
    </div>
    <div id="b15-card">
      <div id="b15-card-badge"></div>
      <div id="b15-card-title"></div>
      <div id="b15-card-sub"></div>
      <div id="b15-card-meta"></div>
    </div>
  `;
  document.body.appendChild(root);
}
"""


def ensure_overlay(page: Page) -> None:
    page.evaluate(OVERLAY_INIT_JS)


def show_card(page: Page, badge: str, title: str, sub: str, meta: str, hold_ms: int) -> None:
    ensure_overlay(page)
    page.evaluate(
        """([badge, title, sub, meta]) => {
          document.getElementById('b15-lower-third')?.classList.remove('visible');
          document.getElementById('b15-card-badge').textContent = badge;
          document.getElementById('b15-card-title').textContent = title;
          document.getElementById('b15-card-sub').textContent = sub;
          document.getElementById('b15-card-meta').textContent = meta;
          document.getElementById('b15-card')?.classList.add('visible');
        }""",
        [badge, title, sub, meta],
    )
    page.wait_for_timeout(hold_ms)


def hide_card(page: Page) -> None:
    ensure_overlay(page)
    page.evaluate("() => document.getElementById('b15-card')?.classList.remove('visible')")
    page.wait_for_timeout(360)


def show_caption(page: Page, kicker: str, title: str, sub: str) -> None:
    ensure_overlay(page)
    page.evaluate(
        """([kicker, title, sub]) => {
          document.getElementById('b15-card')?.classList.remove('visible');
          document.getElementById('b15-lt-kicker').textContent = kicker;
          document.getElementById('b15-lt-title').textContent = title;
          document.getElementById('b15-lt-sub').textContent = sub;
          document.getElementById('b15-lower-third')?.classList.add('visible');
        }""",
        [kicker, title, sub],
    )


def remove_overlay(page: Page) -> None:
    page.evaluate(
        """() => {
          document.getElementById('b15-demo-overlay')?.remove();
          document.getElementById('b15-demo-style')?.remove();
        }"""
    )


def click_if_visible(page: Page, selector: str, timeout_ms: int = 1200) -> bool:
    loc = page.locator(selector).first
    try:
        loc.wait_for(state="visible", timeout=timeout_ms)
        loc.click()
        return True
    except Exception:
        return False


def navigate_tab(page: Page, route: str, timeout_ms: int = 10000) -> None:
    """Navighează obligatoriu prin clic pe tabul din bara de sus și verifică URL-ul."""
    link = page.locator(f'nav a[href="{route}"]').first
    link.wait_for(state="visible", timeout=timeout_ms)
    link.click()
    page.wait_for_url(f"**{route}", timeout=timeout_ms)


def capture_readme_screenshots(ui_url: str, user_data_dir: Path) -> list[Path]:
    """Capturează ecrane curate ale interfeței reale pe date sintetice pentru README."""
    DEMO_DOCS.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir / "shots-desktop"),
            executable_path=chrome_path(),
            viewport=VIEWPORT,
            headless=True,
        )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(f"{ui_url}/montaj", wait_until="domcontentloaded")
            page.wait_for_function(READY_JS, timeout=25000)
            page.wait_for_timeout(450)

            desktop_routes = [
                ("01-montaj.png", "/montaj", False),
                ("02-detectare.png", "/detectare", False),
                ("03-subtitrari.png", "/subtitrari", False),
                ("04-livrare.png", "/livrare", False),
                ("06-cifre.png", "/cifre", False),
                ("05-perete.png", "/perete", True),
            ]
            for filename, route, use_wall_synth in desktop_routes:
                if route != "/montaj":
                    navigate_tab(page, route)
                    page.wait_for_function(READY_JS, timeout=25000)
                    page.wait_for_timeout(400)
                if use_wall_synth:
                    inject_synthetic_wall(page)
                    page.wait_for_timeout(300)
                out_path = DEMO_DOCS / filename
                page.screenshot(path=str(out_path), full_page=False)
                saved.append(out_path)
        finally:
            ctx.close()

        # Captură separată pentru /telefon la viewport mobil 390x844
        mobile_ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir / "shots-mobile"),
            executable_path=chrome_path(),
            viewport=PHONE_VIEWPORT,
            headless=True,
        )
        try:
            mpage = mobile_ctx.pages[0] if mobile_ctx.pages else mobile_ctx.new_page()
            mpage.goto(f"{ui_url}/telefon", wait_until="domcontentloaded")
            mpage.wait_for_function(READY_JS, timeout=25000)
            mpage.wait_for_timeout(450)
            phone_shot = DEMO_DOCS / "07-telefon.png"
            mpage.screenshot(path=str(phone_shot), full_page=False)
            saved.append(phone_shot)
        finally:
            mobile_ctx.close()

    return saved


def record_rehearsal_webm(ui_url: str, tmp_dir: Path) -> Path:
    """Înregistrează repetiția automată a interfeței reale (~98 s, <= 120 s) în WebM."""
    video_dir = tmp_dir / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(tmp_dir / "record-profile"),
            executable_path=chrome_path(),
            viewport=VIEWPORT,
            record_video_dir=str(video_dir),
            record_video_size=VIEWPORT,
            headless=True,
        )
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(f"{ui_url}/montaj", wait_until="domcontentloaded")
            page.wait_for_function(READY_JS, timeout=25000)
            page.wait_for_timeout(300)

            # 1. Card de deschidere (~4.5 s)
            show_card(
                page,
                "DEMO DE REZERVĂ · SIMULARE AUTOMATĂ",
                "Greffier — Regizor automat pentru concerte",
                "Repetiție automată a interfeței reale pe date sintetice, fără media reale și fără secrete.",
                "HACKSTAGE 2026 · Bloc B15 · Durată maximă 2 minute",
                hold_ms=4500,
            )
            hide_card(page)

            # 2. Montaj: surse sincronizate, Program 9:16, De ce așa, Cronologie (~22 s)
            show_caption(
                page,
                "1 / 7 · MONTAJ ÎN DIRECT",
                "Surse sincronizate, Program 9:16 și cronologie pe bătăi",
                "Camerele sunt aliniate automat cu decalaj și etichete de drepturi; fazele apar în timp real.",
            )
            page.wait_for_timeout(5500)

            # Schimbă cronologia pe modul „Clipul” dacă butonul e prezent
            click_if_visible(page, 'button:has-text("Clipul")')
            show_caption(
                page,
                "1 / 7 · MONTAJ EXPLICABIL",
                "Tabelul «De ce așa» și cronologia clipului",
                "Fiecare tăietură cade pe bătaie, cu motivul alegerii și marcajul «montat automat cu AI».",
            )
            page.wait_for_timeout(5000)

            # Clic pe un rând din De ce așa și tasta A (Aprobă)
            click_if_visible(page, '[data-testid="why-panel"] tbody tr')
            page.wait_for_timeout(2500)
            click_if_visible(page, '[data-testid="why-panel"] tbody tr >> nth=1')
            page.wait_for_timeout(2500)
            click_if_visible(page, 'button:has-text("Seara")')
            page.wait_for_timeout(3000)

            # 3. Detectare (~13 s)
            navigate_tab(page, "/detectare")
            page.wait_for_timeout(600)
            show_caption(
                page,
                "2 / 7 · DETECTARE",
                "Semnalele serii și jurnalul explicat",
                "Energia muzicii, zgomotul sălii, mișcarea și lumina explică de ce a fost aleasă fiecare fază.",
            )
            page.wait_for_timeout(11500)

            # 4. Subtitrări (~11 s)
            navigate_tab(page, "/subtitrari")
            page.wait_for_timeout(600)
            show_caption(
                page,
                "3 / 7 · SUBTITRĂRI ȘI STILURI",
                "Corectare pe loc și comparare între două stiluri",
                "Textele clipului pot fi ajustate rapid, fără să refaci tăieturile de montaj.",
            )
            page.wait_for_timeout(10000)

            # 5. Livrare (~11 s)
            navigate_tab(page, "/livrare")
            page.wait_for_timeout(600)
            show_caption(
                page,
                "4 / 7 · LIVRARE ȘI DREPTURI",
                "Kitul serii și protecția automată a drepturilor",
                "Materialul «doar previzualizare» blochează exportul; clipurile aprobate au textul de postare gata.",
            )
            page.wait_for_timeout(10000)

            # 6. Peretele de clipuri (~15 s)
            navigate_tab(page, "/perete")
            page.wait_for_timeout(500)
            inject_synthetic_wall(page)
            show_caption(
                page,
                "5 / 7 · PERETELE DE CLIPURI",
                "Dovada volumului automat — grilă 9:16 (date sintetice)",
                "Filtrare instant după stare și sortare după scor, pregătit pentru ecran complet pe proiector.",
            )
            page.wait_for_timeout(6000)
            click_if_visible(page, 'button:has-text("Aprobate")')
            page.wait_for_timeout(3500)
            click_if_visible(page, 'button:has-text("Toate")')
            page.wait_for_timeout(3500)

            # 7. Cifre și Setări (~12 s)
            navigate_tab(page, "/cifre")
            page.wait_for_timeout(500)
            show_caption(
                page,
                "6 / 7 · CIFRE (DATE SINTETICE)",
                "Indicatori din simulare și transparență pe datele lipsă",
                "Această simulare folosește date sintetice; aplicația semnalează explicit ce indicatori nu sunt măsurați.",
            )
            page.wait_for_timeout(6500)
            navigate_tab(page, "/setari")
            page.wait_for_timeout(500)
            show_caption(
                page,
                "6 / 7 · SETĂRI ȘI MOD LOCAL",
                "Profil editorial, plafon de cost și mod local (fără apeluri externe)",
                "În modul local, scorul și plafonul de cost se controlează aici; simularea rulează fără media reale și fără chei.",
            )
            page.wait_for_timeout(5500)

            # 8. Telefonul producătorului (~9 s)
            # Curăță localStorage ca să nu apară ecranul de cod scurt generat anterior pe /livrare
            page.evaluate("() => { try { localStorage.clear(); } catch {} }")
            page.goto(f"{ui_url}/telefon", wait_until="domcontentloaded")
            page.wait_for_url("**/telefon", timeout=10000)
            page.wait_for_function(READY_JS, timeout=25000)
            page.wait_for_timeout(500)
            show_caption(
                page,
                "7 / 7 · TELEFONUL PRODUCĂTORULUI",
                "Aprobă, Respinge și «Asta!» direct de lângă scenă",
                "Flux vertical în rețeaua locală, fără să stai legat de laptop.",
            )
            page.wait_for_timeout(8500)

            # 9. Card de încheiere (~4 s)
            show_card(
                page,
                "FINAL SIMULARE · FĂRĂ MEDIA REALE",
                "Greffier · HACKSTAGE 2026",
                "Demo de rezervă generat automat din interfața reală pe date sintetice.",
                "Reproducibil local cu web/e2e/record_demo_b15.py",
                hold_ms=4000,
            )
            video_path = page.video.path()
        finally:
            ctx.close()
    return Path(video_path)


def transcode_to_mp4(src_webm: Path, dst_mp4: Path) -> dict:
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_webm),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-movflags",
        "+faststart",
        "-an",
        str(dst_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_name,width,height",
            "-of",
            "json",
            str(dst_mp4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    info = json.loads(probe.stdout)
    duration = float(info["format"]["duration"])
    size_bytes = int(info["format"]["size"])
    stream = info["streams"][0]
    if duration > MAX_DURATION_S:
        raise RuntimeError(f"Video-ul depășește limita de {MAX_DURATION_S}s: {duration:.2f}s")
    return {
        "path": str(dst_mp4),
        "duration_s": round(duration, 2),
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "codec": stream["codec_name"],
        "width": stream["width"],
        "height": stream["height"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generează demo-ul de rezervă B15 și capturile README.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Calea fișierului MP4 de ieșire (în afara git).")
    parser.add_argument("--shots-only", action="store_true", help="Generează doar capturile PNG în docs/demo/.")
    args = parser.parse_args()

    out_resolved = args.out.expanduser().resolve()
    if ROOT in out_resolved.parents:
        print(f"EROARE: MP4-ul nu trebuie salvat în repo ({out_resolved}).", file=sys.stderr)
        return 2

    api_port = free_port()
    ui_port = free_port()
    api_env = {
        **os.environ,
        "GREFFIER_MODE": "example",
        "GREFFIER_NO_CALLS": "1",
        "GREFFIER_REPLAY_INTERVAL_S": "0.005",
    }
    ui_env = {
        **os.environ,
        "VITE_GREFFIER_URL": f"http://127.0.0.1:{api_port}",
    }

    api_proc = subprocess.Popen(
        [
            str(ROOT / ".venv" / "bin" / "python"),
            "-m",
            "uvicorn",
            "engine.server.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
        ],
        cwd=ROOT,
        env=api_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    vite_proc = subprocess.Popen(
        ["npx", "vite", "--port", str(ui_port), "--strictPort", "--host", "127.0.0.1"],
        cwd=WEB,
        env=ui_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_http(f"http://127.0.0.1:{api_port}/api/health")
        wait_http(f"http://127.0.0.1:{ui_port}/")
        ui_url = f"http://127.0.0.1:{ui_port}"

        with tempfile.TemporaryDirectory(prefix="greffier-b15-") as tmp:
            tmp_path = Path(tmp)
            shots = capture_readme_screenshots(ui_url, tmp_path)
            result: dict = {"screenshots": [str(s.relative_to(ROOT)) for s in shots]}

            if not args.shots_only:
                raw_webm = record_rehearsal_webm(ui_url, tmp_path)
                result["video"] = transcode_to_mp4(raw_webm, out_resolved)

            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
    finally:
        stop_process(vite_proc)
        stop_process(api_proc)


if __name__ == "__main__":
    raise SystemExit(main())
