# 공개 배포 절차 — blogcheck MCP (`/mcp`)

> **2026-12-28 배포 완료** — Vercel 프로젝트 `blogcheck-mcp` (팀 `ace-s-projects10`, Production Branch `main`, Function Region Seoul `icn1`, 무인증 공개).
> 공개 엔드포인트: **`https://blogcheck-mcp.vercel.app/mcp`**
> · GitHub `gym092901-hue/blogcheck` 의 새 `main` 브랜치에 push (`gh-pages` 브랜치는 그대로 — GitHub Pages `blogcheck.easymoney.kr` 무영향).
> · `blogcheck.vercel.app` 은 다른 Vercel 계정이 이미 쓰고 있어 프로젝트 이름을 `blogcheck-mcp` 로 정했습니다. 커스텀 도메인 `mcp.easymoney.kr` 은 아직 연결하지 않았습니다.

> 아래는 배포 전에 정리한 절차 문서입니다(실제 실행은 위와 같이 완료).

## 0. 현재 `blogcheck.easymoney.kr` 실측 (2026-12-28)

| 항목 | 실제 값 |
|---|---|
| 저장소 | GitHub `gym092901-hue/blogcheck` — **public**, 기본 브랜치 `gh-pages` (브랜치 1개) |
| 호스팅 | **GitHub Pages** (source: `gh-pages` / `/`, HTTPS 강제, 상태 `built`) |
| 도메인 | `blogcheck.easymoney.kr` — GitHub Pages custom domain(`CNAME` 파일 = `blogcheck.easymoney.kr`), DNS 는 Cafe24 에서 `blogcheck.easymoney.kr CNAME gym092901-hue.github.io.` (TTL 1800) |
| 최신 배포 | 커밋 `68093d7` (2026-12-24 12:10 UTC) "AI 앱·웹 오류 수정 19,000원~ 슬롯 준비(FIX_URL 빈 값 → 숨김)" · `index.html` 36,443B, `Last-Modified 2026-12-24 12:11:36 GMT` |
| 스택 | **정적 단일 HTML** (`index.html`, 648줄) — 백엔드·API 엔드포인트 **없음**. 서버 쪽 코드는 저장소에 없음 |
| 진단 동작 방식 | 브라우저에서 `fetch("https://r.jina.ai/" + URL, {headers:{"x-respond-with":"html","x-no-cache":"true"}})`, 25초 타임아웃 → `DOMParser` → `analyze()` 20개 항목(가중치 합 105) → 점수/등급/약한 곳 3개 → canvas 결과 카드. 전부 클라이언트 JS |
| 저장소 안 다른 파일 | `og.png`, 크몽용 이미지 6장, 샘플 리포트(`r-*.json`, `report-*.pdf` 3건), `make_kmong_images.py` — 정적 파일뿐 |
| 수익 링크 | `PAID_URL = https://kmong.com/gig/903318` (정밀 리포트 9,000원). `FIX_URL=""` 슬롯은 승인 대기 상품용으로 숨김 상태 |
| 한계(기존) | GitHub Pages 는 정적만 서빙 → **같은 호스트에 `/mcp` 같은 동적 엔드포인트를 둘 수 없음**. 네이버 블로그 차단 안내, SSRF 가드 없음(브라우저가 r.jina.ai 에 위임), 레이트리밋 없음 |

**그래서 MCP 서버는 별도 런타임이 필요합니다.** 가장 짧은 길은 기존 `blogcheck.easymoney.kr`(GitHub Pages)는 그대로 두고, **별도 서브도메인 `mcp.easymoney.kr`** (또는 Vercel 기본 주소)에 이 서버를 띄우는 것입니다.

---

## 1. 배포안 A (권장) — Vercel Python 서버리스

이유: 사용자 Vercel 계정이 이미 있고(`meongnyang-saju` 프로젝트 운영 중), 이 코드는 표준 라이브러리만 쓰는 Python 이라 `api/mcp.py`(BaseHTTPRequestHandler) 그대로 올라갑니다. 무료 Hobby 플랜 한도(함수 실행 최대 60초) 안에서 `maxDuration: 30` 으로 설정돼 있습니다.

### A-1. 코드 올리기 (GitHub)

두 가지 길 중 하나:

- **A-1a. 기존 `blogcheck` 저장소의 `main` 브랜치 재사용(새 저장소 생성 불필요)**
  - GitHub App 에 저장소 생성 권한이 없어 새 저장소는 사용자가 직접 만들어야 하는데, `blogcheck` 저장소는 이미 쓰기 권한이 있습니다.
  - GitHub Pages 는 `gh-pages` 브랜치에서만 서빙하므로, `main` 브랜치에 `work/2026-12-28/blogcheck-mcp/` 의 내용을 루트로 push 해도 **사이트는 영향 없음**.
  - 올릴 파일: `api/mcp.py`, `mcp_server/`(4개 .py), `vercel.json`, `.python-version`, `requirements.txt`, `README.md`, `DEPLOY.md` (테스트는 빼도 됨).
- **A-1b. 새 저장소 `blogcheck-mcp` 생성(권장 — 깔끔한 분리)**
  - 사용자가 https://github.com/new 에서 `blogcheck-mcp` (Public) 생성 → 그 뒤 내가 push.

