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
PAGE = 10  # Rows in one answer of a list.
CHARTED = 20  # The latest tests in the chart.
PREFIX = "cav_"  # So that people and secret scanners recognise a token.

Visibility = Literal["unlisted", "private"]
Verdict = Literal["pass", "block", "unsure"]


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


# How many percent of the new agent's runs were right, and of how many nobody knows it, because they
# left the recording. Every case counts the same: unclear cases get more runs than clear ones, so
# adding up all runs would make an agent look worse for failing less. Rounded so that 100 is exact.
_RUNS = """cross join lateral (
      select coalesce(floor(100 * avg(passed / runs)), 0)::int as "right",
        coalesce(ceil(100 * avg("left" / runs)), 0)::int as unknown
      from jsonb_array_elements(data->'cases') as c,
        jsonb_to_record(c->'new') as new(runs numeric, passed numeric, "left" numeric)
      where runs > 0
    ) as counted"""


def list_projects(db: Connection, user: UUID, page: int) -> dict[str, Any]:
    """One page, the last tested first, and how much there is in total."""
    total = _one(
        db,
        """select count(distinct projects.id) as total, count(reports.id) as reports
        from projects left join reports on project_id = projects.id where user_id = %s""",
        (user,),
    )
    items = _all(
        db,
        """select projects.id, name, count(*) as reports, max(tested) as tested,
        (array_agg(verdict order by tested desc, reports.created_at desc))[1] as verdict
        from projects join reports on project_id = projects.id where user_id = %s
        group by projects.id order by max(tested) desc, projects.id limit %s offset %s""",
        (user, PAGE, (page - 1) * PAGE),
    )
    return {"items": items, **total, "most_reports": MOST_REPORTS}


def list_reports(
    db: Connection,
    user: UUID,
    project: UUID,
    page: int,
    verdict: Verdict | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict[str, Any]:
    """One page, the last tested first. `until` itself is not included."""
    values = {
        "user": user,
        "project": project,
        "verdict": verdict,
        "since": since,
        "until": until,
        "page": PAGE,
        "skip": (page - 1) * PAGE,
    }
    found = """from reports join projects on projects.id = project_id {}
        where user_id = %(user)s and project_id = %(project)s
        and (%(verdict)s::text is null or verdict = %(verdict)s)
        and (%(since)s::timestamptz is null or tested >= %(since)s)
        and (%(until)s::timestamptz is null or tested < %(until)s)"""
    items = _all(
        db,
        f"""select link, visibility, verdict, tested, "right", unknown
        {found.format(_RUNS)}
        order by tested desc, reports.created_at desc, reports.id
        limit %(page)s offset %(skip)s""",
        values,
    )
    return {"items": items, **_one(db, f"select count(*) as total {found.format('')}", values)}


def charts(db: Connection, user: UUID, project: UUID) -> dict[str, Any]:
    """The latest tests, oldest first, and the files that were proven guilty most often."""
    tests = _all(
        db,
        f"""select tested, verdict, "right", unknown
        from reports join projects on projects.id = project_id {_RUNS}
        where user_id = %s and project_id = %s
        order by tested desc, reports.created_at desc, reports.id limit %s""",
        (user, project, CHARTED),
    )
    blamed = _all(
        db,
        """select edit->>'file' as file, count(distinct reports.id) as tests
        from reports join projects on projects.id = project_id,
          jsonb_array_elements(data->'edits') as edit
        where user_id = %s and project_id = %s
        and data->'blame'->'guilty' @> (edit->'number')
        group by file order by tests desc, file limit 5""",
        (user, project),
    )
    return {"tests": tests[::-1], "blamed": blamed}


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


def _one(db: Connection, query: str, values: tuple | dict) -> dict[str, Any] | None:
    with db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchone()


def _all(db: Connection, query: str, values: tuple | dict) -> list[dict[str, Any]]:
    with db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, values).fetchall()
