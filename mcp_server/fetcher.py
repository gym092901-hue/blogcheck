"""안전한 페이지 가져오기 — SSRF 방지·크기/시간 제한·문자셋 처리 (표준 라이브러리만).

- http/https 만, 표준 포트(80/443)만, user:pass@ 금지
- localhost·내부 도메인 금지, IP 리터럴·DNS 해석 결과가 공인 IP 가 아니면 연결하지 않음
- 연결은 해석해 검증한 IP 로 직접 연결(pinned)해서 DNS 리바인딩으로 내부 주소에 붙지 않게 함
- 리다이렉트는 최대 5회, 매 홉마다 다시 검증
- 응답은 압축 해제 기준 2MB 상한, 12초 소켓 타임아웃·25초 전체 예산
- 직접 가져오기가 막히면(403·429·5xx·타임아웃 등) r.jina.ai 프록시로 한 번 더 시도
"""
from __future__ import annotations

import http.client
import ipaddress
import os
import re
import socket
import time
import zlib
from urllib.parse import urljoin, urlsplit, urlunsplit

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

MAX_REDIRECTS = 5
MAX_WIRE_BYTES = 3_000_000
MAX_HTML_BYTES_DEFAULT = 2_000_000
FETCH_TIMEOUT_DEFAULT = 12.0
FETCH_TOTAL_TIMEOUT_DEFAULT = 25.0

BLOCKED_HOST_SUFFIXES = (
    "localhost", ".localhost", ".local", ".internal", ".localdomain",
    ".home.arpa", ".lan", ".intranet", ".corp", ".test", ".invalid", ".example", ".onion",
)

_NAVER_BLOG_MSG = (
    "네이버 블로그(blog.naver.com)는 외부 접속 제한(iframe·로그인)으로 진단이 어렵습니다. "
    "티스토리·워드프레스·독립 도메인 주소로 시도해 주세요."
)


