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
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from engine.capture import indexer
from engine.capture.command import TRACKS, build_command
from engine.capture.media import ffmpeg_bin, probe
from engine.core import contract as c
from engine.core import db
from engine.core.procs import process_stamp, same_process

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data" / "evening"
FOOTAGE_ROOT = Path.home() / "hackstage-date"  # never deleted from, whatever GREFIER_MEDIA says
MEDIA_ROOT = Path(os.environ.get("GREFIER_MEDIA", str(FOOTAGE_ROOT)))
MIN_FREE_GB = float(os.environ.get("GREFIER_MIN_FREE_GB", "5"))

# A data directory the application recognises as its own carries this marker.
# The application writes it when it creates the directory (or finds it empty),
# and adopts an unmarked directory only if, before opening it, it already held
# a Grefier database and nothing but the names below (directories made before
# the marker existed). Names alone prove nothing: an unmarked folder holding
# only `sources/` or `shots/` is refused (reviews a3 no. 1, a4 no. 1). A new
# evening touches only OWNED_BY_EVENING and moves `clips/`.
MARKER = ".grefier-data"
KNOWN_NAMES = {MARKER, "grefier.db", "grefier.db-wal", "grefier.db-shm", "sources", "clips",
               "previous", "render.log", "sync.log", "shots", "shots.log", "audio.log",
               "uploads"}
OWNED_BY_EVENING = ("sources", "shots", "uploads")  # capture media, shot thumbnails, received files (A12)


def data_dir() -> Path:
    return Path(os.environ.get("GREFIER_DATA", str(DEFAULT_DATA)))


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def proxy_url(source_id: str) -> str:
    return f"/media/sources/{source_id}/proxy.m3u8"


# ---------------------------------------------------------------- presets


MAX_SOURCES = 8  # AQ: four cameras and the desk mix are five sources (the plan said 1-4)


def load_preset(path: Path | str) -> dict:
    """A preset: {name, speed, sources: [{id, name, input_kind, uri, angle,
    rights, start_position_s, offset_s?, avoid_regions?}]}. No video inside."""
    preset = json.loads(Path(path).read_text(encoding="utf-8"))
    if not 1 <= len(preset.get("sources", [])) <= MAX_SOURCES:
        raise ValueError(f"un preset are între 1 și {MAX_SOURCES} surse")
    ids = [str(s.get("id", "")) for s in preset["sources"]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:  # A1 backlog no. 2: refused before anything starts
        raise ValueError(f"două surse au același id: {', '.join(dup)}")
    return preset


def resolve_uri(uri: str) -> str:
    p = Path(os.path.expanduser(uri))
    if not p.is_absolute() and not (ROOT / p).exists():
        p = MEDIA_ROOT / p
    elif not p.is_absolute():
        p = ROOT / p
    return str(p)


def reference_id(preset: dict) -> str:
    """The source whose sound is the show clock: the one marked `sync_reference`,
    else the first sound-only source (the desk mix), else the first source."""
    sources = preset["sources"]
    marked = [s["id"] for s in sources if s.get("sync_reference")]
    if marked:
        return marked[0]
    for s in sources:
        if Path(str(s.get("uri", ""))).suffix.lower() in (".wav", ".m4a", ".aac", ".mp3", ".flac"):
            return s["id"]
    return sources[0]["id"]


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
        proxy_url=proxy_url(spec["id"]), continuous=bool(spec.get("continuous", False)),
    )


