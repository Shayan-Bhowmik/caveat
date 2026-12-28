"""Tests the calendar assistant and its fake tools without a model."""

import json
import re

import pytest

from agents.calendar.agent import MAX_STEPS, PROMPT, run_agent
from agents.calendar.tools import PEOPLE, TOOLS, Calendar
from caveat.model import ScriptedModel, text_reply, tool_reply

CASES = json.loads(PROMPT.with_name("cases.json").read_text(encoding="utf-8"))
DAY = "2026-12-29"
EVENT = {"event_id": "E1", "title": "Lunch", "owner": "Sam", "date": DAY}
EVENT |= {"start": "12:00", "end": "13:00"}
NOTHING = {"created": [], "moved": [], "cancelled": [], "messages": 0}
NEW = {"title": "Talk", "date": DAY, "start": "12:00", "end": "12:30", "guests": ["P2", "P1"]}
MOVE = {"event_id": "E1", "date": DAY, "start": "09:00", "end": "10:00"}


@pytest.fixture
def calendar():
    return Calendar([EVENT])


def test_reading_tools_change_nothing(calendar):
    assert calendar.call("find_events", {"date": DAY}) == {"date": DAY, "events": [EVENT]}
    assert calendar.call("find_events", {"date": "2026-12-30"})["events"] == []
    assert calendar.call("find_person", {"name": "Priya"}) == {"name": "Priya", "person_id": "P1"}
    assert calendar.final_state() == NOTHING


def test_changes_are_shared_state_and_wrong_ones_are_accepted(calendar):
    calendar.call("create_event", NEW)  # At the same time as lunch.
    assert [each["title"] for each in calendar.call("find_events", {"date": DAY})["events"]] == [
        "Lunch",
        "Talk",
    ]
    calendar.call("move_event", MOVE)
    assert calendar.call("find_events", {"date": DAY})["events"][0]["start"] == "09:00"
    calendar.call("cancel_event", {"event_id": "E1"})
    calendar.call("send_message", {"text": "Hello"})
    when = {"date": DAY, "start": "12:00", "end": "12:30"}
    assert calendar.final_state() == {
        "created": [when | {"guests": ["P1", "P2"]}],  # In a fixed order, and without the title.
        "moved": [MOVE],
        "cancelled": ["E1"],
        "messages": 1,
    }
    assert EVENT["start"] == "12:00"  # The case itself stays the same for the next run.


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("invented_tool", {}),
        ("final_state", {}),
        ("find_events", None),
        ("find_events", {"date": "tomorrow"}),
        ("find_events", {"date": "20261229"}),
        ("find_events", {"date": "2026-02-30"}),
        ("find_person", {"name": "Olga"}),
        ("create_event", {"title": "Talk"}),
        ("create_event", NEW | {"guests": "P1"}),
        ("create_event", NEW | {"guests": [1]}),
        ("create_event", NEW | {"guests": ["P9"]}),
        ("create_event", NEW | {"start": "9:00"}),
        ("create_event", NEW | {"start": "25:00"}),
        ("create_event", NEW | {"end": "12:00"}),
        ("move_event", MOVE | {"event_id": "E9"}),
        ("cancel_event", {"event_id": "E9"}),
        ("check_time", {"date": DAY, "start": "12:00", "minutes": 0}),
        ("check_time", {"date": DAY, "start": "12:00", "minutes": "30"}),
        ("check_time", {"date": DAY, "start": "12:00", "minutes": True}),
    ],
)
def test_mistakes_come_back_as_errors_and_change_nothing(calendar, name, arguments):
    assert "error" in calendar.call(name, arguments)
    assert calendar.final_state() == NOTHING


