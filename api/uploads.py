"""Decides whether an upload is a real Caveat report."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

LARGEST = 500_000  # Bytes. Reports of the sample agents have about 35,000.

# Made from the package by scripts/report_schema.py. Render only sees this folder.
SCHEMA = json.loads(Path(__file__).with_name("report.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


class BadReport(Exception):
    """Its text is shown to the person who uploaded."""


def check(body: bytes) -> tuple[dict[str, Any], datetime]:
    """The report, and when it was tested."""
    try:
        report = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):  # Too deep is as broken as a missing bracket.
        raise BadReport(
            "This is not valid JSON. Upload the report.json of 'caveat report'"
        ) from None
    if problem := next(VALIDATOR.iter_errors(report), None):
        place = "/".join(str(part) for part in problem.absolute_path) or "the report"
        raise BadReport(f"This is not a Caveat report. In {place[:100]}: {problem.message[:200]}")
    report = _storable(report)
    if not 1 <= len(report["agent"].strip()) <= 200:
        raise BadReport("The name of the agent must have 1 to 200 characters")
    return report, _tested(report["tested"])


def _storable(value: Any) -> Any:
    """Postgres can't store the zero character or half of an emoji."""
    if isinstance(value, dict):
        return {name: _storable(inner) for name, inner in value.items()}
    if isinstance(value, list):
        return [_storable(inner) for inner in value]
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode().replace("\0", "\ufffd")
    return value


def _tested(text: str) -> datetime:
    try:
        tested = datetime.fromisoformat(text)
    except ValueError:
        raise BadReport("'tested' must be a date and time, like 2026-12-30T12:00:00Z") from None
    if tested.tzinfo is None:
        tested = tested.replace(tzinfo=UTC)
    # A day of room, because clocks differ.
    if not datetime(2026, 1, 1, tzinfo=UTC) <= tested <= datetime.now(UTC) + timedelta(days=1):
        raise BadReport("The date in 'tested' can't be right. Check the clock of your computer")
    return tested