### A-2. Vercel 프로젝트

1. Vercel → **Add New… → Project** → 위 저장소 Import.
2. Framework Preset: **Other**, Root Directory: `./` (A-1b) — A-1a 로 `blogcheck` 저장소를 쓸 경우 Production Branch 를 `main` 으로 지정(기본은 `main` 이 아닐 수 있으니 확인; `gh-pages` 가 기본 브랜치라 Vercel 이 `gh-pages` 를 프로덕션으로 잡지 않게 반드시 `main` 으로 변경).
3. Deploy. `vercel.json` 이 `/mcp` → `/api/mcp` rewrite, `api/mcp.py` 번들(`includeFiles: mcp_server/**`), `maxDuration: 30` 을 자동 적용.
4. **리전**: Project → Settings → Functions → Region → **Seoul (icn1)** 권장(한국 블로그 페치가 빨라짐).
5. 확인:
   ```bash
   curl -s -X POST https://<project>.vercel.app/mcp \
     -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'
   ```
   → `serverInfo.name == "blogcheck-seo"` 가 오면 성공. 이어서 `tools/call` 로 실제 글 1건 진단.
   - 404 가 나면: Vercel 대시보드 → Deployment → Resources/Functions 탭에서 함수 경로가 `/api/mcp` 로 잡혔는지 확인하고 `vercel.json` 의 rewrite destination 을 그 값에 맞춤(파일 기반 Python 함수는 보통 `/api/mcp`).

### A-3. 도메인 `mcp.easymoney.kr` 연결 (선택)

1. Vercel → Project → **Settings → Domains → Add** → `mcp.easymoney.kr`.
2. Vercel 이 안내하는 DNS 레코드 확인(보통 `CNAME` → `cname.vercel-dns.com`).
3. Cafe24 DNS(`easymoney.kr`) → 별칭(CNAME) 관리 → 추가: 별칭 `mcp`, 실제 도메인 `cname.vercel-dns.com`.
   - `*.easymoney.kr → easymoney.kr` 와일드카드가 있지만, 명시한 `mcp` CNAME 이 우선합니다. (기존 `mind`·`blogcheck` 와 같은 방식)
   - Cafe24 로그인은 금고(`cafe24.com` / `gym0929`) + 2단계 SMS(010-****-0025) 1회 필요.
4. Vercel 이 Let's Encrypt 인증서를 자동 발급 → `https://mcp.easymoney.kr/mcp` 200 확인.
5. 엔드포인트 확정: **`https://mcp.easymoney.kr/mcp`**

### A-4. 배포 후 체크리스트

- [ ] `initialize` / `tools/list` / `tools/call`(easymoney 글·티스토리 글·홈 주소) 200 확인
- [ ] SSRF 1건(`{"url":"http://127.0.0.1/"}` → isError) 확인
- [ ] Claude.ai 커스텀 커넥터로 붙여 `check_blog_seo` 호출 성공 확인
- [ ] 선택: `blogcheck.easymoney.kr` FAQ/푸터에 "Claude·Cursor 에서 MCP로 진단: `https://mcp.easymoney.kr/mcp`" 문구 추가 (별도 커밋)
- [ ] 선택: MCP 디렉터리 등록(Smithery·Glama 등)으로 노출 확대

---

## 2. 배포안 B — Cloudflare Workers (대안)

- 장점: 무료 10만 요청/일, cold start 없음.
- 걸림돌: ① 사용자 Cloudflare 계정이 아직 없음(무료 가입 필요 — 셀러카피 프록시 v1.3.0 도 같은 이유로 배포 전), ② 이 코드는 Python `http.client`/`socket` 핀 연결을 쓰므로 Workers(JS) 에선 **fetcher 만 `fetch()` API 로 바꾸는 포팅**이 필요(코어·감사 엔진·툴 스펙은 그대로). Workers Python 은 베타이고 raw socket 이 없어 그대로는 안 돌아갑니다.
- 지금 단계에선 권장하지 않음. 트래픽이 커지거나 Vercel 한도를 넘으면 그때 포팅을 검토.

## 3. 배포안 C — 집 PC + 터널 (비권장)

`python3 server.py` 를 PC 에서 돌리고 Cloudflare Tunnel 등으로 노출. PC 가 꺼지면 끊깁니다. MVP 데모용으로만.

---

## 4. 사용자 결정이 필요한 것 (배포 전)

1. **호스팅**: Vercel Python 서버리스(권장, 기존 계정 사용) vs Cloudflare Workers(신규 가입 + JS 포팅) — Vercel 로 진행할지.
2. **저장소**: 기존 `blogcheck` 저장소 `main` 브랜치 재사용 vs 새 저장소 `blogcheck-mcp` 생성.
3. **도메인**: `mcp.easymoney.kr` (Cafe24 CNAME 추가·SMS 인증 1회 필요) vs Vercel 기본 주소 `…vercel.app/mcp` 만 쓰기.
4. **접근 정책**: 공개(무인증, 기본값 — 누구나 무료 사용 = 유입 목적) vs `MCP_ACCESS_TOKEN` 토큰 발급(알려진 사용자만).
