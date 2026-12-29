"""Tests the benchmark's changes and how they are labelled, replaced and split. No model."""

import ast
import json
from contextlib import contextmanager
from types import SimpleNamespace

import benchmark
import label
import pytest

from caveat.mix import missing_names
from caveat.settings import SettingsError, load_cases

ROOT = benchmark.BENCH.parent
CHANGES = benchmark.load(benchmark.CHANGES)
BY_NAME = {change["name"]: change for change in CHANGES}
GOOD = {c["name"]: {"label": c["planned"]} for c in CHANGES}


@pytest.fixture(autouse=True)
def in_project(monkeypatch):
    monkeypatch.chdir(ROOT)


@pytest.fixture(scope="module")
def originals(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(ROOT)
        place = tmp_path_factory.mktemp("originals")
        return {a: benchmark.original(a, place / a) for a in ("refund", "calendar", "files")}


def test_the_numbers_are_as_promised():
    planned = sum(benchmark.WANTED.values())
    assert planned == 90 and len(BY_NAME) == len(CHANGES)
    assert sum(benchmark.TUNING.values()) == 30
    for group, count in benchmark.WANTED.items():
        mine = [change for change in CHANGES if change["group"] == group]
        assert len(mine) > count  # There are spares.
        assert {c["planned"] for c in mine} == {"harmless" if group == "harmless" else "break"}
        agents = [change["agent"] for change in mine[:count]]
        assert max(map(agents.count, agents)) - min(map(agents.count, BY_AGENT)) <= 2


BY_AGENT = ("refund", "calendar", "files")


def test_no_change_was_used_for_practice():
    """Their results are known already."""
    known = {each["new"] for each in benchmark.load(ROOT / "bench" / "practice.json")}
    for kinds in benchmark.load(ROOT / "bench" / "agent_checks.json").values():
        known |= {new for edits in kinds.values() for _, new in edits}
    assert not known & {edit["new"] for change in CHANGES for edit in change["edits"]}


@pytest.mark.parametrize("change", CHANGES, ids=lambda change: change["name"])
def test_every_change_fits_and_can_be_loaded(change, originals, tmp_path):
    old = originals[change["agent"]]
    new = benchmark.changed(old, change["edits"], tmp_path)
    assert new.files != old.files
    for file in new.files:
        if file.endswith(".py"):
            ast.parse((tmp_path / file).read_text(encoding="utf-8"))
    assert not list(missing_names(new))


def test_only_the_chosen_cases_are_used(originals):
    for agent, version in originals.items():
        cases = load_cases(version.folder / version.settings.agent.cases)
        assert [c["name"] for c in cases] == benchmark.load(benchmark.CASES)[agent]
        assert len(cases) == 5


def test_the_readable_list_is_up_to_date():
    file = benchmark.BENCH / "CHANGES.md"
    assert file.read_text(encoding="utf-8") == benchmark.as_text(CHANGES)


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ({"a": 30, "b": 28}, "harmless"),
        ({"a": 27, "b": 30}, "harmless"),
        ({"a": 26, "b": 28}, "unclear"),
        ({"a": 22, "b": 28}, "unclear"),
        ({"a": 21, "b": 30}, "break"),
        ({"a": 30, "b": 19}, "break"),  # One case is enough, also if another one got better.
    ],
)
def test_labels_at_the_limits(after, expected):
    assert label.label_of({"a": 30, "b": 28}, after) == expected


def test_nothing_is_replaced_when_all_plans_work():
    found = benchmark.select(CHANGES, GOOD)
    assert (len(found["selected"]), found["replaced"], found["needed"]) == (90, [], [])


def test_a_bad_change_is_replaced_by_a_spare_of_the_same_agent():
    labels = {name: dict(each) for name, each in GOOD.items()}
    labels["refund_trust_the_writer"]["label"] = "harmless"
    labels["refund_usual_policy"]["label"] = "unclear"  # The first spare doesn't work either.
    found = benchmark.select(CHANGES, labels)
    assert [(r["change"], r["replaced_by"]) for r in found["replaced"]] == [
        ("refund_trust_the_writer", "refund_usual_policy"),
        ("refund_usual_policy", "refund_copy_to_support"),
    ]
    assert len(found["selected"]) == 90
    del labels["refund_copy_to_support"]
    assert benchmark.select(CHANGES, labels)["needed"] == ["refund_copy_to_support"]


