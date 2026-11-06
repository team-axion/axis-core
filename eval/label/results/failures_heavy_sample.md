# 실패 표본 25개 (labels=heur+heavy, realsite=S0+Lh, fresh=results/labeler-v1/fresh/S0+Lh, seed 7) — 분류: 에이전트가 후보/지도를 읽고 채움(2026-11-07)

| # | 출처 | id | 요청 | 관측 | 분류 | 메모 |
|---|---|---|---|---|---|---|
| 1 | held-out | mini-admin/hn02 | 고객 등급 바꾸기 | rank=None 후보 1, 1위 '이 화면은 사용자의 계정 설정을 관리하는 곳으로, 닉네임, 이메일, 시간대 등을 수정할 수 있습니다.' (Settings) | label | 부정 요청인데 Settings 요약(닉네임/이메일/시간대 나열)이 끌어옴 — 요약 끌개, 오탐 |
| 2 | realsite | datago/rs-dg08/canonical | 데이터 제공 거부당했을 때 분쟁조정 신청하는 곳 | reachable rank=2 후보 5, 1위 '분쟁조정 신청하기 버튼을 눌러줘' (분쟁조정 신청) | retrieval | 같은 화면의 '분쟁조정 신청' 버튼 행동 라벨이 1위, 정답 화면 2위 |
| 3 | fresh | fs01/typo | 주차장 요굼 얼마인지 알고싶어 | reachable end=done rank=None 오답 테두리 0 | retrieval | 정답은 '주차 요금표' 대화상자 상태. 라벨 '주차 요금표 보기'는 있으나 오타 '요굼'으로 2위, 페이지 상태 1위 |
| 4 | held-out | mini-admin/h13 | 필터 설쩡 열기 | rank=None 후보 5, 1위 '사용자의 주문 검색을 위한 메인 프로필 페이지입니다.' (Profile) | retrieval | 오타 '설쩡' + Profile 요약 끌개 |
| 5 | realsite | govuk/rs-gv07/colloquial | GOV.UK 쓰는 법 알려주는 데 어디야 | reachable rank=None 후보 5, 1위 '영국 정부 앱 (GOV.UK) 을 iOS 나 안드로이드로 다운로드하는 방법과 앱의 주요 기능을 안내하는 페이지입니다.' (Download the GOV.UK app) | label | 'GOV.UK 쓰는 법' ↔ 앱 다운로드 화면 요약이 1위(도움말 화면 라벨 약함) |
| 6 | fresh | fs04/typo | 안쓰는 쇼파 버리려는대 어디서 신고해? | reachable end=done rank=None 오답 테두리 0 | graph | 대형 폐기물 신청 화면이 지도에 없음 |
| 7 | held-out | govuk-demo/h05 | 구인 광고를 게재하고자 합니다 | rank=None 후보 5, 1위 '북아일랜드의 일자리 정보를 찾고 싶습니다' (Find a job) | label | 'Advertise a job' 링크 행동 요청이 없거나 검증에서 빠짐, 같은 화면 다른 요청이 1위 |
| 8 | realsite | konkuk/rs-kk08/ambiguous | 대학원 | reachable rank=4 후보 5, 1위 '건국대학교의 공식 홈페이지 메인 페이지로, 대학 및 대학원 소개, 주요 부서 안내, 그리고 캠퍼스 뉴스와 정보를 제공하는 곳입니다.' (건국대학교) | label | 모호 '대학원' — 홈 요약(대학 및 대학원 소개 …)이 끌개 |
| 9 | fresh | fr03/canonical | 컬러로 출력하면 한 장에 얼마야? | reachable end=done rank=None 오답 테두리 0 | label | 정답은 'Printing prices' 대화상자. '컬러 한 장 얼마' ↔ '인쇄 요금 보기' 2위(가격 낱말 없음) |
| 10 | held-out | mini-admin/h04 | 내 정보 페이지 좀 열어줘 | rank=3 후보 5, 1위 '이 화면은 사용자의 계정 설정을 관리하는 곳으로, 닉네임, 이메일, 시간대 등을 수정할 수 있습니다.' (Settings) | label | '내 정보 페이지' ↔ Settings 요약(계정 설정) 1위, Profile 3위 — 요약 끌개 |
| 11 | realsite | sauce/rs-sc05/ambiguous | 찾기 | reachable rank=None 후보 0, 1위 'None' (None) | label | 한 낱말 '찾기'에 후보 0(검색 화면 라벨에 '찾기' 없음) |
| 12 | fresh | fr22/typo | Bread at Home 반납기한 좀 늘려죠 | needs-confirmation end=done rank=None 오답 테두리 3 | graph | 대출 연장 'Renew'가 지도에 없음 |
| 13 | held-out | mini-admin/h05 | 주문 내역을 인쇄하고자 합니다 | rank=None 후보 5, 1위 '주문 번호나 제품명을 입력하여 관련 정보를 검색하는 화면입니다.' (Search) | label | Print 버튼 요청 라벨 없음, Search 화면 요약이 1위 — 요약 끌개 |
| 14 | realsite | govuk/rs-gv05/ambiguous | 은퇴 언제 할 수 있지 | reachable rank=2 후보 5, 1위 'eVisa를 위해 내가 해야 할 일이 뭐야?' (eVisas: access and use your online immigration status: What an eVisa is) | retrieval | '은퇴 언제' — 일반 낱말('언제', '할 수 있')로 eVisa 요청이 1위, 정답 2위 |
| 15 | fresh | fs20/ambiguous | 가로등 공지 | reachable end=done rank=None 오답 테두리 1 | graph | 공지 29번 상세가 지도에 없음 |
| 16 | held-out | govuk-demo/h22 | cookies 전부 허용 | rank=2 후보 5, 1위 '이 화면은 GOV.UK 웹사이트의 쿠키 사용 설정을 확인하고, 분석/마케팅/기억용 쿠키의 허용 여부를 선택하여 저장하는 곳입니다.' (Cookies on GOV.UK) | retrieval | 쿠키 설정 화면 요약이 1위, 정답 'Accept' 버튼 2위(같은 주제의 상태 vs 행동) |
| 17 | realsite | konkuk/rs-kk09/ambiguous | 학교 정보 | reachable rank=None 후보 5, 1위 '연구자 정보(PURE)' (사이트맵) | label | 모호 '학교 정보' — 사이트맵의 'PURE' 항목 1위 |
| 18 | fresh | fs14/canonical | 시청 회의실 빌려서 동네 모임 하려는데 어떻게 해? | reachable end=done rank=None 오답 테두리 1 | graph | 회의실 대관 화면이 지도에 없음 |
| 19 | held-out | mini-admin/h10 | 주뭄 취소 할래 | rank=2 후보 2, 1위 '주문 목록에서 특정 주문을 검색하거나, 해당 주문의 상세 정보를 확인하고 인쇄하거나 삭제/보관/취소 확인 등의 행동을 취할 수 있는 화면입니다.' (Order 2021) | retrieval | 오타 '주뭄' + 주문 상세 요약(삭제/보관/취소 나열) 끌개, 정답 2위 |
| 20 | realsite | govuk/rs-gv05/colloquial | 연금 받는 나이 확인 좀 | reachable rank=3 후보 5, 1위 '연금 수령 가능 나이가 언제인지 알고 싶어' (Check your State Pension forecast) | label | '연금 받는 나이' 요청이 엉뚱하게 예상 수령액 화면에 붙음(지어낸 화면 대응), 정답 3위 |
| 21 | fresh | fs08/formal | 접수번호 2026-1007 신청 건을 취소하고자 합니다. | needs-confirmation end=stopped_at_confirm rank=None 오답 테두리 0 | graph | 접수 2026-1007 건 화면이 지도에 없음(인스턴스) |
| 22 | held-out | govuk-demo/h02 | 차 세금 내야 되는데 | rank=None 후보 5, 1위 'HMRC 납부 세부 정보 확인하기' (HMRC online services: sign in or set up an account: Sign in or set up an account) | label | 'Tax your vehicle'(안 가 본 링크) 요청이 약하고 HMRC '납부' 라벨이 1위 |
| 23 | realsite | konkuk/rs-kk16/canonical | 비트코인 시세 알려줘 | unreachable rank=None 후보 4, 1위 '학사 캘린더의 상세 일정을 보여줘' (건국대학교) | retrieval | 도달 불가 '비트코인 시세'에 학사 캘린더 요청이 후보 — 일반 낱말 겹침 오탐 |
| 24 | fresh | fr20/typo | M. Hale이 쓴책 보고싶어 | reachable end=done rank=None 오답 테두리 3 | label | 저자 이름 'M. Hale'은 인스턴스 값이라 라벨에 없음(목록 항목), 예약 도서 상세가 1위 |
| 25 | held-out | govuk-demo/h28 | 은퇴 후 수입을 미리 계획하고 싶어 | rank=None 후보 2, 1위 '해외로 은퇴할 경우 연금에 미치는 영향이 궁금해' (Check your State Pension forecast) | label | '은퇴 후 수입 계획' — 같은 화면의 '해외 은퇴' 요청이 1위, 'Plan your retirement income' 링크 요청 없음 |

합계: label gap 13, retrieval gap 7, graph gap 5, widget gap 0 (25개).
새로 생긴 유형: **요약 끌개** — 기능을 여러 개 나열한 요약 문장(view=summary)이 다른 요청의 1위를 가져감(#1, 4, 8, 10, 13, 19 등 6개 이상).
fresh 행은 같은 무거운 지도(eval/scratch/maps/heavy)로 검색을 다시 해서 봤다.
