"""Server in live mode: reads the evening's SQLite database, holds no state.

Stopping and restarting it loses nothing: the capture keeps writing, and every
request reads the database again.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from fastapi import Body, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from engine.capture import uploads as up_store
from engine.capture.evening import Evening, data_dir, now_iso
from engine.core import contract as c
from engine.core import db
from engine.core.fixtures import load_profiles
from engine.chat import store as chat_store
from engine.journal import store as journal_store
from engine.queue import store
from engine.render.clip import ClipError, archive_span, default_interval
from engine.render.tools import RenderToolsError, check_render_tools

MEDIA_TYPES = {".ts": "video/mp2t", ".wav": "audio/wav"}
CLIP_MEDIA_TYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg"}
ROOT = Path(__file__).resolve().parents[2]


SIGNAL_UNITS = {"motion": "x mediana secvenței", "light": "0..1", "flash": "0..1",
                "warm": "0..1", "level": "dBFS", "flux": "", "bass": "dB", "mid": "dB",
                "high": "dB", "music": "0..1", "speech": "0..1", "cheer": "0..1",
                "singing": "0..1", "crowd": "0..1", "crowd_dev": "abateri", "level_1s": "dBFS",
                "level_dev": "abateri", "bass_dev": "abateri", "potential": "0..1"}


def state_sound(view):
    got = sound_now(view.ev.conn)
    return None if got is None else got.model_dump(mode="json")


def sound_now(conn):
    from engine.capture import sound
    got = sound.current(conn)
    return None if got is None else c.EveningSound.model_validate(got)


def shot_model(r) -> c.Shot:
    return c.Shot(id=r["id"], source_id=r["source_id"], start_t=round(r["start_t"], 3),
                  end_t=round(r["end_t"], 3), angle=r["angle"],
                  confidence=round(r["confidence"], 3), thumbnail=r["thumbnail"],
                  open=bool(r["open"]))


def segment_model(row: dict) -> c.Segment:
    return c.Segment(source_id=row["source_id"], index=row["idx"], start_t=row["start_t"],
                     end_t=row["end_t"], file=f"/media/{row['file']}", track=row["track"])


class LiveView:
    """Read-only view of an evening; a fresh connection per server process."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())
        self.ev = Evening(self.root)  # decides ownership before writing anything (A5 nr. 1)

    def clock(self) -> c.ShowClock:
        preset = db.get_meta(self.ev.conn, "preset") or {}
        name = preset.get("name") if isinstance(preset, dict) else None
        return c.ShowClock(mode="live", now_t=self.ev.now_t(), speed=self.ev.speed(),
                           started_at=db.get_meta(self.ev.conn, "started_at", "") or "",
                           name=name or None)

    def journal(self, after_seq: int = 0) -> list[c.JournalLine]:
        """Show times of source lines resolved with the current offsets (A5)."""
        return journal_store.lines(self.ev.conn, after_seq)

    def processes(self) -> list[c.ProcessStatus]:
        running = self.ev.running_pids()
        state = "running" if running else "stopped"
        msg = f"{len(running)} surse în captură" if running else "nicio sursă în captură"
        job = self.render_job()
        from engine.render.live import edits_without_clip
        waiting = len(edits_without_clip(self.ev.conn))  # A8: edits still on their way to the queue
        rpid = self.ev.worker_pid("render")
        after = f"; la rând: {waiting} montaje" if waiting else ""
        render = (c.ProcessStatus(name="render", state="running", pid=job["pid"],
                                  message=f"{job['clip_id']} în lucru{after}") if job
                  else c.ProcessStatus(name="render", state="idle", pid=rpid,
                                       message=("procesul de randare așteaptă montaje" if rpid
                                                else "niciun clip în lucru") + after))
        sources = self.ev.sources()
        locked = sum(1 for s in sources if s.sync_state == "locked" and not s.sync_reference)
        others = sum(1 for s in sources if not s.sync_reference)
        sync_pid = self.ev.sync_pid()
        shots_pid = self.ev.shots_pid()
        audio_pid = self.ev.worker_pid("audio")
        tempo = self.ev.conn.execute("SELECT tempo FROM beat_windows WHERE rhythm=1 "
                                     "ORDER BY rowid DESC LIMIT 1").fetchone()
        n_shots = self.ev.conn.execute("SELECT COUNT(*) FROM shots WHERE open=0").fetchone()[0]
        analysis = c.ProcessStatus(
            name="analysis", state="running" if sync_pid or shots_pid or audio_pid else "idle",
            pid=shots_pid or audio_pid or sync_pid,
            message=f"sincronizare pe sunet: {locked} din {others} surse prinse; "
                    f"secvențe: {n_shots}; sunet: "
                    + (f"{tempo[0]:.1f} BPM".replace(".", ",") if tempo else "fără tempo încă"))
        brain_pid = self.ev.worker_pid("brain")
        rows = [m.status for m in self.moments()]
        cost = self.cost()
        mode = {"local": "scor local", "recorded": "răspunsuri înregistrate",
                "live": "apeluri reale"}.get(cost.mode, cost.mode)
        n_answers = self.ev.conn.execute("SELECT COUNT(*) FROM editor_calls").fetchone()[0]
        brain = c.ProcessStatus(
            name="brain", state="running" if brain_pid else "idle", pid=brain_pid,
            message=f"faze: {sum(1 for x in rows if x != 'dropped')} "
                    f"({rows.count('ready')} gata, {rows.count('pending')} în așteptare); "
                    f"Redactor: {mode}, {n_answers} răspunsuri")
        rows = [c.ProcessStatus(name="capture", state=state, message=msg), analysis, brain, render,
                c.ProcessStatus(name="server", state="running", pid=os.getpid(), message="mod live")]
        return [self._with_beats(p) for p in rows]

    PROCESS_PARTS = {"capture": ("capture",), "analysis": ("sync", "shots", "audio"),
                     "brain": ("brain",), "render": ("render",), "server": ("server",)}

    def _with_beats(self, p: c.ProcessStatus) -> c.ProcessStatus:
        """A13: heartbeat, lag and restarts of the processes behind one row of the bar.
        A process that should run but whose pid is gone shows `failed` until the
        supervisor brings it back."""
        from engine.core import heartbeat as hb
        from engine.core.procs import process_stamp
        beats = hb.rows(self.ev.conn)
        parts = [beats[n] for n in self.PROCESS_PARTS[p.name] if n in beats]
        if not parts:
            return p
        live = [b for b in parts if b["state"] == "running"]
        dead = [b for b in live if b["pid"] and process_stamp(b["pid"]) is None]
        restarts = sum(int(b["restarts"] or 0) for b in parts)
        lags = [b["lag_s"] for b in live if b["lag_s"] is not None]
        oldest = min((b["beat_epoch"] for b in live), default=max(b["beat_epoch"] for b in parts))
        out = p.model_copy()
        out.heartbeat_at = hb.iso(oldest)
        out.lag_s = max(lags) if lags else None
        out.restarts = restarts
        extra = []
        if any(b["state"] == "failed" for b in parts):
            out.state = "failed"
            extra.append(next(b["message"] for b in parts if b["state"] == "failed"))
        elif dead and p.name != "server":
            out.state = "failed"
            extra.append("s-a oprit; supraveghetorul îl repornește")
        if out.lag_s is not None and out.lag_s > 3:
            extra.append(f"în urmă cu {out.lag_s:.0f} s")
        if restarts:
            extra.append(f"reporniri: {restarts}")
        if extra:
            out.message = "; ".join([out.message, *extra]) if out.message else "; ".join(extra)
        return out

    def render_job(self) -> dict | None:
        """The clip being rendered now, if its worker is alive (same pid and start
        time as the process the server started)."""
        return store.render_busy(self.ev.conn)

    def supervise_render(self) -> bool:
        """Clean up after a worker that died without doing it (SIGKILL): its
        temporary folder goes, its ffmpeg is stopped (review A2, no. 1).
        Returns True when there was something to clean."""
        job = db.get_meta(self.ev.conn, "render_job")
        if not job or self.render_job() is not None:
            return False
        store.sweep_temp(self.root)
        db.set_meta(self.ev.conn, "render_job", None)
        return True

    def shots(self, after_seq: int = 0) -> list[c.Shot]:
        rows = self.ev.conn.execute(
            "SELECT * FROM shots WHERE updated_seq > ? AND source_id IN (SELECT id FROM sources) "
            "ORDER BY start_t, id", (after_seq,)).fetchall()
        return [shot_model(r) for r in rows]

    def shots_seq(self) -> int:
        return self.ev.conn.execute("SELECT COALESCE(MAX(updated_seq), 0) FROM shots").fetchone()[0]

    def signals(self, after_rowid: int = 0) -> c.Signals:
        """Video signals per source on the show clock (source time + current offset).
        With `after_rowid`, only the chunks written since, one series per chunk."""
        offsets = {s.id: s.offset_s for s in self.ev.sources()}
        rows = self.ev.conn.execute(
            "SELECT rowid, * FROM signal_chunks WHERE rowid > ? ORDER BY source_id, source_t0",
            (after_rowid,)).fetchall()
        if after_rowid:
            return c.Signals(series=[
                c.SignalSeries(name=k, unit=SIGNAL_UNITS.get(k, ""), source_id=r["source_id"] or None,
                               t0=round(r["source_t0"] + offsets.get(r["source_id"], 0.0), 4),
                               dt=r["dt"], values=v)
                for r in rows for k, v in json.loads(r["data"]).items()])
        joined: dict[tuple[str, str], dict] = {}
        for r in rows:
            for k, v in json.loads(r["data"]).items():
                cur = joined.setdefault((r["source_id"], k), {"t0": r["source_t0"], "dt": r["dt"],
                                                              "values": []})
                start = round((r["source_t0"] - cur["t0"]) / cur["dt"])
                if start > len(cur["values"]):  # a hole in the analysis: zeros
                    cur["values"] += [0.0] * (start - len(cur["values"]))
                cur["values"] = cur["values"][:max(start, 0)] + v
        return c.Signals(series=[
            c.SignalSeries(name=k, unit=SIGNAL_UNITS.get(k, ""), source_id=sid or None,
                           t0=round(d["t0"] + offsets.get(sid, 0.0), 4), dt=d["dt"],
                           values=d["values"])
            for (sid, k), d in joined.items()])

    def signals_rowid(self) -> int:
        return self.ev.conn.execute(
            "SELECT COALESCE(MAX(rowid), 0) FROM signal_chunks").fetchone()[0]

    def beats(self) -> list[c.Beats]:
        """Beats per source on the show clock (A5): committed beats, the stretches
        analysed so far, the latest tempo and the stretches without rhythm."""
        offs = journal_store.offsets(self.ev.conn)
        out = []
        for (sid,) in self.ev.conn.execute("SELECT DISTINCT source_id FROM beat_windows"):
            off = offs.get(sid, 0.0)
            wins = self.ev.conn.execute(
                "SELECT source_start, source_end, tempo, rhythm FROM beat_windows WHERE source_id=? "
                "ORDER BY source_start", (sid,)).fetchall()
            rows = self.ev.conn.execute("SELECT source_t, downbeat FROM beats WHERE source_id=? "
                                        "ORDER BY source_t", (sid,)).fetchall()
            tempo = next((w["tempo"] for w in reversed(wins) if w["rhythm"]), None)
            no_rhythm: list[dict] = []
            for w in wins:
                if w["rhythm"]:
                    continue
                if no_rhythm and abs(no_rhythm[-1]["end_t"] - (w["source_start"] + off)) < 1e-3:
                    no_rhythm[-1]["end_t"] = round(w["source_end"] + off, 3)
                else:
                    no_rhythm.append({"start_t": round(w["source_start"] + off, 3),
                                      "end_t": round(w["source_end"] + off, 3)})
            out.append(c.Beats(
                source_id=sid, window={"start_t": round(wins[0]["source_start"] + off, 3),
                                       "end_t": round(wins[-1]["source_end"] + off, 3)},
                tempo_bpm=tempo, beats=[round(r["source_t"] + off, 3) for r in rows],
                downbeats=[round(r["source_t"] + off, 3) for r in rows if r["downbeat"]],
                no_rhythm=no_rhythm))
        return out

    def beats_rowid(self) -> int:
        return self.ev.conn.execute(
            "SELECT COALESCE(MAX(rowid), 0) FROM beat_windows").fetchone()[0]

    def clips(self) -> list[c.Clip]:
        return store.list_clips(self.ev.conn)

    def moments(self, after_seq: int = 0) -> list[c.Moment]:
        """A6: the brain's moments, in the order they were found."""
        return [c.Moment.model_validate_json(r["data"]) for r in self.ev.conn.execute(
            "SELECT data FROM moments WHERE updated_seq > ? ORDER BY created_seq", (after_seq,))]

    def edits(self, after_seq: int = 0) -> list[c.Edit]:
        """A7: the edits the brain made, in the order they were made."""
        from engine.edit.data import edits
        return edits(self.ev.conn, after_seq)

    def edits_seq(self) -> int:
        from engine.edit.data import edits_seq
        return edits_seq(self.ev.conn)

    def moments_seq(self) -> int:
        return self.ev.conn.execute("SELECT COALESCE(MAX(updated_seq), 0) FROM moments").fetchone()[0]

    def cost(self) -> c.Cost:
        from engine.moments.live import cost_state
        return cost_state(self.ev.conn)

    def state(self, track: str | None = None) -> c.State:
        """Everything from one SQLite snapshot (review A3, no. 5): an offset committed
        while the state is read cannot give old source offsets with segments
        already moved. Inside the WebSocket's snapshot it reuses that one."""
        if self.ev.conn.in_transaction:
            return self._state(track)
        with db.snapshot(self.ev.conn):
            return self._state(track)

    def _state(self, track: str | None) -> c.State:
        sources = self.ev.sources()
        journal = self.journal()
        return c.State(
            contract_version=c.CONTRACT_VERSION, clock=self.clock(), sources=sources,
            segments=[segment_model(r) for r in self.ev.segments(track=track)],
            shots=self.shots(), journal=journal, moments=self.moments(), edits=self.edits(),
            clips=self.clips(), profiles=load_profiles(), beats=self.beats(),
            signals=self.signals(), chat=chat_store.chat(self.ev.conn), cost=self.cost(),
            processes=self.processes(),
            figures=self.figures(sources, journal),
            uploads=up_store.all_uploads(self.ev.conn),  # A12
            sound=sound_now(self.ev.conn),  # AS
        )

    def figures(self, sources, journal) -> c.Figures:
        clips = self.clips()
        renders = sorted(x.timings_s["total"] for x in clips if "total" in x.timings_s)
        count = lambda st: sum(1 for x in clips if x.status == st)  # noqa: E731
        n_shots = self.ev.conn.execute("SELECT COUNT(*) FROM shots WHERE open=0").fetchone()[0]
        n_moments = sum(1 for m in self.moments() if m.status != "dropped")
        from engine.core.figures import compute
        f = compute(self.ev.conn, clips)
        keep = {k: f[k] for k in ("show_s", "clips_per_hour", "clips_per_hour_first_pass",
                                  "p90_clip_latency_s", "capture_lost_s", "missing_segments",
                                  "work_per_clip_first_10min_s", "work_per_clip_last_10min_s",
                                  "claude_usd_per_hour", "claude_usd_per_clip", "restarts")}
        return c.Figures(sources=len(sources), shots=n_shots, journal_lines=len(journal),
                         moments=n_moments, **keep,
                         clips_ready=count("ready"), clips_review=count("review"),
                         clips_approved=count("approved"),
                         median_render_s=renders[len(renders) // 2] if renders else None,
                         # review a13, nr. 5: the same median as tools/figures.py
                         median_clip_latency_s=f["median_clip_latency_s"])

    def playlist(self, source_id: str, from_start: bool = False) -> str | None:
        row = self.ev.source_row(source_id)
        if row is None:
            return None
        segs = self.ev.segments(track="proxy", source_id=source_id)
        segs.sort(key=lambda r: r["idx"])
        target = max([math.ceil(r["source_end"] - r["source_start"]) for r in segs] or [1])
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}",
                 "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:EVENT"]
        if from_start:
            lines.append("#EXT-X-START:TIME-OFFSET=0,PRECISE=YES")
        for r in segs:
            lines += [f"#EXTINF:{r['source_end'] - r['source_start']:.3f},", f"proxy/{Path(r['file']).name}"]
        src = c.Source.model_validate_json(row["data"])
        if src.capture_state in ("ended", "failed"):
            lines.append("#EXT-X-ENDLIST")
        return "\n".join(lines) + "\n"


