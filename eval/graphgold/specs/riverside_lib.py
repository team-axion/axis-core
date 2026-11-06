"""riverside_lib 정답 그래프. 근거: tests/fixtures/riverside_lib.py (줄 번호는 2026-11-06 기준).

layout() L61-89가 모든 화면에 머리말(사이트 이름 링크, 펼침 메뉴 4개 Discover/Services/Events/Visit, GET 검색 폼, My account)과
꼬리말(Accessibility, Privacy, Careers 외부, 소식지 구독 POST 폼)을 넣는다.

머리말 메뉴(L62-66, 스크립트 L80-88)는 mini_admin의 Account 메뉴와 다르게 움직인다:
  - 누르면 열림(aria-expanded 토글). 마우스를 올려도(mouseenter) 열리고, 마우스가 메뉴 칸(li)을 벗어나면(mouseleave) 닫힌다.
  - 올림 -> 누름 순서에서 500ms 안의 누름은 닫지 않는다(L83, L85). 열린 뒤 다시 누르면 닫힘.
  그래서 DSL의 chrome_inplace(바깥 클릭으로 안 닫힘, 다른 제자리 행동 = COMBO)를 쓰지 않고, 기본 화면 P마다 'P+<메뉴>'
  제자리 상태(tier='chrome')를 직접 만든다. 메뉴가 열린 화면에서 메뉴 칸 밖의 무엇을 누르면 마우스가 칸을 벗어나 메뉴가
  먼저 닫히므로, 그 행동의 도착은 메뉴 없는 P에서 누른 것과 같다(COMBO 아님). 다른 메뉴 단추를 누르면 그 메뉴로 바뀐다.
"""
import re

from eval.graphgold.dsl import OFFSITE, Gold
from tests.fixtures.riverside_lib import BOOKS, EVENTS

L = Gold.L


def esc(s: str) -> str:
    """정규식 특수 문자만 막음(re.escape는 빈칸까지 막아 이름이 읽기 어려움)."""
    return re.sub(r"([.^$*+?()\[\]{}|\\])", r"\\\1", s)


# 자료/행사 제목(픽스처 데이터 L34-46, L50-58). 묶음 전이(collection)의 이름 정규식.
BOOK = "|".join(esc(t) for t, _, _ in BOOKS.values())
EVENT = "|".join(esc(t) for _, t, _ in EVENTS)

MENUS = {  # 키: (단추 이름, [(하위 링크 이름, 도착)]) — L28-33
    "discover": ("Discover", [("Search the catalog", "catalog"), ("New arrivals", "new_arrivals"),
                              ("Staff picks", "staff_picks")]),
    "services": ("Services", [("Study rooms", "rooms"), ("Interlibrary loan", "ill"),
                              ("Printing & scanning", "printing")]),
    "events": ("Events", [("All events", "events"), ("Kids & teens", "events")]),
    "visit": ("Visit", [("Hours & locations", "hours"), ("Contact us", "contact"),
                        ("Borrowing policies", "policies")]),
}


