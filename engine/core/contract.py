"""The contract between engine modules and the interface.

CONTRACT.md describes these models in words; this file is the source of truth
for field names and types. Every fixture in fixtures/ validates against it.

Time convention: every `*_t` field is show-clock time in seconds (float).
show_t = source_t + source.offset_s. Wall-clock fields (`*_at`) are ISO-8601
strings with timezone.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT_VERSION = "0.20.0"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


# ---------------------------------------------------------------- enums


class InputKind(str, Enum):
    file = "file"
    device = "device"
    stream_url = "stream_url"


class Angle(str, Enum):
    wide = "wide"
    medium = "medium"
    closeup = "closeup"
    crowd = "crowd"
    aerial = "aerial"  # 0.5.0: „aerian” (dronă, macara)
    other = "other"  # 0.5.0: „altceva” (cadru negru, grafică); nu intră în montaj
    broadcast = "broadcast"  # „transmisie”: a source that is already edited
    unknown = "unknown"


class Rights(str, Enum):
    own = "own"  # „al nostru”
    written_consent = "written_consent"  # „cu acord scris”
    organizer_preview = "organizer_preview"  # „material organizator: doar previzualizare”


class SyncState(str, Enum):
    searching = "searching"  # „caută”
    locked = "locked"  # „prinsă”
    lost = "lost"  # „pierdută”


class CaptureState(str, Enum):
    idle = "idle"
    starting = "starting"
    running = "running"
    ended = "ended"  # source file reached its end
    failed = "failed"
    refused = "refused"  # rejected at start (VFR, AV1, no audio...)


class RegionKind(str, Enum):
    promo_band = "promo_band"
    logo = "logo"
    other = "other"


class JournalKind(str, Enum):
    sound = "sound"  # „sunet”: crowd, applause, cheering
    music = "music"  # „muzică”: beats, drops, tempo
    scene = "scene"  # „scenă”: shots, people, light
    speech = "speech"  # „vorbă”
    marker = "marker"  # „marcaj”: the „Asta!” button
    system = "system"  # „sistem”: process events, gaps, errors


class MomentStatus(str, Enum):
    detected = "detected"  # „detectată”
    pending = "pending"  # „în așteptare”
    ready = "ready"  # „gata”
    edited = "edited"  # „montată”
    expired = "expired"  # „expirată”
    dropped = "dropped"  # „lăsată”


class MomentOrigin(str, Enum):
    editor = "editor"  # Redactorul (Claude)
    local = "local"  # local scoring
    marker = "marker"  # „Asta!” from the phone
    chat = "chat"


class ClipStatus(str, Enum):
    rendering = "rendering"  # „se randează”
    ready = "ready"  # „gata”
    review = "review"  # „de văzut”
    approved = "approved"  # „aprobat”
    rejected = "rejected"  # „respins”
    sent = "sent"  # „trimis”


class ProcessName(str, Enum):
    capture = "capture"
    analysis = "analysis"
    brain = "brain"
    render = "render"
    server = "server"


class ProcessState(str, Enum):
    idle = "idle"
    running = "running"
    stopped = "stopped"
    failed = "failed"


class ClockMode(str, Enum):
    example = "example"  # replaying fixtures
    live = "live"


class EditorMode(str, Enum):
    local = "local"  # local scoring only, no API calls (D8 without „da”)
    recorded = "recorded"  # recorded answers
    live = "live"  # real API calls


# ---------------------------------------------------------------- shared pieces


class Region(Model):
    """Rectangle in normalised source coordinates (0..1, origin top-left)."""

    kind: RegionKind
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)
    label: str = ""


class Interval(Model):
    start_t: float
    end_t: float

    @model_validator(mode="after")
    def _ordered(self):
        if self.end_t < self.start_t:
            raise ValueError("end_t < start_t")
        return self


# ---------------------------------------------------------------- core objects


class Source(Model):
    id: str
    name: str
    input_kind: InputKind
    uri: str
    angle: Angle
    rights: Rights
    start_position_s: float = Field(ge=0, description="where playback starts in the source")
    offset_s: float = Field(description="show_t = source_t + offset_s")
    sync_confidence: float = Field(
        ge=0, description="sync peak ratio (main correlation peak / next one); >= 4 locks")
    sync_state: SyncState
    sync_reference: bool = False  # 0.4.0: this source's sound is the show clock
    avoid_regions: list[Region] = []
    capture_state: CaptureState
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool = True
    message: str = ""  # Romanian, shown when refused or failed
    proxy_url: str | None = None  # HLS playlist of the small copy, relative to the server
    # 0.10.0 (A8U): a separate camera, one continuous shot (no director's cuts); its
    # angle is labelled every 2 s and may change when the camera zooms or turns
    continuous: bool = False
    # 0.19.0 (AF): fill footage, a take that shares no sound with the evening (another
    # moment, or no sound track): never aligned on sound, used only for short cutaways
    # over the main take's sound; `recorded_at` is the file's own recording time (ISO)
    fill: bool = False
    recorded_at: str | None = None
    # 0.19.0 (AF): the picture was measured flat (log) and is corrected at render
    picture_corrected: bool = False


class SegmentTrack(str, Enum):
    archive = "archive"  # stream copy, ~2 s (2-5 s, cut on keyframes); clips cut from here
    proxy = "proxy"  # 640 px, 25 fps, 1 s; analysis and display
    audio = "audio"  # 16 kHz mono WAV, 2 s; analysis only


class Segment(Model):
    source_id: str
    index: int = Field(ge=0)
    start_t: float
    end_t: float
    file: str
    track: SegmentTrack = SegmentTrack.archive


class Shot(Interval):
    """A coverage interval of one source, the unit the edit chooses from."""

    id: str
    source_id: str
    angle: Angle
    confidence: float = Field(ge=0, le=1)
    thumbnail: str | None = None
    open: bool = False  # 0.5.0: the source's current shot, still growing (shot.updated)


class JournalLine(Model):
    """Append-only. `seq` grows strictly."""

    seq: int = Field(ge=0)
    t: float
    kind: JournalKind
    source_id: str | None = None
    angle: Angle | None = None
    text: str  # short, Romanian
    values: dict[str, float] = {}
    confidence: float = Field(ge=0, le=1)
    # 0.6.0: a line about a source's sound or picture keeps the source time it
    # happened at; `t` is then source_t + the source's offset now (resolved on read)
    source_t: float | None = None


class ScoreParts(Model):
    """Plan 6.5: 25 + 25 + 20 + 15 + 15 = 100. From 0.10.0 (A8U) the maxima of a
    moment are in `Moment.score_max`: without a measurable audience the 15 points
    of the reaction go to the other four parts (x 100/85), so a part may pass
    its usual maximum. 0.11.0 (review A8U, no. 1): the maxima depend on the
    profile's weights (UGC: hook 30, reaction 20; without an audience hook 37.5,
    strength 31.25), so a part is bounded here only by 0..100 and `Moment`
    checks every part against its own `score_max`."""

    hook: float = Field(ge=0, le=100)  # primele două secunde
    strength: float = Field(ge=0, le=100)  # forța momentului
    clarity: float = Field(ge=0, le=100)  # se înțelege fără context
    reaction: float = Field(ge=0, le=100)  # reacția sălii
    quality: float = Field(ge=0, le=100)  # imagine și sunet

    @property
    def total(self) -> float:
        return self.hook + self.strength + self.clarity + self.reaction + self.quality


class Moment(Model):
    id: str
    kind: str  # e.g. drop, singalong, crowd_roar, speech, marker
    start_t: float
    peak_t: float
    end_t: float
    status: MomentStatus
    subject: str = ""
    score: ScoreParts
    score_total: float = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    reason: str  # one sentence, Romanian
    top_text: str = ""
    post_text: str = ""
    safety_flags: list[str] = []
    origin: MomentOrigin
    created_at: str
    # 0.10.0 (A8U): the maximum of every part for this moment (sum 100). With a
    # measurable audience 25/25/20/15/15; without one the reaction's 15 points
    # are spread over the other four (29.41/29.41/23.53/0/17.65)
    score_max: "ScoreWeights | None" = None
    # 0.10.0: True = the evening has a measurable audience (the reaction counts);
    # False = none so far (the reaction is 0 and its points are redistributed)
    hall_measured: bool | None = None

    @model_validator(mode="after")
    def _consistent(self):
        if not (self.start_t <= self.peak_t <= self.end_t):
            raise ValueError("need start_t <= peak_t <= end_t")
        if abs(self.score.total - self.score_total) > 0.01:
            raise ValueError("score_total must equal the sum of score parts")
        mx = self.score_max or ScoreWeights()
        if abs(mx.total - 100.0) > 0.05:
            raise ValueError("score_max must sum to 100")
        for k in ("hook", "strength", "clarity", "reaction", "quality"):
            if getattr(self.score, k) > getattr(mx, k) + 0.01:
                raise ValueError(f"score.{k} is over its maximum")
        return self


class ScoreWeights(Model):
    hook: float = 25
    strength: float = 25
    clarity: float = 20
    reaction: float = 15
    quality: float = 15

    @property
    def total(self) -> float:
        return self.hook + self.strength + self.clarity + self.reaction + self.quality


class ProfileRules(Model):
    weights: ScoreWeights
    ready_min_score: float = 70
    ready_min_confidence: float = 0.6
    edit_min_score: float = 50
    min_len_s: float
    max_len_s: float
    target_len_s: float
    borrowed_shots: bool

    @model_validator(mode="after")
    def _lengths(self):
        if not (self.min_len_s <= self.target_len_s <= self.max_len_s):
            raise ValueError("need min_len_s <= target_len_s <= max_len_s")
        return self


class Profile(Model):
    id: str
    name: str
    rules: ProfileRules
    style: dict[str, Any] | None = None  # A10: see `engine/render/text.py` (STYLE_KEYS) and CONTRACT.md


class CropKey(Model):
    """Crop centre and width in normalised source coordinates at show time t."""

    t: float
    cx: float = Field(ge=0, le=1)
    cy: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)


class Cut(Interval):
    """One cut of the edit. start_t/end_t are its place in the clip, on the show
    clock. The picture is the source at the same show time, except for a borrowed
    cut, whose picture starts at picture_start_t (0.8.0)."""

    source_id: str
    angle: Angle
    beats: float = Field(ge=0)
    borrowed: bool = False  # taken from outside the moment window
    crop: list[CropKey] = []
    visibility: float = Field(ge=0, le=1, description="how visible the subject is")
    reason: str = ""
    picture_start_t: float | None = None  # 0.8.0: borrowed cut: where its picture starts
    offset_s: float | None = None  # 0.8.0: the source's offset when the edit was made
    # 0.11.0 (A9): the virtual camera: a tighter framing of the same shot (same source,
    # same time), never moved in time; `zoom` is its magnification over the standard
    # 9:16 crop (1 = the standard crop, full height). `crop` is the trajectory: keys
    # every 0.2 s where the crop moves (a still framing keeps its two ends), drawn as
    # straight lines between keys; `w` is constant within a cut.
    virtual: bool = False
    zoom: float = Field(default=1.0, ge=1.0, le=4.0)
    # 0.12.0 (A9T, calmer cuts): `shot` numbers the shots of the clip (from 1); the
    # pieces of one held shot share it, and between them nothing is cut: the virtual
    # camera moves instead (`move`: a slow push-in or pull-out of at least two
    # seconds, `crop[].w` changes along it). `transition` is how the shot starts:
    # a straight cut, or a short dissolve of `transition_frames` output frames on a
    # slow passage.
    shot: int | None = None
    move: Literal["push_in", "pull_out"] | None = None
    transition: Literal["cut", "dissolve"] = "cut"
    transition_frames: int = Field(default=0, ge=0, le=30)
    # 0.12.0 (A9T, the wider framing): the face cannot be held whole in the 9:16
    # window and nothing can replace the shot: a wider window of the same frame (crop
    # `w` up to 1, the full width, full height) is shown over a blurred and darkened
    # copy of that frame filling the 9:16 picture; `widened_reason` says why
    widened: bool = False
    widened_reason: str = ""


EDIT_EPS = 0.001  # s: cut boundaries are shared exactly (rounded to the millisecond)


class Edit(Model):
    """„Montajul”."""

    id: str
    moment_id: str
    profile_id: str
    tempo_bpm: float | None = None  # None = no rhythm, cuts on seconds
    clip_start_t: float
    clip_end_t: float
    audio_source_id: str
    cuts: list[Cut]

    @model_validator(mode="after")
    def _cuts_cover(self):
        """The cuts cover [clip_start_t, clip_end_t] exactly: at least one cut, each
        longer than one output frame, neighbours sharing their boundary (no gap,
        no overlap beyond 1 ms). Backlog A0 no. 5: 50 ms used to pass, more than
        a frame at 30 fps."""
        if self.clip_end_t <= self.clip_start_t:
            raise ValueError("empty clip")
        if not self.cuts:
            raise ValueError("an edit needs at least one cut")
        if abs(self.cuts[0].start_t - self.clip_start_t) > EDIT_EPS:
            raise ValueError("first cut must start at clip_start_t")
        if abs(self.cuts[-1].end_t - self.clip_end_t) > EDIT_EPS:
            raise ValueError("last cut must end at clip_end_t")
        for a, b in zip(self.cuts, self.cuts[1:]):
            if abs(a.end_t - b.start_t) > EDIT_EPS:
                raise ValueError("cuts must be contiguous (no gap, no overlap)")
        for x in self.cuts:
            if x.end_t - x.start_t < 1 / 30:
                raise ValueError("a cut must last at least one output frame")
        return self


class ClipFiles(Model):
    clean: str | None = None  # without the text layer
    final: str | None = None
    poster: str | None = None


class ClipTexts(Model):
    top_text: str = ""
    post_text: str = ""
    name_band: str = ""
    # 0.14.0 (A10): who wrote the top text: "claude" (the Redactor, through the API),
    # "local" (what the application knows: the moment's text, the song, the event)
    # or "person" (corrected in Subtitrări); `top_local` is the local text, kept
    top_origin: str = ""
    top_local: str = ""


class SubtitleWord(Model):
    """A10: one word of a subtitle cue, seconds from the clip's start."""
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    text: str


