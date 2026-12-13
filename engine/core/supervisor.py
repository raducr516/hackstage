"""The supervisor of an evening (card A13).

`python -m engine.core.supervisor <preset> [--speed N]` starts the evening
(the capture's ffmpeg per source plus the workers, engine/capture/evening.py),
then the capture's indexer and the live server as children of its own, and
watches every one of them: a process whose pid is gone, or whose heartbeat
(engine/core/heartbeat.py) is older than STUCK_S, is restarted and picks up
where it left off (each worker keeps its progress in the evening's database).
Each restart leaves one system line in the journal and is counted in
`heartbeats.restarts`. A process that ended its work on its own (state 'done')
is left alone. Ctrl-C (SIGINT) or SIGTERM stops the capture cleanly, then
every process it started, and leaves no process behind.

The capture's ffmpeg processes are not restarted here: a source that falls is
handled by the indexer (state `failed`, a journal line).
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import time

from engine.capture.evening import Evening, capture_over
from engine.core import db
from engine.core import heartbeat as hb

STUCK_S = float(os.environ.get("GREFFIER_STUCK_S", "120"))  # no beat for this long: stuck
POLL_S = 0.5
MIN_GAP_S = 2.0       # between two restarts of the same process
MAX_RESTARTS = 30     # then the process stays down, marked failed

LABELS = {"capture": "captura (indexarea segmentelor)", "sync": "sincronizarea pe sunet",
          "shots": "analiza imaginii", "audio": "analiza sunetului", "brain": "creierul",
          "render": "randarea", "server": "serverul"}


def worker_args(name: str) -> list[str]:
    py = sys.executable
    if name == "capture":
        return [py, "-m", "engine.capture", "watch"]
    if name == "sync":
        return [py, "-m", "engine.sync", "watch"]
    if name == "shots":
        return [py, "-m", "engine.shots", "watch"]
    if name == "audio":
        return [py, "-m", "engine.signals", "watch"]
    if name == "brain":
        return [py, "-m", "engine.moments", "watch"]
    if name == "render":
        return [py, "-m", "engine.render", "watch"]
    if name == "server":
        return [py, "-m", "uvicorn", "engine.server.app:app",
                "--host", os.environ.get("GREFFIER_HOST", "127.0.0.1"),
                "--port", os.environ.get("GREFFIER_PORT", "8701")]
    raise ValueError(name)


def enabled_workers(with_server: bool = True) -> list[str]:
    from engine.signals.live import enabled as audio_on
    from engine.sync.live import enabled as sync_on
    flags = {"capture": True, "sync": sync_on(),
             "shots": os.environ.get("GREFFIER_SHOTS", "1") != "0", "audio": audio_on(),
             "brain": os.environ.get("GREFFIER_BRAIN", "1") != "0",
             "render": os.environ.get("GREFFIER_RENDER", "1") != "0", "server": with_server}
    return [n for n, on in flags.items() if on]


class Supervisor:
    def __init__(self, ev: Evening, names: list[str]):
        self.ev = ev
        self.names = names
        self.last_restart: dict[str, float] = {}
        self.restarts: dict[str, int] = {}
        self.given_up: set[str] = set()
        self.stopping = False

    def spawn(self, name: str) -> int:
        env = {"GREFFIER_MODE": "live"} if name == "server" else None
        return self.ev._spawn_worker(name, worker_args(name), force=True, extra_env=env)

    def start_missing(self) -> None:
        """At the start: the processes Evening.start does not spawn (indexer, server)."""
        for name in self.names:
            if self.ev.worker_pid(name) is None:
                hb.count_restart(self.ev.conn, name, self.spawn(name), "pornit", add=0)

    def check(self) -> list[tuple[str, int]]:
        """One pass; returns (name, new pid) for every process restarted."""
        out = []
        beats = hb.rows(self.ev.conn)
        now = time.time()
        for name in self.names:
            if name in self.given_up or self.stopping:
                continue
            row = beats.get(name) or {}
            pid = self.ev.worker_pid(name)
            if pid is not None:
                if row.get("state") == "running" and row.get("pid") == pid and \
                        now - float(row.get("beat_epoch") or now) > STUCK_S:
                    try:  # stuck: killed now, restarted on a later pass
                        os.killpg(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                    with db.write(self.ev.conn):
                        self.ev.journal(f"Procesul „{LABELS[name]}” nu a mai dat semn de "
                                        f"{STUCK_S:.0f} s; e oprit și repornit.")
                continue
            if row.get("state") == "done" and name != "server":
                continue
            if now - self.last_restart.get(name, 0.0) < MIN_GAP_S:
                continue
            n = self.restarts.get(name, 0) + 1
            if n > MAX_RESTARTS:
                self.given_up.add(name)
                hb.beat(self.ev.conn, name, state="failed", force=True,
                        message=f"a căzut de {MAX_RESTARTS} ori; nu mai e repornit")
                with db.write(self.ev.conn):
                    self.ev.journal(f"Procesul „{LABELS[name]}” a căzut de {MAX_RESTARTS} ori; "
                                    "nu mai e repornit.")
                continue
            self.restarts[name] = n
            self.last_restart[name] = now
            new = self.spawn(name)
            hb.count_restart(self.ev.conn, name, new, f"repornit ({n})")
            with db.write(self.ev.conn):
                self.ev.journal(f"Procesul „{LABELS[name]}” s-a oprit și a fost repornit "
                                f"(a {n}-a oară); continuă de unde a rămas.", restarts=n)
            out.append((name, new))
        return out

    # -------------------------------------------------------- A13: reduction steps
    UP_LAG_S = float(os.environ.get("GREFFIER_REDUCE_LAG_S", "8"))   # analysis this far behind...
    UP_HOLD_S = 5.0      # ...for this long: one more step
    DOWN_LAG_S = 3.0     # below this...
    DOWN_HOLD_S = 60.0   # ...for this long: one step back
    STEP_GAP_S = 20.0    # between two changes
    MAX_LEVEL = 2
    UP_TEXT = {1: "detecția continuă de oameni trece la un cadru la două secunde",
               2: "recunoașterea vorbirii se oprește (clipurile noi nu primesc subtitrări)"}
    DOWN_TEXT = {1: "detecția continuă de oameni revine la un cadru pe secundă",
                 2: "recunoașterea vorbirii repornește"}

    def reduce(self, now: float | None = None) -> int | None:
        """One step of reduction on or off, from the analysis lag in the heartbeats
        (shots, audio). Each change is a journal line; returns the new level."""
        now = time.time() if now is None else now
        beats = hb.rows(self.ev.conn)
        lags = [float(beats[n]["lag_s"]) for n in ("shots", "audio")
                if n in beats and beats[n]["state"] == "running" and beats[n]["lag_s"] is not None]
        lag = (max(lags) if lags else 0.0) / max(1.0, self.ev.speed())  # real seconds
        level = hb.reduction_level(self.ev.conn)
        if not hasattr(self, "_high_since"):
            self._high_since = self._low_since = None
            self._changed = 0.0
        self._high_since = (self._high_since or now) if lag > self.UP_LAG_S else None
        self._low_since = (self._low_since or now) if lag < self.DOWN_LAG_S else None
        if now - self._changed < self.STEP_GAP_S:
            return None
        new = level
        if self._high_since and now - self._high_since >= self.UP_HOLD_S and level < self.MAX_LEVEL:
            new = level + 1
            text = (f"Laptopul nu ține pasul (analiza e cu {lag:.0f} s în urmă): "
                    f"{self.UP_TEXT[new]}.")
        elif self._low_since and now - self._low_since >= self.DOWN_HOLD_S and level > 0:
            new = level - 1
            text = f"Analiza a prins din urmă: {self.DOWN_TEXT[level]}."
        if new == level:
            return None
        self._changed = now
        self._high_since = self._low_since = None
        with db.write(self.ev.conn):
            db.set_meta(self.ev.conn, "reduction", new)
            self.ev.journal(text, reduction=new)
        return new

    def finished(self) -> bool:
        """The evening's work is over: capture done and every worker but the server done."""
        if not capture_over(self.ev.conn, self.ev.sources()):
            return False
        beats = hb.rows(self.ev.conn)
        return all(self.ev.worker_pid(n) is None and (beats.get(n) or {}).get("state") == "done"
                   for n in self.names if n != "server")

    def stop_all(self) -> None:
        self.stopping = True
        try:
            self.ev.stop(timeout_s=5.0)  # ffmpeg closes its segments cleanly
        except Exception as exc:  # noqa: BLE001  the rest must still stop
            print(f"supraveghetorul: oprirea capturii: {exc}", file=sys.stderr)
        # one-shot workers the server started (a clip on demand, a chat request) live in
        # sessions of their own; they go too, so Ctrl-C leaves nothing behind
        server = self.ev.worker_pid("server")
        if server:
            import subprocess
            out = subprocess.run(["pgrep", "-P", str(server)], capture_output=True, text=True).stdout
            for child in out.split():
                try:
                    os.killpg(int(child), signal.SIGTERM)
                except (ProcessLookupError, PermissionError, ValueError):
                    pass
        for name in reversed(self.names + ["sync", "shots", "audio", "brain", "render"]):
            try:
                self.ev._stop_worker(name, timeout_s=3.0)
            except Exception:  # noqa: BLE001
                pass

    def run(self) -> None:
        said_done = False
        while not self.stopping:
            for name, pid in self.check():
                print(f"supraveghetorul: {name} repornit (pid {pid})", flush=True)
            try:
                self.reduce()
            except Exception as exc:  # noqa: BLE001  never stops the supervisor
                print(f"supraveghetorul: treptele de reducere: {exc}", file=sys.stderr)
            if not said_done and self.finished():
                said_done = True
                print("Greffier: seara s-a încheiat; serverul rămâne pornit (Ctrl-C oprește).",
                      flush=True)
            time.sleep(POLL_S)


