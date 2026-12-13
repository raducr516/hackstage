"""AF: a flat picture gets a normal look by itself.

Cinema cameras record a flat "log" picture (lifted blacks, low contrast, little
colour) that a colourist grades afterwards; shown as it is, the clip looks grey
and washed out. Each source is measured once, on a few frames of its archive
(luma percentiles 1 and 99 and the mean saturation, on a small copy); when it is
flat (its blacks lifted and its colour weak) the render stretches its levels
and gives it some colour, with modest limits. A source that already looks normal
is left untouched. No LUT from outside: the correction is computed from the
measurement. The result stays in the evening's meta `looks` (one entry per
source), and the first correction of a source writes a line in the journal.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

GRAB_TIMEOUT_S = 8.0  # a measure that takes longer is dropped (tried again at the next clip)
FRAMES = 6            # frames measured per source, spread over the span given
SMALL_W, SMALL_H = 160, 90  # the measuring copy (its shape does not matter to the measure)
BLACK_LIFTED = 0.08   # luma percentile 1 at or above this: the blacks are lifted (log) ...
SAT_LIFTED = 0.12     # ... with weak colour (max - min of RGB, mean) below this; or:
SPREAD_FLAT = 0.45    # the 1..99 luma spread below this ...
CARD_SPREAD = 0.05    # a range this narrow is one flat colour, not a filmed scene
NO_COLOUR = 0.01      # colour this weak is black and white
SAT_FLAT = 0.08       # ... and very weak colour (a grey picture)
OUT_LO, OUT_HI = 0.03, 0.94   # where the measured 1..99 percentiles are put
MAX_GAIN = 1.9        # the level stretch is at most this
MAX_SAT = 1.7         # the colour boost is at most this
SAT_TARGET = 0.13     # the boost aims at this mean saturation (after the stretch)


def measure_frames(frames: list[np.ndarray]) -> dict:
    """{p1, p99, sat} of RGB frames (uint8 HxWx3)."""
    p1s, p99s, sats = [], [], []
    for f in frames:
        a = f.astype(np.float32) / 255.0
        y = 0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]
        lo, hi = np.percentile(y, [1, 99])
        p1s.append(float(lo))
        p99s.append(float(hi))
        sats.append(float((a.max(-1) - a.min(-1)).mean()))
    return {"p1": round(float(np.median(p1s)), 4), "p99": round(float(np.median(p99s)), 4),
            "sat": round(float(np.median(sats)), 4)}


def is_flat(m: dict) -> bool:
    """Flat as a log picture is: lifted blacks with weak colour, or a narrow range with
    very weak colour. Never a picture without texture (a card, a test pattern: the
    range under CARD_SPREAD) or without any colour (black and white, by intent)."""
    if m["p99"] - m["p1"] < CARD_SPREAD or m["sat"] < NO_COLOUR:
        return False
    return ((m["p1"] >= BLACK_LIFTED and m["sat"] < SAT_LIFTED)
            or (m["p99"] - m["p1"] < SPREAD_FLAT and m["sat"] < SAT_FLAT))


def correction(m: dict) -> dict | None:
    """The levels and colour of a flat source, or None (left untouched)."""
    if not is_flat(m):
        return None
    lo, hi = m["p1"], max(m["p99"], m["p1"] + 0.05)
    gain = (OUT_HI - OUT_LO) / (hi - lo)
    if gain > MAX_GAIN:  # modest: widen the input range around its middle
        mid = (lo + hi) / 2
        half = (OUT_HI - OUT_LO) / MAX_GAIN / 2
        lo, hi, gain = mid - half, mid + half, MAX_GAIN
    sat = min(MAX_SAT, max(1.0, SAT_TARGET / max(m["sat"] * gain, 1e-3)))
    return {"in_lo": round(max(lo, 0.0), 4), "in_hi": round(min(hi, 1.0), 4),
            "gain": round(gain, 3), "saturation": round(sat, 3)}


def filter_for(corr: dict | None) -> str:
    """The ffmpeg filter of a correction ('' when none)."""
    if not corr:
        return ""
    lo, hi = corr["in_lo"], corr["in_hi"]
    lv = ":".join(f"{ch}imin={lo}:{ch}imax={hi}:{ch}omin={OUT_LO}:{ch}omax={OUT_HI}"
                  for ch in "rgb")
    return f"colorlevels={lv},eq=saturation={corr['saturation']}"


def grab(ffmpeg: str, files: list[Path], start: float, end: float, n: int = FRAMES
         ) -> list[np.ndarray]:
    """About n small RGB frames spread over [start, end] (the archive's own times: it
    keeps them, -copyts) of the concatenated files, in one decoding pass."""
    src = "concat:" + "|".join(str(Path(p).resolve()) for p in files)
    span = max(end - start, 0.5)
    run = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-copyts", "-i", src,
                          "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-an",
                          "-vf", f"fps={n / span:.4f},scale={SMALL_W}:{SMALL_H}", "-frames:v", str(n),
                          "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True, timeout=GRAB_TIMEOUT_S)
    raw = run.stdout
    if run.returncode != 0 or not raw:
        return []
    size = SMALL_W * SMALL_H * 3
    return [np.frombuffer(raw[f * size:(f + 1) * size], np.uint8).reshape(SMALL_H, SMALL_W, 3)
            for f in range(len(raw) // size)]


def text_of(name: str, m: dict, corr: dict) -> str:
    f = lambda x: f"{x:.2f}".replace(".", ",")
    return (f"Imaginea sursei „{name}” e plată (negrul la {f(m['p1'])}, albul la {f(m['p99'])}, "
            f"culoarea {f(m['sat'])}): clipurile ei primesc contrast (×{f(corr['gain'])}) și "
            f"culoare (×{f(corr['saturation'])}) la randare.")


def looks_for(conn, ffmpeg: str, cuts, t: float = 0.0) -> dict[str, str]:
    """{source id: ffmpeg filter} for the sources of the render's cuts (CutPlan):
    measured once per source (meta `looks`), the first time on this cut's archive
    span. A measurement that fails leaves the source untouched."""
    from engine.core import db
    try:
        looks = db.get_meta(conn, "looks") or {}
    except Exception:
        looks = {}
    new = {}
    for cp in cuts:
        sid = cp.source.id
        if sid in looks or sid in new:
            continue
        try:
            frames = grab(ffmpeg, cp.span.files, cp.span.src_start, cp.span.src_end)
        except Exception:
            frames = []
        if len(frames) < 2:
            continue
        m = measure_frames(frames)
        new[sid] = {"measure": m, "correction": correction(m), "name": cp.source.name}
    if new:
        try:
            with db.write(conn):
                cur = db.get_meta(conn, "looks") or {}
                for sid, v in new.items():
                    if sid in cur:
                        continue
                    cur[sid] = v
                    if v["correction"]:
                        line = {"t": t, "kind": "system", "source_id": sid,
                                "text": text_of(v["name"], v["measure"], v["correction"]),
                                "values": {"gain": v["correction"]["gain"],
                                           "saturation": v["correction"]["saturation"]},
                                "confidence": 1.0}
                        conn.execute("INSERT INTO journal(data) VALUES (?)", (json.dumps(line),))
                db.set_meta(conn, "looks", cur)
                looks = cur
        except Exception:
            looks = {**looks, **new}
    return {sid: filter_for(v.get("correction")) for sid, v in looks.items()}
