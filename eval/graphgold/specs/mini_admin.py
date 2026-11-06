"""mini_admin 정답 그래프. 근거: tests/fixtures/mini_admin.py (줄 번호는 2026-11-06 main 기준).

layout() L39-62가 모든 화면에 머리말(nav 5개, GET 검색 폼, Account 메뉴)과 꼬리말(About, Docs 외부, Status page 새 탭)을 넣는다.
"""
from eval.graphgold.dsl import OFFSITE, Gold

L = Gold.L


def build() -> Gold:
    g = Gold("mini-admin", "tests/fixtures/mini_admin.py", "mini-admin-g1",
             notes="픽스처 코드를 읽고 손으로 적음(지도/빌더 출력 안 봄). 라우트 do_GET L157-179, 화면 함수 L65-142.",
             out_of_scope=[
                 "입력칸/선택칸 행동(type/select): 폼 칸은 상태를 안 바꿈. 제출(submit)만 전이로 셈",
                 "제자리 UI 두 개를 동시에 연 조합(탭 Activity + 필터 대화상자, 메뉴 + 대화상자 등) = COMBO",
                 "404 화면(/nope 등), POST 응답 'ok' 쪽지(설정 저장 결과)",
                 "Recommended 피드의 개별 주문 번호(매 로드 무작위, L66): 묶음 전이 하나로만 셈",
             ])
    g.layout("main", [
        L("link", r"Mini Admin", "dashboard", src_ref="L41"),
        L("link", r"Dashboard", "dashboard", src_ref="L42"),
        L("link", r"Orders", "orders", src_ref="L42"),
        L("link", r"Search", "search", src_ref="L42"),
        L("link", r"Settings", "settings", src_ref="L43"),
        L("link", r"Help", "help", src_ref="L43"),
        L("button", r"Search", "search_results", kind="submit",
          note="GET 폼 /search?q=… (빈 칸이면 /search 안내 화면)", src_ref="L44-45"),
        L("link", r"About", "about", src_ref="L53"),
        L("link", r"Docs", OFFSITE, src_ref="L53 https://example.org/docs"),
        L("link", r"Status page", "status", newtab=True, src_ref="L54 target=_blank"),
    ])
    g.chrome_inplace("main", "acct", {"overlays": ["menu:Account"], "expanded": ["button:Account"]},
                     trigger=("button", r"Account"),
                     items=[L("menuitem", r"Profile", "profile", src_ref="L48"),
                            L("menuitem", r"Log out", "dashboard", irreversible=True,
                              note="GET /logout → 302 / (세션 끝, 서버 부작용)", src_ref="L49, L171-172")],
                     close=("button", r"Account"), src="L46-50 + 스크립트 L56-58(aria-expanded 토글, 바깥 클릭으로 안 닫힘)")

    g.page("dashboard", r"/", ["/"], ui={"selected": ["tab:Overview"]}, layout="main", entry=True,
           title="Dashboard", src="dashboard() L65-86")
    g.inplace("dashboard+activity", "dashboard", {"selected": ["tab:Activity"]}, hide=["Find widgets"],
              title="Dashboard / Activity 탭", src="L69-73 탭 스크립트 L79-81")
    g.inplace("dashboard+filters", "dashboard", {"overlays": ["dialog:Filters"], "selected": ["tab:Overview"]},
              title="Dashboard / Filters 대화상자", src="L74-76, L82-84")
    g.t("dashboard", "tab", r"Overview", "dashboard", src_ref="L70")
    g.t("dashboard", "tab", r"Activity", "dashboard+activity", src_ref="L71")
    g.t("dashboard", "link", r"Find widgets", "search_results", src_ref="L72")
    g.t("dashboard", "button", r"Open filters", "dashboard+filters", src_ref="L74")
    g.t("dashboard", "link", r"Order \d+ - \w+", "order", collection=True, region="Recommended",
        note="피드 5개 무작위", src_ref="L66-68, L77")
    g.t("dashboard+activity", "tab", r"Overview", "dashboard", src_ref="L70")
    g.t("dashboard+activity", "tab", r"Activity", "dashboard+activity", src_ref="L71")
    g.t("dashboard+filters", "button", r"Close", "dashboard", src_ref="L76")

    g.page("orders", r"/orders", ["/orders"], layout="main", title="Orders", src="orders() L101-103")
    g.t("orders", "link", r"Order \d+", "order", collection=True, note="8행", src_ref="L102")

    g.page("order", r"/orders/\d+", ["/orders/1001", "/orders/1005", "/orders/2015", "/orders/3456"], layout="main",
           title="Order 상세", src="order() L106-119")
    g.t("order", "link", r"Back to orders", "orders", src_ref="L108")
    g.t("order", "button", r"Print", "order", note="처리기 없음(눌러도 변화 없음)", src_ref="L109")
    for nm, ln in (("Archive", "L110, L116"), ("Delete", "L111, L117"), ("Confirm cancel", "L112, L118")):
        g.t("order", "button", nm, "order", irreversible=True, note="POST /api/orders/<id>/… fetch, 화면은 그대로", src_ref=ln)

    g.page("search", r"/search(\?q=)?", ["/search"], layout="main", title="Search 안내", src="search() L89-91")
    g.page("search_results", r"/search\?(q=[^&]+(&page=\d+)?|page=\d+&q=[^&]+)",
           ["/search?q=widget", "/search?q=test", "/search?page=2&q=widget", "/search?q=widget&page=3"],
           layout="main", title="검색 결과", src="search() L92-98")
    g.t("search_results", "link", r"Order \d+ - \w+", "order", collection=True, note="20행", src_ref="L93-94")
    g.t("search_results", "link", r"[123]", "search_results", collection=True, region="Pagination", src_ref="L95-97")

    g.page("settings", r"/settings", ["/settings"], layout="main", title="Settings", src="settings() L122-129")
    g.t("settings", "button", r"Save changes", "settings", kind="submit", irreversible=True,
        note="POST /settings → 'ok' 쪽지(범위 밖 화면). 도착은 settings로 둠(되돌릴 수 없는 행동이라 빌더가 안 누름)",
        src_ref="L124-128, do_POST L182-184")

    g.page("help", r"/help", ["/help"], layout="main", title="Help", src="help_page() L132-136")
    g.t("help", "button", r"Clear notes", "help", irreversible=True, note="confirm() 뒤 POST /api/notes/clear",
        src_ref="L134-135")

    g.page("about", r"/about", ["/about"], layout="main", title="About", src="L175-178")
    g.page("profile", r"/profile", ["/profile"], layout="main", title="Profile", src="L175-178")
    g.page("status", r"/status", ["/status"], layout="main", title="Status (새 탭으로만)", src="L175-178")
    return g