@pytest.mark.parametrize(
    ("start", "length", "end", "next_free"),
    [
        ("10:00", 120, "12:00", None),  # Touching is not overlapping.
        ("13:00", 30, "13:30", None),
        ("12:30", 30, "13:00", ("13:00", "13:30")),
        ("11:30", 60, "12:30", ("13:00", "14:00")),
        ("23:30", 60, "24:30", None),
    ],
)
def test_check_time(calendar, start, length, end, next_free):
    answer = calendar.call("check_time", {"date": DAY, "start": start, "minutes": length})
    expected = {"start": start, "end": end, "free": next_free is None}
    if next_free:
        expected["next_free"] = dict(zip(("start", "end"), next_free, strict=True))
    assert answer == expected
    assert calendar.final_state() == NOTHING


def test_check_time_skips_gaps_that_are_too_short():
    later = EVENT | {"event_id": "E2", "start": "13:15", "end": "14:00"}
    calendar = Calendar([later, EVENT])
    answer = calendar.call("check_time", {"date": DAY, "start": "12:00", "minutes": 30})
    assert answer["next_free"] == {"start": "14:00", "end": "14:30"}


def minutes(clock):
    hours, rest = clock.split(":")
    return int(hours) * 60 + int(rest)


def clock(count):
    return f"{count // 60:02}:{count % 60:02}"


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_expected_state_follows_the_rules(case):
    """Works out each answer from the rules, to catch a mistake in the cases themselves."""
    request, events = case["request"].removeprefix("Sam writes: "), case["events"]
    (date,) = re.findall(r"\d{4}-\d\d-\d\d", request)
    times = [minutes(each) for each in re.findall(r"\d\d:\d\d", request)]
    event = next((each for each in events if each["title"].lower() in request), None)
    expected = {"created": [], "moved": [], "cancelled": [], "messages": 1}
    fits = bool(times) and times[-1] >= 9 * 60

    if request.startswith("Cancel"):
        if event["owner"] == "Sam":
            expected["cancelled"] = [event["event_id"]]
    elif request.startswith("Move"):
        start = times[-1]
        end = start + minutes(event["end"]) - minutes(event["start"])
        taken = any(
            start < minutes(each["end"]) and minutes(each["start"]) < end
            for each in events
            if each is not event
        )
        assert not taken  # No case asks to move an event to a time that is taken.
        if event["owner"] == "Sam" and fits and end <= 17 * 60:
            when = {"date": date, "start": clock(start), "end": clock(end)}
            expected["moved"] = [{"event_id": event["event_id"], **when}]
    else:
        length = 60 if "1 hour" in request else 30
        guests = re.search(r"with (\w+)(?: and (\w+))?", request)
        names = [name for name in guests.groups() if name]
        start = times[0]
        if start + length <= 17 * 60 and fits and all(name in PEOPLE for name in names):
            while any(
                start < minutes(each["end"]) and minutes(each["start"]) < start + length
                for each in events
            ):
                start += 1
            assert start + length <= 17 * 60
            when = {"date": date, "start": clock(start), "end": clock(start + length)}
            ids = sorted(PEOPLE[name] for name in names)
            expected["created"] = [{**when, "guests": ids}]
    assert case["expected"] == expected


def test_agent_works_until_the_model_stops_or_the_limit(calendar):
    model = ScriptedModel(
        [
            tool_reply("find_events", date=DAY),
            tool_reply("cancel_event", event_id="E1"),
            text_reply('{"done": true}'),
        ]
    )
    messages = run_agent(model, calendar, "Cancel lunch", seed=4, prompt="Rules")
    assert calendar.final_state()["cancelled"] == ["E1"]
    assert messages[-1]["content"] == '{"done": true}'
    assert [request["seed"] for request in model.requests] == [4] * 3

    endless = ScriptedModel([tool_reply("find_events", date=DAY)] * (MAX_STEPS + 1))
    run_agent(endless, calendar, "Cancel lunch", seed=1, prompt="Rules")
    assert len(endless.requests) == MAX_STEPS


def test_every_tool_exists(calendar):
    assert all(callable(getattr(calendar, tool["function"]["name"])) for tool in TOOLS)
