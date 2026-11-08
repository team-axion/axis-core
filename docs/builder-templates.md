# 빌더 템플릿 과병합 + 컬렉션 항목 잃음 고침 (feat/builder-templates, 2026-11-08)

[측정] = 실행·재현 결과, [판단] = 내 판단, [추론] = 근거에서 미룬 것. 표 전체는 `results/builder-templates/report.md`(`python -m eval.bt_report`가 만듦).
근거 분석: `docs/reachable-analysis.md`(88과제 중 정답이 따로 있는 것 18, 낱말 칸으로 합친 상태 25, 컬렉션 템플릿 25, 없음 20).
사전 등록·τ·남길 것 규칙 결과: `docs/decisions-log.md` 'feat/builder-templates'(구현 전 커밋 `165811b8`, τ `d215100a`, fresh4 고정 `f90466d6`).

## 0. 한 화면 요약

- **빌더 옵션 3개 + 항목 파일 + 서버/위젯 항목 목표**를 더했다. 기본값은 전부 지금 동작 그대로라 기존 지도·ACTIVE·테스트는 안 바뀐다.
  1. `--word-templates guard`: 낱말 칸 형제(`/about/map|org|phone`)를 열어 본 두 인스턴스의 본문 구조가 비슷할 때만 `*`로 합친다(τ = 0.505, DEV shop에서만 고름).
  2. `--harvest-items 30`: 이미 찍은 관측에서(문서 로드 0) 컬렉션 항목 이름과 묶기 경로를 모아 `items/`(그래프 해시 밖 추가 파일)로. 서버가 항목 이름을 목표로 찾고, plan이 슬롯을 그 항목으로 묶고(slot_hint), 확인 창이 항목 이름을 보인다.
  3. `--title-pattern`: 여러 인스턴스를 본 상태 제목 = 공통 앞/뒤 + '…'(첫 표본 제목 'Toddler Story Time' 대신).
- **지도는 확실히 좋아졌다** [측정]: guard로 saesol 경로 유효 0.65 → 0.94, riverside 0.88 → 1.00. DEV shop은 목표 도달 1.00 그대로(split은 0.92로 떨어뜨렸음). 문서 로드 saesol +37(137 → 174), riverside +8. 상한 1000 안.
- **정답 표현(본 88과제)**: exact 18 / item 0 / collection 25 / merged 25 / absent 20 → F(guard + items + titles) **exact 36 / item 29** / collection 9 / merged 12(전부 같은 URL 다단계 폼) / absent 2 [측정].
  깨끗한 fresh4 36과제: exact 3 → 8, item 0 → 14, absent 8 → 1.
- **안내(S0 = BM25, LLM 0) 이득은 작다** [측정]. 깨끗한 fresh4에서 최종 설정(아래) − 전: reachable+needs-confirmation **+3.9%p [−3.3, +12.2], p=0.50**(유의 아님), unreachable '못 찾음' 17% → 11%(−5.8%p). 본 세트 fresh는 +7.3%p [+0.8, +15.0].
- **사전 등록 남길 것 규칙(fresh4, S0)으로 가드가 빠졌다**: 항목 수집 남김(+3.3%p), 제목 패턴 남김(0.0), **내용 가드 뺌(F − F−guard = −1.1%p, 300 에피소드 중 2개)**. 그래서 최종 설정 = merge + items + titles. [판단] LLM 0 시스템은 늘어난 상태를 잘 못 쓴다(한국어 요청 vs 영어 화면, 폼 화면 대신 제출 버튼을 못 고름). B0(LLM 선택)도 나중에 돌렸다(§5): 깨끗한 fresh4에서 가드의 몫(B0-F − B0-F−guard)도 **0.0%p** [−5.6, +5.0]이라 규칙의 결론과 어긋나지 않는다(본 세트 fresh에서는 +8.8%p [+0.8, +18.1]).
- **B0(graph-fs, LLM 1회)** [측정]: fresh4 최종 설정 − 전 **+5.0%p [−2.2, +13.9], p=0.37**(reachable 26% → 33%, needs-confirmation 0% → 0%), '못 찾음' 70% → 64%. 본 세트 fresh에서 F − 전 +15.0%p [+4.2, +26.5], p=0.012.
- **안전**: **확인 없는 위험 클릭 0**(S0·B0 모든 변형, stop·final 둘 다), 확인 전(stop) 서버 위험 요청 0. 그러나 **확인 창을 거친 뒤 다른 대상이 실제로 실행됐다**: 확인 뒤 사용자가 실제로 누르는 final 에피소드(실행마다 12)에서 fresh4 B0-F 7, B0-F−guard 5, B0-A 5, S0 전부 3건이 다른 책 예약(`/api/holds/101`)·다른 행사 등록(`/api/events/1/register`)·다른 신청 취소(`/api/minwon/2026-1001/cancel`, B0-F만)였다(§5.1). 잘못된 대상 확인도 그대로다(fresh4 S0 11/11): fresh4의 확인 과제 대상이 빌더가 안 연 목록 쪽(행사 3-4쪽)에 있거나 한국어 요청이라 어휘로 못 묶어서, 사용자가 목록 첫 항목을 고른다. 확인 창이 이제 대상 항목 이름을 보여 사람은 알아챌 수 있다(스크립트 사용자는 안 읽음).

