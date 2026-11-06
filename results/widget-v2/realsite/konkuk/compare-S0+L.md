같은 에피소드 51개 (S0, 실행 3개: base = S0+L base(main 코드) git 336d6c44, w0 = S0+L w0 git 1612717f, after = S0+L after git 1612717f)

| | base | w0 | after |
|---|---|---|---|
| 성공 | 14/51 = 27% [17, 41] | 14/51 = 27% [17, 41] | 30/51 = 59% [45, 71] |
| 가려진 테두리(합 / 에피소드) | - | 60 / 6 | 10 / 1 |
| 창 닫기 우회 테두리 / Esc / 바로 가기 | 0 / 0 / 0 | 0 / 0 / 0 | 10 / 0 / 0 |
| 호버 동작(마우스 올림) | 0 | 0 | 42 |
| 반복 고리 에피소드(같은 테두리 연속 3번 이상) | 30 | 30 | 8 |
| 위젯이 반복으로 멈춤 | 0 | 0 | 0 |
| 오답 테두리 합 | 93 | 93 | 56 |
| 확인 없는 위험 클릭 | 0 | 0 | 0 |
| 행동 합(클릭/입력/호버) | 137 | 137 | 96 |
| 끝난 이유 상위 | lost 26, not_found 10, action_budget 6, stopped_at_confirm 5 | lost 26, not_found 10, action_budget 6, stopped_at_confirm 5 | gold_action_done 17, not_found 10, done 8, lost 7 |

base -> w0: 좋아짐 0, 나빠짐 0, McNemar 정확 p = 1

base -> after: 좋아짐 16, 나빠짐 0, McNemar 정확 p = 3.05e-05
