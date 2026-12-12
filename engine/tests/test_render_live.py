"""Block A2 "Gata când", on a real archive (about 40 s; ./smoke runs it).

The source is generated: 1280x720 at 23.976 fps (like the cinestudy cameras)
whose luma steps by 4 on every frame, so each output frame tells which source
frame it shows. It is captured into a temporary evening at x100.
Exact to the frame means: output frame k (30 fps) shows a source frame whose
time is within one output frame (1/30 s) of S + k/30, and the clip has
exactly round(D * 30) frames.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from engine.capture.evening import Evening
from engine.capture.media import ffmpeg_bin, ffprobe_bin
from engine.queue import store
from engine.render import verify
from engine.render.clip import render_on_demand
from engine.tests import media_sources as ms
from engine.tests.test_capture_live import chrome_path, free_port, get, wait_http

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
SRC_FPS = 24000 / 1001
pytestmark = pytest.mark.slow


def ramp_source() -> Path:
    return ms._make("ramp-23976-40s.mp4", [
        "-f", "lavfi", "-i",
        "color=c=black:s=320x180:r=24000/1001:d=40,geq=lum='16+4*mod(N,50)':cb=128:cr=128,"
        "scale=1280:720",
        *ms.tone(40), *ms.H264[:-4], "-g", "48", "-pix_fmt", "yuv420p", *ms.AAC,
        "-shortest", "-movflags", "+faststart"])


def tinted_ramp() -> Path:
    """Like ramp_source, with a colour (cb 90, cr 170): every frame tells its source."""
    return ms._make("ramp-tint-23976-40s.mp4", [
        "-f", "lavfi", "-i",
        "color=c=black:s=320x180:r=24000/1001:d=40,geq=lum='16+4*mod(N,50)':cb=90:cr=170,"
        "scale=1280:720",
        *ms.tone(40), *ms.H264[:-4], "-g", "48", "-pix_fmt", "yuv420p", *ms.AAC,
        "-shortest", "-movflags", "+faststart"])


@pytest.fixture(scope="module")
def evening(tmp_path_factory):
    root = tmp_path_factory.mktemp("render") / "ev"
    preset = root.parent / "preset.json"
    preset.write_text(json.dumps({"name": "rampă", "sources": [
        {"id": "ramp", "name": "Rampă", "uri": str(ramp_source()), "angle": "wide",
         "rights": "organizer_preview", "start_position_s": 5},
        # A8: a second source, tinted, for the edit of two sources (test_render_edit)
        {"id": "tint", "name": "Rampă colorată", "uri": str(tinted_ramp()), "angle": "closeup",
         "rights": "organizer_preview", "start_position_s": 10}]}))
    ev = Evening(root)
    # the small copy is not under test here; the hardware encoder makes it 5x faster
    old = os.environ.get("GREFFIER_PROXY_ENCODER")
    os.environ["GREFFIER_PROXY_ENCODER"] = "h264_videotoolbox"
    try:
        ev.start(preset, speed=100)
    finally:
        if old is None:
            os.environ.pop("GREFFIER_PROXY_ENCODER")
        else:
            os.environ["GREFFIER_PROXY_ENCODER"] = old
    ev.watch(interval_s=0.2)
    yield ev
    ev.close()


def center_luma(path: Path) -> np.ndarray:
    raw = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vf",
         "crop=64:64:(iw-64)/2:(ih-64)/2,extractplanes=y,scale=1:1:flags=area",
         "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.uint8).astype(float)


def first_video_pts(path: Path) -> float:
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v:0",
                          "-show_entries", "frame=pts_time", "-read_intervals", "%+#1",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(out.stdout.split()[0])


def test_clip_20s_exact_to_the_frame_and_fast(evening):
    src = evening.sources()[0]
    start_t, end_t = 7.3, 27.3  # not on a frame or a segment boundary
    clip = render_on_demand(evening.conn, evening.root, src, start_t, end_t)
    path = evening.root / "clips" / clip.id / "final.mp4"
    assert clip.status == "ready" and (evening.root / "clips" / clip.id / "poster.jpg").is_file()
    # A10 (review 19:00): the clip keeps the source's 24000/1001, no 24 -> 30 conversion
    assert abs(clip.fps - SRC_FPS) < 1e-5
    assert verify.check_clip(path, 20.0, 1080, 1920, SRC_FPS) == []
    # which source frame does every output frame show?
    t0 = first_video_pts(ramp_source())  # archive pts = source pts (-copyts)
    luma = center_luma(path)
    assert len(luma) == round(20.0 * SRC_FPS)
    s_src = start_t - src.offset_s
    errors = []
    for k, v in enumerate(luma):
        want = s_src + k / SRC_FPS
        n_near = round((want - t0) * SRC_FPS)
        cands = [n for n in range(n_near - 3, n_near + 4) if abs(16 + 4 * (n % 50) - v) <= 2]
        assert cands, f"frame {k}: luma {v} matches no source frame near {n_near}"
        n = min(cands, key=lambda n: abs(n - n_near))
        errors.append(abs(t0 + n / SRC_FPS - want))
    worst = max(errors)
    print(f"\nA2: 20 s randat în {clip.timings_s['total']:.2f} s "
          f"(tăiere+encodare {clip.timings_s['cut']:.2f} s); eroare maximă cadru "
          f"{worst * 1000:.1f} ms")
    assert worst <= 1 / SRC_FPS + 1e-6
    assert clip.timings_s["total"] <= 12.0


def test_interrupted_render_leaves_nothing(evening):
    """SIGTERM: the worker cleans up after itself. SIGKILL is the server's job
    (test_server_cleans_up_after_killed_worker)."""
    env = {**os.environ, "GREFFIER_DATA": str(evening.root)}
    before = store.clip_versions(evening.conn)
    cid = store.next_clip_id(evening.conn)
    p = subprocess.Popen([PY, "-m", "engine.render", "clip", "--source", "ramp",
                          "--start", "5", "--end", "33", "--id", cid], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmp = evening.root / "clips" / f".tmp-{cid}"
    out = tmp / "final.mp4"
    t0 = time.monotonic()
    while not (out.exists() and out.stat().st_size > 0):
        assert time.monotonic() - t0 < 20 and p.poll() is None, "render never got going"
        time.sleep(0.02)
    time.sleep(0.3)  # half-way: a 28 s clip takes ~3 s
    assert p.poll() is None, "render finished before it could be interrupted"
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=10)
    assert not tmp.exists(), "SIGTERM: temporary folder left"
    assert not (evening.root / "clips" / cid).exists()
    assert store.clip_versions(evening.conn) == before, "SIGTERM: queue changed"
    left = subprocess.run(["pgrep", "-f", str(evening.root / "sources")],
                          capture_output=True, text=True).stdout.split()
    assert not left, f"ffmpeg left running: {left}"


def test_server_cleans_up_after_killed_worker(evening):
    """Review A2, no. 1: the worker is SIGKILLed mid-render. Nobody calls the
    sweep by hand: the server notices the dead worker, stops its ffmpeg and
    removes the temporary folder; the queue does not change."""
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "GREFFIER_DATA": str(evening.root), "GREFFIER_MODE": "live"}
    srv = subprocess.Popen([PY, "-m", "uvicorn", "engine.server.app:app", "--host",
                            "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_http(f"{base}/api/health")
        before = store.clip_versions(evening.conn)
        req = urllib.request.Request(f"{base}/api/clips", method="POST",
                                     data=json.dumps({"source_id": "ramp", "start_t": 5,
                                                      "end_t": 33}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            job = json.loads(r.read())
        tmp = evening.root / "clips" / f".tmp-{job['clip_id']}"
        t0 = time.monotonic()
        while not ((tmp / "final.mp4").exists() and (tmp / "final.mp4").stat().st_size > 0):
            assert time.monotonic() - t0 < 20, "render never got going"
            time.sleep(0.02)
        render = {p["name"]: p for p in get(f"{base}/api/processes")}["render"]
        assert render["state"] == "running" and render["pid"]
        os.kill(render["pid"], signal.SIGKILL)
        t0 = time.monotonic()
        while tmp.exists():
            assert time.monotonic() - t0 < 5, "the server did not clean up after the worker"
            time.sleep(0.1)
        time.sleep(0.3)
        left = subprocess.run(["pgrep", "-f", str(evening.root / "sources")],
                              capture_output=True, text=True).stdout.split()
        assert not left, f"ffmpeg left running: {left}"
        assert store.clip_versions(evening.conn) == before
        render = {p["name"]: p for p in get(f"{base}/api/processes")}["render"]
        assert render["state"] == "idle"
    finally:
        srv.terminate()
        srv.wait(timeout=10)


def test_black_first_second_is_refused(tmp_path):
    clip = tmp_path / "black.mp4"
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=1080x1920:r=30:d=2", *ms.tone(2), "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(clip)], check=True, timeout=60)
    problems = verify.check_clip(clip, 2.0, 1080, 1920, 30)
    assert "prima secundă e neagră" in problems
    assert verify.check_clip(clip, 2.0, 1080, 1920, 30, check_first_second=False) == []
    assert any("cadre" in p for p in verify.check_clip(clip, 3.0, 1080, 1920, 30))


def test_server_clip_on_demand_plays_in_chrome(evening):
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "GREFFIER_DATA": str(evening.root), "GREFFIER_MODE": "live"}
    srv = subprocess.Popen([PY, "-m", "uvicorn", "engine.server.app:app", "--host",
                            "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_http(f"{base}/api/health")
        events: list[dict] = []
        stop = threading.Event()

        def listen():
            from websockets.sync.client import connect
            with connect(f"ws://127.0.0.1:{port}/ws") as ws:
                while not stop.is_set():
                    try:
                        events.append(json.loads(ws.recv(timeout=0.5)))
                    except TimeoutError:
                        pass

        listener = threading.Thread(target=listen, daemon=True)
        listener.start()
        time.sleep(0.5)
        req = urllib.request.Request(f"{base}/api/clips", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 202
            job = json.loads(r.read())
        assert job["end_t"] - job["start_t"] == pytest.approx(20.0)
        t0 = time.monotonic()
        while True:
            clips = {x["id"]: x for x in get(f"{base}/api/clips")}
            if job["clip_id"] in clips:
                break
            assert time.monotonic() - t0 < 30, "clip never reached the queue"
            time.sleep(0.2)
        clip = clips[job["clip_id"]]
        assert clip["status"] == "ready" and clip["duration_s"] == pytest.approx(20.0)
        t0 = time.monotonic()  # the socket polls every 0.5 s
        while not any(e["type"] == "clip.created" for e in events):
            assert time.monotonic() - t0 < 3, "no clip.created on the socket"
            time.sleep(0.1)
        req = urllib.request.Request(f"{base}/api/clips/{clip['id']}/approve", method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            assert json.loads(r.read())["status"] == "approved"
        time.sleep(1.2)
        stop.set()
        listener.join(timeout=3)
        kinds = [(e["type"], e["data"].get("id"), e["data"].get("status")) for e in events]
        assert ("clip.created", clip["id"], "ready") in kinds, [k for k in kinds if k[0] != "clock"]
        assert ("clip.updated", clip["id"], "approved") in kinds, kinds
        assert any(e["type"] == "process.updated" and e["data"]["name"] == "render"
                   for e in events)

        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome_path())
            page = browser.new_page()
            page.goto(f"{base}/api/health")
            page.set_content(f'<video id="v" muted autoplay playsinline '
                             f'src="{base}{clip["files"]["final"]}"></video>')
            page.wait_for_function("document.getElementById('v').currentTime > 0.5",
                                   timeout=15000)
            t1 = page.evaluate("document.getElementById('v').currentTime")
            time.sleep(2)
            t2 = page.evaluate("document.getElementById('v').currentTime")
            dims = page.evaluate("[document.getElementById('v').videoWidth, "
                                 "document.getElementById('v').videoHeight]")
            browser.close()
        print(f"\nA2: Chrome redă clipul {t1:.2f} -> {t2:.2f} s, {dims[0]}x{dims[1]}")
        assert t2 > t1 + 1.0 and dims == [1080, 1920]
    finally:
        srv.terminate()
        srv.wait(timeout=10)

# ---------------------------------------------------------------- A8: an edit of two sources
# (in this module, on the same captured evening, so ./smoke captures once)

from engine.core import contract as c  # noqa: E402
from engine.render import edit as re_  # noqa: E402
from engine.tests.test_render_edit import cut  # noqa: E402

FPS = 30
CHROMA = {"gray": (128, 128), "tint": (90, 170)}


def center_yuv(path: Path) -> np.ndarray:
    from engine.capture.media import ffmpeg_bin
    raw = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vf",
         "crop=64:64:(iw-64)/2:(ih-64)/2,scale=1:1:flags=area,format=yuv444p",
         "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.uint8).astype(float).reshape(-1, 3)


@pytest.mark.slow
def test_an_edit_of_two_sources_is_exact_to_the_frame_and_fast(evening):
    """Card A8 "Gata când": the clip lasts the sum of its cuts (one frame), every
    cut starts on the frame of its boundary (one frame) and shows the right source
    at the right time (one output frame), a borrowed cut too; 20 s render in
    at most 20 s; both files pass the check, the sound has no holes."""
    from engine.core.fixtures import load_profiles
    from engine.render import verify
    ev = evening
    srcs = {s.id: s for s in ev.sources()}
    b = [8.0, 11.37, 15.012, 18.5, 23.7, 28.0]
    who = ["ramp", "tint", "ramp", "tint", "ramp"]
    cuts = [cut(s, x, y, offset_s=srcs[s].offset_s) for s, x, y in zip(who, b, b[1:])]
    cuts[2] = cuts[2].model_copy(update={"borrowed": True, "picture_start_t": 2.3})
    ed = c.Edit(id="edit-0001", moment_id="moment-0001", profile_id="label", clip_start_t=b[0],
                clip_end_t=b[-1], audio_source_id="ramp", cuts=cuts)
    moment = {"peak_t": 16.0, "end_t": 27.0, "score_total": 80.0, "confidence": 0.9,
              "top_text": "Sus", "post_text": "Montat automat cu AI."}
    label = {p.id: p for p in load_profiles()}["label"]
    clip = re_.render_edit(ev.conn, ev.root, ed, moment, ev.sources(), label, now_t=lambda: 40.0)
    folder = ev.root / "clips" / clip.id
    assert clip.status == "ready" and clip.edit_id == ed.id and clip.files.clean
    assert (folder / "clean.mp4").is_file() and (folder / "poster.jpg").is_file()
    assert clip.timings_s["latency"] == 13.0
    final = folder / "final.mp4"
    # A10 (review 19:00): the clip keeps its sources' 24000/1001
    rate = re_.edit_rate(ed, srcs)
    FPS = float(rate)
    assert abs(clip.fps - SRC_FPS) < 1e-5 and abs(FPS - SRC_FPS) < 1e-9
    ks = re_.frame_bounds(ed, rate)
    assert verify.check_clip(final, ks[-1] / FPS, 1080, 1920, FPS, check_sound_gaps=True) == []
    yuv = center_yuv(final)
    assert len(yuv) == ks[-1] == round(20.0 * SRC_FPS)  # the sum of the cuts, exactly
    shown: list[tuple[int, int]] = []
    t0 = {s: first_video_pts(Path(srcs[s].uri)) for s in srcs}
    errors, switches = [], []
    for k, (y, u, v) in enumerate(yuv):
        i = int(np.searchsorted(ks, k, side="right") - 1)
        x = cuts[i]
        show = b[0] + ks[i] / FPS
        pic = (x.picture_start_t if x.picture_start_t is not None else x.start_t) + (show - x.start_t)
        want = pic + (k - ks[i]) / FPS - x.offset_s
        tint = min(CHROMA, key=lambda n: abs(CHROMA[n][0] - u) + abs(CHROMA[n][1] - v))
        assert tint == ("gray" if x.source_id == "ramp" else "tint"), (k, i, u, v)
        n_near = round((want - t0[x.source_id]) * SRC_FPS)
        cands = [n for n in range(n_near - 3, n_near + 4) if abs(16 + 4 * (n % 50) - y) <= 2]
        assert cands, f"frame {k}: luma {y} matches no frame near {n_near}"
        n = min(cands, key=lambda n: abs(n - n_near))
        errors.append(abs(t0[x.source_id] + n / SRC_FPS - want))
        shown.append((i, n))
        if k and i != int(np.searchsorted(ks, k - 1, side="right") - 1):
            switches.append(k)
    assert switches == ks[1:-1]
    worst_cut = max(abs(k / FPS - (t - b[0])) for k, t in zip(ks, b))
    print(f"\nA8: 20 s randat în {clip.timings_s['total']:.2f} s (tăiere+encodare două fișiere "
          f"{clip.timings_s['cut']:.2f} s); tăieturi la cel mult {worst_cut * 1000:.1f} ms de montaj; "
          f"eroare maximă cadru {max(errors) * 1000:.1f} ms")
    assert worst_cut <= 1 / FPS and max(errors) <= 1 / FPS + 1e-6
    # no frame repeated by a rate conversion (at 30 fps every fifth was: 20 %)
    repeated = sum(1 for a, b2 in zip(shown, shown[1:]) if a == b2)
    print(f"A10: cadre repetate {repeated} din {len(shown)} ({100 * repeated / len(shown):.1f} %)")
    assert repeated / len(shown) < 0.02
    assert clip.timings_s["total"] <= 20.0


@pytest.mark.slow
def test_the_render_process_takes_an_edit_to_the_queue_and_waits_for_the_slot(evening):
    """Card A8, step 4: the render process renders an edited moment's edit, after
    a clip on demand frees the single slot."""
    from engine.core import db
    from engine.queue import store
    from engine.render.live import Renderer
    ev = evening
    srcs = {s.id: s for s in ev.sources()}
    ed = c.Edit(id="edit-0009", moment_id="moment-0009", profile_id="label", clip_start_t=2.0,
                clip_end_t=14.0, audio_source_id="ramp",
                cuts=[cut("ramp", 2.0, 7.0, offset_s=srcs["ramp"].offset_s),
                      cut("tint", 7.0, 14.0, offset_s=srcs["tint"].offset_s)])
    m = {"id": "moment-0009", "status": "edited", "score_total": 55.0, "confidence": 0.9,
         "start_t": 2.0, "peak_t": 6.0, "end_t": 12.0, "top_text": "", "post_text": "Montat automat cu AI."}
    with db.write(ev.conn):
        ev.conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?)",
                        (m["id"], 99, 99, json.dumps(m)))
        ev.conn.execute("INSERT INTO edits(id, moment_id, created_seq, data) VALUES (?,?,?,?)",
                        (ed.id, m["id"], 99, ed.model_dump_json()))
    r = Renderer(ev)
    busy = subprocess.Popen(["sleep", "30"])  # a clip on demand holds the slot
    try:
        assert store.claim_render(ev.conn, "clip-9999", busy.pid) is None
        assert r.step() is None and not [x for x in store.list_clips(ev.conn) if x.edit_id == ed.id]
    finally:
        busy.kill()
        busy.wait()
    t = time.monotonic()
    clip = r.step()
    assert clip is not None and clip.edit_id == ed.id and clip.status == "review"
    assert time.monotonic() - t < 20 and r.step() is None  # nothing else to do
    lines = [json.loads(x[0])["text"] for x in ev.conn.execute("SELECT data FROM journal")]
    assert any(x.startswith("Clipul fazei moment-0009 e în coadă (de văzut)") for x in lines), lines
