"""Truth files (block B3): check them, and turn a human's sheet into one.

    .venv/bin/python -m tools.truth check <file.json> [...]
    .venv/bin/python -m tools.truth from-sheet <sheet.txt> --video proba-3min.mp4 \
        --duration 180 [--made-by "Ana"] [-o ~/hackstage-date/proba-3min.adevar.json]

Two formats, both JSON, both kept in ~/hackstage-date/ (never in git):

- `grefier-truth/1` (CONTRACT.md section 9): the cuts of an edited video with
  the angle of each shot. B3 adds optional keys that the contract already
  allows ("other keys are permitted and ignored"): `tempo_bpm`, `tempo_note`,
  `phases` (the moments the human marked, for A6 / C2) and `crowd_peaks`
  (the loudest moments of the hall, for A5).
- `grefier-replayed/1`: a "most replayed" map of a published video, as a list
  of intervals with intensity 0..1 (for A13).

All times are seconds from the start of the video file, not the evening clock.

The sheet is plain text, one item per line, times as `s`, `m:ss` or `m:ss.s`:

    # cuts                         (or "# taieturi")
    0:00 larg
    0:06.0 apropiat cam3 solistul
    # phases                       (or "# faze")
    1:18 1:32 1:48 drop 3 refrenul cu publicul
    # peaks                        (or "# varfuri")
    1:32 urale
    tempo 128 numarat pe refren

Angle words: larg/wide, mediu/medium, apropiat/closeup, public/crowd,
aerian/aerial, altceva/other. A phase line is `start peak end kind
[strength 1-3] [note]`. A cut line is `time angle [camN] [note]`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TRUTH = "grefier-truth/1"
REPLAYED = "grefier-replayed/1"
ANGLES = {"wide", "medium", "closeup", "crowd", "aerial", "other"}
ANGLE_WORDS = {
    "larg": "wide", "mediu": "medium", "apropiat": "closeup", "public": "crowd",
    "aerian": "aerial", "altceva": "other", **{a: a for a in ANGLES},
}
SECTIONS = {"cuts": "cuts", "taieturi": "cuts", "tăieturi": "cuts",
            "phases": "phases", "faze": "phases",
            "peaks": "peaks", "varfuri": "peaks", "vârfuri": "peaks"}
MIN_SHOT_S = 0.25  # shorter than six frames: almost surely a typo


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check(doc: dict) -> list[str]:
    """All problems found, in Romanian, empty when the file is good."""
    if not isinstance(doc, dict):
        return ["fișierul nu e un obiect JSON"]
    fmt = doc.get("format")
    if fmt == TRUTH:
        return _check_truth(doc)
    if fmt == REPLAYED:
        return _check_replayed(doc)
    return [f"`format` trebuie să fie `{TRUTH}` sau `{REPLAYED}`, nu {fmt!r}"]


def _check_head(doc: dict) -> tuple[list[str], float | None]:
    err = []
    if not isinstance(doc.get("video"), str) or not doc["video"].strip():
        err.append("`video` lipsește (calea filmării, relativă la ~/hackstage-date/)")
    dur = doc.get("duration_s")
    if not _num(dur) or dur <= 0:
        err.append("`duration_s` trebuie să fie un număr pozitiv (secunde)")
        dur = None
    return err, dur


def _in(t, dur) -> bool:
    return _num(t) and t >= 0 and (dur is None or t <= dur)


def _check_truth(doc: dict) -> list[str]:
    err, dur = _check_head(doc)
    shots = doc.get("shots")
    if not isinstance(shots, list) or not shots:
        return err + ["`shots` trebuie să fie o listă cu cel puțin o secvență"]
    prev = None
    for i, s in enumerate(shots, 1):
        where = f"secvența {i}"
        if not isinstance(s, dict):
            err.append(f"{where}: nu e un obiect")
            continue
        t = s.get("start_s")
        if not _num(t):
            err.append(f"{where}: `start_s` lipsește sau nu e număr")
            continue
        if i == 1 and t != 0:
            err.append(f"{where}: prima secvență începe la 0, nu la {t}")
        if dur is not None and t >= dur:
            err.append(f"{where}: începe la {t} s, după sfârșitul filmării ({dur} s)")
        if prev is not None and t <= prev:
            err.append(f"{where}: începe la {t} s, nu după secvența dinainte ({prev} s)")
        elif prev is not None and t - prev < MIN_SHOT_S:
            err.append(f"{where}: e la {t - prev:.3f} s după cea dinainte, sub {MIN_SHOT_S} s")
        if s.get("angle") not in ANGLES:
            err.append(f"{where}: unghiul {s.get('angle')!r} nu e unul din {sorted(ANGLES)}")
        prev = t
    if "tempo_bpm" in doc and not (_num(doc["tempo_bpm"]) and 40 <= doc["tempo_bpm"] <= 250):
        err.append("`tempo_bpm` trebuie să fie între 40 și 250")
    for i, p in enumerate(doc.get("phases") or [], 1):
        where = f"faza {i}"
        if not isinstance(p, dict) or not all(_in(p.get(k), dur) for k in ("start_s", "peak_s", "end_s")):
            err.append(f"{where}: `start_s`, `peak_s`, `end_s` trebuie să fie în filmare")
            continue
        if not p["start_s"] <= p["peak_s"] <= p["end_s"] or p["start_s"] == p["end_s"]:
            err.append(f"{where}: trebuie început ≤ vârf ≤ sfârșit, cu început < sfârșit")
        if not isinstance(p.get("kind"), str) or not p["kind"]:
            err.append(f"{where}: `kind` lipsește (de exemplu drop, refren, urale)")
        if "strength" in p and p["strength"] not in (1, 2, 3):
            err.append(f"{where}: `strength` e 1, 2 sau 3")
    for i, p in enumerate(doc.get("crowd_peaks") or [], 1):
        if not isinstance(p, dict) or not _in(p.get("t_s"), dur):
            err.append(f"vârful {i}: `t_s` trebuie să fie în filmare")
    return err


def _check_replayed(doc: dict) -> list[str]:
    err, dur = _check_head(doc)
    if not isinstance(doc.get("url"), str) or not doc["url"].startswith("http"):
        err.append("`url` lipsește (pagina filmării publicate)")
    if not isinstance(doc.get("accessed"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", doc["accessed"]):
        err.append("`accessed` lipsește (data în forma AAAA-LL-ZZ)")
    iv = doc.get("intervals")
    if not isinstance(iv, list) or not iv:
        return err + ["`intervals` trebuie să fie o listă nevidă"]
    prev_end = None
    for i, x in enumerate(iv, 1):
        where = f"intervalul {i}"
        if not isinstance(x, dict) or not (_in(x.get("start_s"), dur) and _in(x.get("end_s"), dur)):
            err.append(f"{where}: `start_s` și `end_s` trebuie să fie în filmare")
            continue
        if x["end_s"] <= x["start_s"]:
            err.append(f"{where}: `end_s` trebuie să fie după `start_s`")
        if prev_end is not None and x["start_s"] < prev_end:
            err.append(f"{where}: se suprapune cu cel dinainte sau nu e în ordine")
        if not (_num(x.get("intensity")) and 0 <= x["intensity"] <= 1):
            err.append(f"{where}: `intensity` e între 0 și 1")
        prev_end = x["end_s"]
    return err


# ---------------------------------------------------------------- the sheet

def parse_time(s: str) -> float:
    m = re.fullmatch(r"(?:(\d+):)?(\d+(?:[.,]\d+)?)", s.strip())
    if not m:
        raise ValueError(f"timp de neînțeles: {s!r} (scrieți 75, 1:15 sau 1:15.5)")
    return round(int(m.group(1) or 0) * 60 + float(m.group(2).replace(",", ".")), 3)


def from_sheet(text: str, video: str, duration_s: float, made_by: str = "") -> dict:
    doc: dict = {"format": TRUTH, "video": video, "duration_s": duration_s}
    if made_by:
        doc["made_by"] = made_by
    shots, phases, peaks = [], [], []
    section = "cuts"
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            if line.startswith("#"):
                word = line.lstrip("#").strip().split(" ")[0].lower()
                if word in SECTIONS:
                    section = SECTIONS[word]
                continue  # any other "#" line is a comment
            parts = line.split()
            if parts[0].lower() == "tempo":
                doc["tempo_bpm"] = float(parts[1].replace(",", "."))
                if len(parts) > 2:
                    doc["tempo_note"] = " ".join(parts[2:])
            elif section == "cuts":
                angle = ANGLE_WORDS.get(parts[1].lower()) if len(parts) > 1 else None
                if angle is None:
                    raise ValueError(f"unghi necunoscut (folosiți {', '.join(sorted(ANGLE_WORDS))})")
                shot = {"start_s": parse_time(parts[0]), "angle": angle}
                rest = parts[2:]
                if rest and re.fullmatch(r"cam\d+", rest[0].lower()):
                    shot["source"] = rest.pop(0).lower()
                if rest:
                    shot["note"] = " ".join(rest)
                shots.append(shot)
            elif section == "phases":
                if len(parts) < 4:
                    raise ValueError("faza are nevoie de început, vârf, sfârșit și fel")
                ph = {"start_s": parse_time(parts[0]), "peak_s": parse_time(parts[1]),
                      "end_s": parse_time(parts[2]), "kind": parts[3]}
                rest = parts[4:]
                if rest and rest[0] in ("1", "2", "3"):
                    ph["strength"] = int(rest.pop(0))
                if rest:
                    ph["note"] = " ".join(rest)
                phases.append(ph)
            else:
                pk = {"t_s": parse_time(parts[0])}
                if len(parts) > 1:
                    pk["note"] = " ".join(parts[1:])
                peaks.append(pk)
        except (ValueError, IndexError) as e:
            raise ValueError(f"rândul {n} ({line!r}): {e}") from None
    doc["shots"] = shots
    if phases:
        doc["phases"] = phases
    if peaks:
        doc["crowd_peaks"] = peaks
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tools.truth", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="verifică unul sau mai multe fișiere")
    c.add_argument("files", nargs="+")
    f = sub.add_parser("from-sheet", help="transcrie foaia text într-un fișier de adevăr")
    f.add_argument("sheet")
    f.add_argument("--video", required=True, help="calea filmării, relativă la ~/hackstage-date/")
    f.add_argument("--duration", type=float, required=True, help="durata filmării, în secunde")
    f.add_argument("--made-by", default="")
    f.add_argument("-o", "--out", help="implicit: tipărit pe ecran")
    a = ap.parse_args(argv)

    if a.cmd == "check":
        bad = 0
        for p in a.files:
            try:
                errs = check(json.loads(Path(p).expanduser().read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError) as e:
                errs = [f"nu se poate citi: {e}"]
            print(f"{p}: {'bun' if not errs else f'{len(errs)} probleme'}")
            for e in errs:
                print(f"  - {e}")
            bad += bool(errs)
        return 1 if bad else 0

    try:
        doc = from_sheet(Path(a.sheet).expanduser().read_text(encoding="utf-8"),
                         a.video, a.duration, a.made_by)
    except ValueError as e:
        print(f"{a.sheet}: {e}", file=sys.stderr)
        return 1
    errs = check(doc)
    out = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    if a.out:
        Path(a.out).expanduser().write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out)
    for e in errs:
        print(f"  - {e}", file=sys.stderr)
    if a.out:
        print(f"{a.out}: {len(doc['shots'])} secvențe, {len(doc.get('phases', []))} faze, "
              f"{'bun' if not errs else f'{len(errs)} probleme'}", file=sys.stderr)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
