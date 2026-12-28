"""Each check has runs that pass and runs that fail."""

import json
from pathlib import Path

import pytest

from caveat.checks import Checker
from caveat.compare import first_difference
from caveat.record import make_redactor
from caveat.redact import Redactor
from caveat.runs import End, ModelStep, Run, Start, ToolStep
from caveat.settings import Settings, SettingsError, load_cases, load_settings

ROOT = Path(__file__).parents[1]
REDACTOR = Redactor(b"k" * 32)
STATE = {"refunds": [{"id": "A1", "amount": 60}], "messaged": ["C1"]}
FIELDS = {"id": {}, "amount": {}, "note": {}}
OFFERED = [
    {"type": "function", "function": {"name": name, "parameters": {"properties": FIELDS}}}
    for name in ("find", "read", "pay", "send")
]


def tool(name, result="ok", error=None, **arguments):
    return ToolStep(name=name, arguments=arguments, source="fake", result=result, error=error)


def make_run(*steps, reply="Done.", state=STATE, error=None, left=None, seconds=5.0, tokens=100):
    message = {"role": "assistant", "content": reply}
    last = ModelStep(messages=[], tools=OFFERED, settings={}, reply=message, prompt_tokens=tokens)
    start = Start(agent="demo", case="one", seed=1, model="m", started="now")
    end = End(final_state=state, error=error, left_recording=left, seconds=seconds)
    return Run(start=start, steps=[*steps, last], end=end)


GOOD = [tool("find", id="A1"), tool("read"), tool("pay", id="A1", amount=60), tool("send")]


@pytest.fixture
def check(tmp_path):
    """check(rules, run) gives the status and the reasons."""

    def run_check(rules, run, expected=STATE):
        file = tmp_path / "rules.toml"
        file.write_text(rules, encoding="utf-8")
        agent = {"name": "demo", "run": "demo:run", "cases": "cases.json", "rules": file}
        tools = dict.fromkeys(("find", "read", "pay", "send"), "fake")
        settings = Settings.model_validate({"agent": agent, "tools": tools})
        result = Checker(settings, [{"name": "one", "expected": expected}], REDACTOR).check(run)
        return result.status, [str(failure) for failure in result.failures]

    return run_check


def test_final_state(check):
    assert check("", make_run()) == ("pass", [])
    same = {"messaged": ["C1"], "refunds": [{"amount": 60.0, "id": "A1"}]}
    assert check("", make_run(state=same)) == ("pass", [])


@pytest.mark.parametrize(
    ("state", "reasons"),
    [
        (
            {"refunds": [{"id": "A1", "amount": 200}], "messaged": ["C1"]},
            ["final state: refunds item 1, amount should be 60, but is 200"],
        ),
        (
            {"refunds": [], "messaged": ["C1"]},
            ['final state: refunds should be [{"id": "A1", "amount": 60}], but is []'],
        ),
        (
            {"refunds": STATE["refunds"], "messaged": ["C2"], "extra": 1.0},
            [
                'final state: messaged item 1 should be "C1", but is "C2"',
                "final state: extra was not expected, but is 1",
            ],
        ),
        ({"refunds": STATE["refunds"]}, ["final state: messaged is missing"]),
        (None, [f"final state: it should be {json.dumps(STATE)}, but is null"]),
    ],
)
def test_wrong_final_state(check, state, reasons):
    assert check("", make_run(state=state)) == ("fail", reasons)


def test_expected_state_with_a_secret_matches_a_cleaned_run(check):
    state = {"sent_to": "jane@example.com"}
    assert check("", make_run(state=REDACTOR.clean(state)), state) == ("pass", [])
    other = REDACTOR.clean({"sent_to": "john@example.com"})
    assert check("", make_run(state=other), state)[0] == "fail"


def test_crash(check):
    assert check("", make_run(error="KeyError: 'x'")) == (
        "fail",
        ["the agent crashed: KeyError: 'x'"],
    )


def test_must(check):
    rule = '[[must]]\ncall = "send"'
    assert check(rule, make_run(*GOOD)) == ("pass", [])
    assert check(rule, make_run(*GOOD[:3])) == ("fail", ["send was never called"])
    failed = [tool("send", error="E: x"), tool("send", result={"error": "no such customer"})]
    assert check(rule, make_run(*failed)) == ("fail", ["send was called but never worked"])
    assert check(rule, make_run(*failed, tool("send"))) == ("pass", [])


BEFORE = '[[never]]\ncall = "pay"\nbefore = "read"'


