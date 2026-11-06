# 지도 정확도: shop-site-20261105-1c4fa6-state_merge-r0.5-s1 vs shop-site-g1

지도 상태 4 (분류 {'pure': 3, 'merged': 1}), 정답 상태 14 (core 14)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.50 (7/14) [0.21, 0.79] / 0.50 (7/14) [0.21, 0.79] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (4/4) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.75 (3/4) [0.25, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.25 (1/4) [0.00, 0.75] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.57 (4/7) [0.29, 0.86] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.00 (0/7) [0.00, 0.00] |
| B-cubed P / R / F1 (예시 URL 28개) | 0.8929 / 0.5714 / 0.6969 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.38 (3/8) [0.12, 0.75] / 0.03 (3/97) [0.00, 0.07] / 0.03 (3/97) [0.00, 0.07] |
| 간선 (src,요소,dst) 정밀도 | 0.30 (13/44) [0.16, 0.43] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.08 (13/159) [0.04, 0.13] / 0.08 (13/155) [0.05, 0.13] / 0.08 (13/155) [0.05, 0.13] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.28 (44/159) [0.21, 0.35] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.02 (1/45) [0.00, 0.07] / 0.00 (0/44) [0.00, 0.00] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | - / 0.00 (0/1) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (1/1) [1.00, 1.00] / 0.00 (0/48) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 3) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 ['button:Create', 'button:Send', 'button:Sign In']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 0.67 (8/12) [0.42, 0.92] / 0.33 (4/12) [0.08, 0.58] / 0.25 (3/12) [0.00, 0.50] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (12/12) [1.00, 1.00] |

도착 판정 {'correct': 13, 'merged_dst': 14, 'offsite_ok': 4, 'wrong_dst': 17, 'unknown': 1}, 안 맞춘 행동 {'no_gold_element': 10}, 모르는 도착 사유 {'not_executed_budget': 1}
위험 근거별 {}

과병합 지도 상태: {'s_e1870e8787': ['about', 'contact', 'shipping', 'terms']}
과분할 정답 상태: {}
지도에 없는 정답 상태: ['blog', 'cart', 'collection', 'login', 'product_cart', 'product_soldout', 'register']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| sh01 | goal_not_in_map |  |  |
| sh02 | goal_not_in_map |  |  |
| sh03 | valid |  | click:About Us |
| sh04 | invalid_route | ends at gold about | click:About Us |
| sh05 | invalid_route | ends at gold about | click:About Us |
| sh06 | goal_not_in_map |  |  |
| sh07 | goal_not_in_map |  |  |
| sh08 | valid |  | click:<slot> |
| sh09 | valid |  | click:<slot> → click:Add to Cart |
| sh10 | invalid_route | ends at gold product | click:<slot> |
| sh11 | valid |  | type:Name → type:Email → type:Comment → submit:Post comment |
| sh12 | invalid_route | ends at gold about | click:About Us |
| sh13 | goal_out_of_scope |  |  |
