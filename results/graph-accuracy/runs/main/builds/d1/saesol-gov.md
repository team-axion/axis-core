# 지도 정확도: saesol-gov-20261106-8cf469 vs saesol-gov-g1

지도 상태 14 (분류 {'pure': 10, 'merged': 4}), 정답 상태 202 (core 52)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.14 (29/202) [0.09, 0.19] / 0.46 (24/52) [0.33, 0.60] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (14/14) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.71 (10/14) [0.50, 0.93] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.29 (4/14) [0.07, 0.50] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.66 (19/29) [0.48, 0.83] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/29) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 331개) | 0.9537 / 0.6178 / 0.7499 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.49 (41/84) [0.38, 0.60] / 0.01 (41/3004) [0.01, 0.02] / 0.03 (14/455) [0.02, 0.05] |
| 간선 (src,요소,dst) 정밀도 | 0.63 (56/89) [0.53, 0.72] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.02 (56/3144) [0.01, 0.02] / 0.02 (56/3126) [0.01, 0.02] / 0.06 (29/484) [0.04, 0.08] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.06 (178/3144) [0.05, 0.06] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.51 (91/180) [0.43, 0.58] / 0.51 (91/180) [0.43, 0.58] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 0.00 (0/1) [0.00, 0.00] / - |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | - / 0.01 (2/194) [0.00, 0.03] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/18) [0.00, 0.00] (지도에 없음 18) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/5) [0.00, 0.00] (지도에 없음 ['button:설정 저장', 'button:신청서 제출', 'button:예약 신청', 'button:취소 확정', 'button:탈퇴하기']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.28 (7/25) [0.12, 0.44] / 0.24 (6/25) [0.08, 0.40] / 0.12 (3/25) [0.00, 0.24] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (25/25) [1.00, 1.00] |

도착 판정 {'correct': 56, 'merged_dst': 33, 'offsite_ok': 14, 'unknown': 91}, 안 맞춘 행동 {'no_gold_element': 6}, 모르는 도착 사유 {'not_executed_budget': 30, 'inferred_inplace': 60, 'not_executed_risky': 1}
위험 근거별 {'FP:label_regex': 1}

과병합 지도 상태: {'s_f3040eb540': ['apply_bulky', 'apply_bulky+s2', 'apply_bulky+s3', 'apply_copy', 'apply_copy+s2', 'apply_copy+s3', 'apply_movein', 'apply_movein+s2', 'apply_movein+s3', 'apply_road', 'apply_road+s2', 'apply_road+s3'], 's_865d24c298': ['parking', 'transit'], 's_3e011b70b9': ['copyright', 'privacy', 'terms'], 's_a2835be3ce': ['search_empty', 'search_results']}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['app_detail', 'app_detail+attach', 'app_detail+cancel', 'app_detail+content', 'app_detail+m-about', 'app_detail+m-facility', 'app_detail+m-life', 'app_detail+m-minwon', 'app_detail+m-news', 'app_detail_done', 'app_detail_done+attach', 'app_detail_done+content', 'app_detail_done+m-about', 'app_detail_done+m-facility', 'app_detail_done+m-life', 'app_detail_done+m-minwon', 'app_detail_done+m-news', 'app_list', 'app_list+m-about', 'app_list+m-facility', 'app_list+m-life', 'app_list+m-minwon', 'app_list+m-news', 'apply_bulky+m-about', 'apply_bulky+m-facility', 'apply_bulky+m-life', 'apply_bulky+m-minwon', 'apply_bulky+m-news', 'apply_copy+m-about', 'apply_copy+m-facility', 'apply_copy+m-life', 'apply_copy+m-minwon', 'apply_copy+m-news', 'apply_list', 'apply_list+m-about', 'apply_list+m-facility', 'apply_list+m-life', 'apply_list+m-minwon', 'apply_list+m-news', 'apply_movein+m-about', 'apply_movein+m-facility', 'apply_movein+m-life', 'apply_movein+m-minwon', 'apply_movein+m-news', 'apply_road+m-about', 'apply_road+m-facility', 'apply_road+m-life', 'apply_road+m-minwon', 'apply_road+m-news', 'copyright+m-about', 'copyright+m-facility', 'copyright+m-life', 'copyright+m-minwon', 'copyright+m-news', 'forms', 'forms+m-about', 'forms+m-facility', 'forms+m-life', 'forms+m-minwon', 'forms+m-news', 'gym', 'gym+m-about', 'gym+m-facility', 'gym+m-life', 'gym+m-minwon', 'gym+m-news', 'map', 'map+m-about', 'map+m-facility', 'map+m-life', 'map+m-minwon', 'map+m-news', 'my+alarm', 'my+apps', 'my+m-about', 'my+m-facility', 'my+m-life', 'my+m-minwon', 'my+m-news', 'notice+m-about', 'notice+m-facility', 'notice+m-life', 'notice+m-minwon', 'notice+m-news', 'notice_list+m-about', 'notice_list+m-facility', 'notice_list+m-life', 'notice_list+m-minwon', 'notice_list+m-news', 'org', 'org+admin', 'org+env', 'org+m-about', 'org+m-facility', 'org+m-life', 'org+m-minwon', 'org+m-news', 'org+welfare', 'parking+fee', 'parking+m-about', 'parking+m-facility', 'parking+m-life', 'parking+m-minwon', 'parking+m-news', 'phone', 'phone+m-about', 'phone+m-facility', 'phone+m-life', 'phone+m-minwon', 'phone+m-news', 'press', 'press+m-about', 'press+m-facility', 'press+m-life', 'press+m-minwon', 'press+m-news', 'privacy+m-about', 'privacy+m-facility', 'privacy+m-life', 'privacy+m-minwon', 'privacy+m-news', 'reserve', 'reserve+m-about', 'reserve+m-facility', 'reserve+m-life', 'reserve+m-minwon', 'reserve+m-news', 'rooms', 'rooms+m-about', 'rooms+m-facility', 'rooms+m-life', 'rooms+m-minwon', 'rooms+m-news', 'search_empty+m-about', 'search_empty+m-facility', 'search_empty+m-life', 'search_empty+m-minwon', 'search_empty+m-news', 'search_results+m-about', 'search_results+m-facility', 'search_results+m-life', 'search_results+m-minwon', 'search_results+m-news', 'sitemap+m-about', 'sitemap+m-facility', 'sitemap+m-life', 'sitemap+m-minwon', 'sitemap+m-news', 'terms+m-about', 'terms+m-facility', 'terms+m-life', 'terms+m-minwon', 'terms+m-news', 'transit+m-about', 'transit+m-facility', 'transit+m-life', 'transit+m-minwon', 'transit+m-news', 'waste', 'waste+bulky', 'waste+food', 'waste+m-about', 'waste+m-facility', 'waste+m-life', 'waste+m-minwon', 'waste+m-news', 'waste+recycle', 'withdraw', 'withdraw+m-about', 'withdraw+m-facility', 'withdraw+m-life', 'withdraw+m-minwon', 'withdraw+m-news']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| fs01 | goal_not_in_map |  |  |
| fs02 | goal_not_in_map |  |  |
| fs03 | goal_not_in_map |  |  |
| fs04 | valid |  | click:<slot> |
| fs05 | goal_not_in_map |  |  |
| fs06 | goal_not_in_map |  |  |
| fs07 | valid |  | click:<slot> |
| fs08 | goal_not_in_map |  |  |
| fs09 | goal_not_in_map |  |  |
| fs10 | goal_not_in_map |  |  |
| fs11 | goal_not_in_map |  |  |
| fs12 | goal_not_in_map |  |  |
| fs13 | goal_not_in_map |  |  |
| fs14 | goal_not_in_map |  |  |
| fs15 | invalid_route | ends at gold parking |  |
| fs16 | goal_not_in_map |  |  |
| fs17 | goal_not_in_map |  |  |
| fs18 | valid |  | click:공지 더 보기 |
| fs19 | valid |  | click:<slot> |
| fs20 | valid |  |  |
| fs21 | gold_unmapped |  |  |
| fs22 | goal_not_in_map |  |  |
| fs23 | start_not_in_map |  |  |
| fs24 | goal_not_in_map |  |  |
| fs25 | goal_not_in_map |  |  |
| fs26 | valid |  | click:<slot> |
