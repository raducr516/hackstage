"""Write fixtures/*.json and profiles/*.json: one deterministic example evening.

Run: .venv/bin/python -m tools.make_fixtures
The scenario is a 3-minute example on the show clock (0..180 s), three sources,
one clear moment (a drop at 92 s) that became an edit and clips, and a second
moment still waiting.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from engine.core import contract as c

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures"
PROF = ROOT / "profiles"
DAY = "2026-12-12T"
TZ = "+02:00"


def at(sec: float) -> str:
    """Wall clock for show time `sec`, show started at 21:30:00 local."""
    total = 21 * 3600 + 30 * 60 + int(sec)
    return f"{DAY}{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}{TZ}"


def dump(model_or_list, name: str, folder: Path = FIX) -> None:
    if isinstance(model_or_list, list):
        data = [m.model_dump(mode="json") for m in model_or_list]
    else:
        data = model_or_list.model_dump(mode="json")
    (folder / f"{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def styles() -> dict:
    """A10: the style of each profile, from config/styles.json."""
    return json.loads((ROOT / "config" / "styles.json").read_text(encoding="utf-8"))


def profiles() -> list[c.Profile]:
    st = styles()
    return [
        c.Profile(
            id="label", name="Label",
            rules=c.ProfileRules(
                weights=c.ScoreWeights(), min_len_s=15, max_len_s=35,
                target_len_s=25, borrowed_shots=False,
            ),
            style=st["label"],
        ),
        c.Profile(
            id="ugc", name="UGC",
            rules=c.ProfileRules(
                weights=c.ScoreWeights(hook=30, strength=25, clarity=15, reaction=20, quality=10),
                min_len_s=10, max_len_s=25, target_len_s=15, borrowed_shots=True,
            ),
            style=st["ugc"],
        ),
    ]


def sources() -> list[c.Source]:
    return [
        c.Source(
            id="src-wide", name="Cameră largă", input_kind="file",
            uri="~/hackstage-date/proba-3min/wide.mp4", angle="wide", rights="own",
            start_position_s=0, offset_s=0.0, sync_confidence=0.0, sync_state="locked",
            sync_reference=True, capture_state="running", width=1920, height=1080, fps=30,
            proxy_url="/media/sources/src-wide/proxy.m3u8",
        ),
        c.Source(
            id="src-close", name="Cameră scenă", input_kind="file",
            uri="~/hackstage-date/proba-3min/close.mp4", angle="closeup",
            rights="written_consent", start_position_s=0, offset_s=1.37,
            sync_confidence=6.8, sync_state="locked", capture_state="running",
            width=1920, height=1080, fps=30,
            proxy_url="/media/sources/src-close/proxy.m3u8",
            # 0.19.0 (AFE): a flat (log) picture, corrected at render
            recorded_at="2026-12-12T19:30:01Z", picture_corrected=True,
        ),
        c.Source(
            id="src-tv", name="Transmisie organizator", input_kind="stream_url",
            uri="http://127.0.0.1:9000/live/program.m3u8", angle="broadcast",
            rights="organizer_preview", start_position_s=12.0, offset_s=-0.48,
            sync_confidence=1.9, sync_state="searching", capture_state="running",
            width=1920, height=1080, fps=25,
            proxy_url="/media/sources/src-tv/proxy.m3u8",
            avoid_regions=[
                c.Region(kind="promo_band", x=0, y=0.86, w=1, h=0.14, label="banda promoțională"),
                c.Region(kind="logo", x=0.86, y=0.04, w=0.11, h=0.08, label="logo"),
            ],
        ),
    ]


def segments() -> list[c.Segment]:
    return [
        c.Segment(source_id="src-wide", index=i, start_t=2.0 * i, end_t=2.0 * i + 2.0,
                  file=f"/media/sources/src-wide/archive/{i:06d}.ts", track="archive")
        for i in range(5)
    ]


def shots() -> list[c.Shot]:
    spec = [
        ("src-wide", 0, 30, "wide", 0.91), ("src-close", 1.37, 22, "closeup", 0.84),
        ("src-tv", 0, 18, "broadcast", 0.77), ("src-close", 22, 58, "medium", 0.71),
        ("src-tv", 18, 47, "crowd", 0.82), ("src-wide", 30, 78, "wide", 0.93),
        ("src-close", 58, 95, "closeup", 0.88), ("src-tv", 47, 96, "broadcast", 0.74),
        ("src-wide", 78, 120, "crowd", 0.79), ("src-close", 95, 140, "closeup", 0.86),
        ("src-tv", 96, 180, "broadcast", 0.70), ("src-wide", 120, 180, "wide", 0.90),
    ]
    return [
        c.Shot(id=f"shot-{i:02d}", source_id=s, start_t=a, end_t=b, angle=ang,
               confidence=conf, thumbnail=f"/media/thumbs/shot-{i:02d}.jpg")
        for i, (s, a, b, ang, conf) in enumerate(spec)
    ]


def journal() -> list[c.JournalLine]:
    rows = [
        (0.0, "system", None, None, "Seara a pornit: 3 surse", {}, 1.0),
        (0.5, "system", "src-wide", "wide", "Captura pornită: Cameră largă", {}, 1.0),
        (0.6, "system", "src-close", "closeup", "Captura pornită: Cameră scenă", {}, 1.0),
        (0.7, "system", "src-tv", "broadcast", "Captura pornită: Transmisie organizator", {}, 1.0),
        (3.2, "speech", "src-wide", "wide", "Artistul salută publicul", {"words": 6}, 0.74),
        (6.0, "sound", "src-wide", "wide", "Aplauze", {"applause": 0.81}, 0.80),
        (9.4, "speech", "src-wide", "wide", "„Ce faceți, București?”", {"words": 3}, 0.69),
        (11.0, "sound", "src-wide", "wide", "Urale", {"cheer": 0.77}, 0.76),
        (12.0, "music", "src-wide", None, "Fără ritm între 0 și 12 s", {}, 0.85),
        (12.4, "music", "src-wide", None, "Începe piesa, 128 BPM", {"bpm": 128.0}, 0.92),
        (14.1, "system", "src-close", None, "Sincronizare prinsă: +1,37 s", {"offset_s": 1.37, "peak_ratio": 6.8}, 0.92),
        (18.0, "scene", "src-tv", "crowd", "Cadru pe public", {"people": 41}, 0.82),
        (22.0, "scene", "src-close", "medium", "Plan mediu pe solist", {"people": 2}, 0.71),
        (25.5, "sound", "src-wide", "wide", "Publicul cântă", {"singing": 0.58}, 0.61),
        (30.0, "scene", "src-wide", "wide", "Cadru larg pe scenă", {"people": 5}, 0.90),
        (34.8, "music", "src-wide", None, "Refren", {"loudness": -9.2}, 0.73),
        (41.0, "scene", "src-tv", "crowd", "Mâini sus în public", {"motion": 0.66}, 0.70),
        (47.0, "scene", "src-tv", "broadcast", "Transmisia schimbă cadrul", {}, 0.74),
        (52.3, "sound", "src-wide", "wide", "Aplauze scurte", {"applause": 0.44}, 0.55),
        (58.0, "scene", "src-close", "closeup", "Prim-plan pe solist", {"people": 1}, 0.88),
        (63.7, "music", "src-wide", None, "Strofă, energie scăzută", {"loudness": -16.4}, 0.68),
        (70.2, "scene", "src-wide", "wide", "Lumini stroboscopice: ignorate la tăieturi", {"flash": 0.93}, 0.88),
        (74.0, "music", "src-wide", None, "Crește tensiunea înainte de drop", {"rise": 0.71}, 0.77),
        (78.0, "scene", "src-wide", "crowd", "Publicul sare", {"motion": 0.84}, 0.79),
        (84.5, "sound", "src-wide", "wide", "Urale puternice", {"cheer": 0.91}, 0.89),
        (88.0, "marker", None, None, "Asta! de pe telefon", {}, 1.0),
        (92.0, "music", "src-wide", None, "Drop", {"loudness": -5.1, "onset": 0.97}, 0.94),
        (92.4, "scene", "src-close", "closeup", "Confetti pe scenă", {"light": 0.88}, 0.81),
        (95.0, "scene", "src-close", "closeup", "Solistul sare pe marginea scenei", {"people": 1}, 0.86),
        (99.0, "sound", "src-wide", "wide", "Publicul strigă refrenul", {"singing": 0.83}, 0.80),
        (104.0, "system", None, None, "Fază detectată: drop la 1:32", {"score": 84.0}, 0.78),
        (110.0, "system", None, None, "Montaj gata: 8 tăieturi, 30 s", {"cuts": 8.0}, 1.0),
        (118.0, "system", None, None, "Clip randat în 21,4 s", {"render_s": 21.4}, 1.0),
        (120.0, "scene", "src-wide", "crowd", "Telefoane ridicate în public", {"people": 60}, 0.79),
        (126.4, "music", "src-wide", None, "Pauză scurtă, fără ritm", {}, 0.81),
        (132.0, "sound", "src-wide", "wide", "Publicul începe să cânte", {"singing": 0.72}, 0.74),
        (141.0, "sound", "src-wide", "wide", "Cântat în cor, vârf", {"singing": 0.88}, 0.82),
        (150.0, "system", None, None, "Fază în așteptare: cor la 2:21", {"score": 68.0}, 0.55),
        (163.0, "system", "src-tv", None, "Sincronizare transmisie: caută", {"peak_ratio": 1.9}, 0.41),
        (176.0, "speech", "src-wide", "wide", "„Mulțumim!”", {"words": 1}, 0.77),
    ]
    assert len(rows) == 40
    # 0.6.0: lines about a source's sound or picture carry its source time
    offsets = {"src-wide": 0.0, "src-close": 1.37, "src-tv": -0.48}
    return [
        c.JournalLine(seq=i, t=t, kind=k, source_id=s, angle=a, text=txt, values=v, confidence=conf,
                      source_t=(round(t - offsets[s], 3)
                                if s and k in ("sound", "music", "speech", "scene") else None))
        for i, (t, k, s, a, txt, v, conf) in enumerate(rows)
    ]


def moments() -> list[c.Moment]:
    s1 = c.ScoreParts(hook=22, strength=23, clarity=16, reaction=13, quality=10)
    s2 = c.ScoreParts(hook=15, strength=16, clarity=14, reaction=13, quality=10)
    return [
        c.Moment(
            id="mom-0001", kind="drop", start_t=78.0, peak_t=92.0, end_t=108.0,
            status="edited", subject="solistul", score=s1, score_total=s1.total,
            confidence=0.78,
            reason="Drop-ul vine după o creștere lungă, iar publicul sare și strigă în aceeași secundă.",
            top_text="Când a picat drop-ul", post_text="Drop-ul serii. Montat automat cu AI.",
            safety_flags=[], origin="local", created_at=at(104),
            score_max=c.ScoreWeights(), hall_measured=True,
        ),
        c.Moment(
            id="mom-0002", kind="singalong", start_t=132.0, peak_t=141.0, end_t=150.0,
            status="pending", subject="publicul", score=s2, score_total=s2.total,
            confidence=0.55,
            reason="Publicul cântă refrenul singur, dar imaginea e mai slabă decât la drop.",
            top_text="Tot publicul a cântat", post_text="Corul serii. Montat automat cu AI.",
            safety_flags=["faces_in_foreground"], origin="local", created_at=at(150),
            score_max=c.ScoreWeights(), hall_measured=True,
        ),
    ]


def edits() -> list[c.Edit]:
    OFFSETS = {s.id: s.offset_s for s in sources()}  # noqa: N806 (0.8.0: the cut keeps it)
    beat = 60.0 / 128.0
    plan = [
        ("src-wide", "wide", 8, "deschidere largă înaintea drop-ului"),
        ("src-close", "closeup", 8, "solistul ridică mâna"),
        ("src-wide", "crowd", 4, "publicul începe să sară"),
        ("src-close", "closeup", 4, "ultimele bătăi înainte de drop"),
        ("src-wide", "wide", 8, "drop-ul, cadru larg cu confetti"),
        ("src-close", "closeup", 8, "solistul pe marginea scenei"),
        ("src-wide", "medium", 8, "finalul, după vârf: planul mediu, o încadrare mai strânsă a aceluiași "
                                  "cadru din „Camera largă” (camera virtuală, ×1,31, mărire 3,5×); "
                                  "„Camera apropiată” nu arată pe cine cântă"),
        ("src-close", "closeup", 16, "încheiere pe solist"),
    ]
    start = 78.0
    t = start
    cuts = []
    for src, ang, beats, why in plan:
        end = round(t + beats * beat, 4)
        virtual = ang == "medium"  # 0.11.0 (A9): a virtual framing, tighter, with a moving crop
        w = round(0.316 / 1.312, 4) if virtual else 0.316
        crop = ([c.CropKey(t=round(t, 4), cx=0.62, cy=0.38, w=w),
                 c.CropKey(t=round(t + 0.6, 4), cx=0.63, cy=0.38, w=w),
                 c.CropKey(t=end, cx=0.66, cy=0.39, w=w)] if virtual else
                [c.CropKey(t=round(t, 4), cx=0.5, cy=0.5, w=w), c.CropKey(t=end, cx=0.54, cy=0.5, w=w)])
        k = len(cuts)
        extra = {"shot": k + 1}  # 0.12.0 (A9T): every cut here is its own shot
        if k == 2:  # 0.12.0: a short dissolve into this shot (a slow passage)
            extra.update(transition="dissolve", transition_frames=10)
        if k == 5:  # 0.12.0: the wider framing over a blurred copy of the frame
            crop = [c.CropKey(t=round(t, 4), cx=0.45, cy=0.5, w=0.56), c.CropKey(t=end, cx=0.45, cy=0.5, w=0.56)]
            extra.update(widened=True, widened_reason=(
                "chipul nu încape întreg în fereastra verticală; nimic nu poate înlocui cadrul aici, "
                "deci se arată mai larg (×1,77 din lățimea ferestrei, peste aceeași imagine estompată)"))
            why += "; arătat mai larg, peste aceeași imagine estompată"
        cuts.append(c.Cut(
            source_id=src, start_t=round(t, 4), end_t=end, angle=ang, beats=beats,
            borrowed=False, visibility=0.9 if ang == "closeup" else (1.0 if virtual else 0.7),
            reason=why, offset_s=OFFSETS.get(src, 0.0), crop=crop,
            virtual=virtual, zoom=1.312 if virtual else 1.0, **extra,
        ))
        t = end
    return [c.Edit(id="edit-0001", moment_id="mom-0001", profile_id="label", tempo_bpm=128.0,
                   clip_start_t=start, clip_end_t=t, audio_source_id="src-wide", cuts=cuts)]


def judge_after_redo() -> c.ClipJudge:
    """AW: a clip judged twice; the second plan was still objected to, so it is "de văzut"."""
    first = ["Cadrul 2 (src-close, 4,0–8,0 s): omul din cadru are capul tăiat de marginea imaginii."]
    return c.ClipJudge(
        verdict="redo", reason="De refăcut: 1 probleme.", attempt=2, first_verdict="redo",
        reasons=["Cadrul 3 (src-wide, 8,0–12,5 s): în cadru se văd doar haine, corp sau păr, "
                 "fără față."], replace_cuts=[2], first_reasons=first,
        replaced=[c.ReplacedCut(index=1, source_id="src-close", start_t=104.0, end_t=108.0,
                                reason=first[0])],
        model="claude-opus-5-5", elapsed_s=11.3, cost_usd=0.041, checked_at=at(131))


def judgements() -> list[c.ClipJudged]:
    """AW: the `clip.judged` events of the two clips above (the redo's first one has no clip yet)."""
    j2 = judge_after_redo()
    first = c.ClipJudge(verdict="redo", reason="De refăcut: 1 probleme.", reasons=j2.first_reasons,
                        replace_cuts=[1], model="claude-opus-5-5", elapsed_s=5.6, cost_usd=0.02,
                        checked_at=at(126))
    unchecked = c.ClipJudge(verdict="unchecked", reason="Clipul nu a fost controlat: rularea aceasta "
                            "(teste, testul scurt, măsurare) nu cheamă API-ul.", checked_at=at(170))
    return [c.ClipJudged(moment_id="mom-0001", edit_id="edit-0001", clip_id="clip-0001",
                         judge=clips(18.0)[1].judge),
            c.ClipJudged(moment_id="mom-0001", edit_id="edit-0001", clip_id=None, judge=first),
            c.ClipJudged(moment_id="mom-0001", edit_id="edit-0001-r", clip_id="clip-0002", judge=j2),
            c.ClipJudged(moment_id="mom-0001", edit_id="edit-0001", clip_id="clip-0003",
                         judge=unchecked)]


def clips(duration: float) -> list[c.Clip]:
    texts = c.ClipTexts(top_text="Solistul cu șapcă aprinde sala la refren",
                        post_text="Drop-ul serii. Montat automat cu AI.",
                        name_band="Before You Accuse Me · cinestudy, sesiune live",
                        top_origin="claude", top_local="Drop-ul piesei")
    lay = c.TextLayout(top_slot="top", top_size_px=64, top_lines=2)
    base = dict(moment_id="mom-0001", edit_id="edit-0001", profile_id="label",
                rights="own", texts=texts, duration_s=round(duration, 3))
    return [
        # A15 (0.20.0): a backup clip from the rehearsal, in the queue from the start
        c.Clip(id="repetitie-01", style_id="label", status="approved", rehearsal=True,
               files=c.ClipFiles(clean="/media/clips/clip-0001/clean.mp4",
                                 final="/media/clips/clip-0001/final.mp4",
                                 poster="/media/clips/clip-0001/poster.jpg"),
               timings_s={}, created_at=at(0), **{**base, "moment_id": None, "edit_id": None}),
        c.Clip(id="clip-0001", style_id="label", status="ready", text_rev=1, text_layout=lay,
               subtitles=[c.SubtitleCue(id="cue-1", start_s=1.0, end_s=2.4, text="Mulțumim, București!",
                                        words=[c.SubtitleWord(start_s=1.0, end_s=1.8, text="Mulțumim,"),
                                               c.SubtitleWord(start_s=1.8, end_s=2.4, text="București!")])],
               files=c.ClipFiles(clean="/media/clips/clip-0001/clean.mp4",
                                 final="/media/clips/clip-0001/final.mp4",
                                 poster="/media/clips/clip-0001/poster.jpg"),
               timings_s={"cut": 12.1, "reframe": 5.0, "text": 4.3, "judge": 5.4, "total": 26.8,
                          "latency": 53.2},
               judge=c.ClipJudge(verdict="good", reason="Bun.", model="claude-opus-5-5",
                                 elapsed_s=5.4, cost_usd=0.019, checked_at=at(118)),
               created_at=at(118), **base),
        c.Clip(id="clip-0002", style_id="ugc", status="review", text_rev=2,
               text_layout=c.TextLayout(top_slot="per_cut", top_size_px=60, top_lines=2,
                                        per_cut=["top", "low", "top"], covers=[1]),
               files=c.ClipFiles(clean="/media/clips/clip-0001/clean.mp4",
                                 final="/media/clips/clip-0002/final.mp4",
                                 poster="/media/clips/clip-0002/poster.jpg"),
               timings_s={"text": 5.2, "judge": 11.3, "redo": 3.1, "total": 22.4, "latency": 71.6},
               judge=judge_after_redo(), created_at=at(131),
               review_reason="scorul fazei, 64,0, e sub pragul de 70", **base),
        c.Clip(id="clip-0003", style_id="label", status="rendering",
               files=c.ClipFiles(), timings_s={}, created_at=at(170), **base),
    ]


def beats() -> list[c.Beats]:
    b = 60.0 / 128.0
    grid = [round(12.4 + i * b, 4) for i in range(int((126.4 - 12.4) / b))]
    return [c.Beats(source_id="src-wide", window=c.Interval(start_t=0, end_t=180),
                    tempo_bpm=128.0, beats=grid, downbeats=grid[::4],
                    no_rhythm=[c.Interval(start_t=0, end_t=12.4),
                               c.Interval(start_t=126.4, end_t=132.0)])]


def signals() -> c.Signals:
    n, dt = 90, 2.0

    def bump(t, peak, width, height):
        return height * math.exp(-((t - peak) / width) ** 2)

    ts = [i * dt for i in range(n)]
    loud = [round(-20 + bump(t, 92, 12, 14) + bump(t, 141, 8, 7), 2) for t in ts]
    crowd = [round(0.15 + bump(t, 90, 10, 0.75) + bump(t, 141, 7, 0.6), 3) for t in ts]
    motion = [round(0.2 + bump(t, 85, 10, 0.6), 3) for t in ts]
    light = [round(0.3 + (0.6 if 70 <= t <= 72 else 0) + bump(t, 92, 3, 0.5), 3) for t in ts]
    pot = [round(min(1.0, 0.1 + bump(t, 92, 10, 0.85) + bump(t, 141, 6, 0.55)), 3) for t in ts]
    S = c.SignalSeries
    return c.Signals(series=[
        S(name="loudness", unit="LUFS", t0=0, dt=dt, values=loud),
        S(name="crowd", unit="", t0=0, dt=dt, values=crowd),
        S(name="motion", unit="", t0=0, dt=dt, values=motion),
        S(name="light", unit="", t0=0, dt=dt, values=light),
        S(name="potential", unit="", t0=0, dt=dt, values=pot),
    ])


def chat() -> c.Chat:
    return c.Chat(
        requests=[c.ChatRequest(id="chat-0001", text="Fă-l mai scurt, pe la 20 de secunde",
                                clip_id="clip-0001", created_at=at(150))],
        # A11 (0.16.0): the server's first reply is `working`, the last `done` or `failed`
        replies=[c.ChatReply(request_id="chat-0001", text="Am primit cererea; lucrez la ea.",
                             action="none", clip_id=None, status="working", created_at=at(150)),
                 c.ChatReply(request_id="chat-0001",
                             text="Gata: clip-0003 (19,7 s, 3 cadre), din clip-0001: scurtat de la 26,1 s "
                                  "la 19,7 s. Montajul: cam1 cadrul larg 6,6 s → cam2 prim-planul 6,6 s → "
                                  "cam1 cadrul larg 6,5 s. Făcut în 9,8 s. Cerut de un om, deci intră în "
                                  "coadă fără ultimul cuvânt (doar verificarea tehnică). clip-0001 a rămas "
                                  "cum era.",
                             action="recut", clip_id="clip-0003", status="done", created_at=at(160))],
    )


def cost() -> c.Cost:
    return c.Cost(mode="local", spent_usd=1.6123, spent_last_hour_usd=0.4021,
                  cap_total_usd=90, cap_hour_usd=90, calls=5, requests_total=41,
                  evening_spent_usd=0.1312, evening_by_use={"vision": 0.0652, "judge": 0.066})


def processes() -> list[c.ProcessStatus]:
    rows = [("capture", 4101, 0.4, ""), ("analysis", 4102, 6.2, ""),
            ("brain", 4103, 1.1, ""), ("render", 4104, None, "clip-0003 în lucru"),
            ("server", 4100, None, "")]
    return [c.ProcessStatus(name=n, state="running", pid=pid, heartbeat_at=at(179),
                            lag_s=lag, message=msg) for n, pid, lag, msg in rows]


def figures(n_shots, n_journal) -> c.Figures:
    return c.Figures(sources=3, shots=n_shots, journal_lines=n_journal, moments=2,
                     clips_ready=1, clips_review=1, clips_approved=0, journal_lag_s=6.2,
                     median_clip_latency_s=47.8, median_render_s=21.4)


EVENING_NAME = "Seara de exemplu: trei surse, 3 minute"


def uploads() -> list[c.Upload]:
    """0.12.0: one of each ending, as the dialog and the phone see them (A12 fills them in live)."""
    U = c.Upload
    return [
        U(id="upload-0001", origin="desktop", file_name="unghi-balcon.mp4",
          name="Balconul din stânga", angle="wide", rights="written_consent",
          bytes_total=48_200_000, bytes_received=48_200_000, status="added",
          duration_s=31.2, start_t=84.6, end_t=115.8, offset_s=84.6, confidence=7.4,
          source_id="src-upload-0001", created_at=at(120),
          message="Aliniat la 1:24,6 pe ceasul serii (încredere 7,4); intră în montaj "
                  "ca „Balconul din stânga”."),
        U(id="upload-0002", origin="phone", file_name="IMG_4471.MOV",
          name="Telefonul lui Andrei", angle="unknown", rights="own",
          bytes_total=22_900_000, bytes_received=22_900_000, status="aligned",
          duration_s=19.8, start_t=131.0, end_t=150.8, offset_s=131.0, confidence=5.1,
          created_at=at(155),
          message="Aliniat la 2:11,0 pe ceasul serii (încredere 5,1). Se verifică imaginea."),
        U(id="upload-0003", origin="desktop", file_name="camera-larg-copie.mp4",
          name="Copia planului larg", angle="wide", rights="written_consent",
          bytes_total=61_000_000, bytes_received=61_000_000, status="same_picture",
          duration_s=40.0, start_t=60.0, end_t=100.0, offset_s=60.0, confidence=12.8,
          same_as_source_id="src-wide", similarity=0.97, created_at=at(160),
          message="Aceeași imagine ca „Cameră largă” (asemănare 0,97): nu intră ca unghi nou."),
        U(id="upload-0004", origin="phone", file_name="IMG_4480.MOV",
          name="Telefonul lui Andrei", angle="unknown", rights="own",
          bytes_total=15_300_000, bytes_received=15_300_000, status="refused",
          duration_s=12.4, confidence=1.1, created_at=at(170),
          message="Nu se potrivește cu nimic din sunetul serii (încredere 1,1): poate e "
                  "din altă seară sau fără sunetul scenei."),
        U(id="upload-0005", origin="phone", file_name="IMG_4492.MOV",
          name="Telefonul lui Andrei", angle="unknown", rights="own",
          bytes_total=30_100_000, bytes_received=12_040_000, status="uploading",
          created_at=at(178), message="Se încarcă: 12,0 MB din 30,1 MB."),
    ]


def upload_events(ups: list[c.Upload]) -> list[c.Event]:
    """0.12.0: the events of the first and fourth upload, in order; 0.15.0 (A12): the
    refused one dismissed (`upload.removed`) and the added camera removed
    (`source.removed`, after DELETE /api/sources/<id>)."""
    a, r = ups[0], ups[3]
    seq = []
    def ev(t, typ, m):
        seq.append(c.Event(type=typ, seq=len(seq) + 1, t=t, data=m.model_dump(mode="json")))
    ev(112.0, "upload.created", a.model_copy(update={
        "status": "uploading", "bytes_received": 0, "duration_s": None, "start_t": None,
        "end_t": None, "offset_s": None, "confidence": None, "source_id": None,
        "message": "Se încarcă."}))
    for part in (0.25, 0.5, 0.75, 1.0):
        ev(112.0 + 4 * part, "upload.progress", c.UploadProgress(
            upload_id=a.id, bytes_received=int(a.bytes_total * part), bytes_total=a.bytes_total))
    ev(116.5, "upload.updated", a.model_copy(update={
        "status": "checking", "start_t": None, "end_t": None, "offset_s": None,
        "confidence": None, "source_id": None, "message": "Primit. Se verifică fișierul."}))
    ev(117.0, "upload.updated", a.model_copy(update={
        "status": "aligning", "start_t": None, "end_t": None, "offset_s": None,
        "confidence": None, "source_id": None,
        "message": "Se caută sunetul lui în arhiva serii."}))
    ev(118.5, "upload.aligned", a.model_copy(update={
        "status": "aligned", "source_id": None,
        "message": "Aliniat la 1:24,6 pe ceasul serii (încredere 7,4). Se verifică imaginea."}))
    ev(120.0, "upload.updated", a)
    ev(165.0, "upload.created", r.model_copy(update={
        "status": "uploading", "bytes_received": 0, "duration_s": None, "confidence": None,
        "message": "Se încarcă."}))
    ev(168.0, "upload.progress", c.UploadProgress(
        upload_id=r.id, bytes_received=r.bytes_total, bytes_total=r.bytes_total))
    ev(170.0, "upload.refused", r)
    # 0.15.0 (A12): the refused upload dismissed, then the added camera removed
    ev(172.0, "upload.removed", c.UploadRemoved(upload_id=r.id))
    ev(175.0, "source.removed", c.SourceRemoved(source_id=a.source_id))
    return seq


def events(src, sh, jl, mo, ed, cl, bt, sg, ch, co, pr, fi) -> list[c.Event]:
    """Replay of the evening after the `hello` snapshot (seq starts at 1)."""
    out: list[tuple[float, str, object]] = []
    for t in range(0, 181, 15):
        out.append((float(t), "clock", c.ShowClock(mode="example", now_t=float(t), speed=4,
                                                    started_at=at(0), name=EVENING_NAME)))
    out += [(0.8, "source.updated", s) for s in src]
    out += [(x.end_t, "shot.added", x) for x in sh]
    out += [(x.t, "journal.appended", x) for x in jl]
    out.append((12.4, "beats.updated", bt[0]))
    out.append((104.0, "moment.created", mo[0].model_copy(update={"status": "detected"})))
    out.append((110.0, "moment.updated", mo[0]))
    out.append((110.0, "edit.created", ed[0]))
    out.append((0.9, "clip.created", cl[0]))  # A15: the rehearsal's backup clip
    out.append((110.5, "clip.created", cl[1].model_copy(update={"status": "rendering",
                                                                 "files": c.ClipFiles()})))
    out.append((118.0, "clip.updated", cl[1]))
    out.append((131.0, "clip.created", cl[2]))
    out.append((150.0, "moment.created", mo[1]))
    out.append((150.0, "chat.reply", ch.replies[0]))
    out.append((160.0, "chat.reply", ch.replies[1]))
    out.append((170.0, "clip.created", cl[3]))
    out.append((179.0, "process.updated", pr[3]))
    out.append((179.5, "cost.updated", co))
    out.append((180.0, "signals.appended", sg))
    out.append((180.0, "figures.updated", fi))
    out.sort(key=lambda x: x[0])
    return [c.Event(type=typ, seq=i + 1, t=t, data=m.model_dump(mode="json"))
            for i, (t, typ, m) in enumerate(out)]


def main() -> None:
    FIX.mkdir(exist_ok=True)
    PROF.mkdir(exist_ok=True)
    for p in profiles():
        dump(p, p.id, PROF)
    src, sh, jl, mo, ed = sources(), shots(), journal(), moments(), edits()
    cl = clips(ed[0].clip_end_t - ed[0].clip_start_t)
    bt, sg, ch, co, pr = beats(), signals(), chat(), cost(), processes()
    fi = figures(len(sh), len(jl))
    dump(c.ShowClock(mode="example", now_t=180.0, speed=4, started_at=at(0),
                     name=EVENING_NAME), "clock")
    ups = uploads()
    dump(ups, "uploads")
    dump(upload_events(ups), "upload_events")
    dump(judgements(), "judgements")  # AW: payloads of `clip.judged` (not replayed on /ws)
    for obj, name in [(src, "sources"), (segments(), "segments"), (sh, "shots"),
                      (jl, "journal"), (mo, "moments"), (ed, "edits"), (cl, "clips"),
                      (bt, "beats"), (sg, "signals"), (ch, "chat"), (co, "cost"),
                      (pr, "processes"), (fi, "figures")]:
        dump(obj, name)
    dump(events(src, sh, jl, mo, ed, cl, bt, sg, ch, co, pr, fi), "events")
    print(f"fixtures scrise în {FIX}")


if __name__ == "__main__":
    main()
