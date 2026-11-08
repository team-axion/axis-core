# AXIS 그래프 스키마 v1 (`axis-graph/1`) — 팀 합의용 초안

작성 2026-10-29, 합의 목표 11/1(일). 코드 기준은 `models.py`다. 이 문서와 코드가 다르면 코드가 맞고, 문서를 고친다.
같은 폴더: `models.py`(pydantic 모델, 로더, 검증기, 경로), `make_demo_shop.py`(손 예시 생성기), `maps/demo-shop/v0/`(예시 지도), `test_schema.py`(실행 검증), `migrate_rev3.py`(rev2 → rev3 변환), `migrate_rev4.py`(rev3 → rev4), `CHANGELOG.md`(바뀐 것 목록).

**rev2 (2026-10-29, 이율원 결정 반영)**: volatile 영역(피드/추천), `ui.selected` 정의, 빌더 담당 변경, 관측기 spike에서 나온 빌더 지침(§9-13). 아직 이 스키마를 쓰는 코드가 없어서 `schema_version`은 `axis-graph/1` 그대로 두고, 바뀐 것은 `CHANGELOG.md`에 모았다.

**rev3 (2026-11-06, 빌더 v0 실측에서 나온 구멍 메움, `docs/builder.md` §7)**: `schema_version`은 그대로 `axis-graph/1`, manifest에 `schema_rev = 3`. dst 모름 사유 5개(`inferred_inplace / click_failed / new_tab / post_navigation / robots`), kind `hover`, `Action.note`, `Locator.shadow_path`, `ParamSlot.group`, checkbox/radio/select 표현 규칙(§2.4), 슬롯 locator css 의미(§2.3), **variant 규칙을 내용 서명(폼 칸)으로**(§3), 검증 경고 4개 + 지표 2개(§4), 변환 스크립트(§5-8). 새 필드는 전부 기본값이 있어서 옛 지도(rev2)는 그대로 로드·검증되고 결과도 같다(content_hash도 그대로, §2.7). **주의: state_id 공식은 안 바뀌었지만, rev2 빌드가 합쳐 버리던 화면은 rev3 빌드에서 자기 state_id를 갖는다(variant 비어 있지 않음, §3). element_key 공식은 iframe/shadow 안 요소에 한해 바뀌었다(경로 접두어, §3). 최상위 요소의 키와 기존 지도 ID는 그대로.**

**rev4 (2026-11-06, 빌더 v0.2, `docs/builder-v02.md`)**: 추가만. `Risk.gate`(auth | apply | pay, 관문 = 커밋 화면의 입구, 효과 축 `irreversible`과 별개), `State.gate`(그 화면 자체가 로그인/신청/결제 폼), dst 모름 사유 `auth_boundary`(다른 출처 로그인/SSO, 따라가지 않음), Evidence source `dst_form`/`host_list`, 경고 `W_GATE_NO_EVIDENCE`, 지표 `gate`/`gate_states`, `unknown_dst_rate_excl_offsite`는 `auth_boundary`도 사이트 밖으로 뺀다(§4). 새 필드는 기본값이면 content_hash에서 빠져서 옛 지도 해시·검증 결과가 그대로다. 변환 §5-9.

---

## 0. 한 화면 요약

```
maps/<site>/ACTIVE                 ← 유일하게 바뀌는 파일 (활성 version_id 한 줄)
maps/<site>/<version_id>/
  manifest.json                    빌드 사실 (누가, 어떻게, 얼마 들었나, content_hash)   ─┐ 만든 뒤 절대 수정 안 함
  states.jsonl                     State 한 줄에 하나                                   │
  actions.jsonl                    Action 한 줄에 하나                                  ─┘
  labels/<label_set>.meta.json+.jsonl   라벨 세트 (모델/프롬프트 출처는 세트 단위)        ─┐ 추가만 가능
  emb/<label_set>__<model>.npy+.ids.json+.meta.json   임베딩 (그래프 JSON과 분리)        │
  facts/<facts_set>.meta.json+.jsonl   (labeler-v1, 선택) 화면 HTML에서 뽑은 사실(라벨러 입력) │
  items/<items_set>.meta.json+.jsonl   (builder-templates, 선택) 컬렉션 항목(링크 이름 + 묶기 경로) │
  validation/<run_id>.json         replay 게이트 결과                                   ─┘
axis.db (SQLite, 서버)              sessions + step_events  ← 런타임 통계는 전부 여기. 지도 파일에 안 씀
```

- **State** = "같은 종류의 화면". `state_id = s_ + sha1(url_template, ui_key, variant)[:10]`. 목록 항목·검색어·주문번호가 달라도 같은 State. 골격 해시(skeleton_hash)는 ID에 안 넣고 where_am_i용 `signature`로만 둔다. 로드할 때마다 내용이 바뀌는 영역(포털 메인 피드, 추천 상품)은 **영역 자리만 저장**하고(`volatile_regions`), where_am_i는 그 영역을 빼고 비교한다.
- **Action** = "사람이 하는 동작 하나 = 하이라이트 하나". `click | type | select | submit | navigate | hover`(rev3). `dst_state=null`이면 도착을 모름(사유 필수). 폼은 `type/select`를 제자리(self-loop) 행동으로 두고, `submit.requires=[...]`로 "먼저 채울 칸"을 건다. 인스턴스 값(어떤 주문, 무슨 검색어)은 `param_slot`으로 런타임에 묶는다. 값은 절대 저장 안 함. 빌더는 페이지를 3-5번 로드해서 요소가 몇 번 보였는지(`stability`)를 세고, 불안정한 요소는 구체 행동이 아니라 영역의 `collection_item` 슬롯 하나로 접는다(§2.2).
- **Locator** = role + 접근성 이름 + 랜드마크 경로 + nth가 1순위, css/xpath는 폴백. 빌더와 위젯이 **같은 페이지 내 JS 관측기**로 같은 규칙을 쓴다.
- **rev3** = 같은 (url_template, ui_key)에 폼 칸(내용 서명)이 다른 화면은 variant로 가른다(로그인 vs 회원가입). dst 모름 사유를 더 잘게(새 탭, 클릭 실패, robots, POST 이동, 다른 화면에서 본 제자리 결과). hover 메뉴, shadow DOM 경로, radio 묶음 키, 빌더 메모(`note`). 옛 지도는 `migrate_rev3.py`로 새 버전을 만든다(ID 불변).
- **Risk** = `irreversible: yes|no|unknown` + 한 줄 reason + evidence 목록(라벨 regex, 관측된 non-GET 요청, 확인 다이얼로그, LLM, 수동).
- **Label** = 상태마다 "여기서 할 수 있는 일" 3-8문장(ko 필수, en 선택). 문장이 특정 행동을 뜻하면 `action_id`를 단다 → **목표는 State일 수도, Action일 수도 있다**("주문 취소" = 취소 확정 버튼).
- **경로** = networkx `MultiDiGraph`(노드 State, 엣지 Action, key=action_id). 비가역 행동은 경유지 비용 +100, 위험 unknown은 +2. 목표가 Action이면 그 출발 State까지 간 뒤 행동을 붙인다. `requires`는 해당 단계 앞에 펼친다.
- **버전** = 불변 스냅샷. 파생(노이즈 주입, 수리)은 `parent_id`가 있는 새 버전. 활성화는 `ACTIVE` 파일만 바꾼다.
- **StepEvent** = 스텝마다 기대 State, 관측 결과(same/uncertain/different/none), 하이라이트한 action, grounding(exact/fuzzy/slot_bound/miss), tier(green/yellow/red), outcome, error_class(goal/state_id/path/grounding/user), 지연 분해, LLM 호출/토큰.

실측(§11): 예시 지도 로드+그래프 4 ms, 상태 2,000 / 행동 15,000 합성 지도는 pydantic 로드 361 ms, networkx 변환 21 ms, 검증 303 ms, k=3 경로 17 ms.

---

## 1. 엔티티 관계

```
GraphVersionManifest 1 ── * State ──(src)── * Action ──(dst, nullable)──> State
                                │                 │  └ requires → Action(같은 State의 제자리 행동)
                                │                 └ locator, param_slot, risk{evidence[]}
                                └── * Label ──(action_id, nullable)──> Action
LabelSetMeta 1 ── * Label ── 1 row ── EmbeddingMeta(.npy 행)
GuideSession 1 ── * StepEvent   (SQLite. version_id, state_id, action_id를 문자열로 참조)
```

"DAG"라고 불러 왔지만 정확히는 **사이클 있는 방향 멀티그래프**다. 홈 링크, 모달 닫기, 뒤로 같은 사이클은 재경로에 꼭 필요하다. 예시 지도도 `is_dag=false`(모달 열기/닫기 사이클)다. 검증기는 비순환을 요구하지 않고 entry에서의 도달성을 본다. 요구사항의 핵심("트리가 아니다, 이미 있는 상태로 가는 엣지도 저장한다")은 그대로 지킨다.

---

## 2. 필드 표

표기: **M** = 11/21 중간보고까지 반드시 채움, **L** = 필드는 있지만 비워도 됨(LATER), 생산/소비 = 담당자. 빌더(클릭 탐색 크롤러)=이율원(2026-10-29 결정), 엄정석=라벨/검색/grounding, 김민수=서버/평가/SQLite, 이율원=위젯/시각화/관측기. 최환 담당은 §8의 TODO.

### 2.1 State (`states.jsonl`)

