# 데모 스크린샷 (2026-11-07 feat/ui-redesign 2차로 다시 찍음)

`python tools/demo_screens.py`로 찍었다(headless Chromium, 배율 1, 서버 :8765 + mini_admin :8000 `--skin`, 모든 페이지에 운영자 `<script>` 태그). 따로 표시 없으면 1280x800, `-900`은 900x800. 파일 이름과 크기는 예전 그대로라 슬라이드(`slides/build.py`)와 문서 링크가 그대로 맞는다. 위젯 화면은 사람이 하는 일(FAB 누르기, 입력, 테두리 가운데 누르기)만 Playwright로 흉내 냈다. 대시보드 Recommended 피드는 난수라 장마다 다르다.
스킨 없이(평가 때와 같은 기본 테마) 찍으려면 `--no-skin`. 디자인과 전/후 비교는 [`docs/ui-redesign.md`](../ui-redesign.md), 2026-11-05판 화면은 `docs/ui-audit/before/`(1440/390 크기)와 git 기록에 있다.

## mini_admin 픽스처 (데모 스킨, DOM 그대로)

| 파일 | 보여 주는 것 |
|---|---|
| `01-dashboard.png` | 대시보드: 흰 머리글(알약 메뉴·검색), 둥근 카드 두 칸, "12 open orders." + 장식 막대 그래프, 오른쪽 Recommended, 오른쪽 아래 원형 런처 '도움' |
| `02-dashboard-account-menu.png` | Account 메뉴 열림(Profile / 빨간 Log out) |
| `03-dashboard-filters-dialog.png` | Open filters → 가운데 대화상자(기본 테마와 같은 자리·크기) |
| `04-dashboard-activity-tab.png` | Activity 탭 |
| `05-orders.png` | 주문 목록: 둥근 카드 안 줄 목록 |
| `06-order-detail.png` | 주문 상세 카드: 회색 Print, Archive / 연한 빨강 Delete, 빨간 Confirm cancel |
| `07-search-empty.png` ~ `11-profile.png` | 검색(빈 화면, 결과), 설정(라벨과 입력 두 칸 카드), 도움말, 단순 페이지 |
| `n01`~`n05-*-900.png` | 900px: 메뉴가 머리글 둘째 줄로 |

## 위젯 ("주문 취소하고 싶어" 흐름)

| 파일 | 보여 주는 것 |
|---|---|
| `w1-panel-candidates-preview.png` | 둥근 길 안내 패널(같은 화면 결과): pill 입력, 고른 후보 하나 + "다른 후보 4개", 가는 길 3단계(마지막 빨간 원 숫자 + **되돌릴 수 없음** 배지 + 손 라벨), 확인 규칙, 알약 안내 시작 |
| `w1n-panel-900.png`, `w1n2-panel-900-scrolled.png` | 900px: 같은 패널, 아래로 굴린 모습 |
| `w2-guide-step1-highlight.png` | 'Orders'에 파란 둥근 테두리 + 말풍선, 오른쪽 아래 말풍선 모양 카드: 단계 1 / 3, 지금 할 일(이름은 칩), 다음, 목표 |
| `w2n-guide-900.png` | 같은 장면 900px |
| `w3-pick-item.png` | 2단계 항목 고르기(알약 검색 + 둥근 항목 칸) |
| `w4-guide-row-highlight.png` | Order 1003 줄 링크에 테두리 |
| `w5-confirm-dialog.png` | 카드 바로 위 확인 창: 빨간 테두리, "누르면 되돌릴 수 없어요", 서버 경고 + 손 라벨, ① 체크 ② 버튼 위치 보기(체크 전 꺼짐), 테두리 없음 |
| `w6-danger-highlight.png` | 체크 뒤 'Confirm cancel'에 빨간 둥근 테두리 + 빨간 말풍선(위젯은 안 누름) |
| `w7-replan.png` | Help로 샘 → "다른 화면이라 여기서 가는 길을 다시 찾았어요." + 새 첫 단계 테두리 |
| `w8-lost-red.png` | 지도 밖 주소(/no-such-page, 픽스처의 맨 404 글자) → 카드 "길을 잃었어요" + 연한 빨강 상자 + 파란 '여기서 다시 찾기' / 회색 '시작 화면으로 가기' |

## 시작 페이지 (`demo/index.html`, 데모 전용)

| 파일 | 보여 주는 것 |
|---|---|
| `d1-landing.png`, `d1n-landing-900.png` | 런처 페이지: 데모 탭 세 칸, 3분 진행표, 운영자 태그, 잰 값, 시작 전 점검(둥근 카드) |
| `d2-landing-dark-panel.png` | 시작 페이지 위 위젯 패널(이 페이지는 지도에 없지만 묻기와 미리보기는 됨). 파일 이름은 예전 그대로(예전 시작 페이지는 어두웠음) |
