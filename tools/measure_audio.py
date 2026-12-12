"""Card A5 "Gata când", in one command: the probe (and, when it exists, its
truth file with the people's notes) in, the card's figures out.

    .venv/bin/python -m tools.measure_audio PROBE [TRUTH] [--quiet A:B] [--peak T]
        [--out figures.json]

The sound goes through the same analyzer as the live process, in 2 s pieces
as the capture gives them, with the real models (AST, beat_this) from the
local caches. Printed:
- beats from 30 s windows against beat_this on the whole file at once: the
  share within 50 ms (card: at least 90 %);
- tempo: from the windowed beats, from the whole-file beats, and an
  independent estimate (autocorrelation of the onset envelope, no beat_this);
  against the person's count when the truth has `tempo_bpm` (card: 1 BPM);
- hall peaks: for each `crowd_peaks[].t_s` of the truth, the largest deviation
  of the hall index around it (card: at least 2.5) and the delay of its journal
  line at real speed (card: at most 6 s): the 2 s piece holding the line is
  complete, plus one 0.5 s look of the process, plus the measured work;
- the analyser's own journal lines (sound, music, speech); the scene lines
  come from the shots process, so the evening total is counted by ./smoke;
- stretches without rhythm, and the truth's `no_music` stretches covered.
`--quiet A:B` replaces the sound between A and B s with faint room tone (a
constructed pause, when the probe has none); `--peak T` makes the classifier
report cheering from T to T+8 s (a constructed hall peak, when the probe has
no audience). Constructed figures are labelled as such.

The truth format is CONTRACT.md, section 9 (`tempo_bpm`, `crowd_peaks` and
`no_music` are new in 0.6.0).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from engine.capture.evening import resolve_uri
from engine.signals import analyze as an
from engine.signals import models
from engine.signals.__main__ import analyse_file
from engine.sync import core

GOALS = {"beats_50ms": 0.90, "tempo_bpm": 1.0, "crowd_dev": 2.5, "line_delay_s": 6.0,
         "journal": (30, 90)}
POLL_S = 0.5  # the live process looks for new pieces this often


def own_tempo(x: np.ndarray) -> float | None:
    """An estimate that does not use beat_this: the autocorrelation of the onset
    envelope (100 values per second); the best lag between 70 and 180 BPM by the
    sum at 1-4 times the lag, then refined on the peak near 8 times the lag."""
    env = core.onset_envelope(x).astype(np.float64)
    env -= env.mean()
    n = len(env)
    if n < 20 * core.RATE:
        return None
    spec = np.fft.rfft(env, 2 * n)
    ac = np.fft.irfft(np.abs(spec) ** 2)[:n]
    ac /= ac[0] + 1e-12
    lags = np.arange(int(core.RATE * 60 / 180), int(core.RATE * 60 / 70) + 1)

    def at(k):
        return np.interp(k, np.arange(n), ac)
    score = [sum(at(m * k) for m in (1, 2, 3, 4)) for k in lags]
    k = float(lags[int(np.argmax(score))])
    far = 8 * k
    lo, hi = int(far - 0.5 * k / 2), int(far + 0.5 * k / 2)
    if hi + 1 >= n:
        far = 4 * k
        lo, hi = int(far - k / 4), int(far + k / 4)
    j = lo + int(np.argmax(ac[lo:hi + 1]))
    a, b, c = ac[j - 1], ac[j], ac[j + 1]
    den = a - 2 * b + c
    frac = 0.5 * (a - c) / den if den < 0 else 0.0
    mult = round(j / k)
    return 60.0 * core.RATE / ((j + frac) / mult)


class PeakClassifier:
    """The real AST, except that cheering is reported over [t, t + 8) (a
    constructed hall peak); the windows come in order, one per second."""

    def __init__(self, real, peak_t: float):
        self.real, self.t, self.next_end = real, peak_t, an.AST_WINDOW_S

    def __call__(self, windows):
        out = self.real(windows)
        ends = self.next_end + np.arange(len(windows))
        self.next_end += len(windows)
        out["cheer"] = np.where((ends >= self.t + 1) & (ends - an.AST_WINDOW_S < self.t + 8),
                                0.6, out["cheer"])
        return out


def load_truth(path: str | Path | None) -> dict:
    if not path:
        return {}
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("format") not in ("greffier-truth/1", "grefier-truth/1"):
        raise SystemExit(f"{path}: nu e un fișier de adevăr greffier-truth/1")
    return doc


def run(probe: str, truth_path: str | None = None, quiet: tuple[float, float] | None = None,
        peak: float | None = None) -> dict:
    truth = load_truth(truth_path)
    t = time.perf_counter()
    ast, beats = models.ast(), models.beats()
    load_s = time.perf_counter() - t
    x = core.decode(probe)
    if quiet:
        rng = np.random.default_rng(0)
        a, b = (int(v * core.SR) for v in quiet)
        x = x.copy()
        x[a:b] = 0.002 * rng.standard_normal(b - a).astype(np.float32)
    classify = PeakClassifier(ast, peak) if peak is not None else ast
    t = time.perf_counter()
    r = analyse_file(x, classify=classify, track_beats=beats, use_models=False)
    work_s = time.perf_counter() - t
    o: dict = {"probe": probe, "truth": truth_path, "duration_s": round(r["duration_s"], 2),
               "analysis_s": round(work_s, 1), "model_load_s": round(load_s, 1),
               "constructed": {"quiet": quiet, "peak": peak}}
    # beats
    win = np.array([b for b, _ in r["beats"]])
    whole = np.array(r["beats_whole"])
    near = np.array([np.min(np.abs(whole - b)) for b in win]) if len(whole) else np.array([])
    o["beats"] = {"windowed": len(win), "whole_file": len(whole),
                  "within_50ms": round(float((near <= 0.05).mean()), 4) if len(near) else None,
                  "downbeats": sum(1 for _, d in r["beats"] if d)}
    tempi = {"windowed": an.tempo_of(win), "whole_file": an.tempo_of(whole), "own": own_tempo(x)}
    o["tempo_bpm"] = {k: None if v is None else round(v, 2) for k, v in tempi.items()}
    o["tempo_windows"] = [w["tempo"] for w in r["windows"] if w["rhythm"]]
    if truth.get("tempo_bpm"):
        o["tempo_person"] = truth["tempo_bpm"]
        o["tempo_error_bpm"] = round(abs(tempi["windowed"] - truth["tempo_bpm"]), 2)
    # the hall
    dev = np.array([np.nan if v is None else v for v in r["slow"].get("crowd_dev", [])], float)
    t0 = r.get("slow_t0", an.AST_WINDOW_S)
    lines = r["journal"]
    pieces = np.array(r["piece_s"])
    o["crowd"] = {"cheer_max": round(float(np.nanmax(r["slow"]["cheer"])), 4),
                  "crowd_dev_max": round(float(np.nanmax(dev)), 2) if np.isfinite(dev).any() else None}
    peaks = [p["t_s"] for p in truth.get("crowd_peaks", [])] + ([peak] if peak is not None else [])
    o["peaks"] = []
    for p in peaks:
        i0, i1 = int(p - 2 - t0), int(p + 6 - t0)
        d = dev[max(0, i0):max(0, i1) + 1]
        hits = [j for j in lines if j["reason"] == "crowd" and p - 2 <= j["t"] <= p + 6]
        item = {"t_s": p, "constructed": p == peak,
                "crowd_dev": round(float(np.nanmax(d)), 2) if np.isfinite(d).any() else None}
        if hits:
            ready = hits[0]["ready_t"]
            k = int(round(ready / 2.0)) - 1
            item["line"] = hits[0]["text"]
            item["delay_s"] = round(ready - p + POLL_S + float(pieces[min(k, len(pieces) - 1)]), 2)
        o["peaks"].append(item)
    # journal and rhythm
    o["journal_lines"] = len(lines)
    o["journal_by_kind"] = {k: sum(1 for j in lines if j["kind"] == k)
                            for k in ("sound", "music", "speech")}
    o["journal"] = [j["text"] for j in lines]
    o["no_rhythm"] = [(w["start"], w["end"]) for w in r["windows"] if not w["rhythm"]]
    want = [(s["start_s"], s["end_s"]) for s in truth.get("no_music", [])] + ([quiet] if quiet else [])
    o["no_music"] = [{"from_s": a, "to_s": b, "marked_s": round(sum(
        max(0.0, min(b, e) - max(a, s)) for s, e in o["no_rhythm"]), 1)} for a, b in want]
    o["drops"] = [round(d, 1) for d in r["drops"]]
    o["piece_s_max"] = round(float(pieces.max()), 3)
    o["usual_levels"] = r["usual_levels"]
    return o


def report(o: dict) -> tuple[str, bool]:
    ok = lambda b: "da" if b else "NU"  # noqa: E731
    f = lambda x, d=1: "–" if x is None else f"{x:.{d}f}".replace(".", ",")  # noqa: E731
    good = True
    b, tp = o["beats"], o["tempo_bpm"]
    lines = [f"Proba: {o['probe']} ({f(o['duration_s'], 0)} s), adevărul: {o['truth'] or 'lipsește'}; "
             f"analiza {f(o['analysis_s'])} s plus modelele {f(o['model_load_s'])} s"]
    if b["within_50ms"] is not None:
        g = b["within_50ms"] >= GOALS["beats_50ms"]
        good &= g
        lines.append(f"Bătăi pe ferestre de 30 s: {b['windowed']} (pe tot fișierul {b['whole_file']}); "
                     f"la cel mult 50 ms: {f(100 * b['within_50ms'])} %  [cel puțin 90 %: {ok(g)}]")
    lines.append(f"Tempo: {f(tp['windowed'], 2)} BPM din bătăile pe ferestre, {f(tp['whole_file'], 2)} pe tot "
                 f"fișierul, {f(tp['own'], 2)} estimarea proprie (fără beat_this); pe ferestre "
                 f"{f(min(o['tempo_windows'] or [0]))}–{f(max(o['tempo_windows'] or [0]))}")
    if "tempo_person" in o:
        g = o["tempo_error_bpm"] <= GOALS["tempo_bpm"]
        good &= g
        lines.append(f"Numărătoarea omului: {f(o['tempo_person'])} BPM, diferența {f(o['tempo_error_bpm'], 2)}"
                     f"  [cel mult 1 BPM: {ok(g)}]")
    else:
        lines.append("Numărătoarea omului: lipsește (`tempo_bpm` în adevăr); tempoul de mai sus e de verificat bătând din palme")
    c = o["crowd"]
    lines.append(f"Sala: urale și aplauze cel mult {f(100 * c['cheer_max'])} %, abaterea cel mult {f(c['crowd_dev_max'])}")
    if not o["peaks"]:
        lines.append("Vârful sălii: nemăsurat (adevărul nu are `crowd_peaks`)")
    for p in o["peaks"]:
        tag = " (construit)" if p["constructed"] else ""
        g = (p["crowd_dev"] or 0) >= GOALS["crowd_dev"] and p.get("delay_s", 99) <= GOALS["line_delay_s"]
        good &= g
        lines.append(f"Vârful sălii la {f(p['t_s'])} s{tag}: {f(p['crowd_dev'])} abateri, linia după "
                     f"{f(p.get('delay_s'))} s la viteză reală  [≥ 2,5 și ≤ 6 s: {ok(g)}]"
                     + (f" — „{p['line']}”" if p.get("line") else " — nicio linie"))
    lines.append(f"Jurnalul sunetului: {o['journal_lines']} linii ({o['journal_by_kind']}); "
                 "liniile de scenă și totalul serii le numără ./smoke")
    lines.append("Fără ritm: " + (", ".join(f"{f(a)}–{f(b)} s" for a, b in o["no_rhythm"]) or "nicăieri"))
    for q in o["no_music"]:
        g = q["marked_s"] >= 0.5 * (q["to_s"] - q["from_s"])
        good &= g
        lines.append(f"Porțiunea fără muzică {f(q['from_s'])}–{f(q['to_s'])} s: {f(q['marked_s'])} s "
                     f"marcate „fără ritm”  [cel puțin jumătate: {ok(g)}]")
    lines.append(f"Căderi: {o['drops'] or 'niciuna'}; cea mai lungă bucată de 2 s a cerut {f(o['piece_s_max'], 3)} s")
    return "\n".join(lines), good


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.measure_audio")
    ap.add_argument("probe")
    ap.add_argument("truth", nargs="?")
    ap.add_argument("--quiet", help="A:B, a constructed pause (room tone) between A and B s")
    ap.add_argument("--peak", type=float, help="T, a constructed hall peak from T to T+8 s")
    ap.add_argument("--out", help="write the figures as JSON here")
    a = ap.parse_args(argv)
    quiet = tuple(float(v) for v in a.quiet.split(":")) if a.quiet else None
    o = run(resolve_uri(a.probe), resolve_uri(a.truth) if a.truth else None, quiet, a.peak)
    text, good = report(o)
    print(text)
    if a.out:
        Path(a.out).write_text(json.dumps(o, ensure_ascii=False, indent=1))
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
