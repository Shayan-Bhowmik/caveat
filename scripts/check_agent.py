"""Checks a sample agent on the local model. It works for every agent in agents/.

    python scripts/check_agent.py calendar              10 live runs per case, about 5 minutes
    python scripts/check_agent.py calendar --runs 3     a quick try with other seeds. Not saved
    python scripts/check_agent.py calendar --caveat     the caveat commands, about 10 minutes

With --caveat, a copy of the agent in .cache/check_agent is changed twice, as written in
bench/agent_checks.json: once harmlessly, and once in six lines of which the first is guilty.
The normal commands must give a Pass, then a Block, and then blame the guilty line.
--change NAME uses another list of six lines from that file, and is saved under its own name.

Finished live runs are used again as long as the agent stays the same.
Results go to bench/results/agent_NAME.json.
"""

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from caveat import server
from caveat.checks import Checker
from caveat.cli import PROBLEMS
from caveat.doctor import project_root
from caveat.record import make_redactor
from caveat.replay import load_runs
from caveat.settings import SettingsError, load_cases
from caveat.suite import Side, model_identity
from caveat.versions import working_version
from caveat.worker import run_version

ROOT = Path(__file__).resolve().parents[1]
CHANGES = ROOT / "bench" / "agent_checks.json"
NEEDED = 0.9
MEASURED = range(1, 11)  # Seeds. Quick tries, used while writing an agent, start at 101.


def config_of(agent: str) -> Path:
    return Path("agents") / agent / "caveat.toml"


def measure(agent: str, seeds: range) -> dict[str, Any]:
    """Runs the agent live and counts the correct runs of each case."""
    root, version = project_root(), working_version(config_of(agent))
    settings = version.settings
    cases = load_cases(settings.agent.cases)
    names = [case["name"] for case in cases]
    mark = version.id(model_identity(root, settings.model.name))
    side = Side(version, Path("runs") / agent / f"live_{mark}")
    needed = {}
    for name in names:
        done = {run.start.seed for run in load_runs(side.runs).get(name, [])}
        needed[name] = [seed for seed in seeds if seed not in done]
    if any(needed.values()):
        with server.borrowed(root, settings.model.name) as state:
            run_version(
                version,
                side.runs,
                cases=settings.agent.cases.resolve(),
                patterns=settings.secrets.patterns,
                recording=None,
                seeds=needed,
                url=state.url,
                at_once=state.runs_at_once,
            )
    checker = Checker(settings, cases, make_redactor(settings))
    found = {}
    for name, runs in load_runs(side.runs).items():
        results = [(run, checker.check(run)) for run in runs if run.start.seed in seeds]
        found[name] = {
            "final_state": sum(
                not any(each.check in ("final state", "crash") for each in result.failures)
                for _, result in results
            ),
            "all_checks": sum(result.status == "pass" for _, result in results),
            "failures": {
                f"seed {run.start.seed}": [str(each) for each in result.failures]
                for run, result in results
                if result.failures
            },
            "seconds": round(sum(run.end.seconds for run, _ in results) / len(results), 1),
        }
    return {
        "measured": _now(),
        "model": settings.model.name,
        "agent_id": mark,
        "runs": len(seeds),
        "seeds": list(seeds),
        "cases": {name: found[name] for name in names},
    }


def show(live: dict[str, Any]) -> bool:
    """Prints the table. True if every case has enough correct runs."""
    good = True
    for name, case in live["cases"].items():
        enough = min(case["final_state"], case["all_checks"]) >= NEEDED * live["runs"]
        good &= enough
        print(
            f"{name:<18}{case['final_state']} of {live['runs']} end correctly, "
            f"{case['all_checks']} pass every check{'' if enough else '   <- below 90%'}"
        )
        for seed, reasons in case["failures"].items():
            print(f"    {seed}: {'; '.join(reasons)}")
    return good


