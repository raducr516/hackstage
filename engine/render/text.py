"""The text layer of a clip (card A10): the style of the two profiles, the layer
burnt over the clip without text (`clean.mp4` -> `final.mp4`), the sound brought
to -14 LUFS in the same step, and the change of style or text that redoes only
this step (never a new edit, never a new judgement, never a request).

The layer, in output pixels (1080 x 1920), inside the reserved zones of the
profile (`style.safe_zones`; card defaults 12 % top, 25 % bottom, 14 % right,
6 % left):
- the bottom stack, bottom-aligned on the reserved bottom band: the mark
  "montat automat cu AI", the name band (artist or song, event) on a filled box,
  and for organizer material the tag "folosit doar la HACKSTAGE";
- the top text (from the Redactor, see `toptext.py`), wrapped here with the
  font's own widths into at most 3 lines, placed where it covers no head: under
  the reserved top band ("top"), else just above the bottom stack ("low"), at
  the profile's size or smaller, one size and one place for the whole clip; when
  no single place suits the whole clip, the place that covers heads for the
  shortest time; the place moves at a cut only for a shot where it would cover
  a face and another place is clear (AFE, after review). Head positions come from the people
  table of the evening (faces from YuNet) mapped through every cut's crop
  trajectory, or the wider framing's strip (A9T); where nothing was detected
  they are estimated (tight framing: 10-40 % of the height, wide: 8-28 %);
- regions to avoid of a source (promotional band, logo), mapped through the
  crop: where they reach the picture, a full-width bar in the band's colour
  covers them for that cut (backlog A9, no. 4);
- subtitles, when the clip has cues: groups of 2-4 words, the current word in
  the highlight colour.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from engine.core import contract as c
from engine.render.fonts import FONTS_DIR, font, wrap

W, H, FPS = 1080, 1920, 30
TARGET_LUFS = -14.0
LIMIT_LINEAR = 0.891  # -1 dBFS
SAFE_DEFAULT = {"top": 0.12, "bottom": 0.25, "left": 0.06, "right": 0.14}
STYLE_KEYS = ("safe_zones", "top_text", "band", "mark", "preview", "subtitles")
HEAD_MARGIN = 14
COVER = "#111111"  # the bar over a region to avoid (logo, promo band), the same in both styles


class TextError(RuntimeError):
    """Romanian message."""


# ---------------------------------------------------------------- style


def styles() -> dict[str, dict]:
    from engine.core.fixtures import load_profiles
    return {p.id: p.style for p in load_profiles() if p.style}


def style_of(style_id: str) -> dict:
    got = styles()
    if style_id not in got:
        raise TextError(f"Stilul „{style_id}” nu există (sunt: {', '.join(sorted(got))}).")
    return got[style_id]


def safe_box(st: dict) -> tuple[float, float, float, float]:
    z = {**SAFE_DEFAULT, **{k: v for k, v in (st.get("safe_zones") or {}).items()
                            if isinstance(v, (int, float))}}
    return z["left"] * W, z["top"] * H, W - z["right"] * W, H - z["bottom"] * H


def _esc(text: str) -> str:
    return text.replace("\\", "\u29f5").replace("{", "(").replace("}", ")").replace("\n", " ")


def em_px(font_name: str, size: float) -> float:
    """libass sizes a font by its whole height (ascent - descent): the em is smaller."""
    f = font(font_name)
    return size * f.units / (f.ascent - f.descent)


def _ass_time(t: float) -> str:
    cs = max(int(round(t * 100)), 0)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


# ---------------------------------------------------------------- geometry of the cuts


@dataclass
class CutView:
    """One cut in output time, with the head boxes and regions it shows (output px)."""
    t0: float
    t1: float
    heads: list[tuple[float, float, float, float]] = field(default_factory=list)
    covers: list[tuple[float, float]] = field(default_factory=list)  # y ranges of bars
    known: bool = True


def _interp(keys: list[c.CropKey], t: float) -> c.CropKey:
    if not keys:
        return c.CropKey(t=t, cx=0.5, cy=0.5, w=0.3164)
    if t <= keys[0].t:
        return keys[0]
    for a, b in zip(keys, keys[1:]):
        if a.t <= t <= b.t:
            f = 0 if b.t == a.t else (t - a.t) / (b.t - a.t)
            return c.CropKey(t=t, cx=a.cx + f * (b.cx - a.cx), cy=a.cy + f * (b.cy - a.cy),
                             w=a.w + f * (b.w - a.w))
    return keys[-1]


def mapper(cut: c.Cut, src_w: int, src_h: int):
    """(t_show, nx, ny) -> (X, Y) output pixels for this cut's framing."""
    from engine.render.edit import crop_box
    widened = bool(cut.widened)

    def to_out(t: float, nx: float, ny: float) -> tuple[float, float]:
        k = _interp(cut.crop, t)
        if widened:
            wf = min(src_w, 2 * int(round(k.w * src_w / 2)))
            xf = min(max(k.cx * src_w - wf / 2, 0), src_w - wf)
            hf = 2 * int(round(W * src_h / wf / 2))
            return (nx * src_w - xf) * W / wf, (H - hf) // 2 + ny * hf
        w, h, x, y = crop_box(k, src_w, src_h)
        return (nx * src_w - x) * W / w, (ny * src_h - y) * H / h
    return to_out


