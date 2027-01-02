"""Stands in for Supabase's login server: it publishes its public key and signs logins."""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

KEYS = "/auth/v1/.well-known/jwks.json"


class Supabase:
    def __init__(self, url: str):
        self.url = url
        self.key = ec.generate_private_key(ec.SECP256R1())
        public = ECAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        self.public = {"keys": [public | {"kid": "one", "alg": "ES256", "use": "sig"}]}

    def sign(self, user: UUID, session: UUID, key: Any = None, **changes: Any) -> str:
        """Changes replace claims. None leaves a claim out."""
        header = {"kid": changes.pop("kid", "one")}
        algorithm = changes.pop("alg", "ES256")
        claims = {
            "iss": f"{self.url}/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
            "sub": str(user),
            "session_id": str(session),
            "role": "authenticated",
        } | changes
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, key or self.key, algorithm=algorithm, headers=header)


@contextmanager
def fake_supabase() -> Iterator[Supabase]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            found = self.path == KEYS
            answer = json.dumps(supabase.public if found else {}).encode()
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    supabase = Supabase(f"http://127.0.0.1:{server.server_port}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield supabase
    finally:
        server.shutdown()
        server.server_close()
