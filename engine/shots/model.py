"""CLIP ViT-L/14, loaded once per process from the local cache only (card A4).

The venue network is poor: the model never waits on it (HF offline mode,
`local_files_only`). Images arrive as uint8 RGB frames already decoded small
by ffmpeg; the CLIP preprocessing (shortest side 224, centre crop, CLIP
normalisation) is done here in torch, on the Mac's GPU when there is one.
"""
from __future__ import annotations

import os
import threading

import numpy as np

MODEL_ID = "openai/clip-vit-large-patch14"
SIZE = 224
MEAN = (0.48145466, 0.4578275, 0.40821073)
STD = (0.26862954, 0.26130258, 0.27577711)

_lock = threading.Lock()
_encoder: "ClipEncoder | None" = None


class ClipEncoder:
    def __init__(self, device: str | None = None):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import CLIPModel, CLIPTokenizer
        from transformers.utils import logging as hf_logging
        hf_logging.set_verbosity_error()
        hf_logging.disable_progress_bar()
        self.torch = torch
        if device is None:
            device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.device = device
        self.dtype = torch.float16 if device != "cpu" else torch.float32
        self.model = CLIPModel.from_pretrained(MODEL_ID, local_files_only=True,
                                               dtype=self.dtype).to(device).eval()
        self.tokenizer = CLIPTokenizer.from_pretrained(MODEL_ID, local_files_only=True)
        self.mean = torch.tensor(MEAN, device=device, dtype=self.dtype).view(1, 3, 1, 1)
        self.std = torch.tensor(STD, device=device, dtype=self.dtype).view(1, 3, 1, 1)

    def _prep(self, frames: np.ndarray):
        torch = self.torch
        x = torch.from_numpy(np.ascontiguousarray(frames)).to(self.device)
        x = x.permute(0, 3, 1, 2).to(self.dtype) / 255.0
        h, w = x.shape[2:]
        s = SIZE / min(h, w)
        if abs(s - 1) > 1e-3:
            x = torch.nn.functional.interpolate(x, size=(max(SIZE, round(h * s)),
                                                         max(SIZE, round(w * s))),
                                                mode="bilinear", antialias=True,
                                                align_corners=False)
        h, w = x.shape[2:]
        y0, x0 = (h - SIZE) // 2, (w - SIZE) // 2
        x = x[:, :, y0:y0 + SIZE, x0:x0 + SIZE]
        return (x - self.mean) / self.std

    def images(self, frames: np.ndarray, batch: int = 32) -> np.ndarray:
        """(N, H, W, 3) uint8 → (N, 768) float32, unit length."""
        torch = self.torch
        out = []
        with torch.no_grad():
            for i in range(0, len(frames), batch):
                f = self.model.get_image_features(pixel_values=self._prep(frames[i:i + batch]))
                f = getattr(f, "pooler_output", f)
                out.append(torch.nn.functional.normalize(f.float(), dim=-1).cpu().numpy())
        return np.concatenate(out) if out else np.zeros((0, 768), np.float32)

    def texts(self, texts: list[str]) -> np.ndarray:
        torch = self.torch
        with torch.no_grad():
            t = self.tokenizer(texts, padding=True, return_tensors="pt").to(self.device)
            f = self.model.get_text_features(**t)
            f = getattr(f, "pooler_output", f)
            return torch.nn.functional.normalize(f.float(), dim=-1).cpu().numpy()


def encoder() -> ClipEncoder:
    """The one encoder of this process."""
    global _encoder
    with _lock:
        if _encoder is None:
            _encoder = ClipEncoder()
        return _encoder
