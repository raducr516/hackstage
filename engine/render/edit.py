"""An edit rendered into a clip in one ffmpeg run (card A8, steps 1-3).

Every cut is its own input (the archive segments that cover it, joined with
the `concat:` protocol), cut on absolute source timestamps like a clip on
demand (A2), cropped 9:16 with its crop key, scaled to 1080 x 1920; the cuts
are joined with the `concat` filter in the same command, no intermediate file.
The sound comes from the edit's sound source over the whole clip, with 80 ms
fades in and out. Two files come out of the same run: `clean.mp4` (no text;
a change of style later burns text on it, A10) and `final.mp4` (with the text
layer).

Frame counts (backlog A2, no. 5): the cut boundaries are rounded to output
frames cumulatively, relative to the clip start: boundary j falls on frame
k_j = round((b_j - clip_start) * 30) and cut i gets k_{i+1} - k_i frames, so
rounding never piles up and the last cut ends on the sound. Output frame k of
cut i shows the cut's picture at show time clip_start + k/30, moved by
(picture_start_t - start_t) for a borrowed cut, in source time minus the
cut's `offset_s` (the offset when the edit was made).
"""
from __future__ import annotations

import math
import os
import shutil
import signal
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from engine.core import contract as c
from engine.queue import store
from engine.render import verify
from fractions import Fraction

from engine.render.clip import (AUDIO_BITRATE, AUDIO_RATE, OUT_FPS, OUT_H, OUT_W, VIDEO_BITRATE,
                                ClipError, Span, _Interrupted, _now_iso, _on_term, archive_span,
                                exact_rate, gop, poster_command, rate_arg)
from engine.render.tools import check_render_tools

FADE_S = 0.08
RUN_TIMEOUT_MIN_S = 90.0   # the main ffmpeg run: at least this long (real time) ...
RUN_TIMEOUT_PER_S = 5.0    # ... or this many seconds per second of clip (measured: ~0.3)
RIGHTS_ORDER = ["own", "written_consent", "organizer_preview"]  # least to most strict


def edit_rate(edit: c.Edit, sources: dict[str, c.Source]) -> Fraction:
    """Review 19:00: the clip's frame rate is its sources' own (no 24 -> 30 conversion,
    which repeated every fifth frame); with sources of different rates, the rate of
    the source with the most screen time in the clip. 30 when nothing is known."""
    time_of: dict[str, float] = {}
    for x in edit.cuts:
        time_of[x.source_id] = time_of.get(x.source_id, 0.0) + (x.end_t - x.start_t)
    for sid in sorted(time_of, key=lambda k: -time_of[k]):
        src = sources.get(sid)
        if src is not None and getattr(src, "fps", None):
            return exact_rate(src.fps)
    return Fraction(OUT_FPS)


def frame_bounds(edit: c.Edit, rate: Fraction | float = OUT_FPS) -> list[int]:
    """Cumulative cut boundaries in output frames from the clip start (k_0 = 0)."""
    t0 = edit.clip_start_t
    fr = float(rate)
    ks = [0]
    for x in edit.cuts:
        k = int(math.floor((x.end_t - t0) * fr + 0.5))
        ks.append(max(k, ks[-1] + 1))  # every cut keeps at least one frame
    return ks


@dataclass
class CutPlan:
    source: c.Source
    span: Span          # the archive files and the source interval of this cut
    frames: int
    first_frame: int    # k_i
    crop: tuple[int, int, int, int] | None  # w, h, x, y in source pixels (the first key)
    move: tuple[str, str] | None = None     # A9: x and y expressions in t when the crop moves
    zoom: tuple[str, str, str] | None = None  # A9T: zoompan z, x, y when the crop's size moves
    upscale: int = 3                        # A9T: the stage before zoompan, enlarged (smooth moves)
    widened: tuple[int, int, int] | None = None  # A9T: (w, x, background x) of a wider window
    lead: int = 0                           # A9T: frames before the cut's start (a dissolve in)
    tail: int = 0                           # A9T: frames after its end (a dissolve out)


def crop_box(key: c.CropKey | None, width: int | None, height: int | None
             ) -> tuple[int, int, int, int] | None:
    """The 9:16 crop of one key, in even source pixels, inside the picture."""
    if not width or not height:
        return None
    w = 2 * int(round((key.w if key else 0.316) * width / 2))
    h = 2 * int(round(w * 16 / 9 / 2))
    if h > height or height - h <= 4:  # full height: the A2 crop (9/16 of the height)
        h = height
        w = 2 * int(height * 9 / 16 / 2)
    w = min(w, width - width % 2)
    cx, cy = (key.cx, key.cy) if key else (0.5, 0.5)
    x = int(round(min(max(cx * width - w / 2, 0), width - w)))
    y = int(round(min(max(cy * height - h / 2, 0), height - h)))
    return w, h, x, y