def _head_of(b: list[float]) -> tuple[float, float, float, float] | None:
    """The head of one detection, normalised: the face grown for hair, hat and chin,
    or the top of a tall person box when no face was found."""
    if len(b) >= 9 and b[5] < b[7]:
        fx0, fy0, fx1, fy1 = b[5], b[6], b[7], b[8]
        fw, fh = fx1 - fx0, fy1 - fy0
        return fx0 - 0.2 * fw, fy0 - 0.5 * fh, fx1 + 0.2 * fw, fy1 + 0.15 * fh
    x0, y0, x1, y1 = b[:4]
    if y1 - y0 < 0.3:
        return None
    w = x1 - x0
    return x0 + 0.2 * w, y0, x1 - 0.2 * w, y0 + 0.2 * (y1 - y0)


def cut_views(conn: sqlite3.Connection | None, edit: c.Edit, sources: dict[str, c.Source],
              rate=None) -> list[CutView]:
    from engine.render.edit import edit_rate, frame_bounds
    rate = rate or edit_rate(edit, sources)
    FPS = float(rate)
    ks = frame_bounds(edit, rate)
    t0 = edit.clip_start_t
    views = []
    for i, x in enumerate(edit.cuts):
        v = CutView(ks[i] / FPS, ks[i + 1] / FPS)
        src = sources.get(x.source_id)
        if src is None or not src.width or not src.height:
            v.known = False
            views.append(v)
            continue
        to_out = mapper(x, src.width, src.height)
        off = x.offset_s if x.offset_s is not None else src.offset_s
        move = (x.picture_start_t if x.picture_start_t is not None else x.start_t) - x.start_t
        rows = []
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT source_ms, data FROM people WHERE source_id=? AND source_ms BETWEEN ? AND ?",
                    (x.source_id, int((x.start_t + move - off) * 1000) - 100,
                     int((x.end_t + move - off) * 1000) + 100)).fetchall()
            except sqlite3.Error:
                rows = []
        for r in rows:
            t_show = r[0] / 1000 + off - move
            for b in json.loads(r[1]):
                hd = _head_of(b)
                if hd is None:
                    continue
                X0, Y0 = to_out(t_show, hd[0], hd[1])
                X1, Y1 = to_out(t_show, hd[2], hd[3])
                if X1 < 0 or X0 > W or Y1 < 0 or Y0 > H:
                    continue
                v.heads.append((max(X0, 0), max(Y0, 0), min(X1, W), min(Y1, H)))
        if not rows:
            v.known = False
            k = x.crop[0] if x.crop else None
            std = min(1.0, src.height * 9 / 16 / src.width)
            tight = (k is not None and k.w < std * 0.95) or x.angle == "closeup"
            v.heads.append((0, 0.10 * H, W, 0.40 * H) if tight else (0, 0.08 * H, W, 0.28 * H))
        # regions to avoid: a full-width bar over what reaches the picture
        for reg in (src.avoid_regions or []):
            ys = []
            for tt in (x.start_t, (x.start_t + x.end_t) / 2, x.end_t):
                X0, Y0 = to_out(tt, reg.x, reg.y)
                X1, Y1 = to_out(tt, reg.x + reg.w, reg.y + reg.h)
                if X1 > 0 and X0 < W and Y1 > 0 and Y0 < H:
                    ys.append((max(Y0, 0), min(Y1, H)))
            if ys:
                v.covers.append((min(a for a, _ in ys) - 10, max(b for _, b in ys) + 10))
        views.append(v)
    return views


