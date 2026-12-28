"""MCP Streamable HTTP(무상태) 핸들러 — 프레임워크 의존 없음.

- POST /mcp : JSON-RPC 2.0 (initialize / notifications/initialized / ping / tools/list / tools/call)
- 응답은 application/json 한 객체(SSE 스트림 없음). 알림(notification)은 202 Accepted, 본문 없음
- 세션 ID 없음(무상태, 서버리스에서도 동작). OAuth 없이 공개 읽기 전용, 선택적 Bearer 토큰(환경변수)
- 로컬 server.py 와 Vercel api/mcp.py 가 같은 handle_http() 를 쓴다
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from urllib.parse import urlsplit

from . import PAID_URL, PAID_PRICE_KRW, SERVER_NAME, SERVER_TITLE, WEBSITE, __version__
from . import audit, fetcher

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
LATEST_PROTOCOL_VERSION = "2025-06-18"

INSTRUCTIONS = (
    "blogcheck.easymoney.kr 무료 블로그 SEO 진단 서버입니다(읽기 전용, 요청·결과 저장 없음). "
    "한국어 블로그(티스토리·워드프레스·독립 도메인)의 글 URL을 실제로 불러와 웹 진단기와 같은 20개 항목으로 채점합니다. "
    "네이버 블로그는 외부 접속 제한으로 지원하지 않습니다. "
    "먼저 check_blog_seo 로 종합 점수와 가장 시급한 수정 3가지를 보고, "
    "제목·메타 설명·OG·소제목 계층·이미지 alt 가 문제면 audit_post_meta, "
    "JSON-LD(FAQPage 등)·표·내부/외부 링크가 문제면 check_schema_and_links 를 호출하세요. "
    "결과 마지막 줄에는 무료 웹 리포트(blogcheck.easymoney.kr)와 정밀 진단(크몽 #903318, 9,000원) 안내가 한 줄 포함됩니다."
)

_COMMON_PROPS = {
    "url": {
        "type": "string",
        "description": "점검할 블로그 글 주소(또는 블로그 홈 주소). 예: https://2conomic-freedom.tistory.com/entry/글제목, https://easymoney.kr/post-slug/ — 도메인만 넣어도 https:// 를 붙여 시도합니다. 홈 주소면 최신 글을 찾아 진단합니다.",
    }
}
_REQUIRED = ["url"]

TOOLS = [
    {
        "name": "check_blog_seo",
        "title": "블로그 SEO 종합 점수 (무료 20개 항목)",
        "description": (
            "블로그 글(또는 블로그 홈) URL을 실제로 불러와 blogcheck.easymoney.kr 무료 진단기와 같은 20개 항목을 실측해 "
            "100점 만점 점수·등급(양호/주의/위험), 영역별 점수(기술·콘텐츠·키워드), 가장 시급한 수정 3가지, 항목별 요약을 돌려줍니다. "
            "항목: HTTPS, 모바일 viewport, 제목 길이(10~60자), 메타 설명(50~160자), H1 1개, canonical, OG, noindex, lang, "
            "본문 2,000자, H2/H3 3개, 이미지 3장, alt 80%, 내부 링크 5개, 업데이트 날짜, 핵심어 일치·설명 포함·밀도(0.5~3%)·제목 앞부분·alt 핵심어. "
            "홈 주소를 넣으면 최신 글을 찾아 진단합니다. 티스토리·워드프레스·독립 도메인 블로그를 지원하고 네이버 블로그는 지원하지 않습니다."
        ),
        "inputSchema": {"type": "object", "properties": _COMMON_PROPS, "required": _REQUIRED, "additionalProperties": False},
        "annotations": {"title": "블로그 SEO 종합 점수", "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": True},
    },
    {
        "name": "audit_post_meta",
        "title": "포스트 메타·제목·구조 세부 점검",
        "description": (
            "한 글의 메타와 구조를 세부 점검합니다. 제목 길이(권장 38자 이내, 사이트 기준 10~60자), 메타 설명(권장 155자, 기준 50~160자), "
            "캐노니컬 유무·일치 여부, OG/Twitter 카드, H1 개수, H2/H3 계층과 단계 건너뜀, 소제목 아웃라인, 이미지 alt 누락 목록을 돌려줍니다. "
            "check_blog_seo 점수 다음에 무엇을 먼저 고칠지 볼 때 쓰세요."
        ),
        "inputSchema": {"type": "object", "properties": _COMMON_PROPS, "required": _REQUIRED, "additionalProperties": False},
        "annotations": {"title": "포스트 메타·구조 점검", "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": True},
    },
    {
        "name": "check_schema_and_links",
        "title": "구조화 데이터(JSON-LD)·표·링크 점검",
        "description": (
            "한 글의 구조화 데이터와 링크 구조를 점검합니다. JSON-LD 블록 수와 파싱 오류·@type 목록, FAQPage 스키마 유무와 질문/acceptedAnswer 개수, "
            "Article/BlogPosting 스키마 유무, 표(table) 개수와 행 수, 본문 내부/외부 링크 개수와 외부 도메인, nofollow 수를 돌려줍니다."
        ),
        "inputSchema": {"type": "object", "properties": _COMMON_PROPS, "required": _REQUIRED, "additionalProperties": False},
        "annotations": {"title": "스키마·표·링크 점검", "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": True},
    },
]

TOOL_NAMES = [t["name"] for t in TOOLS]

# ---------------------------------------------------------------------------
# 요청 제한 — 메모리만 사용(저장 없음), IP 는 프로세스마다 다른 salt 로 해시
# ---------------------------------------------------------------------------
class _RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits = {}
        self._salt = os.urandom(16)

    def _key(self, ip):
        return hmac.new(self._salt, (ip or "").encode("utf-8", "ignore"), hashlib.sha256).hexdigest()[:32]

    def check(self, ip):
        per_min = _env_int("RATE_LIMIT_PER_MIN", 20)
        per_hour = _env_int("RATE_LIMIT_PER_HOUR", 200)
        now = time.time()
        key = self._key(ip)
        with self._lock:
            if len(self._hits) > 20000:
                cutoff = now - 3600
                self._hits = {k: [t for t in v if t >= cutoff] for k, v in self._hits.items() if v and v[-1] >= cutoff}
            arr = [t for t in self._hits.get(key, []) if now - t < 3600]
            in_min = [t for t in arr if now - t < 60]
            if len(in_min) >= per_min:
                retry = int(60 - (now - in_min[0])) + 1
                return False, retry, f"분당 요청 한도({per_min}회)를 넘었습니다. {retry}초 뒤에 다시 시도해 주세요."
            if len(arr) >= per_hour:
                retry = int(3600 - (now - arr[0])) + 1
                return False, retry, f"시간당 요청 한도({per_hour}회)를 넘었습니다. {max(1, retry // 60)}분 뒤에 다시 시도해 주세요."
            arr.append(now)
            self._hits[key] = arr
            return True, 0, ""


_RATE = _RateLimiter()


def _env_int(name, default):
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def _env_float(name, default):
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


DEFAULT_ALLOWED_ORIGINS = frozenset({
    "https://claude.ai", "https://claude.com", "https://www.claude.com",
    "https://chatgpt.com", "https://chat.openai.com", "https://platform.openai.com",
    "https://cursor.com", "https://www.cursor.com", "https://cursor.sh", "https://www.cursor.sh",
    "https://smithery.ai", "https://www.smithery.ai", "https://glama.ai",
    "https://inspector.modelcontextprotocol.io",
})


def _origin_allowed(origin):
    o = (origin or "").strip().rstrip("/")
    if not o:
        return True
    if o in DEFAULT_ALLOWED_ORIGINS:
        return True
    extra = {x.strip().rstrip("/") for x in os.environ.get("ALLOWED_ORIGINS", "").split(",") if x.strip()}
    if o in extra:
        return True
    try:
        sp = urlsplit(o)
    except ValueError:
        return False
    host = (sp.hostname or "").lower()
    if sp.scheme in ("http", "https") and host in ("localhost", "127.0.0.1", "::1"):
        return True
    return False


# ---------------------------------------------------------------------------
# JSON-RPC
# ---------------------------------------------------------------------------
def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _rpc_result(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _rpc_error(mid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": mid, "error": err}


def _tool_text_result(mid, structured, text, is_error=False):
    res = {"content": [{"type": "text", "text": text}], "isError": bool(is_error)}
    if structured is not None and not is_error:
        res["structuredContent"] = structured
    return _rpc_result(mid, res)


# ---------------------------------------------------------------------------
# 툴 실행
# ---------------------------------------------------------------------------
def _audit_url(raw_url):
    """URL 한 장을 불러와 추출 결과(E)와 메타를 돌려준다. 홈이면 최근 글을 찾아 이동."""
    requested = fetcher.validate_target(fetcher.normalize_url(raw_url))
    page = fetcher.fetch_page(requested)
    html = page["html"]
    final_url = page["final_url"]
    meta = dict(page["meta"] or {})
    E = audit.extract(html, final_url)
    resolved = False
    if audit.is_list_page(final_url):
        post_url = audit.pick_post_link(E["root"], final_url)
        if post_url:
            try:
                post_page = fetcher.fetch_page(post_url)
                if len(post_page["html"]) > 500:
                    E2 = audit.extract(post_page["html"], post_page["final_url"])
                    E = E2
                    final_url = post_page["final_url"]
                    meta = dict(post_page["meta"] or {})
                    resolved = True
            except fetcher.FetchError:
                pass  # 글을 못 불러오면 홈 화면 그대로 진단 (웹 진단기와 같은 동작)
    return E, requested, resolved, meta


def _run_check_blog_seo(url):
    E, requested, resolved, meta = _audit_url(url)
    structured, text = audit.build_check_blog_seo(E, requested, resolved)
    structured["source"] = meta
    return structured, text


def _run_audit_post_meta(url):
    E, requested, resolved, meta = _audit_url(url)
    structured, text = audit.build_audit_post_meta(E, requested, resolved)
    structured["source"] = meta
    return structured, text


def _run_check_schema_and_links(url):
    E, requested, resolved, meta = _audit_url(url)
    structured, text = audit.build_check_schema_and_links(E, requested, resolved)
    structured["source"] = meta
    return structured, text


_TOOL_HANDLERS = {
    "check_blog_seo": _run_check_blog_seo,
    "audit_post_meta": _run_audit_post_meta,
    "check_schema_and_links": _run_check_schema_and_links,
}


def _dispatch(msg, ctx):
    """JSON-RPC 메시지 하나 처리 → (응답 dict | None, HTTP status)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        mid = msg.get("id") if isinstance(msg, dict) else None
        return _rpc_error(mid, -32600, "Invalid Request: jsonrpc must be \"2.0\""), 200
    if "method" not in msg:
        # 클라이언트가 보낸 응답 메시지(이 서버는 클라이언트로 요청을 보내지 않음) → 조용히 수락
        return None, 202
    method = msg.get("method")
    if not isinstance(method, str):
        return _rpc_error(msg.get("id"), -32600, "Invalid Request: method must be a string"), 200
    if "id" not in msg:
        # notification — 실행하지 않고 202 로 수락
        return None, 202
    mid = msg.get("id")
    params = msg.get("params")
    if not isinstance(params, dict):
        params = {}

    if method == "initialize":
        client_pv = params.get("protocolVersion")
        pv = client_pv if client_pv in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
        return _rpc_result(mid, {
            "protocolVersion": pv,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "title": SERVER_TITLE, "version": __version__,
                           "websiteUrl": WEBSITE},
            "instructions": INSTRUCTIONS,
        }), 200
    if method == "ping":
        return _rpc_result(mid, {}), 200
    if method == "tools/list":
        return _rpc_result(mid, {"tools": TOOLS}), 200
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments")
        if not isinstance(args, dict):
            args = {}
        if name not in _TOOL_HANDLERS:
            return _rpc_error(mid, -32602, f"Unknown tool: {name}. 사용 가능: {', '.join(TOOL_NAMES)}"), 200
        raw_url = args.get("url")
        if not isinstance(raw_url, str) or not raw_url.strip():
            return _rpc_error(mid, -32602, "Invalid params: 'url' (string) is required"), 200
        allowed, _retry, rmsg = _RATE.check(ctx.get("ip", "unknown"))
        if not allowed:
            return _rpc_error(mid, -32000, rmsg, {"retryable": True}), 429
        try:
            structured, text = _TOOL_HANDLERS[name](raw_url.strip())
        except fetcher.FetchError as e:
            return _tool_text_result(mid, None, f"진단하지 못했습니다: {e.message} (code: {e.code})", is_error=True), 200
        except Exception:  # noqa: BLE001
            return _tool_text_result(mid, None, "진단 중 예상치 못한 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.", is_error=True), 200
        return _tool_text_result(mid, structured, text), 200

    return _rpc_error(mid, -32601, f"Method not found: {method}"), 200


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _cors_headers(origin):
    hdrs = {
        "Access-Control-Allow-Origin": origin if origin else "*",
        "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version, Authorization",
        "Access-Control-Expose-Headers": "Mcp-Session-Id, MCP-Protocol-Version",
        "Access-Control-Max-Age": "600",
        "Vary": "Origin",
    }
    return hdrs


