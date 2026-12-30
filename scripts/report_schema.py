"""Writes the documented format of report.json. Run it after a change.

The API has its own copy, because Render only sees the api folder.
"""

import json
from pathlib import Path

from caveat.report import Report

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs" / "report.schema.json"
COPY = ROOT / "api" / "report.schema.json"


def schema() -> str:
    return json.dumps(Report.model_json_schema(), indent=1) + "\n"


if __name__ == "__main__":
    for file in (FILE, COPY):
        file.write_text(schema(), encoding="utf-8", newline="\n")
        print(f"Saved to {file}")
