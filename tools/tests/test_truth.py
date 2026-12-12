"""Block B3: the truth file validator, the sheet transcription, the examples."""
import copy
import json
from pathlib import Path

import pytest

from tools import truth
from tools.measure_shots import load_truth

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = sorted((ROOT / "docs" / "adevar").glob("*.json"))
SHEET = (ROOT / "docs" / "adevar" / "foaie-sablon.txt").read_text(encoding="utf-8")


def _example():
    return json.loads((ROOT / "docs" / "adevar" / "exemplu.adevar.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_in_docs_are_valid(path):
    assert truth.check(json.loads(path.read_text(encoding="utf-8"))) == []


def test_example_is_read_by_measure_shots_like_the_probe_truth():
    doc = load_truth(ROOT / "docs" / "adevar" / "exemplu.adevar.json")
    preset = json.loads((ROOT / "presets" / "proba-montata-provizorie.json").read_text(encoding="utf-8"))
    assert doc["cuts"] == [r[0] for r in preset["shots"][1:]]
    assert doc["spans"][-1] == (176.5, 180.0, "other")


@pytest.mark.parametrize("change, words", [
    (lambda d: d.update(format="x"), "format"),
    (lambda d: d.pop("duration_s"), "duration_s"),
    (lambda d: d["shots"][0].update(start_s=1.0), "începe la 0"),
    (lambda d: d["shots"][3].update(start_s=5.0), "nu după"),
    (lambda d: d["shots"][3].update(start_s=d["shots"][2]["start_s"] + 0.1), "sub 0.25"),
    (lambda d: d["shots"][2].update(angle="larg"), "unghiul"),
    (lambda d: d["shots"][-1].update(start_s=200.0), "după sfârșitul"),
    (lambda d: d.update(tempo_bpm=500), "tempo_bpm"),
    (lambda d: d["phases"][0].update(peak_s=200.0), "faza 1"),
    (lambda d: d["phases"][0].update(peak_s=70.0), "vârf"),
    (lambda d: d["phases"][1].update(strength=5), "strength"),
    (lambda d: d["crowd_peaks"].append({"t_s": -1}), "vârful 3"),
])
def test_each_mistake_is_named(change, words):
    d = copy.deepcopy(_example())
    change(d)
    errs = truth.check(d)
    assert errs and any(words in e for e in errs), errs


def test_replayed_map_rules():
    d = json.loads((ROOT / "docs" / "adevar" / "exemplu.reluate.json").read_text(encoding="utf-8"))
    bad = copy.deepcopy(d)
    bad["intervals"][1]["start_s"] = 10.0  # overlaps the first
    bad["intervals"][2]["intensity"] = 1.5
    del bad["accessed"]
    errs = truth.check(bad)
    assert len(errs) == 3, errs


def test_sheet_becomes_truth_file():
    doc = truth.from_sheet(SHEET, "proba-3min.mp4", 180.0, "Ana")
    assert truth.check(doc) == []
    assert doc["shots"][1] == {"start_s": 6.0, "angle": "closeup", "source": "cam3", "note": "solistul"}
    assert doc["shots"][2] == {"start_s": 9.5, "angle": "crowd"}
    assert doc["phases"][0] == {"start_s": 78.0, "peak_s": 92.0, "end_s": 108.0, "kind": "drop",
                                "strength": 3, "note": "publicul sare"}
    assert doc["crowd_peaks"] == [{"t_s": 92.0, "note": "urale"}]
    assert doc["tempo_bpm"] == 128.0 and doc["made_by"] == "Ana"


def test_sheet_errors_name_the_line():
    with pytest.raises(ValueError, match="rândul 2"):
        truth.from_sheet("0:00 larg\n0:05 portret\n", "v.mp4", 10.0)
    with pytest.raises(ValueError, match="timp de neînțeles"):
        truth.from_sheet("0:00 larg\nunu larg\n", "v.mp4", 10.0)
    assert truth.parse_time("1:15,5") == 75.5


def test_cli_check_and_from_sheet(tmp_path, capsys):
    sheet = tmp_path / "foaie.txt"
    sheet.write_text(SHEET, encoding="utf-8")
    out = tmp_path / "p.adevar.json"
    assert truth.main(["from-sheet", str(sheet), "--video", "p.mp4", "--duration", "180",
                       "-o", str(out)]) == 0
    assert truth.main(["check", str(out)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "grefier-truth/1"}', encoding="utf-8")
    assert truth.main(["check", str(bad)]) == 1
    assert "probleme" in capsys.readouterr().out
