"""A clip on demand: an interval of one source, cut from the archive,
reframed 9:16, text layer, checked, then put in the queue (card A2).

Exactness. Inside the archive files timestamps are source time, so the cut
works on absolute timestamps: `trim` keeps the source frames around the
interval, `setpts` puts the interval start at 0 and `fps=30:start_time=0`
makes the output frame k show the source frame nearest to S + k/30. The clip
has exactly round(D * 30) frames. The sound is cut to the sample with
`atrim` and padded with silence if the source has a hole.
"""
from __future__ import annotations

import os
import shutil
import signal
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from engine.core import contract as c
from engine.queue import store
from engine.render import verify
from engine.render.tools import check_render_tools

OUT_W, OUT_H, OUT_FPS = 1080, 1920, 30
VIDEO_BITRATE = "8M"
AUDIO_BITRATE = "160k"
AUDIO_RATE = 48000
MARK_TEXT = "montat automat cu AI"
PREVIEW_TEXT = "folosit doar la HACKSTAGE"
DEFAULT_LEN_S = 20.0
EPS = 1e-3
# largest hole between neighbouring archive segments a clip may span: half an
# output frame. Captured archives have none (measured: 0.000 s on BYAM).
MAX_HOLE_S = 0.5 / OUT_FPS


KNOWN_RATES = (Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30),
               Fraction(50), Fraction(60000, 1001), Fraction(60))


def exact_rate(fps: float | None) -> Fraction:
    """The source's frame rate as an exact fraction (23.976 -> 24000/1001); 30 when unknown.
    Review 19:00: a clip keeps its source's rate, no frame repeated by a 24 -> 30 conversion."""
    if not fps or fps <= 0:
        return Fraction(OUT_FPS)
    near = min(KNOWN_RATES, key=lambda r: abs(float(r) - fps))
    return near if abs(float(near) - fps) < 0.02 else Fraction(fps).limit_denominator(1001)


def rate_arg(r: Fraction) -> str:
    """For ffmpeg (`fps=`, `-r`): 24000/1001, 30."""
    return f"{r.numerator}/{r.denominator}" if r.denominator != 1 else str(r.numerator)


def gop(r: Fraction) -> str:
    return str(int(round(float(r) * 2)))


class ClipError(RuntimeError):
    """Romanian message, can be shown as it is."""


@dataclass
class Span:
    """The archive files covering [src_start, src_end] of one source."""

    files: list[Path]
    src_start: float  # source time
    src_end: float


def archive_span(conn: sqlite3.Connection, root: Path, source: c.Source,
                 start_t: float, end_t: float) -> Span:
    """Pick the consecutive archive segments that cover the interval. Times are
    compared in source time (the segment's own timestamps), so a later change
    of offset_s does not move the cut."""
    if end_t - start_t <= 0:
        raise ClipError("Intervalul e gol: sfârșitul trebuie să fie după început.")
    s, e = start_t - source.offset_s, end_t - source.offset_s
    rows = conn.execute(
        "SELECT idx, source_start, source_end, file FROM segments WHERE source_id=? "
        "AND track='archive' AND source_end > ? AND source_start < ? ORDER BY idx",
        (source.id, s, e)).fetchall()
    if not rows or rows[0]["source_start"] > s + EPS or rows[-1]["source_end"] < e - EPS:
        have = conn.execute(
            "SELECT MIN(start_t), MAX(end_t) FROM segments WHERE source_id=? AND track='archive'",
            (source.id,)).fetchone()
        span = "nimic" if have[0] is None else f"{have[0]:.1f}–{have[1]:.1f} s"
        raise ClipError(f"Intervalul {start_t:.1f}–{end_t:.1f} s nu e încă în arhiva sursei "
                        f"„{source.name}” (în arhivă: {span}).")
    idx = [r["idx"] for r in rows]
    # consecutive numbers are not enough: two neighbours must also touch in time
    # (review A2, no. 2), or a hole would become frozen picture and silence
    holes = [(a["source_end"], b["source_start"]) for a, b in zip(rows, rows[1:])
             if b["source_start"] - a["source_end"] > MAX_HOLE_S]
    if idx != list(range(idx[0], idx[0] + len(idx))) or holes:
        where = (f" (lipsesc {holes[0][1] - holes[0][0]:.2f} s în sursă de la "
                 f"{holes[0][0] + source.offset_s:.2f} s)" if holes else "")
        raise ClipError(f"Arhiva sursei „{source.name}” are un gol în acest interval{where}.")
    # the pts inside the archive are the source time plus the capture muxer's shift
    from engine.render.shift import archive_shift
    d = archive_shift(conn, root, source)
    return Span([root / r["file"] for r in rows], s + d, e + d)


