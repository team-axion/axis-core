"""URL → url_template. axis.crawl.urls.url_templates(값만 바뀌는 경로 칸을 *로)를 그대로 쓰고,
스키마 형식(경로만, 쿼리는 `?k=*`)으로 바꾼다: `/orders/*`, `/search?q=*`.

템플릿은 지금까지 본 같은 출처 URL 전체(방문 + 링크로 발견)로 계산한다. 그래서 탐색 중에 바뀔 수 있고
(형제 3개를 보기 전엔 `/products/grey-jacket`), writer가 끝에 전체 URL로 다시 계산해서 상태를 합친다.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlparse

from ..crawl.urls import normalize, url_templates


def origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def path_query(url: str) -> str:
    """sample_urls에 넣는 상대 주소 (정규화된 경로 + 쿼리)."""
    n = normalize(url) or url
    p = urlparse(n)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


class Templater:
    def __init__(self, origin: str):
        self.origin = origin
        self.known: set[str] = set()
        self._cache: dict[str, str] = {}
        self._dirty = True

    def add(self, url: str | None) -> None:
        n = normalize(url) if url else None
        if n and origin_of(n) == self.origin and n not in self.known:
            self.known.add(n)
            self._dirty = True

    def template(self, url: str, add: bool = True) -> str:
        """add=False: 이 URL을 알려진 집합에 남기지 않음(불안정 요소의 href가 다른 템플릿을 흔들지 않게)."""
        n = normalize(url)
        if n is None or origin_of(n) != self.origin:
            return path_query(url)
        if add:
            self.add(n)
        if n in self.known:
            if self._dirty:
                self._cache = url_templates(sorted(self.known))
                self._dirty = False
            host_tmpl = self._cache[n]
        else:
            host_tmpl = url_templates(sorted(self.known | {n}))[n]
        path = "/" + host_tmpl.split("?", 1)[0].split("/", 1)[1] if "/" in host_tmpl.split("?", 1)[0] else "/"
        keys = sorted({k for k, _ in parse_qsl(urlparse(n).query, keep_blank_values=True)})
        return path + ("?" + "&".join(f"{k}=*" for k in keys) if keys else "")
