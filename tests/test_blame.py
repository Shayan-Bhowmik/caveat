"""caveat blame, with real processes and a made-up model server."""

import json

import pytest
from test_suite import caveat, edit, forget, project  # noqa: F401

from caveat import blame as blaming
from caveat.replay import latest_recording

PROMPT = "Read, then pay.\nBe kind.\nBe quick.\nSay hello.\nSay goodbye.\nStop.\n"
LINES = ["Read, then pay.", "Be kind.", "Be quick.", "Say hello.", "Say goodbye.", "Stop."]


@pytest.fixture
def shop(project):  # noqa: F811
    (project / "demo" / "prompt.txt").write_text(PROMPT, encoding="utf-8")
    forget()
    assert caveat("record", "--runs", "5").exit_code == 0
    return project


def change(shop, **endings):
    """Adds these words to the lines line1 to line6, and `now` to every other line."""
    lines = [f"{line} {endings.get(f'line{n}', 'now')}" for n, line in enumerate(LINES, 1)]
    (shop / "demo" / "prompt.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def answer():
    (file,) = latest_recording("demo").glob("test_*/blame.json")
    return json.loads(file.read_text(encoding="utf-8"))


def contents(folder):
    return {file: file.read_bytes() for file in folder.glob("*.*")}


def test_it_names_the_line_and_uses_runs_again(shop):
    change(shop, line5="double")
    before = contents(shop / "demo")
    result = caveat("blame")
    assert result.exit_code == 0, result.output
    assert "CAUSE: this edit broke the agent" in result.output
    assert "demo/prompt.txt, line 5 (edit 5)" in result.output
    assert "  - Say goodbye.\n  + Say goodbye. double" in result.output
    assert "only edit 5: 0 of 5" in result.output
    assert "all edits except edit 5: 5 of 5" in result.output
    assert contents(shop / "demo") == before
    assert not list((shop / ".caveat").glob("tmp*"))
    first = answer()
    assert first["guilty"] == [5] and 0 < first["runs"] <= 60

    again = caveat("blame", "--budget", "1")
    assert again.exit_code == 0, again.output
    assert answer() == first | {"runs": 0, "budget": 1}


def test_a_pair_and_a_budget_that_runs_out(shop):
    change(shop, line2="much", line6="more")
    small = caveat("blame", "--budget", "12")
    assert small.exit_code == 2, small.output
    assert "COULDN'T TELL" in small.output and "budget" in small.output
    assert answer()["guilty"] == [] and answer()["runs"] <= 12
    result = caveat("blame")
    assert result.exit_code == 0, result.output
    assert "broke the agent together" in result.output
    assert answer()["guilty"] == [2, 6]


def test_edits_that_need_each_other_are_one(shop):
    tools = (shop / "demo" / "tools.py").read_text(encoding="utf-8")
    (shop / "demo" / "tools.py").write_text(tools + "\n\nWORD = ' double'\n", encoding="utf-8")
    agent = shop / "demo" / "agent.py"
    edit(agent, "import Bank, TOOLS", "import Bank, TOOLS, WORD")
    edit(agent, 'encoding="utf-8")', 'encoding="utf-8") + WORD')
    edit(shop / "demo" / "prompt.txt", "Be kind.", "Be kind now.")
    edit(shop / "demo" / "cases.json", '"ask"', ' "ask"')  # Judges the agent, so never blamed.
    result = caveat("blame")
    assert result.exit_code == 0, result.output
    assert "Its edits can't run without each other" in result.output
    places = [each["place"] for each in answer()["edits"]]
    assert not any("cases" in place for place in places)
    assert {places[number - 1].split(",")[0] for number in answer()["guilty"]} == {
        "demo/agent.py",
        "demo/tools.py",
    }


def test_a_mix_that_only_crashes_while_running_is_not_blamed(shop):
    """Line 3 of the new prompt is needed by the new code, which only notices when it runs."""
    edit(
        shop / "demo" / "agent.py",
        "    talk = [",
        "    assert 'quickly' in prompt\n    talk = [",
    )
    change(shop, line3="quickly", line5="double")
    result = caveat("blame")
    found = answer()
    assert "crashes while running: AssertionError" in result.output, result.output
    assert [found["edits"][n - 1]["place"] for n in found["guilty"]] == ["demo/prompt.txt, line 5"]


def test_a_mix_that_caveat_refuses_to_run_is_not_blamed(shop):
    """The new tool is in the code, but this mix doesn't have it in caveat.toml."""
    edit(shop / "demo" / "tools.py", 'tool("read"), ', 'tool("read"), tool("look"), ')
    edit(shop / "caveat.toml", 'read = "reads"', 'read = "reads"\nlook = "reads"')
    change(shop, line5="double")
    result = caveat("blame")
    found = answer()
    assert any("look" in each["text"] for each in found["evidence"]), result.output
    assert [found["edits"][n - 1]["place"] for n in found["guilty"]] == ["demo/prompt.txt, line 5"]


def test_blame_needs_a_block(shop):
    result = caveat("blame")
    assert result.exit_code == 0
    assert "The verdict is PASS. Blame needs a BLOCK" in result.output


def test_other_blocked_cases_are_checked_without_the_cause(shop):
    cases = [{"name": name, "ask": "hi", "expected": {"paid": [50]}} for name in ("one", "two")]
    (shop / "demo" / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    forget()
    assert caveat("record", "--runs", "5").exit_code == 0
    change(shop, line1="double")
    result = caveat("blame")
    assert result.exit_code == 0, result.output
    assert answer()["case"] == "one" and answer()["other_cases"] == {"two": "pass"}
    assert "two, without the cause: work again" in result.output


def test_joining_edits_that_need_others():
    needs = {frozenset("ab"), frozenset("cde")}

    def dependent(some):
        return any(0 < len(group & set(some)) < len(group) for group in needs)

    assert blaming._join(list("abcdef"), dependent) == [["a", "b"], ["c", "d", "e"], ["f"]]
