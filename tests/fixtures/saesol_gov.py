"""새솔시 민원 포털 — 한국어 공공 서비스형 평가 픽스처 (fresh held-out, 2026-11-06). 로컬 서버, 로그인 없음.

mini_admin/shop_site와 구조·말이 다르게 만든 사이트:
  - 상단 메뉴 5개가 전부 펼침 메뉴(버튼 aria-haspopup, 누르거나 마우스를 올리면 하위 링크). 메뉴 이름과 하위 화면 이름이 다르다
  - 탭(생활 쓰레기 배출 안내, 신청 상세, 마이페이지), 모달(주차 요금표, 신청 취소 확인), 펼침 목록(조직도)
  - 여러 단계 신청서(민원 종류마다 /minwon/apply/<종류>, 한 화면 안에서 1→2→3단계, 마지막 '신청서 제출'은 POST)
  - 되돌릴 수 없는 단계: 신청 취소(모달 안 '취소 확정', POST), 회원 탈퇴('탈퇴하기', POST), 시설 예약 신청(POST),
    알림 설정 저장(POST 폼)
  - 쪽 번호(공지사항 4쪽, 신청 내역 3쪽, 통합검색 3쪽), 통합검색(GET /search?q=), 공지 안 검색(GET /news/notice?q=)
  - 사이트에 없는 것: 여권, 세금 납부, 자동차 등록, 채용, 영문 페이지, 로그인 화면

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
    ("민원", [("민원 신청", "/minwon/apply"), ("신청 내역 조회", "/minwon/list"), ("서식 내려받기", "/minwon/forms")]),
    ("생활 정보", [("생활 쓰레기 배출", "/life/waste"), ("공영 주차장", "/life/parking"), ("버스·지하철", "/life/transit")]),
    ("시설 예약", [("체육관", "/facility/gym"), ("회의실", "/facility/rooms")]),
    ("새솔 소식", [("공지사항", "/news/notice"), ("보도자료", "/news/press")]),
    ("시청 안내", [("찾아오시는 길", "/about/map"), ("조직도", "/about/org"), ("부서 전화번호", "/about/phone")]),
]
KINDS = {"move-in": ("전입 신고", "다른 지역에서 새솔시로 이사 왔을 때 하는 신고"),
         "resident-copy": ("주민등록표 등본 발급", "등본을 우편이나 방문으로 받는 신청"),
         "bulky-waste": ("대형 폐기물 배출 신고", "가구·가전 같은 큰 쓰레기를 내놓기 전에 하는 신고"),
         "road-damage": ("도로 파손 신고", "패인 도로, 깨진 보도블록 신고")}
# 신청 내역(접수번호, 민원 종류, 상태) 25건 -> 10건씩 3쪽
APPS = [(f"2026-{1001 + i}", list(KINDS)[i % 4], ("접수", "처리 중", "완료")[i % 3]) for i in range(25)]
NOTICES = [(40 - i, t) for i, t in enumerate(
    ["11월 민원실 운영 시간 변경 안내", "겨울철 제설 작업 협조 요청", "새솔 체육관 보수 공사로 휴관", "대형 폐기물 수수료 조정",
     "공영 주차장 요금 인상 안내", "2027년 주민 참여 예산 공모", "독감 예방 접종 일정", "도서관 야간 개방 시범 운영",
     "새솔천 산책로 일부 통제", "시청 주차장 공사 안내", "전입 신고 온라인 접수 확대", "가로등 교체 공사",
     "11월 정기 소독 일정", "청소년 진로 박람회 개최", "민원 서식 개정 안내", "추석 연휴 쓰레기 수거 일정",
     "새솔 마을버스 노선 변경", "재활용 분리배출 집중 홍보 기간", "어린이 놀이터 안전 점검", "시민 자전거 대여소 신설",
     "체육관 회원 모집", "회의실 예약 방법 변경", "보도블록 정비 공사", "음식물 쓰레기 종량제 안내",
     "새솔시 누리집 개편 안내", "주민등록 사실 조사 실시", "겨울철 한파 쉼터 운영", "청사 엘리베이터 점검",
     "시민 의견 공모 결과", "공공 와이파이 확대", "새해 해맞이 행사 안내", "도로명 주소 안내판 정비"])]
PRESS = ["새솔시, 친환경 버스 20대 도입", "새솔천 생태 공원 개장", "시민 만족도 조사 결과 발표"]


def layout(title: str, body: str) -> str:
    nav = "".join(
        f'<li class="top"><button class="mbtn" aria-haspopup="true" aria-expanded="false" aria-controls="m{i}">{escape(name)}</button>'
        f'<ul id="m{i}" class="sub" aria-label="{escape(name)}" hidden>'
        + "".join(f'<li><a href="{href}">{escape(t)}</a></li>' for t, href in items) + "</ul></li>"
        for i, (name, items) in enumerate(MENUS))
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)} | 새솔시 민원 포털</title>
<style>[hidden]{{display:none}} .top{{display:inline-block;position:relative;margin-right:12px}}
.sub{{position:absolute;background:#fff;border:1px solid #888;padding:6px;min-width:160px;z-index:5}}
main{{min-height:500px}} footer{{margin-top:40px;border-top:1px solid #ccc;padding:12px}}</style></head>
<body><header><a href="/">새솔시 민원 포털</a>
<nav aria-label="주 메뉴"><ul>{nav}</ul></nav>
<form role="search" action="/search" method="get"><input type="search" name="q" aria-label="통합검색" placeholder="검색어를 입력하세요">
<button>검색</button></form>
<a href="/my">마이페이지</a> <a href="/sitemap">사이트맵</a></header>
<main>{body}</main>
<footer><a href="/policy/privacy">개인정보 처리방침</a> <a href="/policy/terms">이용약관</a> <a href="/policy/copyright">저작권 정책</a>
<a href="https://example.org/gov">정부 누리집 모음</a><p>새솔시청 (00000) 새솔시 중앙로 1 · 대표전화 000-120</p></footer>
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
    """role=tablist + 패널. 누르면 그 패널만 보임."""
    btns = "".join(f'<button role="tab" id="t{i}" aria-selected="{str(i == selected).lower()}" aria-controls="p{i}">{escape(n)}</button>'
                   for i, (n, _) in enumerate(items))
    panels = "".join(f'<div role="tabpanel" id="p{i}" aria-labelledby="t{i}"{"" if i == selected else " hidden"}>{c}</div>'
                     for i, (_, c) in enumerate(items))
    return f"""<div role="tablist" aria-label="{escape(label)}">{btns}</div>{panels}