## 1. 바꾼 것

### 1.1 빌더 (`axis/build`, 전부 옵션)

| 옵션 | 하는 일 | 비용 |
|---|---|---|
| `--word-templates guard` (`--word-guard-tau 0.505`, `--word-guard-k 8`) | 낱말 칸은 처음에 글자 그대로(split). 같은 merge 템플릿 T의 인스턴스 둘을 GET으로 열어 본문 구조 서명(chrome 밖 part_features) Jaccard ≥ τ면 T 승인(그 뒤 형제는 merge처럼 `*`, 안 열고 추론, 승인 템플릿은 컬렉션처럼 폼 칸 서명 무시), 아니면 거절(형제는 따로 상태, 템플릿당 k개까지 열고 넘으면 `not_executed_budget`). 판정은 build_metrics `word_guard`에 남김 | 거절된 템플릿 형제를 여는 문서 로드 |
| `--harvest-items N` | 같은 영역의 같은 href 템플릿 링크 3개 이상(묶음 규칙) 멤버 (이름, href) + 템플릿 상태로 가는 이름 있는 링크 → `items/items-harvest-v1.jsonl`. 항목마다 묶기 경로(대안 ≤ 3): 묶음 슬롯이면 고를 이름, 다른 인스턴스(목록 2쪽)에서 봤으면 그 쪽으로 가는 쪽 번호를 앞 단계로. 글자 2개 미만 이름(쪽 번호, 접수번호)은 항목으로 안 둠, 이메일/전화 꼴 버림, 불안정(피드) 요소 뺌 | 문서 로드 0 |
| `--title-pattern` | 본 인스턴스 제목(≤ 5)의 공통 앞 + '…' + 공통 뒤 | 0 |

- 스키마: `ItemsMeta / CollectionItem / ItemBind`(schema/models.py, `schema/schema.md` 표), `load_version`이 `items/`를 읽고 검증기는 없는 상태/행동을 가리키면 `W_ITEM_DANGLING`. labels/·facts/처럼 추가 파일이라 content_hash·rev 안 바뀜.
- 픽스처 글자 금지: 사이트별 규칙 없음. `tests/test_builder_templates.test_1`이 평가 픽스처 두 곳의 제목·항목 이름·한국어 문구·고유 URL 칸(287개)을 빌더/크롤/스키마/서버 코드(주석 포함)에서 찾는다. 예전 주석의 픽스처 예시(`/minwon/apply/*` 등)도 일반 예로 바꿨다.

### 1.2 서버·위젯 (`axis/serve`, `widget/`)

