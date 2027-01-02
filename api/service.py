"""The API behind shared reports.

    python scripts/run_api.py    runs it on this PC with a temporary database

An upload token can only upload. Everything about a user's own things needs that user's login.
A report that isn't yours looks exactly like one that doesn't exist.
"""

import os
import threading
import time
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

import login
import psycopg
import store
import uploads
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

WAIT = 10  # Seconds for a free connection to the database.

# In a browser, only pages of these addresses may use this API.
SITES = ["https://caveat-nine.vercel.app", "http://localhost:3000"]


class RateLimit:
    """At most `most` requests for each key in every `seconds`.

    shortcut: counts in memory, so it only works for one server. Move it to the database when the
    API runs on more than one.
    """

    def __init__(self, most: int, seconds: int):
        self.most, self.seconds = most, seconds
        self.counts: Counter = Counter()
        self.window = 0
        self.lock = threading.Lock()

    def count(self, key: Any) -> None:
        now = time.time()
        with self.lock:
            if int(now // self.seconds) != self.window:
                self.window = int(now // self.seconds)
                self.counts.clear()
            self.counts[key] += 1
            too_many = self.counts[key] > self.most
        if too_many:
            wait = int(self.seconds - now % self.seconds) + 1
            raise HTTPException(
                429,
                f"Too many requests. Try again in {wait} seconds",
                headers={"Retry-After": str(wait)},
            )


requests_of_address = RateLimit(120, 60)
uploads_of_user = RateLimit(30, 3600)


def connection_string() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. On this PC, use: python scripts/run_api.py")
    settings = conninfo_to_dict(url)
    if settings.get("host") in ("127.0.0.1", "localhost") or "sslmode" in settings:
        return url
    # Without this, the password could be sent unencrypted if the other side claims to have no TLS.
    return make_conninfo(url, sslmode="require")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    login.supabase_url()  # A missing setting should stop the start, not the first login.
    # Starts even if the database sleeps. Then /health says so, and other requests get a 503.
    app.state.pool = ConnectionPool(
        connection_string(),
        min_size=1,
        max_size=5,
        timeout=WAIT,
        open=False,
        check=ConnectionPool.check_connection,
    )
    app.state.pool.open()
    yield
    app.state.pool.close()


# No /docs page: it would load scripts from another website.
app = FastAPI(title="Caveat", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def safe_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"  # JSON is never read as a page.
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    response.headers["Cache-Control"] = "no-store"  # A report can become private at any time.
    response.headers["X-Robots-Tag"] = "noindex"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=SITES,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(psycopg.OperationalError)
def no_database(request: Request, error: Exception) -> JSONResponse:
    print(f"Database: {type(error).__name__}", flush=True)  # The details could hold the address.
    return JSONResponse(
        {"detail": "The database can't be reached right now. Try again in a minute"}, 503
    )


@app.exception_handler(RequestValidationError)
def not_understood(request: Request, error: RequestValidationError) -> JSONResponse:
    """One sentence, without repeating what was sent. Half an emoji couldn't even be sent back."""
    first = error.errors()[0]
    place = str(first["loc"][-1]).encode("ascii", "replace").decode()[:50]
    return JSONResponse({"detail": f"{place}: {first['msg']}"}, 422)


def database(request: Request) -> Iterator[Connection]:
    with request.app.state.pool.connection() as db:
        yield db


# "function": the change is saved before the answer is sent, so an answer never promises too much.
Database = Annotated[Connection, Depends(database, scope="function")]


def slow_down(request: Request) -> None:
    address = request.client.host if request.client else ""
    if os.environ.get("RENDER"):  # Everyone comes through a proxy there, which sets this itself.
        address = request.headers.get("cf-connecting-ip", address)
    requests_of_address.count(address)


def refused(reason: str) -> HTTPException:
    return HTTPException(401, reason, headers={"WWW-Authenticate": "Bearer"})


def bearer(request: Request) -> str:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    return token if kind.lower() == "bearer" else ""


def uploader(request: Request) -> UUID:
    token = bearer(request)
    user = None
    if token.startswith(store.PREFIX):
        # Its own short connection: the upload that follows can be slow.
        with request.app.state.pool.connection() as db:
            user = store.user_of_token(db, token)
    if not user:
        raise refused("This upload token is missing or not valid")
    uploads_of_user.count(user)
    return user


def signed_in(request: Request) -> UUID | None:
    """None without a login. One that isn't valid is refused, never ignored."""
    if "authorization" not in request.headers:
        return None
    try:
        user, session = login.check(bearer(request))
    except login.BadLogin:
        raise refused("Your login is not valid or has expired. Sign in again") from None
    except login.KeysNotReachable:
        raise HTTPException(503, "Logins can't be checked right now. Try again soon") from None
    with request.app.state.pool.connection() as db:
        if not store.session_exists(db, user, session):
            raise refused("You are signed out. Sign in again")
    return user


def owner(user: Annotated[UUID | None, Depends(signed_in)]) -> UUID:
    if not user:
        raise refused("Sign in first")
    return user


async def body(request: Request) -> bytes:
    """Stops reading at the limit, whatever the request says about its size."""
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise HTTPException(415, "Upload the report as application/json")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > uploads.LARGEST:
            raise HTTPException(413, f"A report can have at most {uploads.LARGEST:,} bytes")
    return bytes(data)


def not_found() -> HTTPException:
    return HTTPException(404, "There is no such report, or it is private")


Link = Annotated[str, Path(pattern="^[A-Za-z0-9_-]{32,100}$")]
Owner = Annotated[UUID, Depends(owner)]
Page = Annotated[int, Query(ge=1, le=1000)]
router = APIRouter(dependencies=[Depends(slow_down)])


@router.post("/reports", status_code=201)
def upload(
    user: Annotated[UUID, Depends(uploader)], data: Annotated[bytes, Depends(body)], db: Database
) -> dict[str, Any]:
    try:
        report, tested = uploads.check(data)
        link = store.save_report(db, user, report, tested)
    except uploads.BadReport as error:
        raise HTTPException(422, str(error)) from None
    except store.TooManyReports:
        raise HTTPException(
            409, f"You have {store.MOST_REPORTS} reports, which is the limit. Delete one first"
        ) from None
    return {"link": link, "visibility": "unlisted"}


@router.get("/projects")
def list_projects(user: Owner, db: Database, page: Page = 1) -> dict[str, Any]:
    return store.list_projects(db, user, page)


# A project of somebody else looks empty, like one that doesn't exist.
@router.get("/projects/{project}/reports")
def list_reports(
    project: UUID,
    user: Owner,
    db: Database,
    page: Page = 1,
    verdict: store.Verdict | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
) -> dict[str, Any]:
    return store.list_reports(db, user, project, page, verdict, since, until)


@router.get("/projects/{project}/charts")
def charts(project: UUID, user: Owner, db: Database) -> dict[str, Any]:
    return store.charts(db, user, project)


@router.get("/reports/{link}")
def read(
    link: Link, user: Annotated[UUID | None, Depends(signed_in)], db: Database
) -> dict[str, Any]:
    if not (found := store.read_report(db, link, user)):
        raise not_found()
    return found


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visibility: store.Visibility


@router.patch("/reports/{link}")
def change(link: Link, new: Change, user: Owner, db: Database) -> dict[str, Any]:
    if not (changed := store.set_visibility(db, link, user, new.visibility)):
        raise not_found()
    return changed


@router.delete("/reports/{link}", status_code=204)
def delete(link: Link, user: Owner, db: Database) -> None:
    if not store.delete_report(db, link, user):
        raise not_found()


# Without control characters. Postgres can't store some of them.
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class NewToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name


@router.get("/tokens")
def list_tokens(user: Owner, db: Database) -> list[dict[str, Any]]:
    return store.list_tokens(db, user)


@router.post("/tokens", status_code=201)
def create_token(new: NewToken, user: Owner, db: Database) -> dict[str, str]:
    try:
        return {"token": store.new_token(db, user, new.name)}
    except store.TooManyTokens:
        raise HTTPException(
            409, f"You have {store.MOST_TOKENS} tokens, which is the limit. Remove one first"
        ) from None


@router.delete("/tokens/{token}", status_code=204)
def delete_token(token: UUID, user: Owner, db: Database) -> None:
    if not store.delete_token(db, token, user):
        raise HTTPException(404, "There is no such token")


@router.delete("/account", status_code=204)
def delete_account(user: Owner, db: Database) -> None:
    store.delete_account(db, user)


app.include_router(router)


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    """Always 200 while the API runs. Otherwise Render would restart it, which wakes no database."""
    try:
        with request.app.state.pool.connection(timeout=3) as db:
            db.execute("select from reports limit 1")
            tied = db.execute("select from pg_constraint where conname = 'users_login'").rowcount
        state = "ok" if tied else "is not finished. Run db/002_login.sql"
    except psycopg.errors.UndefinedTable:
        state = "has no tables yet. Run db/001_start.sql"
    except psycopg.OperationalError:
        state = "can't be reached"
    return {"api": "ok", "database": state}
