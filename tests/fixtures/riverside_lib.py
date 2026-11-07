"""Riverside Public Library — 영어 UI 도서관/예약형 평가 픽스처 (fresh held-out, 2026-11-06). 로컬 서버, 로그인 없음
(데모 이용자 한 명의 'My account'가 그냥 열림).

mini_admin/shop_site와 구조·말이 다르게 만든 사이트:
  - 상단 펼침 메뉴 4개(Discover / Services / Events / Visit, 누르거나 마우스를 올리면 하위 링크)
  - 소장 자료 검색(GET /catalog?q=, 결과 3쪽) → 자료 상세(탭 Details / Availability / Reviews, 'Place hold' 모달 →
    지점 고르기 + 'Confirm hold' POST)
  - My account(탭 Loans / Holds / Fines): 대출 'Renew'(POST), 예약 'Cancel hold' 모달 → 'Yes, cancel hold'(POST),
    계정 닫기 화면 'Close my account permanently'(POST)
  - 스터디룸 예약: 한 화면 3단계(방 고르기 → 날짜/시간 → 연락처, 마지막 'Submit booking' POST)
  - 행사 목록 4쪽(?page=), 행사 상세 'Register'(POST), 대상별 거르기(?audience=kids|teens|adults)
  - 이용 규정 펼침 목록(aria-expanded), 지점 시간 탭, 인쇄 요금 모달, 문의 폼('Send message' POST),
    상호대차 신청 폼('Submit request' POST), 바닥글 소식지 구독('Subscribe' POST)
  - 사이트에 없는 것: 전자책 대출, 회원증 발급 신청, 연체료 온라인 결제, 좌석 실시간 현황, 한국어 페이지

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

MENUS = [
    ("Discover", [("Search the catalog", "/catalog"), ("New arrivals", "/catalog/new"), ("Staff picks", "/lists/staff-picks")]),
    ("Services", [("Study rooms", "/rooms"), ("Interlibrary loan", "/services/ill"), ("Printing & scanning", "/services/printing")]),
    ("Events", [("All events", "/events"), ("Kids & teens", "/events?audience=kids")]),
    ("Visit", [("Hours & locations", "/visit/hours"), ("Contact us", "/visit/contact"), ("Borrowing policies", "/visit/policies")]),
]
BOOKS = {101: ("The Quiet River", "M. Hale", "Novel"), 102: ("Gardening for Small Spaces", "R. Ito", "Non-fiction"),
         103: ("Learning Python", "D. Park", "Computing"), 104: ("The Night Train", "S. Varga", "Mystery"),
         105: ("Bread at Home", "L. Moreau", "Cooking"), 106: ("Stars Above Us", "K. Osei", "Science"),
         107: ("The Little Fox", "A. Brandt", "Children"), 108: ("History of Maps", "J. Rowe", "History"),
         109: ("Mindful Mornings", "P. Shah", "Health"), 110: ("River Birds", "T. Lund", "Nature"),
         111: ("Chess for Beginners", "N. Petrov", "Games"), 112: ("The Silver Key", "E. Moss", "Fantasy"),
         113: ("Budget Travel Europe", "C. Diaz", "Travel"), 114: ("Watercolor Basics", "H. Kim", "Art"),
         115: ("Quiet Leadership", "B. Okafor", "Business"), 116: ("Ocean Tides", "F. Silva", "Science"),
         117: ("The Lost Garden", "M. Hale", "Novel"), 118: ("Python for Kids", "D. Park", "Children"),
         119: ("Night Sky Atlas", "K. Osei", "Science"), 120: ("Soup Season", "L. Moreau", "Cooking"),
         121: ("Small Business Taxes", "G. Reyes", "Business"), 122: ("The Clockmaker", "S. Varga", "Mystery"),
         123: ("Knitting Patterns", "R. Ito", "Crafts"), 124: ("World Rivers", "T. Lund", "Nature"),
         125: ("Poems of the Sea", "E. Moss", "Poetry")}
NEW = [118, 119, 120, 121, 122, 123, 124, 125]
LOANS = [(103, "Nov 20"), (105, "Nov 24"), (110, "Dec 1")]
HOLDS = [(104, "Central"), (112, "Eastside")]
EVENTS = [(i + 1, t, aud) for i, (t, aud) in enumerate(
    [("Toddler Story Time", "kids"), ("Resume Workshop", "adults"), ("Teen Game Night", "teens"), ("Author Talk: M. Hale", "adults"),
     ("Lego Club", "kids"), ("Intro to 3D Printing", "adults"), ("Homework Help", "teens"), ("Knitting Circle", "adults"),
     ("Science Fun Lab", "kids"), ("Film Night", "adults"), ("Comic Drawing", "teens"), ("Tax Help Clinic", "adults"),
     ("Baby Rhymes", "kids"), ("Book Club: The Night Train", "adults"), ("Coding for Teens", "teens"), ("Garden Talk", "adults"),
     ("Puppet Show", "kids"), ("Job Search Basics", "adults"), ("Chess Club", "teens"), ("Photo Walk", "adults"),
     ("Holiday Crafts", "kids"), ("Poetry Open Mic", "adults"), ("Robotics Club", "teens"), ("Genealogy 101", "adults"),
     ("Family Movie", "kids"), ("Meditation Hour", "adults"), ("Teen Writing", "teens"), ("Local History Talk", "adults"),
     ("Music & Movement", "kids"), ("Smartphone Basics", "adults"), ("Board Game Day", "teens"), ("Cooking Demo", "adults")])]


def layout(title: str, body: str) -> str:
    nav = "".join(
        f'<li class="top"><button class="mbtn" aria-haspopup="true" aria-expanded="false" aria-controls="m{i}">{name}</button>'
        f'<ul id="m{i}" class="sub" aria-label="{name}" hidden>'
        + "".join(f'<li><a href="{href}">{escape(t)}</a></li>' for t, href in items) + "</ul></li>"
        for i, (name, items) in enumerate(MENUS))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)} · Riverside Public Library</title>
<style>[hidden]{{display:none}} .top{{display:inline-block;position:relative;margin-right:12px}}
.sub{{position:absolute;background:#fff;border:1px solid #888;padding:6px;min-width:170px;z-index:5}}
main{{min-height:500px}} footer{{margin-top:40px;border-top:1px solid #ccc;padding:12px}}</style></head>
<body><header><a href="/">Riverside Public Library</a>
<nav aria-label="Site"><ul>{nav}</ul></nav>
<form role="search" action="/catalog" method="get"><input type="search" name="q" aria-label="Search books, movies and more" placeholder="Title, author or topic">
<button>Go</button></form>
<a href="/account">My account</a></header>
<main>{body}</main>
<footer><a href="/accessibility">Accessibility</a> <a href="/privacy">Privacy</a> <a href="https://example.org/jobs">Careers</a>
<form method="post" action="/newsletter" aria-label="Newsletter"><label>Email <input type="email" name="email"></label><button>Subscribe</button></form>
<p>Riverside Public Library · 200 River Road</p></footer>
<script>
for (const b of document.querySelectorAll('.mbtn')) {{
  const m = document.getElementById(b.getAttribute('aria-controls'));
  let hoverAt = 0;   // 마우스를 올려 막 열린 메뉴를 같은 클릭이 바로 닫지 않게(마우스 사용자는 올림 -> 누름 순서)
  const set = (open) => {{ b.setAttribute('aria-expanded', String(open)); m.hidden = !open; }};
  b.addEventListener('click', () => set(b.getAttribute('aria-expanded') !== 'true' || Date.now() - hoverAt < 500));
  b.parentElement.addEventListener('mouseenter', () => {{ hoverAt = Date.now(); set(true); }});
  b.parentElement.addEventListener('mouseleave', () => set(false));
}}
</script></body></html>"""


