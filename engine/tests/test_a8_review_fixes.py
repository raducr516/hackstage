"""Review fixes taken at the start of block A8 (reviews/a6.md 1, 2, 3 and
reviews/a7.md 4). Each test fails on the code of tag a7."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from engine.core import db
from engine.journal import store as journal_store

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------- a6 nr. 1: money


def _pytest_real_call_tests(extra_env: dict, args: list[str] = ()) -> str:
    """The two real-call tests, in a pytest whose environment carries D8 "da" and a
    key. The SDK, if installed, would talk to a dead local port, so even a
    broken gate sends nothing out of the laptop."""
    env = {**os.environ, "GREFFIER_D8": "da", "ANTHROPIC_API_KEY": "sk-ant-not-a-real-key",
           "ANTHROPIC_BASE_URL": "http://127.0.0.1:9", **extra_env}
    env.pop("GREFFIER_NO_CALLS", None)  # as a fresh shell would have it
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs",
                          "engine/tests/test_moments.py", "-k", "cache or latency", *args],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    return out.stdout + out.stderr


def test_an_inherited_d8_and_key_do_not_run_the_real_call_tests():
    out = _pytest_real_call_tests({})
    assert "2 skipped" in out and "passed" not in out and "failed" not in out, out
    assert "--real-calls" in out


def test_the_switch_from_the_environment_does_not_count():
    """PYTEST_ADDOPTS is inherited like any variable: only the switch typed on the
    command line of the run counts."""
    out = _pytest_real_call_tests({"PYTEST_ADDOPTS": "--real-calls"})
    assert "2 skipped" in out and "passed" not in out and "failed" not in out, out


def test_smoke_and_measuring_tools_force_recorded_answers():
    """GREFFIER_EDITOR=live with D8 and a key in the shell: the short test and the
    measuring tools still run on recorded answers, and so does every process
    they start (the brain inherits the environment)."""
    for tool in ("tools.smoke_c1", "tools.measure_moments", "tools.measure_edit"):
        code = (f"import os, subprocess, sys; import {tool}; "
                "from engine.moments.live import resolve_mode; "
                "print(resolve_mode()[0], os.environ.get('ANTHROPIC_API_KEY'), "
                "subprocess.run([sys.executable, '-c', 'from engine.moments.live import resolve_mode; "
                "print(resolve_mode()[0])'], capture_output=True, text=True).stdout.strip())")
        env = {**os.environ, "GREFFIER_D8": "da", "ANTHROPIC_API_KEY": "sk-ant-not-a-real-key",
               "GREFFIER_EDITOR": "live"}
        env.pop("GREFFIER_NO_CALLS", None)
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
                             text=True, timeout=60)
        assert out.stdout.split() == ["recorded", "None", "recorded"], (tool, out.stdout, out.stderr)


def test_the_test_run_itself_cannot_call():
    from engine.moments import editor
    assert not editor.live_allowed()[0]
    assert os.environ.get("ANTHROPIC_API_KEY") is None and os.environ.get("GREFFIER_NO_CALLS") == "1"


# ---------------------------------------------------------------- a6 nr. 2: continuous coverage


def _proposal(a: float, p: float, b: float) -> dict:
    return {"start_t": a, "peak_t": p, "end_t": b, "status": "ready", "kind": "crowd_roar",
            "subject": "scena", "score": {"hook": 20, "strength": 20, "clarity": 15, "reaction": 10,
                                          "quality": 10},
            "confidence": 0.9, "reason": "Propusă de Redactor.", "top_text": "Sus",
            "post_text": "Montat automat cu AI.", "safety_flags": []}


def test_a_proposal_over_a_gap_in_the_archive_is_refused(tmp_path):
    """The archive check used the first start and the last end over all cameras:
    a proposal across a hole passed. Now the picture must be continuous in one
    source or across sources, and the reference's sound in itself."""
    from engine.capture.evening import make_source
    from engine.moments import live as brain_live
    from engine.tests.test_moments import _evening, _moments
    ev = _evening(tmp_path, crowd=lambda t: 0.0, now=200.0)
    cam = make_source({"id": "cam", "uri": "c.mp4", "offset_s": 0.0})
    cam.capture_state = "ended"
    ev.save_source(cam, media="av")
    with db.write(ev.conn):
        for i in range(90):  # the camera's picture is continuous over 0-180 s
            ev.conn.execute("INSERT INTO segments(source_id, track, idx, source_start, source_end, "
                            "start_t, end_t, file) VALUES ('cam','archive',?,?,?,?,?,'x')",
                            (i, 2.0 * i, 2.0 * i + 2, 2.0 * i, 2.0 * i + 2))
        # the reference (the probe: picture and the evening's sound) misses 52-56 s
        ev.conn.execute("DELETE FROM segments WHERE source_id='proba' AND start_t >= 52 AND start_t < 56")
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    b.apply({"moments": [_proposal(45.0, 55.0, 65.0)]}, "editor", b.snap)
    assert not [m for m in _moments(ev) if m.start_t == 45.0]
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("respinsă" in t and "sunetul serii are un gol" in t for t in text), text
    # the same over a hole in every picture source
    with db.write(ev.conn):
        ev.conn.execute("DELETE FROM segments WHERE source_id='cam' AND start_t >= 100 AND start_t < 104")
        ev.conn.execute("DELETE FROM segments WHERE source_id='proba' AND start_t >= 100 AND start_t < 104")
    b.step()
    b.apply({"moments": [_proposal(95.0, 101.0, 115.0)]}, "editor", b.snap)
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("imaginea are un gol" in t for t in text), text
    # a continuous interval still passes
    b.apply({"moments": [_proposal(60.0, 66.0, 80.0)]}, "editor", b.snap)
    assert [m for m in _moments(ev) if m.start_t == 60.0 and m.origin == "editor"]


