"""절제 실험(--variant head)용 headings 사이드카 만들기. 지도(axis-graph/1)에 headings 칸이 없어서(스키마 구멍) 따로 모은다.

    python -m eval.label.fetch_headings mini-admin     # 로컬 픽스처를 띄워서 읽음
    python -m eval.label.fetch_headings govuk-demo     # www.gov.uk 익명 GET, robots.txt 확인, 요청 사이 1.5초, 고유 URL만

상태마다 sample_urls[0]의 HTML에서 h1-h3 글자를 순서대로 모은다(서버가 그리는 HTML만, JS 실행 없음).
같은 URL에 UI만 다른 상태(메뉴 열림 등)는 같은 headings를 받는다. 출력: eval/label/headings/<site>.json
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

from eval.label.common import HERE, load_gv
from tests.fixtures import mini_admin

UA = "axis-core-research/0.1 (graduation project; anonymous GET of public pages)"


class _H(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.cur = [], None

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3"):
            self.cur = []

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3") and self.cur is not None:
            t = " ".join("".join(self.cur).split())
            if t and t not in self.out:
                self.out.append(t)
            self.cur = None

    def handle_data(self, data):
        if self.cur is not None:
            self.cur.append(data)


def headings_of(html: str) -> list[str]:
    p = _H()
    p.feed(html)
    return p.out[:12]


def dechrome(heads: dict[str, list[str]]) -> dict[str, list[str]]:
    """사이트 절반 이상의 URL에 나오는 headings(쿠키 배너, 메뉴 같은 공통 틀)를 뺀다. 평가가 읽을 때 쓴다."""
    by_url = {tuple(v) for v in heads.values()}
    n = len(by_url)
    cnt: dict[str, int] = {}
    for v in by_url:
        for h in set(v):
            cnt[h] = cnt.get(h, 0) + 1
    common = {h for h, c in cnt.items() if n > 2 and c >= n / 2}
    return {k: [h for h in v if h not in common] for k, v in heads.items()}


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            raise RuntimeError(f"{url}: HTTP {r.status}")
        return r.read().decode("utf-8", "replace")


def main(site: str) -> int:
    gv = load_gv(site)
    base, srv, delay = gv.manifest.base_url.rstrip("/"), None, 0.0
    if site == "mini-admin":
        srv, base = mini_admin.serve()
    else:
        rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
        rp.read()
        delay = 1.5
    urls = sorted({s.sample_urls[0] for s in gv.state_list if s.sample_urls})
    cache, loads = {}, 0
    try:
        for u in urls:
            if srv is None and not rp.can_fetch(UA, base + u):
                print("robots.txt 금지, 건너뜀:", u)
                continue
            if loads and delay:
                time.sleep(delay)
            cache[u] = headings_of(get(base + u))
            loads += 1
    finally:
        if srv:
            srv.shutdown()
    out = {s.state_id: cache.get(s.sample_urls[0], []) for s in gv.state_list if s.sample_urls}
    p = HERE / "headings" / f"{site}.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{site}: 문서 로드 {loads}, 상태 {len(out)} -> {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
