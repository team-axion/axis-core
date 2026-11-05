"""빌더 v0.1 테스트용 동적 사이트 — 로컬 서버 (127.0.0.1 임의 포트).

실사이트 보정(midterm/research/calibration/report.md)에서 나온 실패 모드를 시나리오마다 따로 흉내 낸다.
시나리오끼리는 링크가 없어서 `/<시나리오>/`에서 시작한 빌드는 그 안만 돈다.

  /carousel/  자동 회전 캐러셀(150 ms마다 class/transform) + 100 ms마다 바뀌는 시계 글자 (konkuk F6: 대기 8 s 상한)
  /poll/      롱폴링 fetch(서버가 20 s 붙잡음, 끝나면 다시 보냄) (F6, "오래 열린 연결")
  /media/     자동재생 <video>: 206 range 응답을 조금씩 흘림 (konkuk 자동재생 mp4, HAR 기록)
  /spec/      Speculation Rules(immediate, 문서 안 + JS로 넣은 것) + <link rel=prefetch> (dmv/sauce F3)
  /hover/     CSS :hover 하위 메뉴 + JS mouseenter 메가메뉴, 둘 다 aria-expanded 없음 (nl F9)
  /post/      링크를 누르면 JS가 POST 폼을 만들어 제출하는 목록 + POST 검색 폼 (law.go.kr F1)
  /feed/      처음엔 항목 2개, 스크롤하면 fetch로 10개씩 3번 붙는 무한 스크롤
  /frame/     같은 출처 iframe 안 링크(target=_top 하나, iframe 안 이동 하나)
  /shadow/    open shadow root 안 링크/버튼

hit 기록: 모든 요청을 (method, path, Sec-Purpose)로 `srv.hits`에 쌓는다. 테스트는 문서 요청 수와 POST 0건을 본다.
"""
from __future__ import annotations

import http.server
import json
import os
import threading
import time
from html import escape
from urllib.parse import parse_qs, urlparse

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

POLL_HOLD_S = 20


def page(title: str, body: str, head: str = "") -> str:
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)}</title>{head}</head>'
            f"<body>{body}</body></html>")


def nav(prefix: str, names: list[str], label: str = "Main") -> str:
    links = "".join(f'<li><a href="{prefix}{n.lower()}">{n}</a></li>' for n in names)
    return f'<nav aria-label="{label}"><ul>{links}</ul></nav>'


# ───────── /carousel/ ─────────
CAROUSEL = """<section aria-label="Banner"><div class="track" id="track">
<div class="slide active">Slide one</div><div class="slide">Slide two</div><div class="slide">Slide three</div>
<div class="slide">Slide four</div></div><p>Now: <span id="clock">0</span></p></section>
<style>.slide{display:none}.slide.active{display:block}</style>
<script>
let i = 0; const s = document.querySelectorAll('.slide'), tr = document.getElementById('track');
setInterval(() => { s[i].classList.remove('active'); i = (i + 1) % s.length; s[i].classList.add('active');
  tr.style.transform = 'translateX(' + (-i * 10) + 'px)'; }, 150);
const c = document.getElementById('clock'); setInterval(() => { c.textContent = String(Date.now() % 100000); }, 100);
</script>"""


def carousel(sub: str) -> str:
    t = sub.title() or "Home"
    return page(f"Carousel {t}", nav("/carousel/", ["A", "B", "C"]) + f"<main><h1>{t}</h1>{CAROUSEL}"
                f'<a href="/carousel/">Carousel home</a></main>')


# ───────── /poll/ ─────────
POLL = """<p id="st">waiting</p><script>
(function poll() { fetch('/poll/api/wait?t=' + Date.now()).then((r) => r.text()).then((t) => {
  document.getElementById('st').textContent = t; poll(); }).catch(() => setTimeout(poll, 1000)); })();
</script>"""


def poll(sub: str) -> str:
    t = sub.title() or "Home"
    return page(f"Poll {t}", nav("/poll/", ["A", "B", "C"]) + f"<main><h1>{t}</h1>{POLL}"
                f'<a href="/poll/">Poll home</a></main>')


# ───────── /media/ ─────────
def media(sub: str) -> str:
    t = sub.title() or "Home"
    return page(f"Media {t}", nav("/media/", ["A", "B", "C"]) + f"<main><h1>{t}</h1>"
                '<video autoplay muted loop src="/media/api/clip.mp4"></video><a href="/media/">Media home</a></main>')