def crop_track(keys: list[c.CropKey], width: int | None, height: int | None, show0: float
               ) -> tuple[tuple[int, int, int, int] | None, tuple[str, str] | None]:
    """A9: the whole trajectory (block A8 used only the first key). The crop's size
    is the first key's (constant within a cut); its corner follows the keys,
    straight lines between them, as expressions of the filter's `t` (0 at the cut's
    first output frame, show time `show0`): x(t) = x0 + sum of slope_j * clip(t -
    t_j, 0, d_j), a flat sum, clamped inside the picture. None when it is still."""
    box = crop_box(keys[0] if keys else None, width, height)
    if box is None or len(keys) < 2:
        return box, None
    w, h, _, _ = box
    xs = [min(max(k.cx * width - w / 2, 0.0), width - w) for k in keys]
    ys = [min(max(k.cy * height - h / 2, 0.0), height - h) for k in keys]
    if max(xs) - min(xs) < 0.5 and max(ys) - min(ys) < 0.5:
        return (w, h, int(round(xs[0])), int(round(ys[0]))), None
    ts = [k.t - show0 for k in keys]

    def expr(vals: list[float], hi: float) -> str:
        terms = [f"{vals[0]:.2f}"]
        for j in range(len(vals) - 1):
            d = ts[j + 1] - ts[j]
            if d <= 1e-6 or abs(vals[j + 1] - vals[j]) < 1e-3:
                continue
            terms.append(f"{(vals[j + 1] - vals[j]) / d:+.4f}*clip(t-{ts[j]:.4f},0,{d:.4f})")
        return f"clip({''.join(terms)},0,{hi:.0f})"
    return box, (expr(xs, width - w), expr(ys, height - h))


def _lin(vals: list[float], ts: list[float], var: str) -> str:
    """A piecewise-linear function of `var` through (ts[j], vals[j]), as a flat sum."""
    terms = [f"{vals[0]:.4f}"]
    for j in range(len(vals) - 1):
        d = ts[j + 1] - ts[j]
        if d <= 1e-6 or abs(vals[j + 1] - vals[j]) < 1e-6:
            continue
        terms.append(f"{(vals[j + 1] - vals[j]) / d:+.6f}*clip({var}-{ts[j]:.4f},0,{d:.4f})")
    return "(" + "".join(terms) + ")"


def zoom_track(keys: list[c.CropKey], width: int, height: int, show0: float, up: int = 3,
               rate: Fraction | float = OUT_FPS
               ) -> tuple[tuple[int, int, int, int], tuple[str, str], tuple[str, str, str]]:
    """A9T: a crop whose size changes (a push-in or pull-out inside a held shot). Stage
    one crops the largest window of the move, following its centre (expressions of
    `t`); stage two, enlarged `up` times (sub-pixel steps), is zoompan: zoom =
    largest / current width, the current window placed inside the first one
    (expressions of the output frame number `on`, at 30 frames per second)."""
    W, H = float(width), float(height)
    big = max(keys, key=lambda k: k.w)
    box = crop_box(big, width, height)
    w0, h0 = box[0], box[1]
    ts = [k.t - show0 for k in keys]
    cxs = [k.cx * W for k in keys]
    cys = [k.cy * H for k in keys]
    wps = [k.w * W for k in keys]

    def stage1(var: str) -> tuple[str, str]:
        # review 19:00: floor() in both places, so the zoompan below subtracts exactly the
        # whole-pixel position the crop used (before, a rounding gap of up to one source
        # pixel made the picture jump by ~3 output pixels during a slow push-in)
        x0 = f"floor(clip({_lin(cxs, ts, var)}-{w0 / 2:.2f},0,{W - w0:.0f}))"
        y0 = f"floor(clip({_lin(cys, ts, var)}-{h0 / 2:.2f},0,{H - h0:.0f}))"
        return x0, y0
    x1, y1 = stage1("t")
    T = f"(on/{float(rate):.9f})"
    X0, Y0 = stage1(T)
    wv = _lin(wps, ts, T)
    hv = f"({wv}*{h0 / w0:.6f})"
    z = f"{w0:.0f}/{wv}"
    x = f"{up}*clip({_lin(cxs, ts, T)}-{wv}/2-{X0},0,{w0:.0f}-{wv})"
    y = f"{up}*clip({_lin(cys, ts, T)}-{hv}/2-{Y0},0,{h0:.0f}-{hv})"
    return box, (x1, y1), (z, x, y)


