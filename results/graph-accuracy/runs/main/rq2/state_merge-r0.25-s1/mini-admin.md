# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.25-s1 vs mini-admin-g1

지도 상태 10 (분류 {'pure': 10}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.41 (9/22) [0.18, 0.64] / 0.67 (8/12) [0.33, 0.92] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (10/10) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (10/10) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/10) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/9) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.11 (1/9) [0.00, 0.33] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.7647 / 0.8667 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (48/48) [1.00, 1.00] / 0.24 (48/199) [0.19, 0.30] / 0.42 (40/95) [0.32, 0.53] |
| 간선 (src,요소,dst) 정밀도 | 0.79 (81/102) [0.72, 0.87] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.27 (73/274) [0.22, 0.32] / 0.29 (73/254) [0.23, 0.35] / 0.48 (61/126) [0.40, 0.57] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.42 (114/274) [0.36, 0.47] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.19 (24/126) [0.12, 0.26] / 0.15 (18/120) [0.09, 0.22] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (5/5) [1.00, 1.00] / 0.83 (5/6) [0.50, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (6/6) [1.00, 1.00] / 0.00 (0/134) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.25 (5/20) [0.05, 0.45] (지도에 없음 14) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.83 (5/6) [0.50, 1.00] (지도에 없음 []) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.90 (18/20) [0.75, 1.00] / 0.90 (18/20) [0.75, 1.00] / 0.75 (15/20) [0.55, 0.95] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 81, 'offsite_ok': 10, 'unknown': 24, 'wrong_dst': 21, 'combo': 4}, 안 맞춘 행동 {}, 모르는 도착 사유 {'new_tab': 10, 'inferred_inplace': 8, 'not_executed_risky': 6}
위험 근거별 {'TP:confirm_dialog+label_regex': 1, 'TP:label_regex': 3, 'TP:label_regex+network': 1}

과병합 지도 상태: {}
과분할 정답 상태: {'search_results': ['s_6d9328d0a9', 's_a2835be3ce']}
지도에 없는 정답 상태: ['about', 'about+acct', 'dashboard+activity', 'help+acct', 'order+acct', 'orders+acct', 'profile+acct', 'search', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | valid |  | click:Orders → click:<slot> |
| ma03 | valid |  | click:Settings |
| ma04 | valid |  | click:Help |
| ma05 | goal_not_in_map |  |  |
| ma06 | valid |  | click:Account → click:Profile |
| ma07 | goal_not_in_map |  |  |
| ma08 | valid |  | click:Open filters |
| ma09 | valid |  | type:Search orders → submit:Search |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | valid |  | click:Mini Admin |
| ma13 | valid |  | click:Account |
| ma14 | valid |  | click:Orders |
| ma15 | valid |  | click:Orders → click:<slot> → click:Confirm cancel |
| ma16 | valid |  | click:Orders → click:<slot> → click:Delete |
| ma17 | valid |  | click:Account → click:Log out |
| ma18 | valid |  | click:Archive |
| ma19 | valid |  | click:Help → click:Clear notes |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
