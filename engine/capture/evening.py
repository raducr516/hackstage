"""Start, watch and stop an evening from a preset (card A1, steps 1, 5, 6).

The capture does not depend on the server. Each source's ffmpeg runs in its
own session, wrapped in `sh` that writes the exit code to a file, so a
watcher that dies and comes back can still tell how a source ended. The
watcher (this module) indexes segments into SQLite and updates source state.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from engine.capture import indexer
from engine.capture.command import TRACKS, build_command
from engine.capture.media import ffmpeg_bin, probe
from engine.core import contract as c
from engine.core import db

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data" / "evening"
MEDIA_ROOT = Path(os.environ.get("GREFIER_MEDIA", str(Path.home() / "hackstage-date")))
MIN_FREE_GB = float(os.environ.get("GREFIER_MIN_FREE_GB", "5"))


def data_dir() -> Path:
    return Path(os.environ.get("GREFIER_DATA", str(DEFAULT_DATA)))


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def proxy_url(source_id: str) -> str:
    return f"/media/sources/{source_id}/proxy.m3u8"


# ---------------------------------------------------------------- presets


def load_preset(path: Path | str) -> dict:
    """A preset: {name, speed, sources: [{id, name, input_kind, uri, angle,
    rights, start_position_s, offset_s?, avoid_regions?}]}. No video inside."""
    preset = json.loads(Path(path).read_text(encoding="utf-8"))
    if not 1 <= len(preset.get("sources", [])) <= 4:
        raise ValueError("un preset are între 1 și 4 surse")
    return preset


def resolve_uri(uri: str) -> str:
    p = Path(os.path.expanduser(uri))
    if not p.is_absolute() and not (ROOT / p).exists():
        p = MEDIA_ROOT / p
    elif not p.is_absolute():
        p = ROOT / p
    return str(p)


def make_source(spec: dict) -> c.Source:
    start = float(spec.get("start_position_s", 0))
    # default: the moment at start_position_s happens at show time 0
    offset = spec.get("offset_s")
    return c.Source(
        id=spec["id"], name=spec.get("name", spec["id"]),
        input_kind=spec.get("input_kind", "file"), uri=spec["uri"],
        angle=spec.get("angle", "unknown"), rights=spec.get("rights", "own"),
        start_position_s=start, offset_s=-start if offset is None else float(offset),
        sync_confidence=0.0, sync_state="searching",
        avoid_regions=spec.get("avoid_regions", []), capture_state="idle",
        proxy_url=proxy_url(spec["id"]),
    )


# ---------------------------------------------------------------- state helpers


class Evening:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())
        self.root.mkdir(parents=True, exist_ok=True)
        self.conn = db.connect(self.root / "grefier.db")

    # -- reading

    def sources(self) -> list[c.Source]:
        rows = self.conn.execute("SELECT data FROM sources ORDER BY position").fetchall()
        return [c.Source.model_validate_json(r["data"]) for r in rows]

    def source_row(self, source_id: str):
        return self.conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()

    def speed(self) -> float:
        return float(db.get_meta(self.conn, "speed", 1))

    def now_t(self) -> float:
        started = db.get_meta(self.conn, "started_epoch")
        if started is None:
            return 0.0
        end = db.get_meta(self.conn, "stopped_epoch") or time.time()
        return round((end - started) * self.speed(), 3)

    # -- writing

    def save_source(self, src: c.Source, media: str | None = None, pid: int | None = None):
        seq = self.conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM sources").fetchone()[0]
        exists = self.source_row(src.id)
        if exists:
            self.conn.execute(
                "UPDATE sources SET data=?, media=COALESCE(?, media), pid=COALESCE(?, pid), "
                "updated_seq=? WHERE id=?", (src.model_dump_json(), media, pid, seq, src.id))
        else:
            pos = self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            self.conn.execute(
                "INSERT INTO sources(id, position, data, media, pid, updated_seq) "
                "VALUES (?,?,?,?,?,?)", (src.id, pos, src.model_dump_json(), media or "av", pid, seq))

    def journal(self, text: str, source_id: str | None = None, **values: float):
        line = {"t": self.now_t(), "kind": "system", "source_id": source_id, "text": text,
                "values": values, "confidence": 1.0}
        self.conn.execute("INSERT INTO journal(data) VALUES (?)", (json.dumps(line),))

    # ------------------------------------------------------------ start

    def start(self, preset_path: Path | str, speed: float | None = None) -> list[c.Source]:
        if self.running_pids():
            raise RuntimeError("o seară rulează deja în acest dosar; opriți-o întâi")
        preset = load_preset(preset_path)
        free_gb = shutil.disk_usage(self.root).free / 1e9
        if free_gb < MIN_FREE_GB:
            raise RuntimeError(f"pe disc mai sunt {free_gb:.1f} GB; trebuie cel puțin {MIN_FREE_GB:g} GB")
        # a new evening starts clean
        self.conn.close()
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.conn = db.connect(self.root / "grefier.db")

        speed = float(speed or preset.get("speed", 1))
        db.set_meta(self.conn, "preset", preset)
        db.set_meta(self.conn, "preset_path", str(preset_path))
        db.set_meta(self.conn, "speed", speed)
        db.set_meta(self.conn, "started_at", now_iso())
        db.set_meta(self.conn, "started_epoch", time.time())

        for spec in preset["sources"]:
            src = make_source(spec)
            src.capture_state = "starting"
            uri = resolve_uri(spec["uri"]) if src.input_kind == "file" else spec["uri"]
            media = "av"
            if src.input_kind == "file":
                pr = probe(uri, src.start_position_s)
                src.width, src.height, src.fps, src.has_audio = pr.width, pr.height, pr.fps, pr.has_audio
                media = pr.media
                if not pr.ok:
                    src.capture_state, src.message = "refused", pr.message
                    self.save_source(src, media)
                    self.journal(f"Sursa „{src.name}” a fost refuzată la pornire.", src.id)
                    continue
            pid = self._spawn(src, uri, speed, media)
            src.capture_state = "running"
            self.save_source(src, media, pid)
        return self.sources()

    def _spawn(self, src: c.Source, uri: str, speed: float, media: str) -> int:
        out = self.root / "sources" / src.id
        for t in TRACKS:
            (out / t).mkdir(parents=True, exist_ok=True)
        cmd = build_command(ffmpeg_bin(), src.input_kind, uri, src.start_position_s,
                            speed, out, media,
                            os.environ.get("GREFIER_PROXY_ENCODER", "libx264"))
        (out / "command.txt").write_text(shlex.join(cmd) + "\n")
        exit_file = out / "exit_code"
        # the trap keeps sh alive through SIGTERM so it can record ffmpeg's exit code
        script = f"trap 'true' TERM; " + f'{shlex.join(cmd)} 2>> {shlex.quote(str(out / "ffmpeg.log"))}; ' \
                 f'echo $? > {shlex.quote(str(exit_file))}'
        proc = subprocess.Popen(["/bin/sh", "-c", script], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        return proc.pid

    # ------------------------------------------------------------ watch

    def running_pids(self) -> dict[str, int]:
        try:  # reap our own finished children so they do not look alive
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
        out = {}
        for r in self.conn.execute("SELECT id, pid FROM sources WHERE pid IS NOT NULL"):
            if (self.root / "sources" / r["id"] / "exit_code").exists():
                continue
            try:
                os.kill(r["pid"], 0)
                out[r["id"]] = r["pid"]
            except (ProcessLookupError, PermissionError):
                pass
        return out

    def index_once(self) -> int:
        """One pass: index new segments, notice sources that ended or fell."""
        added = 0
        stopping = bool(db.get_meta(self.conn, "stopping", False))
        for src in self.sources():
            if src.capture_state not in ("running", "ended", "failed"):
                continue
            alive = src.id in self.running_pids()
            added += indexer.index_source(self.conn, self.root, src.id, src.offset_s,
                                          final=not alive)
            if src.capture_state != "running" or alive:
                continue
            exit_file = self.root / "sources" / src.id / "exit_code"
            code = exit_file.read_text().strip() if exit_file.exists() else "?"
            if code == "0" or stopping:
                src.capture_state = "ended"
                src.message = "Sursa s-a terminat." if code == "0" else "Captura a fost oprită."
                self.journal(f"Captura sursei „{src.name}” s-a încheiat.", src.id)
            else:
                src.capture_state = "failed"
                src.message = (f"Sursa a căzut (ffmpeg a ieșit cu codul {code}); "
                               "celelalte surse merg mai departe.")
                last = self.conn.execute(
                    "SELECT MAX(end_t) FROM segments WHERE source_id=?", (src.id,)).fetchone()[0]
                self.journal(f"Sursa „{src.name}” a căzut; acoperirea ei se oprește.",
                             src.id, last_t=float(last or 0))
            self.save_source(src)
        return added

    def watch(self, interval_s: float = 0.5, until_done: bool = True) -> None:
        """Index until every source has ended (or forever if until_done is False)."""
        while True:
            self.index_once()
            if until_done and not self.running_pids():
                self.index_once()
                if not any(s.capture_state == "running" for s in self.sources()):
                    if db.get_meta(self.conn, "stopped_epoch") is None:
                        db.set_meta(self.conn, "stopped_epoch", time.time())
                    return
            time.sleep(interval_s)

    # ------------------------------------------------------------ stop

    def stop(self, timeout_s: float = 10.0) -> None:
        db.set_meta(self.conn, "stopping", True)
        pids = self.running_pids()
        for pid in pids.values():
            try:
                os.killpg(pid, signal.SIGTERM)  # ffmpeg closes its segments cleanly
            except ProcessLookupError:
                pass
        deadline = time.time() + timeout_s
        while self.running_pids() and time.time() < deadline:
            time.sleep(0.1)
        for pid in self.running_pids().values():
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.index_once()
        if db.get_meta(self.conn, "stopped_epoch") is None:
            db.set_meta(self.conn, "stopped_epoch", time.time())

    # ------------------------------------------------------------ queries

    def segments(self, track: str | None = None, source_id: str | None = None,
                 after_rowid: int = 0) -> list[dict]:
        q = "SELECT rowid, * FROM segments WHERE rowid > ?"
        args: list = [after_rowid]
        if track:
            q += " AND track=?"
            args.append(track)
        if source_id:
            q += " AND source_id=?"
            args.append(source_id)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY rowid", args)]

    def close(self):
        self.conn.close()