| 필드 | 타입 | 시기 | 의미 | 생산 | 소비 |
|---|---|---|---|---|---|
| state_id | str `s_` + 10hex | M | §3 규칙으로 계산 | 빌더 | 전원 |
| url_template | str | M | 값 자리 `*`. `/sales/order/view/order_id/*`, `/catalogsearch/result/?q=*` | 빌더(site.py url_templates) | where_am_i, 평가(진입점 커버리지) |
| ui.overlays / expanded / selected | list[str] `role:name` | M | 열린 모달, 펼친 메뉴, 선택된 탭. **selected 정의는 §3 ui_key** (폼 값은 절대 안 들어감) | 빌더(관측기 `ui`) | where_am_i, ID |
| ui.expanded의 `hover:` 항목 | `hover:<role>:<name>` | M (rev3, hover 메뉴 있으면) | aria-expanded 없이 마우스를 올려야 펼쳐지는 메뉴(CSS `:hover`/mouseenter 메가 메뉴). 빌더가 hover 행동 결과로 넣는다(`models.HOVER_PREFIX`). ui_key에 들어가서 자기 state_id를 갖는다. 런타임 관측기는 이 항목을 안 내므로 where_am_i는 hover 항목을 뺀 키(`UIState.key_without_hover()`)로도 맞춰 본다(§6) | 빌더 | where_am_i, ID |
| ui.current | list[str] `role:name` | M(있으면) | aria-current(page/step 등) 표시가 붙은 요소. **ui_key에는 안 들어감**(§3) | 빌더(관측기 `ui.current`) | where_am_i 보조 신호 |
| variant | str | M(보통 "") | (rev3) 같은 url_template+ui_key에 **내용 서명**(폼 칸, `models.content_signature`)이 다른 화면이 둘 이상일 때만, 그 군집 전부에 내용 서명 6hex. 컬렉션으로 도달한 템플릿은 항상 "". 규칙은 §3 | 빌더 | ID |
| title | str | M | 사람용 제목 | 빌더 | 위젯, 시각화 |
| sample_urls | list[str] ≤5 | M | 빌드 때 본 실제 URL 몇 개 (가짜 데이터 사이트라 허용) | 빌더 | replay, 디버깅 |
| entry | bool | M | 세션 시작점(빌더 시드). 도달성 검증 기준 | 빌더 | 검증기, 경로 |
| signature.skeleton_hash | str 16hex | M | 공통 chrome 제외, 컬렉션 항목 접은 역할 골격 해시 | 빌더 | where_am_i 빠른 일치, drift 감지 |
| signature.features | list[str] 8hex | M | 골격 특징 각각의 해시 (텍스트 없음). Jaccard로 same/uncertain/different | 빌더 | where_am_i (`compare_signatures`) |
| signature.parts | dict[영역 키, 16hex] | M (rev2) | 영역별 부분 해시. 관측기 `signature.parts` 그대로. 영역끼리 안 겹침(중첩 랜드마크는 안쪽 영역에만, 바깥은 자리표시) | 빌더 | where_am_i(volatile 제외 비교), drift 감지 |
| signature.part_features | dict[영역 키, list[8hex]] | M (rev2) | 영역별 특징(관측기가 영역마다 따로 계산, `features`와 해시 공간이 다름). volatile 영역을 뺀 Jaccard용. 비교는 두 쪽 다 있을 때만 이걸 쓰고, 한쪽이라도 없으면 양쪽 다 `features` | 빌더 | where_am_i |
| volatile_regions | list[영역 키] | M (rev2, 보통 []) | 로드마다 내용이 바뀌는 영역. 지도는 영역 자리만 저장, 항목 인스턴스는 저장 안 함. 영역 키 = `signature.parts` 키(아래) | 빌더(§2.2 규칙) | where_am_i(무시), 검증기, 경로 비용 |
| observed_n | int | M | 빌드 중 관측 횟수 | 빌더 | 평가, 신뢰도 |
| url_reachable | bool? | L | URL로 바로 열 수 있나 (WN `can_arrival_directly`) | 빌더 | 시작 지점 단축, replay |
| requires_login | bool? | L | | 빌더 | 위젯 |
| gate | `auth / apply / pay`? | M (rev4, 있으면) | 이 화면 자체가 관문: 보이는 비밀번호 칸(머리글/메뉴/바닥글 밖) → auth, 카드 칸(`autocomplete=cc-*`)이나 PG 호스트 폼/iframe → pay, 필수 칸 2개 이상(또는 칸 3개 이상) + 신청·제출류 버튼 또는 POST 폼 → apply. 빌더가 화면 DOM 사실로만 채움(값은 안 읽음, LLM 0). **ID 밖**. auth/pay 화면은 빌더가 더 펼치지 않는다(나가는 행동 없음) | 빌더 v0.2 | 서버(두 층 확인), 평가 |
| depth | int? | L | BFS 깊이 (로더가 계산 가능하니 선택) | 빌더 | 시각화 |
| screenshot | str? | L | 버전 디렉터리 상대 경로 | 빌더 | 슬라이드, 라벨러(멀티모달 시) |

**영역 키**(region key): 랜드마크 경로. 단계마다 `role` 또는 `role:마스킹한 이름`(이름이 40자 넘으면 role만), `>`로 잇는다. 예 `banner`, `banner>search`, `main>region:Recommended for you`. 랜드마크 밖은 `page`. 같은 경로의 형제 랜드마크가 같은 키면 문서 순서대로 `#2`, `#3`(숨은 랜드마크는 따로 `#hidden`, `#hidden2`라 보이는 쪽 키를 안 밈). 관측기가 계산하고(`element.region`, `signature.parts` 키) 빌더는 그 값을 그대로 쓴다. `Locator.region_key()`는 `#n`을 못 만들기 때문에 손 예시용이다.

### 2.2 Action (`actions.jsonl`)

| 필드 | 타입 | 시기 | 의미 | 생산 | 소비 |
|---|---|---|---|---|---|
| action_id | str `a_`+10hex | M | §3 | 빌더 | 전원 |
| src_state | state_id | M | 이 행동이 보이는 상태 | 빌더 | 경로 |
| dst_state | state_id \| null | M | null = 모름. 파일에 항상 명시적 null로 씀 | 빌더 | 경로, unknown rate |
| dst_unknown_reason | enum? | M (dst null이면 필수) | 아래 사유 표 (rev3에서 5개 추가) | 빌더 | unknown rate 분해 |
| kind | enum | M | `click / type / select / submit / navigate / hover` (§9-6 정의). **hover**(rev3) = 마우스를 올려 hover 메뉴를 펼치는 제자리 행동(aria-expanded가 없는 CSS `:hover`/mouseenter 메가 메뉴). click처럼 locator + element_key 필수, dst = 펼친 제자리 상태(같은 url_template, `ui.expanded`에 `hover:` 항목) | 빌더 | 위젯 문구("메뉴에 마우스를 올려 펼치세요"), 경로 |
| locator | Locator? | M (navigate 외) | §2.3 | 빌더 | 위젯 grounding, replay |
| element_key | str 12hex | M (navigate 외) | page.py 요소 키와 같은 공식 | 빌더 | ID, 버전 diff |
| target_url_template | str? | M (navigate만) | | 빌더 | 경로 |
| param_slot | ParamSlot? | M (type/select/slot locator면 필수) | §2.4 | 빌더(+라벨러 보정) | grounding, 목표 선택 LLM |
| requires | list[action_id] | M (기본 []) | 이 행동 전에 같은 상태에서 해야 하는 제자리 행동, 순서대로 | 빌더 | 경로 펼치기, 위젯 단계 |
| risk | Risk | M | §2.5 | 빌더(휴리스틱+네트워크) → 라벨러(LLM 보강) | 위젯 경고, 경로 가중치, 평가(비가역 단계 따로 집계) |
| observed_n | int | M | 실제로 실행해 본 횟수. **0 = 추론으로 넣은 엣지**(실행 안 한 비가역 버튼, 다른 상태에서 본 공통 메뉴 링크 복제) | 빌더 | replay 표본 우선순위 |
| region | 영역 키? | M (rev2, navigate 외) | 요소가 있는 영역 (관측기 `element.region`). volatile 영역 안 행동인지 판정 | 빌더 | 검증기, 경로 비용 |
| stability | {loads, seen}? | M (rev2, 빌더가 여러 번 로드했으면) | `loads`번 로드 중 이 요소(`key_src`)가 보인 횟수. collection_item 슬롯이면 "영역에 항목이 하나라도 있었던 로드 수" | 빌더(관측기 `axisObserve.stability`) | 검증기, 재빌드 안정성 |
| dst_consistency | float? | L | 같은 dst로 간 비율 | 빌더 | 신뢰도 |
| reverse_action_id | action_id? | L | 되돌리는 행동 | 빌더 | 위젯("되돌릴 수 있어요"), 위험 근거 |
| note | str? ≤300자 | M (rev3, 있으면) | 빌더 관측 메모: self-loop, 새 탭 URL, iframe 안 이동, hover로 펼침, POST 대상 경로. **ID 밖, 위험 근거 아님**(근거는 `risk.evidence`). rev2 빌더는 이걸 evidence detail에 넣었다 | 빌더 | 디버깅, 시각화 |

`in_place`(제자리 행동)은 저장하지 않고 `dst_state == src_state`로 계산한다.

**dst_unknown_reason 사유** (옛 값은 전부 그대로 유효):

