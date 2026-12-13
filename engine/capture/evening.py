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
FOOTAGE_ROOT = Path.home() / "hackstage-date"  # never deleted from, whatever GREFFIER_MEDIA says
MEDIA_ROOT = Path(os.environ.get("GREFFIER_MEDIA", str(FOOTAGE_ROOT)))
MIN_FREE_GB = float(os.environ.get("GREFFIER_MIN_FREE_GB", "5"))

# A data directory the application recognises as its own carries this marker.
# The application writes it when it creates the directory (or finds it empty),
# and adopts an unmarked directory only if, before opening it, it already held
# a Greffier database and nothing but the names below (directories made before
# the marker existed). Names alone prove nothing: an unmarked folder holding
# only `sources/` or `shots/` is refused (reviews a3 no. 1, a4 no. 1). A new
# evening touches only OWNED_BY_EVENING and moves `clips/`.
MARKER = ".greffier-data"
PREVIOUS_MARKER = ".grefier-data"
KNOWN_NAMES = {MARKER, PREVIOUS_MARKER, "grefier.db", "grefier.db-wal", "grefier.db-shm",
               "greffier.db", "greffier.db-wal", "greffier.db-shm", "sources", "clips",
               "previous", "render.log", "sync.log", "shots", "shots.log", "audio.log",
               "uploads", "capture.log", "server.log", "brain.log", "audio.log", "render.log",
               "chat.log", "net.json", "demo.json", "demo.log", "raspunsuri", ".greffier-demo"}  # A15
OWNED_BY_EVENING = ("sources", "shots", "uploads")  # capture media, shot thumbnails, received files (A12)


def data_dir() -> Path:
    return Path(os.environ.get("GREFFIER_DATA", str(DEFAULT_DATA)))


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def proxy_url(source_id: str) -> str:
    return f"/media/sources/{source_id}/proxy.m3u8"


# ---------------------------------------------------------------- presets


MAX_SOURCES = 8  # AQ: four cameras and the desk mix are five sources (the plan said 1-4)


def load_preset(path: Path | str) -> dict:
    """A preset: {name, speed, sources: [{id, name, input_kind, uri, angle,
    rights, start_position_s, offset_s?, avoid_regions?}]}. No video inside.
    A13: or a playlist {name, speed, playlist: [preset paths], repeat?, min_length_s?}:
    the recordings run one after another on one show clock, each with its own sources."""
    preset = json.loads(Path(path).read_text(encoding="utf-8"))
    if "playlist" in preset:
        items = preset.get("playlist") or []
        if not items or not all(isinstance(x, str) for x in items):
            raise ValueError("lista de redare trebuie să numească cel puțin un preset")
        for item in items:
            if "playlist" in load_preset(item_path(item)):
                raise ValueError("o listă de redare nu poate conține altă listă")
        return preset
    if not 1 <= len(preset.get("sources", [])) <= MAX_SOURCES:
        raise ValueError(f"un preset are între 1 și {MAX_SOURCES} surse")
    ids = [str(s.get("id", "")) for s in preset["sources"]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:  # A1 backlog no. 2: refused before anything starts
        raise ValueError(f"două surse au același id: {', '.join(dup)}")
    return preset


def item_path(item: str) -> Path:
    """A playlist item: a preset path, absolute or relative to the repository."""
    p = Path(os.path.expanduser(item))
    return p if p.is_absolute() else ROOT / p


def item_specs(item: dict, k: int) -> list[dict]:
    """The sources of playlist item `k` (1-based): ids and names made unique for the
    evening, so segments, shots, sync and clips of two items never mix."""
    out = []
    for spec in item["sources"]:
        out.append({**spec, "id": f"p{k}-{spec['id']}", "name": f"{spec.get('name', spec['id'])} · {k}"})
    return out


def reference_at(conn, t: float) -> str | None:
    """Review a13, nr. 2: the sound reference of the recording that played at show
    time `t` (a playlist keeps one per recording, in `starts`); None when the
    evening has one recording, or the start does not say (the current one holds)."""
    pl = db.get_meta(conn, "playlist")
    if not isinstance(pl, dict):
        return None
    best = None
    for st in sorted(pl.get("starts") or [], key=lambda x: x.get("t", 0.0)):
        if st.get("t", 0.0) <= t + 1e-6:
            best = st.get("ref") or None
    return best


def playlist_pending(conn) -> bool:
    """A13: a playlist evening with recordings still to come (or the next one not
    started yet): the capture is not over even if every source has ended."""
    pl = db.get_meta(conn, "playlist")
    return isinstance(pl, dict) and not pl.get("done", False)


def capture_over(conn, sources: list) -> bool:
    """Every source has ended and no recording is left in the playlist."""
    return bool(sources) and all(getattr(s.capture_state, "value", s.capture_state)
                                 in ("ended", "failed", "refused") for s in sources) \
        and not playlist_pending(conn)


def current_item_ids(conn) -> set[str] | None:
    """The source ids of the playlist item now playing; None without a playlist."""
    pl = db.get_meta(conn, "playlist")
    return set(pl.get("current_ids") or []) if isinstance(pl, dict) else None


def resolve_uri(uri: str) -> str:
    p = Path(os.path.expanduser(uri))
    if not p.is_absolute() and not (ROOT / p).exists():
        p = MEDIA_ROOT / p
    elif not p.is_absolute():
        p = ROOT / p
    return str(p)


SOUND_SUFFIXES = (".wav", ".m4a", ".aac", ".mp3", ".flac", ".aif", ".aiff")


def is_sound_input(spec: dict) -> bool:
    """AS: a source with no picture, the evening's own sound input: a sound file, or a
    preset source marked `"sound_input": true` (e.g. a sound-only capture device, uri
    ":<audio index>" on macOS)."""
    return bool(spec.get("sound_input")) or \
        Path(str(spec.get("uri", ""))).suffix.lower() in SOUND_SUFFIXES


def reference_id(preset: dict) -> str:
    """The source whose sound is the show clock: the one marked `sync_reference`,
    else the first sound-only source (the desk mix), else the first source."""
    sources = preset["sources"]
    marked = [s["id"] for s in sources if s.get("sync_reference")]
    if marked:
        return marked[0]
    for s in sources:
        if is_sound_input(s):
            return s["id"]
    for s in sources:  # AF: fill footage shares no sound with the evening
        if not s.get("fill"):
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
        fill=bool(spec.get("fill", False)), recorded_at=spec.get("recorded_at"),
    )


