"""The brain process (card A6; plan 6.1 "creierul"): reads the evening's signals,
journal, shots, beats and "Asta!" markers from the database, keeps the moments
and their states, and asks the Redactor. It writes only the `moments`,
`markers.handled` and `editor_calls` rows and system lines of the journal.

The Redactor never blocks it: at most one call in flight; triggers that come
meanwhile are gathered; a call goes out GATHER_S after the first trigger (two
triggers within 5 s make one call) or every ROUTINE_S when the journal has new
lines. Without an answer in 20 s the local decision goes on; a late answer only
completes the texts. Durations are on the show clock, the network wait on real
time (plan 6.5).
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

from engine.capture.evening import Evening, now_iso
from engine.core import contract as c
from engine.core import claude, db
from engine.core.fixtures import load_profiles
from engine.journal import store as journal_store
from engine.moments import detect, editor, score
from engine.signals import potential as pot

EVENING = ""
SEC_NAMES = ("crowd_dev", "level_dev", "cheer", "music", "speech", "level_1s",
             "rise_db", "onset_ratio", "bright_db", "above_usual_db")  # A8U: the music's changes


def has_audience(preset: dict, shots: list, cheer: np.ndarray) -> bool:
    """A8U: the evening has a measurable audience when the preset says so, a shot
    was labelled `crowd`, or the hall index stayed at AUDIENCE_CHEER or more for
    AUDIENCE_S seconds in a row. Nothing else is assumed."""
    return audience_since(preset, shots, cheer) is not None


def audience_since(preset: dict, shots: list, cheer: np.ndarray, cheer_t0: float = 0.0
                   ) -> float | None:
    """Review A8U, no. 3: the show time from which the evening has a measurable
    audience (None: not yet): 0 when the preset says so, else the earliest of the
    first crowd shot's start and the end of the first AUDIENCE_S-second run of
    cheering (the 1 s series starts at `cheer_t0`)."""
    if preset.get("audience") is True:
        return 0.0
    out = [float(s) for s, _, angle in shots if angle == "crowd"]
    run = 0
    for i, x in enumerate(np.nan_to_num(np.asarray(cheer, float))):
        run = run + 1 if x >= detect.AUDIENCE_CHEER else 0
        if run >= detect.AUDIENCE_S:
            out.append(cheer_t0 + i)
            break
    return min(out) if out else None


# ---------------------------------------------------------------- reading


class Reader:
    """Signal chunks read once (by rowid) and put on the show clock on demand."""

    def __init__(self, ev: Evening):
        self.ev = ev
        self.rowid = 0
        self.chunks: dict[tuple[str, str], list[tuple[float, float, np.ndarray]]] = {}
        self.journal_seq = 0
        self.drops: list[tuple[str | None, float | None, float]] = []  # (source, source_t, t)

    def refresh(self) -> None:
        conn = self.ev.conn
        for r in conn.execute("SELECT rowid, source_id, source_t0, dt, data FROM signal_chunks "
                              "WHERE rowid > ? ORDER BY rowid", (self.rowid,)).fetchall():
            self.rowid = r["rowid"]
            for name, vals in json.loads(r["data"]).items():
                self.chunks.setdefault((r["source_id"], name), []).append(
                    (r["source_t0"], r["dt"], np.asarray(vals, float)))
        for j in journal_store.lines(conn, self.journal_seq):
            self.journal_seq = j.seq
            if j.kind == "music" and "bass_rise_db" in j.values:
                self.drops.append((j.source_id, j.source_t, j.t))

    def series(self, sid: str, name: str, offset: float) -> tuple[float, np.ndarray]:
        """One series joined in time order (holes as zeros), on the show clock."""
        parts = sorted(self.chunks.get((sid, name), []), key=lambda x: x[0])
        if not parts:
            return 0.0, np.zeros(0)
        t0, dt = parts[0][0], parts[0][1]
        out: list[float] = []
        for s0, _, v in parts:
            start = int(round((s0 - t0) / dt))
            if start > len(out):
                out += [0.0] * (start - len(out))
            out = out[:max(start, 0)] + list(v)
        return t0 + offset, np.asarray(out, float)


def snapshot(ev: Evening, rd: Reader, cfg: dict) -> detect.Snapshot:
    conn = ev.conn
    rd.refresh()
    offs = journal_store.offsets(conn)
    sources = ev.sources()
    ref = next((s for s in sources if s.sync_reference), None)
    av = [r["id"] for r in conn.execute("SELECT id FROM sources WHERE media='av'")]
    pot_t0, pot_v = rd.series(EVENING, "potential", 0.0)
    flash = np.zeros(len(pot_v))
    for sid in av:  # the largest flash of any source in each curve slot
        f0, fv = rd.series(sid, "flash", offs.get(sid, 0.0))
        if len(fv) and len(pot_v):
            idx = np.floor((f0 + np.arange(len(fv)) * 0.25 - pot_t0) / detect.DT + 1e-9).astype(int)
            ok = (idx >= 0) & (idx < len(pot_v))
            np.maximum.at(flash, idx[ok], fv[ok])
    sec: dict[str, np.ndarray] = {}
    sec_t0 = 0.0
    if ref is not None:
        got = {}
        for name in SEC_NAMES:
            t0, v = rd.series(ref.id, name, offs.get(ref.id, 0.0))
            if len(v):
                got[name] = (t0, v)
        if got:  # one start for all: a series that begins later is padded (A8U)
            sec_t0 = min(t0 for t0, _ in got.values())
            for name, (t0, v) in got.items():
                k = int(round(t0 - sec_t0))
                sec[name] = np.r_[np.zeros(k), v] if k > 0 else v
    shots = [(r["start_t"], r["end_t"], r["angle"]) for r in conn.execute(
        "SELECT start_t, end_t, angle FROM shots ORDER BY start_t")]
    downbeats = np.asarray([r["source_t"] + offs.get(r["source_id"], 0.0) for r in conn.execute(
        "SELECT source_id, source_t FROM beats WHERE downbeat=1 ORDER BY source_t")], float)
    drops = [(st + offs.get(sid, 0.0)) if (sid in offs and st is not None) else t
             for sid, st, t in rd.drops]
    spans = conn.execute("SELECT MIN(g.start_t), MAX(g.end_t) FROM segments g JOIN sources s "
                         "ON s.id = g.source_id WHERE g.track='archive' AND s.media='av'").fetchone()
    archive = (spans[0], spans[1]) if spans and spans[0] is not None else None
    from engine.edit.data import archive_spans, merge_spans
    picture = merge_spans([sp for sid in av for sp in archive_spans(conn, sid)])
    sound = archive_spans(conn, ref.id) if ref is not None else []
    markers = [(r["id"], r["t"]) for r in conn.execute(
        "SELECT id, t FROM markers WHERE handled=0 ORDER BY id")]
    preset = db.get_meta(conn, "preset") or {}
    saved = bool(preset.get("usual_levels"))
    data_len = len(sec.get("crowd_dev", []))
    from engine.capture.evening import capture_over
    ended = (capture_over(conn, sources)  # A13: a playlist with recordings to come is not over
             and ev.worker_pid("audio") is None and ev.worker_pid("shots") is None)
    since = audience_since(preset, shots, sec.get("cheer", np.zeros(0)), sec_t0)
    return detect.Snapshot(now_t=ev.now_t(), pot_t0=pot_t0, pot=pot_v, flash=flash, sec_t0=sec_t0,
                           sec=sec, drops=drops, shots=shots, downbeats=downbeats, archive=archive,
                           baseline=saved or data_len >= 90, markers=markers, ended=ended, cfg=cfg,
                           picture=picture, sound=sound,
                           audience=since is not None, audience_since=since)


# ---------------------------------------------------------------- the brain


def profile_for(ev: Evening) -> c.Profile:
    preset = db.get_meta(ev.conn, "preset") or {}
    want = preset.get("profile", "label")
    profiles = {p.id: p for p in load_profiles()}
    return profiles.get(want, profiles["label"])


def resolve_mode() -> tuple[str, str]:
    """(mode, why): `live` only when D8 says yes and the key is there."""
    want = os.environ.get("GREFFIER_EDITOR", "recorded")
    if want == "live":
        ok, why = editor.live_allowed()
        if not ok:
            return "recorded", why
    return (want if want in ("local", "recorded", "live") else "recorded"), ""


class Brain:
    def __init__(self, ev: Evening, mode: str | None = None):
        self.ev = ev
        self.cfg = pot.load_config()
        self.profile = profile_for(ev)
        self.rules = self.profile.rules.model_dump()
        self.det = detect.Detector(self.rules, scorer=score.score, clock_iso=now_iso)
        # review a13, nr. 1: a restarted brain takes back its moments, ids and scan
        self.det.restore([json.loads(r["data"]) for r in ev.conn.execute(
            "SELECT data FROM moments ORDER BY created_seq, id")], db.get_meta(ev.conn, "detector"))
        self._saved_state: dict | None = None
        self.rd = Reader(ev)
        self.mode, why = (mode, "") if mode else resolve_mode()
        if why:
            self._system(f"Redactorul merge pe răspunsuri înregistrate: {why}.")
        self.preset_name = (db.get_meta(ev.conn, "preset") or {}).get("name", "seara")
        self.n_calls = ev.conn.execute("SELECT COALESCE(MAX(n), 0) FROM editor_calls").fetchone()[0]
        self.trig_seen = 0
        self.queue_since: float | None = None
        self.queued: set[str] = set()
        self.last_call_t = 0.0
        self.last_call_seq = 0
        self.inflight: editor.Pending | None = None
        self.inflight_t = 0.0
        self.snap: detect.Snapshot | None = None
        self.edited: set[str] | None = None  # moments that already have an edit (A7)
        self.edit_failures: dict[str, tuple[int, float]] = {}  # id -> (tries, show time)
        self.noted: set[tuple[str, bool]] = set()  # review A8U, no. 1: score notes already logged
        from engine.edit import data as edit_data
        if edit_data.people_enabled():  # A9: the people models ready before the first edit
            # in this thread: a second thread on the Mac's GPU next to the brain's own
            # detection left a three-camera evening without a single moment (seen once)
            from engine.signals import people
            people.warm()

    # -------------------------------------------------------- journal and rows
    def _system(self, text: str) -> None:
        with db.write(self.ev.conn):
            self.ev.journal(text)

    def _write(self, moments: list[detect.Moment]) -> None:
        if not moments:
            return
        conn = self.ev.conn
        with db.write(conn):
            seq = conn.execute("SELECT COALESCE(MAX(updated_seq), 0) FROM moments").fetchone()[0]
            for m in moments:
                seq += 1
                row = conn.execute("SELECT data FROM moments WHERE id=?", (m.id,)).fetchone()
                old = json.loads(row["data"]) if row is not None else {}
                if old.get("status") == "edited":
                    m.status = "edited"  # the edit (A7) marked it: the brain keeps that
                elif old.get("status") == "dropped" and old.get("reason", "").startswith("Clipul nu a ieșit"):
                    m.status, m.reason = "dropped", old["reason"]  # the render gave up (A8)
                valid, note = score.checked(m)  # review A8U, no. 1: never stops the brain
                if note and (m.id, valid is None) not in self.noted:
                    self.noted.add((m.id, valid is None))  # once per moment, not at every pass
                    self.ev.journal(note)
                if valid is None:
                    continue
                data = json.dumps(valid, ensure_ascii=False)
                conn.execute("INSERT INTO moments(id, created_seq, updated_seq, data) VALUES (?,?,?,?) "
                             "ON CONFLICT(id) DO UPDATE SET updated_seq=excluded.updated_seq, "
                             "data=excluded.data", (m.id, seq, seq, data))

    # -------------------------------------------------------- one pass
    def step(self) -> int:
        snap = self.snap = snapshot(self.ev, self.rd, self.cfg)
        changed = self.det.update(snap)
        self._write(changed)
        state = self.det.state(snap.pot_t0)
        if state != self._saved_state:  # review a13, nr. 1: what a restart needs
            with db.write(self.ev.conn):
                db.set_meta(self.ev.conn, "detector", state)
            self._saved_state = state
        self._last_resort(snap)
        self._more_clips(snap)
        self._edit_ready(snap)
        if snap.markers:
            with db.write(self.ev.conn):
                self.ev.conn.executemany("UPDATE markers SET handled=1 WHERE id=?",
                                         [(i,) for i, _ in snap.markers])
        self._schedule(snap)
        return len(changed)

    def _last_resort(self, snap: detect.Snapshot) -> None:
        """A12: every source has ended and no automatic clip was queued (no edit, no
        clip of a moment, no moment ready or still open): the strongest window of the
        curve becomes one moment, with a line in the journal. Once per evening."""
        if not snap.ended or os.environ.get("GREFFIER_LAST_RESORT", "1") == "0" or \
                db.get_meta(self.ev.conn, "last_resort"):
            return
        conn = self.ev.conn
        if conn.execute("SELECT 1 FROM edits LIMIT 1").fetchone() or conn.execute(
                "SELECT 1 FROM clips WHERE json_extract(data, '$.moment_id') IS NOT NULL "
                "LIMIT 1").fetchone():
            return
        m = self.det.last_resort(snap)
        if m is None:
            return
        self._write([m])
        db.set_meta(conn, "last_resort", m.id)
        span = f"{_clock(m.start_t)}–{_clock(m.end_t)}"
        self._system(f"Seara s-a terminat fără nicio fază: aplicația taie ca clip de rezervă "
                     f"fereastra {span}, unde curba e cea mai puternică ({m.id}).")

    MORE_MAX = 2              # AFE: extra clips of a short evening
    MORE_EVENING_MAX_S = 600.0  # AFE: an evening this short (show clock) may get them

    def _more_clips(self, snap: detect.Snapshot) -> None:
        """AFE: a short evening (a festival take or two) whose preset asks for it
        (`"more_clips": true`), whose sources have all ended and whose moments are all
        done gets up to MORE_MAX more clips, each from a
        stretch no moment covers (`Detector.another`), one at a time, with a line in
        the journal."""
        if not snap.ended or os.environ.get("GREFFIER_MORE_CLIPS", "1") == "0":
            return
        conn = self.ev.conn
        if not (db.get_meta(conn, "preset") or {}).get("more_clips"):
            return  # the preset asks for it (tools/prepare_media writes it for a compilation)
        made = db.get_meta(conn, "more_clips") or []
        if len(made) >= self.MORE_MAX or snap.data_end - snap.pot_t0 > self.MORE_EVENING_MAX_S:
            return
        if not conn.execute("SELECT 1 FROM edits LIMIT 1").fetchone():
            return  # the clip of last resort comes first
        if any(m.status in detect.LIVE for m in self.det.moments) or self.inflight is not None:
            return  # a moment is still on its way: wait for it
        m = self.det.another(snap)
        if m is None:
            with db.write(conn):
                db.set_meta(conn, "more_clips", made + [None] * (self.MORE_MAX - len(made)))
            return
        self._write([m])
        with db.write(conn):
            db.set_meta(conn, "more_clips", made + [m.id])
        self._system(f"Seara e scurtă: încă un clip, din {_clock(m.start_t)}–{_clock(m.end_t)}, "
                     f"o porțiune pe care nicio fază nu o acoperă ({m.id}).")

    # -------------------------------------------------------- the edit (A7)
    EDIT_RETRY_S = 5.0   # show clock between two tries of a failed edit
    EDIT_GIVE_UP_S = 180.0  # show clock after the moment's end
    EDIT_WAIT_MAX_S = 65.0  # show clock after the moment's end: edit with what exists
    # (plan 6.5: the clip within 90 s of the moment's end). At x4 under load the
    # sound process can lag the show clock by more than 30 s; editing earlier
    # would cut the clip at the last committed beat (seen in the short test).
    # A8: 65, not 75: the render takes ~5 s real, 20 s of show clock at x4, and the
    # clip must be in the queue within 90 s (measured 94 s on three BYAM cameras at x4).
    # A8U, a busy laptop: the analysis is bound to the CPU, not to the show clock, so
    # the wait is also at least EDIT_WAIT_MIN_REAL_S of real time (at x4: 160 s of
    # show clock), and the give-up at least EDIT_GIVE_UP_REAL_S. On an idle machine the
    # data comes long before (BYAM x4: edits ~30 s after the end); under load the clip
    # comes later but whole, instead of cut short at the last shot already analysed.
    EDIT_WAIT_MIN_REAL_S = 40.0
    EDIT_GIVE_UP_REAL_S = 90.0

    def _waited(self, m: detect.Moment, snap: detect.Snapshot, show_s: float, real_s: float) -> bool:
        waited = snap.now_t - m.end_t
        return waited >= show_s and waited / max(self.ev.speed(), 1.0) >= real_s

    def _edit_ready(self, snap: detect.Snapshot) -> None:
        """A `ready` moment gets its edit once the beats (they come ~7,5 s late)
        and the shots reach past its end, or the evening is over. The edit marks
        it `edited`."""
        from engine.edit import data as edit_data
        from engine.edit.plan import EditError
        if self.edited is None:
            self.edited = edit_data.edited_moments(self.ev.conn)
        for m in self.det.moments:
            if m.status != "ready" or m.id in self.edited or not self._edit_due(m, snap):
                continue
            n, last = self.edit_failures.get(m.id, (0, -1e9))
            if snap.now_t - last < self.EDIT_RETRY_S and not snap.ended:
                continue
            edit_data.LAST_TIMINGS.clear()
            try:
                ed = edit_data.make_edit(self.ev, m.id)
            except EditError as exc:
                # a moment enters `edited` only once its edit is saved (review A7,
                # no. 4): a failure is tried again every 5 s while the evening still
                # brings data (at x4 the shots of three cameras lag by a minute; seen
                # on BYAM), and when the evening is over or after EDIT_GIVE_UP_S the
                # moment is dropped with the reason, so it never stays "gata" silently
                n += 1
                self.edit_failures[m.id] = (n, snap.now_t)
                if not snap.ended and not self._waited(m, snap, self.EDIT_GIVE_UP_S,
                                                       self.EDIT_GIVE_UP_REAL_S):
                    if n == 1:
                        self._system(f"Montajul fazei {m.id} nu s-a putut face încă: {exc}; "
                                     "se reîncearcă.")
                    continue
                m.status = "dropped"
                m.reason = f"Montajul nu s-a putut face: {exc}."
                self._write([m])
                self._system(f"Montajul fazei {m.id} nu s-a putut face: {exc}; faza e lăsată.")
                continue
            took = dict(edit_data.LAST_TIMINGS)  # A9: the reframing time of this edit
            edit_data.save_edit(self.ev, ed, took.get("reframe"))
            self.edited.add(m.id)
            m.status = "edited"
            rhythm = (f"pe {ed.tempo_bpm:.1f} BPM".replace(".", ",") if ed.tempo_bpm
                      else "fără ritm, pe secunde")
            dur = f"{ed.clip_end_t - ed.clip_start_t:.1f}".replace(".", ",")
            virt = sum(1 for x in ed.cuts if x.virtual)
            extra = ""
            if "reframe" in took:  # A9: the people, the virtual camera, the reframing time
                extra = (f"; {virt} din camera virtuală" if virt else "") + \
                    f"; reîncadrarea {took['reframe']:.1f} s".replace(".", ",")
            self._system(f"Montajul fazei {m.id}: {len(ed.cuts)} cadre, {dur} s, {rhythm}{extra}.")
            self._one_shot_note(m.id, ed)

    def _one_shot_note(self, mid: str, ed) -> None:
        """A14: a clip has 2-4 shots; one with a single shot says why in the journal."""
        shots = {x.shot for x in ed.cuts}
        if (len(shots) if None not in shots else len(ed.cuts)) >= 2:
            return
        conn = self.ev.conn
        others = [r["id"] for r in conn.execute("SELECT id FROM sources WHERE media='av'")
                  if r["id"] != ed.cuts[0].source_id and conn.execute(
                      "SELECT 1 FROM segments WHERE source_id=? AND track='archive' AND start_t < ? "
                      "AND end_t > ? LIMIT 1", (r["id"], ed.clip_end_t, ed.clip_start_t)).fetchone()]
        why = ("nicio altă cameră nu are imagine în intervalul clipului" if not others else
               "celelalte camere nu au aici o imagine folosibilă (nimeni în cadru, fața tăiată "
               "sau un detaliu care nu ține tot clipul)")
        self._system(f"Montajul fazei {mid} are un singur cadru: {why}.")

    def _edit_due(self, m: detect.Moment, snap: detect.Snapshot) -> bool:
        from engine.edit import data as edit_data
        if snap.ended or self._waited(m, snap, self.EDIT_WAIT_MAX_S, self.EDIT_WAIT_MIN_REAL_S):
            return True
        conn = self.ev.conn
        from engine.capture.evening import reference_at
        at = reference_at(conn, m.peak_t)  # review a13, nr. 2: the moment's own recording
        ref = next((s for s in self.ev.sources() if (s.id == at if at else s.sync_reference)), None)
        until = edit_data.beats_until(conn, ref.id) if ref is not None else None
        if until is None or until < m.end_t + 3.0:
            return False
        for src in self.ev.sources():  # the archive the clip is cut from (indexed ~2-5 s late)
            if src.capture_state != "running":
                continue
            arch = conn.execute("SELECT MAX(end_t) FROM segments WHERE source_id=? AND track='archive'",
                                (src.id,)).fetchone()[0]
            if arch is None or arch < m.end_t + 3.0:
                return False
        for (sid,) in conn.execute("SELECT id FROM sources WHERE media='av'").fetchall():
            end = conn.execute("SELECT MAX(end_t) FROM shots WHERE source_id=?", (sid,)).fetchone()[0]
            seg = conn.execute("SELECT MAX(end_t) FROM segments WHERE source_id=? AND track='proxy'",
                               (sid,)).fetchone()[0]
            if seg is not None and seg > m.end_t + 1.0 and (end is None or end < m.end_t + 1.0):
                return False  # this source has picture past the moment, its shots not yet
        return True

    def _schedule(self, snap: detect.Snapshot) -> None:
        for t, mid in self.det.triggers[self.trig_seen:]:
            if self.queue_since is None:
                self.queue_since = t
            self.queued.add(mid)
        self.trig_seen = len(self.det.triggers)
        if self.inflight is not None:
            self._collect(snap)
            return
        jseq = self.rd.journal_seq
        due = ((self.queue_since is not None and snap.now_t - self.queue_since >= editor.GATHER_S)
               or (snap.now_t - self.last_call_t >= editor.ROUTINE_S and jseq > self.last_call_seq)
               or (snap.ended and self.queue_since is not None))
        if due:
            self.ask(snap)

    def tail(self, snap: detect.Snapshot) -> editor.Tail:
        clips = store_clips(self.ev)
        return editor.Tail(
            now_t=snap.now_t,
            candidates=[score.to_contract(m) for m in self.det.moments
                        if m.status in ("detected", "pending", "ready")],
            instructions=[], cut=[{"start_t": a, "end_t": b} for a, b in clips],
            approved=[], rejected=[])

    def limits(self, snap: detect.Snapshot) -> editor.Limits:
        return editor.Limits(now_t=min(snap.now_t, snap.data_end) if len(snap.pot) else snap.now_t,
                             archive=snap.archive, picture=snap.picture, sound=snap.sound,
                             min_len_s=self.rules["min_len_s"],
                             max_len_s=self.rules["max_len_s"], clips=store_clips(self.ev))

    def local_answer(self) -> dict:
        """The local score in the Redactor's form (step 10): closed moments only."""
        out = []
        for m in self.det.moments:
            if m.status not in ("ready", "pending"):
                continue
            d = score.to_contract(m)
            out.append({k: d[k] for k in ("start_t", "peak_t", "end_t", "status", "kind", "subject",
                                          "score", "confidence", "reason", "top_text", "post_text",
                                          "safety_flags")})
        return {"moments": out}

    def ask(self, snap: detect.Snapshot) -> None:
        self.n_calls += 1
        n = self.n_calls
        journal = journal_store.lines(self.ev.conn)
        request = editor.build_request(self.profile, journal, self.tail(snap))
        self.last_call_t, self.last_call_seq = snap.now_t, self.rd.journal_seq
        self.queue_since, self.queued = None, set()
        if self.mode == "live" and self._over_cap():
            self.mode = "local"
            self._system("Redactorul: plafonul de cost a fost atins; merge doar scorul local.")
        if self.mode == "live":
            self.inflight, self.inflight_t = editor.Pending(n, request, time.monotonic()), snap.now_t
            return
        made_by, answer = "local", None
        if self.mode == "recorded":
            rec = editor.load_recording(self.preset_name, n)
            if rec is not None:
                answer, made_by = rec["answer"], rec.get("made_by", "local")
        if answer is None:
            answer = self.local_answer()
            editor.save_recording(self.preset_name, n, request, answer, "local")
        self._log_call(n, snap.now_t, made_by, {}, None, True, "")
        self.apply(answer, made_by, snap)

    def _collect(self, snap: detect.Snapshot) -> None:
        p = self.inflight
        late = time.monotonic() - p.started > editor.TIMEOUT_S
        if not p.done:
            if late and not getattr(p, "late_noted", False):
                p.late_noted = True
                self._system(f"Redactorul nu a răspuns în {editor.TIMEOUT_S:g} s; merge decizia locală.")
            return
        self.inflight = None
        if p.error or p.result is None:
            self._log_call(p.n, self.inflight_t, "editor", {}, None, False, p.error or "fără răspuns")
            self._system(f"Redactorul: {p.error}; merge decizia locală.")
            return
        answer, usage, latency = p.result
        editor.save_recording(self.preset_name, p.n, p.request, answer, "editor", usage)
        self._log_call(p.n, self.inflight_t, "editor", usage, latency, True, "")
        self.apply(answer, "editor", snap, texts_only=late)

    def _log_call(self, n, t, made_by, usage, latency, ok, note) -> None:
        with db.write(self.ev.conn):
            self.ev.conn.execute(
                "INSERT OR REPLACE INTO editor_calls(n, mode, made_by, t, created_epoch, input_tokens, "
                "output_tokens, cache_read, cache_write, cost_usd, latency_s, ok, note) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (n, self.mode, made_by, round(t, 3), time.time(), usage.get("input_tokens", 0),
                 usage.get("output_tokens", 0), usage.get("cache_read_input_tokens", 0),
                 usage.get("cache_creation_input_tokens", 0), editor.cost_usd(usage) if usage else 0.0,
                 latency, int(ok), note))

    def _over_cap(self) -> bool:
        total, hour = spent(self.ev.conn)
        return total >= editor.CAP_TOTAL_USD or hour >= editor.CAP_HOUR_USD

    # -------------------------------------------------------- applying an answer
    def apply(self, answer: dict, made_by: str, snap: detect.Snapshot, texts_only: bool = False) -> None:
        """Step 6: every proposed moment is checked before anything is cut; the
        same moment proposed twice is recognised by its interval."""
        if made_by != "editor":
            # an answer the local score wrote (now or in an earlier run of this preset):
            # it holds the local decisions, which the detector makes again here
            return
        lim = self.limits(snap)
        items = answer.get("moments", []) if isinstance(answer, dict) else []
        changed = []
        for item in items:
            parts, why = editor.validate(item, lim)
            if why is not None:
                self._system(f"Redactorul a propus o fază ({_span(item)}) respinsă: {why}; "
                             "nu se taie nimic din ea.")
                continue
            m = self._match(float(item["start_t"]), float(item["end_t"]))
            if m is None:
                if texts_only:
                    continue  # a late answer only completes texts
                m = detect.Moment(id=self.det._new_id(), origin="editor", trigger_t=snap.now_t,
                                  start_t=0, peak_t=0, end_t=0, created_at=now_iso())
                self.det.moments.append(m)
            m.reason, m.top_text, m.post_text = item["reason"], item["top_text"], item["post_text"]
            m.safety_flags = list(item["safety_flags"])
            if not texts_only:
                m.start_t, m.peak_t, m.end_t = (float(item[k]) for k in ("start_t", "peak_t", "end_t"))
                m.score = parts.model_dump()
                m.confidence = float(item["confidence"])
                m.kind, m.subject = item["kind"], item["subject"]
                if m.origin != "marker":
                    m.origin = "editor"
                    m.status = item["status"]
            changed.append(m)
        self._write(changed)

    def _match(self, a: float, b: float) -> detect.Moment | None:
        best, best_ov = None, 0.0
        for m in self.det.moments:
            if m.status in ("dropped", "expired"):
                continue
            ov = min(b, m.end_t) - max(a, m.start_t)
            if ov > best_ov:
                best, best_ov = m, ov
        return best

    # -------------------------------------------------------- loop
    # -------------------------------------------------------- people, continuous (A9)
    PEOPLE_BUDGET_S = 0.2   # real seconds of detection per pass of the brain
    PEOPLE_COUNT_HOLD = 2   # frames (1 per second) a new count must hold before the journal says it

    def people_tick(self) -> None:
        """Card A9, step 7 and plan 6.5: the people of every camera at 1 frame per
        second, continuously, while the brain has nothing else to do (at most
        PEOPLE_BUDGET_S per pass; at x4 with several cameras it falls behind and the
        edit detects the rest). The frames are kept, so an edit finds its plan's
        people already there. The journal says how many people a camera shows when
        that changes and holds for two seconds."""
        from engine.edit import data as edit_data
        if not edit_data.people_enabled() or os.environ.get("GREFFIER_PEOPLE_TICK", "1") == "0":
            return
        from engine.signals import people
        conn = self.ev.conn
        if not hasattr(self, "people_done"):
            self.people_done: dict[str, float] = {}
            self.people_count: dict[str, tuple[int, int, int]] = {}  # id -> (said, seen, held)
        t0 = time.monotonic()
        for src in self.ev.sources():
            if time.monotonic() - t0 > self.PEOPLE_BUDGET_S:
                return
            row = conn.execute("SELECT MIN(source_start), MAX(source_end) FROM segments WHERE "
                               "source_id=? AND track='proxy'", (src.id,)).fetchone()
            if row is None or row[1] is None:
                continue
            # whole seconds of the source's own time (the 1-per-second grid), a few per pass
            # A13: reduction step 1 (the laptop cannot keep up): one frame every two seconds
            from engine.core.heartbeat import reduction_level
            every = 2.0 if reduction_level(conn) >= 1 else 1.0
            done = self.people_done.get(src.id, float(np.ceil(row[0])) - 1.0)
            first, last = done + every, float(np.floor(float(row[1]) - 0.5))
            if last < first:
                continue
            upto = min(last, first + 3.0 * every)
            try:
                got = people.people(conn, self.ev.root, src, first - 0.01, upto + 0.01, offset_s=0.0,
                                    step=every)
            except Exception as exc:  # noqa: BLE001  the edit detects what is missing
                self.people_done[src.id] = upto
                self._system(f"Oamenii din imagine („{src.name}”) nu s-au putut detecta: {exc}.")
                continue
            self.people_done[src.id] = upto
            for st in sorted(got):
                n = sum(1 for b in got[st] if b[3] - b[1] >= 0.12)
                said, seen, held = self.people_count.get(src.id, (-1, -1, 0))
                held = held + 1 if n == seen else 1
                if n != said and held >= self.PEOPLE_COUNT_HOLD:
                    word = "nimeni" if n == 0 else ("un om" if n == 1 else f"{n} oameni")
                    text = (f"„{src.name}”: {word} în imagine" if said < 0 else
                            f"„{src.name}”: {word} în imagine (înainte {said})")
                    with db.write(conn):
                        journal_store.append(conn, "scene", text, t=st + src.offset_s,
                                             source_id=src.id, source_t=st,
                                             values={"people": float(n)})
                    said = n
                self.people_count[src.id] = (said, n, held)

    def run(self, interval_s: float = 0.5) -> None:
        idle_since = None
        from engine.core import heartbeat
        while True:
            self.step()
            heartbeat.beat(self.ev.conn, "brain")
            try:
                self.people_tick()
            except Exception:  # noqa: BLE001  never stops the brain
                pass
            if db.get_meta(self.ev.conn, "started_epoch") is None:
                return
            snap = self.snap
            busy = any(m.status in ("detected", "pending") or (  # AFE: an extra clip waits too
                m.status == "ready" and m.id in (db.get_meta(self.ev.conn, "more_clips") or []))
                for m in self.det.moments) or \
                self.inflight is not None or self.queue_since is not None
            if snap.ended and not busy:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since > 1.0:  # one more pass for late markers
                    return
            else:
                idle_since = None
            time.sleep(interval_s)


