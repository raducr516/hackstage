"""What a chat request does (card A11): operations on a clip and on the evening.

Every operation on a clip makes a new clip in the queue and leaves the original as
it was. A recut is a new edit of the clip's moment with what the person asked for
as prices in the same plan (engine/edit/plan.py `EditInput.wish`); the analysis is
not redone: Claude's table of the cameras is the stored one (no new request), the
people come from the evening's `people` table, so the crop trajectories of shots
that stay the same come out the same. A clip asked for by a person is not judged
by the last word: it passes the technical check (engine/render/verify.py) and
enters the queue. A style change only redoes the text layer, on a copy of the clip.
When a request cannot be met the reply says why and nothing changes.
"""
from __future__ import annotations

import json
import os
import shutil
import time

from engine.capture.evening import Evening
from engine.core import contract as c
from engine.core import db
from engine.queue import store as queue

ANGLE_RO = {"wide": "cadrul larg", "medium": "planul mediu", "closeup": "prim-planul",
            "crowd": "publicul", "aerial": "cadrul aerian"}
MIN_LEN_S = 5.0
MAX_LEN_S = 60.0
RENDER_WAIT_S = 120.0


class CannotDo(Exception):
    """The request cannot be met; the message (Romanian) says why."""


def ro(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def mmss(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{int(t % 60):02d}"


# ---------------------------------------------------------------- reading


def edit_of(conn, edit_id: str | None) -> c.Edit | None:
    if not edit_id:
        return None
    r = conn.execute("SELECT data FROM edits WHERE id=?", (edit_id,)).fetchone()
    return c.Edit.model_validate_json(r[0]) if r else None


def target_clip(conn, clip_id: str | None, moment_id: str | None) -> c.Clip | None:
    """The clip named, else the newest clip of the moment named, else the newest
    clip of a moment in the queue."""
    if clip_id:
        return queue.get_clip(conn, clip_id)
    clips = [x for x in queue.list_clips(conn) if x.moment_id and x.edit_id]
    if moment_id:
        clips = [x for x in clips if x.moment_id == moment_id]
    return clips[-1] if clips else None


def seconds_by(edit: c.Edit, key) -> dict:
    out: dict = {}
    for x in edit.cuts:
        k = key(x)
        out[k] = out.get(k, 0.0) + (x.end_t - x.start_t)
    return out


def cuts_word(n: int) -> str:
    return "1 cadru" if n == 1 else f"{n} cadre"


def describe(edit: c.Edit) -> str:
    return " → ".join(f"{x.source_id}{' (împrumutat)' if x.borrowed else ''} "
                      f"{ANGLE_RO.get(str(x.angle), str(x.angle))} {ro(x.end_t - x.start_t)} s"
                      for x in edit.cuts)


def same_cuts(a: c.Edit, b: c.Edit) -> bool:
    if len(a.cuts) != len(b.cuts):
        return False
    return all(x.source_id == y.source_id and abs(x.start_t - y.start_t) < 0.05
               and abs(x.end_t - y.end_t) < 0.05 and x.virtual == y.virtual
               and x.borrowed == y.borrowed for x, y in zip(a.cuts, b.cuts))


def mobile_sources(ev: Evening) -> list[str]:
    """Cameras the evening names as a phone or a mobile camera (by their name or a
    phone upload); never guessed from a file name."""
    out = []
    ups = {}
    try:
        from engine.capture import uploads as up
        ups = {f"src-{u.id}": u for u in up.all_uploads(ev.conn)}
    except Exception:  # noqa: BLE001
        pass
    from engine.chat.rules import plain
    for s in ev.sources():
        name = plain(s.name or "")
        u = ups.get(s.id)
        if "mobil" in name or "telefon" in name or (u is not None and str(getattr(u, "origin", "")) == "phone"):
            out.append(s.id)
    return out


# ---------------------------------------------------------------- the window


def snap(t: float, downs: list[float], within: float) -> float:
    near = [d for d in downs if abs(d - t) <= within]
    return min(near, key=lambda d: abs(d - t)) if near else t


def new_window(op: dict, a: float, b: float, peak: float, lo: float, hi: float,
               downs: list[float], bar: float) -> tuple[float, float, str] | None:
    """(start, end, what was done) for a shortening or a moved start, on bar starts."""
    length = b - a
    if op.get("half") or op.get("shorter") or op.get("shorten_to_s"):
        if op.get("shorten_to_s"):
            want = float(op["shorten_to_s"])
        elif op.get("half"):
            want = length / 2
        else:
            want = length * 0.65
        if want < MIN_LEN_S - 1e-6:
            raise CannotDo(f"Un clip mai scurt de {MIN_LEN_S:g} secunde nu mai spune nimic; clipul are "
                           f"acum {ro(length)} s și a rămas cum era.")
        if want >= length - 0.5:
            raise CannotDo(f"Clipul are deja {ro(length)} s, nu mai mult de {ro(want)} s; a rămas cum era.")
        # the peak stays inside, at about two fifths of the clip
        start = min(max(a, peak - 0.4 * want), b - want)
        inside = [d for d in downs if a - 0.01 <= d <= b - want + bar / 2]
        if inside:
            start = min(inside, key=lambda d: abs(d - start))
        end = start + want
        ends = [d for d in downs if start + MIN_LEN_S <= d <= min(b, hi) + 0.01]
        if ends:
            end = min(ends, key=lambda d: abs(d - (start + want)))
        end = min(end, b)
        return round(start, 3), round(end, 3), f"scurtat de la {ro(length)} s la {ro(end - start)} s"
    if op.get("shift_start_s"):
        s = float(op["shift_start_s"])
        start = snap(a + s, downs, bar / 2 + 0.01)
        if start < lo - 0.01:
            raise CannotDo(f"Înainte de {mmss(lo)} nu există imagine și sunet în arhivă; începutul nu "
                           f"se poate muta mai devreme. Clipul a rămas cum era.")
        if b - start < MIN_LEN_S:
            raise CannotDo("Cu începutul mutat atât de târziu clipul ar avea sub "
                           f"{MIN_LEN_S:g} secunde; a rămas cum era.")
        if b - start > MAX_LEN_S:
            raise CannotDo(f"Clipul ar trece de {MAX_LEN_S:g} de secunde; a rămas cum era.")
        if abs(start - a) < 0.05:
            raise CannotDo("Pe bătaie, începutul ar rămâne același; cere o mutare mai mare.")
        word = "mai devreme" if start < a else "mai târziu"
        return round(start, 3), round(b, 3), f"începe cu {ro(abs(start - a))} s {word} (pe începutul de măsură)"
    return None


# ---------------------------------------------------------------- operations


def recut(ev: Evening, clip: c.Clip, op: dict, rid: str) -> tuple[str, str | None]:
    """A new edit of the clip's moment with the request as prices; rendered into a
    new clip. Returns (reply text, new clip id)."""
    from engine.core.fixtures import load_profiles
    from engine.edit import data as edit_data
    from engine.edit.plan import Planner
    from engine.edit.vision import Table, stored
    from engine.render.edit import render_edit
    t0 = time.monotonic()
    conn = ev.conn
    old = edit_of(conn, clip.edit_id)
    if old is None or not clip.moment_id:
        raise CannotDo("Clipul nu are un montaj al unei faze (e un clip la comandă); nu se poate "
                       "re-tăia. Cere un clip al unei faze.")
    moment = edit_data.moment_row(conn, clip.moment_id)
    wishes = db.get_meta(conn, "chat_wishes") or {}
    wish = {k: v for k, v in (wishes.get(old.id) or {}).items() if k != "window"}
    inp = edit_data.gather(ev, moment, "edit-chat", clip.profile_id)
    planner = Planner(inp)
    lo, hi = planner.coverage()
    r = inp.rhythm
    downs = sorted(r.downbeats)
    bar = 4 * 60.0 / r.tempo if r.tempo else 2.0
    a, b = old.clip_start_t, old.clip_end_t
    did = []
    win = new_window(op, a, b, float(moment["peak_t"]), lo, hi, downs, bar)
    if win:
        a, b, what = win
        did.append(what)
    vt = None
    have = stored(conn, clip.moment_id)
    if have:
        vt = Table(have)
    known = {s.id for s in inp.sources if s.has_video}
    for side in ("more_sources", "less_sources"):
        if op.get(side):
            ids = []
            for sid in op[side]:
                if sid == "mobile":
                    mob = mobile_sources(ev)
                    if not mob:
                        raise CannotDo("Nicio cameră a serii nu e numită „mobilă” sau „telefon”; "
                                       "spune-i numărul (de exemplu „mai mult din camera 4”). "
                                       "Clipul a rămas cum era.")
                    ids += mob
                elif sid in known:
                    ids.append(sid)
                else:
                    raise CannotDo(f"Camera „{sid}” nu există în seara aceasta (sunt: "
                                   f"{', '.join(sorted(known))}). Clipul a rămas cum era.")
            wish[side] = ids
            other = "less_sources" if side == "more_sources" else "more_sources"
            wish[other] = [x for x in wish.get(other, []) if x not in ids] or None
            did.append(("mai mult din " if side == "more_sources" else "mai puțin din ") + ", ".join(ids))
    for side in ("more_angles", "less_angles"):
        if op.get(side):
            angles = [x for x in op[side] if x in ANGLE_RO]
            if side == "more_angles":
                for ang in angles:
                    if ang in ("wide", "crowd", "aerial") and not any(
                            sh.angle == ang and sh.end_t > a and sh.start_t < b and sh.source_id in known
                            for sh in inp.shots):
                        extra = ""
                        if ang == "crowd":
                            extra = " Nicio cameră nu arată sala"
                            if inp.rules.get("borrowed_shots") and any(sh.angle == "crowd" for sh in inp.shots):
                                extra = " Există cadre cu publicul în altă parte a serii; cere „cu cadre împrumutate”."
                            else:
                                extra += " în toată seara." if not any(sh.angle == "crowd" for sh in inp.shots) \
                                    else " în acest interval."
                        raise CannotDo(f"În intervalul clipului ({mmss(a)}–{mmss(b)}) nu există cadre cu "
                                       f"{ANGLE_RO[ang]}.{extra} Clipul a rămas cum era.")
            else:
                have_any = any(str(x.angle) in angles for x in old.cuts)
                if not have_any and not win:
                    raise CannotDo(f"Clipul nu are {', '.join(ANGLE_RO[x] for x in angles)}; nu e nimic de "
                                   "scos. Clipul a rămas cum era.")
            wish[side] = angles
            other = "less_angles" if side == "more_angles" else "more_angles"
            wish[other] = [x for x in wish.get(other, []) if x not in angles] or None
            did.append(("mai mult " if side == "more_angles" else "mai puțin ")
                       + ", ".join(ANGLE_RO[x] for x in angles))
    for key in ("focus", "open_on"):
        if op.get(key):
            who = op[key]
            if who != "singer":
                if vt is None or who not in vt.looks:
                    raise CannotDo("Pentru faza aceasta nu am tabelul lui Claude cu interpreții, deci nu "
                                   "știu pe cine să caut. Clipul a rămas cum era.")
            wish[key] = who
            name = "cel care cântă" if who == "singer" else f"{who} ({vt.looks.get(who, '')})"
            did.append(("accent pe " if key == "focus" else "începe pe ") + name)
    if op.get("borrowed") is not None:
        on = bool(op["borrowed"])
        if not on and not any(x.borrowed for x in old.cuts) and not win and len(did) == 0:
            raise CannotDo("Clipul nu are cadre împrumutate; nu e nimic de scos. Clipul a rămas cum era.")
        wish["borrowed"] = on
        did.append("cu cadre împrumutate" if on else "fără cadre împrumutate")
    if op.get("max_shots"):
        wish["max_shots"] = max(1, min(8, int(op["max_shots"])))
        did.append(f"cel mult {wish['max_shots']} cadre")
    if not did:
        raise CannotDo("Cererea nu schimbă nimic în montaj. Clipul a rămas cum era.")
    wish = {k: v for k, v in wish.items() if v is not None}
    wish["window"] = [a, b]
    new_id = queue.next_clip_id(conn)
    wait_until = time.monotonic() + RENDER_WAIT_S
    while True:  # one render at a time (the brain's clips too)
        held = queue.claim_render(conn, new_id, os.getpid())
        if held is None:
            break
        if time.monotonic() > wait_until:
            raise CannotDo(f"Se randează de prea mult timp alt clip ({held['clip_id']}); încearcă din nou.")
        time.sleep(0.5)
    try:
        edit = edit_data.make_edit(ev, clip.moment_id, stored_only=True, profile_id=clip.profile_id,
                                   wish=wish)
        if op.get("borrowed") is True and not any(x.borrowed for x in edit.cuts):
            raise CannotDo("Nu există cadre de împrumutat potrivite pentru acest clip: împrumutul ia "
                           "doar public, plan larg sau aerian din afara intervalului clipului, iar aici "
                           "camerele cu asemenea cadre filmează chiar intervalul clipului. Clipul a "
                           "rămas cum era.")
        if same_cuts(edit, old):
            raise CannotDo("Cu regulile montajului (tăieturi pe începuturi de măsură, fața întreagă, "
                           "imaginea pe cine cântă) montajul nou ar ieși la fel ca acesta: "
                           f"{describe(old)}. Clipul a rămas cum era.")
        t_edit = time.monotonic() - t0
        with db.write(conn):
            wishes = db.get_meta(conn, "chat_wishes") or {}
            wishes[edit.id] = wish
            db.set_meta(conn, "chat_wishes", wishes)
        edit_data.save_edit(ev, edit)
        profiles = {p.id: p for p in load_profiles()}
        prof = profiles.get(clip.profile_id) or profiles["label"]
        try:
            new = render_edit(conn, ev.root, edit, moment, ev.sources(), prof, clip_id=new_id,
                              texts=clip.texts)
        except BaseException:
            # the edit leaves with its render: the render process must not pick it up
            # later as an edit without a clip (and judge it as the brain's)
            with db.write(conn):
                conn.execute("DELETE FROM edits WHERE id=?", (edit.id,))
            raise
        if clip.style_id != new.style_id and clip.style_id in ("label", "ugc"):
            from engine.render import text as text_layer
            new = text_layer.apply(conn, ev.root, new.id, style_id=clip.style_id)
    finally:
        queue.release_render(conn, new_id)
    took = round(time.monotonic() - t0, 2)
    new = new.model_copy(update={"timings_s": {**new.timings_s, "edit": round(t_edit, 2), "chat": took}})
    queue.update_clip(conn, new)
    before = seconds_by(old, lambda x: str(x.angle))
    after = seconds_by(edit, lambda x: str(x.angle))
    change = []
    for ang in sorted(set(before) | set(after)):
        if abs(before.get(ang, 0) - after.get(ang, 0)) > 0.3:
            change.append(f"{ANGLE_RO.get(ang, ang)} {ro(before.get(ang, 0))} → {ro(after.get(ang, 0))} s")
    text = (f"Gata: {new.id} ({ro(new.duration_s)} s, {cuts_word(len(edit.cuts))}), din {clip.id}: "
            f"{'; '.join(did)}. Montajul: {describe(edit)}."
            + (f" Pe unghiuri: {', '.join(change)}." if change else "")
            + f" Făcut în {ro(took)} s. Cerut de un om, deci intră în coadă fără ultimul cuvânt "
              f"(doar verificarea tehnică). {clip.id} a rămas cum era.")
    with db.write(conn):
        ev.journal(f"Chat {rid}: clipul {new.id} ({ro(new.duration_s)} s, {cuts_word(len(edit.cuts))}, montajul "
                   f"{edit.id}) din {clip.id}: {'; '.join(did)}; făcut în {ro(took)} s. Clip cerut de un om: "
                   "nu trece prin ultimul cuvânt, doar prin verificarea tehnică.")
    return text, new.id


def restyle(ev: Evening, clip: c.Clip, style_id: str, rid: str) -> tuple[str, str]:
    """Another style: a copy of the clip (clean.mp4 untouched) with a new text layer."""
    from engine.render import text as text_layer
    from engine.render.text import styles
    known = sorted(styles())
    if style_id not in known:
        raise CannotDo(f"Stilul „{style_id}” nu există; sunt: {', '.join(known)}. Clipul a rămas cum era.")
    if not clip.files.clean:
        raise CannotDo("Clipul la comandă nu are copia fără text; stilul nu se poate schimba.")
    if clip.style_id == style_id:
        raise CannotDo(f"Clipul are deja stilul {style_id}. Clipul a rămas cum era.")
    t0 = time.monotonic()
    conn = ev.conn
    base = queue.clips_dir(ev.root)
    new_id = queue.next_clip_id(conn)
    tmp, final = base / f"{queue.TMP_PREFIX}{new_id}", base / new_id
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        for name in ("clean.mp4", "final.mp4", "poster.jpg"):
            src = base / clip.id / name
            if src.is_file():
                try:
                    os.link(src, tmp / name)
                except OSError:
                    shutil.copy2(src, tmp / name)
        # final.mp4 is written again by the text layer: never through the shared link
        if (tmp / "final.mp4").exists():
            (tmp / "final.mp4").unlink()
            shutil.copy2(base / clip.id / "final.mp4", tmp / "final.mp4")
        os.replace(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    rec = clip.model_copy(update={
        "id": new_id, "files": c.ClipFiles(clean=f"/media/clips/{new_id}/clean.mp4",
                                           final=f"/media/clips/{new_id}/final.mp4",
                                           poster=f"/media/clips/{new_id}/poster.jpg"),
        "status": c.ClipStatus.review if clip.status in ("approved", "sent", "rejected") else clip.status,
        "created_at": __import__("engine.capture.evening", fromlist=["now_iso"]).now_iso(),
        "text_state": "rendering", "text_error": None})
    with db.write(conn):
        queue.add_clip(conn, rec)
    try:
        new = text_layer.apply(conn, ev.root, new_id, style_id=style_id)
    except BaseException as exc:
        queue.mark_text(conn, new_id, "failed", str(exc)[:300])
        raise
    took = round(time.monotonic() - t0, 2)
    new = new.model_copy(update={"timings_s": {**new.timings_s, "chat": took}})
    queue.update_clip(conn, new)
    with db.write(conn):
        ev.journal(f"Chat {rid}: clipul {new_id} cu stilul {style_id}, din {clip.id}, în {ro(took)} s "
                   "(doar stratul de text; montajul și copia fără text neatinse).")
    return (f"Gata: {new_id}, {clip.id} cu stilul {style_id.upper() if style_id == 'ugc' else style_id.capitalize()}"
            f", în {ro(took)} s (doar stratul de text; montajul e același). {clip.id} a rămas cum era."), new_id


def standing(ev: Evening, op: dict, rid: str) -> str:
    """A standing instruction: the weights every later edit of the evening uses."""
    conn = ev.conn
    cur = db.get_meta(conn, "chat_standing") or {}
    did = []
    for side, other in (("more_angles", "less_angles"), ("less_angles", "more_angles")):
        if op.get(side):
            cur[side] = sorted(set(op[side]) & set(ANGLE_RO))
            cur[other] = [x for x in cur.get(other, []) if x not in cur[side]]
            did.append(("mai mult " if side == "more_angles" else "mai puțin ")
                       + ", ".join(ANGLE_RO[x] for x in cur[side]))
    for side in ("more_sources", "less_sources"):
        if op.get(side):
            ids = [x for x in op[side] if x != "mobile"] + (mobile_sources(ev) if "mobile" in op[side] else [])
            if not ids:
                raise CannotDo("Nicio cameră a serii nu e numită „mobilă” sau „telefon”; spune-i numărul.")
            cur[side] = ids
            did.append(("mai mult din " if side == "more_sources" else "mai puțin din ") + ", ".join(ids))
    if op.get("focus"):
        cur["focus"] = op["focus"]
        did.append("accent pe cel care cântă" if op["focus"] == "singer" else f"accent pe {op['focus']}")
    if op.get("borrowed") is not None:
        cur["borrowed"] = bool(op["borrowed"])
        did.append("cu cadre împrumutate" if op["borrowed"] else "fără cadre împrumutate")
    if op.get("kinds"):
        cur["kinds"] = list(op["kinds"])
        did.append("faze căutate: " + ", ".join(op["kinds"]))
    if not did:
        raise CannotDo("Consemnul nu spune ce să se schimbe (de exemplu „de acum, mai mult cadru larg”).")
    with db.write(conn):
        db.set_meta(conn, "chat_standing", cur)
        ev.journal(f"Chat {rid}: consemn pentru restul serii: {'; '.join(did)}.")
    return (f"De acum, montajele serii țin cont de: {'; '.join(did)}. Clipurile deja făcute rămân cum sunt; "
            "pentru unul dintre ele cere o re-tăiere.")


def find(ev: Evening, what: str, rid: str) -> tuple[str, str | None]:
    """A moment in the journal: where the voice came in, or the strongest moment."""
    conn = ev.conn
    lines = [json.loads(r[0]) for r in conn.execute("SELECT data FROM journal ORDER BY seq")]
    moments = [json.loads(r[0]) for r in conn.execute("SELECT data FROM moments ORDER BY created_seq")]
    clips = [x for x in queue.list_clips(conn) if x.start_t is not None]

    def clip_at(t: float):
        got = [x for x in clips if x.start_t - 0.01 <= t <= (x.end_t or 0) + 0.01]
        return got[-1].id if got else None
    if what == "voice":
        from engine.chat.rules import plain
        hits = [j for j in lines if j.get("kind") == "music" and "voce" in plain(j.get("text", ""))
                and "oprit" not in plain(j.get("text", ""))]
        if not hits:
            raise CannotDo("Jurnalul serii nu are nicio intrare a vocii (nicio linie „Se cântă cu vocea”).")
        t = float(hits[0]["t"])
        cid = clip_at(t)
        text = (f"Vocea intră la {mmss(t)} (jurnalul: „{hits[0]['text']}”)."
                + (f" Clipul care o prinde: {cid}." if cid else " Niciun clip nu acoperă clipa aceea încă."))
    else:
        live = [m for m in moments if m.get("status") != "dropped"]
        if live:
            m = max(live, key=lambda m: (m.get("score_total", 0), -m.get("peak_t", 0)))
            t = float(m["peak_t"])
            cid = clip_at(t)
            text = (f"Cel mai tare moment al serii e la {mmss(t)}: {m['id']}, scor {ro(m.get('score_total', 0))} "
                    f"din 100. {m.get('reason', '')}"
                    + (f" Clipul lui: {cid}." if cid else ""))
        else:
            ups = []
            for j in lines:
                if j.get("kind") == "sound" and "urcat" in j.get("text", ""):
                    import re
                    mm = re.search(r"cu (\d+) dB", j["text"])
                    if mm:
                        ups.append((int(mm.group(1)), j))
            if not ups:
                raise CannotDo("Jurnalul serii nu are încă nicio fază și nicio urcare a muzicii.")
            db_, j = max(ups, key=lambda x: x[0])
            t = float(j["t"])
            cid = clip_at(t)
            text = f"Cea mai mare urcare a muzicii e la {mmss(t)} ({db_} dB)." + (f" Clipul: {cid}." if cid else "")
    with db.write(conn):
        ev.journal(f"Chat {rid}: căutare în jurnal → {text}"[:400])
    return text, cid