| 사유 | 뜻 |
|---|---|
| `not_executed_risky` | 위험 이름/href, non-GET 요청, 확인 창 때문에 일부러 안 누름(또는 눌렀다가 막음) |
| `not_executed_budget` | 깊이/상태/클릭/시간 예산 때문에 안 누름 |
| `off_site` | 다른 출처로 가는 링크/이동, 또는 다른 출처 새 탭 |
| `timeout` | (rev2 빌더) 클릭/이동 시간 초과. rev3 빌더는 클릭 자체의 예외는 `click_failed` |
| `nondeterministic` | 요소를 다시 못 찾았거나 누를 때마다 결과가 다름 |
| `error` | 도착 페이지가 HTTP ≥ 400, 관측기 integrity 실패 같은 오류 |
| `inferred_inplace` (rev3) | 같은 요소를 다른 상태에서 실행해 보니 제자리 상태(메뉴/모달/탭 토글)를 열었음. 제자리 dst는 상태마다 달라서 결과를 복사 안 함 |
| `click_failed` (rev3) | Playwright 클릭 자체가 예외(못 누름, 다른 요소에 가려짐, 클릭 중 시간 초과) |
| `new_tab` (rev3) | 같은 출처 링크/버튼이 새 탭을 엶. 빌더가 탭을 닫음. 다른 출처 새 탭은 그대로 `off_site` |
| `post_navigation` (rev3) | 누르면 최상위 non-GET 문서 이동이 됨(JS POST 폼 이동, POST로만 읽는 사이트(law.go.kr 등), POST 검색 폼). 빌더는 막거나 실행 안 함(안전 규칙 그대로). **커버리지 손실로 셈**(§4 `coverage_loss`) |
| `robots` (rev3) | robots.txt가 대상 경로를 금지 |
| `auth_boundary` (rev4) | 다른 출처 로그인/SSO로 가는 이동(링크 href, 막힌 이동, 새 탭, 리다이렉트 hop의 대상이 IdP 호스트 목록·인증 호스트 이름·인증 경로/쿼리에 걸림, `axis/build/gates.py`). 따라가지 않음. `risk.gate = auth` + 근거 `host_list`. `off_site`의 한 종류라 `unknown_dst_rate_excl_offsite`에서 같이 뺀다 |

**빌더 규칙: volatile 영역과 stability (rev2)**. 원칙: 지도는 영역 자리(slot)를 저장하고, 바뀌는 인스턴스는 절대 저장하지 않는다.
1. 빌더는 같은 상태(URL)를 `loads_per_page`번(3-5, 기본 5) 새로 로드하고, 매번 wait-for-stability(§9-13) 뒤 관측기 스냅샷을 찍는다.
2. 요소 정체성 = `frame_path + key_src`(role|마스킹한 이름|ctx|nth). 요소마다 `seen` = 나온 로드 수.
3. `seen/loads ≥ stability_threshold`(기본 0.8) → 구체 Action (`stability` 기록).
4. 미만(불안정) → 같은 영역에 같은 role의 불안정 요소가 2개 이상이면 그 영역의 **collection_item Action 하나**로 접는다(`locator.name_match=slot`, `param_slot.source=collection_item`, value_kind=item). 영역당 하나(가장 많은 role, 동률이면 link). 그 밖의 불안정 요소(한 번 나온 광고 링크, 회전 배너 같은 순수 콘텐츠 링크)는 버린다.
5. 영역의 요소 중 불안정 비율이 `VOLATILE_REGION_RATIO`(0.5)를 넘으면 그 영역을 `State.volatile_regions`에 넣는다.
6. `manifest.builder.config`에 `stability_threshold`, `loads_per_page`를 기록한다.
구현: 관측기 `axisObserve.stability(snapshots, {threshold, volatileRatio})`가 요소별 `{key_src, seen, loads, decision: concrete|collapse|drop}`와 영역별 `{elements, unstable, ratio, volatile, part_hash_variants, slot}`을 낸다. Python은 `spike/observer/stability.py`(같은 규칙의 포팅 + page.evaluate 래퍼). 로컬 피드 픽스처 5번 로드 실측은 §11.

**알려진 구멍(실측)**: 같은 이름의 버튼이 항목마다 반복되면(`Save`, `Vote`, `Yes/No`) key_src의 nth(0,1,2…)가 로드마다 다시 매겨져서 `seen 5/5`인 "가짜 안정 요소"가 된다. 규칙 3에 걸려 구체 행동으로 남고, 검증기 경고에도 안 걸린다(spike `?samename=1`에서 Save nth 0-3이 concrete). 빌더는 volatile 영역 안에서 `nth > 0`인 반복 이름 요소를 구체 행동으로 만들지 말고 슬롯으로 접는 보조 규칙이 필요하다. 아직 코드로는 안 넣었다(§12).

### 2.3 Locator

| 필드 | 타입 | 시기 | 의미 |
|---|---|---|---|
| role | str? | M | ARIA role (Chromium 내부 role은 page.py `ARIA_ROLE`로 변환). None = role 없는 clickable |
| name | str? | M | 접근성 이름 원문. slot이면 None |
| name_match | `masked`(기본) / `exact` / `slot` | M | masked = 숫자를 #로 바꿔 비교(`My Cart (3)` = `My Cart (#)`) |
| within | list[{role, name?}] | M | 랜드마크 경로 (banner, navigation, main, form, dialog, ...) |
| nth | int | M | 같은 within+role+**마스킹된** name 안의 순번. 빌더가 반드시 계산 |
| css | str? | M(있으면) | 폴백 1 |
| xpath | str? | M(있으면) | 폴백 2, 가장 약함 |
| frame_path | list[str] | L | iframe 안 요소 |
| shadow_path | list[str] | M (rev3, 있으면) | open shadow root 호스트들의 css, (frame) 문서 쪽부터 바깥 → 안 순서(관측기 `element.shadow_path` 그대로). 비어 있지 않으면 `css`는 가장 안쪽 shadow root 기준이고 `xpath`는 null. element_key 앞에 `shadow:<shadow_path>|`로 들어감(§3, 비어 있으면 공식 그대로) |

**슬롯 locator의 css (rev3 명시)**: `name_match=slot`이면 `css`는 폴백이 아니라 **묶음 css**다. 묶음 멤버들의 css에서 서로 다른 `:nth-of-type(k)`만 지운 공통 css(예 `main > ul > li > a`). 바인딩: 같은 role + within + frame_path(+ shadow_path)이고 AX에 포함된 후보 중 `css`에 맞는 것들에서, 빌더/replay는 k번째를, 위젯은 사용자가 고른 이름의 요소를 고른다. `ParamSlot.row_pattern`은 안 쓴다. rev3 지도에서 css 없는 슬롯 locator는 `W_SLOT_NO_CSS`.

해석 순서(빌더 replay와 위젯이 같은 코드): ① within 안에서 role+name 후보 → 1개면 `exact`, 여러 개면 nth ② 0개면 css → xpath, 찾으면 `fuzzy` ③ slot이면 같은 role + within + frame_path(+shadow_path)의 AX 포함 후보 중 묶음 css에 맞는 것에서 param_slot 바인딩(빌더/replay = k번째, 위젯 = 사용자가 고른 이름)으로 고르고 `slot_bound`. css에 맞는 후보가 없으면 같은 role 전체로 넓히지 않고 실패 ④ 다 실패면 `miss` → red tier.

### 2.4 ParamSlot (값 저장 금지)

| 필드 | 타입 | 시기 | 의미 |
|---|---|---|---|
| name | str | M | `query`, `order_row`, `qty` |
| source | `user_text / collection_item / option` | M | 사용자가 칠 값 / 목록 중 한 행 / select 옵션 |
| value_kind | `free_text / search_query / number / email / date / password / enum / item` | M | 위젯 안내 문구와 프라이버시 처리 기준 |
| required | bool | M | |
| placeholder | str? | M(있으면) | 입력창 placeholder (UI 문구) |
| options | list[str]? | M(option이면 필수) | select 옵션 라벨 (UI 문구). user_text에는 금지 |
| row_pattern | str? | L | collection_item 행 텍스트 패턴(마스킹), `Order # #`. 지금은 안 씀(슬롯 바인딩은 묶음 css, §2.3) |
| group | str? | M (rev3, radio면) | radio 묶음 키. input `name` 속성 또는 radiogroup 이름(DOM 식별자, 사용자 값 아님). 위젯이 한 묶음의 선택지를 모아 보여 줄 때 씀 |

**checkbox / radio / select 표현 (rev3 명시)**. 새 kind는 안 만든다(위젯/서버를 안 바꾸고, `locator.role`이 이미 어떤 컨트롤인지 알려 줌).
- checkbox / switch → kind `select`, `source=option`, `value_kind=enum`, `options`는 정확히 `["checked", "unchecked"]`. 아니면 `W_CHECKBOX_SHAPE`.
- radio → radio 버튼마다 `select` 행동 하나, `options = [자기 이름]`(정확히 1개), `group` = 묶음 키. 아니면 `W_RADIO_SHAPE`.
- native select / combobox / listbox / slider → kind `select`, `options` = 옵션 라벨(UI 문구, 최대 50개).
- 텍스트 칸(textbox / searchbox / spinbutton) → `type`.

모든 모델이 `extra="forbid"`라 `value` 같은 필드를 넣으면 로드가 실패한다(테스트로 확인). replay에 필요한 값(검색어 등)은 빌더 설정 `manifest.builder.config.slot_fixtures`에 테스트용 값으로 둔다. 사용자 값이 아니다.

### 2.5 Risk / Evidence

| 필드 | 타입 | 시기 | 의미 |
|---|---|---|---|
| risk.irreversible | `yes / no / unknown` | M | 기본 unknown. 근거 없이 no 금지(submit에 근거 없는 no는 경고) |
| risk.reason | str | M | 사람용 한 줄. 위젯 경고 문구 재료 |
| risk.evidence[] | Evidence | M(최소 1개 권장) | |
| risk.gate | `auth / apply / pay`? | M (rev4, 근거 있으면) | 관문: 이 행동이 로그인/신청/결제 화면으로 들어가는 입구. 근거는 도착 화면(`dst_form`: 도착 상태의 `State.gate`를 writer가 그 상태로 가는 행동에 붙임) 또는 이동 대상 호스트(`host_list`). 효과(`irreversible`)와 다른 축이라 관문 진입 GET 링크는 `irreversible=no`일 수 있다. 서버는 관문을 모달이 아니라 인라인 안내로 보여 준다(층 G), 비가역/결과 모름 제출은 모달 그대로(층 H) |
| evidence.source | `label_regex / network / confirm_dialog / llm / manual / reverse_edge / observed`, (rev4) `dst_form / host_list` | M | |
| evidence.detail | str | M | `regex:/cancel\|delete\|취소\|삭제/`, `POST /sales/order/cancel` |
| evidence.at | datetime? | L | |

