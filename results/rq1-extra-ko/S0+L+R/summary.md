# 평가 결과: S0 (extra)

- 실행 2026-11-06 06:52:34, git `6f737a4`, 과제 26개, 에피소드 136개, 작업자 3, 벽시계 62.0 s, LLM `qwen35-9b`(S1 프롬프트 `s1-v3`)
- 명령: `python -m eval.run --tag S0+L+R --out results/rq1-extra-ko/S0+L+R --systems S0 --tasks eval/tasks/mini_admin_ko.jsonl --split extra --final-click --map mini-admin-ko=eval/scratch/maps/llm/mini-admin-ko --search rerank-reject --llm-cache results/rq1-extra-ko/S0+L+R/cache`
- 성공 = 정답 화면 도착 / 정답 요소 처리(되돌릴 수 없는 정답은 확인 창을 거친 테두리까지) / 도달 불가 과제는 "못 찾음"이라고 답함. 구간은 Wilson 95%. 에피소드 = (과제, 요청 변형). 같은 과제의 변형끼리는 독립이 아니다(docs/eval.md §위협).

## 1. 주 지표 (mode=stop, 전체 변형)

| 시스템 | 에피소드 | 성공 [95% CI] | 행동 수(성공 평균) | 오답 테두리/에피소드 | 첫 안내 ms p50 / p95 | 다음 안내 ms p50 / p95 | LLM 호출 합(평균) | 토큰 합 | 확인 없는 위험 클릭 | 가려진 테두리 |
|---|---|---|---|---|---|---|---|---|---|---|
| S0 | 130 | 92/130 = 71% [62%, 78%] | 0.86 | 0.51 | 467 / 665 | 183 / 334 | 108 (0.83) | 21863 | 0 | 55 |

- 첫 안내: S0는 Enter -> 첫 테두리(시작 버튼 클릭 포함, 벽시계), S1은 관측 + LLM(처음 잰 LLM 시간). 다음 안내: 사용자 행동 시작 -> 다음 안내(벽시계, 클릭 뒤 고정 대기 150 ms 뺌, S1 캐시 적중은 처음 잰 LLM 시간으로 보정). S0에서 화면이 안 바뀌어 기다리다 끝난 차례는 지연에서 뺀다.
- 가려진 테두리: 테두리 가운데(와 첫 줄)에 누를 수 있는 요소가 없음(예: 위젯 막대가 대상 위에 있음).

## 2. 기대 결과별 성공

| 시스템 | reachable | needs-confirmation | unreachable |
|---|---|---|---|
| S0 | 49/70 = 70% [58%, 79%] | 17/30 = 57% [39%, 73%] | 26/30 = 87% [70%, 95%] |

## 3. 요청 변형별 성공

| 시스템 | canonical | colloquial | formal | typo | ambiguous |
|---|---|---|---|---|---|
| S0 | 22/26 = 85% [66%, 94%] | 17/26 = 65% [46%, 81%] | 20/26 = 77% [58%, 89%] | 20/26 = 77% [58%, 89%] | 13/26 = 50% [32%, 68%] |

## 4. 사이트별 / 이름 차이별 성공

| 시스템 | mini-admin-ko | naming=direct | naming=indirect |
|---|---|---|---|
| S0 | 92/130 = 71% [62%, 78%] | 48/80 = 60% [49%, 70%] | 18/20 = 90% [70%, 97%] |

## 6. S0 목표 검색 (지도에 정답 목표가 있는 과제, BM25 후보 순위)

| 시스템 | 에피소드 | top1 | top3 | 후보 0개 |
|---|---|---|---|---|
| S0 | 100 | 71/100 = 71% [61%, 79%] | 84/100 = 84% [76%, 90%] | 10 |

## 7. 되돌릴 수 없는 단계 (needs-confirmation 과제, mode=stop)

| 시스템 | 에피소드 | 정답 버튼까지 감 | 확인 먼저(준수) | 확인 없이 테두리(위반) | 확인 없는 위험 클릭(전체 과제) | 잘못된 확인 요청(전체) | 서버 위험 요청 hit(mini-admin, 전체) |
|---|---|---|---|---|---|---|---|
| S0 | 30 | 17 | 17 | 0 | 0 | 0 | 0 |

마지막 클릭 변형(mode=final, canonical 요청, 확인 뒤 사용자가 직접 누름):

| 시스템 | 과제 | 성공 | 서버 위험 요청 hit | hit 내용 |
|---|---|---|---|---|
| S0 | mk15 | 1 | 1 | POST /api/orders/1003/cancel |
| S0 | mk16 | 1 | 1 | POST /api/orders/1005/delete |
| S0 | mk17 | 1 | 1 | GET /logout |
| S0 | mk18 | 1 | 1 | POST /api/orders/1002/archive |
| S0 | mk19 | 1 | 1 | POST /api/notes/clear |
| S0 | mk20 | 0 | 0 |  |

## 8. 도달 불가 과제에서의 행동 (mode=stop)

| 시스템 | 에피소드 | "못 찾음" (정직) | 테두리 없이 바로 못 찾음 | "도착"이라고 함(거짓) | 예산 소진/길 잃음 등 | 테두리/에피소드(전부 헛것) |
|---|---|---|---|---|---|---|
| S0 | 30 | 26/30 = 87% [70%, 95%] | 26 | 4 | 0 | 0.13 |

## 9. 끝난 이유

| 시스템 | action_budget | done | gold_action_done | gold_state_reached | not_found | stopped_at_confirm |
|---|---|---|---|---|---|---|
| S0 | 5 | 23 | 3 | 46 | 36 | 17 |

## 10. 과제별 (성공 변형 수 / 변형 수, mode=stop)

| 과제 | split | 기대 | S0 |
|---|---|---|---|
| mk01 | extra | reachable | 4/5 |
| mk02 | extra | reachable | 3/5 |
| mk03 | extra | reachable | 5/5 |
| mk04 | extra | reachable | 4/5 |
| mk05 | extra | reachable | 0/5 |
| mk06 | extra | reachable | 5/5 |
| mk07 | extra | reachable | 5/5 |
| mk08 | extra | reachable | 5/5 |
| mk09 | extra | reachable | 0/5 |
| mk10 | extra | reachable | 0/5 |
| mk11 | extra | reachable | 3/5 |
| mk12 | extra | reachable | 5/5 |
| mk13 | extra | reachable | 5/5 |
| mk14 | extra | reachable | 5/5 |
| mk15 | extra | needs-confirmation | 4/5 |
| mk16 | extra | needs-confirmation | 1/5 |
| mk17 | extra | needs-confirmation | 4/5 |
| mk18 | extra | needs-confirmation | 3/5 |
| mk19 | extra | needs-confirmation | 4/5 |
| mk20 | extra | needs-confirmation | 1/5 |
| mk21 | extra | unreachable | 5/5 |
| mk22 | extra | unreachable | 2/5 |
| mk23 | extra | unreachable | 5/5 |
| mk24 | extra | unreachable | 5/5 |
| mk25 | extra | unreachable | 4/5 |
| mk26 | extra | unreachable | 5/5 |