class SubtitleCue(Model):
    """A10 (0.14.0): a subtitle line on a spoken stretch, seconds from the clip's start;
    `end_s - start_s >= 0.5`, sorted, no overlaps (the end is excluded)."""
    id: str = ""
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    text: str
    words: list[SubtitleWord] = []


class TextLayout(Model):
    """A10 (0.14.0): where the text layer put the top text, and why."""
    top_slot: str  # "top" (under the reserved top band), "low" (above the name band), "per_cut"
    top_size_px: int
    top_lines: int
    per_cut: list[str] = []         # the slot of every cut when it changes between cuts
    faces_known: bool = True        # False: head positions estimated (no detections)
    covered_faces: list[int] = []   # cuts where no place avoided every head (should be empty)
    covers: list[int] = []          # cuts where a region to avoid (logo, band) is covered


class JudgeVerdict(str, Enum):
    """AW: the last word on an automatic clip (engine/judge)."""
    good = "good"  # „bun”
    redo = "redo"  # „de refăcut”
    unchecked = "unchecked"  # „necontrolat”


class ReplacedCut(Model):
    """AW: a cut of the first plan that the redo could not use as it was."""
    index: int = Field(ge=0)  # in the first edit's cuts (from 0)
    source_id: str | None = None
    start_t: float
    end_t: float
    reason: str  # Romanian, the judge's reasons for this cut


