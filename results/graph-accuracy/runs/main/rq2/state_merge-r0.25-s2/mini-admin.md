# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.25-s2 vs mini-admin-g1

지도 상태 10 (분류 {'pure': 10}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.41 (9/22) [0.23, 0.59] / 0.67 (8/12) [0.42, 0.92] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (10/10) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (10/10) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/10) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/9) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.11 (1/9) [0.00, 0.33] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.7647 / 0.8667 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (49/49) [1.00, 1.00] / 0.25 (49/199) [0.19, 0.31] / 0.44 (42/95) [0.35, 0.54] |
| 간선 (src,요소,dst) 정밀도 | 0.81 (84/104) [0.73, 0.88] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.28 (76/274) [0.22, 0.33] / 0.30 (76/254) [0.25, 0.35] / 0.52 (65/126) [0.43, 0.60] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.42 (114/274) [0.36, 0.47] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.17 (22/126) [0.11, 0.25] / 0.14 (17/121) [0.08, 0.21] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (4/4) [1.00, 1.00] / 0.80 (4/5) [0.40, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (5/5) [1.00, 1.00] / 0.00 (0/137) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.20 (4/20) [0.05, 0.40] (지도에 없음 15) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.67 (4/6) [0.33, 1.00] (지도에 없음 ['button:Clear notes']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.75 (15/20) [0.55, 0.95] / 0.75 (15/20) [0.55, 0.95] / 0.60 (12/20) [0.40, 0.80] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 84, 'offsite_ok': 10, 'unknown': 22, 'wrong_dst': 20, 'combo': 6}, 안 맞춘 행동 {'no_gold_element': 1}, 모르는 도착 사유 {'new_tab': 10, 'inferred_inplace': 7, 'not_executed_risky': 5}
위험 근거별 {'TP:label_regex': 3, 'TP:label_regex+network': 1}

과병합 지도 상태: {}
과분할 정답 상태: {'search_results': ['s_6d9328d0a9', 's_a2835be3ce']}
지도에 없는 정답 상태: ['about', 'about+acct', 'help', 'help+acct', 'order+acct', 'orders+acct', 'profile', 'profile+acct', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | valid |  | click:Orders → click:<slot> |
| ma03 | valid |  | click:Settings |
| ma04 | goal_not_in_map |  |  |
| ma05 | goal_not_in_map |  |  |
| ma06 | goal_not_in_map |  |  |
| ma07 | valid |  | click:Activity |
| ma08 | valid |  | click:Open filters |
| ma09 | valid |  | type:Search orders → submit:Search |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | valid |  | click:Mini Admin |
| ma13 | valid |  | click:Account |
| ma14 | start_not_in_map |  |  |
| ma15 | valid |  | click:Orders → click:<slot> → click:Confirm cancel |
| ma16 | valid |  | click:Orders → click:<slot> → click:Delete |
| ma17 | valid |  | click:Account → click:Log out |
| ma18 | valid |  | click:Archive |
| ma19 | goal_not_in_map |  |  |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
