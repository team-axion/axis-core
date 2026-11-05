# 그래프 시각화 (중간보고 슬라이드용)

교수님 피드백 "실제 사이트로 만든 그래프와 탐색 결과를 보여 달라, 모듈이 어떻게 도는지 보여 달라"에 대한 답이다.
axis-graph/1 버전 디렉터리를 읽어서 슬라이드에 바로 넣을 그림(SVG + PNG 1920x1080)과 화면 데모용 뷰어를 만든다.
LLM 호출 0, 네트워크 0. Graphviz `dot`은 안 쓴다(설치 안 돼 있음). 레이아웃은 networkx + 직접 계산, 글자 폭 측정과
PNG는 Playwright Chromium.

## 1. 한 번에 다시 만들기

```
python tools/viz_map.py all            # 프리셋 8개 지도 → docs/figures/ (약 10초)
python -m tests.test_viz               # 검증 12개
```

`all`은 끝에 "겹침+넘침+밖 = 0"을 찍고, 0이 아니면 종료 코드 1이다. 지도 하나만 그리려면:

```
python tools/viz_map.py one <버전 디렉터리> --site 이름 [--query "주문 취소하고 싶어"] [--log 빌드로그 --log-key govuk/base] [--state s_xxx]
python tools/viz_map.py check docs/figures/*/overview.svg     # 겹침 검사만 다시
```

프리셋(`presets()`):

| 사이트 | 버전 디렉터리 (읽기만) | 경로(D) 목표 문장 | 탐색 순서(C) 출처 |
|---|---|---|---|
| govuk, sauce, dmv, datago, konkuk | `/Users/neuron.bot/gradproject/midterm/research/calibration/<site>/base/maps/<site>/<버전>/` | 없음 | 같은 폴더의 빌드 로그 `log_base1.txt` / `log_base2.txt` / `log_sauce.txt` |
| mini-admin | `maps/mini-admin/ACTIVE` | 주문 취소하고 싶어 | states.jsonl 순서 |
| govuk-demo | `maps/govuk-demo/ACTIVE` | 연금 얼마 받는지 알고 싶어 | states.jsonl 순서 |
| demo-shop | `schema/maps/demo-shop/v0` | 주문 취소 | 없음 (손으로 만든 지도라 생략) |

calibration 경로는 `tools/viz_map.py`의 `CALIB` 상수. 폴더가 없으면 그 사이트만 건너뛴다. 원본 지도 파일은 절대 안 고친다.

## 2. 결과물

```
docs/figures/
  before_after.svg/png        이전(Page→Element) vs 지금(State/Action), govuk
  <site>/overview.svg/png     A. 전체 지도
  <site>/state_card.svg/png   B. 상태 하나의 행동 카드
  <site>/trace.svg/png        C. 탐색 순서 (demo-shop 없음)
  <site>/route.svg/png        D. 경로 미리보기 (mini-admin, govuk-demo, demo-shop)
  <site>/graph.json           E. 뷰어용 내보내기 (좌표 포함)
  graphs.js, index.json       뷰어가 읽는 묶음(file://에서도 됨) / 사이트 목록
  viewer.html                 E. 대화형 뷰어 (원본 tools/viz_viewer.html)
  report.json                 그림마다 글자 수, 겹침/넘침/밖, 최소 글자 크기, 크기
```

PNG 27장, 전부 1920x1080. 지도별 숫자(그림 사이드바와 같은 값, `analyze()`가 계산):

| 지도 | 상태 (도달) | 행동 | 묶은 선 | 도착 모름 (외부 제외) | 추론 | 빌드 s / 클릭 / 로드 | 그림 |
|---|---|---|---|---|---|---|---|
| govuk | 11 (11) | 373 | 44 | 290/340 = 85.3% | 362 | 89.1 / 12 / 31 | overview, state_card, trace, before_after |
| sauce | 8 (8) | 249 | 50 | 41/185 = 22.2% | 231 | 277.1 / 18 / 29 | overview, state_card, trace |
| dmv | 12 (12) | 345 | 50 | 181/276 = 65.6% | 322 | 219.2 / 25 / 35 | overview, state_card, trace |
| datago | 12 (12) | 701 | 11 | 332/383 = 86.7% | 674 | 154.3 / 28 / 40 | overview, state_card, trace |
| konkuk | 4 (4) | 216 | 10 | 114/168 = 67.9% | 194 | 383.5 / 23 / 19 | overview, state_card, trace |
| mini-admin | 13 (13) | 194 | 96 | 22/168 = 13.1% | 166 | 49.6 / 31 / 48 | overview, state_card, trace, route |
| govuk-demo | 11 (11) | 373 | 44 | 290/340 = 85.3% | 362 | 89.1 / 12 / 31 | overview, state_card, trace, route |
| demo-shop | 7 (7) | 13 | 9 | 1/12 = 8.3% | 1 | 0.0 / 0 / 0 (손으로 만듦) | overview, state_card, route |

