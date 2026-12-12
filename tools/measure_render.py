"""Card A8 "Gata când", in one command: an evening through the live processes
(capture, sync, shots, sound, brain, render, server), then every clip the
render process put in the queue, measured against its edit and the footage.

    .venv/bin/python -m tools.measure_render [--preset P.json] [--hall A:B]
        [--marker T ...] [--profile label|ugc] [--speed 4] [--json out.json]

Without --preset the evening is the probe of presets/smoke-c1.json (as
tools/measure_moments). With --preset any preset (several sources, a mix).

Per clip:
- duration: the file's frames against the sum of the cuts (frame boundaries
  rounded from the clip start), tolerance one frame;
- cuts: the frame of every cut boundary against the edit's time; and the
  picture of each cut matched against the source file around the expected
  frame (clean.mp4, gray 36 x 64, shift -3..+3 source frames; 0 = the picture
  is where the edit says);
- sound to picture: the clip's sound over each cut against the cut source's own
  sound at the source time its picture came from (the cameras' sound is in sync
  with their picture in the file), cross-correlated; plus the nearest-frame
  error of the 24 -> 30 conversion, computed from the frame times. The card
  asks < 40 ms in close shots;
- holes in the sound (verify.sound_gaps), render time, latency from the
  moment's end to the queue (show clock).
Exit status 1 if a measured line fails.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]

# never a paid call from a measurement (review A6, no. 1)
from engine.core.db import evening_path
from engine.moments.editor import force_offline  # noqa: E402

force_offline()

DATA = ROOT / "data" / "measure-render"
FPS = 30
AV_LIMIT_MS = 40.0
LATENCY_LIMIT_S = 90.0
RENDER_LIMIT_S = 20.0  # for 20 s of clip
GW, GH = 36, 64


def get(port: int, path: str):
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- reading media


def _ffmpeg() -> str:
    from engine.capture.media import ffmpeg_bin
    return ffmpeg_bin()


def gray_frames(path: Path, vf_pre: str = "", seek: float | None = None, count: int | None = None
                ) -> np.ndarray:
    args = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin"]
    if seek is not None:
        args += ["-ss", f"{max(seek, 0):.6f}"]
    args += ["-i", str(path)]
    if count is not None:
        args += ["-frames:v", str(count)]
    vf = (vf_pre + "," if vf_pre else "") + f"scale={GW}:{GH}:flags=area,format=gray"
    raw = subprocess.run(args + ["-vf", vf, "-f", "rawvideo", "-"], capture_output=True,
                         check=True, timeout=120).stdout
    a = np.frombuffer(raw, dtype=np.uint8).astype(float)
    return a[: a.size // (GW * GH) * GW * GH].reshape(-1, GH, GW)


def sound(path: Path, start: float, length: float, rate: int = 16000) -> np.ndarray:
    raw = subprocess.run(
        [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{max(start, 0):.6f}",
         "-i", str(path), "-t", f"{length:.6f}", "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
        capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(float)


def lag_ms(ref: np.ndarray, x: np.ndarray, rate: int = 16000, max_ms: float = 120.0) -> tuple[float, float]:
    """How much later `x` is than `ref` (ms), and the peak's sharpness (peak / median)."""
    n = min(len(ref), len(x))
    if n < rate // 2:
        return float("nan"), 0.0
    a, b = ref[:n] - ref[:n].mean(), x[:n] - x[:n].mean()
    m = int(max_ms * rate / 1000)
    size = 1 << int(np.ceil(np.log2(2 * n)))
    fa, fb = np.fft.rfft(a, size), np.fft.rfft(b, size)
    cc = np.fft.irfft(fb * np.conj(fa) / (np.abs(fb * np.conj(fa)) + 1e-12), size)
    cc = np.r_[cc[-m:], cc[: m + 1]]
    i = int(np.argmax(cc))
    frac = 0.0
    if 0 < i < len(cc) - 1:
        y0, y1, y2 = cc[i - 1], cc[i], cc[i + 1]
        den = y0 - 2 * y1 + y2
        frac = 0.5 * (y0 - y2) / den if den else 0.0
    sharp = float(cc[i] / (np.median(np.abs(cc)) + 1e-12))
    return (i - m + frac) * 1000 / rate, sharp


def first_pts(path: Path) -> float:
    from engine.capture.media import ffprobe_bin
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "frame=pts_time", "-read_intervals", "%+#1", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, timeout=30)
    return float(out.stdout.split()[0])


