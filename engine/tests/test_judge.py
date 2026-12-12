"""Block AV, "Ultimul cuvânt": the rule, the budget, every failure road, the
store, the sound checks, on a fake backend. No test calls the API (conftest
forces the run offline); the one real call is marked `real_call`."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from engine.capture.media import ffmpeg_bin
from engine.judge import GOOD, REDO, UNCHECKED, judge_clip
from engine.judge import ledger
from engine.judge.backend import (Answer, BackendError, ClaudeBackend, Frame, SCHEMA,
                                  normalise)
from engine.judge.config import load_config
from engine.judge.frames import frame_times
from engine.judge.judge import plan_frames
from engine.judge.rules import frame_defects
from engine.judge.sound import RATE, check_sound

OK_FACE = {"slate": False, "person": True, "face_visible": True, "head_cut": False,
           "face_split": False, "headless_torso": False, "singing": True, "shows": "face"}


def ans(**kw) -> dict:
    a = dict(OK_FACE)
    a.update(kw)
    return a


# ------------------------------------------------------------------ the rule


@pytest.mark.parametrize("answers,voice,expected", [
    (ans(), None, []),
    (ans(slate=True, shows="slate"), None, ["slate"]),
    (ans(slate=True, shows="several_people"), None, ["slate"]),
    (ans(face_visible=False, head_cut=True, shows="face"), None, ["head_cut"]),
    (ans(face_visible=False, shows="face"), None, ["head_cut"]),
    (ans(face_visible=False, shows="hair", head_cut=True), None, ["body_only"]),
    (ans(face_visible=False, shows="clothing_or_body"), None, ["body_only"]),
    (ans(face_visible=False, headless_torso=True, shows="hands_on_instrument"), None, ["body_only"]),
    (ans(face_visible=False, shows="hands_on_instrument"), None, []),
    (ans(face_visible=False, shows="instrument", person=False), None, []),
    (ans(face_visible=False, head_cut=True, shows="hands_on_instrument"), None, ["head_cut"]),
    (ans(face_visible=True, head_cut=True, shows="several_people"), None, []),
    (ans(face_visible=False, head_cut=False, shows="several_people"), None, []),
    (ans(face_visible=False, head_cut=True, shows="several_people"), None, ["head_cut"]),
    (ans(face_visible=False, person=False, shows="background"), None, ["empty"]),
    (ans(face_visible=True, head_cut=True, face_split=True), None, []),  # close-up: forehead cut is fine
    # advisory: a close shot with the mouth closed, only when the caller says a voice sings
    (ans(singing=False), True, ["not_singing"]),
    (ans(singing=False), False, []),
    (ans(singing=False), None, []),
    (ans(singing=False, shows="several_people"), True, []),
])
def test_rule(answers, voice, expected):
    assert frame_defects(answers, voice) == expected


def test_the_model_overall_opinion_is_never_asked():
    keys = set(SCHEMA["properties"]["frames"]["items"]["properties"])
    assert not keys & {"good", "ok", "verdict", "opinion", "quality", "score"}


def test_normalise_needs_every_frame():
    raw = {"frames": [dict(ans(), frame=1)]}
    assert normalise(raw, 1)[0]["shows"] == "face"
    with pytest.raises(BackendError):
        normalise(raw, 2)
    with pytest.raises(BackendError):
        normalise({"x": 1}, 1)


# ------------------------------------------------------------------ frames and budget


def test_frames_stay_away_from_cut_edges():
    cfg = load_config()
    for a, b in [(0.0, 1.0), (2.0, 4.0), (4.0, 12.0), (0.0, 0.2)]:
        for t in frame_times(a, b, cfg):
            assert a < t < b
            assert t - a >= min(cfg["edge_margin_s"], (b - a) / 4) - 1e-9
            assert b - t >= min(cfg["edge_margin_s"], (b - a) / 4) - 1e-9
    assert len(frame_times(0.0, 2.0, cfg)) == 1
    assert len(frame_times(0.0, 8.0, cfg)) == 2


def test_plan_one_per_cut_first_then_long_cuts():
    cfg = load_config()
    cuts = [{"index": 0, "start": 0, "end": 2}, {"index": 1, "start": 2, "end": 10},
            {"index": 2, "start": 10, "end": 11}]
    assert {c for c, _ in plan_frames(cuts, cfg, 3)} == {0, 1, 2}
    assert [c for c, _ in plan_frames(cuts, cfg, 4)] == [0, 1, 1, 2]
    # fewer frames than cuts: the longest cuts are looked at
    assert [c for c, _ in plan_frames(cuts, cfg, 1)] == [1]


# ------------------------------------------------------------------ a clip and a fake backend


@pytest.fixture(scope="module")
def clip_dir(tmp_path_factory) -> Path:
    """A 6 s vertical clip with sound (a tone from the first second)."""
    d = tmp_path_factory.mktemp("clip")
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=6",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(d / "clean.mp4")], check=True)
    return d


EDIT = {"clip_start_t": 100.0, "clip_end_t": 106.0, "audio_source_id": "mix", "cuts": [
    {"source_id": "cam1", "angle": "wide", "start_t": 100.0, "end_t": 102.0},
    {"source_id": "cam3", "angle": "closeup", "start_t": 102.0, "end_t": 105.0},
    {"source_id": "cam4", "angle": "closeup", "start_t": 105.0, "end_t": 106.0}]}


class Fake:
    name = "fake"
    model = "fake-1"

    def __init__(self, per_cut=None, error=None, ok=True, why="", est=1.0, short=False):
        self.per_cut = per_cut or {}
        self.error = error
        self.ok, self.why = ok, why
        self.est = est
        self.short = short
        self.calls: list[list[Frame]] = []

    def available(self):
        return self.ok, self.why

    def estimate_s(self, n):
        return self.est * n

    def ask(self, frames, timeout_s):
        self.calls.append(frames)
        for f in frames:
            assert Path(f.path).is_file() and Path(f.path).suffix == ".jpg"
        if self.error is not None:
            raise self.error
        out = [dict(self.per_cut.get(f.cut, OK_FACE)) for f in frames]
        return Answer(out[:-1] if self.short else out, {"input_tokens": 10}, 0.0, 0.1)


def run(clip_dir, tmp_path, backend, **kw):
    cfg = load_config(**kw.pop("cfg", {}))
    return judge_clip(clip_dir, EDIT, cfg=cfg, backend=backend, store_dir=tmp_path / "store", **kw)


def test_good_clip(clip_dir, tmp_path):
    fb = Fake()
    v = run(clip_dir, tmp_path, fb)
    assert v["verdict"] == GOOD and v["replace_cuts"] == [] and not v["unchecked_cuts"]
    assert len(fb.calls) == 1                           # one request per clip
    assert [f.cut for f in fb.calls[0]] == sorted(f.cut for f in fb.calls[0])   # in cut order
    assert {f.cut for f in fb.calls[0]} == {0, 1, 2}    # at least one frame per cut
    assert v["file"] == "clean.mp4"                     # the clip without the text layer


def test_slate_and_cut_head_make_a_redo_naming_the_cuts(clip_dir, tmp_path):
    fb = Fake({0: ans(slate=True, shows="slate"),
               2: ans(face_visible=False, head_cut=True, shows="face")})
    v = run(clip_dir, tmp_path, fb)
    assert v["verdict"] == REDO
    assert v["replace_cuts"] == [0, 2]
    assert v["cuts"][0]["defects"] == ["slate"]
    assert "clachetă" in v["reasons"][0] and v["reasons"][0].startswith("Cadrul 1 (cam1")
    assert "capul tăiat" in v["reasons"][1]


def test_advisory_alone_does_not_redo_but_is_named(clip_dir, tmp_path):
    fb = Fake({1: ans(singing=False)})
    v = run(clip_dir, tmp_path, fb, voice=[None, True, None])
    assert v["verdict"] == GOOD
    assert "orientativ" in v["reason"]
    fb2 = Fake({0: ans(slate=True), 1: ans(singing=False)})
    v2 = judge_clip(clip_dir, EDIT, voice=[None, True, None], cfg=load_config(), backend=fb2,
                    store_dir=tmp_path / "other")
    assert v2["verdict"] == REDO and v2["replace_cuts"] == [0, 1]


def test_budget_looks_at_fewer_frames(clip_dir, tmp_path):
    many = Fake(est=0.1)
    run(clip_dir, tmp_path / "a", many)
    few = Fake(est=8.0)                    # 25 s budget: 2 frames at most
    v = run(clip_dir, tmp_path / "b", few)
    assert len(many.calls[0]) > len(few.calls[0]) >= 1
    assert len(few.calls[0]) <= 2
    assert v["verdict"] == UNCHECKED and v["unchecked_cuts"]     # not every cut seen
    none = Fake(est=100.0)
    v = run(clip_dir, tmp_path / "c", none)
    assert v["verdict"] == UNCHECKED and none.calls == []


def test_budget_still_redoes_on_what_it_saw(clip_dir, tmp_path):
    fb = Fake({1: ans(slate=True)}, est=12.0)   # one frame: the longest cut
    v = run(clip_dir, tmp_path, fb)
    assert v["verdict"] == REDO and v["replace_cuts"] == [1]


@pytest.mark.parametrize("backend", [
    Fake(ok=False, why="lipsește ANTHROPIC_API_KEY în mediu"),
    Fake(error=BackendError("Claude nu a răspuns în 25 s")),
    Fake(error=BackendError("Redactorul a refuzat (cyber).")),
    Fake(error=RuntimeError("boom")),
    Fake(error=ValueError("x")),
    Fake(short=True),
])
def test_every_failure_is_unchecked_and_never_raises(clip_dir, tmp_path, backend):
    v = run(clip_dir, tmp_path, backend)
    assert v["verdict"] == UNCHECKED
    assert v["reason"].startswith("Clipul nu a fost controlat")
    assert not list((tmp_path / "store").glob("*.json"))      # an unchecked verdict is not kept


def test_missing_clip_or_broken_edit_is_unchecked(tmp_path, clip_dir):
    assert judge_clip(tmp_path / "nope", EDIT, backend=Fake())["verdict"] == UNCHECKED
    assert judge_clip(clip_dir, {"cuts": []}, backend=Fake(),
                      store_dir=tmp_path)["verdict"] == UNCHECKED


def test_same_clip_same_verdict_from_the_store(clip_dir, tmp_path):
    fb = Fake({2: ans(face_visible=False, shows="hair")})
    v1 = run(clip_dir, tmp_path, fb)
    fb2 = Fake()                      # would say "good" if asked
    v2 = run(clip_dir, tmp_path, fb2)
    assert fb2.calls == []
    assert v2["from_store"] is True
    assert v1["verdict"] == v2["verdict"] == REDO and v1["replace_cuts"] == v2["replace_cuts"]
    stored = list((tmp_path / "store").glob("judge-*.json"))
    assert len(stored) == 1 and v1["sha256"][:16] in stored[0].name


def test_claude_backend_makes_no_call_when_offline(monkeypatch, clip_dir, tmp_path):
    import anthropic

    def boom(*a, **k):
        raise AssertionError("no client may be built in tests")
    monkeypatch.setattr(anthropic, "Anthropic", boom)
    cfg = load_config()
    b = ClaudeBackend(cfg)
    ok, why = b.available()
    assert not ok and why
    with pytest.raises(BackendError):
        b.ask([Frame(0, clip_dir / "clean.mp4")], 10)
    v = judge_clip(clip_dir, EDIT, cfg=cfg, store_dir=tmp_path)
    assert v["verdict"] == UNCHECKED


def test_request_shape(tmp_path):
    from engine.moments import editor

    img = tmp_path / "secret-name-cam3.jpg"
    img.write_bytes(b"\xff\xd8\xff\xd9")
    cfg = load_config()
    req = ClaudeBackend(cfg).build_request([Frame(0, img), Frame(2, img)])
    assert req["model"] == "claude-opus-5-5" == cfg["model"]
    assert "thinking" not in req and not {"temperature", "top_p", "top_k", "tools",
                                          "tool_choice"} & set(req)
    assert req["output_config"]["effort"] == cfg["effort"]
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert req["fallbacks"] == "default" and req["betas"] == [editor.FALLBACK_BETA]
    content = req["messages"][0]["content"]
    assert [c["type"] for c in content] == ["text", "image", "text", "image", "text"]
    assert content[2]["text"] == "Frame 2 (cut 3):"
    assert "secret-name" not in json.dumps(req)           # no file names leave the laptop


# ------------------------------------------------------------------ cost ledger


def test_ledger_file_and_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("GREFIER_JUDGE_LEDGER", str(tmp_path / "l.jsonl"))
    assert ledger.over_cap() == ""
    ledger.record(None, {"input_tokens": 5}, 0.5, 1.0, True, "x")
    assert ledger.spent()[2] == 1
    monkeypatch.setenv("GREFIER_JUDGE_MAX_REQUESTS", "1")
    assert "cereri" in ledger.over_cap()
    monkeypatch.delenv("GREFIER_JUDGE_MAX_REQUESTS")
    ledger.record(None, {}, 6.0, 1.0, True, "x")
    assert "pe oră" in ledger.over_cap()


def test_ledger_in_the_evening_db_keeps_the_redactor_numbering(tmp_path):
    from engine.core import db
    from engine.moments.live import spent

    conn = db.connect(tmp_path / "g.db")
    conn.execute("INSERT INTO editor_calls(n, mode, made_by, t, created_epoch, cost_usd) "
                 "VALUES (3, 'live', 'editor', 0, 0, 1.0)")
    ledger.record(conn, {"input_tokens": 9}, 0.25, 2.0, True, "7 cadre")
    ledger.record(conn, {}, 0.0, 2.0, False, "timeout")
    assert conn.execute("SELECT MAX(n) FROM editor_calls").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM editor_calls WHERE made_by='judge' AND n < 0"
                        ).fetchone()[0] == 2
    assert spent(conn)[0] == pytest.approx(1.25)        # one cap for both
    assert ledger.spent(conn)[2] == 2


# ------------------------------------------------------------------ sound


def _tone(seconds, amp, start_silence=0.0):
    t = np.arange(int(seconds * RATE)) / RATE
    x = amp * np.sin(2 * np.pi * 330 * t)
    x[: int(start_silence * RATE)] *= 0.001
    return np.stack([x, x], axis=1).astype(np.float32)


def test_sound_checks():
    cfg = load_config()
    assert check_sound(_tone(10, 0.3), cfg)["defects"] == []
    assert check_sound(_tone(10, 0.3, start_silence=1.5), cfg)["defects"] == ["starts_before_music"]
    loud = np.clip(_tone(10, 3.0), -1, 1)
    assert "clipped" in check_sound(loud, cfg)["defects"]
    assert check_sound(_tone(10, 0.0001), cfg)["defects"] == ["silent"]
    assert check_sound(np.zeros((0, 2), np.float32), cfg)["defects"] == ["silent"]


def test_sound_of_the_test_clip(clip_dir, tmp_path):
    v = run(clip_dir, tmp_path, Fake())
    assert v["sound"]["defects"] == [] and v["sound"]["level_db"] > -30


# ------------------------------------------------------------------ the one real call


@pytest.mark.slow
@pytest.mark.real_call
def test_real_call_on_the_slate_clip(tmp_path):
    clip = Path.home() / "hackstage" / "data" / "evening" / "clips" / "clip-0001"
    if not clip.is_dir():
        pytest.skip("clipul clip-0001 din copia stabilă lipsește")
    from tools.judge_clip import edit_from_db

    edit, voice = edit_from_db(clip.parent.parent / "grefier.db", "clip-0001")
    v = judge_clip(clip, edit, voice=voice, store_dir=tmp_path)
    assert v["verdict"] == REDO and 0 in v["replace_cuts"]
    assert v["elapsed_s"] <= load_config()["budget_s"]


def test_warm_up_offline_never_raises_and_makes_no_client(monkeypatch):
    import anthropic
    from engine.judge import warm_up

    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    ok, why = warm_up(load_config())
    assert ok is False and why
