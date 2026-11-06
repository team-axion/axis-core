"""held-out 질의 60개(+ 지도에 없는 요청 12개) 고정용. 무거운 라벨(ls-heavy-v1)을 하나도 만들기 전에 지도 구조
(상태 url/ui/제목, 행동 role:name)만 보고 손으로 썼다. 수동 라벨/LLM 라벨 문장은 보지 않았다(docs/labeler-v1.md §3.1).

    python -m eval.label.make_heldout     # -> eval/label/queries_heldout.jsonl (정답이 지도에 없으면 KeyError)

스타일 6종 x 사이트당 5개: colloquial, formal, typo, synonym, mixed(영한 섞기), indirect(문제 상황으로 말하기).
"""
import json
from eval.label.common import load_gv, resolve_gold, HERE
P = "o=;e=button:Check how much pension you could get , Hide This Section;s="
D = "o=;e=;s="
def st(url, ui=D): return {"url": url, "ui": ui}
def ac(role, name, url=None, ui=D):
    d = {"role": role, "name": name}
    if url: d.update(url=url, ui=ui)
    return d
MA = [
 ("colloquial", "주문 들어온 거 쭉 보여줘", [st("/orders")]),
 ("colloquial", "최근에 뭐 했는지 기록 보자", [st("/", "o=;e=;s=tab:Activity")]),
 ("colloquial", "이 주문 그냥 없애 버려", [ac("button", "Delete", "/orders/*")]),
 ("colloquial", "계정에서 빠져나가고 싶어", [ac("menuitem", "Log out")]),
 ("colloquial", "내 정보 페이지 좀 열어줘", [st("/profile")]),
 ("formal", "주문 내역을 인쇄하고자 합니다", [ac("button", "Print", "/orders/*")]),
 ("formal", "표시되는 사용자 이름을 변경하고 싶습니다", [st("/settings"), ac("textbox", "Display name", "/settings"), ac("button", "Save changes", "/settings")]),
 ("formal", "시간대 설정을 바꾸고 싶습니다", [st("/settings"), ac("combobox", "Timezone", "/settings")]),
 ("formal", "해당 주문을 보관 처리해 주십시오", [ac("button", "Archive", "/orders/*")]),
 ("formal", "서비스 소개 페이지를 확인하고 싶습니다", [st("/about")]),
 ("typo", "주뭄 취소 할래", [ac("button", "Confirm cancel", "/orders/*")]),
 ("typo", "검섹 결과 다음 페이지", [st("/search?page=*&q=*")]),
 ("typo", "도음말 보여줘", [st("/help")]),
 ("typo", "필터 설쩡 열기", [st("/", "o=dialog:Filters;e=;s=tab:Overview")]),
 ("typo", "메모 다 지우깅", [ac("button", "Clear notes", "/help")]),
 ("synonym", "구매 건 목록", [st("/orders")]),
 ("synonym", "결제 건 철회", [ac("button", "Confirm cancel", "/orders/*")]),
 ("synonym", "미처리 주문만 걸러서 보기", [st("/", "o=dialog:Filters;e=;s=tab:Overview"), ac("checkbox", "Only open orders")]),
 ("synonym", "환경설정", [st("/settings")]),
 ("synonym", "메인 화면으로 돌아가기", [st("/", "o=;e=;s=tab:Overview")]),
 ("mixed", "order detail 화면", [st("/orders/*")]),
 ("mixed", "profile 보기", [st("/profile")]),
 ("mixed", "search 결과 페이지", [st("/search?q=*"), st("/search")]),
 ("mixed", "email 주소 업데이트", [st("/settings"), ac("textbox", "Email", "/settings"), ac("button", "Save changes", "/settings")]),
 ("mixed", "activity 탭 보여줘", [st("/", "o=;e=;s=tab:Activity")]),
 ("indirect", "주문을 잘못 넣었는데 없던 걸로 하고 싶어", [ac("button", "Confirm cancel", "/orders/*"), ac("button", "Delete", "/orders/*")]),
 ("indirect", "시간이 이상하게 표시돼", [st("/settings"), ac("combobox", "Timezone", "/settings")]),
 ("indirect", "이 서비스 지금 장애 났는지 궁금해", [ac("link", "Status page")]),
 ("indirect", "사용법을 잘 모르겠어", [st("/help"), ac("link", "Docs")]),
 ("indirect", "처리 끝난 주문은 목록에서 치워두고 싶어", [ac("button", "Archive", "/orders/*")]),
]
GV = [
 ("colloquial", "연금 언제부터 받을 수 있는지 좀 보자", [ac("link", "Check your State Pension age"), ac("link", "State Pension age")]),
 ("colloquial", "쿠키 설정 바꾸는 데 어디야", [st("/help/*"), ac("link", "View cookies")]),
 ("colloquial", "차 세금 내야 되는데", [ac("link", "Tax your vehicle")]),
 ("colloquial", "일자리 좀 찾아보자", [st("/find-a-job"), ac("button", "Start now", "/find-a-job")]),
 ("colloquial", "정부 앱 받을래", [st("/guidance/*"), ac("link", "Download the app for Android devices"), ac("link", "Download the app for iOS devices"), ac("link", "Get the GOV.UK app from the apple app store"), ac("link", "Get the GOV.UK app from the google play store")]),
 ("formal", "구인 광고를 게재하고자 합니다", [ac("link", "Advertise a job")]),
 ("formal", "국세청 온라인 서비스에 로그인하고 싶습니다", [st("/*"), ac("button", "Sign in", "/*")]),
 ("formal", "영국 비자 신청 절차를 확인하고 싶습니다", [ac("link", "How to apply for a visa to come to the UK"), ac("link", "Check if you need a UK visa")]),
 ("formal", "추가 쿠키를 거부하겠습니다", [ac("button", "Reject additional cookies")]),
 ("formal", "정부 부처 목록을 보고 싶습니다", [ac("link", "Departments")]),
 ("typo", "자동차 검사 이력 조희", [ac("link", "Check MOT history of a vehicle")]),
 ("typo", "에산안 2026 보기", [st("/government/*/*")]),
 ("typo", "이비자 확인하는 법", [st("/evisa")]),
 ("typo", "연금 예샹액 보기", [st("/check-state-pension", P)]),
 ("typo", "복지 혜택 목록 보여져", [st("/browse/*")]),
 ("synonym", "기초 생활 수당", [ac("link", "Universal Credit"), st("/browse/*")]),
 ("synonym", "이민 체류 자격 전자 서류", [st("/evisa")]),
 ("synonym", "페이지 오류 제보하기", [ac("button", "Report a problem with this page")]),
 ("synonym", "업데이트 소식 메일로 받기", [ac("button", "Get emails about this page"), ac("link", "Get email updates")]),
 ("synonym", "사이트 내 찾기 창 열기", [st("/", "o=;e=button:Hide search menu;s="), ac("button", "Show search menu")]),
 ("mixed", "State Pension 시작 버튼", [ac("button", "Start now", "/check-state-pension", P)]),
 ("mixed", "job 공고 검색 시작", [ac("button", "Start now", "/find-a-job"), st("/find-a-job")]),
 ("mixed", "cookies 전부 허용", [ac("button", "Accept additional cookies")]),
 ("mixed", "android 앱 다운로드", [ac("link", "Download the app for Android devices"), ac("link", "Get the GOV.UK app from the google play store")]),
 ("mixed", "Universal Credit 계정 로그인", [ac("link", "Sign in to your Universal Credit account")]),
 ("indirect", "종이로 뽑아서 보고 싶어", [ac("button", "Print this page"), ac("link", "View a printable version of the whole guide")]),
 ("indirect", "일을 잃어서 당장 생활비가 걱정돼", [ac("link", "Universal Credit"), st("/browse/*")]),
 ("indirect", "아이 돌봄 비용 지원 계정에 들어가야 해", [ac("link", "Sign in to your childcare account")]),
 ("indirect", "은퇴 후 수입을 미리 계획하고 싶어", [ac("link", "Plan your retirement income: step by step")]),
 ("indirect", "취업 사기 당할까 봐 걱정돼", [ac("link", "Safer Jobs: advice on avoiding job scams")]),
]
NEG = {"mini-admin": ["재고 수량 수정", "쿠폰 새로 만들기", "고객 등급 바꾸기", "세금계산서 발행", "직원 근무표 짜기", "매출 그래프 엑셀로 받기"],
       "govuk-demo": ["주민등록등본 발급", "한국 운전면허 갱신", "건강보험료 조회", "미국 비자 인터뷰 예약", "런던 날씨 예보", "축구 경기 티켓 예매"]}
rows = []
for site, qs in (("mini-admin", MA), ("govuk-demo", GV)):
    gv = load_gv(site)
    for i, (style, q, gold) in enumerate(qs):
        resolve_gold(gv, gold)    # 지도에 없으면 KeyError
        rows.append({"id": f"{site}/h{i:02d}", "site": site, "kind": "para", "style": style, "q": q, "gold": gold})
    for i, q in enumerate(NEG[site]):
        rows.append({"id": f"{site}/hn{i:02d}", "site": site, "kind": "neg", "style": "negative", "q": q, "gold": []})
dev = [json.loads(l) for l in (HERE / "queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
devq = {r["q"].replace(" ", "") for r in dev}
dup = [r["q"] for r in rows if r["q"].replace(" ", "") in devq]
print("rows", len(rows), "dup with dev", dup)
assert not dup
(HERE / "queries_heldout.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