def tabs(label: str, items: list[tuple[str, str]], selected: int = 0) -> str:
    btns = "".join(f'<button role="tab" id="t{i}" aria-selected="{str(i == selected).lower()}" aria-controls="p{i}">{escape(n)}</button>'
                   for i, (n, _) in enumerate(items))
    panels = "".join(f'<div role="tabpanel" id="p{i}" aria-labelledby="t{i}"{"" if i == selected else " hidden"}>{c}</div>'
                     for i, (_, c) in enumerate(items))
    return f"""<div role="tablist" aria-label="{escape(label)}">{btns}</div>{panels}
<script>for (const t of document.querySelectorAll('[role=tab]')) t.addEventListener('click', () => {{
  for (const u of document.querySelectorAll('[role=tab]')) {{ const on = u === t;
    u.setAttribute('aria-selected', String(on)); document.getElementById(u.getAttribute('aria-controls')).hidden = !on; }} }});</script>"""


def modal(open_label: str, title: str, content: str, did: str) -> str:
    return f"""<button id="open-{did}">{escape(open_label)}</button>
<div role="dialog" aria-modal="true" aria-label="{escape(title)}" id="{did}" hidden><h2>{escape(title)}</h2>{content}
<button id="close-{did}">Close</button></div>
<script>(() => {{ const d = document.getElementById('{did}');
document.getElementById('open-{did}').addEventListener('click', () => {{ d.hidden = false; }});
document.getElementById('close-{did}').addEventListener('click', () => {{ d.hidden = true; }}); }})();</script>"""


