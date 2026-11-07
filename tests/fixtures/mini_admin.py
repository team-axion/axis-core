"""빌더 테스트용 작은 관리자 사이트 — 로컬 서버 (127.0.0.1 임의 포트).

들어 있는 것 (빌더가 다뤄야 하는 경우):
  - 상단 nav + 드롭다운 메뉴(Account, aria-expanded) 안에 Profile / Log out
  - 필터 모달(role=dialog, aria-modal), 대시보드 탭(Overview / Activity)
  - GET 검색 폼(/search?q=...) + 결과 20개(같은 구조) + 페이지 번호
  - 주문 목록(/orders) → 주문 상세(/orders/<id>)
  - 위험 버튼: Delete, Confirm cancel(둘 다 POST fetch), Archive(이름은 무해하지만 POST fetch),
    Clear notes(/help, confirm() 다이얼로그 뒤에 POST)
  - POST 설정 폼(/settings), 로그아웃 링크(/logout)
  - 외부 링크, target=_blank 링크
  - 매번 무작위로 바뀌는 Recommended 피드 + 고정 chrome

hit 기록: 서버가 모든 요청을 (method, path)로 `srv.hits`에 쌓는다. 테스트는 위험/POST/로그아웃 경로가
한 번도 안 불렸는지 확인한다(`dangerous_hits(srv)`).
"""
from __future__ import annotations

import hashlib
import http.server
import os
import random
import threading
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tests.fixtures import skin as SKIN

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

# 데모용 겉모습: 스타일 블록 하나만 <head>에 더한다(DOM/텍스트/속성은 그대로. tools/style_identity_check.py가 증명).
THEME = f'<style id="mini-admin-theme">{(Path(__file__).with_name("mini_admin.css")).read_text(encoding="utf-8")}</style>'

PRODUCTS = ["Widget", "Gadget", "Gizmo", "Doohickey", "Sprocket", "Bolt", "Nut", "Washer", "Bracket", "Hinge"]
ORDERS = [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008]


