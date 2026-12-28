# blogcheck 무료 MCP MVP (`blogcheck-mcp`)

`blogcheck.easymoney.kr` 무료 진단 엔진(20개 항목 실측)을 **MCP 커넥터(`POST /mcp`, Streamable HTTP · JSON-RPC 2.0)** 로 여는 읽기 전용 서버입니다.

- **AI 비용 $0** — 서버는 OpenAI API 를 호출하지 않습니다. 고객이 자기 Claude · ChatGPT · Cursor 구독 위에서 이 커넥터를 붙여 씁니다.
- **무료 진단 유입 → 전환 퍼널** — 모든 결과의 마지막 줄에 `blogcheck.easymoney.kr` 무료 웹 리포트와 크몽 `#903318`(정밀 진단, 9,000원) 안내가 **1줄** 들어갑니다. 결과 본문을 광고로 채우지 않습니다.
- **표준 라이브러리만** — Python 3.10+ (Vercel 런타임 3.12). `requirements.txt` 의존성 없음. 로컬 `server.py` 와 Vercel `api/mcp.py` 가 같은 코어(`mcp_server/server_core.py`)를 씁니다.
- **읽기 전용 · 무저장** — 요청 URL·IP·진단 결과를 어디에도 저장/로그하지 않습니다(IP 는 레이트리밋 카운터용으로만 프로세스 메모리에 해시로 보관).

> 상태: 2026-12-28 로컬 검증(25/25) 후 **Vercel 공개 배포 완료** — 엔드포인트 **`https://blogcheck-mcp.vercel.app/mcp`** (무인증 공개, Function Region Seoul `icn1`). 배포 경위는 [DEPLOY.md](DEPLOY.md).

---

## 1. 폴더 구조

```
work/2026-12-28/blogcheck-mcp/
├── README.md                 이 문서 (툴 명세·연결법·보안)
├── DEPLOY.md                 공개 배포 단계(Vercel 권장) · DNS · 대안
├── server.py                 로컬 HTTP 서버 (127.0.0.1:8787, stdlib)
├── api/mcp.py                Vercel Python 서버리스 함수 (/api/mcp ← /mcp rewrite)
├── vercel.json               rewrite /mcp → /api/mcp, maxDuration 30, includeFiles mcp_server/**
├── .python-version           3.12
├── requirements.txt          (외부 패키지 없음)
├── mcp_server/
│   ├── __init__.py           이름·버전·링크 상수
│   ├── dom.py                초소형 DOM (html.parser 기반, 브라우저 DOM 흉내)
│   ├── audit.py              진단 엔진 20개 항목 + 툴 3종 결과/텍스트 빌더
│   ├── fetcher.py            SSRF 안전 페치(핀 연결·리다이렉트·gzip·문자셋·jina 폴백)
│   └── server_core.py        MCP JSON-RPC 디스패치 · CORS/Origin · 레이트리밋 · 라우팅
└── tests/
    ├── test_e2e.py           로컬 실서버 E2E 25종 (실제 easymoney.kr·티스토리 글 대상)
    └── test-results.json     위 실행 결과(응답 샘플·소요시간 포함) — 마지막 실행
```

---

## 2. 제공 툴 3종 (읽기 전용)

모든 툴의 입력은 `{"url": "<블로그 글 주소 또는 블로그 홈>"}` 하나입니다. 도메인만 넣으면 `https://` 를 붙이고, 홈/목록 주소면 **최신 글 링크를 찾아 그 글을 진단**합니다(웹 진단기와 같은 규칙). 네이버 블로그(`*.blog.naver.com`)는 외부 접속 제한으로 명확한 안내와 함께 거절합니다.