def apply(edits: list[list[str]], prompt: str) -> str:
    for old, new in edits:
        if prompt.count(old) != 1:
            raise SettingsError(f"This text must be in the prompt exactly once: {old}")
        prompt = prompt.replace(old, new)
    return prompt


def try_caveat(agent: str, change: str) -> dict[str, Any]:
    """Uses the caveat commands like a user would, in a copy of the agent."""
    root = project_root()
    place = root / ".cache" / "check_agent" / agent
    if place.exists():
        shutil.rmtree(place)  # Only ever made here.
    shutil.copytree(ROOT / "agents" / agent, place / "agents" / agent)
    file = place / "agents" / agent / "prompt.txt"
    original = file.read_text(encoding="utf-8")
    changes = json.loads(CHANGES.read_text(encoding="utf-8"))[agent]
    if change not in changes:
        raise SettingsError(f"{CHANGES} has no change called {change} for {agent}")
    log = []

    def caveat(command: str) -> int:
        print(f"\n$ caveat {command}", flush=True)
        options = [command, "--config", config_of(agent).as_posix()]
        started = datetime.now()
        code = subprocess.run(["caveat", *options], cwd=place).returncode
        minutes = round((datetime.now() - started).total_seconds() / 60, 1)
        log.append({"command": command, "exit": code, "minutes": minutes})
        return code

    def newest(name: str) -> dict[str, Any]:
        saved = max(place.glob(f"runs/{agent}/*/test_*/{name}"), key=lambda f: f.stat().st_mtime)
        return json.loads(saved.read_text(encoding="utf-8"))

    with server.borrowed(root, working_version(config_of(agent)).settings.model.name):
        if caveat("record") != 0:
            raise SettingsError("caveat record failed, see above")
        file.write_text(apply(changes["harmless"], original), encoding="utf-8", newline="\n")
        harmless = caveat("test")
        file.write_text(apply(changes[change], original), encoding="utf-8", newline="\n")
        broken, blame = caveat("test"), caveat("blame")
        caveat("report")
    answer = newest("blame.json") if broken == 1 else None
    guilty = [answer["edits"][n - 1]["after"] for n in answer["guilty"]] if answer else []
    return {
        "measured": _now(),
        "commands": log,
        "harmless": verdict_of(harmless),
        "broken": verdict_of(broken),
        "blamed": guilty,
        "right": harmless == 0 and broken == 1 and blame == 0 and guilty == [changes[change][0][1]],
        "new_runs_for_blame": answer["runs"] if answer else None,
        "evidence": [f"{e['mix']}: {e['text']}" for e in answer["evidence"]] if answer else [],
    }


def verdict_of(code: int) -> str:
    return {0: "pass", 1: "block", 2: "unsure"}.get(code, "error")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a sample agent on the local model.")
    names = sorted(file.parent.name for file in Path("agents").glob("*/caveat.toml"))
    parser.add_argument("agent", choices=names)
    parser.add_argument("--runs", type=int, help="a quick try. Default: 10 runs, and save")
    parser.add_argument("--caveat", action="store_true", help="try the caveat commands")
    parser.add_argument("--change", default="broken", help="which change must be blocked")
    options = parser.parse_args()
    file = ROOT / "bench" / "results" / f"agent_{options.agent}.json"
    try:
        if options.caveat:
            result = try_caveat(options.agent, options.change)
            key = "caveat" if options.change == "broken" else f"caveat_{options.change}"
            found, good = {key: result}, result["right"]
            print(f"\nBlamed: {result['blamed']}\n{'As expected' if good else 'WRONG'}")
        else:
            seeds = range(101, 101 + options.runs) if options.runs else MEASURED
            found = {"live": measure(options.agent, seeds)}
            good = show(found["live"])
    except PROBLEMS as error:
        print(f"Error: {error}")
        return 3
    if options.caveat or not options.runs:
        saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        text = json.dumps(saved | found, indent=1, ensure_ascii=False) + "\n"
        file.write_text(text, encoding="utf-8", newline="\n")
        print(f"Saved to {file}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