RENDER_SUPERVISE_S = 0.5


def _start_render_supervisor(root: Path) -> None:
    """A thread of the server that watches the render worker it started; it has
    its own database connection."""
    import threading

    def loop():
        sup = LiveView(root)
        from engine.core import heartbeat
        while True:
            heartbeat.beat(sup.ev.conn, "server")  # A13: the server's own pulse
            try:
                sup.supervise_render()
            except Exception as exc:  # noqa: BLE001  keep watching
                print(f"supraveghetorul randării: {exc}", file=sys.stderr)
            threading.Event().wait(RENDER_SUPERVISE_S)

    threading.Thread(target=loop, name="render-supervisor", daemon=True).start()


def add_live_routes(app: FastAPI, collections: set[str], error_response) -> None:
    try:  # card A2, step 1: without ffmpeg-full the application stops here
        check_render_tools()
    except RenderToolsError as exc:
        print(f"Greffier nu pornește: {exc}", file=sys.stderr)
        raise SystemExit(3) from exc
    view = LiveView()
    store.sweep_temp(view.root)
    store.recover_text(view.ev.conn)  # AF: no text layer stays "rendering" after a restart
    chat_store.recover(view.ev.conn)  # A11: no chat request stays "working" after a restart
    _start_render_supervisor(view.root)
    parts = {
        "sound": lambda: state_sound(view),  # AS
        "clips": lambda: [x.model_dump(mode="json") for x in view.clips()],
        "sources": lambda: [s.model_dump(mode="json") for s in view.ev.sources()],
        "segments": lambda: [segment_model(r).model_dump(mode="json") for r in view.ev.segments()],
        "journal": lambda: [j.model_dump(mode="json") for j in view.journal()],
        "clock": lambda: view.clock().model_dump(mode="json"),
        "processes": lambda: [p.model_dump(mode="json") for p in view.processes()],
        "moments": lambda: [m.model_dump(mode="json") for m in view.moments()],
        "edits": lambda: [e.model_dump(mode="json") for e in view.edits()],
        "cost": lambda: view.cost().model_dump(mode="json"),
        "uploads": lambda: [u.model_dump(mode="json") for u in up_store.all_uploads(view.ev.conn)],
        "chat": lambda: chat_store.chat(view.ev.conn).model_dump(mode="json"),
    }

    # endpoints are async on purpose: they all run on the event loop thread,
    # so the single SQLite connection is never used by two threads at once
    @app.get("/api/health")
    async def health():
        return {"ok": True, "mode": "live", "contract_version": c.CONTRACT_VERSION,
                "now_t": view.ev.now_t()}

    @app.get("/api/state")
    async def get_state(track: str | None = None):
        return view.state(track).model_dump(mode="json")

    @app.get("/api/segments")
    async def get_segments(track: str | None = None, source_id: str | None = None):
        return [segment_model(r).model_dump(mode="json")
                for r in view.ev.segments(track=track, source_id=source_id)]

    @app.post("/api/clips")
    async def make_clip(body: dict = Body(default={})):
        """A clip on demand: {source_id?, start_t?, end_t?, length_s?} on the show clock;
        default: the last 20 s in the archive of the first source. Answers 202 at once;
        the clip arrives as `clip.created` when it passed the check."""
        from engine.render.__main__ import pick_source
        job = view.render_job()
        if job:
            return error_response(409, "render_busy", f"Se randează deja {job['clip_id']}; "
                                  "încercați după ce apare în coadă.", clip_id=job["clip_id"])
        try:
            src = pick_source(view.ev, body.get("source_id"))
            length = float(body.get("length_s") or 20.0)
            start, end = body.get("start_t"), body.get("end_t")
            if start is None or end is None:
                d_start, d_end = default_interval(view.ev.conn, src, length)
                start, end = (d_start, d_end) if end is None else (float(end) - length, float(end))
            start, end = float(start), float(end)
            if not 1.0 <= end - start <= 120.0:
                raise ClipError("Clipul la comandă are între 1 și 120 de secunde.")
            archive_span(view.ev.conn, view.root, src, start, end)
        except (ClipError, ValueError, TypeError) as exc:
            return error_response(422, "invalid_request", str(exc))
        clip_id = store.next_clip_id(view.ev.conn)
        held = store.claim_render(view.ev.conn, clip_id, os.getpid())  # the slot, before the spawn
        if held is not None:  # the render process took it in between (A8)
            return error_response(409, "render_busy", f"Se randează deja {held['clip_id']}; "
                                  "încercați după ce apare în coadă.", clip_id=held["clip_id"])
        # the worker cuts with the offset this request was checked against, even if
        # the sync changes it before the worker starts (review A2, no. 3)
        try:
            proc_pid = _spawn(["clip", "--source", src.id, "--start", f"{start:.3f}",
                               "--end", f"{end:.3f}", "--id", clip_id,
                               "--offset", repr(float(src.offset_s))])
        except OSError:  # review A8 no. 3: a failed start frees the slot
            store.release_render(view.ev.conn, clip_id)
            return error_response(500, "internal", "Randarea clipului nu a pornit.", clip_id=clip_id)
        db.set_meta(view.ev.conn, "render_job", {"clip_id": clip_id, "pid": proc_pid,
                                                 "started": store.process_stamp(proc_pid)})
        return JSONResponse(status_code=202, content={
            "clip_id": clip_id, "source_id": src.id, "start_t": round(start, 3),
            "end_t": round(end, 3), "status": "rendering"})

    async def _decide(clip_id: str, status: c.ClipStatus):
        try:
            clip = store.set_status(view.ev.conn, clip_id, status)
        except ValueError as exc:
            return error_response(409, "invalid_state",
                                  f"Clipul e în starea „{exc}” și nu se poate schimba.")
        if clip is None:
            return error_response(404, "not_found", "Clipul nu există.", clip_id=clip_id)
        return clip.model_dump(mode="json")

    @app.post("/api/clips/{clip_id}/approve")
    async def approve(clip_id: str):
        return await _decide(clip_id, c.ClipStatus.approved)

    @app.post("/api/clips/{clip_id}/reject")
    async def reject(clip_id: str):
        return await _decide(clip_id, c.ClipStatus.rejected)

    # ------------------------------------------------------------ A10: style, texts, profile

    def _spawn(args: list[str]) -> int:
        """A render worker; OSError when its log or its process cannot start (the
        log is closed either way)."""
        env = {**os.environ, "GREFFIER_DATA": str(view.root)}
        with open(view.root / "render.log", "ab") as log:
            proc = subprocess.Popen([sys.executable, "-m", "engine.render", *args], cwd=ROOT,
                                    env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    start_new_session=True)
        return proc.pid

    def _text_target(clip_id: str):
        clip = store.get_clip(view.ev.conn, clip_id)
        if clip is None:
            return None, error_response(404, "not_found", "Clipul nu există.", clip_id=clip_id)
        if not clip.files.clean:
            return None, error_response(409, "no_clean_copy", "Clipul la comandă nu are copia fără "
                                        "text; stilul și textele nu se pot schimba.", clip_id=clip_id)
        if clip.text_state == "rendering":
            return None, error_response(409, "text_busy", "Stratul de text al clipului se randează "
                                        "deja; încercați după ce se termină.", clip_id=clip_id)
        return clip, None

    @app.post("/api/clips/{clip_id}/style")
    async def set_style(clip_id: str, body: dict = Body(default={})):
        """{style_id: "label" | "ugc"}: only the text layer is redone (<= 8 s), from
        clean.mp4; no new edit, no judgement, no request. 202 {clip_id, text_rev};
        success = `clip.updated` with that `text_rev` and `text_state` "idle"."""
        from engine.render.text import styles
        sid = body.get("style_id")
        if sid not in styles():
            return error_response(422, "invalid_request", f"Stilul trebuie să fie unul din: "
                                  f"{', '.join(sorted(styles()))}.")
        clip, err = _text_target(clip_id)
        if err is not None:
            return err
        rev = clip.text_rev + 1
        store.mark_text(view.ev.conn, clip_id, "rendering", rev=clip.text_rev)
        try:
            store.set_text_job(view.ev.conn, clip_id,  # A13 (review AF no. 1)
                               _spawn(["text", "--id", clip_id, "--style", sid, "--rev", str(rev)]))
        except OSError as exc:  # AF: the text layer could not start: say so, never "rendering"
            store.mark_text(view.ev.conn, clip_id, "failed", f"Stratul de text nu a pornit: {exc}"[:300])
            return error_response(500, "internal", "Stratul de text nu a pornit.", clip_id=clip_id)
        return JSONResponse(status_code=202, content={"clip_id": clip_id, "text_rev": rev,
                                                      "style_id": sid, "text_state": "rendering"})

    @app.post("/api/clips/{clip_id}/texts")
    async def set_texts(clip_id: str, body: dict = Body(default={})):
        """{top_text?, name_band?, post_text?, subtitles?: [{id?, start_s, end_s, text, words?}]};
        no style_id. 202 {clip_id, text_rev}; as /style."""
        clip, err = _text_target(clip_id)
        if err is not None:
            return err
        texts = {k: body[k] for k in ("top_text", "name_band", "post_text") if k in body}
        for k, v in texts.items():
            if not isinstance(v, str) or len(v) > 200:
                return error_response(422, "invalid_request", f"„{k}” trebuie să fie un text de cel "
                                      "mult 200 de caractere.")
        if "top_text" in texts and len(texts["top_text"].strip()) > 120:
            return error_response(422, "invalid_request", "Textul de sus are cel mult 120 de caractere "
                                  "(peste 60 se micșorează).")
        subs = body.get("subtitles")
        if subs is not None:
            try:
                cues = [c.SubtitleCue.model_validate(x) for x in subs]
            except Exception:  # noqa: BLE001
                return error_response(422, "invalid_request", "Subtitrările nu au forma cerută "
                                      "({start_s, end_s, text}).")
            last = 0.0
            for i, q in enumerate(cues, 1):
                if q.end_s - q.start_s < 0.5 - 1e-6 or q.end_s > clip.duration_s + 1e-6 or q.start_s < last - 1e-6:
                    return error_response(422, "invalid_request", f"Replica {i}: cel puțin 0,5 s, în "
                                          f"clip (0–{clip.duration_s:g} s), în ordine și fără suprapuneri."
                                          .replace(".", ",", 1))
                last = q.end_s
            texts["subtitles"] = [q.model_dump(mode="json") for q in cues]
        if not texts:
            return error_response(422, "invalid_request", "Nu e niciun text de aplicat.")
        rev = clip.text_rev + 1
        store.mark_text(view.ev.conn, clip_id, "rendering", rev=clip.text_rev)
        try:
            store.set_text_job(view.ev.conn, clip_id, _spawn(  # A13 (review AF no. 1)
                ["text", "--id", clip_id, "--texts", json.dumps(texts, ensure_ascii=False),
                 "--rev", str(rev)]))
        except OSError as exc:  # AF: the text layer could not start: say so, never "rendering"
            store.mark_text(view.ev.conn, clip_id, "failed", f"Stratul de text nu a pornit: {exc}"[:300])
            return error_response(500, "internal", "Stratul de text nu a pornit.", clip_id=clip_id)
        return JSONResponse(status_code=202, content={"clip_id": clip_id, "text_rev": rev,
                                                      "text_state": "rendering"})

    @app.post("/api/clips/{clip_id}/profile")
    async def set_profile(clip_id: str, body: dict = Body(default={})):
        """{profile_id}: the clip's moment edited again with the other profile's rules,
        rendered into a new clip (<= 35 s). 202 {clip_id: new id, from_clip_id}; the
        new clip comes as `clip.created`."""
        from engine.core.fixtures import load_profiles
        pid = body.get("profile_id")
        if pid not in {p.id for p in load_profiles()}:
            return error_response(422, "invalid_request", "Profilul trebuie să fie „label” sau „ugc”.")
        clip = store.get_clip(view.ev.conn, clip_id)
        if clip is None:
            return error_response(404, "not_found", "Clipul nu există.", clip_id=clip_id)
        if not clip.moment_id:
            return error_response(409, "no_moment", "Un clip la comandă nu are o fază de remontat.",
                                  clip_id=clip_id)
        job = view.render_job()
        if job:
            return error_response(409, "render_busy", f"Se randează deja {job['clip_id']}.",
                                  clip_id=job["clip_id"])
        new_id = store.next_clip_id(view.ev.conn)
        held = store.claim_render(view.ev.conn, new_id, os.getpid())
        if held is not None:
            return error_response(409, "render_busy", f"Se randează deja {held['clip_id']}.",
                                  clip_id=held["clip_id"])
        try:
            wpid = _spawn(["profile", "--id", clip_id, "--profile", pid, "--new-id", new_id])
        except OSError:  # review A8 no. 3: a failed start frees the slot
            store.release_render(view.ev.conn, new_id)
            return error_response(500, "internal", "Randarea clipului nu a pornit.", clip_id=clip_id)
        db.set_meta(view.ev.conn, "render_job", {"clip_id": new_id, "pid": wpid,
                                                 "started": store.process_stamp(wpid)})
        return JSONResponse(status_code=202, content={"clip_id": new_id, "from_clip_id": clip_id,
                                                      "profile_id": pid, "status": "rendering"})

    @app.post("/api/chat")
    async def post_chat(body: dict = Body(default={})):
        """A11: {text, clip_id?, moment_id?} -> 200 {ok: true, request}. The request and
        a first reply `working` are written at once (`chat.request`, `chat.reply`); a
        worker process understands it and does the operation, then the final reply
        (`done` or `failed`) comes as `chat.reply`."""
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return error_response(422, "invalid_request", "Scrie cererea (un text).")
        if len(text) > 500:
            return error_response(422, "invalid_request", "Cererea are cel mult 500 de caractere.")
        clip_id, moment_id = body.get("clip_id") or None, body.get("moment_id") or None
        for name, v in (("clip_id", clip_id), ("moment_id", moment_id)):
            if v is not None and not isinstance(v, str):
                return error_response(422, "invalid_request", f"„{name}” trebuie să fie un text.")
        if clip_id and store.get_clip(view.ev.conn, clip_id) is None:
            return error_response(404, "not_found", "Clipul nu există.", clip_id=clip_id)
        if moment_id and view.ev.conn.execute("SELECT 1 FROM moments WHERE id=?",
                                              (moment_id,)).fetchone() is None:
            return error_response(404, "not_found", "Faza nu există.", moment_id=moment_id)
        req, _ = chat_store.add_request(view.ev.conn, text.strip(), clip_id, moment_id,
                                        "Am primit cererea; lucrez la ea.")
        try:
            env = {**os.environ, "GREFFIER_DATA": str(view.root)}
            log = open(view.root / "chat.log", "ab")
            proc = subprocess.Popen([sys.executable, "-m", "engine.chat", "run", req.id], cwd=ROOT, env=env,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            log.close()
            chat_store.set_worker(view.ev.conn, req.id, proc.pid)
        except OSError as exc:
            chat_store.reply(view.ev.conn, req.id, f"Cererea nu a putut porni ({exc}).", "none", None, "failed")
        return JSONResponse(status_code=200, content={"ok": True, "request": req.model_dump(mode="json")})

    @app.post("/api/markers")
    async def add_marker(body: dict = Body(default={})):
        """„Asta!” (A6): {t?, note?}; t on the show clock, default now. The brain
        turns it into a moment with origin `marker` (moment.created)."""
        if db.get_meta(view.ev.conn, "started_epoch") is None:
            return error_response(409, "invalid_state", "Nu rulează nicio seară.")
        now = view.ev.now_t()
        try:
            t = now if body.get("t") is None else float(body["t"])
            note = str(body.get("note") or "")[:200]
        except (TypeError, ValueError):
            return error_response(422, "invalid_request", "„t” trebuie să fie un număr de secunde.")
        if not (0.0 <= t <= now + 1.0) or t != t:
            return error_response(422, "invalid_request",
                                  f"Marcajul trebuie să fie între 0 și acum ({now:.1f} s).".replace(".", ","))
        with db.write(view.ev.conn):
            cur = view.ev.conn.execute("INSERT INTO markers(t, created_at, note) VALUES (?,?,?)",
                                       (round(t, 3), now_iso(), note))
        return JSONResponse(status_code=202, content={"marker_id": cur.lastrowid, "t": round(t, 3)})

    @app.get("/media/clips/{clip_id}/{name}")
    async def clip_file(clip_id: str, name: str):
        base = store.clips_dir(view.root).resolve()
        path = (base / clip_id / name).resolve()
        if base not in path.parents or clip_id.startswith(store.TMP_PREFIX) \
                or not path.is_file() or path.suffix not in CLIP_MEDIA_TYPES:
            return error_response(404, "not_found", "Fișierul nu există.", name=name)
        return FileResponse(path, media_type=CLIP_MEDIA_TYPES[path.suffix])

    # ------------------------------------------------------------ A12: cameras added and removed

    @app.post("/api/uploads")
    async def create_upload(body: dict = Body(default={})):
        """CONTRACT §10: an upload announced; the file comes with PUT put_url."""
        if db.get_meta(view.ev.conn, "started_epoch") is None:
            return error_response(409, "invalid_state", "Nu rulează nicio seară.")
        try:
            req = c.UploadRequest.model_validate(body)
        except Exception as exc:  # noqa: BLE001
            return error_response(422, "invalid_request", "Cererea nu are forma cerută.",
                                  errors=str(exc)[:400])
        if req.bytes_total > up_store.MAX_BYTES:
            return error_response(413, "too_large", "Fișierul e prea mare (cel mult 4 GB).",
                                  max_bytes=up_store.MAX_BYTES)
        rights = req.rights or (c.Rights.own if req.origin == c.UploadOrigin.phone else None)
        if rights is None:
            return error_response(422, "invalid_request",
                                  "Alegeți drepturile filmării înainte de a o trimite.")
        uid = up_store.next_upload_id(view.ev.conn)
        import re
        base = re.split(r"[\\/]", req.file_name)[-1].rsplit(".", 1)[0].strip()
        name = (req.name or "").strip() or base[:60] or uid
        up = c.Upload(id=uid, origin=req.origin, file_name=req.file_name[:200], name=name[:80],
                      angle=req.angle, rights=rights, bytes_total=req.bytes_total,
                      bytes_received=0, status=c.UploadStatus.uploading,
                      message="Se încarcă filmarea.", created_at=now_iso())
        up_store.upload_dir(view.root, uid).mkdir(parents=True, exist_ok=True)
        up_store.save(view.ev.conn, up, "upload.created")
        return JSONResponse(status_code=201, content=c.UploadAccepted(
            upload_id=uid, put_url=f"/api/uploads/{uid}/file",
            max_bytes=up_store.MAX_BYTES).model_dump(mode="json"))

    receiving: set[str] = set()

    @app.put("/api/uploads/{upload_id}/file")
    async def put_upload(upload_id: str, request: Request):
        """The file's bytes, streamed to disk; the size limit holds while it comes."""
        up = up_store.load(view.ev.conn, upload_id)
        if up is None:
            return error_response(404, "not_found", "Încărcarea nu există.", upload_id=upload_id)
        if up.status != c.UploadStatus.uploading:
            return error_response(409, "invalid_state", "Fișierul a fost deja primit.",
                                  upload_id=upload_id)
        limit = min(up_store.MAX_BYTES, int(up.bytes_total or up_store.MAX_BYTES))
        # backlog A13 no. 4 (A15): the upload is claimed before its body is read (one
        # event loop: the check and the claim do not interleave); a second PUT gets 409.
        # The bytes go to a part file, published by rename once complete.
        if upload_id in receiving:
            return error_response(409, "invalid_state", "Fișierul se primește deja.",
                                  upload_id=upload_id)
        receiving.add(upload_id)
        try:
            return await _receive(upload_id, up, request)
        finally:
            receiving.discard(upload_id)

    async def _receive(upload_id: str, up, request: Request):
        limit = min(up_store.MAX_BYTES, int(up.bytes_total or up_store.MAX_BYTES))
        final = up_store.received_path(view.root, up)
        final.parent.mkdir(parents=True, exist_ok=True)
        path = final.with_name(final.name + ".part")
        got, last = 0, 0.0
        loop = asyncio.get_running_loop()
        try:
            with open(path, "wb") as fh:
                async for chunk in request.stream():
                    got += len(chunk)
                    if got > limit:
                        raise OverflowError
                    fh.write(chunk)
                    now = loop.time()
                    if now - last >= up_store.PROGRESS_EVERY_S:
                        last = now
                        if up_store.load(view.ev.conn, upload_id) is None:
                            raise LookupError  # removed (DELETE) while it came
                        up_store.emit(view.ev.conn, "upload.progress", c.UploadProgress(
                            upload_id=upload_id, bytes_received=got,
                            bytes_total=up.bytes_total).model_dump(mode="json"))
        except LookupError:
            path.unlink(missing_ok=True)
            return error_response(404, "not_found", "Încărcarea a fost anulată.", upload_id=upload_id)
        except OverflowError:
            path.unlink(missing_ok=True)
            up_store.save(view.ev.conn, up.model_copy(update={
                "status": c.UploadStatus.refused, "bytes_received": got,
                "message": "Fișierul e mai mare decât s-a anunțat sau decât 4 GB; a fost oprit."}))
            return error_response(413, "too_large", "Fișierul e prea mare.", max_bytes=limit)
        except Exception:  # noqa: BLE001  the client went away: the partial file goes
            path.unlink(missing_ok=True)
            raise
        cur = up_store.load(view.ev.conn, upload_id)
        if cur is None:  # removed while it came
            path.unlink(missing_ok=True)
            return error_response(404, "not_found", "Încărcarea a fost anulată.", upload_id=upload_id)
        os.replace(path, final)
        up_store.emit(view.ev.conn, "upload.progress", c.UploadProgress(
            upload_id=upload_id, bytes_received=got, bytes_total=up.bytes_total).model_dump(mode="json"))
        up = up_store.save(view.ev.conn, cur.model_copy(update={
            "status": c.UploadStatus.checking, "bytes_received": got,
            "message": "Primit; se verifică filmarea."}))
        if os.environ.get("GREFFIER_UPLOAD_PROCESS", "1") != "0":
            up_store.spawn(view.root, upload_id)
        return JSONResponse(status_code=202, content=up.model_dump(mode="json"))

    @app.delete("/api/uploads/{upload_id}")
    async def delete_upload(upload_id: str):
        up = up_store.load(view.ev.conn, upload_id)
        if up is None:
            return error_response(404, "not_found", "Încărcarea nu există.", upload_id=upload_id)
        if up.status == c.UploadStatus.added:
            return error_response(409, "invalid_state", "Filmarea a devenit deja o cameră; "
                                  "scoateți camera („Scoate camera”), nu încărcarea.",
                                  source_id=up.source_id)
        up_store.remove(view.ev.conn, upload_id)  # a check under way sees it gone and stops
        if up.status in (c.UploadStatus.uploading, c.UploadStatus.refused,
                         c.UploadStatus.same_picture):
            import shutil
            shutil.rmtree(up_store.upload_dir(view.root, upload_id), ignore_errors=True)
        return {"upload_id": upload_id}

    @app.delete("/api/sources/{source_id}")
    async def delete_source(source_id: str):
        """CONTRACT 0.15.0: the source leaves the evening; edits planned afterwards do
        not use it; clips already made stay as they are."""
        from engine.capture.evening import remove_source
        try:
            remove_source(view.ev, source_id)
        except KeyError:
            return error_response(404, "not_found", "Sursa nu există.", source_id=source_id)
        except ValueError as exc:
            return error_response(409, "invalid_state", str(exc), source_id=source_id)
        return {"source_id": source_id}

    @app.get("/api/sound/devices")
    async def sound_devices():
        """CONTRACT 0.18.0 (AS): the sound inputs the laptop sees."""
        from engine.capture.evening import sound_devices as listing
        return {"devices": await asyncio.to_thread(listing), "sound": state_sound(view)}

    @app.post("/api/sound/device")
    async def add_sound_device(body: dict = Body(...)):
        """CONTRACT 0.18.0 (AS): {"device": index or name, "name"?} starts a
        sound-only device as the evening's sound input."""
        from engine.capture.evening import add_sound_device as add
        device = body.get("device")
        if device is None or str(device).strip() == "":
            return error_response(422, "invalid", "Lipsește intrarea de sunet.")
        try:
            src = await asyncio.to_thread(add, view.ev, device, body.get("name"))
        except ValueError as exc:
            return error_response(409, "invalid_state", str(exc))
        return {"source_id": src.id, "name": src.name}

    @app.get("/api/{name}")
    async def get_collection(name: str):
        if name in parts:
            return parts[name]()
        if name not in collections:
            return error_response(404, "not_found", "Nu există aici.", name=name)
        return view.state().model_dump(mode="json")[name]

    @app.get("/media/sources/{source_id}/proxy.m3u8")
    async def proxy_playlist(source_id: str, start: str = "live"):
        """`?start=0` plays from the first segment instead of the live edge."""
        text = view.playlist(source_id, from_start=start == "0")
        if text is None:
            return error_response(404, "not_found", "Sursa nu există.", source_id=source_id)
        return PlainTextResponse(text, media_type="application/vnd.apple.mpegurl",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/media/sources/{source_id}/{track}/{name}")
    async def media_file(source_id: str, track: str, name: str):
        path = (view.root / "sources" / source_id / track / name).resolve()
        if view.root.resolve() not in path.parents or not path.is_file() \
                or path.suffix not in MEDIA_TYPES:
            return error_response(404, "not_found", "Fișierul nu există.", name=name)
        return FileResponse(path, media_type=MEDIA_TYPES[path.suffix])

    @app.get("/media/shots/{name}")
    async def shot_thumbnail(name: str):
        path = (view.root / "shots" / name).resolve()
        if view.root.resolve() not in path.parents or not path.is_file() or path.suffix != ".jpg":
            return error_response(404, "not_found", "Miniatura nu există.", name=name)
        return FileResponse(path, media_type="image/jpeg")

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        """`hello` with the whole state, then what changed. The hello payload and
        the cursors come from one SQLite snapshot, and so does every poll (reviews
        A1 no. 4, A2 no. 4); nothing is awaited while a snapshot is open. Sources go
        before segments: a `source.updated` with a new offset_s moves the times of
        the segments the client already holds, and segments sent after it carry the
        new times. A new evening (another `started_at`) sends `hello` again."""
        await socket.accept()
        seq = 0

        async def send(kind: str, data) -> None:
            nonlocal seq
            await socket.send_json(c.Event(type=kind, seq=seq, t=view.ev.now_t(),
                                           data=data).model_dump(mode="json"))
            seq += 1

        def baseline():
            with db.snapshot(view.ev.conn):
                st = view.state()
                cur = {
                    "evening": db.get_meta(view.ev.conn, "started_at"),
                    "seg": view.ev.conn.execute(
                        "SELECT COALESCE(MAX(rowid), 0) FROM segments").fetchone()[0],
                    "src": {s.id: s.model_dump_json() for s in st.sources},
                    "shot_ids": {sh.id for sh in st.shots},
                    "journal": max([j.seq for j in st.journal] or [0]),
                    "shots": view.shots_seq(),
                    "signals": view.signals_rowid(),
                    "beats": view.beats_rowid(),
                    "clips": store.clip_versions(view.ev.conn),
                    "procs": {p.name: p.model_dump_json() for p in st.processes},
                    "moments": view.moments_seq(),
                    "moment_ids": {m.id for m in st.moments},
                    "edits": view.edits_seq(),
                    "cost": st.cost.model_dump_json(),
                    "judged": len(db.get_meta(view.ev.conn, "judgements") or []),
                    "events": up_store.events_seq(view.ev.conn),  # A12
                }
            return st, cur

        def poll(cur: dict) -> tuple[list[tuple[str, object]], bool]:
            out: list[tuple[str, object]] = []
            with db.snapshot(view.ev.conn):
                if db.get_meta(view.ev.conn, "started_at") != cur["evening"]:
                    return out, True
                for s in view.ev.sources():
                    if cur["src"].get(s.id) != s.model_dump_json():
                        cur["src"][s.id] = s.model_dump_json()
                        out.append(("source.updated", s.model_dump(mode="json")))
                # A12: events written as they happen (uploads, a source removed)
                chat_events = []  # A11: after the clips, so a reply's new clip is already known
                for eseq, kind, data in up_store.events_after(view.ev.conn, cur["events"]):
                    cur["events"] = eseq
                    if kind == "source.removed":
                        cur["src"].pop(data.get("source_id"), None)
                    (chat_events if kind.startswith("chat.") else out).append((kind, data))
                for r in view.ev.segments(after_rowid=cur["seg"]):
                    cur["seg"] = r["rowid"]
                    out.append(("segment.added", segment_model(r).model_dump(mode="json")))
                for sh in view.shots(after_seq=cur["shots"]):
                    out.append(("shot.added" if sh.id not in cur.setdefault("shot_ids", set())
                                else "shot.updated", sh.model_dump(mode="json")))
                    cur["shot_ids"].add(sh.id)
                cur["shots"] = view.shots_seq()
                if view.signals_rowid() > cur["signals"]:
                    sig = view.signals(after_rowid=cur["signals"])
                    cur["signals"] = view.signals_rowid()
                    out.append(("signals.appended", sig.model_dump(mode="json")))
                if view.beats_rowid() != cur.get("beats", 0):
                    cur["beats"] = view.beats_rowid()
                    for b in view.beats():
                        out.append(("beats.updated", b.model_dump(mode="json")))
                for j in view.journal(after_seq=cur["journal"]):
                    cur["journal"] = j.seq
                    out.append(("journal.appended", j.model_dump(mode="json")))
                for m in view.moments(after_seq=cur["moments"]):
                    out.append(("moment.created" if m.id not in cur["moment_ids"]
                                else "moment.updated", m.model_dump(mode="json")))
                    cur["moment_ids"].add(m.id)
                cur["moments"] = view.moments_seq()
                for e in view.edits(after_seq=cur["edits"]):
                    out.append(("edit.created", e.model_dump(mode="json")))
                cur["edits"] = view.edits_seq()
                cost = view.cost()
                if cost.model_dump_json() != cur["cost"]:
                    cur["cost"] = cost.model_dump_json()
                    out.append(("cost.updated", cost.model_dump(mode="json")))
                judged = db.get_meta(view.ev.conn, "judgements") or []
                for item in judged[cur.get("judged", 0):]:  # AW, contract 0.13.0
                    out.append(("clip.judged", item))
                cur["judged"] = len(judged)
                versions = store.clip_versions(view.ev.conn)
                if versions != cur["clips"]:
                    for clip in view.clips():
                        seen = cur["clips"].get(clip.id)
                        if seen != versions.get(clip.id):
                            kind = "clip.created" if seen is None else "clip.updated"
                            out.append((kind, clip.model_dump(mode="json")))
                    cur["clips"] = versions
                out.extend(chat_events)
                for p in view.processes():
                    if cur["procs"].get(p.name) != p.model_dump_json():
                        cur["procs"][p.name] = p.model_dump_json()
                        out.append(("process.updated", p.model_dump(mode="json")))
                out.append(("clock", view.clock().model_dump(mode="json")))
            return out, False

        try:
            st, cur = baseline()
            await send("hello", st.model_dump(mode="json"))
            while True:
                await asyncio.sleep(0.5)
                events, new_evening = poll(cur)
                if new_evening:
                    st, cur = baseline()
                    await send("hello", st.model_dump(mode="json"))
                    continue
                for kind, data in events:
                    await send(kind, data)
        except (WebSocketDisconnect, RuntimeError):
            return