| 툴 | 하는 일 | 결과(텍스트 + `structuredContent`) |
|---|---|---|
| **`check_blog_seo`** | 웹 진단기와 같은 **20개 항목**으로 100점 만점 채점 | `score`, `grade`(양호≥80/주의≥60/위험), `verdict`, `areas`(tech/content/keyword %), `passed/failed`, `top_fixes`(가장 시급한 수정 3개: label·weight·detail·fix), `items`(20개 전체), `metrics`, `promo` |
| **`audit_post_meta`** | 메타·제목·구조 세부 점검 | `title`(길이·**권장 ≤38자**·사이트 기준 10~60자·status), `description`(길이·**권장 ≤155자**·기준 50~160자), `canonical`(유무·현재 주소 일치), `og`(og:title/description/image/url/type, twitter:card), `headings`(H1 개수, H2/H3 개수, 아웃라인, 단계 건너뜀), `images`(alt 누락 수·채움률·누락 목록), `issues`(심각도순) |
| **`check_schema_and_links`** | 구조화 데이터·표·링크 점검 | `jsonld`(블록 수·정상/파싱 오류·@type 목록·**FAQPage 유무**·질문/acceptedAnswer 수·Article 계열 유무), `tables`(개수·행 수), `links`(전체·내부·외부·외부 도메인·nofollow), `findings` |

- 툴 `annotations`: `readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true`, `openWorldHint: true`.
- `structuredContent` 는 2025-06-18 MCP 스펙의 구조화 결과 객체이고, `content[0].text` 는 같은 내용을 한국어 요약으로 담은 사람·모델용 텍스트입니다. 결과 마지막 줄은 항상 홍보 1줄:

  ```
  이 진단은 blogcheck.easymoney.kr 무료 진단기(20개 항목 실측)로 만들었습니다 — 웹 리포트: https://blogcheck.easymoney.kr/ · 정밀 진단(9,000원): https://kmong.com/gig/903318
  ```

- **제목 38자 / 메타 설명 155자** 기준은 easymoney.kr 작성 규칙이고, 웹 진단기 기준(제목 10~60자, 설명 50~160자)도 함께 `site_ok` / `recommended_ok` 로 반환합니다. 39~60자 제목이나 156~160자 설명은 `warn`(사이트 기준은 통과, 권장 기준 초과)입니다.
- 진단 실패(SSRF 차단·없는 도메인·404·HTML 아님 등)는 JSON-RPC 오류가 아니라 **`result.isError = true` + 한국어 사유**로 돌려줍니다. 모델이 사유를 보고 다른 URL 을 시도할 수 있습니다.
- 잘못된 호출(툴 이름 오류, `url` 누락)은 JSON-RPC `-32602` 입니다.

### 진단 20개 항목 (웹 진단기 `index.html` analyze() 와 동일)

| 영역 | key | 항목 | 가중치 |
|---|---|---|---|
| 기술 (37) | `https` | HTTPS 접속 | 6 |
| | `viewport` | 모바일 화면 설정 | 3 |
| | `title-len` | 제목 길이(10~60자) | 6 |
| | `desc` | 메타 설명(50~160자) | 6 |
| | `h1` | 대표 제목(h1) 1개 | 4 |
| | `canonical` | 표준 주소(canonical) | 3 |
| | `og` | 공유 미리보기(og:title + og:image) | 3 |
| | `indexable` | 검색 색인 허용(noindex 아님) | 4 |
| | `lang` | 언어 설정(lang) | 2 |
| 콘텐츠 (40) | `body` | 본문 분량 2,000자 이상 | 10 |
| | `headings` | 소제목(H2/H3) 3개 이상 | 7 |
| | `images` | 이미지 3장 이상 | 5 |
| | `alt` | 이미지 alt 80% 이상 | 8 |
| | `internal` | 내부 링크 5개 이상 | 6 |
| | `updated` | 최근 업데이트 표시 | 4 |
| 키워드 (28) | `match` | 제목·설명과 본문 핵심어 일치 | 9 |
| | `desc-kw` | 설명에 핵심어 포함 | 5 |
| | `density` | 핵심어 반복 적정(0.5~3%) | 6 |
| | `title-kw` | 제목 앞부분(13번째 글자 이내)에 핵심어 | 5 |
| | `alt-kw` | 이미지 설명에 핵심어 | 3 |

