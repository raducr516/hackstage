"""Render process: `python -m engine.render <check|clip|watch|edit> ...`.

  check                                     ffmpeg-full, libass, hardware encoder
  clip [--source ID] [--start T --end T]    a clip on demand (default: the last
       [--length 20] [--id clip-0001]       20 s in the archive of the first source)
  watch                                     the render process (A8): every edit
                                            without a clip, one at a time, to the queue
  edit EDIT_ID                              one edit rendered by hand
  text --id CLIP [--style ugc] [--texts JSON] [--rev N]
                                            A10: a new text layer on an existing clip
  profile --id CLIP --profile ugc [--new-id clip-0009]
                                            A10: the clip's moment edited again with
                                            another profile, rendered into a new clip
The data directory is GREFFIER_DATA (default data/evening). The server starts
`clip` as a separate process; SIGTERM stops it and leaves nothing behind.
"""
from __future__ import annotations

import argparse
import sys

from engine.capture.evening import Evening
from engine.render.clip import ClipError, default_interval, render_on_demand
from engine.render.tools import RenderToolsError, check_render_tools


def pick_source(ev: Evening, source_id: str | None):
    sources = ev.sources()
    if source_id:
        found = [s for s in sources if s.id == source_id]
        if not found:
            raise ClipError(f"Sursa „{source_id}” nu există în seara curentă.")
        if found[0].fill:  # AFE: its sound is another moment's (or silence)
            raise ClipError(f"Sursa „{found[0].name}” e imagine de umplutură: sunetul ei nu e al "
                            "serii, deci nu poate da singură un clip. Alegeți o cameră a serii.")
        return found[0]
    rows = {r["id"]: r["media"] for r in ev.conn.execute("SELECT id, media FROM sources")}
    for s in sources:
        if rows.get(s.id) == "av" and s.capture_state in ("running", "ended") and not s.fill:
            return s
    raise ClipError("Nicio sursă cu imagine nu e în captură.")


def render_one_edit(ev: Evening, edit_id: str) -> int:
    """Render one edit by hand (it may already have a clip: this makes another)."""
    import json

    from engine.core import contract as c
    from engine.render.edit import render_edit
    from engine.render.live import Renderer
    row = ev.conn.execute("SELECT e.data AS e, m.data AS m FROM edits e JOIN moments m "
                          "ON m.id = e.moment_id WHERE e.id=?", (edit_id,)).fetchone()
    if row is None:
        print(f"Montajul {edit_id} nu există.", file=sys.stderr)
        return 2
    ed, m = c.Edit.model_validate_json(row["e"]), json.loads(row["m"])
    prof = Renderer(ev).profiles.get(ed.profile_id)
    try:
        clip = render_edit(ev.conn, ev.root, ed, m, ev.sources(), prof)
    except ClipError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(clip.model_dump_json())
    return 0


def run_text(ev: Evening, args) -> int:
    """A10: style or text change; on failure the clip says so (`text_state` failed)."""
    import json

    from engine.queue import store
    from engine.render import text as text_layer
    body = json.loads(args.texts) if args.texts else {}
    subs = body.pop("subtitles", None)
    import signal

    def _stop(*_):  # AF: a SIGTERM becomes an exception, so the clip ends "failed"
        raise SystemExit(143)
    try:
        signal.signal(signal.SIGTERM, _stop)
    except ValueError:  # not the main thread (tests)
        pass
    try:
        clip = text_layer.apply(ev.conn, ev.root, args.id, style_id=args.style, texts=body or None,
                                subtitles=subs, rev=args.rev)
    except BaseException as exc:  # noqa: BLE001  the previous final.mp4 stays
        # AF (review A10 no. 2): an interruption also ends "failed", never "rendering"
        why = str(exc) if isinstance(exc, (text_layer.TextError, ClipError)) else \
            f"{type(exc).__name__}: {exc}"
        if not isinstance(exc, Exception):
            why = "Stratul de text a fost întrerupt; încearcă din nou."
        store.mark_text(ev.conn, args.id, "failed", why[:300])
        if not isinstance(exc, Exception):
            raise
        ev.journal(f"Stratul de text al clipului {args.id} nu a ieșit: {why}"[:400])
        print(why, file=sys.stderr)
        return 2
    what = f"stilul {clip.style_id}" if args.style else "textele"
    ev.journal(f"Clipul {clip.id}: {what} aplicat în {clip.timings_s.get('restyle', 0):g} s".replace(".", ",")
               + " (doar stratul de text; montajul și copia fără text neatinse).")
    print(clip.model_dump_json())
    return 0


