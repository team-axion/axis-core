# axis-graph 스키마 변경 기록

`axis-graph/1`을 쓰는 코드가 아직 없어서 `schema_version`은 올리지 않는다. 코드가 이 스키마를 쓰기 시작한 뒤의 변경부터 버전을 올린다(schema.md §5-7).

## 2026-11-06 rev4

빌더 v0.2(`docs/builder-v02.md`)의 관문/경계 판정. `schema_version`은 `axis-graph/1` 그대로, manifest `schema_rev: 4`. **추가만**: 새 필드는 기본값이 있고 기본값이면 content_hash에서 빠져서(`_hash_state`, `_hash_action`) 옛 지도(rev2/rev3)의 해시·검증 결과가 그대로다(`test_rev3_old_map_backward_compatible`, `test_rev4_fields_and_backward_hash`).

### 모델 (`models.py`)
- `Gate = Literal["auth", "apply", "pay"]`, `Risk.gate: Gate?`, `State.gate: Gate?`(ID 밖).
- `DstUnknownReason`에 `auth_boundary`(다른 출처 로그인/SSO, 따라가지 않음).
- `Evidence.source`에 `dst_form`(도착 화면 DOM 사실), `host_list`(IdP/PG 호스트·인증 경로).
- 검증기: 경고 `W_GATE_NO_EVIDENCE`, 지표 `gate`, `gate_states`. `unknown_dst_rate_excl_offsite`는 `auth_boundary`도 뺀다(옛 지도 값 그대로).

### 변환 (`migrate_rev4.py`, 새 파일)
- `off_site` + 옛 근거의 대상이 로그인/SSO → `auth_boundary` + gate auth. ID 불변. `builder.config.gates=false`(State.gate는 못 채움).
- `migrate_rev3.py`는 이제 `TO_REV = 3`을 쓴다(전에는 `models.SCHEMA_REV`를 써서 rev4가 되면 rev3 변환이 rev4라고 적었을 것).
- dry-run: datago 3개 바뀜, govuk/konkuk/sauce 0개. 지도 디렉터리는 안 씀(다른 브랜치가 maps/를 다시 빌드 중).

### 소비자
- `axis/serve/steps.py`: 단계에 `gate`, `notice`(관문 인라인 안내 문구), `dst_checked`. 관문은 모달 대신 인라인(+ 지금 위젯이 보여 주는 `hint` 칸에 붙임), rev4 + `config.gates` 지도에서 도착 화면을 봤는데 관문이 아니면 마지막 단계 이름 규칙(`COMMIT_LOOKING`) 모달을 안 띄움. 비가역/결과 모름 제출/위험 이름으로 안 누른 행동의 모달은 그대로.

### 테스트 (`test_schema.py`)
- 기존 그대로 + 새 2개: rev4 필드 왕복/해시/경고/지표, datago 변환.

## 2026-11-06 labeler-v1 (추가만, rev3/rev4 공통 — rev4 병합 뒤에도 그대로)

무거운 라벨러(`axis/label/heavy.py`, `docs/labeler-v1.md`)용. 새 필드/파일은 전부 선택이고 기본값이 있어서 옛 지도는 그대로 로드·검증된다.
`content_hash`(states+actions)에 안 들어가므로 해시도 그대로다. **변환(migration)**: 옛 지도는 고칠 것이 없다(라벨 view = None, facts 없음).
화면 사실은 `python -m axis.label.facts <버전 디렉터리>`로 뒤에 채우는(백필) 것이 변환이다(`labels/`처럼 새 파일 추가만).

- `Label.kind`에 `negative`: "이 화면이 다루지 않는 요청"(거절 신호 전용). 서버 검색 문서에는 절대 안 넣는다(`store.build_docs`가 건너뜀).
- `Label.view: summary / request / action / en`(선택): 다필드 검색의 칸 이름. `label_id` 공식에는 안 넣음(같은 문장이면 같은 ID).
- `FactsMeta` + `PageFacts`(`facts/<facts_set>.meta.json + .jsonl`): 제목들(h1-h3), 경로(breadcrumb), 본문 발췌(800자 이하, 숫자/날짜/이메일/전화 지움), 폼 칸 이름. `GraphVersion.facts_sets/facts`.
- 검증기: `E_DANGLING_FACTS_STATE`. `W_LABEL_COUNT`는 `view=request`(합성 요청문)를 세지 않는다.