def default_interval(conn: sqlite3.Connection, source: c.Source,
                     length_s: float = DEFAULT_LEN_S) -> tuple[float, float]:
    """The last `length_s` seconds already in the archive."""
    row = conn.execute("SELECT MAX(source_end) FROM segments WHERE source_id=? "
                       "AND track='archive'", (source.id,)).fetchone()
    if row[0] is None:
        raise ClipError(f"Sursa „{source.name}” nu are încă nimic în arhivă.")
    end_t = round(row[0] + source.offset_s - EPS, 3)
    return end_t - length_s, end_t


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def overlay_ass(duration_s: float, rights: str) -> str:
    """The text layer as an ASS subtitle file at 1080 x 1920 (A10 brings styles)."""
    end = _ass_time(duration_s + 1)
    style_fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                 "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
                 "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
                 "MarginR, MarginV, Encoding")
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {OUT_W}", f"PlayResY: {OUT_H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]", style_fmt,
        "Style: Mark,Helvetica Neue,40,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,3,1,2,60,60,110,1",
        "Style: Corner,Helvetica Neue,32,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,3,10,0,9,40,40,60,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 0,0:00:00.00,{end},Mark,,0,0,0,,{MARK_TEXT}",
    ]
    if rights == c.Rights.organizer_preview.value:
        lines.append(f"Dialogue: 0,0:00:00.00,{end},Corner,,0,0,0,,{PREVIEW_TEXT}")
    return "\n".join(lines) + "\n"


def build_command(ffmpeg: str, span: Span, out_name: str = "final.mp4",
                  ass_name: str = "overlay.ass", rate: Fraction | None = None) -> list[str]:
    """Run with cwd = the temporary folder (the subtitles path stays unescaped)."""
    r = rate or Fraction(OUT_FPS)
    s, e = span.src_start, span.src_end
    d = e - s
    frames = round(d * float(r))
    pre = max(s - 0.2, 0.0)  # keep the source frame just before S
    vf = (f"[0:v:0]trim=start={pre:.6f}:end={e + 0.2:.6f},setpts=PTS-{s:.6f}/TB,"
          f"fps={rate_arg(r)}:start_time=0,trim=end_frame={frames},"
          f"crop=trunc(ih*9/16/2)*2:ih,scale={OUT_W}:{OUT_H}:flags=bicubic,setsar=1,"
          f"subtitles=f={ass_name},format=yuv420p[v]")
    af = (f"[0:a:0]atrim=start={s:.6f}:end={e:.6f},asetpts=PTS-{s:.6f}/TB,"
          f"aresample={AUDIO_RATE}:async=1:first_pts=0,apad,atrim=end={d:.6f}[a]")
    src = "concat:" + "|".join(str(p.resolve()) for p in span.files)
    return [
        ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-copyts", "-i", src,
        "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
        "-c:v", "h264_videotoolbox", "-b:v", VIDEO_BITRATE, "-maxrate", "10M",
        "-bufsize", "16M", "-profile:v", "high", "-g", gop(r),
        "-r", rate_arg(r), "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ac", "2",
        "-frames:v", str(frames), "-t", f"{d:.6f}", "-movflags", "+faststart",
        out_name,
    ]


def poster_command(ffmpeg: str, clip: Path, at_s: float, out: Path) -> list[str]:
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", f"{at_s:.3f}", "-i", str(clip), "-frames:v", "1", "-q:v", "3", str(out)]


