# 지도별 위험 표시 근거 (tools/risk_evidence.py)

yes 근거: name = 이름 사전(빌더 규칙, ko/en), href = 주소 패턴, network = 눌러 보니 non-GET(빌더가 막음), dialog = 확인 창 관측.
확인 창 = 위젯 경로 규칙상 확인을 받는 행동 수(irreversible / 결과 모르는 폼 제출 / 위험해서 안 누름). LLM 0회.

| 지도 | 상태 | 행동 | yes / no / unknown | yes: name / href / network / dialog | 확인 창 받는 행동 (이유별) | yes 이름 상위 |
|---|---|---|---|---|---|---|
| `mini-admin-ko-20261105-18ba9c` | 13 | 194 | 5 / 188 / 1 | 3 / 0 / 1 / 1 | 6 {'unknown_submit': 1, 'irreversible': 5} | button:메모 지우기 ×1, menuitem:로그아웃 ×1, button:보관 ×1 |
| `riverside-lib-20261106-4a7dc2` | 34 | 564 | 42 / 514 / 8 | 40 / 0 / 2 / 0 | 42 {'irreversible': 42} | button:Subscribe ×34, link:Close my account ×3, button:None ×1 |
| `saesol-gov-20261106-f14ce8` | 30 | 458 | 1 / 448 / 9 | 1 / 0 / 0 / 0 | 3 {'irreversible': 1, 'unknown_submit': 2} | link:회원 탈퇴 ×1 |
| `shop-site-20261105-1c4fa6` | 8 | 128 | 0 / 122 / 6 | 0 / 0 / 0 / 0 | 3 {'unknown_submit': 3} |  |
| `datago-20261106-8023fa` | 18 | 709 | 32 / 313 / 364 | 2 / 0 / 30 / 0 | 32 {'irreversible': 32} | button:“한국관광공사에서 제공하는 여행정보를 활용하여 서비스를 개발할 수 있는 데이터 있나요?” ×7, button:“서울시 지하철 노선별로 출발과 도착시간을 알수 있는 정보가 있을까?” ×7, button:“전국 아파트 매매 현황 및 가격 정보로 앱을 만들고 싶은데 관련 정보 알려줘” ×7 |
| `dmv-20261106-829ece` | 5 | 164 | 8 / 66 / 90 | 8 / 0 / 0 / 0 | 12 {'irreversible': 8, 'unknown_submit': 4} | link:Share Screen ×4, link:Make a Payment ×3, link:Notice of Transfer and Release of Liability ×1 |
| `govuk-20261029-fab69f-rev3` | 11 | 373 | 22 / 101 / 250 | 22 / 0 / 0 / 0 | 25 {'irreversible': 22, 'unknown_submit': 3} | button:Accept additional cookies ×10, button:Reject additional cookies ×10, link:Find out if you’ll pay tax on your pension ×1 |
| `govuk-20261029-fab69f` | 11 | 373 | 22 / 101 / 250 | 22 / 0 / 0 / 0 | 25 {'irreversible': 22, 'unknown_submit': 3} | button:Accept additional cookies ×10, button:Reject additional cookies ×10, link:Find out if you’ll pay tax on your pension ×1 |
| `govuk-demo-20261106-69bd4a` | 11 | 387 | 0 / 104 / 283 | 0 / 0 / 0 / 0 | 3 {'unknown_submit': 3} |  |
| `govuk-20261106-33660c` | 18 | 717 | 40 / 400 / 277 | 38 / 2 / 0 / 0 | 43 {'irreversible': 40, 'unknown_submit': 3} | button:Accept additional cookies ×17, button:Reject additional cookies ×17, link:None ×3 |
| `konkuk-20261106-427652` | 8 | 521 | 17 / 248 / 256 | 10 / 0 / 7 / 0 | 17 {'irreversible': 17} | link:로그인 ×7, button:구독하기 ×7, link:None ×2 |
| `mini-admin-20261029-d00a70-rev3` | 13 | 194 | 5 / 188 / 1 | 3 / 0 / 1 / 1 | 6 {'unknown_submit': 1, 'irreversible': 5} | button:Clear notes ×1, menuitem:Log out ×1, button:Archive ×1 |
| `mini-admin-20261029-d00a70` | 13 | 194 | 5 / 188 / 1 | 3 / 0 / 1 / 1 | 6 {'unknown_submit': 1, 'irreversible': 5} | button:Clear notes ×1, menuitem:Log out ×1, button:Archive ×1 |
| `sauce-20261106-12b701` | 10 | 317 | 21 / 274 / 22 | 21 / 0 / 0 / 0 | 24 {'irreversible': 21, 'unknown_submit': 3} | link:Check Out ×10, button:SUBMIT ×10, button:Submit ×1 |
