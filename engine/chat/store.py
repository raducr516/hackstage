"""The chat in the evening's database (card A11): requests, their replies, events.

A request is written with a first reply `working` in one transaction; the worker
(`python -m engine.chat run <id>`, a separate process) adds the final reply
(`done` or `failed`). Every reply also goes out as a `chat.reply` event (the
evening's `events` table, read by the WebSocket in order), and a new request as
`chat.request`. A request left `working` by a stopped server or worker ends
`failed` with a plain reason at the next server start (`recover`).
"""
from __future__ import annotations

import json
import sqlite3

from engine.capture import uploads as events
from engine.capture.evening import now_iso
from engine.core import contract as c
from engine.core import db
from engine.core.procs import process_stamp


def next_id(conn: sqlite3.Connection) -> str:
    n = int(db.get_meta(conn, "chat_seq") or 0) + 1
    rows = [r[0] for r in conn.execute("SELECT id FROM chat_requests")]
    nums = [int(x.rsplit("-", 1)[1]) for x in rows if x.rsplit("-", 1)[-1].isdigit()]
    n = max([n, *[k + 1 for k in nums]])
    db.set_meta(conn, "chat_seq", n)
    return f"chat-{n:04d}"


def add_request(conn: sqlite3.Connection, text: str, clip_id: str | None,
                moment_id: str | None, first: str) -> tuple[c.ChatRequest, c.ChatReply]:
    """The request and its `working` reply, in one write transaction."""
    with db.write(conn):
        rid = next_id(conn)
        req = c.ChatRequest(id=rid, text=text, clip_id=clip_id, moment_id=moment_id,
                            created_at=now_iso())
        pos = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM chat_requests").fetchone()[0]
        conn.execute("INSERT INTO chat_requests(id, position, data) VALUES (?,?,?)",
                     (rid, pos, req.model_dump_json()))
        events.emit(conn, "chat.request", req.model_dump(mode="json"))
        rep = _reply(conn, rid, first, "none", None, "working")
    return req, rep


def _reply(conn, request_id: str, text: str, action: str, clip_id: str | None,
           status: str) -> c.ChatReply:
    rep = c.ChatReply(request_id=request_id, text=text[:1200], action=action, clip_id=clip_id,
                      status=status, created_at=now_iso())
    conn.execute("INSERT INTO chat_replies(request_id, data) VALUES (?,?)",
                 (request_id, rep.model_dump_json()))
    events.emit(conn, "chat.reply", rep.model_dump(mode="json"))
    return rep


def reply(conn: sqlite3.Connection, request_id: str, text: str, action: str = "none",
          clip_id: str | None = None, status: str = "done") -> c.ChatReply:
    if conn.in_transaction:
        return _reply(conn, request_id, text, action, clip_id, status)
    with db.write(conn):
        return _reply(conn, request_id, text, action, clip_id, status)


def get_request(conn: sqlite3.Connection, request_id: str) -> c.ChatRequest | None:
    r = conn.execute("SELECT data FROM chat_requests WHERE id=?", (request_id,)).fetchone()
    return c.ChatRequest.model_validate_json(r[0]) if r else None


def set_worker(conn: sqlite3.Connection, request_id: str, pid: int | None) -> None:
    with db.write(conn):
        conn.execute("UPDATE chat_requests SET pid=? WHERE id=?",
                     (json.dumps({"pid": pid, "started": process_stamp(pid)}) if pid else None,
                      request_id))


def status_of(conn: sqlite3.Connection, request_id: str) -> str | None:
    r = conn.execute("SELECT data FROM chat_replies WHERE request_id=? ORDER BY seq DESC LIMIT 1",
                     (request_id,)).fetchone()
    return json.loads(r[0])["status"] if r else None


def chat(conn: sqlite3.Connection) -> c.Chat:
    reqs = [c.ChatRequest.model_validate_json(r[0]) for r in
            conn.execute("SELECT data FROM chat_requests ORDER BY position")]
    reps = [c.ChatReply.model_validate_json(r[0]) for r in
            conn.execute("SELECT data FROM chat_replies ORDER BY seq")]
    return c.Chat(requests=reqs, replies=reps)


def recover(conn: sqlite3.Connection) -> list[str]:
    """On server start: a request whose last reply is still `working` and whose
    worker no longer runs ends `failed`, with the reason in plain words."""
    from engine.core.procs import same_process
    out = []
    for r in conn.execute("SELECT id, pid FROM chat_requests ORDER BY position").fetchall():
        if status_of(conn, r["id"]) != "working":
            continue
        w = json.loads(r["pid"]) if r["pid"] else None
        if w and w.get("pid") and w.get("started") and same_process(w["pid"], w["started"]):
            continue
        reply(conn, r["id"], "Cererea s-a oprit: serverul a fost repornit cât se lucra la ea. "
              "Clipul a rămas cum era; trimite-o din nou.", "none", None, "failed")
        out.append(r["id"])
    return out
