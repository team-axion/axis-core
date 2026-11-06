# 지도 정확도: mini-admin-20261029-d00a70-rev3-state_merge-r0.5-s0 vs mini-admin-g1

지도 상태 7 (분류 {'pure': 7}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.32 (7/22) [0.14, 0.50] / 0.58 (7/12) [0.33, 0.83] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (7/7) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (7/7) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/7) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.6618 / 0.7965 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (37/37) [1.00, 1.00] / 0.19 (37/199) [0.14, 0.25] / 0.39 (37/95) [0.29, 0.48] |
| 간선 (src,요소,dst) 정밀도 | 0.86 (55/64) [0.77, 0.94] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.20 (55/274) [0.16, 0.25] / 0.22 (55/254) [0.17, 0.27] / 0.44 (55/126) [0.35, 0.52] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.29 (80/274) [0.24, 0.34] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.20 (16/80) [0.11, 0.29] / 0.18 (14/78) [0.10, 0.27] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (1/1) [1.00, 1.00] / 0.50 (1/2) [0.00, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (2/2) [1.00, 1.00] / 0.00 (0/87) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.05 (1/20) [0.00, 0.15] (지도에 없음 18) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.17 (1/6) [0.00, 0.50] (지도에 없음 ['button:Archive', 'button:Confirm cancel', 'button:Delete', 'menuitem:Log out']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.40 (8/20) [0.20, 0.60] / 0.40 (8/20) [0.20, 0.60] / 0.30 (6/20) [0.10, 0.50] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 55, 'offsite_ok': 7, 'unknown': 16, 'wrong_dst': 9, 'combo': 2}, 안 맞춘 행동 {'no_gold_element': 5}, 모르는 도착 사유 {'new_tab': 7, 'inferred_inplace': 7, 'not_executed_risky': 2}
위험 근거별 {'TP:confirm_dialog+label_regex': 1}

과병합 지도 상태: {}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['about+acct', 'dashboard+acct', 'dashboard+filters', 'help+acct', 'order', 'order+acct', 'orders', 'orders+acct', 'profile', 'profile+acct', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | goal_not_in_map |  |  |
| ma02 | goal_not_in_map |  |  |
| ma03 | valid |  | click:Settings |
| ma04 | valid |  | click:Help |
| ma05 | valid |  | click:About |
| ma06 | goal_not_in_map |  |  |
| ma07 | valid |  | click:Activity |
| ma08 | goal_not_in_map |  |  |
| ma09 | start_not_in_map |  |  |
| ma10 | valid |  |  |
| ma11 | start_not_in_map |  |  |
| ma12 | valid |  | click:Mini Admin |
| ma13 | goal_not_in_map |  |  |
| ma14 | goal_not_in_map |  |  |
| ma15 | goal_not_in_map |  |  |
| ma16 | goal_not_in_map |  |  |
| ma17 | goal_not_in_map |  |  |
| ma18 | start_not_in_map |  |  |
| ma19 | valid |  | click:Help → click:Clear notes |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
