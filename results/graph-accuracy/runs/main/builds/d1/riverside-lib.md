# 지도 정확도: riverside-lib-20261106-51cd54 vs riverside-lib-g1

지도 상태 12 (분류 {'pure': 11, 'merged': 1}), 정답 상태 109 (core 33)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.12 (13/109) [0.06, 0.18] / 0.27 (9/33) [0.12, 0.42] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (12/12) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.92 (11/12) [0.75, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.08 (1/12) [0.00, 0.25] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.15 (2/13) [0.00, 0.38] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/13) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 194개) | 0.9931 / 0.5954 / 0.7444 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.82 (59/72) [0.72, 0.90] / 0.05 (59/1226) [0.04, 0.06] / 0.13 (27/211) [0.09, 0.18] |
| 간선 (src,요소,dst) 정밀도 | 0.87 (67/77) [0.79, 0.94] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.04 (67/1500) [0.03, 0.06] / 0.05 (67/1363) [0.04, 0.06] / 0.14 (35/242) [0.10, 0.19] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.11 (161/1500) [0.09, 0.12] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.53 (86/163) [0.45, 0.60] / 0.48 (72/149) [0.40, 0.56] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 0.92 (12/13) [0.77, 1.00] / 0.86 (12/14) [0.64, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 0.86 (12/14) [0.64, 1.00] / 0.01 (1/161) [0.00, 0.02] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.09 (12/137) [0.04, 0.14] (지도에 없음 123) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.11 (1/9) [0.00, 0.33] (지도에 없음 ['button:Close my account permanently', 'button:Confirm hold', 'button:Send message', 'button:Submit booking', 'button:Submit request', 'button:Yes, cancel hold']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.38 (10/26) [0.23, 0.58] / 0.38 (10/26) [0.23, 0.58] / 0.15 (4/26) [0.04, 0.31] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (26/26) [1.00, 1.00] |

도착 판정 {'correct': 67, 'offsite_ok': 12, 'merged_dst': 10, 'unknown': 86}, 안 맞춘 행동 {'no_gold_element': 1}, 모르는 도착 사유 {'not_executed_risky': 13, 'not_executed_budget': 33, 'inferred_inplace': 40}
위험 근거별 {'TP:label_regex+observed': 12, 'FP:label_regex': 1}

과병합 지도 상태: {'s_0f3469a506': ['catalog', 'catalog_results']}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['accessibility+discover', 'accessibility+events', 'accessibility+services', 'accessibility+visit', 'account+discover', 'account+events', 'account+fines', 'account+holds', 'account+services', 'account+visit', 'catalog+discover', 'catalog+events', 'catalog+services', 'catalog+visit', 'catalog_results+discover', 'catalog_results+events', 'catalog_results+services', 'catalog_results+visit', 'close_account', 'close_account+discover', 'close_account+events', 'close_account+services', 'close_account+visit', 'contact', 'contact+discover', 'contact+events', 'contact+services', 'contact+visit', 'event+discover', 'event+events', 'event+services', 'event+visit', 'events+discover', 'events+events', 'events+services', 'events+visit', 'hold_detail', 'hold_detail+cancel', 'hold_detail+discover', 'hold_detail+events', 'hold_detail+services', 'hold_detail+visit', 'hours', 'hours+discover', 'hours+eastside', 'hours+events', 'hours+services', 'hours+visit', 'hours+westside', 'ill', 'ill+discover', 'ill+events', 'ill+services', 'ill+visit', 'item+availability', 'item+discover', 'item+events', 'item+hold', 'item+reviews', 'item+services', 'item+visit', 'new_arrivals', 'new_arrivals+discover', 'new_arrivals+events', 'new_arrivals+services', 'new_arrivals+visit', 'policies', 'policies+discover', 'policies+events', 'policies+internet', 'policies+late', 'policies+limits', 'policies+services', 'policies+visit', 'printing', 'printing+discover', 'printing+events', 'printing+prices', 'printing+services', 'printing+visit', 'privacy+discover', 'privacy+events', 'privacy+services', 'privacy+visit', 'rooms', 'rooms+discover', 'rooms+events', 'rooms+services', 'rooms+step2', 'rooms+step3', 'rooms+visit', 'staff_picks', 'staff_picks+discover', 'staff_picks+events', 'staff_picks+services', 'staff_picks+visit']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| fr01 | goal_not_in_map |  |  |
| fr02 | goal_not_in_map |  |  |
| fr03 | goal_not_in_map |  |  |
| fr04 | goal_not_in_map |  |  |
| fr05 | goal_not_in_map |  |  |
| fr06 | goal_not_in_map |  |  |
| fr07 | valid |  | click:<slot> |
| fr08 | goal_not_in_map |  |  |
| fr09 | goal_not_in_map |  |  |
| fr10 | valid |  | click:See all events |
| fr11 | valid |  | click:See all events |
| fr12 | valid |  | click:See all events |
| fr13 | valid |  | click:<slot> |
| fr14 | goal_not_in_map |  |  |
| fr15 | goal_not_in_map |  |  |
| fr16 | goal_not_in_map |  |  |
| fr17 | goal_not_in_map |  |  |
| fr18 | valid |  | click:My account |
| fr19 | valid |  | click:Accessibility |
| fr20 | valid |  | click:<slot> |
| fr21 | goal_not_in_map |  |  |
| fr22 | valid |  | click:My account → click:<slot> |
| fr23 | goal_not_in_map |  |  |
| fr24 | goal_not_in_map |  |  |
| fr25 | start_not_in_map |  |  |
| fr26 | valid |  | click:<slot> → click:Register |
