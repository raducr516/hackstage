"""Start the real server on a free port and probe it over HTTP and WebSocket."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url: str):
    with urllib.request.urlopen(url, timeout=2) as r:
        return json.loads(r.read())


def main() -> int:
    from websockets.sync.client import connect

    port = free_port()
    env = {**os.environ, "GREFFIER_PORT": str(port), "GREFFIER_REPLAY_INTERVAL_S": "0"}
    proc = subprocess.Popen([str(ROOT / "run")], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT)
    t0 = time.monotonic()
    try:
        while True:
            try:
                health = get(f"http://127.0.0.1:{port}/api/health")
                break
            except OSError:
                if time.monotonic() - t0 > 15 or proc.poll() is not None:
                    print("smoke: serverul nu a pornit", file=sys.stderr)
                    return 1
                time.sleep(0.1)
        started = time.monotonic() - t0
        assert health["ok"] is True, health
        state = get(f"http://127.0.0.1:{port}/api/state")
        assert len(state["sources"]) == 3 and len(state["clips"]) == 4  # A15: plus the backup clip
        with connect(f"ws://127.0.0.1:{port}/ws") as ws:
            n = 0
            first = json.loads(ws.recv(timeout=5))
            assert first["type"] == "hello"
            while True:
                try:
                    json.loads(ws.recv(timeout=1))
                    n += 1
                except TimeoutError:
                    break
        print(f"smoke: OK — server pornit în {started:.2f} s, hello + {n} evenimente pe /ws")
        return 0
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    sys.exit(main())