def run_profile(ev: Evening, args) -> int:
    from engine.queue import store
    from engine.render import text as text_layer
    new_id = args.new_id or store.next_clip_id(ev.conn)
    try:
        clip = text_layer.reprofile(ev, args.id, args.profile, new_id)
    except Exception as exc:  # noqa: BLE001
        ev.journal(f"Clipul {args.id} nu a putut fi refăcut pe profilul {args.profile}: {exc}"[:400])
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        store.release_render(ev.conn, new_id)
    ev.journal(f"Clipul {args.id} refăcut pe profilul {args.profile}: {clip.id}, {clip.duration_s:g} s, "
               f"în {clip.timings_s.get('reprofile', 0):g} s".replace(".", ",") + ".")
    print(clip.model_dump_json())
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.render")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    cl = sub.add_parser("clip")
    cl.add_argument("--source")
    cl.add_argument("--start", type=float)
    cl.add_argument("--end", type=float)
    cl.add_argument("--length", type=float, default=20.0)
    cl.add_argument("--id")
    cl.add_argument("--offset", type=float,
                    help="the source's offset_s the request was checked against")
    sub.add_parser("watch")
    ed = sub.add_parser("edit")
    ed.add_argument("edit_id")
    tx = sub.add_parser("text")
    tx.add_argument("--id", required=True)
    tx.add_argument("--style")
    tx.add_argument("--texts", help="JSON {top_text?, name_band?, post_text?, subtitles?}")
    tx.add_argument("--rev", type=int)
    pr = sub.add_parser("profile")
    pr.add_argument("--id", required=True)
    pr.add_argument("--profile", required=True)
    pr.add_argument("--new-id")
    args = ap.parse_args(argv)
    try:
        ffmpeg = check_render_tools()
    except RenderToolsError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    if args.cmd == "check":
        print(f"ffmpeg pentru randare: {ffmpeg} (subtitles, h264_videotoolbox)")
        return 0

    if args.cmd == "watch":
        from engine.render.live import main_watch
        main_watch()
        return 0
    ev = Evening()
    if args.cmd == "edit":
        return render_one_edit(ev, args.edit_id)
    if args.cmd == "text":
        return run_text(ev, args)
    if args.cmd == "profile":
        return run_profile(ev, args)
    try:
        src = pick_source(ev, args.source)
        if args.offset is not None:  # one offset from the check to the cut
            src = src.model_copy(update={"offset_s": args.offset})
        if args.start is None or args.end is None:
            start, end = default_interval(ev.conn, src, args.length)
            if args.end is not None:
                start, end = args.end - args.length, args.end
        else:
            start, end = args.start, args.end
        clip = render_on_demand(ev.conn, ev.root, src, start, end, clip_id=args.id)
    except ClipError as exc:
        ev.journal(f"Clipul la comandă nu a ieșit: {exc}", args.source)
        print(str(exc), file=sys.stderr)
        return 2
    total = str(clip.timings_s.get("total", 0)).replace(".", ",")
    ev.journal(f"Clip la comandă gata: {clip.id}, {clip.duration_s:g} s din „{src.name}”, "
               f"randat în {total} s.", src.id, render_s=clip.timings_s.get("total", 0))
    print(clip.model_dump_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
