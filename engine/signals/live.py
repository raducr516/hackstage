"""The sound process (card A5): reads the analysis sound of the reference source
(the evening's clock, usually the desk mix) as it is indexed, and writes audio
signals, beats, `sound`/`music`/`speech` journal lines and the potential curve.

Everything is computed in the reference's source time and stored that way
(signals as `signal_chunks`, beats in `beats`, journal lines with `source_t`);
readers add the current offset. The potential curve is the evening's own
series (`source_id` = "" in `signal_chunks`) on the show clock, because it
mixes sound and the video signals of every source.
"""
from __future__ import annotations

import json
import os
import time

import numpy as np
import soundfile as sf

from engine.capture.evening import Evening
from engine.core import constructed
from engine.core import contract as c
from engine.core import db
from engine.journal import store as journal_store
from engine.signals import analyze as an
from engine.signals import potential as pot

JUMP_S = float(os.environ.get("GREFFIER_JUMP_S", "15"))  # A13: further behind: jump to the present
KEEP_S = 2.0
BATCH_SEGMENTS = 8  # 2 s audio segments per pass
READ_TRIES = 3      # passes a segment may fail to read before it is skipped (review A5, no. 4)
EVENING = ""        # signal_chunks.source_id of the evening-wide series


def reference(ev: Evening) -> c.Source | None:
    return next((s for s in ev.sources() if s.sync_reference), None)


