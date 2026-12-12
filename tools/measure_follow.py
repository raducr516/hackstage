"""Block AQ: does the picture follow what happens? Measured against a truth read by
people (who sings, second by second, on the evening clock).

    .venv/bin/python -m tools.measure_follow data/<evening> --truth truth.json [--json out.json]

The truth file: {"performers": {"<name>": "<a word of the looks>[|<another>]"}, "seconds":
{"<a>-<b>": "<name>" | null}} (seconds a..b inclusive; null = nobody sings).
Performers are found in Claude's stored answer by a word of their description, so
the tool knows nothing of a song or a person.

Per moment: the table (Claude's answer) against the truth, second by second (right,
wrong man, nobody/unknown); per clip (the last edit of each moment): the share of the
sung time with the singer on screen (inside the 9:16 window when a camera holds
more than one performer), the longest stretch with a hidden face on screen, and what
the first two seconds show. Reads only; makes no request.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine.core import db
from engine.edit import data as D
from engine.edit import vision
from tools.measure_calm import window_at


def read_truth(spec: dict) -> tuple[dict[str, str], dict[int, str | None]]:
    secs: dict[int, str | None] = {}
    for span, who in spec["seconds"].items():
        a, b = (int(x) for x in span.split("-"))
        for s in range(a, b + 1):
            secs[s] = who
    return spec["performers"], secs


def letters(vt: vision.Table, performers: dict[str, str]) -> dict[str, str]:
    """name -> letter, by a word of Claude's description."""
    out = {}
    for name, word in performers.items():
        hit = [p for p, looks in vt.looks.items()
               if any(w and w in looks.lower() for w in word.lower().split("|"))]
        if hit:
            out[name] = hit[0]
    return out


def instant_at(vt: vision.Table, t: float) -> int:
    return min(range(len(vt.times)), key=lambda i: abs(vt.times[i] - t))


def table_vs_truth(vt: vision.Table, performers, secs) -> dict:
    lt = letters(vt, performers)
    back = {v: k for k, v in lt.items()}
    a, b = vt.times[0] - 0.6, vt.times[-1] + 0.6
    rows = []
    for s, who in sorted(secs.items()):
        if not (a <= s + 0.5 <= b):
            continue
        said = vt.said.get(instant_at(vt, s + 0.5), "unknown")
        name = back.get(said, said)
        ok = (who is None and said == "nobody") or (who is not None and name == who)
        wrong = said in vision.PERFORMERS and who is not None and name != who
        rows.append({"s": s, "truth": who, "said": name, "ok": ok, "wrong_man": wrong,
                     "someone_while_nobody": said in vision.PERFORMERS and who is None})
    return {"seconds": len(rows), "right": sum(r["ok"] for r in rows),
            "wrong_man": sum(r["wrong_man"] for r in rows),
            "someone_while_nobody": sum(r["someone_while_nobody"] for r in rows), "rows": rows, "letters": lt}


def positions(vt: vision.Table, cam: str, i: int) -> dict[str, float]:
    """letter -> x of the face crop Claude named, at the nearest instant that has it."""
    out: dict[str, float] = {}
    order = sorted(range(len(vt.times)), key=lambda j: abs(j - i))
    faces = vt.faces.get(cam) or {}
    for j in order:
        v = vt.view.get((cam, j))
        if not v:
            continue
        boxes = faces.get(str(j)) or faces.get(j) or []
        for k, p in enumerate(v.get("crops") or []):
            if p in vision.PERFORMERS and p not in out and k < len(boxes):
                out[p] = (boxes[k][0] + boxes[k][2]) / 2
        if len(out) >= len(vt.looks):
            break
    return out


