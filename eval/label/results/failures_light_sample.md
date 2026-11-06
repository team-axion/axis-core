# 실패 표본 25개 (labels=heur+llm-v0, realsite=S0+L, fresh=results/labeler-v1/fresh/S0+L, seed 7) — 분류: 에이전트가 후보/지도를 읽고 채움(2026-11-06)

| # | 출처 | id | 요청 | 관측 | 분류 | 메모 |
|---|---|---|---|---|---|---|
| 1 | held-out | govuk-demo/h00 | 연금 언제부터 받을 수 있는지 좀 보자 | rank=3 후보 5, 1위 '내 연금 예상 수령액 확인하기' (Check your State Pension forecast) | label | 연금 '받는 나이' 링크(안 가 본 링크) 라벨이 '예상 수령액'과 구분 안 됨 |
| 2 | realsite | datago/rs-dg06/ambiguous | 도움 센터 | reachable rank=5 후보 5, 1위 '울산대병원 AX센터 사례 보기' (공공데이터 활용사례) | label | '도움 센터' 모호 요청, 지원센터 라벨 약함 |
| 3 | fresh | fs03/canonical | 다 마신 페트병은 어떻게 내놔야 돼? | reachable end=not_found rank=None 오답 테두리 0 | label | 재활용 탭은 지도에 있음. 라벨에 '페트병' 같은 본문 낱말 없음(후보 0) |
| 4 | held-out | mini-admin/h13 | 필터 설쩡 열기 | rank=None 후보 5, 1위 '내 주문 목록 확인하기' (Profile) | retrieval | 오타 '설쩡'으로 bigram 깨짐, 1위가 Profile |
| 5 | realsite | govuk/rs-gv05/ambiguous | 은퇴 언제 할 수 있지 | reachable rank=None 후보 5, 1위 '받을 수 있는 지원금 확인하기' (Cost of living support: Overview) | label | '은퇴' ↔ State Pension age 라벨 연결 없음 |
| 6 | fresh | fs05/canonical | 다른 동네에서 새솔시로 이사 왔는데 신고하는 거 접수까지 해줘 | needs-confirmation end=done rank=None 오답 테두리 2 | graph | 전입 신고 '신청서 제출' 단계가 지도에 없음(숨은 신청서 단계) |
| 7 | held-out | govuk-demo/h10 | 자동차 검사 이력 조희 | rank=2 후보 2, 1위 '자동차 세금 계산하기' (Welcome to GOV.UK) | retrieval | 오타 '조희', 정답 2위(자동차 세금이 1위) |
| 8 | realsite | konkuk/rs-kk04/ambiguous | 증명서 확인 | reachable rank=2 후보 5, 1위 '증명서 발급' (건국대학교) | label | '증명서 확인' vs '증명서 발급' 구분 못 함(모호 요청) |
| 9 | fresh | fr02/formal | Eastside 지점의 운영 시간을 알려 주십시오. | reachable end=done rank=None 오답 테두리 0 | label | 'Eastside'가 라벨에서 '동부 분관'으로 번역돼 고유명사가 사라짐, 1위는 다른 지점 탭 |
| 10 | held-out | mini-admin/h03 | 계정에서 빠져나가고 싶어 | rank=None 후보 5, 1위 '내 주문 상태 확인하기' (Dashboard) | label | 간접 표현 '빠져나가고' ↔ Log out 라벨 없음 |
| 11 | realsite | sauce/rs-sc03/canonical | 블로그 첫 번째 글 읽고 싶어 | reachable rank=3 후보 5, 1위 '뉴스 보기' (News) | label | 블로그 첫 글 = 목록 항목, 1위 '뉴스 보기' |
| 12 | fresh | fr22/colloquial | 빵 책 기한 연장해줘 | needs-confirmation end=done rank=None 오답 테두리 1 | graph | 대출 연장 'Renew' 버튼이 지도에 없음(Loans 탭만) |
| 13 | held-out | mini-admin/h04 | 내 정보 페이지 좀 열어줘 | rank=3 후보 5, 1위 '상태 페이지 보기' (Dashboard) | label | 사이트 밖 'Status page' 라벨 '상태 페이지 보기'가 '페이지'로 1위(labeler.md §3.3과 같은 유형) |
| 14 | realsite | govuk/rs-gv04/canonical | 생활비 지원 받을 수 있는지 알아보고 싶어 | reachable rank=None 후보 5, 1위 '구직자 대상 재정 지원 혜택 확인하기' (Find a job) | label | '생활비 지원' ↔ Cost of living 라벨 없음, 구직 지원 라벨이 1위 |
| 15 | fresh | fs19/typo | 독감 예방접종 언제하는지 공지 차자줘 | reachable end=done rank=None 오답 테두리 0 | graph | 공지 34번 상세 화면이 지도에 없음 |
| 16 | held-out | govuk-demo/h25 | 종이로 뽑아서 보고 싶어 | rank=None 후보 0, 1위 'None' (None) | label | 간접 '종이로 뽑아서' ↔ Print, 후보 0 |
| 17 | realsite | konkuk/rs-kk05/ambiguous | 입학 | reachable rank=None 후보 5, 1위 '입학' (건국대학교) | label | 모호 요청 '입학'에 정답은 '외국인'(호버 메뉴 안), 일반 '입학' 링크가 1위 [판단: 과제가 모호] |
| 18 | fresh | fs14/formal | 시청 회의실 대관 방법을 알고 싶습니다. | reachable end=done rank=None 오답 테두리 1 | graph | 회의실 대관 화면이 지도에 없음 |
| 19 | held-out | mini-admin/h09 | 서비스 소개 페이지를 확인하고 싶습니다 | rank=2 후보 5, 1위 '상태 페이지 보기' (Dashboard) | label | '서비스 소개' ↔ About 2위, 사이트 밖 Status page 라벨이 1위 |
| 20 | realsite | govuk/rs-gv03/ambiguous | 차 관련 돈 내는 거 | reachable rank=None 후보 5, 1위 '차량 및 운전자 데이터 정보 보기' (Check the MOT history of a vehicle) | label | '차 관련 돈 내는 거' ↔ vehicle tax 없음, MOT 라벨이 1위 |
| 21 | fresh | fs09/ambiguous | 1018 상태 | reachable end=not_found rank=None 오답 테두리 0 | graph | 민원 1018 처리 현황 화면이 지도에 없음(인스턴스) |
| 22 | held-out | govuk-demo/h06 | 국세청 온라인 서비스에 로그인하고 싶습니다 | rank=2 후보 5, 1위 '아동 양육 계좌 로그인하기' (Benefits) | label | '국세청' 동의어 없음, '로그인' 낱말로 아동 계좌 로그인이 1위 |
| 23 | realsite | konkuk/rs-kk10/colloquial | 발전기금 내는 방법 알려줘 | reachable rank=None 후보 0, 1위 'None' (None) | label | '발전기금' ↔ '기부안내' 동의어 없음, 후보 0 |
| 24 | fresh | fr19/formal | 휠체어 이용자도 도서관을 이용할 수 있는지 알고 싶습니다. | reachable end=done rank=None 오답 테두리 3 | label | /accessibility는 지도에 있음, 라벨에 '휠체어' 없음(본문엔 step-free access) |
| 25 | held-out | govuk-demo/h28 | 은퇴 후 수입을 미리 계획하고 싶어 | rank=None 후보 1, 1위 '2026 년 예산 확인하기' (Budget 2026) | label | '은퇴 후 수입 계획' ↔ Plan your retirement income 링크 라벨 없음, 예산 라벨 1위 |

합계: label gap 18, retrieval gap 2, graph gap 5, widget gap 0 (25개).
읽는 법: fresh 행은 trace에 고른 목표가 없어서 같은 지도(eval/scratch/maps/llm)로 검색을 다시 해 1위와 '정답 화면이 지도에 있나'를 봤다.
