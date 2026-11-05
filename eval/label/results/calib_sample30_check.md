# 보정 지도 LLM 라벨(ls-llm-v0) 손 검사 30개 (2026-11-06, 검사자: 에이전트, 이율원 재확인 필요)

표본: `calib_sample30.jsonl` (사이트마다 8/8/7/7개, `random.Random(0)`). 판정 기준: 지도 사실(제목, 요소 이름, 도착 화면, 행동 종류)과 맞나.
**H** = 지도에 없는 동작/뜻을 지어냄(hallucination), **S** = 뜻은 맞지만 형식/일반화 문제, **ok** = 맞음. 의심 3건(13, 23, 28)은 지도 행동(css, param_slot, 도착 ui)을 열어 보고 판정했다.

| # | 사이트 | 대상 | 라벨 | 판정 | 이유 |
|---|---|---|---|---|---|
| 1 | govuk | combobox:Search GOV.UK | 정부 서비스 검색하기 | ok | |
| 2 | govuk | link:read our detailed cookie information | 쿠키 정보 자세히 보기 | ok | |
| 3 | govuk | button:Reject additional cookies (hint) | 추가 쿠키를 거절하면 최소한의 데이터만 수집됩니다. | H(가벼움) | '최소한의 데이터만 수집'은 지도에 없는 설명 |
| 4 | govuk | button:Start now (사이트 밖) | 일 구하기 시작하기 | ok | |
| 5 | govuk | link:Next : Set up a UKVI account… | UKVI 계정 설정하기 | ok | |
| 6 | govuk | link:What you need to do | eVisa 사용 전 필요한 준비물 확인하기 | ok | '준비물'은 약간 덧붙임 |
| 7 | govuk | 상태 /help/* (en) | View detailed cookie information | ok | |
| 8 | govuk | 상태 / (메뉴 펼침) | 영국 정부 서비스 안내 페이지입니다 | S | 요청문이 아니라 설명문, 메뉴 열린 상태라는 점이 빠짐 |
| 9 | sauce | button:Add to Cart (상품 템플릿 /products/*) | 그레이 재킷 장바구니 담기 | S | 템플릿 상태인데 표본 상품 이름(인스턴스 값)이 들어감 |
| 10 | sauce | 상태 /account/register | 계정 생성하기 | ok | |
| 11 | sauce | link:Striped top… | 스트라이프 탑 정보 확인하기 | ok | |
| 12 | sauce | link:admin area | 관리자 페이지로 이동하기 | ok | |
| 13 | sauce | combobox:'' (select, option 슬롯 = 상품 옵션) | 상품 검색하기 | **H** | 상품 옵션 고르기인데 검색으로 지어냄 |
| 14 | sauce | link:Shopping Cart by Shopify (사이트 밖, 바닥글 크레딧) | Shopify 외부 장바구니 페이지로 이동하고 싶어 | **H** | 'by Shopify' 크레딧 링크를 장바구니로 오해 |
| 15 | sauce | 상태 /collections/all | 전체 제품 목록 확인하기 | ok | |
| 16 | sauce | 상태 /pages/about-us | About Us 페이지에서 정보 얻고 싶어 | ok | 번역 안 함(검색에는 불리) |
| 17 | dmv | button:Services Services Menu | DMV 서비스 메뉴 보기 | ok | |
| 18 | dmv | link:New DL/ID Card Application | 운전면허증 신청하기 | ok | |
| 19 | dmv | button:I'm renewing… which browser… | 온라인 갱신 시 브랜치 중요성 확인하기 | **H** | browser를 '브랜치'로 잘못 옮김(뜻이 틀림) |
| 20 | dmv | link:Registration Renewal Status | 차량 등록 갱신 상태 확인하기 | ok | |
| 21 | dmv | 상태 Occupational Licenses (en) | Find out about license benefits or requirements | ok | |
| 22 | dmv | link:Submit Proof of Insurance | 보험 증명서 제출 방법 확인하고 싶어 | ok | |
| 23 | dmv | button:Any (지점 종류 필터 메뉴, main>search) | 가장 가까운 사무소 찾기 | **H** | 필터 버튼인데 '가까운 사무소 찾기'로 지어냄 |
| 24 | datago | textbox:AI검색 검색어 입력 | 원하는 데이터 검색하기 | ok | |
| 25 | datago | link:사용자 등록 | 공공데이터포털 회원 가입하기 | ok | |
| 26 | datago | link:키워드 검색 선택됨 | 키워드 검색 모드 확인하기 | ok | 어색하지만 사실과 맞음 |
| 27 | datago | button:공공데이터 제공신청서 작성하기 | 공공데이터 제공 신청서 작성하기 | ok | |
| 28 | datago | button:(이름 없음) → 같은 URL, 탭 '인사말' 선택 (hint) | 공공데이터포털 메인 페이지로 이동 | **H** | 도착은 탭 바뀜인데 '메인으로 이동'으로 지어냄 |
| 29 | datago | link:아이디 로그인 … | 내 아이디로 접속하고 싶어 | ok | |
| 30 | datago | textbox:검색어 입력창 (hint) | 검색어를 입력하면 해당 데이터셋을 찾을 수 있습니다. | ok | |

합계: ok 22/30 (73%), H 6/30 (20%, 그중 1건은 가벼운 덧붙임), S 2/30 (7%).
지어낸 경우의 공통점: 이름이 비었거나 짧은 요소(13 '', 23 'Any', 28 이름 없음), 크레딧/질문형 긴 이름(14, 19). 이름 없는 요소는 핵심 행동에서 빼거나 "모름"으로 두는 규칙이 필요하다.
