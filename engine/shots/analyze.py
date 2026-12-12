"""Shots, angles and video signals of one source, fed frame batches as they
come (card A4). Times are the caller's clock; the live process feeds source
time and adds the source's current offset only when it writes.

Boundaries. CLIP embeds 2 frames per second. Sample i opens a new shot when
both it and sample i+1 are farther than CUT_THRESHOLD (cosine distance) from
the mean of the second before i, inside the current shot. A single sample
that jumps away and comes back (a strobe flash, a light hit) is one sample,
not two, so it never makes a boundary. The cut time is then placed between
the two 4-per-second frames with the largest colour-histogram change in the
half second before sample i. Shots are at least MIN_SHOT_S long.

Angle. The mean embedding of the shot against text descriptions of each class
(wide, closeup, crowd, aerial, other); confidence is the gap between the top
two softmax probabilities. A source with a declared angle is not classified:
each continuous stretch of capture is one shot with the declared angle.

Signals (4 per second, bottom band and avoid regions excluded): motion (mean
absolute difference between consecutive frames, divided by the median of the
shot the frame belongs to, so far), light (mean luma 0..1), flash (luma jump of
one frame over the mean of the previous second, ≥ 0) and warm (share of
saturated red-orange-yellow pixels: flames, torches).

A separate camera (block A8U, `continuous`): one continuous shot, no
boundary detection. CLIP looks at one frame every LABEL_EVERY_S seconds and
labels the last two looks together; the shot changes only when two labels in
a row differ from its angle and it is at least LABEL_MIN_SHOT_S long, or when
the run of one same new label has itself lasted LABEL_MIN_SHOT_S (A12; a zoom
or a mobile camera that turns). That is a quarter of the CLIP work of a
broadcast, whose cuts must be found twice a second.

Review A4, no. 4: CLIP decides a boundary only when the sample after it has
come, so the raw differences wait in a buffer until the boundaries up to them
are known. Only then is each frame normalised against its own shot (the first
frame of a shot compares two shots: it is 1 and does not count in the median)
and only then are motion lines written. A moving crowd after a still shot no
longer borrows the still shot's median. The signals come out about one CLIP
sample (0.5 s) later than the frames.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from engine.shots.frames import FPS

EMBED_EVERY = 2           # 4 fps / 2 = CLIP at 2 per second
CUT_THRESHOLD = 0.15      # cosine distance; starting value tuned on the stand-in probe (STATE-A.md)
MIN_SHOT_S = 1.5
BOTTOM_BAND = 0.12        # share of the image height excluded at the bottom
GAP_S = 0.6               # a hole in the frames longer than this splits a declared shot
LOGIT_SCALE = 100.0

# journal (card A4, step 6)
JOURNAL_EVERY_S = 2.0
MOTION_JUMP = 2.5         # motion / shot median
MOTION_CALM = 1.5
FLASH_JUMP = 0.15         # luma jump in one frame
ANNOUNCE_SAMPLES = 3      # a new shot's angle goes in the journal after 1.5 s
LABEL_EVERY_S = 2.0       # A8U: a separate camera is labelled every 2 s ...
LABEL_MIN_SHOT_S = 6.0    # ... and its label changes only after this long

ANGLE_NAMES = {"wide": "larg", "medium": "mediu", "closeup": "prim-plan", "crowd": "public",
               "aerial": "aerian", "other": "altceva", "broadcast": "transmisie",
               "unknown": "necunoscut"}

ANGLE_PROMPTS: dict[str, list[str]] = {
    "wide": [
        "a wide shot of a stage with the whole band performing",
        "a wide shot of several musicians on stage, full bodies visible",
        "a wide establishing shot of a live concert stage",
        "a long shot of two musicians playing guitars in a room",
    ],
    "closeup": [
        "a close-up of a singer's face at a microphone",
        "a close-up of hands playing a guitar",
        "a close-up shot of one musician",
        "a medium close-up of a single guitarist playing",
    ],
    "crowd": [
        "the audience at a concert seen from the stage",
        "a crowd of fans cheering with raised hands at a concert",
        "a big crowd of people at a music festival",
    ],
    "aerial": [
        "an aerial drone shot over a festival crowd and stage",
        "a high bird's-eye view of a huge open-air concert",
        "a crane shot from high above a stage",
    ],
    "other": [
        "a black screen",
        "a graphic with text and a logo on a plain background",
        "an end card with social media buttons and text",
        "a blurry out-of-focus image",
    ],
}
CLASSES = list(ANGLE_PROMPTS)


def class_embeddings(encoder) -> np.ndarray:
    """(len(CLASSES), D): the mean of each class's descriptions, unit length."""
    rows = []
    for name in CLASSES:
        e = encoder.texts(ANGLE_PROMPTS[name]).mean(0)
        rows.append(e / np.linalg.norm(e))
    return np.stack(rows)


