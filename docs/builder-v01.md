# 빌더 v0.1 (보정 backlog + 스키마 rev3)

작성 2026-11-06, 브랜치 `feat/builder-v01`. v0 설명은 `docs/builder.md`, 스키마 변경은 `schema/CHANGELOG.md`(rev3), 정한 것은 `docs/decisions-log.md`.
근거가 된 실패 모드는 보정 보고서 `midterm/research/calibration/report.md` §5(F1, F3, F6, F9 등)다.
표기: [측정] 이번에 실제로 돌린 숫자 / [판단] 해석 / [추론] 안 재 본 설명.

## 0. 한 화면 요약

- **settle**: 캐러셀·시계·롱폴링·자동재생 동영상 픽스처에서 대기가 8 s 상한에 걸리던 문제를 없앴다. 빌드 81 s → 9 s, 40 s → 7.5 s, 대기 상한 걸림 0회 [측정]. **실사이트 konkuk에서는 아직 확인 못 함**(§4: v0.1 첫 버전으로 18/18 상한, 원인 추정 뒤 고친 코드는 재확인 안 함).
- **prefetch**: Speculation Rules / link prefetch를 페이지 쪽에서 무력화했다. 픽스처(dyn-spec)에서 서버 prefetch hit 60 → 0, 서버 문서 GET 67 → 10, 빌더가 센 문서 요청 = 서버 문서 GET(10 = 10) [측정]. (2026-11-06 numcheck: 원래 "67 → 0"이라 적었는데 `docs/measure/builder-v01-*.json`의 `server_prefetch`는 60 → 0이다.) 이제 `page_loads`는 실제로 나간 문서 요청 수다.
- **호버 메뉴**: aria-expanded 없는 CSS/JS 호버 메뉴를 열어 in-place 상태(`ui.expanded`에 `hover:…`)와 `kind=hover` 행동으로 남긴다. 픽스처에서 하위 메뉴 링크 4개가 처음으로 지도에 들어감 [측정].
- **POST 이동**: 차단은 그대로, 사유를 `post_navigation`으로 따로 세고 validator `coverage_loss`에 올린다. 서버 POST 0 [측정].
- **스키마 rev3**: 새 사유 5개, `Action.note`, `Locator.shadow_path`, `ParamSlot.group`, `kind=hover`, 내용 서명 variant 규칙, 변환 스크립트. 데모 지도 2개를 변환해 활성화했다(ID 그대로).
- **무한 스크롤 / iframe / shadow**: 스크롤로 붙은 항목은 묶음 하나로 접고, 같은 출처 iframe 안 링크를 누르고(입력은 안 함), shadow root 안 요소는 `shadow_path`로 다시 찾는다.
- **결정성**: 로컬 픽스처 12개 전부 같은 설정 두 번 빌드 → state/action Jaccard 1.0 [측정]. mini-admin은 v0와 state/action ID가 전부 같다(Jaccard 1.0, 사유만 바뀜) [측정].

