"""Subtitles on speech only (card A10, step 6): where the sound analysis (AST, A5)
hears speech for at least 2 seconds while the music is low, that stretch of the
clip goes through Whisper large-v3-turbo (mlx-whisper, MIT, the model from the
local Hugging Face cache, never downloaded here), with a time on every word.
Sung parts never get subtitles. The cues are shown in groups of 2-4 words, the
current word highlighted (`engine/render/text.py`).

Nothing here stops a clip: no model, no library, an empty or doubtful answer
means no subtitles, and the reason is returned.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import tempfile
import threading
from pathlib import Path

from engine.core import contract as c

REPO = "mlx-community/whisper-large-v3-turbo"
SPEECH_ON, MUSIC_LOW = 0.5, 0.30   # the A5 thresholds (engine/signals/analyze.py)
MIN_STRETCH_S = 2.0
PAD_S = 0.4                        # sound taken around the stretch (Whisper needs the edges)
MIN_PROB = 0.25                    # a word Whisper itself doubts is dropped
_LOCK = threading.Lock()


def stretches(conn: sqlite3.Connection, ref_id: str, offset_s: float, a: float, b: float
              ) -> list[tuple[float, float]]:
    """Show-time stretches of [a, b] with speech >= 0.5 and music < 0.30, at least 2 s,
    from the per-second AST values of the sound reference."""
    secs: dict[float, tuple[float, float]] = {}
    rows = conn.execute("SELECT source_t0, dt, data FROM signal_chunks WHERE source_id=? AND "
                        "source_t0 BETWEEN ? AND ?", (ref_id, a - offset_s - 5, b - offset_s + 5)).fetchall()
    for t0, dt, data in rows:
        d = json.loads(data)
        sp, mu = d.get("speech") or [], d.get("music") or []
        if dt < 0.5:
            continue
        for i, (s, m) in enumerate(zip(sp, mu)):
            if s is None or m is None:
                continue
            secs[round(t0 + i * dt + offset_s, 2)] = (float(s), float(m))
    out: list[tuple[float, float]] = []
    run: list[float] = []
    for t in sorted(secs):
        s, m = secs[t]
        if s >= SPEECH_ON and m < MUSIC_LOW and (not run or t - run[-1] <= 1.01):
            run.append(t)
            continue
        if run:
            out.append((run[0], run[-1] + 1.0))
        run = [t] if (s >= SPEECH_ON and m < MUSIC_LOW) else []
    if run:
        out.append((run[0], run[-1] + 1.0))
    # A14: speech before the music (a slate call, talk before the song) gets no subtitle:
    # a stretch counts only when the clip has had music before it
    heard = sorted(t for t, (_, m) in secs.items() if m >= MUSIC_LOW and t >= a - 1e-6)
    out = [(x, y) for x, y in out if heard and heard[0] < x]
    return [(max(x, a), min(y, b)) for x, y in out if min(y, b) - max(x, a) >= MIN_STRETCH_S]


def available() -> tuple[bool, str]:
    try:
        import mlx_whisper  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, f"mlx-whisper lipsește ({type(exc).__name__})"
    from huggingface_hub import try_to_load_from_cache
    got = try_to_load_from_cache(REPO, "config.json")
    if not isinstance(got, str):
        return False, "modelul Whisper nu e în cache-ul local"
    return True, ""


def transcribe(wav: Path, language: str | None = None) -> list[c.SubtitleWord]:
    """Words with times (seconds from the start of `wav`), from the local model only."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import mlx_whisper
    with _LOCK:  # one transcription at a time (one GPU)
        res = mlx_whisper.transcribe(str(wav), path_or_hf_repo=REPO, word_timestamps=True,
                                     language=language, condition_on_previous_text=False,
                                     no_speech_threshold=0.6, verbose=None)
    words: list[c.SubtitleWord] = []
    for seg in res.get("segments") or []:
        if seg.get("no_speech_prob", 0) > 0.8:
            continue
        for w in seg.get("words") or []:
            text = (w.get("word") or "").strip()
            if text and float(w.get("probability", 1.0)) >= MIN_PROB:
                words.append(c.SubtitleWord(start_s=round(float(w["start"]), 3),
                                            end_s=round(float(w["end"]), 3), text=text))
    return refine(words, wav)


