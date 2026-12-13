"""The demo's commands (card A15). Through `./demo`:

  ./demo [PRESET]        start the evening (default presets/demo.json), cold, in the
                         background; prints one line when it is live, or one Romanian
                         sentence saying what is missing
  ./demo reset           stop every process the last start left (by the pids the
                         supervisor recorded, never by name), clear the evening's
                         database and files; the rehearsal's folder stays
  ./demo stare           what runs now
  ./demo pastreaza       at a rehearsal: keep the best clips and Claude's answers of
                         the evening (data/repetitie/, git-ignored)
Options of the start: --offline (recorded answers from the first second, no key
needed), --fara-verificari (skip the key check; tests only).

The evening's folder is GREFFIER_DATA (default data/demo), the port GREFFIER_PORT
(default 8701, the one the interface expects).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRESET = "presets/demo.json"
LIVE_LIMIT_S = float(os.environ.get("GREFFIER_DEMO_LIMIT_S", "60"))
LEAD_S = 75  # plan 12.3: the evening starts 60-90 s before the presentation
MEDIAN_LIMIT_S = 12.0  # card A15: a slower rehearsal runs the demo on the recordings


def data_root() -> Path:
    return Path(os.environ.get("GREFFIER_DATA") or ROOT / "data" / "demo")


def port() -> int:
    return int(os.environ.get("GREFFIER_PORT", "8701"))


def host() -> str:
    return os.environ.get("GREFFIER_HOST", "127.0.0.1")


def pid_file(root: Path) -> Path:
    return root / "demo.json"


class Refused(Exception):
    """A plain Romanian sentence for the people at the laptop."""


# ---------------------------------------------------------------- checks


def preset_sources(path: Path) -> list[dict]:
    from engine.capture.evening import item_path, load_preset
    p = load_preset(path)
    if "playlist" in p:
        out = []
        for item in p["playlist"]:
            out += load_preset(item_path(item))["sources"]
        return out
    return p["sources"]


def check_preset(arg: str) -> Path:
    path = Path(os.path.expanduser(arg))
    if not path.is_absolute():
        path = ROOT / path
    if not path.is_file():
        raise Refused(f"Nu găsesc presetul {arg}.")
    try:
        sources = preset_sources(path)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        raise Refused(f"Presetul {arg} nu se poate citi: {exc}.") from None
    from engine.capture.evening import resolve_uri
    for s in sources:
        if s.get("input_kind", "file") != "file":
            continue
        f = Path(resolve_uri(s["uri"]))
        if not f.is_file():
            raise Refused(f"Lipsește filmarea pentru „{s.get('name', s.get('id'))}”: {f}. "
                          "Copiați-o la locul ei sau alegeți alt preset.")
    return path


def check_ffmpeg() -> None:
    from engine.capture.media import ffmpeg_bin
    f = ffmpeg_bin()
    if not (Path(f).is_file() and os.access(f, os.X_OK)):
        raise Refused(f"Lipsește ffmpeg ({f}); instalați-l cu: brew install ffmpeg-full.")


def port_free(p: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as uvicorn: TIME_WAIT is free
        try:
            s.bind((host(), p))
            return True
        except OSError:
            return False


def check_claude(offline: bool) -> str:
    """'' when real calls may go; else why not. Refuses without a key unless offline."""
    from engine.core import claude
    if offline:
        return "pornită pe răspunsurile de la repetiție (--offline)"
    if not claude.d8():
        raise Refused("Apelurile la Claude nu sunt permise: puneți GREFFIER_D8=da (în mediu sau în .env), "
                      "sau porniți cu ./demo --offline (răspunsurile de la repetiție).")
    if not claude.api_key():
        raise Refused("Lipsește cheia ANTHROPIC_API_KEY (în mediu sau în .env); "
                      "sau porniți cu ./demo --offline (răspunsurile de la repetiție).")
    return ""


# ---------------------------------------------------------------- processes


def running(root: Path) -> dict | None:
    """The supervisor the last start of this folder recorded, if it still runs."""
    from engine.core.procs import same_process
    try:
        rec = json.loads(pid_file(root).read_text())
    except (OSError, ValueError):
        return None
    return rec if same_process(rec.get("pid"), rec.get("started")) else None


def _cmdline(pid: int) -> str:
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                              text=True, timeout=5).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def recorded_pids(root: Path) -> list[tuple[str, int, str | None]]:
    """(what, pid, start stamp or None) of every process this folder's evening
    recorded: the demo's supervisor, the workers and the server (pid + start time),
    the capture's ffmpeg (pid; signalled only if its command names this folder)."""
    from engine.core import db
    out = []
    try:
        rec = json.loads(pid_file(root).read_text())
        out.append(("supraveghetorul", int(rec["pid"]), rec.get("started")))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    dbf = db.evening_path(root)
    if dbf.is_file():
        import sqlite3
        try:
            conn = sqlite3.connect(f"file:{dbf}?mode=ro", uri=True, timeout=5)
            try:
                meta = {k: json.loads(v) for k, v in conn.execute("SELECT key, value FROM evening")}
                for key, v in meta.items():
                    if key.endswith("_pid") and isinstance(v, dict) and v.get("pid"):
                        out.append((key[:-4], int(v["pid"]), v.get("started")))
                # review a15a no. 2: the one-shot workers (a render, a text layer, a chat
                # request), each recorded with its start time
                job = meta.get("render_job")
                if isinstance(job, dict) and job.get("pid"):
                    out.append((f"randarea {job.get('clip_id')}", int(job["pid"]), job.get("started")))
                for cid, job in (meta.get("text_jobs") or {}).items():
                    if isinstance(job, dict) and job.get("pid"):
                        out.append((f"textul {cid}", int(job["pid"]), job.get("started")))
                try:
                    rows = conn.execute("SELECT id, pid FROM chat_requests WHERE pid IS NOT NULL").fetchall()
                except sqlite3.Error:
                    rows = []
                for rid, raw in rows:
                    try:
                        job = json.loads(raw)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(job, dict) and job.get("pid"):
                        out.append((f"chatul {rid}", int(job["pid"]), job.get("started")))
                for sid, pid in conn.execute("SELECT id, pid FROM sources WHERE pid IS NOT NULL"):
                    out.append((f"captura {sid}", int(pid), None))
            finally:
                conn.close()
        except sqlite3.Error:
            pass
    return out