## 1. 실행

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY -m tests.test_builder_v01                      # v0.1 실패 모드 9개 (약 3분)
$PY -m tests.test_builder                          # v0 테스트 10개 (약 6분)
$PY -m tests.fixtures.dyn_site                     # 동적 픽스처 서버만 띄우기 (/carousel/ /poll/ /spec/ /hover/ /post/ /feed/ /frame/ /shadow/)
git archive main | tar -x -C /tmp/axis-main        # before 코드
$PY tools/measure_builder.py --code-root /tmp/axis-main --out /tmp/measure/before.json
$PY tools/measure_builder.py --code-root . --out /tmp/measure/after.json
$PY tools/measure_builder.py --table /tmp/measure/before.json /tmp/measure/after.json
$PY tools/public_remeasure.py --code-root . --site govuk --label after1 --cap 20 --out /tmp/pub   # 실사이트 (§4)
$PY schema/migrate_rev3.py maps/<site>/<version> [--activate]                                  # 옛 지도 → rev3
```
새 CLI 옵션: `--page-budget-s 120`, `--no-hover`, `--max-hovers 8`, `--scroll 3`, `--no-frames` (`docs/builder.md` §2 표).

## 2. 바뀐 것 (작업 항목별)

### 2.1 settle (`axis/build/settle.py`, `browser.py settle()`)
- DOM: aria-live/marquee/timer/log/status/carousel 안 변이는 처음부터 무시. 같은 요소(또는 그 부모)에 속성/글자만 바뀌는 변이가 3번 쌓이면 "도는 영역"으로 보고 그 안 변이를 무시한다(후손 300개 넘는 요소, body/html 제외). 자식 요소가 붙는 변이(목록 렌더)는 이 판정에 안 쓴다.
- 찾은 도는 영역의 css는 URL path별로 기억해서 같은 path를 다시 열 때 처음부터 뺀다(상태 로드 3번 + 클릭마다 복귀라 같은 path를 여러 번 연다).
- 네트워크: xhr/fetch가 2.5 s 넘게 안 끝나면 롱폴링으로 보고 그 path를 뺀다(그 뒤 요청도). 한 번 대기 안에서 같은 path가 4번 넘게 시작되면 폴링으로 본다.
- 상태당 시간 예산(`--page-budget-s`, 기본 120 s). 넘으면 남은 후보는 `not_executed_budget`, cap `page_budget`.
- 지표: `counters.settle_calls / settle_timeouts / settle_waited_ms / settle_ignored_mutations`.

### 2.2 Speculation Rules / prefetch (`axis/build/prefetch.py`)
- init script가 `<script type=speculationrules>`와 `<link rel=prefetch|prerender>`를 등록 전에 무력화한다. 파서가 넣는 것은 MutationObserver(HTML 파서가 `</script>`에서 prepare 전에 microtask checkpoint를 돎), JS가 넣는 것은 DOM 삽입 메서드 감싸기, `HTMLScriptElement.supports('speculationrules') = false`.
- route에서 `Sec-Purpose: prefetch|prerender` 요청은 abort.
- 문서 요청 계수: route에서 계속 보내는 문서 GET(최상위, iframe, 새 탭) + request 이벤트의 리다이렉트 hop(route를 안 거침, 실측). `build_cost.page_loads`와 `--max-page-loads`가 이 수를 쓴다. v0의 goto 수는 `goto_loads`.
- 확인: 스냅샷마다 navigation `deliveryType`이 prefetch면 `W_PREFETCH_NAV` 경고 + 1 더 셈(HTTP `Speculation-Rules` 헤더처럼 못 막는 경우 대비). 픽스처·실사이트에서 0번 [측정].
- 버린 대안(route.fetch로 HTML 고치기)과 이유는 decisions-log 4.

### 2.3 호버 메뉴 (`explore.py do_hovers`, `browser.py EXTRAS_JS hoverHint`)
- 후보: nav/header 안 링크/버튼/메뉴항목, aria-expanded 없음, 그리고 aria-haspopup이 있거나 자기를 품은 `li` 안에 숨은 링크 묶음이 있음. 상태당 최대 8개, 위험 이름은 마우스도 안 올림.
- 같은 로드에서 호버 직전 관측과 비교해 새로 보이는 링크/버튼이 있으면 in-place 상태. 관측기 ui가 안 바뀌면 `ui.expanded`에 `hover:<role>:<name>`을 붙인다. 행동은 `kind=hover`, `note`에 새로 보인 요소 이름.
- 그 상태는 URL로 못 열어서 다시 갈 때 부모에서 호버를 재생한다(`via` = hover). 다른 상태에서 이미 연 요소는 `inferred_inplace`로 남기고 다시 안 연다(클릭 in-place와 같은 규칙).
- replay와 where_am_i는 `hover:` 항목을 선택 사항으로 맞춘다(런타임 관측기는 그 항목을 안 낸다).

### 2.4 POST 이동 (`explore.py click()`, `do_forms`)
- 클릭 탓 non-GET이 전부 최상위 문서 이동(JS로 만든 POST 폼 제출 등)이면 사유 `post_navigation`, note에 `document navigation POST <path> blocked`. 위험 판정은 v0 그대로(network 근거 yes). fetch/xhr POST는 `not_executed_risky` 그대로.
- POST 검색 폼(role=search 또는 검색칸)은 v0처럼 제출하지 않고 사유만 `post_navigation`(위험 unknown 그대로).
- validator 지표 `coverage_loss = {post_navigation, robots}`. 서버 `steps.py`는 post_navigation도 확인 창.

### 2.5 스키마 rev3 (`schema/`)
- `dst_unknown_reason` 추가: `inferred_inplace`, `click_failed`, `new_tab`, `post_navigation`, `robots`. 빌더 v0.1은 클릭 예외를 `click_failed`로(v0 `timeout`/`error`), 같은 출처 새 탭을 `new_tab`으로(v0 `off_site`), robots 금지를 `robots`로(v0 `not_executed_budget`), 복사 안 한 in-place 결과를 `inferred_inplace`로(v0 `not_executed_budget`) 쓴다.
- `Action.note`(관측 메모, ID 밖), `Locator.shadow_path`, `ParamSlot.group`(radio 묶음), `kind=hover`, `manifest.schema_rev = 3`, `builder.method = migrate`.
- checkbox/switch = `select` + options `["checked","unchecked"]`, radio = 버튼마다 `select` + options `[자기 이름]` + `group`, native select/combobox = options 목록. 검증 경고 `W_CHECKBOX_SHAPE`, `W_RADIO_SHAPE`.
- 슬롯 locator의 css = 묶음 css(폴백 아님), 경고 `W_SLOT_NO_CSS`(rev3 지도만).
- **variant 규칙**: 같은 (url_template, ui_key)에 내용 서명(보이는 폼 칸 role|이름 집합, chrome 영역·iframe 밖)이 2개 이상이면 군집마다 variant = 서명 6hex. 컬렉션 항목 템플릿은 하나. 빌더는 탐색 중 상태 키를 (url_template, ui_key, 서명)으로 둬서 login/register를 따로 연다. 이유는 decisions-log 2.
- 변환: `schema/migrate_rev3.py`(데이터에서 확정할 수 있는 것만 바꿈). `maps/mini-admin`: off_site→new_tab 13, not_executed_budget→inferred_inplace 16, self-loop note 5. `maps/govuk-demo`: not_executed_budget→inferred_inplace 18 [측정]. ID 불변, 라벨/임베딩 복사, ACTIVE를 `-rev3`로.
- 옛 지도 로드/검증 결과는 그대로(rev3 필드가 기본값이면 content_hash에서 뺌).

### 2.6 무한 스크롤 / iframe / shadow
- 무한 스크롤: URL로 열리는 새 상태에서, 안정성 로드가 끝난 깨끗한 페이지를 끝까지 스크롤 → 대기, 문서 높이가 안 늘면 멈춤(최대 3번). 붙은 요소는 구체 행동이 안 되고, 처음 요소와 같은 묶음이면 묶음에, 아니면 같은 영역+role 2개 이상이면 슬롯, 나머지는 버림. 그 묶음 행동 note에 `infinite scroll: n of m items appended by scrolling`.
- iframe(같은 출처, 읽기 전용): 안 링크/버튼은 같은 안전 검사 뒤 누른다(핸들은 그 프레임 컨텍스트에서 만듦). 입력칸/제출은 기록·실행 안 함. 최상위 URL은 그대로인데 iframe만 이동하면 self-loop + note `navigated inside iframe to …`.
- shadow: 관측기가 이미 내던 `element.shadow_path`를 Locator에 저장. 관측기에 `axisObserve.queryCss(loc)`(frame_path → shadow_path를 따라가 css 찾기)를 넣고 위젯 css 폴백이 그것을 쓴다(확장 사본도 동기화).

## 3. 로컬 픽스처 before/after [측정]

before = `main`(edf03df) 코드, after = 이 브랜치 최종(리뷰 반영 뒤). 원자료 `docs/measure/builder-v01-{before,after}.json`. 같은 픽스처(이 브랜치 `tests/fixtures`), `delay_ms=0 loads=3 depth=2 explore_search`(ui-pages만 depth 1), 각 2회 빌드. `tools/measure_builder.py`. 숫자는 첫 빌드, J는 두 빌드의 ID Jaccard.
unk(off) = off_site를 뺀 dst 모름 비율. page_loads는 before = goto 수, after = 실제 문서 요청 수(뜻이 다름, §2.2). 서버 문서 GET = 픽스처 서버가 받은 HTML GET(prefetch 포함, shop은 서버 기록 없음).

| 픽스처 | 상태 | 행동 | unk | unk(off) | 도달 | wall s | page_loads | 서버 문서 GET | 클릭 | state J | action J |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mini-admin | 13 → 13 | 194 → 194 | 0.247 → 0.247 | 0.131 → 0.193 | 13 → 13 | 49.8 → 56.8 | 48 → 68 | 68 → 68 | 31 → 31 | 1.0 → 1.0 | 1.0 → 1.0 |
| shop | 8 → 9 | 128 → 143 | 0.172 → 0.168 | 0.117 → 0.112 | 8 → 9 | 39.0 → 45.7 | 41 → 64 | - | 25 → 25 | 1.0 → 1.0 | 1.0 → 1.0 |
| ui-pages | 2 → 2 | 38 → 40 | 0.605 → 0.575 | 0.605 → 0.575 | 2 → 2 | 18.5 → 22.4 | 15 → 43 | 39 → 43 | 16 → 18 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-carousel | 2 → 2 | 4 → 4 | 0 → 0 | 0 → 0 | 2 → 2 | **81.0 → 8.7** | 7 → 10 | 10 → 10 | 3 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-poll | 2 → 2 | 4 → 4 | 0 → 0 | 0 → 0 | 2 → 2 | **81.1 → 9.4** | 7 → 10 | 10 → 10 | 3 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-media | 2 → 2 | 4 → 4 | 0 → 0 | 0 → 0 | 2 → 2 | **40.3 → 7.5** | 7 → 10 | 10 → 10 | 3 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-spec | 2 → 2 | 4 → 4 | 0 → 0 | 0 → 0 | 2 → 2 | 6.1 → 7.4 | 7 → 10 | **67 → 10** | 3 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-hover | 3 → 5 | 12 → 28 | 0 → 0.071 | 0 → 0.071 | 3 → 5 | 7.8 → 25.3 | 9 → 29 | 12 → 29 | 4 → 10 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-post | 2 → 2 | 7 → 7 | 0.571 → 0.571 | 0.571 → 0.571 | 2 → 2 | 7.9 → 9.2 | 7 → 9 | 9 → 9 | 4 → 4 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-feed | 2 → 2 | 3 → 2 | 0 → 0 | 0 → 0 | 2 → 2 | 6.2 → 8.7 | 7 → 10 | 10 → 10 | 3 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-frame | 1 → 2 | 0 → 3 | 0 → 0 | 0 → 0 | 1 → 2 | 2.0 → 7.3 | 3 → 15 | 6 → 15 | 0 → 3 | 1.0 → 1.0 | 1.0 → 1.0 |
| dyn-shadow | 2 → 2 | 5 → 5 | 0 → 0 | 0 → 0 | 2 → 2 | 7.9 → 9.0 | 8 → 11 | 11 → 11 | 5 → 5 | 1.0 → 1.0 | 1.0 → 1.0 |

읽는 법 [판단]
- after는 서버 기록이 있는 픽스처 11개 전부에서 page_loads = 서버 문서 GET이다. before는 mini-admin 48 대 68, spec 7 대 67(Sec-Purpose prefetch 요청 60 포함)로 적게 셌다.
- mini-admin: 상태/행동 ID가 v0와 전부 같다(compare_versions Jaccard 1.0, dst 일치 1.0). 바뀐 건 사유뿐이다(not_executed_budget→inferred_inplace 16, off_site→new_tab 13). unk(off)가 0.131 → 0.193으로 오른 건 같은 출처 새 탭(13개)이 이제 off_site가 아니라서다. 커버리지가 준 게 아니다.
- shop: `/account/*`가 login/register 두 상태(variant)로 갈려서 상태 8 → 9, 행동 128 → 143(register 화면의 행동이 처음 들어감).
- wall: 동적이 아닌 픽스처는 호버 후보 검사·스크롤 확인 때문에 1-7 s 늘었다(mini-admin +7.0 s, shop +6.7 s, ui-pages +3.9 s). 캐러셀/롱폴링은 81 s → 9 s, 자동재생 동영상은 40 s → 7.5 s.
- hover: 하위 메뉴 링크(Laptops, Phones, Repair, Install)가 호버 상태에서 출발하는 행동으로 들어갔다. 늘어난 unk 0.071은 다른 상태의 호버 메뉴를 복사 안 한 `inferred_inplace` 2개다.
- post: 숫자는 같고 사유만 `not_executed_risky` 4 → `post_navigation` 4. 커버리지 손실이 보고서에서 분리돼 보인다.
- feed: before는 처음 2개 항목을 구체 행동 2개로 뒀다(묶음 기준 3개 미만). after는 스크롤로 30개를 더 보고 32개 묶음 행동 하나(collection_item)로 접었다.
- frame: before는 iframe 안 요소를 하나도 안 눌렀다(행동 0). after는 `Notice A`(target=_top) 도착 상태와 iframe 안 이동 self-loop를 남겼다.
- (before의 feed/hover는 픽스처를 고친 뒤 다시 잰 값. hover 하위 메뉴 href와 feed 스크롤 방식을 바꿨다.)

## 4. 실사이트 최소 재확인 [측정]

2026-11-06, `tools/public_remeasure.py`. 사이트마다 before(main 코드) 1회 + after 2회, 빌드당 문서 요청 상한 20(러너가 route/request 이벤트에서 직접 세고 넘으면 abort), `depth=1 max_states=12 max_clicks=30 loads=3 delay_ms=1000`, robots 켬, 쿠키 동의 버튼 안 누름(보정 때와 같은 `--block-regex`), 429/403/Retry-After/봇 제목이면 정지. 빌드 사이 20 s, 사이트 사이 60 s.
문서 요청 합계: gov.uk 16 + 19 + 19 = 54, konkuk 17 + 17 + 17 = 51 + 진단 1회 로드(리다이렉트 hop 포함 약 6) ≈ 57 (둘 다 60 이하). 정지 조건 0건, prefetch로 받은 문서 0, 검증 오류/경고 0.

| 사이트 | 빌드 | 상태 | 행동 | unk(off_site 제외) | 도달 | wall s | 문서 요청(러너) | 빌더 page_loads | 클릭 | settle 상한 걸림 | 상한 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gov.uk | before | 5 | 171 | 0.881 | 5 | 32.0 | 16 | 13 (goto만) | 5 | (안 셈) | page_loads |
| gov.uk | after1 | 6 | 207 | 0.876 | 6 | 41.1 | 19 | 19 | 6 | 0 / 25 | page_loads |
| gov.uk | after2 | 6 | 207 | 0.876 | 6 | 38.1 | 19 | 19 | 6 | 0 / 25 | page_loads |
| konkuk | before | 2 | 131 | 0.822 | 2 | 157.3 | 17 | 8 (goto만) | 7 | (안 셈) | page_loads |
| konkuk | after1 | 6 | 376 | 0.883 | 6 | 171.4 | 17 | 17 | 0 | **18 / 18** | page_budget |
| konkuk | after2 | 6 | 376 | 0.883 | 6 | 172.7 | 17 | 17 | 0 | 18 / 18 | page_budget |

결정성(같은 코드 두 번): gov.uk after1-after2 state/action Jaccard **1.0 / 1.0**, dst 일치 1.0. konkuk after1-after2 **1.0 / 1.0**, dst 일치 1.0.
before-after1: gov.uk state 0.83 / action 0.83(after가 `/evisa` 상태 하나 더 염, 공통 행동 dst 일치 0.98), konkuk state 0.14 / action 0.15(after의 상태 5개가 호버 상태).

읽는 법
- gov.uk [측정+판단]: 빌더가 센 문서 요청이 러너 계수와 같다(19 = 19). before는 goto만 세서 13 대 실제 16. 같은 상한 20에서 after가 상태 하나를 더 열었다(before는 goto+클릭으로 상한을 미리 걸어서 덜 씀). settle 상한 걸림 0. 호버 후보 0(gov.uk 메뉴는 aria-expanded 버튼이라 클릭 in-place로 처리, 기존과 같음). 사유는 `not_executed_budget` 일부(8)가 `inferred_inplace`로 옮겨 갔다.
- konkuk [측정]: **settle은 고쳐지지 않았다.** after 두 빌드 모두 대기 18번이 전부 8 s 상한에 걸렸다(무시한 변이 1.6-2.4만 개). 그리고 호버 메뉴 5개(대학소개, 입학안내, 대학/대학원, 학사안내, 대학생활)를 여느라 상태당 시간 예산 120 s를 다 써서 클릭이 0이 됐다(남은 후보 60개는 `not_executed_budget`, cap `page_budget`). 상태 수 2 → 6은 호버 상태 5개 때문이고 실제 페이지는 1개다. 즉 이 설정에서는 **v0보다 쓸모가 줄었다**.
- 원인 진단 [측정 1회 + 추론]: 같은 사이트를 한 번 더 로드해서 HAR를 남기고, 6 s 동안 변이/요청을 기록했다. DOMContentLoaded 뒤 새 요청은 css 4개뿐이었고, 변이 8,154개는 애니메이션 라이브러리가 수백 개 요소의 `style`을 계속 바꾸는 것이었다. HAR를 오프라인으로 재생하면 v0.1 settle이 2.1 s에 끝났다(변이 7,811개 무시). HAR에 자동재생 mp4 두 개가 `Range: bytes=0-` / 206 / 크기 -1(기록 끝까지 안 끝남)로 남아 있었다. 그래서 라이브에서는 **열린 media 스트림이 진행 중 요청으로 남아** 네트워크가 안 조용했던 것으로 본다(오프라인 재생은 HAR 내용을 바로 돌려줘서 재현 안 됨) [추론].
- 고친 것(재확인 못 함): media 요청은 처음부터 대기 계산에서 빼고, xhr/fetch/other가 2.5 s 넘게 열려 있으면 롱폴링으로 본다. 로컬에서 206 응답을 조금씩 흘리는 mp4 페이지는 대기가 3.95 s → 0.53 s로 줄었고(픽스처 `/media/`, 테스트 1) [측정], 호버는 상태 예산의 1/3까지만 쓰게 했다. konkuk 문서 요청 예산(60)이 거의 남지 않아서(약 57 사용) **라이브 재확인은 안 했다**. 다음 실사이트 실행 때 konkuk에서 `settle_timeouts`부터 볼 것.

## 5. 남은 한계 / 안 한 것

- **konkuk settle 수정은 라이브로 확인 못 함**(§4). 원인도 추론이다. 다음에 볼 숫자: `counters.settle_timeouts`, `settle_waited_ms`.
- 호버: 위젯은 hover 단계를 아직 "따라 했다"고 판단하지 못한다(서버 문구만 있음). where_am_i는 hover 항목을 선택 사항으로 맞추는데, 작은 메뉴는 기본 상태와 signature가 비슷해서 순위가 뒤집힐 수 있다 [추론]. 호버 후보 규칙(`li` 안 숨은 링크 묶음 또는 aria-haspopup)은 픽스처 + gov.uk(후보 0) + konkuk(5개)에서만 봤다. 호버 상태마다 상태 1개 + 복사 행동 수백 개가 생겨 실제 페이지 예산을 잡아먹는다(konkuk). `--no-hover`나 `--max-hovers`로 조절.
- 내용 서명 variant: 폼 칸 없이 글만 다른 화면(about vs terms)은 한 State. 칸 구성이 로드마다 바뀌는 페이지는 서명이 흔들려 URL 재방문 판정이 실패할 수 있다(실측 없음). 컬렉션 판정은 "묶음/슬롯 클릭으로 도착"이라 탐색 순서에 기대는 면이 있다(같은 사이트 재빌드는 1.0).
- 묶음 규칙(v0): 같은 href 템플릿 링크 3개 이상이면 이름이 달라도 collection_item 하나로 접는다. 호버로 하위 메뉴가 보이면 nav 링크가 묶음이 되기 쉽다(픽스처는 href를 바꿔 피함). 이름 있는 nav 링크는 묶지 않는 규칙이 필요할 수 있다.
- POST 이동: 사유만 나눴고 커버리지는 그대로(law.go.kr 같은 사이트는 여전히 거의 못 그림). 사이트별 읽기 POST 허용 목록은 소유자 결정(보정 F1). 도착 페이지 로드가 보낸 POST를 클릭 탓으로 보는 문제(F2)는 안 고쳤다.
- prefetch: HTTP `Speculation-Rules` 헤더로 오는 규칙은 못 막는다(감지만, `W_PREFETCH_NAV`). DOM 삽입 메서드를 감싸서 페이지 동작이 아주 조금 바뀐다.
- settle 숫자(2.5 s, 3회, 300개, 120 s)는 픽스처와 konkuk 진단으로만 정했다. 느린 API를 롱폴링으로 오판해 일찍 찍는 경우가 있는지는 replay로 더 봐야 한다.
- 무한 스크롤: 스크롤로 URL이 바뀌는 사이트(pushState 페이지 번호)는 상태 키가 바뀌어 무시한다(`W_SCROLL_CHANGED_STATE`). 스크롤로 붙은 요소의 안정성(로드마다 다른 항목)은 따로 안 잰다(어차피 묶음/슬롯으로만 남음).
- iframe: 같은 출처만. iframe 안 폼은 기록하지 않는다(읽기 전용). 교차 출처 iframe과 closed shadow는 여전히 사각지대.
- 실사이트 표본은 사이트 2곳, depth 1, 빌드당 문서 20개다. 숫자는 예산 잘림에 크게 좌우된다(보정 보고서와 같은 한계). replay(지도 정확도)는 실사이트에서 안 돌렸다.
- LLM은 쓰지 않았다(이 작업에 필요 없음, 서버는 살아 있었음).

## 6. 확인한 테스트 [측정]

- `python -m tests.test_builder_v01`: **9/9 passed** (리뷰 반영 뒤 최종 코드).
- `python -m tests.test_builder`: **10/10 passed** (최종 코드, 약 6분. test_b 서버 위험 hit 0, test_g 재빌드 Jaccard 1.0, test_i replay 30/30).
- `cd schema && python test_schema.py`: **ALL PASSED** (기존 17개 + rev3 7개).
- `python -m tests.test_demo_e2e` ALL PASS, `python -m tests.test_viz` 12/12, `python -m tests.test_ui_states` 10/10, `python -m tests.test_page_globals` exit 0: 최종 코드(46321c5)로 다시 돌려 전부 통과, `tools/sync_extension.py --check` up to date.
- 활성 지도 검증: mini-admin-rev3 / govuk-demo-rev3 오류 0(경고는 옛 버전과 같은 `W_LABEL_COUNT` 1개씩), demo-shop 오류 0 경고 0.
- 독립 코드 리뷰 1회(opus): HIGH 1(iframe/shadow element_key 충돌) 고침, MEDIUM 7 중 6 고침, M7(시간 예산과 결정성)은 안 고침(decisions-log 13).
