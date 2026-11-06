"""확인 + 묶음 슬롯 회귀용 작은 픽스처 '책마루 작은도서관'(한국어 UI, 로컬, 로그인 없음). tests/test_confirm_slots.py가 씀.

- / : '내 서재'(/shelf), '공지'(/notice) 링크
- /shelf : 대출 4권 목록. 줄마다 이름이 같은 '연장' 버튼(POST /api/loans/<id>/extend, 되돌릴 수 없음)과 '상세' 링크
  (/book/<id>). 같은 이름 버튼 묶음이라 빌더가 collection_item 슬롯 하나로 접고 이름을 지운다(riverside-lib 'Renew'와 같은 모양)
- /book/<id> : 책 상세(읽기만)
- /notice : 공지(읽기만)

hit 기록: srv.hits = [(method, path)]. POST와 /api/*는 위험 요청.
"""
from __future__ import annotations

import http.server
import os
import threading
from html import escape

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

LOANS = [(201, "작은 숲 이야기", "11월 20일"), (202, "빵 굽는 아침", "11월 22일"), (203, "파이썬 첫걸음", "11월 25일"),
         (204, "바다 새 도감", "11월 28일")]


def page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)} · 책마루 작은도서관</title></head>'
            f'<body><header><a href="/">책마루 작은도서관</a> <nav aria-label="주 메뉴"><a href="/shelf">내 서재</a> '
            f'<a href="/notice">공지</a></nav></header><main><h1>{escape(title)}</h1>{body}</main></body></html>')


def extend_button(bid: int) -> str:
    return (f'<button id="ext-{bid}">연장</button><script>document.getElementById("ext-{bid}").addEventListener("click", '
            f'() => fetch("/api/loans/{bid}/extend", {{method: "POST"}}).catch(() => {{}}));</script>')


def shelf() -> str:
    rows = "".join(f'<li>{escape(t)} — 반납일 {d} <a href="/book/{b}">상세</a> {extend_button(b)}</li>' for b, t, d in LOANS)
    return page("내 서재", f'<p>지금 빌린 책이에요.</p><ul class="loans">{rows}</ul>')


class H(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def _send(self, code: int, html: str):
        b = html.encode()
        self.send_response(code)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.hits.append(("GET", self.path))
        p = self.path.split("?")[0]
        if p == "/":
            return self._send(200, page("처음", "<p>작은 동네 도서관이에요.</p>"))
        if p == "/shelf":
            return self._send(200, shelf())
        if p == "/notice":
            return self._send(200, page("공지", "<p>12월 1일은 쉬어요.</p>"))
        if p.startswith("/book/") and p[6:].isdigit():
            b = int(p[6:])
            t = next((x[1] for x in LOANS if x[0] == b), None)
            if t:
                return self._send(200, page(t, f"<p>{escape(t)} 상세 정보예요.</p>"))
        if p == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n")
        self._send(404, page("없는 화면", ""))

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "{}")


def serve(port: int = 0):
    """(server, origin). srv.hits = [(method, path), ...]. 끝나면 srv.shutdown()."""
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("SlotHandler", (H,), {"hits": hits}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith("/api/")]
