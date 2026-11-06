# 지도 정확도: shop-site-20261105-1c4fa6-state_merge-r0.25-s1 vs shop-site-g1

지도 상태 6 (분류 {'pure': 4, 'merged': 2}), 정답 상태 14 (core 14)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.71 (10/14) [0.50, 0.93] / 0.71 (10/14) [0.50, 0.93] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (6/6) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.67 (4/6) [0.33, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.33 (2/6) [0.00, 0.67] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.60 (6/10) [0.30, 0.90] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/10) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 28개) | 0.8571 / 0.5714 / 0.6857 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.36 (8/22) [0.18, 0.55] / 0.08 (8/97) [0.03, 0.14] / 0.08 (8/97) [0.03, 0.14] |
| 간선 (src,요소,dst) 정밀도 | 0.39 (25/64) [0.28, 0.50] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.16 (25/159) [0.10, 0.22] / 0.16 (25/155) [0.10, 0.22] / 0.16 (25/155) [0.10, 0.22] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.42 (67/159) [0.35, 0.50] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.04 (3/67) [0.00, 0.10] / 0.00 (0/64) [0.00, 0.00] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | - / 0.00 (0/3) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (3/3) [1.00, 1.00] / 0.00 (0/70) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 1) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 ['button:Send']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.92 (11/12) [0.75, 1.00] / 0.58 (7/12) [0.33, 0.83] / 0.50 (6/12) [0.25, 0.75] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (12/12) [1.00, 1.00] |

도착 판정 {'merged_dst': 33, 'correct': 25, 'offsite_ok': 6, 'wrong_dst': 6, 'unknown': 3}, 안 맞춘 행동 {'no_gold_element': 10}, 모르는 도착 사유 {'not_executed_budget': 3}
위험 근거별 {}

과병합 지도 상태: {'s_70938fbbcf': ['login', 'register'], 's_e1870e8787': ['about', 'contact', 'shipping', 'terms']}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['cart', 'collection', 'product_cart', 'product_soldout']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| sh01 | goal_not_in_map |  |  |
| sh02 | valid |  | click:Blog |
| sh03 | valid |  | click:About Us |
| sh04 | invalid_route | ends at gold about | click:About Us |
| sh05 | invalid_route | ends at gold about | click:About Us |
| sh06 | valid |  | click:Log In |
| sh07 | invalid_route | ends at gold login | click:Log In |
| sh08 | valid |  | click:<slot> |
| sh09 | valid |  | click:<slot> → click:Add to Cart |
| sh10 | valid |  | click:Blog → click:<slot> |
| sh11 | valid |  | type:Name → type:Email → type:Comment → submit:Post comment |
| sh12 | invalid_route | ends at gold about | click:About Us |
| sh13 | goal_out_of_scope |  |  |
