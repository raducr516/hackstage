"""Server in live mode: reads the evening's SQLite database, holds no state.

Stopping and restarting it loses nothing: the capture keeps writing, and every
request reads the database again.
"""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse

from engine.capture.evening import Evening, data_dir
from engine.core import contract as c
from engine.core import db
from engine.core.fixtures import load_profiles

MEDIA_TYPES = {".ts": "video/mp2t", ".wav": "audio/wav"}


def segment_model(row: dict) -> c.Segment:
    return c.Segment(source_id=row["source_id"], index=row["idx"], start_t=row["start_t"],
                     end_t=row["end_t"], file=f"/media/{row['file']}", track=row["track"])


class LiveView:
    """Read-only view of an evening; a fresh connection per server process."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())
        self.root.mkdir(parents=True, exist_ok=True)
        self.ev = Evening(self.root)

    def clock(self) -> c.ShowClock:
        return c.ShowClock(mode="live", now_t=self.ev.now_t(), speed=self.ev.speed(),
                           started_at=db.get_meta(self.ev.conn, "started_at", "") or "")

    def journal(self) -> list[c.JournalLine]:
        rows = self.ev.conn.execute("SELECT seq, data FROM journal ORDER BY seq").fetchall()
        return [c.JournalLine(seq=r["seq"], **json.loads(r["data"])) for r in rows]

    def processes(self) -> list[c.ProcessStatus]:
        running = self.ev.running_pids()
        state = "running" if running else "stopped"
        msg = f"{len(running)} surse în captură" if running else "nicio sursă în captură"
        return [c.ProcessStatus(name="capture", state=state, message=msg),
                c.ProcessStatus(name="server", state="running", message="mod live")]

    def state(self, track: str | None = None) -> c.State:
        sources = self.ev.sources()
        journal = self.journal()
        return c.State(
            contract_version=c.CONTRACT_VERSION, clock=self.clock(), sources=sources,
            segments=[segment_model(r) for r in self.ev.segments(track=track)],
            shots=[], journal=journal, moments=[], edits=[], clips=[],
            profiles=load_profiles(), beats=[], signals=c.Signals(series=[]), chat=c.Chat(),
            cost=c.Cost(mode="local", spent_usd=0, spent_last_hour_usd=0, cap_total_usd=60,
                        cap_hour_usd=6, calls=0),
            processes=self.processes(),
            figures=c.Figures(sources=len(sources), journal_lines=len(journal)),
        )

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


def add_live_routes(app: FastAPI, collections: set[str], error_response) -> None:
    view = LiveView()
    parts = {
        "sources": lambda: [s.model_dump(mode="json") for s in view.ev.sources()],
        "segments": lambda: [segment_model(r).model_dump(mode="json") for r in view.ev.segments()],
        "journal": lambda: [j.model_dump(mode="json") for j in view.journal()],
        "clock": lambda: view.clock().model_dump(mode="json"),
        "processes": lambda: [p.model_dump(mode="json") for p in view.processes()],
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

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        """`hello` with the whole state, then new segments, sources and journal lines."""
        await socket.accept()
        seq = 0

        async def send(kind: str, data) -> None:
            nonlocal seq
            await socket.send_json(c.Event(type=kind, seq=seq, t=view.ev.now_t(),
                                           data=data).model_dump(mode="json"))
            seq += 1

        try:
            st = view.state()
            await send("hello", st.model_dump(mode="json"))
            last_seg = max([r["rowid"] for r in view.ev.segments()] or [0])
            last_src = {s.id: s.model_dump_json() for s in st.sources}
            last_journal = max([j.seq for j in st.journal] or [0])
            while True:
                await asyncio.sleep(0.5)
                for r in view.ev.segments(after_rowid=last_seg):
                    last_seg = r["rowid"]
                    await send("segment.added", segment_model(r).model_dump(mode="json"))
                for s in view.ev.sources():
                    if last_src.get(s.id) != s.model_dump_json():
                        last_src[s.id] = s.model_dump_json()
                        await send("source.updated", s.model_dump(mode="json"))
                for j in view.journal():
                    if j.seq > last_journal:
                        last_journal = j.seq
                        await send("journal.appended", j.model_dump(mode="json"))
                await send("clock", view.clock().model_dump(mode="json"))
        except (WebSocketDisconnect, RuntimeError):
            return
