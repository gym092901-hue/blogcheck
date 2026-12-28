#!/usr/bin/env python3
"""blogcheck MCP — 로컬 실서버 E2E 검증 (표준 라이브러리만).

로컬 서버(server.py)를 띄우고 실제 JSON-RPC 요청을 보낸다:
initialize → notifications/initialized → tools/list → tools/call(3툴, 실제 easymoney.kr·티스토리 글)
+ 프로토콜·보안 가드레일(SSRF·Origin·크기·레이트리밋·오류 응답).

결과는 tests/test-results.json 에 저장한다.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "server.py")

EASY_POST = "https://easymoney.kr/pension-savings-irp-dec31-900-tax-credit/"
TISTORY_POST = ("https://2conomic-freedom.tistory.com/entry/"
                "%EB%8C%80%EC%A4%91%EA%B5%90%ED%86%B5-%EC%86%8C%EB%93%9D%EA%B3%B5%EC%A0%9C-40-"
                "%ED%8F%90%EC%A7%80-12%EC%9B%94-31%EC%9D%BC-%EB%A7%88%EA%B0%90")
TISTORY_HOME = "https://2conomic-freedom.tistory.com"

RESULTS = []
TIMINGS = {}


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(port, extra_env=None):
    env = dict(os.environ)
    env.update({"PORT": str(port), "HOST": "127.0.0.1", "RATE_LIMIT_PER_MIN": "60",
                "RATE_LIMIT_PER_HOUR": "500", "MCP_LOG": "0"})
    if extra_env:
        env.update(extra_env)
    proc = subprocess.Popen([sys.executable, SERVER], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            if proc.poll() is not None:
                out, err = proc.communicate()
                raise RuntimeError(f"server died: {out!r} {err!r}")
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def http(base, method, path, body=None, headers=None, timeout=60):
    url = base + path
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        hdrs.setdefault("Content-Type", "application/json")
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            status = r.status
            rh = {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        raw = e.read()
        status = e.code
        rh = {k.lower(): v for k, v in e.headers.items()}
    elapsed = time.time() - t0
    parsed = None
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = None
    return status, rh, raw, parsed, elapsed


def check(name, cond, detail=""):
    RESULTS.append({"name": name, "pass": bool(cond), "detail": detail})
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return bool(cond)


def rpc(base, payload, headers=None, timeout=60):
    h = {"Accept": "application/json, text/event-stream"}
    if headers:
        h.update(headers)
    return http(base, "POST", "/mcp", payload, h, timeout)


def main():
    port = free_port()
    proc = start_server(port)
    base = f"http://127.0.0.1:{port}"
    samples = {}
    try:
        # 1) health
        st, rh, raw, js, el = http(base, "GET", "/health")
        check("GET /health → 200 + 툴 3개", st == 200 and js and js.get("ok") and len(js.get("tools", [])) == 3,
              f"status={st} tools={js.get('tools') if js else None}")

        # 2) initialize
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "e2e-test", "version": "1.0"}}})
        res = (js or {}).get("result", {})
        check("initialize → protocolVersion·serverInfo·tools capability",
              st == 200 and res.get("protocolVersion") == "2025-06-18"
              and res.get("serverInfo", {}).get("name") == "blogcheck-seo"
              and "tools" in res.get("capabilities", {}) and "instructions" in res,
              f"status={st} protocol={res.get('protocolVersion')} server={res.get('serverInfo', {}).get('name')} ({el*1000:.0f}ms)")
        check("Content-Type application/json (SSE 아님)", rh.get("content-type", "").startswith("application/json"),
              rh.get("content-type", ""))
        TIMINGS["initialize_ms"] = round(el * 1000)

        # 2b) 구버전 프로토콜 협상
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 2, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "old", "version": "1"}}})
        check("initialize(2025-03-26) → 같은 버전으로 응답", js["result"]["protocolVersion"] == "2025-03-26",
              js["result"]["protocolVersion"])

        # 3) notifications/initialized → 202 본문 없음
        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                  headers={"MCP-Protocol-Version": "2025-06-18"})
        check("notifications/initialized → 202 + 빈 본문", st == 202 and raw == b"", f"status={st} body={raw[:60]!r}")

        # 4) tools/list
        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
                                  headers={"MCP-Protocol-Version": "2025-06-18"})
        tools = js["result"]["tools"]
        names = [t["name"] for t in tools]
        check("tools/list → 3툴(이름·inputSchema.url·readOnlyHint)",
              names == ["check_blog_seo", "audit_post_meta", "check_schema_and_links"]
              and all(t["inputSchema"]["required"] == ["url"] and t["annotations"]["readOnlyHint"] for t in tools),
              f"tools={names} ({el*1000:.0f}ms)")
        TIMINGS["tools_list_ms"] = round(el * 1000)

        # 4b) ping
        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 4, "method": "ping"})
        check("ping → {}", st == 200 and js.get("result") == {}, str(js))

        # 5) tools/call: check_blog_seo (easymoney.kr 실제 글)
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "check_blog_seo", "arguments": {"url": EASY_POST}}})
        r = js["result"]
        sc = r.get("structuredContent", {})
        TIMINGS["check_blog_seo_easymoney_ms"] = round(el * 1000)
        check("check_blog_seo(easymoney.kr 글) → 점수·등급·수정3·홍보1줄",
              st == 200 and r.get("isError") is False and isinstance(sc.get("score"), int)
              and 0 <= sc["score"] <= 100 and sc.get("grade") in ("양호", "주의", "위험")
              and len(sc.get("top_fixes", [])) <= 3 and len(sc.get("items", [])) == 20
              and "blogcheck.easymoney.kr" in r["content"][0]["text"]
              and "kmong.com/gig/903318" in r["content"][0]["text"]
              and r["content"][0]["text"].strip().splitlines()[-1].startswith("이 진단은"),
              f"score={sc.get('score')} grade={sc.get('grade')} areas={sc.get('areas')} ({el*1000:.0f}ms)")
        samples["check_blog_seo_easymoney"] = {"structured": sc, "text": r["content"][0]["text"],
                                               "elapsed_ms": round(el * 1000)}

        # 5b) tools/call: check_blog_seo (티스토리 홈 → 최근 글 이동)
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 11, "method": "tools/call",
            "params": {"name": "check_blog_seo", "arguments": {"url": TISTORY_HOME}}})
        r = js["result"]
        sc = r.get("structuredContent", {})
        TIMINGS["check_blog_seo_tistory_home_ms"] = round(el * 1000)
        check("check_blog_seo(티스토리 홈) → 최근 글 자동 선택",
              r.get("isError") is False and sc.get("resolved_from_homepage") is True
              and sc.get("audited_url") != TISTORY_HOME and "/entry/" in sc.get("audited_url", ""),
              f"audited={sc.get('audited_url', '')[:90]} score={sc.get('score')} ({el*1000:.0f}ms)")
        samples["check_blog_seo_tistory_home"] = {"structured": sc, "text": r["content"][0]["text"],
                                                  "elapsed_ms": round(el * 1000)}

        # 6) tools/call: audit_post_meta (easymoney 글)
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 12, "method": "tools/call",
            "params": {"name": "audit_post_meta", "arguments": {"url": EASY_POST}}})
        r = js["result"]
        sc = r.get("structuredContent", {})
        TIMINGS["audit_post_meta_easymoney_ms"] = round(el * 1000)
        check("audit_post_meta(easymoney.kr 글) → 제목38·설명155·OG·canonical·계층·alt",
              r.get("isError") is False
              and sc.get("title", {}).get("recommended_max") == 38
              and sc.get("description", {}).get("recommended_max") == 155
              and "canonical" in sc and "og" in sc and "outline" in sc.get("headings", {})
              and "missing_alt" in sc.get("images", {})
              and "kmong.com/gig/903318" in r["content"][0]["text"],
              f"title_len={sc.get('title', {}).get('length')} desc_len={sc.get('description', {}).get('length')} "
              f"h2={sc.get('headings', {}).get('h2_count')} alt_missing={sc.get('images', {}).get('missing_alt')} ({el*1000:.0f}ms)")
        samples["audit_post_meta_easymoney"] = {"structured": sc, "text": r["content"][0]["text"],
                                                "elapsed_ms": round(el * 1000)}

        # 7) tools/call: check_schema_and_links (티스토리 글)
        st, rh, raw, js, el = rpc(base, {
            "jsonrpc": "2.0", "id": 13, "method": "tools/call",
            "params": {"name": "check_schema_and_links", "arguments": {"url": TISTORY_POST}}})
        r = js["result"]
        sc = r.get("structuredContent", {})
        TIMINGS["check_schema_and_links_tistory_ms"] = round(el * 1000)
        check("check_schema_and_links(티스토리 글) → JSON-LD/FAQ/표/링크",
              r.get("isError") is False and "jsonld" in sc and "tables" in sc and "links" in sc
              and sc["links"]["total"] >= sc["links"]["internal"]
              and "kmong.com/gig/903318" in r["content"][0]["text"],
              f"jsonld={sc.get('jsonld', {}).get('types')} faq={sc.get('jsonld', {}).get('has_faq_page')} "
              f"tables={sc.get('tables')} links={sc.get('links', {}).get('internal')}/{sc.get('links', {}).get('external')} ({el*1000:.0f}ms)")
        samples["check_schema_and_links_tistory"] = {"structured": sc, "text": r["content"][0]["text"],
                                                     "elapsed_ms": round(el * 1000)}

        # 8) JSON-RPC 오류 처리
        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                                         "params": {"name": "no_such_tool", "arguments": {"url": EASY_POST}}})
        check("알 수 없는 툴 → JSON-RPC -32602", st == 200 and js["error"]["code"] == -32602, str(js.get("error")))

        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 21, "method": "tools/call",
                                         "params": {"name": "check_blog_seo", "arguments": {}}})
        check("url 누락 → JSON-RPC -32602", st == 200 and js["error"]["code"] == -32602, str(js.get("error")))

        st, rh, raw, js, el = rpc(base, b"{not json")
        check("깨진 JSON → 400 + -32700", st == 400 and js and js["error"]["code"] == -32700, f"status={st} {js}")

        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 22, "method": "nope/method"})
        check("알 수 없는 메서드 → -32601", st == 200 and js["error"]["code"] == -32601, str(js.get("error")))

        st, rh, raw, js, el = rpc(base, [{"jsonrpc": "2.0", "id": 23, "method": "ping"},
                                         {"jsonrpc": "2.0", "id": 24, "method": "tools/list"}])
        check("배치 요청 → 배열 응답 2개", st == 200 and isinstance(js, list) and len(js) == 2, f"len={len(js) if js else None}")

        st, rh, raw, js, el = rpc(base, [{"jsonrpc": "2.0", "method": "notifications/initialized"}])
        check("알림만 있는 배치 → 202 빈 본문", st == 202 and raw == b"", f"status={st}")

        # 9) 전송 계층 가드레일
        st, rh, raw, js, el = http(base, "GET", "/mcp")
        check("GET /mcp → 405 (SSE 미지원 명시)", st == 405 and rh.get("allow") == "POST", f"status={st}")

        st, rh, raw, js, el = http(base, "DELETE", "/mcp")
        check("DELETE /mcp → 405 (무상태)", st == 405, f"status={st}")

        st, rh, raw, js, el = http(base, "OPTIONS", "/mcp", headers={"Origin": "https://claude.ai",
                                                                      "Access-Control-Request-Method": "POST"})
        check("OPTIONS(Claude.ai Origin) → 204 + CORS 허용", st == 204 and rh.get("access-control-allow-origin") == "https://claude.ai",
              f"status={st} acao={rh.get('access-control-allow-origin')}")

        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 30, "method": "ping"},
                                  headers={"Origin": "https://evil.example"})
        check("허용되지 않은 Origin → 403", st == 403, f"status={st}")

        st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 31, "method": "ping"},
                                  headers={"MCP-Protocol-Version": "1999-01-01"})
        check("지원하지 않는 MCP-Protocol-Version → 400", st == 400, f"status={st}")

        big = {"jsonrpc": "2.0", "id": 32, "method": "ping", "params": {"pad": "x" * 20000}}
        st, rh, raw, js, el = rpc(base, big)
        check("본문 16KB 초과 → 413", st == 413, f"status={st}")

        # 10) SSRF 가드레일 (실제 요청을 보내지 않고 도구 오류로 반환)
        blocked = [
            ("http://127.0.0.1:8787/mcp", "loopback IPv4"),
            ("http://localhost/", "localhost"),
            ("http://169.254.169.254/latest/meta-data/", "클라우드 메타데이터"),
            ("http://10.0.0.1/", "사설망 10/8"),
            ("http://192.168.0.1/", "사설망 192.168/16"),
            ("http://[::1]/", "IPv6 loopback"),
            ("http://metadata.google.internal/", ".internal"),
            ("file:///etc/passwd", "file 스킴"),
            ("ftp://example.com/", "ftp 스킴"),
            ("https://user:pass@example.com/", "계정정보 포함"),
            ("https://example.com:6379/", "비표준 포트"),
            ("https://blog.naver.com/gym0929", "네이버 블로그"),
            ("https://no-such-domain-blogcheck-zz9.invalid/", "없는 도메인"),
        ]
        ssrf_ok = True
        for i, (u, why) in enumerate(blocked):
            st, rh, raw, js, el = rpc(base, {"jsonrpc": "2.0", "id": 40 + i, "method": "tools/call",
                                             "params": {"name": "check_blog_seo", "arguments": {"url": u}}}, timeout=30)
            ok = st == 200 and js and js.get("result", {}).get("isError") is True and el < 8
            if not ok:
                ssrf_ok = False
                check(f"SSRF 차단: {u} ({why})", False, f"status={st} resp={str(js)[:200]} ({el:.2f}s)")
            elif i == 0:
                samples["ssrf_blocked_example"] = {"url": u, "text": js["result"]["content"][0]["text"]}
        check(f"SSRF·잘못된 주소 {len(blocked)}종 모두 도구 오류(isError)로 차단", ssrf_ok,
              samples.get("ssrf_blocked_example", {}).get("text", ""))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # 11) 레이트리밋: 분당 2회로 띄운 별도 서버
    port2 = free_port()
    proc2 = start_server(port2, extra_env={"RATE_LIMIT_PER_MIN": "2"})
    base2 = f"http://127.0.0.1:{port2}"
    try:
        codes = []
        for i in range(3):
            st, rh, raw, js, el = rpc(base2, {"jsonrpc": "2.0", "id": 50 + i, "method": "tools/call",
                                              "params": {"name": "check_blog_seo", "arguments": {"url": "http://127.0.0.1/"}}})
            codes.append((st, (js or {}).get("error", {}).get("code") if isinstance(js, dict) and "error" in js else None))
        check("레이트리밋(분당 2회) → 3번째 호출 429 + -32000",
              codes[0][0] == 200 and codes[1][0] == 200 and codes[2][0] == 429 and codes[2][1] == -32000,
              str(codes))
    finally:
        proc2.terminate()
        try:
            proc2.wait(timeout=5)
        except Exception:
            proc2.kill()

    passed = sum(1 for r in RESULTS if r["pass"])
    total = len(RESULTS)
    out = {
        "when": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "python": sys.version.split()[0],
        "summary": {"passed": passed, "total": total, "all_pass": passed == total},
        "timings_ms": TIMINGS,
        "checks": RESULTS,
        "samples": samples,
    }
    with open(os.path.join(HERE, "test-results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n{passed}/{total} 통과 — 결과: {os.path.join(HERE, 'test-results.json')}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
