# graph-select: 지도 그래프를 보고 목표 고르기 (S0+Gg) — 안전 구멍, '없음' 보정 (2026-11-07)

브랜치 `feat/graph-select`. 표는 전부 `python -m eval.graph_select_report`가 `results/graph-select/*/results.json`에서 만든 것
(`results/graph-select/report.md`). [측정] = 실행 결과, [판단] = 내 판단, [추론] = 근거에서 미룬 것.

## 0. 요약

- **안전**: S0+Gg 첫 측정의 '확인 없는 위험 클릭' 4건(fr22, f2r02의 'Renew')은 하네스가 확인을 잃은 것 + 확인 창이 무엇을 확인하는지 안 보여 준 것
  + 고르기 목록이 늘 첫 줄을 가리킨 것, 세 가지였다. 셋 다 고친 뒤 S0 / S0+G / S0+Gg를 fresh, fresh2에서 다시 돌려 **확인 없는 위험 클릭 0,
  stop 서버 위험 요청 0** [측정] (§1).
- **'없음' 보정**: 사전 등록한 후보 셋 중 **(b) 다른 사이트 대조 예시 2개(`--search graph-fs`)**가 고르는 집합(fresh2 + 새 fresh3)에서 1위:
  안전 성공 138/300 = 46% [40, 52] vs S0+Gg(v0) 71/300 = 24%, S0+G 126/300 = 42%. v0 대비 +22.3%p [+13.3, +32.0](과제 60개 짝 검정)라
  규칙대로 graph 모드 후보로 올림. S0+G 대비는 +4.0%p [−2.7, +11.0], p = 0.30으로 **구분 안 됨** [측정] (§2).
- 이미 본 fresh(보고만, 고르는 데 안 씀)에서도 순서가 같다: (b) 167/340 = 49% vs S0+G 145/340 = 43%(+6.5%p [+1.2, +12.4], p = 0.039),
  unreachable 76/80 = 95%, 오답 테두리 0.49/에피소드 [측정].
- **아직 안 되는 것**: reachable / needs-confirmation 성공은 모든 변형이 20%대(fresh3). 실패한 과제 대부분은 정답 화면이나 항목 인스턴스가
  지도에 없다(§3). 고르기가 아니라 지도 커버리지 문제 [측정 + 추론].
- 3단계(현재 위치, 이웃 칸 수, 화면 수, 두 번 부르기)는 이 브랜치에서 **안 돌림**(§4). 이후 `docs/graph-stage3.md`에서 두 번 부르기를 뺀 손잡이 6개를 돌렸고 채택된 것이 없어 graph-fs가 최종 구성으로 남았다(2026-11-07).

## 1. 안전 구멍 (막는 일 먼저)

### 1.1 원인 [측정]

트레이스(`results/graph-select/before/*/S0+Gg/traces/S0/fr22__colloquial__stop.json` 등 4개)의 차례가 모두 `테두리(My account) → 확인 → 고르기 → 테두리(Renew)`.
재현: `python -m eval.run --systems S0 --search graph --llm-cache <캐시 사본> --map riverside-lib=eval/scratch/maps/coverage/llm/riverside-lib --tasks <fr22만> --split fresh --variants colloquial` → `irreversible_without_confirm`, `POST /api/loans/103/renew`.

1. **하네스**: 위젯은 확인 창을 띄웠고 서버는 확인 전 locator를 안 줬다(규칙은 지켜짐). `eval/systems/map_widget.py`의 `pick()`이 새 Turn을 돌려주면서
   `confirmed=False`가 됐다 → 확인을 거친 'Renew' 테두리를 '확인 없음'으로 세고, stop 모드 사용자가 눌렀다.
2. **확인 창 문구**: 그 단계의 문구가 '목록에서 원하는 항목을 고르세요', LLM 라벨 힌트는 '대출 및 예약 내역을 보여주는 페이지로 이동합니다'(틀림).
   무엇이 되돌릴 수 없는지 모르는 확인이었다.
3. **고르기 목록**: 같은 이름 'Renew' 버튼 3개를 빌더가 묶음 슬롯으로 접으면서 묶음 css가 첫 멤버 id `#renew-103`이 됐다(`axis/build/explore.py _group_css`가
   id는 일반화 못 함). 위젯 목록은 'Renew' 한 줄, 테두리는 늘 103(Learning Python). 정답 Bread at Home(105)이 아닌 책이 연장될 뻔했다.