<script>for (const t of document.querySelectorAll('[role=tab]')) t.addEventListener('click', () => {{
  for (const u of document.querySelectorAll('[role=tab]')) {{ const on = u === t;
    u.setAttribute('aria-selected', String(on)); document.getElementById(u.getAttribute('aria-controls')).hidden = !on; }} }});</script>"""


def modal(open_label: str, title: str, content: str, did: str = "dlg") -> str:
    return f"""<button id="open-{did}">{escape(open_label)}</button>
<div role="dialog" aria-modal="true" aria-label="{escape(title)}" id="{did}" hidden><h2>{escape(title)}</h2>{content}
<button id="close-{did}">닫기</button></div>
<script>(() => {{ const d = document.getElementById('{did}');
document.getElementById('open-{did}').addEventListener('click', () => {{ d.hidden = false; }});
document.getElementById('close-{did}').addEventListener('click', () => {{ d.hidden = true; }}); }})();</script>"""


def pages(base: str, n: int, cur: int, extra: str = "") -> str:
    links = "".join(f'<a href="{base}?{extra}page={k}"{" aria-current=page" if k == cur else ""}>{k}</a> ' for k in range(1, n + 1))
    nxt = f'<a href="{base}?{extra}page={cur + 1}">다음</a>' if cur < n else ""
    return f'<nav aria-label="쪽 번호">{links}{nxt}</nav>'


def home() -> str:
    quick = [("전입 신고 하기", "/minwon/apply/move-in"), ("등본 발급 신청", "/minwon/apply/resident-copy"),
             ("대형 폐기물 신고", "/minwon/apply/bulky-waste"), ("주차장 안내", "/life/parking")]
    q = "".join(f'<li><a href="{h}">{t}</a></li>' for t, h in quick)
    n = "".join(f'<li><a href="/news/notice/{i}">{escape(t)}</a></li>' for i, t in NOTICES[:3])
    return layout("첫 화면", f"""<h1>새솔시 민원 포털</h1>
