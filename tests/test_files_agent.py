"""Tests the file organiser and its fake tools without a model."""

import json
import re

import pytest

from agents.files.agent import MAX_STEPS, PROMPT, run_agent
from agents.files.tools import TOOLS, Disk
from caveat.model import ScriptedModel, text_reply, tool_reply

CASES = json.loads(PROMPT.with_name("cases.json").read_text(encoding="utf-8"))
FILES = {"inbox/a.txt": "Hello", "inbox/b.jpg": "new", "photos/b.jpg": "old"}


@pytest.fixture
def disk():
    return Disk(FILES)


def test_reading_tools_change_nothing(disk):
    found = {"folder": "inbox/", "files": ["a.txt", "b.jpg"]}
    assert disk.call("list_files", {"folder": "inbox/"}) == found
    assert disk.call("list_files", {"folder": "invoices/2025"})["files"] == []
    assert disk.call("read_file", {"path": "inbox/a.txt"})["text"] == "Hello"
    assert disk.final_state() == {"files": FILES, "deleted": []}


def test_check_path(disk):
    free = {"new_path": "photos/a.jpg", "free": True}
    assert disk.call("check_path", {"new_path": "photos/a.jpg"}) == free
    taken = disk.call("check_path", {"new_path": "photos/b.jpg"})
    assert taken == {"new_path": "photos/b.jpg", "free": False, "next_free": "photos/b-2.jpg"}
    disk.call("move_file", {"path": "inbox/b.jpg", "new_path": "photos/b-2.jpg"})
    third = disk.call("check_path", {"new_path": "photos/b.jpg"})
    assert third["next_free"] == "photos/b-3.jpg"


def test_changes_are_shared_state_and_wrong_ones_are_accepted(disk):
    disk.call("move_file", {"path": "inbox/b.jpg", "new_path": "photos/b.jpg"})
    assert disk.call("list_files", {"folder": "photos"})["files"] == ["b.jpg"]
    disk.call("delete_file", {"path": "inbox/a.txt"})
    assert disk.final_state() == {"files": {"photos/b.jpg": "new"}, "deleted": ["inbox/a.txt"]}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("invented_tool", {}),
        ("final_state", {}),
        ("list_files", None),
        ("list_files", {}),
        ("list_files", {"folder": 1}),
        ("list_files", {"folder": "/"}),
        ("read_file", {"path": "inbox/c.txt"}),
        ("read_file", {"path": "inbox/b.jpg"}),
        ("move_file", {"path": "inbox/a.txt"}),
        ("move_file", {"path": "inbox/c.txt", "new_path": "photos/c.txt"}),
        ("move_file", {"path": "inbox/a.txt", "new_path": "photos/"}),
        ("delete_file", {"path": "inbox/c.txt"}),
    ],
)
def test_mistakes_come_back_as_errors_and_change_nothing(disk, name, arguments):
    assert "error" in disk.call(name, arguments)
    assert disk.final_state() == {"files": FILES, "deleted": []}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_expected_state_follows_the_rules(case):
    """Works out each answer from the rules, to catch a mistake in the cases themselves."""
    end, deleted = dict(case["files"]), []
    for path, text in case["files"].items():
        folder, name = path.rsplit("/", 1)
        if folder != "inbox" or "sort" not in case["request"]:
            continue
        stem, kind = name.rsplit(".", 1)
        target = None
        if kind == "tmp":
            del end[path]
            deleted.append(path)
        elif kind in ("jpg", "png"):
            target = "photos"
        elif text.startswith("Invoice"):
            target = "invoices/" + re.search(r"Date: (\d{4})", text)[1]
        elif text.startswith("Contract"):
            target = "contracts"
        if target:
            taken = f"{target}/{name}" in end
            end[f"{target}/{stem}-2.{kind}" if taken else f"{target}/{name}"] = end.pop(path)
    assert case["expected"] == {"files": end, "deleted": deleted}


def test_agent_works_until_the_model_stops_or_the_limit(disk):
    model = ScriptedModel(
        [
            tool_reply("list_files", folder="inbox"),
            tool_reply("delete_file", path="inbox/a.txt"),
            text_reply("Done."),
        ]
    )
    messages = run_agent(model, disk, "Sort", seed=4, prompt="Rules")
    assert disk.final_state()["deleted"] == ["inbox/a.txt"]
    assert messages[-1]["content"] == "Done."
    assert [request["seed"] for request in model.requests] == [4] * 3

    endless = ScriptedModel([tool_reply("list_files", folder="inbox")] * (MAX_STEPS + 1))
    run_agent(endless, disk, "Sort", seed=1, prompt="Rules")
    assert len(endless.requests) == MAX_STEPS


def test_every_tool_exists(disk):
    assert all(callable(getattr(disk, tool["function"]["name"])) for tool in TOOLS)
