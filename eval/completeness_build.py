"""axis.build CLI를 그대로 부르되, 발견 기록(문서 로드 수 대비 새 상태/새 URL)을 따로 파일에 남기는 감싸개.
docs/map-completeness.md §2(포화 곡선). 빌더 동작은 안 바뀐다: Explorer.arrive/candidates를 감싸서 숫자만 읽는다(실험용 monkeypatch).
eval/graphacc_build.py처럼 --min-vary(URL 템플릿 형제 하한)도 바꿀 수 있다.

    python -m eval.completeness_build --trace /tmp/t.json [--min-vary 3] -- --url http://127.0.0.1:8000/ --site x --out /tmp/maps ...

trace JSON: {"events": [{doc, goto, clicks, states, inplace, tmpl, depth, seen_urls}], "urls_first_seen": [[doc, path_query], ...]}
  doc = 그 시점 browser.doc_requests(빌더가 세는 문서 요청: goto + 클릭 이동 + iframe + 리다이렉트 hop),
  상태 이벤트는 새 상태가 생길 때마다, seen_urls = 지금까지 후보 요소에서 본 같은 출처 href 수(방문 안 한 것 포함).
  상태 키의 url_template은 그 시점 템플릿이다(writer가 끝에 전체 URL로 다시 계산해서 합칠 수 있음).
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_ROOT = Path(os.environ.get("AXIS_CODE_ROOT") or ROOT)
sys.path.insert(0, str(CODE_ROOT))

TRACE: dict = {"events": [], "urls_first_seen": []}


def _event(ex, kind: str, node=None) -> dict:
    return {"kind": kind, "doc": ex.br.doc_requests, "goto": ex.br.page_loads, "clicks": ex.c["clicks"],
            "states": len(ex.nodes), "inplace": sum(1 for n in ex.nodes.values() if n.via is not None),
            "tmpl": node.key[0] if node else None, "depth": node.depth if node else None,
            "seen_urls": len(getattr(ex, "_cmp_seen", ()))}


def instrument() -> None:
    from axis.build import explore
    from axis.build.templates import origin_of, path_query

    orig_arrive, orig_cands = explore.Explorer.arrive, explore.Explorer.candidates

    async def arrive(self, snap, parent, via, entry=False, coll=False, step=False):
        n0 = len(self.nodes)
        key = await orig_arrive(self, snap, parent, via, entry=entry, coll=coll, step=step)
        if key is not None and len(self.nodes) > n0:
            TRACE["events"].append(_event(self, "state", self.nodes[key]))
        return key

    def candidates(self, node):
        seen = self.__dict__.setdefault("_cmp_seen", set())
        for e in node.cands_snap.elements:
            h = e.get("href")
            if h and h.startswith(("http://", "https://")) and origin_of(h) == self.origin:
                pq = path_query(h)
                if pq not in seen:
                    seen.add(pq)
                    TRACE["urls_first_seen"].append([self.br.doc_requests, pq])
        return orig_cands(self, node)

    async def run(self, start_url):
        try:
            await orig_run(self, start_url)
        finally:
            TRACE["events"].append(_event(self, "end"))

    orig_run = explore.Explorer.run
    explore.Explorer.arrive, explore.Explorer.candidates, explore.Explorer.run = arrive, candidates, run


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--trace", required=True, help="발견 기록 JSON 경로")
    ap.add_argument("--min-vary", type=int, default=3, help="URL 템플릿 형제 하한(기본 3 = 빌더 그대로)")
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    from axis.build import cli, templates
    from axis.crawl.urls import url_templates
    templates.url_templates = functools.partial(url_templates, min_vary=a.min_vary)
    instrument()
    rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
    rc = cli.main(rest)
    p = Path(a.trace)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"min_vary": a.min_vary, "argv": rest, **TRACE}, ensure_ascii=False) + "\n", encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())
