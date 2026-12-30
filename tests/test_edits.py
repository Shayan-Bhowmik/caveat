"""Splitting a change into edits, and building agents with only some of them."""

import json
import random
from pathlib import Path

import pytest

from caveat.edits import compose, split, split_text, syntax_problem
from caveat.mix import CantRun, mix
from caveat.settings import SettingsError
from caveat.versions import open_version

ROOT = Path(__file__).parents[1]
CONFIG = """[agent]
name = "demo"
run = "demo.agent:run"
cases = "demo/cases.json"
rules = "demo/rules.toml"
files = ["demo"]

[tools]
read = "reads"
"""
AGENT = '''"""A small agent."""
from demo.tools import TOOLS

TEMPERATURE = 0.7
PROMPT = """You help customers.
1. Read the policy.
2. Pay the refund.
3. Send a message."""


def run(session, case):
    limit = 5
    for _ in range(limit):
        session.model.chat(PROMPT, TOOLS, temperature=TEMPERATURE)
'''
TOOLS = """TOOLS = [
    {
        "name": "read",
        "description": "Read the policy.",
        "fields": {"category": {"type": "string", "description": "Kind of item."}},
    },
    dict(name="pay", description="Pay money " "back.", most=100),
]
"""
FILES = {
    "caveat.toml": CONFIG,
    "demo/agent.py": AGENT,
    "demo/tools.py": TOOLS,
    "demo/notes.txt": "one\ntwo\nthree\n",
    "demo/cases.json": '[{"name": "one", "expected": 1}]',
    "demo/rules.toml": "",
}


def write(folder, files):
    for name, text in files.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text if isinstance(text, bytes) else text.encode())
    return open_version(folder, Path("caveat.toml"))


@pytest.fixture
def change(tmp_path):
    """Makes a change from the small agent. Each argument is a list of (file, old, new)."""

    def make(*replacements, extra=None):
        files = dict(FILES)
        for name, old, new in replacements:
            assert files[name].count(old) == 1
            files[name] = files[name].replace(old, new)
        files |= extra or {}
        return split(write(tmp_path / "old", FILES), write(tmp_path / "new", files))

    return make


def shown(edits):
    return [(edit.kind, edit.line, edit.before, edit.after) for edit in edits]


