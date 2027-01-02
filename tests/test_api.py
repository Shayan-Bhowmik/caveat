"""The API against a real Postgres: a temporary one, or the empty one in TEST_DATABASE_URL.

Logins are really signed and checked. Only the server that signs them is a stand-in.
"""

import base64
import hashlib
import hmac
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest

pytest.importorskip("fastapi", reason="pip install -r api/requirements-local.txt")

import jwt
import login
import psycopg
import service
import store
import uploads
from cryptography.hazmat.primitives.asymmetric import ec
from fake_supabase import fake_supabase
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from temp_postgres import fill, temp_postgres

from caveat import share

SCRIPT = "<script>alert(1)</script><img src=x onerror=alert(2)>"


@pytest.fixture(scope="module")
def url():
    if given := os.environ.get("TEST_DATABASE_URL"):
        # These tests empty the tables, so they must never reach a real database.
        assert conninfo_to_dict(given)["host"] in ("127.0.0.1", "localhost")
        started = contextmanager(lambda: iter([given]))()
    else:
        started = temp_postgres()
    with started as url:
        fill(url)
        yield url


@pytest.fixture(scope="module")
def supabase():
    with fake_supabase() as supabase:
        yield supabase


@pytest.fixture
def db(url):
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("delete from auth.users")
        yield db