class ClipJudge(Model):
    """AW (0.13.0): the last word, on a clip of the automatic road (null on a clip
    made on demand, and on clips from before 0.13.0)."""
    verdict: JudgeVerdict
    reason: str  # one Romanian sentence for the badge
    reasons: list[str] = []  # „Cadrul 2 (cam3, 2,2–6,0 s): …”, ready to show
    replace_cuts: list[int] = []  # cuts of THIS clip's edit the judge objected to (from 0)
    replaced: list[ReplacedCut] = []  # attempt 2: the first plan's cuts that were replaced
    attempt: int = Field(default=1, ge=1, le=2)  # 2: judged after one redo
    first_verdict: JudgeVerdict | None = None  # attempt 2: what the first judgement said
    first_reasons: list[str] = []  # attempt 2: the first judgement's reasons
    model: str | None = None
    elapsed_s: float = Field(default=0.0, ge=0)  # the judge's own time (both attempts summed)
    cost_usd: float = Field(default=0.0, ge=0)
    checked_at: str  # wall clock, ISO 8601


class ClipJudged(Model):
    """AW (0.13.0): payload of `clip.judged`, sent at every judgement, also the
    first one of a clip that is redone (then `clip_id` is null: no clip yet)."""
    moment_id: str
    edit_id: str
    clip_id: str | None = None
    judge: ClipJudge


