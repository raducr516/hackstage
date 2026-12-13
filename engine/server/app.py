"""HTTP API and WebSocket.

Example mode serves fixtures/. Live mode (GREFFIER_MODE=live) reads the evening's
database under GREFFIER_DATA and serves the media files; see engine/server/live.py.
"""
from __future__ import annotations

import asyncio
import os

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from engine.core import contract as c
from engine.core.fixtures import load_events, load_state

DEFAULT_PORT = 8701  # copy A (work-a); see STATE-A.md

COLLECTIONS = {
    "sources", "segments", "shots", "journal", "moments", "edits", "clips",
    "profiles", "beats", "signals", "chat", "cost", "processes", "figures", "clock",
    "uploads",  # 0.12.0; the engine fills it in live since 0.15.0 (A12)
    "sound",  # 0.18.0 (AS): what gives the clips their sound
}

HTTP_MESSAGES = {404: "Nu există aici.", 405: "Metoda nu e permisă.", 500: "Eroare în motor."}


def error_response(status: int, code: str, message: str, **details) -> JSONResponse:
    body = c.ErrorResponse(error=c.ErrorBody(code=code, message=message, details=details))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def create_app(mode: str = "example", replay_interval_s: float | None = None) -> FastAPI:
    if mode not in ("example", "live"):
        raise ValueError(f"unknown mode {mode}")
    if replay_interval_s is None:
        replay_interval_s = float(os.environ.get("GREFFIER_REPLAY_INTERVAL_S", "0.5"))

    app = FastAPI(title="Greffier", version=c.CONTRACT_VERSION)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        return error_response(exc.status_code, f"http_{exc.status_code}",
                              HTTP_MESSAGES.get(exc.status_code, str(exc.detail)))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        return error_response(422, "invalid_request", "Cererea nu are forma cerută.",
                              errors=exc.errors())

    if mode == "live":
        from engine.server.live import add_live_routes
        add_live_routes(app, COLLECTIONS, error_response)
        return app

    state = load_state()
    events = load_events()

    @app.get("/api/health")
    def health():
        return {"ok": True, "mode": mode, "contract_version": c.CONTRACT_VERSION,
                "now_t": state.clock.now_t}

    @app.get("/api/state")
    def get_state():
        return state.model_dump(mode="json")

    @app.get("/api/{name}")
    def get_collection(name: str):
        if name not in COLLECTIONS:
            return error_response(404, "not_found", "Nu există aici.", name=name)
        return state.model_dump(mode="json")[name]

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        try:
            for event in events:
                await socket.send_json(event.model_dump(mode="json"))
                if replay_interval_s:
                    await asyncio.sleep(replay_interval_s)
            while True:  # keep the socket open after the replay
                await socket.receive_text()
        except WebSocketDisconnect:
            return

    return app


app = create_app(os.environ.get("GREFFIER_MODE", "example"))
