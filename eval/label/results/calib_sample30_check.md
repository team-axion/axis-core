# 보정 지도 LLM 라벨(ls-llm-v0) 손 검사 30개 (2026-11-06, 검사자: 에이전트, 이율원 재확인 필요)

표본: `calib_sample30.jsonl` (사이트마다 8/8/7/7개, `random.Random(0)`). 리뷰 반영(상한 밖 핵심 행동 수정) 뒤 다시 만든 라벨에서 다시 뽑은 표본이다.
판정 기준: 지도 사실(제목, 요소 이름, 도착 화면, 행동 종류)과 맞나.
**H** = 지도에 없는 동작/뜻을 지어냄(hallucination), **S** = 뜻은 맞지만 형식/일반화/언어 문제, **ok** = 맞음.
의심 4건(13, 21, 24, 5)은 지도 행동(css, param_slot, 도착 ui, 같은 메뉴의 다른 링크 이름)을 열어 보고 판정했다.

| # | 사이트 | 대상 | 라벨 | 판정 | 이유 |
|---|---|---|---|---|---|
| 1 | govuk | 상태 /help/* (en) | View detailed cookie information | ok | |
| 2 | govuk | 상태 /browse/* Benefits (en) | Access your Universal Credit account | ok | 화면에 'Sign in to your Universal Credit account' 링크 있음 |
| 3 | govuk | button:Reject additional cookies (hint) | 추가 쿠키를 거절하면 최소한의 데이터만 수집됩니다. | H(가벼움) | '최소한의 데이터만 수집'은 지도에 없는 설명 |
| 4 | govuk | link:Working, jobs and pensions | 근로, 일자리 및 연금 관련 정보 확인하기 | ok | |
| 5 | govuk | link:Entering the UK: exemptions to controls | 비자 없이 입국 가능한 경우 보기 | H | '출입국 통제 면제'를 '비자 없이 입국'으로 바꿔 뜻이 달라짐 |
| 6 | govuk | link:How to apply for a visa to come to the UK | 영국 비자 신청 절차 확인하기 | ok | |
| 7 | govuk | 상태 /browse/* Benefits | 아동 양육 계좌 로그인하기 | S | childcare account = 계정인데 '계좌'(은행)로 옮김 |
| 8 | govuk | link:Help | 도움말 보기 | ok | |
| 9 | sauce | button:Add to Cart (상품 템플릿 /products/*) | 그레이 재킷 장바구니 담기 | S | 템플릿 상태인데 표본 상품 이름(인스턴스 값)이 들어감 |
| 10 | sauce | 상태 /account/register | 계정 생성하기 | ok | |
| 11 | sauce | link:Striped top… | 스트라이프 탑 정보 확인하기 | ok | |
| 12 | sauce | link:admin area | 관리자 페이지로 이동하기 | ok | |
| 13 | sauce | combobox:'' (select, option 슬롯 = 상품 옵션 `#product-select-option-0`) | 상품 검색하기 | **H** | 상품 옵션 고르기인데 검색으로 지어냄 |
| 14 | sauce | link:Shopping Cart by Shopify (사이트 밖, 바닥글 크레딧) | Shopify 외부 장바구니 페이지로 이동하고 싶어 | **H** | 'by Shopify' 크레딧 링크를 장바구니로 오해 |
| 15 | sauce | 상태 /collections/all | 전체 제품 목록 확인하기 | ok | |
| 16 | sauce | 상태 /pages/about-us | About Us 페이지에서 정보 얻고 싶어 | ok | 번역 안 함(검색에는 불리) |
| 17 | dmv | button:Services Services Menu | DMV 서비스 메뉴 확인하기 | ok | |
| 18 | dmv | link:Change of Address Status | 주소 변경 상태 확인하기 | ok | |
| 19 | dmv | 상태 / (Driver's Licenses 메뉴 펼침, en) | Check how to renew my license | ok | |
| 20 | dmv | button:How Do I Replace Lost, Stolen, or Mutilated Certificates…? | 분실된 등록증补办 방법 확인하기 | S | 뜻은 맞지만 중국어 '补办'이 섞임 |
| 21 | dmv | 상태 / (Check Status 메뉴 펼침) | 가상 사무실 사례 상태 보고 싶어 | ok | 메뉴에 'Virtual Office Case Status' 링크 있음(지도 확인) |
| 22 | dmv | 상태 Occupational Licenses (en) | Check information about occupational licenses | ok | |
| 23 | dmv | 상태 / (Vehicle Registration 메뉴 펼침, en) | Check how to renew vehicle registration | ok | |
| 24 | datago | button:(이름 없음) → 같은 URL, 탭 '인사말' 선택 (hint) | 공공데이터포털 메인 페이지로 이동 | **H** | 도착은 탭 바뀜인데 '메인으로 이동'으로 지어냄 |
| 25 | datago | textbox:AI검색 검색어 입력 | 원하는 데이터 검색하기 | ok | |
| 26 | datago | link:간편인증 네이버, 카카오… | 네이버나 카카오로 접속하고 싶어 | ok | |
| 27 | datago | link:더보기 | 더보기 항목 확인하기 | ok | 뜻 없는 라벨이지만 사실과 다르지 않음 |
| 28 | datago | link:블로그 (사이트 밖) | 블로그로 이동하기 | ok | |
| 29 | datago | link:공동인증서 개인 컴퓨터, USB… | USB 인증서로 접속하고 싶어 | ok | |
| 30 | datago | link:파일데이터 90,377건 | 파일 데이터 보기 | ok | 건수(인스턴스 값)를 뺌 |

합계: **ok 22/30 (73%), H 5/30 (17%, 그중 1건은 가벼운 덧붙임), S 3/30 (10%)**.
지어낸 경우의 공통점: 이름이 비었거나 짧은 요소(13 '', 24 이름 없음), 크레딧 링크(14), 긴 영어 이름의 뜻 바꾸기(5), 지도에 없는 설명 덧붙이기(3).
이름 없는 요소는 핵심 행동에서 빼거나 "모름"으로 두는 규칙이 필요하다.

(리뷰 반영 전 표본에서도 같은 방식으로 검사했을 때 ok 22, H 6, S 2였다. 표본이 달라져서 직접 비교는 안 된다.)
