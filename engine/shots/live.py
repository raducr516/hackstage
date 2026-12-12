"""The shots process (card A4): reads the small copy of every source with
picture as it is indexed, and writes shots, video signals, thumbnails and
`scene` journal lines into the evening's database.

Everything is computed in source time. Show times are written as source time +
the source's offset at that moment; when the sync changes an offset later,
`Evening.set_sync` moves the shots like the segments, and signals are put on
the show clock when they are read.
"""
from __future__ import annotations

import json
import os
import subprocess
import time

import numpy as np

from engine.capture.evening import Evening, current_item_ids
from engine.capture.media import ffmpeg_bin
from engine.core import constructed
from engine.core import contract as c
from engine.core import db
from engine.journal import store as journal_store
from engine.shots import analyze as an
from engine.shots.frames import FPS, FrameReadError, read_frames

JUMP_S = float(os.environ.get("GREFFIER_JUMP_S", "15"))  # A13: further behind: jump to the present
KEEP_S = 2.0            # A13: what is analysed before the present after a jump
BATCH_SEGMENTS = 8      # at most this many proxy segments (1 s each) per read
MAX_READ_FAILURES = 3   # review A4, no. 2: then the first segment of the batch is given up
CLASSIFIED = {"unknown", "broadcast"}  # other declared angles skip CLIP


def thumbnail_path(root, shot_id: str):
    return root / "shots" / f"{shot_id}.jpg"


def write_jpeg(frame: np.ndarray, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frame.shape[:2]
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                    "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "pipe:0", "-frames:v", "1",
                    "-q:v", "4", str(path)], input=np.ascontiguousarray(frame).tobytes(),
                   check=True, timeout=20)


class SourceState:
    def __init__(self, src: c.Source, analyzer: an.ShotAnalyzer, next_idx: int, n_shots: int):
        self.id = src.id
        self.analyzer = analyzer
        self.next_idx = next_idx
        self.n_shots = n_shots
        self.done = False
        self.failures = 0  # reads of the batch at next_idx that failed in a row


