# 빌더 v0 → v0.1 (클릭 BFS → axis-graph/1 지도)

> v0.2(2026-11-06): href 먼저, 후보 점수, 예산 분리, robots RFC 9309, 관문/경계(스키마 rev4), 쿠키 배너 → `docs/builder-v02.md`.

**v0.1 (2026-11-06)**: 보정 backlog(settle, prefetch, 호버 메뉴, POST 이동, 무한 스크롤, iframe, shadow)와 스키마 rev3. 바뀐 것과 측정은 `docs/builder-v01.md`, 숫자 표는 아래 §11. 이 문서의 §1-§10은 v0 설명이고, v0.1에서 달라진 곳에는 *(v0.1)* 표시를 했다.

작성 2026-10-29. 코드: `axis/build/`, 테스트: `tests/test_builder.py`, 픽스처: `tests/fixtures/mini_admin.py`.
스키마는 손대지 않았다(`schema/models.py` 모델·ID 공식·writer·validator·compare_versions를 그대로 import). 스키마와 안 맞는 부분은 아래 "스키마 구멍"에 모았다.

## 1. 하는 일

시작 URL 하나에서 Playwright(Chromium)로 사이트를 클릭 BFS로 돌면서 화면 상태(State)와 행동(Action)을 모아,
`<maps_root>/<site>/<version_id>/{manifest.json, states.jsonl, actions.jsonl}`(불변)와 `build_metrics.json`을 쓴다.
쓰고 나서 `models.load_version` + `models.validate`로 바로 검증하고 결과를 지표에 넣는다.

- 관측은 `observer/observer.js` 하나(page.evaluate). CDP, `page.accessibility`, `get_by_role` 안 씀.
  - 예외 하나: 폼 method/action, 제출 버튼 여부, `target` 속성은 관측기가 안 내서 `__axisObsNodes`(관측기 debug 출력)에서 DOM 속성만 따로 읽는다(`browser.EXTRAS_JS`).
- locator 해석 = `axisObserve.resolve`(위젯과 같은 코드). 슬롯 locator는 resolve와 같은 후보(role + within + frame) 중 슬롯 css에 맞는 k번째(`browser.SLOT_JS`).
- LLM 호출 0.

