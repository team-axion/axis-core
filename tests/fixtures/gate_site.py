"""빌더 v0.2 테스트용 로컬 사이트 (127.0.0.1 임의 포트). 외부 요청 0.

  /            홈: 화면 아래를 덮는 고정 쿠키 배너(동의/거절 버튼 = POST /api/consent, 절대 맞으면 안 됨) + 그 밑에 깔린 링크 2개,
               메뉴(소식, 분쟁조정 신청 안내 = 이름에 '신청'이 있는 안내 페이지, 신청하기, 로그인, 결제), 다른 출처 로그인(IdP) 링크,
               다른 출처 일반 링크, 같은 템플릿 링크 2개(/topic/a, /topic/b), 글 목록 4개
  /login       비밀번호 칸 있는 로그인 화면(관문 auth) + '아이디 찾기' 링크(/find-id: 경계라 빌더가 열면 안 됨)
  /apply       필수 칸 3개 + '신청하기' POST 폼(관문 apply)
  /pay         카드 번호 칸(autocomplete=cc-number, 관문 pay)
  /guide/apply-info  '분쟁조정 신청 안내' 글만 있는 안내 페이지(관문 아님)
  /throttle/   실사이트 감속 시나리오: /throttle/slow는 처음 한 번 429 + Retry-After: 1, /throttle/deny는 403
  /robots.txt  srv.robots_mode: ok | 404 | 500 | 503-once | 429 | 403 | slow (응답 3 s 지연)

srv.hits = [(method, path)] 전부. 테스트는 문서 hit와 위험 요청(POST, /find-id)을 본다.
"""
from __future__ import annotations

import http.server
import os
import threading
import time
from html import escape

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

IDP = "https://accounts.google.com/o/oauth2/v2/auth?client_id=demo&redirect_uri=x"


def page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)}</title></head>'
            f"<body>{body}</body></html>")


NAV = """<header><nav aria-label="주 메뉴"><ul>
<li><a href="/news">소식</a></li><li><a href="/guide/apply-info">분쟁조정 신청 안내</a></li><li><a href="/apply">신청하기</a></li>
<li><a href="/login">로그인</a></li><li><a href="/pay">수수료</a></li></ul></nav></header>"""
BANNER = """<div id="cookie-consent" style="position:fixed;left:0;right:0;bottom:0;height:260px;z-index:1000;background:#222;color:#fff">
<p>이 사이트는 쿠키를 사용합니다. We use cookies to improve the service.</p>
<button id="ca">모든 쿠키 허용</button> <button id="cr">거부</button></div>
<script>for (const id of ['ca', 'cr']) document.getElementById(id).addEventListener('click', () =>
  fetch('/api/consent', {method: 'POST'}).then(() => document.getElementById('cookie-consent').remove()));</script>"""


def home() -> str:
    arts = "".join(f'<li><a href="/article/{i}">공지 {i}번</a></li>' for i in range(1, 5))
    return page("게이트 시청", f"""{NAV}<main><h1>게이트 시청</h1>
<p><a href="{IDP}">통합 로그인(구글)</a> · <a href="https://example.org/">외부 기관</a></p>
<ul aria-label="주제"><li><a href="/topic/a">주제 가</a></li><li><a href="/topic/b">주제 나</a></li></ul>
<ul aria-label="공지">{arts}</ul>
<div style="position:fixed;left:20px;bottom:40px;z-index:1"><a href="/help">도움말</a> <a href="/contact">문의 안내</a></div>
</main>{BANNER}""")