def plan_cuts(conn: sqlite3.Connection, root: Path, edit: c.Edit,
              sources: dict[str, c.Source], rate: Fraction | None = None
              ) -> tuple[list[CutPlan], Span, list[int]]:
    rate = rate or edit_rate(edit, sources)
    FR = float(rate)
    ks = frame_bounds(edit, rate)
    t0 = edit.clip_start_t
    cuts = []
    for i, x in enumerate(edit.cuts):
        src = sources.get(x.source_id)
        if src is None:
            raise ClipError(f"Sursa „{x.source_id}” a cadrului {i + 1} nu mai e în seară.")
        if x.offset_s is not None:
            src = src.model_copy(update={"offset_s": x.offset_s})
        n = ks[i + 1] - ks[i]
        move = (x.picture_start_t if x.picture_start_t is not None else x.start_t) - x.start_t
        # A9T: a dissolve takes half its frames from before the cut and half from after
        lead = (x.transition_frames // 2) if (i > 0 and x.transition == "dissolve") else 0
        nxt = edit.cuts[i + 1] if i + 1 < len(edit.cuts) else None
        tail = (nxt.transition_frames // 2) if (nxt is not None and nxt.transition == "dissolve") else 0
        lead, tail = min(lead, n // 2), min(tail, n // 2)
        show = t0 + (ks[i] - lead) / FR  # the show time of the cut's first output frame
        try:
            span = covered_span(conn, root, src, show + move, show + move + (n + lead + tail) / FR,
                                x.start_t + move - lead / FR, x.end_t + move + tail / FR, rate=FR)
        except ClipError:  # the archive ends there: a straight cut
            lead = tail = 0
            show = t0 + ks[i] / FR
            span = covered_span(conn, root, src, show + move, show + move + n / FR,
                                x.start_t + move, x.end_t + move, rate=FR)
        n_out = n
        if x.widened and src.width and src.height and x.crop:
            # A9T: a wider window (full height, `w` of the width) over a blurred copy
            k = x.crop[0]
            wf = min(src.width, 2 * int(round(k.w * src.width / 2)))
            xf = int(round(min(max(k.cx * src.width - wf / 2, 0), src.width - wf)))
            bg = crop_box(c.CropKey(t=k.t, cx=k.cx, cy=0.5, w=0.3164), src.width, src.height)
            cuts.append(CutPlan(src, span, n + lead + tail, ks[i], bg, None, None, widened=(wf, xf, bg[2]),
                                lead=lead, tail=tail))
        elif src.width and src.height and len({round(k.w, 4) for k in x.crop}) > 1:
            box, motion, zoom = zoom_track(x.crop, src.width, src.height, show, rate=rate)
            cuts.append(CutPlan(src, span, n + lead + tail, ks[i], box, motion, zoom, lead=lead, tail=tail))
        else:
            box, motion = crop_track(x.crop, src.width, src.height, show)
            cuts.append(CutPlan(src, span, n + lead + tail, ks[i], box, motion, lead=lead, tail=tail))
    # a dissolve needs both sides: a lead without the tail before it is dropped
    for a_, b_ in zip(cuts, cuts[1:]):
        if b_.lead != a_.tail:
            pass  # both come from the same transition_frames; kept equal above
    audio = sources.get(edit.audio_source_id)
    if audio is None:
        raise ClipError(f"Sursa de sunet „{edit.audio_source_id}” nu e în seară.")
    sound = covered_span(conn, root, audio, t0, t0 + ks[-1] / FR,
                         edit.clip_start_t, edit.clip_end_t, rate=FR)
    return cuts, sound, ks


def covered_span(conn: sqlite3.Connection, root: Path, src: c.Source, a: float, b: float,
                 own_a: float, own_b: float, rate: float = OUT_FPS) -> Span:
    """The archive span for output frames that show [a, b] (show clock), where
    the edit itself asked for [own_a, own_b]. Review A8, no. 4: rounding to
    output frames can reach up to half a frame past the edit's own boundaries;
    the coverage is checked on the edit's boundaries, and the sub-frame rest at
    the edges is absorbed in the render (the last frame is repeated, the sound
    padded), so an edit that ends exactly where the archive ends is not refused."""
    half = 0.5 / float(rate) + 1e-6
    lo = own_a if a < own_a <= a + half else a
    hi = own_b if b - half <= own_b < b else b
    span = archive_span(conn, root, src, lo, hi)
    return Span(span.files, span.src_start - (lo - a), span.src_end + (b - hi))


def _scaler(cp: CutPlan) -> str:
    """A9: a virtual framing (crop shorter than the picture) is enlarged with
    lanczos, a little sharper than bicubic at 4x; the standard crop keeps bicubic."""
    height = getattr(cp.source, "height", None)
    return "lanczos" if cp.crop and height and cp.crop[1] < 0.9 * height else "bicubic"


MOVE_PAD = 6   # source pixels around a moving window (the whole-pixel stage)
MOVE_UP = 3    # the stage enlarged this many times: the window moves in 1/3 source pixel


def subpixel_move(w: int, h: int, move: tuple[str, str], width: int, height: int) -> str:
    """Review 19:00: a window that follows the subject moved in whole source pixels
    (a crop cannot do less), i.e. in steps of ~2.7 output pixels on a 405-pixel window.
    Now: a slightly larger window at the whole pixel below the exact position, enlarged
    3 times, then the exact window cut from it at 1/3 source pixel (under one output
    pixel), interpolated on every output frame between the keys."""
    wp = min(w + 2 * MOVE_PAD, width - width % 2)
    hp = min(h + 2 * MOVE_PAD, height - height % 2)
    X = f"floor(clip(({move[0]})-{MOVE_PAD},0,{width - wp}))"
    Y = f"floor(clip(({move[1]})-{MOVE_PAD},0,{height - hp}))"
    u = MOVE_UP
    return (f"crop=w={wp}:h={hp}:x='{X}':y='{Y}':exact=1,scale={wp * u}:{hp * u}:flags=lanczos,"
            f"crop=w={w * u}:h={h * u}:x='{u}*(({move[0]})-{X})':y='{u}*(({move[1]})-{Y})':exact=1,"
            f"scale={OUT_W}:{OUT_H}:flags=bicubic")


def build_edit_command(ffmpeg: str, cuts: list[CutPlan], sound: Span, total_frames: int,
                       ass_name: str = "overlay.ass", rate: Fraction | float = OUT_FPS,
                       looks: dict[str, str] | None = None) -> list[str]:
    """One ffmpeg run, cwd = the temporary folder; writes clean.mp4 (A10: final.mp4
    is the text layer burnt over it, `engine/render/text.py`). AF: `looks` gives a
    source's picture correction (engine/render/look.py), drawn after the framing."""
    looks = looks or {}
    rate = rate if isinstance(rate, Fraction) else Fraction(rate).limit_denominator(1001)
    FR, RA = float(rate), rate_arg(rate)
    d = total_frames / FR
    inputs, parts = [], []
    for i, cp in enumerate(cuts):
        s, e = cp.span.src_start, cp.span.src_end
        if cp.crop and cp.move:  # A9: the crop follows the trajectory, frame by frame
            crop = f"crop=w={cp.crop[0]}:h={cp.crop[1]}:x='{cp.move[0]}':y='{cp.move[1]}':exact=1"
        else:
            crop = (f"crop={cp.crop[0]}:{cp.crop[1]}:{cp.crop[2]}:{cp.crop[3]}" if cp.crop
                    else "crop=trunc(ih*9/16/2)*2:ih")
        if cp.widened:  # A9T: the wider window over a blurred, darkened copy of the frame
            wf, xf, xb = cp.widened
            h = cp.source.height
            hf = 2 * int(round(OUT_W * h / wf / 2))
            from engine.edit.plan import load_config
            wc = load_config().get("widen") or {}
            blur, dark = int(wc.get("blur", 24)), float(wc.get("darken", 0.35))
            parts.append(
                f"[{i}:v:0]trim=start={max(s - 0.2, 0.0):.6f}:end={e + 0.2:.6f},setpts=PTS-{s:.6f}/TB,"
                f"fps={RA}:start_time=0,tpad=stop_mode=clone:stop=2,"
                f"trim=end_frame={cp.frames},split=2[wb{i}][wf{i}]")
            parts.append(f"[wb{i}]crop={cp.crop[0]}:{cp.crop[1]}:{xb}:0,scale={OUT_W // 4}:{OUT_H // 4},"
                         f"boxblur={max(blur // 4, 2)}:2,scale={OUT_W}:{OUT_H}:flags=bicubic,"
                         f"lutyuv=y=val*{1 - dark:.3f}[wB{i}]")
            parts.append(f"[wf{i}]crop={wf}:{h}:{xf}:0,scale={OUT_W}:{hf}:flags=bicubic[wF{i}]")
            g = (looks.get(getattr(cp.source, "id", None)) or "") and looks[cp.source.id] + ","
            parts.append(f"[wB{i}][wF{i}]overlay=x=0:y={(OUT_H - hf) // 2},{g}setsar=1,format=yuv420p[v{i}]")
            inputs += ["-i", "concat:" + "|".join(str(p.resolve()) for p in cp.span.files)]
            continue
        if cp.zoom:  # A9T: the crop's size moves (a slow push-in or pull-out)
            w0, h0 = cp.crop[0], cp.crop[1]
            up = cp.upscale
            look = (f"crop=w={w0}:h={h0}:x='{cp.move[0]}':y='{cp.move[1]}':exact=1,"
                    f"scale={w0 * up}:{h0 * up}:flags=lanczos,"
                    f"zoompan=z='{cp.zoom[0]}':x='{cp.zoom[1]}':y='{cp.zoom[2]}':d=1:"
                    f"s={OUT_W}x{OUT_H}:fps={RA}")
        elif cp.crop and cp.move and getattr(cp.source, "width", None) and getattr(cp.source, "height", None):
            look = subpixel_move(cp.crop[0], cp.crop[1], cp.move, cp.source.width, cp.source.height)
        else:
            look = f"{crop},scale={OUT_W}:{OUT_H}:flags={_scaler(cp)}"
        parts.append(
            f"[{i}:v:0]trim=start={max(s - 0.2, 0.0):.6f}:end={e + 0.2:.6f},setpts=PTS-{s:.6f}/TB,"
            f"fps={RA}:start_time=0,tpad=stop_mode=clone:stop=2,"
            f"trim=end_frame={cp.frames},{look},"
            + ((looks.get(getattr(cp.source, "id", None)) or "") and looks[cp.source.id] + ",")
            + f"setsar=1,format=yuv420p[v{i}]")
        inputs += ["-i", "concat:" + "|".join(str(p.resolve()) for p in cp.span.files)]
    a = len(cuts)
    inputs += ["-i", "concat:" + "|".join(str(p.resolve()) for p in sound.files)]
    if not any(cp.lead for cp in cuts):
        joined = "".join(f"[v{i}]" for i in range(len(cuts)))
        parts.append(f"{joined}concat=n={len(cuts)}:v=1:a=0[vclean]")
    else:  # A9T: straight cuts joined by concat, dissolves by xfade, one after the other
        acc = "[v0]"
        for i in range(1, len(cuts)):
            cp = cuts[i]
            out = f"[j{i}]"
            if cp.lead and cuts[i - 1].tail == cp.lead:
                span_f = 2 * cp.lead
                parts.append(f"{acc}[v{i}]xfade=transition=fade:duration={span_f / FR:.6f}:"
                             f"offset={(cp.first_frame - cp.lead) / FR:.6f}{out}")
            else:
                parts.append(f"{acc}[v{i}]concat=n=2:v=1:a=0{out}")
            acc = out
        parts.append(f"{acc}null[vclean]")
    sa, sb = sound.src_start, sound.src_end
    parts.append(
        f"[{a}:a:0]atrim=start={sa:.6f}:end={sb:.6f},asetpts=PTS-{sa:.6f}/TB,"
        f"aresample={AUDIO_RATE}:async=1:first_pts=0,apad,atrim=end={d:.6f},"
        f"afade=t=in:st=0:d={FADE_S},afade=t=out:st={max(d - FADE_S, 0):.6f}:d={FADE_S},"
        f"anull[aclean]")
    enc = ["-c:v", "h264_videotoolbox", "-b:v", VIDEO_BITRATE, "-maxrate", "10M", "-bufsize", "16M",
           "-profile:v", "high", "-g", gop(rate), "-r", RA, "-c:a", "aac",
           "-b:a", AUDIO_BITRATE, "-ac", "2", "-frames:v", str(total_frames), "-t", f"{d:.6f}",
           "-movflags", "+faststart"]
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-copyts", *inputs,
            "-filter_complex", ";".join(parts),
            "-map", "[vclean]", "-map", "[aclean]", *enc, "clean.mp4"]


def strictest(rights: list[str]) -> str:
    return max(rights, key=lambda r: RIGHTS_ORDER.index(r) if r in RIGHTS_ORDER else len(RIGHTS_ORDER))


def grade(moment: dict, profile: c.Profile) -> c.ClipStatus:
    """Plan 6.5: score >= 70 and confidence >= 0.6 -> "gata", else "de văzut"."""
    r = profile.rules
    ok = (moment.get("score_total", 0) >= r.ready_min_score
          and moment.get("confidence", 0) >= r.ready_min_confidence)
    return c.ClipStatus.ready if ok else c.ClipStatus.review


def review_reason(moment: dict, profile: c.Profile, judged=None, by_judge: bool = False) -> str | None:
    """Note C4 (A11): why a clip enters "de văzut", whole: the moment's score or
    confidence under the profile's threshold, or the last word's reasons."""
    if by_judge and judged is not None:
        why = " ".join(getattr(judged, "reasons", []) or [])
        return f"ultimul cuvânt: {why}" if why else "ultimul cuvânt a cerut o privire"
    r = profile.rules
    parts = []
    score, conf = float(moment.get("score_total", 0)), float(moment.get("confidence", 0))
    if score < r.ready_min_score:
        parts.append(f"scorul fazei, {score:.1f}, e sub pragul de {r.ready_min_score:g}".replace(".", ",", 1))
    if conf < r.ready_min_confidence:
        parts.append(f"încrederea fazei, {conf:.2f}, e sub {r.ready_min_confidence:g}".replace(".", ","))
    return "; ".join(parts) or None


def render_edit(conn: sqlite3.Connection, root: Path, edit: c.Edit, moment: dict,
                sources: list[c.Source], profile: c.Profile, now_t=None,
                clip_id: str | None = None, check=None, texts: c.ClipTexts | None = None) -> c.Clip:
    """Render, check both files, rename into place, then add to the queue with the
    grade of its moment. Anything that fails or is interrupted removes the
    temporary folder and leaves the queue untouched (as A2).

    AW: `check(tmp_dir)` is called after the technical verification, before the
    clip is moved into place: it returns (ClipJudge or None, ClipStatus or None,
    extra timings) or raises to drop this render (a redo)."""
    ffmpeg = check_render_tools()
    root = Path(root)
    store.sweep_temp(root)
    t0 = time.monotonic()
    by_id = {s.id: s for s in sources}
    rate = edit_rate(edit, by_id)
    cuts, sound, ks = plan_cuts(conn, root, edit, by_id, rate)
    frames = ks[-1]
    duration = frames / float(rate)
    clip_id = clip_id or store.next_clip_id(conn)
    base = store.clips_dir(root)
    tmp, final_dir = base / f"{store.TMP_PREFIX}{clip_id}", base / clip_id
    if final_dir.exists():
        raise ClipError(f"Clipul {clip_id} există deja.")
    tmp.mkdir(parents=True, exist_ok=True)
    store.write_pid(tmp / "worker.pid", os.getpid())
    used = {cp.source.id for cp in cuts} | {edit.audio_source_id}
    rights = strictest([getattr(by_id[s].rights, "value", by_id[s].rights) for s in used])
    old = {}
    proc, renamed = None, False
    try:
        try:
            old = {signal.SIGTERM: signal.signal(signal.SIGTERM, _on_term)}
        except ValueError:  # not in the main thread
            old = {}
        from engine.core import db as _db
        from engine.render import text as text_layer
        from engine.render import toptext
        preset = _db.get_meta(conn, "preset") or {}
        dbfile = _db.evening_path(root)
        # A10: the Redactor writes the top text while ffmpeg cuts (one request, or the local text)
        writer = None if texts is not None else toptext.Writer(
            dbfile if dbfile.is_file() else None, moment, preset, duration, ref=clip_id)
        from engine.render import look as look_
        cmd = build_edit_command(ffmpeg, cuts, sound, frames, rate=rate,
                                 looks=look_.looks_for(conn, ffmpeg, cuts, edit.clip_start_t))
        (tmp / "command.txt").write_text(" ".join(cmd) + "\n")
        proc = subprocess.Popen(cmd, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE)
        store.write_pid(tmp / "ffmpeg.pid", proc.pid)
        limit = max(RUN_TIMEOUT_MIN_S, RUN_TIMEOUT_PER_S * duration)
        try:  # review A8, no. 1: a stuck ffmpeg must not hold the render slot forever
            _, err = proc.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise ClipError(f"ffmpeg nu a terminat clipul în {limit:.0f} s; oprit.") from None
        if proc.returncode != 0:
            raise ClipError(f"ffmpeg a ieșit cu codul {proc.returncode}: "
                            f"{err.decode(errors='replace').strip()[-400:]}")
        t_cut = time.monotonic() - t0
        problems = verify.check_clip(tmp / "clean.mp4", duration, OUT_W, OUT_H, float(rate),
                                     check_sound_gaps=True)
        if problems:
            raise ClipError("Clipul nu a trecut verificarea: " + "; ".join(problems) + ".")
        t_verify = time.monotonic() - t0 - t_cut
        # A10: the text layer (top text, band, mark, -14 LUFS) burnt over clean.mp4, in a
        # thread while the last word looks at clean.mp4 (it never sees the text)
        st_id = edit.profile_id if edit.profile_id in text_layer.styles() else "label"
        views = text_layer.cut_views(conn, edit, by_id, rate)
        from engine.signals import speech
        ref = by_id.get(edit.audio_source_id)
        spoken = [] if ref is None else [
            (x - edit.clip_start_t, y - edit.clip_start_t) for x, y in
            speech.stretches(conn, ref.id, ref.offset_s, edit.clip_start_t, edit.clip_start_t + duration)]
        layer: dict = {}

        def make_layer():
            try:
                t_l = time.monotonic()
                if writer is None:  # A10: a clip remade for another profile keeps its texts
                    top, done = {}, texts
                else:
                    top = writer.result(toptext.TIMEOUT_S + 1.0)
                    done = c.ClipTexts(top_text=top["top_text"], top_origin=top["top_origin"],
                                       top_local=top["top_local"],
                                       post_text=moment.get("post_text") or "Montat automat cu AI.",
                                       name_band=text_layer.band_text(preset))
                t_s = time.monotonic()
                subs, _why = ([], "")
                from engine.core.heartbeat import reduction_level
                heard = spoken
                if heard and reduction_level(conn) >= 2:  # A13: speech recognition is off now
                    heard, _why = [], "recunoașterea vorbirii e oprită cât laptopul nu ține pasul"
                if heard:  # never a lost clip for the subtitles (A10)
                    try:
                        subs, _why = speech.for_clip(ffmpeg, tmp / "clean.mp4", heard, duration)
                    except Exception as exc:  # noqa: BLE001
                        subs, _why = [], f"{type(exc).__name__}: {exc}"
                layer["subs_why"] = _why
                layer["subs_s"] = round(time.monotonic() - t_s, 2) if heard else None
                lay = text_layer.layout(text_layer.style_of(st_id), done, rights, duration, views, subs)
                took = text_layer.burn(tmp, lay, duration, rate)
                layer.update(texts=done, info=lay.info, took=took, top=top, subs=subs,
                             wait=round(time.monotonic() - t_l - took["text"], 2))
            except BaseException as exc:  # noqa: BLE001
                layer["error"] = exc
        import threading
        burner = threading.Thread(target=make_layer, daemon=True)
        burner.start()
        judged, status, extra = (None, None, {})
        try:
            if check is not None:
                judged, status, extra = check(tmp)
        except BaseException as exc:
            # AM (review AJ no. 1): a render dropped for a redo is kept, verified and
            # with its text layer, until the redo is chosen or not
            keep_to = getattr(exc, "keep_to", None)
            burner.join()
            if keep_to is not None and "error" not in layer:
                try:
                    at = min(max(moment.get("peak_t", edit.clip_start_t) - edit.clip_start_t, 0.0),
                             duration - 0.1)
                    subprocess.run(poster_command(ffmpeg, tmp / "final.mp4", at, tmp / "poster.jpg"),
                                   check=True, capture_output=True, timeout=30)
                    timings = {"cut": round(t_cut, 2), "verify": round(t_verify, 2),
                               "total": round(time.monotonic() - t0, 2), "text": layer["took"]["text"]}
                    if layer.get("subs_s") is not None:
                        timings["subtitles"] = layer["subs_s"]
                    if layer["top"].get("seconds") is not None:
                        timings["top_text"] = layer["top"]["seconds"]
                    rec = c.Clip(
                        id=clip_id, moment_id=edit.moment_id, edit_id=edit.id,
                        start_t=edit.clip_start_t, end_t=edit.clip_end_t,
                        profile_id=edit.profile_id, style_id=st_id, files=c.ClipFiles(),
                        status=grade(moment, profile), rights=rights, texts=layer["texts"],
                        text_layout=layer["info"], text_rev=1, subtitles=layer["subs"],
                        duration_s=round(duration, 3), fps=round(float(rate), 6),
                        timings_s=timings, created_at=_now_iso())
                    keep_render(tmp, Path(keep_to), rec)
                except Exception:  # noqa: BLE001  not kept: the first edit is rendered again if chosen
                    pass
            raise
        finally:
            burner.join()
        if "error" in layer:
            exc = layer["error"]
            raise exc if isinstance(exc, ClipError) else ClipError(f"Stratul de text: {exc}")
        at = min(max(moment.get("peak_t", edit.clip_start_t) - edit.clip_start_t, 0.0), duration - 0.1)
        subprocess.run(poster_command(ffmpeg, tmp / "final.mp4", at, tmp / "poster.jpg"),
                       check=True, capture_output=True, timeout=30)
        for junk in ("worker.pid", "ffmpeg.pid", "command.txt", "overlay.ass"):
            (tmp / junk).unlink(missing_ok=True)
        os.replace(tmp, final_dir)
        renamed = True
        total = time.monotonic() - t0
        timings = {"cut": round(t_cut, 2), "verify": round(t_verify, 2), "total": round(total, 2),
                   "text": layer["took"]["text"], **extra}
        if layer.get("subs_s") is not None:
            timings["subtitles"] = layer["subs_s"]
        if layer["top"].get("seconds") is not None:
            timings["top_text"] = layer["top"]["seconds"]
        reframe = (_db.get_meta(conn, "reframe_s") or {}).get(edit.id)
        if reframe is not None:  # A9: people and trajectories, at edit time (in the brain)
            timings["reframe"] = round(float(reframe), 2)
        if now_t is not None:  # card A8, step 5: from the moment's end to the queue (show clock)
            timings["latency"] = round(now_t() - moment["end_t"], 2)
        clip = c.Clip(
            id=clip_id, moment_id=edit.moment_id, edit_id=edit.id,
            start_t=edit.clip_start_t, end_t=edit.clip_end_t,
            profile_id=edit.profile_id, style_id=st_id,
            files=c.ClipFiles(clean=f"/media/clips/{clip_id}/clean.mp4",
                              final=f"/media/clips/{clip_id}/final.mp4",
                              poster=f"/media/clips/{clip_id}/poster.jpg"),
            status=status or grade(moment, profile), rights=rights, judge=judged,
            review_reason=(review_reason(moment, profile, judged, by_judge=status is not None)
                           if (status or grade(moment, profile)) == c.ClipStatus.review else None),
            texts=layer["texts"], text_layout=layer["info"], text_rev=1, subtitles=layer["subs"],
            duration_s=round(duration, 3), fps=round(float(rate), 6), timings_s=timings,
            created_at=_now_iso())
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


KEPT_FILE = "kept.json"


def keep_render(tmp: Path, keep_to: Path, rec: c.Clip) -> None:
    """AM: move a verified render (clean, final, poster, its judgement) aside with
    the record of the clip it would have been, to enter later without a new render."""
    for junk in ("worker.pid", "ffmpeg.pid", "command.txt", "overlay.ass"):
        (tmp / junk).unlink(missing_ok=True)
    (tmp / KEPT_FILE).write_text(rec.model_dump_json(), encoding="utf-8")
    if keep_to.exists():
        shutil.rmtree(keep_to, ignore_errors=True)
    keep_to.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, keep_to)


def adopt_kept(conn: sqlite3.Connection, root: Path, kept: Path, clip_id: str,
               judged: c.ClipJudge | None, status, extra: dict, moment: dict,
               now_t=None) -> c.Clip:
    """AM (review AJ no. 1): the kept first render enters the queue as it was
    verified, with the verdict chosen for it; no ffmpeg, no judgement."""
    rec = c.Clip.model_validate_json((kept / KEPT_FILE).read_text(encoding="utf-8"))
    final_dir = store.clips_dir(root) / clip_id
    if final_dir.exists():
        raise ClipError(f"Clipul {clip_id} există deja.")
    timings = dict(rec.timings_s, **extra)
    if now_t is not None:
        timings["latency"] = round(now_t() - moment["end_t"], 2)
    clip = rec.model_copy(update=dict(
        id=clip_id, files=c.ClipFiles(clean=f"/media/clips/{clip_id}/clean.mp4",
                                      final=f"/media/clips/{clip_id}/final.mp4",
                                      poster=f"/media/clips/{clip_id}/poster.jpg"),
        status=status or rec.status, judge=judged, timings_s=timings, created_at=_now_iso()))
    final_dir.parent.mkdir(parents=True, exist_ok=True)
    os.replace(kept, final_dir)
    try:
        (final_dir / KEPT_FILE).unlink(missing_ok=True)
        store.add_clip(conn, clip)
    except BaseException:
        if store.get_clip(conn, clip_id) is None:
            os.replace(final_dir, kept)
        raise
    return clip


__all__ = ["render_edit", "keep_render", "adopt_kept", "frame_bounds", "build_edit_command", "plan_cuts", "crop_box", "grade",
           "_Interrupted"]