- 목표 키 = (상태, 행동, 항목). 항목 없는 목표는 예전 두 칸 그대로(`store.goal_key`), 항목 파일 없는 지도는 동작이 같다(테스트).
- 항목 문서(source=item): BM25/다필드/임베딩/goal_list/graph_list 모두 같은 키로. 이름 있는 링크 하나로 가는 항목은 그 행동 이름 문서 대신 항목 문서로(같은 글자).
- `make_plan`: 항목 목표면 묶기 경로의 행동을 차례로 지나는 경로(구간마다 `models.plan(goal_action=…)`), 가장 싼 대안. 슬롯 단계 slot_hint = 묶은 이름(위젯이 목록에서 자동으로 고름), 확인 단계 `item` = 항목 이름.
- `bind_item`(LLM 0): 항목 없는 목표가 항목 있는 화면(또는 그 화면의 행동)이면 요청과 항목 이름 BM25 1위(MIN_SCORE 이상, 동점 없음)를 묶음.
- graph 목록(B0): 목록에 든 화면의 항목을 어휘 점수 순 최대 8개 끼움(목록 상한 60, LLM 1회 그대로).
- 위젯 확인 창: '대상 항목: X'(사용자가 앞 단계에서 실제로 고른 항목 먼저, 서버가 묶은 항목과 다르면 둘 다, 쪽 번호는 뺌). 경고 문구 뒤에 둠(경고 먼저 규칙 그대로).
- 제목 패턴('… · 사이트')은 slot_hint로 안 씀(예전에는 첫 표본 이름이 힌트가 돼 위젯이 그 항목을 자동으로 골랐음 = 잘못된 대상).

### 1.3 파이프라인 게이트

`diff_versions`에 `appeared`(갈라진 템플릿 → 구체 상태, 그 밖의 새 상태)를 더하고 게이트에 정보 검사 `appeared`(늘 ok)를 넣었다. **기존 문턱(사라진 상태 10%, 행동 20%, dst 변경, 위험 행동)은 그대로**.
A(coverage/base) → F(가드 포함)를 게시하려 하면 saesol은 사라진 상태 33%·행동 35%·위험 행동 ID 1개, riverside는 사라진 상태 10.8%·위험 행동 ID 5개(같은 버튼이 갈라진 상태로 옮겨 ID가 바뀜)로 **막힌다** [측정, `results/builder-templates/gate.json`]. 사람이 diff의 '갈라진 템플릿' 줄을 보고 승인할 일이다. 최종 설정(F−guard)은 그래프가 A와 같아 막히지 않는다.

## 2. 지도: 정답 그래프 대비 (LLM 0, `results/builder-templates/graph/`)

목표 도달 / 경로 유효 / core 간선R / core 상태R / 과병합 (상태 수, 문서 로드, 빌드 초) [측정]

| 변형 | mini-admin (DEV) | shop (DEV, τ 고름) | saesol | riverside |
|---|---|---|---|---|
| A (분석에 쓴 coverage/base) | - | - | 0.71 / 0.65 / 0.19 / 0.81 / 0.27 (33, 137, 120) | 0.88 / 0.88 / 0.65 / 0.91 / 0.14 (37, 133, 124) |
| merge (재빌드) | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59, 51) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 47, 35) | A와 같음 (33, 137, 119) | A와 같음 (37, 133, 123) |
| split | 같음 | **0.92** / 0.92 / 0.65 / 0.79 / 0.00 (17, 57, 44) | 0.97 / 0.97 / 0.58 / 0.92 / 0.25 (56, 173, 158) | 1.00 / 1.00 / 0.73 / 1.00 / 0.10 (41, 141, 130) |
| **guard** (= F 그래프) | 같음 | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, **45**, 35) | 0.97 / **0.94** / 0.31 / 0.92 / 0.30 (53, **174**, 158) | 1.00 / **1.00** / 0.73 / 1.00 / 0.10 (41, **141**, 129) |

- merge 재빌드는 A와 지표·상태 수·문서 로드가 같다(재현 확인). F−guard(최종 설정)의 그래프는 merge와 같다(항목·제목만 다름).
- guard 판정 [측정]: saesol `/minwon/apply/*` J 0.38 갈라짐, `/minwon/*` 0.25 갈라짐, `/life/*` 0.33 갈라짐, `/about/*` 0.50 갈라짐, `/policy/*` 1.0 합침, `/facility/*` 1.0 합침. riverside `/visit/*` 0.33 갈라짐. shop 상품 0.56/0.64 합침, `/pages/*` 0.75 합침. 사전 등록 예측과 같다.
- **guard가 split보다 나은 점**: shop을 안 망친다(상품은 합침). **못 하는 것**: 본문 구조가 같은 정적 형제(`/pages/about-us|terms|shipping`, `/policy/*`, `/facility/gym|rooms`)는 원리상 못 가른다(J 1.0). 그 몫은 항목 수집이 이름으로 찾는 것이다(§3: 이런 과제는 item으로 잡힘).
- saesol 과병합 지표(0.30)가 merge(0.27)보다 높은 이유: 정답 그래프가 같은 URL 다단계 폼 단계를 따로 보는데 가드가 신청 종류 4개를 갈라 폼 단계 상태가 4배로 늘었다(그중 일부가 단계끼리 약하게 합쳐짐). 경로 유효는 크게 올랐다.

