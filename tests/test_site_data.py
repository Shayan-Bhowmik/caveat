"""The Product page may only show what was really measured."""

import json

import pytest
import site_data

FOUND = json.loads(site_data.RESULT.read_text(encoding="utf-8"))


def test_the_site_shows_the_published_result():
    published = json.loads(json.dumps(site_data.published()))
    chance = published["chance"]
    assert {name: FOUND[name] for name in published} == {
        **published,
        "chance": pytest.approx(chance),  # The last digit can differ between computers.
    }
    assert FOUND.keys() == published.keys() | {"edits", "runs"}


def test_the_runs_fit_the_result():
    """Also checked where the saved runs are missing, such as on GitHub."""
    step = FOUND["difference"]["step"] - 1
    for side, tool in (("old", FOUND["difference"]["before"]), ("new", "issue_refund")):
        assert len(FOUND["runs"][side]) == FOUND[side]["runs"]
        assert {run["steps"][step]["tool"] for run in FOUND["runs"][side]} == {tool}
    assert FOUND["difference"]["after"] == "issue_refund"


def test_the_edits_are_the_tested_ones():
    tested = site_data.load("bench/results/final.json")["tests"][site_data.CHANGE]
    edits = tested["blame"]["answer"]["edits"]
    assert len(FOUND["edits"]) == len(edits)
    for shown, edit in zip(FOUND["edits"], edits, strict=True):
        for part in ("before", "after"):
            assert edit[part].strip('"') in shown[part]
        assert (shown["line"], edit["file"].endswith(shown["file"])) == (edit["line"], True)


def test_the_file_is_up_to_date():
    if not site_data.RUNS.exists():
        pytest.skip("The saved runs are only on the PC where the test ran")
    case = FOUND["case"]
    assert FOUND["runs"] == site_data.saved_runs(case, FOUND["new"]["runs"])
    assert FOUND["edits"] == site_data.edits()