# ───────── /spec/ ─────────
SPEC = """<script type="speculationrules">{"prefetch":[{"source":"document","where":{"href_matches":"/spec/*"},
"eagerness":"immediate"}],"prerender":[{"source":"list","urls":["/spec/c"],"eagerness":"immediate"}]}</script>
<link rel="prefetch" href="/spec/b">"""
SPEC_JS = """<script>if (HTMLScriptElement.supports && HTMLScriptElement.supports('speculationrules')) {
  const s = document.createElement('script'); s.type = 'speculationrules';
  s.textContent = JSON.stringify({prefetch: [{source: 'list', urls: ['/spec/js-only'], eagerness: 'immediate'}]});
  document.head.appendChild(s); }</script>"""


def spec(sub: str) -> str:
    t = sub.title() or "Home"
    return page(f"Spec {t}", nav("/spec/", ["A", "B", "C"]) + f'<main><h1>{t}</h1><a href="/spec/">Spec home</a></main>'
                + SPEC_JS, head=SPEC)


# ───────── /hover/ ─────────
HOVER_NAV = """<nav aria-label="Main"><ul class="top">
<li class="has-sub"><a href="/hover/products">Products</a><ul class="sub">
  <li><a href="/hover/cat?id=laptops">Laptops</a></li><li><a href="/hover/cat?id=phones">Phones</a></li></ul></li>
<li class="mega"><button type="button" id="svc">Services</button><div class="panel" id="panel" hidden>
  <a href="/hover/svc?id=repair">Repair</a> <a href="/hover/svc?id=install">Install</a></div></li>
<li><a href="/hover/about">About</a></li></ul></nav>
<style>.top>li{display:inline-block;position:relative;margin-right:2em}.sub{display:none;position:absolute;top:1.2em;left:0;
background:#fff}.has-sub:hover>.sub{display:block}.panel{position:absolute;top:1.2em;left:0;background:#fff}</style>
<script>const li = document.querySelector('.mega'), p = document.getElementById('panel');
li.addEventListener('mouseenter', () => { p.hidden = false; }); li.addEventListener('mouseleave', () => { p.hidden = true; });</script>"""


def hover(sub: str) -> str:
    t = sub.title() or "Home"
    return page(f"Hover {t}", f"<header>{HOVER_NAV}</header><main><h1>{t}</h1><p>Hover menus.</p>"
                f'<a href="/hover/">Hover home</a></main>')


# ───────── /post/ ─────────
POST_JS = """<script>function goList(n) { const f = document.createElement('form'); f.method = 'post';
  f.action = '/post/list.do'; const i = document.createElement('input'); i.type = 'hidden'; i.name = 'page';
  i.value = String(n); f.appendChild(i); document.body.appendChild(f); f.submit(); }</script>"""


def post_page(sub: str) -> str:
    if sub == "about":
        return page("Post about", '<main><h1>About</h1><a href="/post/">Post home</a></main>')
    links = "".join(f'<li><a href="#" onclick="goList({n}); return false;">Law list {n}</a></li>' for n in (1, 2))
    return page("Post home", f"""<main><h1>Laws</h1>
<form role="search" method="post" action="/post/search.do"><input type="search" name="q" aria-label="Law search">
<button>Find laws</button></form>
<ul aria-label="Lists">{links}<li><a href="#" onclick="goList(3); return false;">Recent changes</a></li></ul>
<a href="/post/about">About this site</a></main>{POST_JS}""")


# ───────── /feed/ ─────────
FEED_JS = """<script>let pg = 0, busy = false;
const ul = document.getElementById('items');
addEventListener('scroll', () => {     // 바닥 근처까지 스크롤하면 다음 10개 (최대 3번)
  if (busy || pg >= 3 || innerHeight + scrollY < document.documentElement.scrollHeight - 200) return; busy = true;
  fetch('/feed/api?page=' + (pg + 1)).then((r) => r.json()).then((items) => { pg++;
    for (const it of items) { const li = document.createElement('li'); li.innerHTML = '<a href="/feed/item/' + it +
      '">Story ' + it + '</a>'; ul.appendChild(li); } busy = false; }); });</script>"""