### 2.6 Label / LabelSetMeta / EmbeddingMeta

| 필드 | 타입 | 시기 | 의미 | 생산 | 소비 |
|---|---|---|---|---|---|
| LabelSetMeta.label_set | str | M | `ls-<model>-<prompt>-<날짜>` 권장 | 라벨러 | 검색, 평가 |
| .producer | `llm / static_ax / manual` | M | LLM 라벨 vs AX만으로 만든 정적 라벨 비교 가능 | 라벨러 | 평가 |
| .model / .prompt_id / .prompt_sha / .created_at | | M | 출처 | 라벨러 | 재현 |
| .cost {llm_calls, tokens_in, tokens_out} | | M | 라벨링 비용 | 라벨러 | 보고서 |
| Label.label_id | `l_`+10hex | M | §3 | 라벨러 | 검색 결과, 로그 |
| Label.state_id | | M | | 라벨러 | 목표 선택 |
| Label.action_id | ? | M(있으면) | 문장이 특정 행동을 뜻하면. 목표 = 행동 | 라벨러 | 목표 선택 |
| Label.kind | `capability / action_hint / negative` | M | 상태 기능 문장 / 단계 안내 문구 / (labeler-v1) 이 화면이 다루지 않는 요청(거절 신호 전용, 검색 문서 아님) | 라벨러 | 검색 / 위젯 / rerank |
| Label.view | `summary / request / action / en`? | L | (labeler-v1) 다필드 검색 칸. label_id에 안 들어감 | 무거운 라벨러 | 다필드 BM25 |
| ItemsMeta / CollectionItem / ItemBind | items_set, rule, max_per_action / item_id(`i_`+sha1(state_id, 이름, url)[:10]), state_id, text(2-120자), url, routes[[{action_id, value?}]] (대안 ≤ 3) | L | (builder-templates, `--harvest-items`) 빌더가 이미 찍은 관측에서 모은 컬렉션 항목: 같은 영역의 같은 href 템플릿 링크 3개 이상(묶음 규칙) 멤버 + 템플릿 상태로 가는 이름 있는 링크. routes = 그 항목 화면으로 가는 행동들(묶음 슬롯이면 value = 고를 항목의 보이는 이름, 쪽 번호 같은 앞 단계 포함). 글자 2개 미만 이름(쪽 번호, 접수번호)은 항목으로 안 둠, 이메일/전화 꼴은 버림. 그래프 해시 밖, 검증기는 없는 상태/행동을 가리키면 `W_ITEM_DANGLING` | 빌더 | 서버 목표 문서(source=item), plan 묶기(slot_hint), 확인 창 항목 이름 |
| FactsMeta / PageFacts | facts_set, extractor, source / state_id, url, headings, breadcrumb, text(≤800), form_labels | L | (labeler-v1) 화면 HTML에서 결정적으로 뽑은 사실, 숫자/날짜/이메일/전화 지움. 그래프 해시 밖 | `axis.label.facts` | 라벨러 |
| Label.lang | `ko / en` | M | ko 필수, en 선택 | 라벨러 | 검색 |
| Label.text | str 2-80자 | M | | 라벨러 | 검색, 위젯 |
| EmbeddingMeta | label_set, model, dim, normalized, file, ids_file | M | 벡터 .npy (float32, [N,dim]), 행 순서 = ids 파일 | 검색 담당 | 검색 |

### 2.7 GraphVersionManifest (`manifest.json`)

| 필드 | 시기 | 의미 |
|---|---|---|
| schema_version = `axis-graph/1` | M | 스키마 바뀌면 올림 |
| version_id | M | 디렉터리 이름과 같아야 함. 사람이 읽는 이름: `v3`, `v3-noise-ed20-s7` |
| site, base_url | M | |
| parent_id | M(null 가능) | 노이즈/수리/재라벨 파생이면 부모 |
| created_at | M | |
| builder {method, config, seed, git_sha, git_dirty, tool_version} | M (method, config, seed, git_sha) | method: `click-bfs / llm-explore / trajectory / manual / noise-injected / repair / migrate`(rev3, §5-8) |
| env {fingerprint, browser, viewport, locale} | M (fingerprint) | docker image digest / 앱 버전 |
| account_role | M | 버전당 하나 (`customer`, `admin`, `anonymous`) |
| build_cost {wall_s, clicks, page_loads, llm_calls, tokens_in, tokens_out, usd} | M (wall_s, clicks, llm_calls, tokens) | 지도 제작 방식 비교용 |
| build_status `ok / partial / failed` | M | 빌드 시점 사실. **활성 여부는 여기 없음** |
| content_hash | M | states+actions 정규화 JSON sha256 앞 16자. 수정 감지. rev3 필드(`note`, `locator.shadow_path`, `param_slot.group`)는 기본값(null/[])이면 해시에서 뺀다 → rev2 지도의 해시가 그대로 맞음 |
| counts {states, actions} | M | |
| notes | L | |
| schema_rev | M (rev3부터) | 같은 `axis-graph/1` 안의 개정 번호(`models.SCHEMA_REV = 3`). 없으면(null) rev ≤ 2 지도 |

### 2.8 ValidationRun (`validation/<run_id>.json`, 추가만)

`run_id, run_at, kind(edge_replay / path_replay / state_revisit), sample_n, passed, pass_rate, seed, failed_ids[]`. 11/21에는 edge_replay 하나면 충분(M: 김민수, 시간 없으면 L로 미룸). 활성화 게이트(pass_rate ≥ 0.9, 실측 후 조정)는 이 파일을 읽는다.

### 2.9 GuideSession / StepEvent (SQLite `axis.db`, DDL은 `models.STEP_EVENTS_DDL`)

GuideSession (세션당 1행): `session_id, started_at, site, version_id(runtime 베이스라인이면 null), label_set, mode(map / runtime / record), client(widget / extension / simulator), task_id, query, goal_label_id, goal_state_id, goal_action_id, goal_rank`. 모두 M, goal_rank만 L.

StepEvent (스텝당 1행, PK = session_id+step_idx):

| 필드 | 시기 | 의미 |
|---|---|---|
| ts, step_idx | M | |
| expected_state | M | 계획상 지금 있어야 할 상태 |
| observed_state, observed_skeleton | M | where_am_i 최고 후보, 관측 골격 해시 (화면 텍스트 저장 안 함) |
| locate_verdict `same / uncertain / different / none`, locate_score | M | |
| action_id | M | 하이라이트한 행동 |
| ground_result `exact / fuzzy / slot_bound / miss`, ground_via `role_name / css / xpath / slot / llm` | M | |
| tier `green / yellow / red` | M | |
| user_did `followed / other / none / reject` | M | |
| outcome `ok / replan / fallback / abort / user_reject / goal_reached` | M | |
| error_class `goal / state_id / path / grounding / user` | M | 평가 하네스가 정답과 대조해 채움. 실사용이면 null 가능 |
| latency_ms: capture, locate, search, plan, llm, ground, total | M (total, llm, capture) | |
| llm_calls, tokens_in, tokens_out | M | runtime 베이스라인 비교의 핵심 |
| note | L | |

Action 단위 런타임 통계(mismatch 횟수, suspect)는 저장하지 않고 `step_events`에서 `GROUP BY action_id`로 계산한다.

---

## 3. ID 규칙

| ID | 공식 | 들어가는 것 | 일부러 뺀 것 |
|---|---|---|---|
| state_id | `"s_" + sha1(f"{url_template}\n{ui_key}\n{variant}")[:10]` | URL 템플릿, UI 상태, (충돌 때만) variant | skeleton_hash, 제목, 인스턴스 URL |
| ui_key | `o=<overlays>;e=<expanded>;s=<selected>`, 각 목록은 mask_text 후 정렬해 콤마로 | 열린 오버레이, 펼친 것, 선택된 탭/옵션 | **ui.current**, 폼 값(체크박스/radio 체크, native select 선택값) |
| element_key | `sha1(f"{pre}{ctx}\|{role}\|{masked name 또는 <slot:이름>}\|{nth}")[:12]`, ctx = `page>banner>navigation:Main`. rev3: `pre` = `frame:<frame_path를 >로 이음>\|`(iframe 안이면) + `shadow:<shadow_path를 >로 이음>\|`(shadow 안이면), 둘 다 없으면 "" | page.py `elements()`와 같은 공식(최상위 요소는 rev2와 같음) | |
| action_id | `"a_" + sha1(f"{src_state}\n{kind}\n{element_key 또는 url:<template>}")[:10]` | 출발 상태, 종류, 요소 | dst (dst가 바뀌어도 같은 행동 → 버전 diff에서 "도착 변경"으로 보임) |
| label_id | `"l_" + sha1(label_set, state_id, action_id, lang, 공백정규화 text)[:10]` | | |
| version_id | 사람이 정하는 이름. 무결성은 content_hash가 담당 | | |

**ui.selected 정의 (rev2)**. 넣는 것: ① `role=tab` + `aria-selected=true` ② `role=listbox` 또는 `role=combobox` 안의 `role=option` + `aria-selected=true`. 넣지 않는 것: 체크된 checkbox/radio(`aria-checked`/`:checked`), native `<select>`의 선택 option, treeitem/gridcell/row 선택. 이유: 폼 값은 사용자 값이다. 넣으면 칸을 바꿀 때마다 새 State가 생기고(상태 폭발), 사용자 값이 지도 ID에 새어 든다. aria-current(`page`, `step`, `location` 등)는 `ui.current`에 따로 저장하고 **ui_key에는 넣지 않는다**. 대부분 URL이 이미 구분하고, `/category/*` 같은 템플릿 URL에서 "현재 카테고리" 링크 이름이 키에 들어가면 카테고리마다 State가 갈라지기 때문이다. 같은 URL의 단계형 마법사처럼 current만 다른 화면은 골격이 다르면 variant로 갈리고, 골격까지 같으면 where_am_i가 `ui.current`를 보조 신호로 쓴다. 관측기(`observer.js` rev2)가 이 정의대로 `ui`를 낸다.

