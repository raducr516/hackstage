"""Evenings started by tests do not start the shots process (CLIP on the GPU,
card A4) or the sound process (AST and beat_this, card A5) unless a test asks
for them; ./smoke runs both in tools/smoke_c1.py. The same for the brain
(moments and the Redactor, card A6)."""
import os

os.environ.setdefault("GREFIER_SHOTS", "0")
os.environ.setdefault("GREFIER_AUDIO", "0")
os.environ.setdefault("GREFIER_BRAIN", "0")
# A6: recordings of the Redactor made by tests never land in ~/hackstage-date
os.environ.setdefault("GREFIER_RECORDINGS", os.path.join(
    os.environ.get("TMPDIR", "/tmp"), f"grefier-test-recordings-{os.getpid()}"))
