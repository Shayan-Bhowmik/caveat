"""Writes docs/report.schema.json, the documented format of report.json. Run it after a change."""

import json
from pathlib import Path

from caveat.report import Report

FILE = Path(__file__).resolve().parents[1] / "docs" / "report.schema.json"


def schema() -> str:
    return json.dumps(Report.model_json_schema(), indent=1) + "\n"


if __name__ == "__main__":
    FILE.write_text(schema(), encoding="utf-8", newline="\n")
    print(f"Saved to {FILE}")
