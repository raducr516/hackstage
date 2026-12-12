"""Card A7 "Gata când", last line, in one command: an evening on the probe
through the live processes (tools/measure_moments), then the edit of every
moment read back through the edit's entry point (`engine.edit`), with the
checks of the card.

    .venv/bin/python -m tools.measure_edit [--hall A:B] [--marker T ...]
        [--profile label|ugc] [--json out.json]

The moments come from the brain as in a real evening (the constructed hall with
`--hall`, an "Asta!" press with `--marker`). Exit status 1 if a measured line
fails.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# never a paid call from a measurement (review A6, no. 1)
from engine.moments.editor import force_offline  # noqa: E402

force_offline()
MIN_CUTS, MAX_CUTS = 5, 9
FRAME = 1 / 30


def check_edit(ed, moment: dict, regie: list[float], beats: list[float], downs: list[float]
               ) -> tuple[list[str], list[str]]:
    """(report lines, failures) for one edit."""
    lines, bad = [], []
    n = len(ed.cuts)
    lines.append(f"{ed.id} pentru {moment['id']} ({moment['origin']}, {moment['kind']}, "
                 f"{moment['start_t']:.1f}–{moment['peak_t']:.1f}–{moment['end_t']:.1f} s): {n} cadre, "
                 f"{ed.clip_start_t:.2f}–{ed.clip_end_t:.2f} s, tempo {ed.tempo_bpm}")
    if not MIN_CUTS <= n <= MAX_CUTS:
        bad.append(f"{ed.id}: {n} cadre (fișa cere {MIN_CUTS}–{MAX_CUTS})")
    if ed.tempo_bpm and downs and min(abs(ed.clip_start_t - d) for d in downs) > FRAME:
        bad.append(f"{ed.id}: clipul nu începe pe un început de măsură")
    for x in ed.cuts:
        angle = getattr(x.angle, "value", x.angle)
        if angle == "other":
            bad.append(f"{ed.id}: un cadru „altceva” la {x.start_t:.2f} s")
    for x in ed.cuts[1:]:
        t = x.start_t
        near = min((abs(t - r) for r in regie), default=99.0)
        if near <= 1 / 60:
            continue  # the director's cut itself
        if 1 / 60 < near < 0.5 - 1e-3:
            bad.append(f"{ed.id}: tăietura de la {t:.2f} s e la {near:.2f} s de una a regiei")
        if ed.tempo_bpm and beats and min(abs(t - b) for b in beats) > FRAME:
            bad.append(f"{ed.id}: tăietura de la {t:.2f} s nu cade pe bătaie")
    return lines, bad



def replay_twice(ev, ed):
    """Plan the edit's moment twice on the same data with the edit's own id (A12,
    review AF): ids come from a counter, so the comparison checks the edit itself."""
    from engine.edit import data as edit_data
    return tuple(edit_data.make_edit(ev, ed.moment_id, edit_id=ed.id) for _ in range(2))

def main(argv=None) -> int:
    from engine.capture.evening import Evening
    from engine.edit import data as edit_data
    from engine.edit.__main__ import text
    from engine.edit.plan import regie_cuts
    from tools import measure_moments as mm
    ap = argparse.ArgumentParser(prog="python -m tools.measure_edit")
    ap.add_argument("--hall")
    ap.add_argument("--marker", type=float, action="append", default=[])
    ap.add_argument("--profile", choices=("label", "ugc"))
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    args = (["--hall", a.hall] if a.hall else []) + [x for t in a.marker for x in ("--marker", str(t))]
    args += ["--profile", a.profile] if a.profile else []
    code = mm.main(args)
    os.environ["GREFFIER_DATA"] = str(mm.DATA)
    ev = Evening(mm.DATA)
    moments = {r["id"]: json.loads(r["data"]) for r in ev.conn.execute("SELECT id, data FROM moments")}
    eds = edit_data.edits(ev.conn)
    lines, bad = [], []
    if not eds:
        bad.append("niciun montaj")
    for ed in eds:
        m = moments[ed.moment_id]
        inp = edit_data.gather(ev, m)
        regie = sorted(t for ts in regie_cuts(inp).values() for t in ts)
        ln, bd = check_edit(ed, m, regie, inp.rhythm.beats, inp.rhythm.downbeats)
        lines += ln + [text(ed), ""]
        bad += bd
        # the brain made it live, on the data of that moment; now the data is whole,
        # so the determinism check plans twice on the same (final) data
        one, two = replay_twice(ev, ed)
        if one.model_dump_json() != two.model_dump_json():
            bad.append(f"{ed.id}: același set de date nu dă același montaj")
        same = one.model_copy(update={"id": ed.id}).model_dump_json() == ed.model_dump_json()
        lines.append(f"refăcut pe datele de la sfârșitul serii: {len(one.cuts)} cadre, "
                     + ("identic cu cel făcut în timpul serii" if same else
                        "diferă de cel făcut în timpul serii (atunci bătăile și secvențele erau "
                        "doar până puțin după fază)"))
    print("\n".join(lines))
    if a.json:
        Path(a.json).write_text(json.dumps({"edits": [e.model_dump(mode="json") for e in eds],
                                            "failures": bad}, ensure_ascii=False, indent=1))
    if bad:
        print("NU trece linia A7 pe probă: " + "; ".join(bad))
        return 1
    print("fișa A7, linia probei: trece" + ("" if code == 0 else " (dar fișa A6 nu, vezi mai sus)"))
    return code


if __name__ == "__main__":
    sys.exit(main())
