# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.5-s1 vs mini-admin-g1

지도 상태 7 (분류 {'pure': 7}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.32 (7/22) [0.14, 0.50] / 0.58 (7/12) [0.33, 0.83] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (7/7) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (7/7) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/7) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.75 / 0.8571 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.97 (29/30) [0.90, 1.00] / 0.15 (29/199) [0.10, 0.20] / 0.31 (29/95) [0.21, 0.40] |
| 간선 (src,요소,dst) 정밀도 | 0.70 (48/69) [0.58, 0.80] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.18 (48/274) [0.13, 0.22] / 0.19 (48/254) [0.14, 0.24] / 0.38 (48/126) [0.30, 0.47] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.32 (88/274) [0.27, 0.38] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.22 (19/88) [0.14, 0.31] / 0.18 (15/84) [0.11, 0.26] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (3/3) [1.00, 1.00] / 0.75 (3/4) [0.25, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (4/4) [1.00, 1.00] / 0.00 (0/93) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.15 (3/20) [0.00, 0.30] (지도에 없음 16) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.50 (3/6) [0.17, 0.83] (지도에 없음 ['button:Clear notes', 'menuitem:Log out']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.65 (13/20) [0.45, 0.85] / 0.60 (12/20) [0.40, 0.80] / 0.45 (9/20) [0.25, 0.65] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 48, 'offsite_ok': 7, 'unknown': 19, 'wrong_dst': 21, 'combo': 2}, 안 맞춘 행동 {'no_gold_element': 3}, 모르는 도착 사유 {'new_tab': 7, 'inferred_inplace': 8, 'not_executed_risky': 4}
위험 근거별 {'TP:label_regex+network': 1, 'TP:label_regex': 2}

과병합 지도 상태: {}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['about', 'about+acct', 'dashboard+acct', 'dashboard+activity', 'help', 'help+acct', 'order+acct', 'orders+acct', 'profile+acct', 'search', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | valid |  | click:Orders → click:<slot> |
| ma03 | valid |  | click:Settings |
| ma04 | goal_not_in_map |  |  |
| ma05 | goal_not_in_map |  |  |
| ma06 | invalid_route | step 0: menuitem 'Profile' not on gold dashboard (no_gold_element) | click:Profile |
| ma07 | goal_not_in_map |  |  |
| ma08 | valid |  | click:Open filters |
| ma09 | valid |  | type:Search orders → submit:Search |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | valid |  | click:Mini Admin |
| ma13 | goal_not_in_map |  |  |
| ma14 | start_not_in_map |  |  |
| ma15 | valid |  | click:Orders → click:<slot> → click:Confirm cancel |
| ma16 | valid |  | click:Orders → click:<slot> → click:Delete |
| ma17 | goal_not_in_map |  |  |
| ma18 | valid |  | click:Archive |
| ma19 | goal_not_in_map |  |  |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
