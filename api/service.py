"""The API behind shared reports.

    python scripts/run_api.py    runs it on this PC with a temporary database

An upload token can only upload. Everything about a user's own reports needs that user's login.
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

import psycopg
import store
import uploads
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, Response
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict

WAIT = 10  # Seconds for a free connection to the database.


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


@app.exception_handler(psycopg.OperationalError)
def no_database(request: Request, error: Exception) -> JSONResponse:
    print(f"Database: {type(error).__name__}", flush=True)  # The details could hold the address.
    return JSONResponse(
        {"detail": "The database can't be reached right now. Try again in a minute"}, 503
    )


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


def uploader(request: Request) -> UUID:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    user = None
    if kind.lower() == "bearer" and token.startswith(store.PREFIX):
        # Its own short connection: the upload that follows can be slow.
        with request.app.state.pool.connection() as db:
            user = store.user_of_token(db, token)
    if not user:
        raise HTTPException(
            401,
            "This upload token is missing or not valid",
            headers={"WWW-Authenticate": "Bearer"},
        )
    uploads_of_user.count(user)
    return user


def login() -> UUID | None:
    """Who is signed in. T19 checks the Supabase login here. Until then, nobody is signed in."""
    return None


def owner(user: Annotated[UUID | None, Depends(login)]) -> UUID:
    if not user:
        raise HTTPException(401, "Sign in first", headers={"WWW-Authenticate": "Bearer"})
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
router = APIRouter(prefix="/reports", dependencies=[Depends(slow_down)])


@router.post("", status_code=201)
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


@router.get("")
def list_own(user: Owner, db: Database) -> list[dict[str, Any]]:
    return store.list_reports(db, user)


@router.get("/{link}")
def read(link: Link, user: Annotated[UUID | None, Depends(login)], db: Database) -> dict[str, Any]:
    if not (found := store.read_report(db, link, user)):
        raise not_found()
    return found


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visibility: store.Visibility


@router.patch("/{link}")
def change(link: Link, new: Change, user: Owner, db: Database) -> dict[str, Any]:
    if not (changed := store.set_visibility(db, link, user, new.visibility)):
        raise not_found()
    return changed


@router.delete("/{link}", status_code=204)
def delete(link: Link, user: Owner, db: Database) -> None:
    if not store.delete_report(db, link, user):
        raise not_found()


app.include_router(router)


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    """Always 200 while the API runs. Otherwise Render would restart it, which wakes no database."""
    try:
        with request.app.state.pool.connection(timeout=3) as db:
            db.execute("select from reports limit 1")
        state = "ok"
    except psycopg.errors.UndefinedTable:
        state = "has no tables yet. Run db/001_start.sql"
    except psycopg.OperationalError:
        state = "can't be reached"
    return {"api": "ok", "database": state}
