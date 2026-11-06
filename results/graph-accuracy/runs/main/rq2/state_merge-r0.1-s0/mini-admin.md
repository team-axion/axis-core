# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.1-s0 vs mini-admin-g1

지도 상태 12 (분류 {'pure': 12}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.50 (11/22) [0.27, 0.73] / 0.83 (10/12) [0.58, 1.00] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (12/12) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (12/12) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/12) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/11) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.09 (1/11) [0.00, 0.27] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.7647 / 0.8667 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (69/69) [1.00, 1.00] / 0.35 (69/199) [0.29, 0.41] / 0.63 (60/95) [0.54, 0.72] |
| 간선 (src,요소,dst) 정밀도 | 0.89 (107/120) [0.83, 0.94] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.36 (98/274) [0.30, 0.42] / 0.39 (98/254) [0.33, 0.45] / 0.67 (85/126) [0.60, 0.76] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.49 (135/274) [0.44, 0.55] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.18 (27/147) [0.12, 0.24] / 0.15 (21/141) [0.09, 0.21] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (5/5) [1.00, 1.00] / 0.83 (5/6) [0.50, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (6/6) [1.00, 1.00] / 0.00 (0/159) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.25 (5/20) [0.05, 0.45] (지도에 없음 14) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.83 (5/6) [0.50, 1.00] (지도에 없음 []) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.85 (17/20) [0.65, 1.00] / 0.70 (14/20) [0.50, 0.90] / 0.65 (13/20) [0.45, 0.85] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 107, 'offsite_ok': 12, 'unknown': 27, 'wrong_dst': 13, 'combo': 6}, 안 맞춘 행동 {'no_gold_element': 1}, 모르는 도착 사유 {'new_tab': 12, 'inferred_inplace': 9, 'not_executed_risky': 6}
위험 근거별 {'TP:confirm_dialog+label_regex': 1, 'TP:label_regex': 3, 'TP:label_regex+network': 1}

과병합 지도 상태: {}
과분할 정답 상태: {'search_results': ['s_6d9328d0a9', 's_a2835be3ce']}
지도에 없는 정답 상태: ['about+acct', 'help+acct', 'order+acct', 'orders', 'orders+acct', 'profile+acct', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | goal_not_in_map |  |  |
| ma02 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> |
| ma03 | valid |  | click:Settings |
| ma04 | valid |  | click:Help |
| ma05 | valid |  | click:About |
| ma06 | valid |  | click:Account → click:Profile |
| ma07 | valid |  | click:Activity |
| ma08 | valid |  | click:Open filters |
| ma09 | start_not_in_map |  |  |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | valid |  | click:Mini Admin |
| ma13 | valid |  | click:Account |
| ma14 | goal_not_in_map |  |  |
| ma15 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> → click:Confirm cancel |
| ma16 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> → click:Delete |
| ma17 | valid |  | click:Account → click:Log out |
| ma18 | valid |  | click:Archive |
| ma19 | valid |  | click:Help → click:Clear notes |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
