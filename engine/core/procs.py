"""Which process a stored pid names (reviews A2 no. 1, A3 no. 2).

A pid alone may be reused by an unrelated process once ours has exited; a pid
plus the start time the system reports for it names exactly one process.
Nothing is signalled unless both match.
"""
from __future__ import annotations

import ctypes
import subprocess


class _BsdInfo(ctypes.Structure):  # struct proc_bsdinfo, <sys/proc_info.h>
    _fields_ = [("flags", ctypes.c_uint32), ("status", ctypes.c_uint32),
                ("xstatus", ctypes.c_uint32), ("pid", ctypes.c_uint32),
                ("ppid", ctypes.c_uint32), ("ids", ctypes.c_uint32 * 6),
                ("rfu_1", ctypes.c_uint32), ("comm", ctypes.c_char * 16),
                ("name", ctypes.c_char * 32), ("misc", ctypes.c_uint32 * 5),
                ("nice", ctypes.c_int32), ("start_sec", ctypes.c_uint64),
                ("start_usec", ctypes.c_uint64)]


_PROC_PIDTBSDINFO = 3
try:
    _libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
except OSError:  # not macOS
    _libproc = None


def process_stamp(pid: int | None) -> str | None:
    """The start time of a running process (to the microsecond on macOS, from
    libproc without starting a process; `ps` elsewhere), or None if it does not
    run. A pid plus its start time names one process: a reused pid has another."""
    if not pid:
        return None
    try:
        pid = int(pid)
        if _libproc is not None:
            info = _BsdInfo()
            n = _libproc.proc_pidinfo(pid, _PROC_PIDTBSDINFO, ctypes.c_uint64(0),
                                      ctypes.byref(info), ctypes.sizeof(info))
            if n != ctypes.sizeof(info) or info.pid != pid:
                return None
            if info.status == 5:  # SZOMB: exited, not yet reaped
                return None
            return f"{info.start_sec}.{info.start_usec:06d}"
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out or None
    except Exception:  # noqa: BLE001  (odd pid, no ps)
        return None


def same_process(pid: int | None, stamp: str | None) -> bool:
    """True only if `pid` runs and started at `stamp` (review A2, no. 1)."""
    return bool(pid and stamp) and process_stamp(pid) == stamp


