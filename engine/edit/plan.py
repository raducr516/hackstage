"""The edit on the beats (card A7): from one moment, the list of cuts of its clip,
with the angle chosen at every beat and the reason of every choice.

Pure logic: `plan(EditInput) -> Edit`. The same input always gives the same edit
(no randomness, fixed candidate order, ties go to the first candidate).

1. Clip ends: the start is the downbeat at or before the moment's start (the
   cause stays in), the end the first downbeat at or after the moment's end
   (after the reaction), within the profile's longest length. At the edge of the
   recording the clip is simply shorter. Without rhythm the ends are the
   moment's own (A6 puts them on shot boundaries).
2. Slots of one beat, the tempo brought into 80-160 BPM (halved or doubled).
   Without rhythm, slots of one second whose ends snap to shot boundaries.
3. Candidates: every source with picture (a "track") at that moment and, if the
   profile allows, borrowed shots (crowd, wide, aerial; never a close-up) from at
   most 90 s away, each used once.
4. Dynamic programming over the slots; the cost adds the terms in
   `config/edit.json` (angle for the place in the moment, visibility and zoom,
   repeated angle, run length outside 2-8 beats, cut off the bar, borrowing, low
   sync or angle confidence). On an edited broadcast no cut of ours comes within
   0.5 s of a cut of the director's.
5. The reason of each cut is written in Romanian from the cost term that decided
   it against the best alternative.

Block A8U: nothing needs an audience. "After the peak, the audience" is a
preference only when a crowd shot is among the candidates of the clip; without
one the slots after the peak prefer the stage seen wide (`after_stage` in
config/edit.json). A reason names the hall only when the hall's reaction is in
the moment's score, and a single camera says that there was no other angle.
Review A7, no. 1: the clip keeps to the continuous stretch of the reference's
sound that holds the peak; a moment past the end of that sound is an EditError.
A separate camera (`continuous`) is one continuous shot: its angle label comes
from its shots, and the label changing is not a director's cut.

Times are on the show clock. Cut boundaries are rounded once to the millisecond
and shared by neighbouring cuts, so the cuts are contiguous with no gap and no
overlap; block A8 rounds the cumulative boundaries to output frames.
"""
from __future__ import annotations

import bisect
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from engine.core import contract as c
from engine.edit import reframe as rf

CONFIG = Path(__file__).resolve().parents[2] / "config" / "edit.json"
TOL = 0.05        # s: a time is "on" a beat or a downbeat within this (beat_this works on 20 ms)
SAME_CUT = 1 / 60  # s: one of our cuts this close to a director's cut is that same cut
EDITABLE = ("wide", "medium", "closeup", "crowd", "aerial")
BORROWABLE = ("crowd", "wide", "aerial")  # card A7, step 4: a close-up is never moved in time
DOMINANT_PAD = 1.5  # AFE: s around a slot when the people overrule its label
EDITED = ("broadcast", "unknown")  # sources cut by a director: the angle comes from each shot
INF = float("inf")

OTHER_CONF = 0.3  # AC: an `other` shot used as the picture of last resort: a low angle confidence
TIGHTER = {"wide": "medium", "medium": "closeup"}  # A9: the virtual camera's framing of an angle
WORD = {"wide": "planul larg", "medium": "planul mediu", "closeup": "prim-planul",
        "crowd": "publicul", "aerial": "vederea de sus"}
SHORT = {"wide": "plan larg", "medium": "plan mediu", "closeup": "prim-plan",
         "crowd": "cadru de public", "aerial": "vedere de sus"}
CAUSE = {"crowd_roar": "sala urlă", "drop": "cade basul", "surge": "urcă muzica",
         "entry": "intră ceva nou în muzică",
         "marker": "omul a apăsat „Asta!”", "speech": "se vorbește"}


class EditError(Exception):
    """No edit can be made (Romanian message)."""


# AJ: the costs of what replaces a cut the judge objected to (config/edit.json `redo` overrides)
REDO_DEFAULTS = {"face_camera": 0.3, "virtual": 0.6, "other": 3.0, "min_keep": 0.6, "min_s": 8.0}


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- input


@dataclass
class Shot:
    id: str
    source_id: str
    start_t: float
    end_t: float
    angle: str
    confidence: float = 1.0


@dataclass
class SourceInfo:
    id: str
    name: str
    angle: str                 # declared; broadcast/unknown = cut by a director
    offset_s: float = 0.0
    sync_state: str = "locked"
    sync_confidence: float = 99.0
    reference: bool = False
    has_video: bool = True
    width: int | None = 1280
    height: int | None = 720
    archive: list[tuple[float, float]] = field(default_factory=list)  # show clock spans
    continuous: bool = False   # A8U: a separate camera, one continuous shot (no director)
    avoid_regions: list = field(default_factory=list)  # A10 (backlog A9 nr. 4): promo band, logo
    fill: bool = False         # AFE: fill footage (no shared sound): only cutaways, added after the plan
    recorded_at: str | None = None  # AFE: the file's own recording time (ISO)

    @property
    def edited(self) -> bool:
        return self.angle in EDITED and not self.continuous

    def covers(self, a: float, b: float) -> bool:
        return any(s <= a + 1e-6 and e >= b - 1e-6 for s, e in self.archive)


@dataclass
class Rhythm:
    beats: list[float] = field(default_factory=list)       # show clock
    downbeats: list[float] = field(default_factory=list)
    tempo: float | None = None
    no_rhythm: list[tuple[float, float]] = field(default_factory=list)


@dataclass
class EditInput:
    moment: dict                # contract Moment (id, kind, start_t, peak_t, end_t, ...)
    profile_id: str
    rules: dict                 # profile rules (min_len_s, max_len_s, borrowed_shots, ...)
    sources: list[SourceInfo]
    shots: list[Shot]
    rhythm: Rhythm
    audio_source_id: str
    started_at: str | None = None  # the evening's start, for clock times in reasons
    edit_id: str = "edit-0001"
    # A9: people detected on each source's picture, {source id: {show time: boxes}}
    # (engine/signals/people.py); without them the crops stay centred and there is
    # no virtual camera
    people: dict[str, dict[float, list[list[float]]]] | None = None
    # A9: the stretches (show clock) in which a voice is heard (AST "singing" of the
    # reference); while it is, the person singing is preferred (the people's rule)
    vocal: list[tuple[float, float]] | None = None
    # A9, card step 6: cuts sent back by the trajectory (their subject was not whole
    # in the window): (candidate key, start, end); the plan pays `hidden` there
    sent_back: list[tuple[str, float, float]] | None = None
    # A9T: the reference's level (show time, dBFS every 0.1 s): a clip does not start
    # before the music
    level: list[tuple[float, float]] | None = None
    # A9T: what every camera shows, as Claude saw it (engine/edit/vision.py Table);
    # None: the local measure decides
    vision: object | None = None
    # AW: cuts the last word objected to, (source id, start, end): a redo may not
    # use the source's own picture there (another camera, a borrowed shot, or,
    # when nothing else exists, the wider framing of engine/edit/data.py)
    forbidden: list[tuple] | None = None  # (source id, start, end[, widest crop])
    # AC: stretches (show clock) of speech without music (a slate call, talk before
    # the music), from the reference's sound classes
    talk: list = field(default_factory=list)
    # AC: nothing else covers the window (one source with picture, or the evening's
    # clip of last resort): shots labelled `other` (dark footage CLIP cannot name) are used
    other_ok: bool = False
    # A11: what a person asked for in the chat (engine/chat/ops.py): `window` [a, b]
    # (the clip's ends, already on bar starts), `more_angles` / `less_angles`,
    # `more_sources` / `less_sources`, `focus` (a performer's letter in Claude's table
    # of the cameras), `open_on` (the letter the clip opens on), `max_shots`. Each is a
    # price in the same plan; the standing rules (bars, shot count, faces) still hold
    wish: dict | None = None


# ---------------------------------------------------------------- helpers


