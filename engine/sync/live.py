"""Sync during the evening and alignment of a given file (card A3, steps 3-6).

Every 10 s of show clock, for every source that is not the reference, the
last 30 s of its analysis sound are searched in the reference's sound. A
source locks when two measurements in a row agree within 20 ms with
confidence >= 4; only then is its offset written (with Evening.set_sync,
which moves the show times of its indexed segments in the same transaction).
It is lost when the confidence falls below 2 three times in a row; the offset
stays as it was. Until a lock nothing is invented: the offset stays the
preset's. Drift is the offset measured in the last minute minus the one in
the first minute, written to the journal when the capture is over.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.core import db
from engine.sync import core

EVERY_S = 10.0  # show clock
WINDOW_S = 30.0
MIN_WINDOW_S = 10.0  # less sound than this: wait
MIN_OVERLAP_S = 20.0  # of the 30 s window, inside the reference's sound
ALIGN_FOUND = 2.5  # a given file counts as found from here. Measured in A3, 20 s clips:
# real related 6.1-8.2, unrelated 1.02-1.15; generated drums related 2.9-3.5, unrelated <= 1.4
TOLERANCE_S = 0.020
LOCKED_SEARCH_S = 10.0  # once locked, look this far around the current offset
STEP_BACK_S = 10.0  # while searching: earlier windows, this much further back each
SEARCH_BACK_S = 600.0  # while searching: at most this much of the reference
LOST_AFTER = 3
ENDED_TRIES = 2  # AFE: unlocked measurements after its end that make a source fill footage


def _fmt(x: float, digits: int = 3) -> str:
    return f"{x:+.{digits}f}".replace(".", ",")


@dataclass
class Track:
    last_eval_t: float | None = None
    last: tuple[float, float] | None = None  # previous (offset, confidence)
    low_in_a_row: int = 0
    history: list[tuple[float, float, float]] = field(default_factory=list)  # (t, offset, conf)
    good_until: float | None = None  # source time where the last window with conf >= 2 ended
    search_from: float | None = None  # after a loss: acquisition looks only at sound after this
    ended_tries: int = 0  # AFE: measurements after the source's end that did not lock


class SyncWatcher:
    def __init__(self, ev: Evening):
        self.ev = ev
        self.tracks: dict[str, Track] = {}

    def reference(self) -> c.Source | None:
        for s in self.ev.sources():
            if s.sync_reference:
                return s
        return None

    # ------------------------------------------------------------ one measurement

    def measure(self, src: c.Source, ref: c.Source) -> tuple[float, float, float] | None:
        """(offset_s, confidence, show time of the window end) for src, or None.

        A source ahead of the reference (its live edge sounds what the
        reference plays only later, e.g. a camera started 60 s further into
        the song) has no overlap at its live edge. So the window is not
        always the latest 30 s: once locked, it ends where the reference's
        sound ends under the current offset; while searching, windows stepping
        back from the live edge by STEP_BACK_S are tried until one reaches
        the lock confidence (review A3, finding 4)."""
        conn, root = self.ev.conn, self.ev.root
        first, last = conn.execute("SELECT MIN(source_start), MAX(source_end) FROM segments "
                                   "WHERE source_id=? AND track='audio'", (src.id,)).fetchone()
        ref_end = conn.execute("SELECT MAX(source_end) FROM segments WHERE source_id=? "
                               "AND track='audio'", (ref.id,)).fetchone()[0]
        if last is None or ref_end is None:
            return None
        track = self.tracks.setdefault(src.id, Track())
        if src.sync_state == "locked":
            # Review A5, no. 2: a locked source is judged only on its current sound
            # against the reference under the current offset, low confidence or not.
            # The search through history is for acquisition only: there, old sound
            # that still matches would reset the count of low measurements and keep
            # a source that switched to unrelated sound locked for ever.
            # the reference's sound ends here in this source's own time
            end = min(last, ref_end + ref.offset_s - src.offset_s)
            s0, sig = core.source_audio(conn, root, src.id, end - WINDOW_S, end)
            if len(sig) < MIN_WINDOW_S * core.SR:
                return None
            win_end_show = s0 + len(sig) / core.SR + src.offset_s
            lo = s0 + src.offset_s - LOCKED_SEARCH_S - ref.offset_s  # reference source time
            hi = win_end_show + LOCKED_SEARCH_S - ref.offset_s
            r0, ref_sound = core.source_audio(conn, root, ref.id, lo, hi)
            if len(ref_sound) < MIN_WINDOW_S * core.SR:
                return None
            m = core.match(core.onset_envelope(ref_sound), core.onset_envelope(sig),
                           min_overlap_s=min(MIN_OVERLAP_S, len(sig) / core.SR))
            if m is None:
                return None
            return (r0 + m.lag_s) - s0 + ref.offset_s, m.confidence, win_end_show
        r0, ref_sound = core.source_audio(conn, root, ref.id, ref_end - SEARCH_BACK_S, ref_end)
        if len(ref_sound) < MIN_WINDOW_S * core.SR:
            return None
        # after a loss, only sound from after the last good window can lock it again
        since = max(first, last - SEARCH_BACK_S, track.search_from or first)
        s0, sound = core.source_audio(conn, root, src.id, since, last)
        if len(sound) < MIN_WINDOW_S * core.SR:
            return None
        ref_env, env = core.onset_envelope(ref_sound), core.onset_envelope(sound)
        win, step, shortest = (int(x * core.RATE) for x in (WINDOW_S, STEP_BACK_S, MIN_WINDOW_S))
        best = None
        for e in range(len(env), shortest - 1, -step):
            b = max(0, e - win)
            if e - b < shortest:
                break
            # at the live edge a source ahead of the reference is not wholly in it yet
            m = core.match(ref_env, env[b:e], min_overlap_s=min(MIN_OVERLAP_S, (e - b) / core.RATE))
            if m is None:
                continue
            got = ((r0 + m.lag_s) - (s0 + b / core.RATE) + ref.offset_s, m.confidence,
                   s0 + e / core.RATE + src.offset_s)
            if best is None or got[1] > best[1]:
                best = got
            if m.confidence >= core.LOCK_CONFIDENCE:
                break
        return best

    # ------------------------------------------------------------ the rules

    def step(self, now_t: float | None = None, force: bool = False) -> int:
        """Measure the sources that are due; returns how many were measured."""
        now = self.ev.now_t() if now_t is None else now_t
        ref = self.reference()
        if ref is None:
            return 0
        done = 0
        from engine.capture.evening import current_item_ids
        current = current_item_ids(self.ev.conn)  # A13: only the recording now playing
        for src in self.ev.sources():
            if src.sync_reference or src.capture_state not in ("running", "ended", "failed"):
                continue
            if src.fill:  # AFE: fill footage is never aligned on sound
                continue
            if current is not None and src.id not in current:
                continue
            if not src.has_audio and src.capture_state in ("running", "ended"):
                self.ev.mark_fill(src.id, "nu are pistă de sunet")
                continue
            track = self.tracks.setdefault(src.id, Track())
            if not force and track.last_eval_t is not None and now - track.last_eval_t < EVERY_S:
                continue
            got = self.measure(src, ref)
            track.last_eval_t = now
            state = getattr(src.sync_state, "value", src.sync_state)
            ref_done = getattr(ref.capture_state, "value", ref.capture_state) in ("ended", "failed")
            if src.capture_state == "ended" and ref_done and state == "searching" and \
                    got is not None and got[1] < core.LOST_CONFIDENCE:
                # AFE: its whole sound and the evening's are in, it never locked, and its
                # sound is clearly nowhere in the evening's (confidence under 2, twice): another moment of
                # the night; it becomes fill footage. A take too short to measure is not
                # judged here (the preset marks it, `prepare_media --fill`)
                track.ended_tries += 1
                if track.ended_tries >= ENDED_TRIES:
                    self.ev.mark_fill(src.id, "sunetul ei nu se găsește în sunetul serii")
                    continue
            if got is None:
                continue
            done += 1
            self.apply(src, track, *got)
        return done

    def apply(self, src: c.Source, track: Track, offset: float, conf: float, at_t: float) -> None:
        track.history.append((at_t, offset, conf))
        prev, track.last = track.last, (offset, conf)
        agree = (prev is not None and conf >= core.LOCK_CONFIDENCE
                 and prev[1] >= core.LOCK_CONFIDENCE and abs(offset - prev[0]) <= TOLERANCE_S)
        track.low_in_a_row = track.low_in_a_row + 1 if conf < core.LOST_CONFIDENCE else 0
        state = src.sync_state.value if hasattr(src.sync_state, "value") else src.sync_state
        if conf >= core.LOST_CONFIDENCE and state == "locked":
            track.good_until = at_t - src.offset_s  # the window's end, in source time
        if agree and (state != "locked" or abs(offset - src.offset_s) > TOLERANCE_S):
            self.ev.set_sync(src.id, offset_s=round(offset, 4), confidence=conf, state="locked")
            verb = "s-a prins" if state != "locked" else "și-a corectat decalajul"
            self.ev.journal(f"Sursa „{src.name}” {verb}: decalaj {_fmt(offset)} s, "
                            f"încredere {_fmt(conf, 1).lstrip('+')}.", src.id,
                            offset_s=round(offset, 4), confidence=conf)
        elif state == "locked" and track.low_in_a_row >= LOST_AFTER:
            track.search_from = (track.good_until if track.good_until is not None
                                 else at_t - src.offset_s - WINDOW_S)
            track.last = None  # a new lock needs two agreeing measurements of new sound
            self.ev.set_sync(src.id, confidence=conf, state="lost")
            self.ev.journal(f"Sursa „{src.name}” și-a pierdut sincronizarea (încredere sub 2 "
                            f"de {LOST_AFTER} ori la rând); decalajul rămâne {_fmt(src.offset_s)} s.",
                            src.id, confidence=conf)
        else:
            self.ev.set_sync(src.id, confidence=conf)

    # ------------------------------------------------------------ drift and report

    def drift(self, source_id: str) -> float | None:
        """Offset in the last minute minus offset in the first minute (confident ones)."""
        h = [(t, o) for t, o, conf in self.tracks.get(source_id, Track()).history
             if conf >= core.LOCK_CONFIDENCE]
        if len(h) < 2:
            return None
        t_first, t_last = h[0][0], h[-1][0]
        first = [o for t, o in h if t <= t_first + 60]
        last = [o for t, o in h if t >= t_last - 60]
        if t_last - t_first < 60:
            return None
        return float(np.median(last) - np.median(first))

    def report(self) -> dict:
        out = {}
        for s in self.ev.sources():
            if s.sync_reference:
                continue
            h = self.tracks.get(s.id, Track()).history
            d = self.drift(s.id)
            out[s.id] = {"offset_s": s.offset_s, "state": getattr(s.sync_state, "value", s.sync_state),
                         "confidence": s.sync_confidence, "measurements": len(h),
                         "drift_s": None if d is None else round(d, 4)}
            if d is not None:
                ms = round(d * 1000)
                self.ev.journal(f"Deriva sursei „{s.name}”: {_fmt(ms, 0) if ms else '0'} ms între primul "
                                "și ultimul minut.", s.id, drift_ms=round(d * 1000, 1))
        db.set_meta(self.ev.conn, "sync_report", out)
        return out

    def run(self, interval_s: float = 0.5) -> dict:
        """Until the capture is over, then one last measurement and the report."""
        from engine.capture.evening import playlist_pending
        from engine.core import heartbeat
        while True:
            self.step()
            heartbeat.beat(self.ev.conn, "sync")
            if db.get_meta(self.ev.conn, "started_epoch") is None:
                return {}
            if not any(s.capture_state in ("starting", "running") for s in self.ev.sources()) \
                    and not playlist_pending(self.ev.conn):
                self.step(force=True)
                return self.report()
            time.sleep(interval_s)


# ---------------------------------------------------------------- a given file


def align_samples(clip: np.ndarray, ref: np.ndarray, ref_t0_show: float) -> dict | None:
    """Where `clip` (16 kHz) sounds inside `ref` (16 kHz, starting at show time
    `ref_t0_show`): {start_t, end_t, confidence, found}."""
    m = core.match(core.onset_envelope(ref), core.onset_envelope(clip), inside=True)
    if m is None:
        return None
    start = ref_t0_show + m.lag_s
    return {"start_t": round(start, 3), "end_t": round(start + len(clip) / core.SR, 3),
            "confidence": m.confidence, "found": m.confidence >= ALIGN_FOUND}


def align_file(ev: Evening, path: str | Path) -> dict | None:
    """Card A3, step 5: a short clip's sound searched in the whole archive of the
    reference source; the result is its coverage on the show clock."""
    ref = next((s for s in ev.sources() if s.sync_reference), None)
    if ref is None:
        return None
    r0, ref_sound = core.source_audio(ev.conn, ev.root, ref.id)
    out = align_samples(core.decode(path), ref_sound, r0 + ref.offset_s)
    if out is not None:
        out["reference_id"] = ref.id
    return out


def spawn_args() -> list[str]:
    import sys
    return [sys.executable, "-m", "engine.sync", "watch"]


def enabled() -> bool:
    return os.environ.get("GREFFIER_SYNC", "1") != "0"