## 2026-11-06 rev3

빌더 v0 실측(`docs/builder.md` §7 "스키마 구멍")에서 나온 것. `schema_version`은 `axis-graph/1` 그대로, manifest에 `schema_rev: 3`. 새 필드는 전부 기본값이 있고 옛 enum 값은 그대로 유효해서 rev2 지도는 그대로 로드·검증된다(`schema/maps/demo-shop/v0`, `maps/mini-admin/*`, `maps/govuk-demo/*` 모두 오류/경고 그대로 확인).

> **ID 주의**: state_id 공식은 안 바뀌었다. 하지만 **rev2 빌드가 합쳐 버리던 화면(같은 url_template+ui_key인데 폼 칸이 다른 화면)은 rev3 빌드에서 자기 state_id를 갖는다**(variant = 내용 서명). 충돌하는 템플릿에서만이고 나머지 state_id는 rev2와 같다. 옛 지도는 변환으로 다시 가르지 않으니(관측이 저장돼 있지 않음) 옛 지도의 ID는 그대로다. 같은 사이트를 rev2 빌더와 rev3 빌더로 각각 만든 두 버전을 `compare_versions`로 비교하면 그 템플릿의 State가 "삭제 1, 추가 N"으로 보인다.

> **ID 주의 2 (element_key, 리뷰 반영)**: `element_key_of`는 iframe/open shadow 안 요소(`frame_path` 또는 `shadow_path`가 비지 않음)에 한해 키 앞에 `frame:<경로>|` / `shadow:<경로>|`를 붙인다. 안 붙이면 최상위의 같은 이름 요소와 element_key·action_id가 같아져 writer가 행동 하나를 조용히 버렸다(독립 리뷰 H1, `models.element_key_of` 실행으로 확인). 최상위 요소는 공식이 그대로라 기존 지도(demo-shop, mini-admin, govuk-demo의 옛/rev3 버전)의 ID와 검증 결과는 그대로다(빌더 v0는 iframe 안을 안 눌렀다). 다만 **빌더 v0가 shadow root 안 요소를 눌러 만든 지도가 있다면** 그 행동의 키는 rev3 빌드와 다르다(옛 지도에는 shadow_path가 없어서 옛 공식으로 맞게 검증됨).

### 모델 (`models.py`)
- `SCHEMA_REV = 3`, `GraphVersionManifest.schema_rev: int?`(None = rev ≤ 2), `BuilderInfo.method`에 `migrate`.
- `DstUnknownReason`에 `inferred_inplace`, `click_failed`, `new_tab`, `post_navigation`, `robots` 추가(정의는 schema.md §2.2 사유 표).
- `ActionKind`에 `hover`(aria-expanded 없는 hover 메뉴를 펼치는 제자리 행동, locator + element_key 필수).
- `Action.note: str?`(≤300자). 빌더 관측 메모. ID 밖, 위험 근거 아님.
- `Locator.shadow_path: list[str]`(open shadow root 호스트 css, 바깥 → 안). element_key 공식에는 안 넣음.
- `ParamSlot.group: str?`(radio 묶음 키).
- `HOVER_PREFIX = "hover:"`(모듈 상수, `UIState.HOVER_PREFIX`로도), `UIState.key_without_hover()`. `key()`는 그대로(hover 상태는 자기 state_id).
- `where_am_i`: 상태의 `key()` 또는 `key_without_hover()`가 관측 키와 같으면 후보(런타임 관측기는 hover 항목을 안 냄). 순위는 그대로 signature.
- variant용 `CONTENT_SIG_ROLES`, `CHROME_REGIONS`, `content_signature(fields)`(6hex, 순서·중복·숫자 무관).
- `content_hash`: rev3 필드(`note`, `locator.shadow_path`, `param_slot.group`)가 기본값이면 해시에서 뺀다. 안 빼면 모델에 필드가 생긴 것만으로 옛 지도가 전부 `E_CONTENT_HASH`가 된다.
- 검증기: 경고 `W_CHECKBOX_SHAPE`, `W_RADIO_SHAPE`, `W_SLOT_NO_CSS`(schema_rev ≥ 3만), `W_HOVER_NOT_INPLACE`. 지표 `unknown_dst_rate_excl_offsite`, `coverage_loss {post_navigation, robots}`. `unknown_dst_rate_transition`에 hover 포함. 기존 지표 키는 그대로.

