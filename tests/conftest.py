"""A made-up model server for tests that start real processes."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from caveat import server


class Handler(BaseHTTPRequestHandler):
    """A model that obeys single words in the prompt."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["messages"][0]["content"]
        double = "double" in prompt or ("much" in prompt and "more" in prompt)
        steps = [("read", {}), ("pay", {"amount": 100 if double else 50})]
        if "skip" in prompt:
            steps = steps[1:]
        if "sometimes" in prompt and body["seed"] % 5 == 0:
            steps = steps[:1]  # Wrong in 1 of 5 runs, which 20 runs can't settle.
        done = sum(message["role"] == "tool" for message in body["messages"])
        message = {"role": "assistant", "content": "Done."}
        if done < len(steps):
            name, given = steps[done]
            call = {"name": name, "arguments": json.dumps(given)}
            message["tool_calls"] = [{"id": "1", "type": "function", "function": call}]
        usage = {"prompt_tokens": 1, "completion_tokens": 1}
        data = {"choices": [{"finish_reason": "stop", "message": message}], "usage": usage}
        answer = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def do_GET(self):
        answer = json.dumps({"build_info": self.server.build}).encode()  # /health and /props
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *arguments):
        pass


@pytest.fixture
def borrowed(monkeypatch):
    """Lends the made-up server, and remembers which models were asked for."""
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http.build = "b1-made-up"
    threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True).start()
    asked = []

    @contextmanager
    def lend(root, model):
        asked.append(model)
        yield SimpleNamespace(url=f"http://127.0.0.1:{http.server_port}", runs_at_once=4)

    lend.http = http

    monkeypatch.setattr(server, "borrowed", lend)
    yield asked
    http.shutdown()
    http.server_close()
