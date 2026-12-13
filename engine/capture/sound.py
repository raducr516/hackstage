"""AS: the evening's sound (card AS, CONTRACT 0.18.0).

Every clip takes its sound from one recording, cut once over the whole clip, so the
picture cuts never move the sound. Which recording:
1. a sound input (a source with no picture: the desk mix from a file or a sound
   card), when its archive covers the clip's interval;
2. otherwise one camera, chosen by local measurement of its own sound: level,
   distortion (samples stuck at the top of the wave) and how much of it is noise.
   Distortion weighs most: festival phone footage is loud and often clipped, and a
   quieter clean camera sounds better than a loud broken one.

The choice is stable: it is kept in the evening's meta (`sound_choice`) and moves to
another camera only when that one measures clearly better (MARGIN points) on the same
interval, or when the chosen one does not cover the clip. Each change is a journal
line with the numbers in plain words. No sound leaves the laptop and no model hears it.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass

import numpy as np

from engine.core import db

RATE = 16000            # measured at this rate, mono and per channel peak
MAX_MEASURE_S = 40.0    # at most this much of the interval is decoded per camera
FRAME_S = 0.05          # short frames for the level and the noise floor
PILE_NEAR = 0.7         # a sample this close to the window's top (99.99th percentile) is at the top
FULL_SCALE = 0.989      # a sample at or above this (of full scale) is clipped
CLIP_WEIGHT = 10.0      # score points lost per percent of distorted samples
QUIET_DB = -38.0        # below this median level a camera starts losing points
MARGIN = 6.0            # the next camera must beat the current one by this much
SILENT_DB = -70.0


@dataclass
class Measure:
    level_db: float      # median short-frame level, dB of full scale
    peak_db: float
    clip_pct: float      # % of samples clipped or flat-topped
    noise_db: float      # the quiet floor (10th percentile of short frames)
    range_db: float      # loud (95th percentile) over the floor: how far the music stands out
    score: float

    def words(self) -> str:
        return (f"nivel {fmt(self.level_db)} dB, distorsiune {fmt(self.clip_pct, 2)}% din "
                f"eșantioane, muzica peste zgomot {fmt(self.range_db)} dB")

    def as_dict(self) -> dict:
        return {k: round(float(v), 3) for k, v in self.__dict__.items()}


def fmt(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def _db(x: float) -> float:
    return float(20 * np.log10(max(x, 1e-7)))


def flat_fraction(x: np.ndarray) -> float:
    """Fraction of samples that are clipped: at full scale, or piled up just under the
    window's own top (a limiter or a phone's clipped input, seen through its codec:
    the flat tops come back as a plateau with a ripple, so equal samples are not
    looked for). Clean music almost never sits near its own peak (well under 0.1 %
    of samples); a clipped recording does it on every loud beat."""
    if x.size == 0:
        return 0.0
    a = np.abs(x)
    top = float(np.percentile(a, 99.99))
    if top < 0.05:
        return 0.0
    hard = a >= FULL_SCALE
    near = a >= PILE_NEAR * top
    return float(np.count_nonzero(hard | near)) / float(x.size)


def stats(x: np.ndarray, rate: int = RATE) -> Measure:
    """`x`: samples in [-1, 1], shape (n,) or (n, channels)."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 2:
        clip = max(flat_fraction(x[:, i]) for i in range(x.shape[1]))
        mono = x.mean(axis=1)
    else:
        clip, mono = flat_fraction(x), x
    n = max(1, int(FRAME_S * rate))
    m = mono[: mono.size - mono.size % n].reshape(-1, n) if mono.size >= n else mono.reshape(1, -1)
    rms = np.sqrt(np.mean(np.square(m, dtype=np.float64), axis=1)) if m.size else np.zeros(1)
    frames = np.array([_db(v) for v in rms]) if rms.size else np.array([SILENT_DB])
    level = float(np.median(frames))
    floor = float(np.percentile(frames, 10))
    loud = float(np.percentile(frames, 95))
    peak = _db(float(np.abs(x).max()) if x.size else 0.0)
    pct = 100.0 * clip
    rng = loud - floor
    score = min(rng, 30.0) - CLIP_WEIGHT * pct - max(0.0, QUIET_DB - level) * 0.5
    if level < SILENT_DB:
        score -= 100.0
    return Measure(level, peak, pct, floor, rng, score)


