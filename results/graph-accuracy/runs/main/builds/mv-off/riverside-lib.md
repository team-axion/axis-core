# 지도 정확도: riverside-lib-20261106-8541dc vs riverside-lib-g1

지도 상태 38 (분류 {'pure': 35, 'merged': 3}), 정답 상태 109 (core 33)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.32 (35/109) [0.24, 0.40] / 0.94 (31/33) [0.85, 1.00] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (38/38) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.92 (35/38) [0.84, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.08 (3/38) [0.00, 0.16] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.14 (5/35) [0.03, 0.26] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.17 (6/35) [0.06, 0.29] |
| B-cubed P / R / F1 (예시 URL 194개) | 0.9828 / 0.6515 / 0.7836 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.80 (176/220) [0.75, 0.85] / 0.14 (176/1226) [0.12, 0.16] / 0.64 (136/211) [0.58, 0.72] |
| 간선 (src,요소,dst) 정밀도 | 0.86 (246/286) [0.82, 0.90] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.14 (207/1500) [0.12, 0.16] / 0.15 (207/1363) [0.13, 0.17] / 0.67 (161/242) [0.60, 0.72] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.25 (382/1500) [0.23, 0.27] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.37 (168/454) [0.33, 0.41] / 0.30 (125/411) [0.26, 0.35] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 0.93 (43/46) [0.87, 1.00] / 1.00 (43/43) [1.00, 1.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (43/43) [1.00, 1.00] / 0.01 (3/503) [0.00, 0.01] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.28 (38/137) [0.20, 0.36] (지도에 없음 99) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.67 (6/9) [0.33, 1.00] (지도에 없음 ['button:Close my account permanently', 'button:Submit booking', 'button:Yes, cancel hold']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.88 (23/26) [0.77, 1.00] / 0.88 (23/26) [0.77, 1.00] / 0.58 (15/26) [0.38, 0.77] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (26/26) [1.00, 1.00] |

도착 판정 {'correct': 246, 'offsite_ok': 38, 'merged_dst': 38, 'unknown': 168, 'wrong_dst': 2, 'combo': 54}, 안 맞춘 행동 {}, 모르는 도착 사유 {'not_executed_risky': 46, 'inferred_inplace': 111, 'not_executed_budget': 11}
위험 근거별 {'TP:label_regex+observed': 40, 'TP:label_regex+network': 2, 'FP:label_regex': 3, 'TP:label_regex': 1}

과병합 지도 상태: {'s_0f3469a506': ['catalog', 'catalog_results'], 's_2f21d04623': ['rooms', 'rooms+step2', 'rooms+step3'], 's_0804a22aba': ['rooms', 'rooms+step2', 'rooms+step3']}
과분할 정답 상태: {'catalog': ['s_0f3469a506', 's_a3955eb36a'], 'catalog_results': ['s_0f3469a506', 's_6a00c1dd17'], 'events': ['s_55ad322db3', 's_6926cd83da', 's_97bf5317dd', 's_dd5e64eb85'], 'rooms': ['s_0804a22aba', 's_2f21d04623'], 'rooms+step2': ['s_0804a22aba', 's_2f21d04623'], 'rooms+step3': ['s_0804a22aba', 's_2f21d04623']}
지도에 없는 정답 상태: ['accessibility+discover', 'accessibility+events', 'accessibility+services', 'accessibility+visit', 'account+discover', 'account+events', 'account+services', 'account+visit', 'catalog+discover', 'catalog+events', 'catalog+services', 'catalog+visit', 'catalog_results+discover', 'catalog_results+events', 'catalog_results+services', 'catalog_results+visit', 'close_account', 'close_account+discover', 'close_account+events', 'close_account+services', 'close_account+visit', 'contact+discover', 'contact+events', 'contact+services', 'contact+visit', 'event+discover', 'event+events', 'event+services', 'event+visit', 'events+discover', 'events+events', 'events+services', 'events+visit', 'hold_detail+cancel', 'hold_detail+discover', 'hold_detail+events', 'hold_detail+services', 'hold_detail+visit', 'hours+discover', 'hours+events', 'hours+services', 'hours+visit', 'ill+discover', 'ill+events', 'ill+services', 'ill+visit', 'item+discover', 'item+events', 'item+services', 'item+visit', 'new_arrivals+discover', 'new_arrivals+events', 'new_arrivals+services', 'new_arrivals+visit', 'policies+discover', 'policies+events', 'policies+services', 'policies+visit', 'printing+discover', 'printing+events', 'printing+services', 'printing+visit', 'privacy+discover', 'privacy+events', 'privacy+services', 'privacy+visit', 'rooms+discover', 'rooms+events', 'rooms+services', 'rooms+visit', 'staff_picks+discover', 'staff_picks+events', 'staff_picks+services', 'staff_picks+visit']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| fr01 | valid |  | click:Visit → click:Hours & locations |
| fr02 | valid |  | click:Visit → click:Hours & locations → click:Eastside |
| fr03 | valid |  | click:Services → click:Printing & scanning → click:See prices |
| fr04 | valid |  | click:Visit → click:Borrowing policies → click:Late returns |
| fr05 | valid |  | click:Riverside Public Library → click:Visit → click:Borrowing policies → click:Borrowing limits |
| fr06 | valid |  | click:Discover → click:New arrivals |
| fr07 | valid |  | click:<slot> |
| fr08 | valid |  | click:<slot> → click:Availability |
| fr09 | valid |  | click:Reviews |
| fr10 | valid |  | click:See all events |
| fr11 | valid |  | click:See all events |
| fr12 | valid |  | click:See all events |
| fr13 | valid |  | click:<slot> |
| fr14 | valid |  | click:Visit → click:Contact us |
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
