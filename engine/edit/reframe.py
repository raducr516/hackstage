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
    "max_speed": 0.25,       # source widths (heights) per second (config/edit.json "reframe")
    "max_accel": 0.8,        # source widths per second, per second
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


DOMINANT = 0.7   # AF: the share of the frames in which one large person dominates the picture
DOMINANT_AREA = 2.0  # ... being at least this many times the area of the next person


def _main_box(boxes: list[list[float]]) -> list[float] | None:
    """AF: the frame's dominant person, or None. One person is dominant when his box
    is a close shot's (at least BIG of the height) and he is alone or at least
    DOMINANT_AREA times the area of the next one. When the detector drew a second,
    tighter box with the face inside the large one (the same person), that one is
    taken, so the face goes with the person."""
    big = [b for b in boxes if b[3] - b[1] >= MIN_H]
    if not big:
        return None
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    big.sort(key=lambda b: -area(b))
    top = big[0]
    if top[3] - top[1] < BIG:
        return None
    if len(big) > 1:
        rest = [b for b in big[1:] if not _inside(b, top)]
        if rest and area(top) < DOMINANT_AREA * area(rest[0]):
            return None
    if not has_face(top):
        # a face is surer than a size: the detector also draws a large box over a stage
        # screen showing the performer, or a second, tighter box of the same person; a
        # tall person with a face, at least a third of the largest, is the one
        faced = [b for b in big[1:] if has_face(b) and b[3] - b[1] >= BIG
                 and (_inside(b, top) or area(b) >= area(top) / 3)]
        if faced:
            return max(faced, key=area)
    return top


def _inside(b: list[float], outer: list[float], share: float = 0.8) -> bool:
    """At least `share` of b's area lies inside `outer` (the same person drawn twice)."""
    ix = max(0.0, min(b[2], outer[2]) - max(b[0], outer[0]))
    iy = max(0.0, min(b[3], outer[3]) - max(b[1], outer[1]))
    return ix * iy >= share * max((b[2] - b[0]) * (b[3] - b[1]), 1e-9)


def dominant(people: dict[float, list[list[float]]] | None, a: float, b: float) -> bool:
    """AF: one large person dominates the picture over [a, b] (_main_box in DOMINANT
    of the detection frames that hold anybody, and at least 3 such frames)."""
    if not people:
        return False
    times = [t for t in people if a - 1e-6 <= t <= b + 1e-6]
    seen = [t for t in times if any(bx[3] - bx[1] >= MIN_H for bx in people[t])]
    mains = sum(1 for t in seen if _main_box(people[t]) is not None)
    return len(seen) >= 3 and mains >= DOMINANT * len(seen)


def tracks(people: dict[float, list[list[float]]], a: float, b: float) -> list[Track]:
    """The people of [a, b] joined into tracks, in the order of their centre
    (left to right); boxes lower than MIN_H are left out.

    AF: one performer who moves in front of a handheld camera (a close shot whose
    box jumps by more than JOIN_X from frame to frame, with stray boxes of the
    detector beside him) is one track: when in DOMINANT of the frames with people
    one large person dominates the picture (_main_box), his box of each frame forms
    one track, whatever it moved; the other boxes are joined as before."""
    times = sorted(x for x in people if a - 1e-6 <= x <= b + 1e-6)
    seen = [t for t in times if any(bx[3] - bx[1] >= MIN_H for bx in people[t])]
    mains = {t: _main_box(people[t]) for t in seen}
    mains = {t: m for t, m in mains.items() if m is not None}
    out: list[Track] = []
    main_id = None
    if seen and len(mains) >= DOMINANT * len(seen):
        main_id = 0
        out.append(Track(id=0, boxes=dict(mains)))
    last: dict[int, float] = {}
    for t in times:
        used = set()
        for box in sorted(people[t], key=lambda x: -x[4]):
            if box[3] - box[1] < MIN_H:
                continue
            if main_id is not None and t in mains and (box is mains[t] or _inside(box, mains[t])):
                continue  # the dominant person (or a second box of him)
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


