"""Fixtures must validate against the contract, so they never fall behind it."""
import json
from pathlib import Path

import pytest

from engine.core import contract as c
from engine.core.fixtures import FIXTURE_MODELS, load_state, load_events, load_profiles

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "fixtures"

EXPECTED_COUNTS = {
    "sources": 3, "shots": 12, "journal": 40, "moments": 2, "edits": 1, "clips": 4,  # A15: plus the rehearsal backup clip
}


@pytest.mark.parametrize("name", sorted(FIXTURE_MODELS))
def test_fixture_file_validates(name):
    model, many = FIXTURE_MODELS[name]
    data = json.loads((FIX / f"{name}.json").read_text())
    items = data if many else [data]
    assert items, name
    for item in items:
        model.model_validate(item)


def test_counts_match_card():
    for name, n in EXPECTED_COUNTS.items():
        assert len(json.loads((FIX / f"{name}.json").read_text())) == n, name
    edit = json.loads((FIX / "edits.json").read_text())[0]
    assert len(edit["cuts"]) == 8


def test_no_unlisted_fixture_files():
    on_disk = {p.stem for p in FIX.glob("*.json")}
    assert on_disk == set(FIXTURE_MODELS)


def test_cross_references():
    s = load_state()
    src = {x.id for x in s.sources}
    assert {x.source_id for x in s.shots} <= src
    assert {x.source_id for x in s.journal if x.source_id} <= src
    seqs = [x.seq for x in s.journal]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs), "journal only grows"
    moments = {m.id for m in s.moments}
    edits = {e.id for e in s.edits}
    profiles = {p.id for p in s.profiles}
    for e in s.edits:
        assert e.moment_id in moments and e.profile_id in profiles
        assert {cut.source_id for cut in e.cuts} <= src
    for clip in s.clips:
        if clip.rehearsal:  # A15: a backup clip's moment is from the rehearsal
            assert clip.moment_id is None and clip.edit_id is None
            continue
        assert clip.moment_id in moments and clip.edit_id in edits
        assert clip.profile_id in profiles
        assert 10 <= clip.duration_s <= 35
        assert (clip.width, clip.height) == (1080, 1920)


def test_example_state_runs_local_only():
    assert load_state().cost.mode == c.EditorMode.local.value


def test_events_validate_and_are_ordered():
    events = load_events()
    assert events[0].type == "hello"
    assert [e.seq for e in events] == list(range(len(events)))
    for e in events:
        e.payload()
    assert {e.type for e in events} >= {"journal.appended", "moment.created", "clip.created"}


def test_profiles_label_and_ugc():
    profiles = {p.id: p for p in load_profiles()}
    assert set(profiles) == {"label", "ugc"}
    assert (profiles["label"].rules.min_len_s, profiles["label"].rules.max_len_s) == (15, 35)
    assert (profiles["ugc"].rules.min_len_s, profiles["ugc"].rules.max_len_s) == (10, 25)
    for p in profiles.values():
        w = p.rules.weights
        assert w.hook + w.strength + w.clarity + w.reaction + w.quality == 100
        # A10: every profile has its style; the fonts are in the project folder
        assert p.style and all(k in p.style for k in ("safe_zones", "top_text", "band", "mark"))
        assert p.style["mark"]["text"] == "montat automat cu AI"


def test_event_types_match_payload_map():
    from typing import get_args
    assert set(get_args(c.EventType)) == set(c.EVENT_PAYLOADS)


def test_moment_rejects_wrong_total():
    m = json.loads((FIX / "moments.json").read_text())[0]
    m["score_total"] = m["score_total"] + 5
    with pytest.raises(ValueError):
        c.Moment.model_validate(m)


# ---- review A0, finding 1: the replay must end in the final snapshot, once

