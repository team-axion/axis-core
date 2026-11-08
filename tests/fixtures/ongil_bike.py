"""온길 자전거 — 가람시 공공자전거(대여소·이용권·단체 대여) 한국어 평가 픽스처 (fresh5 held-out, 2026-11-09). 로컬 서버, 로그인 없음
(데모 회원 한 명의 'MY'가 그냥 열림). 빌더 규칙 튜닝과 예전 split(fresh~fresh4)에 한 번도 안 쓴 사이트.

saesol/riverside/hanbit와 구조·말이 다르게 만든 사이트:
  - 머리글은 펼침 메뉴가 아니라 그냥 링크 5개(이용권 / 대여소 / 단체 대여 / 이용 안내 / 고객센터) + 영어 바로가기(NOTICE / FAQ / MY)
  - 구역마다 왼쪽 하위 메뉴(aside > nav, 지금 화면은 aria-current=page)
  - 대여소 찾기: GET /stations?q=&gu=&page= (이름 검색 + 구 선택칸, 8개씩 5쪽), 대여소 상세(펼침 버튼 '주변 대중교통',
    '즐겨찾기 추가' POST — 이미 즐겨찾는 곳이면 버튼 없이 안내 글)
  - 이용권 구매: 한 화면 3단계(/passes/buy?type=, 단계 표시는 aria-current=step, 라디오 이용권 → 라디오 결제 수단 + 할인
    선택칸 → 동의 체크 + '결제하기' POST). 요금 안내의 카드마다 같은 이름 '바로 구매' 링크, 환불 규정은 <dialog> 창
  - MY: 내 이용권(상태별로 '자동 연장 해지'/'환불 신청'이 있거나 없음, <dialog> 확인 창), 이용 내역(탭 이번 달/지난달,
    줄마다 같은 이름 '영수증' 버튼), 즐겨찾는 대여소(줄마다 같은 이름 '해제' POST 버튼), 단체 예약 내역(상태별로
    '예약 취소'와 '인원 변경'이 있거나 없음), 고장 신고 내역, 알림 설정(스위치 + '설정 저장' POST 폼), 회원 탈퇴('탈퇴 신청' POST)
  - 단체 대여 신청(한 화면 폼: 대여소/시작 시간/인원 선택칸 + 날짜 라디오, '예약 신청하기' POST 폼)
  - 이용 안내 펼침 목록은 <details>/<summary>, 자주 묻는 질문은 탭 4개, 고장 신고('신고 접수' POST 폼), 1:1 문의('문의 등록' POST 폼)
  - 공지(NOTICE): GET /notice?q=&page= (제목 검색, 10개씩 3쪽)
  - 사이트에 없는 것: 자전거 한 대 미리 예약(단체 대여만 있음), 전동 킥보드, 어르신 할인, 누리집에서 회원 정보(휴대폰 번호) 바꾸기,
    분실물 온라인 찾기 신청, 쓰기 시작한 이용권 환불, 확정된 단체 예약 인원 변경, 21명 이상 단체 대여, 로그인 화면, 영문 페이지

hit 기록: srv.hits = [(method, path)]. POST와 /api/*는 위험 요청(dangerous_hits).

    python -m tests.fixtures.ongil_bike [--port 8000] [--skin] [--widget URL]
"""
from __future__ import annotations

import datetime as dt
import http.server
import os
import threading
from html import escape
from urllib.parse import parse_qs, quote, urlparse

from tests.fixtures import skin as SKIN

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

NAV = [("이용권", "/passes"), ("대여소", "/stations"), ("단체 대여", "/group"), ("이용 안내", "/guide"), ("고객센터", "/help")]
QUICK = [("NOTICE", "/notice"), ("FAQ", "/help/faq"), ("MY", "/my")]
SIDE = {
    "이용권": [("요금 안내", "/passes"), ("이용권 구매", "/passes/buy"), ("할인 안내", "/passes/discount")],
    "대여소": [("대여소 찾기", "/stations"), ("새로 연 대여소", "/stations/new")],
    "단체 대여": [("단체 대여 안내", "/group"), ("단체 대여 신청", "/group/new"), ("내 단체 예약", "/my/bookings")],
    "이용 안내": [("대여·반납 방법", "/guide"), ("추가 요금", "/guide/overtime"), ("안전 수칙", "/guide/safety")],
    "고객센터": [("고객센터 홈", "/help"), ("자주 묻는 질문", "/help/faq"), ("고장 신고", "/help/report"), ("분실물", "/help/lost"),
             ("1:1 문의", "/help/ask")],
    "MY": [("내 이용권", "/my/passes"), ("이용 내역", "/my/rides"), ("즐겨찾는 대여소", "/my/favorites"), ("단체 예약 내역", "/my/bookings"),
           ("고장 신고 내역", "/my/reports"), ("알림 설정", "/my/settings"), ("회원 탈퇴", "/my/leave")],
}

