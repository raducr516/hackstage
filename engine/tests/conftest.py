"""Evenings started by tests do not start the shots process (CLIP on the GPU,
card A4) or the sound process (AST and beat_this, card A5) unless a test asks
for them; ./smoke runs both in tools/smoke_c1.py."""
import os

os.environ.setdefault("GREFIER_SHOTS", "0")
os.environ.setdefault("GREFIER_AUDIO", "0")
