"""Unealta de pregătire a filmărilor (blocul B0).

Primește o filmare în orice format și o face acceptată de captură (A1):
H.264 cu AAC, număr constant de cadre, cadre-cheie la ~2 s. Verifică rezultatul
cu aceeași verificare pe care o face captura la pornire și scrie presetul serii.
O sursă doar de sunet (mixul de la pupitru) iese WAV. Tot cu ea se taie probele
(`--start`, `--length`, `--out-name`).

    .venv/bin/python -m tools.prepare_media FILM [FILM ...] [--out DOSAR]
        [--preset presets/seara.json] [--name "Seara"] [--rights own]
        [--start 60 --length 180 --out-name proba-3min] [--add-silence]

ffmpeg: GREFFIER_FFMPEG, altfel ffmpeg de pe PATH (unealta doar convertește,
nu are nevoie de libass).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

MEDIA_ROOT = Path(os.environ.get("GREFFIER_MEDIA") or os.environ.get("GREFIER_MEDIA") or Path.home() / "hackstage-date")
DEFAULT_OUT = MEDIA_ROOT / "pregatite"
STANDARD_FPS = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001),
                Fraction(30), Fraction(50), Fraction(60000, 1001), Fraction(60)]
MIN_WIDTH = 640
RIGHTS = ("own", "written_consent", "organizer_preview")
ANGLES = ("wide", "medium", "closeup", "crowd", "broadcast", "unknown")


def ffmpeg_bin() -> str:
    env = os.environ.get("GREFFIER_FFMPEG") or os.environ.get("GREFIER_FFMPEG")
    if env and Path(env).is_file():
        return env
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    beside = Path(ffmpeg_bin()).with_name("ffprobe")
    return str(beside) if beside.is_file() else (shutil.which("ffprobe") or "ffprobe")


def _engine_probe(path: Path):
    """The exact start-up check of A1, run with our ffmpeg."""
    os.environ["GREFFIER_FFMPEG"] = ffmpeg_bin()
    from engine.capture.media import probe
    return probe(str(path))


def _streams(path: Path) -> dict:
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-of", "json", "-show_streams",
                          "-show_format", str(path)], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "ffprobe a eșuat")
    return json.loads(out.stdout or "{}")


def _fps_choice(video: dict) -> Fraction:
    """Nearest standard rate to the average rate (phones record ~29.7 VFR)."""
    def rate(text):
        try:
            r = Fraction(text or "0/0")
            return r if r else None
        except (ValueError, ZeroDivisionError):
            return None
    avg = rate(video.get("avg_frame_rate")) or rate(video.get("r_frame_rate")) or Fraction(30)
    return min(STANDARD_FPS, key=lambda s: abs(float(s) - float(avg)))


def _fmt_fps(f: Fraction) -> str:
    return f"{f.numerator}/{f.denominator}"


@dataclass
class Result:
    ok: bool
    source: Path
    output: Path | None = None
    action: str = ""          # copy | convert | audio | refused
    message: str = ""         # Romanian
    media: str = "av"
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    duration_s: float | None = None
    seconds: float = 0.0
    warnings: list[str] = field(default_factory=list)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "sursa"


def prepare(src: Path | str, out_dir: Path | str = DEFAULT_OUT, *, start_s: float = 0.0,
            length_s: float | None = None, out_name: str | None = None,
            add_silence: bool = False, fps: str | None = None, force: bool = False) -> Result:
    src, out_dir = Path(src).expanduser(), Path(out_dir).expanduser()
    t0 = time.monotonic()
    if not src.is_file():
        return Result(False, src, action="refused", message=f"Fișierul nu există: {src}.")
    try:
        info = _streams(src)
    except RuntimeError as exc:
        return Result(False, src, action="refused", message=f"Fișierul nu se poate citi: {exc}")
    streams = info.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not video and not audio:
        return Result(False, src, action="refused", message="Fișierul nu are nici imagine, nici sunet.")

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_name or src.stem
    cut = ["-ss", f"{start_s:.3f}"] if start_s else []
    dur = ["-t", f"{length_s:.3f}"] if length_s else []
    ff = [ffmpeg_bin(), "-v", "error", "-y", "-nostdin"]

    if not video:  # sound-only source: WAV, as the evening mix
        out = out_dir / f"{stem}.wav"
        if out.resolve() == src.resolve():
            return Result(False, src, action="refused", message="Ieșirea ar suprascrie sursa; alegeți alt --out.")
        cmd = [*ff, *cut, "-i", str(src), *dur, "-vn", "-map", "0:a:0",
               "-c:a", "pcm_s16le", "-ar", "48000", str(out)]
        action = "audio"
    else:
        v = video[0]
        w, h = v.get("width") or 0, v.get("height") or 0
        warnings = []
        if w < MIN_WIDTH:
            return Result(False, src, action="refused",
                          message=f"Rezoluția e prea mică ({w}×{h}); captura are nevoie de cel puțin {MIN_WIDTH} px lățime.")
        if not audio and not add_silence:
            return Result(False, src, action="refused",
                          message="Filmarea nu are sunet, iar sincronizarea se face pe sunet. "
                                  "Dacă vreți totuși unghiul, rulați din nou cu --add-silence.")
        out = out_dir / f"{stem}.mp4"
        if out.resolve() == src.resolve():
            return Result(False, src, action="refused", message="Ieșirea ar suprascrie sursa; alegeți alt --out.")
        # already good (h264 + aac-able sound + CFR) and no cut: copy without re-encoding
        engine_ok = _engine_probe(src).ok if audio else False
        a_codec = audio[0].get("codec_name") if audio else None
        if engine_ok and not (cut or dur) and not force and not fps and a_codec == "aac" \
                and src.suffix.lower() in (".mp4", ".mov", ".m4v"):
            cmd = [*ff, "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
                   "-movflags", "+faststart", str(out)]
            action = "copy"
        else:
            rate = Fraction(fps) if fps else _fps_choice(v)
            gop = max(1, round(2 * float(rate)))
            inputs = [*cut, "-i", str(src)]
            maps = ["-map", "0:v:0"]
            if audio:
                maps += ["-map", "0:a:0"]
            else:
                inputs += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                maps += ["-map", "1:a:0", "-shortest"]
                warnings.append("sunet adăugat: liniște (sursa nu avea sunet)")
            vf = f"fps={_fmt_fps(rate)},scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"
            cmd = [*ff, *inputs, *dur, *maps, "-vf", vf, "-fps_mode", "cfr",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                   "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
                   "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                   "-movflags", "+faststart", str(out)]
            action = "convert"

    tmp = out.with_name(f".tmp-{out.name}")
    cmd[-1] = str(tmp)
    if action != "audio":
        cmd[-1:-1] = ["-f", "mp4"]
    else:
        cmd[-1:-1] = ["-f", "wav"]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0:
        tmp.unlink(missing_ok=True)
        return Result(False, src, action="refused",
                      message="Conversia a eșuat: " + (run.stderr.strip().splitlines() or ["?"])[-1])
    os.replace(tmp, out)

    check = _engine_probe(out)
    res = Result(check.ok, src, out, action, check.message, check.media, check.width,
                 check.height, check.fps, check.duration_s, time.monotonic() - t0,
                 locals().get("warnings", []))
    if not check.ok:
        res.message = "Fișierul convertit tot nu trece verificarea capturii: " + check.message
    return res


def write_preset(results: list[Result], preset_path: Path, name: str, rights: str,
                 angle: str, media_root: Path, speed: float) -> dict:
    sources, seen = [], set()
    for i, r in enumerate(r for r in results if r.ok):
        base = "mix" if r.media == "audio" else f"cam{i + 1}"
        sid = base if base not in seen else f"{base}-{i + 1}"
        seen.add(sid)
        try:
            uri = str(r.output.resolve().relative_to(media_root.resolve()))
        except ValueError:
            uri = str(r.output.resolve())
        sources.append({"id": sid, "name": r.output.stem, "input_kind": "file", "uri": uri,
                        "angle": angle, "rights": rights, "start_position_s": 0})
    preset = {"name": name, "speed": speed, "sources": sources[:4]}
    preset_path.parent.mkdir(parents=True, exist_ok=True)
    preset_path.write_text(json.dumps(preset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return preset


def _fmt(x: float | None, digits: int = 2) -> str:
    return "?" if x is None else f"{x:.{digits}f}".replace(".", ",")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m tools.prepare_media",
        description="Convertește filmări în H.264 cu AAC și număr constant de cadre, "
                    "le verifică la fel ca A1 și scrie presetul serii.")
    ap.add_argument("files", nargs="+", type=Path, help="filmările (orice format) sau un mix audio")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"dosarul de ieșire (implicit {DEFAULT_OUT})")
    ap.add_argument("--preset", type=Path, help="unde se scrie presetul (implicit <out>/preset.json)")
    ap.add_argument("--no-preset", action="store_true", help="nu scrie preset (de ex. la tăierea probelor)")
    ap.add_argument("--name", default="Seară pregătită", help="numele serii din preset")
    ap.add_argument("--rights", choices=RIGHTS, default="organizer_preview",
                    help="eticheta de drepturi (implicit cea mai strictă)")
    ap.add_argument("--angle", choices=ANGLES, default="unknown")
    ap.add_argument("--speed", type=float, default=1.0, choices=[1.0, 4.0])
    ap.add_argument("--media-root", type=Path, default=MEDIA_ROOT,
                    help="căile din preset se scriu relativ la acest dosar (GREFFIER_MEDIA)")
    ap.add_argument("--start", type=float, default=0.0, help="de la ce secundă se taie (probe)")
    ap.add_argument("--length", type=float, help="câte secunde se păstrează (probe)")
    ap.add_argument("--out-name", help="numele fișierului de ieșire, fără extensie (doar cu un fișier)")
    ap.add_argument("--fps", help="cadre pe secundă forțate, de ex. 25 sau 30000/1001")
    ap.add_argument("--add-silence", action="store_true", help="pune liniște unei filmări fără sunet")
    ap.add_argument("--force", action="store_true", help="re-encodează chiar dacă fișierul e deja bun")
    a = ap.parse_args(argv)
    if a.out_name and len(a.files) > 1:
        ap.error("--out-name merge doar cu un singur fișier")

    print(f"ffmpeg: {ffmpeg_bin()}")
    results = []
    for f in a.files:
        r = prepare(f, a.out, start_s=a.start, length_s=a.length, out_name=a.out_name,
                    add_silence=a.add_silence, fps=a.fps, force=a.force)
        results.append(r)
        if r.ok:
            what = {"copy": "copiat fără re-encodare", "convert": "convertit", "audio": "sunet WAV"}[r.action]
            size = f"{r.width}×{r.height}, {_fmt(r.fps, 3)} c/s, " if r.media == "av" else ""
            print(f"BUN   {f.name} → {r.output} ({what}; {size}{_fmt(r.duration_s, 1)} s; "
                  f"în {_fmt(r.seconds, 1)} s)")
            for w in r.warnings:
                print(f"      atenție: {w}")
        else:
            print(f"REFUZ {f.name}: {r.message}")

    if not a.no_preset and any(r.ok for r in results):
        path = a.preset or (a.out / "preset.json")
        preset = write_preset(results, path, a.name, a.rights, a.angle, a.media_root, a.speed)
        print(f"Preset: {path} ({len(preset['sources'])} surse). "
              f"Pornire: .venv/bin/python -m engine.capture start {path}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