def onsets(x, rate: int, hop_s: float = 0.01) -> list[float]:
    """Where the sound rises out of a pause: 10 ms frames whose level climbs above
    -38 dB of the loudest frame after at least 60 ms under -45 dB."""
    import numpy as np
    hop = int(rate * hop_s)
    n = len(x) // hop
    if n < 3:
        return []
    rms = np.sqrt(np.mean(np.square(x[: n * hop].reshape(n, hop)), axis=1)) + 1e-9
    db = 20 * np.log10(rms / rms.max())
    out, quiet = [], 0
    for i, v in enumerate(db):
        if v < -45:
            quiet += 1
        elif v > -38:
            if quiet >= 6 or (i == 0):
                out.append(i * hop_s)
            quiet = 0
    return out


def refine(words: list[c.SubtitleWord], wav: Path, early_s: float = 0.1) -> list[c.SubtitleWord]:
    """Whisper's word times are coarse (cross-attention: the words come as touching
    intervals, the first one from 0, the starts up to ~0.6 s early). A word's start
    moves to the first place inside its own interval where the sound rises out of a
    pause; a word with no such place keeps Whisper's time (speech without pauses
    between words: nothing moves)."""
    try:
        import soundfile as sf
        x, rate = sf.read(str(wav), dtype="float32")
        if x.ndim > 1:
            x = x.mean(axis=1)
    except Exception:  # noqa: BLE001
        return words
    ons = onsets(x, rate)
    out, last = [], -1.0
    for w in words:
        inside = [o for o in ons if w.start_s - early_s <= o < w.end_s and o > last + 0.05]
        st = inside[0] if inside else w.start_s
        st = max(st, last + 0.01)
        out.append(w.model_copy(update={"start_s": round(st, 3), "end_s": round(max(w.end_s, st + 0.05), 3)}))
        last = st
    return out


def cues(words: list[c.SubtitleWord], duration: float, most: int = 7, gap_s: float = 0.6
         ) -> list[c.SubtitleCue]:
    """Words into cue lines: a new line after `most` words or a pause of `gap_s`;
    every cue at least 0.5 s, inside the clip, no overlaps."""
    out: list[c.SubtitleCue] = []
    cur: list[c.SubtitleWord] = []

    def close():
        if not cur:
            return
        a = max(cur[0].start_s, out[-1].end_s if out else 0.0)
        b = min(max(cur[-1].end_s, a + 0.5), duration)
        if b - a < 0.5:  # at the clip's end: start a little earlier (never over the previous cue)
            a = max(b - 0.5, out[-1].end_s if out else 0.0)
        if b - a >= 0.5 - 1e-6:
            out.append(c.SubtitleCue(id=f"cue-{len(out) + 1}", start_s=round(a, 3), end_s=round(b, 3),
                                     text=" ".join(w.text for w in cur), words=list(cur)))
    for w in words:
        if w.start_s >= duration:
            break
        if cur and (len(cur) >= most or w.start_s - cur[-1].end_s > gap_s):
            close()
            cur = []
        cur.append(w)
    close()
    return out


def for_clip(ffmpeg: str, clean: Path, spans: list[tuple[float, float]], duration: float
             ) -> tuple[list[c.SubtitleCue], str]:
    """The cues of a clip: every stretch (seconds from the clip's start) transcribed from
    the clip's own sound. ([], reason) when there is nothing or it cannot be done; never raises."""
    if not spans:
        return [], "nicio porțiune vorbită de cel puțin 2 s fără muzică"
    try:
        ok, why = available()
        if not ok:
            return [], why
        words: list[c.SubtitleWord] = []
        with tempfile.TemporaryDirectory() as tmp:
            for a, b in spans:
                s, e = max(a - PAD_S, 0.0), min(b + PAD_S, duration)
                wav = Path(tmp) / f"s{a:.2f}.wav"
                subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{s:.3f}",
                                "-t", f"{e - s:.3f}", "-i", str(clean), "-vn", "-ac", "1", "-ar", "16000",
                                str(wav)], check=True, capture_output=True, timeout=30)
                for w in transcribe(wav):
                    st, en = w.start_s + s, w.end_s + s
                    if a - 0.2 <= st <= b + 0.2:
                        words.append(c.SubtitleWord(start_s=round(st, 3), end_s=round(en, 3), text=w.text))
    except Exception as exc:  # noqa: BLE001  no subtitles, never a lost clip
        return [], f"subtitrările nu au ieșit ({type(exc).__name__}: {exc})"[:200]
    if not words:
        return [], "Whisper nu a auzit cuvinte sigure"
    return cues(words, duration), ""
