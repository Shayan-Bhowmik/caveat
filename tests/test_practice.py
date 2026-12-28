import json
import runpy
import shutil
import sys
from collections import Counter
from dataclasses import asdict

import blame_check
import practice
import pytest

from caveat import starter
from caveat.edits import split
from caveat.versions import open_version


def test_labels_and_tests_never_share_a_seed():
    assert not set(practice.LABEL_SEEDS) & set(range(1, practice.LIMITS.runs[-1] + 1))


def test_labels_use_only_cases_the_original_got_right():
    before = {"a": 10, "b": 9, "weak": 6}
    assert practice.label(before, {"a": 10, "b": 9, "weak": 0}) == "harmless"
    assert practice.label(before, {"a": 5, "b": 10, "weak": 6}) == "break"
    assert practice.label(before, {"a": 8, "b": 10, "weak": 6}) == "unclear"


def test_the_first_ten_breaks_and_five_harmless_are_chosen():
    changes = [{"name": f"{kind}{n}"} for n in range(12) for kind in ("break", "harmless")]
    labels = {c["name"]: {"label": c["name"].rstrip("0123456789")} for c in changes}
    labels["break0"]["label"] = "unclear"
    chosen = practice.choose(changes, labels)
    assert chosen[0] == "break1"
    assert Counter(labels[name]["label"] for name in chosen) == practice.WANTED


def test_unsure_is_never_counted_as_right():
    assert practice.outcome("break", "unsure") == practice.outcome("harmless", "unsure") == "unsure"
    assert practice.outcome("break", "pass") == "MISSED"
    assert practice.outcome("harmless", "block") == "FALSE ALARM"


def test_every_change_fits_the_agent():
    changes = json.loads(practice.CHANGES.read_text(encoding="utf-8"))
    assert len({change["name"] for change in changes}) == len(changes)
    for change in changes:
        file = practice.ROOT / practice.CONFIG.with_name(change["file"])
        assert file.read_text(encoding="utf-8").count(change["old"]) == 1, change["name"]
        assert change["old"] != change["new"]
    planned = Counter(change["planned"] for change in changes)
    assert all(planned[kind] >= count for kind, count in practice.WANTED.items())


def test_the_blame_check_changes_six_lines_with_one_guilty(tmp_path):
    changes = {c["name"]: c for c in json.loads(practice.CHANGES.read_text(encoding="utf-8"))}
    original = open_version(practice.ROOT, practice.CONFIG)
    for name in blame_check.GUILTY:
        parts = blame_check.six_lines(name, changes)
        new = blame_check.make_version(original, parts, tmp_path / name)
        edits = split(original, new).edits
        assert len(edits) == 6
        for number, edit in enumerate(edits, 1):
            answer = {"edits": [asdict(e) for e in edits], "guilty": [number]}
            assert blame_check.is_right(answer, parts[0]) == (
                edit.before == parts[0]["old"].strip()
            )


def test_the_whole_script_and_carrying_on(tmp_path, monkeypatch, borrowed, capsys):
    """Started like `python scripts/practice.py`, from inside the project it tests.

    The made-up model never uses a refund tool, so the case fails and nothing is proven.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CAVEAT", str(tmp_path))
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p not in ("", str(practice.ROOT))])
    for name in [name for name in sys.modules if name.split(".")[0] == "agents"]:
        monkeypatch.delitem(sys.modules, name)
    starter.create(tmp_path)
    (tmp_path / "caveat.toml").rename(tmp_path / practice.CONFIG)
    cases = tmp_path / practice.CONFIG.with_name("cases.json")
    first = json.loads(cases.read_text(encoding="utf-8"))[:1]
    cases.write_text(json.dumps(first), encoding="utf-8")
    script, saved_file = tmp_path / "scripts" / "practice.py", tmp_path / "bench" / "results"
    script.parent.mkdir()
    saved_file.mkdir(parents=True)
    shutil.copy(practice.__file__, script)
    shutil.copy(practice.CHANGES, tmp_path / "bench")
    monkeypatch.setattr(sys, "argv", ["practice.py", "--only", "restocking_fee", "polite_message"])

    def start():
        with pytest.raises(SystemExit) as ended:
            runpy.run_path(str(script), run_name="__main__")
        output = capsys.readouterr()
        assert ended.value.code == 0, output.out + output.err
        return output.out

    start()
    saved = json.loads((saved_file / "practice.json").read_text(encoding="utf-8"))
    assert saved["original"].keys() == saved["labels"]["restocking_fee"]["correct"].keys()
    assert {test["verdict"] for test in saved["tests"].values()} == {"unsure"}

    output = start()  # Everything is saved, so nothing runs again.
    assert "Labelling" not in output and "Testing" not in output
    assert "harmless: 0 of 2 right" in output
