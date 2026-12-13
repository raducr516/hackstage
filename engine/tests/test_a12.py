"""A12: leftovers of review A8U, duplicate ids, uploads, removing a source,
the clip of last resort. No test calls the API."""
import json

import numpy as np
import pytest


# ---------------------------------------------------------------- A8U leftovers


def _cam_feed(a, seconds: float, label_at):
    """Feed a separate camera 4 fps frames for `seconds`; label_at(t) -> 0/1/2."""
    shots = []
    for b in range(int(seconds // 4)):
        times = np.arange(b * 16, (b + 1) * 16) / 4.0
        frames = np.zeros((16, 64, 64, 3), np.uint8)
        for k, t in enumerate(times):
            frames[k] = 60 * label_at(t)
        shots += a.feed(times, frames).closed
    return shots


def _cam_analyzer():
    from engine.shots import analyze as sa
    vecs = np.eye(4)

    def embed(frames):
        return np.array([vecs[int(f[0, 0, 0]) // 60] for f in frames], float)
    classes = np.stack([np.eye(4)[k] for k in range(4)])
    return sa.ShotAnalyzer(embed=embed, classes=classes, continuous=True)


def test_a_camera_that_changes_angle_four_seconds_in_gets_a_new_shot():
    """Review A8U (analyze.py:417-431): the angle changes 4 s after the shot
    starts and stays; the change is found and the motion lines are not held."""
    a = _cam_analyzer()
    # the 2 s looks are labelled in pairs, so the label flips at the look of 4 s
    shots = _cam_feed(a, 40.0, lambda t: 0 if t < 2.0 else 1)
    assert len(shots) == 1, [(s.start, s.end, s.angle) for s in shots]
    assert 3.0 <= shots[0].end <= 6.0
    # the buffered frames waiting for a boundary stay bounded (a few looks)
    assert len(a.pending) < 4 * 12, len(a.pending)


def test_alternating_replacement_labels_do_not_buffer_for_ever():
    """Looks that disagree with the shot but not with each other (two other
    labels in turn) never change the shot and never hold the signals."""
    a = _cam_analyzer()
    _cam_feed(a, 8.0, lambda t: 0)
    _cam_feed_from(a, 8.0, 60.0, lambda t: 1 if int(t // 4) % 2 == 0 else 2)
    assert len(a.pending) < 4 * 12, len(a.pending)


def _cam_feed_from(a, t0: float, t1: float, label_at):
    shots = []
    for b in range(int(t0 // 4), int(t1 // 4)):
        times = np.arange(b * 16, (b + 1) * 16) / 4.0
        frames = np.zeros((16, 64, 64, 3), np.uint8)
        for k, t in enumerate(times):
            frames[k] = 60 * label_at(t)
        shots += a.feed(times, frames).closed
    return shots


def test_half_second_reference_offset_keeps_every_second_of_music():
    """Review A8U (signals/live.py:160-161): with offset +0.5 s, 11.5 and 12.5
    used to round to the same key; each sample keeps its own slot."""
    from engine.signals.live import AudioWatcher
    w = AudioWatcher.__new__(AudioWatcher)
    w.parts, w.parts_origin = {}, None
    for i in range(6):
        w._keep_part(10.0 + i, 0.5, {"crowd": float(i), "level": 0.0})
    got = [w._part_at(10.5 + i + 0.25)["crowd"] for i in range(6)]
    assert got == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    assert w._part_at(9.0) == {}
    assert w._parts_start() == 10.5


# ---------------------------------------------------------------- duplicate ids (A1 backlog no. 2)


def test_a_preset_with_two_sources_of_the_same_id_is_refused(tmp_path):
    from engine.capture.evening import load_preset
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"name": "x", "sources": [
        {"id": "cam1", "uri": "a.mp4"}, {"id": "cam1", "uri": "b.mp4"}]}))
    with pytest.raises(ValueError, match="același id"):
        load_preset(p)


# ---------------------------------------------------------------- review AF (Codex)


def _ref_chunk(idx, perf, sing, n_faces):
    from engine.edit import vision
    letters = [p for p, _, _ in perf]
    answer = {"performers": [{"id": p, "looks": lk, "ref_face": r} for p, lk, r in perf],
              "states": [{"i": i, "performer": p, "state": "singing" if p == sing else "mouth_closed"}
                         for i in idx for p in letters],
              "views": [{"camera": "cam1", "i": i, "shows": "face", "who": [sing], "face_visible": True,
                         "face_whole": True, "crops": [sing]} for i in idx]}
    return vision.reconcile(vision.check(answer, ["cam1"], idx), n_faces)


def test_a_reference_position_beyond_the_faces_of_the_reference_is_refused():
    from engine.edit import vision
    with pytest.raises(vision.VisionError):  # two faces in the reference, face 4 named
        _ref_chunk([0], [("A", "x", 4), ("B", "y", 2)], "A", 2)


def test_a_performer_outside_the_reference_cannot_keep_a_reference_letter():
    """A chunk holding only A with ref_face=0: A is reserved by the reference
    (face 1), so this A is someone else and must not merge with it."""
    from engine.edit import vision
    with pytest.raises(vision.VisionError):
        _ref_chunk([0], [("A", "x", 0)], "A", 2)
    # outside the reference, a free letter is kept
    part = _ref_chunk([0], [("C", "x", 0), ("B", "y", 1)], "C", 2)
    assert {p["id"] for p in part["performers"]} == {"A", "C"}


def test_the_reference_face_count_is_read_from_the_reference_blocks():
    from engine.edit import vision
    ref = [{"type": "text", "text": "REFERENCE picture: camera cam1, instant 0. Its 2 face(s)"},
           {"type": "image"}, {"type": "text", "text": "REFERENCE: performer A"}, {"type": "image"},
           {"type": "text", "text": "REFERENCE: performer B"}, {"type": "image"}]
    assert vision.reference_faces(ref) == 2


def test_the_determinism_check_replays_with_one_explicit_edit_id(monkeypatch):
    """Review AF (Codex): edit ids come from a counter, so two plans of the same
    data differ by id alone; the check passes the same id to both."""
    from types import SimpleNamespace
    from tools import measure_edit
    from engine.edit import data as edit_data
    n = [0]

    def fake(ev, moment_id, edit_id=None, **_):
        n[0] += 1
        return SimpleNamespace(id=edit_id or f"edit-{n[0]:04d}", cuts=[1, 2])
    monkeypatch.setattr(edit_data, "make_edit", fake)
    one, two = measure_edit.replay_twice(None, SimpleNamespace(id="edit-0007", moment_id="m"))
    assert one.id == two.id == "edit-0007"


# ---------------------------------------------------------------- uploads and removing (CONTRACT §10)


@pytest.fixture
def live(tmp_path, monkeypatch):
    """A live server on an evening with a reference (mix) and two cameras; the
    upload check process is not started (GREFFIER_UPLOAD_PROCESS=0)."""
    from fastapi.testclient import TestClient
    from engine.capture.evening import Evening, make_source
    from engine.core import db
    root = tmp_path / "ev"
    ev = Evening(root)
    for sid, ref in (("mix", True), ("cam1", False), ("cam2", False)):
        src = make_source({"id": sid, "uri": f"{sid}.mp4"})
        src.capture_state = "running"
        src.sync_reference = ref
        ev.save_source(src)
    db.set_meta(ev.conn, "started_at", "2026-12-12T21:30:00+02:00")
    db.set_meta(ev.conn, "started_epoch", 1.0)
    monkeypatch.setenv("GREFFIER_DATA", str(root))
    monkeypatch.setenv("GREFFIER_UPLOAD_PROCESS", "0")
    from engine.server.app import create_app
    return TestClient(create_app("live")), ev


def _announce(cl, n=10, **kw):
    body = {"origin": "desktop", "file_name": "../../etc/cam era?.MOV", "bytes_total": n,
            "rights": "own", **kw}
    return cl.post("/api/uploads", json=body)


def test_an_upload_is_announced_streamed_and_listed(live):
    from engine.capture import uploads as u
    from engine.core import contract as c
    cl, ev = live
    r = _announce(cl, 10, name="Telefonul din sală")
    assert r.status_code == 201, r.text
    acc = c.UploadAccepted.model_validate(r.json())
    assert acc.put_url == f"/api/uploads/{acc.upload_id}/file" and acc.max_bytes == u.MAX_BYTES
    r = cl.put(acc.put_url, content=b"0123456789")
    assert r.status_code == 202, r.text
    up = c.Upload.model_validate(r.json())
    assert up.status == "checking" and up.bytes_received == 10
    path = u.received_path(ev.root, up)
    assert path.parent == ev.root / "uploads" / up.id and path.name == "in-cam_era.mov"
    assert path.read_bytes() == b"0123456789"
    assert [x["id"] for x in cl.get("/api/uploads").json()] == [up.id]
    assert cl.get("/api/state").json()["uploads"][0]["status"] == "checking"
    kinds = [k for _, k, _ in u.events_after(ev.conn, 0)]
    assert kinds[0] == "upload.created" and "upload.progress" in kinds and kinds[-1] == "upload.updated"
    assert cl.put(acc.put_url, content=b"x").status_code == 409  # already received


def test_an_upload_over_its_size_is_stopped_while_it_comes(live):
    from engine.capture import uploads as u
    cl, ev = live
    acc = _announce(cl, 4).json()
    r = cl.put(acc["put_url"], content=b"0123456789")
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"
    up = u.load(ev.conn, acc["upload_id"])
    assert up.status == "refused" and up.message
    assert not u.received_path(ev.root, up).exists()
    assert _announce(cl, u.MAX_BYTES + 1).status_code == 413


def test_upload_errors_have_the_contract_shapes(live):
    from engine.core import db
    cl, ev = live
    assert _announce(cl, 10, rights=None).status_code == 422  # the desktop must say its rights
    assert cl.post("/api/uploads", json={"origin": "phone", "file_name": "a.mov",
                                         "bytes_total": 5}).status_code == 201  # the phone: own
    assert cl.put("/api/uploads/upload-9999/file", content=b"x").status_code == 404
    db.set_meta(ev.conn, "started_epoch", None)
    r = _announce(cl, 10)
    assert r.status_code == 409 and r.json()["error"]["message"] == "Nu rulează nicio seară."


def test_an_upload_is_dismissed_but_an_added_one_asks_to_remove_the_camera(live):
    from engine.capture import uploads as u
    cl, ev = live
    acc = _announce(cl, 10).json()
    r = cl.delete(f"/api/uploads/{acc['upload_id']}")
    assert r.status_code == 200 and r.json() == {"upload_id": acc["upload_id"]}
    assert cl.get("/api/uploads").json() == []
    assert ("upload.removed", {"upload_id": acc["upload_id"]}) in [
        (k, d) for _, k, d in u.events_after(ev.conn, 0)]
    acc = _announce(cl, 10).json()
    up = u.load(ev.conn, acc["upload_id"])
    u.save(ev.conn, up.model_copy(update={"status": "added", "source_id": "cam2"}))
    r = cl.delete(f"/api/uploads/{acc['upload_id']}")
    assert r.status_code == 409 and "camera" in r.json()["error"]["message"]
    assert cl.delete("/api/uploads/upload-9999").status_code == 404


def test_a_source_is_removed_but_not_the_reference_nor_the_last(live):
    from engine.capture import uploads as u
    from engine.core import contract as c
    cl, ev = live
    assert cl.delete("/api/sources/nu-exista").status_code == 404
    r = cl.delete("/api/sources/mix")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_state"
    assert "ceasul serii" in r.json()["error"]["message"]
    r = cl.delete("/api/sources/cam2")
    assert r.status_code == 200 and r.json() == {"source_id": "cam2"}
    assert [s["id"] for s in cl.get("/api/sources").json()] == ["mix", "cam1"]
    ev_ = [(k, d) for _, k, d in u.events_after(ev.conn, 0)]
    assert ("source.removed", {"source_id": "cam2"}) in ev_
    c.Event(type="source.removed", seq=0, t=0.0, data={"source_id": "cam2"}).payload()
    assert any("scoasă" in j["text"] for j in cl.get("/api/journal").json())
    assert cl.delete("/api/sources/cam1").status_code == 200
    # only the reference is left: the last source cannot go either
    ev.conn.execute("UPDATE sources SET sync_reference=0")
    r = cl.delete("/api/sources/mix")
    assert r.status_code == 409 and "singura" in r.json()["error"]["message"]


def test_the_websocket_sends_upload_and_removal_events(live):
    cl, ev = live
    with cl.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["data"]["uploads"] == []
        _announce(cl, 3)
        cl.delete("/api/sources/cam2")
        seen = []
        for _ in range(40):
            m = ws.receive_json()
            seen.append(m["type"])
            if "source.removed" in seen and "upload.created" in seen:
                break
    assert "upload.created" in seen and "source.removed" in seen


def test_an_edit_planned_after_a_removal_does_not_see_the_source(live):
    """The planner's shots come only from sources still in the evening."""
    cl, ev = live
    for sid in ("cam1", "cam2"):
        ev.conn.execute("INSERT INTO shots(id, source_id, start_t, end_t, source_start, source_end, "
                        "angle, confidence, open, updated_seq) VALUES (?,?,0,10,0,10,'wide',1,0,1)",
                        (f"shot-{sid}", sid))
    cl.delete("/api/sources/cam2")
    rows = ev.conn.execute("SELECT source_id FROM shots WHERE source_id IN "
                           "(SELECT id FROM sources)").fetchall()
    assert {r[0] for r in rows} == {"cam1"}
    assert {s["source_id"] for s in cl.get("/api/shots").json()} == {"cam1"}


def test_a_new_source_id_never_repeats_one_already_there(live):
    from engine.capture import uploads as u
    from engine.capture.evening import make_source
    _, ev = live
    src = make_source({"id": "src-upload-0001", "uri": "x.mp4"})
    src.capture_state = "running"
    ev.save_source(src)
    assert u.new_source_id(ev.conn, "upload-0001") == "src-upload-0001-2"


def test_names_and_sizes_of_a_received_file():
    from engine.capture import uploads as u
    assert u.sanitise("C:\\Users\\x\\IMG_44 71.MOV") == "IMG_44_71.mov"
    assert u.sanitise("../../.hidden") == "hidden" or u.sanitise("../../.hidden").startswith("filmare")
    assert u.sanitise("") == "filmare"
    assert u.target_size(2160, 3840) == (1080, 1920)
    assert u.target_size(1280, 720) == (1280, 720)
    phone = {"codec": "hevc", "audio_codec": "pcm_s16be", "width": 2160, "height": 3840, "fps": 59.94,
             "vfr": False, "rotated": True}
    assert u.needs_conversion(phone)
    assert not u.needs_conversion({"codec": "h264", "audio_codec": "aac", "width": 1280, "height": 720,
                                   "fps": 23.976, "vfr": False, "rotated": False})


# ---------------------------------------------------------------- the clip of last resort


def _quiet_evening(ended: bool):
    """94 s of curve that never triggers (max 0.4), strongest around 50-60 s."""
    from engine.moments import detect
    t = np.arange(0, 94, detect.DT)
    pot = 0.15 + 0.25 * np.exp(-((t - 55.0) / 6.0) ** 2)
    return detect.Snapshot(now_t=94.0, pot=pot, flash=np.zeros(len(pot)), archive=(0.0, 94.0),
                           picture=[(0.0, 94.0)], sound=[(0.0, 94.0)], ended=ended, audience=False)


def _detector():
    from engine.moments import detect, score
    rules = {"min_len_s": 15.0, "max_len_s": 35.0, "target_len_s": 25.0, "edit_min_score": 50.0,
             "ready_min_score": 70.0, "ready_min_confidence": 0.6,
             "weights": {"music": 35, "reaction": 25, "visual": 15, "rarity": 15, "context": 10}}
    return detect.Detector(rules, scorer=score.score)


def test_an_evening_without_a_moment_cuts_its_strongest_window_once_it_has_ended():
    det = _detector()
    assert det.update(_quiet_evening(False)) == [] and det.moments == []
    assert det.last_resort(_quiet_evening(False)) is None  # sources still running: never
    m = det.last_resort(_quiet_evening(True))
    assert m is not None and m.status == "ready" and m.origin == "local"
    assert m.start_t <= 55.0 <= m.end_t and 15.0 <= m.end_t - m.start_t <= 35.0
    assert 0.0 <= m.start_t and m.end_t <= 94.0
    assert "rezervă" in m.reason
    assert det.last_resort(_quiet_evening(True)) is None  # once


def test_no_clip_of_last_resort_when_a_moment_was_ready():
    from engine.moments import detect
    det = _detector()
    det.moments.append(detect.Moment(id="moment-0001", origin="local", trigger_t=30, start_t=20,
                                     peak_t=30, end_t=45, status="ready"))
    assert det.last_resort(_quiet_evening(True)) is None


# ---------------------------------------------------------------- AQ no. 3 / AF no. 2: a chunk that did not come


def test_instants_no_answer_covers_are_scored_by_the_local_measure():
    """One request of a moment missed the deadline: its instants have no view in
    any camera. There every camera used to get the same `not_singer`; now each
    camera is scored as without Claude's table (the local who-sings measure),
    while the instants that were answered still follow the table."""
    from engine.edit.plan import Planner
    from engine.tests.test_aq import _dense, _input
    times = [86.5 + k for k in range(20)]
    sings = lambda t: "A" if 93 <= t < 99 else None  # noqa: E731
    face = lambda who: lambda t, w: {"shows": "face", "who": [who], "face_whole": True,  # noqa: E731
                                      "face_visible": True, "crops": [who]}
    cams = {"cam1": lambda t, w: {"shows": "both", "who": ["A", "B"], "face_visible": True,
                                  "face_whole": True, "crops": ["A", "B"]},
            "cam2": face("B"), "cam3": face("A")}
    tab = _dense(times, sings, cams)
    missing = {i for i, t in enumerate(times) if 88.0 <= t < 93.0}  # the late chunk
    tab.view = {k: v for k, v in tab.view.items() if k[1] not in missing}
    angles = [("cam1", "wide"), ("cam2", "medium"), ("cam3", "closeup")]
    moment = {"id": "moment-0002", "kind": "surge", "start_t": 87.5, "peak_t": 95.0, "end_t": 105.0}
    vocal = [(88.0, 99.0)]
    with_table = Planner(_input(tab, angles, moment, vocal))
    without = Planner(_input(None, angles, moment, vocal))
    for p in (with_table, without):
        p.candidates(88.5, 92.5)
    a, b = 89.0, 91.0  # inside the missing chunk
    got = {c.key: with_table.performer(c, ang, a, b)
           for c, (_, ang) in zip(with_table.candidates(a, b), angles)}
    local = {c.key: without.performer(c, ang, a, b)
             for c, (_, ang) in zip(without.candidates(a, b), angles)}
    assert got == local, (got, local)
    # an answered slot still reads the table: A's close camera costs nothing while A sings
    c3 = next(c for c in with_table.candidates(94.0, 96.0) if c.key == "cam3")
    assert with_table.performer(c3, "closeup", 94.0, 96.0) == 0.0


def _received(ev, name: str, data: bytes | None = None, lavfi: list[str] | None = None):
    """An upload in `checking` with its file in place (bytes, or made by ffmpeg)."""
    import subprocess
    from engine.capture import uploads as u
    from engine.capture.media import ffmpeg_bin
    from engine.core import contract as c
    up = c.Upload(id=u.next_upload_id(ev.conn), origin="phone", file_name=name, name="Telefonul",
                  rights="own", status="checking", created_at="2026-12-12T21:40:00+02:00")
    u.save(ev.conn, up, "upload.created")
    path = u.received_path(ev.root, up)
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        path.write_bytes(data)
    else:
        subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *lavfi, str(path)],
                       check=True, timeout=60)
    return up


def test_only_what_cannot_be_used_is_refused_with_a_romanian_reason(live):
    from engine.capture import uploads as u
    _, ev = live
    up = _received(ev, "notite.txt", data=b"nu e o filmare\n")
    got = u.process(ev, up.id)
    assert got.status == "refused" and "nu e o filmare" in got.message.lower()
    up = _received(ev, "mut.mp4", lavfi=["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                                         "-t", "1", "-c:v", "libx264"])
    got = u.process(ev, up.id)
    # AFE: a take without sound is no longer refused: it is added as fill footage
    assert got.status == "added" and got.fill and "umplutură" in got.message
    kinds = [k for _, k, _ in u.events_after(ev.conn, 0)]
    assert kinds.count("upload.refused") == 1


def test_a60_fps_clip_whose_sound_is_one_aac_frame_short_passes_the_check(tmp_path):
    """Seen on the club evening (59.94 fps): the clip's sound was 17 ms shorter than
    its picture, under one AAC frame (21.3 ms at 48 kHz) but over one 60 fps frame."""
    import subprocess
    from engine.capture.media import ffmpeg_bin
    from engine.render.verify import check_clip
    out = tmp_path / "c.mp4"
    subprocess.run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=108x192:rate=60", "-f", "lavfi",
                    "-i", "sine=frequency=440:sample_rate=48000", "-t", "2.0", "-map", "0:v",
                    "-map", "1:a", "-c:v", "libx264", "-c:a", "aac", "-af", "atrim=0:1.983",
                    str(out)], check=True, timeout=60)
    problems = check_clip(out, 2.0, 108, 192, 60, check_first_second=False)
    assert not [p for p in problems if p.startswith("sunetul are")], problems


def test_the_clip_of_last_resort_stays_where_the_bars_are():
    """The planner cuts on bars: a window past the last downbeat would be cut short."""
    det = _detector()
    snap = _quiet_evening(True)
    snap.pot = 0.15 + 0.25 * np.exp(-((np.arange(0, 94, 0.5) - 88.0) / 6.0) ** 2)  # strongest at the end
    snap.downbeats = np.arange(20.0, 80.0, 1.6)
    m = det.last_resort(snap)
    assert 20.0 - 1e-6 <= m.start_t and m.end_t <= 80.0 + 1e-6 and m.end_t - m.start_t >= 15.0


def test_the_brain_cuts_the_clip_of_last_resort_on_an_ended_evening_without_moments(tmp_path):
    """The same quiet ended evening as the moment tests: one moment of last resort,
    a journal line, once; none with GREFFIER_LAST_RESORT=0."""
    import json as _json
    from engine.core import db
    from engine.moments import live as brain_live
    from engine.tests.test_moments import _evening
    ev = _evening(tmp_path, crowd=lambda t: 0.0, now=100.0)
    b = brain_live.Brain(ev, mode="recorded")
    b.step()
    b.step()
    rows = [_json.loads(r[0]) for r in ev.conn.execute("SELECT data FROM moments")]
    assert len(rows) == 1 and "rezervă" in rows[0]["reason"]
    assert db.get_meta(ev.conn, "last_resort") == rows[0]["id"]
    lines = [_json.loads(r[0])["text"] for r in ev.conn.execute("SELECT data FROM journal")]
    assert sum("clip de rezervă" in x for x in lines) == 1


def test_the_clip_of_last_resort_stays_on_picture_the_edit_can_use():
    """Seen on the club evening: CLIP called most of the dark footage `other` (a
    black frame, graphics), which no edit uses; the window keeps to usable shots."""
    det = _detector()
    snap = _quiet_evening(True)
    snap.shots = [(0.0, 57.9, "other"), (57.9, 76.6, "other"), (76.6, 84.6, "wide"),
                  (84.6, 92.6, "other"), (92.6, 94.0, "wide")]
    m = det.last_resort(snap)
    # AC: the usable shots hold only 8 s: nothing else covers the evening, so the
    # `other` shots are used and the clip of last resort is 12-20 s long
    assert m is not None and 12.0 - 1e-6 <= m.end_t - m.start_t <= 20.0 + 1e-6, (m.start_t, m.end_t)
    # with 30 s of usable shots, the window keeps to them
    det = _detector()
    snap.shots = [(0.0, 50.0, "other"), (50.0, 80.0, "wide"), (80.0, 94.0, "other")]
    m = det.last_resort(snap)
    assert m is not None and 50.0 - 1e-6 <= m.start_t and m.end_t <= 80.0 + 1e-6, (m.start_t, m.end_t)
    assert m.end_t - m.start_t <= 20.0 + 1e-6