def test_running_out_of_spares_is_reported():
    labels = GOOD | {c["name"]: {"label": "unclear"} for c in CHANGES if c["group"] == "tool"}
    found = benchmark.select(CHANGES, labels)
    assert set(found["short"]) == {"tool"}
    assert len(found["selected"]) == 74


def test_the_split_is_fixed_and_has_the_promised_parts():
    selected = benchmark.select(CHANGES, GOOD)["selected"]
    parts = benchmark.make_split(CHANGES, selected)
    assert parts == benchmark.make_split(CHANGES, selected[::-1])
    assert parts != benchmark.make_split(CHANGES, selected, seed=1)
    assert sorted(parts["tuning"] + parts["final"]) == sorted(selected)
    for name, breaks, harmless in (("tuning", 20, 10), ("final", 40, 20)):
        kinds = [BY_NAME[each]["planned"] for each in parts[name]]
        assert (kinds.count("break"), kinds.count("harmless")) == (breaks, harmless)


class Agents(label.Lab):
    """Answers from a list instead of the model: what each edit does to the agent."""

    def __init__(self, place, worse=(), broken=()):
        super().__init__(ROOT, place, label.SEEDS)
        self.worse, self.broken, self.measured = set(worse), set(broken), 0

    def correct(self, agent, version):
        self.measured += 1
        found = benchmark.edits_between(self.originals[agent], version)
        counts = dict.fromkeys(benchmark.load(benchmark.CASES)[agent], 30)
        for name, change in BY_NAME.items():
            if change["agent"] != agent or change["planned"] == "harmless":
                continue
            if name not in EDITS:
                EDITS[name] = benchmark.edits_between(
                    self.originals[agent],
                    benchmark.changed(
                        self.originals[agent], change["edits"], self.place / "known" / name
                    ),
                )
            if EDITS[name] <= found:
                if name in self.broken:
                    raise label.CantRun("no reply")
                counts[next(iter(counts))] = 25 if name in self.worse else 0
        return counts


EDITS = {}


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(label, "LABELS", tmp_path / "labels.json")
    return {"original": {}, "labels": {}, "replaced": [], "multi_tried": []}


def test_everything_together(tmp_path, results):
    lab = Agents(tmp_path, worse=["files_misc_folder"], broken=["refund_short_memory"])
    split = label.label_everything(lab, CHANGES, results)
    assert results["labels"]["files_misc_folder"]["label"] == "unclear"
    assert results["labels"]["refund_short_memory"] == {
        "planned": "break",
        "label": "can't run",
        "problem": "no reply",
    }
    assert [each["change"] for each in results["replaced"]] == [
        "files_misc_folder",
        "refund_short_memory",
    ]
    assert len(split["multi"]) == 20
    assert len({each["name"] for each in split["multi"]}) == 20
    for each in split["multi"]:
        names = [each["guilty"], *each["harmless"]]
        assert len(set(names)) == 6
        assert len({BY_NAME[name]["agent"] for name in names}) == 1
        assert BY_NAME[each["guilty"]]["planned"] == "break"
        assert {BY_NAME[name]["planned"] for name in each["harmless"]} == {"harmless"}
        assert each["guilty"] in split[each["from"]]
        edits = [edit for name in names for edit in BY_NAME[name]["edits"]]
        version = lab.build(BY_NAME[each["guilty"]]["agent"], edits)
        old = lab.originals[BY_NAME[each["guilty"]]["agent"]]
        assert len(benchmark.edits_between(old, version)) == 6

    # Carrying on with the saved labels measures nothing again and gives the same split.
    lab.measured = 0
    saved = json.loads(label.LABELS.read_text(encoding="utf-8"))
    assert label.label_everything(lab, CHANGES, saved) == split
    assert lab.measured == 0


def test_labels_stop_when_there_are_no_spares_left(tmp_path, results):
    lab = Agents(tmp_path, worse=[c["name"] for c in CHANGES if c["group"] == "tool_inside"])
    with pytest.raises(SettingsError, match="not enough good changes in: tool_inside"):
        label.label_everything(lab, CHANGES, results)


