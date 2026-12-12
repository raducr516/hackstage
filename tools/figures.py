"""The figures of an evening (card A13): `python -m tools.figures --data <folder>`.

Reads only the evening's own database (read-only) and prints a Markdown table
that `docs/cifre.md` takes as it is. `--json` prints the raw values.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.core import db  # noqa: E402
from engine.core.figures import compute  # noqa: E402
from engine.core.db import evening_path


def _n(v, unit: str = "", digits: int = 1) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        v = f"{v:.{digits}f}".replace(".", ",")
    return f"{v}{unit}"


def table(f: dict, preset: str, started: str) -> str:
    restarts = ", ".join(f"{k} {v}" for k, v in sorted(f["restarts"].items())) or "—"
    rows = [
        ("Seara", f"{preset} (pornită {started}, viteza ×{_n(f['speed'], digits=0)})"),
        ("Durata (ceasul serii / ceas real)", f"{_n(f['show_s'], ' s')} / {_n(f['wall_s'], ' s')}"),
        ("Clipuri ale fazelor", _n(f["clips"])),
        ("Clipuri pe oră, toată proba", _n(f["clips_per_hour"])),
        ("Clipuri pe oră, prima trecere a listei",
         f"{_n(f['clips_per_hour_first_pass'])} ({f['clips_first_pass']} clipuri în "
         f"{_n(f['first_pass_s'], ' s')})"),
        ("Latența până la coadă, mediana", _n(f["median_clip_latency_s"], " s")),
        ("Latența până la coadă, percentila 90", _n(f["p90_clip_latency_s"], " s")),
        ("Secunde de captură pierdute", _n(f["capture_lost_s"], " s", 2)),
        ("Segmente lipsă", _n(f["missing_segments"])),
        ("Timpul de lucru pe clip, primele 10 minute", _n(f["work_per_clip_first_10min_s"], " s", 2)),
        ("Timpul de lucru pe clip, ultimele 10 minute", _n(f["work_per_clip_last_10min_s"], " s", 2)),
        ("Costul Claude în seară", _n(f["claude_usd"], " $", 4)),
        ("Costul Claude pe oră (ceas real)", _n(f["claude_usd_per_hour"], " $", 4)),
        ("Costul Claude pe clip", _n(f["claude_usd_per_clip"], " $", 4)),
        ("Reporniri, pe proces", restarts),
        ("Comparația cu publicul", "lipsește: harta „cele mai reluate momente” nu a venit cu filmările"),
    ]
    out = ["| Cifra | Valoarea |", "|---|---|"]
    out += [f"| {a} | {b} |" for a, b in rows]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.figures")
    ap.add_argument("--data", required=True, help="the evening's data folder (GREFFIER_DATA)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    path = evening_path(Path(args.data))  # also opens evenings made before the rename
    if not path.is_file():
        print(f"nu există {path}", file=sys.stderr)
        return 2
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    f = compute(conn)
    if args.json:
        print(json.dumps(f, ensure_ascii=False, indent=1))
        return 0
    pl = db.get_meta(conn, "playlist")
    preset = (pl or {}).get("name") or (db.get_meta(conn, "preset") or {}).get("name", "")
    print(table(f, preset, db.get_meta(conn, "started_at", "") or ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