class FetchError(Exception):
    def __init__(self, message, code="fetch_error", status=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def _max_html_bytes():
    try:
        return int(os.environ.get("MAX_HTML_BYTES", str(MAX_HTML_BYTES_DEFAULT)))
    except ValueError:
        return MAX_HTML_BYTES_DEFAULT


def _fetch_timeout():
    try:
        return float(os.environ.get("FETCH_TIMEOUT_SEC", str(FETCH_TIMEOUT_DEFAULT)))
    except ValueError:
        return FETCH_TIMEOUT_DEFAULT


def _total_timeout():
    try:
        return float(os.environ.get("FETCH_TOTAL_TIMEOUT_SEC", str(FETCH_TOTAL_TIMEOUT_DEFAULT)))
    except ValueError:
        return FETCH_TOTAL_TIMEOUT_DEFAULT


def _allow_jina():
    return os.environ.get("ALLOW_JINA_FALLBACK", "1") != "0"


def _validate_public_ip(ip):  # ipaddress.IPv4Address | IPv6Address
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
        raise FetchError("내부 네트워크·로컬 주소는 점검할 수 없습니다.", "blocked_private_ip")


def normalize_url(raw):
    v = (raw or "").strip()
    if not v:
        raise FetchError("URL이 비어 있습니다. 예: https://내블로그.tistory.com/entry/글주소", "invalid_url")
    if len(v) > 2048:
        raise FetchError("URL이 너무 깁니다.", "invalid_url")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", v, re.I):
        v = "https://" + v
    try:
        sp = urlsplit(v)
        port = sp.port
    except ValueError:
        raise FetchError("주소 형식이 올바르지 않습니다.", "invalid_url")
    scheme = sp.scheme.lower()
    if scheme not in ("http", "https"):
        raise FetchError("http/https 주소만 점검할 수 있습니다.", "invalid_url")
    if sp.username or sp.password:
        raise FetchError("로그인 정보(user:pass@)가 들어 있는 주소는 점검할 수 없습니다.", "blocked_url")
    if port not in (None, 80, 443):
        raise FetchError("표준 포트(80·443)가 아닌 주소는 점검할 수 없습니다.", "blocked_url")
    if not sp.hostname:
        raise FetchError("도메인이 없는 주소입니다. 예: https://내블로그.tistory.com", "invalid_url")
    netloc = sp.netloc.lower()
    return urlunsplit((scheme, netloc, sp.path or "/", sp.query, ""))


def validate_target(url):
    """스킴·호스트·IP 리터럴 검증 (DNS 해석은 연결 직전 _resolve_public 에서)."""
    sp = urlsplit(url)
    host = (sp.hostname or "").lower().rstrip(".")
    if not host:
        raise FetchError("도메인이 없는 주소입니다.", "invalid_url")
    # IP 리터럴이면 바로 공인 IP 인지 검사
    try:
        ip = ipaddress.ip_address(host)
        _validate_public_ip(ip)
        return url
    except ValueError:
        pass
    if host == "localhost" or any(host.endswith(sfx) for sfx in BLOCKED_HOST_SUFFIXES):
        raise FetchError("로컬·내부 예약 도메인(localhost, .local, .invalid 등)은 점검할 수 없습니다.", "blocked_private_ip")
    if "." not in host:
        raise FetchError("도메인 주소를 입력해 주세요. 예: https://내블로그.tistory.com", "invalid_url")
    if host.startswith("blog.naver.com") or host.startswith("m.blog.naver.com") or host.endswith(".blog.naver.com"):
        raise FetchError(_NAVER_BLOG_MSG, "unsupported_host")
    return url


def _resolve_public(host, port):
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("도메인을 찾을 수 없습니다. 주소 철자를 확인해 주세요.", "dns_error")
    except OSError:
        raise FetchError("도메인 조회에 실패했습니다.", "dns_error")
    if not infos:
        raise FetchError("도메인을 찾을 수 없습니다.", "dns_error")
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise FetchError("주소를 해석하지 못했습니다.", "dns_error")
        _validate_public_ip(ip)
    return infos


class _PinnedConnMixin:
    """DNS 해석·검증 결과의 IP 로만 실제 연결한다(리바인딩 방지)."""

    def connect(self):
        infos = _resolve_public(self.host, self.port)
        sock = None
        last_err = None
        for af, socktype, proto, _canon, sa in infos:
            s = None
            try:
                s = socket.socket(af, socktype, proto)
                s.settimeout(self.timeout)
                s.connect(sa)
                sock = s
                break
            except OSError as e:
                last_err = e
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
        if sock is None:
            raise FetchError(
                f"대상 서버에 연결하지 못했습니다. ({type(last_err).__name__ if last_err else 'error'})",
                "connect_error",
            )
        if isinstance(self, http.client.HTTPSConnection):
            try:
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            except Exception:
                try:
                    sock.close()
                except OSError:
                    pass
                raise FetchError("HTTPS 연결(인증서 확인)에 실패했습니다.", "tls_error")
        else:
            self.sock = sock


class _PinnedHTTP(_PinnedConnMixin, http.client.HTTPConnection):
    pass


class _PinnedHTTPS(_PinnedConnMixin, http.client.HTTPSConnection):
    pass


def _decode_html(data, content_type):
    charset = None
    m = re.search(r'charset=["\']?([\w-]+)', content_type or "", re.I)
    if m:
        charset = m.group(1)
    if not charset:
        head = data[:4096].decode("ascii", errors="ignore")
        m2 = re.search(r'<meta[^>]+charset=["\']?([\w-]+)', head, re.I)
        if not m2:
            m2 = re.search(r'content=["\'][^"\']*charset=([\w-]+)', head, re.I)
        if m2:
            charset = m2.group(1)
    cs = (charset or "utf-8").lower()
    if cs in ("euc-kr", "euckr", "ks_c_5601-1987", "ksc5601", "cp949", "ms949"):
        cs = "cp949"
    try:
        return data.decode(cs, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def _request_once(url, timeout, extra_headers=None):
    sp = urlsplit(url)
    scheme = sp.scheme.lower()
    host = sp.hostname
    port = sp.port or (443 if scheme == "https" else 80)
    conn = (_PinnedHTTPS if scheme == "https" else _PinnedHTTP)(host, port, timeout=timeout)
    path = sp.path or "/"
    if sp.query:
        path += "?" + sp.query
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
        "Accept-Encoding": "gzip",
        "Connection": "close",
    }
    if extra_headers:
        headers.update(extra_headers)
    try:
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        hdrs = {}
        for k, v in resp.getheaders():
            hdrs[k.lower()] = v
        body = b""
        truncated = False
        if 200 <= status < 300:
            cl = hdrs.get("content-length", "")
            if cl.isdigit() and int(cl) > MAX_WIRE_BYTES:
                body = resp.read(MAX_WIRE_BYTES)
                truncated = True
            else:
                body = resp.read(MAX_WIRE_BYTES + 1)
                if len(body) > MAX_WIRE_BYTES:
                    body = body[:MAX_WIRE_BYTES]
                    truncated = True
        return {"status": status, "headers": hdrs, "body": body, "truncated": truncated}
    except FetchError:
        raise
    except (socket.timeout, TimeoutError):
        raise FetchError("대상 페이지 응답이 느려 시간이 초과됐습니다.", "timeout")
    except (OSError, http.client.HTTPException):
        raise FetchError("대상 페이지를 불러오지 못했습니다.", "network_error")
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _decompress(body, headers, truncated):
    limit = _max_html_bytes()
    enc = (headers.get("content-encoding") or "").lower()
    if "gzip" in enc:
        try:
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data = d.decompress(body, limit)
            if d.unconsumed_tail:
                truncated = True
        except zlib.error:
            raise FetchError("응답 압축(gzip)을 해제하지 못했습니다.", "decode_error")
    elif "deflate" in enc:
        try:
            d = zlib.decompressobj()
            data = d.decompress(body, limit)
            if d.unconsumed_tail:
                truncated = True
        except zlib.error:
            data = body[:limit]
    else:
        data = body[:limit]
        if len(body) > limit:
            truncated = True
    return data, truncated


def _fetch_direct(url, deadline, allow_non_html=False, extra_headers=None):
    current = url
    for hop in range(MAX_REDIRECTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0.2:
            raise FetchError("시간이 초과됐습니다.", "timeout")
        timeout = min(_fetch_timeout(), remaining)
        r = _request_once(current, timeout, extra_headers)
        status = r["status"]
        loc = r["headers"].get("location")
        if status in (301, 302, 303, 307, 308) and loc:
            if hop == MAX_REDIRECTS:
                raise FetchError("리다이렉트가 너무 많습니다.", "too_many_redirects")
            nxt = normalize_url(urljoin(current, loc.strip()))
            validate_target(nxt)
            current = nxt
            continue
        if not (200 <= status < 300):
            raise FetchError(f"대상 페이지가 HTTP {status} 를 돌려줬습니다.", "http_status", status=status)
        ctype = (r["headers"].get("content-type") or "").split(";")[0].strip().lower()
        if not allow_non_html and ctype and ctype not in ("text/html", "application/xhtml+xml"):
            raise FetchError(
                f"HTML 페이지가 아닙니다 (Content-Type: {ctype}). 블로그 글 주소를 넣어 주세요.", "not_html"
            )
        data, truncated = _decompress(r["body"], r["headers"], r["truncated"])
        html = _decode_html(data, r["headers"].get("content-type", ""))
        if len(html) < 200:
            raise FetchError("페이지 내용이 비어 있습니다. 주소를 확인해 주세요.", "empty")
        if "MobileErrorView.naver" in current:
            raise FetchError(_NAVER_BLOG_MSG, "unsupported_host")
        return html, current, {
            "status": status, "wire_bytes": len(r["body"]), "truncated": truncated,
        }
    raise FetchError("리다이렉트가 너무 많습니다.", "too_many_redirects")


def _fetch_via_jina(url):
    jina_url = "https://r.jina.ai/" + url
    deadline = time.monotonic() + 20.0
    html, final, meta = _fetch_direct(
        jina_url, deadline, allow_non_html=True,
        extra_headers={"x-respond-with": "html", "x-no-cache": "true"},
    )
    low = html[:4000].lower()
    if len(html) < 500 or ("<html" not in low and "<!doctype" not in low and "<body" not in low
                           and "<article" not in low and "<div" not in low and "<h1" not in low):
        raise FetchError("프록시가 HTML을 돌려주지 않았습니다.", "proxy_error")
    return html, final, meta


def fetch_page(raw_url):
    """검증된 URL 로 HTML 을 가져온다. 성공 시 dict(html, final_url, meta)."""
    url = validate_target(normalize_url(raw_url))
    t0 = time.monotonic()
    deadline = t0 + _total_timeout()
    direct_err = None
    try:
        html, final, meta = _fetch_direct(url, deadline)
        meta.update({"source": "direct", "fetch_ms": int((time.monotonic() - t0) * 1000)})
        return {"html": html, "final_url": final, "meta": meta}
    except FetchError as e:
        direct_err = e
        if e.code in ("blocked_private_ip", "blocked_url", "invalid_url", "unsupported_host",
                      "not_html", "dns_error", "too_many_redirects", "decode_error"):
            raise
        if e.status in (400, 401, 404, 405, 410):
            # 400·401·404·405·410 은 프록시로 가도 결과가 같으므로 그대로 알린다.
            # 403·429·451·5xx·타임아웃·연결 오류는 프록시(r.jina.ai)로 한 번 더 시도한다.
            raise
        if not _allow_jina():
            raise
    try:
        html, _final, meta = _fetch_via_jina(url)
        meta.update({
            "source": "r.jina.ai", "fetch_ms": int((time.monotonic() - t0) * 1000),
            "direct_error": direct_err.code,
        })
        return {"html": html, "final_url": url, "meta": meta}
    except FetchError:
        raise direct_err
