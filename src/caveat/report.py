"""Makes report.json and a web page that opens offline, from a finished test.

The report never holds the saved copy of the agent. It has the edits, and a few lines around the
guilty one. Everything goes through secret removal once more, because edits and cases come straight
from the user's files.
"""

import base64
import hashlib
import html
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from caveat.blame import MEASURED
from caveat.checks import Checker
from caveat.compare import END
from caveat.edits import split
from caveat.record import make_redactor
from caveat.replay import canonical, load_runs, score
from caveat.runs import Run
from caveat.settings import SettingsError, load_cases
from caveat.suite import Side, judging_settings, open_recording
from caveat.verdict import Verdict
from caveat.versions import Version, open_version

VERSION = 1
AROUND = 3  # Lines shown before and after a guilty edit.
LONGEST = 2_000  # Characters. Longer texts are cut, and say so.
HIDDEN = "[not shown, because part of it is a secret]"


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Counts(_Part):
    runs: int
    passed: int
    left: int = Field(description="Runs that left the recording, so their result is unknown.")
    broke_never: int = Field(description='Runs that broke a "never" rule.')


class Reason(_Part):
    text: str
    runs: int = Field(description="How many runs of the new agent this is true for.")


class Difference(_Part):
    """The first step where the new agent's failed runs do something else than the old agent."""

    step: int = Field(description="Counted in tool calls, from 1.")
    what: str = Field(description='"tool", or a tool and one of its inputs.')
    before: str
    before_runs: tuple[int, int] = Field(description="Runs that do this, and runs looked at.")
    after: str
    after_runs: tuple[int, int]


class Step(_Part):
    tool: str
    inputs: str = Field(description="As JSON text.")
    answer: str
    source: Literal["real", "fake", "recording"]
    error: bool = Field(description="The tool crashed. Then the answer is the error message.")


class ShownRun(_Part):
    """One real run, as an example for its side."""

    seed: int
    result: Literal["pass", "fail", "left"]
    alike: int = Field(description="Runs of this side with the same tools in the same order.")
    runs: int = Field(description="All runs of this side.")
    steps: list[Step]
    reply: str = Field(description="The last text the agent wrote.")
    stopped: str | None = Field(description="Why the run stopped early, if it did.")


class Case(_Part):
    name: str
    verdict: Verdict
    reason: str
    given: str = Field(description="What the agent was given, as JSON text.")
    old: Counts
    new: Counts
    failures: list[Reason]
    left_because: list[Reason]
    first_difference: Difference | None = Field(description="Only for a block.")
    old_run: ShownRun
    new_run: ShownRun


class Line(_Part):
    line: int
    text: str
    edited: bool


class Edit(_Part):
    number: int
    file: str
    line: int | None = Field(description="In the new version. Null for a whole file.")
    kind: str
    before: str | None = Field(description="Null if there was nothing.")
    after: str | None = Field(description="Null if it was removed.")
    around: list[Line] = Field(
        description="The new version around this edit. Only for guilty and suspected edits."
    )


class Evidence(_Part):
    mix: str
    edits: list[int]
    counts: Counts | None = Field(description="Null if this mix can't run.")
    text: str


class OtherCase(_Part):
    name: str
    verdict: Verdict | Literal["not checked"]


class Blame(_Part):
    case: str = Field(description="The case that was used for the search.")
    ending: Literal["one", "together", "each", "unknown"] = Field(
        description="One edit, two that only break it together, two that each break it, or "
        "couldn't tell."
    )
    reason: str
    guilty: list[int] = Field(description="Numbers of edits. Empty if Caveat couldn't tell.")
    suspects: list[int] = Field(description="Not proven. Only if Caveat couldn't tell.")
    need_each_other: bool = Field(description="The guilty edits can't run without each other.")
    evidence: list[Evidence]
    other_cases: list[OtherCase] = Field(
        description="The other blocked cases, tested without the guilty edits."
    )
    runs: int
    budget: int


