"""Server in example mode: health, full state, WebSocket replay."""
from fastapi.testclient import TestClient

from engine.core import contract as c
from engine.server.app import create_app


def client():
    return TestClient(create_app(mode="example", replay_interval_s=0))


def test_health():
    r = client().get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["mode"] == "example"
    assert body["contract_version"] == c.CONTRACT_VERSION


def test_state_is_valid_contract_state():
    r = client().get("/api/state")
    assert r.status_code == 200
    s = c.State.model_validate(r.json())
    assert len(s.sources) == 3 and len(s.clips) == 4  # A15: plus the backup clip


def test_collections_and_404_shape():
    cl = client()
    assert len(cl.get("/api/journal").json()) == 40
    assert len(cl.get("/api/profiles").json()) == 2
    r = cl.get("/api/nope")
    assert r.status_code == 404
    c.ErrorResponse.model_validate(r.json())


def test_websocket_replays_events():
    with client().websocket_connect("/ws") as ws:
        first = c.Event.model_validate(ws.receive_json())
        assert first.type == "hello"
        c.State.model_validate(first.data)
        second = c.Event.model_validate(ws.receive_json())
        assert second.seq == 1