### 문서 (`schema.md`)
- 머리 rev3 줄, §0 요약, §2.1 `ui.expanded`의 `hover:` 항목과 variant 줄, §2.2 kind hover / 사유 표(전체, 한 줄 정의) / `note`, §2.3 `shadow_path`와 **슬롯 locator css = 묶음 css**(폴백 아님) + 해석 순서 ③, §2.4 `group`과 checkbox/radio/select 표현, §2.7 `schema_rev` / `migrate` / content_hash 규칙.
- §3 variant 규칙을 골격 군집 → **내용 서명(폼 칸)**으로 바꿈. 근거, 컬렉션 규칙, ID 주의.
- §4 새 경고·지표, §5-8 rev3 변환 규칙, §6 where_am_i의 hover, §12 열린 문제(variant는 빌더가 구현, hover 런타임 일치).

### 변환 (`migrate_rev3.py`, 새 파일)
- `python schema/migrate_rev3.py <version_dir> [--activate] [--dry-run]` → `<old_id>-rev3/`. 빌드 데이터에서 확실한 것만 바꿈: 같은 출처 새 탭 근거 → `new_tab`, 클릭 예외 → `click_failed`, robots 근거 → `robots`, 다른 상태에서 실행해 보니 제자리였던 요소 → `inferred_inplace`, self-loop 근거 → note. ID 불변, labels/emb 복사, validation/·build_metrics.json은 복사 안 함.
- 실행 결과(ACTIVE도 바꿈):
  - `maps/mini-admin/mini-admin-20261029-d00a70` → `-rev3`: `off_site→new_tab` 13, `not_executed_budget→inferred_inplace` 16, self-loop note 5. 오류 0, 경고는 옛 버전과 같음(W_LABEL_COUNT 1개).
  - `maps/govuk-demo/govuk-20261029-fab69f` → `-rev3`: `not_executed_budget→inferred_inplace` 18. 오류 0, 경고 같음.

### 소비자 (작은 수정)
- `axis/serve/steps.py`: `post_navigation`도 확인 창(`not_executed_risky`와 같게), hover 단계 문구 `'{name}' 메뉴에 마우스를 올려 펼치세요`.
- `axis/label/heuristic.py`: `post_navigation`도 "'<이름>' 하기" 행동 라벨.
- `tools/viz_map.py`: 새 사유 5개(REASONS, REASON_KO)와 `hover`(KIND_ORDER).

### 테스트 (`test_schema.py`)
- 기존 17개 그대로. 새 6개: 옛 예시 지도 하위 호환(schema_rev None, 오류/경고 0, 새 지표), 새 사유/hover/note/shadow_path/group 왕복, hover 상태 where_am_i, 새 경고 4개(나쁜/좋은 예) + 지표 값, content_signature, mini-admin 변환(오류 0, ID 집합 같음, 라벨 복사, 옛 디렉터리 그대로, 이미 있으면 FileExistsError).

## 2026-10-29 rev2

이율원 결정(2026-10-29) 반영. 근거: `spike/observer/report.md` §10-11, rev2 절.