def _clock(t: float) -> str:
    m, s = divmod(max(0.0, float(t)), 60)
    return f"{int(m)}:{int(s):02d}"


def _span(item: dict) -> str:
    try:
        return f"{float(item['start_t']):.1f}–{float(item['end_t']):.1f} s".replace(".", ",")
    except (KeyError, TypeError, ValueError):
        return "fără timpi"


def store_clips(ev: Evening) -> list[tuple[float, float]]:
    """Intervals already cut into clips (on-demand clips carry them; moment clips
    take their moment's)."""
    out = []
    moments = {r["id"]: json.loads(r["data"]) for r in ev.conn.execute("SELECT id, data FROM moments")}
    for (data,) in ev.conn.execute("SELECT data FROM clips"):
        d = json.loads(data)
        if d.get("start_t") is not None and d.get("end_t") is not None:
            out.append((d["start_t"], d["end_t"]))
        elif d.get("moment_id") in moments:
            m = moments[d["moment_id"]]
            out.append((m["start_t"], m["end_t"]))
    return out


def _has_vision(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vision'").fetchone() is not None


def spent(conn) -> tuple[float, float]:
    """The project's spend on the API (D3), from the one ledger (engine/core/claude.py,
    block AW): the Redactor, Claude looking at the cameras and the last word, every
    evening of this work copy. `conn` is kept for the callers; the cap is not per evening."""
    total, hour, _, _ = claude.spent()
    return total, hour


def cost_state(conn, mode: str | None = None) -> c.Cost:
    if mode is None:
        row = conn.execute("SELECT mode FROM editor_calls ORDER BY n DESC LIMIT 1").fetchone()
        mode = row[0] if row else resolve_mode()[0]
    total, hour, n_all, _ = claude.spent()
    evening = db.get_meta(conn, "started_at")
    ev_total, _, ev_n, per = claude.spent(evening) if evening else (0.0, 0.0, 0, {})
    # C6b (A11): the mode says the calls are real when they are: a paid request this
    # evening (any use: Redactor, cameras, judge, chat), or paid calls allowed now
    if mode != "live" and (ev_n > 0 or any(claude.allowed(u)[0] for u in ("vision", "judge"))):
        mode = "live"
    # A15: offline (forced, or what the evening's processes last found; never a
    # network check here: the server builds this for every state)
    offline, why, since = False, None, None
    if claude.forced_offline():
        offline, why = True, "seara merge pe răspunsurile de la repetiție (pornită așa)"
    else:
        net = claude.net_state()
        if net and not net.get("online") and (net.get("until_epoch") or 0) > time.time():
            offline, why = True, f"{net.get('why') or 'fără internet'}; merge pe răspunsurile de la repetiție"
            from engine.core.heartbeat import iso
            since = iso(float(net.get("since_epoch") or time.time()))
    if offline:
        mode = "recorded"
    return c.Cost(mode=mode, spent_usd=round(total, 4), spent_last_hour_usd=round(hour, 4),
                  cap_total_usd=editor.CAP_TOTAL_USD, cap_hour_usd=editor.CAP_HOUR_USD, calls=ev_n,
                  requests_total=n_all, evening_spent_usd=round(ev_total, 4),
                  evening_by_use={k: round(v, 4) for k, v in per.items()},
                  offline=offline, offline_reason=why, offline_since=since)


def enabled() -> bool:
    return os.environ.get("GREFFIER_BRAIN", "1") != "0"


def main_watch() -> None:
    ev = Evening()
    me = os.getpid()
    try:
        brain = Brain(ev)  # loads the people models (A9)
        from engine.core import warm  # A15: ready before the first frame
        warm.hold(ev, "brain")
        brain.run()
        from engine.core import heartbeat
        heartbeat.done(ev.conn, "brain")
    finally:
        ev.clear_worker_pid("brain", me)