class Clip(Model):
    id: str
    moment_id: str | None = None  # null for a clip made on demand (A2)
    edit_id: str | None = None  # null for a clip made on demand (A2)
    source_id: str | None = None  # on-demand clip: the one source it is cut from
    start_t: float | None = None  # on-demand clip: the interval on the show clock
    end_t: float | None = None
    profile_id: str
    style_id: str
    files: ClipFiles
    status: ClipStatus
    rights: Rights
    texts: ClipTexts
    duration_s: float = Field(gt=0)
    width: int = 1080
    height: int = 1920
    # 0.14.0 (A10, review 19:00): the clip keeps its sources' frame rate (the source with
    # the most screen time), e.g. 23.976024 for 24000/1001; 30 on clips from before
    fps: float = 30.0
    timings_s: dict[str, float] = {}  # e.g. cut, reframe, text, total, latency
    created_at: str
    # AW (0.13.0): the last word; timings_s gains `judge` (seconds, both attempts) and
    # `redo` (seconds of the second plan and render) when there was one
    judge: ClipJudge | None = None
    # A10 (0.14.0): the text layer. `text_rev` grows by one at every new text layer
    # (style or text change); `text_state` is "idle", "rendering" or "failed"
    # (`text_error` then says why, in Romanian; the previous final.mp4 stays)
    subtitles: list[SubtitleCue] = []
    text_rev: int = 0
    text_state: str = "idle"
    text_error: str | None = None
    text_layout: TextLayout | None = None
    # 0.16.0 (A11, note C4): why the clip is "de văzut" (`review`), whole, in Romanian
    # (the moment's score or confidence under the profile's threshold, or the last word);
    # null for a clip that is not `review`
    review_reason: str | None = None
    # 0.20.0 (A15): a backup clip from a rehearsal, put in the queue at the demo's start
    # (label „de la repetiție”); its moment and edit are not in this evening
    rehearsal: bool = False


