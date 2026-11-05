# 데모 스크린샷 (2026-11-05)

`python tools/demo_screens.py`로 찍었다(headless Chromium, 배율 1, 서버 :8765 + mini_admin :8000, 모든 페이지에 운영자 `<script>` 태그). 따로 표시 없으면 1280x800, `-900`은 900x800. 위젯 화면은 사람이 하는 일(FAB 누르기, 입력, 테두리 가운데 누르기)만 Playwright로 흉내 냈다. 대시보드 Recommended 피드는 난수라 장마다 다르다.

## mini_admin 픽스처 (스타일만, DOM 그대로)

| 파일 | 보여 주는 것 |
|---|---|
| `01-dashboard.png` | 대시보드: 어두운 상단 바(메뉴, 검색, 계정), Overview 탭, KPI 카드(막대는 장식), Recommended 카드, 오른쪽 아래 도움 버튼 |
| `02-dashboard-account-menu.png` | Account 드롭다운 열림 (Profile / 빨간 Log out) |
| `03-dashboard-filters-dialog.png` | Open filters → 가운데 대화상자 + 어두운 배경(그림자라 클릭은 안 막음), Close에 포커스 테두리 |
| `04-dashboard-activity-tab.png` | Activity 탭 선택 |
| `05-orders.png` | 주문 목록: 표처럼 보이는 행, 줄무늬 |
| `06-order-detail.png` | 주문 상세: 보조 버튼(Print, Archive) / 위험 버튼(Delete 빨간 외곽선, Confirm cancel 빨간 버튼) |
| `07-search-empty.png` | 검색어 없는 검색 화면 (안내 카드) |
| `08-search-results.png` | 검색 결과 20개 (아래로 스크롤하면 페이지 번호) |
| `09-settings.png` | 설정 폼 카드, Display name에 포커스 |
| `10-help.png` | 도움말: Clear notes(확인창 뒤 POST라 위험 외곽선) |
| `11-profile.png` | 단순 페이지(About/Profile/Status 같은 모양) |
| `n01-dashboard-900.png` | 900px: 메뉴가 상단 바 둘째 줄로, 대시보드 한 칸 |
| `n02-orders-900.png` | 900px 주문 목록 |
| `n03-order-detail-900.png` | 900px 주문 상세 |
| `n04-settings-900.png` | 900px 설정 |
| `n05-search-results-900.png` | 900px 검색 결과 |

## 위젯 ("주문 취소하고 싶어" 흐름)

| 파일 | 보여 주는 것 |
|---|---|
| `w1-panel-candidates-preview.png` | 도움 → 요청 → 후보(1위 체크) + 가는 길 3단계(마지막 빨간 번호 + "되돌릴 수 없음" 배지) + 마지막 단계 주의 상자 + 안내 시작. 넓은 화면이라 두 칸 |
| `w1n-panel-900.png` | 900px: 한 칸 패널 (후보까지 보임) |
| `w1n2-panel-900-scrolled.png` | 900px: 패널을 아래로 굴린 모습 (가는 길 + 안내 시작) |
| `w2-guide-step1-highlight.png` | 안내 시작 → 'Orders' 링크에 파란 테두리(어두운 상단 바 위, 흰 띠) + 말풍선, 아래 단계 막대(초록 띠, 1/3 진행) |
| `w2n-guide-900.png` | 같은 장면 900px (메뉴 둘째 줄) |
| `w3-pick-item.png` | 2단계: 막대에서 항목 고르기(이름 찾기 + 항목 버튼 격자) |
| `w4-guide-row-highlight.png` | Order 1003을 고른 뒤 그 줄 링크에 테두리 |
| `w5-confirm-dialog.png` | 주문 상세에서 확인 창: 빨간 머리, 체크 전에는 "버튼 위치 보기" 꺼짐, 테두리 없음 |
| `w6-danger-highlight.png` | 체크 → 'Confirm cancel'에 빨간 테두리 + 진한 빨간 말풍선 (위젯은 안 누름) |
| `w7-replan.png` | 안내 중 Help를 눌러 샘 → "다른 화면으로 오셨네요. 여기서 가는 길을 다시 찾았어요." + 새 첫 단계 테두리 |
| `w8-lost-red.png` | 지도 밖 주소(/no-such-page, 픽스처의 맨 404 응답) → 빨간 "길을 잃었어요" + 다시 찾기 / 시작 화면으로 가기 |

## 시작 페이지 (`demo/index.html`, 어두운 배경)

| 파일 | 보여 주는 것 |
|---|---|
| `d1-landing.png` | 랜딩: 태그 한 줄, 링크, 따라 하기 4단계 |
| `d1n-landing-900.png` | 900px 랜딩 |
| `d2-landing-dark-panel.png` | 어두운 페이지 위 위젯 패널 (이 페이지는 지도에 없지만 질문/미리보기는 됨) |

노랑(“확인해 주세요”) 막대 장면은 이 지도에서 자연스럽게 안 나와서 못 찍었다(스타일은 `.bar[data-t=yellow]`에 있음).