def sound_devices(ffmpeg: str | None = None) -> list[dict]:
    """AS: the sound inputs the laptop sees (macOS avfoundation), [{index, name}].
    Empty when ffmpeg cannot list them (another system, no permission)."""
    try:
        out = subprocess.run([ffmpeg or ffmpeg_bin(), "-hide_banner", "-f", "avfoundation",
                              "-list_devices", "true", "-i", ""], stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=10).stderr.decode(errors="replace")
    except Exception:  # noqa: BLE001
        return []
    return parse_devices(out)


def parse_devices(text: str) -> list[dict]:
    import re
    found, audio = [], False
    for line in text.splitlines():
        if "audio devices" in line:
            audio = True
            continue
        if "video devices" in line:
            audio = False
            continue
        m = re.search(r"\]\s*\[(\d+)\]\s*(.+)$", line)
        if audio and m:
            found.append({"index": int(m.group(1)), "name": m.group(2).strip()})
    return found


def add_sound_device(ev: "Evening", device: str | int, name: str | None = None) -> c.Source:
    """AS (CONTRACT 0.18.0): a sound-only capture device (the desk through a sound
    card) joins the running evening as its sound input. `device`: the index or the
    name from `sound_devices()`. The show clock stays as it is: the source starts
    `searching` at the present show time and the sync process aligns it on the
    reference like any source; clips take its sound once it is locked and covers
    them. ValueError (Romanian): no such device, or no evening running."""
    if db.get_meta(ev.conn, "started_epoch") is None:
        raise ValueError("Nicio seară nu rulează.")
    if isinstance(device, int) or str(device).isdigit():
        idx = int(device)
        label = name
    else:
        got = [d for d in sound_devices() if d["name"] == str(device)]
        if not got:
            raise ValueError(f"Intrarea de sunet „{device}” nu se vede pe acest calculator.")
        idx, label = got[0]["index"], name or got[0]["name"]
    n = 1 + sum(1 for s in ev.sources() if s.id.startswith("sound-in-"))
    t = ev.now_t()
    spec = {"id": f"sound-in-{n}", "name": label or f"Intrarea de sunet {n}",
            "input_kind": "device", "uri": f":{idx}", "sound_input": True, "angle": "other",
            "continuous": True}
    src = make_source(spec)
    src.offset_s, src.has_audio, src.capture_state = round(t, 3), True, "starting"
    src.proxy_url = None
    pl = db.get_meta(ev.conn, "playlist")
    with db.write(ev.conn):
        if isinstance(pl, dict):  # A13: it belongs to the recording now playing
            pl["current_ids"] = list(pl.get("current_ids") or []) + [src.id]
            db.set_meta(ev.conn, "playlist", pl)
        ev.save_source(src, "a")
    pid = ev._spawn(src, src.uri, 1.0, "a")
    src.capture_state = "running"
    with db.write(ev.conn):
        ev.save_source(src, "a", pid)
        ev.journal(f"Intrarea de sunet „{src.name}” a pornit; se aliniază pe ceasul serii, "
                   f"apoi clipurile pe care le acoperă îi iau sunetul.", src.id)
    return src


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
        # review a13, nr. 3: an edit planned before the removal still renders from the
        # archive, which stays: the source's description is kept for the render
        gone = db.get_meta(ev.conn, "removed_sources") or {}
        gone[source_id] = src.model_dump(mode="json")
        db.set_meta(ev.conn, "removed_sources", gone)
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


