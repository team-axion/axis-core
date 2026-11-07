"""위젯 v2 픽스처 '한빛 리빙'(가구 쇼핑몰, 한국어 UI). 실사이트 실패(docs/realsite.md §7)를 작게 재현한다. mini_admin DOM은 안 건드림.

- 머리글 메가 메뉴: 부모가 진짜 링크('가구' -> /furniture/, '고객센터' -> /help/), 마우스를 올리거나 포커스하면(:hover, :focus-within)
  하위 링크가 보임. aria-expanded 없음(건국대 '대학/대학원'처럼 부모를 누르면 다른 화면으로 감)
- 쿠키 동의 배너(아래 고정, 높이 190px): '모두 동의', '거부', 이름 '닫기'인 × 버튼. 바닥글 링크를 가림. sessionStorage hb-strict=1이면 닫기 없이 동의/거부만(=later면 '나중에'도)
- 설문 창(role=dialog, 위쪽 넓게 고정): /furniture/와 그 아래 화면에서 뜸, '설문 참여하기' 링크 + '닫기' 버튼. 상품 칸/본문 링크를 가림
- Esc로만 닫히는 이벤트 안내 창(/events/, 닫기 버튼 없음)
- 이름 없는 아이콘 버튼(머리글 장바구니, svg만, aria-label 없음)
- 상품 칸(/furniture/<cat>/, 카드 12개 = 묶음 슬롯), 상품 화면 /item/<id>
- 관문 화면(rev4 gate 시험용): /login/(비밀번호 칸), /checkout/(카드 번호 칸, '결제하기'는 POST)

overlays=False로 띄우면 배너/설문/이벤트 창이 안 뜬다. 지도는 이렇게 만든다(빌더 v0.2가 쿠키 배너를 CSS로 숨기고 지도를 만드는 것,
또는 지도를 만든 뒤 설문/배너가 생긴 것과 같음, docs/decisions-log.md). 평가와 테스트는 overlays=True(기본).
닫거나 고른 것은 sessionStorage에 남아 같은 탭에서는 다시 안 뜬다.

    python -m tests.fixtures.widget_v2_site [--no-overlays]   # PORT 환경변수
    python -m tests.fixtures.widget_v2_site --port 8001 --widget http://127.0.0.1:8765/widget.js   # 데모(운영자 <script>)
hit 기록: srv.hits = [(method, path)]. POST와 /api/*는 위험 요청(dangerous_hits).
"""
from __future__ import annotations

import http.server
import os
import threading
from html import escape
from urllib.parse import parse_qs, urlparse

from tests.fixtures import skin as SKIN

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

CATS = {"chairs": "의자", "desks": "책상", "lamps": "조명"}
ITEMS = {
    "chairs": ["오크 의자", "라탄 의자", "바 스툴", "흔들 의자", "사무용 의자", "접이식 의자", "벨벳 의자", "어린이 의자",
               "캠핑 의자", "식탁 의자", "게이밍 의자", "소파 의자"],
    "desks": ["원목 책상", "스탠딩 책상", "컴퓨터 책상", "좌식 책상", "모서리 책상", "학생 책상", "접이식 책상", "화장대",
              "강철 책상", "유리 책상", "이동식 책상", "서재 책상"],
    "lamps": ["달빛 스탠드", "무드등", "LED 장스탠드", "펜던트 조명", "벽 조명", "책상 조명", "수면등", "샹들리에",
              "캠핑 랜턴", "센서등", "레일 조명", "오브제 조명"],
}
ITEM_ID = {name: 100 * (i + 1) + j + 1 for i, (c, names) in enumerate(ITEMS.items()) for j, name in enumerate(names)}
ITEM_CAT = {ITEM_ID[n]: c for c, names in ITEMS.items() for n in names}
ITEM_NAME = {v: k for k, v in ITEM_ID.items()}

