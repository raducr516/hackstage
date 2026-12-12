"""The edit's entry point on the command line (card A7).

    python -m engine.edit show [--moment ID] [--json]   the edits the brain made
    python -m engine.edit make MOMENT_ID [--save] [--json]  plan one moment's edit now

The data directory is GREFFIER_DATA (default data/evening). The brain makes the
edit of every `ready` moment by itself; `make` is for looking at one again.
"""
from __future__ import annotations

import argparse
import json
import sys

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.edit import data
from engine.edit.plan import EditError


def text(ed: c.Edit) -> str:
    num = lambda x, d=2: f"{x:.{d}f}".replace(".", ",")  # noqa: E731
    tempo = f"{num(ed.tempo_bpm, 1)} BPM" if ed.tempo_bpm else "fără ritm"
    lines = [f"{ed.id} · {ed.moment_id} · profil {ed.profile_id} · {tempo} · "
             f"{num(ed.clip_start_t)}–{num(ed.clip_end_t)} s ({num(ed.clip_end_t - ed.clip_start_t, 1)} s) · "
             f"sunet: {ed.audio_source_id} · {len(ed.cuts)} cadre"]
    for i, x in enumerate(ed.cuts, 1):
        angle = getattr(x.angle, "value", x.angle)
        extra = f" imagine de la {num(x.picture_start_t)} s" if x.borrowed else ""
        lines.append(f"{i:2d}. {num(x.start_t):>8}–{num(x.end_t):>8}  {x.source_id:<10} {angle:<8} "
                     f"{num(x.beats, 1):>5} bătăi{extra}  {x.reason}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.edit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show")
    s.add_argument("--moment")
    s.add_argument("--json", action="store_true")
    m = sub.add_parser("make")
    m.add_argument("moment_id")
    m.add_argument("--save", action="store_true")
    m.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    ev = Evening()
    if args.cmd == "show":
        eds = [e for e in data.edits(ev.conn) if args.moment in (None, e.moment_id)]
    else:
        try:
            eds = [data.make_edit(ev, args.moment_id)]
        except EditError as exc:
            print(f"montajul nu s-a putut face: {exc}", file=sys.stderr)
            return 1
        if args.save:
            data.save_edit(ev, eds[0])
    if args.json:
        print(json.dumps([e.model_dump(mode="json") for e in eds], ensure_ascii=False, indent=1))
    else:
        print("\n\n".join(text(e) for e in eds) or "niciun montaj încă")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