class Replay(_Part):
    """How much of a test was answered from the recording."""

    runs: int
    left: int
    recorded: int
    faked: int
    out_of_order: int


class Report(_Part):
    """The result of one test. `version` goes up when an older viewer could no longer read it."""

    version: Literal[VERSION] = VERSION
    agent: str
    verdict: Verdict
    tested: datetime
    against: str
    models: tuple[str, str] = Field(description="Of the old and the new agent.")
    warnings: list[str]
    cases: list[Case]
    edits: list[Edit] = Field(description="Changes to the agent. Cases and rules are left out.")
    blame: Blame | None = Field(description="Null if caveat blame was not run, or not needed.")
    replay: dict[Literal["old", "new"], Replay]


def last_test(folder: Path) -> Path:
    """The newest finished test of this recording."""
    results = list(folder.glob("test_*/result.json"))
    if not results:
        raise SettingsError("The latest recording has no finished test yet. Run 'caveat test'")
    return max(results, key=lambda file: datetime.fromisoformat(_load(file)["tested"])).parent


def build(folder: Path, place: Path, now: Version | None = None) -> Report:
    """The report of the test in `place`. `now` is the agent as it is today."""
    config = open_recording(folder).config
    result = _load(place / "result.json")
    if "old_runs" not in result:
        raise SettingsError("This test was made by an older Caveat. Run 'caveat test' again")
    old_runs = folder / result["old_runs"]
    old = Side(open_version(old_runs.parent / "version", config), old_runs)
    new = Side(open_version(place / "version", config), place / "runs")
    answer = _load(place / "blame.json") if (place / "blame.json").is_file() else None

    settings = judging_settings(new)
    given = {case["name"]: case for case in load_cases(settings.agent.cases)}
    redactor = make_redactor(settings)
    checker = Checker(settings, list(given.values()), redactor)
    used = {
        side: {
            name: [run for run in runs.get(name, []) if run.start.seed <= case[side]["runs"]]
            for name, case in result["cases"].items()
        }
        for side, runs in (("old", load_runs(old.runs)), ("new", load_runs(new.runs)))
    }
    for side, cases in used.items():
        if any(len(runs) != result["cases"][name][side]["runs"] for name, runs in cases.items()):
            raise SettingsError("Some saved runs of this test are gone. Run 'caveat test' again")

    changed = split(old.version, new.version).edits
    replay = {
        side: score(run for runs in cases.values() for run in runs) for side, cases in used.items()
    }
    draft = {
        **{name: result[name] for name in ("agent", "verdict", "tested", "against", "models")},
        "warnings": _warnings(result, replay, changed, answer, now, new.version),
        "cases": [
            _case(name, case, given[name], checker, used["old"][name], used["new"][name])
            for name, case in result["cases"].items()
        ],
        "edits": [
            asdict(edit) | {"number": number}
            for number, edit in enumerate((each for each in changed if each.kind != "test"), 1)
        ],
        "blame": _blame(answer) if answer else None,
        "replay": {side: asdict(found) for side, found in replay.items()},
    }
    files = [[_read(side.version, edit["file"]) for side in (old, new)] for edit in draft["edits"]]
    # Together, so that a password found in one place is removed everywhere. Before anything is
    # cut, because half of a secret can't be recognised.
    clean = redactor.clean({"report": draft, "files": files})
    report = clean["report"]
    looked_at = [*answer["guilty"], *answer["suspects"]] if answer else []
    report["edits"] = [
        _edit(raw, cleaned, texts, clean_texts, raw["number"] in looked_at)
        for raw, cleaned, texts, clean_texts in zip(
            draft["edits"], report["edits"], files, clean["files"], strict=True
        )
    ]
    return Report.model_validate(_shorten(report))


def _load(file: Path) -> dict[str, Any]:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SettingsError(f"{file} is damaged. Run 'caveat test' again") from error


def _read(version: Version, name: str) -> str:
    file = version.folder / name
    return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""