- 점수 = `round(득점 / 105 × 100)`, 영역% = 영역 득점/영역 만점.
- 본문 측정 범위: `.tt_article_useless_p_margin`, `.entry-content`, `.post-content`, `#article-view`, `.article-view`, `.post_body`, `article`, `main` 중 첫 매치(없으면 `body`) — 웹 진단기와 같은 우선순위.
- 핵심어(대표 키워드)는 제목 앞 6개 의미 단어 중 가장 긴 단어(없으면 본문 최빈어) — 웹 진단기 v1.5 로직 그대로.
- **패리티 검증(2026-12-28)** — 라이브 웹 도구 `blogcheck.easymoney.kr` 에 같은 티스토리 글을 넣어 비교:
  - 웹: **85점 양호**, 약한 곳 3개 = 메타 설명(+6) · 내부 링크(+6) · H1(+4)
  - MCP: **85점 양호**, `top_fixes` = 메타 설명(+6) · 내부 링크(+6) · H1(+4) — 20개 항목 중 19개가 상세 문구까지 일치, `body` 길이만 1자 차이(웹 5,721자 vs MCP 5,720자).
  - `easymoney.kr/pension-savings-irp-dec31-900-tax-credit/` — 웹·MCP 모두 **100점 양호, 약한 곳 없음**(20/20 통과).

---

## 3. 빠른 실행 (로컬)

```bash
cd work/2026-12-28/blogcheck-mcp
python3 server.py                 # → http://127.0.0.1:8787/mcp  (외부 의존성 0)
python3 tests/test_e2e.py         # E2E 25종 + tests/test-results.json 갱신 (약 15초)
```

curl 로 직접 확인:

```bash
BASE=http://127.0.0.1:8787

# 1) initialize
curl -s -X POST $BASE/mcp -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'

# 2) tools/list
curl -s -X POST $BASE/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'

# 3) tools/call
curl -s -X POST $BASE/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"check_blog_seo","arguments":{"url":"https://easymoney.kr/pension-savings-irp-dec31-900-tax-credit/"}}}'

# 4) 사람이 보는 안내 페이지 / 헬스체크
curl -s $BASE/health
```

실제 응답 예(요약, 2026-12-28 실행 — 전문은 `tests/test-results.json`):

```
[blogcheck 무료 SEO 진단] 85/100점 · 양호 — 이미 기본기가 갖춰져 있어요
대상: https://2conomic-freedom.tistory.com/entry/하이브리드차-개별소비세-감면-31일-종료 (요청 주소 https://2conomic-freedom.tistory.com/ 는 목록/홈이라 최근 글로 이동해 진단)
영역: 기술 73% · 콘텐츠 85% · 키워드 100% · 통과 17/20 (가중치 89/105)

가장 시급한 수정 3가지
1) 메타 설명(50~160자) (+6점, 현재: 400자(검색결과엔 앞 160자만 노출)) → 검색 결과에 보일 50~160자 설명을 직접 써 넣으세요.
2) 내부 링크 5개 이상 (+6점, 현재: 4개) → 관련 글을 5개 이상 내부 링크로 연결하세요.
3) 대표 제목(h1) 1개 (+4점, 현재: 2개) → 글의 대표 제목(h1)을 한 개만 두세요.
…
이 진단은 blogcheck.easymoney.kr 무료 진단기(20개 항목 실측)로 만들었습니다 — 웹 리포트: https://blogcheck.easymoney.kr/ · 정밀 진단(9,000원): https://kmong.com/gig/903318
```

---

## 4. AI 클라이언트 연결법 (배포 후 URL 기준)

현재 공개 엔드포인트는 **`https://blogcheck-mcp.vercel.app/mcp`** (Vercel 프로젝트 `blogcheck-mcp`, Production Branch `main`)입니다. OAuth·로그인 없이 URL 만 넣으면 붙습니다. (커스텀 도메인 `mcp.easymoney.kr` 은 아직 연결하지 않았습니다.)