- "도착 모름 (외부 제외)" = (dst null 중 off_site 아닌 것) / (전체 − off_site). 외부 링크는 원래 안 누르는 게 맞아서 뺐다.
- govuk/datago가 85%대인 건 calibration 빌드가 depth=1이라 d1 상태의 요소는 누르지 않고 기록만 했기 때문(`not_executed_budget`). 그림이 틀린 게 아니라 빌드 설정이 그렇다.
- govuk-demo는 calibration govuk와 같은 버전(`govuk-20261029-fab69f`, actions.jsonl 동일)이다. 경로 그림 때문에 따로 둔다.

## 3. 그림별 규칙

### A. overview (전체 지도)
- 노드 = State. 이름은 제목에서 사이트 꼬리(` - GOV.UK`)를 뗀 것. 같은 제목이 여럿이면 먼저 발견된 상태와 다른 점을 붙인다
  (`Dashboard · 메뉴 Account`, `· 탭 Activity`, URL이 다르면 경로 끝 `· login.do`). 둘째 줄은 url_template.
- 원 크기와 숫자 = 그 상태에서 출발하는 행동 수. 시작 상태는 파란 테두리 + "시작" 표시.
- 카드 오른쪽 아래 배지: `! n` 비가역 위험(빨강), `↺ n` 제자리 행동(dst = src: 폼 입력, 다시 누르기), `? n` 도착 모름, `휘발` volatile 영역 있음.
- 배치: entry에서 BFS 깊이(도착을 아는 행동만, 제자리 제외)로 열을 나눈다. 열 안 순서는 앞 열 부모 위치 평균, 같으면 발견 순서. 도달 못 하는 상태는 맨 끝 점선 열.
- 선 = (출발, 도착) 상태 쌍 하나에 선 하나. 행동 하나마다 선을 긋지 않는다(지도당 행동 13-701개).
  - 파랑 = 그 쌍에 실제로 눌러 본 행동(observed_n>0)이 하나라도 있음. 연회색 = 전부 추론(공통 메뉴 링크 복제 등).
  - 빨강 = 비가역 위험(yes) 행동이 끼어 있음. 단, 실제 지도 8개에는 이런 선이 0개다. 빌더가 위험한 건 안 누르니까
    도착을 모르고, 그래서 전부 빨간 점선 "위험해서 안 누름" 상자로 간다. 선 색 규칙은 테스트가 메모리에서 만든 예로 확인한다.
  - 굵기 = log2(행동 수). 숫자 라벨은 2개 이상이거나 위험일 때만.
- 묶기(털뭉치 방지) 규칙:
  1. 이웃 열로 가는 선(fwd)은 곡선. 거꾸로 이웃 열(back)은 같은 곡선을 9px 아래로 평행하게.
  2. 같은 열 안 이동은 열 오른쪽 "빗": 도착 상태마다 세로 버스 하나, 출발은 버스에 점으로 붙는다. 선 요소는 행동 쌍마다 따로지만 버스 위에서 겹쳐서 한 줄로 보인다.
     sauce/dmv처럼 모든 상태가 서로 링크하는 공통 메뉴가 털뭉치 대신 격자(사실상 인접 행렬)로 보인다.
  3. 2열 이상 건너는 선은 그래프 위/아래 통로로 돌리고, 도착지마다 통로 하나를 같이 쓴다(도착지별 번들). 도착 열에 상태가 하나뿐이면 카드 위/아래 변으로 바로 들어간다.
  4. 라벨 솎기: 라벨은 이미 놓인 라벨·카드와 겹치면 안 놓는다(`Placer`). 같은 열 빗에는 숫자 라벨을 안 단다.