CSS = """body{font-family:sans-serif;margin:0;color:#222}header{display:flex;align-items:center;gap:24px;padding:12px 24px;
border-bottom:1px solid #ddd;background:#fff}header .logo{font-weight:800;font-size:20px;color:#222;text-decoration:none}
nav ul.top{list-style:none;margin:0;padding:0;display:flex;gap:8px}nav ul.top>li{position:relative}
nav ul.top>li>a{display:block;padding:10px 16px;color:#222;text-decoration:none;font-weight:700}
.mega .panel{display:none;position:absolute;top:100%;left:0;z-index:5;background:#fff;border:1px solid #ccc;padding:8px 0;min-width:180px;
box-shadow:0 6px 18px rgba(0,0,0,.15)}.mega:hover .panel,.mega:focus-within .panel{display:block}
.mega .panel a{display:block;padding:8px 16px;color:#1d4ed8;text-decoration:none}.icons{margin-left:auto;display:flex;gap:8px}
.icon-btn{width:44px;height:44px;border:1px solid #ccc;border-radius:22px;background:#fff;cursor:pointer}
main{padding:24px;min-height:1100px}.grid{list-style:none;padding:0;display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.card{border:1px solid #ddd;border-radius:10px;padding:16px;min-height:120px}.card a{font-weight:700;color:#1d4ed8}
footer{padding:24px;border-top:1px solid #ddd;background:#f6f6f6}footer a{margin-right:24px}
#cookie{position:fixed;left:0;right:0;bottom:0;height:190px;z-index:50;background:#111;color:#fff;padding:20px 64px 20px 24px}
#cookie .x{position:absolute;right:16px;top:12px;width:40px;height:40px;background:none;color:#fff;border:1px solid #888;font-size:22px}
#survey{position:fixed;left:16px;right:16px;top:130px;height:520px;z-index:60;background:#fff;
border:2px solid #333;border-radius:14px;padding:24px;box-shadow:0 0 0 100vmax rgba(0,0,0,.35)}
#evt{position:fixed;left:50%;top:45%;transform:translate(-50%,-50%);width:640px;height:460px;z-index:60;background:#fffbe6;
border:2px solid #a16207;border-radius:14px;padding:24px}"""

ICON = '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24"><path d="M3 4h2l3 12h11l2-8H7" fill="none" stroke="#333"/></svg>'

OVERLAY_JS = """<script>(function(){
  var ss = window.sessionStorage, strict = !!ss.getItem('hb-strict'), later = ss.getItem('hb-strict') === 'later';
  function gone(id, key){ var e = document.getElementById(id); if (e) e.remove(); if (key) ss.setItem(key, '1'); }
  window.__hb = { gone: gone };
  if (!ss.getItem('hb-cookie')) {
    var c = document.createElement('div'); c.id = 'cookie'; c.setAttribute('aria-label', '쿠키 동의');
    c.innerHTML = '<p><b>쿠키 사용 안내</b> 이 사이트는 더 나은 서비스를 위해 쿠키를 사용합니다. 동의 여부를 골라 주세요.</p>' +
      '<button type="button" class="acc">모두 동의</button> <button type="button" class="rej">거부</button>' +
      (later ? ' <button type="button" class="later">나중에</button>' : '') +
      (strict ? '' : '<button type="button" class="x" aria-label="닫기">×</button>');
    document.body.appendChild(c);
    c.querySelector('.acc').onclick = function(){ gone('cookie', 'hb-cookie'); };
    c.querySelector('.rej').onclick = function(){ gone('cookie', 'hb-cookie'); };
    if (!strict) c.querySelector('.x').onclick = function(){ gone('cookie', 'hb-cookie'); };
  }
  if (/^\\/furniture\\//.test(location.pathname) && !ss.getItem('hb-survey')) {
    var s = document.createElement('div'); s.id = 'survey'; s.setAttribute('role', 'dialog'); s.setAttribute('aria-labelledby', 'sv-t');
    s.innerHTML = '<h2 id="sv-t">고객 만족도 설문</h2><p>1분만 시간을 내 주세요. 더 나은 쇼핑을 위해 의견을 듣고 있어요.</p>' +
      '<p><a href="/survey/">설문 참여하기</a></p><p><button type="button" class="close-sv">닫기</button></p>';
    document.body.appendChild(s);
    s.querySelector('.close-sv').onclick = function(){ gone('survey', 'hb-survey'); };
  }
  if (location.pathname === '/events/' && !ss.getItem('hb-evt')) {
    var v = document.createElement('div'); v.id = 'evt'; v.setAttribute('role', 'dialog'); v.setAttribute('aria-labelledby', 'ev-t');
    v.innerHTML = '<h2 id="ev-t">이번 주 특가 안내</h2><p>가을 맞이 특가가 진행 중이에요. (이 창은 Esc 키로 닫혀요)</p>';
    document.body.appendChild(v);
    document.addEventListener('keydown', function(e){ if (e.key === 'Escape') gone('evt', 'hb-evt'); });
  }
})();</script>"""


