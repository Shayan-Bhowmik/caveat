"""Tests the settings and planned changes of the sample agents, without a model."""

import json

import check_agent
import pytest

from caveat.checks import Checker
from caveat.edits import split
from caveat.record import load_agent
from caveat.redact import Redactor
from caveat.settings import load_cases
from caveat.versions import open_version

CHANGES = json.loads(check_agent.CHANGES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("agent", ["refund", *CHANGES])
def test_settings_rules_and_cases_fit_together(agent, monkeypatch):
    monkeypatch.chdir(check_agent.ROOT)
    settings = open_version(check_agent.ROOT, check_agent.config_of(agent)).settings
    cases = load_cases(settings.agent.cases)
    assert len(cases) >= 5
    redactor = Redactor(b"x" * 32)
    Checker(settings, cases, redactor)  # Fails for a rule about an unknown tool.
    assert redactor.clean(cases) == cases  # Nothing in them looks like a secret.
    assert callable(load_agent(settings))


@pytest.mark.parametrize("agent", CHANGES)
def test_the_changes_fit_the_agent(agent, tmp_path):
    config = check_agent.config_of(agent)
    old = open_version(check_agent.ROOT, config)
    for kind, edits in CHANGES[agent].items():
        new = old.copy_to(tmp_path / kind)
        file = new.folder / config.with_name("prompt.txt")
        text = check_agent.apply(edits, file.read_text(encoding="utf-8"))
        file.write_text(text, encoding="utf-8", newline="\n")
        found = split(old, open_version(new.folder, config)).edits
        assert len(found) == (1 if kind == "harmless" else 6)
        # Blame names whole lines, so the check compares whole lines too.
        assert edits[0][1] in {edit.after for edit in found} or kind == "harmless"


def test_a_case_below_nine_of_ten_is_not_good(capsys):
    case = {"final_state": 10, "all_checks": 8, "failures": {}, "seconds": 1}
    assert not check_agent.show({"runs": 10, "cases": {"one": case}})
    assert "below 90%" in capsys.readouterr().out
    assert check_agent.show({"runs": 10, "cases": {"one": case | {"all_checks": 9}}})
