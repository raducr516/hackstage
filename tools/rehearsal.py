"""What a rehearsal leaves for the demo (card A15, steps 4 and 5).

`./demo pastreaza` (`save`) keeps, from the evening that ran (or runs), in
`data/repetitie/` (git-ignored; GREFFIER_REHEARSAL moves it):
- `rezerva/<clip>/`: the best clips (files and their queue row), put in the queue
  of every demo evening with the label „de la repetiție” (`load_backups`);
- `raspunsuri/<use>/<ref>/<n>.json`: Claude's answers of that evening, read when
  the network is down or a call passes 20 s (engine/core/claude.py).
A reset of the demo never touches this folder. Nothing here goes into git:
`data/` is ignored and engine/tests/hygiene.py refuses a `raspunsuri/` path or a
file with a model's usage keys.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from engine.core import contract as c
from engine.core import db

ROOT = Path(__file__).resolve().parents[1]
BACKUP_PREFIX = "repetitie-"
KEEP = int(os.environ.get("GREFFIER_BACKUP_CLIPS", "3"))


def rehearsal_root() -> Path:
    return Path(os.environ.get("GREFFIER_REHEARSAL") or ROOT / "data" / "repetitie")


def backups() -> list[tuple[Path, c.Clip]]:
    out = []
    base = rehearsal_root() / "rezerva"
    for d in sorted(base.glob("*")) if base.is_dir() else []:
        try:
            clip = c.Clip.model_validate_json((d / "clip.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (d / "final.mp4").is_file():
            out.append((d, clip))
    return out


def load_backups(ev) -> int:
    """Put the rehearsal's backup clips in this evening's queue, before its own clips
    (ids `repetitie-01`…), labelled `rehearsal`. Returns how many."""
    from engine.queue import store
    n = 0
    for k, (src, clip) in enumerate(backups(), 1):
        cid = f"{BACKUP_PREFIX}{k:02d}"
        if store.get_clip(ev.conn, cid) is not None:
            continue
        dst = ev.root / "clips" / cid
        dst.mkdir(parents=True, exist_ok=True)
        files = {}
        for name in ("final.mp4", "clean.mp4", "poster.jpg"):
            if (src / name).is_file():
                shutil.copy2(src / name, dst / name)
                files[name.split(".")[0]] = f"/media/clips/{cid}/{name}"
        status = clip.status if clip.status in ("ready", "approved", "review") else "ready"
        new = clip.model_copy(update={
            "id": cid, "moment_id": None, "edit_id": None, "rehearsal": True, "status": status,
            "files": c.ClipFiles(**files), "timings_s": {}, "text_state": "idle", "text_error": None})
        with db.write(ev.conn):
            store.add_clip(ev.conn, new)
        n += 1
    if n:
        with db.write(ev.conn):
            ev.journal(f"În coadă sunt {n} clipuri de rezervă de la repetiție "
                       "(eticheta „de la repetiție”).")
    return n


def _rank(clip: c.Clip, scores: dict[str, float]) -> tuple:
    verdict = (clip.judge.verdict if clip.judge else "") or ""
    st = getattr(clip.status, "value", clip.status)
    return (st == "approved", verdict == "bun" or verdict == "good", st == "ready",
            scores.get(clip.moment_id or "", 0.0))


def preset_identity(path: Path | str) -> str | None:
    """A15 (review a15 no. 3): what a preset is, as a hash of its canonical content
    (a playlist with its items), so the answers of one preset are never read for another."""
    import hashlib
    from engine.capture.evening import item_path, load_preset
    try:
        p = load_preset(path)
        parts = [p]
        if "playlist" in p:
            parts += [load_preset(item_path(x)) for x in p["playlist"]]
        text = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    except (OSError, ValueError, TypeError):
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


IDENTITY_FILE = "preset.json"


def kept_identity() -> str | None:
    try:
        return json.loads((rehearsal_root() / IDENTITY_FILE).read_text(encoding="utf-8"))["preset"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def answers_kept() -> bool:
    d = rehearsal_root() / "raspunsuri"
    return d.is_dir() and any(d.rglob("*.json"))


def save(data_root: Path, keep: int = KEEP) -> dict:
    """Keep the best `keep` clips and the answers of the evening in `data_root`.
    The previous backup clips are replaced; answers are added (newer win)."""
    dbf = db.evening_path(data_root)
    if not dbf.is_file():
        raise RuntimeError(f"în {data_root} nu e nicio seară; porniți întâi ./demo și lăsați-o să facă clipuri")
    conn = db.connect(dbf)
    try:
        from engine.queue import store
        clips = [x for x in store.list_clips(conn) if not x.rehearsal and x.moment_id
                 and getattr(x.status, "value", x.status) in ("ready", "approved", "review")
                 and (data_root / "clips" / x.id / "final.mp4").is_file()]
        scores = {}
        for r in conn.execute("SELECT id, data FROM moments"):
            d = json.loads(r["data"])
            sc = d.get("score") or {}
            scores[r["id"]] = float(sum(v for v in sc.values() if isinstance(v, (int, float))))
        preset_path = db.get_meta(conn, "preset_path")
    finally:
        conn.close()
    clips.sort(key=lambda x: _rank(x, scores), reverse=True)
    best = clips[:keep]
    out = rehearsal_root()
    rez = out / "rezerva"
    if best:
        if rez.is_dir():
            shutil.rmtree(rez)
        for k, clip in enumerate(best, 1):
            d = rez / f"{k:02d}-{clip.id}"
            d.mkdir(parents=True)
            for name in ("final.mp4", "clean.mp4", "poster.jpg"):
                f = data_root / "clips" / clip.id / name
                if f.is_file():
                    shutil.copy2(f, d / name)
            (d / "clip.json").write_text(clip.model_dump_json(), encoding="utf-8")
    answers = 0
    ident = preset_identity(preset_path) if preset_path else None
    out.mkdir(parents=True, exist_ok=True)
    (out / IDENTITY_FILE).write_text(json.dumps({"preset": ident, "path": str(preset_path)},
                                                ensure_ascii=False), encoding="utf-8")
    src = data_root / "raspunsuri"
    if src.is_dir():
        for f in src.rglob("*.json"):
            dst = out / "raspunsuri" / f.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            answers += 1
    return {"clips": [x.id for x in best], "answers": answers, "folder": str(out)}