# ---------------------------------------------------------------- layout


@dataclass
class Block:
    lines: list[str]
    size: int
    x0: float
    y0: float
    x1: float
    y1: float
    slot: str
    an: int
    px: float
    py: float


def _top_block(st: dict, text: str, slot: str, size: int, stack_top: float) -> Block | None:
    tt = st["top_text"]
    L, T, R, _ = safe_box(st)
    out = float(tt.get("outline_px", 3))
    if tt.get("uppercase"):
        text = text.upper()
    f = font(tt["font"])
    em = em_px(tt["font"], size)
    maxw = R - L - 2 * out
    lines = wrap(text, f, em, maxw)
    if len(lines) > int(tt.get("max_lines", 3)):
        return None
    widest = max((f.width(s, em) for s in lines), default=0) + 2 * out
    lh = size
    hgt = lh * len(lines)
    centre = tt.get("align") == "center"
    cx = (L + R) / 2
    x0, x1 = (cx - widest / 2, cx + widest / 2) if centre else (L, L + widest)
    if slot == "top":
        y0 = T + 14
        an, px, py = (8, cx, y0) if centre else (7, L + out, y0)
        return Block(lines, size, x0, y0, x1, y0 + hgt, slot, an, px, py)
    y1 = stack_top - 26
    an, px, py = (2, cx, y1) if centre else (1, L + out, y1)
    return Block(lines, size, x0, y1 - hgt, x1, y1, slot, an, px, py)


def _hits(b: Block, heads) -> float:
    area = 0.0
    for (x0, y0, x1, y1) in heads:
        ix = min(b.x1, x1 + HEAD_MARGIN) - max(b.x0, x0 - HEAD_MARGIN)
        iy = min(b.y1, y1 + HEAD_MARGIN) - max(b.y0, y0 - HEAD_MARGIN)
        if ix > 0 and iy > 0:
            area += ix * iy
    return area