- 도착 모름 = 사유별 점선 상자 하나(외부 사이트 / 위험해서 안 누름(빨강) / 예산·깊이 / 시간 초과 / 결과가 매번 다름 / 오류), 행동 수와 몇 개 상태에서 나왔는지.
  선은 안 긋는다(상태 11개 × 사유 4개 = 선 44개가 또 생김). 대신 카드마다 `? n` 배지.
- 오른쪽 숫자 패널은 manifest.build_cost와 build_metrics.json(있으면) 값. 범례도 같은 패널.

### B. state_card (상태 하나)
- 자동 선택: 그 상태 행동의 범주(비가역, 입력 슬롯, submit, 눌러 본 이동, 제자리, 추론, 도착 모름 사유별) 종류가 가장 많은 상태. 같으면 시작 상태, 그다음 행동 많은 쪽. `--state`로 바꿀 수 있다.
- 12줄 고르는 규칙: 비가역 2, 입력 슬롯 2, submit 1, 눌러 본 이동 3, 제자리 1, 추론 1, 도착 모름 사유마다 1, 남으면 파일 순서. 줄 순서는 actions.jsonl 순서. 나머지는 "+N개 더 (종류별)".
- 왼쪽 패널: url_template, UI 상태, 관측 횟수, 휘발 영역, 골격 해시, 행동 종류/도착 분류/위험/슬롯 수.

### C. trace (탐색 순서)
- 출처 1순위: calibration 빌드 로그의 `+ state #k dD ...` 줄. 로그 상태 수와 지도 상태 수가 같고 `merged_states_on_final_templating == 0`일 때만 k번째 줄 = states.jsonl k번째 상태로 맞춘다(5개 사이트 다 해당).
- 2순위: states.jsonl 순서. `axis/build/writer.py`가 상태를 발견 순서(node.order)로 쓰기 때문에 이 순서가 곧 발견 순서다. 깊이는 State.depth.
- 부모(어디서 와서 발견했나) = 먼저 발견된 상태에서 이 상태로 오는 행동 중 눌러 본 것 우선, 얕은 쪽 우선. 그 행동 이름을 화살표 끝에 쓴다. 로그에는 부모가 없어서 이건 지도에서 추정한 것이다.
- 아래 막대 = 상태마다 기록한 행동 수(파랑 눌러 봐서 도착 앎 / 회색 추론 / 점선 도착 모름).
- demo-shop은 `builder.method=manual`이라 탐색 순서가 없다 → 그림 안 만들고 report에 이유를 적는다.

### D. route (경로 미리보기)
- 데모 서버와 같은 코드: `axis/serve/store.py`의 `build_docs` + `plan_for_query`(BM25 목표 검색 → `models.plan`). entry에서 출발.
- 지도 나머지는 흐리게, 경로 위 카드는 파란 테두리, 단계 번호 동그라미. 비가역 단계는 빨강.
  목표가 도착 모름 행동(취소 확정 버튼)이면 출발 카드 옆에 점선 깃발로 단다.
- 결과: mini-admin "주문 취소하고 싶어" → 1위 "주문 취소하기", Orders 링크 → 목록 항목 → 'Confirm cancel'(빨강, 되돌릴 수 없음) 3단계.
  govuk-demo "연금 얼마 받는지 알고 싶어" → 'Check your State Pension forecast' 1단계. demo-shop "주문 취소" → My Orders → 주문 항목 → Cancel Order → 'Yes, cancel'(빨강) 4단계.

