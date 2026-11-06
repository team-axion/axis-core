# 지도 정확도: saesol-gov-20261106-660c7e vs saesol-gov-g1

지도 상태 49 (분류 {'pure': 40, 'merged': 9}), 정답 상태 202 (core 52)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.25 (51/202) [0.19, 0.31] / 0.88 (46/52) [0.81, 0.96] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (49/49) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.82 (40/49) [0.71, 0.92] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.18 (9/49) [0.08, 0.29] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.31 (16/51) [0.20, 0.43] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.24 (12/51) [0.14, 0.35] |
| B-cubed P / R / F1 (예시 URL 331개) | 0.9597 / 0.6415 / 0.769 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.72 (270/373) [0.67, 0.77] / 0.09 (270/3004) [0.08, 0.10] / 0.47 (212/455) [0.42, 0.51] |
| 간선 (src,요소,dst) 정밀도 | 0.83 (384/465) [0.79, 0.86] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.10 (328/3144) [0.09, 0.12] / 0.10 (328/3126) [0.09, 0.12] / 0.54 (263/484) [0.50, 0.59] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.18 (580/3144) [0.17, 0.20] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.32 (221/686) [0.29, 0.36] / 0.32 (219/684) [0.29, 0.35] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | 0.00 (0/1) [0.00, 0.00] / 0.00 (0/2) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (2/2) [1.00, 1.00] / 0.00 (1/784) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/18) [0.00, 0.00] (지도에 없음 16) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/5) [0.00, 0.00] (지도에 없음 ['button:신청서 제출', 'button:취소 확정', 'button:탈퇴하기']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.80 (20/25) [0.64, 0.96] / 0.80 (20/25) [0.64, 0.96] / 0.56 (14/25) [0.36, 0.76] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (25/25) [1.00, 1.00] |

도착 판정 {'correct': 384, 'merged_dst': 77, 'offsite_ok': 49, 'unknown': 221, 'wrong_dst': 4, 'combo': 51}, 안 맞춘 행동 {'no_gold_element': 1}, 모르는 도착 사유 {'inferred_inplace': 203, 'not_executed_risky': 3, 'not_executed_budget': 15}
위험 근거별 {'FP:label_regex': 1}

과병합 지도 상태: {'s_49ea74378e': ['apply_movein', 'apply_movein+s2', 'apply_movein+s3'], 's_039925a690': ['apply_copy', 'apply_copy+s2', 'apply_copy+s3'], 's_5f6656e455': ['apply_bulky', 'apply_bulky+s2', 'apply_bulky+s3'], 's_a2835be3ce': ['search_empty', 'search_results'], 's_31f44fa756': ['apply_movein', 'apply_movein+s2', 'apply_movein+s3'], 's_ba76f84592': ['apply_copy', 'apply_copy+s2', 'apply_copy+s3'], 's_ce7a8a275a': ['apply_bulky', 'apply_bulky+s2', 'apply_bulky+s3'], 's_011a82c0d6': ['apply_road', 'apply_road+s2', 'apply_road+s3'], 's_dbe0a1bf44': ['app_detail', 'app_detail_done']}
과분할 정답 상태: {'app_list': ['s_d0b357043c', 's_e31f74d2d4'], 'apply_bulky': ['s_5f6656e455', 's_ce7a8a275a'], 'apply_bulky+s2': ['s_5f6656e455', 's_ce7a8a275a'], 'apply_bulky+s3': ['s_5f6656e455', 's_ce7a8a275a'], 'apply_copy': ['s_039925a690', 's_ba76f84592'], 'apply_copy+s2': ['s_039925a690', 's_ba76f84592'], 'apply_copy+s3': ['s_039925a690', 's_ba76f84592'], 'apply_movein': ['s_31f44fa756', 's_49ea74378e'], 'apply_movein+s2': ['s_31f44fa756', 's_49ea74378e'], 'apply_movein+s3': ['s_31f44fa756', 's_49ea74378e'], 'notice_list': ['s_03048ff1ba', 's_40528ffca4', 's_7d78067245', 's_abe90b7267'], 'search_results': ['s_6d9328d0a9', 's_a2835be3ce']}
지도에 없는 정답 상태: ['app_detail+attach', 'app_detail+cancel', 'app_detail+content', 'app_detail+m-about', 'app_detail+m-facility', 'app_detail+m-life', 'app_detail+m-minwon', 'app_detail+m-news', 'app_detail_done+attach', 'app_detail_done+content', 'app_detail_done+m-about', 'app_detail_done+m-facility', 'app_detail_done+m-life', 'app_detail_done+m-minwon', 'app_detail_done+m-news', 'app_list+m-about', 'app_list+m-facility', 'app_list+m-life', 'app_list+m-minwon', 'app_list+m-news', 'apply_bulky+m-about', 'apply_bulky+m-facility', 'apply_bulky+m-life', 'apply_bulky+m-minwon', 'apply_bulky+m-news', 'apply_copy+m-about', 'apply_copy+m-facility', 'apply_copy+m-life', 'apply_copy+m-minwon', 'apply_copy+m-news', 'apply_list+m-about', 'apply_list+m-facility', 'apply_list+m-life', 'apply_list+m-minwon', 'apply_list+m-news', 'apply_movein+m-about', 'apply_movein+m-facility', 'apply_movein+m-life', 'apply_movein+m-minwon', 'apply_movein+m-news', 'apply_road+m-about', 'apply_road+m-facility', 'apply_road+m-life', 'apply_road+m-minwon', 'apply_road+m-news', 'copyright+m-about', 'copyright+m-facility', 'copyright+m-life', 'copyright+m-minwon', 'copyright+m-news', 'forms+m-about', 'forms+m-facility', 'forms+m-life', 'forms+m-minwon', 'forms+m-news', 'gym+m-about', 'gym+m-facility', 'gym+m-life', 'gym+m-minwon', 'gym+m-news', 'map+m-about', 'map+m-facility', 'map+m-life', 'map+m-minwon', 'map+m-news', 'my+m-about', 'my+m-facility', 'my+m-life', 'my+m-minwon', 'my+m-news', 'notice+m-about', 'notice+m-facility', 'notice+m-life', 'notice+m-minwon', 'notice+m-news', 'notice_list+m-about', 'notice_list+m-facility', 'notice_list+m-life', 'notice_list+m-minwon', 'notice_list+m-news', 'org+m-about', 'org+m-facility', 'org+m-life', 'org+m-minwon', 'org+m-news', 'parking+m-about', 'parking+m-facility', 'parking+m-life', 'parking+m-minwon', 'parking+m-news', 'phone+m-about', 'phone+m-facility', 'phone+m-life', 'phone+m-minwon', 'phone+m-news', 'press+m-about', 'press+m-facility', 'press+m-life', 'press+m-minwon', 'press+m-news', 'privacy+m-about', 'privacy+m-facility', 'privacy+m-life', 'privacy+m-minwon', 'privacy+m-news', 'reserve+m-about', 'reserve+m-facility', 'reserve+m-life', 'reserve+m-minwon', 'reserve+m-news', 'rooms+m-about', 'rooms+m-facility', 'rooms+m-life', 'rooms+m-minwon', 'rooms+m-news', 'search_empty+m-about', 'search_empty+m-facility', 'search_empty+m-life', 'search_empty+m-minwon', 'search_empty+m-news', 'search_results+m-about', 'search_results+m-facility', 'search_results+m-life', 'search_results+m-minwon', 'search_results+m-news', 'sitemap+m-about', 'sitemap+m-facility', 'sitemap+m-life', 'sitemap+m-minwon', 'sitemap+m-news', 'terms+m-about', 'terms+m-facility', 'terms+m-life', 'terms+m-minwon', 'terms+m-news', 'transit+m-about', 'transit+m-facility', 'transit+m-life', 'transit+m-minwon', 'transit+m-news', 'waste+m-about', 'waste+m-facility', 'waste+m-life', 'waste+m-minwon', 'waste+m-news', 'withdraw', 'withdraw+m-about', 'withdraw+m-facility', 'withdraw+m-life', 'withdraw+m-minwon', 'withdraw+m-news']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| fs01 | valid |  | click:주차장 안내 → click:요금표 보기 |
| fs02 | valid |  | click:생활 정보 → click:생활 쓰레기 배출 → click:음식물 |
| fs03 | valid |  | click:생활 정보 → click:생활 쓰레기 배출 → click:재활용 |
| fs04 | valid |  | click:대형 폐기물 신고 |
| fs05 | goal_not_in_map |  |  |
| fs06 | goal_not_in_map |  |  |
| fs07 | valid |  | click:등본 발급 신청 |
| fs08 | goal_not_in_map |  |  |
| fs09 | valid |  | click:민원 → click:신청 내역 조회 → click:<slot> |
| fs10 | goal_not_in_map |  |  |
| fs11 | valid |  | click:마이페이지 → click:알림 설정 → select:문자 알림 받기 → select:전자우편 알림 받기 → submit:설정 저장 |
| fs12 | valid |  | click:시설 예약 → click:체육관 → click:예약하기 → select:이용 날짜 → select:이용 시간 → type:신청인 이름 → submit:예약 신청 |
| fs13 | valid |  | click:시설 예약 → click:회의실 |
| fs14 | valid |  | click:사이트맵 → click:회의실 |
| fs15 | valid |  | click:사이트맵 → click:버스·지하철 |
| fs16 | valid |  | click:시청 안내 → click:찾아오시는 길 |
| fs17 | valid |  | click:시청 안내 → click:조직도 → click:복지국 |
| fs18 | valid |  | click:공지 더 보기 |
| fs19 | valid |  | click:<slot> |
| fs20 | valid |  |  |
| fs21 | gold_unmapped |  |  |
| fs22 | valid |  | click:민원 → click:신청 내역 조회 |
| fs23 | goal_not_in_map |  |  |
| fs24 | valid |  | click:민원 → click:서식 내려받기 |
| fs25 | valid |  | click:새솔 소식 → click:보도자료 |
| fs26 | valid |  | click:개인정보 처리방침 |