### 모델 (`models.py`)
- `State.volatile_regions: list[str]` 추가(기본 `[]`). 로드마다 내용이 바뀌는 영역(피드, 추천)의 영역 키. 지도는 영역 자리만 저장한다.
- `Signature.parts: dict[영역 키, 16hex]`, `Signature.part_features: dict[영역 키, list[8hex]]` 추가(기본 `{}`). 관측기 rev2의 영역별(서로 안 겹치는) 해시/특징. 옛 지도(비어 있음)는 `features` 전체로 비교한다.
- `UIState.current: list[str]` 추가. aria-current 표시. **ui_key에는 넣지 않는다**(state_id 불변).
- `UIState.selected` 정의 확정: tab + aria-selected=true, listbox/combobox 안 option + aria-selected=true만. 체크된 checkbox/radio, native select 선택값, treeitem 선택은 제외.
- `Action.region: str?`, `Action.stability: {loads, seen}?` 추가. `Stability`는 `loads ≥ 1`, `0 ≤ seen ≤ loads`.
- 상수 `STABILITY_THRESHOLD_DEFAULT = 0.8`, `LOADS_PER_PAGE_DEFAULT = 5`, `VOLATILE_REGION_RATIO = 0.5`, 함수 `is_stable()`.
- `Locator.region_key()`, `region_key_of()`, `region_in()` 추가.
- `compare_signatures(a, b, ignore)`(volatile 영역 제외 비교: skeleton → 영역 parts → 특징 Jaccard, 임계값 0.85/0.60), `where_am_i(gv, path, ui, sig)` 추가. part_features는 두 signature 모두에 있을 때만 쓴다(해시 공간이 features와 달라서).
- `compare_versions(a, b)` 추가: 재빌드 안정성 지표(state/action ID Jaccard, dst 일치율, 종류별 추가/삭제).
- 경로 비용: volatile 영역 안 행동에 `W_VOLATILE = 2.0` 추가(`edge_weight(a, volatile)`).
- 검증기: `W_VOLATILE_CONCRETE`, `W_VOLATILE_REGION_UNKNOWN` 경고와 지표 3개(collection_item 행동 수, volatile 영역이 있는 상태 수, stability가 있는 행동 수) 추가. 임계값은 `manifest.builder.config.stability_threshold`(없으면 0.8).

### 문서 (`schema.md`)
- §0 요약, §2.1/§2.2 필드 표(volatile_regions, signature.parts/part_features, ui.current, region, stability), 영역 키 정의.
- §2.2 빌더 규칙: N회 로드 → stability → 구체/슬롯 접기/버림 → volatile 영역. 같은 이름 반복 요소의 nth 구멍(실측)도 적음.
- §3 ui_key: ui.selected / ui.current 정의.
- §4 새 경고와 지표, §6 where_am_i 비교 순서와 경로 비용, §7 재빌드 안정성 지표.
- §2 표기와 §8 담당: 빌더(클릭 탐색 크롤러) 담당 = 이율원(관측기·위젯도 담당). 최환 담당은 TODO("ownership of 최환 to be re-decided by 이율원"). 엄정석·김민수 줄은 그대로.
- §9-13 빌더 지침 신설: get_by_role(exact) 금지, `axisObserve.resolve`를 page.evaluate로, nth 필수(28.3%), element_key는 관측기 key_src(ARIA role)에서, wait-for-stability 규칙(500 ms 무변이 + networkidle, 최대 5초, **미측정**), integrity.
- §11 실행 결과, §12 열린 문제 갱신.

### 예시 지도 (`make_demo_shop.py`, `maps/demo-shop/v0`)
- 홈 상태에 영역별 signature와 `volatile_regions = ["main>region:Recommended for you"]`.
- 행동 `open_recommended` 추가(홈 → 상품, collection_item 슬롯 `reco_item`, region = 추천 영역, stability 5/5). 행동 12 → 13, 라벨 25 → 26.
- `type_query`, `submit_search`, `orders_from_header`, `account_from_header`에 stability 5/5. 모든 행동에 region.
- `manifest.builder.config`에 `stability_threshold: 0.8`, `loads_per_page: 5`.
- 기존 state_id / action_id는 그대로(ui_key, element_key 공식 불변). content_hash는 바뀜.

### 테스트 (`test_schema.py`)
- 기존 12개 유지. `test_load_and_validate`의 개수 단언만 12→13 행동, 10→11 엣지로 바꿈(지도에 행동 하나를 추가했기 때문).
- 새 테스트 5개: 예시 지도의 volatile 영역, where_am_i의 volatile 무시, `W_VOLATILE_CONCRETE` 경고, ui.selected/current 키 규칙, `compare_versions` 재빌드 안정성 시뮬레이션.

### 관련 산출물 (스키마 밖)
- `spike/observer/observer.js` rev2(axis-observer/0.2): ui.selected 정의, 깨끗한 realm + integrity, 영역별 parts/part_features와 element.region, `axisObserve.stability`.
- `spike/observer/stability.py`, `test_volatile.py`, `test_ui_selected.py`, `test_rev2_edges.py`, `fixtures/volatile_feed.html`.
- `midterm/patches/page_py_aria_role.patch`: AXIS `page.py` 요소 키를 ARIA role로(AXIS 원본에는 적용 안 함).
