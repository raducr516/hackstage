"""Frames for analysis: 4 per second, small, from the small copy (card A4, step 1).

ffmpeg decodes and scales; Python gets raw RGB through a pipe. Frame k of a
read starting at time T is at T + k/4 (the `fps` filter takes the source frame
nearest to each 1/4 s tick).
"""
from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import threading
from collections.abc import Iterator

import numpy as np

from engine.capture.media import ffmpeg_bin

FPS = 4
W, H = 398, 224  # 16:9, shortest side = CLIP's 224, so CLIP never upsamples


class FrameReadError(RuntimeError):
    """ffmpeg could not give the frames (review A4, no. 2): missing or broken
    file, a non-zero exit, or no answer within the deadline."""


READ_TIMEOUT_S = 60.0


def read_frames(src: str, t0: float = 0.0, seek_s: float | None = None,
                duration_s: float | None = None, chunk: int = 40,
                width: int = W, height: int = H,
                timeout_s: float | None = READ_TIMEOUT_S) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Yield (times, frames[N, H, W, 3] uint8). `src` is a path or a `concat:` URL;
    `t0` is the time of the first output frame on the caller's clock.

    Raises FrameReadError after the last frames if ffmpeg did not end well, and
    as soon as the deadline passes (ffmpeg is killed). stderr goes to a
    temporary file, never to an undrained pipe."""
    args = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-loglevel", "error"]
    if seek_s is not None:
        args += ["-ss", f"{seek_s:.3f}"]
    if duration_s is not None:
        args += ["-t", f"{duration_s:.3f}"]
    args += ["-i", src, "-an", "-sn",
             "-vf", f"fps={FPS}:round=near,scale={width}:{height}:flags=area,format=rgb24",
             "-f", "rawvideo", "pipe:1"]
    size = width * height * 3
    err = tempfile.TemporaryFile()
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=err,
                            start_new_session=True)
    timed_out = threading.Event()

    def kill():
        timed_out.set()
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # the whole group: a wrapper's children too
        except (ProcessLookupError, PermissionError):
            pass
    timer = threading.Timer(timeout_s, kill) if timeout_s else None
    if timer:
        timer.daemon = True
        timer.start()
    k = 0
    try:
        while True:
            buf = proc.stdout.read(size * chunk)
            n = len(buf) // size
            if n == 0:
                break
            frames = np.frombuffer(buf[:n * size], np.uint8).reshape(n, height, width, 3)
            yield t0 + (k + np.arange(n)) / FPS, frames
            k += n
            if n < chunk:
                break
        proc.stdout.close()
        code = proc.wait(timeout=5)
        if timed_out.is_set():
            raise FrameReadError(f"ffmpeg nu a terminat în limita de {timeout_s:g} s ({src})")
        if code != 0:
            err.seek(0)
            tail = err.read()[-400:].decode("utf-8", "replace").strip()
            raise FrameReadError(f"nu s-a putut citi {src} (ffmpeg a ieșit cu {code}): {tail}")
    finally:
        if timer:
            timer.cancel()
        if proc.poll() is None:
            kill()
            proc.wait()
        if not proc.stdout.closed:
            proc.stdout.close()
        err.close()