def alive(root: Path, what: str, pid: int, stamp: str | None) -> bool:
    from engine.core.procs import process_stamp, same_process
    if stamp:
        return same_process(pid, stamp)
    # a capture's ffmpeg (through its sh): only if it writes into this folder
    return process_stamp(pid) is not None and str(root.resolve()) in _cmdline(pid)


def _signal(pid: int, sig) -> None:
    for fn in (os.killpg, os.kill):
        try:
            fn(pid, sig)
            return
        except (ProcessLookupError, PermissionError):
            continue


def stop(root: Path, quiet: bool = False) -> list[str]:
    """Stop what this folder's evening started; returns what is still alive (empty)."""
    procs = [p for p in recorded_pids(root) if alive(root, *p)]
    sup = [p for p in procs if p[0] == "supraveghetorul"]
    if sup:  # the supervisor stops its own processes cleanly (ffmpeg closes segments)
        _signal(sup[0][1], signal.SIGTERM)
        end = time.time() + 15
        while time.time() < end and alive(root, *sup[0]):
            time.sleep(0.2)
    for p in recorded_pids(root):
        if alive(root, *p):
            _signal(p[1], signal.SIGTERM)
    end = time.time() + 5
    while time.time() < end and any(alive(root, *p) for p in recorded_pids(root)):
        time.sleep(0.2)
    for p in recorded_pids(root):
        if alive(root, *p):
            _signal(p[1], signal.SIGKILL)
    time.sleep(0.3)
    left = [f"{w} (pid {pid})" for w, pid, st in recorded_pids(root) if alive(root, w, pid, st)]
    if not quiet and procs:
        print(f"Greffier: oprite {len(procs)} procese ale serii din {root.name}.")
    return left


DEMO_MARK = ".greffier-demo"  # review a15a no. 1: a folder ./demo made for itself
MARKS = {".greffier-data", ".grefier-data", DEMO_MARK}


def owned_names() -> set[str]:
    """The files and folders an evening writes into its data folder (and only those
    are ever deleted)."""
    from engine.capture.evening import KNOWN_NAMES
    return set(KNOWN_NAMES) | {"previous", "uploads", "shots", "sources", "clips", "chat.log",
                               "upload.log", "greffier.db-journal"} - MARKS


def check_owned(root: Path) -> None:
    """Refuse (Refused, one Romanian sentence) a folder that ./demo did not make: an
    evening of someone else, or anything holding the rehearsal's folder."""
    from tools.rehearsal import rehearsal_root
    r, rep = root.resolve(), rehearsal_root().resolve()
    if r == rep or rep.is_relative_to(r) or r.is_relative_to(rep):
        raise Refused(f"Dosarul serii ({root}) și dosarul repetiției ({rehearsal_root()}) se suprapun; "
                      "alegeți alt GREFFIER_DATA, altfel resetarea ar șterge clipurile de rezervă.")
    if not root.exists() or (root / DEMO_MARK).exists() or (root / "demo.json").exists():
        return  # demo.json: the pid record only ./demo writes (a start from before the mark)
    if all(x.name in MARKS for x in root.iterdir()):  # empty, or emptied by an older reset
        return
    raise Refused(f"Dosarul {root} nu a fost făcut de ./demo (e altă seară sau alte fișiere); "
                  "nu îl șterg. Alegeți alt GREFFIER_DATA sau lăsați-l pe cel implicit (data/demo).")


