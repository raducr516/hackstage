"""Block A9T: the figures of an evening's edits (calmer cuts, who is on screen).

    .venv/bin/python -m tools.measure_calm data/<evening> [--json out.json]

For every edit (the last one of each moment): the shots (camera; real, virtual,
moving or widened; seconds; who is in them, from Claude's table of the cameras),
the distance of every cut between shots to the nearest bar start, the same-camera
jumps, the share of the time the voice is heard during which each performer is on
screen (a camera that shows him, by Claude's table), and the level of the clip's
first second against its median. Reads only; makes no request.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from engine.core import db
from engine.edit import data as D
from engine.edit import vision


def level_s(lv, t: float) -> float | None:
    vals = [v for x, v in lv if t <= x < t + 1.0]
    return 10 * math.log10(sum(10 ** (v / 10) for v in vals) / len(vals)) if vals else None


def places(vt, cam: str) -> dict[str, float]:
    """Where each performer's face is across a (fixed) camera: the faces Claude named
    as the singer's, by the letter of that instant; one face left over is the other's."""
    got: dict[str, list[float]] = {}
    faces = vt.faces.get(cam) or {}
    for i in range(len(vt.times)):
        v = vt.view.get((cam, i))
        boxes = faces.get(str(i)) or faces.get(i) or []
        who = vt.said.get(i)
        k = (v or {}).get("singer_face", 0)
        if v and who in vision.PERFORMERS and 1 <= k <= len(boxes):
            got.setdefault(who, []).append((boxes[k - 1][0] + boxes[k - 1][2]) / 2)
    pos = {p: sorted(xs)[len(xs) // 2] for p, xs in got.items()}
    if len(pos) == 1 and len(vt.looks) == 2:
        known = next(iter(pos.values()))
        other = [(b[0] + b[2]) / 2 for bs in faces.values() for b in bs if abs((b[0] + b[2]) / 2 - known) > 0.12]
        if other:
            pos[next(p for p in vt.looks if p not in pos)] = sorted(other)[len(other) // 2]
    return pos


def window_at(keys, t: float) -> tuple[float, float]:
    ks = sorted(keys, key=lambda k: k.t)
    if t <= ks[0].t:
        return ks[0].cx, ks[0].w
    for a, b in zip(ks, ks[1:]):
        if a.t <= t <= b.t:
            f = (t - a.t) / max(b.t - a.t, 1e-9)
            return a.cx + f * (b.cx - a.cx), a.w + f * (b.w - a.w)
    return ks[-1].cx, ks[-1].w


def measure(root: Path) -> list[dict]:
    conn = db.connect(db.evening_path(root))
    ref = conn.execute("SELECT id FROM sources WHERE sync_reference=1").fetchone()
    ref = ref[0] if ref else conn.execute("SELECT id FROM sources ORDER BY position").fetchone()[0]
    last = {}
    for e in D.edits(conn):
        last[e.moment_id] = e
    out = []
    for mid, e in sorted(last.items()):
        seen = vision.stored(conn, mid)
        vt = vision.Table(seen) if seen else None
        rh = D.read_rhythm(conn, ref, e.clip_start_t, e.clip_end_t)
        vocal = D.read_vocal(conn, ref, 0.07)
        shots: list[dict] = []
        for x in e.cuts:
            kind = ("lărgit" if x.widened else f"mișcare {x.move}" if x.move
                    else "virtual" if x.virtual else "real")
            if shots and shots[-1]["shot"] == x.shot and x.shot is not None:
                shots[-1]["end"] = x.end_t
                shots[-1]["pieces"].append(kind)
                continue
            shots.append({"shot": x.shot, "camera": x.source_id, "start": x.start_t, "end": x.end_t,
                          "pieces": [kind], "transition": x.transition})
        for sh in shots:
            sh["seconds"] = round(sh["end"] - sh["start"], 2)
            if vt is not None and sh["camera"] in vt.cameras:
                vs = vt.views(sh["camera"], sh["start"], sh["end"])
                who = sorted({p for v in vs for p in v.get("people", [])})
                sh["who"] = [vt.looks.get(p, p) for p in who]
                sh["shows"] = sorted({v["shows"] for v in vs})
        cuts_ms = [round(1000 * min((abs(sh["start"] - d) for d in rh.downbeats), default=float("nan")), 1)
                   for sh in shots[1:]]
        jumps = sum(1 for a, b in zip(shots, shots[1:]) if a["camera"] == b["camera"])
        on = {}
        n_voice = 0
        t = e.clip_start_t
        while t < e.clip_end_t:
            if any(a <= t <= b for a, b in vocal):
                n_voice += 1
                x = next((c for c in e.cuts if c.start_t <= t < c.end_t), e.cuts[-1])
                if vt is not None and x.source_id in vt.cameras:
                    vs = vt.views(x.source_id, t - 0.5, t + 0.5)
                    near = min(vs, key=lambda v: abs(vt.times[v["i"]] - t)) if vs else None
                    if near is not None and near["shows"] != "nothing_usable":
                        people = set(near.get("people", []))
                        pos = places(vt, x.source_id)
                        if len(pos) >= 2 and x.crop:  # who is inside the 9:16 window at t
                            cx, w = window_at(x.crop, t)
                            people = {p for p, px in pos.items() if abs(px - cx) <= w / 2}
                        for p in people:
                            on[p] = on.get(p, 0) + 1
            t += 0.2
        lv = D.read_level(conn, ref, e.clip_start_t, e.clip_end_t)
        secs = [level_s(lv, e.clip_start_t + k) for k in range(int(e.clip_end_t - e.clip_start_t))]
        secs = [v for v in secs if v is not None]
        med = sorted(secs)[len(secs) // 2] if secs else None
        out.append({
            "moment": mid, "edit": e.id, "clip": [e.clip_start_t, e.clip_end_t],
            "seconds": round(e.clip_end_t - e.clip_start_t, 2), "shots": shots, "n_shots": len(shots),
            "cut_to_bar_ms": cuts_ms, "same_camera_jumps": jumps,
            "voice_s": round(n_voice * 0.2, 1),
            "on_screen_while_voice": {vt.looks.get(p, p) if vt else p: round(v / max(n_voice, 1), 3)
                                      for p, v in on.items()},
            "first_second_db": round(secs[0], 1) if secs else None,
            "median_db": round(med, 1) if med is not None else None,
            "vision": ({k: seen[k] for k in ("usage", "cost_usd", "seconds", "images")} if seen else None),
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--json")
    a = ap.parse_args()
    res = measure(Path(a.data))
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.json:
        Path(a.json).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
