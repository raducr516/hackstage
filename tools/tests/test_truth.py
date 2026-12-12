"""Block B3: the truth file validator, the sheet transcription, the examples."""
import copy
import json
from pathlib import Path

import pytest

from tools import truth
from tools import make_edited_probe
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
    """The example carries the frame-snapped cuts tools.make_edited_probe writes."""
    doc = load_truth(ROOT / "docs" / "adevar" / "exemplu.adevar.json")
    spec = json.loads((ROOT / "presets" / "proba-montata-provizorie.json").read_text(encoding="utf-8"))
    probe = make_edited_probe.truth_doc(spec, make_edited_probe.plan(spec), "x.mp4")
    assert doc["cuts"] == [s["start_s"] for s in probe["shots"][1:]]
    assert doc["duration_s"] == probe["duration_s"]
    assert [a for _, _, a in doc["spans"]] == [s["angle"] for s in probe["shots"]]
    assert doc["spans"][-1] == (probe["shots"][-1]["start_s"], probe["duration_s"], "other")


@pytest.mark.parametrize("change, words", [
    (lambda d: d.update(format="x"), "format"),
    (lambda d: d.pop("duration_s"), "duration_s"),
    (lambda d: d["shots"][0].update(start_s=1.0), "începe la 0"),
    (lambda d: d["shots"][3].update(start_s=5.0), "nu după"),
    (lambda d: d["shots"][2].update(angle="larg"), "unghiul"),
    (lambda d: d["shots"][-1].update(start_s=200.0), "după sfârșitul"),
    (lambda d: d.update(tempo_bpm=500), "tempo_bpm"),
    (lambda d: d["phases"][0].update(peak_s=200.0), "faza 1"),
    (lambda d: d["phases"][0].update(peak_s=70.0), "vârf"),
    (lambda d: d["phases"][1].update(strength=5), "strength"),
    (lambda d: d["crowd_peaks"].append({"t_s": -1}), "vârful 3"),
    (lambda d: d.update(duration_s=float("nan")), "duration_s"),
    (lambda d: d["shots"][2].update(start_s=float("inf")), "secvența 3"),
    (lambda d: d.update(tempo_bpm=float("nan")), "tempo_bpm"),
    (lambda d: d["shots"][2].update(angle=["wide"]), "unghiul"),
    (lambda d: d["shots"][2].update(angle={"a": 1}), "unghiul"),
    (lambda d: d["shots"][2].update(source=3), "`source`"),
    (lambda d: d.update(phases={"a": 1}), "`phases`"),
    (lambda d: d.update(phases=5), "`phases`"),
    (lambda d: d.update(crowd_peaks="92"), "`crowd_peaks`"),
    (lambda d: d["phases"][0].update(kind=["drop"]), "kind"),
    (lambda d: d["phases"][0].update(strength=True), "strength"),
    (lambda d: d["phases"][0].update(strength=[1]), "strength"),
    (lambda d: d["phases"].reverse(), "în ordine"),
    (lambda d: d["crowd_peaks"].reverse(), "nu după vârful"),
])
def test_each_mistake_is_named(change, words):
    d = copy.deepcopy(_example())
    change(d)
    errs = truth.check(d)
    assert errs and any(words in e for e in errs), errs


def test_short_shot_and_overlapping_phases_are_warnings():
    """CONTRACT section 9 allows any shot length and says nothing against overlaps."""
    d = copy.deepcopy(_example())
    d["shots"][3]["start_s"] = d["shots"][2]["start_s"] + 0.1
    d["phases"][1].update(start_s=100.0, peak_s=120.0)  # starts inside phase 1 (78-108)
    errs, warns = truth.review(d)
    assert errs == []
    assert any("secvența 4" in w and "sub 0.25" in w for w in warns), warns
    assert any("faza 2" in w and "suprapune" in w for w in warns), warns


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
    assert truth.parse_time("75") == 75.0 and truth.parse_time("0:59.9") == 59.9
    for bad in ("1:75", "1:60", "0:60.0", "nan", "inf", "-5", "1:2:3"):
        with pytest.raises(ValueError, match="timp de neînțeles"):
            truth.parse_time(bad)
    for strength in ("4", "0", "2.5", "-1"):
        with pytest.raises(ValueError, match="rândul 3.*tăria"):
            truth.from_sheet(f"0:00 larg\n# faze\n1:00 1:10 1:20 drop {strength} sus\n",
                             "v.mp4", 180.0)
    with pytest.raises(ValueError, match="număr de neînțeles"):
        truth.from_sheet("0:00 larg\ntempo nan\n", "v.mp4", 10.0)