# ---------------------------------------------------------------- a6 nr. 3: two triggers


def test_a_second_trigger_gets_its_own_window_and_the_union_is_judged_again():
    """A music surge at 100-103 s, then the hall at 110-114 s. The second trigger
    used to reuse the first one's episode: the cheering was never looked at, and
    the moment expired waiting for a reaction that had come."""
    from engine.tests.test_moments import curve, run_live
    surge = lambda t: 8.0 if 100 <= t < 103 else 0.0  # noqa: E731
    cheer = lambda t: 12.0 if 110 <= t < 114 else 0.0  # noqa: E731
    p, f, sec = curve(200, crowd=cheer, level=surge)
    det = run_live(p, f, sec, 200)
    live = [m for m in det.moments if m.status != "dropped"]
    assert len(live) == 1 and len(det.triggers) == 2, \
        [(m.id, m.status, m.start_t, m.peak_t, m.end_t) for m in det.moments]
    (m,) = live
    assert m.status == "ready" and m.cause.get("reaction"), (m.status, m.cause)
    assert 110.0 <= m.peak_t < 114.0 and m.end_t >= 114.0
    assert m.start_t <= 100.0 - 3.0  # the surge's cause is still in the window


# ---------------------------------------------------------------- a7 nr. 4: a failed edit


def test_a_failed_edit_is_tried_again_and_a_last_failure_is_visible(tmp_path, monkeypatch):
    from engine.edit import data as edit_data
    from engine.edit.plan import EditError
    from engine.moments import live as brain_live
    from engine.tests.test_edit import _evening_with_coverage
    ev = _evening_with_coverage(tmp_path, monkeypatch)
    src = ev.source("proba")
    src.capture_state = "running"
    ev.save_source(src)

    def at(show_t: float):
        with db.write(ev.conn):
            db.set_meta(ev.conn, "started_epoch", time.time() - show_t)
            db.set_meta(ev.conn, "stopped_epoch", None)
    at(170.0)
    real = edit_data.make_edit
    fails = {"n": 1}

    def flaky(ev_, mid):
        if fails["n"] > 0:
            fails["n"] -= 1
            raise EditError("bătăile nu au ajuns încă")
        return real(ev_, mid)
    monkeypatch.setattr(edit_data, "make_edit", flaky)
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    (m,) = [x for x in b.det.moments if x.status in ("ready", "edited")]
    assert m.status == "ready" and not edit_data.edits(ev.conn)
    text = [j.text for j in journal_store.lines(ev.conn) if j.kind == "system"]
    assert any("se reîncearcă" in t for t in text), text
    at(176.0)  # 6 s later on the show clock
    b.step()
    assert len(edit_data.edits(ev.conn)) == 1 and m.status == "edited"
    # a moment whose edit keeps failing is dropped with the reason, not left "gata"
    ev2 = _evening_with_coverage(tmp_path / "doi", monkeypatch)
    monkeypatch.setattr(edit_data, "make_edit", lambda e, mid: (_ for _ in ()).throw(
        EditError("nicio imagine nu acoperă vârful fazei")))
    b2 = brain_live.Brain(ev2, mode="recorded")
    b2.step()
    rows = [json.loads(r["data"]) for r in ev2.conn.execute("SELECT data FROM moments")]
    gone = [r for r in rows if r["reason"].startswith("Montajul nu s-a putut face")]
    assert gone and gone[0]["status"] == "dropped", rows


# ---------------------------------------------------------------- C2: a stale environment


def test_run_and_smoke_sync_the_environment_when_the_dependencies_change(tmp_path):
    """After the C2 merge the stable copy had .venv but missed a library added on
    a branch. `ensure_env` (sourced by ./run and ./smoke) syncs when pyproject.toml
    or uv.lock changed, from the cache first (network down), then online."""
    log = tmp_path / "uv.log"
    fake = tmp_path / "uv"
    fake.write_text(f"#!/bin/bash\necho \"$*\" >> {log}\n"
                    "case \"$*\" in *--offline*) exit ${OFFLINE_FAILS:-0};; esac\nexit 0\n")
    fake.chmod(0o755)
    proj = tmp_path / "copy"
    (proj / ".venv" / "bin").mkdir(parents=True)
    (proj / ".venv" / "bin" / "python").write_text("#!/bin/sh\n")
    (proj / ".venv" / "bin" / "python").chmod(0o755)
    (proj / "pyproject.toml").write_text("[project]\ndependencies = ['a']\n")
    (proj / "uv.lock").write_text("a 1\n")
    script = ROOT / "tools" / "ensure_env.sh"

    def run(**env):
        out = subprocess.run(["bash", "-c", f". '{script}' && ensure_env"], cwd=proj,
                             env={**os.environ, "UV": str(fake), **env},
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        calls = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return calls
    assert run() == ["sync --extra ml --frozen --offline"]   # .venv there, never synced: sync
    assert run() == []                                         # nothing changed: nothing to do
    (proj / "uv.lock").write_text("a 1\nb 2\n")                # a merge added a library
    assert run() == ["sync --extra ml --frozen --offline"]
    (proj / "pyproject.toml").write_text("[project]\ndependencies = ['a', 'c']\n")
    assert run(OFFLINE_FAILS="1") == ["sync --extra ml --frozen --offline",
                                      "sync --extra ml --frozen"]  # cache short: the network
    for name in ("run", "smoke"):
        assert "ensure_env" in (ROOT / name).read_text()
