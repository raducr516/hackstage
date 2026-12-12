"""B15: Verificare artefacte demo de rezervă și capturi README.

Rulează rapid fără a re-înregistra video-ul (re-înregistrarea se face explicit cu
`.venv/bin/python web/e2e/record_demo_b15.py`).
"""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = ROOT / "docs" / "demo"
DEFAULT_MP4 = Path.home() / "Movies" / "Greffier-B15" / "greffier-demo-rezerva-b15.mp4"

EXPECTED_SHOTS = {
    "01-montaj.png": (1920, 1080),
    "02-detectare.png": (1920, 1080),
    "03-subtitrari.png": (1920, 1080),
    "04-livrare.png": (1920, 1080),
    "05-perete.png": (1920, 1080),
    "06-cifre.png": (1920, 1080),
    "07-telefon.png": (390, 844),
}

FORBIDDEN_MEDIA_EXTS = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".m3u8",
    ".wav", ".mp3", ".aac", ".m4a", ".flac", ".ogg", ".opus",
}


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"Nu e PNG valid: {path}"
    return struct.unpack(">II", header[16:24])


def test_readme_screenshots_exist_and_valid():
    for name, expected_dim in EXPECTED_SHOTS.items():
        shot = DEMO_DIR / name
        assert shot.is_file(), f"Lipsește captura: {shot}"
        assert shot.stat().st_size > 10_000, f"Captură prea mică: {shot}"
        assert _png_size(shot) == expected_dim, f"Dimensiune neașteptată pentru {name}"


def test_demo_instructions_present_and_clear():
    doc = DEMO_DIR / "README.md"
    assert doc.is_file(), "Lipsește docs/demo/README.md"
    text = doc.read_text(encoding="utf-8").lower()
    assert "simulare" in text
    assert "sintetic" in text
    assert "record_demo_b15.py" in text
    assert "movies/greffier-b15" in text


def test_no_video_or_audio_in_docs_demo():
    for p in DEMO_DIR.rglob("*"):
        if p.is_file():
            assert p.suffix.lower() not in FORBIDDEN_MEDIA_EXTS, f"Media interzisă în repo: {p}"


def test_local_backup_mp4_valid_and_under_two_minutes():
    if not DEFAULT_MP4.is_file():
        pytest.skip(f"MP4-ul local nu este prezent pe acest checkout ({DEFAULT_MP4}); generează-l cu web/e2e/record_demo_b15.py")
    assert DEFAULT_MP4.stat().st_size > 100_000, "MP4 prea mic"
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_name,width,height",
            "-of",
            "json",
            str(DEFAULT_MP4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    info = json.loads(probe.stdout)
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    assert 30.0 <= duration <= 120.0, f"Durata trebuie să fie <= 120 s (actual: {duration:.2f} s)"
    assert stream["codec_name"] == "h264"
    assert (stream["width"], stream["height"]) == (1920, 1080)


def test_script_blocks_output_inside_repo():
    res = subprocess.run(
        [
            str(ROOT / ".venv" / "bin" / "python"),
            str(ROOT / "web" / "e2e" / "record_demo_b15.py"),
            "--out",
            str(ROOT / "docs" / "demo" / "illegal.mp4"),
        ],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 2
    assert not (ROOT / "docs" / "demo" / "illegal.mp4").exists()
