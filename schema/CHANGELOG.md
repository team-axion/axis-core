# axis-graph 스키마 변경 기록

`axis-graph/1`을 쓰는 코드가 아직 없어서 `schema_version`은 올리지 않는다. 코드가 이 스키마를 쓰기 시작한 뒤의 변경부터 버전을 올린다(schema.md §5-7).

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
