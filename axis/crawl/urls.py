"""URL 처리 — 크롤·정규화·적재가 모두 이 규칙 하나를 쓴다.

normalize(url)  : 크롤 키. fragment·추적 파라미터 제거, 쿼리 정렬, 끝 슬래시 제거.
page_key(url)   : 페이지 키. normalize와 같되 SPA 해시 라우트(#/…, #!/…)는 유지.
url_templates() : 사이트 전체 URL에서 값만 바뀌는 경로 위치를 * 로 (/products/*).
"""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|yclid|mc_cid|mc_eid|_ga|ref|ref_src)$", re.I)
SKIP_EXT = re.compile(
    r"\.(pdf|zip|rar|7z|gz|tar|exe|dmg|pkg|apk|jpg|jpeg|png|gif|webp|svg|ico|bmp|mp4|mov|avi|"
    r"webm|mp3|wav|ogg|woff2?|ttf|eot|css|js|json|xml|rss|atom|txt|csv|xlsx?|docx?|pptx?|hwp)$",
    re.I,
)
SKIP_PATH = re.compile(r"(log-?out|sign-?out|logoff)", re.I)   # 세션을 끊는 링크
_ID_SEG = re.compile(r"^(?:\d+|[0-9a-f]{8,}|[0-9a-f-]{32,36}|[A-Za-z0-9_\-]{20,})$", re.I)


def _norm(url: str, keep_spa_hash: bool) -> str | None:
    try:
        p = urlparse(url)
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.hostname:
        return None
    host = p.hostname.lower()
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not TRACKING_PARAMS.match(k)))
    frag = p.fragment if keep_spa_hash and p.fragment.startswith(("/", "!/")) else ""
    return urlunparse((p.scheme.lower(), host + port, path, "", query, frag))


def normalize(url: str) -> str | None:
    """크롤 키 (같은 페이지를 한 번만 방문). 크롤 대상이 아니면 None."""
    return _norm(url, keep_spa_hash=False)


def page_key(url: str) -> str | None:
    """페이지 식별 키. SPA 해시 라우트는 다른 화면이므로 유지."""
    return _norm(url, keep_spa_hash=True)


def site_key(host: str) -> str:
    return (host or "").lower().removeprefix("www.")


def site_of(url: str) -> str:
    return site_key(urlparse(url).hostname or "")


def same_site(a: str, b: str) -> bool:
    return bool(site_of(a)) and site_of(a) == site_of(b)


def crawlable(url: str) -> bool:
    path = urlparse(url).path
    return not SKIP_EXT.search(path) and not SKIP_PATH.search(path)


class Scope:
    """크롤 범위: 시작 URL과 같은 사이트 (옵션으로 하위 도메인 포함)."""

    def __init__(self, start_url: str, include_subdomains: bool = False):
        self.base = site_of(start_url)
        self.sub = include_subdomains

    def __call__(self, url: str) -> bool:
        h = site_of(url)
        return h == self.base or (self.sub and h.endswith("." + self.base))


def is_id_seg(s: str) -> bool:
    """ID처럼 생긴 경로 칸(숫자·해시·긴 토큰, 숫자 3자리 이상 포함): url_templates가 형제 수와 상관없이 항상 *로 둔다."""
    return bool(_ID_SEG.match(s) or re.search(r"\d{3,}", s))


def url_templates(urls: list[str], min_vary: int = 3) -> dict[str, str]:
    """값만 바뀌는 경로 위치를 *로 바꾼 템플릿.
    /products/grey-jacket, /products/noir-jacket, /products/striped-top → /products/*
    (같은 자리의 형제 값이 min_vary개 이상일 때. 2개는 우연일 수 있어 3개부터)
    ID처럼 생긴 세그먼트(숫자·해시)는 항상 *. 쿼리는 키만 남긴다."""
    parsed = {}
    for u in urls:
        p = urlparse(u)
        segs = [s for s in p.path.split("/") if s]
        keys = sorted({k for k, _ in parse_qsl(p.query, keep_blank_values=True)})
        parsed[u] = (p.netloc.lower(), segs, keys)

    variable: dict[str, set[int]] = defaultdict(set)
    for u, (_, segs, _) in parsed.items():
        for i, s in enumerate(segs):
            if is_id_seg(s):
                variable[u].add(i)
    changed = True
    while changed:                       # 한 위치를 *로 바꾸면 다른 위치의 묶음이 새로 생길 수 있어 반복
        changed = False
        groups = defaultdict(set)
        members = defaultdict(list)
        for u, (host, segs, _) in parsed.items():
            masked = ["*" if j in variable[u] else s for j, s in enumerate(segs)]
            for i in range(len(segs)):
                if i in variable[u]:
                    continue
                k = (host, len(segs), i, tuple(masked[:i] + masked[i + 1:]))
                groups[k].add(segs[i])
                members[k].append(u)
        for k, vals in groups.items():
            # 나머지가 전부 *이거나 비어 있으면(최상위 /search, /cart …) 묶지 않는다
            if len(vals) >= min_vary and any(s != "*" for s in k[3]):
                for u in members[k]:
                    if k[2] not in variable[u]:
                        variable[u].add(k[2])
                        changed = True

    out = {}
    for u, (host, segs, keys) in parsed.items():
        path = "/" + "/".join("*" if i in variable[u] else s for i, s in enumerate(segs))
        out[u] = host + path.rstrip("/") + ("?" + "&".join(keys) if keys else "")
    return out


def url_matches(key: str, template: str) -> bool:
    """URL 키가 URL 템플릿(host/path/*…?keys)에 맞는가."""
    if not key or not template:
        return False
    u = urlparse(key)
    keys = sorted({k for k, _ in parse_qsl(u.query, keep_blank_values=True)})
    t_path, _, t_q = template.partition("?")
    t_host, _, t_rest = t_path.partition("/")
    segs = [x for x in u.path.split("/") if x]
    tsegs = [x for x in t_rest.split("/") if x]
    return (u.netloc.lower() == t_host and len(segs) == len(tsegs)
            and all(t == "*" or t == s for s, t in zip(segs, tsegs))
            and "&".join(keys) == t_q)
