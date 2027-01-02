"""caveat login and caveat share, with a made-up API that keeps everything it gets."""

import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_report import write
from test_suite import caveat, forget, project  # noqa: F401
from typer.testing import CliRunner

from caveat import cli, share
from caveat import report as reporting
from caveat.redact import Redactor
from caveat.replay import latest_recording
from caveat.report import Report

TOKEN = "cav_" + "a" * 43
LINK = "x" * 43
SAMPLE = Path(__file__).resolve().parents[1] / "web" / "data" / "sample.json"


class Api:
    def __init__(self):
        self.health = [(200, {"api": "ok", "database": "ok"})]  # The last one is repeated.
        self.answer = (201, {"link": LINK, "visibility": "unlisted"})
        self.asked, self.uploads, self.everything = 0, [], b""


@pytest.fixture
def api(monkeypatch):
    api = Api()

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            api.everything += f"{self.path} {self.headers}".encode()
            self.send(*api.health[min(api.asked, len(api.health) - 1)])
            api.asked += 1

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            api.everything += f"{self.path} {self.headers}".encode() + body
            api.uploads.append((self.path, self.headers["Authorization"], body))
            self.send(*api.answer)

        def log_message(self, *arguments):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setattr(share, "API", f"http://127.0.0.1:{http.server_port}")
    monkeypatch.setattr(share, "PAUSE", 0.01)
    monkeypatch.delenv("CAVEAT_TOKEN", raising=False)
    yield api
    http.shutdown()
    http.server_close()


def run(*arguments, say=""):
    return CliRunner().invoke(cli.app, list(arguments), input=say)


def sample(**changes):
    data = json.loads(SAMPLE.read_text(encoding="utf-8")) | changes
    return Report.model_validate(data)


# Login


def test_login_hides_the_token_and_keeps_it_out_of_git(tmp_path, monkeypatch, api):
    monkeypatch.chdir(tmp_path)
    result = run("login", say=f" {TOKEN} \n")
    assert result.exit_code == 0 and TOKEN not in result.output
    assert share.load_token() == TOKEN
    assert (tmp_path / ".caveat" / ".gitignore").read_text() == "*\n"
    if os.name == "posix":
        assert (tmp_path / ".caveat" / "credentials").stat().st_mode & 0o077 == 0
    other = TOKEN[:-1] + "b"
    assert run("login", say=f"{other}\n").exit_code == 0
    assert share.load_token() == other
    monkeypatch.setenv("CAVEAT_TOKEN", TOKEN)
    assert share.load_token() == TOKEN


@pytest.mark.parametrize("wrong", ["hello", TOKEN + "a", TOKEN[:-1] + "\u00e4", "ghp_" + "a" * 40])
def test_login_refuses_what_is_not_a_token(tmp_path, monkeypatch, api, wrong):
    monkeypatch.chdir(tmp_path)
    result = run("login", say=f"{wrong}\n")
    assert result.exit_code == 3 and "not an upload token" in result.output
    assert wrong not in result.output
    assert not (tmp_path / ".caveat" / "credentials").exists()


def test_a_cancelled_login_is_an_error_and_not_a_block(tmp_path, monkeypatch, api):
    monkeypatch.chdir(tmp_path)
    assert run("login").exit_code == 3


def test_share_without_a_token_says_where_to_get_one(tmp_path, monkeypatch, api):
    monkeypatch.chdir(tmp_path)
    result = run("share")
    assert result.exit_code == 3 and "/account" in result.output


# Share


