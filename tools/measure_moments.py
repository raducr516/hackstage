"""Card A6 "Gata când", in one command: an evening on the probe, through the
same processes as a real one (capture, sync, shots, sound, brain, server), and
the card's figures out.

    .venv/bin/python -m tools.measure_moments [VIDEO [TRUTH]] [--hall A:B]
        [--strobe A:B] [--marker T ...] [--speed 4] [--json out.json]

Without VIDEO the probe is the one in presets/smoke-c1.json (or GREFFIER_PROBE).
The truth file (CONTRACT.md §9) may carry `moments: [{start_s, end_s}]`, the
windows where a person noted a moment; then each must hold a moment.
`--hall A:B` constructs a hall peak (the classifier reports cheering between A
and B s), `--strobe A:B` a strobe on the picture; both are written in the
evening's preset as `constructed` (engine/core/constructed.py), never in a real
one. `--marker T` presses "Asta!" through POST /api/markers when the show clock
reaches T. Exit status 1 if a measured line fails.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# never a paid call from the short test or a measurement, whatever the shell
# carries (review A6, no. 1): recorded answers, for this process and its children
from engine.core.db import evening_path
from engine.moments.editor import force_offline  # noqa: E402

force_offline()
DATA = ROOT / "data" / "measure-moments"
MARKER_LIMIT_S = 10.0


def get(port: int, path: str):
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return json.loads(r.read())


def post(port: int, path: str, body: dict) -> tuple[int, dict]:
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def curve(port: int) -> tuple[float, float, list[float]]:
    (s,) = [x for x in get(port, "/api/signals")["series"]
            if x["name"] == "potential" and x["source_id"] is None]
    return s["t0"], s["dt"], s["values"]


def press(port: int, t: float) -> dict:
    """One "Asta!" at show time t; returns when its moment is in /api/moments."""
    t0 = time.monotonic()
    show0 = get(port, "/api/clock")["now_t"]
    code, body = post(port, "/api/markers", {"t": t, "note": "măsurare A6"})
    assert code == 202, (code, body)
    while time.monotonic() - t0 < 30:
        for m in get(port, "/api/moments"):
            if m["origin"] == "marker" and m["start_t"] <= t <= m["end_t"] + 5:
                return {"t": t, "moment": m["id"], "real_s": round(time.monotonic() - t0, 2),
                        "show_s": round(get(port, "/api/clock")["now_t"] - show0, 2)}
        time.sleep(0.1)
    return {"t": t, "moment": None, "real_s": None, "show_s": None}


def calm_after(port: int, peak: float) -> float | None:
    """When the curve first falls under LOW after the peak (the hall calmed)."""
    from engine.moments.detect import LOW
    t0, dt, vals = curve(port)
    for i, v in enumerate(vals):
        t = t0 + i * dt
        if t > peak and v < LOW:
            return t
    return None


PLAIN_MIN, PLAIN_MAX = 1, 3  # A8U: moments without a press on plain material, per song


def check_c2(port: int, truth: dict | None, hall: tuple[float, float] | None,
             strobe: tuple[float, float] | None, presses: list[dict],
             plain: bool = False) -> tuple[list[str], list[str]]:
    """(report lines, failures) for card A6 and the short test's C2. A8U: on
    plain material (`plain`: nothing constructed, no window noted by a person)
    between 1 and 3 moments without a press must reach "gata" or "de văzut"."""
    moments = get(port, "/api/moments")
    lines, bad = [], []
    t0, dt, vals = curve(port)
    lines.append(f"curba de potențial: {len(vals)} valori, cel mult {max(vals or [0]):.3f}".replace(".", ","))
    for m in moments:
        lines.append(f"  {m['id']} {m['status']} {m['origin']} {m['kind']} "
                     f"{m['start_t']:.1f}–{m['peak_t']:.1f}–{m['end_t']:.1f} s, scor "
                     f"{m['score_total']:.1f}, încredere {m['confidence']:.2f}: {m['reason']}")
    own = [m for m in moments if m["origin"] != "marker" and m["status"] != "dropped"]
    windows = [(w["start_s"], w["end_s"]) for w in (truth or {}).get("moments", [])]
    if windows:  # C2: a moment in every window a person noted
        for a, b in windows:
            hit = [m for m in own if m["start_t"] < b and m["end_t"] > a]
            lines.append(f"fereastra notată {a:g}–{b:g} s: {len(hit)} faze")
            if not hit:
                bad.append(f"nicio fază în fereastra notată {a:g}–{b:g} s")
    if hall:  # `edited` is a ready moment the edit (A7) has already taken
        ready = [m for m in own if m["status"] in ("ready", "edited")]
        in_hall = [m for m in ready if m["start_t"] < hall[1] + 6 and m["end_t"] > hall[0]]
        lines.append(f"sala construită {hall[0]:g}–{hall[1]:g} s: {len(ready)} faze gata în toată "
                     f"seara, {len(in_hall)} pe sală")
        # A8U: the music makes its own moments before the hall; the hall makes exactly one
        if len(in_hall) != 1:
            bad.append(f"faze gata pe sală: {len(in_hall)}; fișa cere una singură")
        else:
            m = in_hall[0]
            if "Sala" not in m["reason"] and "sala" not in m["reason"]:
                bad.append(f"motivul fazei din sală nu numește sala: {m['reason']}")
            calm = calm_after(port, m["peak_t"])
            before = m["peak_t"] - m["start_t"]
            lines.append(f"  începe cu {before:.1f} s înaintea vârfului (cel puțin 3); se termină la "
                         f"{m['end_t']:.1f} s, sala liniștită la {calm} s")
            if before < 3:
                bad.append(f"faza începe doar cu {before:.1f} s înaintea vârfului")
            if calm is None or m["end_t"] < calm:
                bad.append(f"faza se termină la {m['end_t']:.1f} s, înainte ca sala să se liniștească ({calm})")
    if plain and not windows and not hall:
        ready = [m for m in own if m["status"] in ("ready", "edited")]
        lines.append(f"material simplu: {len(ready)} faze fără apăsare gata sau de văzut")
        if not PLAIN_MIN <= len(ready) <= PLAIN_MAX:
            bad.append(f"material simplu: {len(ready)} faze fără apăsare (fișa A8U: {PLAIN_MIN}–{PLAIN_MAX})")
        for m in ready:
            if not m.get("hall_measured") and float(m["score"].get("reaction", 0)) > 0:
                bad.append(f"{m['id']}: fără public măsurabil, dar reacția are puncte")
            if abs(sum(m["score"].values()) - m["score_total"]) > 0.01:
                bad.append(f"{m['id']}: părțile scorului nu dau totalul")
    if strobe:
        hit = [m for m in own if m["start_t"] < strobe[1] and m["end_t"] > strobe[0]]
        lines.append(f"stroboscop construit {strobe[0]:g}–{strobe[1]:g} s: {len(hit)} faze acolo")
        if hit:
            bad.append(f"{len(hit)} faze în porțiunea cu stroboscop")
    for p in presses:
        lines.append(f"„Asta!” la {p['t']:g} s: faza {p['moment']} după {p['real_s']} s reale "
                     f"({p['show_s']} s pe ceasul serii)")
        if p["moment"] is None or p["real_s"] > MARKER_LIMIT_S or p["show_s"] > MARKER_LIMIT_S:
            bad.append(f"„Asta!” la {p['t']:g} s nu a dat o fază de marcaj în {MARKER_LIMIT_S:g} s")
    return lines, bad


def main(argv=None) -> int:
    from engine.capture.evening import resolve_uri
    from tools.smoke_c1 import PRESET, probe_path
    from tools.smoke_server import free_port
    ap = argparse.ArgumentParser(prog="python -m tools.measure_moments")
    ap.add_argument("video", nargs="?")
    ap.add_argument("truth", nargs="?")
    ap.add_argument("--hall")
    ap.add_argument("--strobe")
    ap.add_argument("--marker", type=float, action="append", default=[])
    ap.add_argument("--speed", type=float, default=4)
    ap.add_argument("--profile", choices=("label", "ugc"))
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    span = lambda x: tuple(float(v) for v in x.split(":")) if x else None  # noqa: E731
    hall, strobe = span(a.hall), span(a.strobe)
    spec = json.loads(PRESET.read_text(encoding="utf-8"))
    video = Path(resolve_uri(a.video)) if a.video else probe_path(spec)
    truth_path = (Path(resolve_uri(a.truth)) if a.truth else
                  None if a.video else Path(resolve_uri(spec["probe"]["truth"])))
    truth = (json.loads(truth_path.read_text(encoding="utf-8"))
             if truth_path and truth_path.exists() else None)
    constructed = {k: list(v) for k, v in (("hall", hall), ("strobe", strobe)) if v}
    preset = {"name": f"măsurare A6 {video.stem}" + "".join(f" {k} {v[0]:g}-{v[1]:g}" for k, v in constructed.items()),
              "speed": a.speed, "sources": [
                  {"id": "proba", "name": "Proba", "uri": str(video),
                   "angle": spec["probe"].get("angle", "broadcast"),
                   "rights": spec["probe"].get("rights", "organizer_preview"),
                   "start_position_s": 0, "sync_reference": True}]}
    if constructed:
        preset["constructed"] = constructed
    if a.profile:
        preset["profile"] = a.profile
    DATA.parent.mkdir(parents=True, exist_ok=True)
    pf = DATA.parent / "measure-moments.preset.json"
    pf.write_text(json.dumps(preset, ensure_ascii=False))
    env = {**os.environ, "GREFFIER_DATA": str(DATA), "GREFFIER_SYNC": "1", "GREFFIER_SHOTS": "1",
           "GREFFIER_AUDIO": "1", "GREFFIER_BRAIN": "1"}
    py = str(ROOT / ".venv" / "bin" / "python")
    subprocess.run([py, "-m", "engine.capture", "stop"], cwd=ROOT, env=env, capture_output=True,
                   timeout=30)
    t_start = time.monotonic()
    cap = subprocess.Popen([py, "-m", "engine.capture", "start", str(pf)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    port = free_port()
    server = None
    try:
        while not evening_path(DATA).exists():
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
                time.sleep(0.1)
            presses.append(press(port, t))
        cap.wait(timeout=600)
        for _ in range(240):  # the brain closes its moments after the analysis ends
            procs = {p["name"]: p for p in get(port, "/api/processes")}
            if procs["analysis"]["state"] != "running" and procs["brain"]["state"] != "running":
                break
            time.sleep(0.5)
        lines, bad = check_c2(port, truth, hall, strobe, presses, plain=not (hall or strobe))
        cost = get(port, "/api/cost")
        head = (f"Proba: {video.name}, x{a.speed:g}, seara în {time.monotonic() - t_start:.0f} s; "
                f"Redactor: {cost['mode']}, {cost['calls']} apeluri reale, {cost['spent_usd']} $")
        print(head)
        print("\n".join(lines))
        if a.json:
            Path(a.json).write_text(json.dumps({"moments": get(port, "/api/moments"),
                                                "presses": presses, "failures": bad},
                                               ensure_ascii=False, indent=1))
        if bad:
            print("NU trece fișa A6: " + "; ".join(bad))
            return 1
        print("fișa A6: liniile măsurate aici trec")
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
