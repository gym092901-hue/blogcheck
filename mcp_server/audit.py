"""blogcheck 진단 엔진 — work/blogcheck/index.html (gh-pages v1.5+, 20개 항목) 이식.

무료 웹 도구와 같은 가중치·같은 규칙으로 20개 항목을 채점한다.
추가로 MCP 툴 3개가 쓰는 세부 점검(메타·제목·구조, 스키마·표·링크)을 만든다.
"""
from __future__ import annotations

import json
import math
import re
from urllib.parse import urljoin, urlsplit

from .dom import CLONE_SKIP_TAGS, Node, norm_ws, parse_html

WEBSITE = "https://blogcheck.easymoney.kr/"
PAID_URL = "https://kmong.com/gig/903318"
PAID_PRICE_KRW = 9000

# audit_post_meta 권장 기준 (easymoney.kr 작성 규칙: 제목 38자·메타 설명 155자)
TITLE_RECOMMENDED_MAX = 38
DESC_RECOMMENDED_MAX = 155

CONTENT_SELECTORS = [
    ".tt_article_useless_p_margin",
    ".entry-content",
    ".post-content",
    "#article-view",
    ".article-view",
    ".post_body",
    "article",
    "main",
]

STOP_WORDS = set(
    "있습니다 합니다 입니다 습니다 하는 있는 없는 되는 한다 된다 같은 이런 그런 저런 그리고 하지만 그러나 "
    "또한 그래서 때문 때문에 위해 위한 통해 대한 대해 경우 것으로 것을 것이 수가 수도 에서 에게 으로 라고 "
    "라는 이라 하며 하여 하지 보다 만큼 부터 까지 에는 에도 하고 하면 해서 그것 이것 저것 여기 거기 우리 "
    "저는 제가 너무 정말 아주 매우 조금 많이 다시 이미 아직 모두 각각 서로 바로 특히 만약 따라 의하 위하 통하 "
    "합니 니다 었다 았다 겠다 것입 있으 없으 그녀 그는 그들 저희 당시 년 월 일 때 더 잘 안 못 등 및 몇 그 이 "
    "저 것 수 분 개 명 곳 번 위 뒤 앞 중 후 전 내 외 간 적 듯 채 뿐 만큼".split()
)
PARTICLES = [
    "으로서", "으로써", "에서는", "에게는", "으로", "에서", "부터", "까지", "보다", "처럼",
    "라고", "라는", "만큼", "을", "를", "이", "가", "은", "는", "의", "에", "와", "과", "로", "도", "만",
]

_WORD_SPLIT = re.compile(r"[\s,.!?()\[\]·\"'‘’“”]+")
_TITLE_SPLIT = re.compile(r"[\s:|·,\-–—()\[\]]+")
_JAMO_ONLY = re.compile(r"[\u3131-\u318e]+")
_DIGIT = re.compile(r"[0-9]")
_META_CHARSET = re.compile(r"<meta[^>]+charset=[\"']?([\w-]+)", re.I)

FIX_TEXT = {
    "https": "http 주소를 https로 바꾸고 인증서를 적용하세요.",
    "viewport": "모바일 화면 설정이 없어 휴대폰에서 글자가 작게 보입니다.",
    "title-len": "제목을 10~60자로 줄이거나 늘려 검색 결과에서 잘리지 않게 하세요.",
    "desc": "검색 결과에 보일 50~160자 설명을 직접 써 넣으세요.",
    "h1": "글의 대표 제목(h1)을 한 개만 두세요.",
    "canonical": "대표 주소(canonical)를 지정해 중복 주소를 정리하세요.",
    "og": "공유될 때 보일 제목과 이미지(og)를 지정하세요.",
    "indexable": "noindex 설정이 걸려 있으면 검색에 노출되지 않습니다.",
    "lang": "html lang 속성을 ko로 지정하세요.",
    "body": "본문이 2,000자를 넘도록 내용을 보강하세요.",
    "headings": "소제목(h2)을 3개 이상 넣어 구조를 잡으세요.",
    "images": "이미지를 3장 이상 넣어 체류 시간을 늘리세요.",
    "alt": "이미지마다 설명(alt)을 넣어 이미지 검색 유입을 만드세요.",
    "internal": "관련 글을 5개 이상 내부 링크로 연결하세요.",
    "updated": "글에 작성·수정 날짜를 표시하세요.",
    "match": "본문에서 반복되는 핵심어를 제목과 설명에 넣으세요.",
    "desc-kw": "메타 설명에 핵심 키워드를 한 번 넣으세요.",
    "density": "핵심어를 0.5~3% 범위로 반복하세요(과하면 역효과).",
    "title-kw": "제목 앞부분에 핵심 키워드를 배치하세요.",
    "alt-kw": "이미지 설명에 핵심어를 넣으세요.",
}


def js_round(x):
    """JavaScript Math.round — 0.5는 올림(은행가 반올림 아님)."""
    return int(math.floor(x + 0.5))


def promo_line():
    return (
        "이 진단은 blogcheck.easymoney.kr 무료 진단기(20개 항목 실측)로 만들었습니다 — "
        "웹 리포트: https://blogcheck.easymoney.kr/ · 정밀 진단(9,000원): https://kmong.com/gig/903318"
    )