ID에 site와 version을 넣지 않는다. 같은 사이트의 다른 버전에서 같은 화면은 같은 state_id여야 버전 diff, 라벨 재사용, 평가 정답(gold state id), 로그 비교가 된다. 유일성은 버전 안에서만 보장한다.

**variant 규칙 (rev3, 내용 서명)**. rev2의 "골격 군집" 규칙을 바꾼다. 빌더가 구현한다.
- **내용 서명** = `models.content_signature(fields)`: 관측의 폼 칸 `(role, 접근성 이름)` 집합을 `role|mask_text(name)`로 만들어 중복 없이 정렬, `\n`으로 이은 sha1 앞 6hex. 고르는 칸(빌더 쪽): 보이고 AX에 포함된 요소, role이 `CONTENT_SIG_ROLES`(textbox searchbox combobox listbox checkbox radio spinbutton slider switch) 중 하나, iframe 밖, 영역 키 첫 단계가 `CHROME_REGIONS`(banner navigation contentinfo complementary)가 아님(랜드마크 밖 `page`는 포함). 그래서 헤더 검색창, 푸터 뉴스레터 칸은 안 들어간다.
- 같은 (url_template, ui_key)의 관측에서 내용 서명이 **2개 이상**이면 다른 화면이다. 그 군집 **전부**에 `variant = 내용 서명`(이 경우 ""는 절대 안 씀. 첫 번째만 ""로 두면 탐색 순서에 따라 ID가 흔들림). 서명이 하나뿐이면 variant "" → 충돌 없는 화면의 state_id는 rev2와 같다.
- 예: `/account/*` 로그인(Email, Password) vs 회원가입(First Name, Last Name, Email, Password) → 두 State. `/pages/*` 문의(Name, Email, Message) vs 소개/약관(칸 없음) → 문의와 "칸 없음" 두 State. 소개와 약관은 한 State로 남는다(같은 종류의 화면이고, 어느 쪽인지는 그 링크 행동이 이미 구분함).
- **왜 폼 칸인가**: 폼 칸은 사용자가 그 화면에서 **할 수 있는 일**이고, 인스턴스 데이터가 아니라 화면 템플릿이 그린다. 로드와 인스턴스가 달라도 안정적이고, 캐러셀/피드 안에 들어 있는 일이 드물다. 반대로 본문 텍스트와 링크는 인스턴스 내용이라 State를 가르면 안 된다(가르면 상품/기사마다 State가 하나씩 생긴다. WebNavigator가 실패한 방식, §9-11). rev2 계획의 골격 Jaccard로는 이 경우를 못 가른다: 빌더 v0 실측에서 shop `/pages/*`와 `/account/*`의 골격 Jaccard가 0.6을 넘어서 조용히 합쳐졌다(`docs/builder.md` §7-10).
- **컬렉션 규칙**: 어떤 url_template의 인스턴스 중 하나라도 컬렉션 행동(collection_item 슬롯, 또는 같은 구조 링크 3개 이상 묶음)으로 도달했으면, 그 템플릿의 인스턴스는 내용 서명과 상관없이 **전부 한 State**(variant ""). 항목마다 다른 칸(어떤 상품에만 Size select)은 항목 데이터이기 때문이다. 그래서 collection_item 행동의 dst는 항상 하나다.
- **ID 주의 (크게)**: state_id 공식은 그대로다. 하지만 rev2 빌드가 합쳐 버리던 화면은 rev3 빌드에서 **자기 state_id를 갖는다**(variant 비어 있지 않음). 충돌하는 템플릿에서만 그렇고, 나머지는 rev2와 같다. 옛 지도는 변환(§5-8)으로 다시 가르지 않는다(관측을 저장해 두지 않아서). 옛 지도의 ID는 그대로다.

---

## 4. 불변식 (검증기 `validate()`가 확인)

오류(E, 하나라도 있으면 활성화 금지):
- `E_VERSION_DIR` 디렉터리 이름 = version_id
- `E_CONTENT_HASH` / `E_COUNTS` 불변 파일이 수정됨
- `E_DUP_STATE / ACTION / LABEL` ID 중복 (마스킹 때문에 nth를 안 매기면 여기서 잡힌다. 합성 15k 행동 벤치에서 실제로 걸렸다)
- `E_STATE_ID / E_ACTION_ID / E_ELEMENT_KEY / E_LABEL_ID` §3 공식과 불일치
- `E_DANGLING_SRC / DST / REQUIRES / REVERSE`, `E_REQUIRES_NOT_IN_PLACE` (requires는 같은 상태의 제자리 행동만)
- `E_LABEL_SET_UNDECLARED`, `E_DANGLING_LABEL_STATE`, `E_LABEL_ACTION` (label.action_id는 그 state에서 출발해야 함)
- `E_EMB_SHAPE / E_EMB_IDS / E_EMB_LOAD`
- `E_NO_ENTRY`, `E_NOISE_WITHOUT_PARENT`
- 모델 수준(로드 실패): dst null ⇔ dst_unknown_reason, navigate ⇔ target_url만, 그 외 locator+element_key 필수, type/select/slot locator ⇒ param_slot 필수, 모르는 필드 금지

경고(W): `W_UNREACHABLE`(entry에서 못 가는 상태), `W_LABEL_COUNT`(ko capability 3-8 밖), `W_SUBMIT_NO_WITHOUT_EVIDENCE`, `W_IRREVERSIBLE_EXECUTED`(빌드 중 비가역 행동을 실제로 눌렀음, 리셋 확인), `W_PARENT_MISSING`, (rev2) `W_VOLATILE_CONCRETE`(출발 상태의 volatile 영역 안에 있는 행동이 collection_item이 아닌데 `stability.seen/loads < stability_threshold`), `W_VOLATILE_REGION_UNKNOWN`(volatile_regions에 signature.parts에 없는 키), (rev3) `W_CHECKBOX_SHAPE`(kind select, locator.role checkbox/switch인데 options ≠ `["checked","unchecked"]`), `W_RADIO_SHAPE`(kind select, role radio인데 options가 1개가 아님), `W_SLOT_NO_CSS`(슬롯 locator에 css 없음, `manifest.schema_rev ≥ 3`일 때만), `W_HOVER_NOT_INPLACE`(hover 행동의 dst가 알려져 있는데 url_template이 출발 상태와 다름), (rev4) `W_GATE_NO_EVIDENCE`(risk.gate가 있는데 근거에 `dst_form`/`host_list`가 없음).