## 2. 실행

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY -m axis.build --url http://127.0.0.1:8000/ --site mini-admin --out /tmp/maps --depth 2 --explore-search
$PY schema/models.py /tmp/maps/mini-admin/<version_id>            # 다시 검증 (오류 0이어야 함)
$PY -m axis.build.replay /tmp/maps/mini-admin/<version_id> --site-url http://127.0.0.1:8000 --sample 30
$PY -m tests.test_builder                                          # 로컬 픽스처 전체 (약 5분)
```

라이브러리: `from axis.build import build_graph; res = build_graph(url, site, out, depth=2, ...)` → `res.version_dir`, `res.metrics`, `res.report`(validator Report).

### CLI 옵션

| 옵션 | 기본 | 뜻 |
|---|---|---|
| `--url` / `--site` / `--out` | 필수 | 시작 URL(entry 상태) / 사이트 id / maps 루트 |
| `--depth` | 2 | BFS 깊이. 이 깊이의 상태는 관측·기록만 하고 안 누른다(새 요소는 `not_executed_budget`) |
| `--max-states` / `--max-clicks` / `--max-wall-s` | 150 / 400 / 1800 | 상한. 하나라도 걸리면 `build_status=partial` |
| `--max-page-loads` | 1000 | 문서 요청이 이 값을 넘을 수 있으면 클릭을 멈춤(클릭 하나의 최악 비용만큼 미리 멈춤). *(v0.1)* 센 값 = 실제로 나간 문서 GET(goto + 클릭 이동 + iframe + 새 탭 + 리다이렉트 hop). v0는 goto + 클릭 수 |
| `--loads` | 3 | URL로 열 수 있는 상태를 새로 로드하는 횟수(안정성 측정) |
| `--stability-threshold` | 0.8 | `seen/loads`가 이 값 이상이면 구체 행동 |
| `--delay-ms` | 300 | 이동/클릭 전 대기(예의) |
| `--quiet-ms` / `--max-wait-ms` | 500 / 8000 | wait-for-stability: DOM 변이 없음 + 진행 중 요청 없음이 quiet-ms 동안, 상한 max-wait-ms. *(v0.1)* 도는 영역(캐러셀/시계)과 롱폴링/폴링은 빼고 잼(`axis/build/settle.py`) |
| `--page-budget-s` *(v0.1)* | 120 | 상태 하나를 펼치는 시간 상한. 넘으면 남은 후보는 `not_executed_budget`, cap `page_budget` |
| `--no-hover` / `--max-hovers` *(v0.1)* | 켬 / 8 | 호버 메뉴 탐색과 상태당 호버 시도 수 |
| `--scroll` *(v0.1)* | 3 | 무한 스크롤: URL로 열리는 새 상태에서 끝까지 스크롤하는 최대 횟수(0 = 끔) |
| `--no-frames` *(v0.1)* | 켬 | 같은 출처 iframe 안 링크/버튼 클릭 끄기 |
| `--headless` / `--headed` | headless | |
| `--block-regex` | (없음) | 위험 이름 regex 추가(여러 번 가능) |
| `--skip-regex` | (없음) | 누르지만 않을 이름 regex(예: 쿠키 동의). 위험 판정이 아니라 risk unknown + `not_executed_budget` + note `not clicked: --skip-regex`(wave 3a, 리뷰 2 B5). `--block-regex`로 쿠키 버튼을 막으면 irreversible=yes로 찍혀 '되돌릴 수 없음'에 오탐이 생긴다 |
| `--seed` | 0 | manifest에 기록. 탐색 자체는 DOM 순서라 결정적(난수 안 씀). replay 표본 seed는 따로 |
| `--respect-robots` / `--ignore-robots` | localhost 아니면 켜짐 | robots.txt (Python urllib로 한 번 읽음) |
| `--explore-search` | 끔 | GET 검색 폼에 `test`를 넣고 제출해 봄 |
| `--block-media` | 끔 | 이미지/미디어/폰트 요청 차단(기본은 허용) |
| `--account-role` | `anon` | manifest.account_role |
| `--activate` | 끔 | 검증 오류 0이면 `<site>/ACTIVE`에 version_id 기록 |

모든 옵션은 `manifest.builder.config`에 들어간다(`stability_threshold`, `loads_per_page`, `volatile_region_ratio`, `slot_fixtures={"query":"test"}`, `risk_patterns` 포함).

## 3. 알고리즘 요약

1. **브라우저**: viewport 1280×900, `ko-KR`(axis.crawl.capture와 같음), 다운로드 거부, **service worker 차단**(SW가 처리한 요청은 route를 안 거치므로), **웹소켓은 서버에 연결 안 함**(`route_web_socket`). 새 탭은 열리면 URL만 기록하고 닫는다. JS 다이얼로그는 dismiss하고 기록. **non-GET 요청은 라우트에서 전부 abort**하고, 시작 페이지 뒤로는 **다른 출처로 가는 최상위 문서 이동도 abort**한다. 클릭 탓으로 보는 non-GET은 같은 출처이고 `ping`(sendBeacon)이 아닌 것만(분석 beacon이 모든 클릭을 위험으로 만들지 않게). 시작 URL이 다른 출처로 리다이렉트되면(http→https, www) 최종 출처를 기준으로 삼는다.
2. **스냅샷**: wait-for-stability(DOM MutationObserver 무변이 + 진행 중 요청 0이 500 ms, 상한 8 s, 둘을 동시에 기다림) → 관측기. 상태 키 = (url_template, ui_key). url_template은 `axis.crawl.urls.url_templates` 규칙(값 칸 *, 숫자/해시 칸은 바로 *, 같은 자리 형제 3개 이상이면 *)을 경로에 쓰고 쿼리는 `?k=*`로. 템플릿은 지금까지 본 URL(방문 + 링크 href) 전체로 계산하고, 끝에서 한 번 더 계산해 같은 키가 된 상태를 합친다. variant는 항상 `""`, 같은 키에 골격이 `different`인 관측이 오면 `W_VARIANT_CONFLICT` 경고만.
3. **상태 등록**: 새 상태면 URL로 다시 열어 본다(`url_reachable`). 열리면 `--loads`회 로드로 안정성을 재고(`observer/stability.py stability_py` = observer.js 규칙), 안 열리면(모달/메뉴/탭) 한 번 관측 + 부모의 volatile 영역/슬롯 role을 물려받는다(stability `{loads:1, seen:1}`).
4. **후보**: 보이고(`vis.visible`, 안 가려짐) AX에 포함된 link/button/tab/menuitem/treeitem/clickable, iframe 밖, disabled 아님, 폼 제출 버튼 아님.
   - 안정성 `collapse` → 영역마다 collection_item 슬롯 행동 하나, `drop` → 버림. volatile 영역에서 슬롯 멤버와 href 템플릿이 같은 "우연히 안정"한 요소도 슬롯으로 접는다(아래 6).
   - 같은 구조 형제 3개 이상(같은 ctx+role+마스킹 이름, 또는 같은 ctx+role+같은 `*` 포함 href 템플릿) → 최대 2개만 눌러 보고 collection_item 행동 하나(`dst_consistency` 기록).
5. **부모-자식 차이(Adaptive BFS)**: 요소 정체성 = frame + key_src + 상태 플래그(expanded/selected/pressed/checked) + href 템플릿. 한 번 누른 정체성은 다른 상태에서 다시 안 누르고 결과를 복사한 추론 행동(`observed_n=0`)으로 둔다(스키마의 공통 메뉴 링크 규칙). 결과 종류별 복사:
   - 이동(nav) → 같은 dst. 아무 변화 없음(noop, href 없음/같은 페이지 앵커) → 그 상태로 self-loop.
   - in-place(모달/메뉴/탭 열기)는 상태마다 dst가 다르니 복사하지 않고 `dst=null, not_executed_budget`(메뉴 × 상태 폭발 방지).
   - 상태 플래그가 바뀐 같은 요소(펼친 메뉴의 토글, 선택 안 된 탭)는 다른 정체성 → 눌러서 되돌리는 엣지를 얻는다. in-place 쌍은 `reverse_action_id`로 잇는다.
6. **클릭 결과 분류**: non-GET 발생 → dst null `not_executed_risky` + 위험 yes(network 근거), 같은 role+이름은 그 뒤로 안 누름 / confirm·prompt·beforeunload 다이얼로그 → dismiss, dst null `not_executed_risky` + 위험 yes(confirm_dialog 근거) / 새 탭 → dst null `off_site`(탭은 닫음) / 다른 출처로 이동 → `off_site` / HTTP ≥ 400 → `error` / 같은 키 → self-loop(이동이었으면 이동 결과로 기록) / 같은 URL에서 ui만 바뀜 → in-place 새 상태 / 그 밖 → 새 상태 또는 이미 있는 상태(엣지는 **항상** 저장, 멀티그래프). 클릭 예외 → `timeout`/`error`, 요소를 못 찾음 → `nondeterministic`.
7. **상태 복귀**: 다음 후보를 누르기 전에 그 상태로 돌아간다. URL로 열 수 있으면 goto, 아니면 가장 가까운 URL 상태에서 기록된 클릭을 관측기 resolve로 재생. 도착은 키로 확인, 다르면 경고하고 건너뜀.
8. **폼**: 입력칸 → type(textbox/searchbox/spinbutton) / select(combobox·listbox는 options, checkbox/switch는 `["checked","unchecked"]`, radio는 자기 이름) 제자리 행동, `param_slot`(placeholder/options만, 값 없음). 제출 → `submit`, `requires` = 그 폼 칸들 순서대로. non-GET 폼 제출은 실행 안 함(`not_executed_risky`, risk unknown + `form method=POST` 근거, 이름이 위험 패턴이면 yes). GET 폼은 `--explore-search`일 때 검색 폼만 `test`로 실행, 나머지 GET 폼은 `not_executed_budget`.
9. **쓰기**: 템플릿 재계산 → 상태 합치기 → ID는 전부 models 공식 → 같은 action_id면 실제 실행한 쪽을 남김 → in-place 쌍 reverse → `write_jsonl/write_json`(content_hash, counts) → 검증.

## 4. 안전 규칙 (테스트로 확인: `tests/test_builder.py` b)

- **누르기 직전 다시 검사**: locator를 관측기로 해석한 뒤 실제로 고른 요소의 role/name/href로 위험 패턴, 출처, robots를 다시 본다(슬롯은 이름 없이 고르므로). 상태 복귀용 클릭 재생과 replay도 같은 검사를 한다. 슬롯 css에 맞는 후보가 없으면 같은 role 전체로 넓히지 않고 실패로 둔다.
- 이름(또는 href 경로+쿼리)이 위험 패턴이면 **누르지 않는다**: `dst=null, not_executed_risky, observed_n=0, risk.irreversible=yes`, 근거 `label_regex`. 패턴(`axis/build/risk.py`)은 둘로 나뉜다(2026-10-29 실사이트 보정 뒤):
  - 강한 패턴(이름 어디에 있든): 삭제 제거 탈퇴 취소확정 주문취소 예약취소 주문하기 구매 로그아웃 송금 이체 해지 환불 전송 보내기 초기화 비우기 구독취소 구독하기/구독신청 화면 공유 원격 지원/제어 / delete remove cancel order|subscription|booking|account|reservation confirm purchase buy place order checkout sign out log out logout unsubscribe subscribe deactivate destroy erase send transfer close account reset empty cart|trash share screen screen sharing. `--block-regex`로 더한 패턴도 강한 패턴.
  - 약한 패턴(이름 20자 이하일 때만): 결제(`결제원` 제외) 제출 pay payment submit. `확인`은 8자 이하일 때만. 보정에서 v0 패턴에 걸린 고유 이름 30개 중 오탐 21개가 전부 이 단어들이 긴 안내 링크/홍보 문장/FAQ 질문 속에 있는 경우였다(`midterm/research/calibration/risk_review.md`).
  - href(경로+쿼리)에 logout/signout/delete/remove/destroy/unsubscribe/cancel/clear/reset이 있어도 안 누름.
  - `manifest.builder.config.risk_patterns`에 `{strong, weak:{max_name_len, patterns}, ok:{...}, href}`로 기록.
- 일부러 넓게 잡았다(오탐 = 안 누름 = 안전, 대신 unknown_dst가 는다). 짧은 "확인/confirm" 버튼은 흔한 OK 버튼까지 막는다.
- **non-GET 요청은 브라우저에서 전부 abort**. 이름이 무해한데 눌러 보니 POST가 나간 버튼(픽스처의 `Archive`)은 요청이 서버에 안 닿고, 행동은 위험 yes(network 근거), dst null. 같은 role+이름 요소는 그 뒤로 안 누른다(묶음이면 첫 표본에서 멈춤).
- JS 확인 창(confirm/prompt/beforeunload)은 dismiss → 효과 실행 안 됨, 위험 yes(confirm_dialog 근거). alert는 근거만 남김. 픽스처 `Clear notes`(confirm 뒤 POST)로 확인.
- non-GET 폼은 제출 안 함. 입력은 `--explore-search`의 GET 검색 폼에만, 값은 `test`.
- 같은 출처만 따라감(외부 링크는 행동만 기록 `off_site`, 다른 출처 링크는 묶음/슬롯에 안 넣음), robots.txt(localhost 아니면 기본 켬), 요청 사이 `--delay-ms`, 상태/클릭/시간 상한.
- 확인: mini_admin 서버 hit 로그에서 POST, `/api/*`, `/logout` 요청 0건(빌드 여러 번 + replay 뒤).
- 남는 위험: GET 링크인데 서버가 상태를 바꾸는 사이트(`/delete?id=3` 같은 GET 엔드포인트)는 이름/href 패턴에 안 걸리면 누른다. non-GET 차단으로는 못 막는다.

## 5. 안정성(volatile) 수치에 대해

- 기본 `--loads 3 --stability-threshold 0.8`: 3번 중 3번 나와야 구체 행동(2/3=0.67 < 0.8). 스키마 기본은 5회인데, 클릭마다 복귀 로드가 붙어 빌드 시간이 로드 수에 거의 비례해서 v0는 3으로 뒀다.
- **N=5/0.8이든 N=3이든 무작위 요소가 우연히 매번 나오면 구체 행동이 된다**(observer report R4, `test_volatile.py`). 실제로 mini_admin 피드(30개 중 5개 무작위, 이름의 숫자는 마스킹)에서 `Order # - Bracket` 링크가 3/3으로 남았다. 그래서 빌더 보조 규칙 두 개를 넣었다: (1) volatile 영역에서 슬롯 멤버와 href 템플릿이 같은 요소는 슬롯으로 접음 (2) volatile 영역에서 같은 role+이름이 반복(nth ≥ 1)되는 묶음은 구체 행동으로 안 둠(스키마 §2.2 "알려진 구멍").
- 이 숫자들은 `manifest.builder.config`에 남으니, 실사이트에서 재빌드 안정성(`compare_versions`)을 보면서 정하면 된다.

## 6. 지표

빌드 끝에 출력하고 `<version>/build_metrics.json`에 저장: 상태 수, 종류별 행동 수, unknown_dst_rate(전체/전이, 사유별), entry에서 도달 가능한 상태 수, 클릭 수, 페이지 로드 수, wall time, 위험해서 안 누른 행동 수, volatile 영역, 상한 걸림, 경고 목록, 검증 결과(validator errors/warnings/metrics), 열린 탭 수(1이어야 함).
`build_metrics.json`은 content_hash 밖의 추가 파일이고 빌드 때 한 번만 쓴다(스키마 §5는 이 파일을 언급하지 않음 → 아래 구멍 7).

replay(`python -m axis.build.replay`): dst가 알려지고 위험 yes가 아닌 행동을 (kind, 실행/추론, 슬롯/구체) 층으로 돌아가며 N개 → 행동마다 entry를 새로 열고 `models.plan`으로 출발 상태까지(requires 펼침) 간 뒤 실행, 도착이 dst와 같은지(url_template + ui_key + 시그니처 `different` 아님, volatile 제외). `validation/<run_id>-edge.json`(edge_replay), `<run_id>-revisit.json`(state_revisit: 도착 확인한 상태 중 매번 맞은 비율), `<run_id>.details.jsonl`(행동별 사유. `*.json` glob에 안 걸리게 jsonl).

## 7. 스키마 구멍 (스키마는 안 고치고 우회함, 이율원 확인 필요)

*(v0.1)* 스키마 rev3(`schema/CHANGELOG.md`)로 1(사유: `click_failed`, `new_tab`, `robots`), 2(`Action.note`), 3(`inferred_inplace`), 4(checkbox/radio 표현 명시 + `ParamSlot.group`), 5(슬롯 css = 묶음 css 명시), 9(`Locator.shadow_path`, iframe 클릭), 10(내용 서명 variant + 컬렉션 규칙)이 해결됐다. 6, 7, 8, 11은 그대로다.

1. **`dst_unknown_reason`에 `click_failed`/`robots`/`new_tab`이 없다**: 클릭 예외는 `timeout`/`error`, 요소를 다시 못 찾음은 `nondeterministic`, robots 금지는 `not_executed_budget`, 같은 출처 `target=_blank`도 요청대로 `off_site`.
2. **Action에 메모 칸이 없다**: "아무 변화 없음(self-loop)", "새 탭 열림" 같은 관측 메모는 `risk.evidence`(source=`observed`/`network`)의 detail에 넣었다.
3. **in-place 결과의 공통 메뉴 복제 규칙**: 스키마는 "다른 상태에서 본 공통 메뉴 링크는 같은 dst로 복제"인데, 메뉴/모달/탭 토글은 dst가 상태마다 달라서(상태 A+메뉴 ≠ 상태 B+메뉴) 복제하면 틀린 엣지가 된다. v0는 `dst=null, not_executed_budget`로 둔다. 전용 사유(예 `inferred_inplace`)나 전역 행동 테이블(L)이 필요.
4. **checkbox/radio 종류가 없다**: `select` + `param_slot(source=option, options=["checked","unchecked"] / [radio 이름])`로 썼다. radio 묶음은 버튼마다 행동 하나.
5. **슬롯 locator 바인딩**: 스키마는 "param_slot 바인딩으로 고름"까지만 정의. 빌더/replay는 같은 후보 중 `locator.css`(묶음 멤버 css에서 달라지는 `:nth-of-type`만 지운 공통 css)에 맞는 k번째를 쓴다. 즉 슬롯 locator의 css는 "폴백 css"가 아니라 "묶음 css"다. `row_pattern`은 비워 둠.
6. **ValidationRun이 파일당 kind 하나, 상세 칸 없음**: edge/revisit 두 파일 + `.details.jsonl`. 
7. **버전 디렉터리의 추가 파일**: §5는 manifest/states/actions 불변, labels/emb/validation 추가만이라고만 함. `build_metrics.json`은 빌드 때 한 번 쓰는 추가 파일로 뒀다(로더는 무시).
8. **account_role**: 요청대로 `anon`. 스키마 주석 예시는 `anonymous`.
9. **Locator에 shadow_path 없음**(observer report §10-3): open shadow 안 요소는 css가 shadow root 기준이라 resolve는 되지만 css 폴백은 안 맞을 수 있다. iframe 안 요소는 v0에서 아예 안 누름.
10. **variant 규칙 미구현**: 같은 url_template에 다른 화면이 합쳐질 수 있다(shop의 `/pages/*`: about/terms/contact, `/account/*`: login/register). 경고(`W_VARIANT_CONFLICT`)는 골격 Jaccard가 0.6 미만일 때만 나서 이 경우는 조용히 합쳐졌다.
11. **페이지네이션**: 쿼리 키 집합이 템플릿이라 `/search?q=*`와 `/search?page=*&q=*`가 다른 상태다.

## 8. 알려진 한계

*(v0.1)* 아래 중 "무한 스크롤/지연 로드", "캐러셀은 늘 8 s 상한", "iframe 안 요소는 안 누름", "롱폴링 XHR은 상한까지", "호버 메뉴"는 v0.1에서 다뤘다(`docs/builder-v01.md` §2, 남은 한계는 그 문서 §5).

코드 리뷰(독립 리뷰어 1회)에서 나온 안전/정확성 지적은 반영했다: service worker, 웹소켓, 누르기 직전 재검사, 다른 출처 묶음, href 쿼리, 분석 beacon 귀속, 템플릿이 탐색 중 바뀌는 문제(키를 지금 템플릿으로 비교), 시작 리다이렉트, 후보별 예외 처리, 추론된 in-place 검색 제출, href 없는 버튼 복사, robots 401/403 = 전부 금지. 해시 라우트 SPA는 이동 판정만 `page_key`로 고쳤고 템플릿은 여전히 fragment를 무시한다.


- **SPA div soup**: 역할 없는 클릭 요소는 관측기가 focusable+이름 있는 것만 `clickable`로 잡는다. `cursor:pointer`만 있는 div는 후보가 아님(관측기 `counts.pointer_only`만 셈). 해시 라우트(`#/...`)는 `normalize()`가 fragment를 버려서 같은 URL로 보인다.
- **무한 스크롤/지연 로드**: 스크롤 안 함. 첫 화면 DOM만 본다. wait-for-stability가 동적 사이트에서 충분한지 안 쟀다(캐러셀은 늘 8 s 상한에 걸릴 것).
- **로그인**: 익명만. storage_state 주입 없음. 로그아웃 링크는 위험 패턴이라 안 누름.
- **iframe / 교차 출처 / closed shadow root**: iframe 안 요소는 안 누름. 교차 출처 iframe과 closed shadow는 관측기 사각지대(blind_spots)라 행동이 안 생김.
- **비동기 로딩 측정**: 응답 대기는 "진행 중 요청 0 + DOM 무변이 500 ms" 근사. 롱폴링/웹소켓 페이지는 상한까지 기다림.
- **in-place 상태 안정성**: URL로 못 여는 상태는 1회 관측이라 그 상태에서만 보이는 무작위 요소는 못 거른다.
- **변하는 dst**: href가 있는 요소는 같은 정체성(key_src + href 템플릿)이면 첫 관측 결과를 복사한다. href 없는 이동 버튼(JS "다음")은 상태마다 갈 곳이 다를 수 있어 복사하지 않고 `not_executed_budget`으로 둔다.
- **오래 열린 연결**: eventsource/websocket 요청은 대기 계산에서 빼지만, 롱폴링 XHR은 상한(8 s)까지 기다린다.
- **Playwright 예외**: 후보 하나가 예외를 내면 그 후보 행동만 빠지고(`W_CANDIDATE_ERROR`) 빌드는 계속된다.
- 폼 검증 메시지, 다단계 마법사, 드래그, 호버 메뉴, 키보드 전용 위젯은 안 다룸.

## 9. 실사이트에서 돌리는 법

```
$PY -m axis.build --url https://<target>/ --site <id> --out maps --depth 1 --max-states 20 --delay-ms 1000 --respect-robots
```
처음엔 `--depth 1`, 작은 상한(`--max-page-loads`), `--delay-ms 1000`으로.

**실측: sauce-demo.myshopify.com 스모크 (2026-10-29, 익명, 폼 없음, robots.txt 읽음, depth 1, max-states 20, delay 1000 ms, loads 2)**
- 첫 시도는 시작 페이지에서 중단됐다: 관측기 integrity `ok=false`, `unprotected_polluted=["Function.prototype.toString (replaced)"]`(Shopify 스크립트가 바꿈). 같은 페이지 로드에서 같은 출처 POST(`/.well-known/shopify/monorail/unstable/produce_batch` 2번, `/api/collect`)가 클릭 없이 나갔다(전부 abort).
- 고친 것: clean_realm이면 관측기는 페이지의 toString을 안 쓰므로 그 한 항목만 빌더에서 허용(`snapshot.HARMLESS_WHEN_CLEAN`, 관측기 분류는 관측기 담당이 정할 일). 로드만으로 나가는 non-GET (method, path)는 "배경 요청"으로 기억하고 클릭 탓으로 안 본다(차단은 그대로).
- 다시 실행: `--max-page-loads 36` → `build_status=partial`(page-load 상한), wall 201 s, goto 19 + 클릭 16(두 시도 + 진단 1회 합쳐 문서 로드 37). 상태 8(`/`, `/search`, `/pages/about-us`, `/account/login`, `/account/register`, `/collections/all`, `/blogs/news`, `/collections/frontpage/products/*`), 행동 249(click 223, type 14, submit 11, select 1), 검증 오류 0 / 경고 0, entry에서 8/8 도달. unknown_dst_rate 0.486(off_site 64, not_executed_budget 38, not_executed_risky 19 = `Check Out` 이름 패턴 8 + POST 폼 제출 11: SUBMIT 8, Sign In, Create, Add to Cart). 클릭 탓 non-GET 0, 새 탭 1개 닫음, 끝에 열린 탭 1. 끝나면 `build_metrics.json`의 `warnings`, `unknown_dst_by_reason`, `page_loads`를 보고, `schema/models.py <version_dir>`로 다시 검증, replay로 정확도를 본다. 같은 설정으로 두 번 빌드해 `compare_versions`로 재빌드 안정성을 보면 loads/threshold를 정할 수 있다.

## 10. 이율원이 정할 것

1. 안정성 숫자: `--loads`(3 vs 5)와 `--stability-threshold`(0.8). 빌드 시간은 로드 수에 거의 비례한다. 보조 규칙 두 개(피드 모양 접기, 반복 이름)를 스키마 규칙으로 올릴지.
2. 깊이와 상한: 사이트별 `--depth`(WebNavigator는 2-3), `--max-states/--max-clicks`.
3. 위험 패턴 목록: 지금은 넓음(확인/confirm/send/reset/remove 포함). 대상 사이트 버튼 이름을 보고 줄이거나 늘릴 것. non-GET 전면 차단은 유지 권장.
4. in-place 토글 복제 규칙(구멍 3), 같은 출처 새 탭의 사유(구멍 1), checkbox 표현(구멍 4), 슬롯 css 의미(구멍 5)를 스키마에 넣을지.
5. 대상 사이트: 팀 테스트 대상(sauce-demo)으로 갈지, docker로 띄운 WebArena류 사이트로 갈지. 로그인 상태 지도(account_role별 버전)가 필요한지.

## 11. v0.1 before/after (2026-11-06) [측정]

상세는 `docs/builder-v01.md` §3-4. before = main(edf03df), after = feat/builder-v01. 로컬 픽스처 각 2회 빌드(`tools/measure_builder.py`), page_loads는 before = goto 수, after = 실제 문서 요청 수.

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

실사이트(빌드당 문서 요청 상한 20, depth 1, delay 1 s, robots 켬, `tools/public_remeasure.py`):

| 사이트 | 빌드 | 상태 | 행동 | unk(off_site 제외) | 도달 | wall s | 문서 요청 | 클릭 | 재빌드 Jaccard (state/action) |
|---|---|---|---|---|---|---|---|---|---|
| gov.uk | before | 5 | 171 | 0.881 | 5 | 32.0 | 16 (빌더는 13으로 셈) | 5 | - |
| gov.uk | after ×2 | 6 / 6 | 207 / 207 | 0.876 | 6 | 41.1 / 38.1 | 19 (빌더 19) | 6 | 1.0 / 1.0 |
| konkuk | before | 2 | 131 | 0.822 | 2 | 157.3 | 17 (빌더는 8로 셈) | 7 | - |
| konkuk | after ×2 | 6 / 6 | 376 / 376 | 0.883 | 6 | 171.4 / 172.7 | 17 (빌더 17) | 0 | 1.0 / 1.0 |

konkuk after는 대기 18번 전부 8 s 상한, 호버 상태 5개가 상태 시간 예산을 써서 클릭 0이었다(리뷰·media 수정 전 코드). 원인과 고친 것은 builder-v01.md §4, 라이브 재확인은 안 함.
