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


def test_no_audio_accepted_as_fill_footage(tmp_path: Path):
    """AF: a take without a sound track (a drone) is accepted without a switch: silence
    is added, and the preset marks it fill footage (it cannot be aligned on sound)."""
    src = tmp_path / "mut.mov"
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24:duration=3", "-c:v", "mpeg4",
        "-metadata", "creation_time=2026-08-20T21:15:00.000000Z", str(src))
    res = pm.prepare(src, tmp_path / "out")
    assert res.ok, res.message
    assert _probe(res.output).ok and not res.has_sound
    assert res.recorded_at and res.recorded_at.startswith("2026-08-20T21:15")
    preset = tmp_path / "p.json"
    pm.write_preset([res], preset, "x", "own", "unknown", tmp_path, 1.0)
    spec = json.loads(preset.read_text(encoding="utf-8"))["sources"][0]
    assert spec["fill"] is True and spec["continuous"] is True
    assert spec["recorded_at"].startswith("2026-08-20T21:15")


def test_large_fast_upright_take_comes_out_at_the_working_size(tmp_path: Path):
    """AF: a take larger than the working size and faster than 30 fps comes out with
    its short side at WORK_SHORT and half the frame rate; one held upright (rotation
    tag) comes out upright; the hardware encoder is used where there is one."""
    src = tmp_path / "mare.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=2880x1620:rate=50:duration=2",
        "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(tmp_path / "flat.mp4"))
    _ff("-display_rotation", "90", "-i", str(tmp_path / "flat.mp4"), "-c", "copy", str(src))
    res = pm.prepare(src, tmp_path / "out")
    assert res.ok and res.action == "convert", res.message
    assert (res.width, res.height) == (1440, 2560)
    assert abs(res.fps - 25) < 0.01
    assert res.encoder in ("h264_videotoolbox", "libx264")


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


def test_two_takes_with_the_same_name_get_two_outputs_and_reuse_needs_the_same_source(tmp_path):
    """AFE: two cameras that both write C0001.MOV never share one output; a prepared
    file is reused only when it came from the same source with the same options."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    for d, rate in (("a", 25), ("b", 30)):
        _ff("-f", "lavfi", "-i", f"testsrc2=size=640x360:rate={rate}:duration=2",
            "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "mpeg4", "-c:a", "aac", "-shortest",
            str(tmp_path / d / "C0001.MOV"))
    out = tmp_path / "out"
    rc = pm.main([str(tmp_path / "a" / "C0001.MOV"), "--fill", str(tmp_path / "b" / "C0001.MOV"),
                  "--out", str(out), "--media-root", str(tmp_path)])
    assert rc == 0
    preset = json.loads((out / "preset.json").read_text(encoding="utf-8"))
    uris = [s["uri"] for s in preset["sources"]]
    assert len(set(uris)) == 2, uris
    again = pm.prepare(tmp_path / "a" / "C0001.MOV", out)
    assert again.action == "kept"
    other = pm.prepare(tmp_path / "b" / "C0001.MOV", out)  # same name, another file
    assert other.action != "kept"