def on_screen(vt: vision.Table, cut, t: float) -> tuple[set[str], str, bool]:
    """(the performers in the window, what the camera shows, a hidden face on screen)."""
    if cut.source_id not in vt.cameras:
        return set(), "?", False
    i = instant_at(vt, t)
    v = vt.view.get((cut.source_id, i))
    if v is None:
        return set(), "?", False
    kind = vt.kind(v)
    who = set(v.get("who", v.get("people", []))) if kind in ("face", "both") else set()
    if kind == "both" and len(who) > 1 and cut.crop:
        pos = positions(vt, cut.source_id, i)
        cx, w = window_at(cut.crop, t)
        inside = {p for p, x in pos.items() if abs(x - cx) <= w / 2 + 0.02}
        if inside:
            who = who & inside if who & inside else inside
    hidden = kind == "face" and v.get("face_visible") is False
    if kind == "both" and who:
        st = {x["performer"]: x["state"] for x in (vt_states(vt, i))}
        hidden = all(st.get(p) in ("head_down", "turned_away") for p in who)
    return who, kind, hidden


def vt_states(vt: vision.Table, i: int) -> list[dict]:
    return [x for x in getattr(vt, "states_", []) if x["i"] == i]


def clip_vs_truth(vt: vision.Table, e, performers, secs) -> dict:
    lt = letters(vt, performers)
    sung = on = 0
    hid_run = hid_max = 0.0
    first = []
    t = e.clip_start_t
    step = 0.2
    while t < e.clip_end_t - 1e-6:
        cut = next((c for c in e.cuts if c.start_t <= t < c.end_t), e.cuts[-1])
        who, kind, hidden = on_screen(vt, cut, t)
        truth = secs.get(int(t))
        if truth is not None and int(t) in secs:
            sung += 1
            if lt.get(truth) in who:
                on += 1
        hid_run = hid_run + step if hidden else 0.0
        hid_max = max(hid_max, hid_run)
        if t < e.clip_start_t + 2.0 - 1e-6:
            names = sorted({k for k, v in lt.items() if v in who})
            first.append(f"{cut.source_id}:{kind}:{'+'.join(names) or '-'}{':ascuns' if hidden else ''}")
        t += step
    shots = []
    for x in e.cuts:
        if shots and x.shot is not None and shots[-1]["shot"] == x.shot:
            shots[-1]["end"] = round(x.end_t, 2)
            if x.move:
                shots[-1]["moves"].append(x.move)
            continue
        shots.append({"shot": x.shot, "camera": x.source_id, "virtual": x.virtual,
                      "start": round(x.start_t, 2), "end": round(x.end_t, 2),
                      "moves": [x.move] if x.move else [], "widened": x.widened})
    return {"edit": e.id, "clip": [round(e.clip_start_t, 2), round(e.clip_end_t, 2)],
            "shots": shots, "n_shots": len(shots),
            "sung_s": round(sung * step, 1), "singer_on_screen": round(on / sung, 3) if sung else None,
            "longest_hidden_s": round(hid_max, 1), "first_two_s": sorted(set(first), key=first.index)}


def measure(root: Path, spec: dict) -> list[dict]:
    performers, secs = read_truth(spec)
    conn = db.connect(db.evening_path(root))
    last = {}
    for e in D.edits(conn):
        last[e.moment_id] = e
    out = []
    for mid, e in sorted(last.items()):
        seen = vision.stored(conn, mid)
        if not seen:
            out.append({"moment": mid, "edit": e.id, "table": None})
            continue
        vt = vision.Table(seen)
        vt.states_ = seen.get("states", [])
        row = {"moment": mid, "table": table_vs_truth(vt, performers, secs),
               **clip_vs_truth(vt, e, performers, secs),
               "request": {k: seen.get(k) for k in ("seconds", "request_s", "requests", "images",
                                                    "cost_usd", "usage", "request_latency_s")}}
        out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("--truth", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    got = measure(Path(a.data), json.loads(Path(a.truth).read_text(encoding="utf-8")))
    for r in got:
        tb = r.get("table")
        if tb:
            r = {**r, "table": {k: v for k, v in tb.items() if k != "rows"},
                 "table_rows": " ".join(f"{x['s']}:{x['said'] or '-'}{'' if x['ok'] else '!'}"
                                        for x in tb["rows"])}
        print(json.dumps(r, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps(got, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