def subject_for(angle: str, trs: list[Track], times: list[float], crop_w: float,
                vocal: list[float] | None = None, crop_h: float | None = None,
                aspect: float = 16 / 9) -> tuple[str, list[int]]:
    """(kind, track ids): kind `group` (their common centre), `one` or `none`.
    Block A9, the people's rule: while a voice is heard (`vocal`, the frames with
    singing), the person singing is preferred over one who is not."""
    live = [tr for tr in trs if presence(tr, times) >= 0.3]
    if not live:
        return "none", []
    prominence = {tr.id: tr.area * presence(tr, times) for tr in live}
    # the main people only: someone small in the background never becomes the subject
    # because the main person's head does not fit (that shot fails its visibility
    # and the edit replaces it: the people's rule, never shown cut)
    big = max(prominence.values())
    live = [tr for tr in live if prominence[tr.id] >= 0.3 * big]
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
    sing = {tr.id: performing(tr, vocal) for tr in live} if vocal else {}
    known = {k: v for k, v in sing.items() if v is not None}
    if len(known) >= 2:  # two faces seen while the voice is heard: the one who sings
        top = sorted(known.items(), key=lambda kv: (-kv[1], kv[0]))
        if top[0][1] - top[1][1] >= SING_MARGIN:
            return "one", [top[0][0]]
    best = max(live, key=lambda tr: (prominence[tr.id], -tr.id))
    return "one", [best.id]


SING_MARGIN = 0.08  # mouth opening: the singer's mean is clearly above the other's
SINGING = 0.12      # a face whose mouth opens this much on average while a voice is heard sings


def subject_box(trs: list[Track], ids: list[int], t: float) -> list[float] | None:
    """The subject's box at t: one person's, or the union of the group present."""
    bs = [trs[i].boxes[t] for i in ids if i < len(trs) and t in trs[i].boxes]
    if not bs:
        return None
    if len(bs) == 1:
        return bs[0]  # one person: with the face
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs),
            max(b[3] for b in bs), max(b[4] for b in bs)]


def members(trs: list[Track], ids: list[int], t: float) -> list[list[float]]:
    return [trs[i].boxes[t] for i in ids if i < len(trs) and t in trs[i].boxes]


def has_face(box: list[float]) -> bool:
    return len(box) >= 11


def subject_x(box: list[float]) -> float:
    """Where the subject is across the picture: its face when found (a close-up's
    person box spans the frame and its middle is not the face), else its box."""
    return (box[5] + box[7]) / 2 if has_face(box) else (box[0] + box[2]) / 2