_BY_KEY = {  # event type -> (collection, key), "replace by key, else append"
    "source.updated": ("sources", "id"), "shot.added": ("shots", None),
    "journal.appended": ("journal", None), "moment.created": ("moments", "id"),
    "moment.updated": ("moments", "id"), "edit.created": ("edits", None),
    "clip.created": ("clips", "id"), "clip.updated": ("clips", "id"),
    "beats.updated": ("beats", "source_id"), "process.updated": ("processes", "name"),
    "segment.added": ("segments", None),
}
_WHOLE = {"clock": "clock", "cost.updated": "cost", "figures.updated": "figures",
          "signals.appended": "signals"}


def _apply(state: dict, event: dict) -> None:
    typ, data = event["type"], event["data"]
    if typ in _WHOLE:
        state[_WHOLE[typ]] = data
    elif typ == "chat.reply":
        state["chat"]["replies"].append(data)
    elif typ == "chat.request":
        state["chat"]["requests"].append(data)
    elif typ in _BY_KEY:
        name, key = _BY_KEY[typ]
        items = state[name]
        for i, old in enumerate(items):
            if key and old[key] == data[key]:
                items[i] = data
                break
        else:
            items.append(data)
    else:
        raise AssertionError(f"unknown event {typ}")


def _canon(state: dict) -> dict:
    out = json.loads(json.dumps(state))
    for name, key in [("sources", "id"), ("shots", "id"), ("journal", "seq"),
                      ("moments", "id"), ("edits", "id"), ("clips", "id"),
                      ("beats", "source_id"), ("processes", "name")]:
        out[name] = sorted(out[name], key=lambda x: x[key])
    out["segments"] = sorted(out["segments"], key=lambda x: (x["source_id"], x["track"], x["index"]))
    return out


def test_replay_from_hello_reaches_final_state_once():
    events = [e.model_dump(mode="json") for e in load_events()]
    assert events[0]["type"] == "hello"
    state = events[0]["data"]
    assert state["clock"]["now_t"] == 0
    for e in events[1:]:
        _apply(state, e)
    final = load_state().model_dump(mode="json")
    assert len(state["journal"]) == len(final["journal"]) == 40
    assert _canon(state) == _canon(final)


# ---- review A0, finding 4: every shot maps to source time >= 0

def test_shots_start_inside_their_source():
    s = load_state()
    offset = {x.id: x.offset_s for x in s.sources}
    for shot in s.shots:
        assert shot.start_t - offset[shot.source_id] >= 0, shot.id


# ---- review A0, finding 2: sync_confidence is a peak ratio, a lock needs >= 4

def test_sync_confidence_accepts_peak_ratio_above_one():
    src = load_state().sources[0].model_copy(update={"sync_confidence": 6.5})
    c.Source.model_validate(src.model_dump())
    with pytest.raises(Exception):
        c.Source.model_validate({**src.model_dump(), "sync_confidence": -0.1})


def test_locked_sources_in_fixtures_have_ratio_at_least_four():
    for s in load_state().sources:
        if s.sync_state == "locked" and not s.sync_reference:  # the reference is the clock
            assert s.sync_confidence >= 4, s.id


def test_planned_uploads_fixtures():
    """0.12.0 (A9T): the planned upload shapes for B, with one example of each ending."""
    from engine.core.fixtures import _read
    s = load_state()
    assert s.clock.name
    src = {x.id for x in s.sources}
    ups = s.uploads
    assert {u.status for u in ups} >= {"added", "aligned", "same_picture", "refused",
                                       "uploading"}
    assert {u.origin for u in ups} == {"desktop", "phone"}
    for u in ups:
        assert u.message
        if u.status in ("aligned", "added", "same_picture"):
            assert u.offset_s is not None and u.confidence is not None
            assert u.start_t is not None and u.end_t > u.start_t
        if u.status == "same_picture":
            assert u.same_as_source_id in src and u.similarity is not None
    evs = [c.Event.model_validate(e) for e in _read("upload_events")]
    kinds = {e.type for e in evs}
    assert kinds >= {"upload.created", "upload.progress", "upload.aligned",
                     "upload.refused", "upload.updated"}
    for e in evs:
        e.payload()
