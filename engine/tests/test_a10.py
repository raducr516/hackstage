"""Block A10: styles, the text layer, the top text, the change of style or text."""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

from engine.core import claude
from engine.core import contract as c
from engine.core import db
from engine.render import text as T
from engine.render import toptext
from engine.render.fonts import font
from engine.render.tools import check_render_tools
from engine.tests.test_aw import FakeClient, live  # noqa: F401  (fixture)

LONG = "Țărușul și ăla din spate își șoptesc: în sfârșit, refrenul!"  # 59 characters
BAND = "Before You Accuse Me · cinestudy, sesiune live"


def _frame(ass: str, tmp: Path, t: float = 1.0) -> np.ndarray:
    """The layer alone, burnt over a black 1080 x 1920 frame, as grey levels."""
    (tmp / "l.ass").write_text(ass, encoding="utf-8")
    raw = subprocess.run(
        [check_render_tools(), "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=3:r=30",
         "-vf", f"subtitles=f={tmp / 'l.ass'}:fontsdir={T.FONTS_DIR}", "-ss", str(t), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1920, 1080)


def _lit_box(img: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(img > 24)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


@pytest.mark.parametrize("style_id", ["label", "ugc"])
def test_no_text_in_the_reserved_zones_and_60_chars_in_3_lines(style_id, tmp_path):
    st = T.style_of(style_id)
    texts = c.ClipTexts(top_text=LONG, name_band=BAND)
    for heads in ([], [(300, 200, 800, 700)]):  # free top; a head under the top band
        lay = T.layout(st, texts, "organizer_preview", 3.0, [T.CutView(0, 3, heads=heads)],
                       [c.SubtitleCue(start_s=0.5, end_s=2.5, text="Mulțumim frumos, București, sunteți minunați!")])
        assert 1 <= lay.info.top_lines <= 3 and lay.info.covered_faces == []
        assert lay.info.top_slot == ("top" if not heads else "low")
        L, Tp, R, B = T.safe_box(st)
        for (x0, y0, x1, y1) in lay.boxes:  # the computed boxes
            assert L - 1 <= x0 and x1 <= R + 1 and Tp - 1 <= y0 and y1 <= B + 1, (x0, y0, x1, y1)
        x0, y0, x1, y1 = _lit_box(_frame(T.ass_document(lay), tmp_path))  # the burnt pixels
        assert x0 >= L - 4 and x1 <= R + 4 and y0 >= Tp - 4 and y1 <= B + 4, (x0, y0, x1, y1)


def test_romanian_letters_are_in_every_font_and_comma_below():
    for name in ("Archivo-SemiBold.ttf", "Archivo-ExtraBold.ttf", "ArchivoBlack-Regular.ttf"):
        f = font(name)
        assert f.has("șțăîâȘȚĂÎÂ"), name
        assert f.width("ș", 50) > 0 and f.family.startswith("Archivo")
    assert (T.FONTS_DIR / "OFL.txt").is_file() and (T.FONTS_DIR / "OFL-ArchivoBlack.txt").is_file()


@pytest.mark.parametrize("style_id", ["label", "ugc"])
def test_the_ai_mark_is_in_both_styles(style_id, tmp_path):
    st = T.style_of(style_id)
    lay = T.layout(st, c.ClipTexts(top_text="x y z", name_band=""), "own", 3.0, [])
    doc = T.ass_document(lay)
    assert "montat automat cu AI" in doc
    img = _frame(doc, tmp_path)
    L, _, _, B = T.safe_box(st)
    assert (img[int(B) - 40:int(B), int(L):int(L) + 300] > 100).sum() > 200  # the mark's pixels


def test_a_head_in_one_cut_moves_the_text_only_where_needed():
    st = T.style_of("label")
    texts = c.ClipTexts(top_text="Solistul intră în refren", name_band=BAND)
    _, stack_top, _ = T.bottom_stack(st, BAND, "own")
    # cut 1: a head under the top band; cut 2: a head right above the bottom stack
    views = [T.CutView(0, 2, heads=[(0, 200, 1080, 600)]),
             T.CutView(2, 4, heads=[(0, stack_top - 300, 1080, stack_top)])]
    lay = T.layout(st, texts, "own", 4.0, views)
    assert lay.info.top_slot == "per_cut" and lay.info.per_cut == ["low", "top"]
    assert lay.info.covered_faces == []


def test_a_crowd_filling_the_frame_keeps_the_clips_place():
    """AFE: a shot where no place is clear (faces everywhere) does not move the text:
    it keeps the place the rest of the clip has."""
    st = T.style_of("label")
    texts = c.ClipTexts(top_text="Solistul intră în refren", name_band=BAND)
    _, stack_top, _ = T.bottom_stack(st, BAND, "own")
    views = [T.CutView(0, 3, heads=[(0, stack_top - 300, 1080, stack_top)]),   # top is clear
             T.CutView(3, 5, heads=[(0, 0, 1080, 1920)]),                     # a crowd: nothing clear
             T.CutView(5, 8, heads=[(0, stack_top - 300, 1080, stack_top)])]
    lay = T.layout(st, texts, "own", 8.0, views)
    assert lay.info.top_slot == "top" and lay.info.per_cut == []
    assert lay.info.covered_faces == [1]


def test_a_logo_reaching_the_picture_is_covered_by_a_bar():
    src = c.Source(id="p", name="p", input_kind="file", uri="x.mp4", angle="broadcast", rights="own",
                   start_position_s=0, offset_s=0, width=1280, height=720, sync_confidence=0,
                   sync_state="locked", capture_state="ended",
                   avoid_regions=[c.Region(kind="logo", x=0.88, y=0.915, w=0.11, h=0.07)])
    wide = c.Cut(source_id="p", start_t=0, end_t=2, angle="wide", beats=4, widened=True,
                 crop=[c.CropKey(t=0, cx=0.5, cy=0.5, w=1.0), c.CropKey(t=2, cx=0.5, cy=0.5, w=1.0)],
                 visibility=1.0, reason="x")
    centre = wide.model_copy(update={"start_t": 2, "end_t": 4, "widened": False,
                                     "crop": [c.CropKey(t=2, cx=0.5, cy=0.5, w=0.3164)]})
    ed = c.Edit(id="e", moment_id="m", profile_id="label", clip_start_t=0, clip_end_t=4,
                audio_source_id="p", cuts=[wide, centre])
    views = T.cut_views(None, ed, {"p": src})
    assert views[0].covers and not views[1].covers  # the centred crop does not reach the corner
    y0, y1 = views[0].covers[0]
    assert 1100 < y0 < y1 < 1400  # the bottom of the full-width strip
    lay = T.layout(T.style_of("label"), c.ClipTexts(top_text="x"), "own", 4.0, views)
    assert lay.info.covers == [0]


# ---------------------------------------------------------------- the top text


MOMENT = {"id": "moment-0001", "kind": "surge", "top_text": "Momentul în care urcă totul",
          "reason": "Muzica urcă.", "subject": "solistul", "start_t": 0, "peak_t": 5, "end_t": 9}
PRESET = {"song": "Before You Accuse Me", "event": "cinestudy, sesiune live"}


def _conn(tmp_path):
    conn = db.connect(tmp_path / "g.db")
    db.set_meta(conn, "started_at", "2026-12-12T18:00:00+02:00")
    return conn


def test_without_calls_the_local_text_and_nothing_leaves(tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("call")))
    out = toptext.write(_conn(tmp_path), MOMENT, PRESET, 15.0)
    # AM: the local text uses the evening's names instead of the stock line of the kind
    assert out["top_origin"] == "local" and out["top_text"] == toptext.local_text(MOMENT, PRESET)
    assert "Before You Accuse Me" in out["top_text"] and out["top_local"] == out["top_text"]


def test_a_preset_without_top_text_gets_none_and_asks_nobody(tmp_path, monkeypatch):
    """`"top_text": false` in the preset: the clip keeps only the name band."""
    monkeypatch.setattr(claude, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("call")))
    monkeypatch.setattr(claude, "allowed", lambda *a, **k: (True, ""))
    off = {**PRESET, "top_text": False}
    out = toptext.write(_conn(tmp_path), MOMENT, off, 15.0)
    assert out["top_text"] == "" and out["top_local"] == "" and out["top_origin"] == "local"
    assert toptext.Writer(None, MOMENT, off, 15.0, ref=None).result(2.0)["top_text"] == ""
    assert toptext.Writer(tmp_path / "g.db", MOMENT, off, 15.0, ref=None).result(2.0)["top_text"] == ""
    # the band is untouched, and a preset that says nothing keeps its text
    assert T.band_text(off) == T.band_text(PRESET) != ""
    assert toptext.wanted(PRESET) and toptext.wanted(None) and toptext.wanted({"top_text": True})