def promo_obj():
    return {
        "web_report": WEBSITE,
        "paid_report": PAID_URL,
        "paid_price_krw": PAID_PRICE_KRW,
        "note": "무료 웹 진단과 같은 20개 항목 엔진입니다. 더 깊은 정밀 리포트는 크몽 #903318(9,000원).",
    }


def _matches_selector(node, sel):
    if sel.startswith("#"):
        return node.attrs.get("id") == sel[1:]
    if sel.startswith("."):
        return sel[1:] in node.attrs.get("class", "").split()
    return node.tag == sel


def _find_content_root(root):
    for sel in CONTENT_SELECTORS:
        for n in root.iter():
            if _matches_selector(n, sel):
                return n
    for n in root.iter():
        if n.tag == "body":
            return n
    return root


def _first(root, tag):
    for n in root.iter():
        if n.tag == tag:
            return n
    return None


def _meta_map(root):
    """meta[name|property] → content (첫 값 우선, 키는 소문자)."""
    meta = {}
    for n in root.iter():
        if n.tag != "meta":
            continue
        key = (n.attrs.get("name") or n.attrs.get("property") or "").strip().lower()
        if key and key not in meta:
            meta[key] = n.attrs.get("content", "")
    return meta


def _canonical_href(root):
    for n in root.iter():
        if n.tag == "link":
            rel = (n.attrs.get("rel") or "").lower().split()
            if "canonical" in rel:
                return n.attrs.get("href", "")
    return None


def _jsonld_scripts(root):
    out = []
    for n in root.iter():
        if n.tag == "script":
            typ = (n.attrs.get("type") or "").split(";")[0].strip().lower()
            if typ == "application/ld+json":
                out.append(n.text_content())
    return out