def mark_owned(root: Path) -> None:
    from engine.capture.evening import claim_data_dir
    claim_data_dir(root)  # the Greffier marker first (a new folder becomes ours)
    (root / DEMO_MARK).write_text("Dosar de seară făcut de ./demo; ./demo reset îl golește.\n")


def clear(root: Path) -> list[str]:
    """The evening's database and working files go (only the names an evening
    writes); anything else stays and is returned. Only in a folder ./demo made."""
    from engine.capture.evening import check_data_dir
    if not root.exists():
        return []
    check_owned(root)
    check_data_dir(root)  # only a Greffier data folder is ever emptied
    names, left = owned_names(), []
    for x in root.iterdir():
        if x.name in MARKS:
            continue
        if x.name not in names and not x.name.startswith(("greffier.db", "grefier.db", "net.")):
            left.append(x.name)
            continue
        if x.is_dir() and not x.is_symlink():
            shutil.rmtree(x)
        else:
            x.unlink()
    mark_owned(root)
    return left


def health(timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host()}:{port()}/api/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- commands


def recordings_off(preset: Path) -> bool:
    """Review a15 no. 3: kept answers exist, but not from this very preset (or from an
    unknown one): the evening starts with them switched off."""
    from tools import rehearsal
    if not rehearsal.answers_kept():
        return False
    kept = rehearsal.kept_identity()
    return kept is None or kept != rehearsal.preset_identity(preset)


def cmd_start(preset_arg: str, offline: bool, skip_key: bool = False) -> int:
    t0 = time.monotonic()
    root = data_root()
    try:
        from engine.capture.evening import claim_data_dir
        check_owned(root)
        try:
            claim_data_dir(root)
        except RuntimeError as exc:
            raise Refused(f"Dosarul serii nu e bun: {exc}.") from None
        mark_owned(root)
        rec = running(root)
        if rec:
            raise Refused(f"Demo-ul rulează deja (pid {rec['pid']}, portul {rec.get('port')}); "
                          "opriți-l cu ./demo reset.")
        # an older start of this folder whose supervisor died: its server would hold the port
        left = stop(root, quiet=True)
        if left:
            raise Refused(f"nu pot opri {', '.join(left)}; rulați ./demo reset.")
        preset = check_preset(preset_arg)
        check_ffmpeg()
        if not port_free(port()):
            raise Refused(f"Portul {port()} e ocupat de alt program; închideți-l sau porniți cu "
                          f"GREFFIER_PORT=<alt port> ./demo (interfața așteaptă {port()}).")
        from engine.core import claude
        why_off = "" if skip_key else check_claude(offline)
        med = claude.rehearsal_latency()
        if not offline and med is not None and med > MEDIAN_LIMIT_S:
            offline = True
            why_off = (f"la repetiție Claude a răspuns în {med:.1f} s (mediana, peste "
                       f"{MEDIAN_LIMIT_S:g} s): seara merge de la început pe răspunsurile înregistrate")
    except Refused as exc:
        print(f"Greffier: {exc}", file=sys.stderr)
        return 2
    clear(root)
    from engine.capture.evening import claim_data_dir
    claim_data_dir(root)
    env = {**os.environ, "GREFFIER_MODE": "live", "GREFFIER_DATA": str(root),
           "GREFFIER_PORT": str(port()), "GREFFIER_HOST": host(), "GREFFIER_KEEP_ANSWERS": "1",
           "GREFFIER_RECORDINGS": str(root / "raspunsuri" / "redactor-local")}
    if offline:
        env["GREFFIER_OFFLINE"] = "1"
        env["GREFFIER_EDITOR"] = "live"  # through engine/core/claude.py: the recordings
    else:
        env.setdefault("GREFFIER_EDITOR", "live")
        up, nwhy = claude.online(fresh=True)
        if not up:
            why_off = f"{nwhy}: seara merge pe răspunsurile de la repetiție"
    # review a15 no. 3: the rehearsal's answers only for the preset they were kept from
    if recordings_off(preset):
        env["GREFFIER_NO_RECORDINGS"] = "1"
        print("Greffier: răspunsurile de la repetiție sunt pentru alt preset, deci nu se folosesc; "
              "fără internet decide măsura locală (clipurile de rezervă rămân în coadă).")
    log = open(root / "demo.log", "ab")
    proc = subprocess.Popen([str(ROOT / ".venv" / "bin" / "python"), "-m", "engine.core.supervisor",
                             str(preset), "--hold"], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=log, start_new_session=True)
    log.close()
    from engine.core.procs import process_stamp
    pid_file(root).write_text(json.dumps({"pid": proc.pid, "started": process_stamp(proc.pid),
                                          "port": port(), "preset": str(preset)}))
    if not offline and why_off:  # the top bar says it from the first second
        os.environ["GREFFIER_DATA"] = str(root)
        claude.mark_offline(why_off.split(":")[0])
    end = time.monotonic() + LIVE_LIMIT_S
    live = False
    while time.monotonic() < end:
        if proc.poll() is not None:
            break
        text = (root / "demo.log").read_text(errors="ignore")
        if "seara e live" in text and health():
            live = True
            break
        time.sleep(0.2)
    took = time.monotonic() - t0
    if not live:
        tail = (root / "demo.log").read_text(errors="ignore").strip().splitlines()[-3:]
        why = next((x for x in reversed(tail) if "nu a pornit" in x), tail[-1] if tail else "")
        stop(root, quiet=True)
        print(f"Greffier: seara nu a pornit în {took:.0f} s. {why}".rstrip(), file=sys.stderr)
        print(f"  (jurnalul: {root / 'demo.log'}; oprit tot ce pornise)", file=sys.stderr)
        return 1
    note = f" {why_off[0].upper()}{why_off[1:]}." if why_off else ""
    print(f"Greffier: seara e live pe http://{host()}:{port()} după {took:.1f} s "
          f"(preset {preset.name}).{note}")
    if preset.name == Path(DEFAULT_PRESET).name:
        print(f"  Porniți prezentarea peste ~{LEAD_S} s; clipul fazei intră în coadă la ~1:00 de prezentare.")
    return 0