지표(metrics): states, actions, actions_by_kind, reachable/unreachable, **unknown_dst_rate**(전체), **unknown_dst_rate_transition**(click/submit/navigate, rev3부터 hover도), unknown_dst_by_reason, in_place 수, inferred(observed_n=0) 수, risk 분포, param_slot 수, is_dag, 비자명 SCC 수, label 수, (rev2) collection_item 행동 수, volatile 영역이 있는 상태 수, stability가 있는 행동 수, (rev3) **unknown_dst_rate_excl_offsite** = (#dst 모름 − #off_site) / (#행동 − #off_site)(분모 0이면 0.0), **coverage_loss** = `{post_navigation: n, robots: n}`(사이트 안인데 안전/규칙 때문에 못 연 것), (rev4) `unknown_dst_rate_excl_offsite`의 "off_site"에 `auth_boundary` 포함(옛 지도에는 그 사유가 없어 값이 그대로), **gate** = 행동의 `risk.gate`별 수, **gate_states** = `State.gate`별 수. 기존 지표 키는 그대로.

---

## 5. 버전 규칙

1. `states.jsonl`, `actions.jsonl`, `manifest.json`은 쓰고 나면 수정하지 않는다. 고치고 싶으면 새 버전을 만든다(`parent_id` = 원본).
2. `labels/`, `emb/`, `facts/`, `items/`, `validation/`은 **새 파일 추가만** 한다. 기존 라벨 세트를 고치려면 새 label_set 이름으로 쓴다. 그래야 "같은 그래프, 다른 라벨러" 비교가 같은 버전 안에서 된다.
3. 활성화는 `maps/<site>/ACTIVE` 한 줄만 바꾼다. (L: `activations.jsonl`에 `{ts, version_id, by, reason}` 추가 기록)
4. 평가 run과 GuideSession은 version_id와 label_set을 항상 기록한다.
5. 노이즈 파생: `builder.method = noise-injected`, `builder.config = {transform, rate, dropped|merged, ...}`, `seed`, `parent_id`. 엣지 삭제는 `derive_edge_delete()`로 구현돼 있다(삭제된 행동을 가리키는 requires/label도 같이 정리). 상태 병합(state merge)은 같은 방식으로 추가하되, 병합된 상태의 라벨은 살아남는 상태로 옮긴다.
6. 수리(repair): `method = repair`, `parent_id`, `config = {seed_states, depth}`. 바뀌지 않은 상태/행동은 ID가 같으니 그대로 복사한다.
7. 스키마 자체가 바뀌면 `schema_version`을 올리고, 옛 버전은 변환 스크립트로 새 버전을 만든다(옛 디렉터리는 그대로 둔다).
8. **rev3 변환** (`python schema/migrate_rev3.py <version_dir> [--activate] [--dry-run]`): 옛 버전 옆에 `<old_id>-rev3/`를 새로 쓴다(있으면 FileExistsError). `parent_id` = 옛 id, `builder.method = migrate`, `builder.config = {from_rev: 2, to_rev: 3, changes: {사유 전환별 개수}}`, `tool_version = migrate_rev3/1`, env/account_role/base_url/site/build_status 복사, build_cost 0, `schema_rev = 3`, content_hash/counts 다시 계산. 바꾸는 것은 빌드 때 남은 데이터에서 확실히 나오는 것만(추측 안 함):
   - `off_site` + 근거 detail에 `opened new tab /`(같은 출처 경로) → `new_tab`, note = 그 detail
   - `timeout`/`error` + risk.reason이 `^클릭 실패 \((timeout|error)\) \w*(Error|Exception)$`(클릭 예외) → `click_failed`, note = 예외 이름. HTTP 상태 오류(`클릭 실패 (error) HTTP 404`)는 `error` 그대로
   - `not_executed_budget` + 근거 detail에 `robots.txt disallow` → `robots`
   - `not_executed_budget`, observed_n = 0이고, 같은 element_key + kind를 다른 상태에서 실행했더니(observed_n ≥ 1) 제자리 상태(dst ≠ 자기 src, url_template은 같음)로 간 행동이 있으면 → `inferred_inplace`, note = `in-place result not copied (executed in <src_state>)`
   - 근거 detail에 `self-loop` → note = `no observable change (self-loop)`(근거는 그대로)
   - 나머지는 그대로. **ID는 하나도 안 바뀐다** → `labels/`, `emb/`는 그대로 복사(라벨의 state_id/action_id가 다 있는지 확인), `validation/`과 `build_metrics.json`은 복사 안 함(새 버전에서 다시 잼). 옛 디렉터리는 안 건드리고, `ACTIVE`는 `--activate`이고 `validate()` 오류 0일 때만 바꾼다.
   - variant는 다시 가르지 않는다(관측을 저장 안 해서, §3).
9. **rev4 변환** (`python schema/migrate_rev4.py <version_dir> [--activate] [--dry-run]`): rev4는 추가만이라 옛 지도는 변환 없이도 로드·검증된다. 변환은 `<old_id>-rev4/`를 새로 쓰고(규칙은 8과 같음: parent_id, method migrate, `tool_version = migrate_rev4/1`, ID 불변, labels/emb 복사), 바꾸는 것은 하나뿐:
   - `off_site`인데 note/근거에 남은 이동 대상 URL/호스트가 로그인/SSO 대상(`axis.build.gates.classify_target`) → `auth_boundary`, `risk.gate = auth`, 근거 `host_list` 추가
   - `State.gate`는 옛 지도에 화면 관측이 없어서 못 채운다 → `builder.config.gates = false`. 서버는 그래서 옛/변환 지도에는 "도착 화면을 봤는데 관문이 아님" 규칙을 안 쓰고 이름 규칙을 그대로 쓴다.
   - 실측(dry-run, 2026-11-06): datago 3개(auth.data.go.kr 등), govuk/konkuk/sauce 0개(옛 근거에 출처만 있고 경로가 없음).

---

## 6. 런타임에서 이 스키마를 쓰는 법 (요약)

- **목표 선택**: 라벨 검색(BM25+임베딩) top-k → (margin 크면 바로, 아니면 LLM 1회) → label 하나. `label.action_id`가 있으면 목표 = 행동, 없으면 목표 = `label.state_id`.
- **경로**: `plan(gv, G, 현재 state, goal_state=... | goal_action=..., k=2)`. 비용 = 1 + (위험 yes 100 / unknown 2) + (navigate 3) + (rev2: volatile 영역 행동 2. 피드 항목 슬롯은 원하는 항목이 그 로드에 있다는 보장이 없어서 덜 쓰게). 목표가 비가역 행동이면 마지막 단계만 비가역이고 `Plan.ends_irreversible=True` → 위젯은 미리보기에 경고, 그 단계에서는 하이라이트 전에 확인 대화.
- **requires 펼치기**: submit 앞에 type/select 단계가 `prereq=True`로 들어간다. 위젯은 "검색어를 입력하세요(query) → 검색 누르기"처럼 보여 준다.
- **스텝 검증**: where_am_i(url_template 후보 → ui_key 일치 → signature 비교) → locator 해석 → tier. signature 비교(`models.compare_signatures(expected, observed, ignore=expected.volatile_regions)`): ① volatile이 없고 skeleton_hash가 같으면 same ② volatile 영역(과 그 안쪽)을 뺀 나머지 영역의 `parts` 해시가 전부 같으면 same ③ 아니면 volatile을 뺀 `part_features` Jaccard로 same(≥0.85)/uncertain(≥0.60)/different. 임계값은 AXIS `locate.STATE_CONFIG` 값을 옮겨 온 것이고 아직 재측정 안 했다. `models.where_am_i(gv, path, ui, sig)`가 이 순서의 참조 구현. (rev3) ui_key 일치는 상태의 `ui.key()` 또는 hover 항목을 뺀 `ui.key_without_hover()`가 관측 키와 같으면 통과한다(런타임 관측기는 hover 항목을 안 냄). 그래서 hover 상태와 기본 상태가 둘 다 후보가 되고 순위는 signature 판정/점수로 정한다. 기대와 다른 지도 안 상태면 그 상태에서 `plan()` 다시(재경로). 지도 밖이면 runtime 폴백.
- **시각화**: `to_dot(gv)` (Graphviz, 비가역 빨강, unknown dst 점선 원). Neo4j export도 같은 방향(JSON → Neo4j)으로만.

---

## 7. 평가 지표 정의 (스키마로 바로 계산)

- unknown-destination edge rate = `#(dst_state is null) / #actions`, 그리고 click/submit/navigate만 따로, 사유별로 따로. 2차 보고서의 "76/671(11%)"와 같은 정의는 전체 비율이다.
- 진입점 커버리지 = 정답 기능 진입 URL 중 어떤 State의 url_template과 맞는 비율 (`entry_point_coverage()`).
- 노드/엣지/경로 유효성 = ValidationRun의 pass_rate (edge_replay: 출발 상태로 가서 locator 해석→실행→관측 상태가 dst와 same인가). observed_n=0 엣지를 우선 표본으로.
- map hit rate = 과업 중 목표 label과 경로가 지도 안에 있던 비율 (GuideSession.goal_* + plan 결과).
- 노이즈 곡선 = 같은 과업을 v, v-noise-ed05/10/20/40에서 돌린 성공률. 버전 이름으로 바로 묶인다.
- **재빌드 안정성 (rev2)** = 같은 사이트를 두 번 빌드한 두 버전에 `compare_versions(a, b)`: state_id Jaccard, action_id Jaccard, 공통 행동 중 dst_state가 같은 비율(`dst_agreement`), 종류별 추가/삭제 수. ID 규칙이 결정적이고 volatile 영역이 접혀 있으면 1.0에 가까워야 한다. 시뮬레이션 기준(§11): 접기 없이 1회 로드 빌드는 action Jaccard 0.5, 5회 로드+접기는 1.0.

---

## 8. 담당자별로 보면

- **빌더(클릭 탐색 크롤러) = 이율원** (2026-10-29 결정. 관측기·위젯도 같이 담당): states/actions/manifest를 이 형식으로 쓰고, 쓰고 나서 `python models.py <버전 디렉터리>`로 오류 0을 확인. 핵심은 nth 매기기, variant 규칙, dst_unknown_reason, risk evidence, 공통 메뉴 링크 복제(observed_n=0), (rev2) N회 로드 + stability 규칙(§2.2), 빌더 지침(§9-13).
- **최환**: TODO — ownership of 최환 to be re-decided by 이율원 (최환의 담당은 이율원이 다시 정한다).
- **엄정석(라벨/검색/grounding)**: `labels/<set>.meta.json + .jsonl`, `emb/`. 라벨러 프롬프트 입력은 State + 출발 Action 목록, 출력은 문장 + (있으면) action_id. Locator 해석 규칙(§2.3)을 runtime grounding과 공유.
- **김민수(서버/평가)**: 서버 시작 때 `load_version(resolve_active(...))` + `to_networkx`. `axis.db`는 `STEP_EVENTS_DDL`. replay 게이트 결과는 `validation/`에 추가. 노이즈 버전은 `derive_edge_delete`.
- **이율원(위젯/시각화)**: 위젯은 서버에서 `Plan.steps`(action_id, kind, slot, irreversible, prereq) + 각 Action의 locator를 받아 하이라이트. 페이지 내 관측기 JS(§9-1)를 위젯과 빌더가 같이 쓰도록 소유. 시각화는 `to_dot`.

---

## 9. 설계 결정과 버린 대안

### 9-1. 관측기는 하나: 페이지 안에서 도는 JS 스냅샷 (빌더도 `page.evaluate`로 같은 JS 실행)
- 이유: 위젯은 운영자가 `<script>`로 넣는 것이라 CDP(`chrome.debugger`)를 못 쓴다. 빌더가 CDP AX로 만든 signature/locator를 위젯이 DOM 근사로 해석하면, 불일치가 "사이트가 바뀜"인지 "관측기가 다름"인지 구분이 안 된다(10/24 리뷰가 짚은 문제). 관측기를 하나로 만들면 이 문제가 없어진다.
- 방법 [추론, 미검증]: role/accessible name은 `dom-accessibility-api`(testing-library가 쓰는 구현) 같은 라이브러리로 계산하고, CDP AX와 비슷한 노드 형식으로 내보내서 기존 `page.py`(collapse, 컬렉션 표시, 특징)를 그대로 태운다. CDP AX는 빌드 때 디버그/비교용으로만 남긴다.
- 버린 것: 리뷰안의 "확장도 chrome.debugger로 CDP AX" → 운영자 위젯 포지션과 안 맞고, 배너가 뜨며, 데모 주입기(확장)와 실제 제품(위젯)의 관측이 갈라진다.

### 9-2. State ID에 골격 해시를 넣지 않는다 (signature로만, 충돌 시 variant)
- 골격 해시를 ID에 넣으면 버튼 하나 생기거나 문구가 바뀌어도 ID가 바뀐다. 재빌드할 때마다 ID가 흔들리면 버전 diff, 라벨 재사용, 평가 정답, 로그 비교가 다 깨진다.
- 그렇다고 URL+UI만 쓰면 같은 URL의 다른 화면(빈 목록 vs 찬 목록, SPA)이 합쳐진다 → 충돌할 때만 variant로 가른다.

### 9-3. Action = 동작 하나 = 하이라이트 하나. 폼은 제자리 행동 + `requires`
- 버린 것 A (WebNavigator `action_entries`): 엣지 하나에 여러 동작을 묶으면 단계별 하이라이트, 중간 검증, 단계별 grounding 로그가 안 된다.
- 버린 것 B (칸마다 중간 상태): "검색어 입력됨" 같은 상태는 AX 골격에 안 보이고(값을 안 보니까) 상태가 폭발한다.
- 버린 것 C (Macro/Flow 엔티티 따로): 11/21에는 과설계. requires가 필요한 경우(검색, 로그인, 간단한 폼)를 덮는다. 순서/조건이 있는 다단계 마법사는 L.

### 9-4. 목표는 State 또는 Action
- "주문 취소하고 싶어"의 목표는 화면이 아니라 "Yes, cancel" 버튼이다. 그런데 빌더는 비가역 버튼을 안 누르니 dst를 모른다. 목표가 State뿐이면 이런 과업을 표현할 수 없다. 그래서 `Label.action_id`와 `plan(goal_action=...)`을 둔다.

### 9-5. 지도 파일은 빌드 사실만, 런타임 통계는 SQLite
- 리뷰안은 State/Action에 `stats {seen, last_verified_at, mismatch_count, suspect}`, manifest에 `status`를 뒀는데, "불변 스냅샷"과 정면으로 충돌한다. 런타임이 지도 파일을 고치기 시작하면 평가 run의 재현성이 사라진다. mismatch/suspect는 `step_events` 집계로, 활성 여부는 `ACTIVE`로, replay 결과는 `validation/`(추가 전용)으로 옮겼다.

### 9-6. `navigate` = 주소창 이동(locator 없음), 링크 클릭은 `click`
- 사람 안내에서 링크 클릭과 버튼 클릭은 같은 동작이다(둘 다 하이라이트). 구분이 필요한 건 "누를 게 없는 이동"(URL 직접 열기)이고, 위젯은 이걸 "바로 가기" 링크로만 제공할 수 있다. 그래서 navigate는 비용 +3으로 덜 쓰이게 했다. 11/21에는 안 써도 된다.

### 9-7. 라벨은 그래프 밖, 출처는 세트 단위
- 리뷰안의 `State.labels[]`는 출처가 없고, 라벨을 다시 만들면 그래프 버전이 바뀐다. LLM 라벨 vs 정적 AX 라벨 비교(요구사항 6)를 같은 그래프 위에서 하려면 세트가 분리돼야 한다. 출처를 행마다 반복하지 않고 `meta.json`에 한 번 둔다.

### 9-8. version_id는 사람이 읽는 이름, 무결성은 content_hash
- 리뷰안의 "version_id = 내용 해시"는 디렉터리 이름이 읽기 어렵고, 노이즈 버전(`v3-noise-ed20-s7`)처럼 의미 있는 이름을 못 붙인다. 해시는 manifest에 두고 검증기가 대조한다.

### 9-9. 리뷰안에서 그대로 가져온 것
- 불변 JSONL 스냅샷 + networkx + SQLite 이벤트, Neo4j 단방향 export, `dst_state=null` 명시, action_id 공식(출발 상태+요소+종류), param_slot, tier/ground_result/error_class 분해, account_role 버전당 하나, reverse_action_id(L).

### 9-10. 리뷰안에서 버리거나 바꾼 것 (위 외)
- `confidence 0-1` → 보정 안 된 숫자라 뺐다. observed_n(M)과 dst_consistency(L)로 대체.
- `risk.reason: name_regex|llm|observed` 단일 값 → 근거는 여러 개가 겹친다(regex + POST 관측). evidence 목록으로.
- `evidence {method, observed_n}` per action → method는 manifest에 한 번, observed_n만 행에.
- dst 모름 사유가 없었다 → 사유 없으면 unknown rate를 "위험해서 안 누름 / 예산 부족 / 사이트 밖"으로 못 나눈다. 보고서에서 이 분해가 필요하다.
- StepEvent에 세션 메타(질의, 목표, 모드)가 섞여 있었다 → GuideSession으로 분리. `mode=record`를 넣어 시연 녹화(trajectory 빌더 입력)도 같은 테이블에 쌓는다.

### 9-11. WebNavigator 모델에서 배운 것과 안 따르는 것
- 따르는 것: 결정적 요소 식별, URL 직접 도달 플래그(url_reachable, L), block list, 깊이 상한, 부모-자식 차이로 새 요소만 클릭(빌더 쪽 이야기).
- 안 따르는 것:
  - **트리**: `add_edge`가 이미 있는 도착 노드면 엣지를 버린다 → 대안 경로·재경로 불가. 우리는 모든 관측 엣지를 저장한다.
  - **노드 ID = md5(xpath 집합 + URL)**: 인스턴스 URL이 들어가서 검색 결과 100개가 100개 노드가 됐다(shopping `/catalogsearch/result/`). xpath 집합이라 DOM 순서만 바뀌어도 새 노드. 우리는 url_template + UI + (충돌 시) variant.
  - **xpath 단독 locator**: 우리는 role+name+landmark가 1순위.
  - **click만**: type/select/submit, param_slot, requires, risk가 없다. 사람 안내의 핵심이 진입 페이지 "이후" 단계라 여기가 차별점.
  - **스크린샷 임베딩 검색**: 한국어 질의, 저비용 텍스트 검색, 출처 비교를 위해 텍스트 라벨로 간다.
  - **재생 실패 시 goto 폴백**: 에이전트에는 괜찮지만 사람 안내에서는 실패를 숨기는 것이다. 우리는 StepEvent에 기록하고 tier를 내린다.

### 9-12. 저장 형식
- 버린 것: 큰 graph.json 하나(diff·스트리밍 불편), Parquet(사람이 못 읽음), SQLite에 그래프(재귀 CTE 불편, 결국 networkx로 올림), Neo4j 원본(이미 합의).

### 9-13. 빌더 지침 (관측기 spike `spike/observer/report.md` §10-11에서, rev2)
1. **replay에 Playwright `get_by_role(name=..., exact=True)`를 쓰지 않는다.** Playwright의 role/name 엔진은 Chromium AX와 98.2%만 맞는다(1,472개 표본; text-transform, 링크 안 img alt, `<summary>`, `input[type=color]`, contenteditable에서 갈림) [측정].
2. **locator 해석은 공유 관측기로**: `page.evaluate("(l) => axisObserve.resolve(l)", locator)` (관측기 파일을 먼저 evaluate). 위젯이 쓰는 것과 같은 코드라 "빌더 = 위젯"이 지켜진다. 클릭은 resolve가 준 index의 요소로.
3. **nth는 필수**: 요소의 28.3%는 role + 마스킹한 이름 + within만으로 유일하지 않다(위키백과 문서 43%) [측정]. nth는 AX에 포함된(숨지 않은) 요소끼리, 같은 frame_path + ctx + role + 마스킹 이름 안에서 composed tree 순서로 센다.
4. **element_key는 관측기 `key_src`에서**: `element_key = sha1(key_src)[:12]`, `key_src = ctx|ARIA role(없으면 clickable)|masked name|nth`. CDP의 Chromium 내부 role(`DisclosureTriangle`, `Date`, `ColorWell` 등)로 만들지 않는다. AXIS `page.py`도 ARIA role로 키를 만들게 고치는 패치가 `midterm/patches/page_py_aria_role.patch`에 있다(AXIS 원본에는 아직 적용 안 함).
5. **스냅샷 전 wait-for-stability**: `networkidle`(최대 3초, 롱폴링 페이지는 못 도달하니 상한만), 그 뒤 **DOM 변이가 500 ms 동안 없을 때까지**(MutationObserver: childList/attributes/characterData, subtree), **최대 5초**. 시간 초과면 그대로 찍고 `timed_out`을 기록. 구현: `spike/observer/stability.py` `wait_for_quiet()`. **[미측정]** spike는 정적 로드만 쟀다. 정적 로컬 픽스처에서는 매번 약 0.5초(변이 0)였고, 동적 사이트(SPA, 지연 로드, 캐러셀)에서 이 규칙이 충분한지는 아직 안 쟀다. 캐러셀처럼 계속 변하는 페이지는 늘 5초 상한에 걸릴 것이다 [추론].
6. 운영자 `<script>`(메인 월드) 모드의 프로토타입 오염: 관측기 rev2는 숨긴 about:blank iframe의 깨끗한 realm에서 DOM/CSSOM 함수를 꺼내 쓰고, 스냅샷마다 `integrity {ok, polluted, neutralized, unprotected_polluted}`를 낸다. 빌더도 `integrity.ok=false`인 스냅샷은 지도에 쓰지 않는다.

---

## 10. 팀이 11/1에 확인할 것 (논쟁적인 5개)

| # | 결정 | 추천 | 나중에 바꾸는 비용 |
|---|---|---|---|
| 1 | 관측기 하나(페이지 내 JS, 빌더도 page.evaluate) vs 빌드는 CDP AX / 런타임은 DOM 근사 | **페이지 내 JS 하나**. CDP는 디버그용 | 큼. 모든 지도의 signature/locator를 다시 뽑아야 하고(전 사이트 재빌드), same/uncertain 임계값을 다시 맞춰야 함. 3-5인일 + 11/21 이후면 실험 재실행 |
| 2 | state_id = (url_template, ui_key, variant), 골격 해시는 ID 밖 | **이대로** | 중-큼. ID가 바뀌면 라벨, 평가 정답, 로그의 state 참조가 전부 무효 → ID 변환표가 필요. 11/1 이후 바꾸면 라벨러와 평가 데이터 재작업 |
| 3 | 동작 하나 = Action 하나, 폼은 제자리 type/select + submit.requires | **이대로**, 다단계 마법사만 L | 중. 매크로 엣지로 바꾸면 경로 펼치기, 위젯 단계 표시, StepEvent 단위가 같이 바뀜(2-3인일) |
| 4 | 목표 = State 또는 Action (Label.action_id) | **이대로** | 중-큼. 목표를 State로만 두면 비가역 목표 과업(취소/삭제/결제)이 평가에서 빠짐. 나중에 넣으면 라벨러 출력과 과업 정답 형식을 다시 만들어야 함 |
| 5 | 지도 파일 불변 + 추가 전용 폴더, 런타임 통계는 SQLite, 활성화는 ACTIVE | **이대로** | 작음(지금) → 큼(나중). 런타임이 JSON을 고치게 두면 어느 평가가 어느 지도 상태에서 돌았는지 복원 불가. 나중에 되돌리기 어려움 |

그 밖에 짧게 정할 것: `navigate` 정의(§9-6), 공통 메뉴 링크를 모든 상태에 복제(observed_n=0)할지 vs 전역 행동 테이블(L), url_template 자리표시를 `*`로 통일(현재 site.py와 같음)할지 `{name}`도 허용할지(추천: `*`만).

---

## 11. 실행과 검증 (2026-10-29 실제 실행)

환경: Python 3.11.16, pydantic 2.14.1, networkx 3.6.1, numpy 2.4.6 (scratch venv `~/.hermes/cache/scratch/axis-schema-venv`; hermes venv에는 networkx가 없어서 따로 만듦).

```
python make_demo_shop.py          # maps/demo-shop/v0 다시 생성 + ACTIVE + ids.v0.json(사람용 이름→ID)
python models.py maps/demo-shop/v0   # 로드 + 검증 + 지표 출력
python test_schema.py             # 23개 테스트 (pytest로도 됨, rev3: +6)
python migrate_rev3.py <version_dir> [--activate] [--dry-run]   # rev2 지도 -> <id>-rev3 (§5-8)
```

예시 지도(rev2): 상태 7(홈, 검색 결과, 상품, 내 계정, 내 주문, 주문 상세, 주문 상세+취소 확인 모달), 행동 13(type 1, select 1, submit 2, click 9), 라벨 26(ko capability 23 + action_hint 2 + en 1), 가짜 임베딩 26×64(`hash-bow-64`, 실제 모델 아님. 파일 형식 확인용). 홈의 추천 영역이 volatile이고, 그 자리는 collection_item 행동 `open_recommended` 하나다.

`test_schema.py` 결과 요약 (rev2 재실행, 17/17 통과):
- 로드+그래프 0.9 ms, 노드 7 / 엣지 11 (dst 모름 2개는 엣지에서 빠지고 `G.graph["unknown_dst_actions"]`에), 오류 0, 경고 0
- unknown_dst_rate 0.1538 (2/13: not_executed_risky 1, off_site 1), transition 기준 0.1818, 도달 7/7, is_dag False. collection_item 행동 3, volatile 영역이 있는 상태 1, stability 있는 행동 5
- 홈→주문 상세: `orders_from_header, view_order` (마지막 단계 slot=order_row)
- 홈→내 주문 k=3: `[orders_from_header]`, `[account_from_header, orders_from_sidenav]` (대안 경로)
- 재경로 내 계정→주문 상세: `orders_from_sidenav, view_order`
- 홈→상품: `type_query(prereq, slot=query), submit_search, open_product`
- 홈→주문 취소 확정(목표=행동): `orders_from_header, view_order, open_cancel, confirm_cancel`, ends_irreversible=True, 마지막 dst=None
- 진입점 커버리지 예시 2/3
- 깨진 지도: `E_CONTENT_HASH, E_COUNTS, E_DANGLING_DST, E_DUP_ACTION` 검출. dst null+사유 없음 → value_error, param_slot에 `value` → extra_forbidden
- 노이즈 파생 `v0-noise-ed20-s7`(parent=v0): 행동 13→11, 오류 0, 경고 1(라벨 수 부족. rev1에서 나던 "상품 상태 도달 불가"는 추천 슬롯 경로가 생겨서 이번 seed에서는 안 남)
- SQLite: 세션 1 + 스텝 2 기록/집계 확인
- 합성 2,000 상태 / 15,000 행동(6.8 MB JSONL): 로드 361 ms, networkx 21 ms, 검증 303 ms, k=3 경로 17 ms (rev1 측정, rev2에서 다시 안 잼)
- (rev2) 홈→상품 경로는 여전히 `type_query → submit_search → open_product`(비용 2)이고 추천 슬롯(비용 1+2=3)은 대안으로만 쓰인다
- (rev2) where_am_i: 추천 영역만 바뀐 홈 관측 → volatile 무시하면 `same`(by parts, Jaccard 1.0), 무시 안 하면 `different`(Jaccard 0.5, differing_parts = 추천 영역)
- (rev2) `W_VOLATILE_CONCRETE`: volatile 영역 안 구체 행동 seen 2/5 → 경고 1, 5/5 → 없음, collection_item → 없음. `Stability(seen > loads)`는 로드 거부
- (rev2) 재빌드 안정성 시뮬레이션(추천 영역이 매 로드 40개 중 6개를 무작위로 보여 줌, 빌드 2회): 접기 없이 1회 로드 빌드 → action Jaccard **0.5**(18 vs 18 행동, 추천 링크 6개씩 전부 다름), 5회 로드 + 임계값 0.8 접기 → action Jaccard **1.0**(13 vs 13), v0 대비도 1.0, state Jaccard 둘 다 1.0, dst 일치 1.0
- (rev2) 관측기 피드 픽스처 실측(5회 로드)은 `spike/observer/report.md` rev2 절
- (rev3, 2026-11-06 재실행 23/23) 예시 지도: schema_rev None, 오류/경고 0, unknown_dst_rate_excl_offsite 0.0833 (1/12), coverage_loss 0/0. hover 상태(`hover:link:Products`)는 hover 항목 없는 관측에서도 후보가 되고, 메뉴 열린 signature면 hover 상태가 same 1.0으로 1등, 기본 상태 uncertain 0.625. 새 경고 4개는 나쁜 예에서 1개씩, 좋은 예에서 0. content_signature 로그인 `89fdb9` / 회원가입 `f706b8`
- (rev3) 변환: mini-admin `new_tab` 13, `inferred_inplace` 16, self-loop note 5 / govuk `inferred_inplace` 18. 두 버전 다 오류 0, 경고는 옛 버전과 같음

---

## 12. 열린 문제

- page.py의 element key는 Chromium 원래 role로 해시한다(실제로 걸린 것: `DisclosureTriangle`, `Date`, `ColorWell`). ARIA role로 바꾸는 패치는 `midterm/patches/page_py_aria_role.patch`(AXIS 테스트 27/27, 10/10 통과). **AXIS 원본에는 아직 적용 안 함** — 적용 여부는 이율원 결정.
- 관측기 role/name 일치율은 spike에서 쟀다(50페이지, recall 99.7%, 이름 99.9%). 팀 대상 사이트 20페이지 측정과 signature 임계값(0.85/0.60) 재조정은 아직.
- (rev2) volatile 영역 안에서 같은 이름이 항목마다 반복되는 요소(`Save`, `Vote`, `Yes/No`)는 nth 때문에 "안정"으로 보인다(§2.2 알려진 구멍). 보조 규칙이 필요하다.
- (rev2) 영역 이름 자체가 로드마다 바뀌면("Recommended for 홍길동") 영역 키가 흔들려 volatile 판정이 안 된다. 40자 넘는 이름은 role만 쓰지만 짧은 개인화 이름은 남는다 [추론, 미측정].
- (rev2) 관측기 골격 특징은 목록 안에서 이름·개수를 무시해서, 항목 이름·가격·순서만 바뀌는 피드에서는 volatile을 안 빼도 특징 Jaccard가 1.0이다(최종 실행 4쌍 모두). 이 경우 volatile을 빼는 효과는 parts 일치(=`same` by parts)로 나타나고, Jaccard 차이는 카드 종류(역할 구조)가 바뀌는 피드에서만 난다(spike `?mixed=1` 최종 실행: 0.7576(uncertain), 1.0, 1.0, 0.9394. 무작위라 실행마다 다름).
- (rev2) wait-for-stability 규칙(§9-13)은 동적 사이트에서 안 쟀다.
- (rev3) variant 규칙은 내용 서명(폼 칸)으로 바꿨고(§3) 빌더가 구현한다(`content_signature`는 models에 있음). 옛 지도는 변환으로 다시 가르지 않는다. 폼 칸이 같은데 다른 화면(소개 vs 약관처럼 칸 없는 화면들, 결과가 0개인 목록 vs 있는 목록)은 여전히 한 State다(의도). 내용 서명이 진짜 화면 차이를 놓치는 사례는 아직 안 쟀다 [추론].
- (rev3) hover 상태의 런타임 일치: 위젯 관측기는 hover 항목을 안 내므로 where_am_i는 hover 상태와 기본 상태를 둘 다 후보로 두고 signature로 고른다. 펼친 메뉴가 signature에서 작게 보이면(메뉴 항목이 적으면) 둘이 같은 점수로 나와 순위가 흔들릴 수 있다 [추론, 미측정]. 관측기가 `:hover` 상태를 직접 내는 것은 안 함.
- 공통 메뉴 링크를 모든 상태에 복제하면 행동 수가 상태 수 × 메뉴 수로 는다(500×30=15,000; 위 벤치 규모라 성능은 문제 없음). 대신 replay 표본이 메뉴 링크로 쏠리지 않게 층화 추출해야 한다.
- 실제 빌더 산출물, replay 게이트, 실제 임베딩 모델, 위젯 쪽 locator 해석기는 이 문서 범위 밖이라 아직 아무것도 안 돌려 봤다.