# ---------------------------------------------------------------- data for the interface


class Beats(Model):
    source_id: str
    window: Interval
    tempo_bpm: float | None
    beats: list[float]
    downbeats: list[float] = []
    no_rhythm: list[Interval] = []


class SignalSeries(Model):
    name: str  # e.g. loudness, crowd, cheer, motion, light, flash, warm, potential
    unit: str = ""
    source_id: str | None = None  # 0.5.0: video signals are per source; None = the evening
    t0: float
    dt: float = Field(gt=0)
    values: list[float]


class Signals(Model):
    series: list[SignalSeries]  # „potential” is the moment-potential curve


class ChatRequest(Model):
    id: str
    text: str
    clip_id: str | None = None
    moment_id: str | None = None
    created_at: str


class ChatReply(Model):
    request_id: str
    text: str
    action: Literal["recut", "restyle", "retext", "new_moment", "none"]
    clip_id: str | None = None  # resulting clip, if any
    status: Literal["working", "done", "failed"]
    created_at: str


class Chat(Model):
    requests: list[ChatRequest] = []
    replies: list[ChatReply] = []


class Cost(Model):
    mode: EditorMode
    spent_usd: float = Field(ge=0)
    spent_last_hour_usd: float = Field(ge=0)
    cap_total_usd: float = Field(ge=0)
    cap_hour_usd: float = Field(ge=0)
    calls: int = Field(ge=0)
    # AW (0.13.0): the one ledger. `spent_usd` and `spent_last_hour_usd` are the whole
    # project's spend (every evening of this copy; the cap applies to it); `calls` and
    # the two fields below are this evening's paid requests only
    requests_total: int = Field(default=0, ge=0)
    evening_spent_usd: float = Field(default=0.0, ge=0)
    evening_by_use: dict[str, float] = Field(default_factory=dict)  # editor | vision | judge
    # 0.20.0 (A15): no internet, or a call slower than 20 s: the evening goes on with the
    # answers recorded at a rehearsal (else the local decision); `mode` is then "recorded"
    # and `offline_reason` says why, in Romanian, for the top bar
    offline: bool = False
    offline_reason: str | None = None
    offline_since: str | None = None