def head(box: list[float], aspect: float) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) of the head with its hair: from the face when one was
    found (a tenth wider on each side for the ears, hair above the forehead), else
    estimated from the person's box (aspect = width / height)."""
    if has_face(box):
        # A9T, the people's rule: the face is whole (both eyes, eyebrows to chin); hair
        # cut at the top is a normal close shot. YuNet's box runs from the forehead to
        # the chin, a little wider than the eyes
        fw, fh = box[7] - box[5], box[8] - box[6]
        return box[5] + 0.05 * fw, box[6] + 0.2 * fh, box[7] - 0.05 * fw, box[8]  # eyebrows down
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
    amax = 0.95 * amax  # a margin for the keys' rounding (1e-4)
    p, v, hold = start, 0.0, start
    out = [p]
    for k, tgt in enumerate(targets[1:], 1):
        if exact is not None and exact[k]:
            hold = tgt
        elif abs(tgt - hold) > dz:          # the subject left the dead zone: aim at its edge
            hold = tgt - math.copysign(dz, tgt - hold)
        hold = min(max(hold, lo), hi)
        err = hold - p
        dv = amax * STEP
        # the speed from which it can still stop at the target (discrete steps)
        brake = max(0.0, math.sqrt(2 * amax * abs(err)) - dv / 2)
        want = math.copysign(min(vmax, brake), err) if err else 0.0
        before = v
        v = min(max(want, before - dv), before + dv)
        if abs(v * STEP) > abs(err) and (v * err) > 0:  # not past the target, braking within the limit
            v = min(max(err / STEP, before - dv), before + dv)
        q = p + v * STEP
        if q < lo or q > hi:  # the frame's edge: stop there (targets are inside, so this is rare)
            q = min(max(q, lo), hi)
            v = (q - p) / STEP
        p = q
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
              ids: list[int] | None = None, trs: list[Track] | None = None,
              vocal: list[float] | None = None) -> Framing:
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
        kind, ids = subject_for(angle, trs, obs, w, vocal, h, aspect)
    else:
        kind = "one" if len(ids) == 1 else "group"
    if kind == "none":
        cx = crowd_x(people, obs, w)
        return Framing([(times[0], cx, 0.5), (times[-1], cx, 0.5)], w, h,
                       _vis_any(people, obs, w, h, aspect, cx), "none", None)
    boxes = [subject_box(trs, ids, t) if t is not None else None for t in near]
    # where the subject's head is across the picture, frame by frame: its face; on a
    # frame where the face was not found, the face of the nearest frame (within 1 s)
    # rather than the middle of the box, which in a close shot is somewhere else
    face_x = {t: subject_x(trs[ids[0]].boxes[t]) for t in grid
              if kind == "one" and t in trs[ids[0]].boxes and has_face(trs[ids[0]].boxes[t])}

    def head_x(t: float | None, box: list[float]) -> float:
        if kind != "one":
            return (box[0] + box[2]) / 2
        if has_face(box):
            return subject_x(box)
        near_f = [u for u in face_x if t is not None and abs(u - t) <= LOST_S + 1e-6]
        return face_x[min(near_f, key=lambda u: abs(u - t))] if near_f else (box[0] + box[2]) / 2
    # the wanted centre per key: the subject's, held while it is missing, back to
    # the centre after LOST_S
    want_x, want_y, last, miss, lost = [], [], None, 0.0, []
    last_t = None
    for t_near, box in zip(near, boxes):
        if box is not None:
            last, miss, last_t = box, 0.0, t_near
        else:
            miss += STEP
        use = last if (last is not None and miss <= LOST_S) else None
        lost.append(use is None)
        if use is None:
            want_x.append(0.5)
            want_y.append(0.5)
            continue
        want_x.append(head_x(last_t, use))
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
    # AFE: a person who fills the standard crop (a close shot from a camera in front of
    # the stage) crosses it in a moment; the crop may follow CLOSE_FOLLOW times faster
    # (the dead zone still keeps it from jittering)
    fast = 1.0
    if kind == "one" and ids and trs[ids[0]].width >= CLOSE_WIDTH * crop_size(1.0, width, height)[0]:
        fast = CLOSE_FOLLOW
    xs = _limited(want_x, sx, cfg["dead_zone"], fast * cfg["max_speed"], fast * cfg["max_accel"],
                  lo_x, hi_x, lost)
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
        ms = members(trs, ids, t)
        if kind == "one" and not has_face(box):
            ms = [_bridged(trs[ids[0]], t) or box]
        if all(_whole(m, x, y, w, h, aspect, angle not in ("wide", "aerial", "crowd"))
               for m in ms):
            whole += 1
        if abs(head_x(t, box) - x) <= cfg["centre_band"] / 2 * w:
            centred += 1
    vis = whole / len(frames) if frames else None
    return Framing(keys, w, h, vis, kind, centred / det if det else None)


CLOSE_FOLLOW = 2.0  # AFE: speed and acceleration of the crop on a close subject ...
CLOSE_WIDTH = 0.8   # ... one whose box is at least this share of the standard crop wide
FACE_GAP = 0.6  # AF: s; a face missed between two found this close on both sides


def _bridged(tr: Track, t: float) -> list[float] | None:
    """AF: on a frame where the detector missed the face of a person whose face it
    found within FACE_GAP before and after (a turn of the head under flashing
    lights, at 4 detections a second), the nearer of those face boxes: the head is
    taken to be there. A face lost for longer is not bridged (only hair, a shirt or
    a back may be seen then: the people's rule)."""
    before = [u for u, bx in tr.boxes.items() if t - FACE_GAP - 1e-6 <= u < t and has_face(bx)]
    after = [u for u, bx in tr.boxes.items() if t < u <= t + FACE_GAP + 1e-6 and has_face(bx)]
    if not before or not after:
        return None
    u = min(max(before), min(after), key=lambda v: abs(v - t))
    return tr.boxes[u]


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


BIG = 0.6  # a person box at least this high (of the frame) is a close shot: it needs a face


def _whole(box: list[float], cx: float, cy: float, w: float, h: float, aspect: float,
           need_face: bool = True) -> bool:
    """The subject is whole in the crop, its head with its hair and some room
    above. With a face: the head (face, hair, a tenth more on each side) inside
    the crop. Without one: a small person (a wide shot) whose body fits across
    the crop counts; a large one does not (only hair, a shirt or a back shows:
    the people's rule, block A9)."""
    x0, x1 = cx - w / 2, cx + w / 2
    y0 = cy - h / 2
    tol = 0.02 * w
    if has_face(box):
        hx0, hy0, hx1, _ = head(box, aspect)
        return hx0 >= x0 - tol and hx1 <= x1 + tol and hy0 >= y0 - 0.01 * h
    if box[3] - box[1] >= BIG and need_face:
        return False  # a close shot without a face: hair, a shirt, a back
    # a wide shot (A9T): a whole small person, even with the head bowed over the guitar
    return box[0] >= x0 - tol and box[2] <= x1 + tol and box[1] >= y0 - 0.02 * h