def bottom_stack(st: dict, band_text: str, rights: str) -> tuple[list[str], float, list[tuple]]:
    """ASS events (without times) of the bottom stack, its top y and its boxes."""
    L, T, R, B = safe_box(st)
    ev, boxes = [], []
    mk = st["mark"]
    y = B - 6
    mf = font(mk["font"])
    ms = int(mk["size"])
    ev.append(f"{{\\an1\\pos({L + 2:.0f},{y:.0f})\\fn{mf.family}\\fs{ms}\\b0"
              f"\\1c{_col(mk['color'])}\\1a{_alpha(mk.get('alpha', 1))}"
              f"\\3c{_col(mk.get('outline'))}\\bord{mk.get('outline_px', 2)}\\shad0}}{_esc(mk['text'])}")
    boxes.append((L, y - ms, L + mf.width(mk["text"], em_px(mk["font"], ms)) + 4, y))
    y -= ms + 12
    bd = st["band"]
    if band_text:
        bf = font(bd["font"])
        bs = int(bd["size"])
        pad = float(bd.get("pad_px", 16))
        bem = em_px(bd["font"], bs)
        accent = 8 if bd.get("accent") else 0
        lines = wrap(band_text, bf, bem, R - L - 2 * pad - accent)[: int(bd.get("max_lines", 2))]
        bw = max(bf.width(s, bem) for s in lines) + 2 * pad + accent
        bh = bs * len(lines) + 2 * pad
        x0, y0, y1 = L, y - bh, y
        ev.append(_rect(x0, y0, x0 + bw, y1, bd["fill"], bd.get("fill_alpha", 0.8), layer=0))
        if accent:
            ev.append(_rect(x0, y0, x0 + accent, y1, bd["accent"], 1.0, layer=1))
        ev.append(f"{{\\an7\\pos({x0 + accent + pad:.0f},{y0 + pad:.0f})\\fn{bf.family}\\fs{bs}\\b0"
                  f"\\1c{_col(bd['color'])}\\bord0\\shad0}}" + "\\N".join(_esc(s) for s in lines))
        boxes.append((x0, y0, x0 + bw, y1))
        y = y0 - 12
    if rights == c.Rights.organizer_preview.value:
        pv = st["preview"]
        pf = font(pv["font"])
        ps = int(pv["size"])
        pad = float(pv.get("pad_px", 10))
        pw = pf.width(pv["text"], em_px(pv["font"], ps)) + 2 * pad
        x1, y1 = R, y
        x0, y0 = R - pw, y - ps - 2 * pad
        ev.append(_rect(x0, y0, x1, y1, pv["fill"], pv.get("fill_alpha", 0.9), layer=0))
        ev.append(f"{{\\an9\\pos({x1 - pad:.0f},{y0 + pad:.0f})\\fn{pf.family}\\fs{ps}\\b0"
                  f"\\1c{_col(pv['color'])}\\bord0\\shad0}}{_esc(pv['text'])}")
        boxes.append((x0, y0, x1, y1))
        y = y0 - 12
    return ev, y, boxes


def _col(hex_rgb: str | None) -> str:
    h = (hex_rgb or "#000000").lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _alpha(a: float) -> str:
    return f"&H{int(round((1 - float(a)) * 255)):02X}&"


def _rect(x0, y0, x1, y1, colour, alpha, layer=0) -> str:
    return (f"[L{layer}]{{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\1c{_col(colour)}\\1a{_alpha(alpha)}}}"
            f"m {x0:.0f} {y0:.0f} l {x1:.0f} {y0:.0f} {x1:.0f} {y1:.0f} {x0:.0f} {y1:.0f}{{\\p0}}")


@dataclass
class Layout:
    events: list[tuple[float, float, int, str]]  # start, end, layer, text
    info: c.TextLayout
    boxes: list[tuple[float, float, float, float]]  # every text box (for the safe-zone check)


