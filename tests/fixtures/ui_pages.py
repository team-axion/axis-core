"""UI 상태 판정 검증용 합성 페이지 (메일·영상 서비스 흉내). legacy/tests/gen_pages.py에서 이관.
같은 상태여야 하는 변형(콘텐츠·개수·시간·광고 변화)과 달라야 하는 변형(모달·메뉴 펼침·
폴더 이동·로그인 여부·빈 목록)을 만든다."""
import random
from pathlib import Path

SUBJ = ["[공지] 2학기 수강신청 정정 안내", "Re: 졸업프로젝트 회의록", "택배 배송 완료 알림",
        "세미나 발표 자료 공유", "장학금 신청 결과", "Your weekly digest", "도서관 연체 안내",
        "AXIS 주간 보고", "학생증 재발급 안내", "동아리 MT 일정", "논문 리뷰 요청", "결제 영수증"]
NAMES = ["김민수", "이율원", "엄정석", "학사지원팀", "GitHub", "쿠팡", "도서관"]
VIDS = ["아이유 - 바이 썸머 [MV]", "자료구조 12강 해시 테이블", "제주도 브이로그 3박4일",
        "맥북 에어 M5 리뷰", "그래프 신경망 입문", "오늘의 뉴스 브리핑", "고양이 모음집 #12",
        "Python 비동기 완전 정복", "축구 하이라이트", "요리 - 김치찌개", "LoL 결승 풀경기", "ASMR 빗소리"]