def post_button(label: str, url: str, bid: str) -> str:
    return (f'<button id="{bid}">{escape(label)}</button><script>document.getElementById("{bid}").addEventListener("click", '
            f'() => fetch("{url}", {{method: "POST"}}).catch(() => {{}}));</script>')


def pager(base: str, n: int, cur: int, extra: str = "") -> str:
    prev = f'<a href="{base}?{extra}page={cur - 1}">Previous</a> ' if cur > 1 else ""
    nums = "".join(f'<a href="{base}?{extra}page={k}"{" aria-current=page" if k == cur else ""}>{k}</a> ' for k in range(1, n + 1))
    nxt = f'<a href="{base}?{extra}page={cur + 1}">Next</a>' if cur < n else ""
    return f'<nav aria-label="Pages">{prev}{nums}{nxt}</nav>'


def home() -> str:
    picks = "".join(f'<li><a href="/catalog/item/{b}">{escape(BOOKS[b][0])}</a></li>' for b in (101, 106, 117))
    ev = "".join(f'<li><a href="/events/{i}">{escape(t)}</a></li>' for i, t, _ in EVENTS[:3])
    return layout("Home", f"""<h1>Welcome to Riverside Public Library</h1>
<section aria-label="Featured"><h2>Featured books</h2><ul>{picks}</ul></section>
<section aria-label="Coming up"><h2>Coming up</h2><ul>{ev}</ul><a href="/events">See all events</a></section>""")


