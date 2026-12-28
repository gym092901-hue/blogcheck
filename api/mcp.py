"""Vercel Python 서버리스 함수 — vercel.json rewrite 로 /mcp → /api/mcp.

의존성 없음(표준 라이브러리만). mcp_server/ 패키지를 함께 번들한다(vercel.json includeFiles).
"""
import os
import sys
from http.server import BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from mcp_server.server_core import handle_http  # noqa: E402

MAX_READ = 1024 * 1024


class handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return  # Vercel 로그에도 IP·URL 을 남기지 않는다

    def _client_ip(self):
        xff = self.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
        return self.headers.get("x-real-ip") or (self.client_address[0] if self.client_address else "0.0.0.0")

    def _handle(self, method):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        body = self.rfile.read(length) if 0 < length <= MAX_READ else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        try:
            status, hdrs, out = handle_http(method, self.path, headers, body, self._client_ip())
        except Exception:  # noqa: BLE001
            status = 500
            hdrs = {"Content-Type": "application/json; charset=utf-8"}
            out = b'{"jsonrpc":"2.0","id":null,"error":{"code":-32603,"message":"Internal error"}}'
        self.send_response(status)
        for k, v in hdrs.items():
            self.send_header(k, v)
        if status != 204:
            self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        if method != "HEAD" and out:
            self.wfile.write(out)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_OPTIONS(self):
        self._handle("OPTIONS")

    def do_DELETE(self):
        self._handle("DELETE")

    def do_HEAD(self):
        self._handle("HEAD")
