#!/usr/bin/env python3
"""blogcheck MCP 로컬 서버 (표준 라이브러리만, 의존성 0).

실행:
    python3 server.py                     # http://127.0.0.1:8787/mcp
    PORT=9000 python3 server.py
    HOST=0.0.0.0 PORT=8787 python3 server.py   # 다른 기기에서 접속(터널링 등)

엔드포인트:
    POST /mcp   JSON-RPC 2.0 (initialize / tools/list / tools/call)
    GET  /health
    GET  /      사람이 보는 안내 페이지
"""
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcp_server.server_core import handle_http  # noqa: E402

MAX_READ = 1024 * 1024  # 절대 상한 1MB — 넘으면 읽지 않고 413


class _Handler(BaseHTTPRequestHandler):
    server_version = "blogcheck-mcp/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # 기본은 조용히(IP·URL 미기록 = PII 미저장). MCP_LOG=1 일 때만 최소 로그.
        if os.environ.get("MCP_LOG", "0") == "1":
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _read_body(self):
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            chunks = []
            total = 0
            while True:
                line = self.rfile.readline(1024).strip()
                if not line:
                    break
                try:
                    size = int(line.split(b";")[0], 16)
                except ValueError:
                    break
                if size == 0:
                    self.rfile.readline(1024)
                    break
                total += size
                if total > MAX_READ:
                    return b"", True
                chunks.append(self.rfile.read(size))
                self.rfile.readline(1024)
            return b"".join(chunks), False
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_READ:
            return b"", True
        return (self.rfile.read(length) if length > 0 else b""), False

    def _send(self, status, hdrs, out, head_only=False):
        self.send_response(status)
        for k, v in hdrs.items():
            self.send_header(k, v)
        if status != 204:
            self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        if not head_only and out:
            self.wfile.write(out)

    def _handle(self, method):
        body, too_big = self._read_body()
        if too_big:
            payload = b'{"jsonrpc":"2.0","id":null,"error":{"code":-32600,"message":"Request body too large"}}'
            self.close_connection = True
            self._send(413, {"Content-Type": "application/json; charset=utf-8", "Connection": "close"}, payload)
            return
        headers = {k.lower(): v for k, v in self.headers.items()}
        ip = self.client_address[0] if self.client_address else "unknown"
        try:
            status, hdrs, out = handle_http(method, self.path, headers, body, ip)
        except Exception:  # noqa: BLE001 — 핸들러가 죽어도 연결만 끊지 말고 500 을 돌려준다
            status = 500
            hdrs = {"Content-Type": "application/json; charset=utf-8"}
            out = b'{"jsonrpc":"2.0","id":null,"error":{"code":-32603,"message":"Internal error"}}'
        self._send(status, hdrs, out, head_only=(method == "HEAD"))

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


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8787"))
    httpd = ThreadingHTTPServer((host, port), _Handler)
    httpd.daemon_threads = True
    actual_port = httpd.server_address[1]
    print(f"blogcheck MCP server listening on http://{host}:{actual_port}/mcp", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
