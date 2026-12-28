"""Finds out what each benchmark change really does, before Caveat sees it.

    python bench/label.py                  everything. Takes a night or two
    python bench/label.py --resume         carries on after an interruption
    python bench/label.py --try NAME ...   3 runs per case with other seeds. Nothing is saved
    python bench/label.py --show           writes CHANGES.md, to read all changes

1. The three original agents and every planned change run live, 30 times per case. Only the final
   state counts, and Caveat's verdicts are never used:
   - break: at least one case is right at least 9 runs less often than with the original
   - harmless: no case is right more than 3 runs less often
   - unclear: anything else
2. A change that doesn't do what was planned is replaced by the next spare, and this is logged.
3. The changes are split into tuning and final ones with a fixed seed.
4. Twenty changes with six edits are put together: one break and five harmless ones. All six must
   break the agent, and without the guilty edit it must work.
"""

import argparse
import hashlib
import json
import random
import shutil
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import benchmark
from benchmark import CHANGES, LABELS, MULTI, SPLIT, Change

from caveat import server
from caveat.checks import Checker
from caveat.cli import PROBLEMS
from caveat.doctor import project_root
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.runs import Run, move
from caveat.settings import SettingsError, load_cases
from caveat.suite import model_identity
from caveat.versions import Version
from caveat.worker import run_version

RUNS = Path("runs") / "bench"
SPEED = benchmark.BENCH / "results" / "label_speed.json"
SEEDS = list(range(1001, 1031))  # Tests use seeds from 1, so no run is used for both.
TRY_SEEDS = [901, 902, 903]
BREAK, HARMLESS = 9, 3  # Runs of 30, so 30 and 10 points.
SIZE = 5  # Harmless edits in a change with several edits.


def label_of(before: dict[str, int], after: dict[str, int]) -> str:
    worst = max(before[case] - after[case] for case in before)
    return "break" if worst >= BREAK else "harmless" if worst <= HARMLESS else "unclear"


