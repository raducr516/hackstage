"""The judge's configuration: config/judge.json, with GREFFIER_JUDGE_CONFIG to override."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "config" / "judge.json"


def load_config(path: str | Path | None = None, **overrides: Any) -> dict[str, Any]:
    p = Path(path or os.environ.get("GREFFIER_JUDGE_CONFIG") or DEFAULT_PATH)
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg.pop("_doc", None)
    cfg.update(overrides)
    return cfg
