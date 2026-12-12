"""Reframing on the subject (card A9, steps 2-6) and the virtual camera. Pure
logic on detected people, so it runs the same in the brain, the measuring tool
and the tests.

People come as `{show time: [[x0, y0, x1, y1, score], ...]}`, boxes normalised
to the source picture (engine/signals/people.py). A crop is its centre (cx, cy)
and its width w, normalised to the source (the contract's CropKey); its height
follows from 9:16 and the source's shape. The standard crop has the full height
(zoom 1); a virtual framing is the same shot cropped tighter (zoom > 1) around
one person. Nothing here moves a shot in time or invents picture: the crop
stays inside the frame.

1. Tracks: the boxes of consecutive frames joined by their centre (a seated
   musician stays where he is; a person who walks is followed frame to frame).
2. The subject of a cut, by angle: at a close-up or a medium shot the largest
   person in the central zone; at a wide shot the group's centre when the group
   fits in the crop, else the most prominent person (one subject for the whole
   cut, so it never changes from frame to frame).
3. The trajectory: the subject's centre, with a dead zone of 4 % of the width,
   speed and acceleration limits; the head in the top third when the crop is
   shorter than the frame; without the subject for over a second the crop
   drifts back to the centre, smoothly.
4. Visibility: the share of the cut's frames in which the subject is detected
   and whole in the crop (its body when it fits, else its head).
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field

STEP = 0.2            # s between keys (the detection grid, 5 per second)
MIN_H = 0.12          # a box lower than this (of the frame height) is not a subject
JOIN_X = 0.12         # a box this close (centre, of the width) to a track's last one continues it
LOST_S = 1.0          # card step 3: without the subject for longer, back to the centre

DEFAULTS = {
    "dead_zone": 0.04,       # of the source width (card step 3)
    "max_speed": 0.15,       # source widths (heights) per second
    "max_accel": 0.5,        # source widths per second, per second
    "head_at": 0.22,         # head centre at this share of the crop height from its top
    "head_margin": 0.04,     # space above the head, of the crop height
    "centre_band": 0.6,      # card: the subject's centre in the middle 60 % of the crop
}


@dataclass
class Track:
    id: int
    boxes: dict[float, list[float]] = field(default_factory=dict)

    @property
    def cx(self) -> float:
        xs = sorted((b[0] + b[2]) / 2 for b in self.boxes.values())
        return xs[len(xs) // 2]

    @property
    def area(self) -> float:
        a = sorted((b[2] - b[0]) * (b[3] - b[1]) for b in self.boxes.values())
        return a[len(a) // 2]

    @property
    def width(self) -> float:
        w = sorted(b[2] - b[0] for b in self.boxes.values())
        return w[len(w) // 2]

    @property
    def height(self) -> float:
        h = sorted(b[3] - b[1] for b in self.boxes.values())
        return h[len(h) // 2]


def crop_size(zoom: float, width: int | None, height: int | None) -> tuple[float, float]:
    """(w, h) of a 9:16 crop at `zoom` over the standard one, normalised to the source."""
    if not width or not height:
        return 0.3164 / zoom, 1.0 / zoom
    h = 1.0 / zoom
    w = min(1.0, height * h * 9 / 16 / width)
    return w, h


def tracks(people: dict[float, list[list[float]]], a: float, b: float) -> list[Track]:
    """The people of [a, b] joined into tracks, in the order of their centre
    (left to right); boxes lower than MIN_H are left out."""
    out: list[Track] = []
    last: dict[int, float] = {}
    for t in sorted(x for x in people if a - 1e-6 <= x <= b + 1e-6):
        used = set()
        for box in sorted(people[t], key=lambda x: -x[4]):
            if box[3] - box[1] < MIN_H:
                continue
            c = (box[0] + box[2]) / 2
            near = [(abs(last[k] - c), k) for k in last if k not in used and abs(last[k] - c) <= JOIN_X]
            if near:
                k = min(near)[1]
            else:
                k = len(out)
                out.append(Track(id=k))
            out[k].boxes[t] = box
            last[k] = c
            used.add(k)
    out.sort(key=lambda tr: tr.cx)
    for i, tr in enumerate(out):
        tr.id = i
    return out


def presence(tr: Track, times: list[float]) -> float:
    return sum(1 for t in times if t in tr.boxes) / max(len(times), 1)


def subject_for(angle: str, trs: list[Track], times: list[float], crop_w: float
                ) -> tuple[str, list[int]]:
    """(kind, track ids): kind `group` (their common centre), `one` or `none`."""
    live = [tr for tr in trs if presence(tr, times) >= 0.3]
    if not live:
        return "none", []
    prominence = {tr.id: tr.area * presence(tr, times) for tr in live}
    if angle in ("closeup", "medium"):
        best = max(live, key=lambda tr: (prominence[tr.id] * (1.2 - abs(tr.cx - 0.5)), -tr.id))
        return "one", [best.id]
    if angle in ("crowd", "aerial"):
        return "none", []
    big = max(prominence.values())
    group = [tr for tr in live if prominence[tr.id] >= 0.25 * big]
    span = max(tr.cx + tr.width / 2 for tr in group) - min(tr.cx - tr.width / 2 for tr in group)
    if len(group) > 1 and span <= 0.92 * crop_w:
        return "group", [tr.id for tr in group]
    best = max(live, key=lambda tr: (prominence[tr.id], -tr.id))
    return "one", [best.id]


def subject_box(trs: list[Track], ids: list[int], t: float) -> list[float] | None:
    """The subject's box at t: one person's, or the union of the group present."""
    bs = [trs[i].boxes[t] for i in ids if i < len(trs) and t in trs[i].boxes]
    if not bs:
        return None
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs),
            max(b[3] for b in bs), max(b[4] for b in bs)]


def head(box: list[float], aspect: float) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) of the head, from the person's box: as wide as about a
    third of the shoulders, at the top of the box (aspect = width / height)."""
    bw, bh = box[2] - box[0], box[3] - box[1]
    hh = min(0.35 * bw * aspect, 0.5 * bh)     # in heights
    hw = min(0.8 * hh / aspect, bw)            # in widths (a head is narrower than tall)
    cx = (box[0] + box[2]) / 2
    return cx - hw / 2, box[1], cx + hw / 2, box[1] + hh