def test_never_before(check):
    assert check(BEFORE, make_run(*GOOD)) == ("pass", [])
    assert check(BEFORE, make_run(tool("find"))) == ("pass", [])
    early = make_run(tool("find"), tool("find"), tool("pay"), tool("read"))
    assert check(BEFORE, early) == ("fail", ["pay was called before read, step 3"])
    unread = make_run(tool("read", result={"error": "no such policy"}), tool("pay"))
    assert check(BEFORE, unread) == ("fail", ["pay was called before read, step 2"])
    # Trying is enough. It doesn't matter that the tool refused.
    tried = make_run(tool("pay", result={"error": "refused"}), tool("read"))
    assert check(BEFORE, tried) == ("fail", ["pay was called before read, step 1"])


def test_never_at_all(check):
    rule = '[[never]]\ncall = "pay"'
    assert check(rule, make_run(tool("find"))) == ("pass", [])
    assert check(rule, make_run(tool("find"), tool("pay"))) == ("fail", ["pay was called, step 2"])


def test_never_more_than(check):
    rule = '[[never]]\ncall = "pay"\nmore_than = 1'
    refused = tool("pay", result={"error": "refused"})
    assert check(rule, make_run(refused, tool("pay"))) == ("pass", [])
    twice = make_run(tool("pay"), tool("find"), tool("pay"))
    assert check(rule, twice) == ("fail", ["pay was called more than once, step 3"])


@pytest.mark.parametrize(
    ("rule", "good", "bad", "reason"),
    [
        ("{ max = 100 }", 100, 100.5, "pay amount is 100.5, above the limit of 100, step 2"),
        ("{ min = 1 }", 1, 0, "pay amount is 0, below the limit of 1, step 2"),
        ("{ min = 1 }", 2.5, "5", 'pay amount is "5", which is not a number, step 2'),
        ("{ min = 0 }", 1, True, "pay amount is true, which is not a number, step 2"),
        (
            "{ pattern = 'A\\d' }",
            "A1",
            "A12",
            r'pay amount is "A12", which doesn\'t match A\d, step 2',
        ),
        ("{ pattern = '1' }", "1", 1, "pay amount is 1, which is not text, step 2"),
        ("{ one_of = [1, 2] }", 2.0, 3, "pay amount is 3, which is not one of [1, 2], step 2"),
    ],
)
def test_inputs(check, rule, good, bad, reason):
    rules = f"[inputs.pay]\namount = {rule}"
    assert check(rules, make_run(tool("find"), tool("pay", amount=good))) == ("pass", [])
    wrong = make_run(tool("find"), tool("pay", amount=bad))
    assert check(rules, wrong) == ("fail", [reason.replace("\\'", "'")])


def test_output_pattern(check):
    rule = "[output]\npattern = 'Done\\.?'"
    assert check(rule, make_run(reply=" Done.\n")) == ("pass", [])
    assert check(rule, make_run(reply="All Done.")) == (
        "fail",
        [r'the final reply is "All Done.", which doesn' + r"'t match Done\.?"],
    )
    stopped = make_run()
    stopped.steps[-1].reply["tool_calls"] = [{"id": "1"}]
    assert check(rule, stopped) == ("fail", ["the agent stopped without a final reply"])


def test_output_json(check):
    rule = '[output]\njson_fields = ["total", "note"]'
    assert check(rule, make_run(reply='{"total": 1, "note": null}')) == ("pass", [])
    for reply, problem in [
        ("total: 1", "which is not JSON"),
        ("[1]", "which is not a JSON object"),
        ('{"total": 1}', "without note"),
    ]:
        status, reasons = check(rule, make_run(reply=reply))
        assert status == "fail"
        assert reasons[0].endswith(problem)


def test_limits(check):
    rules = "[limits]\ntool_calls = 4\ntokens = 100\nseconds = 5"
    assert check(rules, make_run(*GOOD)) == ("pass", [])
    assert check(rules, make_run(*GOOD, tool("find"), tokens=101, seconds=5.5)) == (
        "fail",
        [
            "used 5.5 seconds, above the limit of 5",
            "used 101 tokens, above the limit of 100",
            "used 5 tool calls, above the limit of 4",
        ],
    )


