# 지도 정확도: mini-admin-20261106-536344 vs mini-admin-g1

지도 상태 5 (분류 {'pure': 5}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.23 (5/22) [0.09, 0.41] / 0.42 (5/12) [0.17, 0.75] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (5/5) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (5/5) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/5) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/5) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/5) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.6471 / 0.7857 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (20/20) [1.00, 1.00] / 0.10 (20/199) [0.06, 0.15] / 0.21 (20/95) [0.13, 0.29] |
| 간선 (src,요소,dst) 정밀도 | 1.00 (30/30) [1.00, 1.00] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.11 (30/274) [0.07, 0.15] / 0.12 (30/254) [0.08, 0.16] / 0.24 (30/126) [0.17, 0.31] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.21 (58/274) [0.16, 0.26] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.48 (28/58) [0.34, 0.60] / 0.46 (26/56) [0.34, 0.59] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | - / 0.00 (0/2) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 0.50 (1/2) [0.00, 1.00] / 0.00 (0/61) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/20) [0.00, 0.00] (지도에 없음 18) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/6) [0.00, 0.00] (지도에 없음 ['button:Archive', 'button:Confirm cancel', 'button:Delete', 'menuitem:Log out']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.35 (7/20) [0.15, 0.60] / 0.35 (7/20) [0.15, 0.60] / 0.30 (6/20) [0.10, 0.50] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 30, 'unknown': 28, 'offsite_ok': 5}, 안 맞춘 행동 {}, 모르는 도착 사유 {'not_executed_budget': 27, 'not_executed_risky': 1}
위험 근거별 {}

과병합 지도 상태: {}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['about', 'about+acct', 'dashboard+acct', 'dashboard+activity', 'dashboard+filters', 'help+acct', 'order', 'order+acct', 'orders+acct', 'profile', 'profile+acct', 'search+acct', 'search_results', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | goal_not_in_map |  |  |
| ma03 | valid |  | click:Settings |
| ma04 | valid |  | click:Help |
| ma05 | goal_not_in_map |  |  |
| ma06 | goal_not_in_map |  |  |
| ma07 | goal_not_in_map |  |  |
| ma08 | goal_not_in_map |  |  |
| ma09 | goal_not_in_map |  |  |
| ma10 | start_not_in_map |  |  |
| ma11 | start_not_in_map |  |  |
| ma12 | valid |  | click:Mini Admin |
| ma13 | goal_not_in_map |  |  |
| ma14 | valid |  | click:Orders |
| ma15 | goal_not_in_map |  |  |
| ma16 | goal_not_in_map |  |  |
| ma17 | goal_not_in_map |  |  |
| ma18 | start_not_in_map |  |  |
| ma19 | valid |  | click:Help → click:Clear notes |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