def test_claude_writes_the_top_text_once_per_moment(live, tmp_path):  # noqa: F811
    live.answer = {"top_text": "Refrenul care ridică sala"}
    conn = _conn(tmp_path)
    out = toptext.write(conn, MOMENT, PRESET, 15.0)
    assert out["top_origin"] == "claude" and out["top_text"] == "Refrenul care ridică sala"
    assert out["top_local"] == toptext.local_text(MOMENT, PRESET) and len(live.calls) == 1
    req = live.calls[0]
    assert req["model"] == claude.MODEL and "image" not in json.dumps(req)  # only text leaves
    again = toptext.write(conn, MOMENT, PRESET, 15.0)  # a redo or another profile
    assert again["top_text"] == out["top_text"] and len(live.calls) == 1


@pytest.mark.parametrize("bad", ["refusal", "long", "empty"])
def test_a_refusal_or_an_unfit_answer_gives_the_local_text(live, tmp_path, bad):  # noqa: F811
    if bad == "refusal":
        live.stop = "refusal"
    live.answer = {"top_text": "x" * 80 if bad == "long" else ""}
    out = toptext.write(_conn(tmp_path), MOMENT, PRESET, 15.0)
    assert out["top_origin"] == "local" and out["top_text"] == toptext.local_text(MOMENT, PRESET)