def _holds_greffier_db(path: Path) -> bool:
    """A database the application made: the file opens read-only and has the
    application's tables. Checked before anything opens it for writing."""
    f = db.evening_path(path)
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
        raise RuntimeError(f"{why}; GREFFIER_DATA trebuie să fie un dosar de date Greffier")
    if not path.exists() or (path / MARKER).exists() or (path / PREVIOUS_MARKER).exists():
        return
    foreign = sorted(x.name for x in path.iterdir() if x.name not in KNOWN_NAMES)
    what = f"conține {', '.join(foreign[:3])}" if foreign else f"nu are semnul {MARKER}"
    raise RuntimeError(f"dosarul {path} nu e un dosar de date Greffier ({what}); "
                       "alegeți alt GREFFIER_DATA")


def claim_data_dir(root: Path) -> None:
    """Decide ownership before anything is written into `root` (review A5, no. 1):
    a missing or empty directory becomes ours (marker), a marked one is ours, an
    unmarked one from before the marker is adopted only if it already held our
    database and only our names. Anything else raises (Romanian) before a
    database, a log or a directory is made there, so a refused directory stays
    refused on every later start."""
    why = _protected(root)
    if why:
        raise RuntimeError(f"{why}; GREFFIER_DATA trebuie să fie un dosar de date Greffier")
    if root.exists() and not root.is_dir():
        raise RuntimeError(f"{root} nu e un dosar; alegeți alt GREFFIER_DATA")
    if (root / MARKER).exists() or (root / PREVIOUS_MARKER).exists():
        return
    fresh = not root.exists() or not any(root.iterdir())
    legacy = (not fresh and _holds_greffier_db(root)
              and all(x.name in KNOWN_NAMES for x in root.iterdir()))
    if not (fresh or legacy):
        check_data_dir(root)  # raises with the reason
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text("Dosar de date Greffier (o seară).\n")