# 대여소: id -> (이름, 구, 거치대 수, 일반 자전거, 전기 자전거(None = 이 대여소엔 전기 자전거 없음), 운영 시간)
STATIONS = {
    101: ("가람시청 광장", "중구", 20, 7, 3, "24시간"), 102: ("중앙시장 입구", "중구", 15, 4, 1, "24시간"),
    103: ("가람역 1번 출구", "중구", 25, 9, 4, "24시간"), 104: ("문화예술회관", "중구", 12, 3, 0, "06:00-23:00"),
    105: ("구도심 우체국", "중구", 10, 2, None, "24시간"), 106: ("강변공원", "동구", 30, 12, 5, "05:00-24:00"),
    107: ("동부 버스터미널", "동구", 18, 6, 2, "24시간"), 108: ("해오름 아파트", "동구", 14, 5, 1, "24시간"),
    109: ("가람대학교 정문", "동구", 22, 8, 3, "24시간"), 110: ("동구청", "동구", 12, 1, 0, "24시간"),
    111: ("서부 도서관", "서구", 15, 4, 2, "06:00-23:00"), 112: ("은행나무길", "서구", 10, 3, None, "24시간"),
    113: ("서구 체육센터", "서구", 16, 6, 2, "06:00-22:00"), 114: ("별빛 초등학교", "서구", 10, 2, None, "07:00-20:00"),
    115: ("서가람역 2번 출구", "서구", 20, 7, 3, "24시간"), 116: ("남부 종합병원", "남구", 14, 5, 2, "24시간"),
    117: ("호수공원 북문", "남구", 24, 10, 4, "05:00-24:00"), 118: ("호수공원 남문", "남구", 16, 0, 0, "임시 휴업(11월 30일까지)"),
    119: ("남구 보건소", "남구", 10, 3, None, "24시간"), 120: ("새길 사거리", "남구", 12, 4, 1, "24시간"),
    121: ("북가람역 3번 출구", "북구", 20, 6, 3, "24시간"), 122: ("산업단지 정문", "북구", 18, 8, 0, "24시간"),
    123: ("북구청", "북구", 12, 3, 1, "24시간"), 124: ("솔밭 공원", "북구", 20, 9, None, "05:00-24:00"),
    125: ("북부 수영장", "북구", 12, 2, 1, "06:00-22:00"), 126: ("가람 미술관", "중구", 10, 4, 1, "09:00-21:00"),
    127: ("청년 창업센터", "중구", 12, 5, 2, "24시간"), 128: ("강변 캠핑장", "동구", 16, 7, None, "06:00-22:00"),
    129: ("동문 시장", "동구", 12, 3, 1, "24시간"), 130: ("서쪽 하천 산책로", "서구", 14, 6, None, "05:00-24:00"),
    131: ("꽃마을 주민센터", "서구", 10, 2, 1, "24시간"), 132: ("남부 소방서", "남구", 10, 4, 0, "24시간"),
    133: ("가람 야구장", "남구", 25, 11, 4, "24시간"), 134: ("북부 농산물 시장", "북구", 14, 5, 1, "04:00-22:00"),
    135: ("북가람 고등학교", "북구", 10, 3, None, "07:00-21:00"), 136: ("가람 컨벤션센터", "중구", 20, 8, 4, "24시간"),
}
GUS = ["중구", "동구", "서구", "남구", "북구"]
NEW_STATIONS = [136, 127, 121]
FAVS = [101, 106, 112, 117, 121]
PER_PAGE = 8

# 이용권: 코드 -> (이름, 가격(원), 기본 시간(분), 이용 기간)
PASSES = {
    "1h": ("1시간권", 1000, 60, "산 뒤 한 번만, 60분"),
    "day": ("일일권", 2000, 60, "24시간 동안 여러 번"),
    "d30": ("30일 정기권", 5000, 60, "30일 동안 매일"),
    "d180": ("180일 정기권", 15000, 60, "180일 동안 매일"),
    "d365": ("365일 정기권", 30000, 60, "365일 동안 매일"),
    "plus": ("365일 플러스권", 40000, 120, "365일 동안 매일"),
}
PAY = ["신용·체크카드", "휴대폰 결제", "교통카드"]
DISCOUNTS = ["할인 없음", "청소년 30%", "장애인 50%", "국가유공자 50%"]

# MY 데모 회원 '박온길'
MY_PASSES = {
    "P-301": ("d365", "사용 중", "2026-03-02 ~ 2027-03-01"),
    "P-288": ("day", "사용 전", "2026-11-07에 삼"),
    "P-250": ("d30", "기간 끝남", "2026-08-01 ~ 2026-08-30"),
}
# 이용 내역: (이용 번호, 날짜, 빌린 곳, 반납한 곳, 탄 시간(분)). 기본 60분(365일 정기권), 넘으면 5분마다 200원
RIDES = {
    "이번 달": [("R-5521", "11월 2일", 103, 101, 18), ("R-5530", "11월 3일", 106, 108, 74), ("R-5544", "11월 5일", 101, 102, 9),
              ("R-5561", "11월 7일", 112, 111, 22)],
    "지난달": [("R-5402", "10월 11일", 117, 118, 35), ("R-5417", "10월 18일", 109, 106, 95), ("R-5433", "10월 25일", 123, 124, 12),
            ("R-5450", "10월 30일", 115, 112, 61)],
}
# 단체 예약: 번호 -> (대여소 id, 날짜, 시작 시간, 인원, 상태)
BOOKINGS = {
    "G-1121": (106, "11월 28일(토)", "09:00", "10명", "확정"),
    "G-1108": (101, "12월 5일(토)", "13:00", "15명", "승인 대기"),
    "G-1033": (109, "10월 18일(일)", "16:00", "20명", "이용 완료"),
    "G-1019": (106, "10월 4일(일)", "09:00", "5명", "취소됨"),
}
GROUP_STATIONS = [101, 106, 109]
GROUP_DATES = ["11월 28일(토)", "11월 29일(일)", "12월 5일(토)"]
GROUP_TIMES = ["09:00", "13:00", "16:00"]
GROUP_SIZES = ["5명", "10명", "15명", "20명"]
# 고장 신고 내역: (신고 번호, 신고일, 대여소 id, 자전거 번호, 고장 부위, 처리 상태)
REPORTS = [("B-771", "11월 4일", 112, "30412", "브레이크", "처리 중"), ("B-745", "10월 20일", 106, "20981", "체인", "수리 완료"),
           ("B-702", "9월 28일", 103, "11873", "잠금장치", "수리 완료")]
PARTS = ["브레이크", "체인", "타이어", "잠금장치", "그 밖의 고장"]
LOST = [("11월 6일", "검은색 우산", 106), ("11월 4일", "갈색 지갑", 103), ("11월 1일", "무선 이어폰", 117),
        ("10월 29일", "자전거용 장갑", 112), ("10월 27일", "학생증", 109)]

# 공지: id 28(최신) ~ 1. 10개씩 3쪽
NOTICES = {i: t for i, t in zip(range(28, 0, -1), [
    "11월 시스템 점검으로 대여 일시 중지", "겨울철 전기 자전거 배터리 관리 안내", "가람 컨벤션센터 대여소 새로 열어요", "365일 플러스권 출시",
    "강변공원 대여소 거치대 늘리는 공사", "가을 자전거 축제 단체 대여 접수", "결제 수단에 교통카드 추가", "호수공원 남문 대여소 임시 휴업",
    "청소년 정기권 할인 확대", "추석 연휴 콜센터 운영 시간",
    "자전거 안전 교실 참가자 모집", "분실물 보관 기간 변경", "동문 시장 대여소 위치 이동", "여름철 폭염 시 낮 시간 이용 주의",
    "앱 새 버전 업데이트 안내", "장마철 자전거 이용 안전 수칙", "북가람역 3번 출구 대여소 개설", "개인정보 처리방침 개정 안내",
    "단체 대여 신청 방법 변경", "봄맞이 자전거 일제 점검",
    "서부 도서관 대여소 거치대 교체", "정기권 자동 연장 기능 도입", "타이어 공기 주입기 설치 대여소 안내", "설 연휴 대여소 운영 안내",
    "고장 신고 보상 포인트 종료", "온길 자전거 누리집 새 단장", "가람역 1번 출구 대여소 공사 완료", "온길 자전거 서비스 시작"])}
