# 지도 정확도: riverside-lib-20261106-044560 vs riverside-lib-g1

지도 상태 34 (분류 {'pure': 30, 'merged': 4}), 정답 상태 109 (core 33)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.29 (32/109) [0.21, 0.38] / 0.85 (28/33) [0.73, 0.94] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (34/34) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.88 (30/34) [0.76, 0.97] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.12 (4/34) [0.03, 0.24] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.22 (7/32) [0.09, 0.38] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.19 (6/32) [0.06, 0.34] |
| B-cubed P / R / F1 (예시 URL 194개) | 0.9777 / 0.6515 / 0.782 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.77 (151/195) [0.71, 0.83] / 0.12 (151/1226) [0.11, 0.14] / 0.54 (113/211) [0.46, 0.61] |
| 간선 (src,요소,dst) 정밀도 | 0.86 (225/261) [0.82, 0.90] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.12 (186/1500) [0.11, 0.14] / 0.14 (186/1363) [0.12, 0.15] / 0.59 (142/242) [0.52, 0.65] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.23 (346/1500) [0.21, 0.25] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.38 (157/418) [0.33, 0.42] / 0.31 (118/379) [0.26, 0.35] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 0.93 (39/42) [0.83, 1.00] / 1.00 (39/39) [1.00, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (39/39) [1.00, 1.00] / 0.01 (3/449) [0.00, 0.02] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.25 (34/137) [0.18, 0.32] (지도에 없음 103) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.67 (6/9) [0.33, 1.00] (지도에 없음 ['button:Close my account permanently', 'button:Submit booking', 'button:Yes, cancel hold']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.77 (20/26) [0.62, 0.92] / 0.77 (20/26) [0.62, 0.92] / 0.50 (13/26) [0.31, 0.69] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (26/26) [1.00, 1.00] |
| locator 유효 (replay에서 맞는 요소로 풀림) | 1.00 (116/116) [1.00, 1.00] |

도착 판정 {'correct': 225, 'offsite_ok': 34, 'merged_dst': 34, 'unknown': 157, 'wrong_dst': 2, 'combo': 36}, 안 맞춘 행동 {}, 모르는 도착 사유 {'not_executed_risky': 42, 'inferred_inplace': 107, 'not_executed_budget': 8}
위험 근거별 {'TP:label_regex+observed': 36, 'TP:label_regex+network': 2, 'FP:label_regex': 3, 'TP:label_regex': 1}

과병합 지도 상태: {'s_0f3469a506': ['catalog', 'catalog_results'], 's_2f21d04623': ['rooms', 'rooms+step2', 'rooms+step3'], 's_14c7522d45': ['contact', 'policies'], 's_0804a22aba': ['rooms', 'rooms+step2', 'rooms+step3']}
과분할 정답 상태: {'catalog': ['s_0f3469a506', 's_a3955eb36a'], 'catalog_results': ['s_0f3469a506', 's_6a00c1dd17'], 'events': ['s_55ad322db3', 's_6926cd83da', 's_97bf5317dd', 's_dd5e64eb85'], 'rooms': ['s_0804a22aba', 's_2f21d04623'], 'rooms+step2': ['s_0804a22aba', 's_2f21d04623'], 'rooms+step3': ['s_0804a22aba', 's_2f21d04623']}
지도에 없는 정답 상태: ['accessibility+discover', 'accessibility+events', 'accessibility+services', 'accessibility+visit', 'account+discover', 'account+events', 'account+services', 'account+visit', 'catalog+discover', 'catalog+events', 'catalog+services', 'catalog+visit', 'catalog_results+discover', 'catalog_results+events', 'catalog_results+services', 'catalog_results+visit', 'close_account', 'close_account+discover', 'close_account+events', 'close_account+services', 'close_account+visit', 'contact+discover', 'contact+events', 'contact+services', 'contact+visit', 'event+discover', 'event+events', 'event+services', 'event+visit', 'events+discover', 'events+events', 'events+services', 'events+visit', 'hold_detail+cancel', 'hold_detail+discover', 'hold_detail+events', 'hold_detail+services', 'hold_detail+visit', 'hours+discover', 'hours+events', 'hours+services', 'hours+visit', 'ill+discover', 'ill+events', 'ill+services', 'ill+visit', 'item+discover', 'item+events', 'item+services', 'item+visit', 'new_arrivals+discover', 'new_arrivals+events', 'new_arrivals+services', 'new_arrivals+visit', 'policies+discover', 'policies+events', 'policies+internet', 'policies+late', 'policies+limits', 'policies+services', 'policies+visit', 'printing+discover', 'printing+events', 'printing+services', 'printing+visit', 'privacy+discover', 'privacy+events', 'privacy+services', 'privacy+visit', 'rooms+discover', 'rooms+events', 'rooms+services', 'rooms+visit', 'staff_picks+discover', 'staff_picks+events', 'staff_picks+services', 'staff_picks+visit']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| fr01 | valid |  | click:Visit → click:<slot> |
| fr02 | valid |  | click:Visit → click:<slot> → click:Eastside |
| fr03 | valid |  | click:Services → click:Printing & scanning → click:See prices |
| fr04 | goal_not_in_map |  |  |
| fr05 | goal_not_in_map |  |  |
| fr06 | valid |  | click:Discover → click:New arrivals |
| fr07 | valid |  | click:<slot> |
| fr08 | valid |  | click:<slot> → click:Availability |
| fr09 | valid |  | click:Reviews |
| fr10 | valid |  | click:See all events |
| fr11 | valid |  | click:See all events |
| fr12 | valid |  | click:See all events |
| fr13 | valid |  | click:<slot> |
| fr14 | no_path_in_map |  |  |
| fr15 | valid |  | click:Services → click:Interlibrary loan |
| fr16 | valid |  | click:My account → click:Holds |
| fr17 | valid |  | click:My account → click:Fines |
| fr18 | valid |  | click:My account |
| fr19 | valid |  | click:Accessibility |
| fr20 | valid |  | click:<slot> |
| fr21 | valid |  | click:<slot> → click:Place hold → click:Confirm hold |
| fr22 | valid |  | click:My account → click:<slot> |
| fr23 | goal_not_in_map |  |  |
| fr24 | goal_not_in_map |  |  |
| fr25 | goal_not_in_map |  |  |
| fr26 | valid |  | click:<slot> → click:Register |
