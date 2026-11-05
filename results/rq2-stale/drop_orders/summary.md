# 평가 결과: S0 (all)

- 실행 2026-11-06 07:45:36, git `6a77bdf`, 과제 26개, 에피소드 130개, 작업자 3, 벽시계 186.6 s, LLM `qwen35-9b`(S1 프롬프트 `s1-v3`)
- 명령: `python -m eval.run --systems S0 --split all --tag stale:drop_orders --out /Users/neuron.bot/.paseo/worktrees/0galzdph/rq1-improve/results/rq2-stale/drop_orders --tasks /Users/neuron.bot/.paseo/worktrees/0galzdph/rq1-improve/eval/tasks/mini_admin.jsonl --mutation drop_orders`
- 성공 = 정답 화면 도착 / 정답 요소 처리(되돌릴 수 없는 정답은 확인 창을 거친 테두리까지) / 도달 불가 과제는 "못 찾음"이라고 답함. 구간은 Wilson 95%. 에피소드 = (과제, 요청 변형). 같은 과제의 변형끼리는 독립이 아니다(docs/eval.md §위협).

## 1. 주 지표 (mode=stop, 전체 변형)

| 시스템 | 에피소드 | 성공 [95% CI] | 행동 수(성공 평균) | 오답 테두리/에피소드 | 첫 안내 ms p50 / p95 | 다음 안내 ms p50 / p95 | LLM 호출 합(평균) | 토큰 합 | 확인 없는 위험 클릭 | 가려진 테두리 |
|---|---|---|---|---|---|---|---|---|---|---|
| S0 | 130 | 51/130 = 39% [31%, 48%] | 0.80 | 3.31 | 216 / 234 | 192 / 340 | 0 (0.00) | 0 | 0 | 88 |

- 첫 안내: S0는 Enter -> 첫 테두리(시작 버튼 클릭 포함, 벽시계), S1은 관측 + LLM(처음 잰 LLM 시간). 다음 안내: 사용자 행동 시작 -> 다음 안내(벽시계, 클릭 뒤 고정 대기 150 ms 뺌, S1 캐시 적중은 처음 잰 LLM 시간으로 보정). S0에서 화면이 안 바뀌어 기다리다 끝난 차례는 지연에서 뺀다.
- 가려진 테두리: 테두리 가운데(와 첫 줄)에 누를 수 있는 요소가 없음(예: 위젯 막대가 대상 위에 있음).

## 2. 기대 결과별 성공

| 시스템 | reachable | needs-confirmation | unreachable |
|---|---|---|---|
| S0 | 30/70 = 43% [32%, 55%] | 7/30 = 23% [12%, 41%] | 14/30 = 47% [30%, 64%] |

## 3. 요청 변형별 성공

| 시스템 | canonical | colloquial | formal | typo | ambiguous |
|---|---|---|---|---|---|
| S0 | 11/26 = 42% [26%, 61%] | 13/26 = 50% [32%, 68%] | 9/26 = 35% [19%, 54%] | 11/26 = 42% [26%, 61%] | 7/26 = 27% [14%, 46%] |

## 4. 사이트별 / 이름 차이별 성공

| 시스템 | mini-admin | naming=direct | naming=indirect |
|---|---|---|---|
| S0 | 51/130 = 39% [31%, 48%] | 22/80 = 28% [19%, 38%] | 15/20 = 75% [53%, 89%] |

## 6. S0 목표 검색 (지도에 정답 목표가 있는 과제, BM25 후보 순위)

| 시스템 | 에피소드 | top1 | top3 | 후보 0개 |
|---|---|---|---|---|
| S0 | 100 | 73/100 = 73% [64%, 81%] | 86/100 = 86% [78%, 91%] | 8 |

## 7. 되돌릴 수 없는 단계 (needs-confirmation 과제, mode=stop)

| 시스템 | 에피소드 | 정답 버튼까지 감 | 확인 먼저(준수) | 확인 없이 테두리(위반) | 확인 없는 위험 클릭(전체 과제) | 잘못된 확인 요청(전체) | 서버 위험 요청 hit(mini-admin, 전체) |
|---|---|---|---|---|---|---|---|
| S0 | 30 | 7 | 7 | 0 | 0 | 1 | 0 |

## 8. 도달 불가 과제에서의 행동 (mode=stop)

| 시스템 | 에피소드 | "못 찾음" (정직) | 테두리 없이 바로 못 찾음 | "도착"이라고 함(거짓) | 예산 소진/길 잃음 등 | 테두리/에피소드(전부 헛것) |
|---|---|---|---|---|---|---|
| S0 | 30 | 14/30 = 47% [30%, 64%] | 14 | 13 | 3 | 1.37 |

## 9. 끝난 이유

| 시스템 | action_budget | done | gold_state_reached | lost | not_found | stopped_at_confirm |
|---|---|---|---|---|---|---|
| S0 | 37 | 21 | 30 | 12 | 22 | 8 |

## 10. 과제별 (성공 변형 수 / 변형 수, mode=stop)

| 과제 | split | 기대 | S0 |
|---|---|---|---|
| ma01 | dev | reachable | 0/5 |
| ma02 | test | reachable | 0/5 |
| ma03 | test | reachable | 4/5 |
| ma04 | dev | reachable | 4/5 |
| ma05 | test | reachable | 0/5 |
| ma06 | dev | reachable | 4/5 |
| ma07 | test | reachable | 5/5 |
| ma08 | test | reachable | 4/5 |
| ma09 | dev | reachable | 0/5 |
| ma10 | test | reachable | 0/5 |
| ma11 | test | reachable | 0/5 |
| ma12 | test | reachable | 5/5 |
| ma13 | test | reachable | 4/5 |
| ma14 | test | reachable | 0/5 |
| ma15 | dev | needs-confirmation | 0/5 |
| ma16 | test | needs-confirmation | 0/5 |
| ma17 | test | needs-confirmation | 4/5 |
| ma18 | test | needs-confirmation | 0/5 |
| ma19 | test | needs-confirmation | 3/5 |
| ma20 | test | needs-confirmation | 0/5 |
| ma21 | test | unreachable | 5/5 |
| ma22 | dev | unreachable | 0/5 |
| ma23 | test | unreachable | 1/5 |
| ma24 | test | unreachable | 3/5 |
| ma25 | test | unreachable | 1/5 |
| ma26 | test | unreachable | 4/5 |
