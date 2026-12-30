"""The API against a real Postgres: a temporary one, or the empty one in TEST_DATABASE_URL."""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

pytest.importorskip("fastapi", reason="pip install -r api/requirements-local.txt")

import psycopg
import service
import store
import uploads
from fastapi import Request
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from temp_postgres import TABLES, temp_postgres

SCRIPT = "<script>alert(1)</script><img src=x onerror=alert(2)>"
# Supabase has these roles, and gives them rights on every new table.
LIKE_SUPABASE = """
create role anon; create role authenticated; create role service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
"""


@pytest.fixture(scope="module")
def url():
    if given := os.environ.get("TEST_DATABASE_URL"):
        # These tests empty the tables, so they must never reach a real database.
        assert conninfo_to_dict(given)["host"] in ("127.0.0.1", "localhost")
        started = contextmanager(lambda: iter([given]))()
    else:
        started = temp_postgres()
    with started as url:
        with psycopg.connect(url) as db:
            db.execute(LIKE_SUPABASE + TABLES.read_text(encoding="utf-8"))
        yield url


@pytest.fixture
def db(url):
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("truncate users cascade")
        yield db


def signed_in(request: Request) -> UUID | None:
    """Stands in for the login of T19."""
    user = request.headers.get("x-test-user")
    return UUID(user) if user else None