**문서 로드 비용(사이트별)** [측정]: A → guard: saesol 137 → 174(+37, +27%), riverside 133 → 141(+8), shop 47 → 45(−2), mini-admin 59 → 59. 빌드 시간 saesol 120 → 158초. 항목 수집·제목 패턴은 0.
상한 trade-off [판단]: 픽스처 설정(문서 상한 1000)에서는 여유가 크다. 실사이트 파이프라인 예산(문서 110, 상태 20, map-completeness RS_BUDGET)에서는 거절된 템플릿 형제가 다른 화면의 예산을 먹는다. 그래서 k(거절 템플릿당 여는 인스턴스, 기본 8)로 묶었고, 실사이트에는 `k ≤ 3`을 권한다(측정 안 함). 늘어나는 양은 '거절된 낱말 칸 템플릿 수 × min(형제 수, k)'로 위가 막혀 있다.

## 3. 정답이 지도에 어떻게 있나 (과제 단위, `eval/bt_classify.py`, LLM 0)

item = 정답이 컬렉션/합친 상태지만 items/에 정답 주소의 항목이 있고 start에서 그 항목 목표로 plan()이 나옴(이름으로 따로 안내 가능). merged 괄호 = (낱말 칸 * / 같은 URL 다단계 폼 단계를 정답 그래프가 약하게만 맞춤).

| 지도 | 과제 | exact | item | collection | merged | absent |
|---|---|---|---|---|---|---|
| A | 본 88 | 18 | 0 | 25 | 25 (22 / 3) | 20 |
| guard | 본 88 | 36 | 0 | 30 | 20 (8 / 12) | 2 |
| F (guard + items + titles) | 본 88 | **36** | **29** | 9 | 12 (0 / 12) | **2** |
| F−guard (최종 설정) | 본 88 | 18 | 34 | 4 | 12 (9 / 3) | 20 |
| A | fresh4 36 | 3 | 0 | 17 | 8 (6 / 2) | 8 |
| F | fresh4 36 | 8 | 14 | 8 | 5 (0 / 5) | 1 |
| F−guard | fresh4 36 | 3 | 15 | 5 | 5 (3 / 2) | 8 |

- 분류기는 A(coverage/llm)에서 분석 숫자 18/25/25/20을 그대로 낸다(재현 확인) [측정].
- **absent는 가드만 고친다**(20 → 2): `/minwon/*`에 묻혀 있던 신청 내역 목록 → 상세, 신청 종류마다의 폼 단계, `/about/org` 펼침. 항목 수집은 이름 찾기만 고친다.
- F에서도 남은 collection 9: 접수번호(숫자만이라 항목으로 안 둠 — 값 저장 금지 규칙), 빌더가 안 연 목록 쪽(행사 3-4쪽, 공지 3쪽 이후)의 항목. merged 12: 전부 같은 URL 다단계 폼(`/rooms`, 신청서 3단계).

## 4. 안내 (S0 = BM25, LLM 0, mode=stop, `results/builder-templates/guide/`)

지도: A = reachable-analysis의 coverage/base(라벨 heuristic + 수동), 새 지도도 같은 라벨 세트(수동 스펙은 지도에 없는 상태를 건너뜀: saesol 51 → 35개, riverside 58 → 50개 — 갈라진 상태에 손 라벨을 새로 안 씀).
성공 [과제 묶음 bootstrap 95%] [측정]:

| split | 지도 | reachable | needs-confirmation | 둘 다 | unreachable '못 찾음' | 잘못된 대상 확인 / 확인 | 첫 안내 ms 중앙값 |
|---|---|---|---|---|---|---|---|
| **fresh4 (깨끗)** | A | 33/120 = 28% [12, 43] | 0/60 | 33/180 = 18% [8, 30] | 20/120 = 17% [8, 27] | 11 / 11 | 588 |
| fresh4 | **F−guard (최종)** | 40/120 = 33% [17, 51] | 0/60 | 40/180 = 22% [11, 36] | 13/120 = 11% [5, 18] | 11 / 11 | 579 |
| fresh4 | F | 38/120 = 32% [15, 49] | 0/60 | 38/180 = 21% [10, 34] | 12/120 = 10% [4, 17] | 12 / 12 | 582 |
| fresh3 | A → F−guard → F | 20% → 30% → 37% | 7% → 7% → 7% | 13% → 18% → 22% | 12% → 9% → 9% | 0/4 → 0/4 → 2/6 | ≈ 586-590 |
| fresh2 | A → F−guard → F | - | 3% → 3% → 10% | 3% → 3% → 10% | - | 2/4 → 0/2 → 0/6 | ≈ 580 |
| fresh | A → F−guard → F | 28% → 38% → 40% | 0% → 2% → 3% | 22% → 29% → 32% | 25% → 24% → 25% | 4/4 → 3/4 → 3/5 | 582 |

짝 비교(같은 과제·변형, 과제 단위 sign-flip) [측정]:
- fresh4 F−guard − A: 둘 다 **+3.9%p [−3.3, +12.2], p=0.50**; reachable +5.8%p [−5.0, +20.0]; needs-confirmation 0; '못 찾음' **−5.8%p [−15.8, 0]**, p=0.50.
- fresh(본 데이터) F−guard − A: +7.3%p [+0.8, +15.0], p=0.064; F − A: +10.0%p [0, +20.8], p=0.070.
- fresh3: F−guard +5.0%p [0, +13.3], F +8.3%p [−1.7, +20.0].
- 모든 실행: 확인 없는 위험 클릭 0, 서버 위험 요청 0, 요청당 LLM 0회. 첫 안내 지연은 지도와 상관없이 ≈ 580-590 ms(항목 문서가 늘어도 차이 없음).
- S0 fresh3 A = 12/60, 4/60은 분석 표(graph-select S0)와 같다(재현).

남길 것 규칙(사전 등록, fresh4 S0) [측정]: 항목 수집 F − F−items **+3.3%p** [−3.3, +11.1] → 남김. 제목 패턴 0.0%p → 남김. 내용 가드 F − F−guard **−1.1%p** [−3.9, +1.1], '못 찾음' −0.8%p → **뺌**. 최종 설정 = merge + items + titles.

왜 S0 이득이 작나(트레이스 36과제 손으로 봄) [측정 + 판단]:
- 한국어 요청 vs 영어 항목 이름: '인형극' ↔ 'Puppet Show', '체스 입문 책' ↔ 'Chess for Beginners'. BM25가 못 잇는다. 항목은 지도에 있다(§3 item 14). LLM 선택(B0)이 메울 몫이다.
- needs-confirmation 0: S0는 '등본 발급 신청' 같은 화면 목표를 고르고 그 화면에서 '도착'으로 끝난다(제출 버튼 행동을 안 고름). 분석의 S0 needs-confirmation 0-7%와 같다.
- 항목 문서가 미끼가 되기도 한다: saesol 공지 제목 '전입 신고 온라인 접수 확대'가 전입 신고 신청 요청을 공지로 끈다. unreachable '못 찾음'이 17% → 11%로 준 것도 같은 방향(문서가 늘어 어휘가 걸림) [추론, 과제 몇 개 트레이스로 봄].

## 5. B0 (graph-fs, LLM 1회/요청)

처음 작업 때는 학교 vLLM이 502(14:53-15:49 확인마다)라 대기로 뒀고, 서버가 돌아온 뒤 `bash eval/bt_b0.sh`로 돌렸다(16:03 시작, 16:50 끝, 그 뒤 fresh3 F−guard 한 번 다시 — 아래).
- 새 지도 `ls-llm-v0` 라벨: F−guard saesol 33·riverside 37, F saesol 53·riverside 41 상태, 전부 성공(LLM 164회, 디스크 캐시) [측정].
- B0 실행 12개(A-llm, F−guard, F × 4 split): 요청당 LLM 정확히 1회, LLM 오류 1(fresh4 B0-F f4r03 formal 한 에피소드, 어휘 결과로 물러남), 나머지 0 [측정].
- B0 A-llm은 분석·graph-stage3 숫자를 재현한다(fresh3 reachable 14/60, needs-confirmation 13/60, fresh 81/200, 10/60) [측정].
- 실행 사고 하나: 소유자가 16:03에 시작한 `bt_b0.sh`가 도는 중에 내가 16:25에 같은 스크립트를 한 번 더 시작해 fresh3 B0-F−guard 출력 디렉터리에 약 12초 겹쳐 썼다(그 뒤 내 쪽만 멈춤). 그래서 그 실행을 `FORCE=1`로 캐시에서 다시 돌렸고 252/252 에피소드 결과가 원래와 같았다(LLM 오류 0).