def test_a_timeout_gives_the_local_text(live, tmp_path, monkeypatch):  # noqa: F811
    import anthropic
    monkeypatch.setattr(live, "_create", lambda **r: (_ for _ in ()).throw(
        anthropic.APITimeoutError(request=None)))
    live.beta.messages.create = live._create
    out = toptext.write(_conn(tmp_path), MOMENT, PRESET, 15.0)
    assert out["top_origin"] == "local" and out["top_text"]


# ---------------------------------------------------------------- change of style or text


def _clip(tmp_path, monkeypatch, duration=4.0):
    from engine.capture.evening import Evening
    from engine.queue import store
    root = tmp_path / "ev"
    ev = Evening(root)
    folder = store.clips_dir(root) / "clip-0001"
    folder.mkdir(parents=True)
    subprocess.run([check_render_tools(), "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc2=s=1080x1920:r=30:d={duration}", "-f", "lavfi", "-i",
                    f"sine=f=440:d={duration}:sample_rate=48000", "-c:v", "h264_videotoolbox", "-b:v", "4M",
                    "-c:a", "aac", "-ac", "2", "-shortest", str(folder / "clean.mp4")], check=True)
    (folder / "final.mp4").write_bytes((folder / "clean.mp4").read_bytes())
    clip = c.Clip(id="clip-0001", moment_id=None, edit_id=None, profile_id="label", style_id="label",
                  files=c.ClipFiles(clean="/media/clips/clip-0001/clean.mp4",
                                    final="/media/clips/clip-0001/final.mp4"),
                  status="ready", rights="own", texts=c.ClipTexts(top_text="Un text", name_band=BAND,
                                                                  top_origin="claude"),
                  duration_s=duration, text_rev=1, created_at="2026-12-12T18:00:00+02:00")
    store.add_clip(ev.conn, clip)
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    return ev, folder


def _no_calls_no_judge(monkeypatch):
    from engine.judge import judge as judge_mod
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call, no judgement"))  # noqa: E731
    monkeypatch.setattr(claude, "request", boom)
    monkeypatch.setattr(claude, "client", boom)
    monkeypatch.setattr(judge_mod, "judge_clip", boom)
    monkeypatch.setattr(toptext, "write", boom)


def test_a_style_change_is_only_the_text_layer(tmp_path, monkeypatch):
    ev, folder = _clip(tmp_path, monkeypatch)
    _no_calls_no_judge(monkeypatch)
    clean = hashlib.sha256((folder / "clean.mp4").read_bytes()).hexdigest()
    before = hashlib.sha256((folder / "final.mp4").read_bytes()).hexdigest()
    t0 = time.monotonic()
    clip = T.apply(ev.conn, ev.root, "clip-0001", style_id="ugc", rev=2)
    took = time.monotonic() - t0
    assert took <= 8.0
    assert clip.style_id == "ugc" and clip.text_rev == 2 and clip.text_state == "idle"
    assert hashlib.sha256((folder / "clean.mp4").read_bytes()).hexdigest() == clean  # untouched
    assert hashlib.sha256((folder / "final.mp4").read_bytes()).hexdigest() != before
    assert clip.texts.top_text == "Un text" and clip.texts.top_origin == "claude"
    assert clip.judge is None


def test_a_corrected_word_is_a_new_clip_in_8_s(tmp_path, monkeypatch):
    ev, folder = _clip(tmp_path, monkeypatch)
    _no_calls_no_judge(monkeypatch)
    t0 = time.monotonic()
    clip = T.apply(ev.conn, ev.root, "clip-0001", texts={"top_text": "Un text corectat"})
    assert time.monotonic() - t0 <= 8.0
    assert clip.texts.top_text == "Un text corectat" and clip.texts.top_origin == "person"
    assert clip.style_id == "label" and clip.text_rev == 2


