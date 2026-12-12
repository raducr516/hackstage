"""Sync on sound (card A3, steps 1, 2 and 5).

The onset envelope: spectral flux on 32 log-spaced bands at 100 values per
second, normalised locally. Two envelopes are compared by cross-correlation
through the FFT; the lag is the peak's position refined by a parabola, and the
confidence is the peak divided by the highest value more than 0.5 s away from
it (repetitive music gives false peaks a whole number of bars away, which is
what that second peak catches).

Sign (contract 1): show_t = source_t + offset_s. If `sig` sounds the same as
`ref` `lag_s` seconds later in ref's own time, then
offset_sig = (ref_t0 + lag_s) - sig_t0 + offset_ref.
"""
from __future__ import annotations

import sqlite3
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import uniform_filter1d

from engine.capture.media import ffmpeg_bin

SR = 16000  # the capture's analysis sound
RATE = 100  # envelope values per second
HOP = SR // RATE
N_FFT = 1024
BANDS = 32
F_LO, F_HI = 80.0, 7600.0
EXCLUDE_S = 0.5  # the second peak is looked for farther than this
MAX_CONFIDENCE = 99.0  # no second peak at all: JSON has no infinity
LOCK_CONFIDENCE = 4.0
LOST_CONFIDENCE = 2.0


def _band_matrix() -> np.ndarray:
    """(bins, bands) 0/1 weights; low bands narrower than a bin still get one bin."""
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    edges = np.geomspace(F_LO, F_HI, BANDS + 1)
    m = np.zeros((len(freqs), BANDS), dtype=np.float32)
    for b in range(BANDS):
        sel = (freqs >= edges[b]) & (freqs < edges[b + 1])
        if not sel.any():
            sel[np.argmin(np.abs(freqs - np.sqrt(edges[b] * edges[b + 1])))] = True
        m[sel, b] = 1.0
    return m


_BANDS = _band_matrix()
_WINDOW = np.hanning(N_FFT).astype(np.float32)