def contents(folder):
    return {f.relative_to(folder): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


# Splitting


def random_change(rng, lines):
    """Edits, adds, removes, moves and repeats lines, often next to each other."""
    lines = list(lines)
    for _ in range(rng.randint(1, 8)):
        at = rng.randrange(len(lines) + 1)
        action = rng.choice(["edit", "add", "remove", "blank", "move", "join"])
        if action in ("add", "blank") or not lines:
            lines.insert(at, "" if action == "blank" else f"new {rng.randrange(99)} Zoë \u2028 x")
            continue
        at = min(at, len(lines) - 1)
        if action == "edit":
            words = lines[at].split(" ")
            words[rng.randrange(len(words))] = rng.choice(["'x'", "7", "never", '"""', "\f"])
            lines[at] = " ".join(words)
        elif action == "remove":
            del lines[at]
        elif action == "move":
            lines.insert(rng.randrange(len(lines)), lines.pop(at))
        else:
            lines[at : at + 2] = ["".join(lines[at : at + 2])]
    return lines


@pytest.mark.parametrize("name", ["a.txt", "a.py", "a.toml", "a.json"])
def test_all_edits_give_the_new_text_and_none_the_old(name):
    sources = [AGENT, TOOLS, CONFIG, json.dumps({"a": [1, {"description": "x"}]}, indent=1), ""]
    for seed in range(400):
        rng = random.Random(seed)
        before = rng.choice(sources)
        after = "\n".join(random_change(rng, before.split("\n")))
        for old, new in ((before, after), (after, before)):
            edits = split_text(name, old, new)
            assert compose(old, edits) == new, seed
            assert compose(old, []) == old
            assert bool(edits) == (old != new)
            assert len(set(edits)) == len(edits)


def test_any_mix_has_exactly_the_chosen_edits():
    """Every line is different here, so each edit can be found again in the result."""
    for seed in range(400):
        rng = random.Random(seed)
        before = [f"{n} old {rng.random()}" for n in range(12)]
        after = []
        for n, line in enumerate(before):
            what = rng.choice(["keep", "edit", "remove", "add"])
            after += {
                "keep": [line],
                "edit": [f"{line} edited"],
                "remove": [],
                "add": [line, f"added {n} zzz"],
            }[what]
        edits = split_text("a.txt", "\n".join(before), "\n".join(after))
        chosen = [edit for edit in edits if rng.random() < 0.5]
        result = compose("\n".join(before), chosen).split("\n")
        for edit in edits:
            for line in (edit.after or "").split("\n"):
                assert not line or (line in result) == (edit in chosen), seed
            for line in (edit.before or "").split("\n"):
                assert not line or (line in result) == (edit not in chosen), seed
        touched = {line for edit in edits for line in (edit.before or "").split("\n")}
        assert [line for line in result if line in before and line not in touched] == [
            line for line in before if line not in touched
        ]


def test_neighbouring_prompt_lines_are_separate_edits():
    before = "Rules:\n1. Read the policy first.\n2. Pay the refund.\n3. Say goodbye."
    after = "Rules:\n1. Read the policy.\n2. Pay the refund at once.\n2b. Be kind.\n3. Say goodbye."
    first, second, added = edits = split_text("prompt.txt", before, after)
    assert shown(edits) == [
        ("prompt", 2, "1. Read the policy first.", "1. Read the policy."),
        ("prompt", 3, "2. Pay the refund.", "2. Pay the refund at once."),
        ("prompt", 4, None, "2b. Be kind."),
    ]
    only = compose(before, [first, added])
    assert only == before.replace(" first", "").replace("refund.\n", "refund.\n2b. Be kind.\n")
    assert compose(before, [second]) == before.replace("refund.", "refund at once.")


def test_a_line_added_at_the_end_never_sticks_to_the_last_one():
    for before, after in (("a line\nlast one", "a line\nlast one!\nnew"), ("x", "x\n\ny")):
        for edit in split_text("a.txt", before, after):
            assert set(compose(before, [edit]).split("\n")) <= {*before.split("\n"), edit.after} | {
                *(edit.after or "").split("\n")
            }


def test_an_empty_line_is_not_an_edit_of_its_own():
    assert len(split_text("a.txt", "one\nend", "one\n\nnew rule\n\nend")) == 1


def test_descriptions_and_settings_in_code_are_separate():
    after = (
        TOOLS.replace("Read the policy.", "Look at the policy.")
        .replace("Kind of item.", "The category.")
        .replace('"Pay money " "back."', '"Give money " "back " "now."')
        .replace("most=100", "most=50")
    )
    edits = split_text("tools.py", TOOLS, after)
    assert shown(edits) == [
        ("tool description", 4, '"Read the policy."', '"Look at the policy."'),
        ("tool description", 5, '"Kind of item."', '"The category."'),
        ("tool description", 7, '"Pay money " "back."', '"Give money " "back " "now."'),
        ("setting", 7, "100", "50"),
    ]
    for edit in edits:
        assert syntax_problem("tools.py", compose(TOOLS, [edit])) is None
        assert compose(TOOLS, [edit]) == TOOLS.replace(edit.before, edit.after)


def test_a_prompt_inside_code_is_split_by_line():
    after = (
        AGENT.replace("You help", "You always help")
        .replace("1. Read the policy.", "1. Read the whole policy.")
        .replace("3. Send a message.", "3. Send one message.\n4. Stop.")
        .replace("0.7", "0.2")
    )
    edits = split_text("agent.py", AGENT, after)
    # The last line and its closing quotes can't be split: half of that isn't Python.
    assert [(edit.kind, edit.line) for edit in edits] == [
        ("setting", 4),
        ("prompt", 5),
        ("prompt", 6),
        ("prompt", 8),
    ]
    for edit in edits:
        assert syntax_problem("agent.py", compose(AGENT, [edit])) is None


def test_code_that_changed_together_is_one_edit():
    after = AGENT.replace("    limit = 5\n    for _ in range(limit):", "    while True:")
    (edit,) = split_text("agent.py", AGENT, after)
    assert (edit.kind, edit.line, edit.after) == ("code", 12, "    while True:")
    comment = AGENT.replace("limit = 5", "limit = 6  # more")
    assert [edit.kind for edit in split_text("agent.py", AGENT, comment)] == ["code"]


def test_settings_and_the_model():
    after = CONFIG.replace('"reads"', '"fake"') + '\n[model]\nname = "Qwen3.5-2B"\n'
    edits = split_text("caveat.toml", CONFIG, after, is_config=True)
    assert [edit.kind for edit in edits] == ["setting", "model"]
    assert edits[1].after.strip() == '[model]\nname = "Qwen3.5-2B"'


def test_json_lines_that_need_each_other_stay_together():
    before = json.dumps({"description": "Pays.", "most": 5}, indent=1)
    after = json.dumps({"description": "Pays back.", "most": 5, "least": 1}, indent=1)
    edits = split_text("tool.json", before, after)
    assert [edit.kind for edit in edits] == ["tool description", "setting"]
    for edit in edits:
        json.loads(compose(before, [edit]))


# Building


def test_mixes_are_built_apart_and_nothing_else_is_touched(tmp_path, change):
    made = change(
        ("demo/notes.txt", "two", "zwei"),
        ("demo/agent.py", "0.7", "0.1"),
        ("demo/cases.json", "1}", "2}"),
        ("caveat.toml", '"reads"', '"fake"'),
        extra={"demo/data.bin": b"\xff\x00", "demo/extra/more.txt": "x"},
    )
    kinds = {edit.file: edit.kind for edit in made.edits}
    assert kinds["demo/cases.json"] == "test"
    assert kinds["demo/data.bin"] == kinds["demo/extra/more.txt"] == "file"
    before = contents(tmp_path)
    assert mix(made, [], tmp_path / "none", tmp_path).files == made.old.files
    assert mix(made, made.edits, tmp_path / "all", tmp_path).files == made.new.files
    for n, edit in enumerate(made.edits):
        one = mix(made, [edit], tmp_path / f"one{n}", tmp_path)
        changed = {f for f in one.files if one.files[f] != made.old.files.get(f)}
        assert changed == {edit.file}
    after = contents(tmp_path)
    assert {file: after[file] for file in before} == before
    assert {file.parts[0] for file in after.keys() - before.keys()} == {
        "none",
        "all",
        *(f"one{n}" for n in range(len(made.edits))),
    }


def test_random_changes_of_whole_agents(tmp_path):
    for seed in range(60):
        rng = random.Random(seed)
        files = dict(FILES)
        for name in ("demo/agent.py", "demo/tools.py", "demo/notes.txt"):
            if rng.random() < 0.7:
                files[name] = "\n".join(random_change(rng, files[name].split("\n")))
            if rng.random() < 0.3:
                files[name] = files[name].replace("\n", "\r\n")
        if rng.random() < 0.3:
            files["demo/added.txt"] = "x"
        if rng.random() < 0.3:
            del files["demo/notes.txt"]
        place = tmp_path / str(seed)
        made = split(write(place / "old", FILES), write(place / "new", files))
        assert mix(made, [], place / "none", tmp_path).files == made.old.files
        assert mix(made, made.edits, place / "all", tmp_path).files == made.new.files
        for edit in made.edits:  # The bytes are the same too, wherever something was edited.
            assert (place / "all" / edit.file).exists() == (place / "new" / edit.file).exists()
            if edit.file in files:
                want = (place / "new" / edit.file).read_bytes()
                assert (place / "all" / edit.file).read_bytes() == want


def test_half_a_code_change_cant_run(tmp_path, change):
    made = change(
        ("demo/agent.py", "    limit = 5\n", "    most = 5\n"),
        ("demo/agent.py", "        session.model", "        print(most)\n        session.model"),
        ("demo/agent.py", "range(limit)", "range(5)"),
        ("demo/agent.py", "import TOOLS\n", "import TOOLS, helper\n"),
        ("demo/tools.py", "TOOLS = [", "def helper():\n    pass\n\n\nTOOLS = ["),
        ("demo/notes.txt", "two", "zwei"),
    )
    by_file = {}
    for edit in made.edits:
        by_file.setdefault(edit.file, []).append(edit)
    imported, body = by_file["demo/agent.py"]
    (helper,), (note,) = by_file["demo/tools.py"], by_file["demo/notes.txt"]
    with pytest.raises(CantRun, match="cannot import name 'helper'"):
        mix(made, [imported], tmp_path / "a", tmp_path)
    for n, runs in enumerate(([helper], [helper, imported], [body], [note, body, helper])):
        mix(made, runs, tmp_path / f"runs{n}", tmp_path)


def test_loading_a_mix_cant_do_anything_real(tmp_path, change):
    real = tmp_path / "real.txt"
    made = change(
        ("demo/agent.py", "TEMPERATURE = 0.7\n", f"open({real.as_posix()!r}, 'w')\n"),
        ("demo/notes.txt", "two", "zwei"),
    )
    action = next(edit for edit in made.edits if edit.file == "demo/agent.py")
    with pytest.raises(CantRun, match="tried to change the file"):
        mix(made, [action], tmp_path / "mixed", tmp_path)
    assert not real.exists()


def test_a_name_whose_edit_is_missing_cant_run(tmp_path, change):
    made = change(
        ("demo/agent.py", "TEMPERATURE = 0.7\n", "TEMPERATURE = 0.7\nMOST = 9\n"),
        ("demo/agent.py", "range(limit)", "range(MOST)"),
    )
    constant, use = made.edits
    with pytest.raises(CantRun, match="demo/agent.py uses MOST, which doesn't exist"):
        mix(made, [use], tmp_path / "use", tmp_path)
    mix(made, [constant], tmp_path / "constant", tmp_path)


def test_a_mix_that_cant_be_read_cant_run(tmp_path):
    """The two brackets belong together, but the lines between them didn't change."""
    old = write(tmp_path / "old", FILES | {"demo/data.json": '{"a": [\n1,\n2\n]}'})
    new = write(tmp_path / "new", FILES | {"demo/data.json": '{"a": {"b": [\n1,\n2\n]}}'})
    made = split(old, new)
    assert len(made.edits) == 2
    for n, edit in enumerate(made.edits):
        with pytest.raises(CantRun, match="demo/data.json can't be read"):
            mix(made, [edit], tmp_path / f"half{n}", tmp_path)


def test_a_moved_settings_file_and_a_used_folder_are_refused(tmp_path, change):
    made = change(("demo/notes.txt", "two", "zwei"))
    with pytest.raises(FileExistsError):
        mix(made, [], tmp_path / "new", tmp_path)
    write(tmp_path / "new", {"demo/other.toml": CONFIG})
    moved = open_version(tmp_path / "new", Path("demo/other.toml"))
    with pytest.raises(SettingsError, match="The settings file moved"):
        split(made.old, moved)


def test_the_practice_changes_are_one_edit_each():
    changes = json.loads((ROOT / "bench" / "practice.json").read_text(encoding="utf-8"))
    kinds = {}
    for change in changes:
        text = (ROOT / "agents" / "refund" / change["file"]).read_text(encoding="utf-8")
        after = text.replace(change["old"], change["new"])
        (edit,) = split_text(change["file"], text, after)
        kinds[change["name"]] = edit.kind
        assert compose(text, [edit]) == after
    assert kinds["lower_temperature"] == kinds["fewer_steps"] == "setting"
    assert kinds["fixed_window"] == "prompt"


def test_a_mix_of_the_refund_agent_can_run(tmp_path):
    config = Path("agents/refund/caveat.toml")
    old = open_version(ROOT, config).copy_to(tmp_path / "old")
    old.copy_to(tmp_path / "new")
    for name, before, after in (
        ("agent.py", "TEMPERATURE = 0.7", "TEMPERATURE = 0.6"),
        ("tools.py", "by its number", "by its order number"),
    ):
        file = tmp_path / "new" / "agents" / "refund" / name
        file.write_text(file.read_text(encoding="utf-8").replace(before, after), encoding="utf-8")
    made = split(old, open_version(tmp_path / "new", config))
    assert len(made.edits) == 2
    one = mix(made, made.edits[:1], tmp_path / "one", tmp_path)
    assert one.files != old.files and one.files != made.new.files
