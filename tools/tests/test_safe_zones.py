"""Block B3: the reserved zones file in profiles/zones/."""
import json
from pathlib import Path

from engine.core.fixtures import load_profiles

ZONES = Path(__file__).resolve().parents[2] / "profiles" / "zones" / "safe-zones.json"


def test_union_is_the_strictest_of_both_platforms():
    z = json.loads(ZONES.read_text(encoding="utf-8"))
    plats = z["platforms"].values()
    for side in ("top", "bottom", "left", "right"):
        assert z["union"][side] == max(p[side] for p in plats)
        assert 0 < z["union"][side] < 0.5
    for p in plats:
        assert p["source"]["official"].startswith("https://") and p["source"]["accessed"]


def test_zones_file_does_not_break_the_profile_loader():
    assert {p.id for p in load_profiles()} == {"label", "ugc"}