def onset_envelope(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Value i describes the sound around i / RATE seconds from the start of x."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR:
        raise ValueError("onset_envelope wants 16 kHz sound (the capture's audio track)")
    n = len(x) // HOP
    if n < 2:
        return np.zeros(max(n, 0), dtype=np.float32)
    pad = np.pad(x, (N_FFT // 2, N_FFT // 2))
    frames = np.lib.stride_tricks.sliding_window_view(pad, N_FFT)[::HOP][:n]
    bands = np.empty((n, BANDS), dtype=np.float32)
    for i in range(0, n, 4096):  # bounded memory on long recordings
        spec = np.abs(np.fft.rfft(frames[i:i + 4096] * _WINDOW, axis=1)).astype(np.float32)
        bands[i:i + 4096] = spec @ _BANDS
    logb = np.log1p(100.0 * bands)
    flux = np.maximum(np.diff(logb, axis=0, prepend=logb[:1]), 0).sum(axis=1)
    # local normalisation: remove the slow level (1 s), divide by the local spread (3 s)
    flux = flux.astype(np.float64)
    e = flux - uniform_filter1d(flux, RATE, mode="nearest")
    # the running mean of e*e can come out a hair below 0 in floating point
    spread = np.sqrt(np.maximum(uniform_filter1d(e * e, 3 * RATE, mode="nearest"), 0.0))
    e = e / (spread + 1e-3 * (spread.mean() + 1e-9))
    return e.astype(np.float32)


def cross_correlation(ref: np.ndarray, sig: np.ndarray) -> np.ndarray:
    """Full cross-correlation through the FFT, with the phase transform (GCC-PHAT):
    the cross-spectrum is divided by its magnitude before going back. Plain
    correlation of onset envelopes has peaks one beat or one bar away almost as
    tall as the true one (measured: ratio 1.3 on a 120 BPM song); whitened, the
    true lag stays a sharp peak (ratio 58) and unrelated songs stay near 1."""
    n = len(ref) + len(sig) - 1
    nfft = 1 << (n - 1).bit_length()
    spec = np.fft.rfft(ref, nfft) * np.conj(np.fft.rfft(sig, nfft))
    spec /= np.abs(spec) + 1e-9
    r = np.fft.irfft(spec, nfft)
    return np.concatenate([r[nfft - (len(sig) - 1):], r[:len(ref)]]) if len(sig) > 1 else r[:len(ref)]


@dataclass
class Match:
    lag_s: float  # where sig starts inside ref, in seconds of ref's envelope
    confidence: float  # main peak / highest value farther than EXCLUDE_S
    peak: float


MIN_FAR_S = 2.0  # fewer lags than this away from the peak: the confidence is 0


def match(ref: np.ndarray, sig: np.ndarray, min_lag_s: float | None = None,
          max_lag_s: float | None = None, inside: bool = False,
          min_overlap_s: float | None = None) -> Match | None:
    """Best lag k (seconds) such that sig[n] lines up with ref[n + k].

    `inside` keeps only lags where sig lies wholly within ref (a clip searched
    in an archive); otherwise at least `min_overlap_s` must overlap (default:
    half of the shorter one, for two whole files)."""
    if len(ref) < RATE or len(sig) < RATE:
        return None
    r = cross_correlation(ref, sig)  # r[j] <-> lag j - (len(sig) - 1)
    lags = np.arange(len(r)) - (len(sig) - 1)
    overlap = np.minimum(len(ref), lags + len(sig)) - np.maximum(0, lags)
    if inside:
        need = len(sig)
    elif min_overlap_s is not None:
        need = min(int(min_overlap_s * RATE), len(sig))
    else:
        need = min(len(ref), len(sig)) // 2
    keep = overlap >= need
    if min_lag_s is not None:
        keep &= lags >= int(np.floor(min_lag_s * RATE))
    if max_lag_s is not None:
        keep &= lags <= int(np.ceil(max_lag_s * RATE))
    if not keep.any():
        return None
    rr = np.where(keep, r, -np.inf)
    j = int(np.argmax(rr))
    peak = float(r[j])
    frac = 0.0
    if 0 < j < len(r) - 1 and keep[j - 1] and keep[j + 1]:
        a, b, c = r[j - 1], r[j], r[j + 1]
        den = a - 2 * b + c
        if den < 0:
            frac = float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))
    far = keep & (np.abs(lags - lags[j]) > EXCLUDE_S * RATE)
    second = float(np.max(r[far])) if far.any() else 0.0
    if peak <= 0 or far.sum() < MIN_FAR_S * RATE:
        conf = 0.0  # nothing to compare the peak with: cannot tell
    elif second <= 0:
        conf = MAX_CONFIDENCE
    else:
        conf = min(peak / second, MAX_CONFIDENCE)
    return Match(lag_s=float((lags[j] + frac) / RATE), confidence=round(float(conf), 3), peak=peak)


def offset_between(ref: np.ndarray, sig: np.ndarray, sr: int = SR,
                   max_lag_s: float | None = None) -> Match | None:
    """Offset of `sig` against `ref` when both start at their own time 0 and ref's
    offset is 0: `lag_s` is then sig's offset_s."""
    lim = max_lag_s
    return match(onset_envelope(ref, sr), onset_envelope(sig, sr),
                 None if lim is None else -lim, lim)


# ---------------------------------------------------------------- reading sound


def decode(path: str | Path, start_s: float | None = None, dur_s: float | None = None) -> np.ndarray:
    """Any file's first sound track as 16 kHz mono float32, through ffmpeg."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error"]
    if start_s is not None:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(path)]
    if dur_s is not None:
        cmd += ["-t", f"{dur_s:.3f}"]
    cmd += ["-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True, timeout=600)
    return np.frombuffer(out.stdout, dtype=np.float32)


def source_audio(conn: sqlite3.Connection, root: Path, source_id: str,
                 src_from: float | None = None, src_to: float | None = None
                 ) -> tuple[float, np.ndarray]:
    """The indexed analysis sound of one source between two source times:
    (source time of the first sample, samples). Holes are silence."""
    q = ("SELECT source_start, source_end, file FROM segments WHERE source_id=? "
         "AND track='audio'")
    args: list = [source_id]
    if src_from is not None:
        q += " AND source_end > ?"
        args.append(src_from)
    if src_to is not None:
        q += " AND source_start < ?"
        args.append(src_to)
    rows = conn.execute(q + " ORDER BY idx", args).fetchall()
    if not rows:
        return 0.0, np.zeros(0, dtype=np.float32)
    t0 = rows[0]["source_start"] if src_from is None else max(src_from, rows[0]["source_start"])
    t1 = rows[-1]["source_end"] if src_to is None else min(src_to, rows[-1]["source_end"])
    buf = np.zeros(max(int(round((t1 - t0) * SR)), 0), dtype=np.float32)
    for r in rows:
        try:
            data, sr = sf.read(str(Path(root) / r["file"]), dtype="float32", always_2d=False)
        except (RuntimeError, OSError):
            continue
        if data.ndim > 1:
            data = data.mean(axis=1)
        at = int(round((r["source_start"] - t0) * SR))
        lo = max(0, -at)
        hi = min(len(data), len(buf) - at)
        if hi > lo:
            buf[at + lo:at + hi] = data[lo:hi]
    return t0, buf