def test_share_uploads_what_it_showed_and_prints_the_link(project, api, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CAVEAT_TOKEN", TOKEN)
    write(project, "Read, then pay double.\n")
    assert caveat("test").exit_code == 1
    result = run("share", say="y\n")
    assert result.exit_code == 0, result.output
    assert result.output.rstrip().endswith(f"{share.SITE}/r/{LINK}")
    assert "demo: BLOCK" in result.output and "demo/prompt.txt" in result.output
    ((path, login, body),) = api.uploads
    assert (path, login) == ("/reports", f"Bearer {TOKEN}")
    saved = reporting.last_test(latest_recording("demo")) / "report.json"
    assert json.loads(body) == json.loads(saved.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("say", "code"), [("n\n", 0), ("\n", 0), ("", 3)])
def test_nothing_is_sent_without_a_yes(project, api, monkeypatch, say, code):  # noqa: F811
    monkeypatch.setenv("CAVEAT_TOKEN", TOKEN)
    assert caveat("test").exit_code == 0
    result = run("share", say=say)
    assert result.exit_code == code and "Nothing was uploaded" in result.output
    assert api.everything == b""


PLANTED = [
    "sk-planted0123456789abcdef",
    "ghp_planted0123456789abcdef",
    "planted@example.com",
    "hunter2-planted",
    "4111 1111 1111 1111",
    "ACME-planted-77",
    "cav_" + "P" * 43,
]


def test_a_planted_secret_never_leaves_the_pc(project, api, monkeypatch):  # noqa: F811
    """In the prompt, where the report shows the edit, and in the code that the agent runs."""
    monkeypatch.setenv("CAVEAT_TOKEN", TOKEN)
    config = project / "caveat.toml"
    config.write_text(
        config.read_text(encoding="utf-8") + "\n[secrets]\npatterns = ['ACME-\\w+-\\d+']\n",
        encoding="utf-8",
    )
    forget()
    assert caveat("record").exit_code == 0  # The settings changed.
    key, github, email, password, card, custom, own = PLANTED
    home = str(Path.home() / "planted-folder")
    write(
        project,
        f"Read, then pay double. {key} {github}\nWrite to {email}, password = '{password}'\n"
        f"Card {card}, {custom}, {own}\nFiles in {home}\n",
    )
    tested = caveat("test")
    assert tested.exit_code == 1, tested.output
    result = run("share", say="y\n")
    assert result.exit_code == 0, result.output
    body = api.uploads[0][2].decode()
    assert "planted-folder" in body  # So the edit really is in the upload.
    for secret in [*PLANTED, home, json.dumps(home)[1:-1]]:
        assert secret.encode() not in api.everything, secret
    saved = reporting.last_test(latest_recording("demo"))
    for file in ("report.json", "report.html"):
        text = (saved / file).read_text(encoding="utf-8")
        assert not [secret for secret in PLANTED if secret in text]


def test_secrets_are_removed_again_before_sharing():
    """Even if they got past the first time, such as in a report made by an older Caveat."""
    report = sample()
    report.cases[0].new_run.reply = f"Mail {PLANTED[2]} the key {PLANTED[0]}"
    report.cases[0].new_run.steps[0].inputs = json.dumps({"password": PLANTED[3]})
    report.warnings.append(f"It said {PLANTED[3]}")
    text = share.clean(report, Redactor(b"k" * 32)).model_dump_json()
    assert "planted" not in text
    untouched = sample()
    assert share.clean(untouched, Redactor(b"k" * 32)) == untouched


@pytest.mark.parametrize("path", ["{0}", "file {1}", '{{"path": "{0}"}}', "{2}"])
def test_the_users_own_folder_is_hidden(monkeypatch, path):
    home = Path("C:/Users/Jane Roe") if os.name == "nt" else Path("/home/jane roe")
    monkeypatch.setattr(Path, "home", lambda: home)
    forms = str(home), home.as_posix(), str(home).replace("\\", "\\\\").upper()
    text = path.format(*(f"{form}/x" for form in forms))
    shown = share.clean(sample(against=text), Redactor(b"k" * 32)).against
    assert not re.search("jane", shown, re.I) and "~" in shown and "x" in shown
    other = f"{home}2/x"
    assert share.clean(sample(against=other), Redactor(b"k" * 32)).against == other


def test_a_report_that_is_too_large_is_not_sent(monkeypatch):
    with pytest.raises(share.ShareError, match="report.html"):
        share.body_of(sample(against="a" * share.LARGEST))
    assert share.body_of(sample())


# Server problems


def sent(api):
    shown = []
    try:
        return share.upload(b"{}", TOKEN, shown.append), shown
    except share.ShareError as error:
        return str(error), shown


def test_a_sleeping_server_is_waited_for(api):
    api.health = [(503, b"<html>"), (502, b""), (200, b"soon"), (200, {"database": "ok"})]
    link, shown = sent(api)
    assert link.endswith(f"/r/{LINK}")
    assert len(shown) == 1 and "waking up" in shown[0]


def test_a_server_that_never_wakes_up(api, monkeypatch):
    monkeypatch.setattr(share, "WAIT", 0.2)
    api.health = [(503, b"")]
    error, _ = sent(api)
    assert "doesn't answer" in error and "Nothing was uploaded" in error and not api.uploads


def test_a_paused_database(api, monkeypatch):
    monkeypatch.setattr(share, "DATABASE_WAIT", 0.2)
    api.health = [(503, b""), (200, {"api": "ok", "database": "can't be reached"})]
    error, shown = sent(api)
    assert "database is paused" in error and not api.uploads
    assert ["waking up" in shown[0], "database" in shown[1]] == [True, True]


def test_offline(api, monkeypatch):
    monkeypatch.setattr(share, "API", "http://127.0.0.1:1")
    error, shown = sent(api)
    assert "internet connection" in error and shown == []


@pytest.mark.parametrize(
    ("status", "answer", "expected"),
    [
        (401, {"detail": "no"}, "caveat login"),
        (409, {"detail": "You have 100 reports"}, "You have 100 reports"),
        (429, {"detail": "Too many requests. Try again in 9 seconds"}, "9 seconds"),
        (503, {"detail": "The database can't be reached right now"}, "database"),
        (500, b"Internal Server Error", "error 500"),
        (302, b"", "error 302"),
    ],
)
def test_refused_uploads_say_why(api, status, answer, expected):
    api.answer = (status, answer)
    error, _ = sent(api)
    assert expected in error and TOKEN not in error


def test_the_sample_on_the_website_is_the_published_result():
    import site_data

    report = sample()
    published = site_data.published()
    assert report.verdict == "block" and report.blame.guilty == [published["guilty"]]
    assert {case.name: case.verdict for case in report.cases} == published["cases"]
    for source, copy in site_data.VIEWER.items():
        assert copy.read_bytes() == source.read_bytes(), "Run python scripts/site_data.py"
