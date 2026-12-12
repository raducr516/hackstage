"""Greffier engine."""
import os

# Import settings from older launch scripts before any module reads its defaults.
# Consume the old names so a subprocess cannot restore a switch explicitly unset.
for _key in tuple(os.environ):
    if _key.startswith("GREFIER_"):
        os.environ.setdefault("GREFFIER_" + _key[len("GREFIER_"):], os.environ.pop(_key))
