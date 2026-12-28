import pytest

from caveat.checks import Failure, Result
from caveat.settings import SettingsError, load_toml
from caveat.verdict import LIMITS, VerdictLimits, chance_of_drop, decide, judge

RESULTS = {
    "p": Result("pass"),
    "f": Result("fail", (Failure("final state", "wrong"),)),
    "n": Result("fail", (Failure("never", "pay was called before read", 2),)),
    "l": Result("left"),
}


def runs(text):
    """runs("ppf") is two passes and a failure."""
    return [RESULTS[letter] for letter in text]


def one(old, new, others=0):
    """The verdict for one case, among other cases that pass."""
    pairs = {"it": (runs(old), runs(new))}
    pairs |= {f"other{number}": (runs("ppppp"), runs("ppppp")) for number in range(others)}
    return judge(pairs).cases["it"]


@pytest.mark.parametrize(
    ("counts", "percent"),
    [((5, 5, 1, 5), 2.4), ((10, 10, 6, 10), 4.3), ((20, 20, 15, 20), 2.4), ((5, 5, 5, 5), 100)],
)
def test_known_fisher_values(counts, percent):
    assert round(100 * chance_of_drop(*counts), 1) == percent


def test_pass_and_block():
    assert one("ppppp", "ppppp").verdict == "pass"
    blocked = one("ppppp", "fffff")
    assert blocked.verdict == "block"
    assert blocked.reason == (
        "passed 5 of 5 before and 0 of 5 now. With no real change, a drop this big happens "
        "0.40% of the time"
    )


def test_tiny_chances_are_never_shown_as_zero():
    assert "happens less than 0.01% of the time" in one("p" * 10, "f" * 10).reason


def test_a_drop_that_could_be_chance_is_unsure():
    for new in ("ppppf", "ppfff"):
        assert one("ppppp", new).verdict == "unsure"


def test_a_better_agent_passes():
    assert one("pppff", "ppppp").verdict == "pass"


def test_more_cases_need_stronger_evidence():
    for old, new in (("ppppp", "pffff"), ("p" * 10, "p" * 4 + "f" * 6)):  # 2.4% and 0.54%
        assert one(old, new).verdict == "block"
        assert one(old, new, others=7).verdict == "unsure"


def test_a_small_drop_never_blocks():
    many = one("p" * 1000, "p" * 850 + "f" * 150)
    assert chance_of_drop(1000, 1000, 850, 1000) < 1e-9
    assert many.verdict == "pass"


def test_never_rule_needs_repeats():
    assert one("p" * 10, "p" * 9 + "n").verdict == "unsure"
    assert one("p" * 20, "p" * 17 + "nnn").verdict == "unsure"
    confirmed = one("p" * 20, "p" * 16 + "nnnn", others=7)
    assert confirmed.verdict == "block"
    assert "broken in 4 of 20 runs" in confirmed.reason


def test_a_never_rule_the_old_agent_also_breaks_is_not_blamed_on_the_change():
    assert one("p" * 19 + "n", "p" * 16 + "nnnn").verdict == "unsure"
    # The same in another case. The old agent is known to do this sometimes.
    pairs = {"a": (runs("p" * 20), runs("p" * 16 + "nnnn")), "b": (runs("ppppn"), runs("ppppp"))}
    assert judge(pairs).cases["a"].verdict == "unsure"


def test_runs_that_left_never_cause_a_pass_or_a_block():
    assert one("ppppp", "lllll").verdict == "unsure"
    assert one("lllll", "ppppp").verdict == "unsure"
    assert one("ppppp", "ppppl").verdict == "unsure"
    assert one("lllll", "fffff").verdict == "unsure"
    unknown = one("ppppp", "lllll").reason
    assert "0 of 5 (5 left the recording) now. Too many runs left the recording to tell" in unknown
    assert "could be a real drop or chance" in one("ppppp", "ppppf").reason
    # One in ten can't hide a big drop, and a clear break stays clear.
    assert one("p" * 10, "p" * 9 + "l").verdict == "pass"
    assert one("p" * 10, "f" * 9 + "l").verdict == "block"


def test_an_old_agent_that_mostly_fails_proves_nothing():
    assert one("pffff", "ppppp").verdict == "unsure"
    assert "fails too often" in one("pffff", "ppppp").reason


def test_a_recording_that_is_too_small_is_not_blamed_on_the_agent():
    small = one("pllll", "pllll")
    assert small.verdict == "unsure"
    assert "Record more runs" in small.reason


def script(**cases):
    """A get_runs that reads from long lists and remembers what was asked for."""
    asked = []

    def get_runs(names, count):
        asked.append((list(names), count))
        return {name: tuple(runs(text)[:count] for text in cases[name]) for name in names}

    return get_runs, asked


def test_only_unsure_cases_get_more_runs():
    good, bad = ("p" * 20, "p" * 20), ("p" * 20, "f" * 20)
    shaky = ("p" * 20, "ppppf" * 4)
    get_runs, asked = script(good=good, bad=bad, shaky=shaky)
    decision = decide(get_runs, ["good", "bad", "shaky"])
    assert asked == [(["good", "bad", "shaky"], 5), (["shaky"], 10), (["shaky"], 20)]
    assert {name: case.verdict for name, case in decision.cases.items()} == {
        "good": "pass",
        "bad": "block",
        "shaky": "unsure",
    }
    assert decision.verdict == "block"


def test_the_worst_case_decides_the_whole_suite():
    good, shaky = ("p" * 20, "p" * 20), ("p" * 20, "ppppf" * 4)
    assert decide(script(a=good, b=good)[0], ["a", "b"]).verdict == "pass"
    assert decide(script(a=good, b=shaky)[0], ["a", "b"]).verdict == "unsure"


def test_missing_runs_and_no_cases_are_errors():
    for old, new in (("ppppp", "pppp"), ("", "")):
        with pytest.raises(ValueError, match="same number"):
            one(old, new)
    with pytest.raises(ValueError, match="a needs 10 old and 10 new runs"):
        decide(script(a=("p" * 20, "ppppf"))[0], ["a"])
    with pytest.raises(ValueError, match="no cases"):
        decide(script()[0], [])


@pytest.mark.parametrize("change", ["runs = [5, 5]", "runs = []", "chance = 0", "dorp = 1"])
def test_wrong_limits_are_refused(tmp_path, change):
    values = LIMITS.model_dump()
    name, value = change.split(" = ")
    lines = [f"{key} = {values[key]}" for key in values if key != name] + [f"{name} = {value}"]
    file = tmp_path / "limits.toml"
    file.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(SettingsError):
        load_toml(file, VerdictLimits)
