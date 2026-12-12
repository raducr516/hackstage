"""The C1 checks of the short test (plan 7.4, card A3 step 7).

One evening at x4 with three sources: the 3-minute probe (the sync reference)
and the 30 s two-source extract cut from it, one copy shifted by +1.37 s and
re-encoded at another bit rate. Through the live server it checks that the
sources are indexed without holes, that the offsets are found with the
contract's sign, and that a clip on demand passes the check and is queued.
A4: the probe's shots (closed, with angles and thumbnails), its video signals
and `scene` journal lines; against the truth file, when there is one.
A6 (C2): at least one moment in every window a person noted (`moments` in the
truth file); while the truth has none, A8U: the plain probe, nothing
constructed, must give between 1 and 3 moments without a press (from the
music: the probe has no audience), and each must become a clip by itself.
An "Asta!" is pressed through POST /api/markers and must give a marker moment
within 10 s.

A8U, a busy laptop: the stable copy runs at the table on the machine where the
agents work, so every wait is on a condition that means "the result is there
and right" (sources locked within tolerance, analysis over, clip verified),
with generous time limits (WAIT x the usual), never on counts or durations
that assume spare CPU. The clip latency limit of the plan (90 s on the show
clock) is reported; only past LATENCY_FAIL_S does the short test fail.

The probe is named in one place, `presets/smoke-c1.json` ("probe"), or by
GREFFIER_PROBE. While the real probe (B0) is missing, a stand-in edited
broadcast is made from the cut list the preset names (tools/make_edited_probe). The extract is made again whenever the probe
changes. Footage lives in ~/hackstage-date/ (GREFFIER_MEDIA); the evening in
data/smoke-c1/.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# never a paid call from the short test or a measurement, whatever the shell
# carries (review A6, no. 1): recorded answers, for this process and its children
from engine.core.db import evening_path
from engine.moments.editor import force_offline  # noqa: E402

force_offline()
PRESET = ROOT / "presets" / "smoke-c1.json"
DATA = ROOT / "data" / "smoke-c1"
TOLERANCE_S = 0.040  # plan 6.5: sync error at most 40 ms
WAIT = float(os.environ.get("GREFFIER_SMOKE_WAIT", "4"))  # A8U: time limits x this on a busy laptop
LATENCY_FAIL_S = 400.0  # plan 6.5 says 90 s at real speed; at x4 on a loaded machine the
# edit waits for the analysis (at least 40 s real, 160 s of show clock): reported, a guard only


def ff(*args: str) -> None:
    from engine.capture.media import ffmpeg_bin
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args],
                   check=True, timeout=600)


def probe_path(spec: dict) -> Path:
    from engine.capture.evening import resolve_uri
    p = Path(resolve_uri(os.environ.get("GREFFIER_PROBE") or spec["probe"]["uri"]))
    if p.exists():
        return p
    stand = spec["probe"].get("stand_in")
    if not stand or os.environ.get("GREFFIER_PROBE"):
        raise SystemExit(f"smoke C1: proba {p} nu există")
    if "edit" in stand:  # A4: the stand-in is an edited broadcast with its truth file
        from tools.make_edited_probe import build
        print(f"smoke C1: fac proba montată provizorie {p.name} din {stand['edit']}")
        return build(ROOT / stand["edit"])[0]
    src = Path(resolve_uri(stand["from"]))
    print(f"smoke C1: fac proba provizorie {p.name} din {src.name} "
          f"({stand['start_s']}–{stand['start_s'] + stand['length_s']} s)")
    tmp = p.with_name("tmp-" + p.name)
    ff("-ss", str(stand["start_s"]), "-i", str(src), "-t", str(stand["length_s"]),
       "-map", "0:v:0", "-map", "0:a:0", "-c:v", "h264_videotoolbox", "-b:v", "6M",
       "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp))
    tmp.rename(p)
    return p


def extract(probe: Path, ex: dict) -> tuple[Path, Path]:
    """30 s from the probe and 30 s from a copy shifted by shift_s (other bit rate)."""
    from engine.capture.evening import MEDIA_ROOT
    out = MEDIA_ROOT / ex["dir"]
    out.mkdir(parents=True, exist_ok=True)
    a, b = out / f"{probe.stem}-a.mp4", out / f"{probe.stem}-b-decalat.mp4"
    stamp = {"probe": str(probe), "size": probe.stat().st_size, "mtime": probe.stat().st_mtime,
             **ex}
    meta = out / f"{probe.stem}.json"
    if a.exists() and b.exists() and meta.exists() and json.loads(meta.read_text()) == stamp:
        return a, b
    print(f"smoke C1: fac extrasul de {ex['length_s']} s din {probe.name}")
    for path, start, vbit, abit in ((a, ex["start_s"], "4M", "128k"),
                                    (b, ex["start_s"] + ex["shift_s"], "1500k", "64k")):
        tmp = path.with_name("tmp-" + path.name)
        ff("-ss", f"{start:.3f}", "-i", str(probe), "-t", str(ex["length_s"]),
           "-map", "0:v:0", "-map", "0:a:0", "-c:v", "h264_videotoolbox", "-b:v", vbit,
           "-c:a", "aac", "-b:a", abit, "-movflags", "+faststart", str(tmp))
        tmp.rename(path)
    meta.write_text(json.dumps(stamp))
    return a, b


def get(port: int, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
        return json.loads(r.read())


def post(port: int, path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait(what: str, cond, timeout_s: float, every_s: float = 0.25):
    timeout_s *= WAIT
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        got = cond()
        if got:
            return got
        time.sleep(every_s)
    raise AssertionError(f"smoke C1: {what} nu s-a întâmplat în {timeout_s:g} s")


def holes(segs: list[dict]) -> int:
    segs = sorted(segs, key=lambda s: s["index"])
    return sum(1 for x, y in zip(segs, segs[1:])
               if y["index"] != x["index"] + 1 or y["start_t"] - x["end_t"] > 1e-3)


def check_shots(port: int, spec: dict, probe: Path) -> str:
    """A4: the probe's shots with angles and thumbnails, its video signals at 4 per
    second, `scene` journal lines; against the truth file when there is one."""
    shots = [s for s in get(port, "/api/shots") if s["source_id"] == "proba"]
    closed = [s for s in shots if not s["open"]]
    assert closed and len(closed) == len(shots), "secvențele probei nu s-au încheiat"
    for s in closed[:3]:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{s['thumbnail']}", timeout=5) as r:
            assert r.status == 200 and r.read(2) == b"\xff\xd8", s
    series = {x["name"]: x for x in get(port, "/api/signals")["series"]
              if x["source_id"] == "proba"}
    assert {"motion", "light", "flash", "warm"} <= set(series), set(series)
    assert len(series["light"]["values"]) >= 4 * 170, len(series["light"]["values"])
    scene = [j for j in get(port, "/api/journal") if j["kind"] == "scene"]
    assert scene, "nicio linie de jurnal de tip scenă"
    line = f"{len(closed)} secvențe, {len(scene)} linii de scenă"
    truth = probe_truth(spec, probe)
    if truth is not None:
        line += " (" + check_truth(closed, truth) + ")"
    return line


def probe_truth(spec: dict, probe: Path) -> Path | None:
    """The truth file of this probe (review A4, no. 5): the preset's `probe.truth`
    for the preset's probe; for GREFFIER_PROBE, GREFFIER_PROBE_TRUTH or the
    `<probe>.adevar.json` next to it. A truth file written for another video
    stops the test. None when the probe has no truth file yet."""
    from engine.capture.evening import resolve_uri
    if os.environ.get("GREFFIER_PROBE"):
        given = os.environ.get("GREFFIER_PROBE_TRUTH")
        path = Path(resolve_uri(given)) if given else probe.with_name(probe.stem + ".adevar.json")
    else:
        t = spec["probe"].get("truth")
        path = Path(resolve_uri(t)) if t else None
    if path is None or not path.exists():
        return None
    video = json.loads(path.read_text(encoding="utf-8")).get("video", "")
    assert Path(video).name == probe.name, \
        f"adevărul {path.name} nu e al probei {probe.name} (e al lui {video})"
    return path


def check_truth(closed: list[dict], truth_path: Path) -> str:
    """The probe's closed shots against its truth file, at the card's figures
    (85 % of the cuts found, at most 15 % false, 80 % of the angle by duration)."""
    from tools.measure_shots import GOALS, angle_by_duration, load_truth, match_cuts
    tr = load_truth(truth_path)
    found = [s["start_t"] for s in closed[1:]]
    m = match_cuts(tr["cuts"], found)
    acc, _ = angle_by_duration(tr["spans"], [
        {"start": s["start_t"], "end": s["end_t"], "angle": s["angle"]} for s in closed])
    f_found, f_false = m / max(1, len(tr["cuts"])), (len(found) - m) / max(1, len(found))
    line = (f"față de adevăr: tăieturi {f_found:.0%}, false {f_false:.0%}, unghi {acc:.0%}")
    assert f_found >= GOALS["found"], line + " — tăieturile sub 85 %"
    assert f_false <= GOALS["false"], line + " — granițe false peste 15 %"
    assert acc >= GOALS["angle"], line + " — unghiul sub 80 %"
    return line


def check_audio(port: int) -> str:
    """A5: the probe's sound signals, beats with downbeats and a tempo, the
    potential curve, and the evening's journal of the 3 minutes (card: 30-90
    lines, counting the probe's own and the evening's system lines)."""
    series = {(x["name"], x["source_id"]): x for x in get(port, "/api/signals")["series"]}
    for name in ("level", "flux", "bass", "mid", "high"):
        assert len(series[(name, "proba")]["values"]) >= 10 * 170, name
    for name in ("music", "speech", "cheer", "singing", "crowd", "crowd_dev"):
        assert len(series[(name, "proba")]["values"]) >= 170, name
    pot = series[("potential", None)]
    assert len(pot["values"]) >= 2 * 170 and all(0 <= v <= 1 for v in pot["values"]), len(pot["values"])
    (beats,) = [b for b in get(port, "/api/beats") if b["source_id"] == "proba"]
    assert beats["tempo_bpm"] and 60 <= beats["tempo_bpm"] <= 200, beats["tempo_bpm"]
    assert len(beats["beats"]) >= 170 * beats["tempo_bpm"] / 60 * 0.8, len(beats["beats"])
    assert beats["downbeats"] and set(beats["downbeats"]) <= set(beats["beats"])
    journal = get(port, "/api/journal")
    own = [j for j in journal if j["source_id"] in ("proba", None)]
    audio = [j for j in own if j["kind"] in ("sound", "music", "speech")]
    assert audio, "nicio linie de jurnal a sunetului"
    assert 30 <= len(own) <= 90, f"jurnalul probei are {len(own)} linii (fișa: 30-90)"
    return (f"tempo {beats['tempo_bpm']:.1f} BPM, {len(beats['beats'])} bătăi, jurnalul probei "
            f"{len(own)} linii ({len(audio)} ale sunetului; seara întreagă {len(journal)})")


def main() -> int:
    from engine.render import verify
    from tools.smoke_server import free_port

    t_start = time.monotonic()
    spec = json.loads(PRESET.read_text(encoding="utf-8"))
    probe = probe_path(spec)
    a, b = extract(probe, spec["extract"])
    ex = spec["extract"]
    rights = spec["probe"].get("rights", "organizer_preview")
    truth_file = probe_truth(spec, probe)
    truth = json.loads(truth_file.read_text(encoding="utf-8")) if truth_file else None
    c2 = spec.get("c2", {})
    hall = None if (truth or {}).get("moments") else tuple(c2.get("hall_if_no_truth") or ()) or None
    preset = {"name": spec["name"], "speed": spec.get("speed", 4), "sources": [
        {"id": "proba", "name": "Proba de 3 minute", "uri": str(probe),
         "angle": spec["probe"].get("angle", "broadcast"),
         "rights": rights, "start_position_s": 0, "sync_reference": True},
        {"id": "extras-a", "name": "Extras 30 s", "uri": str(a), "angle": "medium",
         "rights": rights, "start_position_s": 0},
        {"id": "extras-b", "name": "Extras 30 s decalat", "uri": str(b), "angle": "closeup",
         "rights": rights, "start_position_s": 0},
    ]}
    if hall:  # A6: no window noted by a person yet, so a constructed hall peak
        preset["constructed"] = {"hall": list(hall)}
    DATA.parent.mkdir(parents=True, exist_ok=True)
    preset_file = DATA.parent / "smoke-c1.preset.json"
    preset_file.write_text(json.dumps(preset, ensure_ascii=False))
    # A9: the people are detected when the edit is made (the reframing is tested), but
    # not continuously at 1 frame per second: in the short test that only competes for
    # the GPU with the slow tests running beside it (the A2 render time failed twice)
    env = {**os.environ, "GREFFIER_DATA": str(DATA), "GREFFIER_SYNC": "1", "GREFFIER_SHOTS": "1",
           "GREFFIER_AUDIO": "1", "GREFFIER_BRAIN": "1", "GREFFIER_RENDER": "1",
           "GREFFIER_PEOPLE": "1", "GREFFIER_PEOPLE_TICK": "0"}
    py = str(ROOT / ".venv" / "bin" / "python")
    stop = subprocess.run([py, "-m", "engine.capture", "stop"], cwd=ROOT, env=env,
                          capture_output=True, timeout=30)  # a leftover evening, if any
    capture = subprocess.Popen([py, "-m", "engine.capture", "start", str(preset_file)],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE)
    t_cap = time.monotonic()
    port = free_port()
    server = None
    events: list[dict] = []
    try:
        wait("pornirea serii", lambda: evening_path(DATA).exists() and
             capture.poll() is None or capture.returncode == 0, 15)
        time.sleep(0.5)
        server = subprocess.Popen([str(ROOT / "run")], cwd=ROOT,
                                  env={**env, "GREFFIER_MODE": "live", "GREFFIER_PORT": str(port)},
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def health():
            try:
                return get(port, "/api/health")["ok"]
            except OSError:
                return False
        wait("pornirea serverului live", health, 20)

        def listen():
            from websockets.sync.client import connect
            try:
                with connect(f"ws://127.0.0.1:{port}/ws") as ws:
                    while True:
                        events.append(json.loads(ws.recv(timeout=90)))
            except Exception:
                return
        threading.Thread(target=listen, daemon=True).start()

        # a clip on demand from the probe, as soon as its archive covers the interval
        clip = spec["clip"]

        def archive_has():
            segs = get(port, "/api/segments?track=archive&source_id=proba")
            return segs and max(s["end_t"] for s in segs) > clip["end_t"] + 0.5
        wait("arhiva intervalului de clip", archive_has, 60)
        code, body = post(port, "/api/clips", {"source_id": "proba", **clip})
        assert code == 202, (code, body)
        cid = body["clip_id"]
        t_req = time.monotonic()
        ready = wait("clipul în coadă", lambda: [x for x in get(port, "/api/clips")
                                                 if x["id"] == cid], 30)[0]
        t_clip = time.monotonic() - t_req
        assert ready["status"] == "ready", ready
        problems = verify.check_clip(DATA / "clips" / cid / "final.mp4",
                                     clip["end_t"] - clip["start_t"], 1080, 1920,
                                     float(ready.get("fps") or 30))
        assert not problems, problems

        # A6: "Asta!" from the phone, through the route the interface calls
        from tools.measure_moments import check_c2, press
        mt = float(c2.get("marker_t", 40))
        wait("ceasul serii la marcaj", lambda: get(port, "/api/clock")["now_t"] >= mt + 0.5, 60)
        presses = [press(port, mt)]

        # the whole evening: capture over, then the sync's last pass
        wait("sfârșitul capturii", lambda: capture.poll() is not None, 90)
        assert capture.returncode == 0, capture.stderr.read().decode()
        t_evening = time.monotonic() - t_cap
        # A8U: the sync is right (both extracts locked, offsets within tolerance), then the
        # analysis is over (the checks below read complete shots and signals); no count of
        # sync passes, which depends on spare CPU
        def synced():
            got = {s["id"]: s for s in get(port, "/api/sources")}
            return all(got[sid]["sync_state"] == "locked"
                       and abs(got[sid]["offset_s"] - want) <= TOLERANCE_S
                       for sid, want in (("extras-a", ex["start_s"]),
                                         ("extras-b", ex["start_s"] + ex["shift_s"])))
        wait("sincronizarea extraselor (prinse, în toleranță)", synced, 60)
        wait("sfârșitul analizei", lambda: [
            p for p in get(port, "/api/processes") if p["name"] == "analysis"
            and p["state"] != "running"], 60)
        sources = {s["id"]: s for s in get(port, "/api/sources")}
        for sid, expect in (("extras-a", ex["start_s"]), ("extras-b", ex["start_s"] + ex["shift_s"])):
            s = sources[sid]
            assert s["sync_state"] == "locked", s
            assert abs(s["offset_s"] - expect) <= TOLERANCE_S, (sid, s["offset_s"], expect)
        shift = sources["extras-b"]["offset_s"] - sources["extras-a"]["offset_s"]
        assert abs(shift - ex["shift_s"]) <= TOLERANCE_S, shift
        for sid, length in (("proba", None), ("extras-a", ex["length_s"]), ("extras-b", ex["length_s"])):
            for track in ("archive", "proxy", "audio"):
                segs = get(port, f"/api/segments?track={track}&source_id={sid}")
                assert segs and holes(segs) == 0, (sid, track, holes(segs))
                if length:
                    cover = sum(x["end_t"] - x["start_t"] for x in segs)
                    assert cover >= 0.95 * length, (sid, track, cover)
        shots_line = check_shots(port, spec, probe)
        audio_line = check_audio(port)
        wait("sfârșitul creierului", lambda: [p for p in get(port, "/api/processes")
                                             if p["name"] == "brain" and p["state"] != "running"], 30)
        c2_lines, c2_bad = check_c2(port, truth, hall, None, presses, plain=True)
        assert not c2_bad, "\n".join(c2_lines + c2_bad)
        ready = [m for m in get(port, "/api/moments") if m["status"] in ("ready", "edited")]
        moments_line = (f"faze: {len(ready)} gata ({', '.join(m['origin'] + ' ' + m['kind'] for m in ready)}); "
                        f"„Asta!” → fază în {presses[0]['real_s']} s"
                        + (f"; sala construită {hall[0]:g}–{hall[1]:g} s" if hall else ""))
        # A7: every ready moment gets its edit, valid against the contract
        from engine.core import contract as cc
        wait("montajul fazelor", lambda: len(get(port, "/api/edits")) >= len(ready), 20)
        edits = [cc.Edit.model_validate(e) for e in get(port, "/api/edits")]
        by_moment = {e.moment_id: e for e in edits}
        for m in ready:
            assert m["id"] in by_moment, (m["id"], [e.moment_id for e in edits])
        moments_line += "; montaje: " + ", ".join(
            f"{e.moment_id} {len(e.cuts)} cadre {e.clip_end_t - e.clip_start_t:.1f} s" for e in edits)
        # C3 (A8): every edit becomes a clip in the queue by itself; the moment from the
        # hall (no press) above all: 1080 x 1920, with sound, 10-35 s, the sum of its cuts
        from engine.render.edit import frame_bounds
        wait("clipurile montajelor în coadă", lambda: len(
            [x for x in get(port, "/api/clips") if x.get("edit_id")]) >= len(edits), 60)
        auto = {x["edit_id"]: x for x in get(port, "/api/clips") if x.get("edit_id")}
        origin = {m["id"]: m["origin"] for m in ready}
        no_press = [e for e in edits if origin.get(e.moment_id) != "marker"]
        # A8U: on plain material, nothing forced: a clip without any press
        assert no_press, "C3: nicio fază fără apăsare pe proba simplă"
        c3 = []
        for e in edits:
            x = auto[e.id]
            folder = DATA / "clips" / x["id"]
            assert x["files"]["clean"] and (folder / "clean.mp4").is_file(), x
            fr = float(x.get("fps") or 30)  # A10: the clip keeps its sources' rate
            assert 10.0 - 1 / fr <= x["duration_s"] <= 35.0 + 1 / fr, x["duration_s"]
            assert abs(x["duration_s"] - frame_bounds(e, fr)[-1] / fr) <= 1 / fr, (x["duration_s"], e.id)
            problems = verify.check_clip(folder / "final.mp4", x["duration_s"], 1080, 1920, fr,
                                         check_sound_gaps=True)
            assert not problems, (x["id"], problems)
            lat = x["timings_s"].get("latency")
            assert lat is not None and lat <= LATENCY_FAIL_S, (x["id"], lat)
            c3.append(f"{x['id']} ({origin.get(e.moment_id)}, {x['status']}) {x['duration_s']:g} s, "
                      f"{len(e.cuts)} cadre, randat în {x['timings_s']['total']:g} s, "
                      f"latența {lat:g} s" + (" (peste 90!)" if lat > 90 else ""))
        moments_line += "; C3 clipuri automate: " + ", ".join(c3)
        # A10: the text layer on every automatic clip (local text: no calls here), then one
        # style change through the server: only the layer, <= 8 s, clean.mp4 untouched
        import hashlib
        for x in auto.values():
            assert x["style_id"] in ("label", "ugc") and x["text_layout"] and x["texts"]["top_text"], x["id"]
            assert x["texts"]["top_origin"] == "local", x["texts"]
        x = next(iter(auto.values()))
        folder = DATA / "clips" / x["id"]
        clean = hashlib.sha256((folder / "clean.mp4").read_bytes()).hexdigest()
        t_style = time.monotonic()
        code, body = post(port, f"/api/clips/{x['id']}/style", {"style_id": "ugc"})
        assert code == 202, (code, body)
        wait("stilul nou", lambda: [y for y in get(port, "/api/clips") if y["id"] == x["id"]
                                    and y["text_rev"] == body["text_rev"] and y["text_state"] != "rendering"], 20)
        t_style = time.monotonic() - t_style
        y = [y for y in get(port, "/api/clips") if y["id"] == x["id"]][0]
        assert y["text_state"] == "idle" and y["style_id"] == "ugc", y.get("text_error")
        assert hashlib.sha256((folder / "clean.mp4").read_bytes()).hexdigest() == clean
        assert t_style <= 8.0, t_style
        moments_line += f"; A10 stilul UGC pe {x['id']} în {t_style:.1f} s"
        time.sleep(0.6)
        kinds = [e["type"] for e in events]
        assert "shot.added" in kinds and "signals.appended" in kinds, set(kinds)
        assert "beats.updated" in kinds, set(kinds)
        assert "moment.created" in kinds, set(kinds)
        assert "edit.created" in kinds, set(kinds)
        assert kinds and kinds[0] == "hello", kinds[:3]
        assert "segment.added" in kinds and "clip.created" in kinds, set(kinds)
        moved = [e for e in events if e["type"] == "source.updated"
                 and e["data"]["id"] == "extras-b" and e["data"]["sync_state"] == "locked"]
        assert moved, "lipsește source.updated cu sursa prinsă"
        print(f"smoke C1: OK — {probe.name} la x4 + extrasul de {ex['length_s']} s, seara în "
              f"{t_evening:.1f} s; decalaje extras-a {sources['extras-a']['offset_s']:+.4f} s "
              f"(încredere {sources['extras-a']['sync_confidence']:g}), extras-b "
              f"{sources['extras-b']['offset_s']:+.4f} s (încredere "
              f"{sources['extras-b']['sync_confidence']:g}), diferența {shift:+.4f} s față de "
              f"{ex['shift_s']:+.2f}; clip {cid} gata în {t_clip:.1f} s; {shots_line}; {audio_line}; {moments_line}; total "
              f"{time.monotonic() - t_start:.1f} s")
        return 0
    finally:
        if capture.poll() is None:
            subprocess.run([py, "-m", "engine.capture", "stop"], cwd=ROOT, env=env,
                           capture_output=True, timeout=30)
            capture.wait(timeout=10)
        if server is not None:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    import signal
    # ./smoke stops this run with SIGTERM when another part fails: clean up first
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    sys.exit(main())