def classify(mean_emb: np.ndarray, classes: np.ndarray) -> tuple[str, float]:
    v = mean_emb / (np.linalg.norm(mean_emb) or 1.0)
    logits = LOGIT_SCALE * classes @ v
    p = np.exp(logits - logits.max())
    p /= p.sum()
    order = np.argsort(-p)
    return CLASSES[order[0]], float(p[order[0]] - p[order[1]])


def mask_frames(frames: np.ndarray, regions=()) -> np.ndarray:
    """Avoid regions painted mid-grey, then the bottom band cut off."""
    f = frames
    h, w = f.shape[1:3]
    if regions:
        f = f.copy()
        for r in regions:
            x0, y0 = int(r.x * w), int(r.y * h)
            x1, y1 = int((r.x + r.w) * w + 0.999), int((r.y + r.h) * h + 0.999)
            f[:, y0:y1, x0:x1] = 128
    return f[:, : int(round(h * (1 - BOTTOM_BAND)))]


def _hist(small: np.ndarray) -> np.ndarray:
    q = (small // 32).astype(np.int32)  # 8 levels per channel
    idx = q[..., 0] * 64 + q[..., 1] * 8 + q[..., 2]
    h = np.bincount(idx.ravel(), minlength=512).astype(np.float32)
    return h / h.sum()


def _warm(small: np.ndarray) -> float:
    x = small.astype(np.float32) / 255
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    mx, mn = x.max(-1), x.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-6)
    return float(np.mean((r >= g) & (g >= b) & (sat > 0.55) & (mx > 0.55) & (g > 0.25 * r)))


@dataclass
class Shot:
    start: float
    end: float
    angle: str = "unknown"
    confidence: float = 0.0
    closed: bool = False
    n: int = 0                      # number of CLIP samples
    emb_sum: np.ndarray | None = None
    thumbs: list = field(default_factory=list)  # (t, frame) about one per second
    thumb: np.ndarray | None = None  # chosen at close (or for the open shot on request)
    announced: bool = False         # its "new angle" journal line is decided

    def pick_thumb(self) -> np.ndarray | None:
        if not self.thumbs:
            return None
        mid = (self.start + self.end) / 2
        return min(self.thumbs, key=lambda x: abs(x[0] - mid))[1]


@dataclass
class Update:
    closed: list[Shot] = field(default_factory=list)
    open: Shot | None = None
    t: np.ndarray = field(default_factory=lambda: np.zeros(0))
    motion: np.ndarray = field(default_factory=lambda: np.zeros(0))
    light: np.ndarray = field(default_factory=lambda: np.zeros(0))
    flash: np.ndarray = field(default_factory=lambda: np.zeros(0))
    warm: np.ndarray = field(default_factory=lambda: np.zeros(0))
    journal: list[dict] = field(default_factory=list)  # {t, text, values, confidence, angle?}


