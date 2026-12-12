"""Block B3: the reserved zones file in profiles/zones/."""
import json
import re
from pathlib import Path

from engine.core.fixtures import load_profiles

ZONES = Path(__file__).resolve().parents[2] / "profiles" / "zones" / "safe-zones.json"
SIDES = ("top", "bottom", "left", "right")


def _zones():
    return json.loads(ZONES.read_text(encoding="utf-8"))


def test_union_is_the_strictest_of_both_platforms():
    z = _zones()
    plats = z["platforms"].values()
    for side in SIDES:
        assert z["union"][side] == max(p[side] for p in plats)
        assert 0 < z["union"][side] < 0.5
    cols = [p["right_column"] for p in plats if "right_column" in p]
    # the column widens the right margin, from a height down: strictest = widest, highest
    assert z["union"]["right_column"]["right"] == max(c["right"] for c in cols)
    assert z["union"]["right_column"]["from_top"] == min(c["from_top"] for c in cols)
    for c in cols + [z["union"]["right_column"]]:
        assert 0 < c["from_top"] < 1 and c["right"] > z["union"]["right"]


def test_sources_and_verified_flags():
    for p in _zones()["platforms"].values():
        assert p["source"]["official"].startswith("https://") and p["source"]["accessed"]
        assert isinstance(p["verified"], bool)
        assert set(p["verified_sides"]) <= set(SIDES)
        assert p["verified"] == (set(p["verified_sides"]) == set(SIDES))


def test_declared_pixels_match_the_fractions():
    z = _zones()
    w, h = z["frame"]["width"], z["frame"]["height"]

    def px(zone):
        out = [round(zone["top"] * h), round(zone["bottom"] * h), round(zone["left"] * w)]
        if "right_column" in zone:
            out += [round(zone["right_column"]["right"] * w),
                    round(zone["right_column"]["from_top"] * h)]
        return out

    for name, zone in [*z["platforms"].items(), ("union", z["union"])]:
        assert zone["left"] == zone["right"], name  # the text says "each side"
        declared = [int(n) for n in re.findall(r"\d+", zone["pixels"])]
        assert sorted(declared) == sorted(px(zone)), (name, declared)
    u = z["union"]
    usable = [int(n) for n in re.findall(r"\d+", u["note"].split("Usable")[1])]
    assert usable == [round(u["left"] * w), w - round(u["right"] * w),
                      round(u["top"] * h), h - round(u["bottom"] * h),
                      w - round(u["right_column"]["right"] * w),
                      round(u["right_column"]["from_top"] * h)]


def test_zones_file_does_not_break_the_profile_loader():
    assert {p.id for p in load_profiles()} == {"label", "ugc"}