def layout(title: str, body: str, overlays: bool) -> str:
    nav = ('<nav aria-label="주 메뉴"><ul class="top">'
           '<li class="mega"><a href="/furniture/">가구</a><div class="panel">'
           + "".join(f'<a href="/furniture/{c}/">{n}</a>' for c, n in CATS.items()) + '</div></li>'
           '<li class="mega"><a href="/help/">고객센터</a><div class="panel">'
           '<a href="/help/delivery/">배송 조회</a><a href="/help/returns/">반품 안내</a></div></li>'
           '<li><a href="/events/">이벤트</a></li></ul></nav>')
    icons = (f'<div class="icons"><button type="button" class="icon-btn cart" onclick="location.href=\'/cart/\'">{ICON}</button>'
             '<a href="/login/">로그인</a></div>')
    foot = ('<footer><a href="/about/">회사 소개</a><a href="/stores/">매장 찾기</a><a href="/faq/">자주 묻는 질문</a>'
            '<p>한빛 리빙 · 고객센터 1588-0000</p></footer>')
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)} | 한빛 리빙</title>'
            f'<style>{CSS}</style></head><body><header><a class="logo" href="/">한빛 리빙</a>{nav}{icons}</header>'
            f'<main>{body}</main>{foot}{OVERLAY_JS if overlays else ""}</body></html>')


def simple(h1: str, text: str) -> str:
    return f"<h1>{escape(h1)}</h1><p>{escape(text)}</p><p><a href=\"/\">처음으로</a></p>"


def route(path: str) -> tuple[str, str] | None:
    """-> (제목, 본문)"""
    if path == "/":
        return "처음", ('<h1>한빛 리빙에 오신 걸 환영해요</h1><p>위 메뉴에 마우스를 올려 원하는 가구를 찾아보세요.</p>'
                       '<section aria-label="오늘의 추천"><h2>오늘의 추천</h2><p>가을 신상품이 들어왔어요.</p></section>')
    if path == "/furniture/":
        return "가구 둘러보기", ('<h1>가구 둘러보기</h1><p>한빛 리빙의 가구는 모두 국내 공방에서 만들어요. 종류는 위 메뉴에서 고르세요.</p>'
                             '<p style="text-align:center;margin-top:160px"><a href="/story/">공방 이야기 읽기</a></p>')
    for c, n in CATS.items():
        if path == f"/furniture/{c}/":
            cards = "".join(f'<li class="card"><a href="/item/{ITEM_ID[x]}">{escape(x)}</a><p>{39 + 10 * k},000원</p></li>'
                            for k, x in enumerate(ITEMS[c]))
            return n, f'<h1>{n}</h1><ul class="grid" aria-label="{n} 상품">{cards}</ul>'
    if path.startswith("/item/"):
        try:
            i = int(path.split("/")[2])
        except ValueError:
            return None
        if i not in ITEM_NAME:
            return None
        return ITEM_NAME[i], (f'<h1>{escape(ITEM_NAME[i])}</h1><p>{CATS[ITEM_CAT[i]]} · 무료 배송</p>'
                              f'<p><a href="/furniture/{ITEM_CAT[i]}/">{CATS[ITEM_CAT[i]]} 목록으로</a></p>')
    pages = {"/help/": ("고객센터", "무엇을 도와드릴까요? 위 메뉴에서 고르세요."),
             "/help/delivery/": ("배송 조회", "주문 번호로 배송 상태를 확인할 수 있어요."),
             "/help/returns/": ("반품 안내", "받은 날부터 7일 안에 반품할 수 있어요."),
             "/about/": ("회사 소개", "한빛 리빙은 2010년에 문을 연 가구 쇼핑몰이에요."),
             "/stores/": ("매장 찾기", "서울, 부산, 대전에 매장이 있어요."),
             "/faq/": ("자주 묻는 질문", "배송, 교환, 반품에 대해 자주 묻는 질문이에요."),
             "/survey/": ("고객 만족도 설문", "설문은 준비 중이에요."),
             "/events/fall/": ("가을 특가", "가을 특가 상품을 모았어요."),
             "/story/": ("공방 이야기", "가구를 만드는 공방 열두 곳의 이야기예요.")}
    if path in pages:
        return pages[path][0], simple(*pages[path])
    if path == "/events/":
        return "이벤트", ('<h1>이벤트</h1><p>진행 중인 이벤트예요.</p><ul class="evts" style="list-style:none;text-align:center;'
                       'margin-top:220px"><li><a href="/events/fall/">가을 특가 보기</a></li></ul>')
    if path == "/cart/":
        return "장바구니", '<h1>장바구니</h1><p>담긴 상품이 없어요.</p><p><a href="/checkout/">주문하기</a></p>'
    if path == "/login/":
        return "로그인", ('<h1>로그인</h1><form method="post" action="/login/"><label>아이디 <input name="id"></label>'
                       '<label>비밀번호 <input type="password" name="pw" autocomplete="current-password"></label>'
                       '<button>로그인하기</button></form>')
    if path == "/checkout/":
        return "주문서", ('<h1>주문서</h1><form method="post" action="/checkout/"><label>카드 번호 '
                       '<input name="cc" autocomplete="cc-number"></label><button>결제하기</button></form>')
    return None