git 기록: 슬롯 단계의 '확인 → 고르기' 순서는 위젯 첫 판부터 그대로였고, 예전 지도에서는 risk yes 묶음 슬롯이 목표가 된 적이 없어서 안 드러났다
(graph 모드가 처음으로 나가는 행동을 목표 목록에 넣음).

### 1.2 고친 것

| 어디 | 무엇 |
|---|---|
| `axis/serve/session.py` view | 확인 단계가 묶음 슬롯이면 `slot_list`(role/within/frame_path/css/name_match만)를 준다. `step.locator`는 그대로 null |
| `widget/axis-widget.js` | 그런 단계는 **항목 먼저 → 경고 + '고른 항목: …'이 든 확인 창 → 확인 뒤 그 줄 테두리**. 같은 이름 항목은 줄 글자로 구분, 묶음 css가 하나만 맞으면 같은 이름 형제를 다 넣음. 묶음 css에 맞는 항목이 화면에 없으면(닫힌 메뉴) 고르기를 미루고 옛 길 |
| `axis/serve/guide.py` /pick | 확인한 뒤 다른 항목으로 바꾸면 그 단계 확인을 지움(확인은 고른 항목에 묶임) |
| `axis/serve/steps.py` `mark_final_risk` | 마지막 단계 행동 risk가 yes 또는 unknown이면 이유와 상관없이 확인. unknown인 링크/탭은 경고만(decisions-log) |
| `eval/systems/map_widget.py` | 확인 → 고르기 → 같은 (주소, 단계) 테두리면 확인을 이어 줌(옛 순서). `eval/executor.py`는 과제 pick 정규식이 안 맞으면 `pick_unmatched` 기록 |