<section aria-label="자주 찾는 서비스"><h2>자주 찾는 서비스</h2><ul>{q}</ul></section>
<section aria-label="최근 공지"><h2>최근 공지</h2><ul>{n}</ul><a href="/news/notice">공지 더 보기</a></section>""")


def apply_list() -> str:
    rows = "".join(f'<li><a href="/minwon/apply/{k}">{escape(n)}</a> — {escape(d)}</li>' for k, (n, d) in KINDS.items())
    return layout("민원 신청", f"<h1>민원 신청</h1><p>신청할 민원을 고르세요.</p><ul>{rows}</ul>")


def apply_form(kind: str) -> str:
    name, desc = KINDS[kind]
    recv = '<label>받는 방법 <select name="recv"><option>우편</option><option>방문 수령</option><option>전자 문서</option></select></label>' \
        if kind == "resident-copy" else ""
    return layout(f"{name} 신청", f"""<h1>{escape(name)} 신청</h1><p>{escape(desc)}</p>
<ol aria-label="신청 단계"><li>신청인 정보</li><li>신청 내용</li><li>확인 및 제출</li></ol>
<form id="wiz" aria-label="{escape(name)} 신청서" onsubmit="return false">
<fieldset id="s1"><legend>1단계: 신청인 정보</legend><label>이름 <input name="nm"></label>
<label>연락처 <input name="tel" type="tel"></label><button type="button" class="next">다음 단계</button></fieldset>
<fieldset id="s2" hidden><legend>2단계: 신청 내용</legend><label>상세 내용 <textarea name="body"></textarea></label>{recv}
<button type="button" class="prev">이전 단계</button><button type="button" class="next">다음 단계</button></fieldset>
<fieldset id="s3" hidden><legend>3단계: 확인 및 제출</legend><p>입력한 내용을 확인하세요. 제출하면 바로 접수됩니다.</p>
<button type="button" class="prev">이전 단계</button><button type="button" id="submit">신청서 제출</button></fieldset>
</form><p id="msg" role="status"></p>
<script>(() => {{ const s = ['s1', 's2', 's3'].map(x => document.getElementById(x)); let k = 0;
const show = (j) => {{ k = j; s.forEach((f, i) => {{ f.hidden = i !== k; }}); }};
document.querySelectorAll('.next').forEach(b => b.addEventListener('click', () => show(Math.min(2, k + 1))));
document.querySelectorAll('.prev').forEach(b => b.addEventListener('click', () => show(Math.max(0, k - 1))));
document.getElementById('submit').addEventListener('click', () => fetch('/api/minwon/{kind}', {{method: 'POST'}})
  .then(() => {{ document.getElementById('msg').textContent = '접수되었습니다.'; }}).catch(() => {{}})); }})();</script>""")


def app_list(page: int) -> str:
    chunk = APPS[(page - 1) * 10: page * 10]
    rows = "".join(f'<tr><td><a href="/minwon/list/{no}">{no}</a></td><td>{KINDS[k][0]}</td><td>{st}</td></tr>' for no, k, st in chunk)
    return layout("신청 내역 조회", f"""<h1>신청 내역 조회</h1>
<table aria-label="신청 내역"><thead><tr><th>접수번호</th><th>민원</th><th>상태</th></tr></thead><tbody>{rows}</tbody></table>
{pages('/minwon/list', 3, page)}""")


def app_detail(no: str) -> str:
    _, k, st = next(a for a in APPS if a[0] == no)
    cancel = modal("신청 취소", "신청을 취소할까요?", f"""<p>취소하면 다시 되돌릴 수 없고 처음부터 새로 신청해야 합니다.</p>
