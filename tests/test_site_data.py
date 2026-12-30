"""The website may only show what was really measured."""

import json

import first_run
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


def shown(name):
    return json.loads((site_data.DATA / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["benchmark", "agent", "first_run"])
def test_the_other_pages_show_the_published_files(name):
    assert shown(name) == json.loads(json.dumps(getattr(site_data, name)()))


def test_the_benchmark_page_has_every_change_and_explains_every_miss():
    page = shown("benchmark")
    score = site_data.load("bench/results/score.json")
    assert len(page["tests"]) == 60
    assert len(page["several"]) == 20
    explained = {each["name"] for each in page["tests"] + page["several"] if each["explanation"]}
    assert explained == {each["name"] for each in score["listed"]}
    right = {"break": "block", "harmless": "pass"}
    wrong = {each["name"] for each in page["tests"] if each["verdict"] != right[each["planned"]]}
    assert wrong <= explained


def test_the_luck_chart_uses_the_verdicts_of_the_tool():
    page, now = shown("how"), site_data.how()
    assert (page["cases"], page["drop"]) == (now["cases"], now["drop"])
    for runs, rows in now["tables"].items():
        assert len(page["tables"][runs]) == int(runs) + 1
        for row, again in zip(page["tables"][runs], rows, strict=True):
            assert (row["passed"], row["verdict"]) == (again["passed"], again["verdict"])
            assert row["chance"] == pytest.approx(again["chance"], abs=2e-6)
            assert row["luck"] == pytest.approx(again["luck"], abs=2e-5)
            # The bars that are marked add up to the chance that is written next to them.
            assert sum(row["luck"][: row["passed"] + 1]) == pytest.approx(row["chance"], abs=2e-4)


def test_the_sample_agents_have_the_number_of_cases_that_the_chart_assumes():
    for test in site_data.load("bench/results/final.json")["tests"].values():
        assert len(test["caveat"]["cases"]) == site_data.CASES


def test_the_playground_shows_the_published_search():
    page = shown("playground")
    assert [each["name"] for each in page] == list(site_data.PLAYED)
    for change in page:
        tested = json.loads(json.dumps(site_data.played(change["name"])))
        mixes = [{key: mix[key] for key in ("name", "edits", "passed")} for mix in change["mixes"]]
        kept = {key: value for key, value in change.items() if key != "edits"}
        assert kept | {"mixes": mixes} == tested
        answer = site_data.load("bench/results/final.json")["tests"][change["name"]]["blame"][
            "answer"
        ]
        for mix, evidence in zip(change["mixes"], answer["evidence"], strict=True):
            assert len(mix["runs"]) == evidence["counts"]["runs"]
            assert sum(run["ok"] for run in mix["runs"]) == mix["passed"]
            assert all(bool(run["problems"]) != run["ok"] for run in mix["runs"])


def test_the_playground_is_up_to_date():
    if not site_data.FINAL.exists():
        pytest.skip("The saved runs are only on the PC where the test ran")
    assert shown("playground") == json.loads(json.dumps(site_data.playground()))


def test_every_command_of_get_started_was_really_run():
    """After a change to a command, run scripts/first_run.py and scripts/site_data.py again."""
    tested = site_data.load("bench/results/first_run.json")["steps"]
    assert [step["command"] for step in tested] == first_run.commands()
    for step in tested:
        assert step["exit"] == (1 if step["command"] == first_run.BLOCKED else 0)
    printed = "\n".join(line for step in tested for line in step["output"])
    assert "Users" not in printed and "first-run" not in printed  # Folders of this PC.


def test_the_output_of_each_command_is_cut_out_right():
    text = (
        "one\r\n\n::caveat-step:: 0 10.2 12.9\n"
        "\x1b[31m 1%\r 100%\x1b[0m\n\n::caveat-step:: 1 13.0 13.1\n"
    )
    assert first_run.parse(text, ["a", "b"]) == [
        {"command": "a", "exit": 0, "seconds": 3, "output": ["one"]},
        {"command": "b", "exit": 1, "seconds": 0, "output": [" 100%"]},
    ]
    with pytest.raises(SystemExit, match="'b' never finished"):
        first_run.parse("::caveat-step:: 0 1.0 2.0", ["b"])
