"""URL → url_template. axis.crawl.urls.url_templates(값만 바뀌는 경로 칸을 *로)를 그대로 쓰고,
스키마 형식(경로만, 쿼리는 `?k=*`)으로 바꾼다: `/orders/*`, `/search?q=*`.

템플릿은 지금까지 본 같은 출처 URL 전체(방문 + 링크로 발견)로 계산한다. 그래서 탐색 중에 바뀔 수 있고
(형제 3개를 보기 전엔 `/products/grey-jacket`), writer가 끝에 전체 URL로 다시 계산해서 상태를 합친다.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlparse

from ..crawl.urls import is_id_seg, normalize, url_templates

WORD_TEMPLATE_MODES = ("merge", "verify", "split", "guard")
SPLIT_MIN_VARY = 10 ** 6         # split: 낱말 칸 형제를 사실상 안 묶음(= eval mv-off의 min_vary 1000과 같은 효과)
# guard(docs/builder-templates.md): 처음에는 split처럼 낱말 칸을 글자 그대로 두고, 같은 merge 템플릿의 인스턴스 둘을 열어 본문 구조가
# 비슷하면(Explorer가 판정) 그 템플릿만 승인해서 merge처럼 * 로 묶는다.


def origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def id_like(seg: str) -> bool:
    """ID/숫자/해시처럼 생긴 경로 칸(url_templates가 형제 수와 상관없이 항상 *로 두는 칸)."""
    return is_id_seg(seg)


def word_wildcard_at(url: str, tmpl: str) -> bool:
    """tmpl의 * 칸 중 이 URL에서 낱말인 칸(ID처럼 안 생김)이 있나 = 형제 일반화로 생긴 *.
    /minwon/apply/move-in ~ /minwon/apply/* → True, /orders/1042 ~ /orders/* → False."""
    segs = [x for x in urlparse(normalize(url) or url).path.split("/") if x]
    tsegs = [x for x in tmpl.split("?", 1)[0].split("/") if x]
    return len(segs) == len(tsegs) and any(t == "*" and not id_like(x) for x, t in zip(segs, tsegs))


def path_query(url: str) -> str:
    """sample_urls에 넣는 상대 주소 (정규화된 경로 + 쿼리)."""
    n = normalize(url) or url
    p = urlparse(n)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def host_path(host_tmpl: str) -> str:
    """url_templates 결과('host/path/*?k') -> 경로 템플릿('/path/*', 쿼리 빼고)."""
    head = host_tmpl.split("?", 1)[0]
    return "/" + head.split("/", 1)[1] if "/" in head else "/"


class Templater:
    def __init__(self, origin: str, min_vary: int | None = None, guard: bool = False):
        """min_vary=None이면 url_templates 기본값(3)을 그대로 쓴다(eval 감싸개의 몽키패치가 먹게 인자를 안 넘김).
        guard=True: 낱말 칸 일반화는 approve()한 merge 경로 템플릿에만(나머지는 split처럼 글자 그대로)."""
        self.origin = origin
        self.min_vary = min_vary
        self.guard = guard
        self.approved: set[str] = set()     # guard: 승인한 merge 경로 템플릿('/products/*')
        self._merged: dict[str, str] = {}   # guard: 알려진 URL 전체의 merge 템플릿(캐시와 같이 갱신)
        self.known: set[str] = set()
        self._cache: dict[str, str] = {}
        self._dirty = True

    def add(self, url: str | None) -> None:
        n = normalize(url) if url else None
        if n and origin_of(n) == self.origin and n not in self.known:
            self.known.add(n)
            self._dirty = True

    def _tmpl(self, urls: list[str]) -> dict[str, str]:
        if self.guard:
            merged, split = url_templates(urls), url_templates(urls, min_vary=SPLIT_MIN_VARY)
            if len(urls) == len(self.known):
                self._merged = merged
            return {u: merged[u] if merged[u] == split[u] or host_path(merged[u]) in self.approved else split[u] for u in urls}
        return url_templates(urls) if self.min_vary is None else url_templates(urls, min_vary=self.min_vary)

    def approve(self, path_tmpl: str) -> None:
        """guard: 이 merge 경로 템플릿의 낱말 칸 일반화를 허용(그 뒤 template()이 * 를 돌려줌)."""
        if path_tmpl not in self.approved:
            self.approved.add(path_tmpl)
            self._dirty = True

    def merge_template(self, url: str) -> str:
        """guard 판정용: 지금 알려진 URL로 merge 모드였다면 이 URL이 받았을 경로 템플릿(쿼리 키는 빼고)."""
        n = normalize(url) or url
        if n in self.known:
            if self._dirty:
                self._cache = self._tmpl(sorted(self.known))
                self._dirty = False
            return host_path(self._merged[n])
        return host_path(url_templates(sorted(self.known | {n}))[n])

    def template(self, url: str, add: bool = True) -> str:
        """add=False: 이 URL을 알려진 집합에 남기지 않음(불안정 요소의 href가 다른 템플릿을 흔들지 않게)."""
        n = normalize(url)
        if n is None or origin_of(n) != self.origin:
            return path_query(url)
        if add:
            self.add(n)
        if n in self.known:
            if self._dirty:
                self._cache = self._tmpl(sorted(self.known))
                self._dirty = False
            host_tmpl = self._cache[n]
        else:
            host_tmpl = self._tmpl(sorted(self.known | {n}))[n]
        path = "/" + host_tmpl.split("?", 1)[0].split("/", 1)[1] if "/" in host_tmpl.split("?", 1)[0] else "/"
        keys = sorted({k for k, _ in parse_qsl(urlparse(n).query, keep_blank_values=True)})
        return path + ("?" + "&".join(f"{k}=*" for k in keys) if keys else "")
