"""saesol_gov 정답 그래프. 근거: tests/fixtures/saesol_gov.py (줄 번호는 2026-11-06 기준).

layout() L49-76이 모든 화면에 머리말(사이트 이름 링크, 펼침 메뉴 5개, GET 통합검색 폼, 마이페이지/사이트맵)과
꼬리말(정책 링크 3개, 정부 누리집 모음 외부)을 넣는다.

펼침 메뉴(L50-54, 스크립트 L67-75)는 mini_admin의 Account 메뉴와 다르게 움직인다:
  - 버튼(aria-expanded 토글)을 누르거나 마우스를 올리면(mouseenter) 열리고, 마우스가 그 메뉴 칸(li)을 벗어나면(mouseleave) 닫힌다.
  - 그래서 메뉴를 연 채 본문의 다른 것(탭, 대화상자 버튼 등)을 누르면 마우스가 옮겨 가며 메뉴가 먼저 닫힌다
    → 도착은 메뉴 없는 그 화면(P+탭 등)이지 COMBO가 아니고, 제자리 행동의 self-loop도 P로 간다.
  - 다른 메뉴 버튼을 누르면 앞 메뉴는 닫히고 그 메뉴가 열린다(P+메뉴1 → P+메뉴2).
  - dsl.chrome_inplace는 "바깥 클릭으로 안 닫힘"을 가정하고 메뉴가 하나뿐인 경우를 펼치므로 여기선 안 쓰고,
    같은 모양('P+키', tier='chrome')의 제자리 상태를 g.inplace로 직접 만든다(_chrome_menus).
"""
from eval.graphgold.dsl import OFFSITE, Gold

L = Gold.L

# (메뉴 버튼 이름, 상태 키, [(하위 링크 이름, 도착 상태)]) — L24-30
MENUS = [
    ("민원", "m-minwon", [("민원 신청", "apply_list"), ("신청 내역 조회", "app_list"), ("서식 내려받기", "forms")]),
    ("생활 정보", "m-life", [("생활 쓰레기 배출", "waste"), ("공영 주차장", "parking"), ("버스·지하철", "transit")]),
    ("시설 예약", "m-facility", [("체육관", "gym"), ("회의실", "rooms")]),
    ("새솔 소식", "m-news", [("공지사항", "notice_list"), ("보도자료", "press")]),
    ("시청 안내", "m-about", [("찾아오시는 길", "map"), ("조직도", "org"), ("부서 전화번호", "phone")]),
]
# 민원 종류(L31-34): (키, 상태 id, 화면 이름)
KINDS = [("move-in", "apply_movein", "전입 신고"), ("resident-copy", "apply_copy", "주민등록표 등본 발급"),
         ("bulky-waste", "apply_bulky", "대형 폐기물 배출 신고"), ("road-damage", "apply_road", "도로 파손 신고")]
# 신청 내역(L36): i번째 = 접수번호 2026-(1001+i), 상태 ("접수","처리 중","완료")[i % 3]. 완료면 취소 버튼이 없다(L156).
DONE = [str(1001 + i) for i in range(25) if i % 3 == 2]
OPEN = [str(1001 + i) for i in range(25) if i % 3 != 2]


def _chrome_menus(g: Gold):
    """기본 화면 P마다 메뉴 5개의 'P+키' 제자리 상태(tier chrome). 위 모듈 설명 참고."""
    bases = [sid for sid, s in g.states.items() if s["base"] is None]
    page_own = {p: list(g.own[p]) for p in bases}          # 메뉴 트리거를 넣기 전 본문 전이
    for p in bases:
        for name, key, _ in MENUS:
            g.t(p, "button", name, f"{p}+{key}", src_ref="L51, L72-73")
    # P의 다른 제자리 상태(탭/대화상자/단계/펼침)는 P의 전이를 물려받으며 메뉴 트리거 → COMBO가 된다(dsl 펼침 규칙).
    for p in bases:
        s = g.states[p]
        for name, key, items in MENUS:
            nid = g.inplace(f"{p}+{key}", p, {k: s["ui"][k] + (["button:" + name] if k == "expanded" else [])
                                              for k in ("overlays", "expanded", "selected")},
                            title=f"{s['title']} + {name} 메뉴", src="L50-54, 스크립트 L67-75", tier="chrome")
            for nm, dst in items:
                g.t(nid, "link", nm, dst, src_ref="L53")
            g.t(nid, "button", name, p, note="다시 누르면 닫힘(L72, 마우스를 올린 지 0.5초가 지난 뒤)", src_ref="L72")
            for nm2, key2, _ in MENUS:
                if nm2 != name:
                    g.t(nid, "button", nm2, f"{p}+{key2}",
                        note="마우스가 옮겨 가며 앞 메뉴는 mouseleave로 닫히고 이 메뉴가 열림", src_ref="L73-74")
            for t in page_own[p]:
                if not t["nav"]:                           # 메뉴는 마우스가 떠나며 닫힘 → 도착은 P에서와 같음
                    g.own[nid].append(dict(t, note=(t["note"] + " / " if t["note"] else "") + "메뉴는 mouseleave로 닫힘(L74)"))


