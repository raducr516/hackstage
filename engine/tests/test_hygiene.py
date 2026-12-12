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