class H(http.server.BaseHTTPRequestHandler):
    hits: list
    overlays: bool = True
    inject: str = ""     # 모든 HTML 끝(</body> 앞)에 넣을 것(위젯 운영자 <script>, 데모용)
    skin: str | None = None   # 데모 스킨 이름(tests/fixtures/skins/hanbit.css). 기본 없음(평가/테스트 HTML 그대로)

    def log_message(self, *a):
        pass

    def _send(self, code: int, html: str):
        html = SKIN.apply(html, self.skin)
        if self.inject:
            html = html.replace("</body>", self.inject + "</body>", 1)
        b = html.encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.hits.append(("GET", self.path))
        u = urlparse(self.path)
        if u.path == "/robots.txt":
            return self._send(200, "User-agent: *\nAllow: /\n")
        r = route(u.path)
        overlays = self.overlays and parse_qs(u.query).get("overlays") != ["0"]
        if r is None:
            return self._send(404, layout("없는 화면", simple("없는 화면", "주소를 확인해 주세요."), overlays))
        self._send(200, layout(r[0], r[1], overlays))

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, layout("처리됨", simple("처리됨", "보낸 내용을 받았어요."), False))


def serve(port: int = 0, overlays: bool = True, inject: str = "", skin: bool = False):
    """서버를 띄우고 (server, origin)을 돌려준다. 끝나면 srv.shutdown(). inject: 모든 HTML에 넣을 운영자 태그(데모)."""
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("HanbitHandler", (H,), {"hits": hits, "overlays": overlays,
                                                                                           "inject": inject,
                                                                                           "skin": "hanbit" if skin else None}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith("/api/")]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="한빛 리빙 픽스처 (데모: --port 8001 --widget http://127.0.0.1:8765/widget.js)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "0")))
    ap.add_argument("--widget", default="", help="위젯 스크립트 URL. 주면 모든 페이지에 운영자 <script> 태그를 넣음")
    ap.add_argument("--site", default="hanbit-living", help="위젯 data-site 값")
    ap.add_argument("--no-overlays", action="store_true", help="쿠키 배너/설문/이벤트 창을 안 띄움")
    ap.add_argument("--skin", action="store_true", help="데모 스킨(CSS만, DOM 그대로). docs/demo.md §1")
    a = ap.parse_args()
    tag = f'<script src="{escape(a.widget)}" data-site="{escape(a.site)}" async></script>' if a.widget else ""
    s, o = serve(a.port, overlays=not a.no_overlays, inject=tag, skin=a.skin)
    print(o, flush=True)
    threading.Event().wait()
