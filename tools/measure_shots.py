"""Card A4 "Gata când", in one command: a video and its truth file in, the
card's figures out.

    .venv/bin/python -m tools.measure_shots VIDEO TRUTH [--threshold 0.13]
        [--strobe 60:90] [--shots out.json]

By default the video is first turned into the small copy the application
analyses (640 px, 25 fps, the capture's encoder settings; cached in
data/measure/); --direct analyses the file itself. Prints: cuts found (tolerance 0.5 s), false boundaries, angle correct by
duration, and the analysis time (model loading apart). With --strobe A:B it
also lights every third analysis frame between A and B s almost white (a
synthetic strobe, since the footage has none) and counts the boundaries
inside that stretch against the truth's cuts there.

The truth file format is in CONTRACT.md, section 9. Times are seconds from
the start of the video file.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from engine.capture.evening import resolve_uri
from engine.shots import analyze as an
from engine.shots.frames import read_frames

TOLERANCE_S = 0.5
GOALS = {"found": 0.85, "false": 0.15, "angle": 0.80, "seconds": 35.0}
# a human "medium" counts as closeup: the classifier has the card's five classes
TRUTH_ALIASES = {"medium": "closeup"}


def load_truth(path: str | Path) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("format") not in ("greffier-truth/1", "grefier-truth/1"):
        raise SystemExit(f"{path}: nu e un fișier de adevăr greffier-truth/1")
    shots = sorted(doc["shots"], key=lambda s: s["start_s"])
    ends = [s["start_s"] for s in shots[1:]] + [doc["duration_s"]]
    doc["spans"] = [(s["start_s"], e, TRUTH_ALIASES.get(s["angle"], s["angle"]))
                    for s, e in zip(shots, ends)]
    doc["cuts"] = [s["start_s"] for s in shots[1:]]
    return doc


def match_cuts(true: list[float], found: list[float], tol: float = TOLERANCE_S) -> int:
    """One-to-one, closest pairs first."""
    pairs = sorted((abs(a - b), i, j) for i, a in enumerate(true) for j, b in enumerate(found)
                   if abs(a - b) <= tol)
    used_i, used_j, n = set(), set(), 0
    for _, i, j in pairs:
        if i not in used_i and j not in used_j:
            used_i.add(i)
            used_j.add(j)
            n += 1
    return n


def angle_by_duration(truth_spans, shots, step: float = 0.05) -> tuple[float, dict]:
    end = truth_spans[-1][1]
    grid = np.arange(0, end, step)
    t_lab = np.empty(len(grid), object)
    d_lab = np.full(len(grid), "none", object)
    for a, b, lab in truth_spans:
        t_lab[(grid >= a) & (grid < b)] = lab
    for s in shots:
        d_lab[(grid >= s["start"]) & (grid < s["end"])] = s["angle"]
    per = {}
    for lab in sorted(set(t_lab)):
        m = t_lab == lab
        per[lab] = {"seconds": round(float(m.sum() * step), 1),
                    "correct": round(float((d_lab[m] == lab).mean()), 3)}
    return float((t_lab == d_lab).mean()), per


def proxy_copy(video: str) -> Path:
    """The small copy the application analyses (640 px, 25 fps, the capture's own
    encoder settings), made once per video into data/measure/."""
    import subprocess
    from engine.capture import command as cmd
    from engine.capture.media import ffmpeg_bin
    src = Path(video)
    out_dir = Path(__file__).resolve().parents[1] / "data" / "measure"
    out_dir.mkdir(parents=True, exist_ok=True)
    st = src.stat()
    out = out_dir / f"{src.stem}-{st.st_size}-{int(st.st_mtime)}-proxy.mp4"
    if not out.exists():
        tmp = out.with_suffix(".tmp.mp4")
        subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                        "-i", str(src), "-map", "0:v:0", "-an",
                        "-vf", f"scale={cmd.PROXY_WIDTH}:-2,fps={cmd.PROXY_FPS},format=yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                        "-profile:v", "main", "-crf", "26", "-g", str(cmd.PROXY_FPS),
                        str(tmp)], check=True, timeout=600)
        tmp.rename(out)
    return out


def run(video: str, truth_path: str, threshold: float, strobe: tuple[float, float] | None,
        direct: bool = False):
    truth = load_truth(truth_path)
    analysed = video if direct else str(proxy_copy(video))
    t0 = time.monotonic()
    from engine.shots.model import encoder
    enc = encoder()
    classes = an.class_embeddings(enc)
    t_load = time.monotonic() - t0
    t1 = time.monotonic()
    sa = an.ShotAnalyzer(embed=enc.images, classes=classes, threshold=threshold)
    shots = []
    for times, frames in read_frames(analysed):
        if strobe:
            k = np.rint(times * 4).astype(int)
            hit = (times >= strobe[0]) & (times < strobe[1]) & (k % 3 == 0)
            if hit.any():
                frames = frames.copy()
                frames[hit] = (frames[hit] * 0.25 + 255 * 0.75).astype(np.uint8)
        shots += sa.feed(times, frames).closed
    shots += sa.finish().closed
    t_an = time.monotonic() - t1
    det = [{"start": round(s.start, 3), "end": round(s.end, 3), "angle": s.angle,
            "confidence": round(s.confidence, 3)} for s in shots]
    found_cuts = [s["start"] for s in det[1:]]
    m = match_cuts(truth["cuts"], found_cuts)
    acc, per = angle_by_duration(truth["spans"], det)
    out = {
        "video": video, "analysed": "fișierul întreg" if direct else "copia mică (640 px, 25 c/s)",
        "truth": str(truth_path), "threshold": threshold,
        "true_cuts": len(truth["cuts"]), "found_cuts": len(found_cuts), "matched": m,
        "found": round(m / max(1, len(truth["cuts"])), 3),
        "false": round((len(found_cuts) - m) / max(1, len(found_cuts)), 3),
        "angle": round(acc, 3), "angle_by_class": per,
        "analysis_s": round(t_an, 1), "model_load_s": round(t_load, 1),
        "duration_s": truth["duration_s"], "shots": det,
    }
    if strobe:
        a, b = strobe
        inside_true = [c for c in truth["cuts"] if a <= c < b]
        inside_found = [c for c in found_cuts if a <= c < b]
        out["strobe"] = {"from_s": a, "to_s": b, "true_cuts": len(inside_true),
                         "found_cuts": len(inside_found),
                         "matched": match_cuts(inside_true, inside_found),
                         "flashes": int(sum(1 for k in range(int(a * 4), int(b * 4)) if k % 3 == 0))}
    return out


def misses(o: dict) -> list[str]:
    """The card's lines this run does not meet (review A4, no. 5: they fail the command)."""
    out = []
    if o["found"] < GOALS["found"]:
        out.append(f"tăieturi găsite {o['found']:.1%} < 85 %")
    if o["false"] > GOALS["false"]:
        out.append(f"granițe false {o['false']:.1%} > 15 %")
    if o["angle"] < GOALS["angle"]:
        out.append(f"unghi {o['angle']:.1%} < 80 %")
    if o["analysis_s"] > GOALS["seconds"]:
        out.append(f"analiza {o['analysis_s']:.1f} s > 35 s")
    return out


