"""Signals of the evening's sound, beats and journal lines (card A5, steps 1-6).

`AudioAnalyzer` takes the analysis sound of one source (16 kHz mono) in pieces,
as the capture writes them, and works in that source's own time. The same code
serves the live process and the measuring tool, so the figures are those of
the live path.

- step 1, 10 values per second: `level` (dBFS of the 0.1 s frame), `flux`
  (spectral flux), `bass` 20-150 Hz, `mid` 150-2000 Hz, `high` 2-8 kHz (dB);
- step 2, one value per second on the 5 s ending there: the AST probabilities
  `music`, `speech`, `cheer` (cheering, applause, crowd, clapping) and `singing`;
  the hall index `crowd` is `cheer`;
- step 3, every 1 Hz value of `crowd`, `level` and `bass` is compared with the
  usual level of the 90 s before it, computed only from the past (median and
  spread, `*_dev` in deviations). In the first 90 s the usual level comes from
  the preset if it has one saved; otherwise the crowd is judged on a fixed
  threshold and its lines get a low confidence;
- step 4, the drop: bass back up by at least 6 dB after at least 4 s of low bass;
- step 5, beats: beat_this on 30 s windows, one every 15 s; each window commits
  the beats from where the previous one stopped up to 7.5 s before its end (the
  last window commits to the end), counting the bar on from the previous
  window. A stretch without music is marked without rhythm and keeps no beats;
- step 6, journal lines on changes that matter;
- block A8U, what any concert recording has (no audience needed): every second,
  the 4 s ending there against the 8 s before them: `rise_db` (level, power
  means), `onset_ratio` (mean spectral flux: denser attacks, an instrument
  coming in), `bright_db` (high band minus level: a brighter sound), and
  `above_usual_db` (the 4 s level against the usual level of the past 90 s;
  null while there is no past). Silence (under SILENCE_DB) gives no change.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

SR = 16000
RATE = 10                      # fast values per second
HOP = SR // RATE
N_FFT = 2048
BANDS = {"bass": (20.0, 150.0), "mid": (150.0, 2000.0), "high": (2000.0, 8000.0)}
AST_WINDOW_S = 5.0
BASELINE_S = 90.0              # the usual level: the 90 s before, past only
BASELINE_MIN_S = 20.0          # less past than this: no deviation yet
FLOORS = {"crowd": 0.05, "level": 1.5, "bass": 2.0}  # smallest spread per signal
CROWD_DEV = 2.5                # a hall peak: at least this many deviations
CROWD_MIN = 0.15               # ... and at least this probability of cheering
CROWD_FIXED = 0.30             # first 90 s without a saved usual level
CROWD_END_DEV = 1.5
LEVEL_JUMP_DB = 6.0            # a 3 s level against the 3 s ending 5 s before
DROP_LOW_DB = 6.0              # bass this far under its usual level counts as low
DROP_LOW_S = 4.0
DROP_RISE_DB = 6.0
BEAT_WINDOW_S = 30.0
BEAT_EVERY_S = 15.0
BEAT_GUARD_S = 7.5             # beats this close to a window's end wait for the next one
MUSIC_ON, MUSIC_OFF = 0.30, 0.15
RHYTHM_MIN_BEATS = 8
RHYTHM_MAX_CV = 0.30
TEMPO_CHANGE_BPM = 3.0
SPEECH_ON = 0.5
SINGING_ON, SINGING_OFF = 0.20, 0.08
SAME_KIND_GAP_S = 4.0          # at most one line per kind and reason in this long
CHANGE_NOW_S, CHANGE_BEFORE_S = 4.0, 8.0  # A8U: the 4 s ending at t against the 8 s before
SILENCE_DB = -50.0             # A8U: under this level a window is silence, not music

Classify = Callable[[list[np.ndarray]], dict[str, np.ndarray]]
TrackBeats = Callable[[np.ndarray], tuple[np.ndarray, np.ndarray]]


def mmss(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def num(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def tempo_of(beats: np.ndarray) -> float | None:
    """BPM from the slope of beat time against beat number (finer than the
    median interval, which beat_this gives on a 20 ms grid)."""
    if len(beats) < 4:
        return None
    ib = np.diff(beats)
    med = float(np.median(ib))
    if med <= 0:
        return None
    # beat numbers that allow a missing or doubled beat
    k = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(ib / med)))])
    slope = np.polyfit(k, beats, 1)[0]
    return 60.0 / slope if slope > 0 else None


class PastBaseline:
    """Median and spread of the values of the last BASELINE_S seconds, before t."""

    def __init__(self, floor: float, saved: dict | None = None):
        self.floor = floor
        self.saved = saved  # {"median", "spread"} from a previous run, for the first 90 s
        self.values: deque[tuple[float, float]] = deque()

    def deviation(self, t: float, x: float) -> tuple[float | None, bool]:
        """(deviations, settled): settled when a full 90 s of past (or a saved
        level) is behind it."""
        while self.values and self.values[0][0] < t - BASELINE_S:
            self.values.popleft()
        span = t - self.values[0][0] if self.values else 0.0
        if span < BASELINE_S - 1.0 and self.saved:
            return (x - self.saved["median"]) / max(self.saved["spread"], self.floor), True
        if span < BASELINE_MIN_S:
            return None, False
        v = np.array([y for _, y in self.values])
        med = float(np.median(v))
        spread = max(1.4826 * float(np.median(np.abs(v - med))), self.floor)
        return (x - med) / spread, span >= BASELINE_S - 1.0

    def median(self) -> float | None:
        return float(np.median([y for _, y in self.values])) if self.values else None

    def add(self, t: float, x: float) -> None:
        self.values.append((t, x))

    def summary(self) -> dict | None:
        if not self.values:
            return None
        v = np.array([y for _, y in self.values])
        med = float(np.median(v))
        return {"median": med, "spread": max(1.4826 * float(np.median(np.abs(v - med))), self.floor)}


@dataclass
class Update:
    fast_t0: float | None = None
    fast: dict[str, list[float]] = field(default_factory=dict)
    slow_t0: float | None = None
    slow: dict[str, list[float]] = field(default_factory=dict)
    beats: list[tuple[float, bool]] = field(default_factory=list)   # (source t, downbeat)
    windows: list[dict] = field(default_factory=list)  # {start, end, tempo, rhythm}
    journal: list[dict] = field(default_factory=list)  # {t, kind, text, values, confidence}
    drops: list[float] = field(default_factory=list)

    def empty(self) -> bool:
        return not (self.fast or self.slow or self.beats or self.windows or self.journal)


class AudioAnalyzer:
    def __init__(self, classify: Classify | None = None, track_beats: TrackBeats | None = None,
                 saved: dict | None = None, offset_s: float = 0.0):
        self.classify = classify
        self.track_beats = track_beats
        self.offset_s = offset_s  # only for the minute:second written in the text
        saved = saved or {}
        self.base = {k: PastBaseline(f, saved.get(k)) for k, f in FLOORS.items()}
        self.has_saved = bool(saved.get("crowd"))
        self.t_start: float | None = None
        self.buf = np.zeros(0, np.float32)
        self.buf_t0 = 0.0
        self.next_fast: float | None = None
        self.next_slow: float | None = None
        self.next_beat_end: float | None = None
        self.committed_to: float | None = None
        self.prev_mag: np.ndarray | None = None
        self.fast_hist: deque[tuple[float, float, float]] = deque()  # (t, level dB, bass dB)
        self.feat_hist: deque[tuple[float, float, float, float]] = deque()  # (t, level, flux, high)
        self.slow_hist: deque[tuple[float, dict]] = deque()
        self.last_line: dict[str, float] = {}
        self.crowd_on = False
        self.music_on: bool | None = None
        self.singing_on = False
        self.speech_on = False
        self.rhythm: bool | None = None
        self.tempo: float | None = None
        self.low_bass_since: float | None = None
        self.last_beats: list[tuple[float, bool]] = []
        self.bar_pos = 0            # position in the bar of the last committed beat
        self.bar_len = 4
        freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
        self.band_idx = {k: (freqs >= lo) & (freqs < hi) for k, (lo, hi) in BANDS.items()}
        self.window = np.hanning(HOP).astype(np.float32)

    # ------------------------------------------------------------ input
    @property
    def t_end(self) -> float:
        return self.buf_t0 + len(self.buf) / SR

    def _samples(self, a: float, b: float) -> np.ndarray:
        i, j = int(round((a - self.buf_t0) * SR)), int(round((b - self.buf_t0) * SR))
        return self.buf[max(0, i):max(0, j)]

    def feed(self, t0: float, x: np.ndarray) -> Update:
        x = np.asarray(x, np.float32)
        if self.t_start is None:
            self.t_start = self.buf_t0 = t0
            self.next_fast = t0
            self.next_slow = t0 + AST_WINDOW_S
            self.next_beat_end = t0 + BEAT_WINDOW_S
            self.committed_to = t0
        gap = int(round((t0 - self.t_end) * SR))
        if gap > 0:  # a hole in the capture: silence
            x = np.concatenate([np.zeros(gap, np.float32), x])
        elif gap < 0:
            x = x[-gap:]
        self.buf = np.concatenate([self.buf, x])
        keep = int((BEAT_WINDOW_S + 5) * SR)
        if len(self.buf) > keep:
            self.buf_t0 += (len(self.buf) - keep) / SR
            self.buf = self.buf[-keep:]
        up = Update()
        self._fast(up)
        self._slow(up)
        while self.track_beats and self.next_beat_end <= self.t_end + 1e-6:
            self._beats(up, self.next_beat_end, final=False)
            self.next_beat_end += BEAT_EVERY_S
        return up

    def finish(self) -> Update:
        """End of the sound: the last beats up to the end."""
        up = Update()
        if self.track_beats and self.t_start is not None and self.t_end - self.committed_to > 1.0:
            self._beats(up, self.t_end, final=True)
        return up

    # ------------------------------------------------------------ step 1
    def _fast(self, up: Update) -> None:
        names = ("level", "flux", "bass", "mid", "high")
        out = {k: [] for k in names}
        t0 = None
        while self.next_fast + 1 / RATE <= self.t_end + 1e-9:
            t = self.next_fast
            fr = self._samples(t, t + 1 / RATE)
            if len(fr) < HOP:
                fr = np.pad(fr, (0, HOP - len(fr)))
            rms = float(np.sqrt(np.mean(fr.astype(np.float64) ** 2)))
            mag = np.abs(np.fft.rfft(fr[:HOP] * self.window, N_FFT))
            power = mag ** 2 / (HOP / 2)
            logm = np.log1p(100.0 * mag)
            flux = 0.0 if self.prev_mag is None else float(np.maximum(logm - self.prev_mag, 0).mean())
            self.prev_mag = logm
            vals = {"level": 20 * np.log10(rms + 1e-6), "flux": flux}
            for k, sel in self.band_idx.items():
                vals[k] = 10 * np.log10(power[sel].mean() + 1e-10)
            for k in names:
                out[k].append(round(float(vals[k]), 3))
            if t0 is None:
                t0 = t
            self.fast_hist.append((t, vals["level"], vals["bass"]))
            self.feat_hist.append((t, vals["level"], flux, vals["high"]))
            while self.feat_hist and self.feat_hist[0][0] < t - CHANGE_NOW_S - CHANGE_BEFORE_S - 1:
                self.feat_hist.popleft()
            while self.fast_hist and self.fast_hist[0][0] < t - 12:
                self.fast_hist.popleft()
            self._drop(up, t + 1 / RATE, vals["bass"])
            self.next_fast = round(t + 1 / RATE, 6)
        if t0 is not None:
            up.fast_t0, up.fast = t0, out

    # ------------------------------------------------------------ step 4
    def _drop(self, up: Update, t: float, bass: float) -> None:
        usual = self.base["bass"].median()
        if usual is None or self.base["bass"].values[-1][0] - self.base["bass"].values[0][0] < 30:
            return
        if bass < usual - DROP_LOW_DB:
            if self.low_bass_since is None:
                self.low_bass_since = t
            return
        if self.low_bass_since is not None:
            low_for = t - self.low_bass_since
            before = [b for tt, _, b in self.fast_hist if t - 1.5 <= tt < t - 0.5]
            rise = bass - (float(np.mean(before)) if before else bass)
            if low_for >= DROP_LOW_S and rise >= DROP_RISE_DB and bass >= usual - 2.0:
                up.drops.append(t)
                self._line(up, t, "music", "drop", f"Cădere: basul urcă cu {num(rise, 0)} dB după "
                           f"{num(low_for, 0)} s cu bas scăzut.", {"bass_rise_db": rise,
                                                                   "low_s": low_for}, 0.7)
            if bass >= usual - 2.0 or low_for > 30:
                self.low_bass_since = None

    # ------------------------------------------------------------ steps 2, 3, 6
    def _slow(self, up: Update) -> None:
        ends = []
        while self.next_slow <= self.t_end + 1e-9:
            ends.append(self.next_slow)
            self.next_slow = round(self.next_slow + 1.0, 6)
        if not ends:
            return
        probs = (self.classify([self._samples(e - AST_WINDOW_S, e) for e in ends])
                 if self.classify else None)
        names = ("music", "speech", "cheer", "singing", "crowd", "crowd_dev", "level_1s",
                 "level_dev", "bass_dev", "rise_db", "onset_ratio", "bright_db", "above_usual_db")
        out = {k: [] for k in names}
        for i, e in enumerate(ends):
            p = ({k: float(v[i]) for k, v in probs.items()} if probs
                 else {"music": np.nan, "speech": np.nan, "cheer": np.nan, "singing": np.nan})
            p["crowd"] = p["cheer"]
            sec = [(lv, b) for t, lv, b in self.fast_hist if e - 1.0 <= t < e]
            lv = 10 * np.log10(np.mean([10 ** (x / 10) for x, _ in sec]) + 1e-12) if sec else -120.0
            bass = 10 * np.log10(np.mean([10 ** (b / 10) for _, b in sec]) + 1e-12) if sec else -120.0
            p["level_1s"] = lv
            devs = {}
            for k, x in (("crowd", p["crowd"]), ("level", lv), ("bass", bass)):
                if np.isnan(x):
                    devs[k] = (None, False)
                    continue
                devs[k] = self.base[k].deviation(e, x)
                self.base[k].add(e, x)
            p["crowd_dev"], p["level_dev"], p["bass_dev"] = (devs[k][0] for k in ("crowd", "level", "bass"))
            p.update(self._change(e))
            self.slow_hist.append((e, p))
            while self.slow_hist and self.slow_hist[0][0] < e - 30:
                self.slow_hist.popleft()
            self._rules(up, e, p, devs["crowd"][1])
            for k in names:
                v = p.get(k)
                out[k].append(None if v is None or (isinstance(v, float) and np.isnan(v))
                              else round(float(v), 4))
        up.slow_t0, up.slow = ends[0], out

    def _change(self, e: float) -> dict:
        """A8U: the 4 s ending at e against the 8 s before them (see the module text)."""
        now = [x for x in self.feat_hist if e - CHANGE_NOW_S <= x[0] < e]
        bef = [x for x in self.feat_hist if e - CHANGE_NOW_S - CHANGE_BEFORE_S <= x[0] < e - CHANGE_NOW_S]
        out = {"rise_db": None, "onset_ratio": None, "bright_db": None, "above_usual_db": None}
        if len(now) < CHANGE_NOW_S * RATE * 0.75 or len(bef) < CHANGE_BEFORE_S * RATE * 0.75:
            return out
        pw = lambda v: 10 * np.log10(np.mean([10 ** (x / 10) for x in v]) + 1e-12)  # noqa: E731
        lv_now, lv_bef = pw([x[1] for x in now]), pw([x[1] for x in bef])
        usual = self.base["level"].median()
        if usual is not None and len(self.base["level"].values) >= BASELINE_MIN_S:
            out["above_usual_db"] = float(lv_now - usual)
        if lv_now < SILENCE_DB:
            out.update(rise_db=0.0, onset_ratio=1.0, bright_db=0.0)
            return out
        out["rise_db"] = float(lv_now - lv_bef)
        if lv_bef < SILENCE_DB:  # out of silence: the level says it all, the rest is noise
            out.update(onset_ratio=1.0, bright_db=0.0)
            return out
        out["onset_ratio"] = float(np.mean([x[2] for x in now]) / max(np.mean([x[2] for x in bef]), 1e-3))
        out["bright_db"] = float((pw([x[3] for x in now]) - lv_now) - (pw([x[3] for x in bef]) - lv_bef))
        return out

    def _smooth(self, key: str, e: float, span: float = 3.0) -> float | None:
        v = [p[key] for t, p in self.slow_hist if e - span < t <= e and p.get(key) is not None
             and not np.isnan(p[key])]
        return float(np.mean(v)) if v else None

    def _line(self, up: Update, t: float, kind: str, reason: str, text: str, values: dict,
              conf: float) -> None:
        if t - self.last_line.get(reason, -1e9) < SAME_KIND_GAP_S:
            return
        self.last_line[reason] = t
        up.journal.append({"t": t, "kind": kind, "reason": reason,
                           "text": f"{mmss(t + self.offset_s)} {text}",
                           "values": {k: round(float(v), 3) for k, v in values.items()},
                           "confidence": conf})

    def _rules(self, up: Update, e: float, p: dict, settled: bool) -> None:
        # the hall (steps 3 and 6)
        crowd, dev = p["crowd"], p["crowd_dev"]
        if not np.isnan(crowd):
            if not self.crowd_on:
                if settled and dev is not None and dev >= CROWD_DEV and crowd >= CROWD_MIN:
                    self.crowd_on = True
                    lvl = self._level_change(e)
                    tail = (f"; muzica {'a scăzut' if lvl < 0 else 'a urcat'} cu {num(abs(lvl), 0)} dB"
                            if lvl is not None and abs(lvl) >= LEVEL_JUMP_DB else "")
                    self._line(up, e, "sound", "crowd",
                               f"Sala a urcat cu {num(dev)} abateri peste nivelul ei "
                               f"(urale și aplauze {round(100 * crowd)}%){tail}.",
                               {"crowd_dev": dev, "crowd": crowd, **({"level_change_db": lvl}
                                                                    if tail else {})},
                               0.8)
                elif not settled and crowd >= CROWD_FIXED:
                    self.crowd_on = True  # the first minute without a saved level: a fixed threshold
                    self._line(up, e, "sound", "crowd",
                               f"Urale și aplauze: {round(100 * crowd)}% (prag fix, fără nivelul "
                               "obișnuit încă).", {"crowd": crowd}, 0.3)
            elif (not settled and crowd < CROWD_FIXED / 2) or (settled and dev is not None
                                                               and dev < CROWD_END_DEV):
                self.crowd_on = False
        # the level (step 6: "the music fell by 9 dB")
        lvl = self._level_change(e)
        if lvl is not None and abs(lvl) >= LEVEL_JUMP_DB:
            what = "Sunetul a scăzut" if lvl < 0 else "Sunetul a urcat"
            if self.music_on:
                what = "Muzica a scăzut" if lvl < 0 else "Muzica a urcat"
            self._line(up, e, "sound", "level", f"{what} cu {num(abs(lvl), 0)} dB.",
                       {"level_change_db": lvl, "level_dev": p["level_dev"] or 0.0}, 0.7)
        # music, singing, speech
        music = self._smooth("music", e)
        if music is not None:
            if self.music_on is not True and music >= MUSIC_ON:
                if self.music_on is False:
                    self._line(up, e, "music", "music", "Muzica a pornit.", {"music": music}, 0.7)
                self.music_on = True
            elif self.music_on is not False and music < MUSIC_OFF:
                self.music_on = False
                self._line(up, e, "music", "music", "Muzica s-a oprit.", {"music": music}, 0.7)
        sing = self._smooth("singing", e)
        if sing is not None:
            if not self.singing_on and sing >= SINGING_ON:
                self.singing_on = True
                self._line(up, e, "music", "singing", "Se cântă cu vocea.", {"singing": sing}, 0.6)
            elif self.singing_on and sing < SINGING_OFF:
                self.singing_on = False
                self._line(up, e, "music", "singing", "Vocea s-a oprit.", {"singing": sing}, 0.5)
        speech = self._smooth("speech", e)
        if speech is not None:
            if not self.speech_on and speech >= SPEECH_ON and (music or 0) < MUSIC_ON:
                self.speech_on = True
                self._line(up, e, "speech", "speech", "Se vorbește (fără muzică).",
                           {"speech": speech}, 0.6)
            elif self.speech_on and speech < SPEECH_ON / 2:
                self.speech_on = False

    def _level_change(self, e: float) -> float | None:
        """dB of the 3 s ending at e against the 3 s ending 5 s before."""
        now = [lv for t, lv, _ in self.fast_hist if e - 3 <= t < e]
        before = [lv for t, lv, _ in self.fast_hist if e - 8 <= t < e - 5]
        if len(now) < 20 or len(before) < 20:
            return None
        pw = lambda v: 10 * np.log10(np.mean([10 ** (x / 10) for x in v]) + 1e-12)  # noqa: E731
        return float(pw(now) - pw(before))

    # ------------------------------------------------------------ step 5
    def _music_at(self, t: float) -> float | None:
        """AST music probability of the 5 s window centred on t."""
        best = None
        for e, p in self.slow_hist:
            m = p.get("music", np.nan)
            if not np.isnan(m) and abs(e - AST_WINDOW_S / 2 - t) <= 1.0:
                if best is None or abs(e - AST_WINDOW_S / 2 - t) < best[0]:
                    best = (abs(e - AST_WINDOW_S / 2 - t), m)
        return None if best is None else best[1]

    def _quiet_runs(self, lo: float, hi: float) -> list[tuple[float, float]]:
        """Stretches of at least 3 s inside [lo, hi) where AST hears no music."""
        runs, start = [], None
        grid = np.arange(lo, hi, 1.0)
        for t in grid:
            m = self._music_at(t + 0.5)
            quiet = m is not None and m < MUSIC_OFF
            if quiet and start is None:
                start = t
            elif not quiet and start is not None:
                runs.append((start, t))
                start = None
        if start is not None:
            runs.append((start, hi))
        return [(a, min(b, hi)) for a, b in runs if min(b, hi) - a >= 3.0]

    def _beats(self, up: Update, end: float, final: bool) -> None:
        start = max(self.t_start, end - BEAT_WINDOW_S)
        x = self._samples(start, end)
        b, d = self.track_beats(x)
        b, d = b + start, d + start
        lo = self.committed_to
        hi = end if final else end - BEAT_GUARD_S
        if hi <= lo:
            return
        tempo = tempo_of(b)
        ib = np.diff(b)
        cv = float(np.std(ib) / np.mean(ib)) if len(ib) > 2 else 9.0
        steady = len(b) >= RHYTHM_MIN_BEATS and cv <= RHYTHM_MAX_CV and tempo is not None
        # the stretch, cut where AST hears no music (finer than the 15 s step)
        parts, at = [], lo
        for qa, qb in (self._quiet_runs(lo, hi) if steady else []):
            if qa > at:
                parts.append((at, qa, True))
            parts.append((qa, qb, False))
            at = qb
        if at < hi:
            parts.append((at, hi, steady))
        if len(d) >= 2:
            steps = np.diff(np.searchsorted(b, d))
            if len(steps):
                self.bar_len = int(max(2, min(7, round(float(np.median(steps))))))
        is_down = {float(t) for t in b if len(d) and np.min(np.abs(d - t)) < 0.03}
        period = 60.0 / tempo if tempo else 0.5
        for pa, pb, rhythm in parts:
            new = [float(t) for t in b if pa <= t < pb] if rhythm else []
            if self.last_beats and new and new[0] - self.last_beats[-1][0] < 0.5 * period:
                new = new[1:]  # the same beat seen by both windows
            if new:
                cont = bool(self.last_beats) and new[0] - self.last_beats[-1][0] < 1.5 * period
                if cont:
                    pos = [(self.bar_pos + 1 + i) % self.bar_len for i in range(len(new))]
                    theirs = [q for t, q in zip(new, pos) if t in is_down]
                    # the bar runs on unless all of beat_this's downbeats (3 or more) disagree
                    if len(theirs) >= 3 and len(set(theirs)) == 1 and theirs[0] != 0:
                        pos = [(q - theirs[0]) % self.bar_len for q in pos]
                else:
                    first = next((i for i, t in enumerate(new) if t in is_down), 0)
                    pos = [(i - first) % self.bar_len for i in range(len(new))]
                out = [(round(t, 3), q == 0) for t, q in zip(new, pos)]
                self.bar_pos = pos[-1]
                self.last_beats = (self.last_beats + out)[-16:]
                up.beats += out
            elif not rhythm:
                self.last_beats = []
            up.windows.append({"start": round(pa, 3), "end": round(pb, 3), "rhythm": rhythm,
                               "tempo": round(float(tempo), 2) if rhythm and tempo else None})
            if rhythm and (self.rhythm is not True or self.tempo is None
                           or abs(tempo - self.tempo) >= TEMPO_CHANGE_BPM):
                reason = "Ritm" if self.rhythm is not True else "Tempo nou"
                self._line(up, pa if self.rhythm is False else max(pa, pb - BEAT_GUARD_S),
                           "music", "tempo", f"{reason}: {num(tempo)} BPM, măsură de {self.bar_len}.",
                           {"tempo_bpm": tempo, "bar": self.bar_len}, 0.8)
                self.tempo = tempo
            elif not rhythm and self.rhythm is not False:
                self._line(up, pa, "music", "rhythm", "Fără ritm (nu se taie pe bătăi).",
                           {"music": self._music_at(pa + 0.5) or 0.0}, 0.7)
            self.rhythm = rhythm
        self.committed_to = hi

    def usual_levels(self) -> dict:
        """What a preset can keep for the first 90 s of the next evening."""
        return {k: b.summary() for k, b in self.base.items() if b.summary()}
