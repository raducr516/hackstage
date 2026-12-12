"""Evenings started by tests do not start the shots process (CLIP on the GPU,
card A4) unless a test asks for it; ./smoke runs it in tools/smoke_c1.py."""
import os

os.environ.setdefault("GREFIER_SHOTS", "0")
