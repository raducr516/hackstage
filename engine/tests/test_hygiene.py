"""Repo hygiene: no video, audio, keys or recorded answers tracked by git (plan 6.5)."""
import re
import subprocess
from pathlib import Path

from engine.tests.hygiene import find_violations

ROOT = Path(__file__).resolve().parents[2]


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode()
    return [f for f in out.split("\0") if f]


def test_no_forbidden_files_tracked():
    violations = find_violations(ROOT, tracked_files())
    assert violations == [], f"fișiere interzise în git: {violations}"


def test_detector_catches_media_and_keys(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "b.WAV").write_bytes(b"x")
    (tmp_path / ".env").write_text("X=1")
    (tmp_path / "notes.py").write_text('KEY = "sk-ant-api03-' + "a" * 40 + '"\n')
    (tmp_path / "recorded").mkdir()
    (tmp_path / "recorded" / "r1.json").write_text("{}")
    (tmp_path / "ok.py").write_text("print('ok')\n")
    names = ["a.mp4", "b.WAV", ".env", "notes.py", "recorded/r1.json", "ok.py"]
    bad = {v.split(":")[0] for v in find_violations(tmp_path, names)}
    assert bad == {"a.mp4", "b.WAV", ".env", "notes.py", "recorded/r1.json"}


def test_gitignore_covers_data_and_env():
    text = (ROOT / ".gitignore").read_text()
    for pattern in ("data/", ".env", "*.mp4", "*.wav", "node_modules/", ".venv/"):
        assert re.search(rf"^{re.escape(pattern)}$", text, re.M), pattern


def test_detector_catches_mpeg_ts_but_not_typescript(tmp_path):
    """Review A0, finding 3: archive segments are .ts files; TypeScript is too."""
    packet = b"\x47\x40\x00\x10" + b"\xff" * 184
    (tmp_path / "000001.ts").write_bytes(packet * 4)
    (tmp_path / "app.ts").write_text("export const x: number = 1;\n")
    (tmp_path / "tiny.ts").write_bytes(b"G")
    bad = {v.split(":")[0] for v in find_violations(tmp_path, ["000001.ts", "app.ts", "tiny.ts"])}
    assert bad == {"000001.ts"}


def test_detector_catches_a_stored_model_answer_under_any_path(tmp_path):
    """AFE: a model's stored answer is caught by what it carries, whatever the folder."""
    import json
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "table.json").write_text(json.dumps(
        [{"moment_id": "m", "model": "x", "usage": {"input_tokens": 10, "output_tokens": 2},
          "cost_usd": 0.01, "seconds": 3.0}]))
    (tmp_path / "answer.json").write_text(json.dumps({"stop_reason": "end_turn", "content": []}))
    (tmp_path / "plain.json").write_text(json.dumps({"cost_usd": None, "name": "x"}))
    bad = {v.split(":")[0] for v in find_violations(tmp_path, ["tests/table.json", "answer.json",
                                                                "plain.json"])}
    assert bad == {"tests/table.json", "answer.json"}
