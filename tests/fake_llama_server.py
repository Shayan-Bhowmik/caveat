"""Stands in for llama-server: answers /health and one fixed chat reply. Uses no graphics card."""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

REPLY = {
    "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "hello"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1},
}


class Handler(BaseHTTPRequestHandler):
    def answer(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.answer({"status": "ok"})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.answer(REPLY)


if len(sys.argv) < 2:
    sys.exit("out of graphics memory (pretend)")
HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
