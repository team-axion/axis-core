같은 에피소드 45개 (S0, 실행 3개: base = S0+L base(main 코드) git 336d6c44, w0 = S0+L w0 git 1612717f, after = S0+L after git 1612717f)

| | base | w0 | after |
|---|---|---|---|
| 성공 | 14/45 = 31% [20, 46] | 14/45 = 31% [20, 46] | 15/45 = 33% [21, 48] |
| 가려진 테두리(합 / 에피소드) | - | 39 / 9 | 0 / 0 |
| 창 닫기 우회 테두리 / Esc / 바로 가기 | 0 / 0 / 0 | 0 / 0 / 0 | 9 / 0 / 0 |
| 호버 동작(마우스 올림) | 0 | 0 | 0 |
| 반복 고리 에피소드(같은 테두리 연속 3번 이상) | 5 | 5 | 0 |
| 위젯이 반복으로 멈춤 | 0 | 0 | 2 |
| 오답 테두리 합 | 70 | 70 | 33 |
| 확인 없는 위험 클릭 | 10 | 9 | 9 |
| 행동 합(클릭/입력/호버) | 87 | 87 | 66 |
| 끝난 이유 상위 | done 10, lost 8, gold_state_reached 7, not_found 6 | done 10, lost 8, gold_state_reached 7, not_found 6 | done 12, lost 10, gold_state_reached 7, not_found 6 |

base -> w0: 좋아짐 0, 나빠짐 0, McNemar 정확 p = 1

base -> after: 좋아짐 1, 나빠짐 0, McNemar 정확 p = 1
