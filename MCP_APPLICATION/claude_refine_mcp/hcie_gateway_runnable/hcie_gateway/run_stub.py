#!/usr/bin/env python3
"""
run_stub.py

Minimal, dependency-free HTTP server to simulate the HCIE MCP Gateway
for local testing when installing dependencies is not possible.

Provides endpoints:
- GET /health
- GET /ready
- GET /capabilities
- POST /mcp  (accepts JSON-RPC-like payloads and echoes back a result)

Run with: python run_stub.py
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


class StubHandler(BaseHTTPRequestHandler):
    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            self._send_json(200, {"status": "healthy", "service": "mcp_gateway", "mock_mode": True})
            return
        if path == "/ready":
            self._send_json(200, {"status": "ready", "capabilities_loaded": 0})
            return
        if path == "/capabilities":
            self._send_json(200, {"capabilities": []})
            return
        # not found
        self._send_json(404, {"error": "not_found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/mcp":
            self._send_json(404, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            return self._send_json(200, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})

        resp = {"jsonrpc": "2.0", "id": payload.get("id"), "result": {"echo_method": payload.get("method"), "params": payload.get("params")}}
        self._send_json(200, resp)


def run(addr="0.0.0.0", port=8000):
    server = ThreadingHTTPServer((addr, port), StubHandler)
    print(f"run_stub: serving on http://{addr}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("run_stub: shutting down")
        server.server_close()


if __name__ == "__main__":
    run()