### E. viewer.html
- `docs/figures/viewer.html`을 그냥 더블클릭(file://)하면 `graphs.js`(`window.AXIS_GRAPHS`)로 8개 지도를 다 읽는다. HTTP로 열면 graphs.js가 없을 때 `index.json` → `<site>/graph.json`을 fetch. 다른 graph.json은 파일 열기/끌어 놓기.
- 휠 확대/축소, 끌어서 이동, 상태 클릭 → 오른쪽에 그 상태 행동 표(role, 이름, 종류, 위험, 도착; 도착 상태 클릭하면 그리로 이동), 위험/종류/도착/눌러 본 것만 필터(선과 표에 같이 적용), [경로] 버튼(저장된 경로 강조). URL `#site=mini-admin&state=s_xxx`로 바로 열 수 있다.
- 좌표는 Python 레이아웃을 그대로 쓴다(그림과 뷰어 모양이 같음). 외부 CDN 없음.

### before_after (이전 vs 지금)
- 왼쪽은 2차 계획(10/17)의 Page→Element 모델 규칙(URL 하나 = Page, 링크만 따라감, 버튼·폼은 안 누름)을 **같은 govuk 버전 데이터에 적용해서 투영한 개념도**다. 옛 크롤러(AXIS)를 다시 돌린 결과가 아니다. 그림 부제에도 적어 뒀다.
- 오른쪽은 실제 State/Action: 같은 URL `/`이 세 상태(기본, 메뉴 펼침, 검색 펼침)로 갈리고, 눌러 본 링크는 도착 상태로, 위험/예산/외부는 사유별 상자로.
- 요소는 entry 상태 행동에서 자동으로 고른다: 이름 있는 눌러 본 링크 3개(서로 다른 도착), 같은 URL의 UI 상태로 가는 행동 2개, 위험해서 안 누른 행동 1개.

## 4. 품질 검사

- 색: 파랑 #1D5FD6(눌러 본 것, 강조), 빨강 #D1302A(비가역/위험), 회색 #8A94A6/#AEB6C2(추론, 모름). 점선은 "모름"에만.
  dataviz 스킬 검증기(`validate_palette.js`)로 세 색을 돌렸다. 회색은 채도 하한·대비 3:1 미만으로 FAIL/WARN이 나온다.
  일부러 흐리게 한 색이라 그대로 두고, 회색 표시에는 전부 글자 라벨을 같이 붙였다. 파랑↔빨강 색각 이상 구분은 PASS.
- 글꼴: Apple SD Gothic Neo → Noto Sans KR → Malgun Gothic → 산세리프. 최소 14px(1920 기준). `Svg.text()`가 14 미만이면 예외를 낸다.
- 겹침 검사(`_CHECK_JS`): Chromium에서 SVG를 실제로 렌더한 뒤 모든 `<text>`의 화면 상자(getBoundingClientRect)를 짝으로 비교해서 가로·세로 모두 1px 넘게 겹치면 1건.
  같이 세는 것: 캔버스 밖으로 나간 글자, `data-box`가 붙은 글자(카드·표 칸 안 글자)가 그 상자를 넘친 것, 계산된 최소 글자 크기.
  현재 27장 전부 겹침 0, 밖 0, 넘침 0, 최소 14px(`docs/figures/report.json`).
- 이 검사는 글자끼리만 본다. 선이 글자 위를 지나가는 건 못 잡는다 → 눈으로 보고 고쳤다(아래). 선 위에 놓이는 라벨은 흰 테두리(halo)를 줬다.

### 그림을 직접 보고 고친 것
1. 첫 overview: 같은 열 안 추론 이동을 호(arc)로 그렸더니 mini-admin에서 털뭉치 → 도착별 세로 버스 "빗"으로 바꿈.
2. 배지가 제목 줄에 있어서 제목이 "Dash…", "…"까지 잘림 → 배지를 둘째 줄(url 옆)로, 제목은 폭 전부 사용. 자리가 남으면 제목 폭 한도를 넓혀서 다시 시도.
3. 행동 1개짜리 선마다 "1" 라벨이 붙어 지저분함 → 2개 이상/위험만.
4. 추론 선을 점선으로 했더니 "도착 모름" 점선 상자와 헷갈림 → 추론은 연회색 실선, 점선은 모름 전용.
5. 2열 건너는 선(mini-admin d2→시작)이 위·아래 통로를 다 써서 그래프를 감싸는 테두리처럼 보임 → 도착지마다 통로 한쪽만, 혼자인 열이면 카드 위 변으로 바로.
6. route: 경로 강조 테두리를 원 위에 그려서 "13"이 "3"으로, "17"이 "·7"로 가려짐 → 강조를 카드보다 먼저(아래에) 그림.
7. demo-shop: 열이 4개라 도착 모름 상자가 마지막 열 카드와 겹침(검사가 2건 잡음) → 오른쪽에 자리 없으면 그래프 아래 가로 줄로. 경로 깃발이 상자와 겹침(4건) → 깃발 자리를 후보 4곳 중 빈 곳으로, 화살표는 가까운 카드 변에서.
8. demo-shop 깃발 화살표가 카드 제목을 가로지름 → 깃발이 카드 위/아래면 그 변에서 출발.
9. datago: 같은 제목 구분자에 전체 URL을 붙여 둘째 줄과 중복 → URL 경로 끝(`login.do`)만.
10. trace: 부모→자식 선이 시작 상태 라벨을 관통, d1→d2 선이 옆 원과 라벨을 가로지름 → 시작 상태는 원 오른쪽에서, 중간 상태는 바로 아래로 꺾고, 라벨에 흰 테두리. 위쪽 빈 공간 줄이고 막대 범례를 색 견본으로.
11. before_after: 이름 없는 링크가 'click'으로 나옴 → 이름 있는 링크만. UI 상태 화살표가 카드 글자를 관통 → 카드 왼쪽 바깥 곡선으로, 행동 이름은 카드 안 부제로.
    위험 예시 문장이 패널 밖으로 나감, 선 라벨이 나중에 그린 선에 덮임 → 예시는 상자 안으로, 선 라벨은 맨 마지막에 흰 테두리로.
12. state_card: "입력 슬롯" 개수가 범주 기준(비가역이 먼저 잡힘)이라 실제 param_slot 수와 다름 → param_slot 있는 행동 수로.

## 5. 테스트

`python -m tests.test_viz` (임시 폴더에 demo-shop, mini-admin을 그림):
- 파일 있음, SVG > 5 KB, PNG > 30 KB, PNG 헤더 크기 1920x1080
- 겹침 0, 넘침 0, 밖 0, 최소 글자 ≥ 14
- SVG의 노드 집합/노드별 행동 수, 선 개수와 선별 행동 수, 도착 모름 상자(사유→개수)가 테스트 안에서 `load_version`으로 따로 센 값과 같음
- 빨간 선 집합 = 위험 쌍 집합(실제 지도엔 0개라 메모리에서 mini-admin 'Confirm cancel'에 도착을 붙인 예로 한 번 더: 빨간 선 정확히 1개)
- 경로: 단계 action_id = plan 결과, 1단계 출발 = entry, 단계끼리 이어짐, 마지막이 'Confirm cancel'/'Yes, cancel'이고 비가역, 마지막 동그라미만 빨강
- graph.json: 노드·선·행동 수
- demo-shop trace 생략 확인

## 6. 한계 / 의심

- 반쪽 폭(960px)으로 줄이면 제목 18px → 9px, 보조 글자 14px → 7px. 구조와 제목은 읽히지만 url·배지는 작다. overview는 슬라이드 전체 폭으로 쓰는 게 낫다.
- 모든 실제 지도가 시작 상태 → d1 별 모양이다(calibration depth=1, mini-admin depth=2). 깊은 지도(수십 상태, 열 5개 이상)는 안 그려 봤다. 열이 많으면 카드 폭을 줄이고, 그래도 안 되면 그림을 세로로 늘린다(글자는 안 줄임). 한 열에 상태가 너무 많은 경우의 열 나누기는 없다.
- 같은 열 "빗"은 모든 상태가 서로 링크하는 사이트에서 격자가 된다. 털뭉치보다는 낫지만 어느 점이 어느 출발인지는 카드 높이로 읽어야 한다.
- 겹침 검사는 글자-글자만 기계로 본다. 선-글자 겹침은 눈으로 봤고 halo로 가렸다.
- trace의 "부모"는 로그에 없어서 지도에서 추정. d1 상태의 행동이 전부 추론인 건 depth=1 빌드라서다.
- before_after 왼쪽은 개념 투영이다. 옛 AXIS 결과(2차 계획 slide 17: sauce 40 URL → Page 22, Element 114)를 다시 만든 게 아니다.
- calibration 경로가 절대 경로(`CALIB`)라 다른 머신에서는 그 다섯 사이트가 건너뛰어진다.
- report.json/graph.json에 버전 디렉터리 절대 경로는 안 넣었지만 report의 그림 경로는 docs/figures 기준 상대 경로다.