class Evening:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())
        claim_data_dir(self.root)
        self.conn = db.connect(db.evening_path(self.root))

    # -- reading

    def sources(self) -> list[c.Source]:
        rows = self.conn.execute(
            "SELECT data, offset_s, sync_confidence, sync_state, sync_reference "
            "FROM sources ORDER BY position").fetchall()
        return self._overlay([self._source(r) for r in rows])

    def _overlay(self, srcs: list[c.Source]) -> list[c.Source]:
        """AFE: what the workers learned about a source after it started, kept in meta
        so a capture writing its own description never undoes it: fill footage found
        by the sync (`fill_sources`), the picture correction found by the render
        (`looks`)."""
        fill = db.get_meta(self.conn, "fill_sources") or {}
        looks = db.get_meta(self.conn, "looks") or {}
        for src in srcs:
            if src.id in fill:
                src.fill = True
            got = looks.get(src.id)
            if isinstance(got, dict) and got.get("correction"):
                src.picture_corrected = True
        return srcs

    def mark_fill(self, source_id: str, why: str) -> bool:
        """AFE: a source that cannot be aligned on the evening's sound becomes fill
        footage (once; a journal line says why). False when it already was."""
        with db.write(self.conn):
            fill = db.get_meta(self.conn, "fill_sources") or {}
            if source_id in fill:
                return False
            fill[source_id] = why
            db.set_meta(self.conn, "fill_sources", fill)
            src = self.source(source_id)
            self.journal(f"Sursa „{src.name if src else source_id}” nu are sunet comun cu seara "
                         f"({why}); e folosită ca imagine de umplutură, în cadre scurte peste "
                         "sunetul înregistrării principale.", source_id)
        return True

    def render_sources(self) -> list[c.Source]:
        """Review a13, nr. 3: the evening's sources plus those removed after an edit
        may have been planned on them (their archive stays); only the render reads
        these, a new plan sees `sources()` alone."""
        out = self.sources()
        have = {s.id for s in out}
        for sid, d in (db.get_meta(self.conn, "removed_sources") or {}).items():
            if sid not in have:
                try:
                    out.append(c.Source.model_validate(d))
                except Exception:  # noqa: BLE001  an unreadable description: not rendered
                    continue
        return out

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
        return self._overlay([self._source(r)])[0] if r else None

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

    def start(self, preset_path: Path | str, speed: float | None = None,
              hold: bool = False) -> list[c.Source]:
        """Start an evening. A15: with `hold`, the workers are spawned and load their
        models first; the capture starts only at `release()` (engine/core/warm.py)."""
        if self.running_pids():
            raise RuntimeError("o seară rulează deja în acest dosar; opriți-o întâi")
        preset = load_preset(preset_path)
        free_gb = shutil.disk_usage(self.root).free / 1e9
        if free_gb < MIN_FREE_GB:
            raise RuntimeError(f"pe disc mai sunt {free_gb:.1f} GB; trebuie cel puțin {MIN_FREE_GB:g} GB")
        self.reset()

        speed = float(speed or preset.get("speed", 1))
        specs = preset["sources"] if "playlist" not in preset else None
        if specs is None:  # A13: a playlist starts with its first recording
            item = load_preset(item_path(preset["playlist"][0]))
            specs = item_specs(item, 1)
            db.set_meta(self.conn, "playlist", {
                "name": preset.get("name", ""), "items": preset["playlist"],
                "repeat": bool(preset.get("repeat", False)),
                "min_length_s": float(preset.get("min_length_s", 0)), "index": 0, "count": 1,
                "pass": 1, "done": False, "current_ids": [x["id"] for x in specs],
                "starts": [{"k": 1, "t": 0.0, "pass": 1, "name": item.get("name", ""),
                            "ref": reference_id({"sources": specs})}]})
            preset = {**item, "sources": specs, "playlist_name": preset.get("name", "")}
        db.set_meta(self.conn, "preset", preset)
        db.set_meta(self.conn, "preset_path", str(preset_path))
        db.set_meta(self.conn, "speed", speed)
        db.set_meta(self.conn, "started_at", now_iso())
        db.set_meta(self.conn, "started_epoch", time.time())
        for k in [r[0] for r in self.conn.execute("SELECT key FROM evening WHERE key LIKE 'warm\\_%' ESCAPE '\\'")]:
            db.set_meta(self.conn, k, None)
        if hold:
            db.set_meta(self.conn, "hold", True)
            db.set_meta(self.conn, "held_specs", specs)
        else:
            db.set_meta(self.conn, "hold", False)
            self._start_sources(specs, speed, 0.0)
        self._spawn_sync()
        self._spawn_shots()
        self._spawn_audio()
        self._spawn_brain()
        self._spawn_render()
        return self.sources()

    def _start_sources(self, specs: list[dict], speed: float, t0: float) -> None:
        """Start the capture of `specs`; show time `t0` is their start (A13: a playlist
        item after the first starts where the evening's clock is)."""
        ref = reference_id({"sources": specs})
        for spec in specs:
            src = make_source(spec)
            src.offset_s = round(src.offset_s + t0, 3)
            if src.id == ref:  # the show clock is this source's sound
                src.sync_reference, src.sync_state = True, "locked"
            src.capture_state = "starting"
            uri = resolve_uri(spec["uri"]) if src.input_kind == "file" else spec["uri"]
            media = "a" if is_sound_input(spec) and src.input_kind != "file" else "av"
            if media == "a":
                src.has_audio = True
            if src.input_kind == "file":
                pr = probe(uri, src.start_position_s)
                src.width, src.height, src.fps, src.has_audio = pr.width, pr.height, pr.fps, pr.has_audio
                # review AS no. 1: one value for a sound-only source everywhere ("a"; the
                # probe says "audio"), so the sound selector sees a preset's sound file
                media = "a" if pr.media == "audio" else pr.media
                if not pr.ok:
                    src.capture_state, src.message = "refused", pr.message
                    self.save_source(src, media)
                    self.journal(f"Sursa „{src.name}” a fost refuzată la pornire.", src.id)
                    continue
            pid = self._spawn(src, uri, speed, media)
            src.capture_state = "running"
            self.save_source(src, media, pid)

    def release(self) -> list[c.Source]:
        """A15: the held evening's capture starts now; show time 0 is this moment."""
        specs = db.get_meta(self.conn, "held_specs")
        if not db.get_meta(self.conn, "hold", False) or specs is None:
            return self.sources()
        db.set_meta(self.conn, "started_at", now_iso())
        db.set_meta(self.conn, "started_epoch", time.time())
        self._start_sources(specs, self.speed(), 0.0)
        db.set_meta(self.conn, "held_specs", None)
        db.set_meta(self.conn, "hold", False)
        return self.sources()

    def advance_playlist(self) -> bool:
        """A13: when every source of the playing recording has ended, the next one
        starts at the present show time (or the list ends). Runs in the indexer.
        Returns True when something changed."""
        pl = db.get_meta(self.conn, "playlist")
        if not isinstance(pl, dict) or pl.get("done") or db.get_meta(self.conn, "stopping", False):
            return False
        cur = set(pl.get("current_ids") or [])
        states = {s.id: getattr(s.capture_state, "value", s.capture_state) for s in self.sources()}
        if any(states.get(i) in ("starting", "running") for i in cur):
            return False
        t = self.now_t()
        nxt = (pl["index"] + 1) % len(pl["items"])
        if nxt == 0 and (not pl.get("repeat") or t >= pl.get("min_length_s", 0)):
            pl["done"] = True
            db.set_meta(self.conn, "playlist", pl)
            with db.write(self.conn):
                self.journal(f"Lista de redare s-a încheiat după {len(pl['starts'])} înregistrări "
                             f"și {pl['pass']} treceri.")
            return True
        item = load_preset(item_path(pl["items"][nxt]))
        k = pl["count"] + 1
        specs = item_specs(item, k)
        pass_no = pl["pass"] + (1 if nxt == 0 else 0)
        pl.update(index=nxt, count=k, current_ids=[x["id"] for x in specs], **{"pass": pass_no})
        # review a13, nr. 2: each recording keeps its own sound reference
        pl["starts"].append({"k": k, "t": round(t, 3), "pass": pass_no, "name": item.get("name", ""),
                             "ref": reference_id({"sources": specs})})
        with db.write(self.conn):
            # the new recording's sound becomes the show clock; the ended sources keep
            # their offsets (their clips are cut by source time)
            self.conn.execute("UPDATE sources SET sync_reference=0 WHERE sync_reference=1")
            db.set_meta(self.conn, "playlist", pl)
            preset = db.get_meta(self.conn, "preset") or {}
            db.set_meta(self.conn, "preset", {**item, "sources": specs,
                                              "playlist_name": preset.get("playlist_name", "")})
            when = f"{t:.1f}".replace(".", ",")
            self.journal(f"Schimbare de înregistrare: începe partea {k} a serii, "
                         f"„{item.get('name', '')}” (trecerea {pass_no}), la {when} s.", t_s=t)
        self._start_sources(specs, self.speed(), t)
        return True

    # ------------------------------------------------------------ the sync process

    def _spawn_sync(self) -> None:
        """Card A3: the sync runs beside the capture, in its own process, and ends by
        itself after the capture. GREFFIER_SYNC=0 leaves it out."""
        from engine.sync.live import enabled, spawn_args
        if enabled():
            self._spawn_worker("sync", spawn_args())

    def _spawn_shots(self) -> None:
        """Card A4: shots, angles and video signals, a process of their own that
        reads only the small copy. GREFFIER_SHOTS=0 leaves it out."""
        if os.environ.get("GREFFIER_SHOTS", "1") != "0":
            import sys
            self._spawn_worker("shots", [sys.executable, "-m", "engine.shots", "watch"])

    def _spawn_audio(self) -> None:
        """Card A5: audio signals, beats, journal and the potential curve, from the
        reference's analysis sound. GREFFIER_AUDIO=0 leaves it out."""
        from engine.signals.live import enabled
        if enabled():
            import sys
            self._spawn_worker("audio", [sys.executable, "-m", "engine.signals", "watch"])

    def _spawn_brain(self) -> None:
        """Card A6: moments, their states and the Redactor, a process of its own
        that reads the database only. GREFFIER_BRAIN=0 leaves it out."""
        if os.environ.get("GREFFIER_BRAIN", "1") != "0":
            import sys
            self._spawn_worker("brain", [sys.executable, "-m", "engine.moments", "watch"])

    def _spawn_render(self) -> None:
        """Card A8: the render process, the road from an edit to the queue.
        GREFFIER_RENDER=0 leaves it out."""
        if os.environ.get("GREFFIER_RENDER", "1") != "0":
            import sys
            self._spawn_worker("render", [sys.executable, "-m", "engine.render", "watch"])

    def _spawn_worker(self, name: str, args: list[str], force: bool = False,
                      extra_env: dict | None = None) -> int | None:
        """A worker in its own session, its output in <data>/<name>.log. Without
        `force` only while the capture runs; the supervisor (A13) forces it."""
        if not force and not self.running_pids() and not db.get_meta(self.conn, "hold", False):
            return None
        log = open(self.root / f"{name}.log", "ab")
        proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=log, start_new_session=True,
                                env={**os.environ, **(extra_env or {}), "GREFFIER_DATA": str(self.root)})
        log.close()
        db.set_meta(self.conn, f"{name}_pid", {"pid": proc.pid, "started": process_stamp(proc.pid)})
        return proc.pid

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

    def _wait_for_renders(self) -> None:
        """Review A3 no. 3: a clip being rendered finishes before its folder and rows
        go; no new render starts meanwhile (`closing`). A render that does not end
        within GREFFIER_RENDER_WAIT_S refuses the new evening (Romanian) and changes nothing."""
        from engine.queue import store
        wait_s = float(os.environ.get("GREFFIER_RENDER_WAIT_S", "120"))
        db.set_meta(self.conn, "closing", True)
        try:
            deadline = time.time() + wait_s
            busy = store.renders_in_progress(self.root, self.conn)
            while busy and time.time() < deadline:
                time.sleep(0.2)
                busy = store.renders_in_progress(self.root, self.conn)
            if busy:
                raise RuntimeError(f"se randează încă {', '.join(busy)}; seara nouă nu a pornit. "
                                   "Încercați din nou după ce clipul intră în coadă.")
        except BaseException:
            db.set_meta(self.conn, "closing", False)
            raise
        # `closing` stays on while the workers stop; reset() clears it at its end

    def reset(self) -> None:
        """Make room for a new evening (review A1, no. 1). Only inside a directory
        the application recognises as its own; refuses otherwise. Deletes the
        capture media (`sources/`, made again from the footage), empties the
        tables in place (a server already connected keeps its database), and
        moves the previous evening's clips with their queue rows to
        `previous/<start>/` instead of deleting them. Clip numbers keep counting."""
        check_data_dir(self.root)
        self._wait_for_renders()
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
        from engine.core import heartbeat
        heartbeat.clear(self.conn)  # A13: the old evening's beats and restarts
        db.set_meta(self.conn, "closing", False)
        (self.root / MARKER).write_text("Dosar de date Greffier (o seară).\n")

    def _spawn(self, src: c.Source, uri: str, speed: float, media: str) -> int:
        out = self.root / "sources" / src.id
        for t in TRACKS:
            (out / t).mkdir(parents=True, exist_ok=True)
        cmd = build_command(ffmpeg_bin(), src.input_kind, uri, src.start_position_s,
                            speed, out, media,
                            os.environ.get("GREFFIER_PROXY_ENCODER", "libx264"))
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
        self.advance_playlist()
        return added

    def watch(self, interval_s: float = 0.5, until_done: bool = True) -> None:
        """Index until every source has ended (or forever if until_done is False)."""
        from engine.core import heartbeat
        while True:
            self.index_once()
            heartbeat.beat(self.conn, "capture", message=f"{len(self.running_pids())} surse în captură")
            if until_done and not self.running_pids():
                self.index_once()
                if not any(s.capture_state == "running" for s in self.sources()) and \
                        not playlist_pending(self.conn):
                    if db.get_meta(self.conn, "stopped_epoch") is None:
                        db.set_meta(self.conn, "stopped_epoch", time.time())
                    return
            time.sleep(interval_s)

    # ------------------------------------------------------------ stop

    def stop(self, timeout_s: float = 10.0) -> None:
        db.set_meta(self.conn, "stopping", True)
        pl = db.get_meta(self.conn, "playlist")
        if isinstance(pl, dict) and not pl.get("done"):  # A13: nothing more starts
            pl["done"] = True
            db.set_meta(self.conn, "playlist", pl)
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