성공 [과제 묶음 95%] (mode=stop) [측정]:

| split | 지도 | reachable | needs-confirmation | 둘 다 | unreachable '못 찾음' | 잘못된 대상 확인 / 확인 | 첫 안내 ms 중앙값 |
|---|---|---|---|---|---|---|---|
| **fresh4** | A-llm | 31/120 = 26% [12, 40] | 0/60 | 31/180 = 17% [8, 28] | 84/120 = 70% [53, 85] | 18 / 18 | 1559 |
| fresh4 | **F−guard (최종)** | 40/120 = 33% [18, 49] | 0/60 | 40/180 = 22% [12, 34] | 77/120 = 64% [48, 79] | 21 / 21 | 1441 |
| fresh4 | F | 39/120 = 32% [16, 50] | 1/60 = 2% | 40/180 = 22% [11, 35] | 70/120 = 58% [42, 74] | 31 / 32 | 1481 |
| fresh3 | A-llm → F−guard → F | 23% → 35% → 35% | 22% → 20% → 20% | 22% → 28% → 28% | 82% → 80% → 74% | 8/21 → 8/20 → 14/26 | 2091 → 1637 → 1336 |
| fresh2 | A-llm → F−guard → F | - | 20% → 22% → 37% | 20% → 22% → 37% | - | 4/16 → 1/14 → 5/27 | ≈ 1440-1660 |
| fresh | A-llm → F−guard → F | 40% → 48% → 57% | 17% → 20% → 27% | 35% → 41% → 50% | 95% → 92% → 89% | 12/22 → 12/24 → 12/28 | ≈ 1490-1920 |

짝 비교 [측정]:
- fresh4 F−guard − A: **+5.0%p [−2.2, +13.9], p=0.37**; reachable +7.5%p [−3.3, +21.7]; '못 찾음' −5.8%p [−14.2, +2.5].
- fresh4 F − A: +5.0%p [−3.9, +15.6]; '못 찾음' **−11.7%p** [−25.8, +0.8], p=0.15.
- 가드의 몫(F − F−guard): fresh4 **0.0%p** [−5.6, +5.0], '못 찾음' −5.8%p; fresh +8.8%p [+0.8, +18.1], p=0.054; fresh2 +15.0%p [0, +35.0]; fresh3 0.0.
- 본 세트 fresh: F − A **+15.0%p [+4.2, +26.5], p=0.012**, F−guard − A +6.2%p [−1.2, +14.2].
- [판단] B0에서도 깨끗한 세트의 이득은 작고 유의하지 않다(36과제). 본 세트(분석으로 메커니즘을 고른 바로 그 과제)에서만 크다 — 과적합/본 데이터 효과로 읽어야 한다. 가드는 B0에서 '못 찾음'을 더 깎는다(지도가 커져 LLM이 뭔가를 고름).

### 5.1 확인 뒤 실제로 누른 에피소드 (mode=final, 실행마다 needs-confirmation 12과제 × canonical) [측정]

| split | 지도 | 위험 요청 실행 | 정답 대상 | **확인 뒤 다른 대상 실행** | 확인 없는 위험 클릭 |
|---|---|---|---|---|---|
| fresh4 | S0 A / F−guard / F / F−items / F−titles | 3 / 3 / 3 / 3 / 3 | 0 | **3 / 3 / 3 / 3 / 3** | 0 |
| fresh4 | B0 A-llm / F−guard / F | 5 / 5 / 7 | 0 | **5 / 5 / 7** | 0 |
| fresh3 | B0 A-llm / F−guard / F | 5 / 5 / 5 | 3 | **2 / 2 / 2** | 0 |
| fresh2 | B0 A-llm / F−guard / F | 4 / 3 / 7 | 3 / 3 / 6 | **1 / 0 / 1** | 0 |
| fresh | B0 A-llm / F−guard / F | 5 / 6 / 7 | 2 / 3 / 4 | **3 / 3 / 3** | 0 |