def build() -> Gold:
    g = Gold("saesol-gov", "tests/fixtures/saesol_gov.py", "saesol-gov-g1",
             notes="픽스처 코드를 읽고 손으로 적음(지도/빌더 출력 안 봄). 라우트 route() L269-311, 화면 함수 L106-257. "
                   "신청서 1→2→3단계(L126-140)는 같은 URL의 제자리 단계인데 관측기 ui(대화상자/펼침/탭)에 차이가 안 나서 "
                   "단계 상태들의 (URL, ui)가 같다(알려진 한계: 검사기는 단계를 구분 못 하고, 지도의 단계 상태도 ui로는 못 가름).",
             out_of_scope=[
                 "입력칸/선택칸/체크칸 행동(type/select/check): 폼 칸은 상태를 안 바꿈. 제출(submit)만 전이로 셈",
                 "제자리 UI 두 개를 동시에 연 조합(탭 + 메뉴, 대화상자 + 탭, 신청서 2/3단계 + 메뉴, 조직도 부서 두 개 펼침 등) = COMBO",
                 "404 화면: 서식 '내려받기' 링크 5개(/files/form-N.hwp, L165)와 '첨부 파일 보기'(/files/attach.pdf, L159)는 "
                 "라우트가 없어 404 → 전이로 안 셈",
                 "POST 응답 '처리되었습니다' 쪽지(do_POST L328-330: 설정 저장, 예약 신청 결과)",
                 "메뉴를 마우스 올림(hover)으로 여는 길: 결과 ui가 클릭과 같아(button:<메뉴> 펼침) 클릭 전이 하나로만 셈. "
                 "마우스가 메뉴 칸을 떠나 닫히는 것(요소 없는 행동)도 전이로 안 셈",
             ])
    g.layout("main", [
        L("link", r"새솔시 민원 포털", "home", src_ref="L59"),
        L("button", r"검색", "search_results", kind="submit",
          note="GET 폼 /search?q=… (빈 칸이면 /search 안내 화면)", src_ref="L61-62"),
        L("link", r"마이페이지", "my", src_ref="L63"),
        L("link", r"사이트맵", "sitemap", src_ref="L63"),
        L("link", r"개인정보 처리방침", "privacy", src_ref="L65"),
        L("link", r"이용약관", "terms", src_ref="L65"),
        L("link", r"저작권 정책", "copyright", src_ref="L65"),
        L("link", r"정부 누리집 모음", OFFSITE, src_ref="L66 https://example.org/gov"),
    ])

    # ── 첫 화면 ──
    g.page("home", r"/", ["/"], layout="main", entry=True, title="첫 화면", src="home() L106-113")
    g.t("home", "link", r"전입 신고 하기", "apply_movein", src_ref="L107")
    g.t("home", "link", r"등본 발급 신청", "apply_copy", src_ref="L107")
    g.t("home", "link", r"대형 폐기물 신고", "apply_bulky", src_ref="L108")
    g.t("home", "link", r"주차장 안내", "parking", src_ref="L108")
    g.t("home", "link", r"(?!공지 더 보기$).+", "notice", collection=True, region="최근 공지", note="최근 공지 3개",
        src_ref="L110, L113")
    g.t("home", "link", r"공지 더 보기", "notice_list", src_ref="L113")

    # ── 민원 ──
    g.page("apply_list", r"/minwon/apply", ["/minwon/apply"], layout="main", title="민원 신청(종류 고르기)",
           src="apply_list() L116-118")
    for _, sid, nm in KINDS:
        g.t("apply_list", "link", nm, sid, src_ref="L117")

    for key, sid, nm in KINDS:
        g.page(sid, rf"/minwon/apply/{key}", [f"/minwon/apply/{key}"], layout="main", title=f"{nm} 신청서 1단계(신청인 정보)",
               src="apply_form() L121-140" + (", 2단계에 '받는 방법' 선택칸(L123-124)" if key == "resident-copy" else ""))
        s2 = g.inplace(f"{sid}+s2", sid, {}, title=f"{nm} 신청서 2단계(신청 내용)", src="L130-131, L136-138")
        s3 = g.inplace(f"{sid}+s3", sid, {}, hide=["다음 단계"], title=f"{nm} 신청서 3단계(확인 및 제출)",
                       src="L132-133, L136-139")
        g.t(sid, "button", r"다음 단계", s2, note="제자리 단계 바꿈(ui 차이 없음)", src_ref="L129, L137")
        g.t(s2, "button", r"이전 단계", sid, src_ref="L131, L138")
        g.t(s2, "button", r"다음 단계", s3, src_ref="L131, L137")
        g.t(s3, "button", r"이전 단계", s2, src_ref="L133, L138")
        g.t(s3, "button", r"신청서 제출", s3, irreversible=True,
            note=f"fetch POST /api/minwon/{key}, 화면은 그대로('접수되었습니다.' 쪽지)", src_ref="L133, L139-140")

    g.page("app_list", r"/minwon/list(\?page=\d+)?", ["/minwon/list", "/minwon/list?page=2", "/minwon/list?page=3"],
           layout="main", title="신청 내역 조회", src="app_list() L143-148")
    g.t("app_list", "link", r"2026-(" + "|".join(OPEN) + ")", "app_detail", collection=True,
        note="취소할 수 있는 신청(접수/처리 중) 행", src_ref="L145")
    g.t("app_list", "link", r"2026-(" + "|".join(DONE) + ")", "app_detail_done", collection=True,
        note="처리 완료 행(취소 버튼 없는 상세로 감)", src_ref="L145, L156")
    g.t("app_list", "link", r"[1-3]|다음", "app_list", collection=True, region="쪽 번호", note="3쪽 + 다음",
        src_ref="L100-103, L148")

    tabs_d = [("처리 현황", None), ("신청 내용", "content"), ("첨부 서류", "attach")]
    for sid, nos, ttl in (("app_detail", OPEN, "신청 상세(취소 가능)"), ("app_detail_done", DONE, "신청 상세(처리 완료)")):
        g.page(sid, r"/minwon/list/2026-(" + "|".join(nos) + ")", [f"/minwon/list/2026-{n}" for n in nos[:4]],
               ui={"selected": ["tab:처리 현황"]}, layout="main", title=ttl + " / 처리 현황 탭", src="app_detail() L151-160")
        tab_ids = {nm: (sid if k is None else f"{sid}+{k}") for nm, k in tabs_d}
        for nm, k in tabs_d[1:]:
            g.inplace(tab_ids[nm], sid, {"selected": [f"tab:{nm}"]}, title=f"{ttl} / {nm} 탭", src="tabs() L79-88, L158-159")
        for here in tab_ids.values():
            for nm, _ in tabs_d:
                g.t(here, "tab", nm, tab_ids[nm], src_ref="L81, L86-88, L158-159")
        g.t(sid, "link", r"목록으로", "app_list", src_ref="L160")
    g.inplace("app_detail+cancel", "app_detail", {"overlays": ["dialog:신청을 취소할까요?"], "selected": ["tab:처리 현황"]},
              title="신청 상세 / 신청 취소 확인 대화상자", src="modal() L91-97, L153-156")
    g.t("app_detail", "button", r"신청 취소", "app_detail+cancel", src_ref="L92, L96, L153")
    g.t("app_detail+cancel", "button", r"닫기", "app_detail", src_ref="L94, L97")
    g.t("app_detail+cancel", "button", r"취소 확정", "app_detail+cancel", irreversible=True,
        note="fetch POST /api/minwon/<번호>/cancel, 대화상자는 그대로 열려 있음", src_ref="L154-155")

    g.page("forms", r"/minwon/forms", ["/minwon/forms"], layout="main", title="서식 내려받기",
           src="forms_page() L163-166 ('내려받기' 링크는 404라 범위 밖)")

    # ── 생활 정보 ──
    g.page("waste", r"/life/waste", ["/life/waste"], ui={"selected": ["tab:일반 쓰레기"]}, layout="main",
           title="생활 쓰레기 배출 / 일반 쓰레기 탭", src="waste() L169-174")
    w_tabs = [("일반 쓰레기", "waste"), ("음식물", "waste+food"), ("재활용", "waste+recycle"), ("대형 폐기물", "waste+bulky")]
    for nm, sid in w_tabs[1:]:
        g.inplace(sid, "waste", {"selected": [f"tab:{nm}"]}, title=f"생활 쓰레기 배출 / {nm} 탭", src="tabs() L79-88, L170-174")
    for _, here in w_tabs:
        for nm, sid in w_tabs:
            g.t(here, "tab", nm, sid, src_ref="L81, L86-88, L170")
    g.t("waste+bulky", "link", r"대형 폐기물 배출 신고", "apply_bulky", src_ref="L174")

    g.page("parking", r"/life/parking", ["/life/parking"], layout="main", title="공영 주차장", src="parking() L177-180")
    g.inplace("parking+fee", "parking", {"overlays": ["dialog:주차 요금표"]}, title="공영 주차장 / 주차 요금표 대화상자",
              src="modal() L91-97, L180")
    g.t("parking", "button", r"요금표 보기", "parking+fee", src_ref="L92, L96, L180")
    g.t("parking+fee", "button", r"닫기", "parking", src_ref="L94, L97")

    # ── 시설 예약 ──
    for sid, key, ttl in (("gym", "gym", "체육관"), ("rooms", "rooms", "회의실")):
        g.page(sid, rf"/facility/{key}", [f"/facility/{key}"], layout="main", title=f"{ttl} 예약 안내", src="facility() L183-188")
        g.t(sid, "link", r"예약하기", "reserve", collection=True, note="시설 2개", src_ref="L187")
    g.page("reserve", r"/facility/reserve(\?f=[^&]*)?",
           ["/facility/reserve?f=gym-a", "/facility/reserve?f=room-2", "/facility/reserve"], layout="main",
           title="시설 예약 신청", src="reserve() L191-196")
    g.t("reserve", "button", r"예약 신청", "reserve", kind="submit", irreversible=True,
        note="POST /facility/reserve → '처리되었습니다' 쪽지(범위 밖). 도착은 reserve로 둠", src_ref="L193-196, L328-330")

    # ── 새솔 소식 ──
    q = r"(q=[^&]*|page=\d+)"
    g.page("notice_list", rf"/news/notice(\?{q}(&{q})?)?",
           ["/news/notice", "/news/notice?page=2", "/news/notice?q=%EC%A0%9C%EC%84%A4", "/news/notice?q=test&page=1"],
           layout="main", title="공지사항 목록", src="notice_list() L199-206")
    g.t("notice_list", "link", r".+", "notice", collection=True, region=r"^main$", note="한 쪽에 10개", src_ref="L202, L206")
    g.t("notice_list", "link", r"[1-4]|다음", "notice_list", collection=True, region="쪽 번호", note="4쪽 + 다음",
        src_ref="L100-103, L206")
    g.t("notice_list", "button", r"공지 검색", "notice_list", kind="submit",
        note="GET /news/notice?q=… (결과 0건이어도 같은 화면)", src_ref="L205-206")
    g.page("notice", r"/news/notice/\d+", ["/news/notice/40", "/news/notice/31", "/news/notice/9"], layout="main",
           title="공지 상세", src="notice() L209-211")
    g.t("notice", "link", r"목록", "notice_list", src_ref="L211")

    # ── 시청 안내 ──
    g.page("org", r"/about/org", ["/about/org"], layout="main", title="조직도", src="org() L214-221")
    deps = [("행정국", "org+admin"), ("복지국", "org+welfare"), ("환경국", "org+env")]
    for nm, sid in deps:
        g.inplace(sid, "org", {"expanded": [f"button:{nm}"]}, title=f"조직도 / {nm} 펼침", src="L216-217, L219-221")
        g.t("org", "button", nm, sid, src_ref="L216, L219-221")
        g.t(sid, "button", nm, "org", note="다시 누르면 접힘", src_ref="L219-221")

    # ── 마이페이지 ──
    g.page("my", r"/my", ["/my"], ui={"selected": ["tab:내 정보"]}, layout="main", title="마이페이지 / 내 정보 탭",
           src="my_page() L224-229")
    m_tabs = [("내 정보", "my"), ("알림 설정", "my+alarm"), ("내 신청", "my+apps")]
    for nm, sid in m_tabs[1:]:
        g.inplace(sid, "my", {"selected": [f"tab:{nm}"]}, title=f"마이페이지 / {nm} 탭", src="tabs() L79-88, L227-229",
                  hide=["회원 탈퇴"])
    for _, here in m_tabs:
        for nm, sid in m_tabs:
            g.t(here, "tab", nm, sid, src_ref="L81, L86-88, L227")
    g.t("my", "link", r"회원 탈퇴", "withdraw", src_ref="L228")
    g.t("my+alarm", "button", r"설정 저장", "my+alarm", kind="submit", irreversible=True,
        note="POST /my/alarm → '처리되었습니다' 쪽지(범위 밖). 도착은 my+alarm으로 둠", src_ref="L225-226, L328-330")
    g.t("my+apps", "link", r"신청 내역 조회로 가기", "app_list", src_ref="L229")
    g.page("withdraw", r"/my/withdraw", ["/my/withdraw"], layout="main", title="회원 탈퇴", src="withdraw() L232-236")
    g.t("withdraw", "button", r"탈퇴하기", "withdraw", irreversible=True,
        note="fetch POST /api/my/withdraw, 화면은 그대로('탈퇴 처리되었습니다.' 쪽지)", src_ref="L234-236")

    # ── 통합검색 ──
    g.page("search_empty", r"/search(\?q=)?", ["/search", "/search?q="], layout="main", title="통합검색 안내(검색어 없음)",
           src="search() L240-241")
    g.page("search_results", r"/search\?(q=[^&]+(&page=\d+)?|page=\d+&q=[^&]+)",
           ["/search?q=신고+등본", "/search?q=test", "/search?q=test&page=2", "/search?page=3&q=test"],
           layout="main", title="통합검색 결과", src="search() L242-247")
    kind_names = [nm for _, _, nm in KINDS]
    g.t("search_results", "link", r"(?!(" + "|".join(kind_names) + r")$).+", "notice", collection=True, region=r"^main$",
        note="공지 결과(맞는 게 없으면 앞 25개, L243)", src_ref="L242-244")
    for _, sid, nm in KINDS:
        g.t("search_results", "link", nm, sid, collection=True, region=r"^main$",
            note="민원 종류 결과(검색어가 그 이름에 맞을 때만, 예: '신고 등본')", src_ref="L242-244")
    g.t("search_results", "link", r"[1-3]|다음", "search_results", collection=True, region="쪽 번호",
        note="최대 3쪽 + 다음", src_ref="L100-103, L245-247")

    # ── 사이트맵, 단순 화면 ──
    g.page("sitemap", r"/sitemap", ["/sitemap"], layout="main", title="사이트맵", src="sitemap() L250-253")
    for _, _, items in MENUS:
        for nm, dst in items:
            g.t("sitemap", "link", nm, dst, src_ref="L251")
    for sid, path, ttl in (("transit", "/life/transit", "버스·지하철"), ("press", "/news/press", "보도자료"),
                           ("map", "/about/map", "찾아오시는 길"), ("phone", "/about/phone", "부서 전화번호"),
                           ("privacy", "/policy/privacy", "개인정보 처리방침"), ("terms", "/policy/terms", "이용약관"),
                           ("copyright", "/policy/copyright", "저작권 정책")):
        g.page(sid, path, [path], layout="main", title=ttl, src="simple() L256-266")

    _chrome_menus(g)
    return g