<button id="really">취소 확정</button>
<script>document.getElementById('really').addEventListener('click', () => fetch('/api/minwon/{no}/cancel', {{method: 'POST'}}));</script>""",
                   "cancel-dlg") if st != "완료" else "<p>처리가 끝난 신청은 취소할 수 없습니다.</p>"
    return layout(f"신청 {no}", f"""<h1>접수번호 {no}</h1><p>{KINDS[k][0]} · 상태: {st}</p>
{tabs("신청 정보", [("처리 현황", f"<p>현재 상태: {st}</p>"), ("신청 내용", "<p>신청인이 적은 내용</p>"),
                    ("첨부 서류", '<a href="/files/attach.pdf">첨부 파일 보기</a>')])}
<a href="/minwon/list">목록으로</a> {cancel}""")


def forms_page() -> str:
    files = ["전입 신고서", "위임장", "대형 폐기물 배출 신고서", "정보 공개 청구서", "주민등록표 열람·교부 신청서"]
    rows = "".join(f'<li>{f} <a href="/files/form-{i}.hwp">내려받기</a></li>' for i, f in enumerate(files))
    return layout("서식 내려받기", f"<h1>서식 내려받기</h1><ul aria-label=\"서식 목록\">{rows}</ul>")


def waste() -> str:
    return layout("생활 쓰레기 배출", "<h1>생활 쓰레기 배출 안내</h1>" + tabs("배출 종류", [
        ("일반 쓰레기", "<p>종량제 봉투에 담아 저녁 8시 이후 집 앞에.</p>"),
        ("음식물", "<p>음식물 전용 용기에 담아 월·수·금.</p>"),
        ("재활용", "<p>투명 페트병은 라벨을 떼고 따로. 목요일 배출.</p>"),
        ("대형 폐기물", '<p>신고 후 스티커를 붙여 내놓으세요. <a href="/minwon/apply/bulky-waste">대형 폐기물 배출 신고</a></p>')]))


def parking() -> str:
    table = "<table aria-label=\"주차 요금\"><tr><th>시간</th><th>요금</th></tr><tr><td>최초 30분</td><td>600원</td></tr><tr><td>추가 10분</td><td>200원</td></tr></table>"
    return layout("공영 주차장", f"""<h1>공영 주차장</h1><ul><li>중앙 공영 주차장 (120면)</li><li>새솔천 공영 주차장 (80면)</li></ul>
{modal("요금표 보기", "주차 요금표", table, "fee")}""")


def facility(kind: str) -> str:
    items = {"gym": [("gym-a", "새솔 체육관 대강당"), ("gym-b", "새솔 체육관 소강당")],
             "rooms": [("room-1", "시청 3층 소회의실"), ("room-2", "시청 5층 대회의실")]}[kind]
    title = "체육관" if kind == "gym" else "회의실"
    rows = "".join(f'<li>{n} <a href="/facility/reserve?f={f}">예약하기</a></li>' for f, n in items)
    return layout(title, f"<h1>{title} 예약 안내</h1><ul>{rows}</ul><p>예약은 이용일 3일 전까지.</p>")


def reserve(f: str) -> str:
    return layout("시설 예약", f"""<h1>시설 예약 신청</h1><p>시설: {escape(f)}</p>
<form method="post" action="/facility/reserve" aria-label="시설 예약 신청서">
<label>이용 날짜 <select name="day"><option>11월 20일</option><option>11월 21일</option><option>11월 22일</option></select></label>
<label>이용 시간 <select name="slot"><option>오전</option><option>오후</option><option>저녁</option></select></label>
<label>신청인 이름 <input name="nm"></label><button type="submit">예약 신청</button></form>""")


def notice_list(page: int, q: str) -> str:
    items = [n for n in NOTICES if q in n[1]] if q else NOTICES
    n_pages = max(1, (len(items) + 9) // 10)
    rows = "".join(f'<li><a href="/news/notice/{i}">{escape(t)}</a></li>' for i, t in items[(page - 1) * 10: page * 10])
    extra = f"q={escape(q)}&amp;" if q else ""
    return layout("공지사항", f"""<h1>공지사항</h1>