def save(file: Path, content: Any) -> None:
    text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
    part = file.with_suffix(".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    move(part, file)


class Lab:
    """Runs agents live and counts how often each case ends correctly."""

    def __init__(self, root: Path, place: Path, seeds: list[int]):
        self.root, self.place, self.seeds = root, place, seeds
        self.originals = {
            agent: self._fresh(place / agent / "original", self._original(agent))
            for agent in benchmark.load(benchmark.CASES)
        }
        self.speed: dict[str, dict[str, float]] = {}
        self._model, self._lent, self._state = None, None, None

    def __enter__(self) -> "Lab":
        if state := server.running(self.root):
            raise SettingsError(
                f"A server with {state.model} is running, and labelling needs to switch between "
                "models. Run 'caveat model stop' first"
            )
        return self

    def __exit__(self, *problem: Any) -> None:
        if self._lent:
            lent, self._lent, self._model = self._lent, None, None
            lent.__exit__(None, None, None)

    def _server(self, model: str) -> server.Running:
        """Stays on between changes with the same model. Only one model fits on the card."""
        if self._model != model:
            self.__exit__()
            lent = server.borrowed(self.root, model)
            self._state = lent.__enter__()
            self._lent, self._model = lent, model
        return self._state

    @staticmethod
    def _original(agent: str) -> Callable[[Path], Version]:
        return lambda folder: benchmark.original(agent, folder)

    @staticmethod
    def _fresh(folder: Path, make: Callable[[Path], Version]) -> Version:
        """Made again each time, so a file that was edited or half written is never used."""
        shutil.rmtree(folder, ignore_errors=True)  # Only ever made here.
        return make(folder)

    def build(self, agent: str, edits: list[dict[str, str]]) -> Version:
        """The folder depends on the content, so the same agent is never measured twice."""
        old = self.originals[agent]
        content = json.dumps([old.files, edits], sort_keys=True)
        mark = hashlib.sha256(content.encode()).hexdigest()[:12]
        folder = self.place / agent / mark / "version"
        return self._fresh(folder, lambda place: benchmark.changed(old, edits, place))

    def correct(self, agent: str, version: Version) -> dict[str, int]:
        old = self.originals[agent].settings
        cases = load_cases(self.originals[agent].folder / old.agent.cases)
        identity = version.id(model_identity(self.root, version.settings.model.name))
        folder = self.place / agent / f"live_{identity}"
        have = {name: {run.start.seed for run in runs} for name, runs in load_runs(folder).items()}
        needed = {
            case["name"]: [seed for seed in self.seeds if seed not in have.get(case["name"], ())]
            for case in cases
        }
        if count := sum(map(len, needed.values())):
            self._run(agent, version, folder, needed, count)
        checker = Checker(old.model_copy(deep=True), cases, make_redactor(old))
        return {name: self._count(checker, runs) for name, runs in load_runs(folder).items()}

    def _run(self, agent: str, version: Version, folder: Path, seeds: dict, count: int) -> None:
        old = self.originals[agent]
        state = self._server(version.settings.model.name)
        started = time.perf_counter()
        for attempt in (1, 2):
            try:
                run_version(
                    version,
                    folder,
                    cases=(old.folder / old.settings.agent.cases).resolve(),
                    patterns=old.settings.secrets.patterns,
                    recording=None,
                    seeds=seeds,
                    url=state.url,
                    at_once=state.runs_at_once,
                )
                break
            except SettingsError as error:
                if not server.is_ready(state.url):
                    raise  # The server is gone, so this says nothing about the change.
                if attempt == 2:
                    raise CantRun(str(error)) from error
                print(f"Trying once more after: {error}", flush=True)
        speed = self.speed.setdefault(agent, {"runs": 0, "seconds": 0})
        speed["runs"] += count
        speed["seconds"] = round(speed["seconds"] + time.perf_counter() - started, 1)

    def _count(self, checker: Checker, runs: list[Run]) -> int:
        """Rules about steps, inputs and the reply don't count for a label."""
        mine = [run for run in runs if run.start.seed in self.seeds]
        found = [checker.check(run).failures for run in mine]
        return sum(not any(f.check in ("final state", "crash") for f in each) for each in found)


class CantRun(Exception):
    """The model server works, but this change can't be measured."""


def cheap_first(names: list[str], by_name: dict[str, Change]) -> list[str]:
    """Changes of the model come last, because the server has to load another file for them."""
    return sorted(names, key=lambda n: any("Qwen" in e["new"] for e in by_name[n]["edits"]))


def mixes(
    lab: Lab, by_name: dict[str, Change], split: dict[str, list], pairs: dict[Path, set]
) -> Iterator[dict[str, Any]]:
    """Possible changes with several edits. Guilty edits from the final changes come first.

    Blame is tuned on other changes, so a guilty edit from the tuning changes is only a reserve.
    """
    shuffle = random.Random(benchmark.SEED).shuffle

    def edits_of(names: list[str]) -> set[tuple]:
        agent = by_name[names[0]]["agent"]
        edits = [edit for name in names for edit in by_name[name]["edits"]]
        version = lab.build(agent, edits)
        if version.folder not in pairs:
            pairs[version.folder] = benchmark.edits_between(lab.originals[agent], version)
        return pairs[version.folder]

    def fits(names: list[str]) -> bool:
        """Each change is one edit, and stays one next to the others."""
        try:
            together = edits_of(names)
        except SettingsError:
            return False  # Two of them change the same text.
        return len(together) == len(names) == len(set().union(*(edits_of([n]) for n in names)))

    for part in ("final", "tuning"):
        guilty = [name for name in split[part] if by_name[name]["planned"] == "break"]
        harmless = [n for p in split.values() for n in p if by_name[n]["planned"] == "harmless"]
        shuffle(guilty)
        shuffle(harmless)
        for name in guilty:
            if not fits([name]):
                continue
            chosen: list[str] = []
            for other in harmless:
                same_agent = by_name[other]["agent"] == by_name[name]["agent"]
                if len(chosen) < SIZE and same_agent and fits([name, *chosen, other]):
                    chosen.append(other)
            if len(chosen) == SIZE:
                yield {"guilty": name, "from": part, "harmless": chosen}


def label_everything(lab: Lab, changes: list[Change], result: dict[str, Any]) -> dict[str, Any]:
    by_name = {change["name"]: change for change in changes}

    def keep() -> None:
        save(LABELS, result)

    def measure(agent: str, edits: list[dict[str, str]]) -> dict[str, Any]:
        try:
            after = lab.correct(agent, lab.build(agent, edits))
        except CantRun as error:
            return {"label": "can't run", "problem": str(error)}
        return {"label": label_of(result["original"][agent], after), "correct": after}

    for agent, version in lab.originals.items():
        if agent not in result["original"]:
            print(f"\nThe original {agent} agent ...", flush=True)
            result["original"][agent] = lab.correct(agent, version)
            print(f"{agent}: {result['original'][agent]}", flush=True)
            keep()

    while True:
        found = benchmark.select(changes, result["labels"])
        result["replaced"] = found["replaced"]
        keep()
        if not found["needed"]:
            break
        for name in cheap_first(found["needed"], by_name):
            change = by_name[name]
            print(f"\n{len(result['labels']) + 1}. {name} ...", flush=True)
            label = {"planned": change["planned"]} | measure(change["agent"], change["edits"])
            result["labels"][name] = label
            print(f"{name}: {label['label']}, planned {change['planned']}", flush=True)
            keep()
    if found["short"]:
        raise SettingsError(
            f"There are not enough good changes in: {', '.join(sorted(set(found['short'])))}. Add "
            "spares at the end of bench/changes.json, then run python bench/label.py --resume"
        )

    parts = benchmark.make_split(changes, found["selected"])
    tried = {json.dumps(each["mix"], sort_keys=True): each for each in result["multi_tried"]}
    good = []
    for mix in mixes(lab, by_name, parts, {}):
        key = json.dumps(mix, sort_keys=True)
        if key not in tried:
            agent = by_name[mix["guilty"]]["agent"]
            rest = [edit for name in mix["harmless"] for edit in by_name[name]["edits"]]
            print(f"\nSix edits, guilty: {mix['guilty']} ...", flush=True)
            without = measure(agent, rest)
            # Without this, the guilty edit would not be the only cause.
            whole = (
                measure(agent, by_name[mix["guilty"]]["edits"] + rest)
                if without["label"] == "harmless"
                else None
            )
            tried[key] = {
                "name": f"multi_{mix['guilty']}",
                "mix": mix,
                "without_guilty": without,
                "all": whole,
                "used": bool(whole) and whole["label"] == "break",
            }
            result["multi_tried"] = list(tried.values())
            print(f"Used: {tried[key]['used']}", flush=True)
            keep()
        good += [tried[key]] if tried[key]["used"] else []
        if len(good) == MULTI:
            break
    if len(good) < MULTI:
        raise SettingsError(
            f"Only {len(good)} of {MULTI} changes with several edits work. Add breaks or harmless "
            "changes to bench/changes.json, then run python bench/label.py --resume"
        )
    return {
        "seed": benchmark.SEED,
        **parts,
        "multi": [{"name": each["name"], **each["mix"]} for each in good],
    }


def add_speed(speed: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """Adds this session's time to earlier ones."""
    total = defaultdict(lambda: {"runs": 0, "seconds": 0})
    earlier = benchmark.load(SPEED) if SPEED.exists() else {}
    for part in (earlier, speed):
        for agent, numbers in part.items():
            for name in ("runs", "seconds"):
                total[agent][name] = round(total[agent][name] + numbers[name], 1)
    return dict(total)


def remaining_time(speed: dict[str, dict[str, float]]) -> str:
    """Testing takes 5 to 20 runs per case. T10 needed 15 to 60 runs to blame an edit."""
    if not (runs := sum(each["runs"] for each in speed.values())):
        return "Time for the tests: not measured yet"
    each = sum(numbers["seconds"] for numbers in speed.values()) / runs
    cases = 5
    changes = sum(benchmark.WANTED.values()) + MULTI
    low, high = (changes * cases * most + MULTI * blame for most, blame in ((5, 15), (20, 60)))
    return (
        f"One run took {each:.2f} s on average, over {runs:,} runs. Testing all {changes} changes "
        f"once with Caveat then takes about {low * each / 3600:.1f} to {high * each / 3600:.1f} "
        "hours. Tuning again and the comparison methods come on top"
    )


def try_out(names: list[str], by_name: dict[str, Change], root: Path) -> None:
    with Lab(root, RUNS / "try", TRY_SEEDS) as lab:
        for name in cheap_first(names, by_name):
            agent, edits = by_name[name]["agent"], by_name[name]["edits"]
            try:
                print(f"{name}: {lab.correct(agent, lab.build(agent, edits))}", flush=True)
            except CantRun as error:
                print(f"{name}: can't run. {error}", flush=True)


def main() -> int:
    changes = benchmark.load(CHANGES)
    by_name = {change["name"]: change for change in changes}
    parser = argparse.ArgumentParser(description="Label the benchmark changes.")
    parser.add_argument("--resume", action="store_true", help="carry on where it stopped")
    parser.add_argument("--try", nargs="+", choices=by_name, metavar="NAME", dest="names")
    parser.add_argument("--show", action="store_true", help="only write bench/CHANGES.md")
    options = parser.parse_args()
    if options.show:
        file = benchmark.BENCH / "CHANGES.md"
        file.write_text(benchmark.as_text(changes), encoding="utf-8", newline="\n")
        print(f"Saved to {file}")
        return 0
    try:
        root = project_root()
        if options.names:
            try_out(options.names, by_name, root)
            return 0
        if SPLIT.exists():
            split = benchmark.load_split()
            print(f"Already finished: {len(split['tuning'])} tuning, {len(split['final'])} final")
            return 0
        if LABELS.exists() and not options.resume:
            raise SettingsError("Labelling has started already. Add --resume to carry on")
        lab = Lab(root, RUNS, SEEDS)
        basis = {
            "seeds": SEEDS,
            "limits": {"break": BREAK, "harmless": HARMLESS},
            "agents": {agent: version.files for agent, version in lab.originals.items()},
            "model": model_identity(root, "Qwen3.5-4B"),
        }
        result = basis | {"original": {}, "labels": {}, "replaced": [], "multi_tried": []}
        if LABELS.exists():
            result = benchmark.load(LABELS)
            check_basis(result, basis, by_name)
        result["changes"] = marks(changes)
        try:
            with lab:
                split = label_everything(lab, changes, result)
        finally:
            speed = add_speed(lab.speed)
            save(SPEED, speed)
        save(SPLIT, split | {"fingerprints": benchmark.fingerprints()})
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    except KeyboardInterrupt:
        print("\nStopped. Finished changes are saved. Carry on with --resume")
        return 3
    print(f"\n{summary(result, split)}\n{remaining_time(speed)}")
    print(f"Saved to {LABELS} and {SPLIT}")
    return 0


def marks(changes: list[Change]) -> dict[str, str]:
    return {
        change["name"]: hashlib.sha256(json.dumps(change, sort_keys=True).encode()).hexdigest()
        for change in changes
    }


def check_basis(result: dict[str, Any], basis: dict[str, Any], by_name: dict[str, Change]) -> None:
    """Labels made in two different situations can't be compared."""
    if different := [name for name, value in basis.items() if result.get(name) != value]:
        raise SettingsError(
            f"This is different from when the labels were started: {', '.join(different)}. Put it "
            f"back. To label everything again, delete {LABELS}"
        )
    now = marks(list(by_name.values()))
    if edited := [name for name in result["labels"] if now.get(name) != result["changes"][name]]:
        raise SettingsError(
            f"These changes were edited after they were labelled: {', '.join(edited)}. Put them "
            "back, or add the new version as a spare with another name"
        )


def summary(result: dict[str, Any], split: dict[str, Any]) -> str:
    lines = [f"Labelled {len(result['labels'])} changes, and replaced {len(result['replaced'])}:"]
    for each in result["replaced"]:
        lines.append(f"  {each['change']} was {each['label']} -> {each['replaced_by']}")
    lines.append(
        f"Split: {len(split['tuning'])} for tuning, {len(split['final'])} for the final test, "
        f"{len(split['multi'])} with several edits"
    )
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