def decode(conn, root, src, a: float, b: float) -> np.ndarray | None:
    """The source's own sound over [a, b] (show clock), from its archive."""
    from engine.capture.media import ffmpeg_bin
    from engine.render.clip import archive_span
    try:
        span = archive_span(conn, root, src, a, b)
    except Exception:  # noqa: BLE001  not (yet) in the archive
        return None
    # the archive keeps source time in its pts (-copyts), so the cut is on those
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error", "-copyts",
           "-i", "concat:" + "|".join(str(p) for p in span.files),
           "-ss", f"{max(0.0, span.src_start):.3f}", "-to", f"{span.src_end:.3f}",
           "-vn", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"]
    try:
        out = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=60).stdout
    except Exception:  # noqa: BLE001
        return None
    x = np.frombuffer(out, dtype=np.float32)
    if x.size < RATE:  # less than a second: nothing to judge
        return None
    return x[: x.size - x.size % 2].reshape(-1, 2)


def covers(conn, source_id: str, a: float, b: float) -> bool:
    from engine.edit.data import archive_spans
    return any(s <= a + 0.05 and e >= b - 0.05 for s, e in archive_spans(conn, source_id))


SOUND_ONLY = ("a", "audio")  # review AS no. 1: "audio" in evenings started before the fix


def _media(conn) -> dict[str, str]:
    """{source id: "av" or "a"}; a sound-only source is "a" whatever was stored."""
    return {r["id"]: ("a" if r["media"] in SOUND_ONLY else r["media"])
            for r in conn.execute("SELECT id, media FROM sources")}


def _usable(s) -> bool:
    return (getattr(s.capture_state, "value", s.capture_state) != "refused"
            and not getattr(s, "fill", False)  # AFE: fill footage never gives the sound
            and (s.sync_reference or getattr(s.sync_state, "value", s.sync_state) == "locked"))


