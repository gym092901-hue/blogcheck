"""아주 작은 DOM — html.parser 기반 (외부 패키지 없음).

work/blogcheck/index.html 의 브라우저 DOM 사용법(querySelector/querySelectorAll,
textContent, cloneNode 후 일부 태그 제거)을 그대로 흉내 내는 데 필요한 만큼만 구현한다.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
})

# textContent 를 읽기 전에 cloneNode 에서 지우는 태그들 (index.html analyze() 와 동일)
CLONE_SKIP_TAGS = frozenset({"script", "style", "noscript", "header", "footer", "nav", "aside", "form"})

_WS = re.compile(r"\s+")


class Node:
    """tag == '#document' / '#text' 는 의사 노드. children 안의 str 은 텍스트 노드."""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs if attrs is not None else {}
        self.children = []
        self.parent = parent

    # ---- 속성 ----
    def attr(self, name, default=""):
        return self.attrs.get(name, default)

    def has_attr(self, name):
        return name in self.attrs

    def classes(self):
        return self.attrs.get("class", "").split()

    def closest(self, tags):
        n = self
        while isinstance(n, Node) and n.tag != "#document":
            if n.tag in tags:
                return n
            n = n.parent
        return None

    # ---- 순회 ----
    def iter(self):
        """문서 순서(preorder)로 자손 원소만 내보낸다."""
        stack = list(reversed(self.children))
        while stack:
            n = stack.pop()
            if isinstance(n, str):
                continue
            if n.tag and not n.tag.startswith("#"):
                yield n
            if n.children:
                stack.extend(reversed(n.children))

    def text_content(self, skip_tags=()):
        """textContent — skip_tags 서브트리는 빼고 이어 붙인다."""
        out = []
        stack = [self]
        while stack:
            n = stack.pop()
            if isinstance(n, str):
                out.append(n)
                continue
            if n is not self:
                if n.tag in ("script", "style", "noscript", "template"):
                    continue
                if skip_tags and n.tag in skip_tags:
                    continue
            if n.children:
                stack.extend(reversed(n.children))
        return "".join(out)

    def norm_text(self):
        return _WS.sub(" ", self.text_content()).strip()


class _TreeBuilder(HTMLParser):
    MAX_DEPTH = 600

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        clean = {}
        for k, v in attrs:
            if k:
                clean[k.lower()] = v if v is not None else ""
        node = Node(tag, clean, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS and len(self.stack) < self.MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        clean = {}
        for k, v in attrs:
            if k:
                clean[k.lower()] = v if v is not None else ""
        node = Node(tag, clean, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not data:
            return
        parent = self.stack[-1]
        if parent.children and isinstance(parent.children[-1], str):
            parent.children[-1] += data
        else:
            parent.children.append(data)

    def handle_comment(self, data):
        pass

    def error(self, message):  # pragma: no cover - html.parser 호환용
        pass


def parse_html(html):
    """HTML 문자열 → 루트 Node."""
    b = _TreeBuilder()
    try:
        b.feed(html or "")
        b.close()
    except Exception:
        # 깨진 마크업은 파싱된 데까지 쓴다 (브라우저와 같은 관대한 동작)
        pass
    return b.root


def norm_ws(text):
    return _WS.sub(" ", text or "").strip()
