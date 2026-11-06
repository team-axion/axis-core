같은 에피소드 37개 (S0, 실행 4개: base = W-base(main 코드 전부) git 336d6c44, w0 = W0(옛 위젯+옛 사용자, 새 서버) git 1612717f, w1 = W1(옛 위젯+새 사용자) git 1612717f, w2 = W2(위젯 v2+새 사용자) git 1612717f)

| | base | w0 | w1 | w2 |
|---|---|---|---|---|
| 성공 | 5/37 = 14% [6, 28] | 5/37 = 14% [6, 28] | 5/37 = 14% [6, 28] | 29/37 = 78% [63, 89] |
| 창이 가리는 과제(dialog/cookie/escape) 성공 | 0/18 = 0% [0, 18] | 0/18 = 0% [0, 18] | 0/18 = 0% [0, 18] | 17/18 = 94% [74, 99] |
| 호버 과제 성공 | 0/12 = 0% [0, 24] | 0/12 = 0% [0, 24] | 0/12 = 0% [0, 24] | 10/12 = 83% [55, 95] |
| 가려진 테두리(합 / 에피소드) | - | 148 / 14 | 148 / 14 | 0 / 0 |
| 창 닫기 우회 테두리 / Esc / 바로 가기 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 14 / 3 / 0 |
| 호버 동작(마우스 올림) | 0 | 0 | 120 | 12 |
| 반복 고리 에피소드(같은 테두리 연속 3번 이상) | 8 | 14 | 26 | 0 |
| 위젯이 반복으로 멈춤 | 0 | 0 | 0 | 0 |
| 오답 테두리 합 | 115 | 220 | 170 | 3 |
| 확인 없는 위험 클릭 | 0 | 0 | 0 | 0 |
| 행동 합(클릭/입력/호버) | 147 | 264 | 264 | 67 |
| 끝난 이유 상위 | lost 13, action_budget 13, not_found 5, stopped_at_confirm 2 | action_budget 26, not_found 5, stopped_at_confirm 2, irreversible_without_confirm 2 | action_budget 26, not_found 5, stopped_at_confirm 2, irreversible_without_confirm 2 | gold_state_reached 26, not_found 5, stopped_at_confirm 2, done 2 |

base -> w0: 좋아짐 0, 나빠짐 0, McNemar 정확 p = 1

base -> w1: 좋아짐 0, 나빠짐 0, McNemar 정확 p = 1

base -> w2: 좋아짐 24, 나빠짐 0, McNemar 정확 p = 1.19e-07