**Claude Desktop** — `claude_desktop_config.json` 에 추가(설정 → Developer → Edit Config):

```json
{
  "mcpServers": {
    "blogcheck": { "type": "http", "url": "https://blogcheck-mcp.vercel.app/mcp" }
  }
}
```

**Claude.ai / Claude 앱(웹)** — Settings → Connectors → **Add custom connector** → 이름 `blogcheck`, URL `https://blogcheck-mcp.vercel.app/mcp` (OAuth 없음 → 그대로 저장).

**Cursor** — `~/.cursor/mcp.json` (또는 프로젝트 `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "blogcheck": { "url": "https://blogcheck-mcp.vercel.app/mcp" }
  }
}
```

**ChatGPT(커넥터 지원 버전)** — Settings → Connectors(개발자 모드) → Create → MCP 서버 URL 에 `https://blogcheck-mcp.vercel.app/mcp`.

**로컬 서버를 그대로 붙일 때**(같은 PC): URL 에 `http://127.0.0.1:8787/mcp` 를 넣습니다. `server.py` 는 기본으로 `127.0.0.1` 에만 바인딩합니다.

> 클라이언트별 메뉴 이름은 버전마다 조금씩 다릅니다. 공통점은 "MCP 서버 URL(HTTP)" 칸에 `…/mcp` 를 넣는다는 것입니다. Claude.ai 커스텀 커넥터는 Pro/Team/Enterprise 플랜에서 제공됩니다.

---

## 5. 프로토콜 계약 (MCP Streamable HTTP, 무상태)

| 항목 | 구현 |
|---|---|
| 엔드포인트 | `POST /mcp` (Vercel: `/mcp` → rewrite → `/api/mcp`) |
| 요청 헤더 | `Content-Type: application/json`, `Accept: application/json, text/event-stream`(권장), `MCP-Protocol-Version`(선택) |
| 응답 | `Content-Type: application/json; charset=utf-8` — JSON-RPC 2.0 단일 객체(또는 배치 배열). SSE 스트림 없음 |
| 알림(notification) | `id` 없는 메시지(`notifications/initialized`, `notifications/cancelled` 등) → **HTTP 202 + 빈 본문**, 실행하지 않음 |
| 세션 | 없음(무상태). `Mcp-Session-Id` 발급/요구 안 함. `GET /mcp`·`DELETE /mcp` → **405** (`Allow: POST`) |
| 프로토콜 버전 | `2025-06-18`(기본·최신), `2025-03-26`, `2024-11-05`. `initialize` 는 클라이언트가 보낸 지원 버전을 그대로 돌려줌. 지원 밖 `MCP-Protocol-Version` 헤더 → **400** |
| 메서드 | `initialize`, `ping`, `tools/list`, `tools/call` (그 외 → `-32601`) |
| `initialize` 결과 | `protocolVersion`, `capabilities: {tools: {listChanged: false}}`, `serverInfo: {name: "blogcheck-seo", title, version: "1.0.0", websiteUrl}`, `instructions`(모델용 사용 안내) |
| 인증 | 기본 **공개(무인증)**. 환경변수 `MCP_ACCESS_TOKEN` 을 넣으면 모든 POST 에 `Authorization: Bearer <token>` 필수(없으면 401) |
| 오류 코드 | `-32700` 파싱(400) · `-32600` 잘못된 요청(400/413/415) · `-32601` 메서드 없음(200) · `-32602` 툴/파라미터 오류(200) · `-32000` 레이트리밋(HTTP 429) · `-32001` 토큰 불일치(401) |
| Origin 검증 | `Origin` 헤더가 있으면 허용 목록(Claude·ChatGPT·Cursor·Smithery·Inspector·localhost 등, `ALLOWED_ORIGINS` 로 추가)만 허용, 아니면 403 — DNS 리바인딩 방지 |
| 본문 크기 | 16KB 초과 → 413 (`MAX_BODY_BYTES`) |

---

## 6. 보안 가드레일

**SSRF 방지 (`mcp_server/fetcher.py`)**
- `http`/`https` 만. `file:`·`ftp:` 등 → 거절.
- 표준 포트(80·443)만. 그 외 포트 → 거절. `user:pass@` 포함 URL → 거절.
- `localhost`, `*.localhost`, `*.local`, `*.internal`, `*.home.arpa`, `*.lan`, `*.corp`, `*.invalid` 등 예약 도메인 → 거절.
- IP 리터럴·DNS 해석 결과가 **공인 IP 가 아니면** 연결하지 않음(사설 10/8·172.16/12·192.168/16, 루프백 127/8·::1, 링크로컬 169.254/16·fe80::/10, CGNAT 100.64/10, 멀티캐스트·예약·문서용 대역 등 모두 차단 — `ipaddress.is_global` 기준).
- **핀 연결**: 해석해 검증한 IP 로 직접 소켓을 열어 연결(`_PinnedConnMixin`) — DNS 리바인딩으로 내부 주소에 붙는 것을 막음. TLS 는 `server_hostname` 으로 SNI·인증서 검증 유지.
- 리다이렉트 최대 5회, **매 홉마다** 위 검증과 해석을 다시 함.
- 실제 응답: 13종 차단 테스트(127.0.0.1·localhost·169.254.169.254·10.0.0.1·192.168.0.1·[::1]·metadata.google.internal·file://·ftp://·user:pass@·:6379·blog.naver.com·없는 도메인) 모두 도구 오류(`isError`)로 차단.

**응답·비용 제한**
- 소켓 타임아웃 12초, 요청 하나의 전체 예산 25초(홈→최근 글 2회 페치 포함).
- 응답 본문 상한: 전송 3MB → **압축 해제 기준 2MB** 상한(`zlib` 스트림 상한, gzip 폭탄 방지). 초과 시 잘라서 분석하고 `source.truncated=true`.
- `Content-Type` 이 HTML(`text/html`·`application/xhtml+xml`)이 아니면 거절(JSON·PDF 주소 실수 방지).
- `r.jina.ai` 폴백: 직접 가져오기가 403·429·451·5xx·타임아웃·연결 오류일 때 **1회**만(`x-respond-with: html`, `x-no-cache: true`). 404·401·비HTML·SSRF 차단은 폴백하지 않음. `ALLOW_JINA_FALLBACK=0` 으로 끌 수 있음.
- 요청 본문 16KB 상한(413), 레이트리밋: **분당 20회 / 시간당 200회** (IP 별, `RATE_LIMIT_PER_MIN`·`RATE_LIMIT_PER_HOUR` 조절, 초과 시 HTTP 429 + `-32000`).

**PII 비저장**
- 요청 URL·진단 내용·IP 를 로그/파일에 쓰지 않음(로컬 서버 기본 로그 꺼짐, Vercel 핸들러 로그 끔).
- 레이트리밋 키는 **프로세스마다 다른 랜덤 salt 로 HMAC 해시한 32자**만 메모리 dict 에 보관(1시간 지나면 폐기). 서버 재시작 시 사라짐.

---

## 7. 환경변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `PORT` / `HOST` | `8787` / `127.0.0.1` | 로컬 `server.py` 바인딩 |
| `RATE_LIMIT_PER_MIN` | `20` | IP 별 분당 `tools/call` 한도 |
| `RATE_LIMIT_PER_HOUR` | `200` | IP 별 시간당 한도 |
| `MAX_BODY_BYTES` | `16384` | JSON-RPC 요청 본문 상한 |
| `FETCH_TIMEOUT_SEC` | `12` | 대상 페이지 소켓 타임아웃 |
| `FETCH_TOTAL_TIMEOUT_SEC` | `25` | 요청 하나의 전체 예산 |
| `MAX_HTML_BYTES` | `2000000` | 압축 해제 후 HTML 상한 |
| `ALLOW_JINA_FALLBACK` | `1` | `0` 이면 r.jina.ai 폴백 끔 |
| `ALLOWED_ORIGINS` | (내장 목록) | Origin 허용 목록에 추가(쉼표 구분) |
| `MCP_ACCESS_TOKEN` | (없음) | 설정 시 `Authorization: Bearer <token>` 필수 |
| `MCP_LOG` | `0` | `1` 이면 로컬 서버가 최소 접속 로그 출력 |
| — | — | Vercel 어댑터(`api/mcp.py`)는 `X-Forwarded-For` 첫 IP·`X-Real-IP` 를 클라이언트 IP 로 씁니다 |

---

## 8. 로컬 검증 결과 (2026-12-28, `tests/test-results.json`)

- **25/25 통과** — Python 3.12.16, 로컬 `server.py` 실구동, 실제 `easymoney.kr`·`2conomic-freedom.tistory.com` 페이지 대상.
- 소요시간(로컬 서버 왕복 포함):

| 호출 | 소요 |
|---|---|
| `initialize` | 1 ms |
| `tools/list` | 1 ms |
| `check_blog_seo` (easymoney.kr 글, 100점) | 770 ms |
| `check_blog_seo` (티스토리 홈 → 최근 글 자동 선택, 85점) | 2,420 ms (2회 페치) |
| `audit_post_meta` (easymoney.kr 글) | 762 ms |
| `check_schema_and_links` (티스토리 글: BlogPosting, 표 3개, 내부 4·외부 6) | 1,267 ms |
| r.jina.ai 폴백 경로(강제 403→프록시) | 2,541 ms |

- 검증 항목: initialize(2025-06-18 / 2025-03-26 협상) · notifications 202 · tools/list 3툴 · tools/call 3툴 × 실제 글(홈 해석 포함) · ping · 알 수 없는 툴/url 누락 `-32602` · 깨진 JSON `-32700` · 알 수 없는 메서드 `-32601` · 배치 요청 · GET/DELETE 405 · OPTIONS CORS 204 · 나쁜 Origin 403 · 나쁜 `MCP-Protocol-Version` 400 · 16KB 초과 413 · SSRF 13종 차단 · 레이트리밋(분당 2회 설정) 3번째 429.

---

## 9. 한계·알아둘 것

- **네이버 블로그 미지원** — 웹 진단기와 같은 안내("외부 접속 제한(iframe·로그인)으로 진단이 어렵습니다…")로 거절합니다.
- **Vercel 서버리스에서 레이트리밋은 인스턴스별 메모리** — 여러 인스턴스가 뜨면 한도가 인스턴스 수만큼 늘어납니다(best-effort). 악용이 보이면 `MCP_ACCESS_TOKEN` 을 켜거나 Upstash/Redis 같은 공유 저장소로 옮기세요.
- **JS 엔진과 1자 차이** — `body` 글자 수에서 1자(5,721 vs 5,720) 차이가 날 수 있습니다(JS `\s` 문자 집합 차이). 점수·등급·판정에는 영향 없음(패리티 19/20 항목 완전 일치).
- **`title-kw`·`alt-kw` 빈 문서 가드** — 웹 JS 는 제목·본문이 비면 `indexOf("")=0` 으로 통과 처리되는 버그가 있어, MCP 포트에서는 빈 대표 키워드일 때 실패로 처리합니다.
- **Cloudflare Workers** — 현재 코드는 Python `http.client`/`socket` 기반이라 Workers(JS 런타임)에선 fetcher 를 `fetch` API 로 바꾸는 포팅이 필요합니다(코어·툴 로직은 그대로). 지금은 Vercel Python 서버리스(또는 Python 이 도는 아무 곳)가 가장 짧은 배포 경로입니다.
- **웹사이트 안내 문구** — `blogcheck.easymoney.kr` 페이지에 MCP 안내를 넣는 일은 배포 후 별도 작업(현재 사이트는 손대지 않음).