class ProcessStatus(Model):
    name: ProcessName
    state: ProcessState
    pid: int | None = None
    heartbeat_at: str | None = None
    lag_s: float | None = None
    message: str = ""
    restarts: int = 0  # 0.17.0 (A13): times the supervisor restarted it this evening


class Figures(Model):
    """„Cifrele serii”."""

    sources: int = 0
    shots: int = 0
    journal_lines: int = 0
    moments: int = 0
    clips_ready: int = 0
    clips_review: int = 0
    clips_approved: int = 0
    journal_lag_s: float | None = None
    median_clip_latency_s: float | None = None
    median_render_s: float | None = None
    # 0.17.0 (A13): the long run's figures, from the evening's own records
    # (engine/core/figures.py; "per hour" = per hour of show time, cost per wall hour)
    show_s: float | None = None
    clips_per_hour: float | None = None
    clips_per_hour_first_pass: float | None = None  # playlist: until its second pass starts
    p90_clip_latency_s: float | None = None
    capture_lost_s: float | None = None
    missing_segments: int | None = None
    work_per_clip_first_10min_s: float | None = None
    work_per_clip_last_10min_s: float | None = None
    claude_usd_per_hour: float | None = None
    claude_usd_per_clip: float | None = None
    restarts: dict[str, int] = {}  # by process: capture, sync, shots, audio, brain, render, server


class ShowClock(Model):
    mode: ClockMode
    now_t: float
    speed: float = Field(gt=0)  # 1 or 4
    started_at: str
    # 0.12.0 (A9T, asked by B): the evening's name, the preset's `name`; null when
    # no evening has started yet
    name: str | None = None


# ---------------------------------------------------------------- uploads (A12)
# 0.12.0: shapes. 0.15.0 (A12): the engine exists; the desktop button is
# "Adaugă o cameră", a camera can be removed (DELETE /api/sources/<id>, `source.removed`)
# and an upload dismissed (DELETE /api/uploads/<id>, `upload.removed`).


class UploadOrigin(str, Enum):
    desktop = "desktop"  # "Adaugă o cameră" in the Montaj workspace (0.15.0)
    phone = "phone"  # "Trimite o filmare" on the phone page


class UploadStatus(str, Enum):
    uploading = "uploading"  # the file is arriving (upload.progress)
    checking = "checking"  # received; codec, sound, frame rate are checked
    aligning = "aligning"  # its sound is searched in the evening's archive (A3)
    aligned = "aligned"  # found on the evening clock (offset, confidence)
    same_picture = "same_picture"  # the same picture as an existing source
    refused = "refused"  # cannot be used; the reason is in `message`
    added = "added"  # became a source (`source_id`) and a candidate of the edit


class Upload(Model):
    id: str  # upload-0001
    origin: UploadOrigin
    file_name: str
    name: str  # shown name, e.g. "Telefonul lui Andrei"
    angle: Angle = Angle.unknown
    rights: Rights
    bytes_total: int | None = Field(default=None, ge=0)
    bytes_received: int = Field(default=0, ge=0)
    status: UploadStatus
    duration_s: float | None = Field(default=None, ge=0)
    start_t: float | None = None  # where it falls on the evening clock, once aligned
    end_t: float | None = None
    offset_s: float | None = None  # show_t = source_t + offset_s, as for a Source
    confidence: float | None = Field(default=None, ge=0)  # as Source.sync_confidence
    same_as_source_id: str | None = None
    similarity: float | None = Field(default=None, ge=0, le=1)  # CLIP, aligned frames
    source_id: str | None = None  # the source it became (status `added`)
    sound_input: bool = False  # 0.18.0 (AS): a file with no picture, added as the evening's sound
    fill: bool = False  # 0.19.0 (AFE): no sound shared with the evening: added as fill footage
    message: str = ""  # Romanian, shown as is
    created_at: str


class UploadProgress(Model):
    upload_id: str
    bytes_received: int = Field(ge=0)
    bytes_total: int | None = Field(default=None, ge=0)


class UploadRequest(Model):
    """Body of POST /api/uploads (JSON), before the file itself is sent."""

    origin: UploadOrigin
    file_name: str
    bytes_total: int = Field(gt=0)
    name: str | None = None
    angle: Angle = Angle.unknown
    rights: Rights | None = None  # required from the desktop; the phone sends `own`