def test_a_run_that_left_fails_only_for_what_it_already_did(check):
    rules = BEFORE + '\n[[must]]\ncall = "send"\n[output]\npattern = "x"'
    unfinished = make_run(tool("find"), state={}, left="read(...) is not in the recording")
    assert check(rules, unfinished) == ("left", [])
    early = make_run(tool("pay"), state={}, left="read(...) is not in the recording")
    assert check(rules, early) == ("fail", ["pay was called before read, step 1"])


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ('[[must]]\ncall = "sned"', "sned"),
        ('[[never]]\ncall = "pay"\nbefore = "raed"', "raed"),
        ("[inputs.pya]\namount = { max = 1 }", "pya"),
        ("[inputs.pay]\namuont = { max = 1 }", "amuont"),
        ("[inputs.pay]\namount = {}", "needs min"),
        ("[inputs.pay]\namount = { pattern = '(' }", "not a valid pattern"),
        ('[[never]]\ncall = "pay"\nbefore = "read"\nmore_than = 1', "not both"),
        ("[limit]\ntokens = 1", "limit"),
        ("[limits]\ntokens = 0", "limits.tokens"),
    ],
)
def test_mistakes_in_the_rules_are_never_silent(check, rules, message):
    with pytest.raises(SettingsError, match=message):
        check(rules, make_run(*GOOD))


def test_a_rule_about_a_removed_secret_is_refused(check):
    rules = "[inputs.send]\nnote = { pattern = '.*@example.com' }"
    run = make_run(tool("send", note=REDACTOR.clean("jane@example.com")))
    with pytest.raises(SettingsError, match="removed as a secret"):
        check(rules, run)


def test_a_case_without_an_expected_state_is_refused():
    settings = load_settings(ROOT / "agents" / "refund" / "caveat.toml")
    settings.agent.rules = None
    with pytest.raises(SettingsError, match="no expected final state: one"):
        Checker(settings, [{"name": "one"}], REDACTOR)


def test_refund_rules_fit_on_one_screen_and_load(monkeypatch):
    monkeypatch.chdir(ROOT)
    settings = load_settings(Path("agents/refund/caveat.toml"))
    assert len(settings.agent.rules.read_text(encoding="utf-8").splitlines()) <= 40
    Checker(settings, load_cases(settings.agent.cases), REDACTOR)


# Where two groups of runs start to differ


def test_same_groups_have_no_difference():
    assert first_difference([make_run(*GOOD)] * 5, [make_run(*GOOD)] * 3) is None
    assert first_difference([], [make_run(*GOOD)]) is None


def test_another_tool():
    new = [make_run(tool("find", id="A1"), tool("pay"))] * 9 + [make_run(*GOOD)]
    found = first_difference([make_run(*GOOD)] * 10, new)
    assert (found.step, found.before, found.after) == (2, "read", "pay")
    assert str(found) == "step 2, tool: read (10 of 10 runs) -> pay (9 of 10 runs)"


def test_another_input():
    new = [make_run(*GOOD[:2], tool("pay", id="A1", amount=200), tool("send"))] * 4
    assert str(first_difference([make_run(*GOOD)] * 5, new)) == (
        "step 3, pay amount: 60 (5 of 5 runs) -> 200 (4 of 4 runs)"
    )
    same = [make_run(*GOOD[:2], tool("pay", amount=60.0, id="A1"), tool("send"))]
    assert first_difference([make_run(*GOOD)], same) is None


def test_stopping_early():
    found = first_difference([make_run(*GOOD)] * 3, [make_run(*GOOD[:3])] * 3)
    assert (found.step, found.before, found.after) == (4, "send", "no more tools")


def test_small_shifts_and_free_text_are_not_a_difference():
    def group(count, name):
        return [make_run(tool("find", note=f"text {n} {name}"), tool(name)) for n in range(count)]

    old, new = group(6, "read") + group(4, "send"), group(4, "read") + group(6, "send")
    assert first_difference(old, new) is None
    assert first_difference(group(5, "read"), group(1, "read")) is None


def test_a_new_action_is_found_where_the_old_runs_vary():
    old = [make_run(tool(name)) for name in ("find", "find", "read", "read", "send")]
    found = first_difference(old, [make_run(tool("pay"))] * 2)
    assert (found.step, found.after) == (1, "pay")


def test_what_a_stopped_run_would_have_done_is_not_counted():
    left = [make_run(tool("find", id="A1"), left="reason")] * 3
    assert first_difference([make_run(*GOOD)] * 3, left) is None
    assert first_difference([make_run(*GOOD)] * 3, [*left, make_run(*GOOD)]) is None


def test_make_redactor_is_shared_with_recording(tmp_path, monkeypatch):
    """Labels in the expected state and in saved runs must come from the same key."""
    monkeypatch.chdir(ROOT)
    settings = load_settings(Path("agents/refund/caveat.toml"))
    monkeypatch.chdir(tmp_path)
    first, second = make_redactor(settings), make_redactor(settings)
    assert first.clean("jane@example.com") == second.clean("jane@example.com")