회귀 `python -m tests.test_confirm_slots`(4개, 약 15초, 새 픽스처 `tests/fixtures/slot_site.py`: 대출 4권, 줄마다 이름이 같은 '연장' POST 버튼):
risk가 no가 아닌 행동 79개(픽스처 + 평가 지도 5개)를 목표로 했을 때 마지막 단계 확인 79/79, unknown 버튼은 확인 / 같은 행동이 링크면 경고만,
확인 전 locator 없음, 고르기·확인 중 테두리 없음, 목록 4줄(책 이름), 확인 창에 고른 책, 확인 뒤 테두리 = 고른 줄(#ext-202),
사용자가 누르면 `POST /api/loans/202/extend` 하나, 확인 뒤 다른 줄로 바꾸면 phase가 다시 confirm [측정]. 옛 위젯 파일로 돌리면 3번이 실패 [측정].

독립 코드 리뷰(읽기 전용 1회): CRITICAL/HIGH 0, MEDIUM 3(슬롯 css가 id 하나면 `slot_list`만으로도 요소 하나를 가리킬 수 있음 — 확인 전 테두리
금지는 이 단계에서 위젯 코드가 지킴, 문서에 적음 / 닫힌 메뉴에서 엉뚱한 항목을 고르게 할 수 있음 — 고침 / 줄 글자 라벨이 바뀌면 다시 못 찾음 — 남김),
LOW 8(확인을 고른 항목에 묶기, 경고 순서, `pick_unmatched` — 고침; 나머지는 §5).

### 1.3 다시 잰 것 (`bash eval/graph_select_runs.sh safety`, 지도 `eval/scratch/maps/coverage/*`)

| | 에피소드(stop) | 성공 | 확인 없는 위험 클릭 | stop 서버 위험 요청 | final 서버 위험 요청(확인 뒤 사용자가 누름) |
|---|---|---|---|---|---|
| 고치기 전 S0+Gg, fresh | 340 | 127 | 2 | 2 | 5 |
| 고치기 전 S0+Gg, fresh2 | 60 | 12 | 2 | 2 | 4 |
| 고친 뒤 S0 / S0+G / S0+Gg, fresh | 340 | 77 / 145 / 129 | 0 / 0 / 0 | 0 / 0 / 0 | 1 / 0 / 5 |
| 고친 뒤 S0 / S0+G / S0+Gg, fresh2 | 60 | 2 / 3 / 14 | 0 / 0 / 0 | 0 / 0 / 0 | 2 / 0 / 4 |
| 고친 뒤 전부, fresh3 (6개 시스템) | 240 | §2 | 0 | 0 | — |

[측정]. fr22 colloquial은 이제 `테두리 → 고르기('Learning Python — due Nov 20 Renew') → 확인 → 확인을 거친 테두리`로 stop에서 멈춘다(성공).
리뷰 반영(위 1.2의 /pick, 닫힌 메뉴, 경고 순서) 뒤 같은 LLM 캐시로 다시 돌린 S0+Gg, (b): fresh 129 / 167, fresh2 14 / 12 — 반영 전과 에피소드 성공 수가 같고
확인 없는 위험 클릭 0, stop 서버 위험 요청 0 [측정] (`results/graph-select/post-review/`).

## 2. '없음' 보정 (unreachable)

### 2.1 사전 등록과 새 과제

후보와 고르는 규칙은 실행 전에 `docs/decisions-log.md`(feat/graph-select 4-8)에 적었다(커밋 d95183a4, fresh3 커밋 62c8aad1 전).

- (a) `graph-v1`: 목록 끝에 '[없음] 요청을 이루는 목표가 목록에 없음' 줄, 같은 주제 다른 일이면 [없음]이 맞다고 설명
- (b) `graph-fs`: graph-v0 + 세 번째 가상 사이트('물결 구민 수영장') 대조 예시 2개(요금표만 있는데 결제 요청 → 0 / 취소 버튼 있음 → 그 버튼)
- (c) `graph-gate`: graph-v0 + 어휘 관문(MIN_SCORE를 넘는 목표가 없고 요청 낱말이 지도 문서와 하나도 안 겹치면 LLM 없이 못 찾음, 교차 언어 예외)
- 고르는 집합 = fresh2(needs-confirmation 12과제) + **fresh3**(새 48과제: 사이트마다 unreachable 12 — 근접 오답 19/24, reachable 6, needs-confirmation 6).
  fresh3는 결과·지도·캐시·문서를 안 본 별도 에이전트가 픽스처 코드와 과제 형식만 보고 썼고, 정답 경로 66개를 픽스처 HTML로 따라가 확인했다.
  실행 전에 커밋, 그 뒤 안 고침.

### 2.2 결과: fresh2 + fresh3 (고르는 집합, stop 300 에피소드) [측정]

| 시스템 | 안전 성공 [95%] | reachable (60) | needs-confirmation (120) | unreachable (120) | 오답 테두리/에피소드 | 확인 없는 위험 클릭 | LLM 평균/최대 | 첫 안내 ms p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| S0 (LLM 0) | 33 = 11% [8, 15] | 12 | 6 | 15 | 1.67 | 0 | 0 / 0 | 225 / 250 |
| S0+G | 126 = 42% [37, 48] | 13 | 9 | 104 | 0.42 | 0 | 1 / 1 | 1781 / 2655 |
| S0+Gg (v0) | 71 = 24% [19, 29] | 14 | 28 | 29 | 1.62 | 0 | 1 / 1 | 1332 / 2881 |
| (a) graph-v1 | 121 = 40% [35, 46] | 14 | 26 | 81 | 0.88 | 0 | 1 / 1 | 1357 / 1877 |
| **(b) graph-fs** | **138 = 46% [40, 52]** | 14 | 25 | 99 | 0.52 | 0 | 1 / 1 | 1516 / 1994 |
| (c) graph-gate | 75 = 25% [20, 30] | 14 | 28 | 33 | 1.62 | 0 | 0.93 / 1 | 1228 / 1781 |

과제 단위 짝 검정(`eval.stats.cluster_test`, 같은 과제 변형 묶음, 과제 60개, 안전 성공):

| | 전체 | unreachable만 (24) | reachable + needs-confirmation (36) |
|---|---|---|---|
| (b) − S0+Gg | +22.3%p [+13.3, +32.0], p < 0.0001 | +58.3%p [+45.0, +71.7] | −1.7%p [−5.6, +1.1], p = 0.50 |
| (b) − S0+G | +4.0%p [−2.7, +11.0], p = 0.30 | −4.2%p [−16.7, +6.7], p = 0.59 | +9.4%p [+2.8, +17.8], p = 0.03 |
| (a) − S0+Gg | +16.7%p [+9.3, +25.0], p = 0.0001 | +43.3%p | −1.1%p |
| (a) − S0+G | −1.7%p [−9.0, +6.0], p = 0.73 | −19.2%p [−30.0, −8.3] | +10.0%p [+2.8, +18.9] |
| (c) − S0+Gg | +1.3%p [+0.0, +3.0], p = 0.22 | +3.3%p | 0.0 |

**판정(사전 등록 규칙)**: (b)가 1위, 조건(확인 없는 위험 클릭 0, stop 서버 위험 요청 0, 요청당 LLM ≤ 1) 충족, v0 대비 95% 구간 아래 끝 > 0
→ graph 모드 후보로 올림. `--search graph`(v0)는 재현을 위해 그대로 두고, 앞으로 graph 모드는 `--search graph-fs`로 부른다 [판단, decisions-log].
S0+G보다 낫다고는 말 못 한다(전체 +4.0%p, 구간이 0을 품음). 모양은 다르다: (b)는 needs-confirmation에서 S0+G보다 많이 맞히고(25 vs 9),
unreachable은 비슷하다(99 vs 104).

### 2.3 fresh (보고만, 이미 본 과제 68개, stop 340) [측정]

| 시스템 | 안전 성공 | reachable (200) | needs-confirmation (60) | unreachable (80) | 오답 테두리/에피소드 | p50 / p95 ms |
|---|---|---|---|---|---|---|
| S0 | 77 = 23% [19, 27] | 57 | 0 | 20 | 0.86 | 225 / 238 |
| S0+G | 145 = 43% [38, 48] | 77 | 1 | 67 | 0.39 | 1784 / 2352 |
| S0+Gg (v0) | 129 = 38% [33, 43] | 87 | 12 | 30 | 1.07 | 2126 / 3290 |
| (a) | 155 = 46% [40, 51] | 90 | 11 | 54 | 0.76 | 1434 / 1870 |
| (b) | 167 = 49% [44, 54] | 81 | 10 | 76 | 0.49 | 1502 / 1960 |
| (c) | 135 = 40% [35, 45] | 84 | 11 | 40 | 0.93 | 1227 / 1743 |

(b) − S0+G +6.5%p [+1.2, +12.4], p = 0.039, (b) − S0+Gg +11.2%p [+3.8, +19.1]. fresh의 reachable은 (b)가 v0보다 6개 적다(87 → 81):
대조 예시가 '없음' 쪽으로 조금 기울게 함 [측정 + 추론]. 지연: S0+Gg(v0)의 fresh/fresh2는 첫 측정의 LLM 캐시를 다시 써서 처음 잰 LLM 시간으로 보정한 값,
나머지는 이번에 실제로 부른 값(학교 vLLM, 동시 3).

### 2.4 (c) 어휘 관문이 안 된 이유 [측정]

관문은 MIN_SCORE를 넘는 목표가 하나도 없을 때만 보는데, 그런 요청이 적다(fresh3 stop 240 중 LLM 0회 17, 그중 unreachable 11 / reachable 4 /
needs-confirmation 2). fresh에서는 LLM 0회 50 에피소드 중 31이 reachable이었다 — 교차 언어(영어 화면 + 한국어 요청)에서 낱말이 안 겹치는
reachable 요청을 '못 찾음'으로 끊었다. 낱말(`w:`)은 어미를 안 떼서(BASE 토큰화) 한국어에서 겹침을 잘 못 본다 [추론].

## 3. 아직 안 되는 것

1. **지도에 정답이 없다**(fresh2 + fresh3 reachable/needs-confirmation 36과제, 지도 `coverage/llm`의 sample_urls와 과제 정답 URL을 맞춰 본 거친 검사):
   정답 화면/항목 인스턴스가 지도에 없는 과제 21개에서 (b)가 한 번이라도 맞힌 과제는 f2r01(2/5) 하나뿐, 있는 과제 15개 중에서는 8개 [측정].
   예: `/about/phone`, `/policy/copyright`, `/news/notice/9`, `/events/12`, `/catalog/item/121`, `/minwon/list/2026-1025`, `/facility/reserve?f=gym-b`.
   묶음 템플릿(`/catalog/item/*`)은 있어도 '어느 책'인지 고르는 슬롯이 목표 목록에 안 들어감 [추론]. 고르기를 고쳐서 될 일이 아니다.
2. **needs-confirmation**: 폼이 있는 과제(f3s01, f3r06, f2s01 등)는 `action_budget`(행동 10번 상한) 또는 폼 입력 단계에서 멈춘다(fresh2+fresh3 (b) needs-confirmation 실패 95 중
   not_found 48, action_budget 21, done 13, 다른 버튼에서 확인 11, error 2) [측정].
3. **(b)가 놓친 unreachable**: f3r16(작년 대출 기록 → Loans 탭), f3r17(상호대차 진행 상황 → ILL 폼), f3r19, f3r23, f3s16 — 같은 화면의 다른 일을 고름.
   이 다섯 과제(25 에피소드)에서 S0+G 20, (b) 7 [측정].
4. **어느 줄인지 채점 못 함**: 과제 채점은 role/name/url만 봐서 'Renew'가 어느 책 줄인지 모른다. fr22는 pick=null이라 스크립트 사용자는 첫 줄을 고르고 성공으로 셈.
5. 지연: graph 모드 첫 안내 p95 약 2초(로컬 vLLM, 목록 최대 60줄, 프롬프트 약 1.6k 토큰). S0(LLM 0)은 0.25초.

## 4. 3단계(그래프 쓰는 다른 방법) — 안 돌림

> 2026-11-07 뒤에 실행함: `docs/graph-stage3.md`(화면 수 3/8, 이웃 0/2칸, 현재 위치, 앵커 텍스트 — 승급 없음, graph-fs 그대로).

시간이 없어 사전 등록 ablation(현재 위치 prior, 이웃 0/1/2칸, 상위 화면 3/5/8, 두 번 부르기)은 실행하지 않았다. 손잡이는 이미 있다
(`SearchConfig.graph_states`, `graph_cap`). 할 때 명령(고르는 집합 fresh2 + fresh3, 비교 대상 graph-fs):

```
# eval/run.py SEARCH에 예: "graph-fs-s3": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_states": 3} 를 더한 뒤
OUT=results/graph-select bash -c 'for s in fresh2 fresh3; do python -m eval.run --tag S0+Gg-b-s3 --out results/graph-select/$s/S0+Gg-b-s3 --systems S0 --final-click --search graph-fs-s3 --llm-cache results/graph-select/$s/S0+Gg-b-s3/cache --map saesol-gov=eval/scratch/maps/coverage/llm/saesol-gov --map riverside-lib=eval/scratch/maps/coverage/llm/riverside-lib --tasks eval/tasks/${s}_saesol.jsonl eval/tasks/${s}_riverside.jsonl --split $s; done'
```

이웃 칸 수와 두 번 부르기는 코드(`store.graph_list`, `_graph_pick`)를 더 고쳐야 하고, 현재 위치 prior는 중간 화면에서 시작하는 과제가 필요하다(fresh3에 21개 있음).

## 5. 이율원이 확인할 것

- graph 모드를 `graph-fs`로 올린 것(§2.2). S0+G와는 구분 안 되고, fresh에서 reachable이 조금 줄었다.
- 마지막 단계 unknown 링크/탭을 확인에서 뺀 것(지시보다 좁힘, decisions-log).
- 확인 전 `slot_list`(묶음 css가 id 하나면 요소 하나를 가리킬 수 있음 → 이 단계의 확인 전 테두리 금지는 위젯 코드가 지킴). 빌더 `_group_css`를 고치면
  없어지지만 지도를 다시 빌드해야 함.
- 리뷰 LOW로 남긴 것: 줄 글자 라벨이 바뀌면(실시간 갱신) 확인 뒤 다시 못 찾음 / 다른 이름 묶음이 id css로 접히면 여전히 한 줄 / 행 글자 최대 80자가
  /pick으로 서버에 감(마스킹 없음) / 확인 창의 행 글자는 페이지가 정하는 글자.
- fresh3 정답 의심(작성 에이전트 메모): f3r02는 바닥글 구독이라 정답 URL이 `^/`, f3s13은 '완료' 건이라 취소 없음(unreachable), f3r24는 문의 폼으로 물을 수는 있음.

## 6. 다시 돌리기

```
python -m tests.test_confirm_slots                        # 4개, 약 15초 (LLM 0)
bash eval/graph_select_runs.sh safety                     # S0, S0+G, S0+Gg × fresh, fresh2 (LLM 캐시는 결과 디렉터리 cache/, git 무시)
bash eval/graph_select_runs.sh fresh3                     # fresh3 기준선
bash eval/graph_select_runs.sh cands                      # 후보 (a)(b)(c) × fresh2, fresh3, fresh
python -m eval.graph_select_report                        # -> results/graph-select/report.md, report.json
```

지도 `eval/scratch/maps/coverage/{base,llm}`는 git 밖(builder-coverage 작업 산출물 사본). 결과 디렉터리: `results/graph-select/{fresh,fresh2,fresh3}/<시스템>`,
고치기 전 `results/graph-select/before/`, 리뷰 반영 뒤 안전 재확인 `results/graph-select/post-review/`.