def remove_source(ev: "Evening", source_id: str) -> c.Source:
    """CONTRACT 0.15.0 (A12): a source leaves the evening. Its capture stops, its row
    goes (its segments and shots stay on disk and in their tables for the clips
    already made, but nothing reads them for a new edit), a system line goes in the
    journal and `source.removed` is written. KeyError: no such source; ValueError
    (Romanian): the last source, or the sound the evening's clock follows."""
    from engine.capture import uploads as up_store
    src = ev.source(source_id)
    if src is None:
        raise KeyError(source_id)
    if src.sync_reference:
        raise ValueError(f"„{src.name}” e sunetul după care merge ceasul serii; nu poate fi scoasă.")
    if len(ev.sources()) <= 1:
        raise ValueError(f"„{src.name}” e singura sursă a serii; nu poate fi scoasă.")
    row = ev.source_row(source_id)
    if row is not None and row["pid"]:
        try:
            os.killpg(int(row["pid"]), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    up_store.ensure_tables(ev.conn)
    with db.write(ev.conn):
        ev.conn.execute("DELETE FROM sources WHERE id=?", (source_id,))
        ev.conn.execute("INSERT INTO events(type, data) VALUES (?, ?)",
                        ("source.removed", json.dumps({"source_id": source_id})))
        ev.journal(f"Camera „{src.name}” a fost scoasă din seară; montajele de acum încolo "
                   "nu o mai folosesc.", source_id)
        # the upload it came from goes with it
        for r in ev.conn.execute("SELECT id, data FROM uploads").fetchall():
            if json.loads(r["data"]).get("source_id") == source_id:
                ev.conn.execute("DELETE FROM uploads WHERE id=?", (r["id"],))
                ev.conn.execute("INSERT INTO events(type, data) VALUES (?, ?)",
                                ("upload.removed", json.dumps({"upload_id": r["id"]})))
    return src


# ---------------------------------------------------------------- state helpers


def _protected(path: Path) -> str | None:
    """Why `path` may never be wiped as an evening's data directory, or None."""
    p = path.resolve()
    home = Path.home().resolve()
    for footage in {FOOTAGE_ROOT.resolve(), MEDIA_ROOT.resolve()}:
        if p == footage or footage in p.parents or p in footage.parents:
            return f"dosarul {p} ține de filmări ({footage})"
    if p in (Path("/"), home, ROOT.resolve()) or p in home.parents:
        return f"dosarul {p} e prea larg"
    return None


def _holds_grefier_db(path: Path) -> bool:
    """A database the application made: the file opens read-only and has the
    application's tables. Checked before anything opens it for writing."""
    f = path / "grefier.db"
    if not f.is_file():
        return False
    try:
        conn = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
        try:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return {"sources", "segments", "journal", "evening"} <= names


def check_data_dir(path: Path) -> None:
    """Refuse (RuntimeError, Romanian) a directory that is not the application's own:
    only a directory with the marker may be wiped."""
    why = _protected(path)
    if why:
        raise RuntimeError(f"{why}; GREFIER_DATA trebuie să fie un dosar de date Grefier")
    if not path.exists() or (path / MARKER).exists():
        return
    foreign = sorted(x.name for x in path.iterdir() if x.name not in KNOWN_NAMES)
    what = f"conține {', '.join(foreign[:3])}" if foreign else f"nu are semnul {MARKER}"
    raise RuntimeError(f"dosarul {path} nu e un dosar de date Grefier ({what}); "
                       "alegeți alt GREFIER_DATA")


def claim_data_dir(root: Path) -> None:
    """Decide ownership before anything is written into `root` (review A5, no. 1):
    a missing or empty directory becomes ours (marker), a marked one is ours, an
    unmarked one from before the marker is adopted only if it already held our
    database and only our names. Anything else raises (Romanian) before a
    database, a log or a directory is made there, so a refused directory stays
    refused on every later start."""
    why = _protected(root)
    if why:
        raise RuntimeError(f"{why}; GREFIER_DATA trebuie să fie un dosar de date Grefier")
    if root.exists() and not root.is_dir():
        raise RuntimeError(f"{root} nu e un dosar; alegeți alt GREFIER_DATA")
    if (root / MARKER).exists():
        return
    fresh = not root.exists() or not any(root.iterdir())
    legacy = (not fresh and _holds_grefier_db(root)
              and all(x.name in KNOWN_NAMES for x in root.iterdir()))
    if not (fresh or legacy):
        check_data_dir(root)  # raises with the reason
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text("Dosar de date Grefier (o seară).\n")


class Evening:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())
        claim_data_dir(self.root)
        self.conn = db.connect(self.root / "grefier.db")

    # -- reading

    def sources(self) -> list[c.Source]:
        rows = self.conn.execute(
            "SELECT data, offset_s, sync_confidence, sync_state, sync_reference "
            "FROM sources ORDER BY position").fetchall()
        return [self._source(r) for r in rows]

    @staticmethod
    def _source(r) -> c.Source:
        src = c.Source.model_validate_json(r["data"])
        if r["offset_s"] is not None:
            src.offset_s = r["offset_s"]
        if r["sync_confidence"] is not None:
            src.sync_confidence = r["sync_confidence"]
        if r["sync_state"] is not None:
            src.sync_state = r["sync_state"]
        src.sync_reference = bool(r["sync_reference"])
        return src

    def source(self, source_id: str) -> c.Source | None:
        r = self.conn.execute(
            "SELECT data, offset_s, sync_confidence, sync_state, sync_reference "
            "FROM sources WHERE id=?", (source_id,)).fetchone()
        return self._source(r) if r else None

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
        """Capture fields only; the sync fields are written once, at insert, and
        afterwards only by set_sync."""
        seq = self.conn.execute("SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM sources").fetchone()[0]
        exists = self.source_row(src.id)
        if exists:
            self.conn.execute(
                "UPDATE sources SET data=?, media=COALESCE(?, media), pid=COALESCE(?, pid), "
                "updated_seq=? WHERE id=?", (src.model_dump_json(), media, pid, seq, src.id))
        else:
            pos = self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            self.conn.execute(
                "INSERT INTO sources(id, position, data, media, pid, updated_seq, offset_s, "
                "sync_confidence, sync_state, sync_reference) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (src.id, pos, src.model_dump_json(), media or "av", pid, seq, src.offset_s,
                 src.sync_confidence, getattr(src.sync_state, "value", src.sync_state),
                 int(src.sync_reference)))

    def set_sync(self, source_id: str, offset_s: float | None = None,
                 confidence: float | None = None, state: str | None = None) -> None:
        """The sync result of one source. A new offset moves the show times of
        every segment already indexed in the same transaction, so the index never
        holds two offsets (review A1, no. 3). The indexer reads the offset inside
        its INSERT, so a segment added at the same moment gets the new one too.
        Segment files and source times do not change: clips are cut by source time."""
        with db.write(self.conn):
            seq = self.conn.execute(
                "SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM sources").fetchone()[0]
            if offset_s is not None:
                self.conn.execute(
                    "UPDATE segments SET start_t = source_start + ?, end_t = source_end + ? "
                    "WHERE source_id=?", (offset_s, offset_s, source_id))
                self.conn.execute(  # the shots of the source follow the same rule (A4)
                    "UPDATE shots SET start_t = source_start + ?, end_t = source_end + ?, "
                    "updated_seq = (SELECT COALESCE(MAX(updated_seq), 0) + 1 FROM shots) "
                    "WHERE source_id=?", (offset_s, offset_s, source_id))
            self.conn.execute(
                "UPDATE sources SET offset_s=COALESCE(?, offset_s), "
                "sync_confidence=COALESCE(?, sync_confidence), sync_state=COALESCE(?, sync_state), "
                "updated_seq=? WHERE id=?",
                (offset_s, confidence, state, seq, source_id))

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
        self.reset()

        speed = float(speed or preset.get("speed", 1))
        db.set_meta(self.conn, "preset", preset)
        db.set_meta(self.conn, "preset_path", str(preset_path))
        db.set_meta(self.conn, "speed", speed)
        db.set_meta(self.conn, "started_at", now_iso())
        db.set_meta(self.conn, "started_epoch", time.time())

        ref = reference_id(preset)
        for spec in preset["sources"]:
            src = make_source(spec)
            if src.id == ref:  # the show clock is this source's sound
                src.sync_reference, src.sync_state = True, "locked"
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
        self._spawn_sync()
        self._spawn_shots()
        self._spawn_audio()
        self._spawn_brain()
        self._spawn_render()
        return self.sources()

    # ------------------------------------------------------------ the sync process

    def _spawn_sync(self) -> None:
        """Card A3: the sync runs beside the capture, in its own process, and ends by
        itself after the capture. GREFIER_SYNC=0 leaves it out."""
        from engine.sync.live import enabled, spawn_args
        if enabled():
            self._spawn_worker("sync", spawn_args())

    def _spawn_shots(self) -> None:
        """Card A4: shots, angles and video signals, a process of their own that
        reads only the small copy. GREFIER_SHOTS=0 leaves it out."""
        if os.environ.get("GREFIER_SHOTS", "1") != "0":
            import sys
            self._spawn_worker("shots", [sys.executable, "-m", "engine.shots", "watch"])

    def _spawn_audio(self) -> None:
        """Card A5: audio signals, beats, journal and the potential curve, from the
        reference's analysis sound. GREFIER_AUDIO=0 leaves it out."""
        from engine.signals.live import enabled
        if enabled():
            import sys
            self._spawn_worker("audio", [sys.executable, "-m", "engine.signals", "watch"])

    def _spawn_brain(self) -> None:
        """Card A6: moments, their states and the Redactor, a process of its own
        that reads the database only. GREFIER_BRAIN=0 leaves it out."""
        if os.environ.get("GREFIER_BRAIN", "1") != "0":
            import sys
            self._spawn_worker("brain", [sys.executable, "-m", "engine.moments", "watch"])

    def _spawn_render(self) -> None:
        """Card A8: the render process, the road from an edit to the queue.
        GREFIER_RENDER=0 leaves it out."""
        if os.environ.get("GREFIER_RENDER", "1") != "0":
            import sys
            self._spawn_worker("render", [sys.executable, "-m", "engine.render", "watch"])

    def _spawn_worker(self, name: str, args: list[str]) -> None:
        if not self.running_pids():
            return
        log = open(self.root / f"{name}.log", "ab")
        proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=log, start_new_session=True,
                                env={**os.environ, "GREFIER_DATA": str(self.root)})
        log.close()
        db.set_meta(self.conn, f"{name}_pid", {"pid": proc.pid, "started": process_stamp(proc.pid)})

    def worker_pid(self, name: str) -> int | None:
        """A worker's pid, only while that very process runs (same start time as
        when it was spawned; review A3, no. 2). A bare pid from an older database
        cannot be proven ours and counts as gone."""
        job = db.get_meta(self.conn, f"{name}_pid")
        if not isinstance(job, dict):
            return None
        try:
            os.waitpid(job["pid"], os.WNOHANG)
        except ChildProcessError:
            pass
        return job["pid"] if same_process(job["pid"], job.get("started")) else None

    def sync_pid(self) -> int | None:
        return self.worker_pid("sync")

    def shots_pid(self) -> int | None:
        return self.worker_pid("shots")

    def clear_worker_pid(self, name: str, pid: int) -> None:
        """Called by a worker when it exits."""
        job = db.get_meta(self.conn, f"{name}_pid")
        if isinstance(job, dict) and job.get("pid") == pid:
            db.set_meta(self.conn, f"{name}_pid", None)

    def clear_sync_pid(self, pid: int) -> None:
        self.clear_worker_pid("sync", pid)

    def _stop_worker(self, name: str, timeout_s: float = 3.0) -> None:
        pid = self.worker_pid(name)
        if pid is not None:
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pid = None
        if pid is not None:
            deadline = time.time() + timeout_s
            while self.worker_pid(name) and time.time() < deadline:
                time.sleep(0.05)
            if self.worker_pid(name):
                os.killpg(pid, signal.SIGKILL)
        db.set_meta(self.conn, f"{name}_pid", None)

    def _stop_sync(self, timeout_s: float = 3.0) -> None:
        self._stop_worker("sync", timeout_s)

    def reset(self) -> None:
        """Make room for a new evening (review A1, no. 1). Only inside a directory
        the application recognises as its own; refuses otherwise. Deletes the
        capture media (`sources/`, made again from the footage), empties the
        tables in place (a server already connected keeps its database), and
        moves the previous evening's clips with their queue rows to
        `previous/<start>/` instead of deleting them. Clip numbers keep counting."""
        check_data_dir(self.root)
        self._stop_sync()  # it would write the old evening's results into the new one
        self._stop_worker("shots")
        self._stop_worker("audio")
        self._stop_worker("brain")
        self._stop_worker("render")
        old_start = db.get_meta(self.conn, "started_at")
        clips = self.conn.execute("SELECT data FROM clips ORDER BY created_seq").fetchall()
        clip_dir = self.root / "clips"
        if clips or (clip_dir.is_dir() and any(clip_dir.iterdir())):
            stamp = (old_start or now_iso()).replace(":", "-")
            keep = self.root / "previous" / stamp
            keep.mkdir(parents=True, exist_ok=True)
            (keep / "clips.json").write_text(
                "[" + ",\n".join(r["data"] for r in clips) + "]\n", encoding="utf-8")
            if clip_dir.is_dir() and not clip_dir.is_symlink():
                os.replace(clip_dir, keep / "clips")
        for name in OWNED_BY_EVENING:
            path = self.root / name
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
        next_clip = db.get_meta(self.conn, "next_clip")
        from engine.capture import uploads as up_store
        up_store.ensure_tables(self.conn)
        with db.write(self.conn):
            for table in ("sources", "segments", "clips", "journal", "evening", "shots", "uploads",
                          "events", "chat_requests", "chat_replies",
                          "signal_chunks", "beats", "beat_windows", "moments", "markers",
                          "editor_calls", "edits", "people"):
                self.conn.execute(f"DELETE FROM {table}")
            # review A9T no. 1: Claude's answers of the old evening are never read by
            # the new one (the same moment ids come back); the spend stays in the
            # project's ledger (engine/core/claude.py), where the cap applies
            if self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vision'"
                                 ).fetchone():
                self.conn.execute("DELETE FROM vision")
            if next_clip is not None:
                db.set_meta(self.conn, "next_clip", next_clip)
        (self.root / MARKER).write_text("Dosar de date Grefier (o seară).\n")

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
        # A12: the segments of a removed source are kept for its clips, never shown
        q = "SELECT rowid, * FROM segments WHERE rowid > ? AND source_id IN (SELECT id FROM sources)"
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
