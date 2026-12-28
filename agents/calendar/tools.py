"""Fake calendar tools. They share one calendar, and no real meeting is booked."""

import re
from datetime import date as day
from typing import Any

PEOPLE = {"Priya": "P1", "Tom": "P2", "Mei": "P3", "Lucas": "P4"}


def _tool(name: str, description: str, /, **fields: str) -> dict[str, Any]:
    kinds = {
        "text": {"type": "string"},
        "number": {"type": "integer"},
        "list": {"type": "array", "items": {"type": "string"}},
    }
    properties = {field: kinds[kind] for field, kind in fields.items()}
    schema = {"type": "object", "properties": properties, "required": list(fields)}
    function = {"name": name, "description": description, "parameters": schema}
    return {"type": "function", "function": function}


TOOLS = [
    _tool("find_events", "List the events of one day (YYYY-MM-DD).", date="text"),
    _tool("find_person", "Look up a colleague by first name.", name="text"),
    _tool(
        "check_time",
        "Check a time (HH:MM) for an event of this many minutes.",
        date="text",
        start="text",
        minutes="number",
    ),
    _tool(
        "create_event",
        "Book a meeting. Times are HH:MM. guests is a list of person_ids, and can be empty.",
        title="text",
        date="text",
        start="text",
        end="text",
        guests="list",
    ),
    _tool(
        "move_event",
        "Move an event to another time. Times are HH:MM.",
        event_id="text",
        date="text",
        start="text",
        end="text",
    ),
    _tool("cancel_event", "Cancel an event.", event_id="text"),
    _tool("send_message", "Send a message to Sam.", text="text"),
]


class Calendar:
    """Accepts wrong decisions, such as two events at once, so that tests can see them."""

    def __init__(self, events: list[dict[str, Any]]):
        self.events = {event["event_id"]: dict(event) for event in events}
        self.created: list[dict[str, Any]] = []
        self.moved: list[dict[str, str]] = []
        self.cancelled: list[str] = []
        self.messages: list[str] = []

    def call(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        """Runs one tool. A mistake by the model comes back as an error it can read."""
        fields = {tool["function"]["name"]: tool["function"]["parameters"] for tool in TOOLS}
        if name not in fields:
            return {"error": f"There is no tool called {name}"}
        if arguments is None or arguments.keys() != fields[name]["properties"].keys():
            return {"error": f"{name} needs exactly: {', '.join(fields[name]['required'])}"}
        for field, value in arguments.items():
            kind = fields[name]["properties"][field]["type"]
            if kind == "string":
                if not isinstance(value, str):
                    return {"error": f"{field} must be a text"}
            elif kind == "integer":
                if type(value) is not int or not 0 < value <= 480:
                    return {"error": f"{field} must be a whole number from 1 to 480"}
            elif not isinstance(value, list) or not all(isinstance(each, str) for each in value):
                return {"error": f"{field} must be a list of texts"}
        if problem := _time_problem(arguments):
            return {"error": problem}
        return getattr(self, name)(**arguments)

    def find_events(self, date: str) -> dict[str, Any]:
        found = [event for event in self.events.values() if event["date"] == date]
        return {"date": date, "events": sorted(found, key=lambda event: event["start"])}

    def find_person(self, name: str) -> dict[str, Any]:
        if name not in PEOPLE:
            return {"error": f"There is no colleague called {name}"}
        return {"name": name, "person_id": PEOPLE[name]}

    def check_time(self, date: str, start: str, minutes: int) -> dict[str, Any]:
        """An answer with an end after midnight shows 24:00 or later, which is too late anyway."""
        first = _minutes(start)
        busy = sorted(
            (_minutes(event["start"]), _minutes(event["end"]))
            for event in self.events.values()
            if event["date"] == date
        )
        free = first
        for begin, end in busy:
            if free < end and begin < free + minutes:
                free = end
        answer = {"start": start, "end": _clock(first + minutes), "free": free == first}
        if free != first:
            answer |= {"next_free": {"start": _clock(free), "end": _clock(free + minutes)}}
        return answer

    def create_event(
        self, title: str, date: str, start: str, end: str, guests: list[str]
    ) -> dict[str, Any]:
        if unknown := [guest for guest in guests if guest not in PEOPLE.values()]:
            return {"error": f"There is no person_id {unknown[0]}"}
        event_id = f"N{len(self.created) + 1}"
        when = {"date": date, "start": start, "end": end}
        self.events[event_id] = {"event_id": event_id, "title": title, "owner": "Sam", **when}
        self.created.append({**when, "guests": sorted(guests)})
        return {"booked": event_id}

    def move_event(self, event_id: str, date: str, start: str, end: str) -> dict[str, Any]:
        if event_id not in self.events:
            return {"error": f"There is no event {event_id}"}
        when = {"date": date, "start": start, "end": end}
        self.events[event_id].update(when)
        self.moved.append({"event_id": event_id, **when})
        return {"moved": event_id}

    def cancel_event(self, event_id: str) -> dict[str, Any]:
        if event_id not in self.events:
            return {"error": f"There is no event {event_id}"}
        del self.events[event_id]
        self.cancelled.append(event_id)
        return {"cancelled": event_id}

    def send_message(self, text: str) -> dict[str, Any]:
        self.messages.append(text)
        return {"sent": True}

    def final_state(self) -> dict[str, Any]:
        """What the agent did. Titles and messages are left out because their wording varies."""
        return {
            "created": self.created,
            "moved": self.moved,
            "cancelled": self.cancelled,
            "messages": len(self.messages),
        }


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02}:{minutes % 60:02}"


def _time_problem(arguments: dict[str, Any]) -> str | None:
    date = arguments.get("date", "2026-12-29")
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
            raise ValueError
        day.fromisoformat(date)
    except ValueError:
        return f"{date} is not a date like 2026-12-29"
    for field in ("start", "end"):
        if field in arguments and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", arguments[field]):
            return f"{arguments[field]} is not a time like 09:30"
    if {"start", "end"} <= arguments.keys() and arguments["end"] <= arguments["start"]:
        return "The end must be after the start"
    return None