def _held_start(ev: Evening, sup: Supervisor, limit_s: float, t_start: float) -> None:
    """A15: the server first, the workers load their models, then the capture."""
    from engine.core import warm
    if "server" in sup.names and ev.worker_pid("server") is None:
        hb.count_restart(ev.conn, "server", sup.spawn("server"), "pornit", add=0)
    try:  # A15: the rehearsal's backup clips in the queue before the first frame
        from tools import rehearsal
        n = rehearsal.load_backups(ev)
        if n:
            print(f"Greffier: {n} clipuri de rezervă de la repetiție în coadă", flush=True)
    except Exception as exc:  # noqa: BLE001  the evening goes on without them
        print(f"Greffier: clipurile de rezervă nu au intrat ({exc})", file=sys.stderr, flush=True)
    want = [n for n in sup.names if n in ("sync", "shots", "audio", "brain", "render")]
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        ok = warm.ready(ev.conn, want)
        alive = [n for n in want if ev.worker_pid(n) is not None]
        if len(ok) == len(want) or not [n for n in alive if n not in ok]:
            break
        time.sleep(0.1)
    ok = warm.ready(ev.conn, want)
    took = {n: db.get_meta(ev.conn, f"warm_{n}") for n in ok}
    late = [n for n in want if n not in ok]
    ev.release()
    with db.write(ev.conn):
        ev.journal("Modelele au fost încărcate înainte de primul cadru ("
                   + ", ".join(f"{LABELS[n]} {v:g} s" for n, v in took.items()) + ")."
                   + (f" Nu au fost gata la timp: {', '.join(LABELS[n] for n in late)}." if late else ""))
    print(f"Greffier: modelele gata după {time.monotonic() - t_start:.1f} s"
          + (f" (fără: {', '.join(late)})" if late else "") + "; captura pornește", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.core.supervisor")
    ap.add_argument("preset")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--no-server", action="store_true")
    ap.add_argument("--hold", action="store_true",
                    help="A15: the models load before the capture starts (the demo's start)")
    ap.add_argument("--warm-limit", type=float, default=float(os.environ.get("GREFFIER_WARM_S", "45")))
    args = ap.parse_args(argv)
    t_start = time.monotonic()
    ev = Evening()
    try:
        sources = ev.start(args.preset, args.speed, hold=args.hold)
    except (RuntimeError, ValueError) as exc:
        print(f"Seara nu a pornit: {exc}", file=sys.stderr)
        return 2
    for s in sources:
        print(f"{s.id}: {s.capture_state} {s.message}".rstrip(), flush=True)
    sup = Supervisor(ev, enabled_workers(with_server=not args.no_server))

    def _stop(*_):
        if sup.stopping:
            return
        sup.stopping = True
        sup.stop_all()
        sys.exit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGHUP, _stop)
    if args.hold:
        _held_start(ev, sup, args.warm_limit, t_start)
    sup.start_missing()
    if args.hold:
        print(f"Greffier: seara e live după {time.monotonic() - t_start:.1f} s", flush=True)
    host, port = os.environ.get("GREFFIER_HOST", "127.0.0.1"), os.environ.get("GREFFIER_PORT", "8701")
    print(f"Greffier: seara din {args.preset} pe http://{host}:{port} (supravegheată; "
          f"date: {ev.root})", flush=True)
    sup.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
