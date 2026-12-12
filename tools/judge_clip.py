"""Judge one clip folder and print the verdict table (block AV).

    .venv/bin/python -m tools.judge_clip data/evening/clips/clip-0001 [--edit edit.json]
        [--db data/evening/greffier.db] [--store DIR] [--json]

The edit comes from --edit, or from the evening's database next to the clips
folder (read from a copy, never written). Without --store the verdict is kept
next to the clip; for a read-only folder give --store.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from engine.core.db import evening_path
from engine.judge import judge_clip, voice_from_signals
from engine.judge.config import load_config


def edit_from_db(db: Path, clip_id: str) -> tuple[dict, list | None]:
    with tempfile.TemporaryDirectory() as d:
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(db) + suffix)
            if src.exists():
                shutil.copy(src, Path(d) / (db.name + suffix))
        conn = sqlite3.connect(Path(d) / db.name)
        row = conn.execute("SELECT data FROM clips WHERE id=?", (clip_id,)).fetchone()
        if row is None:
            raise SystemExit(f"clipul {clip_id} nu e în {db}")
        clip = json.loads(row[0])
        if not clip.get("edit_id"):
            raise SystemExit(f"clipul {clip_id} nu are montaj (e un clip la comandă)")
        edit = json.loads(conn.execute("SELECT data FROM edits WHERE id=?",
                                       (clip["edit_id"],)).fetchone()[0])
        try:
            voice = voice_from_signals(conn, edit, float(load_config()["voice_min_singing"]))
        except Exception:
            voice = None
        conn.close()
    return edit, voice


def print_table(v: dict) -> None:
    print(f"Verdict: {v['verdict'].upper()}  ({v.get('reason', '')})")
    print(f"{'nr':>3} {'sursa':<6} {'interval (s)':<14} {'cadre':>5}  probleme")
    for c in v.get("cuts", []):
        span = f"{c['start']:.1f}–{c['end']:.1f}".replace(".", ",")
        probs = "; ".join(c.get("reasons", [])) or ("—" if c.get("checked") else "nevăzut")
        print(f"{c['index'] + 1:>3} {str(c.get('source_id')):<6} {span:<14} {len(c.get('frames', [])):>5}  {probs}")
    s = v.get("sound") or {}
    print(f"sunet: nivel {s.get('level_db')} dB, prima secundă {s.get('start_db')} dB, "
          f"saturat {s.get('clipped_fraction')}, probleme: {s.get('defects')}")
    if v.get("replace_cuts"):
        print("de înlocuit: cadrele", ", ".join(str(i + 1) for i in v["replace_cuts"]))
    extra = {k: v.get(k) for k in ("frames_asked", "request_s", "elapsed_s", "cost_usd", "usage",
                                   "from_store") if k in v}
    print(extra)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("clip")
    ap.add_argument("--edit")
    ap.add_argument("--db")
    ap.add_argument("--store")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    clip = Path(a.clip).expanduser()
    voice = None
    if a.edit:
        edit = json.loads(Path(a.edit).read_text())
    else:
        db = Path(a.db) if a.db else evening_path(clip.parent.parent)
        edit, voice = edit_from_db(db, clip.name)
    v = judge_clip(clip, edit, voice=voice, store_dir=a.store)
    if a.json:
        print(json.dumps(v, ensure_ascii=False, indent=1))
    else:
        print_table(v)


if __name__ == "__main__":
    main()
