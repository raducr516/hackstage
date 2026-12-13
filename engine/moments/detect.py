"""Moments: triggering, windows and states (card A6, steps 1-2). Pure logic on
a `Snapshot` of the evening's signals on the show clock, so it runs the same
in the live process, the measuring tool and the tests.

Trigger. A candidate appears when the potential curve (A5) stays at HIGH or
above for at least HOLD_S, counting the curve without its flash part: flashes
and strobes never push a stretch over the threshold, so they never make a
moment (plan 6.6); they still count in the moment's strength. Or when a
person presses "Asta!" (a marker).

Window. It starts 6-12 s before the peak, on a shot boundary if there is one
in that range (the one nearest 8 s before the peak), else on a bar start, else
8 s before; it ends 1 s after the curve falls under LOW after the peak (the hall has
calmed), at most 25 s after it. Then the profile's lengths apply: the end moves out to the minimum
length, the start moves in (not under 6 s before the peak) and then the end
moves in to keep the maximum. At the edges of the recording the window is
shortened. Candidates whose windows overlap are merged.

No audience (block A8U). The application is universal: one camera or many,
and nobody may be assumed to film or hear an audience. The evening has a
measurable audience (`Snapshot.audience`) once the preset says so
(`"audience": true`), a shot was labelled `crowd`, or the hall index (AST
cheering) stayed at AUDIENCE_CHEER or more for AUDIENCE_S seconds; until then
nothing waits for a reaction: at the end of its window a moment is `ready`
with a score of at least `edit_min_score`, else `dropped`, and the score gives
the reaction's 15 points to the other four parts (score.py).

States. `detected` while the window is still open; at its end the local score
decides: under the profile's `edit_min_score` -> `pending` while the hall has not
reacted (the score has no reaction in it yet), which becomes `ready` when the
reaction comes inside its window; a minute after the peak without a reaction it
is judged on the music alone, as without an audience (block A9: nothing may
depend on the audience), and becomes `ready` or `dropped` (never `expired`); with
the reaction, a score under the profile's `edit_min_score` -> `dropped`,
otherwise `ready`. `edited` is set by the
edit (A7). A moment a person marked is never dropped or left pending: the
person is the reaction.

All durations are on the show clock (plan 6.5).
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field

import numpy as np

HIGH = 0.45            # starting values; tuned on what exists (STATE-A.md)
LOW = 0.25
HOLD_S = 1.5
PRE_MIN_S, PRE_AIM_S, PRE_MAX_S = 6.0, 8.0, 12.0
POST_MAX_S = 25.0
CALM_TAIL_S = 1.0      # the window ends this long after the curve fell under LOW
PENDING_EXPIRE_S = 60.0
MARKER_LAG_S = 1.5     # a person presses a moment after it happened
MARKER_POST_S = 8.0
MERGE_GAP_S = 2.0
REACTION_DEV = 2.5     # the hall's reaction: at least this many deviations (A5's CROWD_DEV)
REACTION_FIXED = 0.30  # ... or this much cheering while the usual level is unknown (A5)
CAUSE_LEVEL_DEV = 2.5
AUDIENCE_CHEER = 0.15  # A8U: the evening has a measurable audience once the hall index ...
AUDIENCE_S = 3         # ... stayed this high for this many seconds (or a crowd shot, or the preset)
DT = 0.5               # the curve's step (A5)

LIVE = ("detected", "pending", "ready")

TALK_MUSIC_MAX = 0.2    # A14: AST `music` at most this: no music (as engine/edit read_talk)
TALK_SPEECH_MIN = 0.5   # ... and `speech` at least this somewhere in the run: talk
TALK_PEAK_GAP_S = 2.0   # the talk must end this long before the peak to be cut off


def talk_spans(snap: "Snapshot") -> list[tuple[float, float]]:
    """A14: stretches of the reference without music in which someone speaks, on
    the show clock. The 1 s values describe the 5 s before them: a run of values
    without music from T1 to T2 covers [T1 - 5, T2]; the music comes in after T2."""
    mu, sp = snap.sec.get("music"), snap.sec.get("speech")
    if mu is None or sp is None or not len(mu):
        return []
    out, run = [], []
    n = min(len(mu), len(sp))
    for i in range(n + 1):
        quiet = i < n and float(mu[i]) <= TALK_MUSIC_MAX
        if quiet:
            run.append(i)
            continue
        if run and i < n and any(float(sp[j]) >= TALK_SPEECH_MIN for j in run):
            out.append((snap.sec_t0 + run[0] - 5.0, snap.sec_t0 + run[-1]))
        run = []
    return out


LAST_RESORT_MIN_S = 12.0  # AC: the clip of last resort: at least this long when the footage allows
LAST_RESORT_MAX_S = 20.0  # ... and at most this long


@dataclass
class Snapshot:
    """The evening on the show clock, as far as the analysis got."""
    now_t: float
    pot_t0: float = 0.0
    pot: np.ndarray = field(default_factory=lambda: np.zeros(0))
    flash: np.ndarray = field(default_factory=lambda: np.zeros(0))  # per curve slot, max of sources
    sec_t0: float = 0.0                       # 1 s series of the reference (value at t: the 5 s before)
    sec: dict[str, np.ndarray] = field(default_factory=dict)  # crowd_dev, level_dev, cheer, music, speech, level_1s
    drops: list[float] = field(default_factory=list)
    shots: list[tuple[float, float, str]] = field(default_factory=list)  # (start, end, angle)
    downbeats: np.ndarray = field(default_factory=lambda: np.zeros(0))
    archive: tuple[float, float] | None = None  # show-time span the archive covers
    # continuous archive coverage on the show clock (review A6, no. 2): the
    # union of the picture sources, and the sound of the reference alone
    picture: list[tuple[float, float]] | None = None
    sound: list[tuple[float, float]] | None = None
    baseline: bool = True                     # the hall's usual level is known
    audience: bool = True                     # A8U: the evening has a measurable audience
    # review A8U, no. 3: the show time from which it has one (None: `audience` holds for
    # the whole evening). A moment is judged on the audience known at its own end, so a
    # crowd shot at 120 s analysed in a late batch does not make a moment that ended at
    # 70 s wait for a hall that was not measurable then.
    audience_since: float | None = None
    markers: list[tuple[int, float]] = field(default_factory=list)  # new (id, t)
    ended: bool = False                       # the evening's analysis is over
    cfg: dict = field(default_factory=dict)   # config/potential.json

    def audience_at(self, t: float) -> bool:
        """The evening had a measurable audience at show time t."""
        if not self.audience:
            return False
        return self.audience_since is None or self.audience_since <= t + 1e-9

    @property
    def data_end(self) -> float:
        return self.pot_t0 + len(self.pot) * DT

    def pot_at(self, t: float) -> float:
        i = int(math.floor((t - self.pot_t0) / DT + 1e-9))
        return float(self.pot[i]) if 0 <= i < len(self.pot) else 0.0

    def sec_window(self, name: str, a: float, b: float) -> np.ndarray:
        x = self.sec.get(name)
        if x is None or not len(x):
            return np.zeros(0)
        i0 = max(0, int(math.ceil(a - self.sec_t0)))
        i1 = min(len(x), int(math.floor(b - self.sec_t0)) + 1)
        return np.asarray(x[i0:i1], float) if i1 > i0 else np.zeros(0)

    def no_flash(self) -> np.ndarray:
        """The curve without its flash part (same config as A5's `combine`)."""
        cfg = self.cfg or {}
        scale = cfg.get("scale", 4.0)
        w = cfg.get("weights", {}).get("flash", 0.0) * cfg.get("flash_scale", 1.0)
        p = np.clip(self.pot, 0.0, 0.9999)
        s = -scale * np.log1p(-p)
        f = self.flash[:len(p)] if len(self.flash) >= len(p) else np.r_[self.flash, np.zeros(len(p) - len(self.flash))]
        return 1.0 - np.exp(-np.maximum(0.0, s - w * f) / scale)


@dataclass
class Moment:
    """A candidate as the detector keeps it; `to_contract` turns it into the
    contract's Moment."""
    id: str
    origin: str
    trigger_t: float
    start_t: float
    peak_t: float
    end_t: float
    peak_pot: float = 0.0
    status: str = "detected"
    episode_t: float = 0.0          # where the curve rose over LOW before the (first) trigger
    cover_start: float | None = None  # a merged moment keeps the start of what it joined
    markers: list[int] = field(default_factory=list)
    score: dict = field(default_factory=dict)
    confidence: float = 0.0
    kind: str = ""
    subject: str = ""
    reason: str = ""
    top_text: str = ""
    post_text: str = ""
    safety_flags: list[str] = field(default_factory=list)
    created_at: str = ""
    cause: dict = field(default_factory=dict)
    score_max: dict = field(default_factory=dict)   # A8U: the maximum of every part
    hall_measured: bool | None = None

    @property
    def total(self) -> float:
        return round(sum(self.score.values()), 2) if self.score else 0.0


class Detector:
    def __init__(self, rules: dict, scorer=None, clock_iso=None):
        """`rules`: the profile's rules (min_len_s, max_len_s, edit_min_score...);
        `scorer(moment, snap, rules)` fills score, confidence, kind and texts."""
        self.rules = rules
        self.scorer = scorer
        self.clock_iso = clock_iso or (lambda: "")
        self.moments: list[Moment] = []
        self.scan_i = 0               # next curve slot to look at for triggers
        self.run_n = 0                # consecutive slots over HIGH (with a cause)
        self.in_episode = False       # a trigger fired and the curve has not fallen under LOW
        self.episode_start: float | None = None
        self.n = 0
        self.triggers: list[tuple[float, str]] = []  # (show time, moment id): for the Redactor
        self.resorted = False         # A12: the clip of last resort was cut

    # ------------------------------------------------------------ restart (review a13, nr. 1)
    def state(self, pot_t0: float = 0.0) -> dict:
        """What a restarted brain needs beside the moment rows: the id counter, the
        scan position (show time, so a curve read again from its chunks maps back),
        the open episode and every moment's own fields that the rows do not carry."""
        return {"n": self.n, "scan_t": round(pot_t0 + self.scan_i * DT, 3), "run_n": self.run_n,
                "in_episode": self.in_episode, "episode_start": self.episode_start,
                "resorted": self.resorted,
                "extra": {m.id: {"trigger_t": m.trigger_t, "episode_t": m.episode_t,
                                 "cover_start": m.cover_start, "markers": list(m.markers),
                                 "peak_pot": m.peak_pot} for m in self.moments}}

    def restore(self, rows: list[dict], state: dict | None) -> None:
        """Review a13, nr. 1: the moments stored by an earlier run of the brain come
        back (their ids, states and windows), the id counter never goes under the
        highest id stored, and the scan goes on where it stopped (without a stored
        position: after the last stored moment's end), so no moment is detected
        twice and no new one takes an old id."""
        state = state or {}
        extra = state.get("extra") or {}
        nums = []
        for d in rows:
            tail = str(d.get("id", "")).rsplit("-", 1)[-1]
            if tail.isdigit():
                nums.append(int(tail))
            x = extra.get(d["id"], {})
            kind = d.get("kind", "")
            m = Moment(id=d["id"], origin=d.get("origin", "local"),
                       trigger_t=float(x.get("trigger_t", d["peak_t"])),
                       start_t=float(d["start_t"]), peak_t=float(d["peak_t"]), end_t=float(d["end_t"]),
                       peak_pot=float(x.get("peak_pot", 0.0)), status=d.get("status", "detected"),
                       episode_t=float(x.get("episode_t", d["start_t"])),
                       cover_start=x.get("cover_start"), markers=list(x.get("markers") or []),
                       score=dict(d.get("score") or {}), confidence=float(d.get("confidence", 0.0)),
                       kind="" if kind in ("candidate",) else kind, subject=d.get("subject", ""),
                       reason=d.get("reason", ""), top_text=d.get("top_text", ""),
                       post_text=d.get("post_text", ""), safety_flags=list(d.get("safety_flags") or []),
                       created_at=d.get("created_at", ""), score_max=dict(d.get("score_max") or {}),
                       hall_measured=d.get("hall_measured"))
            self.moments.append(m)
        self.n = max([self.n, int(state.get("n", 0)), *nums])
        self.resorted = bool(state.get("resorted", False))
        if state.get("scan_t") is not None:
            self._resume_t = float(state["scan_t"])
            self.run_n = int(state.get("run_n", 0))
            self.in_episode = bool(state.get("in_episode", False))
            self.episode_start = state.get("episode_start")
        elif self.moments:
            self._resume_t = max(m.end_t for m in self.moments)

    # ------------------------------------------------------------ helpers
    def _new_id(self) -> str:
        self.n += 1
        return f"moment-{self.n:04d}"

    def _start_for(self, peak: float, snap: Snapshot) -> float:
        lo, hi = peak - PRE_MAX_S, peak - PRE_MIN_S
        aim = peak - PRE_AIM_S
        cuts = [s for s, _, _ in snap.shots if lo <= s <= hi]
        if cuts:
            start = min(cuts, key=lambda s: abs(s - aim))
        else:
            bars = [float(b) for b in snap.downbeats if lo <= b <= hi]
            start = min(bars, key=lambda b: abs(b - aim)) if bars else aim
        if snap.archive is not None:
            start = max(start, snap.archive[0])
        return max(0.0, start)

    def _after_talk(self, m: Moment, snap: Snapshot) -> None:
        """A14 (the slate at the start of a recording): a window never opens on talk
        without music (a slate call, talk before the song). When its start lies in such
        a stretch that ends at least TALK_PEAK_GAP_S before the peak, the start moves to
        where the music comes in. Talk that reaches the peak (a moment of speech) stays."""
        for a, b in talk_spans(snap):
            if a <= m.start_t + 1.0 and b > m.start_t + 1e-6 and b <= m.peak_t - TALK_PEAK_GAP_S:
                m.start_t = b
                if m.cover_start is not None and m.cover_start < b:
                    m.cover_start = b

    def _live_overlapping(self, a: float, b: float) -> Moment | None:
        for m in self.moments:
            if m.status in LIVE and a <= m.end_t + MERGE_GAP_S and b >= m.start_t - MERGE_GAP_S:
                return m
        return None

    # ------------------------------------------------------------ one pass
    def update(self, snap: Snapshot) -> list[Moment]:
        changed: dict[str, Moment] = {}
        self._scan(snap, changed)
        for mid, t in snap.markers:
            self._marker(mid, t, snap, changed)
        for m in self.moments:
            if m.status == "detected":
                self._grow(m, snap, changed)
            elif m.status == "pending":
                self._wait_reaction(m, snap, changed)
        self._merge(changed, snap)
        return list(changed.values())

    def last_resort(self, snap: Snapshot) -> Moment | None:
        """A12: an evening whose sources have all ended without a single moment that
        became a clip (none ready, none edited, none still open) gets one: the window
        of the profile's target length where the curve is strongest, inside the
        archive that has both picture and sound. Once per evening; never while
        sources run. The moment is `ready` whatever its score; `reason` says why."""
        if not snap.ended or self.resorted or not len(snap.pot):
            return None
        if any(m.status in LIVE or m.status == "edited" for m in self.moments):
            return None
        m = self._window(snap)
        if m is not None:
            m.reason = ("Clip de rezervă: seara s-a terminat fără nicio fază, așa că s-a tăiat "
                        "fereastra în care curba e cea mai puternică." + (f" {m.reason}" if m.reason else ""))
            self.resorted = True
        return m

    def another(self, snap: Snapshot, gap_s: float = 2.0) -> Moment | None:
        """AFE: a short evening with a long take gives more than one clip: the strongest
        window (at least as long as a clip of last resort) of the picture and sound that no
        moment of the evening covers (with `gap_s` around each). None when no such
        stretch is long enough, or while a moment is still open or waiting."""
        if not snap.ended or not len(snap.pot):
            return None
        if any(m.status in LIVE for m in self.moments):
            return None
        taken = [(m.start_t - gap_s, m.end_t + gap_s) for m in self.moments]
        for _ in range(4):
            m = self._window(snap, taken, whole_only=True)
            if m is None or not self._talk_only(m, snap):
                break
            self.moments.remove(m)  # talk without music is not a clip (A14): another stretch
            self.n -= 1
            taken.append((m.start_t, m.end_t))
            m = None
        if m is not None:
            m.reason = ("Încă un clip din aceeași seară scurtă, dintr-o porțiune pe care nicio "
                        "fază nu o acoperă: fereastra în care curba e cea mai puternică."
                        + (f" {m.reason}" if m.reason else ""))
        return m

    def _window(self, snap: Snapshot, taken: list | None = None, whole_only: bool = False
                ) -> Moment | None:
        lo, hi = self.rules.get("min_len_s", 15.0), self.rules.get("max_len_s", 35.0)
        want = min(max(self.rules.get("target_len_s", 25.0), lo), hi)
        # AC: the clip of last resort aims at 12-20 s (`last_resort_max_s`)
        want = min(want, float(self.rules.get("last_resort_max_s", LAST_RESORT_MAX_S)))
        whole = [snap.archive] if snap.archive is not None else [(snap.pot_t0, snap.data_end)]
        spans = []
        for a, b in snap.picture or whole:
            for c_, d in snap.sound or whole:
                x, y = max(a, c_, snap.pot_t0), min(b, d, snap.data_end)
                if y - x >= 1.0:
                    spans.append((x, y))
        usable = sorted((a, b) for a, b, ang in snap.shots if ang != "other")
        least = float(self.rules.get("last_resort_min_s", LAST_RESORT_MIN_S))

        def longest(ss):
            return max((y - x for x, y in ss), default=0.0)
        before = list(spans)
        if usable:  # never on a stretch the edit cannot use (a black frame, graphics)
            joined: list[list[float]] = []
            for a, b in usable:
                if joined and a <= joined[-1][1] + 1e-6:
                    joined[-1][1] = max(joined[-1][1], b)
                else:
                    joined.append([a, b])
            spans = [(max(x, a), min(y, b)) for x, y in spans for a, b in joined]
            spans = [(x, y) for x, y in spans if y - x >= 1.0]
            if longest(spans) < least <= longest(before):
                # AC: dark footage CLIP labels `other` almost throughout: nothing else
                # covers the evening, so the edit uses those shots (engine/edit `other_ok`)
                spans = before
        downs = np.asarray(snap.downbeats, float)
        if len(downs) >= 2 and downs[-1] - downs[0] >= lo:
            # the edit cuts on bars: the window stays where the downbeats are
            spans = [(max(x, float(downs[0])), min(y, float(downs[-1]))) for x, y in spans]
            spans = [(x, y) for x, y in spans if y - x >= 1.0]
        for ta, tb in taken or []:  # AFE: outside the moments already made
            spans = [piece for x, y in spans for piece in ((x, min(y, ta)), (max(x, tb), y))
                     if piece[1] - piece[0] >= 1.0]
        if whole_only:  # a whole clip of at least the length of a clip of last resort
            spans = [(x, y) for x, y in spans if y - x >= least - 1e-6]
        if not spans:
            return None
        best = None  # (slots, mean, start, length)
        for a, b in spans:
            length = min(want, b - a)
            n = max(1, int(round(length / DT)))
            i0 = int(math.ceil((a - snap.pot_t0) / DT - 1e-9))
            i1 = int(math.floor((b - snap.pot_t0) / DT + 1e-9))
            seg = np.asarray(snap.pot[max(0, i0):min(len(snap.pot), i1)], float)
            n = min(n, len(seg))  # a span cut between two curve slots
            if n < 2:
                continue
            sums = np.convolve(seg, np.ones(n), "valid")
            k = int(np.argmax(sums))  # the first of equal windows
            mean = float(sums[k]) / n
            # the longest window first (up to the target length), then the strongest
            if best is None or (n, mean) > (best[0], best[1] + 1e-12):
                best = (n, mean, snap.pot_t0 + (max(0, i0) + k) * DT, n * DT)
        if best is None:
            return None
        _, _, start, length = best
        end = start + length
        i = int(round((start - snap.pot_t0) / DT))
        win = np.asarray(snap.pot[i:i + int(round(length / DT))], float)
        peak = start + float(np.argmax(win)) * DT if len(win) else start
        m = Moment(id=self._new_id(), origin="local", trigger_t=peak, start_t=start, peak_t=peak,
                   end_t=end, episode_t=start, created_at=self.clock_iso())
        m.peak_pot = snap.pot_at(peak)
        if self.scorer is not None:
            self.scorer(m, snap, self.rules)
        m.status = "ready"
        self.moments.append(m)
        return m

    def _scan(self, snap: Snapshot, changed: dict) -> None:
        if not len(snap.pot):
            return
        resume = getattr(self, "_resume_t", None)
        if resume is not None:  # a restarted brain: the scan goes on where it stopped
            self.scan_i = max(self.scan_i, int(round((resume - snap.pot_t0) / DT)))
            self._resume_t = None
        nf = snap.no_flash()
        need = int(math.ceil(HOLD_S / DT - 1e-9))
        while self.scan_i < len(snap.pot):
            i = self.scan_i
            t = snap.pot_t0 + i * DT
            p = float(snap.pot[i])
            if p < LOW:
                self.in_episode, self.run_n, self.episode_start = False, 0, None
            else:
                if self.episode_start is None:
                    self.episode_start = t
                if p >= HIGH and nf[i] >= HIGH:
                    self.run_n += 1
                else:
                    self.run_n = 0
                if self.run_n >= need and not self.in_episode:
                    self.in_episode = True
                    self._trigger(t + DT, snap, changed)
            self.scan_i += 1

    def _trigger(self, t: float, snap: Snapshot, changed: dict) -> None:
        # every trigger gets its own window, from its own episode (review A6, no. 3);
        # an overlap with an earlier moment is merged afterwards, in `_merge`
        a = self.episode_start if self.episode_start is not None else t - HOLD_S
        m = Moment(id=self._new_id(), origin="local", trigger_t=t, start_t=a, peak_t=a,
                   end_t=t, episode_t=a, created_at=self.clock_iso())
        self.moments.append(m)
        self.triggers.append((t, m.id))
        self._grow(m, snap, changed, force=True)

    def _marker(self, marker_id: int, t: float, snap: Snapshot, changed: dict) -> None:
        m = self._live_overlapping(t, t)
        if m is not None:
            m.origin = "marker"
            m.markers.append(marker_id)
            if m.status == "pending":
                m.status = "detected"  # re-decided at its end, with the person as the reaction
            changed[m.id] = m
            self.triggers.append((t, m.id))
            return
        peak = max(0.0, t - MARKER_LAG_S)
        m = Moment(id=self._new_id(), origin="marker", trigger_t=t, start_t=peak, peak_t=peak,
                   end_t=t, episode_t=peak, markers=[marker_id], created_at=self.clock_iso())
        m.start_t = self._start_for(peak, snap)
        self.moments.append(m)
        self.triggers.append((t, m.id))
        self._grow(m, snap, changed, force=True)

    def _grow(self, m: Moment, snap: Snapshot, changed: dict, force: bool = False) -> None:
        """Peak and end of a moment whose window is still open; closes it when the
        end is known (or the evening is over)."""
        before = (m.start_t, m.peak_t, m.end_t, m.status)
        end_data = snap.data_end
        # the peak: the highest curve value from where the episode rose, while over LOW
        best_t, best_p = m.peak_t, snap.pot_at(m.peak_t)
        if m.origin != "marker" or best_p >= LOW:
            t = m.episode_t
            while t < end_data and t <= best_t + POST_MAX_S:
                p = snap.pot_at(t)
                if p < LOW and t > m.trigger_t:
                    break
                if p > best_p + 1e-9:
                    best_t, best_p = t, p
                t += DT
        m.peak_t, m.peak_pot = best_t, best_p
        if m.origin == "local" or m.start_t > m.peak_t - PRE_MIN_S + 1e-9:
            m.start_t = self._start_for(m.peak_t, snap)
        if m.cover_start is not None:
            m.start_t = min(m.start_t, m.cover_start)
        self._after_talk(m, snap)
        # the end: the curve under LOW after the peak and after the last trigger
        # (a merged moment ends after its last episode), at most POST_MAX_S after it
        last = max(m.peak_t, m.trigger_t if m.origin == "local" else m.peak_t)
        cap = last + POST_MAX_S
        end, t = None, last + DT
        while t < min(end_data, cap):
            if snap.pot_at(t) < LOW:
                end = min(t + CALM_TAIL_S, cap)  # after the hall calmed, not at it
                break
            t += DT
        if end is None and end_data >= cap:
            end = cap
        if m.origin == "marker":
            end = max(end or 0.0, m.peak_t + MARKER_POST_S)
        closed = end is not None
        end = end if closed else end_data
        lo, hi = self.rules.get("min_len_s", 15.0), self.rules.get("max_len_s", 35.0)
        if closed and end - m.start_t < lo:
            end = m.start_t + lo
        if end - m.start_t > hi:  # first the start comes in, not closer than 6 s to the peak
            m.start_t = min(max(m.start_t, end - hi), m.peak_t - PRE_MIN_S)
            end = min(end, m.start_t + hi)
        if snap.archive is not None and snap.ended:
            end = min(end, snap.archive[1])
        m.end_t = max(end, m.peak_t)
        if (closed and m.end_t <= end_data + 1e-9) or snap.ended:
            self._decide(m, snap)
        if force or before != (m.start_t, m.peak_t, m.end_t, m.status):
            changed[m.id] = m

    def _decide(self, m: Moment, snap: Snapshot) -> None:
        if self.scorer is not None:
            self.scorer(m, snap, self.rules)
        if m.origin == "marker":
            m.status = "ready"
        elif not snap.audience_at(m.end_t) and self._talk_only(m, snap):
            # (with an audience it waits for the hall, and is dropped at the expiry)
            m.status = "dropped"
            m.reason = ("Fără muzică în fereastră: doar vorbă (de exemplu clacheta sau vorba de "
                        "dinaintea piesei) și nicio reacție a sălii; nu se taie un clip din ea.")
        elif not snap.audience_at(m.end_t):  # A8U: no measurable audience, nothing to wait for
            m.status = "ready" if m.total >= self.rules.get("edit_min_score", 50.0) else "dropped"
        elif not m.cause.get("reaction"):
            m.status = "pending"  # the score has no reaction in it yet: judged when it comes
        elif m.total < self.rules.get("edit_min_score", 50.0):
            m.status = "dropped"
        else:
            m.status = "ready"

    @staticmethod
    def _talk_only(m: Moment, snap: Snapshot) -> bool:
        """A14: the window has values of the music series and none of them has music,
        someone speaks, and the hall did not react: talk alone (a slate's clap, talk
        before the song) is not an automatic clip. Without the series: unknown, False."""
        mu = snap.sec_window("music", m.start_t + 1.0, m.end_t)
        sp = snap.sec_window("speech", m.start_t + 1.0, m.end_t)
        if len(mu) < 3 or m.cause.get("reaction"):
            return False
        return float(np.max(mu)) <= TALK_MUSIC_MAX and len(sp) > 0 and float(np.max(sp)) >= TALK_SPEECH_MIN

    def _wait_reaction(self, m: Moment, snap: Snapshot, changed: dict) -> None:
        """The reaction counts inside the moment's own window (which a later
        trigger can widen by merging); a reaction long after it makes a moment
        of its own, and this one expires."""
        if self.scorer is not None:
            self.scorer(m, snap, self.rules)
        if m.cause.get("reaction"):
            m.status = "ready" if m.total >= self.rules.get("edit_min_score", 50.0) else "dropped"
            changed[m.id] = m
        elif snap.now_t - m.peak_t > PENDING_EXPIRE_S or snap.ended:
            # block A9 (the people's premise): nothing may depend on the audience. A
            # moment the hall ignored does not expire: it is judged on its own merits,
            # the music, as in an evening without an audience (the reaction's points
            # spread over the other parts), and becomes a clip if that score is enough.
            if self.scorer is not None:
                self.scorer(m, dataclasses.replace(snap, audience=False, audience_since=None),
                            self.rules)
                m.reason = f"{m.reason} Sala nu a reacționat în {PENDING_EXPIRE_S:.0f} s: faza e judecată pe muzică."
            m.status = "ready" if m.total >= self.rules.get("edit_min_score", 50.0) else "dropped"
            if m.status == "ready" and m.origin != "marker" and self._talk_only(m, snap):
                m.status = "dropped"  # A14: talk alone, and the hall did not react
            changed[m.id] = m

    def _merge(self, changed: dict, snap: Snapshot) -> None:
        """Two live moments whose windows overlap become one (the older id stays).
        The union covers both windows; its peak is the higher one; it grows from
        the first episode to after the last trigger, and its score and state are
        decided again on the union (review A6, no. 3)."""
        while True:
            live = sorted((m for m in self.moments if m.status in LIVE), key=lambda m: m.start_t)
            pair = next(((a, b) for a, b in zip(live, live[1:]) if b.start_t < a.end_t), None)
            if pair is None:
                return
            a, b = pair
            keep, gone = (a, b) if int(a.id.split("-")[-1]) < int(b.id.split("-")[-1]) else (b, a)
            top = a if a.peak_pot >= b.peak_pot else b
            still_open = "detected" in (a.status, b.status)
            keep.cover_start = min(a.start_t, b.start_t)
            keep.start_t, keep.end_t = keep.cover_start, max(a.end_t, b.end_t)
            keep.peak_t, keep.peak_pot = top.peak_t, top.peak_pot
            self._after_talk(keep, snap)
            keep.episode_t = min(a.episode_t, b.episode_t)
            keep.trigger_t = max(a.trigger_t, b.trigger_t)
            if "marker" in (a.origin, b.origin):
                keep.origin = "marker"
            keep.markers = sorted(set(keep.markers + gone.markers))
            gone.status = "dropped"
            gone.reason = f"Unită cu {keep.id}."
            if still_open:
                keep.status = "detected"  # it keeps growing, now over the union
            else:
                self._decide(keep, snap)
            changed[keep.id], changed[gone.id] = keep, gone