def mmss(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def clock_text(t: float, started_at: str | None) -> str:
    if started_at:
        try:
            return (datetime.fromisoformat(started_at) + timedelta(seconds=t)).strftime("%H:%M:%S")
        except ValueError:
            pass
    return mmss(t)


def _near(sorted_ts: list[float], t: float, gap: float) -> bool:
    """A time in `sorted_ts` within `gap` of t, but not the same instant."""
    i = bisect.bisect_left(sorted_ts, t - gap)
    while i < len(sorted_ts) and sorted_ts[i] < t + gap:
        if abs(sorted_ts[i] - t) > SAME_CUT:
            return True
        i += 1
    return False


def _between(ts: list[float], lo: float, hi: float) -> bool:
    """A time of `ts` strictly inside (lo, hi), not counting one at either end."""
    i = bisect.bisect_right(ts, lo + SAME_CUT)
    return i < len(ts) and ts[i] < hi - SAME_CUT


def _on_exact(ts: list[float], t: float) -> bool:
    i = bisect.bisect_left(ts, t - SAME_CUT)
    return i < len(ts) and ts[i] <= t + SAME_CUT


def _on(ts: list[float], t: float) -> bool:
    i = bisect.bisect_left(ts, t - TOL)
    return i < len(ts) and ts[i] <= t + TOL


@dataclass
class Cand:
    """A track (a source's own picture at clip time) or a borrowed shot."""
    key: str
    src: SourceInfo
    shot: Shot | None = None   # borrowed: the shot the picture comes from
    usable: float = 0.0        # borrowed: longest picture that keeps the margins
    distance: float = 0.0      # borrowed: seconds between its picture and the peak
    virtual: bool = False      # A9: a tighter framing of the source's own picture
    track: int | None = None   # A9: the person it frames (reframe.tracks of the clip)
    zoom: float = 1.0          # A9: over the standard 9:16 crop

    @property
    def borrowed(self) -> bool:
        return self.shot is not None


# ---------------------------------------------------------------- the plan


class Planner:
    def __init__(self, inp: EditInput, cfg: dict | None = None):
        self.inp, self.cfg = inp, cfg or load_config()
        calm = self.cfg.get("calm") or {}
        self.calm = calm if calm.get("enabled") else None  # A9T: calmer cuts
        self.tracks_of: dict[str, list[rf.Track]] = {}
        self.wide_subject: dict[str, int | None] = {}
        self.singers: dict[str, int | None] = {}
        self.window_ = (0.0, 0.0)
        self.m = inp.moment
        self.src = {s.id: s for s in inp.sources}
        self.shots_of: dict[str, list[Shot]] = {}
        for sh in sorted(inp.shots, key=lambda x: (x.source_id, x.start_t)):
            self.shots_of.setdefault(sh.source_id, []).append(sh)
        # the director's cuts: boundaries between consecutive shots of an edited source
        self.regie: dict[str, list[float]] = {
            sid: [sh.start_t for sh in shots[1:]] for sid, shots in self.shots_of.items()
            if sid in self.src and self.src[sid].edited}
        self.all_regie = sorted(t for ts in self.regie.values() for t in ts)

    # ------------------------------------------------------------ step 1
    def coverage(self) -> tuple[float, float]:
        """The stretch the clip may use: the continuous span of the reference's
        sound that holds the peak (review A7, no. 1: the sound runs under the
        whole clip, so a hole in it or its end bounds the clip), inside the
        picture of the evening."""
        audio = self.src.get(self.inp.audio_source_id)
        video = [s for s in self.inp.sources if s.has_video and s.archive]
        if audio is None or not audio.archive or not video:
            raise EditError("nu există arhivă cu sunet și imagine pentru această fază")
        peak = self.m["peak_t"]
        span = next(((a, b) for a, b in audio.archive if a - 1e-6 <= peak <= b + 1e-6), None)
        if span is None:
            raise EditError("sunetul serii nu acoperă vârful fazei (s-a terminat sau are un gol acolo)")
        lo = max(span[0], min(min(a for a, _ in s.archive) for s in video))
        hi = min(span[1], max(max(b for _, b in s.archive) for s in video))
        if hi - lo < 1.0 or not lo - 1e-6 <= peak <= hi + 1e-6:
            raise EditError("arhiva nu acoperă faza")
        return lo, hi

    def rhythmic(self, lo: float, hi: float) -> bool:
        r, a, b = self.inp.rhythm, self.m["start_t"], self.m["end_t"]
        if r.tempo is None:
            return False
        beats = [x for x in r.beats if a - 2 <= x <= b + 2]
        downs = [x for x in r.downbeats if lo - TOL <= x <= hi + TOL]
        quiet = sum(max(0.0, min(b, e) - max(a, s)) for s, e in r.no_rhythm)
        return len(beats) >= 8 and len(downs) >= 2 and quiet < 0.5 * (b - a)

    def bounds(self, lo: float, hi: float, rhythmic: bool) -> tuple[float, float]:
        win = (self.inp.wish or {}).get("window")
        if win:  # A11: the ends a person asked for (bar starts chosen by the chat)
            a, b = max(lo, float(win[0])), min(hi, float(win[1]))
            top = (self.inp.wish or {}).get("end_snap_max")
            if top is not None and rhythmic and self.inp.rhythm is not None:
                # end-check: the later end placed on the bar start nearest to it, never
                # past the hard maximum or the end of the recording
                top = min(hi, float(top))
                downs = [d for d in self.inp.rhythm.downbeats if b - 1.0 <= d <= top + 1e-6]
                if downs:
                    b = min(downs, key=lambda d: abs(d - b))
            if b - a >= 1.0 and a - 1e-6 <= self.m["peak_t"] + 8.0:
                return round(a, 3), round(b, 3)
        a, b = self._bounds(lo, hi, rhythmic)
        if self.calm and self.inp.level:
            a, b = self.music_start(a, b, lo, hi, rhythmic, (a, b))
        return self._cap_length(a, b, rhythmic)

    def _cap_length(self, a: float, b: float, rhythmic: bool) -> tuple[float, float]:
        """A14: an automatic clip lasts at most `calm.auto_max_s` (20 s): a moment two
        triggers merged into 32 s gave a 32-second clip. The clip keeps the peak with
        at least `auto_lead_s` before it and as much of the end as fits; on bar starts
        when there is rhythm."""
        cfg = self.cfg.get("calm") or {}
        cap = float(cfg.get("auto_max_s", 20.0))
        if b - a <= cap + 0.25:
            return a, b
        peak = float(self.m["peak_t"])
        lead = float(cfg.get("auto_lead_s", 6.0))
        want = max(a, min(peak - lead, b - cap))
        start, end = want, min(b, want + cap)
        if rhythmic and self.inp.rhythm is not None:
            downs = list(self.inp.rhythm.downbeats)
            first = [d for d in downs if want - TOL <= d <= peak - 2.0]
            if first:
                start = first[0]
            aim = min(b, start + cap)
            # the last bar start near the capped end; where the beats stop before it
            # (the reaction goes on off the bar) the end stays where it was aimed
            last = [d for d in downs if max(peak + 1.0, aim - 2.5) <= d <= aim + TOL]
            end = last[-1] if last else aim
        self.capped = (round(a, 3), round(b, 3))
        return round(start, 3), round(end, 3)

    def _bounds(self, lo: float, hi: float, rhythmic: bool) -> tuple[float, float]:
        m, rules = self.m, self.inp.rules
        max_len = float(rules["max_len_s"])
        peak = m["peak_t"]
        if not rhythmic:
            a = max(lo, m["start_t"])
            b = min(hi, m["end_t"], a + max_len)
            return a, b
        downs = [d for d in self.inp.rhythm.downbeats if lo - 1e-6 <= d <= hi + 1e-6]
        before = [d for d in downs if d <= m["start_t"] + TOL and peak - d <= max_len - 1]
        if before:
            # the latest downbeat that does not open on a flash of the director's previous shot
            gap = self.cfg["regie_gap_s"]
            pick = [d for d in before[::-1][:3] if not _between(self.all_regie, d, d + gap)]
            a = (pick or before[::-1])[0]
        else:  # the moment starts at the edge of the recording: the clip is shorter
            after = [d for d in downs if d < peak - 1]
            a = after[0] if after else max(lo, m["start_t"])
        ends = [d for d in downs if d > max(peak, a) + 1 and d - a <= max_len + TOL]
        good = [d for d in ends if d >= m["end_t"] - TOL]
        if good:
            gap = self.cfg["regie_gap_s"]
            pick = [d for d in good[:3] if not _between(self.all_regie, d - gap, d)]
            b = (pick or good)[0]
        elif ends and (ends[-1] >= hi - 4.0 or a + max_len - ends[-1] < 4.0):
            b = ends[-1]  # the recording ends first, or the longest length is reached
        else:  # the beats stop before the reaction ends: keep the reaction, off the bar
            b = min(hi, m["end_t"], a + max_len)
        return a, b

    # ------------------------------------------------------------ step 2
    def grid(self, a: float, b: float, rhythmic: bool) -> tuple[list[float], list[bool], float]:
        """(slot boundaries, is a bar start, slot length in s)."""
        r = self.inp.rhythm
        if rhythmic:
            beats = sorted(x for x in r.beats if a + TOL < x < b - TOL)
            pts = [a] + beats + [b]
            gaps = sorted(y - x for x, y in zip(pts, pts[1:]))
            # the tracker's tempo (slope of the beat times); the median gap is on its 20 ms grid
            period = 60.0 / r.tempo if r.tempo else gaps[len(gaps) // 2]
            bpm = 60.0 / period
            while bpm > 160:  # every other beat, counted from the downbeat the clip starts on
                pts = pts[:-1][::2] + [b] if len(pts) > 2 else pts
                bpm, period = bpm / 2, period * 2
            while bpm < 80:
                pts = [x for p, q in zip(pts, pts[1:]) for x in (p, (p + q) / 2)] + [b]
                bpm, period = bpm * 2, period / 2
            pts = self._merge_tiny(pts, 0.4 * period)
            pts, free = self._fill_gaps(pts, period, a, b)
            on_bar = [_on(r.downbeats, p) or p in free for p in pts]
            if self.calm:
                # A9T, calmer cuts: one slot per bar, a cut only on a bar start
                keep = [i for i, ok in enumerate(on_bar) if ok or i in (0, len(pts) - 1)]
                if len(keep) <= 2 and len(pts) > 8:  # no downbeats from the tracker: every 4 beats
                    keep = sorted(set(range(0, len(pts) - 1, 4)) | {len(pts) - 1})
                pts = self._merge_tiny([pts[i] for i in keep], 2.0 * period)
                return pts, [True] * len(pts), period
            return pts, on_bar, period
        # without rhythm: one-second slots, ends snapped to shot boundaries
        bounds = sorted(t for t in self.all_regie if a + 0.5 <= t <= b - 0.5)
        pts, k = [a], 1
        while a + k < b - 0.5:  # whole seconds from the clip start, or the shot boundary near one
            t = a + k
            j = bisect.bisect_left(bounds, t - 0.5)
            if j < len(bounds) and abs(bounds[j] - t) <= 0.5:
                t = bounds[j]
            if t - pts[-1] >= 0.5:
                pts.append(t)
            k += 1
        pts.append(b)
        pts = self._merge_tiny(pts, 0.5)
        if self.calm:  # A9T: without rhythm, slots of about two seconds
            pts = self._merge_tiny(pts, float(self.calm["free_slot_s"]) - 0.25)
        return pts, [True] * len(pts), 1.0

    def _fill_gaps(self, pts: list[float], period: float, a: float, b: float
                   ) -> tuple[list[float], set[float]]:
        """Review A7, no. 5: a stretch without beats inside a rhythmic clip (the
        tracker's `no_rhythm`) gets one-second slots from its start, snapped to a
        shot boundary within 0.5 s, as a clip without rhythm does; otherwise one slot
        spans the whole stretch and hides the director's cuts in it. The new points
        are not bar starts, but a stretch without rhythm has no bars: they count as
        free places to cut (returned as the second value)."""
        bounds = sorted(t for t in self.all_regie if a + 0.5 <= t <= b - 0.5)
        out, free = [pts[0]], set()
        for p, q in zip(pts, pts[1:]):
            if q - p > max(1.5 * period, 1.5):
                k = 1
                while p + k < q - 0.5:
                    t = p + k
                    j = bisect.bisect_left(bounds, t - 0.5)
                    if j < len(bounds) and abs(bounds[j] - t) <= 0.5:
                        t = bounds[j]
                    if t - out[-1] >= 0.5 and q - t >= 0.5:
                        out.append(t)
                        free.add(t)
                    k += 1
            out.append(q)
        return out, free

    @staticmethod
    def _merge_tiny(pts: list[float], least: float) -> list[float]:
        out = [pts[0]]
        for p in pts[1:-1]:
            if p - out[-1] >= least:
                out.append(p)
        if len(out) > 1 and pts[-1] - out[-1] < least:
            out.pop()
        return out + [pts[-1]]

    # ------------------------------------------------------------ step 3
    def shot_at(self, sid: str, a: float, b: float) -> Shot | None:
        best, ov = None, 0.0
        for sh in self.shots_of.get(sid, []):
            o = min(b, sh.end_t) - max(a, sh.start_t)
            if o > ov:
                best, ov = sh, o
        return best

    def people_of(self, sid: str) -> dict[float, list[list[float]]]:
        return (self.inp.people or {}).get(sid) or {}

    def worth_a_cut(self, shows: str | None, a: float, b: float) -> bool:
        """A9T: a camera is worth a cut where it shows the singer (or everybody). A14:
        where nobody sings (an instrumental stretch), also a player or the hands: the
        long run held one camera for 15-16 s while the wide one showed both players."""
        if shows in ("singer", "both"):
            return True
        return shows in ("other_performer", "hands_on_instrument") and not self.vocal_at(a, b)

    def vocal_at(self, a: float, b: float) -> bool:
        """A voice is heard over most of [a, b]."""
        got = sum(max(0.0, min(b, e) - max(a, s)) for s, e in (self.inp.vocal or []))
        return got >= 0.5 * (b - a)

    def vocal_times(self, sid: str) -> list[float]:
        return [t for t in sorted(self.people_of(sid)) if self.vocal_at(t - 0.1, t + 0.1)]

    def tracks_for(self, sid: str) -> list[rf.Track]:
        if sid not in self.tracks_of:
            a, b = self.window_
            self.tracks_of[sid] = rf.tracks(self.people_of(sid), a, b)
        return self.tracks_of[sid]

    def slot_subject(self, cand: Cand, angle: str, a: float, b: float) -> rf.Track | None:
        """The person a candidate shows in [a, b]: a virtual framing's own; at a
        close or medium shot the largest person there; at a wide shot the clip's
        subject (the singer, when the faces tell)."""
        trs = self.tracks_for(cand.src.id)
        if cand.virtual:
            return trs[cand.track] if cand.track is not None and cand.track < len(trs) else None
        near = [t for t in self.people_of(cand.src.id) if a - 0.5 - 1e-6 <= t <= b + 0.5 + 1e-6]
        here = [tr for tr in trs if any(t in tr.boxes for t in near)]
        if not here:
            return None
        if angle in ("closeup", "medium"):
            return max(here, key=lambda tr: (sum(1 for t in near if t in tr.boxes), tr.area, -tr.id))
        key = cand.src.id
        vt = self.inp.vision
        if vt is not None and vt.covers(key, a, b):
            want = self.wished_subject(a)
            if want is not None:  # A11: the person a request asked for is the wide shot's subject
                x = vt.performer_x(key, want, a, b)
                if x is not None:
                    best = min(here, key=lambda tr: (abs(tr.cx - x), tr.id))
                    if abs(best.cx - x) <= 0.2:
                        return best
            sung = vt.who_sings(a, b) in ("A", "B", "C", "D") or (
                vt.dense and any(vt.said.get(i) in ("A", "B", "C", "D") for i in vt.near(a, b)))
            # AQ: a wide shot in which someone sings is framed on the singer
            x = vt.singer_x(key, a, b) if sung else None
            if x is None and vt.dense:  # AQ: nobody sings: the performer whose face is seen
                x = vt.visible_x(key, a, b)
            if x is None:
                return None  # nobody named: the framing holds everyone it can
            best = min(here, key=lambda tr: (abs(tr.cx - x), tr.id))
            return best if abs(best.cx - x) <= 0.2 else None
        if key not in self.wide_subject:
            times = sorted(self.people_of(key))
            w, _ = rf.crop_size(1.0, cand.src.width, cand.src.height)
            kind, ids = rf.subject_for("wide", trs, times, w, self.vocal_times(key))
            self.wide_subject[key] = ids[0] if kind == "one" and ids else None
        i = self.wide_subject[key]
        return trs[i] if i is not None and i < len(trs) else None

    def virtuals(self, a: float, b: float) -> list[Cand]:
        """A9, the virtual camera: for every person a source shows over most of the
        clip, a tighter framing of that source's picture, always offered; the
        cost decides. Only on a source that is not cut by a director (a separate
        camera): on an edited broadcast a person is not the same from shot to shot."""
        vc = self.cfg.get("virtual") or {}
        self.window_ = (a, b)
        if not vc or not self.inp.people:
            return []
        out = []
        for s in sorted(self.inp.sources, key=lambda s: s.id):
            ppl = self.people_of(s.id)
            if not s.has_video or s.edited or not ppl or s.fill:
                continue
            trs = self.tracks_for(s.id)
            times = [t for t in sorted(ppl) if a - 1e-6 <= t <= b + 1e-6]
            limit = rf.zoom_limit(vc, s.width, s.height)
            if limit < vc["min_extra_zoom"]:
                continue
            for tr in trs:
                if rf.presence(tr, times) < vc["min_presence"]:
                    continue
                # AFE: a person already wider than the standard 9:16 crop is a close shot
                # (a performer filling the frame); tighter would show only parts of him
                if tr.width >= 0.9 * rf.crop_size(1.0, s.width, s.height)[0]:
                    continue
                # tight enough that the person fills the crop (`subject_fill` of its
                # height shows), never past the limit for this source's resolution
                zoom = min(limit, max(vc["min_extra_zoom"], 1.0 / max(vc["subject_fill"] * tr.height, 1e-3)))
                out.append(Cand(key=f"virt:{s.id}:{tr.id}", src=s, virtual=True, track=tr.id,
                                zoom=round(zoom, 3)))
        return out

    def candidates(self, a: float, b: float) -> list[Cand]:
        tracks = [Cand(key=s.id, src=s) for s in sorted(self.inp.sources, key=lambda s: s.id)
                  if s.has_video and not s.fill]
        virt = self.virtuals(a, b)
        self.virt_ = virt
        if not self.calm:
            tracks += virt
        if not self.inp.rules.get("borrowed_shots"):
            return tracks
        cfg, peak = self.cfg, self.m["peak_t"]
        margin = cfg["borrow_margin_s"]
        pool = []
        for sh in self.inp.shots:
            s = self.src.get(sh.source_id)
            if s is None or not s.has_video or sh.angle not in BORROWABLE or not self._synced(s) \
                    or s.fill:
                continue
            if sh.end_t > a - 1e-6 and sh.start_t < b + 1e-6:
                continue  # inside the clip: that is not borrowing
            usable = sh.end_t - sh.start_t - 2 * margin
            mid = (sh.start_t + sh.end_t) / 2
            if usable < 1.0 or abs(mid - peak) > cfg["borrow_reach_s"]:
                continue
            if not s.covers(sh.start_t + margin, sh.end_t - margin):
                continue
            pool.append((BORROWABLE.index(sh.angle), round(abs(mid - peak), 3), sh.id, sh, usable))
        pool.sort(key=lambda x: x[:3])
        # the nearest of each kind in turn (crowd, wide, aerial, crowd, ...), so a long
        # wide shot is still there when every crowd shot is too short for the gap
        by_kind = [[x for x in pool if x[0] == k] for k in range(len(BORROWABLE))]
        picked = []
        while len(picked) < cfg["borrow_max"] and any(by_kind):
            for group in by_kind:
                if group and len(picked) < cfg["borrow_max"]:
                    picked.append(group.pop(0))
        return tracks + [Cand(key=f"borrow:{sh.id}", src=self.src[sh.source_id], shot=sh,
                              usable=u, distance=d) for _, d, _, sh, u in picked]

    @staticmethod
    def _synced(s: SourceInfo) -> bool:
        return s.reference or s.sync_state == "locked"

    def look(self, cand: Cand, a: float, b: float) -> tuple[str, float, str] | None:
        """(angle, angle confidence, shot id) of the candidate's picture in [a, b], or
        None when it has none there (no archive, or a non-scene shot in it).

        AFE: the people found in the picture overrule the shot's label when they
        contradict it: a picture labelled crowd, aerial, wide or other in which one large
        person dominates (reframe.dominant, most of the frames) is a performer's
        medium shot, so the crop follows him (a dark, flat or flashing picture of a
        festival misleads the label; the person detector is surer)."""
        got = self._look(cand, a, b)
        if cand.borrowed or cand.virtual or getattr(cand.src, "fill", False):
            return got
        if got is not None and got[0] not in ("crowd", "aerial", "wide"):
            return got
        made = False
        if got is None:
            sh = self.shot_at(cand.src.id, a, b) if cand.src.covers(a, b) else None
            if sh is None or sh.angle != "other" or not cand.src.continuous:
                return got
            got, made = ("wide", OTHER_CONF, sh.id), True
        # the plan's people come at 1 frame per second: a short slot is judged with its
        # neighbourhood (DOMINANT_PAD on each side)
        if rf.dominant(self.people_of(cand.src.id), a - DOMINANT_PAD, b + DOMINANT_PAD):
            return "medium", max(0.5, got[1]), got[2]
        return None if made else got

    def _look(self, cand: Cand, a: float, b: float) -> tuple[str, float, str] | None:
        if cand.borrowed:
            return cand.shot.angle, cand.shot.confidence, cand.shot.id
        if cand.virtual:  # A9: the same picture, tighter, only while its person is there
            real = self.look(Cand(key=cand.src.id, src=cand.src), a, b)
            if real is None or real[0] not in TIGHTER:
                return None
            ppl = self.people_of(cand.src.id)
            trs = self.tracks_of.get(cand.src.id, [])
            near = [t for t in ppl if a - 0.5 - 1e-6 <= t <= b + 0.5 + 1e-6]
            if not near or cand.track is None or cand.track >= len(trs):
                return None
            seen = sum(1 for t in near if t in trs[cand.track].boxes) / len(near)
            if seen < self.cfg["virtual"]["min_presence"]:
                return None
            return TIGHTER[real[0]], real[1], f"{real[2]}:virt{cand.track}"
        s = cand.src
        if not s.covers(a, b):
            return None
        vt = self.inp.vision
        if vt is not None and s.id in vt.cameras and not s.edited and vt.unusable(s.id, a, b):
            # A9T: Claude saw nothing usable here (blur, a card, a shirt, nobody); on an
            # edited broadcast nothing can replace the director's shot: it is widened
            return None
        if s.continuous and vt is not None and s.id in vt.cameras and \
                vt.shows(s.id, a, b) == "hands_on_instrument":
            return "closeup", 1.0, s.id  # A9T: a detail of hands on an instrument
        if s.continuous:  # A8U: the label of the camera's own shot (it may zoom); one picture
            sh = self.shot_at(s.id, a, b)
            if sh is not None and sh.angle in EDITABLE:
                return sh.angle, sh.confidence, s.id
            if sh is not None and self.other_usable(sh.angle):
                return "wide", OTHER_CONF, s.id
            if vt is not None and vt.dense and s.id in vt.cameras:
                # AQ: no label yet (the shot detection is behind on a fourth camera): what
                # Claude saw there, a face close, the performers together wide
                kinds = [vt.kind(v) for v in vt.views(s.id, a, b)]
                if kinds:
                    top = max(set(kinds), key=lambda k: (kinds.count(k), k))
                    if top in ("face", "both"):
                        return ("closeup" if top == "face" else "wide"), 0.5, s.id
            angle = s.angle if s.angle in EDITABLE else None
            return (angle, 0.5, s.id) if angle else None
        if not s.edited:
            angle = s.angle if s.angle in EDITABLE else None
            return (angle, 1.0, s.id) if angle else None
        for sh in self.shots_of.get(s.id, []):
            if sh.angle not in EDITABLE and not self.other_usable(sh.angle) \
                    and min(b, sh.end_t) - max(a, sh.start_t) > SAME_CUT:
                return None  # a black frame or a card inside the slot
        sh = self.shot_at(s.id, a, b)
        if sh is not None and self.other_usable(sh.angle):
            return "wide", OTHER_CONF, sh.id
        if sh is None or sh.angle not in EDITABLE:
            return None
        return sh.angle, sh.confidence, sh.id

    def other_usable(self, angle: str) -> bool:
        """AC: a shot labelled `other` is used only when nothing else covers the window."""
        return angle == "other" and bool(getattr(self.inp, "other_ok", False))

    # ------------------------------------------------------------ costs
    def roles(self, pts: list[float]) -> list[str]:
        peak, a = self.m["peak_t"], pts[0]
        n = len(pts) - 1
        pk = next((k for k in range(n) if pts[k] <= peak < pts[k + 1]), n - 1)
        out = []
        for k in range(n):
            if k == pk:
                out.append("peak")
            elif pk < k <= pk + self.cfg["after_slots"]:
                out.append("after")
            elif pts[k] < a + self.cfg["open_s"] - 1e-6:
                out.append("open")
            else:
                out.append("build" if k < pk else "tail")
        return out

    def seen(self, cand: Cand, angle: str, a: float, b: float) -> float | None:
        """A9, card step 6: the share of the detection frames around [a, b] in which
        someone can be framed (None: no detection data, or a close-up of hands or
        an instrument, which has no person to frame and is not punished for it)."""
        ppl = self.people_of(cand.src.id)
        if not ppl or cand.borrowed or cand.virtual:
            return None
        vt = self.inp.vision
        told = None
        if vt is not None and cand.src.id in vt.cameras:
            if vt.shows(cand.src.id, a, b) == "hands_on_instrument":
                return None  # A9T: hands on an instrument are a good (short) shot
            told = vt.face_whole(cand.src.id, a, b)
            if angle not in ("closeup", "medium") and told is not None:
                # a wide shot holds small whole people; heads cut by the frame at
                # every instant of the slot only weigh a little
                told = 0.5 if told == 0 else None
        near = [t for t in ppl if a - 0.5 - 1e-6 <= t <= b + 0.5 + 1e-6]
        if not near:
            return None
        anyone = [t for t in near if any(x[3] - x[1] >= rf.MIN_H for x in ppl[t])]
        if not anyone and angle == "closeup":
            return None  # nobody at all: a detail of hands or an instrument, not punished
        w, h = rf.crop_size(cand.zoom, cand.src.width, cand.src.height)
        aspect = (cand.src.width / cand.src.height) if cand.src.width and cand.src.height else 16 / 9
        # A9, the people's rule: the 9:16 window must be able to hold the main
        # person's head whole (a large person shows a face); only hair, a shirt or
        # half a face fails
        def main(t):
            xs = [x for x in ppl[t] if x[3] - x[1] >= rf.MIN_H]
            return max(xs, key=lambda x: (x[2] - x[0]) * (x[3] - x[1])) if xs else None
        got = [t for t in near if main(t) is not None and rf.holdable(main(t), w, h, aspect)]
        local = len(got) / len(near)
        return local if told is None else min(local, told)  # A9T: Claude's eyes and the frames

    def performer(self, cand: Cand, angle: str, a: float, b: float) -> float:
        """A9, the people's rule: while a voice is heard the picture need not be on
        the singer all the time, but it must not sit on the one who is not singing.
        A close shot of a face whose mouth stays shut costs `idle` per slot; a shot
        without the singer (a detail, a face not seen) costs `not_singer`."""
        pc = self.cfg.get("performer") or {}
        vt = self.inp.vision
        if pc and not cand.borrowed and vt is not None and vt.covers(cand.src.id, a, b):
            return self._performer_seen(vt, cand, angle, a, b, pc)
        if not pc or cand.borrowed or not self.people_of(cand.src.id) or not self.vocal_at(a, b):
            return 0.0
        if self.local_unclear(a, b):
            # AC: only the local measure says who sings, and it names nobody clearly:
            # the framing that holds every performer is preferred, and one performer's
            # close shot is a short detail at most (never held on this evidence alone)
            if angle in ("wide", "aerial") and not cand.virtual:
                return 0.0
            if angle in ("closeup", "medium") or cand.virtual:
                long = (b - a) > float(pc.get("local_tight_max_s", 4.5)) + 1e-6
                return float(pc.get("local_tight", 0.8)) + (float(pc.get("local_tight_long", 3.0))
                                                           if long else 0.0)
        tr = self.slot_subject(cand, angle, a, b)
        if tr is None:
            return pc["not_singer"]
        singer = self.singer_of(cand.src)
        if singer is not None:  # two faces in this camera: the one who sings, compared over the clip
            sings = tr.id == singer
        else:  # one face: its own mouth, here (a close camera's large face is measured well)
            near = [t for t in self.people_of(cand.src.id) if a - 1.0 - 1e-6 <= t <= b + 1.0 + 1e-6]
            sing = rf.performing(tr, [t for t in near if self.vocal_at(t - 0.1, t + 0.1)])
            if sing is None:
                return pc["not_singer"]
            sings = sing >= rf.SINGING
        if sings:
            return 0.0
        return pc["idle"] if (angle in ("closeup", "medium") or cand.virtual) else pc["not_singer"]

    def _performer_seen(self, vt, cand: Cand, angle: str, a: float, b: float, pc: dict) -> float:
        """A9T: the same rule, read from Claude's table of the cameras. While a voice
        is heard: a camera showing the singer (or everyone) costs nothing; hands on an
        instrument a little; a close shot of a performer who is not singing `idle`;
        when nobody can tell who sings, a framing that holds both people is preferred."""
        sid = cand.src.id
        if vt.dense and not cand.virtual:
            return self._performer_dense(vt, cand, angle, a, b, pc)
        shows = vt.shows(sid, a, b)
        if shows == "hands_on_instrument":
            return pc.get("hands", 0.3)
        if not self.vocal_at(a, b):
            return 0.0
        who = vt.who_sings(a, b)
        if cand.virtual:
            if who not in ("A", "B", "C", "D"):
                return pc.get("unknown_tight", 0.8)
            x = vt.singer_x(sid, a, b)
            trs = self.tracks_for(sid)
            if x is None or cand.track is None or cand.track >= len(trs):
                return pc["idle"]
            return 0.0 if abs(trs[cand.track].cx - x) <= 0.15 else pc["idle"]
        if who not in ("A", "B", "C", "D"):
            return 0.0 if shows == "both" or angle == "wide" else pc.get("unknown_tight", 0.8)
        if shows in ("singer", "both") or vt.sings_in(sid, a, b):
            # the singer known: a close shot of him is best, a wide shot holds him small
            # (unless the held shot can move in on him: the virtual camera, A9T)
            if angle in ("wide", "aerial"):
                can_move = self.calm and self.move_target(cand.src, a, b) is not None
                return 0.0 if can_move else pc.get("wide_when_known", 0.4)
            return 0.0
        if shows == "other_performer":
            return pc["idle"] if angle in ("closeup", "medium") else pc["not_singer"]
        return pc["not_singer"]

    def _performer_dense(self, vt, cand: Cand, angle: str, a: float, b: float, pc: dict) -> float:
        """AQ: the picture follows what happens, instant by instant (an instant about
        every second, from Claude's dense table), averaged over the slot. While
        someone sings: their visible face costs nothing, the wide view a little
        (less when the held shot can move in on them), hands a little more, another
        performer's face `idle`. While nobody sings: hands playing cost nothing, the
        wide view a little, a visible face a little; a face that is hidden (bowed,
        under the hair, turned away) costs `hidden_face` whoever sings."""
        rows = vt.per_instant(cand.src.id, a, b)
        if not rows:
            return pc["not_singer"]
        can_move = None
        total = 0.0
        for who, v in rows:
            kind, vis = vt.kind(v), v.get("face_visible", True)
            people = v.get("who", v.get("people", []))
            if kind == "nothing_usable":
                cost = pc["not_singer"]
            elif kind == "face" and not vis:
                cost = pc.get("hidden_face", 2.0)
            elif who in ("A", "B", "C", "D"):
                if kind == "face":
                    cost = 0.0 if who in people else pc["idle"]
                elif kind == "both":
                    if can_move is None:
                        can_move = bool(self.calm) and self.move_target(cand.src, a, b) is not None
                    cost = pc.get("wide_move_known", 0.25) if can_move else pc.get("wide_when_known", 0.4)
                else:  # hands on an instrument while someone sings
                    cost = pc.get("hands_singing", 1.0)
            elif who == "nobody":
                cost = {"hands_on_instrument": 0.0, "both": pc.get("quiet_wide", 0.2)}.get(
                    kind, pc.get("quiet_face", 0.3))
                if kind == "both" and vt.bowed_at(v["i"]):
                    # the wide view, someone's head bowed: its 9:16 window may sit on him
                    cost = pc.get("quiet_wide_bowed", 0.8)
            else:  # nobody can tell who sings: a view that holds everyone
                cost = {"both": 0.0, "hands_on_instrument": pc.get("hands", 0.3)}.get(
                    kind, pc.get("unknown_tight", 0.8))
            total += cost
        return total / len(rows)

    def performers_seen(self) -> int:
        """AC: how many performers one camera shows together over the clip's window
        (the most any separate camera shows; people at least half the time, and not
        tiny next to the main one)."""
        if getattr(self, "n_performers_", None) is None:
            a, b = self.window_
            n = 0
            for s in self.inp.sources:
                if not s.has_video or s.edited or not self.people_of(s.id):
                    continue
                times = [t for t in sorted(self.people_of(s.id)) if a - 1e-6 <= t <= b + 1e-6]
                live = [tr for tr in self.tracks_for(s.id) if rf.presence(tr, times) >= 0.5]
                if not live:
                    continue
                big = max(tr.area for tr in live)
                n = max(n, sum(1 for tr in live if tr.area >= 0.3 * big))
            self.n_performers_ = n
        return self.n_performers_

    def voiced_s(self, a: float, b: float) -> float:
        return sum(max(0.0, min(b, e) - max(a, s)) for s, e in (self.inp.vocal or []))

    def local_unclear(self, a: float, b: float, some_voice: bool = False) -> bool:
        """AC: a voice is heard in [a, b] (over most of it; with `some_voice`, for two
        seconds or more), two performers or more are on stage, and no camera's local
        measure names one of them clearly as the singer (the caller uses this only
        where Claude's table says nothing)."""
        heard = (self.voiced_s(a, b) >= min(2.0, b - a) - 1e-6) if some_voice else self.vocal_at(a, b)
        if not heard or self.performers_seen() < 2:
            return False
        if getattr(self, "local_clear_", None) is None:
            self.local_clear_ = any(
                self.singer_of(s) is not None for s in self.inp.sources
                if s.has_video and not s.edited and len(self.tracks_for(s.id)) >= 2)
        return not self.local_clear_

    def hold_all(self, cd: "Cand", angle: str, a: float, b: float) -> bool:
        """AC: a wide cut chosen on unclear local evidence is shown holding everyone."""
        vt = self.inp.vision
        return (not cd.virtual and not cd.borrowed and angle in ("wide", "aerial")
                and bool(self.cfg.get("performer")) and len(self.tracks_for(cd.src.id)) >= 2
                and not (vt is not None and vt.covers(cd.src.id, a, b))
                and self.local_unclear(a, b, some_voice=True))

    def singer_of(self, src: SourceInfo) -> int | None:
        """The track of the person singing, when a camera shows two faces or more
        over the clip and one mouth opens clearly more while the voice is heard
        (small faces of a wide shot are compared, not measured alone)."""
        if src.id not in self.singers:
            trs = self.tracks_for(src.id)
            vt = self.vocal_times(src.id)
            sing = {tr.id: rf.performing(tr, vt) for tr in trs}
            known = sorted(((v, k) for k, v in sing.items() if v is not None), reverse=True)
            # AC: clearly the singer: the mouth opens clearly more than the other's AND
            # as much as a singing mouth does (a beard or a microphone can make a silent
            # face measure a little open)
            least = float((self.cfg.get("performer") or {}).get("local_clear_min", 0.0))
            self.singers[src.id] = (known[0][1] if len(known) >= 2
                                    and known[0][0] - known[1][0] >= rf.SING_MARGIN
                                    and known[0][0] >= least else None)
        return self.singers[src.id]

    def slot_terms(self, cand: Cand, angle: str, conf: float, role: str,
                   seen: float | None = None) -> dict[str, float]:
        cfg = self.cfg
        if role == "after" and not getattr(self, "crowd_here", True):
            role_row = cfg["role_angle"].get("after_stage", cfg["role_angle"]["after"])
        else:
            role_row = cfg["role_angle"][role]
        s = cand.src
        if s.reference or not self._synced(s):
            sync = 0.0 if s.reference else cfg["unsynced"]
        else:
            sync = cfg["sync_weight"] * max(0.0, 1 - s.sync_confidence / cfg["sync_good"])
        vc = cfg.get("virtual") or {}
        hidden = 0.0
        if seen is not None and seen < vc.get("visible_min", 0.6):  # card step 6: sent back
            hidden = vc.get("hidden", 2.0) * (1 - seen)
        perf = self.performer(cand, angle, *self.slot_) if getattr(self, "slot_", None) else 0.0
        price = 0.0
        if cand.virtual:  # A9: a closer framing costs more the more it enlarges the source
            mag = rf.magnification(cand.zoom, s.height)
            std = max(1.0, rf.magnification(1.0, s.height))
            price = vc["per_slot"] + vc["per_magnification"] * max(0.0, mag - std)
        vt = self.inp.vision
        # AQ: with a dense table of who sings, what happens leads; the role of the slot
        # (opening, peak, after) only nudges
        damp = float((cfg.get("performer") or {}).get("dense_role", 0.3)) if (
            vt is not None and vt.dense and s.id in vt.cameras) else 1.0
        out = {"role": damp * cfg["role_weight"][role] * role_row.get(angle, 0.5),
                "vis": cfg["visibility_weight"] * (1 - cfg["visibility"].get(angle, 0.5)) + hidden,
                "conf": cfg["angle_conf_weight"] * (1 - max(0.0, min(1.0, conf))),
                "sync": sync, "virtual": price, "performer": perf}
        if self.inp.wish and getattr(self, "slot_", None):
            out["wish"] = self.wish_cost(cand, angle, *self.slot_)
        return out

    def wish_cost(self, cand: Cand, angle: str, a: float, b: float) -> float:
        """A11: the price of a slot against what a person asked for in the chat."""
        w = self.inp.wish or {}
        cfg = {"angle": 1.2, "source": 1.2, "focus": 2.5, "open": 8.0, "open_s": 4.0,
               **(self.cfg.get("wish") or {})}
        sid = None if cand.borrowed else cand.src.id
        cost = 0.0
        if w.get("more_angles") and angle not in w["more_angles"]:
            cost += cfg["angle"]
            vt = self.inp.vision
            if sid and vt is not None and vt.covers(sid, a, b) and vt.shows(sid, a, b) == "hands_on_instrument":
                # a clip asked for in the chat skips the last word, which is what catches a
                # vertical crop of a hands detail that shows only a shirt: not chosen against the wish
                cost += cfg.get("hands", 1.0)
        if w.get("less_angles") and angle in w["less_angles"]:
            cost += 2 * cfg["angle"]
        if w.get("more_sources") and sid not in w["more_sources"]:
            cost += cfg["source"]
        if w.get("less_sources") and sid in w["less_sources"]:
            cost += 2 * cfg["source"]
        if w.get("focus"):
            cost += cfg["focus"] * (1.0 - self.shows_share(cand, w["focus"], a, b))
        if w.get("open_on") and a < (getattr(self, "pts_", None) or [a])[0] + cfg["open_s"] - 1e-6:
            cost += cfg["open"] * (1.0 - self.shows_share(cand, w["open_on"], a, b, alone=True))
        return cost

    def wished_subject(self, a: float) -> str | None:
        """A11: the performer's letter a request asked to see at clip time `a` (the
        opening one over the first seconds, else the one to dwell on), or None."""
        w = self.inp.wish or {}
        open_s = float((self.cfg.get("wish") or {}).get("open_s", 4.0))
        pts = getattr(self, "pts_", None)
        if w.get("open_on") in ("A", "B", "C", "D") and pts and a < pts[0] + open_s - 1e-6:
            return w["open_on"]
        if w.get("focus") in ("A", "B", "C", "D"):
            return w["focus"]
        return None

    def shows_share(self, cand: Cand, who: str, a: float, b: float, alone: bool = False) -> float:
        """A11: how much of [a, b] this candidate shows performer `who` (a letter of
        Claude's table; "singer": whoever sings there). With `alone`, a view where
        others are in the picture too counts half. 0.5 when the table says nothing."""
        vt = self.inp.vision
        if cand.borrowed or vt is None or not vt.covers(cand.src.id, a, b):
            return 0.5
        letter = vt.who_sings(a, b) if who == "singer" else who
        if letter not in ("A", "B", "C", "D"):
            return 0.5
        if cand.virtual:  # the tighter framing of one person: is it this one?
            x = vt.performer_x(cand.src.id, letter, a, b)
            trs = self.tracks_for(cand.src.id)
            if x is None or cand.track is None or cand.track >= len(trs):
                return 0.0
            return 1.0 if abs(trs[cand.track].cx - x) <= 0.15 else 0.0
        vs = vt.views(cand.src.id, a, b)
        got = 0.0
        for v in vs:
            ppl = v.get("people") or []
            if letter in ppl:
                # several people: a close shot shows them all; a wide one can be framed on him
                framed = cand.src.id in vt.cameras and vt.performer_x(cand.src.id, letter, a, b) is not None
                got += 1.0 if (not alone or len(ppl) == 1) else (0.75 if framed else 0.5)
        return got / len(vs) if vs else 0.5

    def length_cost(self, n: int) -> float:
        cfg = self.cfg
        if n < cfg["min_beats"]:
            return cfg["short_run_per_beat"] * (cfg["min_beats"] - n)
        return cfg["long_run_per_beat"] * max(0, n - cfg["max_beats"])

    def window(self) -> tuple[float, float]:
        """A9: the clip's ends before the plan (the stretch the people are detected on)."""
        lo, hi = self.coverage()
        return self.bounds(lo, hi, self.rhythmic(lo, hi))

    def second_level(self, t: float) -> float | None:
        """The level of [t, t + 1] (power mean of the 0.1 s values), dBFS."""
        import math
        vals = [v for x, v in (self.inp.level or []) if t - 1e-6 <= x < t + 1.0 - 1e-6]
        if not vals:
            return None
        return 10 * math.log10(sum(10 ** (v / 10) for v in vals) / len(vals))

    def music_start(self, a: float, b: float, lo: float, hi: float, rhythmic: bool,
                    ends: tuple[float, float]) -> tuple[float, float]:
        """A9T: a clip does not start before the music. If its first second lies far
        below the clip's own median level (more than `quiet_db`), the start moves to
        the music's entry: the last bar start at most one bar before it whose first
        second is loud enough (without beats, the entry itself, on the 0.1 s grid);
        the length is kept by moving the end (within the recording and the profile)."""
        got = self._level_start(a, b, lo, hi, rhythmic, ends)
        talk_end = self.talk_end(a)
        if talk_end is not None and talk_end > got[0] + 1e-6:
            # AC: the window opens on talk without music: the later of the two entries
            moved = self._start_at(talk_end, lo, hi, rhythmic, ends, after=True)
            if moved[0] > got[0] + 1e-6:
                return moved
        return got

    def _level_start(self, a: float, b: float, lo: float, hi: float, rhythmic: bool,
                     ends: tuple[float, float]) -> tuple[float, float]:
        calm = self.calm or {}
        quiet = float(calm.get("quiet_db", 12.0))
        secs = [(t, self.second_level(t)) for t in [a + k for k in range(int(b - a))]]
        secs = [(t, v) for t, v in secs if v is not None]
        if len(secs) < 4:
            return ends
        med = sorted(v for _, v in secs)[len(secs) // 2]
        first = self.second_level(a)
        if first is None or first >= med - quiet:
            return ends
        # the entry: the first 0.1 s from which the next second is near the music's own
        # level (the upper quartile of the clip's seconds, less `entry_db`)
        top = sorted(v for _, v in secs)[(3 * len(secs)) // 4]
        loud = max(med - quiet, top - float(calm.get("entry_db", 8.0)))
        grid = [round(a + k * 0.1, 2) for k in range(int((b - a - 1) / 0.1))]
        entry = next((t for t in grid if (self.second_level(t) or -999) >= loud), None)
        if entry is None:
            return ends
        return self._start_at(entry, lo, hi, rhythmic, ends, loud=loud)

    def talk_end(self, a: float) -> float | None:
        """AC: when the clip's first seconds are speech without music (the studio's
        slate call, talk before the song), where that talk ends; else None."""
        spans = [(s, e) for s, e in (getattr(self.inp, "talk", None) or []) if s <= a + 1.0 and e > a + 1.0]
        if not spans:
            return None
        end = max(e for _, e in spans)
        limit = float((self.calm or {}).get("talk_max_s", 15.0))
        if end - a > limit or end > float(self.m["peak_t"]) - 2.0:
            return None
        return end

    def _start_at(self, entry: float, lo: float, hi: float, rhythmic: bool,
                  ends: tuple[float, float], loud: float | None = None,
                  after: bool = False) -> tuple[float, float]:
        """The clip's start moved to the music's entry (on a bar start when there is
        rhythm: the last loud one at most a bar before it, or with `after` the first
        one from the entry on), the length kept by moving the end."""
        r = self.inp.rhythm
        bar = 4 * 60.0 / r.tempo if (rhythmic and r.tempo) else 1.5
        start = None
        if rhythmic and after:
            downs = [d for d in r.downbeats if entry - 0.3 <= d <= entry + bar + 1e-6 and d >= lo]
            start = downs[0] if downs else None
        elif rhythmic:
            downs = [d for d in r.downbeats if entry - bar - 1e-6 <= d <= entry + 0.5 and d >= lo]
            ok = [d for d in downs if (self.second_level(d) or -999) >= loud]
            start = ok[-1] if ok else None
        if start is None:
            start = max(lo, entry)
        length = ends[1] - ends[0]
        max_len = float(self.inp.rules["max_len_s"])
        end = min(hi, start + max(length, float(self.inp.rules["min_len_s"])), start + max_len)
        if rhythmic:
            later = [d for d in r.downbeats if start + float(self.inp.rules["min_len_s"]) - TOL <= d <= end + TOL]
            end = later[-1] if later and later[-1] >= start + 0.6 * length else end
        if end - start < 1.0 or not start - 1e-6 <= self.m["peak_t"] + 8.0:
            return ends
        return round(start, 3), round(end, 3)

    # ------------------------------------------------------------ step 4
    def plan(self) -> c.Edit:
        lo, hi = self.coverage()
        rhythmic = self.rhythmic(lo, hi)
        a, b = self.bounds(lo, hi, rhythmic)
        pts, on_bar, period = self.grid(a, b, rhythmic)
        cands = self.candidates(a, b)
        view = [[self.look(cd, pts[k], pts[k + 1]) for k in range(len(pts) - 1)] for cd in cands]
        # A8U: the audience after the peak only when a crowd shot is among the candidates
        self.crowd_here = any(v is not None and v[0] == "crowd" for row in view for v in row)
        covered = [any(row[k] is not None for row in view) for k in range(len(pts) - 1)]
        if all(covered) and self.inp.forbidden:
            pts, on_bar, view = self._trim_forbidden_ends(pts, on_bar, view, cands)
            covered = [True] * (len(pts) - 1)
        if not all(covered):
            pts, on_bar, view = self._trim(pts, on_bar, view, covered)
        solve = self._solve_calm if self.calm else self._solve
        try:
            return solve(pts, on_bar, period, rhythmic, cands, view)
        except EditError:
            if not any(cd.borrowed for cd in cands):
                raise
        # the inserts cannot bridge a stretch without live picture: keep the live stretch
        live = [any(v is not None for cd, row in zip(cands, view) if not cd.borrowed
                    for v in (row[k],)) for k in range(len(pts) - 1)]
        pts, on_bar, view = self._trim(pts, on_bar, view, live)
        return solve(pts, on_bar, period, rhythmic, cands, view)

    def _trim_forbidden_ends(self, pts, on_bar, view, cands):
        """AJ: when the judge objected to the opening (or closing) cut and no other
        picture covers those slots, the clip starts (ends) where another picture
        does, rather than opening on the objected picture shown wider over a blur.
        Only at the ends, only while the clip keeps `redo.min_keep` of its length
        (at least `redo.min_s` seconds); a gap in the middle stays for the widening."""
        rc = {**REDO_DEFAULTS, **(self.cfg.get("redo") or {})}
        n = len(pts) - 1
        # a slot is free when a picture that may replace the objected cut is there
        # (the performer wide, a face camera on him, the tighter framing): hands,
        # the other performer or a borrowed insert do not open or close a redone clip
        free = [any(v is not None and not self.forbidden_at(cd, pts[k], pts[k + 1])
                    and self.redo_cost(cd, v[0], pts[k], pts[k + 1]) < float(rc["other"])
                    for cd, row in zip(cands, view) for v in (row[k],)) for k in range(n)]
        if all(free):
            return pts, on_bar, view
        s0 = next((k for k in range(n) if free[k]), None)
        if s0 is None:
            return pts, on_bar, view
        s1 = n
        while s1 > s0 and not free[s1 - 1]:
            s1 -= 1
        if not all(free[s0:s1]):
            return pts, on_bar, view  # a gap inside: the widening decides there
        if s0 > 0:  # the new start is not in a quiet second either (A9T: never before the music)
            quiet = float((self.calm or {}).get("quiet_db", 12.0))
            levels = [v for v in (self.second_level(t) for t in
                                  [pts[0] + k for k in range(int(pts[-1] - pts[0]))]) if v is not None]
            if len(levels) >= 4:
                med = sorted(levels)[len(levels) // 2]
                while s0 < s1 - 1 and (self.second_level(pts[s0]) or -999.0) < med - quiet:
                    s0 += 1
        keep = pts[s1] - pts[s0]
        if keep < max(float(rc["min_s"]), float(rc["min_keep"]) * (pts[-1] - pts[0])):
            return pts, on_bar, view
        if not (pts[s0] <= self.m["peak_t"] < pts[s1]):
            return pts, on_bar, view
        self.trimmed_for_redo = (pts[0], pts[s0], pts[s1], pts[-1])
        return pts[s0:s1 + 1], on_bar[s0:s1 + 1], [row[s0:s1] for row in view]

    def redo_cost(self, cd: Cand, angle: str, a: float, b: float) -> float:
        """AJ, what may replace a cut the judge objected to, in this order: the wide
        shot of the performer (the neighbouring wide shot held longer), another real
        camera whose stored camera answer says the performer's face is whole there,
        the tighter virtual framing of the wide camera; anything else (hands, a
        detail, a borrowed insert, the other performer) costs `redo.other`."""
        rc = {**REDO_DEFAULTS, **(self.cfg.get("redo") or {})}
        if cd.borrowed:
            return float(rc["other"])
        vt = self.inp.vision
        known = vt is not None and vt.covers(cd.src.id, a, b)
        if cd.virtual:
            return float(rc["virtual"])
        if angle in ("wide", "aerial"):
            if not known or vt.shows(cd.src.id, a, b) in ("singer", "both") or vt.sings_in(cd.src.id, a, b):
                return 0.0
            return float(rc["face_camera"])
        if known:
            whole = vt.face_whole(cd.src.id, a, b)
            sings = vt.sings_in(cd.src.id, a, b)
            if whole is not None and whole >= 0.5 and (sings or (sings is None and vt.shows(
                    cd.src.id, a, b) in ("singer", "both"))):
                return float(rc["face_camera"])
        return float(rc["other"])

    def _trim(self, pts, on_bar, view, covered):
        """A stretch with no usable picture (a card, a black frame, a hole in the
        capture): the clip keeps the covered stretch around the peak, cut on a bar."""
        peak = self.m["peak_t"]
        pk = next((k for k in range(len(covered)) if pts[k] <= peak < pts[k + 1]), None)
        if pk is None or not covered[pk]:
            raise EditError("nicio imagine nu acoperă vârful fazei")
        s0, s1 = pk, pk + 1
        while s0 > 0 and covered[s0 - 1]:
            s0 -= 1
        while s1 < len(covered) and covered[s1]:
            s1 += 1
        bars0 = [k for k in range(s0, pk + 1) if on_bar[k]]
        bars1 = [k for k in range(pk + 1, s1 + 1) if on_bar[k]]
        s0 = bars0[0] if bars0 and s0 > 0 else s0
        s1 = bars1[-1] if bars1 and s1 < len(covered) else s1
        return pts[s0:s1 + 1], on_bar[s0:s1 + 1], [row[s0:s1] for row in view]

    def _terms(self, pts, cands, view, roles):
        self.pts_ = pts  # A11: the clip's first slots (a wish to open on someone)
        terms = []
        for cd, row in zip(cands, view):
            line = []
            for k, v in enumerate(row):
                self.slot_ = (pts[k], pts[k + 1])
                seen = self.seen(cd, v[0], pts[k], pts[k + 1]) if v is not None else None
                if v is not None and any(key == cd.key and pts[k] < e - 1e-6 and pts[k + 1] > a_ + 1e-6
                                         for key, a_, e in (self.inp.sent_back or [])):
                    seen = 0.0  # card step 6: sent back, shortened or replaced
                if v is not None and self.forbidden_at(cd, pts[k], pts[k + 1]):
                    v = None  # AW: the judge objected to this cut; it is not used as it was
                t = None if v is None else self.slot_terms(cd, v[0], v[1], roles[k], seen)
                if t is not None and self.inp.forbidden:
                    if not cd.borrowed and cd.src.id in self.own_forbidden():
                        # AJ: a camera the judge objected to is not used elsewhere in the
                        # redone clip either (its picture there is likely the same)
                        t["redo"] = float({**REDO_DEFAULTS, **(self.cfg.get("redo") or {})}["other"])
                    else:  # AJ: a redone clip holds to what may replace a rejected cut
                        t["redo"] = self.redo_cost(cd, v[0], pts[k], pts[k + 1])
                line.append(t)
            terms.append(line)
        self.slot_ = None
        return terms

    def forbidden_at(self, cd: Cand, a: float, b: float) -> bool:
        """AW: the source's own picture over [a, b] overlaps a cut the judge objected to."""
        for sid, s0, e, *rest in (self.inp.forbidden or []):
            picture = len(rest) > 1 and rest[1] == "picture"
            if cd.borrowed:
                # AW no. 4 (A11): a borrowed insert the judge objected to is banned by
                # its picture: the same shot is not chosen again unchanged
                if picture and cd.shot.source_id == sid and cd.shot.start_t < e - 0.05 \
                        and cd.shot.end_t > s0 + 0.05:
                    return True
            elif not picture and sid == cd.src.id and a < e - 0.05 and b > s0 + 0.05:
                return True
        return False

    def own_forbidden(self) -> set[str]:
        """The cameras whose own picture the judge objected to (not a borrowed insert's)."""
        return {f[0] for f in (self.inp.forbidden or []) if not (len(f) > 4 and f[4] == "picture")}

    def same_look(self, i: int, j: int, k: int, cands, view) -> bool:
        """A9T: two framings that look alike (the same camera; or the same size on the
        same people): a cut between them is a jump cut."""
        ci, cj = cands[i], cands[j]
        if ci.src.id == cj.src.id and not (ci.borrowed or cj.borrowed):
            return True
        ai, aj = view[i][k - 1][0], view[j][k][0]
        if ai != aj:
            return False
        vt = self.inp.vision
        if vt is not None and ci.src.id in vt.cameras and cj.src.id in vt.cameras:
            a, b = self.pts_[k - 1], self.pts_[k + 1] if k + 1 < len(self.pts_) else self.pts_[k]
            pi = {p for v in vt.views(ci.src.id, a, b) for p in v.get("people", [])}
            pj = {p for v in vt.views(cj.src.id, a, b) for p in v.get("people", [])}
            if pi and pj and pi != pj:
                return False  # the same size on different people
        return True

    def _solve_calm(self, pts, on_bar, period, rhythmic, cands, view) -> c.Edit:
        """A9T, the calmer cut (what multicamera editors do): one slot per bar, a shot
        of at least `min_slots` bars, at most `max_shots` shots (Label 4, UGC more),
        cuts on bar starts at the end of a phrase (an even bar from the clip start),
        the wide shot to open, never a cut between two framings that look alike."""
        n = len(pts) - 1
        self.pts_ = pts
        roles = self.roles(pts)
        cfg, calm = self.cfg, self.calm
        terms = self._terms(pts, cands, view, roles)
        self.terms_ = terms
        cost = [[INF if t is None else sum(t.values()) for t in row] for row in terms]
        has_wide = any(view[i][0] is not None and view[i][0][0] in ("wide", "aerial")
                       and not cd.borrowed for i, cd in enumerate(cands))
        vt = self.inp.vision
        dense = vt is not None and vt.dense
        if has_wide and not (self.inp.wish or {}).get("open_on"):  # open on the wide shot when there is one
            for i, row in enumerate(view):
                if cost[i][0] < INF and row[0][0] not in ("wide", "aerial"):
                    sid = cands[i].src.id
                    if dense and not cands[i].borrowed and sid in vt.cameras and \
                            vt.worth(sid, pts[0], pts[0] + 2.0) >= 0.75:
                        continue  # AQ: or on something worth looking at (a face seen, hands playing)
                    cost[i][0] += calm["open_not_wide"]
        if dense:  # AQ: the first two seconds show something: never a hidden face
            for i, cd in enumerate(cands):
                if cost[i][0] < INF and not cd.borrowed and cd.src.id in vt.cameras:
                    cost[i][0] += calm.get("open_hidden", 4.0) * vt.hidden(cd.src.id, pts[0], pts[0] + 2.0)
        mins, cap = int(calm["min_slots"]), int(calm["max_slots"])
        if self.inp.forbidden:
            cap = max(cap, n)  # AJ: a redo may hold the wide shot of the performer over the clip
        # hands on an instrument: a good shot, a short one (at most `hands_max_slots`)
        vt = self.inp.vision
        hands = [[bool(vt is not None and cd.src.id in vt.cameras and not cd.borrowed
                       and vt.shows(cd.src.id, pts[k], pts[k + 1]) == "hands_on_instrument")
                  for k in range(n)] for cd in cands]
        hands_max = int(calm.get("hands_max_slots", 2))
        max_shots = int((calm.get("max_shots") or {}).get(self.inp.profile_id, 4))
        if (self.inp.wish or {}).get("max_shots"):  # A11: a person asked for more or fewer shots
            max_shots = int(self.inp.wish["max_shots"])
        bidx = {i: j for j, i in enumerate(i for i, cd in enumerate(cands) if cd.borrowed)}
        # AQ: when the singer changes (someone starts or stops singing), the picture may
        # change with them on that bar start, even off the phrase
        sung = [vt.who_sings(pts[k], pts[k + 1]) if dense else None for k in range(n)]
        change = [False] + [dense and sung[k] != sung[k - 1] for k in range(1, n)]

        def run_cost(run: int) -> float:
            if run < mins:
                return calm["short_per_slot"] * (mins - run)
            return calm["long_per_slot"] * max(0, run - cap)

        def regie_ok(i: int, j: int, k: int) -> bool:
            gap = cfg["regie_gap_s"]
            return not any(not cd.borrowed and cd.src.edited and _near(self.regie.get(cd.src.id, []), pts[k], gap)
                           for cd in (cands[i], cands[j]))
        # state: (candidate, run in slots (capped), borrowed mask, shots so far)
        cur: dict = {}
        layers: list[dict] = []
        for i, cd in enumerate(cands):
            if cost[i][0] == INF or (cd.borrowed and pts[1] - pts[0] > cd.usable):
                continue
            extra = cfg["borrow"] + cfg["borrow_per_s"] * cd.distance if cd.borrowed else 0.0
            cur[(i, 1, (1 << bidx[i]) if cd.borrowed else 0, 1)] = (cost[i][0] + extra, None)
        layers.append(cur)
        for k in range(1, n):
            nxt: dict = {}

            def offer(key, val, back):
                if val < nxt.get(key, (INF,))[0]:
                    nxt[key] = (val, back)
            for (i, run, mask, shots), (val, _) in cur.items():
                cd = cands[i]
                if cost[i][k] < INF and not (cd.borrowed and pts[k + 1] - pts[k - run] > cd.usable):
                    extra = calm["hands_per_slot"] if hands[i][k] and run + 1 > hands_max else 0.0
                    offer((i, min(run + 1, cap + 1), mask, shots), val + cost[i][k] + extra,
                          (i, run, mask, shots))
                short_ok = (dense and run < mins and change[k - run]
                            and pts[k] - pts[k - run] >= float(calm.get("last_short_s", 2.0)))
                if shots >= max_shots or (run < mins and not short_ok):
                    continue
                for j, cj in enumerate(cands):
                    if j == i or cost[j][k] == INF or not regie_ok(i, j, k):
                        continue
                    if cj.borrowed and (cd.borrowed or (mask >> bidx[j]) & 1 or pts[k + 1] - pts[k] > cj.usable):
                        continue
                    if self.same_look(i, j, k, cands, view):
                        continue
                    # (a one-bar shot on a singer's entry may end on any bar: the phrase
                    # starts with the voice)
                    extra = (0.0 if short_ok else run_cost(run)) + (
                        calm["off_phrase"] if k % 2 and not change[k] and not short_ok else 0.0)
                    mask2 = mask
                    if cj.borrowed:
                        extra += cfg["borrow"] + cfg["borrow_per_s"] * cj.distance
                        mask2 |= 1 << bidx[j]
                    offer((j, 1, mask2, shots + 1), val + cost[j][k] + extra, (i, run, mask, shots))
            cur = nxt
            layers.append(cur)
        usable = sum(1 for i, cd in enumerate(cands) if not cd.borrowed
                     and sum(1 for k in range(n) if cost[i][k] < INF) >= max(1, n // 2)
                     and (vt is None or cd.src.id not in vt.cameras
                          or any(self.worth_a_cut(vt.shows(cd.src.id, pts[k], pts[k + 1]),
                                                  pts[k], pts[k + 1])
                                 for k in range(n))))  # A9T: a second camera worth a cut
        best, best_key = INF, None
        for key, (val, _) in cur.items():
            i, run, _, shots = key
            last_short = (dense and shots > 1 and run < mins and change[n - run]
                          and pts[n] - pts[n - run] >= float(calm.get("last_short_s", 2.0)))
            # AQ: a shot may be one bar when it starts where the singer changes
            total = val + run_cost(run) * (1 if (shots > 1 or n >= mins) and not last_short else 0)
            if shots < int(calm["min_shots"]) and usable >= 2 and not self.inp.forbidden:
                total += calm["few_shots"]  # AJ: a redo may hold the wide shot over the whole clip
            if total < best:
                best, best_key = total, key
        if best_key is None:
            raise EditError("nicio imagine nu acoperă tot clipul")
        path = [best_key]
        for k in range(n - 1, 0, -1):
            path.append(layers[k][path[-1]][1])
        path.reverse()
        chosen = [key[0] for key in path]
        self.pts, self.rhythmic_ = pts, rhythmic
        return self._edit(pts, period, rhythmic, cands, chosen, view, roles)

    def _solve(self, pts, on_bar, period, rhythmic, cands, view) -> c.Edit:
        n = len(pts) - 1
        roles = self.roles(pts)
        cfg = self.cfg
        cap = cfg["max_beats"] + 1
        a, b = pts[0], pts[-1]
        terms = []
        for cd, row in zip(cands, view):
            line = []
            for k, v in enumerate(row):
                self.slot_ = (pts[k], pts[k + 1])
                seen = self.seen(cd, v[0], pts[k], pts[k + 1]) if v is not None else None
                if v is not None and any(key == cd.key and pts[k] < e - 1e-6 and pts[k + 1] > a_ + 1e-6
                                         for key, a_, e in (self.inp.sent_back or [])):
                    seen = 0.0  # card step 6: sent back, shortened or replaced
                if v is not None and self.forbidden_at(cd, pts[k], pts[k + 1]):
                    v = None  # AW: the judge objected to this cut; it is not used as it was
                t = None if v is None else self.slot_terms(cd, v[0], v[1], roles[k], seen)
                if t is not None and self.inp.forbidden:
                    if not cd.borrowed and cd.src.id in self.own_forbidden():
                        # AJ: a camera the judge objected to is not used elsewhere in the
                        # redone clip either (its picture there is likely the same)
                        t["redo"] = float({**REDO_DEFAULTS, **(self.cfg.get("redo") or {})}["other"])
                    else:  # AJ: a redone clip holds to what may replace a rejected cut
                        t["redo"] = self.redo_cost(cd, v[0], pts[k], pts[k + 1])
                line.append(t)
            terms.append(line)
        self.slot_ = None
        self.terms_ = terms
        vcut = (cfg.get("virtual") or {}).get("cut", 0.0)
        cost = [[INF if t is None else sum(t.values()) for t in row] for row in terms]
        bidx = {i: j for j, i in enumerate(i for i, cd in enumerate(cands) if cd.borrowed)}

        def cut_ok(i: int, j: int, k: int) -> bool:
            t = pts[k]
            gap = cfg["regie_gap_s"]
            for cd in (cands[i], cands[j]):
                if not cd.borrowed and cd.src.edited and _near(self.regie.get(cd.src.id, []), t, gap):
                    return False
            return True

        def edge(i: int, t: float, inward: float) -> float:
            cd = cands[i]
            if cd.borrowed or not cd.src.edited:
                return 0.0
            lo_, hi_ = sorted((t, t + inward))
            return 1.0 if _between(self.regie.get(cd.src.id, []), lo_, hi_) else 0.0

        # dp state: (candidate, run length in slots (capped), borrowed used) -> (cost, back)
        layers: list[dict] = []
        cur: dict = {}
        for i, cd in enumerate(cands):
            if cost[i][0] == INF or (cd.borrowed and pts[1] - pts[0] > cd.usable):
                continue
            extra = edge(i, pts[0], cfg["regie_gap_s"])
            if cd.borrowed:
                extra += cfg["borrow"] + cfg["borrow_per_s"] * cd.distance
            if cd.virtual:
                extra += vcut
            mask = (1 << bidx[i]) if cd.borrowed else 0
            cur[(i, 1, mask)] = (cost[i][0] + extra, None)
        layers.append(cur)
        for k in range(1, n):
            nxt: dict = {}

            def offer(key, val, back):
                if val < nxt.get(key, (INF,))[0]:
                    nxt[key] = (val, back)

            for (i, run, mask), (val, _) in cur.items():
                cd = cands[i]
                # go on with the same picture
                if cost[i][k] < INF:
                    if cd.borrowed:
                        ok = run + 1 <= cfg["max_beats"] and pts[k + 1] - pts[k - run] <= cd.usable
                        run2 = run + 1
                    else:
                        ok = True
                        same_shot = view[i][k][2] == view[i][k - 1][2]
                        run2 = min(run + 1, cap) if same_shot else 1  # the director cut: a new shot
                    if ok:
                        extra = cfg["long_run_per_beat"] if run2 > cfg["max_beats"] else 0.0
                        if not cd.borrowed and run2 == 1:
                            extra += self.length_cost(run)  # the director's cut ends a run too
                        offer((i, run2, mask), val + cost[i][k] + extra, (i, run, mask))
                # one of our cuts, to another picture
                for j, cj in enumerate(cands):
                    if j == i or cost[j][k] == INF or not cut_ok(i, j, k):
                        continue
                    if cj.borrowed and (cd.borrowed or (mask >> bidx[j]) & 1):
                        continue  # an insert goes back to the live picture before the next one
                    if cj.borrowed and pts[k + 1] - pts[k] > cj.usable:
                        continue
                    if (cj.virtual or cd.virtual) and not on_bar[k]:
                        continue  # A9: the virtual camera changes framing on bar starts
                    extra = self.length_cost(run)
                    if view[j][k][0] == view[i][k - 1][0]:
                        extra += cfg["repeat_angle"]
                    if not on_bar[k]:
                        extra += cfg["off_bar_cut"]
                    mask2 = mask
                    if cj.borrowed:
                        extra += cfg["borrow"] + cfg["borrow_per_s"] * cj.distance
                        mask2 |= 1 << bidx[j]
                    if cj.virtual:
                        extra += vcut
                    offer((j, 1, mask2), val + cost[j][k] + extra, (i, run, mask))
            cur = nxt
            layers.append(cur)
        best, best_key = INF, None
        for key, (val, _) in cur.items():
            i, run, _ = key
            total = val + self.length_cost(run) + edge(i, pts[n], -cfg["regie_gap_s"])
            if total < best:
                best, best_key = total, key
        if best_key is None:
            raise EditError("nicio imagine nu acoperă tot clipul")
        path = [best_key]
        for k in range(n - 1, 0, -1):
            path.append(layers[k][path[-1]][1])
        path.reverse()
        chosen = [key[0] for key in path]
        self.pts, self.rhythmic_ = pts, rhythmic
        return self._edit(pts, period, rhythmic, cands, chosen, view, roles)

    # ------------------------------------------------------------ step 5: the cuts and reasons
    def _edit(self, pts, period, rhythmic, cands, chosen, view, roles) -> c.Edit:
        runs: list[tuple[int, int, int]] = []  # (candidate, first slot, last slot + 1)
        for k, i in enumerate(chosen):
            if runs and runs[-1][0] == i:
                runs[-1] = (i, runs[-1][1], k + 1)
            else:
                runs.append((i, k, k + 1))
        # pieces: (candidate, start, end, angle, slot from, slot to, director's cut at start)
        pieces: list[list] = []
        for i, k0, k1 in runs:
            cd = cands[i]
            if cd.borrowed:
                pieces.append([i, pts[k0], pts[k1], cd.shot.angle, k0, k1, False])
                continue
            if cd.src.edited:
                # review A7, no. 5: a run on a director-cut source is split at every
                # director's cut inside it, not only where the slots' shots differ
                # (two cuts inside one slot, or one slot over a stretch without beats)
                cuts_in = [t for t in self.regie.get(cd.src.id, [])
                           if pts[k0] + SAME_CUT < t < pts[k1] - SAME_CUT]
                edges = [pts[k0]] + cuts_in + [pts[k1]]
                for s0, e0 in zip(edges, edges[1:]):
                    kf = max(k0, bisect.bisect_right(pts, s0 + 1e-9) - 1)
                    kt = min(k1, max(kf + 1, bisect.bisect_left(pts, e0 - 1e-9)))
                    sh = self.shot_at(cd.src.id, s0, e0)
                    angle = sh.angle if sh is not None and sh.angle in EDITABLE else view[i][kf][0]
                    pieces.append([i, s0, e0, angle, kf, kt, s0 != pts[k0]])
                continue
            angle = (self._most(view[i], k0, k1) if cd.src.continuous else view[i][k1 - 1][0])
            pieces.append([i, pts[k0], pts[k1], angle, k0, k1, False])
        # one rounded boundary list: neighbouring cuts share their boundary exactly;
        # a piece shorter than one output frame goes to its neighbour
        for p in pieces:
            p[1], p[2] = round(p[1], 3), round(p[2], 3)
        kept: list[list] = []
        for p in pieces:
            if p[2] - p[1] < 1 / 30:
                if kept:
                    kept[-1][2] = p[2]
                else:
                    pieces[pieces.index(p) + 1][1] = p[1]
                continue
            kept.append(p)
        cuts, prev_angle = [], None
        self.hints: list[dict] = []
        for p in kept:
            i, s0, e0, angle, kf, kt, by_director = p
            cd = cands[i]
            if by_director:
                role = self._top_role(roles, kf, kt)
                reason = (self._role_text(role, WORD.get(angle, "imaginea")) + f"; tăietura regiei la "
                          f"{mmss(s0)}" if role in ("peak", "after")
                          else f"transmisia: regia trece pe {SHORT.get(angle, 'altă imagine')} la {mmss(s0)}")
            else:
                reason = self._reason(cands, i, kf, kt, view, roles, prev_angle, chosen)
                if not rhythmic and kf > 0 and _on_exact(self.all_regie, pts[kf]):
                    reason += "; fără ritm, tăietura cade pe granița secvenței"
            pic = None
            if cd.borrowed:
                pic = round(cd.shot.start_t + (cd.shot.end_t - cd.shot.start_t - (e0 - s0)) / 2, 3)
            # A9: the crop follows the subject (the people of the plan, 1 per second;
            # engine/edit/data.py draws it again at 5 per second)
            subject_cx = None
            if cd.virtual:
                subject_cx = self.tracks_for(cd.src.id)[cd.track].cx
            elif not cd.borrowed and angle not in ("closeup", "medium") and self.people_of(cd.src.id):
                tr = self.slot_subject(cd, angle, s0, e0)  # the wide shot's subject: the singer
                subject_cx = tr.cx if tr is not None else None
            hint = {"key": cd.key, "virtual": cd.virtual, "zoom": cd.zoom, "angle": angle,
                    "subject_cx": subject_cx,
                    "shift": (pic - s0) if pic is not None else 0.0,
                    "vocal": [t for t in self.vocal_times(cd.src.id) if s0 - 1 <= t <= e0 + 1]}
            fr = rf.frame_piece(self.people_of(cd.src.id), s0, e0, angle, cd.zoom, cd.src.width,
                                cd.src.height, self.cfg.get("reframe"), hint["subject_cx"],
                                hint["shift"], hint["vocal"])
            hint["seen1"] = fr.visibility  # the 1-per-second visibility (None: not measured)
            if self.hold_all(cd, angle, s0, e0):
                hint["hold_all"] = True
            self.hints.append(hint)
            if cd.virtual:
                reason = self._virtual_reason(cands, i, kf, kt, view, roles, chosen, angle)
            cuts.append(c.Cut(
                source_id=cd.src.id, start_t=s0, end_t=e0, angle=angle,
                beats=round((e0 - s0) / period, 2), borrowed=cd.borrowed,
                crop=crop_keys(fr), visibility=(round(fr.visibility, 3) if fr.visibility is not None
                                                else self.cfg["visibility"].get(angle, 0.5)),
                reason=reason, picture_start_t=pic, offset_s=round(cd.src.offset_s, 4),
                virtual=cd.virtual, zoom=round(cd.zoom, 3)))
            prev_angle = angle
        if self.calm:
            cuts = self._moves(cuts, kept, cands, pts, period)
        return c.Edit(id=self.inp.edit_id, moment_id=self.m["id"], profile_id=self.inp.profile_id,
                      tempo_bpm=round(60.0 / period, 1) if rhythmic else None,
                      clip_start_t=cuts[0].start_t, clip_end_t=cuts[-1].end_t,
                      audio_source_id=self.inp.audio_source_id, cuts=cuts)

    # ------------------------------------------------------------ A9T: moves inside a held shot
    def move_target(self, src: SourceInfo, a: float, b: float) -> Cand | None:
        """The virtual framing on the person singing in this camera over [a, b]."""
        virt = [v for v in getattr(self, "virt_", []) if v.src.id == src.id]
        if not virt:
            return None
        trs = self.tracks_for(src.id)
        vt = self.inp.vision
        if vt is not None and vt.covers(src.id, a, b):
            if vt.who_sings(a, b) not in ("A", "B", "C", "D"):
                return None  # nobody named: the framing keeps everyone
            x = vt.singer_x(src.id, a, b)
            if x is None:
                return None
            best = min(virt, key=lambda v: (abs(trs[v.track].cx - x), v.track))
            return best if abs(trs[best.track].cx - x) <= 0.15 else None
        singer = self.singer_of(src)
        return next((v for v in virt if v.track == singer), None)

    def _moves(self, cuts: list[c.Cut], kept: list, cands, pts: list[float], period: float
               ) -> list[c.Cut]:
        """A9T: never a hard cut between a camera and its own tighter framing. Inside
        a held shot of a separate camera the virtual camera moves instead: a slow
        push-in (at least `move_min_s`, eased) on the person singing, starting on a bar
        start so the tight framing holds the peak, and a pull-out later when the shot
        has room. A single camera gets its variety this way only. Numbers the shots."""
        calm, out, hints = self.calm, [], []
        peak = self.m["peak_t"]
        reals = {cd.src.id for cd in cands if not cd.borrowed}
        shot_no, prev = 0, None
        dis = calm.get("dissolve") or {}
        r = self.inp.rhythm
        slow = bool(dis.get("enabled", True)) and (
            not self.rhythmic_ or (r.tempo is not None and r.tempo <= float(dis.get("max_bpm", 88))))
        for x, hint, p in zip(cuts, self.hints, kept):
            new_shot = (prev is None or prev.source_id != x.source_id or x.borrowed or prev.borrowed
                        or p[6])
            ours = prev is not None and new_shot and not p[6]  # a cut of ours, not the director's
            shot_no += 1 if new_shot else 0
            prev = x
            if ours and slow:  # a slow passage: a short dissolve instead of a straight cut
                x = x.model_copy(update={"transition": "dissolve",
                                         "transition_frames": int(dis.get("frames", 10))})
            cd = cands[p[0]]
            bar = 4 * period if self.rhythmic_ else float(calm["free_slot_s"])
            length = x.end_t - x.start_t
            target = (self.move_target(cd.src, x.start_t, x.end_t)
                      if calm.get("push_in") and not cd.borrowed and not cd.src.edited
                      and x.angle in TIGHTER
                      # A11: a person asked for more of this angle: it is held, not pushed in on
                      and str(x.angle) not in ((self.inp.wish or {}).get("more_angles") or [])
                      else None)
            long_enough = length >= 4 * bar - 0.05 or (len(reals) == 1 and length >= 3 * bar - 0.05)
            if target is None or not long_enough:
                out.append(x.model_copy(update={"shot": shot_no}))
                hints.append(hint)
                continue
            mv = max(float(calm["move_min_s"]), min(float(calm["move_s"]), bar))
            if mv < bar - 0.05:
                mv = bar  # the move fills its bar: it starts and ends on bar starts
            elif mv > bar + 0.05:
                mv = 2 * bar
            starts = [t for t in pts if x.start_t + bar - 0.05 <= t <= x.end_t - mv - bar + 0.05]
            if not starts:
                out.append(x.model_copy(update={"shot": shot_no}))
                hints.append(hint)
                continue
            before = [t for t in starts if t + mv <= peak + 0.05]
            ps = before[-1] if before else starts[0]
            pe = round(ps + mv, 3)
            pulls = [t for t in pts if t >= max(pe + 2 * bar, peak) - 0.05 and t + mv <= x.end_t - bar + 0.05]
            qs = pulls[0] if pulls else None
            edges = [(x.start_t, ps, None), (ps, pe, "push_in")]
            if qs is not None:
                edges += [(pe, qs, "tight"), (qs, round(qs + mv, 3), "pull_out"), (round(qs + mv, 3), x.end_t, None)]
            else:
                edges += [(pe, x.end_t, "tight")]
            pieces, pinfo = self._move_pieces(x, hint, cd, target, edges, period)
            out += [y.model_copy(update={"shot": shot_no}) for y in pieces]
            hints += pinfo
        self.hints = hints
        return out

    def _move_pieces(self, x: c.Cut, hint: dict, cd: Cand, target: Cand, edges, period):
        src, people = cd.src, self.people_of(cd.src.id)
        trs = self.tracks_for(src.id)
        tight_angle = TIGHTER[x.angle]
        cfg = self.cfg.get("reframe")
        vocal = hint.get("vocal")
        tcx = trs[target.track].cx
        mag = rf.magnification(target.zoom, src.height)
        what = (f"camera virtuală ×{target.zoom:.2f}, mărire {mag:.1f}×".replace(".", ","))
        pieces, infos = [], []
        for a, b, kind in edges:
            a, b = round(a, 3), round(b, 3)
            if b - a < 1 / 30:
                continue
            wide = rf.frame_piece(people, a, b, x.angle, 1.0, src.width, src.height, cfg,
                                  hint.get("subject_cx"), 0.0, vocal)
            info = {**hint, "move": kind}
            if kind is None:
                crop = crop_keys(wide)
                vis = wide.visibility if wide.visibility is not None else x.visibility
                upd = {"crop": crop, "visibility": round(vis, 3)}
            else:
                tight = rf.frame_piece(people, a, b, tight_angle, target.zoom, src.width, src.height,
                                       cfg, tcx, 0.0, vocal)
                info.update({"zoom_to": target.zoom, "subject_cx_tight": tcx, "tight_angle": tight_angle})
                if kind == "tight":
                    crop = crop_keys(tight)
                    vis = tight.visibility
                    reason = (f"{self._role_text(self._role_at(a, b), WORD[tight_angle])}, o încadrare mai "
                              f"strânsă a aceluiași cadru din „{src.name}” ({what}), ținută după o apropiere "
                              "lentă: fără tăietură în aceeași cameră")
                    upd = {"virtual": True, "zoom": round(target.zoom, 3), "angle": tight_angle,
                           "reason": reason}
                else:
                    f0, f1 = (wide, tight) if kind == "push_in" else (tight, wide)
                    keys = rf.blend(f0, f1, a, b)
                    crop = [c.CropKey(t=t, cx=cx, cy=cy, w=w) for t, cx, cy, w in keys]
                    vis = min(v for v in (wide.visibility, tight.visibility, x.visibility) if v is not None)
                    verb = "se apropie încet" if kind == "push_in" else "se depărtează încet"
                    reason = (f"camera virtuală {verb} ({b - a:.1f} s) ".replace(".", ",")
                              + f"de cel care cântă, în același cadru din „{src.name}” ({what}): "
                                "fără tăietură în aceeași cameră")
                    upd = {"virtual": True, "zoom": round(target.zoom, 3), "move": kind, "reason": reason}
                upd.update({"crop": crop, "visibility": round(vis if vis is not None else x.visibility, 3)})
            upd.update({"start_t": a, "end_t": b, "beats": round((b - a) / period, 2)})
            pieces.append(x.model_copy(update=upd))
            infos.append(info)
        return pieces, infos

    def _role_at(self, a: float, b: float) -> str:
        peak = self.m["peak_t"]
        if a - 1e-6 <= peak < b:
            return "peak"
        return "build" if b <= peak else "tail"

    @staticmethod
    def _most(row, k0: int, k1: int) -> str:
        """The angle a continuous camera shows longest over slots k0..k1-1 (A8U)."""
        seen = [row[k][0] for k in range(k0, k1) if row[k] is not None]
        return max(seen, key=lambda a: (seen.count(a), -seen.index(a))) if seen else "wide"

    @staticmethod
    def _top_role(roles: list[str], k0: int, k1: int) -> str:
        return min((roles[k] for k in range(k0, max(k1, k0 + 1))),
                   key=["peak", "after", "open", "build", "tail"].index)

    def _regie_cut_in(self, sid: str, a: float, b: float) -> float | None:
        ts = [t for t in self.regie.get(sid, []) if a < t < b]
        return ts[0] if ts else None

    def _reason(self, cands, i, k0, k1, view, roles, prev_angle, chosen) -> str:
        """The cost term that decided this piece against the best alternative."""
        cfg, cd = self.cfg, cands[i]
        angle = self._most(view[i], k0, k1) if cd.src.continuous else view[i][k0][0]
        role = self._top_role(roles, k0, k1)
        if cd.borrowed:
            return self._role_text(role, f"{SHORT[angle]} din "
                                         f"{clock_text(cd.shot.start_t, self.inp.started_at)}, împrumutat")
        when = self._role_text(role, WORD.get(angle, "imaginea"))

        def parts(j: int) -> dict[str, float] | None:
            out = {"role": 0.0, "vis": 0.0, "conf": 0.0, "sync": 0.0, "virtual": 0.0, "performer": 0.0,
                   "redo": 0.0, "wish": 0.0}
            for k in range(k0, k1):
                v = view[j][k]
                if v is None or self.terms_[j][k] is None:
                    return None
                for name, x in self.terms_[j][k].items():
                    out[name] += x
            out["repeat"] = cfg["repeat_angle"] if prev_angle and view[j][k0][0] == prev_angle else 0.0
            cj = cands[j]
            out["borrow"] = (cfg["borrow"] + cfg["borrow_per_s"] * cj.distance) if cj.borrowed else 0.0
            if cj.borrowed and (k1 - k0 > cfg["max_beats"]
                                or self.pts[k1] - self.pts[k0] > cj.usable):
                return None
            return out

        mine = parts(i)
        before = chosen[k0 - 1] if k0 > 0 else None
        alts = [(sum(p.values()), j, p) for j in range(len(cands))
                if j not in (i, before) and (p := parts(j)) is not None]
        if not alts:
            tracks = [cj for cj in cands if not cj.borrowed]
            if len(cands) == 1 and len(tracks) == 1:
                if cd.src.edited:
                    return f"{when}; o singură sursă, deja montată: urmează regia"
                return f"{when}; o singură cameră, fără alt unghi: rămâne același cadru"
            if before is not None and before != i:
                return f"{when}; schimbă unghiul: e singura altă imagine de aici"
            return f"{when}; e singura imagine de aici"
        _, j, alt = min(alts, key=lambda x: (x[0], x[1]))
        term = max(alt, key=lambda name: (alt[name] - mine[name], name))
        if alt[term] - mine[term] <= 1e-9:
            term = "role"
        extra = {"vis": "se vede cel mai bine în cadrul vertical",
                 "repeat": f"schimbă unghiul după {WORD.get(prev_angle, 'cadrul dinainte')}",
                 "sync": f"sursa „{cd.src.name}” e sincronizată sigur pe sunet",
                 "conf": "unghiul se recunoaște sigur aici",
                 "borrow": "fără împrumut: imaginea din aceeași clipă",
                 "performer": "aici se vede cine cântă",
                 "wish": "așa s-a cerut în chat",
                 "redo": "înlocuiește cadrul respins de ultimul cuvânt cu planul larg pe cel care cântă"}.get(term)
        return when if extra is None else f"{when}; {extra}"

    def _virtual_reason(self, cands, i, k0, k1, view, roles, chosen, angle) -> str:
        """A9: a virtual cut says plainly that it is a closer framing of the same
        shot, and why the edit needed it: no other real angle, a real shot that
        would run past the length range, or the subject not seen well enough in
        the real shots."""
        cd, cfg = cands[i], self.cfg
        role = self._top_role(roles, k0, k1)
        mag = rf.magnification(cd.zoom, cd.src.height)
        what = (f"{WORD.get(angle, 'imaginea')}, o încadrare mai strânsă a aceluiași cadru din "
                f"„{cd.src.name}” (camera virtuală, ×{cd.zoom:.2f}".replace(".", ",")
                + f", mărire {mag:.1f}×)".replace(".", ","))
        head = self._role_text(role, what)
        reals = [j for j, cj in enumerate(cands) if not cj.virtual and not cj.borrowed]
        others = [j for j in reals if cands[j].src.id != cd.src.id
                  and all(view[j][k] is not None for k in range(k0, k1))]
        if not others:
            if len([cj for cj in cands if not cj.virtual and not cj.borrowed]) == 1:
                return f"{head}; o singură cameră: fără ea ar rămâne același cadru"
            return f"{head}; nicio altă cameră reală nu are imagine bună aici"
        hidden, idle = [], []
        for j in others:
            seen = [self.seen(cands[j], view[j][k][0], self.pts[k], self.pts[k + 1]) for k in range(k0, k1)]
            if any(x is not None and x < (cfg.get("virtual") or {}).get("visible_min", 0.6) for x in seen):
                hidden.append(cands[j].src.name)
            elif any((self.terms_[j][k] or {}).get("performer", 0.0) > 0 for k in range(k0, k1)):
                idle.append(cands[j].src.name)
        if hidden or idle:
            why = []
            if hidden:
                verb = "nu pot" if len(hidden) > 1 else "nu poate"
                why.append(f"{', '.join(f'„{n}”' for n in hidden)} {verb} ține capul întreg aici")
            if idle:
                why.append(f"{', '.join(f'„{n}”' for n in idle)} nu arată pe cine cântă")
            if len(hidden) + len(idle) == len(others):
                return f"{head}; {' și '.join(why)}"
        if k0 > 0 and cands[chosen[k0 - 1]].src.id == cd.src.id and not cands[chosen[k0 - 1]].virtual:
            return f"{head}; altfel cadrul real ar fi ținut peste {cfg['max_beats']} bătăi"
        return f"{head}; schimbă unghiul fără să piardă subiectul"

    def _role_text(self, role: str, phrase: str) -> str:
        if role == "open":
            return f"deschiderea: {phrase}"
        if role == "peak":
            return f"vârful, chiar când {CAUSE.get(self.m.get('kind', ''), 'vine vârful')}: {phrase}"
        hall = (float((self.m.get("score") or {}).get("reaction", 0) or 0) > 0
                or self.m.get("kind") == "crowd_roar")  # the hall is in the moment's score
        if role == "after":
            when = "la o bătaie după vârf" if getattr(self, "rhythmic_", True) else "imediat după vârf"
            if hall and getattr(self, "crowd_here", False):
                return f"{when}, sala răspunde: {phrase}"
            return f"{when}: {phrase}"
        if role == "build":
            return f"înaintea vârfului: {phrase}"
        if hall:
            return f"finalul, cât se liniștește sala: {phrase}"
        return f"finalul, după vârf: {phrase}"


def crop_keys(fr: rf.Framing) -> list[c.CropKey]:
    """The contract's crop keys of a framing (still stretches keep only their ends)."""
    return [c.CropKey(t=round(t, 3), cx=min(max(x, 0.0), 1.0), cy=min(max(y, 0.0), 1.0),
                      w=round(fr.w, 4)) for t, x, y in rf.compress(fr.keys)]


def crop_width(src: SourceInfo) -> float:
    """Width of a centred 9:16 crop, as a fraction of the source's width."""
    if not src.width or not src.height:
        return 0.3164
    return min(1.0, src.height * 9 / 16 / src.width)


def plan(inp: EditInput, cfg: dict | None = None) -> c.Edit:
    return Planner(inp, cfg).plan()


def regie_cuts(inp: EditInput) -> dict[str, list[float]]:
    """The director's cuts of every edited source (for checks)."""
    return Planner(inp).regie