def extract(html, url):
    """HTML 한 장에서 엔진·툴이 쓰는 값들을 모두 뽑는다."""
    root = parse_html(html or "")
    sp = urlsplit(url)
    host = (sp.hostname or "").lower()
    origin = f"{sp.scheme}://{sp.netloc}"

    title_el = _first(root, "title")
    title = norm_ws(title_el.text_content()) if title_el else ""
    meta = _meta_map(root)
    desc = (meta.get("description") or "").strip()

    canonical = _canonical_href(root)
    html_el = _first(root, "html")
    lang = (html_el.attrs.get("lang", "") if html_el else "").strip()

    h1s = [n.norm_text() for n in root.iter() if n.tag == "h1"]
    content_root = _find_content_root(root)
    headings = [(int(n.tag[1]), n.norm_text()) for n in content_root.iter()
                if n.tag in ("h2", "h3")]
    all_headings = [(int(n.tag[1]), n.norm_text()) for n in content_root.iter()
                    if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6")]

    imgs = []
    for n in content_root.iter():
        if n.tag == "img":
            imgs.append({"src": n.attrs.get("src", ""), "alt": (n.attrs.get("alt") or "").strip()})
    all_img_count = sum(1 for n in root.iter() if n.tag == "img")

    links = []
    for n in content_root.iter():
        if n.tag == "a" and n.has_attr("href"):
            href = n.attrs.get("href", "")
            abs_url = urljoin(origin, href)
            try:
                lh = (urlsplit(abs_url).hostname or "").lower()
            except ValueError:
                lh = ""
            links.append({"href": href, "abs": abs_url, "internal": lh == host and bool(host),
                          "rel": (n.attrs.get("rel") or "").lower()})

    body_text = norm_ws(content_root.text_content(skip_tags=CLONE_SKIP_TAGS))

    dated = bool(meta.get("article:published_time") or meta.get("article:modified_time")) or any(
        n.tag == "time" and n.has_attr("datetime") for n in root.iter()
    )

    # 표
    tables = 0
    table_rows = 0
    for n in content_root.iter():
        if n.tag == "table":
            tables += 1
            table_rows += sum(1 for t in n.iter() if t.tag == "tr")

    return {
        "url": url,
        "host": host,
        "origin": origin,
        "scheme": sp.scheme,
        "title": title,
        "desc": desc,
        "meta": meta,
        "canonical": canonical,
        "lang": lang,
        "h1s": h1s,
        "headings": headings,
        "all_headings": all_headings,
        "imgs": imgs,
        "all_img_count": all_img_count,
        "links": links,
        "body_text": body_text,
        "body_len": len(body_text),
        "dated": dated,
        "jsonld": _jsonld_scripts(root),
        "tables": tables,
        "table_rows": table_rows,
        "root": root,
    }


def _stem(w):
    for p in PARTICLES:
        if len(w) > len(p) + 1 and w.endswith(p):
            return w[: -len(p)]
    return w


def _keyword_stats(E):
    body_text = E["body_text"]
    title = E["title"]
    desc = E["desc"]
    words = [w for w in _WORD_SPLIT.split(body_text) if len(w) >= 2]
    freq = {}
    for w in words:
        if w in STOP_WORDS:
            continue
        if _DIGIT.search(w):
            continue
        if _JAMO_ONLY.fullmatch(w):
            continue
        freq[w] = freq.get(w, 0) + 1
    top = sorted(freq, key=lambda w: -freq[w])[:12]  # 안정 정렬(JS와 같은 삽입 순서)
    top_stem = [_stem(w) for w in top]

    title_tokens = [w for w in _TITLE_SPLIT.split(title)
                    if len(w) >= 2 and w not in STOP_WORDS and not _DIGIT.search(w)]
    primary = ""
    for w in title_tokens[:6]:
        if not primary or len(w) > len(primary):
            primary = w
    if not primary:
        primary = top[0] if top else ""
    primary_stem = _stem(primary)
    title_desc = title + " " + desc
    matched = [w for w, s in zip(top, top_stem) if s and s in title_desc]
    density = (freq.get(primary, 0) * len(primary) / E["body_len"]) if (E["body_len"] and primary) else 0.0
    title_pos = title.find(primary_stem) if primary_stem else -1
    return {
        "top": top,
        "top_stem": top_stem,
        "primary": primary,
        "primary_stem": primary_stem,
        "matched": matched,
        "density": density,
        "title_pos": title_pos,
    }


def analyze(E):
    """index.html analyze() 와 같은 20개 항목·가중치로 채점."""
    items = []

    def add(area, key, label, weight, ok, detail=""):
        items.append({"area": area, "key": key, "label": label, "weight": weight,
                      "ok": bool(ok), "detail": detail or ""})

    title = E["title"]
    desc = E["desc"]
    meta = E["meta"]
    h1s = E["h1s"]
    imgs = E["imgs"]
    links = E["links"]
    headings = E["headings"]
    body_len = E["body_len"]

    # ---- 기술 (37점) ----
    add("tech", "https", "HTTPS 접속", 6, E["scheme"] == "https",
        "보안 연결 정상" if E["scheme"] == "https" else "http 주소입니다")
    add("tech", "viewport", "모바일 화면 설정", 3, "viewport" in meta,
        "viewport 메타 있음" if "viewport" in meta else "viewport 메타 없음")
    add("tech", "title-len", "제목 길이(10~60자)", 6, 10 <= len(title) <= 60, f"{len(title)}자")
    if not desc:
        desc_detail = "없음"
    elif len(desc) <= 160:
        desc_detail = f"{len(desc)}자"
    else:
        desc_detail = f"{len(desc)}자(검색결과엔 앞 160자만 노출)"
    add("tech", "desc", "메타 설명(50~160자)", 6, 50 <= len(desc) <= 160, desc_detail)
    add("tech", "h1", "대표 제목(h1) 1개", 4, len(h1s) == 1, f"{len(h1s)}개")
    add("tech", "canonical", "표준 주소(canonical)", 3, E["canonical"] is not None,
        "설정됨" if E["canonical"] is not None else "없음")
    og_ok = bool(meta.get("og:title") and meta.get("og:image"))
    add("tech", "og", "공유 미리보기(OG)", 3, og_ok,
        "제목·이미지 있음" if og_ok else "일부 없음")
    robots = meta.get("robots", "")
    add("tech", "indexable", "검색 색인 허용", 4, "noindex" not in robots.lower(),
        robots if robots else "지정 없음")
    add("tech", "lang", "언어 설정(lang)", 2, bool(E["lang"]), E["lang"] or "없음")

    # ---- 콘텐츠 (40점) ----
    add("content", "body", "본문 분량(2,000자 이상)", 10, body_len >= 2000, f"{body_len:,}자")
    add("content", "headings", "소제목 구조(3개 이상)", 7, len(headings) >= 3, f"{len(headings)}개")
    add("content", "images", "이미지 3장 이상", 5, len(imgs) >= 3, f"{len(imgs)}장")
    with_alt = sum(1 for i in imgs if len(i["alt"]) > 1)
    alt_rate = (with_alt / len(imgs)) if imgs else 0.0
    add("content", "alt", "이미지 설명(alt) 채움", 8, bool(imgs) and alt_rate >= 0.8,
        f"{js_round(alt_rate * 100)}% 채움" if imgs else "이미지 없음")
    internal = sum(1 for l in links if l["internal"])
    add("content", "internal", "내부 링크 5개 이상", 6, internal >= 5, f"{internal}개")
    add("content", "updated", "최근 업데이트 표시", 4, E["dated"],
        "날짜 표시 있음" if E["dated"] else "없음")

    # ---- 키워드 (28점) ----
    K = _keyword_stats(E)
    primary = K["primary"]
    primary_stem = K["primary_stem"]
    matched = K["matched"]
    add("keyword", "match", "제목·설명과 본문 핵심어 일치", 9, len(matched) >= 1,
        ", ".join(matched[:3]) if matched else "불일치")
    has_desc_kw = bool(desc) and any(s and s in desc for s in K["top_stem"])
    add("keyword", "desc-kw", "설명에 핵심어 포함", 5, has_desc_kw, "포함" if has_desc_kw else "없음")
    density = K["density"]
    add("keyword", "density", "핵심어 반복 적정(0.5~3%)", 6, 0.005 <= density <= 0.03,
        f"「{primary}」 {(math.floor(density * 1000) / 10):.1f}%")
    tpos = K["title_pos"]
    add("keyword", "title-kw", "제목 앞부분에 핵심어", 5, bool(primary) and 0 <= tpos <= 12,
        f"「{primary}」 {tpos + 1}번째 글자부터" if tpos >= 0 else "—")
    alt_kw = bool(primary_stem) and any(primary_stem in i["alt"] for i in imgs)
    add("keyword", "alt-kw", "이미지 설명에 핵심어", 3, alt_kw, f"「{primary}」 기준")

    mx = sum(i["weight"] for i in items)
    got = sum(i["weight"] for i in items if i["ok"])
    score = js_round(got / mx * 100) if mx else 0
    if score >= 80:
        grade, verdict = "양호", "이미 기본기가 갖춰져 있어요"
    elif score >= 60:
        grade, verdict = "주의", "몇 군데만 고치면 달라져요"
    else:
        grade, verdict = "위험", "지금은 검색에 불리한 상태예요"

    areas = {}
    for area in ("tech", "content", "keyword"):
        a_ok = sum(i["weight"] for i in items if i["area"] == area and i["ok"])
        a_mx = sum(i["weight"] for i in items if i["area"] == area)
        areas[area] = js_round(a_ok / a_mx * 100) if a_mx else 0

    weak = sorted([i for i in items if not i["ok"]], key=lambda i: -i["weight"])[:3]
    top_fixes = [{
        "key": i["key"], "label": i["label"], "weight": i["weight"],
        "detail": i["detail"], "fix": FIX_TEXT.get(i["key"], i["detail"]),
    } for i in weak]

    return {
        "score": score, "grade": grade, "verdict": verdict, "areas": areas,
        "items": items, "passed": sum(1 for i in items if i["ok"]),
        "failed": sum(1 for i in items if not i["ok"]),
        "max_weight": mx, "got_weight": got,
        "top_fixes": top_fixes,
        "keyword": K,
    }


# ---------------------------------------------------------------------------
# 홈(목록) 주소 → 최신 글 찾기 (index.html pickPostLink 이식)
# ---------------------------------------------------------------------------
POST_PATTERNS = [
    re.compile(r"/\d{4,}/?$"),
    re.compile(r"/20\d{2}/\d{2}/"),
    re.compile(r"/(entry|posts?|archives)/", re.I),
    re.compile(r"[?&]p=\d+"),
]
NOT_POST = re.compile(
    r"^/(category|tag|page|about|contact|privacy|search|author|feed|wp-|login|join|policy|notice|guest|admin)\b",
    re.I,
)


def is_list_page(url):
    path = urlsplit(url).path or "/"
    return path in ("", "/") or bool(re.match(r"^/index\.html?$", path, re.I))


def pick_post_link(root, base_url):
    sp = urlsplit(base_url)
    host = (sp.hostname or "").lower()
    base_path = sp.path or "/"
    anchors = [n for n in root.iter() if n.tag == "a" and n.has_attr("href")][:500]
    cands = []
    for a in anchors:
        href = a.attrs.get("href", "")
        try:
            abs_url = urljoin(base_url, href)
            ap = urlsplit(abs_url)
        except ValueError:
            continue
        if (ap.hostname or "").lower() != host:
            continue
        if (ap.path or "/") == base_path and not ap.query:
            continue
        if ap.fragment and (ap.path or "/") == base_path:
            continue
        if NOT_POST.search(ap.path or "/"):
            continue
        cands.append((abs_url, ap, a))

    # 1차: 주소 패턴이 명확한 글
    for abs_url, ap, _a in cands:
        t = (ap.path or "/") + (("?" + ap.query) if ap.query else "")
        if any(p.search(t) for p in POST_PATTERNS):
            return abs_url

    # 2차: 제목 링크 안에 있는 글 / 슬러그 형태
    for abs_url, ap, a in cands:
        in_title = a.closest({"h1", "h2", "h3", "h4", "article"}) is not None
        first = (ap.path or "").lstrip("/").split("/")[0]
        slug_like = len(first) >= 8 and ("-" in first or "%" in first)
        if in_title and (slug_like or (ap.path or "/") != "/"):
            return abs_url
        if slug_like:
            return abs_url
    return None


# ---------------------------------------------------------------------------
# 툴 1: check_blog_seo
# ---------------------------------------------------------------------------
def build_check_blog_seo(E, requested_url, resolved_from_homepage):
    A = analyze(E)
    K = A["keyword"]
    structured = {
        "requested_url": requested_url,
        "audited_url": E["url"],
        "resolved_from_homepage": bool(resolved_from_homepage),
        "score": A["score"],
        "grade": A["grade"],
        "verdict": A["verdict"],
        "areas": A["areas"],
        "passed": A["passed"],
        "failed": A["failed"],
        "max_weight": A["max_weight"],
        "got_weight": A["got_weight"],
        "top_fixes": A["top_fixes"],
        "items": A["items"],
        "metrics": {
            "title": E["title"],
            "title_len": len(E["title"]),
            "desc_len": len(E["desc"]),
            "body_len": E["body_len"],
            "h1": len(E["h1s"]),
            "h2_h3": len(E["headings"]),
            "images": len(E["imgs"]),
            "alt_rate": js_round((sum(1 for i in E["imgs"] if len(i["alt"]) > 1) / len(E["imgs"])) * 100)
            if E["imgs"] else 0,
            "internal_links": sum(1 for l in E["links"] if l["internal"]),
            "primary_keyword": K["primary"],
            "keyword_density_pct": round(K["density"] * 100, 2),
        },
        "promo": promo_obj(),
    }

    area_ko = {"tech": "기술", "content": "콘텐츠", "keyword": "키워드"}
    lines = []
    lines.append(f"[blogcheck 무료 SEO 진단] {A['score']}/100점 · {A['grade']} — {A['verdict']}")
    target = E["url"]
    if resolved_from_homepage:
        target += f" (요청 주소 {requested_url} 는 목록/홈이라 최근 글로 이동해 진단)"
    lines.append(f"대상: {target}")
    lines.append(
        f"영역: 기술 {A['areas']['tech']}% · 콘텐츠 {A['areas']['content']}% · "
        f"키워드 {A['areas']['keyword']}% · 통과 {A['passed']}/20 (가중치 {A['got_weight']}/{A['max_weight']})"
    )
    lines.append("")
    if A["top_fixes"]:
        lines.append(f"가장 시급한 수정 {len(A['top_fixes'])}가지")
        for idx, f in enumerate(A["top_fixes"], 1):
            lines.append(f"{idx}) {f['label']} (+{f['weight']}점, 현재: {f['detail']}) → {f['fix']}")
    else:
        lines.append("가장 시급한 수정: 없음 (20개 항목 모두 통과)")
    lines.append("")
    lines.append("항목별 요약")
    for area in ("tech", "content", "keyword"):
        parts = []
        for it in A["items"]:
            if it["area"] != area:
                continue
            mark = (f"✓ {it['label']}(+{it['weight']})" if it["ok"]
                    else f"✗ {it['label']}(+{it['weight']}) — {it['detail']}")
            parts.append(mark)
        lines.append(f"· {area_ko[area]} {A['areas'][area]}%: " + " / ".join(parts))
    lines.append("")
    lines.append(promo_line())
    return structured, "\n".join(lines)


# ---------------------------------------------------------------------------
# 툴 2: audit_post_meta
# ---------------------------------------------------------------------------
def _heading_outline(E):
    heads = [(lv, t) for lv, t in E.get("all_headings", E["headings"]) if lv >= 2]
    outline = [{"level": lv, "text": (t[:80] if len(t) > 80 else t)} for lv, t in heads[:30]]
    skipped = []
    prev = None
    for lv, t in heads:
        if prev is not None and lv > prev + 1:
            skipped.append({"from": prev, "to": lv, "text": (t[:60] if len(t) > 60 else t)})
        prev = lv
    return outline, skipped


def build_audit_post_meta(E, requested_url, resolved_from_homepage):
    title = E["title"]
    desc = E["desc"]
    meta = E["meta"]
    tl = len(title)
    dl = len(desc)

    def _status(ok_site, ok_rec):
        if ok_rec:
            return "ok"
        return "warn" if ok_site else "fail"

    title_info = {
        "text": title, "length": tl,
        "recommended_max": TITLE_RECOMMENDED_MAX, "site_range": [10, 60],
        "recommended_ok": 10 <= tl <= TITLE_RECOMMENDED_MAX,
        "site_ok": 10 <= tl <= 60,
        "status": _status(10 <= tl <= 60, 10 <= tl <= TITLE_RECOMMENDED_MAX),
    }
    desc_info = {
        "text": desc, "length": dl,
        "recommended_max": DESC_RECOMMENDED_MAX, "site_range": [50, 160],
        "recommended_ok": 50 <= dl <= DESC_RECOMMENDED_MAX,
        "site_ok": 50 <= dl <= 160,
        "status": _status(50 <= dl <= 160, 50 <= dl <= DESC_RECOMMENDED_MAX),
    }

    canonical_href = E["canonical"]
    canonical_abs = urljoin(E["url"], canonical_href) if canonical_href else None

    def _norm_url(u):
        p = urlsplit(u)
        return f"{p.scheme.lower()}://{(p.netloc or '').lower()}{(p.path or '/').rstrip('/')}"

    canon_matches = bool(canonical_abs) and _norm_url(canonical_abs) == _norm_url(E["url"])

    og = {
        "og:title": meta.get("og:title", ""),
        "og:description": meta.get("og:description", ""),
        "og:image": meta.get("og:image", ""),
        "og:url": meta.get("og:url", ""),
        "og:type": meta.get("og:type", ""),
        "twitter:card": meta.get("twitter:card", ""),
    }

    outline, skipped = _heading_outline(E)
    h1s = E["h1s"]
    h2 = sum(1 for lv, _ in E["headings"] if lv == 2)
    h3 = sum(1 for lv, _ in E["headings"] if lv == 3)

    imgs = E["imgs"]
    with_alt = sum(1 for i in imgs if len(i["alt"]) > 1)
    missing = [i for i in imgs if len(i["alt"]) <= 1]
    alt_info = {
        "total": len(imgs), "with_alt": with_alt, "missing_alt": len(missing),
        "alt_rate_pct": js_round(with_alt / len(imgs) * 100) if imgs else 0,
        "missing_samples": [{"src": (i["src"] or "")[:200], "alt": i["alt"]} for i in missing[:5]],
        "total_page_images": E["all_img_count"],
    }

    issues = []
    if title_info["status"] == "fail":
        issues.append({"severity": "high", "key": "title-len",
                       "message": f"제목이 {tl}자 — 검색결과 기준(10~60자)을 벗어났습니다."
                                  if not (10 <= tl <= 60) else ""})
        if tl > 60:
            issues[-1]["message"] = f"제목이 {tl}자로 60자를 넘어 검색결과에서 잘립니다. 38자 안팎으로 줄이세요."
        elif tl < 10:
            issues[-1]["message"] = f"제목이 {tl}자로 너무 짧습니다(10~60자, 권장 38자 이내)."
    elif title_info["status"] == "warn":
        issues.append({"severity": "medium", "key": "title-len",
                       "message": f"제목이 {tl}자 — 사이트 기준(≤60자)은 통과지만 권장 38자를 넘어 검색결과에서 잘릴 수 있습니다."})
    if desc_info["status"] == "fail":
        if dl == 0:
            issues.append({"severity": "high", "key": "desc", "message": "메타 설명이 없습니다. 50~155자로 직접 써 넣으세요."})
        elif dl < 50:
            issues.append({"severity": "high", "key": "desc", "message": f"메타 설명이 {dl}자로 짧습니다(50~155자 권장)."})
        else:
            issues.append({"severity": "high", "key": "desc", "message": f"메타 설명이 {dl}자로 160자를 넘습니다(155자 이내 권장)."})
    elif desc_info["status"] == "warn":
        issues.append({"severity": "low", "key": "desc", "message": f"메타 설명이 {dl}자 — 기준(≤160자)은 통과지만 155자 이내를 권장합니다."})
    if canonical_href is None:
        issues.append({"severity": "medium", "key": "canonical", "message": "canonical 이 없습니다. 대표 주소를 지정하세요."})
    elif not canon_matches:
        issues.append({"severity": "medium", "key": "canonical",
                       "message": f"canonical({canonical_abs})이 현재 주소와 다릅니다."})
    missing_og = [k for k in ("og:title", "og:image", "og:description") if not og[k]]
    if missing_og:
        issues.append({"severity": "medium", "key": "og", "message": f"OG 태그 일부 없음: {', '.join(missing_og)}"})
    if len(h1s) != 1:
        issues.append({"severity": "medium", "key": "h1", "message": f"H1이 {len(h1s)}개 — 대표 제목(H1)은 1개만 두세요."})
    if len(E["headings"]) < 3:
        issues.append({"severity": "medium", "key": "headings",
                       "message": f"본문 소제목(H2/H3)이 {len(E['headings'])}개 — 3개 이상 넣으세요."})
    if skipped:
        issues.append({"severity": "low", "key": "heading-jump",
                       "message": f"제목 단계를 건너뛴 곳이 {len(skipped)}곳 있습니다(예: H{skipped[0]['from']}→H{skipped[0]['to']})."})
    if len(imgs) < 3:
        issues.append({"severity": "medium", "key": "images",
                       "message": f"본문 이미지가 {len(imgs)}장 — 3장 이상을 권장합니다."})
    if missing:
        issues.append({"severity": "high" if alt_info["alt_rate_pct"] < 80 else "low", "key": "alt",
                       "message": f"이미지 alt 누락 {len(missing)}장 (채움 {alt_info['alt_rate_pct']}%). alt 는 2자 이상으로 적으세요."})
    if "noindex" in (meta.get("robots") or "").lower():
        issues.append({"severity": "high", "key": "indexable", "message": "robots 메타에 noindex 가 걸려 검색에 노출되지 않습니다."})
    if not E["lang"]:
        issues.append({"severity": "low", "key": "lang", "message": "html lang 속성이 없습니다(ko 권장)."})
    if E["scheme"] != "https":
        issues.append({"severity": "high", "key": "https", "message": "http 주소입니다. https 로 전환하세요."})
    if "viewport" not in meta:
        issues.append({"severity": "medium", "key": "viewport", "message": "viewport 메타가 없어 모바일 화면이 작게 보입니다."})

    sev_rank = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: sev_rank[i["severity"]])

    structured = {
        "requested_url": requested_url,
        "audited_url": E["url"],
        "resolved_from_homepage": bool(resolved_from_homepage),
        "title": title_info,
        "description": desc_info,
        "canonical": {"present": canonical_href is not None, "href": canonical_abs, "matches_url": canon_matches},
        "og": og,
        "headings": {
            "h1_count": len(h1s), "h1": [t[:80] for t in h1s[:3]],
            "h2_count": h2, "h3_count": h3, "outline": outline,
            "hierarchy_ok": not skipped, "skipped": skipped,
        },
        "images": alt_info,
        "issues": issues,
        "promo": promo_obj(),
    }

    yn = lambda b: "✓" if b else "✗"
    lines = []
    lines.append(f"[포스트 메타·구조 점검] {E['url']}")
    if resolved_from_homepage:
        lines.append(f"(요청 주소 {requested_url} 는 목록/홈 → 최근 글 기준)")
    lines.append(f"제목 {tl}자 — 권장 ≤{TITLE_RECOMMENDED_MAX}자 {yn(title_info['recommended_ok'])} / "
                 f"사이트 기준 10~60자 {yn(title_info['site_ok'])}: \"{title[:120]}\"")
    if dl:
        lines.append(f"메타 설명 {dl}자 — 권장 ≤{DESC_RECOMMENDED_MAX}자 {yn(desc_info['recommended_ok'])} / "
                     f"기준 50~160자 {yn(desc_info['site_ok'])}: \"{desc[:140]}{'…' if dl > 140 else ''}\"")
    else:
        lines.append("메타 설명 없음 ✗ (50~155자로 작성)")
    if canonical_href is None:
        lines.append("캐노니컬(canonical): ✗ 없음")
    elif canon_matches:
        lines.append(f"캐노니컬(canonical): ✓ {canonical_abs}")
    else:
        lines.append(f"캐노니컬(canonical): ⚠ 현재 주소와 다름 — {canonical_abs}")
    lines.append("OG: " + " · ".join(f"{k} {yn(bool(v))}" for k, v in og.items() if k in ("og:title", "og:image", "og:description"))
                 + (f" · og:type {og['og:type']}" if og["og:type"] else "")
                 + (f" · twitter:card {og['twitter:card']}" if og["twitter:card"] else ""))
    lines.append(f"대표 제목 H1: {len(h1s)}개 {yn(len(h1s) == 1)}" + (f" — \"{h1s[0][:80]}\"" if h1s else ""))
    hier = "건너뜀 없음" if not skipped else f"단계 건너뜀 {len(skipped)}곳 (예: H{skipped[0]['from']}→H{skipped[0]['to']})"
    lines.append(f"소제목 계층: H2 {h2}개 · H3 {h3}개 {yn(len(E['headings']) >= 3)} · {hier}")
    for o in outline[:12]:
        indent = "  " * max(0, o["level"] - 2)
        lines.append(f"  {indent}H{o['level']} {o['text']}")
    if len(outline) > 12:
        lines.append(f"  … 외 {len(outline) - 12}개")
    if imgs:
        lines.append(f"이미지 alt: {len(imgs)}장 중 {with_alt}장 채움 ({alt_info['alt_rate_pct']}%) — "
                     f"누락 {len(missing)}장 {yn(not missing) if not missing else '(80% 이상 ✓)' if alt_info['alt_rate_pct'] >= 80 else '⚠'}")
        for m in alt_info["missing_samples"]:
            lines.append(f"  · alt 없음: {m['src']}")
    else:
        lines.append("이미지 alt: 본문 이미지 없음 ✗")
    if issues:
        lines.append(f"점검 필요 {len(issues)}건")
        for idx, it in enumerate(issues, 1):
            lines.append(f"{idx}. [{it['severity']}] {it['message']}")
    else:
        lines.append("점검 필요: 없음 — 제목·설명·OG·캐노니컬·계층·이미지 alt 모두 기준 충족")
    lines.append(promo_line())
    return structured, "\n".join(lines)