def build() -> Gold:
    g = Gold("riverside-lib", "tests/fixtures/riverside_lib.py", "riverside-lib-g1",
             notes="픽스처 코드를 읽고 손으로 적음(지도/빌더 출력 안 봄). 라우트 route() L263-303, 화면 함수 L124-260. "
                   "머리말 메뉴 4개는 마우스가 벗어나면 닫히는 메뉴라 chrome_inplace 대신 화면마다 직접 펼침(모듈 설명). "
                   "스터디룸 3단계(L182-202)는 한 URL·제자리 단계인데 관측기 ui가 단계마다 같다(대화상자/aria-expanded/"
                   "aria-selected 없음, fieldset hidden만 바뀜). 할 수 있는 일이 단계마다 달라서 상태 3개(rooms, rooms+step2, "
                   "rooms+step3)로 적었지만 (URL, ui)로는 셋이 구별 안 됨(알려진 한계). "
                   "POST 결과 'Done' 쪽지(L322-324)는 범위 밖이라 POST 폼 제출의 도착은 누른 화면으로 둠(mini_admin 관례). "
                   "메뉴는 마우스 올림으로도 열리지만(L86) 같은 ui(aria-expanded) 상태라 누름(click) 전이만 셈.",
             out_of_scope=[
                 "입력칸/선택칸 행동(type/select/라디오): 검색어, 지점 고르기, 방 고르기, 날짜/시간 등. 제출(submit)만 전이로 셈",
                 "제자리 UI 두 개를 동시에 연 조합(탭 + 대화상자, 메뉴 + 탭/대화상자/단계, 펼침 두 개 등) = COMBO",
                 "404 화면(없는 자료/행사 번호 등), POST 응답 'Done' 쪽지(/newsletter, /services/ill, /visit/contact 제출 결과)",
                 "메뉴 마우스 올림(hover) 전이: 누름과 같은 상태로 가므로 따로 안 셈",
                 "행사 'Add to calendar'로 받는 .ics 파일 자체(L317-318): 화면이 아니라 내려받기",
             ])
    g.layout("main", [
        L("link", r"Riverside Public Library", "home", src_ref="L71"),
        L("button", r"Go", "catalog_results", kind="submit",
          note="GET 폼 /catalog?q=… (빈 칸이면 /catalog 안내 화면)", src_ref="L73-74, L272"),
        L("link", r"My account", "account", src_ref="L75"),
        L("link", r"Accessibility", "accessibility", src_ref="L77"),
        L("link", r"Privacy", "privacy", src_ref="L77"),
        L("link", r"Careers", OFFSITE, src_ref="L77 https://example.org/jobs"),
    ])

    # ── 화면 ──
    g.page("home", r"/", ["/"], layout="main", entry=True, title="Home", src="home() L124-129")
    g.t("home", "link", BOOK, "item", collection=True, region="Featured", note="추천 책 3권", src_ref="L125, L128")
    g.t("home", "link", EVENT, "event", collection=True, region="Coming up", note="행사 3개", src_ref="L126, L129")
    g.t("home", "link", r"See all events", "events", src_ref="L129")

    g.page("catalog", r"/catalog(\?((q=|page=\d+)(&(q=|page=\d+))?)?)?", ["/catalog", "/catalog?q="],
           layout="main", title="Search the catalog 안내(검색어 없음)", src="catalog() L133-135")
    g.t("catalog", "link", r"New arrivals", "new_arrivals", src_ref="L135")
    g.t("catalog", "link", r"Staff picks", "staff_picks", src_ref="L135")

    g.page("catalog_results", r"/catalog\?(q=[^&]+(&page=\d+)?|page=\d+&q=[^&]+)",
           ["/catalog?q=test&page=2", "/catalog?q=python", "/catalog?q=river", "/catalog?q=test&page=3"],
           layout="main", title="검색 결과", src="catalog() L136-142, pager() L117-121")
    g.t("catalog_results", "link", BOOK, "item", collection=True, note="한 쪽 8권", src_ref="L139-141")
    g.t("catalog_results", "link", r"\d+", "catalog_results", collection=True, region="Pages", note="쪽 번호 1-3",
        src_ref="L119, L142")
    g.t("catalog_results", "link", r"Previous", "catalog_results", region="Pages", note="2쪽부터", src_ref="L118")
    g.t("catalog_results", "link", r"Next", "catalog_results", region="Pages", note="마지막 쪽 빼고", src_ref="L120")

    g.page("new_arrivals", r"/catalog/new", ["/catalog/new"], layout="main", title="New arrivals",
           src="booklist() L155-157, L273-274")
    g.t("new_arrivals", "link", BOOK, "item", collection=True, note="8권", src_ref="L47, L156")
    g.page("staff_picks", r"/lists/staff-picks", ["/lists/staff-picks"], layout="main", title="Staff picks",
           src="booklist() L155-157, L275-276 (New arrivals와 같은 함수지만 다른 라우트·다른 목록이라 따로)")
    g.t("staff_picks", "link", BOOK, "item", collection=True, note="4권", src_ref="L156, L276")

    # 자료 상세: 탭 3개 + Place hold 대화상자
    g.page("item", r"/catalog/item/\d+", ["/catalog/item/101", "/catalog/item/104", "/catalog/item/118",
                                          "/catalog/item/125"],
           ui={"selected": ["tab:Details"]}, layout="main", title="자료 상세", src="item() L145-152")
    g.inplace("item+availability", "item", {"selected": ["tab:Availability"]}, title="자료 상세 / Availability 탭",
              src="L150, 탭 스크립트 L98-100")
    g.inplace("item+reviews", "item", {"selected": ["tab:Reviews"]}, title="자료 상세 / Reviews 탭", src="L151, L98-100")
    g.inplace("item+hold", "item", {"overlays": ["dialog:Place a hold"], "selected": ["tab:Details"]},
              title="자료 상세 / Place a hold 대화상자", src="L147-148, modal() L103-109")
    for s in ("item", "item+availability", "item+reviews"):
        g.t(s, "tab", r"Details", "item", src_ref="L150")
        g.t(s, "tab", r"Availability", "item+availability", src_ref="L150")
        g.t(s, "tab", r"Reviews", "item+reviews", src_ref="L151")
    g.t("item", "button", r"Place hold", "item+hold", src_ref="L104, L108")
    g.t("item", "link", r"Back to search", "catalog", note="/catalog = 검색어 없는 안내 화면", src_ref="L152")
    g.t("item+hold", "button", r"Confirm hold", "item+hold", irreversible=True,
        note="fetch POST /api/holds/<id>, 화면·대화상자 그대로", src_ref="L148, post_button() L112-114")
    g.t("item+hold", "button", r"Close", "item", src_ref="L106, L109")

    # My account: 탭 Loans / Holds / Fines
    g.page("account", r"/account", ["/account"], ui={"selected": ["tab:Loans"]}, layout="main", title="My account",
           src="account() L160-165")
    g.inplace("account+holds", "account", {"selected": ["tab:Holds"]}, hide=["Renew"],
              title="My account / Holds 탭", src="L164, L98-100")
    g.inplace("account+fines", "account", {"selected": ["tab:Fines"]}, hide=["Renew"],
              title="My account / Fines 탭", src="L165, L98-100")
    for s in ("account", "account+holds", "account+fines"):
        g.t(s, "tab", r"Loans", "account", src_ref="L164")
        g.t(s, "tab", r"Holds", "account+holds", src_ref="L164")
        g.t(s, "tab", r"Fines", "account+fines", src_ref="L165")
    g.t("account", "button", r"Renew", "account", collection=True, irreversible=True,
        note="대출 3건 각각, fetch POST /api/loans/<id>/renew, 화면 그대로", src_ref="L161, L112-114")
    g.t("account", "link", r"Close my account", "close_account", src_ref="L165")
    g.t("account+holds", "link", r"The Night Train|The Silver Key", "hold_detail", collection=True,
        note="예약 2건", src_ref="L49, L162")

    g.page("hold_detail", r"/account/holds/\d+", ["/account/holds/104", "/account/holds/112"], layout="main",
           title="예약 상세", src="hold_detail() L168-173")
    g.inplace("hold_detail+cancel", "hold_detail", {"overlays": ["dialog:Cancel this hold?"]},
              title="예약 상세 / Cancel this hold? 대화상자", src="L170-171, modal() L103-109")
    g.t("hold_detail", "button", r"Cancel hold", "hold_detail+cancel", src_ref="L170, L104")
    g.t("hold_detail", "link", r"Back to my account", "account", src_ref="L173")
    g.t("hold_detail+cancel", "button", r"Yes, cancel hold", "hold_detail+cancel", irreversible=True,
        note="fetch POST /api/holds/<id>/cancel, 화면·대화상자 그대로", src_ref="L171, L112-114")
    g.t("hold_detail+cancel", "button", r"Close", "hold_detail", src_ref="L106, L109")

    g.page("close_account", r"/account/close", ["/account/close"], layout="main", title="Close account",
           src="close_account() L176-179")
    g.t("close_account", "button", r"Close my account permanently", "close_account", irreversible=True,
        note="fetch POST /api/account/close, 화면 그대로", src_ref="L179, L112-114")

    # 스터디룸 예약: 한 화면 3단계(fieldset hidden 토글). 관측기 ui는 세 단계 모두 같음(알려진 한계, notes).
    g.page("rooms", r"/rooms", ["/rooms"], layout="main", title="Study rooms / 1단계 방 고르기", src="rooms() L182-202")
    g.inplace("rooms+step2", "rooms", {}, title="Study rooms / 2단계 날짜·시간", src="L189-192, show() L198-200")
    g.inplace("rooms+step3", "rooms", {}, hide=["Continue"], title="Study rooms / 3단계 연락처",
              src="L193-195, L198-201")
    g.t("rooms", "button", r"Continue", "rooms+step2", note="방을 안 골라도 넘어감(검사 없음)", src_ref="L188, L199")
    g.t("rooms+step2", "button", r"Back", "rooms", src_ref="L192, L200")
    g.t("rooms+step2", "button", r"Continue", "rooms+step3", src_ref="L192, L199")
    g.t("rooms+step3", "button", r"Back", "rooms+step2", src_ref="L195, L200")
    g.t("rooms+step3", "button", r"Submit booking", "rooms+step3", irreversible=True,
        note="fetch POST /api/rooms/book 뒤 'Booked.' 글만, 단계 그대로", src_ref="L195, L201-202")

    # 행사: 목록(대상 거르기 + 4쪽) / 상세
    g.page("events", r"/events(\?(audience=\w*|page=\d+)(&(audience=\w*|page=\d+))?)?",
           ["/events?page=2", "/events", "/events?audience=kids", "/events?audience=adults&page=2", "/events?page=4"],
           layout="main", title="행사 목록(대상 거르기는 같은 화면)", src="events() L205-212")
    g.t("events", "link", r"Everyone", "events", src_ref="L210")
    g.t("events", "link", r"Kids & teens", "events", note="?audience=kids (teens 포함, L206)", src_ref="L210")
    g.t("events", "link", r"Adults", "events", src_ref="L210")
    g.t("events", "link", EVENT, "event", collection=True, note="한 쪽 8개", src_ref="L208")
    g.t("events", "link", r"\d+", "events", collection=True, region="Pages", note="쪽 번호(전체 4쪽, 거르면 2쪽)",
        src_ref="L119, L212")
    g.t("events", "link", r"Previous", "events", region="Pages", note="2쪽부터", src_ref="L118")
    g.t("events", "link", r"Next", "events", region="Pages", note="마지막 쪽 빼고", src_ref="L120")

    g.page("event", r"/events/\d+", ["/events/1", "/events/7", "/events/20", "/events/32"], layout="main",
           title="행사 상세", src="event() L215-218")
    g.t("event", "button", r"Register", "event", irreversible=True, note="fetch POST /api/events/<id>/register",
        src_ref="L218, L112-114")
    g.t("event", "link", r"Add to calendar", "event", nav=False,
        note=".ics 파일 내려받기(text/calendar, L317-318): 새 화면 없이 그대로", src_ref="L218")
    g.t("event", "link", r"All events", "events", src_ref="L218")

    g.page("ill", r"/services/ill", ["/services/ill"], layout="main", title="Interlibrary loan", src="ill() L221-224")
    g.t("ill", "button", r"Submit request", "ill", kind="submit", irreversible=True,
        note="POST /services/ill → 'Done' 쪽지(범위 밖). 도착은 ill로 둠", src_ref="L223-224, do_POST L322-324")

    g.page("printing", r"/services/printing", ["/services/printing"], layout="main", title="Printing & scanning",
           src="printing() L227-229")
    g.inplace("printing+prices", "printing", {"overlays": ["dialog:Printing prices"]},
              title="Printing / Printing prices 대화상자", src="L229, modal() L103-109")
    g.t("printing", "button", r"See prices", "printing+prices", src_ref="L229, L104")
    g.t("printing+prices", "button", r"Close", "printing", src_ref="L106, L109")

    g.page("hours", r"/visit/hours", ["/visit/hours"], ui={"selected": ["tab:Central"]}, layout="main",
           title="Hours & locations", src="hours() L232-235")
    g.inplace("hours+eastside", "hours", {"selected": ["tab:Eastside"]}, title="Hours / Eastside 탭", src="L234")
    g.inplace("hours+westside", "hours", {"selected": ["tab:Westside"]}, title="Hours / Westside 탭", src="L235")
    for s in ("hours", "hours+eastside", "hours+westside"):
        g.t(s, "tab", r"Central", "hours", src_ref="L234")
        g.t(s, "tab", r"Eastside", "hours+eastside", src_ref="L234")
        g.t(s, "tab", r"Westside", "hours+westside", src_ref="L235")

    g.page("contact", r"/visit/contact", ["/visit/contact"], layout="main", title="Contact us", src="contact() L238-241")
    g.t("contact", "button", r"Send message", "contact", kind="submit", irreversible=True,
        note="POST /visit/contact → 'Done' 쪽지(범위 밖). 도착은 contact로 둠", src_ref="L240-241, do_POST L322-324")

    # 이용 규정: 펼침 3개(aria-expanded, 서로 독립. 두 개 이상 펼친 조합 = COMBO)
    g.page("policies", r"/visit/policies", ["/visit/policies"], layout="main", title="Borrowing policies",
           src="policies() L244-252")
    secs = (("limits", "Borrowing limits"), ("late", "Late returns"), ("internet", "Internet use"))
    for k, nm in secs:
        g.inplace(f"policies+{k}", "policies", {"expanded": [f"button:{nm}"]}, title=f"Borrowing policies / {nm} 펼침",
                  src="L247, 스크립트 L250-252")
        g.t("policies", "button", esc(nm), f"policies+{k}", src_ref="L247, L250-252")
        g.t(f"policies+{k}", "button", esc(nm), "policies", note="다시 누르면 접힘", src_ref="L251-252")

    g.page("accessibility", r"/accessibility", ["/accessibility"], layout="main", title="Accessibility",
           src="simple() L255-260")
    g.page("privacy", r"/privacy", ["/privacy"], layout="main", title="Privacy", src="simple() L255-260")

    # ── 모든 기본 화면 공통: 소식지 구독(POST 폼, 도착은 그 화면으로 둠) + 머리말 메뉴 ──
    bases = [sid for sid, s in g.states.items() if not s["base"]]
    for p in bases:
        g.t(p, "button", r"Subscribe", p, kind="submit", irreversible=True,
            note="꼬리말 POST /newsletter → 'Done' 쪽지(범위 밖). 도착은 누른 화면으로 둠", src_ref="L78, do_POST L322-324")
    for p in bases:
        for k, (btn, _) in MENUS.items():
            g.t(p, "button", btn, f"{p}+{k}", src_ref="L63, 스크립트 L85-86")
    for p in bases:
        base_own = list(g.own[p])
        for k, (btn, items) in MENUS.items():
            nid = g.inplace(f"{p}+{k}", p, {**g.states[p]["ui"], "expanded": g.states[p]["ui"]["expanded"] + [f"button:{btn}"]},
                            tier="chrome", title=g.states[p]["title"] + f" + {btn} 메뉴",
                            src="L62-66 + 스크립트 L80-88(누름 토글, 마우스 벗어나면 닫힘)")
            own = g.own[nid]
            own.append(L("button", btn, p, note="열린 뒤 다시 누르면 닫힘(올림 직후 500ms 안의 누름은 안 닫음, L85)",
                         src_ref="L85"))
            for nm, dst in items:
                own.append(L("link", esc(nm), dst, src_ref="L65"))
            for t in base_own:          # 메뉴 칸 밖을 누르면 마우스가 벗어나 메뉴가 닫힘 → P에서 누른 것과 같은 도착
                if t["role"] == "button" and t["name"] == btn:
                    continue
                own.append(dict(t, note=(t["note"] + " / " if t["note"] else "") + "메뉴는 mouseleave로 닫힘(L87)"
                                if not t["nav"] else t["note"]))
    return g

