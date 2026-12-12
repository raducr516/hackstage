"""Start-up check of the render tools (card A2, step 1).

Only ffmpeg-full is used (the ffmpeg on PATH has no libass). The render needs
the `subtitles` filter (libass, for the text layer) and the Mac's hardware
H.264 encoder; without them the application stops with a message that says
what to install.
"""
from __future__ import annotations

import os
import subprocess
from functools import lru_cache

from engine.capture.media import ffmpeg_bin

ENCODER = "h264_videotoolbox"
FILTERS = ("subtitles",)
INSTALL_HINT = ("Instalați ffmpeg-full din Homebrew (`brew install ffmpeg-full`); "
                "aplicația îl ia din /opt/homebrew/opt/ffmpeg-full/bin/ffmpeg "
                "sau din variabila GREFFIER_FFMPEG.")


class RenderToolsError(RuntimeError):
    """The message is Romanian and can be shown as it is."""


def _listing(ffmpeg: str, what: str) -> str:
    out = subprocess.run([ffmpeg, "-hide_banner", what], capture_output=True, text=True,
                         timeout=20)
    return out.stdout


def _names(listing: str) -> set[str]:
    names = set()
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


@lru_cache(maxsize=4)
def _check(ffmpeg: str) -> str:
    if not os.path.isfile(ffmpeg) or not os.access(ffmpeg, os.X_OK):
        raise RenderToolsError(f"Lipsește ffmpeg-full: nu există {ffmpeg}. {INSTALL_HINT}")
    try:
        filters = _names(_listing(ffmpeg, "-filters"))
        encoders = _names(_listing(ffmpeg, "-encoders"))
    except (OSError, subprocess.SubprocessError) as exc:
        raise RenderToolsError(f"ffmpeg nu pornește ({exc}). {INSTALL_HINT}") from exc
    missing = [f"filtrul „{f}” (libass)" for f in FILTERS if f not in filters]
    if ENCODER not in encoders:
        missing.append(f"encoderul hardware „{ENCODER}”")
    if missing:
        raise RenderToolsError(f"ffmpeg de la {ffmpeg} nu are {', '.join(missing)}. {INSTALL_HINT}")
    return ffmpeg


def check_render_tools(ffmpeg: str | None = None) -> str:
    """Return the ffmpeg path, or raise RenderToolsError with what to install."""
    return _check(ffmpeg or ffmpeg_bin())
