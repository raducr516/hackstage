"""Card B0, step 4: a file in any format comes out of tools.prepare_media
accepted by the A1 start-up check (engine.capture.media.probe)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools import prepare_media as pm

FFMPEG = pm.ffmpeg_bin()
ROOT = Path(__file__).resolve().parents[2]


def _ff(*args: str) -> None:
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


def _probe(path: Path):
    # A1 reads GREFFIER_FFMPEG; point it at the binary the tool uses
    os.environ["GREFFIER_FFMPEG"] = FFMPEG
    from engine.capture.media import probe
    return probe(str(path))


def test_bad_input_is_refused_then_accepted(tmp_path: Path):
    """VP9 + Opus in MKV, variable frame rate: A1 refuses it, the tool fixes it."""
    src = tmp_path / "telefon.mkv"
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-vf", "select='not(mod(n\\,7))+not(mod(n\\,3))'", "-fps_mode", "vfr",
        "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "1M",
        "-c:a", "libopus", "-shortest", str(src))
    assert not _probe(src).ok, "fișierul de test ar trebui refuzat de A1"

    out_dir = tmp_path / "out"
    preset = tmp_path / "preset.json"
    rc = pm.main([str(src), "--out", str(out_dir), "--preset", str(preset),
                  "--name", "Test B0", "--media-root", str(tmp_path)])
    assert rc == 0
    after = _probe(out_dir / "telefon.mp4")
    assert after.ok, after.message
    assert (after.width, after.height) == (1280, 720)
    assert after.has_audio
    data = json.loads(preset.read_text(encoding="utf-8"))
    src0 = data["sources"][0]
    assert src0["uri"] == "out/telefon.mp4"
    assert src0["rights"] == "organizer_preview"
    assert src0["input_kind"] == "file" and src0["start_position_s"] == 0


def test_good_input_is_copied_not_reencoded(tmp_path: Path):
    src = tmp_path / "bun.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=4",
        "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264", "-g", "50",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src))
    res = pm.prepare(src, tmp_path / "out")
    assert res.ok and res.action == "copy", res.message
    assert _probe(res.output).ok


def test_no_audio_refused_unless_silence_requested(tmp_path: Path):
    src = tmp_path / "mut.mov"
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24:duration=3", "-c:v", "mpeg4", str(src))
    res = pm.prepare(src, tmp_path / "out")
    assert not res.ok and "sunet" in res.message
    res = pm.prepare(src, tmp_path / "out", add_silence=True)
    assert res.ok, res.message
    assert _probe(res.output).ok


def test_sound_only_source_becomes_wav(tmp_path: Path):
    src = tmp_path / "mix.mp3"
    _ff("-f", "lavfi", "-i", "sine=duration=3", "-c:a", "libmp3lame", str(src))
    res = pm.prepare(src, tmp_path / "out")
    assert res.ok, res.message
    assert res.output.suffix == ".wav"
    p = _probe(res.output)
    assert p.ok and p.media == "audio"


def test_cut_probe_segment(tmp_path: Path):
    """Step 5: the probes are cut with the same tool (--start, --length, --out-name)."""
    src = tmp_path / "lung.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=12",
        "-f", "lavfi", "-i", "sine=duration=12", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(src))
    res = pm.prepare(src, tmp_path / "out", start_s=3, length_s=5, out_name="proba")
    assert res.ok, res.message
    assert res.output.name == "proba.mp4"
    assert abs(_probe(res.output).duration_s - 5) < 0.15


def test_cli_help():
    r = subprocess.run([sys.executable, "-m", "tools.prepare_media", "--help"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and "H.264" in r.stdout