def choose(ev, a: float, b: float, fallback: str, measure=None, record: bool = True) -> str:
    """The source whose sound the clip over [a, b] takes (see the module text).
    `measure(src, a, b) -> Measure | None` is injectable for tests. `record=False`:
    a first guess (before the clip's final bounds are known), not kept or said."""
    conn = ev.conn
    measure = measure or (lambda s, x, y: _measure(ev, s, x, y))
    media = _media(conn)
    sources = [s for s in ev.sources() if _usable(s)]
    prev = db.get_meta(conn, "sound_choice") or {}
    # 1. a sound input that covers the interval (the reference first, then the newest)
    inputs = [s for s in sources if media.get(s.id) == "a" and covers(conn, s.id, a, b)]
    inputs.sort(key=lambda s: (s.id != fallback, not s.sync_reference, -sources.index(s)))
    if inputs:
        s = inputs[0]
        if record and prev.get("source_id") != s.id:
            _record(ev, {"source_id": s.id, "name": s.name, "kind": "input",
                         "reason": "intrarea de sunet a serii (fără imagine) acoperă clipul",
                         "measures": {}}, a,
                    f"Sunetul clipurilor vine de acum de la intrarea de sunet „{s.name}”.")
        return s.id
    # 2. one camera, by its own sound
    cams = [s for s in sources if media.get(s.id) == "av" and s.has_audio is not False
            and covers(conn, s.id, a, b)]
    if not cams:
        return fallback
    if len(cams) == 1:  # AFE: nothing to choose between: no measure, no numbers to read out
        s = cams[0]
        if record and prev.get("source_id") != s.id:
            _record(ev, {"source_id": s.id, "name": s.name, "kind": "camera",
                         "reason": "singura cameră cu sunet care acoperă clipul", "measures": {}}, a,
                    f"Fără intrare de sunet: clipurile iau sunetul camerei „{s.name}”, singura "
                    "cameră cu sunet care acoperă clipul.")
        return s.id
    hi = min(b, a + MAX_MEASURE_S)
    got = {s.id: measure(s, a, hi) for s in cams}
    got = {k: v for k, v in got.items() if v is not None}
    if not got:
        cur = prev.get("source_id")
        return cur if cur in {s.id for s in cams} else fallback
    best = max(got, key=lambda k: got[k].score)
    cur = prev.get("source_id")
    if cur in got and best != cur and got[best].score < got[cur].score + MARGIN:
        best = cur  # not clearly better: keep the evening's sound where it is
    even = False
    if cur not in got and fallback in got and best != fallback \
            and got[best].score < got[fallback].score + MARGIN:
        best, even = fallback, True  # no clear winner: the camera the clock follows
    if best == cur or not record:
        return best
    name = {s.id: s.name for s in cams}
    m = got[best]
    others = "; ".join(f"„{name[k]}”: {v.words()}" for k, v in got.items() if k != best)
    if cur in got:
        why = (f"măsoară clar mai bine decât „{name[cur]}” ({m.words()}; "
               f"„{name[cur]}”: {got[cur].words()})")
    elif cur:
        why = f"camera de până acum nu acoperă clipul; {m.words()}"
    elif even or (len(got) > 1 and max(v.score for v in got.values())
                  - min(v.score for v in got.values()) < MARGIN):
        why = (f"camerele sună la fel de bine (diferențe sub {fmt(MARGIN, 0)} puncte), deci "
               f"rămâne camera după care merge ceasul serii; {m.words()}"
               + (f"; celelalte: {others}" if others else ""))
    else:
        why = m.words() + (f"; celelalte: {others}" if others else "")
    if m.clip_pct > 0.5:
        why += "; toate camerele sunt distorsionate, aceasta cel mai puțin"
    text = (f"Fără intrare de sunet: clipurile iau sunetul camerei „{name[best]}”, "
            f"pe tot clipul, oricâte tăieturi are imaginea. De ce: {why}.")
    _record(ev, {"source_id": best, "name": name[best], "kind": "camera", "reason": why,
                 "measures": {k: v.as_dict() for k, v in got.items()}}, a, text)
    return best


def _measure(ev, src, a: float, b: float) -> Measure | None:
    x = decode(ev.conn, ev.root, src, a, b)
    return None if x is None else stats(x)


def _record(ev, choice: dict, t: float, text: str) -> None:
    """Kept in the meta and said in the journal. The edit gathers its data inside a
    read snapshot (`edit.data.make_edit`), which cannot become a write: the record
    then goes through a connection of its own."""
    import json
    choice = {**choice, "since_t": round(float(t), 3)}
    line = {"t": ev.now_t(), "kind": "system", "source_id": choice["source_id"], "text": text,
            "values": {}, "confidence": 1.0}
    own = ev.conn.in_transaction
    conn = db.connect(db.evening_path(ev.root)) if own else ev.conn
    try:
        with db.write(conn):
            db.set_meta(conn, "sound_choice", choice)
            conn.execute("INSERT INTO journal(data) VALUES (?)", (json.dumps(line),))
    finally:
        if own:
            conn.close()


def current(conn) -> dict | None:
    """CONTRACT 0.18.0 `State.sound`: what gives the evening's sound now."""
    got = db.get_meta(conn, "sound_choice")
    if isinstance(got, dict) and got.get("source_id"):
        return {k: got.get(k) for k in ("source_id", "name", "kind", "reason", "since_t")}
    ref = conn.execute("SELECT id, data, media FROM sources WHERE sync_reference=1").fetchone()
    if ref is None:
        return None
    import json
    name = json.loads(ref["data"]).get("name", ref["id"])
    if ref["media"] in SOUND_ONLY:
        return {"source_id": ref["id"], "name": name, "kind": "input",
                "reason": "intrarea de sunet a serii (fără imagine)", "since_t": 0.0}
    return {"source_id": ref["id"], "name": name, "kind": "camera",
            "reason": "încă nemăsurat: sunetul după care merge ceasul serii", "since_t": 0.0}
