"""A12: a camera added from inside the application (CONTRACT §10): the desktop's
„Adaugă o cameră” and the phone's „Trimite o filmare” take the same road.

The server takes the file (`POST /api/uploads`, then `PUT .../file`, streamed to
`<data>/uploads/<id>/`), then starts `python -m engine.capture.uploads process
<id>` beside it. That process:
1. checks the file (a picture and a sound; refused only for what cannot be used);
2. converts it when the engine cannot read it as it is (HEVC, a variable frame
   rate, more pixels or frames than the clips need) to H.264 + AAC at a constant
   frame rate, on the hardware encoder;
3. aligns its sound on the reference's archive (card A3, `align_file`);
4. compares its picture with the sources already there, CLIP on aligned frames:
   a copy of an existing camera is `same_picture` and stops here;
5. otherwise captures it like any file source (segments, small copy, analysis
   sound; as fast as the machine goes) and adds it as a continuous camera at the
   offset found. It is never moved in time.

Every change of an upload is one row in `uploads` and one event in `events`
(read by the WebSocket in order); the server never computes anything heavy.
Nothing here knows a song, a performer, a venue or a file name.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from engine.core import contract as c
from engine.core import db

MAX_BYTES = 4 * 1024 ** 3        # CONTRACT §10
SAME_PICTURE = 0.9               # CONTRACT §10: similarity >= this is the same picture
SAME_INSTANTS = 6                # aligned frames compared per existing camera
SHORT_SIDE = 1080                # converted: the short side at most this (clips are 1080 x 1920)
MAX_FPS = 30.0                   # converted: at most this many frames a second (clips are 30)
CAPTURE_RATE = 40.0              # an added file is captured this many times faster than real time
UPLOAD_DIR = "uploads"
PROGRESS_EVERY_S = 0.25          # CONTRACT §10: at most 4 progress events a second

EVENT_OF_STATUS = {"aligned": "upload.aligned", "same_picture": "upload.same_picture",
                   "refused": "upload.refused"}


def ensure_tables(conn) -> None:
    """The two tables are in the evening's schema (engine/core/db.py); kept as a
    name so callers read the same everywhere."""
    return None


# ---------------------------------------------------------------- store


def emit(conn, kind: str, data: dict) -> None:
    ensure_tables(conn)
    conn.execute("INSERT INTO events(type, data) VALUES (?, ?)", (kind, json.dumps(data)))


def events_after(conn, seq: int) -> list[tuple[int, str, dict]]:
    ensure_tables(conn)
    return [(r["seq"], r["type"], json.loads(r["data"])) for r in conn.execute(
        "SELECT seq, type, data FROM events WHERE seq > ? ORDER BY seq", (seq,))]


def events_seq(conn) -> int:
    ensure_tables(conn)
    return conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events").fetchone()[0]


def load(conn, upload_id: str) -> c.Upload | None:
    ensure_tables(conn)
    r = conn.execute("SELECT data FROM uploads WHERE id=?", (upload_id,)).fetchone()
    return c.Upload.model_validate_json(r["data"]) if r else None


def all_uploads(conn) -> list[c.Upload]:
    ensure_tables(conn)
    return [c.Upload.model_validate_json(r["data"])
            for r in conn.execute("SELECT data FROM uploads ORDER BY position")]


def save(conn, up: c.Upload, kind: str | None = None) -> c.Upload:
    """Write the upload and its event in one transaction. `kind` defaults to the
    event of its status (`upload.updated` for the others)."""
    ensure_tables(conn)
    up = c.Upload.model_validate(up.model_dump(mode="json"))  # model_copy does not check
    kind = kind or EVENT_OF_STATUS.get(str(getattr(up.status, "value", up.status)), "upload.updated")
    with db.write(conn):
        if kind != "upload.created" and conn.execute(
                "SELECT 1 FROM uploads WHERE id=?", (up.id,)).fetchone() is None:
            return up  # removed (DELETE /api/uploads/<id>): nothing comes back
        pos = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM uploads").fetchone()[0]
        conn.execute("INSERT INTO uploads(id, position, data) VALUES (?,?,?) "
                     "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                     (up.id, pos, up.model_dump_json()))
        conn.execute("INSERT INTO events(type, data) VALUES (?, ?)",
                     (kind, json.dumps(up.model_dump(mode="json"))))
    return up


def remove(conn, upload_id: str) -> None:
    ensure_tables(conn)
    with db.write(conn):
        conn.execute("DELETE FROM uploads WHERE id=?", (upload_id,))
        conn.execute("INSERT INTO events(type, data) VALUES (?, ?)",
                     ("upload.removed", json.dumps({"upload_id": upload_id})))


def next_upload_id(conn) -> str:
    ensure_tables(conn)
    with db.write(conn):
        n = int(db.get_meta(conn, "upload_seq", 0)) + 1
        db.set_meta(conn, "upload_seq", n)
    return f"upload-{n:04d}"


def new_source_id(conn, upload_id: str) -> str:
    """`src-<upload id>`, never the id of a source already there (A1 backlog no. 2)."""
    base = f"src-{upload_id}"
    have = {r[0] for r in conn.execute("SELECT id FROM sources")}
    sid, k = base, 1
    while sid in have:
        k += 1
        sid = f"{base}-{k}"
    return sid


def sanitise(file_name: str) -> str:
    """A safe file name inside the upload's folder: the last path part, letters,
    digits, dot, dash and underscore only, at most 80 characters."""
    base = re.split(r"[\\/]", str(file_name or ""))[-1]
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("._-")[:60] or "filmare"
    ext = re.sub(r"[^A-Za-z0-9]+", "", ext)[:8].lower()
    return f"{stem}.{ext}" if ext else stem


def upload_dir(root: Path, upload_id: str) -> Path:
    return Path(root) / UPLOAD_DIR / upload_id


def received_path(root: Path, up: c.Upload) -> Path:
    return upload_dir(root, up.id) / ("in-" + sanitise(up.file_name))


def clock_text(t: float) -> str:
    m, s = divmod(max(0.0, t), 60)
    return f"{int(m)}:{s:04.1f}".replace(".", ",")


def num(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


# ---------------------------------------------------------------- 1. check


def inspect(path: Path) -> dict:
    """What the file holds: {video, audio, codec, width, height (after rotation),
    fps, vfr, duration_s}; {} when it is not a media file at all."""
    from engine.capture.media import _ffprobe_json, _rate
    try:
        data = _ffprobe_json(["-show_streams", "-show_format", str(path)])
    except Exception:  # noqa: BLE001  unreadable: not a video
        return {}
    streams = data.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    try:
        duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    out = {"video": bool(video), "audio": bool(audio), "duration_s": duration,
           "recorded_at": (data.get("format", {}).get("tags") or {}).get("creation_time"),
           "audio_codec": audio[0].get("codec_name") if audio else None}
    if video:
        v = video[0]
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        rot = rot or int((v.get("tags") or {}).get("rotate", 0) or 0)
        if abs(rot) % 180 == 90:
            w, h = h, w
        out["rotation"] = rot
        r, avg = _rate(v.get("r_frame_rate")), _rate(v.get("avg_frame_rate"))
        out.update(codec=v.get("codec_name"), width=w, height=h, fps=avg or r,
                   vfr=bool(r and avg and abs(r - avg) / r > 0.01), rotated=bool(rot))
    return out


def needs_conversion(info: dict) -> bool:
    return (info.get("codec") != "h264" or info.get("audio_codec") != "aac" or info.get("vfr")
            or info.get("rotated") or min(info.get("width") or 0, info.get("height") or 0) > SHORT_SIDE
            or (info.get("fps") or 0) > MAX_FPS + 0.5)


def target_size(w: int, h: int) -> tuple[int, int]:
    """The displayed size scaled so the short side is at most SHORT_SIDE (even)."""
    short = min(w, h)
    if short <= SHORT_SIDE:
        return w - w % 2, h - h % 2
    k = SHORT_SIDE / short
    return int(round(w * k / 2)) * 2, int(round(h * k / 2)) * 2


def convert(src: Path, dst: Path, info: dict) -> float:
    """H.264 + AAC at a constant frame rate, short side at most SHORT_SIDE, at most
    MAX_FPS. First all on the graphics chip (VideoToolbox decode, turn, scale and
    encode: a 94 s 2160x3840 60 fps HEVC file in about 33 s), then libx264 if that
    fails. Returns the seconds it took."""
    from engine.capture.media import ffmpeg_bin
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    tw, th = target_size(w, h) if w and h else (0, 0)
    fps = min(MAX_FPS, round(float(info.get("fps") or MAX_FPS), 3)) or MAX_FPS
    rot = int(info.get("rotation") or 0) % 360
    turn = {90: ["transpose_vt=dir=cclock"], 270: ["transpose_vt=dir=clock"],
            180: ["transpose_vt=dir=clock", "transpose_vt=dir=clock"]}.get(rot, [])
    gpu_vf = ",".join([f"fps={fps:g}", *turn] + ([f"scale_vt=w={tw}:h={th}"] if tw else []))
    cpu_vf = (f"scale={tw}:{th}," if tw else "") + f"fps={fps:g},format=yuv420p"
    tail = ["-map", "0:v:0", "-map", "0:a:0?", "-g", str(int(round(fps))), "-fps_mode", "cfr",
            "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart", str(dst)]
    head = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    tries = [
        # the picture is turned here, so the file's own turn is set to none
        head + ["-display_rotation:v:0", "0", "-hwaccel", "videotoolbox",
                "-hwaccel_output_format", "videotoolbox_vld", "-i", str(src), "-vf", gpu_vf,
                "-c:v", "h264_videotoolbox", "-b:v", "8M", "-profile:v", "high"] + tail,
        head + ["-i", str(src), "-vf", cpu_vf, "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20"] + tail,
    ]
    t0 = time.monotonic()
    err = ""
    for cmd in tries:
        r = subprocess.run(cmd, capture_output=True, timeout=1800)
        if r.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
            return round(time.monotonic() - t0, 1)
        err = r.stderr.decode(errors="replace")[-400:]
    raise RuntimeError(err)


# ---------------------------------------------------------------- 4. same picture


def file_frames(path: Path, times: list[float]) -> dict[float, np.ndarray]:
    """One small frame (RGB, 384 px wide) of a file at each of its own times."""
    from engine.capture.media import ffmpeg_bin
    out = {}
    for t in times:
        r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
                            "-i", str(path), "-frames:v", "1", "-vf", "scale=384:-2",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True, timeout=60)
        if r.returncode or not r.stdout:
            continue
        n = len(r.stdout) // 3
        hgt = n // 384
        if hgt * 384 * 3 != len(r.stdout):
            continue
        out[t] = np.frombuffer(r.stdout, np.uint8).reshape(hgt, 384, 3)
    return out


def similarity(embed, a: list[np.ndarray], b: list[np.ndarray]) -> float:
    """Median cosine of CLIP embeddings of paired frames (0..1)."""
    if not a or not b:
        return 0.0
    ea = embed(np.stack([_square(x) for x in a]))
    eb = embed(np.stack([_square(x) for x in b]))
    cos = np.sum(ea * eb, axis=1) / (np.linalg.norm(ea, axis=1) * np.linalg.norm(eb, axis=1) + 1e-9)
    return float(np.clip(np.median(cos), 0.0, 1.0))


def _square(img: np.ndarray, size: int = 224) -> np.ndarray:
    """Pad to a square and resize, so frames of any size stack together."""
    h, w = img.shape[:2]
    s = max(h, w)
    pad = np.zeros((s, s, 3), np.uint8)
    pad[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = img
    idx = (np.arange(size) * s / size).astype(int)
    return pad[idx][:, idx]


def same_picture(ev, path: Path, start_t: float, end_t: float, offset_s: float,
                 embed=None) -> tuple[str | None, float | None]:
    """The existing camera whose picture is most like the file's on the same show
    times, and that similarity; (None, None) when no camera overlaps it."""
    from engine.edit.vision import grab_batch
    best: tuple[str | None, float | None] = (None, None)
    for s in ev.sources():
        row = ev.source_row(s.id)
        if row is None or row["media"] != "av" or s.capture_state == "refused":
            continue
        seg = ev.conn.execute("SELECT MIN(start_t), MAX(end_t) FROM segments WHERE source_id=? "
                              "AND track='archive'", (s.id,)).fetchone()
        if seg[0] is None:
            continue
        a, b = max(start_t, seg[0]) + 0.5, min(end_t, seg[1]) - 0.5
        if b - a < 1.0:
            continue
        times = [round(a + (b - a) * (k + 0.5) / SAME_INSTANTS, 3) for k in range(SAME_INSTANTS)]
        theirs = grab_batch(ev.conn, ev.root, s, times)
        mine = file_frames(path, [t - offset_s for t in times])
        pairs = [(mine[t - offset_s], theirs[t]) for t in times
                 if (t - offset_s) in mine and t in theirs]
        if not pairs:
            continue
        if embed is None:
            from engine.shots.model import encoder
            embed = encoder().images
        sim = similarity(embed, [p[0] for p in pairs], [p[1] for p in pairs])
        if best[1] is None or sim > best[1]:
            best = (s.id, round(sim, 3))
    return best


# ---------------------------------------------------------------- 5. the new camera


def capture_file(ev, src: c.Source, path: Path, media: str = "av") -> None:
    """Segments of the file as for any file source, read CAPTURE_RATE times faster
    than real time, indexed at its offset once ffmpeg is done."""
    from engine.capture.command import TRACKS, build_command
    from engine.capture.indexer import index_source
    from engine.capture.media import ffmpeg_bin
    out = ev.root / "sources" / src.id
    for t in TRACKS:
        (out / t).mkdir(parents=True, exist_ok=True)
    cmd = build_command(ffmpeg_bin(), "file", str(path), 0.0, CAPTURE_RATE, out, media,
                        os.environ.get("GREFFIER_PROXY_ENCODER", "libx264"))
    (out / "command.txt").write_text(shlex.join(cmd) + "\n")
    with open(out / "ffmpeg.log", "ab") as log:
        code = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=log, timeout=1800).returncode
    (out / "exit_code").write_text(f"{code}\n")
    if code != 0:
        raise RuntimeError(f"captura fișierului a ieșit cu codul {code}")
    with db.write(ev.conn):
        index_source(ev.conn, ev.root, src.id, src.offset_s, final=True)


def analyse_shots(ev, source_id: str) -> None:
    """The added camera's shots and angle (card A4), so the planner has it among
    its candidates. While the evening's shots process runs, it takes the new
    source itself; once it has ended, this process does it for this source only."""
    if ev.worker_pid("shots") or os.environ.get("GREFFIER_SHOTS", "1") == "0":
        return
    from engine.shots.live import ShotsWatcher
    w = ShotsWatcher(ev)
    for _ in range(100000):
        w.step(only={source_id})
        st = w.states.get(source_id)
        if st is None or st.done:
            return


def refuse(conn, up: c.Upload, message: str, **fields) -> c.Upload:
    return save(conn, up.model_copy(update={"status": c.UploadStatus.refused,
                                            "message": message, **fields}))


def process(ev, upload_id: str, embed=None) -> c.Upload:
    """Steps 1-5 of the module text for one received upload."""
    from engine.capture.evening import proxy_url
    from engine.sync.live import align_file
    conn = ev.conn
    up = load(conn, upload_id)
    if up is None or up.status != c.UploadStatus.checking:
        return up
    path = received_path(ev.root, up)
    info = inspect(path)
    if not info or not (info.get("video") or info.get("audio")):
        return refuse(conn, up, "Fișierul nu e o filmare: nu are nici imagine, nici sunet.")
    if not info.get("video"):
        return process_sound(ev, up, path)  # AS: a sound input added while the evening runs
    work = path
    recorded_at = info.get("recorded_at")  # AFE: the file's own time, before any conversion
    if needs_conversion(info):
        up = save(conn, up.model_copy(update={"message": "Se convertește filmarea ca să o poată "
                                                         "citi aplicația."}))
        dst = upload_dir(ev.root, up.id) / "camera.mp4"
        try:
            secs = convert(path, dst, info)
        except Exception:  # noqa: BLE001
            return refuse(conn, up, "Filmarea nu a putut fi convertită; fișierul pare stricat.")
        ev.journal(f"Filmarea „{up.name}” a fost convertită în {num(secs)} s "
                   f"({str(info.get('codec') or '?').upper()} → H.264).", None, convert_s=secs)
        work = dst
        info = {**inspect(dst), "recorded_at": recorded_at}
    if not info.get("audio"):  # AFE: no sound track: fill footage, never aligned
        return add_fill(ev, up, work, info, "nu are pistă de sunet")
    up = save(conn, up.model_copy(update={"status": c.UploadStatus.aligning,
                                          "duration_s": info.get("duration_s"),
                                          "message": "Sunetul filmării se caută în seara curentă."}))
    try:
        found = align_file(ev, work)
    except Exception:  # noqa: BLE001
        found = None
    if found is None:
        return refuse(conn, up, "Seara nu are încă sunet în care să fie căutată filmarea.")
    conf = round(float(found["confidence"]), 2)
    if not found["found"]:  # AFE: another moment: fill footage instead of a refusal
        return add_fill(ev, up, work, info, f"sunetul ei nu se găsește în sunetul serii, "
                                            f"încredere {num(conf)}", conf)
    start, end = float(found["start_t"]), float(found["end_t"])
    up = save(conn, up.model_copy(update={
        "status": c.UploadStatus.aligned, "start_t": start, "end_t": end, "offset_s": start,
        "confidence": conf,
        "message": f"Aliniat la {clock_text(start)} pe ceasul serii (încredere {num(conf)}). "
                   "Se verifică imaginea."}))
    sid, sim = same_picture(ev, work, start, end, start, embed)
    if sid is not None and sim is not None and sim >= SAME_PICTURE:
        other = ev.source(sid)
        return save(conn, up.model_copy(update={
            "status": c.UploadStatus.same_picture, "same_as_source_id": sid, "similarity": sim,
            "message": f"Aceeași imagine ca „{other.name if other else sid}” (asemănare "
                       f"{num(sim, 2)}): nu intră ca unghi nou."}))
    if sim is not None:
        up = up.model_copy(update={"similarity": sim})
    if load(conn, up.id) is None:  # removed while it was checked
        return up
    src_id = new_source_id(conn, up.id)
    src = c.Source(id=src_id, name=up.name, input_kind="file", uri=str(work), angle=up.angle,
                   rights=up.rights, start_position_s=0.0, offset_s=start, sync_confidence=conf,
                   sync_state="locked", capture_state="starting", width=info.get("width"),
                   height=info.get("height"), fps=info.get("fps"), has_audio=True,
                   proxy_url=proxy_url(src_id), continuous=True,
                   message="Cameră adăugată din aplicație.")
    try:
        capture_file(ev, src, work)
    except Exception:  # noqa: BLE001
        return refuse(conn, up, "Filmarea nu a putut fi pregătită pentru montaj.")
    src.capture_state = "ended"
    if load(conn, up.id) is None:
        return up
    with db.write(conn):
        ev.save_source(src, "av", None)
    try:
        analyse_shots(ev, src_id)
    except Exception as exc:  # noqa: BLE001  the planner can still label it from Claude's table
        print(f"secvențe: {type(exc).__name__}: {exc}", file=sys.stderr)
    with db.write(conn):
        ev.journal(f"Camera „{up.name}” a fost adăugată; acoperă {clock_text(start)}–"
                   f"{clock_text(end)} pe ceasul serii.", src_id, start_t=start, end_t=end)
    return save(conn, up.model_copy(update={
        "status": c.UploadStatus.added, "source_id": src_id,
        "message": f"Aliniat la {clock_text(start)} pe ceasul serii (încredere {num(conf)}); "
                   f"intră în montaj ca „{up.name}”."}))


def add_fill(ev, up: c.Upload, work: Path, info: dict, why: str, conf: float = 0.0) -> c.Upload:
    """AFE (CONTRACT 0.19.0): a take that shares no sound with the evening (another
    moment, or no sound track) is added as fill footage: a source with `fill`, its
    picture placed from show time 0 (it is never shown at its own show time, only
    borrowed for short cutaways over the main take's sound), its recording time from
    the file (`recorded_at`)."""
    from engine.capture.evening import proxy_url
    conn = ev.conn
    if load(conn, up.id) is None:
        return up
    if not info.get("audio"):  # the capture reads a sound track: silence is added
        from engine.capture.media import ffmpeg_bin
        quiet = upload_dir(ev.root, up.id) / "fill-silence.mp4"
        run = subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-nostdin", "-i", str(work),
                              "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                              "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                              "-shortest", "-movflags", "+faststart", str(quiet)],
                             capture_output=True, timeout=600)
        if run.returncode != 0:
            return refuse(conn, up, "Filmarea nu a putut fi pregătită pentru montaj.")
        work = quiet
    src_id = new_source_id(conn, up.id)
    src = c.Source(id=src_id, name=up.name, input_kind="file", uri=str(work), angle=up.angle,
                   rights=up.rights, start_position_s=0.0, offset_s=0.0, sync_confidence=conf,
                   sync_state="searching", capture_state="starting", width=info.get("width"),
                   height=info.get("height"), fps=info.get("fps"),
                   has_audio=bool(info.get("audio")), proxy_url=proxy_url(src_id), continuous=True,
                   fill=True, recorded_at=info.get("recorded_at"),
                   message="Imagine de umplutură adăugată din aplicație.")
    try:
        capture_file(ev, src, work)
    except Exception:  # noqa: BLE001
        return refuse(conn, up, "Filmarea nu a putut fi pregătită pentru montaj.")
    src.capture_state = "ended"
    if load(conn, up.id) is None:
        return up
    with db.write(conn):
        ev.save_source(src, "av", None)
    ev.mark_fill(src_id, why)
    try:
        analyse_shots(ev, src_id)
    except Exception as exc:  # noqa: BLE001
        print(f"secvențe: {type(exc).__name__}: {exc}", file=sys.stderr)
    return save(conn, up.model_copy(update={
        "status": c.UploadStatus.added, "source_id": src_id, "fill": True,
        "message": f"Filmarea nu are sunet comun cu seara ({why}); intră ca imagine de "
                   f"umplutură, în cadre scurte peste sunetul înregistrării principale."}))


SOUND_OVERLAP_S = 30.0   # a sound input must share this much with the evening so far


def align_sound(ev, path: Path) -> dict | None:
    """Where a sound input falls on the show clock. Unlike a camera's clip (A12,
    wholly inside the archive), the desk mix of the whole set is usually longer
    than what the evening has heard so far: it must overlap the reference's
    archive by SOUND_OVERLAP_S (or most of it, early in the evening)."""
    from engine.sync import core
    from engine.sync.live import ALIGN_FOUND
    ref = next((s for s in ev.sources() if s.sync_reference), None)
    if ref is None:
        return None
    r0, ref_sound = core.source_audio(ev.conn, ev.root, ref.id)
    clip = core.decode(path)
    have = len(ref_sound) / core.SR
    m = core.match(core.onset_envelope(ref_sound), core.onset_envelope(clip),
                   min_overlap_s=min(SOUND_OVERLAP_S, 0.8 * have))
    if m is None:
        return None
    start = r0 + ref.offset_s + m.lag_s
    return {"start_t": round(start, 3), "end_t": round(start + len(clip) / core.SR, 3),
            "confidence": m.confidence, "found": m.confidence >= ALIGN_FOUND,
            "reference_id": ref.id}


def process_sound(ev, up: c.Upload, path: Path) -> c.Upload:
    """AS (CONTRACT 0.18.0): a file with sound and no picture is the evening's sound
    input (the desk mix). The show clock stays as it is: the file is aligned on the
    reference like an added camera (A12) and captured as a sound-only source; clips
    whose interval it covers take its sound (`engine/capture/sound.py`)."""
    conn = ev.conn
    up = save(conn, up.model_copy(update={"status": c.UploadStatus.aligning,
                                          "duration_s": inspect(path).get("duration_s"),
                                          "message": "Sunetul se caută în seara curentă."}))
    try:
        found = align_sound(ev, path)
    except Exception:  # noqa: BLE001
        found = None
    if found is None:
        return refuse(conn, up, "Seara nu are încă sunet în care să fie căutat fișierul.")
    conf = round(float(found["confidence"]), 2)
    if not found["found"]:
        return refuse(conn, up, f"Sunetul fișierului nu se potrivește cu sunetul serii "
                                f"(încredere {num(conf)}).", confidence=conf)
    start, end = float(found["start_t"]), float(found["end_t"])
    up = save(conn, up.model_copy(update={
        "status": c.UploadStatus.aligned, "start_t": start, "end_t": end, "offset_s": start,
        "confidence": conf,
        "message": f"Aliniat la {clock_text(start)} pe ceasul serii (încredere {num(conf)}). "
                   "Se pregătește ca intrare de sunet."}))
    if load(conn, up.id) is None:
        return up
    src_id = new_source_id(conn, up.id)
    src = c.Source(id=src_id, name=up.name, input_kind="file", uri=str(path), angle="other",
                   rights=up.rights, start_position_s=0.0, offset_s=start, sync_confidence=conf,
                   sync_state="locked", capture_state="starting", has_audio=True,
                   proxy_url=None, continuous=True, message="Intrare de sunet adăugată din aplicație.")
    try:
        capture_file(ev, src, path, "a")
    except Exception:  # noqa: BLE001
        return refuse(conn, up, "Fișierul de sunet nu a putut fi pregătit.")
    src.capture_state = "ended"
    if load(conn, up.id) is None:
        return up
    with db.write(conn):
        ev.save_source(src, "a", None)
        ev.journal(f"Intrarea de sunet „{up.name}” a fost adăugată; acoperă {clock_text(start)}–"
                   f"{clock_text(end)} pe ceasul serii. Clipurile din acest interval iau "
                   f"sunetul ei; ceasul serii rămâne cel de până acum.", src_id,
                   start_t=start, end_t=end)
    return save(conn, up.model_copy(update={
        "status": c.UploadStatus.added, "source_id": src_id, "sound_input": True,
        "message": f"Aliniat la {clock_text(start)} pe ceasul serii (încredere {num(conf)}); "
                   f"intră ca sunetul serii: „{up.name}”."}))


def spawn(root: Path, upload_id: str) -> int:
    log = upload_dir(root, upload_id) / "process.log"
    with open(log, "ab") as fh:
        proc = subprocess.Popen([sys.executable, "-m", "engine.capture.uploads", "process", upload_id],
                                stdin=subprocess.DEVNULL, stdout=fh, stderr=fh,
                                start_new_session=True,
                                env={**os.environ, "GREFFIER_DATA": str(root)})
    return proc.pid


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.capture.uploads")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("process")
    p.add_argument("upload_id")
    args = ap.parse_args(argv)
    from engine.capture.evening import Evening
    ev = Evening()
    try:
        up = process(ev, args.upload_id)
    except Exception as exc:  # noqa: BLE001  never leaves an upload half-way
        up = load(ev.conn, args.upload_id)
        if up is not None and up.status not in (c.UploadStatus.added, c.UploadStatus.refused,
                                                 c.UploadStatus.same_picture):
            up = refuse(ev.conn, up, "Filmarea nu a putut fi verificată (eroare în motor).")
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
    print(json.dumps(up.model_dump(mode="json") if up else None, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
