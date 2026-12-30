"""Follows the Get started page word for word, in a fresh clone, and keeps what it printed.

    python scripts/first_run.py    writes bench/results/first_run.json. Takes a few minutes

The commands come from web/data/start.json, which the page shows too. Any command that fails stops
the check. The clone is what is on GitHub, so push changes to the tool first. The model and its
server are linked from this folder and not downloaded again, so no download is timed.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
START = ROOT / "web" / "data" / "start.json"
RESULT = ROOT / "bench" / "results" / "first_run.json"
PLACE = ROOT / ".cache" / "first-run"
MARK = "::caveat-step::"
BLOCKED = "caveat test"  # The page breaks the agent, so this must end with Block.


def commands() -> list[str]:
    steps = json.loads(START.read_text(encoding="utf-8"))["steps"]
    return [command for step in steps for command in step["commands"]]


def script(wanted: list[str]) -> str:
    """One Bash session, as a reader would have it. It stops at the first surprise."""
    lines = []
    for command in wanted:
        right = 1 if command == BLOCKED else 0
        lines += ["start=$EPOCHREALTIME", command, "code=$?"]
        lines += [f'printf "\\n{MARK} %s %s %s\\n" "$code" "$start" "$EPOCHREALTIME"']
        lines += [f'[ "$code" = {right} ] || exit 9']
        if command == "cd caveat":  # Not on the page: use the files that are already here.
            lines += [f'cp -rl "{ROOT.as_posix()}/models" .', "mkdir -p .tools"]
            lines += [f'cp -rl "{ROOT.as_posix()}/.tools/llama" .tools/']
    return "\n".join(lines) + "\n"


def clean(text: str) -> list[str]:
    """What stays on the screen, without colours, progress bars and this PC's folders."""
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)
    for folder in (PLACE.as_posix(), str(PLACE)):
        text = text.replace(folder, "~")
    lines = [line.split("\r")[-1].rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n").split("\n") if any(lines) else []


def parse(output: str, wanted: list[str]) -> list[dict[str, Any]]:
    found, rest = [], output
    for command in wanted:
        match = re.search(rf"\r?\n{MARK} (\d+) ([\d.]+) ([\d.]+)\r?\n", rest)
        if not match:
            raise SystemExit(f"'{command}' never finished. The end of the output:\n{rest[-1500:]}")
        code, start, end = match.groups()
        step = {"command": command, "exit": int(code), "seconds": round(float(end) - float(start))}
        found.append(step | {"output": clean(rest[: match.start()])})
        rest = rest[match.end() :]
    return found


def fresh_environment() -> dict[str, str]:
    """Nothing that this folder's env.sh has set."""
    root = ROOT.as_posix().lower()
    kept = {
        name: value
        for name, value in os.environ.items()
        if name not in ("CAVEAT", "VIRTUAL_ENV") and not name.startswith(("PIP_", "PYTHON"))
    }
    folders = os.environ["PATH"].split(os.pathsep)
    kept["PATH"] = os.pathsep.join(
        f for f in folders if not Path(f).as_posix().lower().startswith(root)
    )
    return kept


def main() -> None:
    wanted = commands()
    if PLACE.exists():
        raise SystemExit(f"{PLACE} is left from an earlier check. Delete it and try again")
    PLACE.mkdir(parents=True)
    done = subprocess.run(
        [shutil.which("bash") or "bash", "-c", script(wanted)],
        cwd=PLACE,
        env=fresh_environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    output = done.stdout.decode("utf-8", errors="replace")
    log = ROOT / ".cache" / "first-run.log"
    log.write_text(output, encoding="utf-8")
    steps = parse(output, wanted)
    if done.returncode:
        raise SystemExit(f"'{wanted[-1]}' failed. The whole output is in {log}")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=PLACE / "caveat", capture_output=True, text=True
    ).stdout.strip()
    found = {"date": date.today().isoformat(), "commit": commit, "downloads_timed": False}
    text = json.dumps(found | {"steps": steps}, indent=1, ensure_ascii=False) + "\n"
    RESULT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Every command worked. Saved to {RESULT}", file=sys.stderr)


if __name__ == "__main__":
    main()