def layout(st: dict, texts: c.ClipTexts, rights: str, duration: float, views: list[CutView],
           subtitles: list[c.SubtitleCue] | None = None) -> Layout:
    events: list[tuple[float, float, int, str]] = []
    stack, stack_top, boxes = bottom_stack(st, texts.name_band, rights)
    for e in stack:
        layer = 0
        if e.startswith("[L"):
            layer, e = int(e[2]), e[4:]
        else:
            layer = 2
        events.append((0.0, duration, layer, e))
    tt = st["top_text"]
    base, least = int(tt["size"]), int(tt.get("min_size", tt["size"]))
    sizes = sorted({base, int(round(base * 0.86)), least}, reverse=True)
    cands = []
    text = re.sub(r"\s+", " ", texts.top_text or "").strip()
    if text:
        for slot in ("top", "low"):
            for s in sizes:
                b = _top_block(st, text, slot, s, stack_top)
                if b is not None:
                    cands.append(b)
        if not cands:  # too long even at the smallest size: cut it to 3 lines at the least size
            b = _top_block(st, text[:60], "top", least, stack_top)
            cands = [b] if b else []
    views = views or [CutView(0.0, duration, known=False)]
    per: list[Block | None] = []
    covered: list[int] = []
    one = next((b for b in cands if all(_hits(b, v.heads) == 0 for v in views)), None)
    if one is not None or not cands:
        per = [one] * len(views)
    else:
        # AFE (after review): one size for the whole clip (AM). The place: per shot, the
        # places that keep every face clear; the clip takes the place clear for the
        # largest share of its length; a shot where that place covers a face and another
        # place is clear moves the text for that shot; a shot where no place is clear (a
        # crowd filling the frame) keeps the clip's place.
        def clear_s(b):
            return sum(v.t1 - v.t0 for v in views if _hits(b, v.heads) == 0)
        sizes_in = sorted({b.size for b in cands}, reverse=True)

        def plan(size):
            at = [b for b in cands if b.size == size]
            main = max(at, key=lambda b: (round(clear_s(b), 3), b.slot == "top"))
            got, bad = [], []
            for i, v in enumerate(views):
                if _hits(main, v.heads) == 0:
                    got.append(main)
                    continue
                other = next((b for b in at if _hits(b, v.heads) == 0), None)
                if other is None:
                    got.append(main)  # nothing is clear here: the clip's place stays
                    bad.append(i)
                else:
                    got.append(other)
            return got, bad
        per, covered = min((plan(sz) for sz in sizes_in),
                           key=lambda x: (len(x[1]), len({b.slot for b in x[0]})))
    # merge neighbouring cuts with the same block into one event
    for i, (v, b) in enumerate(zip(views, per)):
        if b is None:
            continue
        events.append((v.t0, v.t1, 3, _top_event(st, b)))
        boxes.append((b.x0, b.y0, b.x1, b.y1))
    covers = []
    bd = st["band"]
    for i, v in enumerate(views):
        for (y0, y1) in v.covers:
            events.append((v.t0, v.t1, 0, _rect(0, y0, W, y1, bd.get("cover", COVER), 1.0)[4:]))
            covers.append(i)
    if subtitles:
        events += _subtitle_events(st, subtitles, views, per, stack_top)
    slots = [b.slot if b else "" for b in per]
    first = next((b for b in per if b), None)
    info = c.TextLayout(
        top_slot=(slots[0] if len(set(slots)) == 1 else "per_cut") if first else "",
        top_size_px=first.size if first else 0, top_lines=len(first.lines) if first else 0,
        per_cut=slots if len(set(slots)) > 1 else [], faces_known=all(v.known for v in views),
        covered_faces=covered, covers=sorted(set(covers)))
    return Layout(_merge(events), info, boxes)


def _merge(events):
    out = []
    for e in sorted(events, key=lambda e: (e[3], e[0])):
        if out and out[-1][3] == e[3] and out[-1][2] == e[2] and abs(out[-1][1] - e[0]) < 1e-6:
            out[-1] = (out[-1][0], e[1], e[2], e[3])
        else:
            out.append(e)
    return sorted(out, key=lambda e: (e[0], e[2]))


def _top_event(st: dict, b: Block) -> str:
    tt = st["top_text"]
    f = font(tt["font"])
    return (f"{{\\an{b.an}\\pos({b.px:.0f},{b.py:.0f})\\fn{f.family}\\fs{b.size}\\b0"
            f"\\1c{_col(tt['color'])}\\3c{_col(tt.get('outline'))}\\bord{tt.get('outline_px', 3)}"
            f"\\4c&H000000&\\4a&H80&\\shad{tt.get('shadow_px', 0)}}}"
            + "\\N".join(_esc(s) for s in b.lines))