def holdable(box: list[float], w: float, h: float, aspect: float) -> bool:
    """The 9:16 window of this size can hold the subject whole somewhere (its
    head fits across it, and a large person shows a face)."""
    if has_face(box):
        hx0, hy0, hx1, hy1 = head(box, aspect)
        # the head fits across the window, and the source itself shows its top (a
        # forehead or hair cut by the frame cannot be mended by a crop)
        return hx1 - hx0 <= w * 0.96 and hy1 - hy0 <= h and hy0 >= -0.01 and box[8] <= 1.02
    return box[3] - box[1] < BIG and box[2] - box[0] <= w * 1.03


def open_mouth(box: list[float]) -> float | None:
    return box[10] if has_face(box) and box[10] >= 0 else None


def performing(tr: "Track", times: list[float]) -> float | None:
    """How much the person sings over `times` (the frames while a voice is heard):
    the mean mouth opening of his face (mouth_open), None under 3 measured frames."""
    vals = [open_mouth(tr.boxes[t]) for t in times if t in tr.boxes]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if len(vals) >= 3 else None


def _vis_any(people, obs, w, h, aspect, cx: float = 0.5) -> float | None:
    """Without a chosen subject (crowd, aerial): someone whole in the crop at cx.
    None when nobody is there at all (a detail of hands or an instrument)."""
    if not obs or not any(b[3] - b[1] >= MIN_H for t in obs for b in people.get(t, [])):
        return None
    ok = sum(1 for t in obs if any(_whole(b, cx, 0.5, w, h, aspect) for b in people.get(t, [])))
    return ok / len(obs)


def crowd_x(people, obs, w: float) -> float:
    """AFE: where a crop without one subject (a crowd, the view from above) stands:
    over the most faces (else the most people) of the cut, one place for the whole
    cut; the middle when nobody is found."""
    faces, bodies = [], []
    for t in obs or []:
        for b in people.get(t, []):
            if has_face(b):
                faces.append((b[5] + b[7]) / 2)
            elif b[3] - b[1] >= MIN_H:
                bodies.append((b[0] + b[2]) / 2)
    xs = faces or bodies
    if not xs:
        return 0.5
    # the crop position holding the most of them (a sliding window of the crop's width)
    xs.sort()
    best, j = (0, 0.5), 0
    for i, x in enumerate(xs):
        while xs[i] - xs[j] > w * 0.9:
            j += 1
        if i - j + 1 > best[0]:
            best = (i - j + 1, (xs[i] + xs[j]) / 2)
    return round(min(max(best[1], w / 2), 1 - w / 2), 4)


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
                subject_cx: float | None = None, shift: float = 0.0,
                vocal: list[float] | None = None) -> Framing:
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
    f = frame_cut(people, pa, pb, angle, zoom, width, height, cfg, ids=ids, trs=trs if ids else None,
                  vocal=[t + shift for t in vocal] if vocal else None)
    if shift:
        f.keys = [(round(t - shift, 3), x, y) for t, x, y in f.keys]
    return f


def smoothstep(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def blend(f0: "Framing", f1: "Framing", a: float, b: float) -> list[tuple[float, float, float, float]]:
    """A9T, a slow move inside a held shot (push-in or pull-out): keys (t, cx, cy, w)
    every STEP over [a, b], from framing f0 to framing f1, eased in and out (the
    camera starts and stops gently). w changes with the move."""
    n = max(1, int(math.floor((b - a) / STEP + 1e-9)))
    times = [round(a + k * STEP, 3) for k in range(n)] + [round(b, 3)]
    out = []
    for t in times:
        e = smoothstep((t - a) / max(b - a, 1e-6))
        x0, y0 = at(f0.keys, t)
        x1, y1 = at(f1.keys, t)
        w = (1 - e) * f0.w + e * f1.w
        h = (1 - e) * f0.h + e * f1.h
        x = min(max((1 - e) * x0 + e * x1, w / 2), 1 - w / 2)
        y = min(max((1 - e) * y0 + e * y1, h / 2), 1 - h / 2)
        out.append((t, round(x, 4), round(y, 4), round(w, 4)))
    return out