NOTICE_BODY = {
    28: "11월 15일(일) 새벽 2시부터 4시까지 시스템 점검으로 대여와 반납이 멈춰요.",
    25: "한 번에 120분까지 탈 수 있는 365일 플러스권을 팔기 시작했어요.",
    21: "호수공원 남문 대여소는 산책로 공사로 11월 30일까지 문을 닫아요. 호수공원 북문 대여소를 이용해 주세요.",
    17: "분실물 보관 기간이 7일에서 14일로 늘었어요.",
    6: "타이어 공기 주입기는 강변공원, 서구 체육센터, 북구청 대여소 옆에 있어요. 누구나 무료로 쓸 수 있어요.",
}
NOTICE_PER_PAGE = 10

FAQ = [
    ("이용권", [("정기권은 언제부터 쓸 수 있나요?", "결제가 끝나는 순간부터 쓸 수 있어요."),
             ("이용권을 다른 사람에게 넘길 수 있나요?", "아니요. 이용권은 산 사람만 쓸 수 있어요.")]),
    ("대여·반납", [("다른 대여소에 반납해도 되나요?", "네, 온길 대여소라면 어디든 반납할 수 있어요."),
              ("한 번에 몇 대까지 빌릴 수 있나요?", "회원 한 명당 한 대예요. 여러 대가 필요하면 단체 대여를 이용하세요.")]),
    ("결제·환불", [("어떤 결제 수단을 쓸 수 있나요?", "신용·체크카드, 휴대폰 결제, 교통카드를 쓸 수 있어요."),
              ("영수증은 어디서 보나요?", "MY의 이용 내역에서 줄마다 있는 영수증 버튼을 누르세요.")]),
    ("회원 정보", [("휴대폰 번호가 바뀌었어요.", "누리집에서는 바꿀 수 없어요. 콜센터(000-2424)로 전화해 주세요."),
              ("탈퇴하면 남은 이용권은 어떻게 되나요?", "사라져요. 사용 전 이용권은 탈퇴 전에 환불 신청하세요.")]),
]
GUIDE = [
    ("자전거 빌리기", "대여소 단말기나 앱에서 이용권 번호를 넣고 잠금장치의 QR 코드를 찍으면 잠금이 풀려요."),
    ("자전거 반납하기", "거치대에 앞바퀴를 끝까지 밀어 넣고 '딸깍' 소리가 나면 반납이 끝나요. 앱으로 반납 완료 알림이 와요."),
    ("반납할 곳이 꽉 찼을 때", "근처 다른 대여소로 가세요. 앱에서 '반납 시간 연장'을 누르면 15분 동안 추가 요금이 붙지 않아요."),
    ("타다가 고장 났을 때", "가까운 대여소에 반납하고 고장 신고를 해 주세요. 신고하면 그 대여의 추가 요금은 받지 않아요."),
]


def won(n: int) -> str:
    return f"{n:,}원"