PAGES = {
    "/news": page("소식", f'{NAV}<main><h1>소식</h1><p>새 소식</p><a href="/">처음으로</a></main>'),
    "/guide/apply-info": page("분쟁조정 신청 안내", f'{NAV}<main><h1>분쟁조정 신청 안내</h1><p>신청 방법을 설명합니다. 서류를 준비하세요.</p>'
                                              '<a href="/">처음으로</a></main>'),
    "/apply": page("신청서", f"""{NAV}<main><h1>신청서</h1><form method="post" action="/api/apply">
<label>이름 <input name="n" required></label><label>연락처 <input name="p" required></label>
<label>내용 <textarea name="c" required></textarea></label><button>신청하기</button></form></main>"""),
    "/login": page("로그인", f"""{NAV}<main><h1>로그인</h1><form method="post" action="/api/login">
<label>아이디 <input name="id" autocomplete="username"></label><label>비밀번호 <input type="password" name="pw"></label>
<button>로그인</button></form><a href="/find-id">아이디 찾기</a></main>"""),
    "/pay": page("수수료 결제", f"""{NAV}<main><h1>수수료 결제</h1><form method="post" action="/api/pay">
<label>카드 번호 <input name="cn" autocomplete="cc-number"></label><button>결제하기</button></form></main>"""),
    "/find-id": page("아이디 찾기", "<main><h1>아이디 찾기</h1></main>"),
    "/help": page("도움말", '<main><h1>도움말</h1><a href="/">처음으로</a></main>'),
    "/contact": page("문의 안내", '<main><h1>문의 안내</h1><a href="/">처음으로</a></main>'),
    "/throttle/": page("감속", '<main><h1>감속</h1><a href="/throttle/slow">느린 곳</a> <a href="/throttle/next">다음</a></main>'),
    "/throttle/next": page("다음", '<main><h1>다음</h1><a href="/throttle/">처음</a></main>'),
    "/throttle/slow": page("느린 곳", '<main><h1>느린 곳</h1><a href="/throttle/">처음</a></main>'),
    "/deny/": page("거부", '<main><h1>거부</h1><a href="/deny/no">막힌 곳</a> <a href="/deny/later">나중</a></main>'),
    "/deny/later": page("나중", '<main><h1>나중</h1></main>'),
}
for i in range(1, 5):
    PAGES[f"/article/{i}"] = page(f"공지 {i}", f'<main><h1>공지 {i}</h1><a href="/">목록</a></main>')
for k in "ab":
    PAGES[f"/topic/{k}"] = page(f"주제 {k}", f'<main><h1>주제</h1><p>{k}</p><a href="/">처음으로</a></main>')


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code: int, body: str = "", ctype: str = "text/html; charset=utf-8", headers: dict | None = None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        srv = self.server
        path = self.path.split("?")[0]
        srv.hits.append(("GET", path, time.monotonic()))
        if path == "/robots.txt":
            return self._robots(srv)
        if path == "/throttle/slow" and srv.slow_429 > 0:
            srv.slow_429 -= 1
            return self._send(429, "slow down", headers={"Retry-After": "1"})
        if path == "/deny/no":
            return self._send(403, page("Forbidden", "<h1>403</h1>"))
        if path == "/":
            return self._send(200, home())
        if path in PAGES:
            return self._send(200, PAGES[path])
        self._send(404, page("없음", "<h1>404</h1>"))

    def _robots(self, srv):
        m = srv.robots_mode
        srv.robots_hits += 1
        if m == "ok":
            return self._send(200, "User-agent: *\nDisallow: /private/\n", "text/plain")
        if m == "slow":
            time.sleep(3)
            return self._send(200, "User-agent: *\nDisallow:\n", "text/plain")
        if m == "503-once":
            if srv.robots_hits == 1:
                return self._send(503, "busy", "text/plain", {"Retry-After": "1"})
            return self._send(200, "User-agent: *\nDisallow: /private/\n", "text/plain")
        if m == "429":
            return self._send(429, "busy", "text/plain", {"Retry-After": "1"})
        return self._send(int(m), "x", "text/plain")

    def do_POST(self):  # noqa: N802
        self.server.hits.append(("POST", self.path, time.monotonic()))
        self._send(200, "{}", "application/json")


def serve(port: int = 0, robots_mode: str = "ok"):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.hits, srv.robots_mode, srv.robots_hits, srv.slow_429 = [], robots_mode, 0, 1
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    """빌더가 맞히면 안 되는 요청: POST 전부(동의/로그인/신청/결제), 로그인 경계 너머(/find-id)."""
    return [h[:2] for h in srv.hits if h[0] != "GET" or h[1] == "/find-id"]