def _limited(targets: list[float], start: float, dz: float, vmax: float, amax: float,
             lo: float, hi: float, exact: list[bool] | None = None) -> list[float]:
    """Positions every STEP that follow `targets` through a dead zone, with speed
    and acceleration limits and no overshoot (it brakes in time). Where `exact`
    is set (no subject: back to the centre) the target is taken as it is."""
    p, v, hold = start, 0.0, start
    out = [p]
    for k, tgt in enumerate(targets[1:], 1):
        if exact is not None and exact[k]:
            hold = tgt
        elif abs(tgt - hold) > dz:          # the subject left the dead zone: aim at its edge
            hold = tgt - math.copysign(dz, tgt - hold)
        hold = min(max(hold, lo), hi)
        err = hold - p
        want = math.copysign(min(vmax, math.sqrt(2 * amax * abs(err) * 0.999)), err) if err else 0.0
        v = min(max(want, v - amax * STEP), v + amax * STEP)
        if abs(v * STEP) > abs(err) and (v * err) > 0:  # never past the target
            v = err / STEP
            v = min(max(v, -vmax), vmax)
        p = min(max(p + v * STEP, lo), hi)
        out.append(p)
    return out


@dataclass
class Framing:
    keys: list[tuple[float, float, float]]   # (t, cx, cy), every STEP over the cut
    w: float
    h: float
    visibility: float | None                 # None: no detection data
    subject: str                             # "group", "one" or "none"
    inside: float | None                     # share of detected frames with the centre in the band


