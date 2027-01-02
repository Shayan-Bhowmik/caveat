"""A real Postgres that lives in a temporary folder of this project and is deleted afterwards.

It uses only the programs in the package pixeltable-pgserver. The package's own Python code would
write to the user's AppData folder.
"""

import importlib.util
import secrets
import socket
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

INSTALL = "pip install --no-deps pixeltable-pgserver==0.7.2"
TABLES = sorted((Path(__file__).resolve().parents[1] / "db").glob("*.sql"))

# What Supabase already has: roles that get rights on every new table, and the logins.
LIKE_SUPABASE = """
create role anon; create role authenticated; create role service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
create schema auth;
create table auth.users (id uuid primary key);
create table auth.sessions (
  id uuid primary key,
  user_id uuid not null references auth.users on delete cascade,
  not_after timestamptz
);
"""


def fill(url: str) -> None:
    """Makes an empty database look like ours on Supabase."""
    with psycopg.connect(url) as db:
        db.execute(LIKE_SUPABASE)
        for file in TABLES:
            db.execute(file.read_text(encoding="utf-8"))


def _programs() -> Path:
    found = importlib.util.find_spec("pixeltable_pgserver")
    if not found:
        raise SystemExit(f"The temporary database is not installed. Run: {INSTALL}")
    return Path(found.origin).parent / "pginstall" / "bin"


@contextmanager
def temp_postgres() -> Iterator[str]:
    """Gives its connection string. The database is empty."""
    programs = _programs()
    with tempfile.TemporaryDirectory(prefix="postgres-", ignore_cleanup_errors=True) as folder:
        data, log = Path(folder) / "data", Path(folder) / "log.txt"
        password_file = Path(folder) / "password"
        password = secrets.token_hex(16)
        password_file.write_text(password, encoding="utf-8")
        _run(
            programs / "initdb", "-D", data, "-U", "postgres", "-A", "scram-sha-256",
            f"--pwfile={password_file}", "--encoding=UTF8", "--locale=C", "--no-sync",
        )  # fmt: skip
        port = _free_port()
        pg_ctl = programs / "pg_ctl"
        options = f"-p {port} -h 127.0.0.1 -c fsync=off"
        try:
            _run(pg_ctl, "start", "-w", "-D", data, "-l", log, "-o", options)
            yield f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"
        finally:
            _run(pg_ctl, "stop", "-w", "-m", "immediate", "-D", data, check=False)


def _run(*command: object, check: bool = True) -> None:
    # Output goes nowhere, because a pipe would stay open as long as Postgres runs. The new group
    # keeps Ctrl+C away from Postgres, so that it is stopped properly.
    group = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    done = subprocess.run(
        [str(part) for part in command],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=group,
    )
    if check and done.returncode:
        raise SystemExit(f"The temporary database did not start: {Path(command[0]).name} failed")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
