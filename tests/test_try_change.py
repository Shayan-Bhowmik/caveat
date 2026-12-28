"""Tests the side-by-side comparison without a model."""

import json

import pytest
import run_agent
import try_change

from caveat.model import text_reply, tool_reply

PROMPT = try_change.PROMPT.read_text(encoding="utf-8")
CHANGES = json.loads(try_change.CHANGES.read_text(encoding="utf-8"))


def runs(*groups):
    """runs((7, "a", "b")) gives seven runs that do a and then b."""
    return [
        {"passed": True, "seconds": 6.0, "actions": actions}
        for count, *actions in groups
        for _ in range(count)
    ]


@pytest.mark.parametrize("change", CHANGES, ids=lambda change: change["name"])
def test_each_change_edits_exactly_one_line(change):
    changed = try_change.apply_change(PROMPT, change).splitlines()
    assert sum(a != b for a, b in zip(PROMPT.splitlines(), changed, strict=True)) == 1


def test_a_change_that_no_longer_fits_is_refused():
    with pytest.raises(ValueError, match="exactly once"):
        try_change.apply_change("another prompt", CHANGES[0])


def test_first_difference_names_the_step():
    old = runs((9, "find", "read", "refund"), (1, "find", "refund"))
    new = runs((8, "find", "refund"), (2, "find", "read", "refund"))
    assert try_change.first_difference(old, new) == "step 2: read (9 of 10) -> refund (8 of 10)"


def test_small_variations_are_not_a_difference():
    old = runs((6, "find", "read"), (4, "find", "date"))
    new = runs((4, "find", "read"), (6, "find", "date"))
    assert try_change.first_difference(old, old) == "none"
    assert try_change.first_difference(runs((10, "find")), runs((5, "find"), (5, "read"))) == "none"
    assert try_change.first_difference(old, new).startswith("step 2")


def test_the_same_amount_written_differently_is_the_same_action():
    old = runs((10, "refund(120, A1)"))
    new = runs((5, "refund(120, A1)"), (5, "refund(120.0, A1)"))
    assert try_change.first_difference(old, new) == "none"
    assert "120.5" in try_change.first_difference(old, runs((10, "refund(120.5, A1)")))


def test_stopping_early_is_a_difference():
    old, new = runs((10, "find", "send")), runs((10, "find"))
    expected = "step 2: send (10 of 10) -> (already ended) (10 of 10)"
    assert try_change.first_difference(old, new) == expected


def test_table_counts_passes():
    failed = [{**run, "passed": False} for run in runs((4, "find"))]
    lines = try_change.table({"a": runs((10, "find"))}, {"a": runs((6, "find")) + failed})
    assert lines.splitlines()[-1].split() == "all cases 10 of 10 6 of 10".split()


def test_fingerprint_follows_the_prompt_and_the_model():
    marks = {try_change.fingerprint(p, m) for p in ("a", "b") for m in ("x", "y")}
    assert len(marks) == 4
    assert try_change.fingerprint("a", "x") in marks


def test_time_estimate():
    saved = [{"wall_seconds": 20.0, "cases": {"a": runs((10, "find"))}}]
    estimate = try_change.time_estimate(saved)
    assert estimate["seconds_per_run_three_at_once"] == 2.0
    assert estimate["benchmark"]["labels only"] == {"runs": 16500, "hours": 9.2}


def test_actions_leave_out_wording_and_argument_order():
    first = tool_reply("issue_refund", order_id="A1", amount=5).message
    second = tool_reply("issue_refund", amount=5, order_id="A1").message
    message = tool_reply("send_message", customer_id="C1", text="Hi").message
    broken = {"role": "assistant", "tool_calls": [{"function": {"name": "x", "arguments": "{"}}]}
    done = text_reply("Done").message
    assert run_agent.actions([first, done]) == run_agent.actions([second, done])
    assert run_agent.actions([message, done]) == ["send_message(C1)", "finish"]
    assert run_agent.actions([broken, {"role": "tool"}]) == ["x({)"]