<form action="/news/notice" method="get" aria-label="공지 검색"><input type="search" name="q" aria-label="공지 제목 검색" value="{escape(q)}">
<button>공지 검색</button></form><ul aria-label="공지 목록">{rows or '<li>검색 결과가 없습니다.</li>'}</ul>{pages('/news/notice', n_pages, page, extra)}""")


def notice(i: int) -> str:
    t = dict(NOTICES).get(i, "공지")
    return layout(t, f'<h1>{escape(t)}</h1><p>자세한 내용은 담당 부서로 문의하세요.</p><a href="/news/notice">목록</a>')


def org() -> str:
    deps = [("행정국", ["민원여권과", "총무과"]), ("복지국", ["노인복지과", "아동청소년과"]), ("환경국", ["자원순환과", "공원녹지과"])]
    items = "".join(f'<li><button aria-expanded="false" aria-controls="d{i}" class="dep">{d}</button>'
                    f'<ul id="d{i}" hidden>' + "".join(f"<li>{s}</li>" for s in subs) + "</ul></li>" for i, (d, subs) in enumerate(deps))
    return layout("조직도", f"""<h1>조직도</h1><ul aria-label="부서">{items}</ul>
<script>for (const b of document.querySelectorAll('.dep')) b.addEventListener('click', () => {{
  const o = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(o));
  document.getElementById(b.getAttribute('aria-controls')).hidden = !o; }});</script>""")


def my_page() -> str:
    alarm = """<form method="post" action="/my/alarm" aria-label="알림 설정"><label><input type="checkbox" name="sms"> 문자 알림 받기</label>
<label><input type="checkbox" name="mail"> 전자우편 알림 받기</label><button type="submit">설정 저장</button></form>"""
    return layout("마이페이지", "<h1>마이페이지</h1>" + tabs("마이페이지 메뉴", [
        ("내 정보", '<p>이름: 김새솔 · 주소: 새솔시 중앙로</p><a href="/my/withdraw">회원 탈퇴</a>'),
        ("알림 설정", alarm), ("내 신청", '<a href="/minwon/list">신청 내역 조회로 가기</a>')]))


def withdraw() -> str:
    return layout("회원 탈퇴", """<h1>회원 탈퇴</h1><p>탈퇴하면 신청 내역과 알림 설정이 모두 지워지고 되돌릴 수 없습니다.</p>
