"""Everything the API reads from and writes to the database.

The API's own database login may see every row. So each function that belongs to a user takes that
user's id and puts it into the query.
"""

import hashlib
import secrets
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

MOST_TOKENS = 20  # For each user.
MOST_REPORTS = 100  # For each user. The free database holds 500 MB.
PREFIX = "cav_"  # So that people and secret scanners recognise a token.

Visibility = Literal["unlisted", "private"]


class TooManyReports(Exception):
    pass


class TooManyTokens(Exception):
    pass


def session_exists(db: Connection, user: UUID, session: UUID) -> bool:
    """Supabase removes a session at sign-out, and all of them with the account."""
    query = """select from auth.sessions where id = %s and user_id = %s
        and (not_after is null or not_after > now())"""
    return db.execute(query, (session, user)).rowcount > 0


def delete_account(db: Connection, user: UUID) -> None:
    """Deletes the login. Its sessions, tokens, projects and reports go with it, see db/."""
    db.execute("delete from auth.users where id = %s", (user,))


def new_token(db: Connection, user: UUID, name: str) -> str:
    """The only time that the token itself can be seen."""
    # The first token adds the user. Until then, nothing is saved about them.
    db.execute("insert into users (id) values (%s) on conflict do nothing", (user,))
    _lock(db, user)
    count = "select count(*) from tokens where user_id = %s"
    if db.execute(count, (user,)).fetchone()[0] >= MOST_TOKENS:
        raise TooManyTokens
    token = PREFIX + secrets.token_urlsafe(32)
    db.execute(
        "insert into tokens (user_id, name, hash) values (%s, %s, %s)", (user, name, _hash(token))
    )
    return token


def list_tokens(db: Connection, user: UUID) -> list[dict[str, Any]]:
    return _all(
        db,
        """select id, name, created_at as created from tokens
        where user_id = %s order by created_at desc""",
        (user,),
    )


def delete_token(db: Connection, token: UUID, user: UUID) -> bool:
    query = "delete from tokens where id = %s and user_id = %s"
    return db.execute(query, (token, user)).rowcount > 0


def _hash(token: str) -> bytes:
    # A fast hash is enough: nobody can guess 256 random bits, unlike a password.
    return hashlib.sha256(token.encode()).digest()


def user_of_token(db: Connection, token: str) -> UUID | None:
    row = db.execute("select user_id from tokens where hash = %s", (_hash(token),)).fetchone()
    return row[0] if row else None


def save_report(db: Connection, user: UUID, report: dict[str, Any], tested: datetime) -> str:
    """Saves it in the project with the agent's name. Returns the random part of the link."""
    _lock(db, user)
    count = """select count(*) from reports join projects on projects.id = project_id
        where user_id = %s"""
    if db.execute(count, (user,)).fetchone()[0] >= MOST_REPORTS:
        raise TooManyReports
    project = db.execute(
        """insert into projects (user_id, name) values (%s, %s)
        on conflict (user_id, name) do update set name = excluded.name returning id""",
        (user, report["agent"]),
    ).fetchone()[0]
    link = secrets.token_urlsafe(32)
    db.execute(
        """insert into reports (project_id, link, verdict, tested, data)
        values (%s, %s, %s, %s, %s)""",
        (project, link, report["verdict"], tested, Jsonb(report)),
    )
    return link


def _lock(db: Connection, user: UUID) -> None:
    """One change at a time for each user, so that two at once can't pass a limit."""
    db.execute("select from users where id = %s for update", (user,))


def read_report(db: Connection, link: str, user: UUID | None) -> dict[str, Any] | None:
    return _one(
        db,
        """select visibility, reports.created_at as created, data as report
        from reports join projects on projects.id = project_id
        where link = %s and (visibility = 'unlisted' or user_id = %s)""",
        (link, user),
    )


def list_reports(db: Connection, user: UUID) -> list[dict[str, Any]]:
    return _all(
        db,
        """select link, projects.name as project, visibility, verdict, tested,
        reports.created_at as created
        from reports join projects on projects.id = project_id
        where user_id = %s order by reports.created_at desc""",
        (user,),
    )


def set_visibility(
    db: Connection, link: str, user: UUID, visibility: Visibility
) -> dict[str, Any] | None:
    return _one(
        db,
        """update reports set visibility = %s from projects
        where link = %s and projects.id = project_id and user_id = %s
        returning link, visibility""",
        (visibility, link, user),
    )


def delete_report(db: Connection, link: str, user: UUID) -> bool:
    """Also deletes its project if nothing is left in it."""
    _lock(db, user)
    deleted = db.execute(
        """delete from reports using projects
        where link = %s and projects.id = project_id and user_id = %s returning project_id""",
        (link, user),
    ).fetchone()
    if deleted:
        db.execute(
            """delete from projects where id = %s
            and not exists (select from reports where project_id = projects.id)""",
            deleted,
        )
    return deleted is not None


def _one(db: Connection, query: str, values: tuple) -> dict[str, Any] | None:
    with db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchone()


def _all(db: Connection, query: str, values: tuple) -> list[dict[str, Any]]:
    with db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchall()