class _Interrupted(Exception):
    pass


def _on_term(signum, frame):
    raise _Interrupted()


def render_on_demand(conn: sqlite3.Connection, root: Path, source: c.Source,
                     start_t: float, end_t: float, clip_id: str | None = None,
                     check_first_second: bool = True, make_poster: bool = True) -> c.Clip:
    """Render, check, rename into place, then add to the queue as `ready`.

    Anything that fails or is interrupted (SIGTERM, SIGINT) removes the
    temporary folder and leaves the queue untouched."""
    ffmpeg = check_render_tools()
    root = Path(root)
    store.sweep_temp(root)
    t0 = time.monotonic()
    span = archive_span(conn, root, source, start_t, end_t)
    clip_id = clip_id or store.next_clip_id(conn)
    base = store.clips_dir(root)
    tmp = base / f"{store.TMP_PREFIX}{clip_id}"
    final_dir = base / clip_id
    if final_dir.exists():
        raise ClipError(f"Clipul {clip_id} există deja.")
    tmp.mkdir(parents=True, exist_ok=True)
    store.write_pid(tmp / "worker.pid", os.getpid())
    duration = span.src_end - span.src_start
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM,)}
    proc = None
    renamed = False
    try:
        try:
            signal.signal(signal.SIGTERM, _on_term)
        except ValueError:  # not in the main thread: the caller handles stops
            old = {}
        (tmp / "overlay.ass").write_text(overlay_ass(duration, getattr(source.rights, "value", source.rights)),
                                         encoding="utf-8")
        rate = exact_rate(getattr(source, "fps", None))
        cmd = build_command(ffmpeg, span, rate=rate)
        (tmp / "command.txt").write_text(" ".join(cmd) + "\n")
        proc = subprocess.Popen(cmd, cwd=tmp, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        store.write_pid(tmp / "ffmpeg.pid", proc.pid)
        _, err = proc.communicate()
        if proc.returncode != 0:
            raise ClipError(f"ffmpeg a ieșit cu codul {proc.returncode}: "
                            f"{err.decode(errors='replace').strip()[-400:]}")
        t_cut = time.monotonic() - t0
        problems = verify.check_clip(tmp / "final.mp4", duration, OUT_W, OUT_H, float(rate),
                                     check_first_second=check_first_second)
        if problems:
            raise ClipError("Clipul nu a trecut verificarea: " + "; ".join(problems) + ".")
        t_verify = time.monotonic() - t0 - t_cut
        if make_poster:
            subprocess.run(poster_command(ffmpeg, tmp / "final.mp4", min(1.0, duration / 2),
                                          tmp / "poster.jpg"),
                           check=True, capture_output=True, timeout=30)
        for junk in ("worker.pid", "ffmpeg.pid", "command.txt", "overlay.ass"):
            (tmp / junk).unlink(missing_ok=True)
        os.replace(tmp, final_dir)  # atomic: the clip appears whole or not at all
        renamed = True
        total = time.monotonic() - t0
        clip = c.Clip(
            id=clip_id, source_id=source.id, start_t=round(start_t, 3), end_t=round(end_t, 3),
            profile_id="label", style_id="plain",
            files=c.ClipFiles(final=f"/media/clips/{clip_id}/final.mp4",
                              poster=f"/media/clips/{clip_id}/poster.jpg" if make_poster else None),
            status=c.ClipStatus.ready, rights=source.rights,
            texts=c.ClipTexts(post_text="Montat automat cu AI."),
            duration_s=round(duration, 3), fps=round(float(rate), 6),
            timings_s={"cut": round(t_cut, 2), "verify": round(t_verify, 2),
                       "total": round(total, 2)},
            created_at=_now_iso(),
        )
        store.add_clip(conn, clip)
        return clip
    except BaseException:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)
        if renamed and store.get_clip(conn, clip_id) is None:
            shutil.rmtree(final_dir, ignore_errors=True)
        raise
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
