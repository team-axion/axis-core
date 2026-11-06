# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.5-s2 vs mini-admin-g1

지도 상태 7 (분류 {'pure': 7}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.32 (7/22) [0.14, 0.50] / 0.50 (6/12) [0.25, 0.75] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (7/7) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (7/7) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/7) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.75 / 0.8571 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (26/26) [1.00, 1.00] / 0.13 (26/199) [0.09, 0.18] / 0.22 (21/95) [0.14, 0.31] |
| 간선 (src,요소,dst) 정밀도 | 0.59 (44/75) [0.48, 0.69] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.16 (44/274) [0.12, 0.20] / 0.17 (44/254) [0.13, 0.22] / 0.29 (36/126) [0.21, 0.37] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.33 (91/274) [0.28, 0.39] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.18 (16/91) [0.10, 0.26] / 0.14 (12/87) [0.07, 0.21] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (4/4) [1.00, 1.00] / 1.00 (4/4) [1.00, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (4/4) [1.00, 1.00] / 0.00 (0/98) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.20 (4/20) [0.05, 0.40] (지도에 없음 16) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.67 (4/6) [0.33, 1.00] (지도에 없음 ['button:Clear notes', 'button:Save changes']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.55 (11/20) [0.35, 0.75] / 0.40 (8/20) [0.20, 0.65] / 0.35 (7/20) [0.15, 0.55] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 44, 'offsite_ok': 7, 'unknown': 16, 'wrong_dst': 31, 'combo': 4}, 안 맞춘 행동 {'no_gold_element': 3}, 모르는 도착 사유 {'new_tab': 7, 'inferred_inplace': 5, 'not_executed_risky': 4}
위험 근거별 {'TP:label_regex': 3, 'TP:label_regex+network': 1}

과병합 지도 상태: {}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['about', 'about+acct', 'dashboard+activity', 'help', 'help+acct', 'order+acct', 'orders+acct', 'profile', 'profile+acct', 'search+acct', 'search_results+acct', 'settings', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> |
| ma03 | goal_not_in_map |  |  |
| ma04 | goal_not_in_map |  |  |
| ma05 | goal_not_in_map |  |  |
| ma06 | goal_not_in_map |  |  |
| ma07 | goal_not_in_map |  |  |
| ma08 | valid |  | click:Open filters |
| ma09 | valid |  | click:Mini Admin → click:<slot> |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | start_not_in_map |  |  |
| ma13 | valid |  | click:Account |
| ma14 | start_not_in_map |  |  |
| ma15 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> → click:Confirm cancel |
| ma16 | invalid_route | step 0: link 'None' not on gold dashboard (no_gold_element) | click:<slot> → click:Delete |
| ma17 | valid |  | click:Account → click:Log out |
| ma18 | valid |  | click:Archive |
| ma19 | goal_not_in_map |  |  |
| ma20 | goal_not_in_map |  |  |
