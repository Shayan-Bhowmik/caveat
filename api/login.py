"""Checks a Supabase login. The database still has to say whether its session exists."""

import os
from functools import cache
from uuid import UUID

import jwt
from jwt import PyJWKClient, PyJWKClientConnectionError

# Only signatures with a private and a public key. The API can check these, but never make one.
ALGORITHMS = ["ES256", "RS256"]


class BadLogin(Exception):
    pass


class KeysNotReachable(Exception):
    pass


def supabase_url() -> str:
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    if not url.startswith(("https://", "http://127.0.0.1:", "http://localhost:")):
        raise RuntimeError("SUPABASE_URL must be your project's address: https://....supabase.co")
    return url


@cache
def _keys(url: str) -> PyJWKClient:
    # Asks again after 5 minutes, or when it sees an unknown key.
    return PyJWKClient(f"{url}/auth/v1/.well-known/jwks.json", lifespan=300, timeout=5)


def check(token: str) -> tuple[UUID, UUID]:
    """The user and the session of a real login that hasn't expired."""
    url = supabase_url()
    try:
        claims = jwt.decode(
            token,
            _keys(url).get_signing_key_from_jwt(token),
            algorithms=ALGORITHMS,
            audience="authenticated",
            issuer=f"{url}/auth/v1",
            leeway=10,
            options={"require": ["exp", "iss", "aud", "sub", "session_id"]},
        )
        return UUID(claims["sub"]), UUID(claims["session_id"])
    except PyJWKClientConnectionError as error:
        raise KeysNotReachable from error
    except (jwt.PyJWTError, ValueError, AttributeError, TypeError) as error:
        raise BadLogin from error
