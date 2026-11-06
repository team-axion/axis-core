"""mini_admin의 바뀐 판(파이프라인/drift 테스트용). mini_admin.py 자체는 그대로 두고 응답 HTML만 고친다.

  None         원본과 같음
  "faq"        좋은 변경: 대시보드 Overview 패널에 FAQ 링크 + /faq 페이지 추가 (상태/행동 추가만)
  "drop_orders" 나쁜 변경: 상단 메뉴의 Orders 링크를 빼고 /orders, /orders/* 를 404로 (페이지 삭제, 위험 버튼도 사라짐)
  "rename"     drift: 메뉴 'Orders' → 'All orders'(메뉴 링크를 <span>으로 감싸서 위치 css/xpath 폴백도 안 맞게),
               'Archive' → 'Archive order', 'Delete' → 'Delete order', 'Print' 버튼 삭제
  "shift"      drift: 메뉴 맨 앞에 'Reports' 링크 추가 + 'Orders' → 'All orders' (이름이 안 맞고 위치 css는 다른 링크를 가리킴.
               위젯의 css 폴백 위험을 보이는 판, docs/pipeline.md §12)
  "lookalike"  나쁜 변경: 메뉴 'Orders'가 없어지고 그 자리에 이름만 비슷한 다른 링크 'Order forms'(→ /search). /verify 폴백이
               낮은 유사도로 이 링크를 가리키면 사용자는 엉뚱한 곳을 맴돈다(feat/map-fixes-v2 회귀 테스트)
  "misroute"   나쁜 변경: 메뉴 'Orders' 이름은 그대로인데 /search로 감. 지도대로 누르면 계속 같은 곳(재경로 맴돌기 회귀 테스트)

    python -m tests.fixtures.mini_admin_variants --mutation rename --port 8001 [--widget http://127.0.0.1:8765/widget.js]
"""
from __future__ import annotations

import http.server
import threading
from urllib.parse import urlparse

from tests.fixtures import mini_admin

NAV_ORDERS = '<a href="/orders">Orders</a> '
EDITS = {
    "faq": [('<a href="/search?q=widget">Find widgets</a>', '<a href="/search?q=widget">Find widgets</a> <a href="/faq">FAQ</a>')],
    "drop_orders": [(NAV_ORDERS, "")],
    "rename": [(NAV_ORDERS, '<a href="/orders">All orders</a> '),
               ('<nav aria-label="Main">', '<nav aria-label="Main"><span>'),
               ('<a href="/help">Help</a></nav>', '<a href="/help">Help</a></span></nav>'),
               ('<button id="archive">Archive</button>', '<button id="archive">Archive order</button>'),
               ('<button id="del">Delete</button>', '<button id="del">Delete order</button>'),
               ('<button id="print">Print</button>\n', "")],
    "shift": [(NAV_ORDERS, '<a href="/orders">All orders</a> '),
              ('<nav aria-label="Main">', '<nav aria-label="Main"><a href="/about">Reports</a> ')],
    "lookalike": [(NAV_ORDERS, '<a href="/search">Order forms</a> ')],
    "misroute": [(NAV_ORDERS, '<a href="/search">Orders</a> ')],
}


class Variant(mini_admin.H):
    mutation: str | None = None

    def _send(self, code, html, headers=None):
        for old, new in EDITS.get(self.mutation, []):
            html = html.replace(old, new)
        return super()._send(code, html, headers)

    def do_GET(self):
        p = urlparse(self.path).path.rstrip("/") or "/"
        if self.mutation == "drop_orders" and (p == "/orders" or p.startswith("/orders/")):
            self.hits.append(("GET", self.path))
            return self._send(404, "<title>404</title>not found")
        if self.mutation == "faq" and p == "/faq":
            self.hits.append(("GET", self.path))
            return self._send(200, mini_admin.simple("FAQ", "Frequently asked questions."))
        return super().do_GET()


def serve(mutation: str | None = None, port: int = 0, inject: str = ""):
    """mini_admin.serve와 같은 모양: (server, origin). srv.hits, srv.handler.mutation으로 실행 중에 판을 바꿀 수 있다."""
    if mutation not in (None, *EDITS):
        raise ValueError(f"모르는 mutation {mutation!r}: {sorted(EDITS)}")
    hits: list = []
    handler = type("MiniAdminVariant", (Variant,), {"hits": hits, "inject": inject, "mutation": mutation})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.handler, srv.hits = handler, hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mutation", choices=sorted(EDITS))
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--widget", default="")
    a = ap.parse_args()
    tag = f'<script src="{a.widget}" data-site="mini-admin" async></script>' if a.widget else ""
    s, o = serve(a.mutation, a.port, tag)
    print(o, flush=True)
    threading.Event().wait()