def _subtitle_events(st, cues, views, per, stack_top):
    sb = st.get("subtitles") or {}
    f = font(sb.get("font", "Archivo-ExtraBold.ttf"))
    size = int(sb.get("size", 56))
    lo, hi = (sb.get("group_words") or [2, 4])[:2]
    out = []
    for cue in cues:
        words = cue.words or _even_words(cue)
        k = max(1, -(-len(words) // hi))  # as few groups as fit `hi`, of even sizes (>= lo when possible)
        sizes = [len(words) // k + (1 if i < len(words) % k else 0) for i in range(k)]
        groups, at = [], 0
        for n in sizes:
            groups.append(words[at:at + n])
            at += n
        L, _, R, _ = safe_box(st)
        em = em_px(sb.get("font", "Archivo-ExtraBold.ttf"), size)
        for g in groups:
            # a group wider than the safe zone breaks into two lines
            brk = None
            if f.width(" ".join(w.text for w in g), em) > R - L - 2 * float(sb.get("outline_px", 4)):
                brk = (len(g) + 1) // 2
            for j, w in enumerate(g):
                a = w.start_s
                b = g[j + 1].start_s if j + 1 < len(g) else w.end_s
                y = stack_top - 26
                blk = _block_at(views, per, a)
                if blk is not None and blk.slot == "low":
                    y = blk.y0 - 18
                parts = [(f"{{\\1c{_col(sb.get('highlight'))}}}" if q == j else
                          f"{{\\1c{_col(sb.get('color'))}}}") + _esc(x.text) for q, x in enumerate(g)]
                body = (" ".join(parts) if brk is None else
                        " ".join(parts[:brk]) + "\\N" + " ".join(parts[brk:]))
                text = (f"{{\\an2\\pos({(L + R) / 2:.0f},{y:.0f})\\fn{f.family}\\fs{size}\\b0"
                        f"\\3c{_col(sb.get('outline'))}\\bord{sb.get('outline_px', 4)}\\shad0}}" + body)
                out.append((a, max(b, a + 0.05), 4, text))
    return out


def _even_words(cue: c.SubtitleCue) -> list[c.SubtitleWord]:
    ws = cue.text.split()
    d = (cue.end_s - cue.start_s) / max(len(ws), 1)
    return [c.SubtitleWord(start_s=cue.start_s + i * d, end_s=cue.start_s + (i + 1) * d, text=w)
            for i, w in enumerate(ws)]


def _block_at(views, per, t):
    for v, b in zip(views, per):
        if v.t0 <= t < v.t1:
            return b
    return None


def ass_document(lay: Layout) -> str:
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
             "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
             "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
             "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             "Style: T,Archivo SemiBold,40,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
             "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1", "", "[Events]",
             "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for a, b, layer, text in lay.events:
        lines.append(f"Dialogue: {layer},{_ass_time(a)},{_ass_time(b)},T,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- sound and burning


def loudness(ffmpeg: str, clean: Path) -> float | None:
    """Integrated loudness (LUFS) of the clip without text, kept next to it."""
    cache = clean.parent / "loudness.json"
    if cache.is_file():
        try:
            return json.loads(cache.read_text())["lufs"]
        except (ValueError, KeyError):
            pass
    r = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-i", str(clean), "-map", "0:a:0",
                        "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=30)
    got = re.findall(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", r.stderr)
    if not got or got[-1] == "-inf":
        return None
    lufs = float(got[-1])
    try:
        cache.write_text(json.dumps({"lufs": lufs}))
    except OSError:
        pass
    return lufs


def burn_command(ffmpeg: str, frames: int, gain_db: float, ass_name: str, out: str, rate=FPS) -> list[str]:
    from fractions import Fraction

    from engine.render.clip import AUDIO_BITRATE, VIDEO_BITRATE, gop, rate_arg
    rate = rate if isinstance(rate, Fraction) else Fraction(rate).limit_denominator(1001)
    d = frames / float(rate)
    vf = f"[0:v:0]subtitles=f={ass_name}:fontsdir={FONTS_DIR},format=yuv420p[v]"
    af = (f"[0:a:0]volume={gain_db:.2f}dB,alimiter=limit={LIMIT_LINEAR}:level=0:attack=5:release=50,"
          f"aformat=sample_rates=48000[a]")
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", "clean.mp4",
            "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
            "-c:v", "h264_videotoolbox", "-b:v", VIDEO_BITRATE, "-maxrate", "10M", "-bufsize", "16M",
            "-profile:v", "high", "-g", gop(rate), "-r", rate_arg(rate), "-c:a", "aac", "-b:a", AUDIO_BITRATE,
            "-ac", "2", "-frames:v", str(frames), "-t", f"{d:.6f}", "-movflags", "+faststart", out]


def burn(folder: Path, lay: Layout, duration: float, rate=FPS, out: str = "final.mp4") -> dict:
    """clean.mp4 -> `out` in `folder`, with the layer and the sound at -14 LUFS;
    written beside and renamed into place only when it passed the check."""
    from engine.render import verify
    from engine.render.tools import check_render_tools
    ffmpeg = check_render_tools()
    t0 = time.monotonic()
    folder = Path(folder)
    lufs = loudness(ffmpeg, folder / "clean.mp4")
    gain = 0.0 if lufs is None else max(min(TARGET_LUFS - lufs, 20.0), -20.0)
    tag = f"{os.getpid()}-{int(time.time() * 1000) % 100000}"
    ass, tmp = f".text-{tag}.ass", f".text-{tag}.mp4"
    (folder / ass).write_text(ass_document(lay), encoding="utf-8")
    frames = int(round(duration * float(rate)))
    try:
        r = subprocess.run(burn_command(ffmpeg, frames, gain, ass, tmp, rate), cwd=folder,
                           capture_output=True, text=True, timeout=max(60.0, 4 * duration))
        if r.returncode != 0:
            raise TextError(f"ffmpeg (stratul de text) a ieșit cu codul {r.returncode}: "
                            f"{r.stderr.strip()[-300:]}")
        problems = verify.check_clip(folder / tmp, duration, W, H, float(rate), check_first_second=False)
        if problems:
            raise TextError("Clipul cu text nu a trecut verificarea: " + "; ".join(problems) + ".")
        os.replace(folder / tmp, folder / out)
    finally:
        (folder / ass).unlink(missing_ok=True)
        (folder / tmp).unlink(missing_ok=True)
    return {"text": round(time.monotonic() - t0, 2), "lufs_in": lufs, "gain_db": round(gain, 2)}


# ---------------------------------------------------------------- the clip's band text


def band_text(preset: dict | None) -> str:
    p = preset or {}
    who = p.get("artist") or p.get("song") or ""
    parts = [x for x in (who, p.get("event") or "") if x]
    return " · ".join(parts)


def edit_of(conn: sqlite3.Connection, edit_id: str | None) -> c.Edit | None:
    if not edit_id:
        return None
    row = conn.execute("SELECT data FROM edits WHERE id=?", (edit_id,)).fetchone()
    return c.Edit.model_validate_json(row[0]) if row else None


# ---------------------------------------------------------------- style or text change


def apply(conn: sqlite3.Connection, root: Path, clip_id: str, style_id: str | None = None,
          texts: dict | None = None, subtitles: list | None = None, rev: int | None = None) -> c.Clip:
    """A change of style or text on an existing clip (card A10, steps 4 and 7):
    only the text layer is redone, from clean.mp4, which stays untouched. No new
    edit, no judgement, no request to Claude."""
    from engine.queue import store
    clip = store.get_clip(conn, clip_id)
    if clip is None:
        raise TextError(f"Clipul {clip_id} nu există.")
    folder = store.clips_dir(root) / clip_id
    if not clip.files.clean or not (folder / "clean.mp4").is_file():
        raise TextError("Clipul nu are copia fără text (un clip la comandă); stilul nu se poate schimba.")
    st_id = style_id or (clip.style_id if clip.style_id in styles() else clip.profile_id)
    st = style_of(st_id)
    new_texts = clip.texts.model_copy(update={k: v for k, v in (texts or {}).items()
                                              if k in ("top_text", "name_band", "post_text") and v is not None})
    if texts and texts.get("top_text") is not None and texts["top_text"] != clip.texts.top_text:
        new_texts = new_texts.model_copy(update={"top_origin": "person"})
    subs = clip.subtitles if subtitles is None else [c.SubtitleCue.model_validate(s) for s in subtitles]
    edit = edit_of(conn, clip.edit_id)
    from engine.capture.evening import Evening
    sources = {s.id: s for s in Evening(root).sources()} if edit else {}
    from engine.render.clip import exact_rate
    rate = exact_rate(clip.fps)
    views = cut_views(conn, edit, sources, rate) if edit else []
    t0 = time.monotonic()
    lay = layout(st, new_texts, clip.rights, clip.duration_s, views, subs)
    took = burn(folder, lay, clip.duration_s, rate)
    try:
        from engine.render.clip import poster_command
        from engine.render.tools import check_render_tools
        at = min(1.0, clip.duration_s / 2)
        if clip.moment_id:
            row = conn.execute("SELECT data FROM moments WHERE id=?", (clip.moment_id,)).fetchone()
            if row and clip.start_t is not None:
                at = min(max(json.loads(row[0]).get("peak_t", 0) - clip.start_t, 0.0), clip.duration_s - 0.1)
        subprocess.run(poster_command(check_render_tools(), folder / "final.mp4", at, folder / "poster.jpg"),
                       check=True, capture_output=True, timeout=30)
    except Exception:  # noqa: BLE001  the old poster stays
        pass
    total = round(time.monotonic() - t0, 2)
    fresh = store.get_clip(conn, clip_id) or clip
    updated = fresh.model_copy(update={
        "style_id": st_id, "texts": new_texts, "subtitles": subs, "text_layout": lay.info,
        "text_rev": rev if rev is not None else fresh.text_rev + 1, "text_state": "idle",
        "text_error": None,
        "timings_s": {**fresh.timings_s, "text": took["text"], "restyle": total}})
    store.update_clip(conn, updated)
    return updated


def reprofile(ev, clip_id: str, profile_id: str, new_id: str | None = None) -> c.Clip:
    """A change of profile (card A10, step 7): a new edit of the same moment with
    the other profile's rules (lengths, borrowed shots), rendered into a new clip
    with the other profile's style. The texts are the clip's own (no request);
    the camera answer is the stored one (no request); no judgement."""
    from engine.core.fixtures import load_profiles
    from engine.edit import data as edit_data
    from engine.queue import store
    from engine.render.edit import render_edit
    clip = store.get_clip(ev.conn, clip_id)
    if clip is None:
        raise TextError(f"Clipul {clip_id} nu există.")
    if not clip.moment_id:
        raise TextError("Un clip la comandă nu are o fază din care să se refacă montajul.")
    profiles = {p.id: p for p in load_profiles()}
    if profile_id not in profiles:
        raise TextError(f"Profilul „{profile_id}” nu există.")
    t0 = time.monotonic()
    edit = edit_data.make_edit(ev, clip.moment_id, profile_id=profile_id, stored_only=True)
    edit_data.save_edit(ev, edit)
    t_edit = time.monotonic() - t0
    row = ev.conn.execute("SELECT data FROM moments WHERE id=?", (clip.moment_id,)).fetchone()
    moment = json.loads(row[0])
    new = render_edit(ev.conn, ev.root, edit, moment, ev.sources(), profiles[profile_id],
                      clip_id=new_id, texts=clip.texts)
    new = new.model_copy(update={"timings_s": {**new.timings_s, "edit": round(t_edit, 2),
                                               "reprofile": round(time.monotonic() - t0, 2)}})
    store.update_clip(ev.conn, new)
    return new


__all__ = ["apply", "reprofile", "burn", "layout", "cut_views", "style_of", "styles", "ass_document", "band_text",
           "safe_box", "TextError"]
