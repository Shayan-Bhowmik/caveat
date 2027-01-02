"""Uploads a report. Apart from the user's own agent, nothing else in Caveat uses the internet."""

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from caveat.redact import Redactor
from caveat.report import Report

API = "https://caveat-ukdx.onrender.com"
SITE = "https://caveat-nine.vercel.app"
LARGEST = 500_000  # Bytes. The API refuses more.
WAIT = 90  # Seconds. The free server sleeps, and needs about a minute to wake up.
DATABASE_WAIT = 30
PAUSE = 2
TOKEN = re.compile(r"cav_[A-Za-z0-9_-]{43}")
NEW_TOKEN = f"Create one at {SITE}/account, then run 'caveat login'"


class ShareError(Exception):
    """The message says what happened and what to do next."""


def _file() -> Path:
    return Path.cwd() / ".caveat" / "credentials"


def save_token(token: str) -> Path:
    if not TOKEN.fullmatch(token):
        raise ShareError(f"This is not an upload token. It starts with cav_. {NEW_TOKEN}")
    file = _file()
    file.parent.mkdir(exist_ok=True)
    # Git then ignores the folder, also in a project without a .gitignore.
    (file.parent / ".gitignore").write_text("*\n", encoding="utf-8", newline="\n")
    file.unlink(missing_ok=True)
    # On Linux and Mac, only this user may read it. On Windows, the folder decides.
    with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as new:
        new.write(token)
    return file


def load_token() -> str:
    token = os.environ.get("CAVEAT_TOKEN", "").strip()
    if not token and _file().is_file():
        token = _file().read_text(encoding="utf-8").strip()
    if not token:
        raise ShareError(f"There is no upload token yet. {NEW_TOKEN}")
    if not TOKEN.fullmatch(token):
        raise ShareError(f"The saved upload token or CAVEAT_TOKEN is damaged. {NEW_TOKEN}")
    return token


def clean(report: Report, redactor: Redactor) -> Report:
    """Removes secrets again, and the user's own folder, which often holds their name."""
    text = report.model_dump_json()
    parts = [re.escape(part.strip("\\/")) for part in Path.home().parts]
    if len(parts) > 1:
        # Any number of slashes, because paths inside JSON inside JSON have several.
        text = re.sub(rf"(?i){r'[\\/]+'.join(parts)}(?![\w-])", "~", text)
    found = redactor.clean(Report.model_validate_json(text).model_dump(mode="json"))
    return Report.model_validate(found)


def body_of(report: Report) -> bytes:
    body = report.model_dump_json().encode()
    if len(body) > LARGEST:
        raise ShareError(
            f"This report has {len(body):,} bytes, and at most {LARGEST:,} can be shared. "
            "Test fewer cases, or send the file report.html instead"
        )
    return body


def describe(report: Report, size: int) -> list[str]:
    files = sorted({edit.file for edit in report.edits})
    lines = [
        f"{report.agent}: {report.verdict.upper()}, tested {report.tested:%d %B %Y}",
        f"{len(report.cases)} cases. For each one: what the agent was given, and the steps, "
        "answers and last text of a run before and after the change",
    ]
    if files:
        lines.append(f"{len(report.edits)} edits, with their text, from: {', '.join(files)}")
    return [*lines, f"{size / 1000:.0f} KB in total"]


def upload(body: bytes, token: str, show: Callable[[str], None]) -> str:
    """Returns the link."""
    with httpx.Client(base_url=API) as client:
        _wait_for_server(client, show)
        try:
            answer = client.post(
                "/reports",
                content=body,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                timeout=60,
            )
        except httpx.TransportError as error:
            raise ShareError(
                "The connection broke during the upload, so it isn't clear whether the report "
                "arrived. Run 'caveat share' again. At worst, it is there twice"
            ) from error
    if answer.status_code == 201:
        return f"{SITE}/r/{answer.json()['link']}"
    if answer.status_code == 401:
        raise ShareError(f"The server doesn't know this upload token. {NEW_TOKEN}")
    raise ShareError(f"The report was not uploaded. {_detail(answer)}")


def _wait_for_server(client: httpx.Client, show: Callable[[str], None]) -> None:
    end, told = time.monotonic() + WAIT, ""
    problem = "The server doesn't answer. Try again in a few minutes"
    while (left := end - time.monotonic()) > 0:
        message = "The server is waking up. This can take about a minute ..."
        try:
            # Short at first, so that the message comes soon.
            answer = client.get("/health", timeout=left if told else min(left, 5))
            state = answer.json()["database"] if answer.status_code == 200 else None
        except httpx.ConnectError as error:
            raise ShareError(
                "The server can't be reached. Check your internet connection and try again"
            ) from error
        except (httpx.TransportError, ValueError, KeyError):
            state = None
        if state == "ok":
            return
        if state:
            message = "The server is awake and waits for its database ..."
            problem = "The database is paused or can't be reached. Try again later"
            if told != message:
                end = min(end, time.monotonic() + DATABASE_WAIT)
        if told != message:
            show(message)
            told = message
        time.sleep(PAUSE)
    raise ShareError(f"{problem}. Nothing was uploaded")


def _detail(answer: httpx.Response) -> str:
    try:
        return str(answer.json()["detail"])
    except (ValueError, KeyError, TypeError):
        return f"The server answered with error {answer.status_code}. Try again later"