def test_the_server_answers_202_then_the_clip_carries_the_new_revision(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from engine.queue import store
    from engine.server.app import create_app
    ev, folder = _clip(tmp_path, monkeypatch)
    db.set_meta(ev.conn, "started_at", "2026-12-12T18:00:00+02:00")
    cl = TestClient(create_app("live"))
    assert cl.post("/api/clips/clip-9999/style", json={"style_id": "ugc"}).status_code == 404
    assert cl.post("/api/clips/clip-0001/style", json={"style_id": "neon"}).status_code == 422
    bad = cl.post("/api/clips/clip-0001/texts", json={"subtitles": [{"start_s": 1, "end_s": 1.2, "text": "a"}]})
    assert bad.status_code == 422 and "0,5 s" in bad.json()["error"]["message"]
    r = cl.post("/api/clips/clip-0001/style", json={"style_id": "ugc"})
    assert r.status_code == 202 and r.json()["text_rev"] == 2
    assert cl.post("/api/clips/clip-0001/texts", json={"top_text": "x"}).status_code == 409  # busy
    end = time.monotonic() + 20
    while time.monotonic() < end:
        got = store.get_clip(ev.conn, "clip-0001")
        if got.text_rev == 2 and got.text_state != "rendering":
            break
        time.sleep(0.2)
    assert got.text_state == "idle" and got.style_id == "ugc", got.text_error


# ---------------------------------------------------------------- subtitles on speech


def test_speech_stretches_need_2_s_of_speech_with_low_music(tmp_path):
    from engine.signals import speech
    conn = _conn(tmp_path)
    conn.execute("CREATE TABLE IF NOT EXISTS signal_chunks (rowid INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "source_id TEXT, source_t0 REAL, dt REAL, data TEXT)")
    sp = [0.1, 0.7, 0.8, 0.7, 0.2, 0.9, 0.1, 0.8, 0.8, 0.8, 0.8]
    mu = [0.9, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.6, 0.6, 0.6]  # the last ones are sung
    conn.execute("INSERT INTO signal_chunks(source_id, source_t0, dt, data) VALUES (?,?,?,?)",
                 ("mix", 0.0, 1.0, json.dumps({"speech": sp, "music": mu})))
    assert speech.stretches(conn, "mix", 0.0, 0.0, 11.0) == [(1.0, 4.0)]
    assert speech.stretches(conn, "mix", 10.0, 10.0, 21.0) == [(11.0, 14.0)]  # show clock


def test_cues_are_at_least_half_a_second_inside_the_clip_without_overlap():
    from engine.signals import speech
    ws = [c.SubtitleWord(start_s=0.1 + 0.3 * i, end_s=0.35 + 0.3 * i, text=f"w{i}") for i in range(9)]
    ws.append(c.SubtitleWord(start_s=5.9, end_s=6.0, text="gata"))
    got = speech.cues(ws, 6.2)
    assert [len(q.words) for q in got] == [7, 2, 1]
    for a, b in zip(got, got[1:]):
        assert a.end_s <= b.start_s
    assert all(q.end_s - q.start_s >= 0.5 and q.end_s <= 6.2 for q in got)


WORDS = ["Bună", "seara", "București", "mulțumim", "că", "sunteți", "aici", "în", "seara", "asta"]


@pytest.mark.slow
def test_whisper_words_fall_within_150_ms_of_the_spoken_word(tmp_path):
    """A generated fixture (no spoken stretch in the footage of today): every word
    said by the macOS voice Ioana (ro_RO), placed at a known time; the onset of each
    word is measured on the sound itself; Whisper's word start must be within 150 ms."""
    import shutil

    import soundfile as sf
    from engine.signals import speech
    ok, why = speech.available()
    if not ok or shutil.which("say") is None:
        pytest.skip(why or "fără vocea macOS")
    rate = 16000
    track = np.zeros(int(rate * (1.0 + 0.75 * len(WORDS) + 1.5)), np.float32)
    onsets = []
    at = 1.0
    for i, w in enumerate(WORDS):
        f = tmp_path / f"w{i}.wav"
        subprocess.run(["say", "-v", "Ioana", "-o", str(f), "--data-format=LEI16@16000", w], check=True)
        x, r = sf.read(str(f), dtype="float32")
        assert r == rate
        loud = np.nonzero(np.abs(x) > 0.02)[0]
        x = x[loud[0]: loud[-1] + 1]
        k = int(at * rate)
        track[k: k + len(x)] += x[: len(track) - k]
        onsets.append(at)
        at += max(len(x) / rate + 0.25, 0.75)
    track = track[: int((at + 1.0) * rate)]
    wav = tmp_path / "speech.wav"
    sf.write(str(wav), track, rate)
    words = speech.transcribe(wav, language="ro")
    assert len(words) >= len(WORDS) - 1, [w.text for w in words]
    norm = lambda t: t.strip(".,!?").lower()  # noqa: E731
    assert [norm(w.text) for w in words] == [norm(w) for w in WORDS], [w.text for w in words]
    errs = [abs(o - w.start_s) for o, w in zip(onsets, words)]  # word i against the i-th placed word
    print("erori (ms):", [round(e * 1000) for e in errs], [w.text for w in words])
    assert max(errs) <= 0.150, [round(e * 1000) for e in errs]


def test_a_clip_with_speech_gets_cues_from_its_own_sound(tmp_path, monkeypatch):
    """The road the render takes (for_clip): the stretch cut from clean.mp4, the words
    shifted to the clip's time, the cues inside the clip; a failure gives no cues."""
    from engine.signals import speech
    ev, folder = _clip(tmp_path, monkeypatch, duration=4.0)
    monkeypatch.setattr(speech, "available", lambda: (True, ""))
    monkeypatch.setattr(speech, "transcribe", lambda wav, language=None: [
        c.SubtitleWord(start_s=0.4, end_s=0.8, text="Bună"), c.SubtitleWord(start_s=0.9, end_s=1.4, text="seara")])
    got, why = speech.for_clip(check_render_tools(), folder / "clean.mp4", [(1.0, 3.5)], 4.0)
    assert why == "" and len(got) == 1 and got[0].words[0].start_s == pytest.approx(1.0, abs=0.01)
    monkeypatch.setattr(speech, "transcribe", lambda wav, language=None: 1 / 0)
    assert speech.for_clip(check_render_tools(), folder / "clean.mp4", [(1.0, 3.5)], 4.0)[0] == []


# ---------------------------------------------------------------- review 19:00: rate and smooth moves


def test_the_clip_rate_is_the_rate_of_the_source_with_most_screen_time():
    from fractions import Fraction

    from engine.render import edit as re_
    from engine.render.clip import exact_rate

    def src(i, fps):
        return c.Source(id=i, name=i, input_kind="file", uri="x", angle="wide", rights="own",
                        start_position_s=0, offset_s=0, sync_confidence=0, sync_state="locked",
                        capture_state="ended", width=1280, height=720, fps=fps)
    assert exact_rate(23.976023976) == Fraction(24000, 1001) and exact_rate(None) == 30
    cuts = [c.Cut(source_id="a", start_t=0, end_t=3, angle="wide", beats=4, visibility=1, reason=""),
            c.Cut(source_id="b", start_t=3, end_t=10, angle="wide", beats=4, visibility=1, reason="")]
    ed = c.Edit(id="e", moment_id="m", profile_id="label", clip_start_t=0, clip_end_t=10,
                audio_source_id="a", cuts=cuts)
    assert re_.edit_rate(ed, {"a": src("a", 25.0), "b": src("b", 23.976)}) == Fraction(24000, 1001)
    assert re_.frame_bounds(ed, Fraction(24000, 1001)) == [0, 72, 240]


def test_a_moving_window_moves_below_one_output_pixel_and_on_every_frame():
    """The window's position is an expression of the frame time (interpolated between
    the 0.2 s keys); the whole-pixel stage and the 1/3-pixel stage use the same floor."""
    from engine.render import edit as re_
    keys = [c.CropKey(t=0.2 * i, cx=0.4 + 0.002 * i, cy=0.5, w=0.3164) for i in range(11)]
    box, move = re_.crop_track(keys, 1280, 720, 0.0)
    look = re_.subpixel_move(box[0], box[1], move, 1280, 720)
    assert look.count("floor(") == 4 and "scale=" in look and f"crop=w={box[0] * 3}" in look
    assert "clip(t-" in move[0]  # a function of t: every frame, not every key
    # the zoom: the zoompan subtracts the same whole-pixel position the crop used
    zk = [c.CropKey(t=0.2 * i, cx=0.5, cy=0.5, w=0.30 - 0.005 * i) for i in range(11)]
    _, st1, zoom = re_.zoom_track(zk, 1280, 720, 0.0)
    assert st1[0].startswith("floor(") and "floor(" in zoom[1]