def page(title, body, ad=True):
    ad_html = f'<iframe title="광고" src="ad{random.randint(1,3)}.html"></iframe>' if ad else ""
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{title}</title></head>
<body>{body}{ad_html}</body></html>"""


def mail_header(logged_in=True, menu_open=False):
    if not logged_in:
        return '<header><a href="/">N 메일</a><a href="/login">로그인</a></header>'
    menu = ('<ul role="menu"><li role="menuitem">내 정보</li><li role="menuitem">로그아웃</li></ul>'
            if menu_open else "")
    return f'''<header><a href="/">N 메일</a>
<div role="search"><input type="search" aria-label="메일 검색"><button>검색</button></div>
<button aria-haspopup="menu" aria-expanded="{str(menu_open).lower()}">최환 님</button>{menu}</header>'''


def mail_nav(current="inbox", unread=12):
    items = [("inbox", f"받은메일함 {unread}"), ("sent", "보낸메일함"), ("draft", "임시보관함"),
             ("spam", "스팸메일함"), ("trash", "휴지통")]
    lis = "".join(f'<li><a href="/{k}" {"aria-current=page" if k == current else ""}>{v}</a></li>'
                  for k, v in items)
    return f'<nav aria-label="메일함"><button>메일 쓰기</button><ul>{lis}</ul></nav>'


def mail_list(n, checked=()):
    rows = []
    for i in range(n):
        s, who = random.choice(SUBJ), random.choice(NAMES)
        t = f"{random.randint(1,12)}:{random.randint(10,59)}"
        rows.append(f'<li><div><input type="checkbox" aria-label="선택" {"checked" if i in checked else ""}>'
                    f'<span>{who}</span><a href="/read/{random.randint(1000,99999)}">{s}</a>'
                    f'<span>{t}</span></div></li>')
    return "<ul>" + "".join(rows) + "</ul>" if n else "<p>받은 메일이 없습니다.</p>"


def inbox(n, folder="inbox", modal=False, menu_open=False, logged_in=True, checked=()):
    title = {"inbox": "받은메일함", "sent": "보낸메일함"}[folder]
    dlg = ('<div role="dialog" aria-modal="true" aria-label="환경설정"><h2>환경설정</h2>'
           '<label><input type="checkbox"> 미리보기 표시</label><button>저장</button><button>닫기</button></div>'
           if modal else "")
    tool = ('<div role="toolbar" aria-label="메일 도구"><button>삭제</button><button>답장</button>'
            '<button>전달</button></div>')
    body = (mail_header(logged_in, menu_open) + mail_nav(folder, random.randint(1, 99)) +
            f'<main><h1>{title}</h1>{tool}{mail_list(n, checked)}</main>'
            f'<footer><a href="/help">고객센터</a> © 2026</footer>{dlg}')
    return page(f"{title} ({random.randint(1,99)}) - N 메일", body)


def login():
    body = (mail_header(False) + '<main><h1>로그인</h1><form><input aria-label="아이디">'
            '<input type="password" aria-label="비밀번호"><button>로그인</button></form></main>')
    return page("로그인", body, ad=False)


def video_home(n):
    cards = "".join(
        f'<div class="card"><a href="/watch?v={random.randint(10**6,10**7)}"><img alt=""><h3>{random.choice(VIDS)}</h3></a>'
        f'<a href="/@ch{random.randint(1,99)}">채널{random.randint(1,99)}</a><span>조회수 {random.randint(1,999)}만회 · {random.randint(1,30)}일 전</span></div>'
        for _ in range(n))
    body = ('<header><a href="/">VideoTube</a><div role="search"><input type="search" aria-label="검색">'
            '<button aria-label="검색">🔍</button></div></header>'
            '<nav><a href="/">홈</a><a href="/shorts">쇼츠</a><a href="/subs">구독</a></nav>'
            f'<main><div role="tablist"><button role="tab" aria-selected="true">전체</button>'
            f'<button role="tab" aria-selected="false">음악</button><button role="tab" aria-selected="false">게임</button></div>'
            f'<div>{cards}</div></main>')
    return page("VideoTube", body)


def watch():
    v = random.choice(VIDS)
    comments = "".join(f'<article><a href="/@u{i}">사용자{random.randint(1,999)}</a><p>{random.choice(SUBJ)}</p>'
                       f'<button aria-pressed="false">좋아요 {random.randint(1,999)}</button></article>'
                       for i in range(random.randint(3, 9)))
    side = "".join(f'<li><a href="/watch?v={random.randint(10**6,10**7)}">{random.choice(VIDS)}</a></li>'
                   for _ in range(random.randint(5, 10)))
    body = ('<header><a href="/">VideoTube</a><div role="search"><input type="search" aria-label="검색"></div></header>'
            f'<main><div role="region" aria-label="동영상 플레이어"><button>재생</button><button>전체 화면</button></div>'
            f'<h1>{v}</h1><a href="/@ch{random.randint(1,99)}">채널{random.randint(1,99)}</a>'
            f'<button>구독</button><button aria-pressed="false">좋아요 {random.randint(1,99)}만</button>'
            f'<section aria-label="댓글"><h2>댓글 {random.randint(10,9999)}개</h2>{comments}</section></main>'
            f'<aside aria-label="관련 동영상"><ul>{side}</ul></aside>')
    return page(f"{v} - VideoTube", body)


def generate(out) -> list[str]:
    """out 폴더에 페이지들을 쓰고 이름 목록을 돌려준다."""
    OUT = Path(out)
    OUT.mkdir(parents=True, exist_ok=True)
    random.seed(7)
    for i, t in enumerate(["여름 세일 50%", "신규 가입 혜택", "앱 설치하고 쿠폰 받기"], 1):
        (OUT / f"ad{i}.html").write_text(f'<meta charset="utf-8"><a href="#">{t}</a><button>닫기</button>', encoding="utf-8")
    P = {
        "inbox_a.html": inbox(8), "inbox_b.html": inbox(15), "inbox_c.html": inbox(2),
        "inbox_empty.html": inbox(0), "inbox_modal.html": inbox(8, modal=True),
        "inbox_menu.html": inbox(8, menu_open=True), "inbox_checked.html": inbox(8, checked=(1,)),
        "sent.html": inbox(8, folder="sent"), "login.html": login(),
        "home_a.html": video_home(12), "home_b.html": video_home(20),
        "watch_a.html": watch(), "watch_b.html": watch(),
    }
    for k, v in P.items():
        (OUT / k).write_text(v, encoding="utf-8")
    return list(P)