class AudioWatcher:
    def __init__(self, ev: Evening, classify: an.Classify | None = None,
                 track_beats: an.TrackBeats | None = None, use_models: bool = True):
        self.ev = ev
        self.classify, self.track_beats, self.use_models = classify, track_beats, use_models
        self.analyzer: an.AudioAnalyzer | None = None
        self.ref_id: str | None = None
        self.next_idx = 0
        self.done = False
        self.cfg = pot.load_config()
        self.pot_next: float | None = None
        # A12 (review A8U): music parts per second, indexed from the series origin
        # (the first sample's fractional show time), so an offset of +0.5 s keeps
        # 11.5 and 12.5 apart
        self.parts: dict[int, dict] = {}
        self.parts_origin: float | None = None
        self.drops: list[float] = []       # show times
        self.audio_end_show: float | None = None
        self.read_fails: dict[int, int] = {}  # segment idx -> passes it failed to read
        self.lag = 0.0  # A13: seconds of indexed sound not analysed yet

    # ------------------------------------------------------------ setup
    def _setup(self, ref: c.Source) -> None:
        if self.use_models:
            from engine.signals import models
            self.classify = self.classify or models.ast()   # once per process
            self.track_beats = self.track_beats or models.beats()
        preset = db.get_meta(self.ev.conn, "preset") or {}
        prog = (db.get_meta(self.ev.conn, "audio_progress") or {}).get(ref.id, {})
        self.next_idx = prog.get("next_idx", 0)
        classify = self.classify
        hall = constructed.spans(preset).get("hall")
        if hall and classify is not None:  # a constructed hall peak (A6), named in the preset
            classify = constructed.HallClassifier(classify, hall, an.AST_WINDOW_S, None)
        self.analyzer = an.AudioAnalyzer(classify, self.track_beats,
                                         saved=preset.get("usual_levels"), offset_s=ref.offset_s)
        self.ref_id = ref.id

    # ------------------------------------------------------------ one pass
    def step(self) -> int:
        ref = reference(self.ev)
        if ref is None or (self.done and ref.id == self.ref_id):
            return 0
        if self.analyzer is None or self.ref_id != ref.id:
            self.done = False  # A13: the next recording of a playlist
            self._setup(ref)
        self._catch_up(ref)
        rows = self.ev.conn.execute(
            "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
            "AND track='audio' AND idx>=? ORDER BY idx LIMIT ?",
            (ref.id, self.next_idx, BATCH_SEGMENTS)).fetchall()
        n = 0
        for r in rows:
            if r["idx"] != self.next_idx and n:
                break
            if n and self._catch_up(ref):  # A13: a pause in the middle of a batch
                break
            try:
                x, sr = sf.read(str(self.ev.root / r["file"]), dtype="float32", always_2d=False)
            except (RuntimeError, OSError):
                # review A5, no. 4: an indexed segment is complete, so a few failed
                # passes mean it is lost. It is skipped with a journal line; the next
                # one keeps its own source time (the analyzer fills the hole with silence).
                k = self.read_fails[r["idx"]] = self.read_fails.get(r["idx"], 0) + 1
                if k < READ_TRIES:
                    break  # next pass
                self._skip(ref, r)
                self.next_idx = r["idx"] + 1
                n += 1
                continue
            if x.ndim > 1:
                x = x.mean(axis=1)
            hc = self.analyzer.classify
            if isinstance(hc, constructed.HallClassifier) and hc.next_end is None:
                hc.next_end = r["source_start"] + an.AST_WINDOW_S  # the analyzer's first window
            self._write(ref, self.analyzer.feed(r["source_start"], x))
            self.next_idx = r["idx"] + 1
            n += 1
        if n:
            prog = db.get_meta(self.ev.conn, "audio_progress") or {}
            prog[ref.id] = {"next_idx": self.next_idx}
            db.set_meta(self.ev.conn, "audio_progress", prog)
        elif not rows and ref.capture_state in ("ended", "failed"):
            # done only when nothing indexed is left, not when a read just failed
            self._write(ref, self.analyzer.finish())
            self._potential(final=True)
            db.set_meta(self.ev.conn, "usual_levels", self.analyzer.usual_levels())
            self.done = True
        self._potential()
        return n

    def _catch_up(self, ref: c.Source) -> bool:
        """A13: more than JUMP_S of indexed sound not analysed: jump to the present
        (the analyzer treats the gap as a hole) and say so in the journal."""
        conn = self.ev.conn
        last = conn.execute("SELECT end_t FROM segments WHERE source_id=? AND track='audio' "
                            "ORDER BY idx DESC LIMIT 1", (ref.id,)).fetchone()
        nxt = conn.execute("SELECT idx, start_t FROM segments WHERE source_id=? AND track='audio' "
                           "AND idx>=? ORDER BY idx LIMIT 1", (ref.id, self.next_idx)).fetchone()
        # behind the capture and behind the clock (sound indexed in bulk, as in a
        # replay without a running clock, is not "late")
        self.lag = 0.0 if last is None or nxt is None else max(
            0.0, min(last["end_t"], self.ev.now_t()) - nxt["start_t"])
        # JUMP_S is real seconds: at x4 the analysis may be 60 s of show behind
        if self.lag <= JUMP_S * max(1.0, self.ev.speed()) or \
                getattr(ref.capture_state, "value", ref.capture_state) != "running":
            return False  # only while the capture runs: what is recorded already waits its turn
        to = conn.execute("SELECT idx, start_t FROM segments WHERE source_id=? AND track='audio' "
                          "AND idx>? AND start_t >= ? ORDER BY idx LIMIT 1",
                          (ref.id, self.next_idx, float(last["end_t"]) - KEEP_S - 0.1)).fetchone()
        if to is None:
            return False
        a = f"{float(nxt['start_t']):.1f}".replace(".", ",")
        b = f"{float(to['start_t']):.1f}".replace(".", ",")
        with db.write(conn):
            self.ev.journal(f"Analiza sunetului rămăsese cu {self.lag:.0f} s în urmă; a sărit la "
                            f"prezent. Golul {a}–{b} s nu a fost analizat.", ref.id,
                            gap_s=round(float(to["start_t"]) - float(nxt["start_t"]), 2))
        self.next_idx = int(to["idx"])
        prog = db.get_meta(conn, "audio_progress") or {}
        prog[ref.id] = {"next_idx": self.next_idx}
        db.set_meta(conn, "audio_progress", prog)
        self.lag = 0.0
        return True

    def lag_s(self) -> float | None:
        return None if self.analyzer is None else round(self.lag, 1)

    # ------------------------------------------------------------ writing
    def _skip(self, ref: c.Source, r) -> None:
        span = f"{r['source_start']:.1f}–{r['source_end']:.1f}".replace(".", ",")
        with db.write(self.ev.conn):
            journal_store.append(
                self.ev.conn, "system",
                f"Sunetul sursei „{ref.name}”: segmentul {r['idx']} ({span} s din sursă) "
                "nu se poate citi; sărit, golul se analizează ca liniște.",
                t=r["source_start"] + ref.offset_s, source_id=ref.id,
                values={"gap_s": r["source_end"] - r["source_start"]})
        self.read_fails.pop(r["idx"], None)
        print(f"sunet: segmentul {r['idx']} nu se poate citi; sărit", flush=True)

    def _write(self, ref: c.Source, up: an.Update) -> None:
        if up.empty() and not up.drops:
            return
        off = ref.offset_s
        conn = self.ev.conn
        with db.write(conn):
            for t0, data, dt in ((up.fast_t0, up.fast, 1 / an.RATE), (up.slow_t0, up.slow, 1.0)):
                if t0 is None or not data:
                    continue
                # deviations are 0 until 20 s of past exist; AST names without AST are left out
                clean = {k: [0.0 if v is None else v for v in vals] for k, vals in data.items()
                         if k.endswith("_dev") or any(v is not None for v in vals)}
                conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) "
                             "VALUES (?,?,?,?)", (ref.id, float(t0), dt, json.dumps(clean)))
            conn.executemany("INSERT OR IGNORE INTO beats(source_id, source_t, downbeat) "
                             "VALUES (?,?,?)", [(ref.id, t, int(d)) for t, d in up.beats])
            for w in up.windows:
                conn.execute("INSERT INTO beat_windows(source_id, source_start, source_end, tempo, "
                             "rhythm) VALUES (?,?,?,?,?)",
                             (ref.id, w["start"], w["end"], w["tempo"], int(w["rhythm"])))
            for j in up.journal:
                journal_store.append(conn, j["kind"], j["text"], t=j["t"] + off, source_id=ref.id,
                                     source_t=j["t"], values=j["values"],
                                     confidence=j["confidence"])
        if up.slow_t0 is not None:
            raw_names = ("rise_db", "onset_ratio", "bright_db", "above_usual_db")
            for i, (cd, ld) in enumerate(zip(up.slow.get("crowd_dev", []), up.slow.get("level_dev", []))):
                raw = {k: (up.slow.get(k) or [None] * (i + 1))[i] for k in raw_names}
                self._keep_part(up.slow_t0 + i, off, {
                    "crowd": cd or 0.0, "level": ld or 0.0, **pot.music_parts(raw, self.cfg)})
        self.drops += [t + off for t in up.drops]
        self.audio_end_show = self.analyzer.t_end + off

    def _keep_part(self, source_t: float, off: float, part: dict) -> None:
        t = float(source_t) + float(off)
        if self.parts_origin is None:
            self.parts_origin = t
        self.parts[int(round(t - self.parts_origin))] = part

    def _part_at(self, t: float) -> dict:
        return self.parts.get(int(np.floor(t - (self.parts_origin or 0.0) + 1e-9)), {})

    def _parts_start(self) -> float | None:
        if not self.parts:
            return None
        return (self.parts_origin or 0.0) + min(self.parts)

    # ------------------------------------------------------------ step 7
    CHUNK_REACH_S = 120.0  # a video chunk never spans more than this (8 s batches, a buffer)

    def _video(self, a: float, b: float) -> tuple[dict, list]:
        """Video signals (motion, flash) of every source with picture on the show
        clock in [a, b], and the crowd shots there. Review A5, no. 3: the
        reference counts too (an edited broadcast is a single source, so it is the
        reference), and chunks are chosen by their show time, so a camera with a
        large negative offset is not left out. The reference's sound chunks have no
        `flash` and are skipped."""
        rows = self.ev.conn.execute(
            "SELECT c.source_id, c.source_t0 + COALESCE(s.offset_s, 0) AS t0, c.dt, c.data "
            "FROM signal_chunks c JOIN sources s ON s.id = c.source_id "
            "WHERE c.source_id != ? AND c.source_t0 + COALESCE(s.offset_s, 0) <= ? "
            "AND c.source_t0 + COALESCE(s.offset_s, 0) >= ?",
            (EVENING, b + 1, a - 1 - self.CHUNK_REACH_S)).fetchall()
        series: dict[str, list] = {}
        for r in rows:
            d = json.loads(r["data"])
            if "flash" not in d:
                continue
            t0 = r["t0"]
            n = len(d["flash"])
            if t0 + n * r["dt"] < a - 1 or t0 > b:
                continue
            series.setdefault(r["source_id"], []).append((t0, r["dt"], d))
        crowd = self.ev.conn.execute(
            "SELECT source_id, start_t, end_t FROM shots WHERE angle='crowd' AND end_t > ? "
            "AND start_t < ?", (a - 1, b + 1)).fetchall()
        return series, [tuple(x) for x in crowd]

    def _potential(self, final: bool = False) -> None:
        if self.audio_end_show is None:
            return
        end = self.audio_end_show - (0.0 if final else 1.0)
        if self.pot_next is None:
            start = self._parts_start()
            self.pot_next = float(np.ceil((end if start is None else start) * 2) / 2)
        if end < self.pot_next:
            return
        ts = np.arange(self.pot_next, end + 1e-9, pot.DT)
        if not len(ts):
            return
        series, crowd_shots = self._video(ts[0], ts[-1])
        out = []
        for t in ts:
            p = dict(self._part_at(t))
            p["drop"] = (self.cfg.get("drop_value", 3.0)
                         if any(0 <= t - d < self.cfg.get("drop_hold_s", 4.0) for d in self.drops) else 0.0)
            flash, motion, stage = 0.0, 0.0, 0.0
            for sid, chunks in series.items():
                in_crowd = any(s == sid and a <= t < b for s, a, b in crowd_shots)
                for t0, dt, d in chunks:
                    i = int((t - t0) / dt)
                    j = int((t + pot.DT - t0) / dt)
                    if j <= 0 or i >= len(d["flash"]):
                        continue
                    i = max(i, 0)
                    flash = max(flash, max(d["flash"][i:j] or [0.0]))
                    if in_crowd and "motion" in d:
                        motion = max(motion, max(d["motion"][i:j] or [0.0]) - 1.0)
                    elif "motion" in d and d["motion"][i:j]:
                        # A8U: motion on stage (the slot's mean over its shot's usual), capped;
                        # it adds to the music, it never makes a moment alone
                        stage = max(stage, float(np.mean(d["motion"][i:j])) - 1.0)
            p["flash"], p["crowd_motion"] = flash, motion
            p["stage_motion"] = min(max(stage, 0.0), self.cfg.get("music", {}).get("stage_motion_max", 2.0))
            out.append(pot.combine(p, self.cfg))
        with db.write(self.ev.conn):
            self.ev.conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) "
                                 "VALUES (?,?,?,?)", (EVENING, float(ts[0]), pot.DT,
                                                      json.dumps({"potential": out})))
        self.pot_next = float(ts[-1] + pot.DT)

    # ------------------------------------------------------------ loop
    def run(self, interval_s: float = 0.5) -> None:
        from engine.capture.evening import playlist_pending
        from engine.core import heartbeat
        while True:
            n = self.step()
            heartbeat.beat(self.ev.conn, "audio", lag_s=self.lag_s())
            if db.get_meta(self.ev.conn, "started_epoch") is None or \
                    (self.done and not playlist_pending(self.ev.conn)):
                return
            if n == 0:
                time.sleep(interval_s)


def enabled() -> bool:
    return os.environ.get("GREFFIER_AUDIO", "1") != "0"