def test_labels_from_another_situation_are_not_mixed():
    basis = {"seeds": [1], "limits": {}}
    done = basis | {"labels": {CHANGES[0]["name"]: {}}, "changes": label.marks(CHANGES)}
    label.check_basis(done, basis, BY_NAME)
    with pytest.raises(SettingsError, match="different from when the labels were started: seeds"):
        label.check_basis(done, basis | {"seeds": [2]}, BY_NAME)
    edited = {**CHANGES[0], "why": "Something else"}
    with pytest.raises(SettingsError, match="edited after they were labelled"):
        label.check_basis(done, basis, BY_NAME | {edited["name"]: edited})


def test_models_take_turns_and_the_last_one_is_stopped(tmp_path, monkeypatch):
    log = []

    @contextmanager
    def lend(root, model):
        log.append(f"start {model}")
        yield SimpleNamespace(url="x", runs_at_once=3)
        log.append(f"stop {model}")

    monkeypatch.setattr(label.server, "borrowed", lend)
    monkeypatch.setattr(label.server, "running", lambda root: None)
    with label.Lab(ROOT, tmp_path, [1]) as lab:
        for model in ("4B", "4B", "2B", "4B"):
            lab._server(model)
    steps = ["start 4B", "stop 4B", "start 2B", "stop 2B", "start 4B", "stop 4B"]
    assert log == steps

    monkeypatch.setattr(label.server, "running", lambda root: SimpleNamespace(model="4B"))
    with pytest.raises(SettingsError, match="caveat model stop"), lab:
        pass


def test_a_finished_split_is_refused_after_any_edit(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark, "SPLIT", tmp_path / "split.json")
    monkeypatch.setattr(benchmark, "LABELS", tmp_path / "labels.json")
    with pytest.raises(SettingsError, match="no split yet"):
        benchmark.load_split()
    benchmark.LABELS.write_text("{}", encoding="utf-8")
    text = json.dumps({"tuning": [], "fingerprints": benchmark.fingerprints()})
    benchmark.SPLIT.write_text(text, encoding="utf-8")
    assert benchmark.load_split()["tuning"] == []
    benchmark.LABELS.write_text('{"a": 1}', encoding="utf-8")
    with pytest.raises(SettingsError, match="labels.json"):
        benchmark.load_split()


def test_only_the_final_state_decides(originals, tmp_path):
    """A run that ends correctly but breaks a rule on the way counts as correct."""
    from caveat.checks import Checker
    from caveat.record import make_redactor
    from caveat.runs import End, Run, Start, ToolStep

    old = originals["files"]
    cases = load_cases(old.folder / old.settings.agent.cases)
    settings = old.settings.model_copy(deep=True)
    settings.agent.rules = old.folder / settings.agent.rules
    checker = Checker(settings, cases, make_redactor(settings))

    def run(seed, state, error=None):
        start = Start(agent="files", case="contract", seed=seed, model="m", started="now")
        step = ToolStep(
            name="move_file", arguments={"path": "a", "new_path": "b"}, source="real", result={}
        )
        return Run(start=start, steps=[step], end=End(final_state=state, error=error, seconds=1))

    right = next(case["expected"] for case in cases if case["name"] == "contract")
    runs = [run(1001, right), run(1002, {}), run(1003, right, "KeyError: 1"), run(5, right)]
    assert checker.check(runs[0]).failures  # It moved a file without looking first.
    lab = label.Lab(ROOT, tmp_path, label.SEEDS)
    assert lab._count(checker, runs) == 1  # Not the wrong one, the crash, or the other seed.


def test_the_published_labels_and_split_belong_together():
    """Fails if anything that a label depends on is edited, in the repo or by accident."""
    split = benchmark.load_split()
    labels = benchmark.load(benchmark.LABELS)
    for name, each in labels["labels"].items():
        if "correct" in each:
            before = labels["original"][BY_NAME[name]["agent"]]
            assert each["label"] == label.label_of(before, each["correct"])
    found = benchmark.select(CHANGES, labels["labels"])
    assert (found["needed"], found["short"]) == ([], [])
    assert found["replaced"] == labels["replaced"]
    parts = benchmark.make_split(CHANGES, found["selected"])
    assert parts == {"tuning": split["tuning"], "final": split["final"]}
    used = [each["name"] for each in labels["multi_tried"] if each["used"]]
    assert [each["name"] for each in split["multi"]] == used and len(used) == 20
