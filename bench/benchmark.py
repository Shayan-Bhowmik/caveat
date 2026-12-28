"""What the benchmark is made of. The labelling and test scripts share this.

changes.json   single changes. In each group, the first ones are planned and the rest are spares
cases.json     the five cases of each agent that the benchmark uses
labels.json    made by label.py: what each change really does to the agent
split.json     made by label.py: which changes are for tuning and which for the final test
"""

import json
import random
from pathlib import Path
from typing import Any

from caveat.edits import Edit, split
from caveat.settings import SettingsError
from caveat.versions import Version, fingerprint, open_version, working_version

BENCH = Path(__file__).resolve().parent
CHANGES, CASES = BENCH / "changes.json", BENCH / "cases.json"
LABELS, SPLIT = BENCH / "labels.json", BENCH / "split.json"

WANTED = {"prompt": 20, "tool": 16, "tool_inside": 4, "code": 20, "harmless": 30}
TUNING = {("prompt",): 7, ("tool", "tool_inside"): 7, ("code",): 6, ("harmless",): 10}
MULTI = 20
SEED = 2027  # Chosen before any label existed.

Change = dict[str, Any]


def load(file: Path) -> Any:
    return json.loads(file.read_text(encoding="utf-8"))


def config_of(agent: str) -> Path:
    return Path("agents") / agent / "caveat.toml"


def original(agent: str, folder: Path) -> Version:
    """A copy of the agent with only the benchmark's cases."""
    copy = working_version(config_of(agent)).copy_to(folder)
    file = folder / copy.settings.agent.cases
    wanted = load(CASES)[agent]
    cases = [case for case in load(file) if case["name"] in wanted]
    text = json.dumps(cases, indent=2, ensure_ascii=False) + "\n"
    file.write_text(text, encoding="utf-8", newline="\n")
    return open_version(folder, config_of(agent))


def changed(old: Version, edits: list[dict[str, str]], folder: Path) -> Version:
    """A copy of this version with these edits."""
    old.copy_to(folder)
    for edit in edits:
        file = folder / old.config.with_name(edit["file"])
        text = file.read_text(encoding="utf-8")
        if text.count(edit["old"]) != 1:
            raise SettingsError(f"This text must be in {edit['file']} exactly once: {edit['old']}")
        text = text.replace(edit["old"], edit["new"])
        file.write_text(text, encoding="utf-8", newline="\n")
    return open_version(folder, old.config)


def edits_between(old: Version, new: Version) -> set[tuple]:
    """What Caveat would show the user as separate edits."""

    def key(edit: Edit) -> tuple:
        return edit.file, edit.before, edit.after

    return {key(edit) for edit in split(old, new).edits}


def select(changes: list[Change], labels: dict[str, dict]) -> dict[str, Any]:
    """The changes to use. One that doesn't do what its group needs is replaced by a spare.

    The spare is the next unused one in the group, from the same agent if there is one. `needed`
    are changes without a label. Label them and ask again, until none is left.
    """
    selected, replaced, needed, short = [], [], [], []
    for group, count in WANTED.items():
        wanted = "harmless" if group == "harmless" else "break"
        mine = [change for change in changes if change["group"] == group]
        spares = mine[count:]
        for change in mine[:count]:
            while (label := labels.get(change["name"])) and label["label"] != wanted:
                same = [spare for spare in spares if spare["agent"] == change["agent"]]
                spare = next(iter(same or spares), None)
                replaced.append(
                    {
                        "change": change["name"],
                        "group": group,
                        "label": label["label"],
                        "replaced_by": spare and spare["name"],
                    }
                )
                if spare is None:
                    short.append(group)
                    break
                spares.remove(spare)
                change = spare
            else:
                (selected if label else needed).append(change["name"])
    return {"selected": selected, "replaced": replaced, "needed": needed, "short": short}


def make_split(changes: list[Change], selected: list[str], seed: int = SEED) -> dict[str, list]:
    """Tuning and final changes, with a fixed share of each group."""
    shuffle = random.Random(seed).shuffle
    group_of = {change["name"]: change["group"] for change in changes}
    parts: dict[str, list] = {"tuning": [], "final": []}
    for groups, count in TUNING.items():
        names = sorted(name for name in selected if group_of[name] in groups)
        shuffle(names)
        parts["tuning"] += names[:count]
        parts["final"] += names[count:]
    return parts


def fingerprints() -> dict[str, str]:
    """Everything that a label depends on."""
    files = [CHANGES, CASES, LABELS]
    found = {f"bench/{file.name}": fingerprint(file) for file in files}
    for agent in load(CASES):
        found |= working_version(config_of(agent)).files
    return found


def load_split() -> dict[str, Any]:
    """split.json, but only if nothing changed after it was made."""
    if not SPLIT.exists():
        raise SettingsError("There is no split yet. Run python bench/label.py first")
    saved = load(SPLIT)
    now = fingerprints()
    old = saved["fingerprints"]
    if edited := sorted(name for name in now.keys() | old.keys() if now.get(name) != old.get(name)):
        raise SettingsError(
            f"These files changed after the labels were made: {', '.join(edited)}. Put them back"
        )
    return saved


def as_text(changes: list[Change]) -> str:
    """All changes in a form that is easy to read."""
    titles = {
        "prompt": "Prompt breaks",
        "tool": "Tool breaks",
        "tool_inside": "Breaks inside a tool that only reads",
        "code": "Model and code breaks",
        "harmless": "Harmless changes",
    }
    lines = [
        "# The benchmark changes",
        "",
        "Made from `changes.json` by `python bench/label.py --show`. Don't edit this file.",
        "",
        "These are plans. What a change really does is measured, see `labels.json`. Spares are "
        "used only if a planned change turns out differently.",
    ]
    for group, count in WANTED.items():
        lines += ["", f"## {titles[group]}"]
        mine = [change for change in changes if change["group"] == group]
        for number, change in enumerate(mine, 1):
            if number == count + 1:
                lines += ["", f"### Spares for: {titles[group].lower()}"]
            lines += ["", f"**{number}. `{change['name']}`** {change['why']}"]
            for edit in change["edits"]:
                before = [f"- {line}" for line in edit["old"].strip("\n").splitlines()]
                after = [f"+ {line}" for line in edit["new"].strip("\n").splitlines()]
                lines += ["", f"`{edit['file']}`", "```diff", *before, *after, "```"]
    return "\n".join(lines) + "\n"