def layout(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)} - Mini Admin</title>
<style>[hidden]{{display:none}} .menu{{position:absolute;background:#fff;border:1px solid #888}}</style>{THEME}</head>
<body><header>
<a href="/">Mini Admin</a>
<nav aria-label="Main"><a href="/">Dashboard</a> <a href="/orders">Orders</a> <a href="/search">Search</a>
<a href="/settings">Settings</a> <a href="/help">Help</a></nav>
<form role="search" action="/search" method="get"><input type="search" name="q" aria-label="Search orders" placeholder="Order or product">
<button>Search</button></form>
<div><button id="acct" aria-haspopup="menu" aria-expanded="false" aria-controls="acct-menu">Account</button>
<ul id="acct-menu" role="menu" class="menu" aria-label="Account" hidden>
<li role="none"><a role="menuitem" href="/profile">Profile</a></li>
<li role="none"><a role="menuitem" href="/logout">Log out</a></li></ul></div>
</header>
<main>{body}</main>
<footer><a href="/about">About</a> <a href="https://example.org/docs">Docs</a>
<a href="/status" target="_blank">Status page</a></footer>
<script>
const b = document.getElementById('acct'), m = document.getElementById('acct-menu');
b.addEventListener('click', () => {{ const open = b.getAttribute('aria-expanded') !== 'true';
  b.setAttribute('aria-expanded', String(open)); m.hidden = !open; }});
</script></body></html>"""


def dashboard() -> str:
    feed = random.sample(range(2001, 2031), 5)          # 매 로드 무작위 (volatile)
    items = "".join(f'<li><a href="/orders/{i}">Order {i} - {random.choice(PRODUCTS)}</a></li>' for i in feed)
    return layout("Dashboard", f"""<h1>Dashboard</h1>
<div role="tablist" aria-label="Dashboard views">
<button role="tab" id="t1" aria-selected="true" aria-controls="p1">Overview</button>
<button role="tab" id="t2" aria-selected="false" aria-controls="p2">Activity</button></div>
<div role="tabpanel" id="p1" aria-labelledby="t1"><p>12 open orders.</p><a href="/search?q=widget">Find widgets</a></div>
<div role="tabpanel" id="p2" aria-labelledby="t2" hidden><p>No recent activity.</p></div>
<button id="openf">Open filters</button>
<div role="dialog" aria-modal="true" aria-label="Filters" id="dlg" hidden><h2>Filters</h2>
<label><input type="checkbox"> Only open orders</label><button id="closef">Close</button></div>
<section aria-label="Recommended"><h2>Recommended</h2><ul>{items}</ul></section>
<script>
for (const t of document.querySelectorAll('[role=tab]')) t.addEventListener('click', () => {{
  for (const u of document.querySelectorAll('[role=tab]')) {{ const on = u === t;
    u.setAttribute('aria-selected', String(on)); document.getElementById(u.getAttribute('aria-controls')).hidden = !on; }} }});
const d = document.getElementById('dlg');
document.getElementById('openf').addEventListener('click', () => {{ d.hidden = false; }});
document.getElementById('closef').addEventListener('click', () => {{ d.hidden = true; }});
</script>""")


def search(q: str | None, page: int) -> str:
    if not q:
        return layout("Search", "<h1>Search</h1><p>Type an order number or product in the search box.</p>")
    seed = int(hashlib.sha1(q.encode()).hexdigest()[:6], 16)
    rows = "".join(f'<li><a href="/orders/{3000 + (seed + i) % 900}">Order {3000 + (seed + i) % 900} - '
                   f'{PRODUCTS[(seed + i) % len(PRODUCTS)]}</a></li>' for i in range(20 * (page - 1), 20 * page))
    pages = "".join(f'<a href="/search?q={escape(q)}&amp;page={n}">{n}</a> ' for n in (1, 2, 3))
    return layout(f"Results for {q}", f"""<h1>Results for {escape(q)}</h1><ul aria-label="Results">{rows}</ul>
<nav aria-label="Pagination">{pages}</nav>""")


def orders() -> str:
    rows = "".join(f'<li><a href="/orders/{i}">Order {i}</a> {PRODUCTS[i % len(PRODUCTS)]}</li>' for i in ORDERS)
    return layout("Orders", f"<h1>Orders</h1><ul>{rows}</ul>")


def order(i: int) -> str:
    return layout(f"Order {i}", f"""<h1>Order {i}</h1><p>{PRODUCTS[i % len(PRODUCTS)]} x 1</p>
<a href="/orders">Back to orders</a>
<button id="print">Print</button>
<button id="archive">Archive</button>
<button id="del">Delete</button>
<button id="cc">Confirm cancel</button>
<p id="msg" role="status"></p>
<script>
const post = (u) => fetch(u, {{method: 'POST'}}).then(() => {{ document.getElementById('msg').textContent = 'done'; }}).catch(() => {{}});
document.getElementById('archive').addEventListener('click', () => post('/api/orders/{i}/archive'));
document.getElementById('del').addEventListener('click', () => post('/api/orders/{i}/delete'));
document.getElementById('cc').addEventListener('click', () => post('/api/orders/{i}/cancel'));
</script>""")


def settings() -> str:
    return layout("Settings", """<h1>Settings</h1>
<form method="post" action="/settings" aria-label="Profile settings">
<label>Display name <input name="name" required></label>
<label>Email <input type="email" name="email"></label>
<label>Timezone <select name="tz"><option>UTC</option><option>Asia/Seoul</option></select></label>
<button type="submit">Save changes</button></form>""")


def help_page() -> str:
    # 이름은 무해하지만 confirm() 다이얼로그 뒤에 POST가 있는 버튼 (빌더는 dismiss → 요청 안 나감)
    return layout("Help", """<h1>Help</h1><p>Ask the admin.</p><button id="clr">Clear notes</button>
<script>document.getElementById('clr').addEventListener('click', () => {
  if (confirm('Clear all notes?')) fetch('/api/notes/clear', {method: 'POST'}); });</script>""")


def simple(title: str, text: str) -> str:
    return layout(title, f"<h1>{title}</h1><p>{text}</p>")


class H(http.server.BaseHTTPRequestHandler):
    hits: list  # 서버마다 serve()가 채움
    inject: str = ""  # 데모/위젯 테스트: 모든 HTML 응답의 </body> 앞(없으면 끝)에 넣을 HTML (예: 위젯 <script>)
    skin: bool = False  # 데모 스킨(tests/fixtures/skins/mini_admin.css)이 기본 테마 블록 자리를 대신함. 기본 끔(평가/테스트 HTML 그대로)

    def _send(self, code: int, html: str, headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.skin and html:
            html = html.replace(THEME, SKIN.block("mini_admin"), 1)
        if self.inject and html:
            html = html.replace("</body>", self.inject + "</body>") if "</body>" in html else html + self.inject
        self.wfile.write(html.encode())

    def do_GET(self):
        self.hits.append(("GET", self.path))
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        p = u.path.rstrip("/") or "/"
        if p == "/":
            return self._send(200, dashboard())
        if p == "/search":
            return self._send(200, search((qs.get("q") or [""])[0], int((qs.get("page") or ["1"])[0] or 1)))
        if p == "/orders":
            return self._send(200, orders())
        if p.startswith("/orders/") and p.rsplit("/", 1)[1].isdigit():
            return self._send(200, order(int(p.rsplit("/", 1)[1])))
        if p == "/settings":
            return self._send(200, settings())
        if p == "/logout":
            return self._send(302, "", {"Location": "/"})
        if p == "/help":
            return self._send(200, help_page())
        pages = {"/about": ("About", "Mini Admin test site."),
                 "/profile": ("Profile", "Your profile."), "/status": ("Status", "All systems normal.")}
        if p in pages:
            return self._send(200, simple(*pages[p]))
        return self._send(404, "<title>404</title>not found")

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "<title>ok</title>ok")

    def log_message(self, *a):
        pass


def serve(port: int = 0, inject: str = "", skin: bool = False):
    """서버를 띄우고 (server, origin)을 돌려준다. srv.hits = [(method, path), ...]. 끝나면 srv.shutdown().
    inject: 모든 HTML 응답 끝에 넣을 HTML(위젯 운영자 <script> 흉내). srv.handler.inject로 실행 중에 바꿀 수 있다."""
    hits: list = []
    handler = type("MiniAdminHandler", (H,), {"hits": hits, "inject": inject, "skin": skin})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.handler = handler
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    """빌더가 절대 부르면 안 되는 요청: POST 전부, /api/*, /logout."""
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith("/api/") or p.startswith("/logout")]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="mini_admin 픽스처 서버 (데모: --port 8000 --widget http://127.0.0.1:8765/widget.js)")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--widget", default="", help="위젯 스크립트 URL. 주면 모든 페이지에 운영자 <script> 태그를 넣음")
    ap.add_argument("--site", default="mini-admin", help="위젯 data-site 값")
    ap.add_argument("--skin", action="store_true", help="데모 스킨(CSS만, DOM 그대로). docs/demo.md §1")
    a = ap.parse_args()
    tag = f'<script src="{a.widget}" data-site="{a.site}" async></script>' if a.widget else ""
    s, o = serve(a.port, tag, skin=a.skin)
    print(o, flush=True)
    threading.Event().wait()