def _json_headers(origin, extra=None):
    h = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
    h.update(_cors_headers(origin))
    if extra:
        h.update(extra)
    return h


def _handle_mcp_post(headers, body, client_ip, origin):
    base = _json_headers(origin)

    token = os.environ.get("MCP_ACCESS_TOKEN", "").strip()
    if token:
        auth = headers.get("authorization", "")
        given = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not given or not hmac.compare_digest(given, token):
            return 401, _json_headers(origin, {"WWW-Authenticate": "Bearer"}), _dumps(
                _rpc_error(None, -32001, "인증이 필요합니다. Authorization: Bearer <token>"))

    pv = headers.get("mcp-protocol-version")
    if pv is not None and pv.strip() not in SUPPORTED_PROTOCOL_VERSIONS:
        return 400, base, _dumps(_rpc_error(None, -32600, f"Unsupported MCP-Protocol-Version: {pv}"))

    ctype = (headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype and ctype != "application/json":
        return 415, base, _dumps(_rpc_error(None, -32600, "Content-Type must be application/json"))

    max_body = _env_int("MAX_BODY_BYTES", 16384)
    if len(body) > max_body:
        return 413, base, _dumps(_rpc_error(None, -32600, f"요청 본문이 너무 큽니다(최대 {max_body}바이트)."))
    if not body:
        return 400, base, _dumps(_rpc_error(None, -32700, "Parse error: 요청 본문이 비어 있습니다."))
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return 400, base, _dumps(_rpc_error(None, -32700, "Parse error: JSON 이 아닙니다."))

    ctx = {"ip": client_ip or "unknown"}

    if isinstance(data, list):
        if not data:
            return 400, base, _dumps(_rpc_error(None, -32600, "Invalid Request: 빈 배열"))
        out = []
        status = 200
        for item in data:
            resp, st = _dispatch(item, ctx)
            if st == 429:
                status = 429
            if resp is not None:
                out.append(resp)
        if not out:
            return 202, base, b""
        return status, base, _dumps(out)

    if not isinstance(data, dict):
        return 400, base, _dumps(_rpc_error(None, -32600, "Invalid Request"))

    resp, st = _dispatch(data, ctx)
    if resp is None:
        return st, base, b""
    return st, base, _dumps(resp)


def _index_html():
    tools_html = "".join(f"<li><code>{t['name']}</code> — {t['title']}</li>" for t in TOOLS)
    return (
        "<!doctype html><html lang=\"ko\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>blogcheck MCP — 무료 블로그 SEO 진단</title>"
        "<style>body{font-family:system-ui,-apple-system,'Malgun Gothic',sans-serif;max-width:680px;margin:40px auto;padding:0 18px;line-height:1.65;color:#1f2a24}"
        "code{background:#eef2ee;padding:1px 6px;border-radius:5px;word-break:break-all}"
        "pre{background:#f4f1e8;padding:12px;border-radius:10px;overflow:auto;font-size:13px}"
        "a{color:#1d6b4f}</style></head><body>"
        "<h1>blogcheck MCP 서버</h1>"
        f"<p>무료 블로그 SEO 진단기 <a href=\"{WEBSITE}\">blogcheck.easymoney.kr</a> 의 20개 항목 진단 엔진을 "
        "MCP(Streamable HTTP)로 여는 읽기 전용 엔드포인트입니다. AI 비용 $0 — 고객이 쓰는 Claude·ChatGPT·Cursor 구독 위에서 동작합니다.</p>"
        "<h2>엔드포인트</h2><p><code>POST /mcp</code> (JSON-RPC 2.0, Streamable HTTP)</p>"
        "<h2>제공 툴</h2><ul>" + tools_html + "</ul>"
        "<h2>연결 예시 (Claude Desktop / Cursor)</h2>"
        "<pre>{ \"mcpServers\": { \"blogcheck\": { \"url\": \"https://&lt;이 서버 주소&gt;/mcp\" } } }</pre>"
        f"<p>진단 결과는 참고용이며 검색 순위를 보장하지 않습니다. 정밀 진단: <a href=\"{PAID_URL}\">크몽 #903318</a> "
        f"({PAID_PRICE_KRW:,}원) · 만든 곳: <a href=\"https://easymoney.kr/\">easymoney.kr</a></p>"
        "</body></html>"
    ).encode("utf-8")


def handle_http(method, path, headers, body, client_ip):
    """HTTP 요청 하나를 처리 → (status:int, headers:dict, body:bytes)."""
    method = (method or "GET").upper()
    headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    body = body or b""
    try:
        path_only = urlsplit(path or "/").path or "/"
    except ValueError:
        path_only = "/"
    origin = headers.get("origin")

    if origin is not None and not _origin_allowed(origin):
        return 403, _json_headers(None), _dumps({"error": "origin_not_allowed",
                                                 "message": "허용되지 않은 Origin 입니다."})

    if method == "OPTIONS":
        hdrs = _cors_headers(origin)
        hdrs["Allow"] = "POST, GET, OPTIONS"
        return 204, hdrs, b""

    if path_only in ("/mcp", "/mcp/", "/api/mcp", "/api/mcp/"):
        if method == "POST":
            return _handle_mcp_post(headers, body, client_ip, origin)
        if method in ("GET", "HEAD"):
            return 405, _json_headers(origin, {"Allow": "POST"}), _dumps({
                "error": "method_not_allowed",
                "message": "이 서버는 SSE 스트림을 제공하지 않습니다. POST /mcp 로 JSON-RPC 요청을 보내세요.",
            })
        return 405, _json_headers(origin, {"Allow": "POST, GET, OPTIONS"}), _dumps({
            "error": "method_not_allowed", "message": "세션이 없는 무상태 서버입니다. POST /mcp 만 사용하세요."})

    if path_only in ("/health", "/api/health"):
        payload = {"ok": True, "name": SERVER_NAME, "version": __version__,
                   "protocolVersions": list(SUPPORTED_PROTOCOL_VERSIONS), "tools": TOOL_NAMES,
                   "endpoint": "/mcp"}
        return 200, _json_headers(origin), _dumps(payload)

    if path_only == "/" and method in ("GET", "HEAD"):
        hdrs = {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
                "Access-Control-Allow-Origin": origin or "*", "Vary": "Origin"}
        return 200, hdrs, _index_html()

    return 404, _json_headers(origin), _dumps({"error": "not_found", "message": f"No route for {path_only}"})