def cmd_reset() -> int:
    t0 = time.monotonic()
    root = data_root()
    try:
        check_owned(root)
    except Refused as exc:
        print(f"Greffier: {exc}", file=sys.stderr)
        return 1
    left = stop(root)
    if left:
        print(f"Greffier: au rămas pornite {', '.join(left)}; datele nu au fost șterse.", file=sys.stderr)
        return 1
    try:
        kept = clear(root)
    except (RuntimeError, Refused) as exc:
        print(f"Greffier: {exc}", file=sys.stderr)
        return 1
    if kept:
        print(f"Greffier: am lăsat în {root} ce nu e al serii: {', '.join(sorted(kept))}.")
    busy = "" if port_free(port()) else f" Atenție: portul {port()} e ocupat de alt program (nu de demo)."
    print(f"Greffier: resetat în {time.monotonic() - t0:.1f} s; niciun proces al demo-ului pornit, "
          f"baza serii ștearsă, clipurile de rezervă păstrate.{busy}")
    return 0


def cmd_status() -> int:
    root = data_root()
    procs = [p for p in recorded_pids(root) if alive(root, *p)]
    if not procs:
        print("Greffier: demo-ul nu rulează.")
        return 0
    print(f"Greffier: demo-ul rulează ({len(procs)} procese); serverul "
          + ("răspunde" if health() else "NU răspunde") + f" pe {port()}.")
    for w, pid, _ in procs:
        print(f"  {w}: pid {pid}")
    return 0


def cmd_keep() -> int:
    from tools import rehearsal
    try:
        got = rehearsal.save(data_root())
    except RuntimeError as exc:
        print(f"Greffier: {exc}", file=sys.stderr)
        return 1
    print(f"Greffier: păstrate {len(got['clips'])} clipuri de rezervă ({', '.join(got['clips']) or 'niciunul'}) "
          f"și {got['answers']} răspunsuri ale lui Claude în {got['folder']}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    offline = "--offline" in args
    skip = "--fara-verificari" in args
    args = [a for a in args if a not in ("--offline", "--fara-verificari")]
    cmd = args[0] if args else ""
    if cmd in ("reset", "stop", "opreste"):
        return cmd_reset()
    if cmd in ("stare", "status"):
        return cmd_status()
    if cmd in ("pastreaza", "păstrează"):
        return cmd_keep()
    if cmd in ("-h", "--help", "ajutor"):
        print(__doc__)
        return 0
    return cmd_start(cmd or DEFAULT_PRESET, offline, skip)


if __name__ == "__main__":
    raise SystemExit(main())