def frame_cut(people: dict[float, list[list[float]]] | None, a: float, b: float, angle: str,
              zoom: float, width: int | None, height: int | None, cfg: dict | None = None,
              ids: list[int] | None = None, trs: list[Track] | None = None) -> Framing:
    """The crop trajectory of one cut [a, b] (show clock) at `zoom`."""
    cfg = {**DEFAULTS, **(cfg or {})}
    w, h = crop_size(zoom, width, height)
    aspect = (width / height) if width and height else 16 / 9
    n = max(1, int(math.floor((b - a) / STEP + 1e-9)))
    times = [round(a + k * STEP, 3) for k in range(n)] + [round(b, 3)]
    if not people:
        return Framing([(times[0], 0.5, 0.5), (times[-1], 0.5, 0.5)], w, h, None, "none", None)
    grid = sorted(people)
    near = [_nearest(grid, t) for t in times]   # the detection frame for each key
    obs = sorted({t for t in near if t is not None})
    if trs is None:
        trs = tracks(people, a - STEP, b + STEP)
    if ids is None:
        kind, ids = subject_for(angle, trs, obs, w)
    else:
        kind = "one" if len(ids) == 1 else "group"
    if kind == "none":
        return Framing([(times[0], 0.5, 0.5), (times[-1], 0.5, 0.5)], w, h,
                       _vis_any(people, obs, w, h, aspect), "none", None)
    boxes = [subject_box(trs, ids, t) if t is not None else None for t in near]
    # the wanted centre per key: the subject's, held while it is missing, back to
    # the centre after LOST_S
    want_x, want_y, last, miss, lost = [], [], None, 0.0, []
    for box in boxes:
        if box is not None:
            last, miss = box, 0.0
        else:
            miss += STEP
        use = last if (last is not None and miss <= LOST_S) else None
        lost.append(use is None)
        if use is None:
            want_x.append(0.5)
            want_y.append(0.5)
            continue
        want_x.append((use[0] + use[2]) / 2)
        hx0, hy0, hx1, hy1 = head(use, aspect)
        top = min((hy0 + hy1) / 2 - cfg["head_at"] * h, hy0 - cfg["head_margin"] * h)
        want_y.append(top + h / 2)
    first = next((i for i, bx in enumerate(boxes) if bx is not None), None)
    if first is not None:  # a cut starts already on its subject (no pan in from the centre)
        k1 = min(len(want_x), first + 4)
        want_x[:first] = [sorted(want_x[first:k1])[(k1 - first) // 2]] * first
        want_y[:first] = [want_y[first]] * first
    lo_x, hi_x = w / 2, 1 - w / 2
    lo_y, hi_y = h / 2, 1 - h / 2
    sx = min(max(sorted(want_x[:4])[len(want_x[:4]) // 2], lo_x), hi_x)
    sy = min(max(sorted(want_y[:4])[len(want_y[:4]) // 2], lo_y), hi_y)
    xs = _limited(want_x, sx, cfg["dead_zone"], cfg["max_speed"], cfg["max_accel"], lo_x, hi_x, lost)
    if hi_y - lo_y > 1e-6:
        ys = _limited(want_y, sy, cfg["dead_zone"], cfg["max_speed"], cfg["max_accel"], lo_y, hi_y,
                      lost)
    else:
        ys = [0.5] * len(xs)
    keys = [(t, round(x, 4), round(y, 4)) for t, x, y in zip(times, xs, ys)]
    # visibility and the centre band, on the detection frames inside the cut
    frames = [t for t in grid if a - 1e-6 <= t <= b + 1e-6]
    whole = centred = det = 0
    for t in frames:
        box = subject_box(trs, ids, t)
        if box is None:
            continue
        det += 1
        x, y = at(keys, t)
        if _whole(box, x, y, w, h, aspect):
            whole += 1
        if abs((box[0] + box[2]) / 2 - x) <= cfg["centre_band"] / 2 * w:
            centred += 1
    vis = whole / len(frames) if frames else None
    return Framing(keys, w, h, vis, kind, centred / det if det else None)


def at(keys: list[tuple[float, float, float]], t: float) -> tuple[float, float]:
    """The crop centre at t, linear between keys (as the render draws it)."""
    ts = [k[0] for k in keys]
    i = bisect.bisect_right(ts, t)
    if i <= 0:
        return keys[0][1], keys[0][2]
    if i >= len(keys):
        return keys[-1][1], keys[-1][2]
    (t0, x0, y0), (t1, x1, y1) = keys[i - 1], keys[i]
    f = (t - t0) / max(t1 - t0, 1e-9)
    return x0 + f * (x1 - x0), y0 + f * (y1 - y0)


def _nearest(grid: list[float], t: float, tol: float = 0.6) -> float | None:
    i = bisect.bisect_left(grid, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(grid) and abs(grid[j] - t) <= tol + 1e-9:
            if best is None or abs(grid[j] - t) < abs(best - t):
                best = grid[j]
    return best


def _whole(box: list[float], cx: float, cy: float, w: float, h: float, aspect: float) -> bool:
    """The subject is whole in the crop: its body when the body fits in the crop's
    width (a little of the box may stick out), else its head."""
    x0, x1 = cx - w / 2, cx + w / 2
    y0 = cy - h / 2
    tol = 0.03 * w
    if box[2] - box[0] <= w:
        across = box[0] >= x0 - tol and box[2] <= x1 + tol
    else:
        hx0, _, hx1, _ = head(box, aspect)
        across = hx0 >= x0 - tol and hx1 <= x1 + tol
    return across and box[1] >= y0 - 0.02 * h


def _vis_any(people, obs, w, h, aspect) -> float | None:
    """Without a chosen subject (crowd, aerial): someone whole in the centred crop."""
    if not obs:
        return None
    ok = sum(1 for t in obs if any(_whole(b, 0.5, 0.5, w, h, aspect) for b in people.get(t, [])))
    return ok / len(obs)


def speed_and_accel(keys: list[tuple[float, float, float]]) -> tuple[float, float]:
    """The largest speed and acceleration of a trajectory (per second, of the width)."""
    vs = [(k2[1] - k1[1]) / max(k2[0] - k1[0], 1e-6) for k1, k2 in zip(keys, keys[1:])]
    ts = [(k1[0] + k2[0]) / 2 for k1, k2 in zip(keys, keys[1:])]
    acc = [abs(v2 - v1) / max(t2 - t1, 1e-6) for v1, v2, t1, t2 in zip(vs, vs[1:], ts, ts[1:])]
    return (max((abs(v) for v in vs), default=0.0), max(acc, default=0.0))


def zoom_limit(cfg: dict, width: int | None, height: int | None, out_h: int = 1920) -> float:
    """The largest extra zoom over the standard crop: at most `max_extra_zoom`,
    and the output may enlarge the source at most `max_magnification` times."""
    std = out_h / (height or 720)
    return max(1.0, min(cfg["max_extra_zoom"], cfg["max_magnification"] / std))


def magnification(zoom: float, height: int | None, out_h: int = 1920) -> float:
    """Output pixels per source pixel of a crop at `zoom` (720p standard: 2.67)."""
    return out_h * zoom / (height or 720)


def compress(keys: list[tuple[float, float, float]], tol: float = 0.0005
             ) -> list[tuple[float, float, float]]:
    """Keys a straight line between their neighbours already draws are left out
    (a still framing keeps two keys); the render draws straight lines between keys."""
    if len(keys) <= 2:
        return list(keys)
    out = [keys[0]]
    for k in range(1, len(keys) - 1):
        t0, x0, y0 = out[-1]
        t1, x1, y1 = keys[k + 1]
        t, x, y = keys[k]
        f = (t - t0) / max(t1 - t0, 1e-9)
        if abs(x0 + f * (x1 - x0) - x) > tol or abs(y0 + f * (y1 - y0) - y) > tol:
            out.append(keys[k])
    out.append(keys[-1])
    return out


def frame_piece(people: dict[float, list[list[float]]] | None, a: float, b: float, angle: str,
                zoom: float, width: int | None, height: int | None, cfg: dict | None = None,
                subject_cx: float | None = None, shift: float = 0.0) -> Framing:
    """The framing of one cut of an edit, on the clip's clock [a, b]. `shift`
    moves to the picture's own time (a borrowed cut); `subject_cx` names the
    person of a virtual framing by where he is (the nearest track)."""
    pa, pb = a + shift, b + shift
    ids = trs = None
    if people and subject_cx is not None:
        trs = tracks(people, pa - STEP, pb + STEP)
        if trs:
            best = min(trs, key=lambda tr: (abs(tr.cx - subject_cx), tr.id))
            if abs(best.cx - subject_cx) <= 0.15:
                ids = [best.id]
    f = frame_cut(people, pa, pb, angle, zoom, width, height, cfg, ids=ids, trs=trs if ids else None)
    if shift:
        f.keys = [(round(t - shift, 3), x, y) for t, x, y in f.keys]
    return f