def _warnings(
    result: dict,
    replay: dict,
    changed: list,
    answer: dict | None,
    now: Version | None,
    new: Version,
) -> list[str]:
    found = []
    if now and now.files != new.files:
        found.append(
            "The agent's files changed after this test. This report is about the tested files"
        )
    if result["models"][0] != result["models"][1]:
        found.append("The model changed from {} to {}".format(*result["models"]))
    if any(edit.kind == "test" for edit in changed):
        found.append("The cases or rules changed too. The new ones judged both agents")
    if result["note"]:
        found.append(result["note"])
    for side, each in replay.items():
        if each.left:
            found.append(
                f"{each.left} of {each.runs} runs of the {side} agent left the recording, so "
                "nobody knows how they would have ended"
            )
        if each.out_of_order:
            found.append(
                f"{each.out_of_order} recorded answers for the {side} agent came after other "
                "actions than in the recording, so they could be out of date"
            )
    if answer and len(answer["edits"]) > MEASURED:
        found.append(
            f"The search for the guilty edit was only measured with up to {MEASURED} edits"
        )
    return found


def _case(
    name: str, case: dict, given: dict, checker: Checker, old: list[Run], new: list[Run]
) -> dict[str, Any]:
    difference = case["first_difference"]
    if difference:
        difference = {key: value for key, value in difference.items() if key != "text"}
    # What went wrong is more useful than a run that worked.
    wanted = {"block": ("fail",), "unsure": ("fail", "left"), "pass": ()}[case["verdict"]]
    return {
        "name": name,
        "verdict": case["verdict"],
        "reason": case["reason"],
        "given": _text({key: value for key, value in given.items() if key not in _NOT_GIVEN}),
        "old": case["old"],
        "new": case["new"],
        "failures": _reasons(case["failures"]),
        "left_because": _reasons(case["left_because"]),
        "first_difference": difference,
        "old_run": _example(old, checker, (), difference, "before"),
        "new_run": _example(new, checker, wanted, difference, "after"),
    }


_NOT_GIVEN = ("name", "expected")


def _reasons(counted: dict[str, int]) -> list[dict[str, Any]]:
    return [{"text": text, "runs": runs} for text, runs in counted.items()]


def _example(
    runs: list[Run],
    checker: Checker,
    wanted: Sequence[str],
    difference: dict | None,
    side: Literal["before", "after"],
) -> dict[str, Any]:
    """The most usual run: a wanted one, that does what the first difference says."""
    results = {run.start.seed: checker.check(run).status for run in runs}
    chosen = runs
    for status in (*wanted, "pass"):
        if found := [run for run in runs if results[run.start.seed] == status]:
            chosen = found
            break
    if difference:
        chosen = [run for run in chosen if _does(run, difference, side)] or chosen
    order = {run.start.seed: tuple(step.name for step in _calls(run)) for run in runs}
    usual = Counter(order[run.start.seed] for run in chosen).most_common(1)[0][0]
    run = next(run for run in chosen if order[run.start.seed] == usual)
    talk = [step.reply for step in run.steps if step.type == "model" and step.reply]
    last = talk[-1].get("content") if talk else None
    return {
        "seed": run.start.seed,
        "result": results[run.start.seed],
        "alike": list(order.values()).count(usual),
        "runs": len(runs),
        "steps": [
            {
                "tool": step.name,
                "inputs": _text(step.arguments),
                "answer": step.error if step.error is not None else _text(step.result),
                "source": step.source,
                "error": step.error is not None,
            }
            for step in _calls(run)
        ],
        "reply": _text(last) if last else "",
        "stopped": run.end.error or run.end.left_recording,
    }


def _calls(run: Run) -> list:
    return [step for step in run.steps if step.type == "tool"]