def report(o: dict) -> str:
    ok = lambda b: "da" if b else "NU"  # noqa: E731
    pct = lambda x: f"{x * 100:.1f}".replace(".", ",") + " %"  # noqa: E731
    lines = [
        f"Proba: {o['video']} ({o['duration_s']:.0f} s, analizată {o['analysed']}), "
        f"adevărul: {o['truth']}, prag {o['threshold']}",
        f"Tăieturi găsite (±{TOLERANCE_S} s): {o['matched']} din {o['true_cuts']} = {pct(o['found'])}"
        f"  [cel puțin 85 %: {ok(o['found'] >= GOALS['found'])}]",
        f"Granițe false: {o['found_cuts'] - o['matched']} din {o['found_cuts']} = {pct(o['false'])}"
        f"  [cel mult 15 %: {ok(o['false'] <= GOALS['false'])}]",
        f"Unghi corect pe durată: {pct(o['angle'])}  [cel puțin 80 %: {ok(o['angle'] >= GOALS['angle'])}]",
        "  pe clase (adevăr): " + ", ".join(f"{k} {v['seconds']:g} s → {pct(v['correct'])}"
                                         for k, v in o["angle_by_class"].items()),
        f"Timp de analiză: {o['analysis_s']:.1f} s (plus încărcarea modelului {o['model_load_s']:.1f} s)"
        f"  [cel mult 35 s: {ok(o['analysis_s'] <= GOALS['seconds'])}]",
    ]
    if "strobe" in o:
        s = o["strobe"]
        lines.append(f"Stroboscop sintetic {s['from_s']:g}–{s['to_s']:g} s ({s['flashes']} fulgere): "
                     f"{s['found_cuts']} granițe găsite, {s['true_cuts']} tăieturi adevărate acolo, "
                     f"{s['matched']} potrivite")
    return "\n".join(lines).replace(".0 s", " s")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.measure_shots")
    ap.add_argument("video")
    ap.add_argument("truth")
    ap.add_argument("--threshold", type=float, default=an.CUT_THRESHOLD)
    ap.add_argument("--strobe", help="A:B, synthetic strobe between A and B seconds")
    ap.add_argument("--shots", help="write the detected shots and figures as JSON here")
    ap.add_argument("--direct", action="store_true",
                    help="analyse the file itself, not the small copy the application reads")
    a = ap.parse_args(argv)
    strobe = tuple(float(x) for x in a.strobe.split(":")) if a.strobe else None
    o = run(resolve_uri(a.video), resolve_uri(a.truth), a.threshold, strobe, a.direct)
    print(report(o))
    if a.shots:
        Path(a.shots).write_text(json.dumps(o, ensure_ascii=False, indent=1))
    bad = misses(o)
    if bad:
        print("NU trece fișa A4: " + "; ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