class ShotsWatcher:
    def __init__(self, ev: Evening, encoder=None):
        self.ev = ev
        self.encoder = encoder
        self.classes = None
        self.states: dict[str, SourceState] = {}
        self.lags: dict[str, float] = {}  # A13: seconds of capture not analysed yet, per source

    # ------------------------------------------------------------ setup
    def _needs_clip(self, src: c.Source) -> bool:
        return getattr(src.angle, "value", src.angle) in CLASSIFIED

    def _ensure_model(self) -> None:
        if self.classes is None:
            if self.encoder is None:
                from engine.shots.model import encoder
                self.encoder = encoder()  # once per process
            self.classes = an.class_embeddings(self.encoder)

    def _state(self, src: c.Source) -> SourceState:
        st = self.states.get(src.id)
        if st is None:
            progress = (db.get_meta(self.ev.conn, "shots_progress") or {}).get(src.id, {})
            declared = None if self._needs_clip(src) else getattr(src.angle, "value", src.angle)
            if declared is None:
                self._ensure_model()
            # a restarted process drops the open shot and goes on from where it stopped
            self.ev.conn.execute("DELETE FROM shots WHERE source_id=? AND open=1", (src.id,))
            sa = an.ShotAnalyzer(embed=self.encoder.images if declared is None else None,
                                 classes=self.classes, declared_angle=declared,
                                 regions=src.avoid_regions,
                                 continuous=bool(getattr(src, "continuous", False)))
            st = SourceState(src, sa, progress.get("next_idx", 0), progress.get("n_shots", 0))
            self.states[src.id] = st
        return st

    # ------------------------------------------------------------ one pass
    def step(self, only: set[str] | None = None) -> int:
        """Analyse what is new on every source (or only on `only`, A12: a camera
        added after the evening's shots process ended); returns the number of
        segments read."""
        rows = {r["id"]: r["media"] for r in self.ev.conn.execute("SELECT id, media FROM sources")}
        total = 0
        for src in self.ev.sources():
            if rows.get(src.id) != "av" or src.capture_state in ("refused",):
                continue
            if only is not None and src.id not in only:
                continue
            st = self._state(src)
            if st.done:
                continue
            st = self._catch_up(src, st)
            segs = self.ev.conn.execute(
                "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
                "AND track='proxy' AND idx>=? ORDER BY idx LIMIT ?",
                (src.id, st.next_idx, BATCH_SEGMENTS)).fetchall()
            run = []
            for r in segs:
                if run and r["idx"] != run[-1]["idx"] + 1:
                    break
                run.append(r)
            if run:
                self._analyse(src, st, run)
                total += len(run)
            elif src.capture_state in ("ended", "failed"):
                self._write(src, st, st.analyzer.finish())
                st.done = True
                self._save_progress(st)
        return total

    def _behind(self, source_id: str, next_idx: int, track: str = "proxy") -> tuple[float, dict | None]:
        """Seconds of indexed capture not analysed yet, and the newest segment."""
        last = self.ev.conn.execute(
            "SELECT idx, start_t, end_t FROM segments WHERE source_id=? AND track=? "
            "ORDER BY idx DESC LIMIT 1", (source_id, track)).fetchone()
        nxt = self.ev.conn.execute(
            "SELECT start_t FROM segments WHERE source_id=? AND track=? AND idx>=? "
            "ORDER BY idx LIMIT 1", (source_id, track, next_idx)).fetchone()
        if last is None or nxt is None:
            return 0.0, None
        # behind the capture and behind the clock (segments indexed in bulk without a
        # running clock are not "late")
        return max(0.0, min(float(last["end_t"]), self.ev.now_t()) - float(nxt["start_t"])), dict(last)

    def _catch_up(self, src: c.Source, st: SourceState) -> SourceState:
        """A13: more than JUMP_S behind the capture, the analysis jumps to the present:
        the open shot closes, the gap stays unanalysed and a system line says so."""
        behind, last = self._behind(src.id, st.next_idx)
        self.lags[src.id] = behind
        # JUMP_S is real seconds: at x4 the analysis may be 60 s of show behind
        if behind <= JUMP_S * max(1.0, self.ev.speed()) or last is None or \
                getattr(src.capture_state, "value", src.capture_state) != "running":
            return st  # only while the capture runs
        to = self.ev.conn.execute(
            "SELECT idx, start_t FROM segments WHERE source_id=? AND track='proxy' AND idx>=? "
            "AND start_t >= ? ORDER BY idx LIMIT 1",
            (src.id, st.next_idx, float(last["end_t"]) - KEEP_S - 0.1)).fetchone()
        if to is None or to["idx"] <= st.next_idx:
            return st
        frm = self.ev.conn.execute("SELECT start_t FROM segments WHERE source_id=? AND track='proxy' "
                                   "AND idx>=? ORDER BY idx LIMIT 1", (src.id, st.next_idx)).fetchone()
        self._write(src, st, st.analyzer.finish())
        st.next_idx = int(to["idx"])
        self._save_progress(st)
        a = f"{float(frm['start_t']):.1f}".replace(".", ",")
        b = f"{float(to['start_t']):.1f}".replace(".", ",")
        with db.write(self.ev.conn):
            self.ev.journal(f"Analiza imaginii pe „{src.name}” rămăsese cu {behind:.0f} s în urmă; "
                            f"a sărit la prezent. Golul {a}–{b} s nu a fost analizat.", src.id,
                            gap_s=round(float(to["start_t"]) - float(frm["start_t"]), 2))
        self.lags[src.id] = 0.0
        del self.states[src.id]
        return self._state(src)

    def lag_s(self) -> float | None:
        current = current_item_ids(self.ev.conn)
        vals = [v for k, v in self.lags.items() if current is None or k in current]
        return round(max(vals), 1) if vals else None

    def _analyse(self, src: c.Source, st: SourceState, run) -> None:
        """Decode the whole batch first; only a batch that decoded is analysed and
        only then does the progress move (review A4, no. 2). A batch that keeps
        failing gives up its first segment (a line in the journal) and goes on."""
        url = "concat:" + "|".join(str(self.ev.root / r["file"]) for r in run)
        t0 = run[0]["source_start"]
        span = run[-1]["source_end"] - t0
        try:
            got = list(read_frames(url, t0=t0, chunk=10 ** 6))
        except FrameReadError as exc:
            st.failures += 1
            if st.failures < MAX_READ_FAILURES:
                return
            bad = run[0]
            span_txt = f"{bad['source_start']:.1f}–{bad['source_end']:.1f}".replace(".", ",")
            with db.write(self.ev.conn):
                self.ev.journal(f"Copia mică a sursei „{src.name}”: segmentul {bad['idx']} "
                                f"({span_txt} s din sursă) nu se poate citi; sărit.", src.id)
            print(f"secvențe: {exc}", flush=True)
            st.failures = 0
            st.next_idx = bad["idx"] + 1
            self._save_progress(st)
            return
        st.failures = 0
        strobe = constructed.spans(db.get_meta(self.ev.conn, "preset")).get("strobe")
        for times, frames in got:
            if strobe:  # a constructed strobe (A6), named in the preset
                frames = constructed.strobe(times, frames, strobe)
            keep = times < t0 + span - 1e-6
            self._write(src, st, st.analyzer.feed(times[keep], frames[keep]))
        st.next_idx = run[-1]["idx"] + 1
        self._save_progress(st)

    def _save_progress(self, st: SourceState) -> None:
        prog = db.get_meta(self.ev.conn, "shots_progress") or {}
        prog[st.id] = {"next_idx": st.next_idx, "n_shots": st.n_shots}
        db.set_meta(self.ev.conn, "shots_progress", prog)

    # ------------------------------------------------------------ writing
    def _shot_id(self, st: SourceState, shot: an.Shot) -> str:
        sid = getattr(shot, "id", None)
        if sid is None:
            st.n_shots += 1
            sid = shot.id = f"{st.id}-{st.n_shots:04d}"
        return sid

    def _write(self, src: c.Source, st: SourceState, up: an.Update) -> None:
        conn = self.ev.conn
        with db.write(conn):
            off = conn.execute("SELECT offset_s FROM sources WHERE id=?",
                               (src.id,)).fetchone()[0] or 0.0
            seq = conn.execute("SELECT COALESCE(MAX(updated_seq), 0) FROM shots").fetchone()[0]
            shots = list(up.closed) + ([up.open] if up.open is not None else [])
            for s in shots:
                sid = self._shot_id(st, s)
                thumb = None
                if s.closed and s.thumb is not None:
                    write_jpeg(s.thumb, thumbnail_path(self.ev.root, sid))
                    thumb = f"/media/shots/{sid}.jpg"
                if not s.closed and self.classes is not None and s.n:
                    angle, conf = an.classify(s.emb_sum / s.n, self.classes)  # provisional
                else:
                    angle, conf = s.angle, s.confidence
                seq += 1
                conn.execute(
                    "INSERT INTO shots(id, source_id, source_start, source_end, start_t, end_t, "
                    "angle, confidence, open, thumbnail, updated_seq) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET source_start=excluded.source_start, "
                    "source_end=excluded.source_end, start_t=excluded.start_t, end_t=excluded.end_t, "
                    "angle=excluded.angle, confidence=excluded.confidence, open=excluded.open, "
                    "thumbnail=COALESCE(excluded.thumbnail, shots.thumbnail), "
                    "updated_seq=excluded.updated_seq",
                    (sid, src.id, s.start, s.end, s.start + off, s.end + off, angle,
                     max(0.0, min(1.0, conf)), 0 if s.closed else 1, thumb, seq))
            # one chunk per run of consecutive frames: the signals wait for the shot
            # boundaries (review A4, no. 4), so one update can span a capture hole
            breaks = [0] + [i for i in range(1, len(up.t))
                            if up.t[i] - up.t[i - 1] > 1.5 / FPS] + [len(up.t)]
            for a, b in zip(breaks, breaks[1:]):
                if b <= a:
                    continue
                data = {"motion": up.motion[a:b], "light": up.light[a:b],
                        "flash": up.flash[a:b], "warm": up.warm[a:b]}
                conn.execute(
                    "INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES (?,?,?,?)",
                    (src.id, float(up.t[a]), 1 / FPS,
                     json.dumps({k: [round(float(x), 4) for x in v] for k, v in data.items()})))
            for j in up.journal:  # source time kept: read back with the offset of then
                journal_store.append(conn, "scene", j["text"], t=j["t"] + off, source_id=src.id,
                                     source_t=j["t"], angle=j.get("angle"), values=j["values"],
                                     confidence=j["confidence"])

    # ------------------------------------------------------------ loop
    def run(self, interval_s: float = 0.5) -> None:
        from engine.capture.evening import playlist_pending
        from engine.core import heartbeat
        while True:
            n = self.step()
            if db.get_meta(self.ev.conn, "started_epoch") is None:
                return
            sources = self.ev.sources()
            av = [s for s in sources if self._has_picture(s) and s.capture_state != "refused"]
            heartbeat.beat(self.ev.conn, "shots", lag_s=self.lag_s())
            if not any(s.capture_state in ("starting", "running") for s in sources) and \
                    all(s.id in self.states and self.states[s.id].done for s in av) and \
                    not playlist_pending(self.ev.conn):
                return
            if n == 0:
                time.sleep(interval_s)

    def _has_picture(self, src: c.Source) -> bool:
        row = self.ev.conn.execute("SELECT media FROM sources WHERE id=?", (src.id,)).fetchone()
        return row is not None and row["media"] == "av"


def enabled() -> bool:
    return os.environ.get("GREFFIER_SHOTS", "1") != "0"
