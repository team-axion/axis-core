# 지도 정확도: mini-admin-20261029-d00a70-rev3-edge_drop-r0.25-s0 vs mini-admin-g1

지도 상태 13 (분류 {'pure': 13}), 정답 상태 22 (core 12)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.55 (12/22) [0.32, 0.77] / 0.92 (11/12) [0.75, 1.00] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (13/13) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 1.00 (13/13) [1.00, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.00 (0/13) [0.00, 0.00] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.00 (0/12) [0.00, 0.00] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.08 (1/12) [0.00, 0.25] |
| B-cubed P / R / F1 (예시 URL 34개) | 1.0 / 0.7647 / 0.8667 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 1.00 (68/68) [1.00, 1.00] / 0.34 (68/199) [0.28, 0.40] / 0.62 (59/95) [0.52, 0.72] |
| 간선 (src,요소,dst) 정밀도 | 1.00 (100/100) [1.00, 1.00] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.34 (94/274) [0.28, 0.40] / 0.37 (94/254) [0.31, 0.43] / 0.64 (81/126) [0.56, 0.73] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.43 (117/274) [0.37, 0.49] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.19 (24/124) [0.13, 0.27] / 0.16 (19/119) [0.10, 0.22] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 1.00 (4/4) [1.00, 1.00] / 0.80 (4/5) [0.40, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (5/5) [1.00, 1.00] / 0.00 (0/131) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.20 (4/20) [0.05, 0.40] (지도에 없음 15) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.67 (4/6) [0.33, 1.00] (지도에 없음 ['menuitem:Log out']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.80 (16/20) [0.65, 0.95] / 0.80 (16/20) [0.65, 0.95] / 0.55 (11/20) [0.30, 0.75] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (20/20) [1.00, 1.00] |

도착 판정 {'correct': 100, 'offsite_ok': 7, 'unknown': 24, 'combo': 5}, 안 맞춘 행동 {}, 모르는 도착 사유 {'inferred_inplace': 9, 'new_tab': 10, 'not_executed_risky': 5}
위험 근거별 {'TP:confirm_dialog+label_regex': 1, 'TP:label_regex+network': 1, 'TP:label_regex': 2}

과병합 지도 상태: {}
과분할 정답 상태: {'search_results': ['s_6d9328d0a9', 's_a2835be3ce']}
지도에 없는 정답 상태: ['about+acct', 'help+acct', 'order+acct', 'orders+acct', 'profile+acct', 'search+acct', 'search_results+acct', 'settings+acct', 'status', 'status+acct']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| ma01 | valid |  | click:Orders |
| ma02 | valid |  | click:Orders → click:<slot> |
| ma03 | valid |  | click:Settings |
| ma04 | valid |  | click:Help |
| ma05 | valid |  | click:About |
| ma06 | no_path_in_map |  |  |
| ma07 | no_path_in_map |  |  |
| ma08 | valid |  | click:Open filters |
| ma09 | valid |  | type:Search orders → submit:Search |
| ma10 | valid |  |  |
| ma11 | valid |  | click:Print |
| ma12 | valid |  | click:Orders → click:Mini Admin |
| ma13 | no_path_in_map |  |  |
| ma14 | valid |  | click:Mini Admin → click:Orders |
| ma15 | valid |  | click:Orders → click:<slot> → click:Confirm cancel |
| ma16 | valid |  | click:Orders → click:<slot> → click:Delete |
| ma17 | goal_not_in_map |  |  |
| ma18 | valid |  | click:Archive |
| ma19 | valid |  | click:Help → click:Clear notes |
| ma20 | valid |  | click:Settings → type:Display name → type:Email → select:Timezone → submit:Save changes |