class UploadAccepted(Model):
    """Answer of POST /api/uploads: where to PUT the file."""

    upload_id: str
    put_url: str  # /api/uploads/<id>/file
    max_bytes: int


class SourceRemoved(Model):
    """0.15.0: data of `source.removed` and the answer of DELETE /api/sources/<id>."""

    source_id: str


class UploadRemoved(Model):
    """0.15.0: data of `upload.removed` and the answer of DELETE /api/uploads/<id>."""

    upload_id: str


class SoundKind(str, Enum):
    input = "input"  # „intrarea de sunet”: a source with no picture (desk mix, sound card)
    camera = "camera"  # „sunetul unei camere”: no sound input, the best-sounding camera


class EveningSound(Model):
    """0.18.0 (AS): the recording that gives the clips their sound (one per clip,
    over the whole clip, whatever the picture cuts)."""
    source_id: str
    name: str
    kind: SoundKind
    reason: str = ""  # Romanian, shown as is: why this one, with the numbers
    since_t: float = 0.0  # show time of the last change


class State(Model):
    """Everything the interface needs, as returned by GET /api/state."""

    contract_version: str
    clock: ShowClock
    sources: list[Source]
    segments: list[Segment] = []
    shots: list[Shot]
    journal: list[JournalLine]
    moments: list[Moment]
    edits: list[Edit]
    clips: list[Clip]
    profiles: list[Profile]
    beats: list[Beats]
    signals: Signals
    chat: Chat
    cost: Cost
    processes: list[ProcessStatus]
    figures: Figures
    uploads: list[Upload] = []  # 0.12.0; filled in live since 0.15.0 (A12)
    sound: EveningSound | None = None  # 0.18.0 (AS): what gives the clips their sound


# ---------------------------------------------------------------- WebSocket and errors

EVENT_PAYLOADS: dict[str, type[BaseModel] | None] = {
    "hello": State,  # first message on connect: full snapshot
    "clock": ShowClock,
    "source.updated": Source,
    "segment.added": Segment,
    "shot.added": Shot,
    "shot.updated": Shot,
    "journal.appended": JournalLine,
    "moment.created": Moment,
    "moment.updated": Moment,
    "edit.created": Edit,
    "clip.created": Clip,
    "clip.updated": Clip,
    "beats.updated": Beats,
    "signals.appended": Signals,
    "chat.reply": ChatReply,
    "chat.request": ChatRequest,  # 0.16.0 (A11): a request as the server wrote it
    "cost.updated": Cost,
    "process.updated": ProcessStatus,
    "figures.updated": Figures,
    # 0.12.0, planned (A12): uploads of an added angle or of a phone recording
    "upload.created": Upload,
    "upload.progress": UploadProgress,
    "upload.updated": Upload,
    "upload.aligned": Upload,
    "upload.same_picture": Upload,
    "upload.refused": Upload,
    "clip.judged": ClipJudged,  # 0.13.0 (AW)
    "source.removed": SourceRemoved,  # 0.15.0 (A12)
    "upload.removed": UploadRemoved,  # 0.15.0 (A12)
    "error": None,  # data is ErrorBody
}

EventType = Literal[
    "hello", "clock", "source.updated", "segment.added", "shot.added", "shot.updated",
    "journal.appended", "moment.created", "moment.updated", "edit.created",
    "clip.created", "clip.updated", "beats.updated", "signals.appended",
    "chat.reply", "cost.updated", "process.updated", "figures.updated", "error",
    "upload.created", "upload.progress", "upload.updated", "upload.aligned",
    "upload.same_picture", "upload.refused",
    "clip.judged",  # 0.13.0 (AW)
    "source.removed", "upload.removed",  # 0.15.0 (A12)
    "chat.request",  # 0.16.0 (A11)
]


class ErrorBody(Model):
    code: str  # machine code, snake_case english
    message: str  # Romanian, shown to the user
    details: dict[str, Any] = {}


class ErrorResponse(Model):
    error: ErrorBody


class Event(Model):
    type: EventType
    seq: int = Field(ge=0)
    t: float  # show clock when emitted
    data: dict[str, Any]

    def payload(self) -> BaseModel:
        cls = EVENT_PAYLOADS[self.type] or ErrorBody
        return cls.model_validate(self.data)