def feed(sub: str) -> str:
    if sub.startswith("item/"):
        n = sub.split("/", 1)[1]
        return page(f"Story {n}", f'<main><h1>Story {escape(n)}</h1><a href="/feed/">Back to feed</a></main>')
    first = "".join(f'<li><a href="/feed/item/{i}">Story {i}</a></li>' for i in (1, 2))
    return page("Feed", f"""<main><h1>Feed</h1><section aria-label="Stories"><ul id="items">{first}</ul>
<div style="height:1600px"></div><div id="sentinel">loading…</div></section></main>{FEED_JS}""")


# ───────── /frame/ ─────────
def frame(sub: str) -> str:
    if sub == "inner":
        return page("Inner", '<h2>Notices</h2><a href="/frame/notice-a" target="_top">Notice A</a> '
                             '<a href="/frame/inner2">Next notices</a> <form><input aria-label="Filter notices"></form>')
    if sub == "inner2":
        return page("Inner 2", '<h2>More notices</h2><a href="/frame/inner">Previous notices</a>')
    if sub == "notice-a":
        return page("Notice A", '<main><h1>Notice A</h1><a href="/frame/">Frame home</a></main>')
    return page("Frame home", '<main><h1>Frame home</h1><iframe src="/frame/inner" title="Notices" '
                              'style="width:600px;height:200px"></iframe></main>')


# ───────── /shadow/ ─────────
SHADOW = """<script>customElements.define('x-card', class extends HTMLElement { connectedCallback() {
  const r = this.attachShadow({mode: 'open'});
  r.innerHTML = '<div class="card"><a href="/shadow/detail">Card details</a> <button type="button">Like</button></div>'; } });</script>"""


def shadow(sub: str) -> str:
    if sub == "detail":
        return page("Shadow detail", '<main><h1>Detail</h1><a href="/shadow/">Shadow home</a></main>')
    return page("Shadow home", f"<main><h1>Shadow</h1><x-card></x-card><x-card></x-card></main>{SHADOW}")


ROUTES = {"carousel": carousel, "poll": poll, "media": media, "spec": spec, "hover": hover, "post": post_page, "feed": feed,
          "frame": frame, "shadow": shadow}


class H(http.server.BaseHTTPRequestHandler):
    hits: list

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8"):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.hits.append(("GET", self.path, self.headers.get("Sec-Purpose")))
        u = urlparse(self.path)
        parts = u.path.strip("/").split("/", 1)
        scen, sub = parts[0], (parts[1] if len(parts) > 1 else "")
        if scen == "poll" and sub == "api/wait":
            time.sleep(POLL_HOLD_S)
            return self._send(200, "tick", "text/plain")
        if scen == "media" and sub.startswith("api/"):     # mp4 머리(ftyp)만 맞추고 0을 0.1 s마다 1 KB씩 (20 s)
            self.send_response(206)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Range", "bytes 0-9999999/10000000")
            self.send_header("Content-Length", "10000000")
            self.end_headers()
            try:
                self.wfile.write(bytes.fromhex("0000001c6674797069736f6d0000020069736f6d69736f326d703431"))
                for _ in range(200):
                    self.wfile.write(b"\0" * 1000)
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass
            return
        if scen == "feed" and sub == "api":
            n = int((parse_qs(u.query).get("page") or ["1"])[0])
            return self._send(200, json.dumps([2 + (n - 1) * 10 + i for i in range(1, 11)]), "application/json")
        if scen in ROUTES:
            return self._send(200, ROUTES[scen](sub))
        if u.path == "/":
            links = "".join(f'<li><a href="/{s}/">{s}</a></li>' for s in ROUTES)
            return self._send(200, page("Dyn site", f"<main><ul>{links}</ul></main>"))
        return self._send(404, page("404", "not found"))

    def do_POST(self):
        self.hits.append(("POST", self.path, None))
        self._send(200, page("posted", "posted"))

    def log_message(self, *a):
        pass


def serve(port: int = 0):
    """서버를 띄우고 (server, origin)을 돌려준다. srv.hits = [(method, path, sec_purpose), ...]. 끝나면 srv.shutdown()."""
    hits: list = []
    handler = type("DynHandler", (H,), {"hits": hits})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def document_hits(srv, prefix: str = "") -> list:
    """서버가 받은 HTML 문서 GET (prefetch 포함, API/robots 제외)."""
    return [(m, p, sp) for m, p, sp in srv.hits
            if m == "GET" and p.startswith(prefix) and "/api" not in p and p != "/robots.txt"]


if __name__ == "__main__":
    s, o = serve(int(os.environ.get("PORT", "0")))
    print(o, flush=True)
    threading.Event().wait()
