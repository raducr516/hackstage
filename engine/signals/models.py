"""The two audio models of card A5, loaded once per process, from local files only.

- AST fine-tuned on AudioSet (`MIT/ast-finetuned-audioset-10-10-0.4593`, BSD-3)
  from the Hugging Face cache, offline.
- beat_this (`final0`, MIT, code and weights) from the torch hub cache, where
  its own loader put it (`beat_this-final0.ckpt`). The file path is given to the
  loader directly, so it never reaches for the network; if the file is missing
  the process says so instead of downloading during the evening.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

AST_ID = "MIT/ast-finetuned-audioset-10-10-0.4593"
BEAT_CHECKPOINT = "final0"
SR = 16000

# AudioSet labels behind each probability of the card (step 2)
GROUPS = {
    "music": ("Music",),
    "speech": ("Speech", "Male speech, man speaking", "Female speech, woman speaking",
               "Narration, monologue", "Conversation"),
    "cheer": ("Cheering", "Applause", "Crowd", "Clapping", "Whoop", "Yell", "Shout"),
    "singing": ("Singing", "Choir", "Chant", "Male singing", "Female singing"),
}

_lock = threading.Lock()
_ast: "AstClassifier | None" = None
_beats: "BeatTracker | None" = None


def _device(torch) -> str:
    return "mps" if torch.backends.mps.is_available() else "cpu"


class AstClassifier:
    def __init__(self, device: str | None = None):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import ASTFeatureExtractor, ASTForAudioClassification
        from transformers.utils import logging as hf_logging
        hf_logging.set_verbosity_error()
        hf_logging.disable_progress_bar()
        self.torch = torch
        self.device = device or _device(torch)
        self.fe = ASTFeatureExtractor.from_pretrained(AST_ID, local_files_only=True)
        self.model = ASTForAudioClassification.from_pretrained(
            AST_ID, local_files_only=True).to(self.device).eval()
        ids = self.model.config.label2id
        self.groups = {k: [ids[x] for x in v if x in ids] for k, v in GROUPS.items()}

    def __call__(self, windows: list[np.ndarray], batch: int = 16) -> dict[str, np.ndarray]:
        """5 s windows of 16 kHz sound → per group, the highest label probability."""
        torch = self.torch
        probs = []
        with torch.no_grad():
            for i in range(0, len(windows), batch):
                f = self.fe([np.asarray(w, np.float32) for w in windows[i:i + batch]],
                            sampling_rate=SR, return_tensors="pt")
                logits = self.model(f["input_values"].to(self.device)).logits
                probs.append(torch.sigmoid(logits.float()).cpu().numpy())
        p = np.concatenate(probs) if probs else np.zeros((0, self.model.config.num_labels))
        return {k: p[:, ix].max(axis=1) for k, ix in self.groups.items()}


def beat_checkpoint() -> Path:
    import torch
    return Path(torch.hub.get_dir()) / "checkpoints" / f"beat_this-{BEAT_CHECKPOINT}.ckpt"


class BeatTracker:
    """beat_this without the DBN (no madmom): beats and downbeats in seconds."""

    def __init__(self, device: str | None = None):
        import torch
        from beat_this.inference import Audio2Beats
        path = beat_checkpoint()
        if not path.exists():
            raise RuntimeError(f"lipsesc ponderile beat_this ({path}); se iau o dată cu "
                               "`python -c \"from beat_this.inference import load_checkpoint; "
                               f"load_checkpoint('{BEAT_CHECKPOINT}')\"`")
        self.a2b = Audio2Beats(checkpoint_path=str(path), device=device or _device(torch), dbn=False)

    def __call__(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if len(x) < SR:
            return np.zeros(0), np.zeros(0)
        b, d = self.a2b(np.asarray(x, np.float32), SR)
        return np.asarray(b, float), np.asarray(d, float)


def ast() -> AstClassifier:
    global _ast
    with _lock:
        if _ast is None:
            _ast = AstClassifier()
        return _ast


def beats() -> BeatTracker:
    global _beats
    with _lock:
        if _beats is None:
            _beats = BeatTracker()
        return _beats