class ShotAnalyzer:
    def __init__(self, embed=None, classes: np.ndarray | None = None,
                 declared_angle: str | None = None, regions=(),
                 threshold: float = CUT_THRESHOLD, min_shot_s: float = MIN_SHOT_S,
                 continuous: bool = False):
        """`embed(frames) -> (N, D) unit vectors` and `classes` are needed only
        when the angle is not declared. `continuous`: a separate camera (A8U)."""
        self.embed, self.classes = embed, classes
        self.declared = declared_angle
        self.continuous = continuous and declared_angle is None
        self.c_recent: list[np.ndarray] = []    # the last two looks of a separate camera
        self.c_diff: list[tuple[float, np.ndarray]] = []  # looks that disagree with the shot
        self.c_label: str | None = None  # ... all with this same replacement label
        self.regions = list(regions)
        self.threshold, self.min_shot_s = threshold, min_shot_s
        self.k = 0                      # frames seen
        self.samples_t: list[float] = []
        self.samples_e: list[np.ndarray] = []
        self.samples_spike: list[bool] = []
        self.checked = 0                # samples whose boundary test is done
        self.shot: Shot | None = None
        self.shot_i0 = 0                # first sample of the current shot
        self.frame_t: list[float] = []  # recent 4 fps frames (times, histograms)
        self.frame_h: list[np.ndarray] = []
        self.prev_small: np.ndarray | None = None
        self.prev_t: float | None = None
        self.light_hist: list[float] = []
        # review A4, no. 4: frames wait here until the boundaries up to them are known
        self.pending: list[tuple] = []  # (t, raw, light, flash, warm, starts_run)
        self.cut_times: list[float] = []
        self.resolved_t = -np.inf       # boundaries are decided up to this time
        self.norm_motion: list[float] = []  # raw differences of the current shot, flushed
        self.flushed_t: float | None = None
        self.last_angle: str | None = None
        self.last_journal: dict[str, float] = {}
        self.motion_state_calm = True
        self.prev_motion: float | None = None
        self._sample_frames: dict[float, np.ndarray] = {}

    # ------------------------------------------------------------ journal
    def _journal(self, up: Update, kind: str, t: float, text: str, values: dict,
                 confidence: float, angle: str | None = None) -> None:
        last = self.last_journal.get(kind)
        if last is not None and t - last < JOURNAL_EVERY_S:
            return
        self.last_journal[kind] = t
        up.journal.append({"t": round(float(t), 3), "text": text, "values": values,
                           "confidence": round(float(confidence), 3), "angle": angle,
                           "type": kind})

    def _close(self, up: Update, end: float) -> None:
        s = self.shot
        s.end = end
        s.closed = True
        if self.declared is None and s.n:
            s.angle, s.confidence = classify(s.emb_sum / s.n, self.classes)
        s.thumb = s.pick_thumb()
        s.thumbs = []
        up.closed.append(s)
        if not s.announced:
            self._announce(up, s, s.angle, s.confidence)

    def _announce(self, up: Update, s: Shot, angle: str, confidence: float) -> None:
        """One `scene` line per shot whose angle differs from the previous shot's,
        as soon as the angle is known (after ANNOUNCE_SAMPLES samples, not at the
        shot's end, so the journal stays close to the present)."""
        s.announced = True
        if angle != self.last_angle:
            self._journal(up, "angle", s.start, f"Unghi nou: {ANGLE_NAMES.get(angle, angle)}.",
                          {"since_s": round(s.end - s.start, 2)}, confidence, angle)
        self.last_angle = angle

    def _new_shot(self, start: float) -> None:
        angle = self.declared or "unknown"
        self.shot = Shot(start=start, end=start, angle=angle,
                         confidence=1.0 if self.declared else 0.0)
        self.cut_times.append(start)

    # ------------------------------------------------------------ feeding
    def feed(self, times: np.ndarray, frames: np.ndarray) -> Update:
        up = Update()
        if len(times) == 0:
            return up
        f = mask_frames(frames, self.regions)
        small = f[:, ::4, ::4]
        n = len(times)
        sample_idx = []
        for j in range(n):
            t = float(times[j])
            gap = self.prev_t is not None and t - self.prev_t > GAP_S
            if self.shot is None:
                self._new_shot(t)
            elif gap and (self.declared is not None or self.continuous):
                self._close(up, self.prev_t + 1 / FPS)
                self._new_shot(t)
                self.c_recent, self.c_diff = [], []
            g = small[j].astype(np.float32).mean(-1)
            light = g.mean() / 255
            prev = self.light_hist[-FPS:]
            flash = max(0.0, light - float(np.mean(prev))) if prev else 0.0
            self.light_hist = (self.light_hist + [light])[-FPS:]
            starts_run = self.prev_small is None or gap
            raw = 0.0 if starts_run else float(np.abs(g - self.prev_small).mean() / 255)
            self.prev_small = g
            self.pending.append((t, raw, light, flash, _warm(small[j]), starts_run))
            self.frame_t.append(t)
            self.frame_h.append(_hist(small[j]))
            every = int(round(LABEL_EVERY_S * FPS)) if self.continuous else EMBED_EVERY
            if (self.k + j) % every == 0:
                sample_idx.append(j)
            self.prev_t = t
            self.shot.end = t + 1 / FPS
            if flash >= FLASH_JUMP:  # a flash does not depend on the shot: written now
                self._journal(up, "light", t, "Salt de lumină (fulger).",
                              {"flash": round(float(flash), 3)}, min(1.0, flash / 0.3))
        self.k += n
        keep = n + int(FPS * 3)  # the boundary tests below read this batch's frames
        self.frame_t, self.frame_h = self.frame_t[-keep:], self.frame_h[-keep:]
        if self.declared is not None:
            # thumbnails only; no CLIP; boundaries (capture holes) are known at once
            for j in sample_idx[::2]:
                self.shot.thumbs.append((float(times[j]), frames[j, ::2, ::2].copy()))
                self.shot.thumbs = self.shot.thumbs[-240:]
            self._flush(up, np.inf)
            up.open = self.shot
            return up
        if self.continuous:
            if sample_idx:
                for j, e in zip(sample_idx, self.embed(f[sample_idx])):
                    self._look(up, float(times[j]), e, frames[j, ::2, ::2].copy())
            self._flush(up, self.resolved_t)
            up.open = self.shot
            return up
        if sample_idx:
            emb = self.embed(f[sample_idx])
            for j, e in zip(sample_idx, emb):
                t = float(times[j])
                self.samples_t.append(t)
                self.samples_e.append(e)
                self.samples_spike.append(False)
                if (len(self.samples_t) - 1) % 2 == 0:  # a thumbnail candidate a second
                    self._sample_frames[t] = frames[j, ::2, ::2].copy()
            self._boundaries(up)
        self._flush(up, self.resolved_t)
        up.open = self.shot
        return up

    def _flush(self, up: Update, until: float) -> None:
        """Signals and motion lines of the buffered frames up to `until`, each
        frame's motion divided by the median of its own shot (review A4, no. 4)."""
        k = 0
        while k < len(self.pending) and self.pending[k][0] <= until + 1e-9:
            k += 1
        if not k:
            return
        done, self.pending = self.pending[:k], self.pending[k:]
        out = {"t": [], "motion": [], "light": [], "flash": [], "warm": []}
        for t, raw, light, flash, warm, starts_run in done:
            new_shot = any((self.flushed_t is None or c > self.flushed_t) and c <= t + 1e-9
                           for c in self.cut_times)
            if new_shot:
                self.norm_motion = []
                self.motion_state_calm, self.prev_motion = True, None
            if starts_run or new_shot:
                m = 1.0  # two shots (or a hole) apart: not motion inside the shot
                self.prev_motion = None
            else:
                self.norm_motion.append(raw)
                m = raw / max(float(np.median(self.norm_motion)), 1e-3)
                # a motion jump lasts: two frames in a row above MOTION_JUMP after calm
                pm = self.prev_motion
                if len(self.norm_motion) > 2 and pm is not None:
                    if m >= MOTION_JUMP and pm >= MOTION_JUMP and self.motion_state_calm:
                        self._journal(up, "motion", t - 1 / FPS, "Salt de mișcare în imagine.",
                                      {"motion": round(float(min(m, pm)), 2)},
                                      min(1.0, min(m, pm) / (2 * MOTION_JUMP)))
                        self.motion_state_calm = False
                    elif pm < MOTION_CALM and m < MOTION_CALM:
                        self.motion_state_calm = True
                self.prev_motion = m
            self.flushed_t = t
            for name, v in (("t", t), ("motion", m), ("light", light), ("flash", flash),
                            ("warm", warm)):
                out[name].append(v)
        self.cut_times = [c for c in self.cut_times if c > self.flushed_t]
        up.t, up.motion, up.light, up.flash, up.warm = (np.asarray(out[k], float) for k in
                                                         ("t", "motion", "light", "flash", "warm"))

    def _boundaries(self, up: Update) -> None:
        """Test every sample that now has its successor."""
        # the newest sample joins the current shot (its thumb and embedding) unless a
        # boundary below moves it into a new one
        while self.checked + 1 < len(self.samples_e):
            i = self.checked
            self.checked += 1
            if i == 0:
                self._add_sample(0)
                self.resolved_t = self.samples_t[0]
                continue
            # the reference: the last second of the shot, without samples that were
            # one-sample spikes themselves (a flash must not pull the mean away)
            ref_idx = [j for j in range(i - 1, max(self.shot_i0, i - 4 * EMBED_EVERY) - 1, -1)
                       if not self.samples_spike[j]][:EMBED_EVERY] or [i - 1]
            ref = np.mean([self.samples_e[j] for j in ref_idx], axis=0)
            ref = ref / (np.linalg.norm(ref) or 1.0)
            d_i = 1 - float(self.samples_e[i] @ ref)
            d_n = 1 - float(self.samples_e[i + 1] @ ref)
            t_cut = self._locate(self.samples_t[i - 1], self.samples_t[i])
            if d_i > self.threshold and d_n <= self.threshold:
                self.samples_spike[i] = True
            if (d_i > self.threshold and d_n > self.threshold
                    and t_cut - self.shot.start >= self.min_shot_s):
                self._close(up, t_cut)
                self._new_shot(t_cut)
                self.shot_i0 = i
                self.shot.end = self.prev_t + 1 / FPS
            self._add_sample(i)
            self.resolved_t = self.samples_t[i]  # no later cut can fall at or before it
            if (self.shot.n == ANNOUNCE_SAMPLES and not self.shot.announced
                    and self.classes is not None):
                self._announce(up, self.shot, *classify(self.shot.emb_sum / self.shot.n,
                                                        self.classes))
        # keep memory bounded: only what the tests above can still read
        drop = self.checked - 4 * EMBED_EVERY - 2
        if drop > 200:
            self.samples_e = self.samples_e[drop:]
            self.samples_t = self.samples_t[drop:]
            self.samples_spike = self.samples_spike[drop:]
            self.checked -= drop
            self.shot_i0 = max(0, self.shot_i0 - drop)

    def _look(self, up: Update, t: float, e: np.ndarray, frame: np.ndarray) -> None:
        """A8U: one look of a separate camera (see the module text)."""
        self.c_recent = (self.c_recent + [e])[-2:]
        mean = np.mean(self.c_recent, axis=0)
        label, conf = classify(mean / (np.linalg.norm(mean) or 1.0), self.classes)
        s = self.shot
        if not s.announced and s.n == 0:
            s.angle, s.confidence = label, conf
            self._announce(up, s, label, conf)
        if label != s.angle:
            if self.c_diff and label != self.c_label:
                # review A8U: a run of another replacement label starts; the looks of
                # the run before it stay in the shot, which is decided up to here
                self._keep_looks(s)
                self.resolved_t = t - 1e-6
            self.c_label = label
            self.c_diff.append((t, e))
            first = self.c_diff[0][0]
            # the run's real duration (each look stands for LABEL_EVERY_S): a camera
            # that turns four seconds into a shot changes once the new angle has lasted
            lasted = t - first + LABEL_EVERY_S
            if len(self.c_diff) >= 2 and (first - s.start >= LABEL_MIN_SHOT_S
                                          or lasted >= LABEL_MIN_SHOT_S):
                moved = self.c_diff
                self._close(up, first)
                self._new_shot(first)
                self.shot.end = self.prev_t + 1 / FPS
                self.shot.angle, self.shot.confidence = label, conf
                for _, x in moved:
                    self.shot.emb_sum = x.copy() if self.shot.emb_sum is None else self.shot.emb_sum + x
                    self.shot.n += 1
                self._announce(up, self.shot, label, conf)
                self.c_diff = []
                self.resolved_t = t
        else:
            self._keep_looks(s)  # a look that went astray belongs to the shot after all
            s.emb_sum = e.copy() if s.emb_sum is None else s.emb_sum + e
            s.n += 1
            self.resolved_t = t
        self.shot.thumbs = (self.shot.thumbs + [(t, frame)])[-120:]

    def _keep_looks(self, s: Shot) -> None:
        for _, x in self.c_diff:
            s.emb_sum = x.copy() if s.emb_sum is None else s.emb_sum + x
            s.n += 1
        self.c_diff = []

    def _add_sample(self, i: int) -> None:
        s = self.shot
        e = self.samples_e[i]
        s.emb_sum = e.copy() if s.emb_sum is None else s.emb_sum + e
        s.n += 1
        frame = self._sample_frames.pop(self.samples_t[i], None)
        if frame is not None:
            s.thumbs.append((self.samples_t[i], frame))
            s.thumbs = s.thumbs[-240:]

    def _locate(self, t_a: float, t_b: float) -> float:
        """The cut between two samples: the biggest histogram change among the
        4 fps frames in (t_a, t_b]."""
        best, where = -1.0, t_b - 0.5 / FPS
        h = self.frame_h
        for j in range(1, len(self.frame_t)):
            if t_a < self.frame_t[j] <= t_b + 1e-6:
                # a change that lasts (frame j+1 differs from j-1 too); a flash at j does not
                d = float(np.abs(h[j] - h[j - 1]).sum())
                if j + 1 < len(h):
                    d = min(d, float(np.abs(h[j + 1] - h[j - 1]).sum()))
                if d > best:
                    best, where = d, (self.frame_t[j - 1] + self.frame_t[j]) / 2
        return where

    def finish(self) -> Update:
        """End of the source: test what is left and close the last shot."""
        up = Update()
        if self.shot is None:
            return up
        while self.checked < len(self.samples_e):
            self._add_sample(self.checked)
            self.checked += 1
        for _, x in self.c_diff:
            self.shot.emb_sum = x.copy() if self.shot.emb_sum is None else self.shot.emb_sum + x
            self.shot.n += 1
        self.c_diff = []
        self._flush(up, np.inf)
        self._close(up, self.shot.end)
        self.shot = None
        return up
