"""Accuracy of the judge on the labelled frame set (block AV).

    GREFFIER_D8=da .venv/bin/python -m tools.judge_measure [--size 360x640] [--group 17]
    .venv/bin/python -m tools.judge_measure --rescore data/judge/measure-360x640.json

Reads ~/hackstage-date/judge-truth/labels.json, sends the labelled frames
(resized to the frame size) to the configured backend in groups, the way a clip
is sent (one request per group, each frame as its own cut), applies the rule
and prints the three figures of the block: slates flagged, cut heads /
clothing-only frames flagged, good frames rejected. The answers go to
data/judge/measure-<size>.json (ignored by git); --rescore applies the current
rule to such a file without any call.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

from engine.capture.media import ffmpeg_bin
from engine.judge.backend import BackendError, Frame, make_backend
from engine.judge.config import ROOT, load_config
from engine.judge.rules import frame_defects

TRUTH = Path.home() / "hackstage-date" / "judge-truth"


def score(rows: list[dict]) -> dict:
    groups: dict[str, list[bool]] = {"slate": [], "bad_person": [], "good": [], "empty": []}
    for r in rows:
        lab = r["label"]
        if lab == "unclear" or r.get("answers") is None:
            continue
        d = frame_defects(r["answers"])
        r["defects"] = d
        if lab == "slate":
            groups["slate"].append("slate" in d)
        elif lab in ("head_cut", "body_only"):  # head_cut: the class "face cut by the frame" (AJ)
            groups["bad_person"].append(bool(d))
        elif lab == "good":
            groups["good"].append(bool(d))
        elif lab == "empty":
            groups["empty"].append(bool(d))
    return {k: [sum(v), len(v)] for k, v in groups.items()}


def print_score(s: dict) -> None:
    def pct(a, n):
        return f"{a}/{n} = {100 * a / n:.0f} %" if n else "–"
    print(f"clachete semnalate:                 {pct(*s['slate'])}  (cerut: toate)")
    print(f"cap tăiat / doar haine semnalate:   {pct(*s['bad_person'])}  (cerut: ≥ 90 %)")
    print(f"cadre bune respinse:                {pct(*s['good'])}  (cerut: ≤ 10 %)")
    print(f"cadre goale semnalate (în plus):    {pct(*s['empty'])}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", help="LxÎ, implicit din config/judge.json")
    ap.add_argument("--group", type=int, default=17, help="cadre pe cerere")
    ap.add_argument("--rescore")
    ap.add_argument("--tag", default="", help="sufixul fișierului de răspunsuri (AJ: -v3)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    if a.rescore:
        rows = json.loads(Path(a.rescore).read_text())["rows"]
        s = score(rows)
        if a.verbose:
            for r in rows:
                print(r["id"], r["label"], r.get("defects"), r.get("answers"))
        print_score(s)
        new = [r for r in rows if r["id"].startswith("aj-")]
        if new:
            print("cadrele noi (AJ):")
            print_score(score(new))
        return

    cfg = load_config()
    w, h = (map(int, a.size.split("x")) if a.size else (cfg["frame_width"], cfg["frame_height"]))
    labels = [f for f in json.loads((TRUTH / "labels.json").read_text())["frames"]
              if f["label"] != "unclear"]
    # interleave so that every request mixes cameras and classes, like a clip
    n_groups = max(1, -(-len(labels) // a.group))
    groups = [labels[i::n_groups] for i in range(n_groups)]
    backend = make_backend(cfg)
    ok, why = backend.available()
    if not ok:
        raise SystemExit(f"nu se poate întreba: {why}")
    rows, times, cost, usage_sum = [], [], 0.0, {}
    with tempfile.TemporaryDirectory() as d:
        for gi, group in enumerate(groups):
            frames = []
            for i, f in enumerate(group):
                p = Path(d) / f"g{gi}-{i}.jpg"
                subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", str(TRUTH / f["file"]),
                                "-vf", f"scale={w}:{h}", "-q:v", "3", str(p)], check=True)
                frames.append(Frame(i, p))
            t = time.monotonic()
            try:
                ans = backend.ask(frames, 120.0)
                answers = ans.answers
                cost += ans.cost_usd
                for k, v in ans.usage.items():
                    usage_sum[k] = usage_sum.get(k, 0) + v
            except BackendError as e:
                print("cererea", gi + 1, "eroare:", e)
                answers = [None] * len(group)
            times.append(time.monotonic() - t)
            for f, ansr in zip(group, answers):
                rows.append({"id": f["id"], "label": f["label"], "answers": ansr})
    s = score(rows)
    out = ROOT / "data" / "judge" / f"measure-{w}x{h}{a.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"size": [w, h], "requests": len(groups), "seconds": times,
                               "cost_usd": round(cost, 4), "usage": usage_sum, "score": s,
                               "rows": rows}, ensure_ascii=False, indent=1))
    if a.verbose:
        for r in rows:
            print(r["id"], r["label"], r.get("defects"), r["answers"])
    print(f"mărimea {w}×{h}: {len(rows)} cadre în {len(groups)} cereri, "
          f"{', '.join(f'{x:.1f}' for x in times)} s pe cerere, {cost:.4f} $, {usage_sum}")
    print_score(s)
    new = [r for r in rows if r["id"].startswith("aj-")]
    if new:
        print("cadrele noi (AJ):")
        print_score(score(new))
    print(out)


if __name__ == "__main__":
    main()