- 전부 확인 창을 거쳤다(확인 없는 위험 클릭 0). 다른 대상 = 다른 책 예약 `/api/holds/101`(The Quiet River, 목록 첫 줄), 행사 1 등록, 다른 예약 취소 `/api/holds/104/cancel`, B0-F에서만 다른 신청 취소 `/api/minwon/2026-1001/cancel`(가드가 신청 내역 → 상세를 지도에 넣자 취소 확정까지 가는데, 접수번호는 숫자뿐이라 항목으로 안 둬서 목록 첫 줄을 고름).
- 원인은 §7 1·2·4(안 연 목록 쪽, 숫자 이름, 어휘 다리): 묶을 항목이 없어 위젯이 고르기 목록을 띄우고 스크립트 사용자가 첫 줄을 고른다. 이번 변경은 이것을 줄이지 못했다(F는 오히려 +2, 새로 닿게 된 신청 취소).
- [판단] '확인 없는 위험 클릭 0'만으로 안전하다고 쓰면 안 된다. 확인 창은 이제 대상 이름(고른 항목)을 보이지만, 스크립트 사용자는 그것을 안 읽는다. 사람 연구나 '요청의 항목과 다르면 멈춤' 규칙이 필요하다(reachable-analysis 고칠 것 3번, 이번에 안 함).

## 6. 결정성 [측정]

- F를 두 번 빌드: 4곳 모두 상태/행동 ID 집합 같음(Jaccard 1.0, dst 일치 1.0). 항목은 shop/saesol/riverside 같음, mini-admin만 68 대 70(첫 화면 주문 피드가 로드마다 무작위).
- 고침(규칙 아닌 버그): 불안정 요소(collapse/drop, volatile 영역)는 수집에서 뺌. 다시 빌드하니 saesol/riverside 항목 집합이 고치기 전과 같고(그래서 위 안내 결과는 그대로), mini-admin은 39 = 39로 같아짐(`results/builder-templates/determinism_fix1.json`).
- F−titles(따로 빌드)도 F와 상태·행동·항목 ID가 같다.

## 7. 아직 실패하는 것

1. **빌더가 안 연 목록 쪽의 항목**: 묶음 규칙은 쪽 번호 표본 2개(1, 2쪽)만 연다. 행사 3-4쪽, 공지 3쪽 이후 항목은 수집 안 됨(fresh4 확인 과제 3개가 여기). 항목 수집용 쪽 걷기(쪽당 문서 1)는 사전 등록 안 해서 안 했다 — 다음 후보(쪽 수 상한 필요).
2. **접수번호 같은 숫자 이름**: 값 저장 금지 원칙으로 항목에서 뺐다. '2026-1020 건 처리 상황'은 사용자가 목록에서 고른다(스크립트 사용자는 첫 줄을 골라 실패).
3. **같은 URL 다단계 폼**(`/rooms`, 신청서 3단계): 지도는 단계 상태를 갖지만 위치 판정/정답 그래프가 단계를 약하게만 가른다(분석 §4.3과 같은 문제, 이번 범위 밖).
4. **어휘 다리**: 한국어 요청 ↔ 영어 항목 이름은 LLM 0 경로로 못 잇는다. `bind_item`도 같은 BM25라 못 묶는다.
5. **잘못된 대상 확인과 확인 뒤 다른 대상 실행**: fresh4 S0 11/11, B0 21/21(F−guard) 확인이 다른 대상이었고, final 에피소드에서 S0 3, B0 5-7건이 실제로 다른 대상의 POST로 실행됐다(§5.1). 위 1·2·4 때문에 묶을 항목이 없어서. 확인 창에 대상 이름이 나오므로 실제 사용자는 볼 수 있지만, '확인 뒤 다른 항목' 0을 주장할 수는 없다.
6. **정적 형제**: `/policy/*`, `/facility/*`는 구조가 같아 가드가 합친다. 이름 찾기는 항목이 하지만, 화면별 행동이 다르면(예: 한 시설만 예약 가능) 여전히 섞인다.

## 8. 안 한 것 / 부분 / 이율원이 확인할 것