# ---------------------------------------------------------------------------
# 툴 3: check_schema_and_links
# ---------------------------------------------------------------------------
def _flatten_jsonld(node):
    """@graph·배열을 펼쳐 객체 목록으로."""
    out = []
    if isinstance(node, list):
        for x in node:
            out.extend(_flatten_jsonld(x))
    elif isinstance(node, dict):
        if "@graph" in node and isinstance(node["@graph"], list):
            graph = node["@graph"]
            rest = {k: v for k, v in node.items() if k != "@graph"}
            if any(k in rest for k in ("@type",)):
                out.append(rest)
            for x in graph:
                out.extend(_flatten_jsonld(x))
        elif "@type" in node:
            out.append(node)
        else:
            # 최상위가 아직 @graph 를 감싼 경우
            for v in node.values():
                if isinstance(v, (dict, list)):
                    out.extend(_flatten_jsonld(v))
    return out


def _types_of(obj):
    t = obj.get("@type")
    if isinstance(t, list):
        return [str(x) for x in t]
    return [str(t)] if t else []


def build_check_schema_and_links(E, requested_url, resolved_from_homepage):
    blocks = E["jsonld"]
    valid_blocks = 0
    parse_errors = []
    types_all = []
    faq_nodes = []
    for idx, raw in enumerate(blocks):
        txt = (raw or "").strip()
        if not txt:
            continue
        try:
            data = json.loads(txt)
        except Exception as e:  # noqa: BLE001
            parse_errors.append(f"블록 {idx + 1}: JSON 파싱 오류 ({str(e)[:80]})")
            continue
        valid_blocks += 1
        for obj in _flatten_jsonld(data):
            ts = _types_of(obj)
            for t in ts:
                if t not in types_all:
                    types_all.append(t)
            if "FAQPage" in ts:
                faq_nodes.append(obj)

    faq_questions = 0
    faq_answered = 0
    faq_issues = []
    for node in faq_nodes:
        me = node.get("mainEntity")
        items = me if isinstance(me, list) else ([me] if isinstance(me, dict) else [])
        if not items:
            faq_issues.append("FAQPage 에 mainEntity(Question 목록)가 없습니다.")
        for q in items:
            if not isinstance(q, dict):
                continue
            if "Question" not in _types_of(q) and "name" not in q:
                continue
            faq_questions += 1
            ans = q.get("acceptedAnswer")
            if isinstance(ans, list):
                ans = ans[0] if ans else None
            text = ""
            if isinstance(ans, dict):
                text = ans.get("text") or ""
            if text.strip():
                faq_answered += 1
            else:
                faq_issues.append(f"질문 \"{str(q.get('name', ''))[:40]}\" 에 acceptedAnswer 가 없습니다.")

    has_faq = bool(faq_nodes)
    has_article = any(t in ("Article", "BlogPosting", "NewsArticle") for t in types_all)

    # 표
    tables = E["tables"]
    table_rows = E["table_rows"]

    # 링크
    links = E["links"]
    internal = sum(1 for l in links if l["internal"])
    external_links = [l for l in links if not l["internal"]]
    dom_count = {}
    for l in external_links:
        h = (urlsplit(l["abs"]).hostname or "").lower()
        if not h or not h.startswith(("http", "")):
            pass
        if not h:
            continue
        dom_count[h] = dom_count.get(h, 0) + 1
    external_domains = [{"domain": d, "count": c}
                        for d, c in sorted(dom_count.items(), key=lambda kv: -kv[1])[:8]]
    nofollow = sum(1 for l in links if "nofollow" in l["rel"] or "sponsored" in l["rel"] or "ugc" in l["rel"])

    findings = []
    if not blocks:
        findings.append("JSON-LD 구조화 데이터가 전혀 없습니다 — Article/BlogPosting(제목·작성자·날짜)과 FAQPage 를 추가하면 검색 노출에 도움이 됩니다.")
    elif not has_faq:
        findings.append("FAQPage JSON-LD 가 없습니다 — 글에 Q&A 문단이 있다면 FAQPage(mainEntity → Question → acceptedAnswer)로 추가해 보세요.")
    if parse_errors:
        findings.extend(parse_errors)
    if faq_nodes and faq_questions and faq_answered < faq_questions:
        findings.append(f"FAQ 질문 {faq_questions}개 중 acceptedAnswer 가 있는 것은 {faq_answered}개입니다.")
    findings.extend(faq_issues[:3])
    if tables == 0:
        findings.append("본문에 표(table)가 없습니다 — 비교·정리 구간에 표 1개를 넣으면 체류와 발췌 인용에 유리합니다.")
    if internal < 5:
        findings.append(f"내부 링크가 {internal}개로 적습니다(5개 이상 권장).")
    if external_links and not any(True for _ in external_links):
        pass

    structured = {
        "requested_url": requested_url,
        "audited_url": E["url"],
        "resolved_from_homepage": bool(resolved_from_homepage),
        "jsonld": {
            "block_count": len(blocks), "valid_blocks": valid_blocks, "parse_errors": parse_errors,
            "types": types_all, "has_article_schema": has_article,
            "has_faq_page": has_faq, "faq_question_count": faq_questions,
            "faq_answered_count": faq_answered, "faq_issues": faq_issues,
        },
        "tables": {"count": tables, "rows": table_rows},
        "links": {
            "total": len(links), "internal": internal, "external": len(external_links),
            "external_domains": external_domains, "nofollow_count": nofollow,
        },
        "findings": findings,
        "promo": promo_obj(),
    }

    lines = []
    lines.append(f"[스키마·표·링크 점검] {E['url']}")
    if resolved_from_homepage:
        lines.append(f"(요청 주소 {requested_url} 는 목록/홈 → 최근 글 기준)")
    if blocks:
        lines.append(f"JSON-LD: {len(blocks)}개 블록 (정상 {valid_blocks} · 오류 {len(parse_errors)}) · 타입: "
                     + (", ".join(types_all) if types_all else "없음"))
    else:
        lines.append("JSON-LD: 0개 (구조화 데이터 없음)")
    if has_faq:
        lines.append(f"FAQPage 스키마: ✓ 있음 — 질문 {faq_questions}개, acceptedAnswer {faq_answered}개")
    else:
        lines.append("FAQPage 스키마: ✗ 없음")
    lines.append(f"Article 계열 스키마(Article/BlogPosting/NewsArticle): {'✓ 있음' if has_article else '✗ 없음'}")
    lines.append(f"표(table): {tables}개 (행 {table_rows})")
    lines.append(f"본문 링크: 전체 {len(links)}개 — 내부 {internal}개 / 외부 {len(external_links)}개 · nofollow {nofollow}개")
    if external_domains:
        lines.append("외부 도메인: " + ", ".join(f"{d['domain']}({d['count']})" for d in external_domains))
    if findings:
        lines.append(f"점검 사항 {len(findings)}건")
        for idx, f in enumerate(findings, 1):
            lines.append(f"{idx}. {f}")
    else:
        lines.append("점검 사항: 없음 — 스키마·표·링크 모두 양호")
    lines.append(promo_line())
    return structured, "\n".join(lines)
