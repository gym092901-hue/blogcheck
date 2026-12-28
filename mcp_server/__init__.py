"""blogcheck 무료 SEO 진단 — MCP 서버 (읽기 전용 3툴).

표준 라이브러리만 사용한다. 로컬(server.py)과 Vercel Python 서버리스(api/mcp.py)에서
같은 mcp_server.server_core.handle_http()를 공유한다.
"""

__version__ = "1.0.0"
SERVER_NAME = "blogcheck-seo"
SERVER_TITLE = "blogcheck — 블로그 SEO 무료 진단"
WEBSITE = "https://blogcheck.easymoney.kr/"
PAID_URL = "https://kmong.com/gig/903318"
PAID_PRICE_KRW = 9000