def test_only_a_whole_title_line_changes_section():
    doc = truth.from_sheet("# tăieturi\n0:00 larg\n# tăieturi de verificat mai târziu\n"
                           "0:05 public\n#  Faze \n0:06 0:07 0:08 drop\n", "v.mp4", 10.0)
    assert [s["start_s"] for s in doc["shots"]] == [0.0, 5.0]
    assert doc["phases"][0]["kind"] == "drop"


def test_sheet_to_measure_shots_end_to_end(tmp_path):
    """A human's sheet, through the command line, read by measure_shots."""
    sheet = tmp_path / "foaie.txt"
    sheet.write_text(
        "# Foaia Anei, cu diacritice: țâșnește, șoaptă\n"
        "# tăieturi\n"
        "0:00 larg cam1 deschiderea, scena întreagă\n"
        "# un comentariu între rânduri\n"
        "1:15.5 mediu cam2 chitaristul\n"
        "1:15,9 apropiat solista\n"
        "2:40 altceva cartonaș\n"
        "# vârfuri\n"
        "1:20 urale în sală\n", encoding="utf-8")
    out = tmp_path / "p.adevar.json"
    assert truth.main(["from-sheet", str(sheet), "--video", "p.mp4", "--duration", "180",
                       "--made-by", "Ana Ștefănescu", "-o", str(out)]) == 0
    doc = load_truth(out)
    assert doc["cuts"] == [75.5, 75.9, 160.0]
    assert [a for _, _, a in doc["spans"]] == ["wide", "closeup", "closeup", "other"]
    assert doc["spans"][1] == (75.5, 75.9, "closeup")  # medium counts as closeup
    assert doc["made_by"] == "Ana Ștefănescu"
    assert doc["shots"][0]["note"] == "deschiderea, scena întreagă"
    assert "țâșnește" not in out.read_text(encoding="utf-8")  # comments stay out
    assert "Ștefănescu" in out.read_text(encoding="utf-8")  # written as UTF-8, not \\u escapes


def test_from_sheet_never_overwrites_with_a_bad_file(tmp_path, capsys):
    good = tmp_path / "p.adevar.json"
    good.write_text("fișierul bun de ieri\n", encoding="utf-8")
    sheet = tmp_path / "foaie.txt"
    for text, dur in [("0:05 larg\n", "180"),          # does not start at 0
                      ("0:00 larg\n3:10 public\n", "180"),  # after the end
                      ("0:00 larg\n", "nan")]:
        sheet.write_text(text, encoding="utf-8")
        assert truth.main(["from-sheet", str(sheet), "--video", "p.mp4", "--duration", dur,
                           "-o", str(good)]) == 1
        assert good.read_text(encoding="utf-8") == "fișierul bun de ieri\n"
        assert "NU a fost scris" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.tmp"))
    sheet.write_text("0:00 larg\n", encoding="utf-8")
    assert truth.main(["from-sheet", str(sheet), "--video", "p.mp4", "--duration", "180"]) == 0
    assert '"duration_s": 180.0' in capsys.readouterr().out


def test_cli_check_refuses_nan_in_json(tmp_path, capsys):
    f = tmp_path / "nan.json"
    f.write_text('{"format": "greffier-truth/1", "video": "v.mp4", "duration_s": NaN, '
                 '"shots": [{"start_s": 0, "angle": "wide"}]}', encoding="utf-8")
    assert truth.main(["check", str(f)]) == 1
    assert "NaN" in capsys.readouterr().out


def test_cli_check_and_from_sheet(tmp_path, capsys):
    sheet = tmp_path / "foaie.txt"
    sheet.write_text(SHEET, encoding="utf-8")
    out = tmp_path / "p.adevar.json"
    assert truth.main(["from-sheet", str(sheet), "--video", "p.mp4", "--duration", "180",
                       "-o", str(out)]) == 0
    assert truth.main(["check", str(out)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "greffier-truth/1"}', encoding="utf-8")
    assert truth.main(["check", str(bad)]) == 1
    assert "probleme" in capsys.readouterr().out