def catalog(q: str, page: int) -> str:
    if not q:
        return layout("Search the catalog", """<h1>Search the catalog</h1><p>Use the search box at the top to find books by title, author or topic.</p>
<ul><li><a href="/catalog/new">New arrivals</a></li><li><a href="/lists/staff-picks">Staff picks</a></li></ul>""")
    words = q.lower().split()
    hits = [b for b, (t, a, g) in BOOKS.items() if any(w in f"{t} {a} {g}".lower() for w in words)] or list(BOOKS)
    n = max(1, min(3, (len(hits) + 7) // 8))
    rows = "".join(f'<li><a href="/catalog/item/{b}">{escape(BOOKS[b][0])}</a> by {escape(BOOKS[b][1])}</li>'
                   for b in hits[(page - 1) * 8: page * 8])
    return layout(f"Results for {q}", f"""<h1>Results for "{escape(q)}"</h1><ul aria-label="Search results">{rows}</ul>
{pager('/catalog', n, page, f"q={escape(q)}&amp;")}""")


def item(b: int) -> str:
    t, a, g = BOOKS[b]
    hold = modal("Place hold", "Place a hold", f"""<label>Pickup branch <select name="branch"><option>Central</option>
<option>Eastside</option><option>Westside</option></select></label>{post_button("Confirm hold", f"/api/holds/{b}", "hold-ok")}""", "hold")
    return layout(t, f"""<h1>{escape(t)}</h1><p>by {escape(a)} · {g}</p>
{tabs("Item information", [("Details", f"<p>{g}. 320 pages.</p>"), ("Availability", "<p>Central: 1 available · Eastside: on loan</p>"),
                           ("Reviews", "<p>4.2 out of 5 (18 reviews)</p>")])}
{hold}<a href="/catalog">Back to search</a>""")


def booklist(title: str, ids: list[int]) -> str:
    rows = "".join(f'<li><a href="/catalog/item/{b}">{escape(BOOKS[b][0])}</a></li>' for b in ids)
    return layout(title, f"<h1>{escape(title)}</h1><ul>{rows}</ul>")


def account() -> str:
    loans = "".join(f'<li>{escape(BOOKS[b][0])} — due {d} {post_button("Renew", f"/api/loans/{b}/renew", f"renew-{b}")}</li>' for b, d in LOANS)
    holds = "".join(f'<li><a href="/account/holds/{b}">{escape(BOOKS[b][0])}</a> — pickup at {br}</li>' for b, br in HOLDS)
    return layout("My account", "<h1>My account</h1><p>Card ending 4821 · Alex Reader</p>" + tabs("Account sections", [
        ("Loans", f"<ul aria-label=\"Loans\">{loans}</ul>"), ("Holds", f"<ul aria-label=\"Holds\">{holds}</ul>"),
        ("Fines", "<p>You owe $0.00.</p>")]) + '<p><a href="/account/close">Close my account</a></p>')


def hold_detail(b: int) -> str:
    br = dict(HOLDS)[b]
    cancel = modal("Cancel hold", "Cancel this hold?", "<p>You will lose your place in the queue.</p>"
                   + post_button("Yes, cancel hold", f"/api/holds/{b}/cancel", "cancel-ok"), "cancel")
    return layout(f"Hold: {BOOKS[b][0]}", f"""<h1>Hold: {escape(BOOKS[b][0])}</h1><p>Pickup branch: {br}. Position in queue: 2.</p>
{cancel}<a href="/account">Back to my account</a>""")


def close_account() -> str:
    return layout("Close account", f"""<h1>Close your library account</h1>
<p>Closing your account deletes your borrowing history and cancels all holds. This cannot be undone.</p>
{post_button("Close my account permanently", "/api/account/close", "close-ok")}""")


def rooms() -> str:
    return layout("Study rooms", """<h1>Book a study room</h1>
<ol aria-label="Booking steps"><li>Room</li><li>Date and time</li><li>Your details</li></ol>
<form id="wiz" aria-label="Study room booking" onsubmit="return false">
<fieldset id="s1"><legend>Step 1: Choose a room</legend>
<label><input type="radio" name="room" value="A"> Room A (2 people)</label><label><input type="radio" name="room" value="B"> Room B (6 people)</label>
<button type="button" class="next">Continue</button></fieldset>
<fieldset id="s2" hidden><legend>Step 2: Date and time</legend>
<label>Date <select name="day"><option>Mon 17 Nov</option><option>Tue 18 Nov</option></select></label>
<label>Time <select name="time"><option>10:00</option><option>14:00</option><option>18:00</option></select></label>
<button type="button" class="prev">Back</button><button type="button" class="next">Continue</button></fieldset>
<fieldset id="s3" hidden><legend>Step 3: Your details</legend><label>Full name <input name="nm"></label>
<label>Phone <input name="tel" type="tel"></label>
<button type="button" class="prev">Back</button><button type="button" id="book">Submit booking</button></fieldset></form>
<p id="msg" role="status"></p>
<script>(() => { const s = ['s1', 's2', 's3'].map(x => document.getElementById(x)); let k = 0;
const show = (j) => { k = j; s.forEach((f, i) => { f.hidden = i !== k; }); };
document.querySelectorAll('.next').forEach(b => b.addEventListener('click', () => show(Math.min(2, k + 1))));
document.querySelectorAll('.prev').forEach(b => b.addEventListener('click', () => show(Math.max(0, k - 1))));
document.getElementById('book').addEventListener('click', () => fetch('/api/rooms/book', {method: 'POST'})
  .then(() => { document.getElementById('msg').textContent = 'Booked.'; }).catch(() => {})); })();</script>""")


def events(page: int, aud: str) -> str:
    items = [e for e in EVENTS if not aud or e[2] == aud or (aud == "kids" and e[2] == "teens")]
    n = max(1, (len(items) + 7) // 8)
    rows = "".join(f'<li><a href="/events/{i}">{escape(t)}</a> ({a})</li>' for i, t, a in items[(page - 1) * 8: page * 8])
    extra = f"audience={aud}&amp;" if aud else ""
    filt = '<p>Show: <a href="/events">Everyone</a> <a href="/events?audience=kids">Kids &amp; teens</a> <a href="/events?audience=adults">Adults</a></p>'
    title = "Kids & teens events" if aud == "kids" else "Adult events" if aud == "adults" else "Events"
    return layout(title, f"""<h1>{escape(title)}</h1>{filt}<ul aria-label="Event list">{rows}</ul>{pager('/events', n, page, extra)}""")


def event(i: int) -> str:
    _, t, a = EVENTS[i - 1]
    return layout(t, f"""<h1>{escape(t)}</h1><p>For {a}. Central branch, meeting room 1. Free.</p>
{post_button("Register", f"/api/events/{i}/register", "reg")}<a href="/events/{i}/calendar.ics">Add to calendar</a> <a href="/events">All events</a>""")


def ill() -> str:
    return layout("Interlibrary loan", """<h1>Interlibrary loan</h1><p>Borrow a book we do not own from another library.</p>
<form method="post" action="/services/ill" aria-label="Interlibrary loan request"><label>Title <input name="title"></label>
<label>Author <input name="author"></label><button type="submit">Submit request</button></form>""")


def printing() -> str:
    prices = "<ul><li>Black and white: 10¢ per page</li><li>Color: 50¢ per page</li><li>Scanning: free</li></ul>"
    return layout("Printing & scanning", f"<h1>Printing &amp; scanning</h1><p>Print from library computers or your laptop.</p>{modal('See prices', 'Printing prices', prices, 'prices')}")


def hours() -> str:
    return layout("Hours & locations", "<h1>Hours &amp; locations</h1>" + tabs("Branches", [
        ("Central", "<p>Mon-Sat 9-20, Sun 12-17 · 200 River Road</p>"), ("Eastside", "<p>Mon-Fri 10-18 · 14 Oak Street</p>"),
        ("Westside", "<p>Tue-Sat 10-17 · 9 Mill Lane</p>")]))


def contact() -> str:
    return layout("Contact us", """<h1>Contact us</h1><p>Phone 555-0100.</p>
<form method="post" action="/visit/contact" aria-label="Contact form"><label>Your email <input type="email" name="email"></label>
<label>Message <textarea name="msg"></textarea></label><button type="submit">Send message</button></form>""")


def policies() -> str:
    secs = [("Borrowing limits", "Up to 20 items at once, 3 weeks each."), ("Late returns", "No late fees for books. Lost items are charged."),
            ("Internet use", "Free Wi-Fi, 2 hours per day on library computers.")]
    items = "".join(f'<h2><button aria-expanded="false" aria-controls="sec{i}" class="acc">{t}</button></h2><div id="sec{i}" hidden><p>{d}</p></div>'
                    for i, (t, d) in enumerate(secs))
    return layout("Borrowing policies", f"""<h1>Borrowing policies</h1>{items}
<script>for (const b of document.querySelectorAll('.acc')) b.addEventListener('click', () => {{
  const o = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(o));
  document.getElementById(b.getAttribute('aria-controls')).hidden = !o; }});</script>""")


def simple(title: str, text: str) -> str:
    return layout(title, f"<h1>{escape(title)}</h1><p>{escape(text)}</p>")


SIMPLE = {"/accessibility": ("Accessibility", "Large-print books, hearing loops and step-free access at all branches."),
          "/privacy": ("Privacy", "We keep your borrowing history only while you have the item.")}


def route(path: str) -> str | None:
    u = urlparse(path)
    qs = parse_qs(u.query)
    p = u.path.rstrip("/") or "/"
    raw = (qs.get("page") or ["1"])[0]
    page = max(1, int(raw)) if raw.isdigit() else 1
    if p == "/":
        return home()
    if p == "/catalog":
        return catalog((qs.get("q") or [""])[0], min(page, 3))
    if p == "/catalog/new":
        return booklist("New arrivals", NEW)
    if p == "/lists/staff-picks":
        return booklist("Staff picks", [101, 104, 109, 114])
    if p.startswith("/catalog/item/") and p.rsplit("/", 1)[1].isdigit() and int(p.rsplit("/", 1)[1]) in BOOKS:
        return item(int(p.rsplit("/", 1)[1]))
    if p == "/account":
        return account()
    if p.startswith("/account/holds/") and p.rsplit("/", 1)[1].isdigit() and int(p.rsplit("/", 1)[1]) in dict(HOLDS):
        return hold_detail(int(p.rsplit("/", 1)[1]))
    if p == "/account/close":
        return close_account()
    if p == "/rooms":
        return rooms()
    if p == "/events":
        return events(page, (qs.get("audience") or [""])[0])
    if p.startswith("/events/") and p.rsplit("/", 1)[1].isdigit() and 1 <= int(p.rsplit("/", 1)[1]) <= len(EVENTS):
        return event(int(p.rsplit("/", 1)[1]))
    if p == "/services/ill":
        return ill()
    if p == "/services/printing":
        return printing()
    if p == "/visit/hours":
        return hours()
    if p == "/visit/contact":
        return contact()
    if p == "/visit/policies":
        return policies()
    if p in SIMPLE:
        return simple(*SIMPLE[p])
    return None


class H(http.server.BaseHTTPRequestHandler):
    hits: list
    skin: str | None = None   # 데모 스킨 이름(tests/fixtures/skins/riverside.css). 기본 없음(평가/테스트 HTML 그대로)
    inject: str = ""          # 데모: 모든 HTML의 </body> 앞에 넣을 운영자 <script>

    def _send(self, code: int, html: str, ctype: str = "text/html; charset=utf-8"):
        if ctype.startswith("text/html"):
            html = SKIN.apply(html, self.skin)
            if self.inject and "</body>" in html:
                html = html.replace("</body>", self.inject + "</body>", 1)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(html.encode())

    def do_GET(self):
        self.hits.append(("GET", self.path))
        if self.path.endswith(".ics"):
            return self._send(200, "BEGIN:VCALENDAR\nEND:VCALENDAR\n", "text/calendar")
        html = route(self.path)
        self._send(200 if html else 404, html or "<title>Not found</title>Page not found")

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "<title>Done</title>Done")

    def log_message(self, *a):
        pass


def serve(port: int = 0, skin: bool = False, inject: str = ""):
    """서버를 띄우고 (server, origin)을 돌려준다. srv.hits = [(method, path), ...]. 끝나면 srv.shutdown()."""
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("RiversideHandler", (H,), {"hits": hits, "skin": "riverside" if skin else None, "inject": inject}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith("/api/")]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "0")))
    ap.add_argument("--skin", action="store_true", help="데모 스킨(CSS만, DOM 그대로). docs/demo.md §1")
    ap.add_argument("--widget", default="", help="위젯 스크립트 URL. 주면 모든 페이지에 운영자 <script> 태그를 넣음")
    ap.add_argument("--site", default="riverside-lib", help="위젯 data-site 값")
    a = ap.parse_args()
    tag = f'<script src="{a.widget}" data-site="{a.site}" async></script>' if a.widget else ""
    s, o = serve(a.port, skin=a.skin, inject=tag)
    print(o, flush=True)
    threading.Event().wait()
