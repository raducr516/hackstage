"""Detector for files that must never be tracked by git."""
import re
from pathlib import Path

MEDIA_EXT = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".m3u8", ".mts",
    ".wav", ".mp3", ".aac", ".m4a", ".flac", ".ogg", ".opus", ".aiff",
}
SECRET_NAMES = re.compile(r"(^|/)(\.env(\..+)?|.*\.pem|.*\.key|credentials.*\.json)$")
ALLOWED_NAMES = {".env.example"}
# A6: the Redactor's recordings are call-<nnnn>.json under ~/hackstage-date/redactor/
RECORDED_DIRS = re.compile(r"(^|/)(recorded|recordings|raspunsuri|redactor)(/|$)|(^|/)call-\d{4}\.json$")
SECRET_CONTENT = re.compile(
    r"sk-ant-[A-Za-z0-9_\-]{20,}"
    r"|sk-[A-Za-z0-9]{32,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|ghp_[A-Za-z0-9]{30,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|ANTHROPIC_API_KEY\s*=\s*['\"]?[A-Za-z0-9_\-]{10,}"
)
# AFE: a stored model answer under any path, told by the keys such a file carries
# (the vision table, the judge, the editor: the request's usage, cost and latency, or
# the API's own response fields)
MODEL_ANSWER = [
    re.compile(r'"(input_tokens|output_tokens|cache_read_input_tokens)"\s*:\s*\d'),
    re.compile(r'"stop_reason"\s*:\s*"'),
    re.compile(r'"request_latency_s"\s*:'),
    re.compile(r'"cost_usd"\s*:\s*[\d.]+\s*,[\s\S]{0,400}"(seconds|requests|usage|model)"\s*:'),
]
ANSWER_EXT = {".json", ".jsonl", ".ndjson", ".txt"}
TEXT_LIMIT = 2_000_000
TS_PACKET = 188


def is_mpeg_ts(path: Path) -> bool:
    """MPEG-TS: sync byte 0x47 at the start of the first packets (TypeScript never)."""
    try:
        with path.open("rb") as f:
            head = f.read(TS_PACKET * 3)
    except OSError:
        return False
    if len(head) < TS_PACKET + 1:
        return False
    return all(head[i] == 0x47 for i in range(0, len(head), TS_PACKET))


def find_violations(root: Path, names: list[str]) -> list[str]:
    """Return 'path: reason' for each forbidden tracked file."""
    out: list[str] = []
    for name in names:
        path = root / name
        base = Path(name).name
        if Path(name).suffix.lower() in MEDIA_EXT:
            out.append(f"{name}: fișier video sau audio")
            continue
        if Path(name).suffix.lower() == ".ts" and path.is_file() and is_mpeg_ts(path):
            out.append(f"{name}: segment video MPEG-TS")
            continue
        if base not in ALLOWED_NAMES and SECRET_NAMES.search(name):
            out.append(f"{name}: fișier de secrete")
            continue
        if RECORDED_DIRS.search(name):
            out.append(f"{name}: răspuns înregistrat")
            continue
        if path.is_file() and path.stat().st_size < TEXT_LIMIT:
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            if SECRET_CONTENT.search(text):
                out.append(f"{name}: conține ceva ce arată a cheie")
            elif Path(name).suffix.lower() in ANSWER_EXT and any(p.search(text) for p in MODEL_ANSWER):
                out.append(f"{name}: arată a răspuns înregistrat al unui model")
    return out
