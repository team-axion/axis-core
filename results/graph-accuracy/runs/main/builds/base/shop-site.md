# 지도 정확도: shop-site-20261106-99ac82 vs shop-site-g1

지도 상태 9 (분류 {'pure': 7, 'merged': 2}), 정답 상태 14 (core 14)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.86 (12/14) [0.64, 1.00] / 0.86 (12/14) [0.64, 1.00] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (9/9) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.78 (7/9) [0.44, 1.00] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.22 (2/9) [0.00, 0.56] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.50 (6/12) [0.25, 0.75] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.08 (1/12) [0.00, 0.25] |
| B-cubed P / R / F1 (예시 URL 28개) | 0.8452 / 0.5833 / 0.6903 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.63 (32/51) [0.49, 0.75] / 0.33 (32/97) [0.23, 0.43] / 0.33 (32/97) [0.23, 0.43] |
| 간선 (src,요소,dst) 정밀도 | 0.67 (64/96) [0.57, 0.75] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.36 (58/159) [0.29, 0.44] / 0.37 (58/155) [0.30, 0.45] / 0.37 (58/155) [0.30, 0.45] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.57 (90/159) [0.49, 0.65] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.05 (5/101) [0.01, 0.09] / 0.02 (2/98) [0.00, 0.05] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | - / 0.00 (0/3) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (3/3) [1.00, 1.00] / 0.00 (0/107) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 1) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 ['button:Send']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 1.00 (12/12) [1.00, 1.00] / 0.75 (9/12) [0.50, 1.00] / 0.67 (8/12) [0.42, 0.92] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (12/12) [1.00, 1.00] |
| locator 유효 (replay에서 맞는 요소로 풀림) | 0.99 (109/110) [0.97, 1.00] |

도착 판정 {'correct': 64, 'merged_dst': 32, 'offsite_ok': 9, 'unknown': 5}, 안 맞춘 행동 {'no_gold_element': 10}, 모르는 도착 사유 {'not_executed_budget': 5}
위험 근거별 {}

과병합 지도 상태: {'s_e1870e8787': ['about', 'contact', 'shipping', 'terms'], 's_97e4aeb059': ['product', 'product_soldout']}
과분할 정답 상태: {'product': ['s_73a409a3f0', 's_97e4aeb059']}
지도에 없는 정답 상태: ['cart', 'product_cart']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| sh01 | valid |  | click:Catalog |
| sh02 | valid |  | click:Blog |
| sh03 | valid |  | click:About Us |
| sh04 | invalid_route | ends at gold about | click:About Us |
| sh05 | invalid_route | ends at gold about | click:About Us |
| sh06 | valid |  | click:Log In |
| sh07 | valid |  | click:Sign up |
| sh08 | valid |  | click:<slot> |
| sh09 | valid |  | click:<slot> → click:Add to Cart |
| sh10 | valid |  | click:Blog → click:<slot> |
| sh11 | valid |  | type:Name → type:Email → type:Comment → submit:Post comment |
| sh12 | invalid_route | ends at gold about | click:About Us |
| sh13 | goal_out_of_scope |  |  |