@pytest.fixture
def client(url, db, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(service, "requests_of_address", service.RateLimit(10_000, 60))
    monkeypatch.setattr(service, "uploads_of_user", service.RateLimit(10_000, 60))
    monkeypatch.setitem(service.app.dependency_overrides, service.login, signed_in)
    with TestClient(service.app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def people(db):
    def person(name):
        user = uuid4()
        db.execute("insert into users (id) values (%s)", (user,))
        token = store.new_token(db, user, name)
        return SimpleNamespace(
            id=user,
            token=token,
            login={"x-test-user": str(user)},
            upload={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )

    return person("Ana"), person("Ben")


def report(**changes):
    counts = {"runs": 5, "passed": 5, "left": 0, "broke_never": 0}
    step = {
        "tool": "pay",
        "inputs": '{"amount": 50}',
        "answer": "ok",
        "source": "fake",
        "error": False,
    }
    run = {
        "seed": 1,
        "result": "pass",
        "alike": 5,
        "runs": 5,
        "steps": [step],
        "reply": "Done.",
        "stopped": None,
    }
    case = {
        "name": "in_time",
        "verdict": "pass",
        "reason": "passed 5 of 5",
        "given": "{}",
        "old": counts,
        "new": counts,
        "failures": [],
        "left_because": [],
        "first_difference": None,
        "old_run": run,
        "new_run": run,
    }
    replay = {"runs": 5, "left": 0, "recorded": 5, "faked": 0, "out_of_order": 0}
    return {
        "version": 1,
        "agent": "refund",
        "verdict": "pass",
        "tested": "2026-12-30T12:00:00+01:00",
        "against": "the recording",
        "models": ["4B", "4B"],
        "warnings": [],
        "cases": [case],
        "edits": [],
        "blame": None,
        "replay": {"old": replay, "new": replay},
    } | changes


def send(client, person, **changes):
    answer = client.post("/reports", headers=person.upload, content=json.dumps(report(**changes)))
    assert answer.status_code == 201, answer.text
    return answer.json()["link"]


def count(db, table):
    return db.execute(f"select count(*) from {table}").fetchone()[0]


# What people can do with their own reports


def test_anyone_with_the_link_can_read_an_unlisted_report(client, people):
    link = send(client, people[0])
    answer = client.get(f"/reports/{link}")
    assert answer.status_code == 200
    assert answer.json()["report"] == report()
    assert answer.json()["visibility"] == "unlisted"
    assert set(answer.json()) == {"report", "visibility", "created"}  # Nothing about the owner.


def test_links_are_long_and_never_the_same(client, people):
    links = {send(client, people[0]) for _ in range(5)}
    assert len(links) == 5 and all(len(link) == 43 for link in links)


def test_the_owner_can_list_hide_and_delete(client, people, db):
    ana = people[0]
    first, second = send(client, ana), send(client, ana, agent="calendar", verdict="block")
    listed = client.get("/reports", headers=ana.login).json()
    assert [(each["link"], each["project"], each["verdict"]) for each in listed] == [
        (second, "calendar", "block"),
        (first, "refund", "pass"),
    ]
    assert datetime.fromisoformat(listed[0]["tested"]) == datetime(2026, 12, 30, 11, tzinfo=UTC)
    changed = client.patch(f"/reports/{first}", headers=ana.login, json={"visibility": "private"})
    assert changed.json() == {"link": first, "visibility": "private"}
    assert client.get(f"/reports/{first}").status_code == 404
    assert client.get(f"/reports/{first}", headers=ana.login).status_code == 200
    assert client.delete(f"/reports/{first}", headers=ana.login).status_code == 204
    assert client.get(f"/reports/{first}", headers=ana.login).status_code == 404
    assert (count(db, "reports"), count(db, "projects")) == (1, 1)  # No empty project is left.


# Users are kept apart


def test_another_user_cannot_read_list_change_or_delete(client, people, db):
    ana, ben = people
    link = send(client, ana)
    client.patch(f"/reports/{link}", headers=ana.login, json={"visibility": "private"})
    missing = client.get(f"/reports/{'x' * 43}", headers=ben.login)
    attempts = [
        client.get(f"/reports/{link}", headers=ben.login),
        client.patch(f"/reports/{link}", headers=ben.login, json={"visibility": "unlisted"}),
        client.delete(f"/reports/{link}", headers=ben.login),
    ]
    for answer in attempts:  # Ben can't even find out that it exists.
        assert (answer.status_code, answer.json()) == (404, missing.json())
    assert client.get("/reports", headers=ben.login).json() == []
    assert db.execute("select link, visibility from reports").fetchall() == [(link, "private")]


def test_knowing_the_link_does_not_make_you_the_owner(client, people):
    ana, ben = people
    link = send(client, ana)
    change = {"visibility": "private"}
    assert client.patch(f"/reports/{link}", headers=ben.login, json=change).status_code == 404
    assert client.delete(f"/reports/{link}", headers=ben.login).status_code == 404
    assert client.get(f"/reports/{link}").json()["visibility"] == "unlisted"


def test_same_agent_name_means_two_projects_for_two_users(client, people, db):
    ana, ben = people
    send(client, ana)
    send(client, ben)
    assert count(db, "projects") == 2
    assert len(client.get("/reports", headers=ben.login).json()) == 1


def test_without_a_login_every_private_route_refuses(client, people):
    link = send(client, people[0])
    for extra in ({}, people[0].upload):  # An upload token can only upload.
        change = {"visibility": "private"}
        assert client.get("/reports", headers=extra).status_code == 401
        assert client.patch(f"/reports/{link}", headers=extra, json=change).status_code == 401
        assert client.delete(f"/reports/{link}", headers=extra).status_code == 401


def test_an_upload_token_cannot_read_a_private_report(client, people):
    ana = people[0]
    link = send(client, ana)
    client.patch(f"/reports/{link}", headers=ana.login, json={"visibility": "private"})
    assert client.get(f"/reports/{link}", headers=ana.upload).status_code == 404


def test_until_t19_nobody_is_signed_in(client, people):
    del service.app.dependency_overrides[service.login]
    assert service.login() is None
    assert client.get("/reports", headers=people[0].login).status_code == 401


# Tokens


def test_uploading_needs_a_real_token(client, people, db):
    good = people[0].token
    for value in ("", good, f"Basic {good}", "Bearer ", f"Bearer {good}x", "Bearer cav_ü".encode()):
        headers = {"Authorization": value, "Content-Type": "application/json"}
        answer = client.post("/reports", headers=headers, content=json.dumps(report()))
        assert answer.status_code == 401, value
    assert count(db, "reports") == 0


def test_a_removed_token_stops_working(client, people, db):
    send(client, people[0])
    db.execute("delete from tokens where user_id = %s", (people[0].id,))
    answer = client.post("/reports", headers=people[0].upload, content=json.dumps(report()))
    assert answer.status_code == 401


def test_only_the_hash_of_a_token_is_saved(people, db):
    token = people[0].token
    row = db.execute("select * from tokens where user_id = %s", (people[0].id,)).fetchone()
    assert hashlib.sha256(token.encode()).digest() in row
    assert token not in str(row) and token.removeprefix("cav_") not in str(row)


# Uploads


def test_a_script_is_kept_as_text_and_never_sent_as_a_page(client, people):
    link = send(client, people[0], agent=SCRIPT, warnings=[SCRIPT])
    answer = client.get(f"/reports/{link}", headers={"Accept": "text/html"})
    assert answer.json()["report"]["agent"] == SCRIPT
    assert answer.headers["content-type"] == "application/json"
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in answer.headers["content-security-policy"]
    assert answer.headers["cache-control"] == "no-store"
    assert answer.headers["x-robots-tag"] == "noindex"


def test_html_is_refused(client, people, db):
    page = f"<html>{SCRIPT}</html>"
    as_html = people[0].upload | {"Content-Type": "text/html"}
    assert client.post("/reports", headers=as_html, content=page).status_code == 415
    assert client.post("/reports", headers=people[0].upload, content=page).status_code == 422
    assert count(db, "reports") == 0


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"null",
        b"[]",
        b"{",
        b"\xff\xfe",
        b"[" * 100_000,
        b"9" * 10_000,
        json.dumps(report(extra=SCRIPT)),
        json.dumps(report(version=2)),
        json.dumps(report(verdict="maybe")),
        json.dumps(report(cases=[{}])),
        json.dumps(report(agent=5)),
        json.dumps(report(agent=" ")),
        json.dumps(report(agent="a" * 201)),
        json.dumps(report(tested="yesterday")),
        json.dumps(report(tested="0001-01-01T00:00:00+14:00")),
        json.dumps(report(tested="2999-01-01T00:00:00Z")),
        json.dumps({name: value for name, value in report().items() if name != "replay"}),
        json.dumps(report()).replace('"seed": 1', '"seed": 1e999'),
        json.dumps(report()).replace('"seed": 1', '"seed": NaN'),
    ],
)
def test_broken_reports_are_refused_with_a_short_reason(client, people, db, body):
    answer = client.post("/reports", headers=people[0].upload, content=body)
    assert answer.status_code == 422, answer.text
    assert 10 < len(answer.json()["detail"]) < 400
    assert count(db, "reports") == 0


def test_a_report_that_is_too_large_is_refused_even_without_its_size(client, people, db):
    def parts():  # Sent in pieces, so no header tells the size.
        yield b'{"agent": "'
        for _ in range(uploads.LARGEST // 10_000 + 1):
            yield b"a" * 10_000

    big = json.dumps(report(against="a" * uploads.LARGEST))
    for body in (big, parts()):
        answer = client.post("/reports", headers=people[0].upload, content=body)
        assert answer.status_code == 413
    assert count(db, "reports") == 0


def test_characters_that_postgres_cannot_store_are_replaced(client, people):
    link = send(client, people[0], agent="a\0b", warnings=["half \ud83d", "whole 😀"])
    found = client.get(f"/reports/{link}").json()["report"]
    assert found["agent"] == "a\ufffdb"
    assert found["warnings"] == ["half ?", "whole 😀"]


def test_each_user_has_a_limit_of_reports(client, people, monkeypatch):
    ana, ben = people
    monkeypatch.setattr(store, "MOST_REPORTS", 2)
    link = send(client, ana)
    send(client, ana)
    full = client.post("/reports", headers=ana.upload, content=json.dumps(report()))
    assert full.status_code == 409 and "Delete one" in full.json()["detail"]
    send(client, ben)
    client.delete(f"/reports/{link}", headers=ana.login)
    send(client, ana)


def test_uploads_at_the_same_moment_cannot_pass_the_limit(people, db, url, monkeypatch):
    monkeypatch.setattr(store, "MOST_REPORTS", 3)
    together = Barrier(8)

    def upload(_):
        with psycopg.connect(url) as own:
            together.wait()
            try:
                return store.save_report(own, people[0].id, report(), datetime.now(UTC))
            except store.TooManyReports:
                return None

    with ThreadPoolExecutor(8) as pool:
        links = list(pool.map(upload, range(8)))
    assert sum(link is not None for link in links) == count(db, "reports") == 3


@pytest.mark.parametrize("link", ["short", "%00" * 40, "' or true --" + "x" * 40, "x" * 101])
def test_strange_links_find_nothing(client, people, link):
    send(client, people[0])
    assert client.get(f"/reports/{link}").status_code == 422


def test_only_the_two_visibilities_exist(client, people):
    link = send(client, people[0])
    for change in ({"visibility": "public"}, {}, {"visibility": "private", "user_id": "x"}):
        answer = client.patch(f"/reports/{link}", headers=people[0].login, json=change)
        assert answer.status_code == 422


# Limits on requests


def test_too_many_requests_have_to_wait(client, people, monkeypatch):
    monkeypatch.setattr(service, "requests_of_address", service.RateLimit(3, 3600))
    codes = [client.get(f"/reports/{'x' * 43}").status_code for _ in range(4)]
    assert codes == [404, 404, 404, 429]
    wrong = {"Authorization": "Bearer cav_guess"}
    answer = client.post("/reports", headers=wrong)
    assert answer.status_code == 429  # Guessing tokens counts too.
    assert 0 < int(answer.headers["retry-after"]) <= 3601
    assert client.get("/health").status_code == 200


def test_uploads_are_limited_for_each_user(client, people, monkeypatch):
    ana, ben = people
    monkeypatch.setattr(service, "uploads_of_user", service.RateLimit(1, 3600))
    send(client, ana)
    again = client.post("/reports", headers=ana.upload, content=json.dumps(report()))
    assert again.status_code == 429
    send(client, ben)


def test_on_render_the_address_comes_from_the_proxy_and_not_from_the_visitor(client, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setattr(service, "requests_of_address", service.RateLimit(1, 3600))
    path = f"/reports/{'x' * 43}"
    first = client.get(path, headers={"cf-connecting-ip": "1.1.1.1", "x-forwarded-for": "5.5.5.5"})
    same = client.get(path, headers={"cf-connecting-ip": "1.1.1.1", "x-forwarded-for": "6.6.6.6"})
    other = client.get(path, headers={"cf-connecting-ip": "2.2.2.2"})
    assert [first.status_code, same.status_code, other.status_code] == [404, 429, 404]


def test_the_limit_starts_again_after_its_time(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(service.time, "time", lambda: now)
    limit = service.RateLimit(1, 60)
    limit.count("a")
    with pytest.raises(service.HTTPException):
        limit.count("a")
    now += 60
    limit.count("a")


# The database


def test_supabase_visitors_reach_nothing_even_if_they_get_rights_again(client, people, url):
    send(client, people[0])
    for role in ("anon", "authenticated"):
        for table in ("users", "tokens", "projects", "reports"):
            with psycopg.connect(url) as db:  # Never committed, so the rights are gone again.
                db.execute(f"set role {role}")
                with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
                    db.execute(f"select * from {table}")
                db.execute("reset role")
                db.execute(f"grant all on {table} to {role}")
                db.execute(f"set role {role}")
                assert db.execute(f"select * from {table}").fetchall() == []
                assert db.execute(f"delete from {table}").rowcount == 0
                db.rollback()


def test_no_table_has_a_policy(db):
    tables = db.execute(
        "select relname, relrowsecurity from pg_class where relkind = 'r' "
        "and relnamespace = 'public'::regnamespace order by relname"
    ).fetchall()
    assert tables == [(name, True) for name in ("projects", "reports", "tokens", "users")]
    assert db.execute("select count(*) from pg_policies").fetchone()[0] == 0


def test_deleting_a_user_deletes_everything_of_that_user_only(client, people, db):
    ana, ben = people
    send(client, ana)
    kept = send(client, ben)
    db.execute("delete from users where id = %s", (ana.id,))
    assert db.execute("select link from reports").fetchall() == [(kept,)]
    assert [count(db, table) for table in ("users", "tokens", "projects")] == [1, 1, 1]


def test_health_tells_what_is_wrong(client, db, monkeypatch):
    assert client.get("/health").json() == {"api": "ok", "database": "ok"}
    db.execute("alter table reports rename to hidden")
    try:
        assert "001_start.sql" in client.get("/health").json()["database"]
    finally:
        db.execute("alter table hidden rename to reports")


def test_a_sleeping_database_gives_a_clear_answer_without_details(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://me:geheim@127.0.0.1:1/postgres")
    monkeypatch.setattr(service, "requests_of_address", service.RateLimit(100, 60))
    monkeypatch.setattr(service, "WAIT", 0.5)
    with TestClient(service.app) as client:
        assert client.get("/health").json() == {"api": "ok", "database": "can't be reached"}
        answer = client.get(f"/reports/{'x' * 43}")
        assert answer.status_code == 503 and "geheim" not in answer.text


def test_the_password_only_travels_encrypted(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://me:geheim@x.pooler.supabase.com:5432/postgres")
    assert conninfo_to_dict(service.connection_string())["sslmode"] == "require"
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        service.connection_string()