def _does(run: Run, difference: dict, side: str) -> bool:
    calls = _calls(run)
    if difference["step"] > len(calls):
        return difference[side] == END
    call = calls[difference["step"] - 1]
    if difference["what"] == "tool":
        return call.name == difference[side]
    field = difference["what"].removeprefix(f"{call.name} ")
    inputs = call.arguments if isinstance(call.arguments, dict) else {}
    return field in inputs and canonical(inputs[field]) == difference[side]


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _blame(answer: dict[str, Any]) -> dict[str, Any]:
    kept = ("case", "ending", "reason", "guilty", "suspects", "evidence", "runs", "budget")
    return {name: answer[name] for name in kept} | {
        "need_each_other": bool(answer["guilty"]) and answer["guilty"] in answer["need_each_other"],
        "other_cases": [
            {"name": name, "verdict": verdict} for name, verdict in answer["other_cases"].items()
        ],
    }


def _edit(raw: dict, clean: dict, texts: list[str], clean_texts: list[str], show: bool) -> dict:
    shown = {name: clean[name] for name in ("number", "file", "kind", "before", "after")}
    for name, text, clean_text in zip(("before", "after"), texts, clean_texts, strict=True):
        # One line from the middle of a private key doesn't look like a secret by itself.
        if raw[name] and raw[name] in text and clean[name] not in clean_text:
            shown[name] = HIDDEN
    whole_file = raw["lines"] is None
    around = [] if whole_file or not show else _around(raw, texts[1], clean_texts[1])
    return shown | {"line": None if whole_file else raw["line"], "around": around}


def _around(edit: dict, text: str, clean_text: str) -> list[dict[str, Any]]:
    lines = clean_text.removesuffix("\n").split("\n")
    if len(lines) != len(text.removesuffix("\n").split("\n")):
        return []  # A removed secret had several lines, so the numbers don't fit any more.
    first = edit["line"]
    last = first + edit["after"].count("\n") if edit["after"] is not None else first - 1
    return [
        {"line": number, "text": line, "edited": first <= number <= last}
        for number, line in enumerate(lines, 1)
        if first - AROUND <= number <= last + AROUND
    ]


def _shorten(value: Any) -> Any:
    if isinstance(value, dict):
        return {name: _shorten(inner) for name, inner in value.items()}
    if isinstance(value, list | tuple):
        return [_shorten(inner) for inner in value]
    if not isinstance(value, str):
        return value
    value = value.encode("utf-8", "replace").decode()  # Half of an emoji can't be saved.
    if len(value) <= LONGEST:
        return value
    return f"{value[:LONGEST]} ... ({len(value) - LONGEST:,} more characters)"


def _viewer() -> Path:
    """In the installed package, the viewer is in caveat/viewer. In Caveat's own repo, it isn't."""
    here = Path(__file__).resolve()
    places = [here.with_name("viewer"), here.parents[2] / "viewer"]
    return next(place for place in places if (place / "report.js").is_file())


def to_html(report: Report) -> str:
    """One page with everything in it. The viewer shows all texts as text, never as HTML."""
    script, style = (
        (_viewer() / name).read_text(encoding="utf-8") for name in ("report.js", "report.css")
    )
    script += "CaveatReport.start();\n"
    # "<" could end the script tag. As \u003c it is the same text for JSON.
    data = report.model_dump_json().replace("<", "\\u003c")
    # Only this script and this style may run, and nothing may be loaded or sent.
    policy = (
        f"default-src 'none'; script-src '{_hash(script)}'; style-src '{_hash(style)}'; "
        "base-uri 'none'; form-action 'none'"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(report.agent)}: {report.verdict} | Caveat</title>
<style>{style}</style>
</head>
<body>
<main id="report"><noscript>This report needs JavaScript to show its data.</noscript></main>
<script type="application/json" id="report-data">{data}</script>
<script>{script}</script>
</body>
</html>
"""


def _hash(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def save(report: Report, place: Path) -> Path:
    """Writes report.json and report.html. Returns the page."""
    data = json.dumps(report.model_dump(mode="json"), indent=1, ensure_ascii=False) + "\n"
    (place / "report.json").write_text(data, encoding="utf-8", newline="\n")
    page = place / "report.html"
    page.write_text(to_html(report), encoding="utf-8", newline="\n")
    return page