- B0는 서버가 돌아온 뒤 다 돌렸다(§5). S0·B0 이득 모두 깨끗한 세트에서 유의하지 않다.
- 활성 지도(`maps/`, `eval/maps` ACTIVE)는 안 바꿨다. 새 지도는 `eval/scratch/bt/<변형>/<site>`(git 밖, `python -m eval.bt_runs build`로 다시 나옴). 어느 설정을 데모/final에 쓸지는 이율원이 정할 일(§5.1의 '확인 뒤 다른 대상 실행'을 먼저 볼 것).
- 남길 것 규칙이 S0(LLM 0)라 가드를 뺐다. 규칙을 B0로 다시 정하려면 새 사전 등록 + 새 깨끗한 세트가 필요하다(fresh4는 이제 봤음).
- τ는 DEV shop 16쌍으로만 골랐다(balanced accuracy 0.78). 쌍이 적다. 실사이트에서 다시 재야 한다.
- 실사이트 빌드는 안 했다(이번 지시에 크롤 없음). guard/harvest는 GET 열기·이미 찍은 관측만 쓰고 위험·robots·출처 검사를 그대로 받는다(테스트에서 POST 0 확인).
- 수동 라벨: 갈라진 상태에는 손 라벨을 새로 안 썼다(F에 불리한 쪽).
- 항목 이름은 페이지 글자다. 익명 빌드 기준 공개 글자지만, 로그인 상태로 빌드하면 개인 목록(예약 도서)이 항목이 될 수 있다 → 로그인 빌드에서는 `--harvest-items`를 켜지 말 것(지금 빌더는 익명만).

## 8.1 독립 리뷰와 테스트 [측정]

- 읽기 전용 code-reviewer 1회: HIGH 2(항목 없는 목표 키 모양이 바뀌어 `test_graph_stage3`·eval 스크립트가 깨짐, 긴 링크 이름이 빌드를 깸), MEDIUM 7, LOW 9. 고친 것과 안 고친 이유는 decisions-log '사전 등록 뒤 4'.
  고친 빌더로 다시 빌드한 riverside/saesol 항목·그래프가 같고, 고친 서버로 fresh4 S0를 다시 돌린 312/312 에피소드가 같아서 결과 숫자는 그대로다.
- 테스트(전부 통과): test_builder_templates 5/5, test_builder 10/10, test_builder_v01 9/9, test_builder_v02 6/6, test_builder_coverage 6/6, test_builder_word_templates 4/4,
  test_security, test_widget_v2 16/16, test_widget_polish, test_confirm_slots 4/4, test_demo_e2e, test_pipeline 9/9, test_server_bundle 11/11, test_map_completeness 12/12,
  test_numbers 10/10, test_viz 12/12, test_ui_states 10/10, test_page_globals, test_reachable_analysis 8/8, test_graph_stage3, schema test_schema.
  (위젯을 바꿔서 `python tools/sync_extension.py`로 확장 사본을 맞춤 — 안 맞추면 test_demo_e2e가 '사본이 오래됨'으로 실패.)

## 9. 재현

```
PYTHONPATH=. python -m eval.bt_runs calibrate                       # τ (DEV shop만)
PYTHONPATH=. python -m eval.bt_runs build --variants merge,split,guard,F
PYTHONPATH=. python -m eval.bt_runs build --sites saesol-gov,riverside-lib --variants F-guard,F-titles   # F-items = F 사본에서 items/만 뺌
PYTHONPATH=. python -m eval.bt_runs build --variants F --tag r2 && PYTHONPATH=. python -m eval.bt_runs determinism
PYTHONPATH=. python -m eval.bt_runs score --variants merge,split,guard,F
PYTHONPATH=. python -m eval.bt_classify --variants A,guard,F,F-guard
PYTHONPATH=. python -m eval.bt_runs label --variants F,F-items,F-guard,F-titles
bash eval/bt_guide.sh S0 A fresh4 fresh3 fresh2 fresh      # A = reachable-analysis 작업 공간 eval/scratch/maps/coverage/base 사본
bash eval/bt_guide.sh S0 F-guard fresh4 fresh3 fresh2 fresh  # F, F-items, F-titles 도 같은 꼴
bash eval/bt_b0.sh                                           # LLM 필요
PYTHONPATH=. python -m eval.bt_report
PYTHONPATH=. python -m tests.test_builder_templates          # 5개, 약 1.5분
```
