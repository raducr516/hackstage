"""Card A9 "Gata când", on cuts of the footage: the people at 5 frames per
second on each cut's small copy, the crop trajectory, and per cut the share of
frames (with a detection) whose subject centre stays in the middle 60 % of the
crop, the largest speed and acceleration against the limits, the visibility,
and the seconds the people and the trajectory took. Then a frame sheet: one
frame per cut, the crop of its middle key, from the small copy (low resolution).

    .venv/bin/python -m tools.measure_reframe [--json out.json] [--sheet out.png]
        [CUT ...]   where CUT = data_dir:source:start:end:angle[:zoom]

Without CUT, the six cuts of block A9: two wide, two close, two handheld (BYAM
cameras of data/m-byam-x1 and the stand-in probe of data/m-proba; there is no
audience or aerial material). The evenings must already be captured (any
`tools.measure_render --preset ...` run makes them).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SIX = [
    ("data/m-byam-x1", "cam1", 88.0, 95.0, "wide", "larg, BYAM camera 1 (doi muzicieni, departe unul de altul)"),
    ("data/m-proba", "proba", 141.7, 157.8, "wide", "larg, proba (regia: plan larg, 16 s)"),
    ("data/m-byam-x1", "cam3", 156.0, 163.0, "closeup", "prim-plan, BYAM camera 3 (ceafa de la 160,5 s)"),
    ("data/m-proba", "proba", 118.9, 131.8, "closeup", "prim-plan, proba (regia: prim-plan, 13 s)"),
    ("data/m-byam-x1", "cam4", 93.5, 100.6, "closeup", "mobilă, BYAM camera 4 (mâini, chitară, solist)"),
    ("data/m-byam-x1", "cam4", 160.0, 168.0, "closeup", "mobilă, BYAM camera 4 (solistul la microfon)"),
]


def measure(data: str, sid: str, a: float, b: float, angle: str, zoom: float = 1.0) -> dict:
    from engine.capture.evening import Evening
    from engine.edit import reframe as rf
    from engine.edit.plan import load_config
    from engine.signals import people as pp
    cfg = load_config()["reframe"]
    ev = Evening(ROOT / data)
    src = next(s for s in ev.sources() if s.id == sid)
    t0 = time.monotonic()
    ppl = pp.people(ev.conn, ev.root, src, a - 0.2, b + 0.2)
    t1 = time.monotonic()
    fr = rf.frame_cut(ppl, a, b, angle, zoom, src.width, src.height, cfg)
    t2 = time.monotonic()
    v, acc = rf.speed_and_accel(fr.keys)
    frames = [t for t in ppl if a <= t <= b]
    with_people = sum(1 for t in frames if ppl[t])
    return {"data": data, "source": sid, "start": a, "end": b, "angle": angle, "zoom": zoom,
            "frames": len(frames), "with_people": with_people, "subject": fr.subject,
            "inside_60": None if fr.inside is None else round(fr.inside, 3),
            "max_speed": round(v, 4), "max_accel": round(acc, 4),
            "speed_limit": cfg["max_speed"], "accel_limit": cfg["max_accel"],
            "visibility": None if fr.visibility is None else round(fr.visibility, 3),
            "keys": len(rf.compress(fr.keys)), "people_s": round(t1 - t0, 2),
            "trajectory_s": round(t2 - t1, 3), "first_key": fr.keys[0], "w": round(fr.w, 4),
            "h": round(fr.h, 4), "mid_key": fr.keys[len(fr.keys) // 2],
            "offset_s": src.offset_s, "width": src.width, "height": src.height}


def sheet(rows: list[dict], out: Path) -> None:
    """One frame per cut from the small copy at the middle key, its crop drawn."""
    from engine.capture.evening import Evening
    from engine.capture.media import ffmpeg_bin
    with tempfile.TemporaryDirectory() as tmp:
        for i, r in enumerate(rows):
            ev = Evening(ROOT / r["data"])
            t, cx, cy = r["mid_key"]
            src_t = t - r["offset_s"]
            row = ev.conn.execute("SELECT file, source_start FROM segments WHERE source_id=? AND "
                                  "track='proxy' AND source_start <= ? AND source_end > ? ",
                                  (r["source"], src_t, src_t)).fetchone()
            w, h = r["w"], r["h"]
            vf = (f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{cx - w / 2:.4f}:ih*{cy - h / 2:.4f},"
                  f"scale=144:256,pad=iw:ih+18:0:0:black,"
                  f"drawtext=text='{i + 1} {r['source']} {r['angle'][:5]}':x=4:y=h-15:fontsize=12:"
                  f"fontcolor=white")
            subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-copyts", "-i",
                            str(ev.root / row["file"]), "-vf", f"select='gte(t,{src_t:.3f})',{vf}",
                            "-frames:v", "1", str(Path(tmp) / f"{i:03d}.png")],
                           check=True, capture_output=True, timeout=30)
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-framerate", "1", "-i",
                        str(Path(tmp) / "%03d.png"), "-vf", f"tile={len(rows)}x1:padding=4:color=gray",
                        "-frames:v", "1", str(out)], check=True, capture_output=True, timeout=30)


def singer_share(data: str) -> list[dict]:
    """The people's rule on every edit of an evening (block A9): while a voice is
    heard, the share of clip time that shows the singer (a close shot of his face,
    or a wide shot framed on him whole), and the longest close shot of a face that
    is not singing. Judged by the edit's own measure (mouth opening while AST hears
    singing; with two faces in a camera, the one whose mouth opens clearly more)."""
    from engine.capture.evening import Evening
    from engine.edit import data as ed_data
    from engine.edit.plan import Planner
    from engine.signals import people as pp
    ev = Evening(ROOT / data)
    by = {s.id: s for s in ev.sources()}
    out = []
    for edit in ed_data.edits(ev.conn):
        inp = ed_data.gather(ev, ed_data.moment_row(ev.conn, edit.moment_id))
        a, b = edit.clip_start_t, edit.clip_end_t
        inp.people = {s.id: pp.people(ev.conn, ev.root, by[s.id], a - 0.5, b + 0.5,
                                      offset_s=s.offset_s, step=1.0)
                      for s in inp.sources if s.has_video and s.id in by}
        pl = Planner(inp)
        pl.window_ = (a, b)
        cands = {c.key: c for c in pl.candidates(a, b)}
        vocal = singer = 0.0
        silent_runs, longest = [], 0.0
        for x in edit.cuts:
            if x.virtual:
                vs = [c for c in cands.values() if c.virtual and c.src.id == x.source_id]
                tracks = pl.tracks_for(x.source_id)
                cd = min(vs, key=lambda c: abs(tracks[c.track].cx - x.crop[0].cx)) if vs else None
            else:
                cd = cands.get(x.source_id)
            run = 0.0
            t = x.start_t
            while t < x.end_t - 1e-6:
                e = min(t + 0.5, x.end_t)
                if pl.vocal_at(t, e) and cd is not None:
                    vocal += e - t
                    term = pl.performer(cd, x.angle, t, e)
                    if term == 0.0:
                        singer += e - t
                    if term >= (pl.cfg["performer"]["idle"] - 1e-9):
                        run += e - t
                    else:
                        run = 0.0
                    longest = max(longest, run)
                t = e
        out.append({"edit": edit.id, "moment": edit.moment_id, "clip": [a, b], "cuts": len(edit.cuts),
                    "virtual_cuts": [(x.start_t, x.end_t, x.reason) for x in edit.cuts if x.virtual],
                    "vocal_s": round(vocal, 2), "singer_s": round(singer, 2),
                    "singer_share": round(singer / vocal, 3) if vocal else None,
                    "longest_silent_close_s": round(longest, 2)})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cuts", nargs="*")
    ap.add_argument("--json")
    ap.add_argument("--sheet")
    ap.add_argument("--singer", help="data dir of an evening: the people's rule on its edits")
    a = ap.parse_args(argv)
    if a.singer:
        rows = singer_share(a.singer)
        for r in rows:
            print(f"{r['edit']} ({r['moment']}, {r['clip'][0]:.1f}–{r['clip'][1]:.1f} s, {r['cuts']} cadre): "
                  f"voce {r['vocal_s']} s, cântărețul {r['singer_s']} s ({r['singer_share']}), "
                  f"cel mai lung prim-plan pe cine nu cântă {r['longest_silent_close_s']} s, "
                  f"virtuale {len(r['virtual_cuts'])}")
            for v in r["virtual_cuts"]:
                print(f"   V {v[0]:.2f}–{v[1]:.2f}: {v[2]}")
        if a.json:
            Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    todo = []
    for spec in a.cuts:
        parts = spec.split(":")
        todo.append((parts[0], parts[1], float(parts[2]), float(parts[3]), parts[4],
                     float(parts[5]) if len(parts) > 5 else 1.0, spec))
    if not todo:
        todo = [(d, s, x, y, ang, 1.0, note) for d, s, x, y, ang, note in SIX]
    rows, bad = [], 0
    for d, s, x, y, ang, zoom, note in todo:
        r = measure(d, s, x, y, ang, zoom)
        r["note"] = note
        rows.append(r)
        ok = ((r["inside_60"] is None or r["inside_60"] >= 0.95)
              and r["max_speed"] <= r["speed_limit"] + 1e-6 and r["max_accel"] <= r["accel_limit"] + 1e-6)
        bad += not ok
        print(f"{'ok ' if ok else 'NU '} {note}: {r['frames']} cadre, {r['with_people']} cu oameni, "
              f"subiect {r['subject']}, centrul în 60%: {r['inside_60']}, viteză {r['max_speed']} "
              f"(≤{r['speed_limit']}), accelerație {r['max_accel']} (≤{r['accel_limit']}), "
              f"vizibilitate {r['visibility']}, chei {r['keys']}, oameni {r['people_s']} s, "
              f"traiectorie {r['trajectory_s']} s")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    if a.sheet:
        sheet(rows, Path(a.sheet))
        print(a.sheet)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