def video_fps(path: Path) -> float:
    from engine.capture.media import ffprobe_bin
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=avg_frame_rate", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, timeout=30).stdout.strip()
    a, _, b = out.partition("/")
    return float(a) / float(b or 1)


# ---------------------------------------------------------------- one clip


def measure_clip(clip: dict, edit, sources: dict, folder: Path) -> tuple[list[str], list[str], dict]:
    from engine.render.edit import crop_box, frame_bounds
    from engine.render.verify import sound_gaps
    lines, bad = [], []
    FPS = float(clip.get("fps") or 30)  # A10: the clip keeps its sources' rate
    ks = frame_bounds(edit, FPS)
    clean = folder / "clean.mp4"
    final = folder / "final.mp4"
    frames = gray_frames(clean)
    t0 = edit.clip_start_t
    want_frames = ks[-1]
    if abs(len(frames) - want_frames) > 1:
        bad.append(f"{clip['id']}: {len(frames)} cadre, suma cadrelor montajului e {want_frames}")
    cut_err = max(abs(k / FPS - (x.start_t - t0)) for k, x in zip(ks, edit.cuts))
    rows, worst_av, close_av = [], 0.0, []
    clip_sound = sound(clean, 0.0, len(frames) / FPS + 1)
    for i, x in enumerate(edit.cuts):
        src = sources[x.source_id]
        path = Path(src["uri"])
        n_frames = ks[i + 1] - ks[i]
        show = t0 + ks[i] / FPS
        pic = (x.picture_start_t if x.picture_start_t is not None else x.start_t) + (show - x.start_t)
        # the source (file) time of the cut's first output frame: the render accounts for
        # the archive's muxer shift itself (engine/render/shift.py)
        s0 = pic - x.offset_s
        fps, p0 = video_fps(path), first_pts(path)
        # the picture: output frames 1..8 of the cut against source frames near the expected ones
        ks_in = list(range(ks[i] + 1, ks[i] + min(n_frames, 9)))
        exp = [round((s0 + (k - ks[i]) / FPS - p0) * fps) for k in ks_in]
        shift, decided = None, False
        if ks_in:
            box = crop_box(x.crop[0] if x.crop else None, src.get("width"), src.get("height"))
            crop = f"crop={box[0]}:{box[1]}:{box[2]}:{box[3]}" if box else "crop=trunc(ih*9/16/2)*2:ih"
            lo = min(exp) - 3
            near = gray_frames(path, crop, seek=p0 + (lo - 0.25) / fps, count=max(exp) - lo + 4)
            out = frames[ks_in[0]:ks_in[-1] + 1]
            sad = {}
            for d in range(-3, 4):
                idx = [e + d - lo for e in exp]
                if min(idx) >= 0 and max(idx) < len(near):
                    sad[d] = float(np.mean(np.abs(out - near[idx])))
            if sad:
                order = sorted(sad, key=sad.get)
                shift = order[0]
                decided = len(order) > 1 and sad[order[1]] - sad[order[0]] > 0.3
        # the sound: the clip over this cut against the cut source's own sound
        a_len = n_frames / FPS
        lag, sharp = float("nan"), 0.0
        if a_len >= 1.0 and src.get("has_audio"):
            mine = clip_sound[int(ks[i] / FPS * 16000): int(ks[i + 1] / FPS * 16000)]
            theirs = sound(path, s0, a_len)
            lag, sharp = lag_ms(theirs, mine)
        quant = max(abs((p0 + e / fps) - (s0 + (k - ks[i]) / FPS)) for k, e in zip(ks_in, exp)) \
            if ks_in else 0.0
        av = (abs(lag) if np.isfinite(lag) else 0.0) + quant * 1000 + \
            (abs(shift) * 1000 / fps if (shift and decided) else 0.0)
        angle = getattr(x.angle, "value", x.angle)
        if np.isfinite(lag) and sharp >= 8:
            worst_av = max(worst_av, av)
            if angle == "closeup":
                close_av.append(av)
                if av >= AV_LIMIT_MS:
                    bad.append(f"{clip['id']} cadrul {i + 1} (prim-plan): sunetul la {av:.1f} ms de imagine")
        if shift not in (0, None) and decided:
            bad.append(f"{clip['id']} cadrul {i + 1}: imaginea e mutată cu {shift} cadre ale sursei")
        rows.append(f"  {i + 1}. {x.source_id:8s} {angle:8s} {x.start_t:8.3f}–{x.end_t:8.3f} s, "
                    f"{n_frames:3d} cadre; imaginea: {'—' if shift is None else f'{shift:+d}'} cadre"
                    f"{'' if decided else ' (nedecis: imagine statică)'}; sunetul față de imagine "
                    + (f"{lag:+.1f} ms (vârf {sharp:.0f})" if np.isfinite(lag) else "—")
                    + f"; rotunjirea 24→30 {quant * 1000:.1f} ms")
    gaps = sound_gaps(final)
    if gaps:
        bad.append(f"{clip['id']}: sunetul are goluri {gaps[:3]}")
    if cut_err > 1 / FPS:
        bad.append(f"{clip['id']}: o tăietură e la {cut_err * 1000:.1f} ms de montaj")
    t = clip["timings_s"]
    per20 = t["total"] * 20.0 / clip["duration_s"]
    lat = t.get("latency")
    if per20 > RENDER_LIMIT_S:
        bad.append(f"{clip['id']}: {t['total']} s de randare pentru {clip['duration_s']} s")
    if lat is not None and lat > LATENCY_LIMIT_S:
        bad.append(f"{clip['id']}: în coadă la {lat} s după sfârșitul fazei")
    lines.append(f"{clip['id']} ({clip['status']}) din {edit.id}/{edit.moment_id}: {clip['duration_s']} s, "
                 f"{len(edit.cuts)} cadre, {len(frames)} cadre în fișier (suma: {want_frames}); "
                 f"tăieturi la cel mult {cut_err * 1000:.1f} ms de montaj; randat în {t['total']} s "
                 f"({per20:.1f} s la 20 s); latența {lat} s (ceasul serii); goluri de sunet: {len(gaps)}; "
                 f"sunet–imagine cel mult {worst_av:.1f} ms"
                 + (f" (prim-planuri: {max(close_av):.1f} ms)" if close_av else ""))
    lines += rows
    return lines, bad, {"clip": clip["id"], "cut_err_ms": cut_err * 1000, "render_s": t["total"],
                        "per20_s": per20, "latency_s": lat, "av_ms": worst_av,
                        "closeup_av_ms": max(close_av) if close_av else None, "gaps": len(gaps)}


