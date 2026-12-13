"""The ffmpeg command for one source (card A1, step 3).

One process per source reads the input at real rate (or x4 for tests) and
writes, each as independent segments with a CSV list that the indexer tails:
- archive/: stream copy, MPEG-TS, ~2 s (cut on keyframes, so 2-5 s);
- proxy/:   640 px wide, 25 fps, H.264 + AAC, 1 s MPEG-TS segments, played in
            the browser through an HLS playlist the server builds from the index;
- audio/:   16 kHz mono WAV, 2 s chunks, for analysis only (clips take their
            sound from the archive).
Timestamps are kept (-copyts, no mux delay), so times in the CSV lists and in
the files are source time.
"""
from __future__ import annotations

from pathlib import Path

ARCHIVE_SEG_S = 2
PROXY_SEG_S = 1
AUDIO_SEG_S = 2
PROXY_WIDTH = 640
PROXY_FPS = 25
AUDIO_RATE = 16000

TRACKS = ("archive", "proxy", "audio")


def input_args(input_kind: str, uri: str, start_position_s: float, speed: float) -> list[str]:
    """Same command for every input kind; only the input part differs."""
    if input_kind == "file":
        args = ["-readrate", f"{speed:g}", "-readrate_initial_burst", "0"]
        if start_position_s > 0:
            args += ["-ss", f"{start_position_s:.3f}"]
        return args + ["-copyts", "-i", uri]
    if input_kind == "device":  # macOS: uri like "0:0" (video:audio index)
        if uri.startswith(":"):  # AS: a sound-only device (":1"), no picture to pace
            return ["-f", "avfoundation", "-i", uri]
        return ["-f", "avfoundation", "-framerate", "30", "-i", uri]
    if input_kind == "stream_url":
        return ["-i", uri]
    raise ValueError(f"unknown input kind {input_kind}")


def _segment_out(track_dir: Path, seg_s: float, fmt: str, ext: str) -> list[str]:
    return [
        "-f", "segment", "-segment_time", f"{seg_s:g}", "-segment_format", fmt,
        "-segment_list", str(track_dir / "list.csv"), "-segment_list_type", "csv",
        "-segment_list_flags", "live", "-reset_timestamps", "0",
        str(track_dir / f"%06d.{ext}"),
    ]


def build_command(ffmpeg: str, input_kind: str, uri: str, start_position_s: float,
                  speed: float, out_dir: Path, media: str = "av",
                  proxy_encoder: str = "libx264") -> list[str]:
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "warning", "-y"]
    if media == "av":
        cmd += ["-hwaccel", "videotoolbox"]
    cmd += input_args(input_kind, uri, start_position_s, speed)
    ts = ["-muxdelay", "0", "-muxpreload", "0"]

    if media == "av":
        # archive: no re-encoding; 60 fps sources stay 60 fps
        cmd += ["-map", "0:v:0", "-map", "0:a:0", "-c", "copy", *ts,
                *_segment_out(out_dir / "archive", ARCHIVE_SEG_S, "mpegts", "ts")]
        # proxy: small, browser-playable, a keyframe every second
        vf = f"scale={PROXY_WIDTH}:-2,fps={PROXY_FPS},format=yuv420p"
        if proxy_encoder == "libx264":
            venc = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                    "-profile:v", "main", "-crf", "26", "-threads", "2"]
        else:
            venc = ["-c:v", proxy_encoder, "-b:v", "1200k", "-profile:v", "main"]
        cmd += ["-map", "0:v:0", "-map", "0:a:0", "-vf", vf, *venc,
                "-g", str(PROXY_FPS * PROXY_SEG_S), "-sc_threshold", "0",
                "-force_key_frames", f"expr:gte(t,n_forced*{PROXY_SEG_S})",
                "-c:a", "aac", "-b:a", "96k", "-ac", "2", *ts,
                *_segment_out(out_dir / "proxy", PROXY_SEG_S, "mpegts", "ts")]
    else:
        # a sound-only source (e.g. the desk mix): the archive is the sound itself
        cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", *ts,
                *_segment_out(out_dir / "archive", ARCHIVE_SEG_S, "mpegts", "ts")]

    cmd += ["-map", "0:a:0", "-ac", "1", "-ar", str(AUDIO_RATE), "-c:a", "pcm_s16le",
            *_segment_out(out_dir / "audio", AUDIO_SEG_S, "wav", "wav")]
    return cmd