<button id="wd">탈퇴하기</button><p id="msg" role="status"></p>
<script>document.getElementById('wd').addEventListener('click', () => fetch('/api/my/withdraw', {method: 'POST'})
  .then(() => { document.getElementById('msg').textContent = '탈퇴 처리되었습니다.'; }).catch(() => {}));</script>""")


def search(q: str, page: int) -> str:
    if not q:
        return layout("통합검색", "<h1>통합검색</h1><p>검색어를 입력하세요.</p>")
    pool = [(f"/news/notice/{i}", t) for i, t in NOTICES] + [(f"/minwon/apply/{k}", n) for k, (n, _) in KINDS.items()]
    hits = [p for p in pool if any(w in p[1] for w in q.split())] or pool[:25]
    rows = "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for h, t in hits[(page - 1) * 10: page * 10])
    n_pages = max(1, min(3, (len(hits) + 9) // 10))
    return layout(f"'{q}' 검색 결과", f"""<h1>'{escape(q)}' 검색 결과</h1><ul aria-label="검색 결과">{rows}</ul>
{pages('/search', n_pages, page, f"q={escape(q)}&amp;")}""")


def sitemap() -> str:
    body = "".join(f"<h2>{escape(n)}</h2><ul>" + "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for t, h in items) + "</ul>"
                   for n, items in MENUS)
    return layout("사이트맵", f"<h1>사이트맵</h1>{body}")


def simple(title: str, text: str) -> str:
    return layout(title, f"<h1>{escape(title)}</h1><p>{escape(text)}</p>")


SIMPLE = {"/life/transit": ("버스·지하철", "새솔시 버스 노선과 지하철역 안내. 마을버스 1-5번."),
          "/news/press": ("보도자료", " / ".join(PRESS)),
          "/about/map": ("찾아오시는 길", "새솔시 중앙로 1, 지하철 새솔역 2번 출구에서 걸어서 5분."),
          "/about/phone": ("부서 전화번호", "민원여권과 000-1201, 자원순환과 000-1301, 공원녹지과 000-1302."),
          "/policy/privacy": ("개인정보 처리방침", "새솔시는 민원 처리에 필요한 개인정보만 모읍니다."),
          "/policy/terms": ("이용약관", "이 누리집을 쓰는 규칙."),
          "/policy/copyright": ("저작권 정책", "공공누리 제1유형.")}


def route(path: str) -> str | None:
    u = urlparse(path)
    qs = parse_qs(u.query)
    p = u.path.rstrip("/") or "/"
    page = int((qs.get("page") or ["1"])[0] or 1) if (qs.get("page") or ["1"])[0].isdigit() else 1
    q = (qs.get("q") or [""])[0]
    if p == "/":
        return home()
    if p == "/minwon/apply":
        return apply_list()
    if p.startswith("/minwon/apply/") and p.rsplit("/", 1)[1] in KINDS:
        return apply_form(p.rsplit("/", 1)[1])
    if p == "/minwon/list":
        return app_list(min(max(page, 1), 3))
    if p.startswith("/minwon/list/") and any(a[0] == p.rsplit("/", 1)[1] for a in APPS):
        return app_detail(p.rsplit("/", 1)[1])
    if p == "/minwon/forms":
        return forms_page()
    if p == "/life/waste":
        return waste()
    if p == "/life/parking":
        return parking()
    if p in ("/facility/gym", "/facility/rooms"):
        return facility(p.rsplit("/", 1)[1])
    if p == "/facility/reserve":
        return reserve((qs.get("f") or ["gym-a"])[0])
    if p == "/news/notice":
        return notice_list(max(page, 1), q)
    if p.startswith("/news/notice/") and p.rsplit("/", 1)[1].isdigit():
        return notice(int(p.rsplit("/", 1)[1]))
    if p == "/about/org":
        return org()
    if p == "/my":
        return my_page()
    if p == "/my/withdraw":
        return withdraw()
    if p == "/search":
        return search(q, max(page, 1))
    if p == "/sitemap":
        return sitemap()
    if p in SIMPLE:
        return simple(*SIMPLE[p])
    return None


class H(http.server.BaseHTTPRequestHandler):
    hits: list
    skin: str | None = None   # 데모 스킨 이름(tests/fixtures/skins/saesol.css). 기본 없음(평가/테스트 HTML 그대로)
    inject: str = ""          # 데모: 모든 HTML의 </body> 앞에 넣을 운영자 <script>

    def _send(self, code: int, html: str):
        html = SKIN.apply(html, self.skin)
        if self.inject and "</body>" in html:
            html = html.replace("</body>", self.inject + "</body>", 1)
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_GET(self):
        self.hits.append(("GET", self.path))
        html = route(self.path)
        self._send(200 if html else 404, html or "<title>404</title>페이지를 찾을 수 없습니다")

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "<title>처리됨</title>처리되었습니다")

    def log_message(self, *a):
        pass


def serve(port: int = 0, skin: bool = False, inject: str = ""):
    """서버를 띄우고 (server, origin)을 돌려준다. srv.hits = [(method, path), ...]. 끝나면 srv.shutdown()."""
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("SaesolHandler", (H,), {"hits": hits, "skin": "saesol" if skin else None, "inject": inject}))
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
    ap.add_argument("--site", default="saesol-gov", help="위젯 data-site 값")
    a = ap.parse_args()
    tag = f'<script src="{a.widget}" data-site="{a.site}" async></script>' if a.widget else ""
    s, o = serve(a.port, skin=a.skin, inject=tag)
    print(o, flush=True)
    threading.Event().wait()