@pytest.fixture
def client(url, db, supabase, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(service, "requests_of_address", service.RateLimit(10_000, 60))
    monkeypatch.setattr(service, "uploads_of_user", service.RateLimit(10_000, 60))
    monkeypatch.setenv("SUPABASE_URL", supabase.url)
    with TestClient(service.app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def people(db, supabase):
    def person(name):
        user, session = uuid4(), uuid4()
        db.execute("insert into auth.users (id) values (%s)", (user,))
        db.execute("insert into auth.sessions (id, user_id) values (%s, %s)", (session, user))
        token = store.new_token(db, user, name)
        return SimpleNamespace(
            id=user,
            session=session,
            token=token,
            login={"Authorization": f"Bearer {supabase.sign(user, session)}"},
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


def projects(client, person, **query):
    answer = client.get("/projects", headers=person.login, params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def history(client, person, project=None, **query):
    """Of the person's last tested project, if no other is given."""
    project = project or projects(client, person)["items"][0]["id"]
    place = f"/projects/{project}/reports"
    answer = client.get(place, headers=person.login, params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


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
    listed = {
        each["name"]: history(client, ana, each["id"])["items"][0]
        for each in projects(client, ana)["items"]
    }
    assert {name: each["link"] for name, each in listed.items()} == {
        "calendar": second,
        "refund": first,
    }
    tested = datetime.fromisoformat(listed["refund"]["tested"])
    assert tested == datetime(2026, 12, 30, 11, tzinfo=UTC)
    changed = client.patch(f"/reports/{first}", headers=ana.login, json={"visibility": "private"})
    assert changed.json() == {"link": first, "visibility": "private"}
    assert client.get(f"/reports/{first}").status_code == 404
    assert client.get(f"/reports/{first}", headers=ana.login).status_code == 200
    assert client.delete(f"/reports/{first}", headers=ana.login).status_code == 204
    assert client.get(f"/reports/{first}", headers=ana.login).status_code == 404
    assert (count(db, "reports"), count(db, "projects")) == (1, 1)  # No empty project is left.


# The dashboard


def charts(client, person, project=None):
    project = project or projects(client, person)["items"][0]["id"]
    answer = client.get(f"/projects/{project}/charts", headers=person.login)
    assert answer.status_code == 200, answer.text
    return answer.json()


def case(passed, runs=5, left=0):
    counts = {"runs": runs, "passed": passed, "left": left, "broke_never": 0}
    return report()["cases"][0] | {"new": counts}


def blamed(guilty, suspects, *files):
    edit = {"line": 1, "kind": "prompt", "before": "a", "after": "b", "around": []}
    edits = [edit | {"number": i, "file": file} for i, file in enumerate(files, 1)]
    ending = "one" if guilty else "unknown"
    blame = {"case": "in_time", "ending": ending, "reason": "", "need_each_other": False}
    blame |= {"evidence": [], "other_cases": [], "runs": 1, "budget": 150}
    blame |= {"guilty": guilty, "suspects": suspects}
    return {"verdict": "block", "edits": edits, "blame": blame}


def on(day):
    return f"2026-12-{day:02}T12:00:00Z"


def test_lists_come_in_pages_without_gaps_or_repeats(client, people):
    ana = people[0]
    # Two share each moment, so the order needs more than the date.
    sent = {send(client, ana, tested=on(1 + number // 2)) for number in range(23)}
    pages = [history(client, ana, page=page) for page in (1, 2, 3, 4)]
    assert [len(page["items"]) for page in pages] == [10, 10, 3, 0]
    assert {page["total"] for page in pages} == {23}
    shown = [each for page in pages for each in page["items"]]
    assert len(shown) == 23 and {each["link"] for each in shown} == sent
    assert [each["tested"] for each in shown] == sorted(
        (each["tested"] for each in shown), reverse=True
    )


def test_projects_come_in_pages_with_their_last_result(client, people):
    ana = people[0]
    for number in range(12):
        send(client, ana, agent=f"agent {number}", tested=on(1 + number))
    send(client, ana, agent="agent 0", tested=on(28), verdict="block")
    first, second = projects(client, ana), projects(client, ana, page=2)
    assert (len(first["items"]), len(second["items"])) == (10, 2)
    assert (first["total"], first["reports"]) == (12, 13)
    top = first["items"][0]
    assert (top["name"], top["reports"], top["verdict"]) == ("agent 0", 2, "block")
    assert [each["name"] for each in second["items"]] == ["agent 2", "agent 1"]


def test_reports_are_filtered_by_verdict_and_date(client, people):
    ana = people[0]
    links = {}
    for day, verdict in ((1, "pass"), (2, "block"), (3, "unsure"), (4, "block")):
        links[day] = send(client, ana, tested=on(day), verdict=verdict)

    def found(**query):
        answer = history(client, ana, **query)
        assert answer["total"] == len(answer["items"])
        return [each["link"] for each in answer["items"]]

    assert found(verdict="block") == [links[4], links[2]]
    assert found(verdict="unsure") == [links[3]]
    assert found(since=on(2), until=on(4)) == [links[3], links[2]]  # The end is not included.
    assert found(since=on(3), verdict="pass") == []
    # The same moment, written for India.
    assert found(since="2026-12-04T17:30:00+05:30") == [links[4]]


@pytest.mark.parametrize(
    "query",
    ["page=0", "page=1001", "page=x", "verdict=fine", "since=yesterday", "since=2026-12-01T00:00"],
)
def test_strange_filters_are_refused(client, people, query):
    send(client, people[0])
    project = projects(client, people[0])["items"][0]["id"]
    answer = client.get(f"/projects/{project}/reports?{query}", headers=people[0].login)
    assert answer.status_code == 422 and isinstance(answer.json()["detail"], str)


def test_runs_without_a_known_result_are_not_counted_as_right_or_wrong(client, people):
    send(client, people[0], cases=[case(5), case(1, left=2)], verdict="unsure")
    for row in (charts(client, people[0])["tests"][0], history(client, people[0])["items"][0]):
        assert (row["right"], row["unknown"]) == (60, 20)


def test_an_agent_that_fails_less_never_looks_worse(client, people):
    """Unclear cases get more runs, so adding up all runs would turn these two around."""
    send(client, people[0], tested=on(1), cases=[*[case(5)] * 4, case(0)])
    send(client, people[0], tested=on(2), cases=[*[case(5)] * 4, case(8, runs=20)])
    assert [test["right"] for test in charts(client, people[0])["tests"]] == [80, 88]
    # Never rounded up to 100, or down to nothing unknown.
    send(client, people[0], tested=on(3), cases=[*[case(5)] * 9, case(19, runs=20)])
    send(client, people[0], tested=on(4), cases=[*[case(5)] * 9, case(19, runs=20, left=1)])
    found = charts(client, people[0])["tests"][2:]
    assert [(test["right"], test["unknown"]) for test in found] == [(99, 0), (99, 1)]


def test_the_chart_has_the_latest_tests_of_one_project_oldest_first(client, people, monkeypatch):
    monkeypatch.setattr(store, "CHARTED", 3)
    for day in (4, 1, 3, 2):
        send(client, people[0], tested=on(day), cases=[case(day)])
    send(client, people[0], agent="other", tested="2026-11-01T12:00:00Z")
    assert [test["right"] for test in charts(client, people[0])["tests"]] == [40, 60, 80]


def test_only_proven_edits_count_as_blamed(client, people):
    ana = people[0]

    def blame(*some):
        send(client, ana, **blamed(*some))

    blame([1, 2], [], "prompt.txt", "prompt.txt", "tools.py")  # One test, so it counts once.
    blame([2], [], "agent.py", "prompt.txt")
    blame([1], [], "tools.py")
    blame([], [1], "agent.py")  # Only suspected.
    send(client, ana)  # Blame was not run.
    assert charts(client, ana)["blamed"] == [
        {"file": "prompt.txt", "tests": 2},
        {"file": "tools.py", "tests": 1},
    ]


def test_tests_without_any_runs_do_not_break_the_dashboard(client, people):
    for some in ([], [case(0, runs=0)]):
        send(client, people[0], cases=some)
    assert [(each["right"], each["unknown"]) for each in charts(client, people[0])["tests"]] == [
        (0, 0),
        (0, 0),
    ]


def mix(edits, **counts):
    counts = {"runs": 5, "passed": 5, "left": 0, "broke_never": 0} | counts
    return {"evidence": [{"mix": "a", "edits": edits, "counts": counts, "text": ""}]}


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"cases": [case(30_000_000, runs=30_000_000)]}, "more than 1,000 runs"),
        ({"cases": [case(9)]}, "don't add up"),
        ({"cases": [case(4, left=2)]}, "don't add up"),
        ({"cases": [case(-(10**30), runs=10**30)]}, "don't add up"),
        ({"cases": [case(0) | {"old": case(9)["new"]}]}, "don't add up"),
        (blamed([99], [], "a"), "an edit that isn't there"),
        (blamed([0], [], "a"), "an edit that isn't there"),
        (blamed([], [2], "a"), "an edit that isn't there"),
        ({"blame": blamed([1], [], "a")["blame"] | mix([2])}, "an edit that isn't there"),
        ({"blame": blamed([1], [], "a")["blame"] | mix([1], runs=2000)}, "more than 1,000 runs"),
        ({"edits": blamed([1], [], "a", "b")["edits"][::-1]}, "not numbered from 1"),
    ],
)
def test_a_report_that_contradicts_itself_is_refused(client, people, changes, problem):
    base = blamed([1], [], "a") if "blame" in changes and "edits" not in changes else {}
    answer = client.post("/reports", headers=people[0].upload, json=report(**(base | changes)))
    assert answer.status_code == 422, answer.text
    assert problem in answer.json()["detail"]


# Users are kept apart


def test_another_user_cannot_read_list_change_or_delete(client, people, db):
    ana, ben = people
    link = send(client, ana, **blamed([1], [], "prompt.txt"))
    client.patch(f"/reports/{link}", headers=ana.login, json={"visibility": "private"})
    missing = client.get(f"/reports/{'x' * 43}", headers=ben.login)
    attempts = [
        client.get(f"/reports/{link}", headers=ben.login),
        client.patch(f"/reports/{link}", headers=ben.login, json={"visibility": "unlisted"}),
        client.delete(f"/reports/{link}", headers=ben.login),
    ]
    for answer in attempts:  # Ben can't even find out that it exists.
        assert (answer.status_code, answer.json()) == (404, missing.json())
    project = projects(client, ana)["items"][0]["id"]
    assert charts(client, ana, project)["blamed"] and charts(client, ana, project)["tests"]
    nothing = (projects(client, ben), history(client, ben, project), charts(client, ben, project))
    assert nothing[0] == {"items": [], "total": 0, "reports": 0, "most_reports": 100}
    assert nothing[1:] == (history(client, ben, uuid4()), charts(client, ben, uuid4()))
    assert nothing[1:] == ({"items": [], "total": 0}, {"tests": [], "blamed": []})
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
    assert projects(client, ben)["reports"] == history(client, ben)["total"] == 1


def test_without_a_login_every_private_route_refuses(client, people):
    link = send(client, people[0])
    for extra in ({}, people[0].upload):  # An upload token can only upload.
        change = {"visibility": "private"}
        assert client.get("/projects", headers=extra).status_code == 401
        assert client.patch(f"/reports/{link}", headers=extra, json=change).status_code == 401
        assert client.delete(f"/reports/{link}", headers=extra).status_code == 401


def test_an_upload_token_cannot_read_a_private_report(client, people):
    ana = people[0]
    link = send(client, ana)
    client.patch(f"/reports/{link}", headers=ana.login, json={"visibility": "private"})
    assert client.get(f"/reports/{link}", headers=ana.upload).status_code == 401


# Logins


PRIVATE = [
    ("GET", "/projects"),
    ("GET", f"/projects/{uuid4()}/reports"),
    ("GET", f"/projects/{uuid4()}/charts"),
    ("PATCH", f"/reports/{'x' * 43}"),
    ("DELETE", f"/reports/{'x' * 43}"),
    ("GET", "/tokens"),
    ("POST", "/tokens"),
    ("DELETE", f"/tokens/{uuid4()}"),
    ("DELETE", "/account"),
]


def refused_everywhere(client, headers):
    """True if no private route lets it in. The body is right, so only the login can be wrong."""
    bodies = {"PATCH": {"visibility": "private"}, "POST": {"name": "laptop"}}
    answers = [
        client.request(method, path, headers=headers, json=bodies.get(method))
        for method, path in PRIVATE
    ]
    return {answer.status_code for answer in answers} == {401}


def test_the_list_of_private_routes_is_complete():
    open_to_all = {("GET", "/health"), ("POST", "/reports"), ("GET", "/reports/{link}")}
    routes = {
        (method, route.path) for route in service.router.routes for method in route.methods
    } | {("GET", "/health")}
    assert len(routes - open_to_all) == len(PRIVATE)


def test_a_real_login_is_let_in(client, people):
    assert client.get("/tokens", headers=people[0].login).status_code == 200


def signed_with_password(claims, password):
    """By hand, because the library refuses to make such a login."""
    head = base64.urlsafe_b64encode(b'{"alg":"HS256","kid":"one","typ":"JWT"}').decode()
    text = f"{head.rstrip('=')}.{claims}"
    signature = hmac.digest(password.encode(), text.encode(), "sha256")
    return f"{text}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"


def forged(supabase, ana, ben):
    """Logins that must not work, each with its reason."""
    stranger = ec.generate_private_key(ec.SECP256R1())
    good = supabase.sign(ana.id, ana.session)
    head, claims, signature = good.split(".")
    other_claims = supabase.sign(ben.id, ben.session).split(".")[1]
    public = json.dumps(supabase.public["keys"][0])
    sign = lambda **changes: supabase.sign(ana.id, ana.session, **changes)  # noqa: E731
    return {
        "signed by somebody else": sign(key=stranger),
        "signed with an unknown key": sign(key=stranger, kid="two"),
        "claims of somebody else": f"{head}.{other_claims}.{signature}",
        "no signature": f"{head}.{claims}.",
        "says it needs no signature": jwt.encode(
            jwt.decode(good, options={"verify_signature": False}),
            None,
            algorithm="none",
            headers={"kid": "one"},
        ),
        "public key used as a password": signed_with_password(claims, public),
        "expired": sign(exp=int(time.time()) - 60),
        "never expires": sign(exp=None),
        "from another project": sign(iss="https://other.supabase.co/auth/v1"),
        "for somebody without a login": sign(aud="anon"),
        "without a session": sign(session_id=None),
        "with a made-up session": supabase.sign(ana.id, uuid4()),
        "with the session of somebody else": supabase.sign(ana.id, ben.session),
        "with a strange user": supabase.sign("' or true", ana.session),
        "an upload token": ana.token,
        "not a login at all": "abc",
        "empty": "",
    }


def test_forged_and_expired_logins_are_refused(client, people, supabase, db):
    for reason, token in forged(supabase, *people).items():
        assert refused_everywhere(client, {"Authorization": f"Bearer {token}"}), reason
    good = people[0].login["Authorization"].removeprefix("Bearer ")
    assert refused_everywhere(client, {"Authorization": good})
    assert refused_everywhere(client, {"Authorization": f"Basic {good}"})
    assert refused_everywhere(client, {})
    assert (count(db, "tokens"), count(db, "auth.users")) == (2, 2)


def test_a_login_stops_working_at_once_after_signing_out(client, people, db):
    ana, ben = people
    db.execute("delete from auth.sessions where id = %s", (ana.session,))  # Supabase does this.
    assert refused_everywhere(client, ana.login)
    assert client.get("/tokens", headers=ben.login).status_code == 200


def test_a_session_that_supabase_ended_is_refused(client, people, db):
    db.execute("update auth.sessions set not_after = now() - interval '1 minute'")
    assert refused_everywhere(client, people[0].login)


def test_a_wrong_login_is_not_treated_as_a_visitor(client, people):
    link = send(client, people[0])
    wrong = {"Authorization": "Bearer abc"}
    assert client.get(f"/reports/{link}", headers=wrong).status_code == 401


def test_without_the_public_keys_nobody_is_let_in(client, people, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    answer = client.get("/tokens", headers=people[0].login)
    assert answer.status_code == 503 and "can't be checked" in answer.json()["detail"]


def test_the_api_does_not_start_without_the_address_of_supabase(monkeypatch):
    for wrong in ("", "http://example.com", "my-project"):
        monkeypatch.setenv("SUPABASE_URL", wrong)
        with pytest.raises(RuntimeError, match="SUPABASE_URL"):
            login.supabase_url()
    monkeypatch.setenv("SUPABASE_URL", " https://abc.supabase.co/ ")
    assert login.supabase_url() == "https://abc.supabase.co"


def test_only_our_own_website_may_use_the_api_in_a_browser(client, people):
    for site, allowed in (
        ("https://caveat-nine.vercel.app", True),
        ("http://localhost:3000", True),
        ("https://evil.example", False),
        ("https://caveat-nine.vercel.app.evil.example", False),
        ("null", False),
    ):
        asked = {"Origin": site, "Access-Control-Request-Method": "DELETE"}
        asked["Access-Control-Request-Headers"] = "authorization"
        before = client.options("/account", headers=asked)
        # Refusals too. Otherwise the website couldn't tell people what is wrong.
        after = client.get("/tokens", headers={"Origin": site})
        assert after.status_code == 401
        for answer in (before, after):
            found = answer.headers.get("access-control-allow-origin")
            assert found == (site if allowed else None)
        assert "access-control-allow-credentials" not in after.headers


# Accounts


def test_deleting_an_account_removes_everything_of_that_user_only(client, people, db):
    ana, ben = people
    send(client, ana)
    send(client, ana, agent="calendar")
    kept = send(client, ben)
    assert client.delete("/account", headers=ana.login).status_code == 204
    assert db.execute("select link from reports").fetchall() == [(kept,)]
    for table in ("auth.users", "auth.sessions", "users", "tokens", "projects"):
        assert count(db, table) == 1, table
    # The old login and token are worth nothing now.
    assert refused_everywhere(client, ana.login)
    again = client.post("/reports", headers=ana.upload, content=json.dumps(report()))
    assert again.status_code == 401
    assert client.get("/tokens", headers=ben.login).status_code == 200


def test_an_account_without_tokens_can_be_deleted_too(client, people, db):
    db.execute("delete from users where id = %s", (people[0].id,))
    assert client.delete("/account", headers=people[0].login).status_code == 204
    assert count(db, "auth.users") == 1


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


def test_a_token_can_be_made_named_used_and_removed(client, people, db):
    ana = people[0]
    db.execute("delete from users where id = %s", (ana.id,))  # As at the very first visit.
    assert client.get("/tokens", headers=ana.login).json() == []
    assert db.execute("select from users where id = %s", (ana.id,)).rowcount == 0
    made = client.post("/tokens", headers=ana.login, json={"name": "  My laptop 😀 "})
    assert made.status_code == 201
    ana.upload["Authorization"] = f"Bearer {made.json()['token']}"
    send(client, ana)
    listed = client.get("/tokens", headers=ana.login)
    assert [each["name"] for each in listed.json()] == ["My laptop 😀"]
    assert set(listed.json()[0]) == {"id", "name", "created"}
    assert made.json()["token"] not in listed.text  # Shown once, and never again.
    path = f"/tokens/{listed.json()[0]['id']}"
    assert client.delete(path, headers=ana.login).status_code == 204
    assert client.delete(path, headers=ana.login).status_code == 404
    refused = client.post("/reports", headers=ana.upload, content=json.dumps(report()))
    assert refused.status_code == 401


def test_nobody_sees_or_removes_the_tokens_of_somebody_else(client, people, db):
    ana, ben = people
    (own,) = client.get("/tokens", headers=ana.login).json()
    assert own["name"] == "Ana"
    assert [each["name"] for each in client.get("/tokens", headers=ben.login).json()] == ["Ben"]
    assert client.delete(f"/tokens/{own['id']}", headers=ben.login).status_code == 404
    assert count(db, "tokens") == 2


@pytest.mark.parametrize(
    "new",
    [{}, {"name": ""}, {"name": "  "}, {"name": "a" * 101}, {"name": 5}, {"name": "a\0b"}]
    + [{"name": "a\nb"}, {"name": "half \ud83d"}, {"name": "a", "user_id": str(uuid4())}],
)
def test_bad_names_for_tokens_are_refused(client, people, db, new):
    headers = people[0].login | {"Content-Type": "application/json"}
    answer = client.post("/tokens", headers=headers, content=json.dumps(new))
    assert answer.status_code == 422 and isinstance(answer.json()["detail"], str)
    assert count(db, "tokens") == 2


def test_each_user_has_a_limit_of_tokens(client, people, monkeypatch):
    ana, ben = people
    monkeypatch.setattr(store, "MOST_TOKENS", 2)
    codes = [
        client.post("/tokens", headers=ana.login, json={"name": "x"}).status_code for _ in range(2)
    ]
    assert codes == [201, 409]
    assert client.post("/tokens", headers=ben.login, json={"name": "x"}).status_code == 201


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


def test_the_tool_and_the_api_agree_on_the_limits():
    assert share.LARGEST == uploads.LARGEST
    assert share.SITE in service.SITES
    assert share.TOKEN.fullmatch(store.PREFIX + "a" * 43)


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


def test_health_tells_what_is_wrong(client, db, monkeypatch):
    assert client.get("/health").json() == {"api": "ok", "database": "ok"}
    db.execute("alter table reports rename to hidden")
    try:
        assert "001_start.sql" in client.get("/health").json()["database"]
    finally:
        db.execute("alter table hidden rename to reports")
    db.execute("alter table users rename constraint users_login to hidden")
    try:
        assert "002_login.sql" in client.get("/health").json()["database"]
    finally:
        db.execute("alter table users rename constraint hidden to users_login")


def test_a_sleeping_database_gives_a_clear_answer_without_details(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://me:geheim@127.0.0.1:1/postgres")
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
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