# ---------------------------------------------------------------- the evening


def main(argv=None) -> int:
    from engine.capture.evening import resolve_uri
    from engine.core import contract as c
    from tools.measure_moments import press
    from tools.smoke_c1 import PRESET, probe_path
    from tools.smoke_server import free_port
    ap = argparse.ArgumentParser(prog="python -m tools.measure_render")
    ap.add_argument("--preset")
    ap.add_argument("--hall")
    ap.add_argument("--marker", type=float, action="append", default=[])
    ap.add_argument("--profile", choices=("label", "ugc"))
    ap.add_argument("--speed", type=float, default=4)
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--json")
    ap.add_argument("--calls", "--vision", dest="vision", action="store_true",
                    help="AW: paid requests for this run: Claude looks at the cameras (one per "
                         "moment) and judges every automatic clip (one or two per clip); the "
                         "Redactor stays on recorded answers. Typed on the command line only.")
    ap.add_argument("--again", action="store_true",
                    help="measure the clips of the last evening in --data again, without a new one")
    a = ap.parse_args(argv)
    data = Path(a.data)
    if a.vision:  # typed for this run: vision and judge (engine/core/claude.py); D8 "da" for it
        from engine.core import claude
        os.environ[claude.OPT_IN_ENV] = "1"
        os.environ["GREFFIER_D8"] = "da"
    if a.preset:
        preset = json.loads(Path(a.preset).read_text(encoding="utf-8"))
        preset["name"] = "măsurare A8 " + preset.get("name", Path(a.preset).stem)
    else:
        spec = json.loads(PRESET.read_text(encoding="utf-8"))
        video = probe_path(spec)
        preset = {"name": f"măsurare A8 {video.stem}", "sources": [
            {"id": "proba", "name": "Proba", "uri": str(video),
             "angle": spec["probe"].get("angle", "broadcast"),
             "rights": spec["probe"].get("rights", "written_consent"),
             "start_position_s": 0, "sync_reference": True}]}
    preset["speed"] = a.speed
    if a.hall:
        preset["constructed"] = {"hall": [float(v) for v in a.hall.split(":")]}
        preset["name"] += f" sala {a.hall}"
    if a.profile:
        preset["profile"] = a.profile
        preset["name"] += f" {a.profile}"
    data.parent.mkdir(parents=True, exist_ok=True)
    pf = data.parent / f"{data.name}.preset.json"
    pf.write_text(json.dumps(preset, ensure_ascii=False))
    env = {**os.environ, "GREFFIER_DATA": str(data), "GREFFIER_SYNC": "1", "GREFFIER_SHOTS": "1",
           "GREFFIER_AUDIO": "1", "GREFFIER_BRAIN": "1", "GREFFIER_RENDER": "1"}
    py = str(ROOT / ".venv" / "bin" / "python")
    t_start = time.monotonic()
    if a.again:
        cap = subprocess.Popen(["true"])
    else:
        subprocess.run([py, "-m", "engine.capture", "stop"], cwd=ROOT, env=env, capture_output=True,
                       timeout=30)
        cap = subprocess.Popen([py, "-m", "engine.capture", "start", str(pf)], cwd=ROOT, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    port = free_port()
    server = None
    try:
        while not evening_path(data).exists():
            time.sleep(0.2)
        time.sleep(0.5)
        server = subprocess.Popen([str(ROOT / "run")], cwd=ROOT,
                                  env={**env, "GREFFIER_MODE": "live", "GREFFIER_PORT": str(port)},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                get(port, "/api/health")
                break
            except OSError:
                time.sleep(0.2)
        presses = []
        for t in sorted(a.marker):
            while get(port, "/api/clock")["now_t"] < t + 0.5:
                if cap.poll() not in (None, 0):
                    raise SystemExit(f"seara nu a pornit: {cap.stderr.read().decode()[-400:]}")
                time.sleep(0.1)
            presses.append(press(port, t))
        cap.wait(timeout=900)
        for _ in range(600):  # the brain, then the render process, end after the analysis
            procs = {p["name"]: p for p in get(port, "/api/processes")}
            edits = get(port, "/api/edits")
            clips = [x for x in get(port, "/api/clips") if x.get("edit_id")]
            busy = procs["analysis"]["state"] == "running" or procs["brain"]["state"] == "running"
            # AW: a redone edit replaces the first; one clip per moment
            if not busy and len({x["moment_id"] for x in clips}) >= len({e["moment_id"] for e in edits}):
                break
            time.sleep(0.5)
        sources = {s["id"]: s for s in get(port, "/api/sources")}
        for s in sources.values():
            s["uri"] = resolve_uri(s["uri"])
        edits = {e["id"]: c.Edit.model_validate(e) for e in get(port, "/api/edits")}
        moments = {m["id"]: m for m in get(port, "/api/moments")}
        clips = [x for x in get(port, "/api/clips") if x.get("edit_id")]
        lines = [f"Seara: {preset['name']}, x{a.speed:g}, {time.monotonic() - t_start:.0f} s; "
                 f"faze gata/montate: {sum(1 for m in moments.values() if m['status'] in ('ready', 'edited'))}, "
                 f"montaje: {len(edits)}, clipuri automate: {len(clips)}"]
        bad, figures = [], []
        if not clips:
            bad.append("niciun clip automat în coadă")
        for e in edits.values():
            if e.id + "-r" in edits or any(x["moment_id"] == e.moment_id for x in clips):
                continue  # AW: replaced by its redo, or the moment has its clip
            if not [x for x in clips if x["edit_id"] == e.id]:
                bad.append(f"{e.id} ({e.moment_id}) nu are clip")
        for clip in clips:
            ln, bd, fig = measure_clip(clip, edits[clip["edit_id"]], sources, data / "clips" / clip["id"])
            m = moments.get(clip["moment_id"], {})
            ln[0] += f"; faza {m.get('origin')} {m.get('kind')} scor {m.get('score_total')}"
            lines += ln
            bad += bd
            figures.append(fig)
        print("\n".join(lines))
        if a.json:
            Path(a.json).write_text(json.dumps({"figures": figures, "failures": bad,
                                                "edits": [e.model_dump(mode="json") for e in edits.values()],
                                                "clips": clips}, ensure_ascii=False, indent=1))
        if bad:
            print("NU trece fișa A8: " + "; ".join(bad))
            return 1
        print("fișa A8: liniile măsurate aici trec")
        return 0
    finally:
        if cap.poll() is None:
            subprocess.run([py, "-m", "engine.capture", "stop"], cwd=ROOT, env=env,
                           capture_output=True, timeout=30)
        if server is not None:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    sys.exit(main())