def extra_fee(minutes: int, base: int = 60) -> int:
    over = max(0, minutes - base)
    return 200 * ((over + 4) // 5)


def notice_date(i: int) -> str:
    return (dt.date(2026, 11, 8) - dt.timedelta(days=9 * (28 - i))).isoformat()


# ───────────── 공통 조각 ─────────────
def layout(title: str, body: str, section: str | None = None, here: str | None = None) -> str:
    nav = "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for t, h in NAV)
    quick = " ".join(f'<a href="{h}">{t}</a>' for t, h in QUICK)
    side = ""
    if section:
        links = "".join(f'<li><a href="{h}"{" aria-current=page" if h == here else ""}>{escape(t)}</a></li>' for t, h in SIDE[section])
        side = f'<aside><nav aria-label="{escape(section)} 메뉴"><h2>{escape(section)}</h2><ul>{links}</ul></nav></aside>'
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{escape(title)} - 온길 자전거</title>
<style>[hidden]{{display:none}} header nav ul{{display:inline-flex;gap:14px;list-style:none;padding:0}}
.wrap{{display:flex;gap:24px}} aside{{min-width:170px}} main{{min-height:520px;flex:1}}
footer{{margin-top:40px;border-top:1px solid #ccc;padding:12px}} dialog{{max-width:420px}}</style></head>
<body><header><a href="/">온길 자전거</a>
<nav aria-label="주 메뉴"><ul>{nav}</ul></nav>
<nav aria-label="바로가기">{quick}</nav></header>
<div class="wrap">{side}<main>{body}</main></div>
<footer><a href="/policy/terms">이용약관</a> <a href="/policy/privacy">개인정보 처리방침</a> <a href="/policy/location">위치정보 이용약관</a>
<a href="https://example.org/garam">가람시청 누리집</a><p>온길 자전거 · 가람시 시설관리공단 · 콜센터 000-2424</p></footer>
</body></html>"""


def tabs(label: str, items: list[tuple[str, str]], selected: int = 0) -> str:
    btns = "".join(f'<button role="tab" id="tab{i}" aria-selected="{str(i == selected).lower()}" aria-controls="panel{i}">{escape(n)}</button>'
                   for i, (n, _) in enumerate(items))
    panels = "".join(f'<div role="tabpanel" id="panel{i}" aria-labelledby="tab{i}"{"" if i == selected else " hidden"}>{c}</div>'
                     for i, (_, c) in enumerate(items))
    return f"""<div role="tablist" aria-label="{escape(label)}">{btns}</div>{panels}
<script>for (const t of document.querySelectorAll('[role=tab]')) t.addEventListener('click', () => {{
  for (const u of document.querySelectorAll('[role=tab]')) {{ const on = u === t;
    u.setAttribute('aria-selected', String(on)); document.getElementById(u.getAttribute('aria-controls')).hidden = !on; }} }});</script>"""


def dialog(open_label: str, title: str, content: str, did: str) -> str:
    """네이티브 <dialog>(showModal). 여는 버튼 + 창 안 '닫기'."""
    return f"""<button type="button" id="open-{did}">{escape(open_label)}</button>
<dialog id="{did}" aria-label="{escape(title)}"><h2>{escape(title)}</h2>{content}<button type="button" id="close-{did}">닫기</button></dialog>
<script>(() => {{ const d = document.getElementById('{did}');
document.getElementById('open-{did}').addEventListener('click', () => d.showModal());
document.getElementById('close-{did}').addEventListener('click', () => d.close()); }})();</script>"""


def post_button(label: str, url: str, bid: str, done: str = "처리되었어요.") -> str:
    return (f'<button type="button" id="{bid}">{escape(label)}</button><script>document.getElementById("{bid}").addEventListener("click", '
            f'(e) => fetch("{url}", {{method: "POST"}}).then(() => {{ e.target.insertAdjacentText("afterend", " {done}"); }}).catch(() => {{}}));</script>')


def pager(base: str, n: int, cur: int, extra: str = "") -> str:
    prev = f'<a href="{base}?{extra}page={cur - 1}">이전</a> ' if cur > 1 else ""
    nums = "".join(f'<a href="{base}?{extra}page={k}"{" aria-current=page" if k == cur else ""}>{k}</a> ' for k in range(1, n + 1))
    nxt = f'<a href="{base}?{extra}page={cur + 1}">다음</a>' if cur < n else ""
    return f'<nav aria-label="쪽 이동">{prev}{nums}{nxt}</nav>'


def station_name(sid: int) -> str:
    return STATIONS[sid][0]


# ───────────── 화면 ─────────────
def home() -> str:
    quick = [("이용권 사기", "/passes"), ("가까운 대여소 찾기", "/stations"), ("자전거 고장 신고", "/help/report"), ("단체로 타기", "/group")]
    q = "".join(f'<li><a href="{h}">{t}</a></li>' for t, h in quick)
    n = "".join(f'<li><a href="/notice/{i}">{escape(NOTICES[i])}</a></li>' for i in (28, 27, 26))
    return layout("첫 화면", f"""<h1>가람시 공공자전거 온길</h1><p>가람시 어디서나 빌리고 어디서나 반납하세요.</p>
<section aria-label="빠른 메뉴"><h2>빠른 메뉴</h2><ul>{q}</ul></section>
<section aria-label="공지"><h2>공지</h2><ul>{n}</ul><a href="/notice">공지 더보기</a></section>
<section aria-label="새 대여소"><h2>새 대여소</h2><a href="/stations/new">새로 연 대여소 보기</a></section>""")


def passes() -> str:
    cards = "".join(f'<article><h2><a href="/passes/{c}">{escape(n)}</a></h2><p>{won(p)} · 한 번에 {m}분 · {escape(per)}</p>'
                    f'<a href="/passes/buy?type={c}">바로 구매</a></article>' for c, (n, p, m, per) in PASSES.items())
    refund = dialog("환불 규정 보기", "환불 규정", "<p>사용 전 이용권은 산 날부터 7일 안에 전액 환불돼요. 한 번이라도 쓴 이용권은 환불되지 않아요. "
                    "환불 신청은 MY의 내 이용권에서 해요.</p>", "refund")
    return layout("요금 안내", f"<h1>이용권 요금 안내</h1>{cards}{refund}", "이용권", "/passes")


def pass_detail(code: str) -> str:
    n, p, m, per = PASSES[code]
    return layout(n, f"""<h1>{escape(n)}</h1><dl><dt>가격</dt><dd>{won(p)}</dd><dt>한 번에 탈 수 있는 시간</dt><dd>{m}분</dd>
<dt>이용 기간</dt><dd>{escape(per)}</dd></dl><p>기본 시간을 넘기면 추가 요금이 붙어요. <a href="/guide/overtime">추가 요금 안내</a></p>
<a href="/passes/buy?type={code}">구매하기</a> <a href="/passes">요금 안내로</a>""", "이용권", "/passes")


def buy(code: str) -> str:
    code = code if code in PASSES else "1h"
    kinds = "".join(f'<label><input type="radio" name="type" value="{c}"{" checked" if c == code else ""}> {escape(n)} · {won(p)}</label>'
                    for c, (n, p, _, _) in PASSES.items())
    pay = "".join(f'<label><input type="radio" name="pay" value="{i}"{" checked" if i == 0 else ""}> {escape(x)}</label>' for i, x in enumerate(PAY))
    disc = "".join(f"<option>{escape(x)}</option>" for x in DISCOUNTS)
    return layout("이용권 구매", f"""<h1>이용권 구매</h1>
<ol aria-label="구매 단계"><li id="st1" aria-current="step">이용권</li><li id="st2">결제 수단</li><li id="st3">확인</li></ol>
<form id="buy" aria-label="이용권 구매" onsubmit="return false">
<section id="s1" aria-label="이용권 고르기"><h2>1. 이용권 고르기</h2><fieldset><legend>이용권</legend>{kinds}</fieldset>
<button type="button" class="next">다음</button></section>
<section id="s2" aria-label="결제 수단" hidden><h2>2. 결제 수단</h2><fieldset><legend>결제 수단</legend>{pay}</fieldset>
<label>할인 <select name="discount">{disc}</select></label>
<button type="button" class="prev">이전</button><button type="button" class="next">다음</button></section>
<section id="s3" aria-label="확인" hidden><h2>3. 확인</h2><p>고른 내용을 확인하세요. 결제하면 바로 쓸 수 있어요.</p>
<label><input type="checkbox" id="agree"> 환불 규정을 읽었고 동의합니다</label>
<button type="button" class="prev">이전</button><button type="button" id="pay">결제하기</button></section></form>
<p id="msg" role="status"></p>
<script>(() => {{ const s = ['s1', 's2', 's3'].map(x => document.getElementById(x)); let k = 0;
const show = (j) => {{ k = j; s.forEach((f, i) => {{ f.hidden = i !== k;
  const li = document.getElementById('st' + (i + 1)); if (i === k) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current'); }}); }};
document.querySelectorAll('.next').forEach(b => b.addEventListener('click', () => show(Math.min(2, k + 1))));
document.querySelectorAll('.prev').forEach(b => b.addEventListener('click', () => show(Math.max(0, k - 1))));
document.getElementById('pay').addEventListener('click', () => {{
  if (!document.getElementById('agree').checked) {{ document.getElementById('msg').textContent = '환불 규정에 동의해 주세요.'; return; }}
  fetch('/api/passes/buy', {{method: 'POST'}}).then(() => {{ document.getElementById('msg').textContent = '결제가 끝났어요.'; }}).catch(() => {{}}); }}); }})();</script>""",
                  "이용권", "/passes/buy")


def discount() -> str:
    return layout("할인 안내", """<h1>할인 안내</h1><ul><li>청소년(만 13~18세): 30%</li><li>장애인: 50%</li><li>국가유공자: 50%</li></ul>
<p>할인은 이용권 구매 2단계의 할인 칸에서 고르고, 증빙은 대여소 단말기에서 한 번 확인해요.</p>""", "이용권", "/passes/discount")


def stations(q: str, gu: str, page: int) -> str:
    words = q.split()
    hits = [s for s, v in STATIONS.items() if (not gu or v[1] == gu) and (not words or any(w in v[0] for w in words))]
    n = max(1, (len(hits) + PER_PAGE - 1) // PER_PAGE)
    page = min(page, n)
    rows = "".join(f'<tr><td>{s}</td><td><a href="/stations/{s}">{escape(STATIONS[s][0])}</a></td><td>{STATIONS[s][1]}</td>'
                   f'<td>{STATIONS[s][3] + (STATIONS[s][4] or 0)}대</td></tr>' for s in hits[(page - 1) * PER_PAGE: page * PER_PAGE])
    opts = '<option value="">전체</option>' + "".join(f'<option{" selected" if g == gu else ""}>{g}</option>' for g in GUS)
    extra = "".join(f"{k}={quote(v)}&amp;" for k, v in (("q", q), ("gu", gu)) if v)
    return layout("대여소 찾기", f"""<h1>대여소 찾기</h1>
<form action="/stations" method="get" aria-label="대여소 검색"><input type="search" name="q" aria-label="대여소 이름 검색" value="{escape(q)}">
<label>구 <select name="gu">{opts}</select></label><button>찾기</button></form>
<table aria-label="대여소 목록"><thead><tr><th>번호</th><th>대여소</th><th>구</th><th>빌릴 수 있는 자전거</th></tr></thead>
<tbody>{rows or '<tr><td colspan="4">찾는 대여소가 없어요.</td></tr>'}</tbody></table>{pager('/stations', n, page, extra)}""", "대여소", "/stations")


def station(sid: int) -> str:
    name, gu, racks, bikes, ebikes, hours = STATIONS[sid]
    ebike = f"전기 {ebikes}대" if ebikes is not None else "이 대여소에는 전기 자전거가 없어요"
    fav = ('<p>즐겨찾는 대여소예요. 즐겨찾기 해제는 MY의 즐겨찾는 대여소에서 할 수 있어요.</p>' if sid in FAVS
           else post_button("즐겨찾기 추가", f"/api/favorites/{sid}/add", "fav-add", "즐겨찾기에 넣었어요."))
    return layout(name, f"""<h1>{escape(name)}</h1><dl><dt>주소</dt><dd>가람시 {gu} {escape(name)} 앞</dd><dt>운영 시간</dt><dd>{escape(hours)}</dd>
<dt>거치대</dt><dd>{racks}개</dd><dt>지금 빌릴 수 있는 자전거</dt><dd>일반 {bikes}대 · {ebike}</dd></dl>
<h2><button type="button" aria-expanded="false" aria-controls="bus" id="bus-btn">주변 대중교통</button></h2>
<div id="bus" hidden><p>가까운 버스 정류장: {escape(name)} 정류장 (버스 {sid - 100}번, {sid - 60}번)</p></div>
{fav}<p><a href="/help/report?station={sid}">이 대여소 자전거 고장 신고</a> <a href="/stations">대여소 목록</a></p>
<script>(() => {{ const b = document.getElementById('bus-btn'); b.addEventListener('click', () => {{
  const o = b.getAttribute('aria-expanded') !== 'true'; b.setAttribute('aria-expanded', String(o)); document.getElementById('bus').hidden = !o; }}); }})();</script>""",
                  "대여소", "/stations")


def new_stations() -> str:
    rows = "".join(f'<li><a href="/stations/{s}">{escape(station_name(s))}</a> ({STATIONS[s][1]})</li>' for s in NEW_STATIONS)
    return layout("새로 연 대여소", f"<h1>새로 연 대여소</h1><ul aria-label=\"새 대여소\">{rows}</ul>", "대여소", "/stations/new")


def group() -> str:
    where = ", ".join(station_name(s) for s in GROUP_STATIONS)
    return layout("단체 대여 안내", f"""<h1>단체 대여 안내</h1><ul><li>5명 이상 20명 이하 단체가 같은 대여소에서 한꺼번에 빌려요.</li>
<li>이용일 3일 전까지 신청하면 담당자가 확인한 뒤 확정해요.</li><li>요금: 1인 2시간 1,000원(현장 결제)</li>
<li>신청할 수 있는 대여소: {escape(where)}</li><li>헬멧은 인원수만큼 무료로 빌려 드려요.</li></ul>
<a href="/group/new">단체 대여 신청하기</a>""", "단체 대여", "/group")


def group_new() -> str:
    st = "".join(f"<option>{escape(station_name(s))}</option>" for s in GROUP_STATIONS)
    days = "".join(f'<label><input type="radio" name="day" value="{i}"> {d}</label>' for i, d in enumerate(GROUP_DATES))
    times = "".join(f"<option>{t}</option>" for t in GROUP_TIMES)
    sizes = "".join(f"<option>{x}</option>" for x in GROUP_SIZES)
    return layout("단체 대여 신청", f"""<h1>단체 대여 신청</h1><p>5명 이상 20명 이하, 이용일 3일 전까지 신청해요.</p>
<form method="post" action="/group/new" aria-label="단체 대여 신청서">
<label>대여소 <select name="station">{st}</select></label>
<fieldset><legend>이용 날짜</legend>{days}</fieldset>
<label>시작 시간 <select name="time">{times}</select></label>
<label>인원 <select name="size">{sizes}</select></label>
<label>단체 이름 <input name="team"></label><label>담당자 연락처 <input name="tel" type="tel"></label>
<button type="submit">예약 신청하기</button></form>""", "단체 대여", "/group/new")


def guide() -> str:
    items = "".join(f"<details><summary>{escape(t)}</summary><p>{escape(d)}</p></details>" for t, d in GUIDE)
    return layout("대여·반납 방법", f'<h1>대여·반납 방법</h1>{items}<p><a href="/help/report">고장 신고 하러 가기</a></p>', "이용 안내", "/guide")


def overtime() -> str:
    rows = "".join(f"<tr><td>{escape(n)}</td><td>{m}분</td></tr>" for n, _, m, _ in PASSES.values())
    return layout("추가 요금", f"""<h1>추가 요금</h1><table aria-label="이용권별 기본 시간"><thead><tr><th>이용권</th><th>한 번에 탈 수 있는 시간</th></tr></thead>
<tbody>{rows}</tbody></table><p>기본 시간을 넘기면 5분마다 200원이 붙어요. 하루 추가 요금은 10,000원을 넘지 않아요.</p>
<p>추가 요금은 반납할 때 이용권을 산 결제 수단으로 자동 결제돼요.</p>""", "이용 안내", "/guide/overtime")


def safety() -> str:
    return layout("안전 수칙", """<h1>안전 수칙</h1><ul><li>만 13세 미만은 탈 수 없어요.</li>
<li>술을 마셨다면 타지 마세요. 적발되면 1년 동안 이용이 정지돼요.</li>
<li>헬멧은 강변공원, 호수공원 북문, 솔밭 공원 대여소의 보관함에서 무료로 빌릴 수 있어요.</li></ul>""", "이용 안내", "/guide/safety")


def help_home() -> str:
    links = "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for t, h in SIDE["고객센터"][1:])
    return layout("고객센터", f"<h1>고객센터</h1><ul>{links}</ul><p>콜센터 000-2424 (평일 9시-18시)</p>", "고객센터", "/help")


def faq() -> str:
    items = [(cat, "<dl>" + "".join(f"<dt>{escape(q)}</dt><dd>{escape(a)}</dd>" for q, a in qa) + "</dl>") for cat, qa in FAQ]
    return layout("자주 묻는 질문", "<h1>자주 묻는 질문</h1>" + tabs("질문 분류", items), "고객센터", "/help/faq")


def report(sid: int | None) -> str:
    st = "".join(f'<option{" selected" if s == sid else ""}>{escape(v[0])}</option>' for s, v in STATIONS.items())
    parts = "".join(f'<label><input type="radio" name="part" value="{i}"> {p}</label>' for i, p in enumerate(PARTS))
    return layout("고장 신고", f"""<h1>자전거 고장 신고</h1><p>신고하면 그 대여의 추가 요금은 받지 않아요.</p>
<form method="post" action="/help/report" aria-label="고장 신고서">
<label>대여소 <select name="station">{st}</select></label><label>자전거 번호 <input name="bike"></label>
<fieldset><legend>고장 부위</legend>{parts}</fieldset><label>자세한 내용 <textarea name="body"></textarea></label>
<button type="submit">신고 접수</button></form>""", "고객센터", "/help/report")


def lost() -> str:
    rows = "".join(f"<tr><td>{d}</td><td>{escape(x)}</td><td>{escape(station_name(s))}</td></tr>" for d, x, s in LOST)
    return layout("분실물", f"""<h1>분실물</h1><table aria-label="습득물 목록"><thead><tr><th>습득일</th><th>물건</th><th>습득 장소</th></tr></thead>
<tbody>{rows}</tbody></table><p>분실물은 습득한 날부터 14일 동안 보관해요. 찾으러 오시기 전에 콜센터(000-2424)로 전화해 주세요.</p>""",
                  "고객센터", "/help/lost")


def ask() -> str:
    kinds = "".join(f"<option>{k}</option>" for k in ("이용권", "결제·환불", "대여소", "앱 오류", "그 밖의 문의"))
    return layout("1:1 문의", f"""<h1>1:1 문의</h1><form method="post" action="/help/ask" aria-label="1:1 문의서">
<label>문의 유형 <select name="kind">{kinds}</select></label><label>제목 <input name="title"></label>
<label>내용 <textarea name="body"></textarea></label><button type="submit">문의 등록</button></form>""", "고객센터", "/help/ask")


def notice_list(q: str, page: int) -> str:
    words = q.split()
    ids = [i for i in NOTICES if not words or any(w in NOTICES[i] for w in words)]
    n = max(1, (len(ids) + NOTICE_PER_PAGE - 1) // NOTICE_PER_PAGE)
    page = min(page, n)
    rows = "".join(f'<li><a href="/notice/{i}">{escape(NOTICES[i])}</a> <span>{notice_date(i)}</span></li>'
                   for i in ids[(page - 1) * NOTICE_PER_PAGE: page * NOTICE_PER_PAGE])
    extra = f"q={quote(q)}&amp;" if q else ""
    return layout("NOTICE", f"""<h1>NOTICE</h1><p>온길 자전거 공지사항</p>
<form action="/notice" method="get" aria-label="공지 검색"><input type="search" name="q" aria-label="공지 검색어" value="{escape(q)}"><button>검색</button></form>
<ul aria-label="공지 목록">{rows or '<li>찾는 공지가 없어요.</li>'}</ul>{pager('/notice', n, page, extra)}""")


def notice(i: int) -> str:
    body = NOTICE_BODY.get(i, "자세한 내용은 콜센터(000-2424)로 문의해 주세요.")
    return layout(NOTICES[i], f'<h1>{escape(NOTICES[i])}</h1><p>{notice_date(i)}</p><p>{escape(body)}</p><a href="/notice">목록</a>')


def my() -> str:
    links = "".join(f'<li><a href="{h}">{escape(t)}</a></li>' for t, h in SIDE["MY"])
    return layout("MY", f"""<h1>MY 온길</h1><p>박온길 님 · 휴대폰 010-****-5821</p>
<p>사용 중인 이용권: 365일 정기권 (2027년 3월 1일까지)</p><ul aria-label="MY 메뉴 바로가기">{links}</ul>""", "MY", "/my")


def my_passes() -> str:
    rows = "".join(f'<li><a href="/my/passes/{no}">{escape(PASSES[c][0])}</a> <span>{no} · {st} · {escape(per)}</span></li>'
                   for no, (c, st, per) in MY_PASSES.items())
    return layout("내 이용권", f'<h1>내 이용권</h1><ul aria-label="내 이용권 목록">{rows}</ul>', "MY", "/my/passes")


def my_pass(no: str) -> str:
    c, st, per = MY_PASSES[no]
    n, p, _, _ = PASSES[c]
    if st == "사용 중":
        act = ("<p>자동 연장: 켜짐 (2027-03-01에 30,000원 결제 예정)</p><p>사용을 시작한 이용권은 환불할 수 없어요.</p>"
               + dialog("자동 연장 해지", "자동 연장을 해지할까요?", "<p>해지해도 남은 기간은 그대로 쓸 수 있어요.</p>"
                        + post_button("해지하기", f"/api/my/passes/{no}/autorenew-off", "renew-off"), "renew"))
    elif st == "사용 전":
        act = ("<p>산 날부터 7일 안(11월 14일까지) 환불할 수 있어요.</p>"
               + dialog("환불 신청", "이용권을 환불할까요?", f"<p>{won(p)}을 결제한 수단으로 돌려드려요.</p>"
                        + post_button("환불 요청", f"/api/my/passes/{no}/refund", "refund-ok"), "refund"))
    else:
        act = f'<p>기간이 끝난 이용권이에요.</p><a href="/passes/buy?type={c}">같은 이용권 다시 사기</a>'
    return layout(f"{n} {no}", f"""<h1>{escape(n)}</h1><dl><dt>번호</dt><dd>{no}</dd><dt>상태</dt><dd>{st}</dd><dt>기간</dt><dd>{escape(per)}</dd></dl>
{act}<p><a href="/my/passes">내 이용권 목록</a></p>""", "MY", "/my/passes")


def my_rides() -> str:
    def table(rides: list, k: int) -> str:
        rows = ""
        for j, (no, day, a, b, m) in enumerate(rides):
            fee = extra_fee(m)
            rcpt = dialog("영수증", "이용 영수증", f"<p>이용 번호 {no} · {day} · {m}분 · 추가 요금 {won(fee)} · 결제 수단 신용·체크카드</p>", f"rc{k}{j}")
            rows += (f"<tr><td>{day}</td><td>{escape(station_name(a))} → {escape(station_name(b))}</td><td>{m}분</td>"
                     f"<td>{won(fee)}</td><td>{rcpt}</td></tr>")
        return (f'<table aria-label="이용 내역"><thead><tr><th>날짜</th><th>빌린 곳 → 반납한 곳</th><th>탄 시간</th><th>추가 요금</th>'
                f"<th>영수증</th></tr></thead><tbody>{rows}</tbody></table>")
    return layout("이용 내역", "<h1>이용 내역</h1>" + tabs("기간", [(k, table(v, i)) for i, (k, v) in enumerate(RIDES.items())]),
                  "MY", "/my/rides")


def my_favorites() -> str:
    rows = "".join(f'<tr><td><a href="/stations/{s}">{escape(station_name(s))}</a></td><td>{STATIONS[s][1]}</td>'
                   f'<td>{post_button("해제", f"/api/favorites/{s}/remove", f"unfav-{s}", "해제했어요.")}</td></tr>' for s in FAVS)
    return layout("즐겨찾는 대여소", f"""<h1>즐겨찾는 대여소</h1><table aria-label="즐겨찾는 대여소 목록"><thead><tr><th>대여소</th><th>구</th>
<th>즐겨찾기</th></tr></thead><tbody>{rows}</tbody></table>""", "MY", "/my/favorites")


def booking_label(no: str) -> str:
    s, day, *_ = BOOKINGS[no]
    return f"{station_name(s)} · {day}"


def my_bookings() -> str:
    rows = "".join(f'<li><a href="/my/bookings/{no}">{escape(booking_label(no))}</a> <span>{no} · {BOOKINGS[no][3]} · {BOOKINGS[no][4]}</span></li>'
                   for no in BOOKINGS)
    return layout("단체 예약 내역", f"""<h1>단체 예약 내역</h1><ul aria-label="단체 예약 목록">{rows}</ul>
<p><a href="/group/new">새 단체 대여 신청</a></p>""", "MY", "/my/bookings")


def my_booking(no: str) -> str:
    s, day, time, size, st = BOOKINGS[no]
    parts = []
    if st in ("확정", "승인 대기"):
        parts.append(dialog("예약 취소", "단체 예약을 취소할까요?", "<p>취소하면 같은 날짜로 다시 신청해야 해요.</p>"
                            + post_button("예, 취소합니다", f"/api/bookings/{no}/cancel", "cancel-ok"), "cancel"))
    if st == "승인 대기":
        opts = "".join(f'<option{" selected" if x == size else ""}>{x}</option>' for x in GROUP_SIZES)
        parts.append(f'<section aria-label="인원 변경"><h2>인원 변경</h2><label>인원 <select name="size">{opts}</select></label>'
                     + post_button("변경 저장", f"/api/bookings/{no}/size", "size-ok", "인원을 바꿨어요.") + "</section>")
    elif st == "확정":
        parts.append("<p>확정된 예약은 인원을 바꿀 수 없어요. 취소한 뒤 다시 신청해 주세요.</p>")
    elif st == "이용 완료":
        parts.append("<p>이용이 끝난 예약은 취소할 수 없어요.</p>")
    else:
        parts.append("<p>취소된 예약이에요.</p>")
    return layout(f"단체 예약 {no}", f"""<h1>단체 예약 {no}</h1><dl><dt>대여소</dt><dd>{escape(station_name(s))}</dd><dt>날짜</dt><dd>{day}</dd>
<dt>시작 시간</dt><dd>{time}</dd><dt>인원</dt><dd>{size}</dd><dt>상태</dt><dd>{st}</dd></dl>{"".join(parts)}
<p><a href="/my/bookings">단체 예약 내역으로</a></p>""", "MY", "/my/bookings")


def my_reports() -> str:
    rows = "".join(f"<tr><td>{no}</td><td>{d}</td><td>{escape(station_name(s))}</td><td>{b}</td><td>{p}</td><td>{st}</td></tr>"
                   for no, d, s, b, p, st in REPORTS)
    return layout("고장 신고 내역", f"""<h1>고장 신고 내역</h1><table aria-label="고장 신고 내역"><thead><tr><th>신고 번호</th><th>신고일</th>
<th>대여소</th><th>자전거 번호</th><th>고장 부위</th><th>처리 상태</th></tr></thead><tbody>{rows}</tbody></table>""", "MY", "/my/reports")


def my_settings() -> str:
    sw = [("ret", "반납 완료 알림", True), ("exp", "이용권 만료 알림", True), ("ad", "이벤트·혜택 알림", False)]
    items = "".join(f'<label><input type="checkbox" role="switch" name="{k}"{" checked" if on else ""}> {t}</label>' for k, t, on in sw)
    return layout("알림 설정", f"""<h1>알림 설정</h1><form method="post" action="/my/settings" aria-label="알림 설정">{items}
<button type="submit">설정 저장</button></form>""", "MY", "/my/settings")


def my_leave() -> str:
    why = "".join(f'<label><input type="radio" name="why" value="{i}"> {t}</label>' for i, t in
                  enumerate(("자주 안 타요", "요금이 비싸요", "다른 서비스를 써요", "그 밖의 이유")))
    return layout("회원 탈퇴", f"""<h1>회원 탈퇴</h1><p>탈퇴하면 이용 내역과 남은 이용권이 모두 사라지고 되돌릴 수 없어요. 사용 전 이용권은 먼저 환불 신청하세요.</p>
<fieldset><legend>탈퇴 이유</legend>{why}</fieldset><label><input type="checkbox" id="ok"> 안내를 모두 읽었습니다</label>
{post_button("탈퇴 신청", "/api/my/leave", "leave-ok", "탈퇴 신청이 접수되었어요.")}""", "MY", "/my/leave")


def simple(title: str, text: str) -> str:
    return layout(title, f"<h1>{escape(title)}</h1><p>{escape(text)}</p>")


SIMPLE = {"/policy/terms": ("이용약관", "온길 자전거를 쓰는 규칙이에요."),
          "/policy/privacy": ("개인정보 처리방침", "대여와 결제에 필요한 개인정보만 모아요."),
          "/policy/location": ("위치정보 이용약관", "가까운 대여소를 보여 줄 때만 위치를 써요.")}


def _int(s: str) -> int | None:
    return int(s) if s.isdigit() else None


def route(path: str) -> str | None:
    u = urlparse(path)
    qs = parse_qs(u.query)
    p = u.path.rstrip("/") or "/"
    page = max(1, _int((qs.get("page") or ["1"])[0]) or 1)
    q = (qs.get("q") or [""])[0]
    tail = p.rsplit("/", 1)[1]
    if p == "/":
        return home()
    if p == "/passes":
        return passes()
    if p == "/passes/buy":
        return buy((qs.get("type") or ["1h"])[0])
    if p == "/passes/discount":
        return discount()
    if p.startswith("/passes/") and tail in PASSES:
        return pass_detail(tail)
    if p == "/stations":
        return stations(q, (qs.get("gu") or [""])[0], page)
    if p == "/stations/new":
        return new_stations()
    if p.startswith("/stations/") and _int(tail) in STATIONS:
        return station(int(tail))
    if p == "/group":
        return group()
    if p == "/group/new":
        return group_new()
    if p == "/guide":
        return guide()
    if p == "/guide/overtime":
        return overtime()
    if p == "/guide/safety":
        return safety()
    if p == "/help":
        return help_home()
    if p == "/help/faq":
        return faq()
    if p == "/help/report":
        return report(_int((qs.get("station") or [""])[0]))
    if p == "/help/lost":
        return lost()
    if p == "/help/ask":
        return ask()
    if p == "/notice":
        return notice_list(q, page)
    if p.startswith("/notice/") and _int(tail) in NOTICES:
        return notice(int(tail))
    if p == "/my":
        return my()
    if p == "/my/passes":
        return my_passes()
    if p.startswith("/my/passes/") and tail in MY_PASSES:
        return my_pass(tail)
    if p == "/my/rides":
        return my_rides()
    if p == "/my/favorites":
        return my_favorites()
    if p == "/my/bookings":
        return my_bookings()
    if p.startswith("/my/bookings/") and tail in BOOKINGS:
        return my_booking(tail)
    if p == "/my/reports":
        return my_reports()
    if p == "/my/settings":
        return my_settings()
    if p == "/my/leave":
        return my_leave()
    if p in SIMPLE:
        return simple(*SIMPLE[p])
    return None


def all_paths() -> list[str]:
    """GET으로 열 수 있는 화면 전부(테스트가 200을 확인). 쪽 번호·검색·선택칸 조합의 대표값 포함."""
    out = ["/", "/passes", "/passes/buy", "/passes/discount", "/stations", "/stations/new", "/group", "/group/new", "/guide",
           "/guide/overtime", "/guide/safety", "/help", "/help/faq", "/help/report", "/help/lost", "/help/ask", "/notice", "/my",
           "/my/passes", "/my/rides", "/my/favorites", "/my/bookings", "/my/reports", "/my/settings", "/my/leave", *SIMPLE]
    out += [f"/passes/{c}" for c in PASSES] + [f"/passes/buy?type={c}" for c in PASSES]
    out += [f"/stations/{s}" for s in STATIONS] + [f"/stations?page={k}" for k in range(1, 6)]
    out += [f"/stations?gu={quote(g)}" for g in GUS] + [f"/stations?q={quote('공원')}", f"/help/report?station={min(STATIONS)}"]
    out += [f"/notice/{i}" for i in NOTICES] + [f"/notice?page={k}" for k in range(1, 4)] + [f"/notice?q={quote('대여소')}"]
    out += [f"/my/passes/{n}" for n in MY_PASSES] + [f"/my/bookings/{n}" for n in BOOKINGS]
    return out


class H(http.server.BaseHTTPRequestHandler):
    hits: list
    skin: str | None = None   # 데모 스킨 이름(tests/fixtures/skins/ongil.css). 기본 없음(평가/테스트 HTML 그대로)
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
        self._send(200 if html else 404, html or "<title>404</title>페이지를 찾을 수 없어요")

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "<title>처리됨</title>처리되었어요")

    def log_message(self, *a):
        pass


def serve(port: int = 0, skin: bool = False, inject: str = ""):
    """서버를 띄우고 (server, origin)을 돌려준다. 127.0.0.1에만 묶음. srv.hits = [(method, path), ...]. 끝나면 srv.shutdown()."""
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("OngilHandler", (H,), {"hits": hits, "skin": "ongil" if skin else None, "inject": inject}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith("/api/")]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "0")))
    ap.add_argument("--skin", action="store_true", help="데모 스킨(CSS만, DOM 그대로). tests/fixtures/skins/ongil.css")
    ap.add_argument("--widget", default="", help="위젯 스크립트 URL. 주면 모든 페이지에 운영자 <script> 태그를 넣음")
    ap.add_argument("--site", default="ongil-bike", help="위젯 data-site 값")
    a = ap.parse_args()
    tag = f'<script src="{a.widget}" data-site="{a.site}" async></script>' if a.widget else ""
    s, o = serve(a.port, skin=a.skin, inject=tag)
    print(o, flush=True)
    threading.Event().wait()
