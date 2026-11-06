# 지도 정확도: shop-site-20261105-1c4fa6-edge_drop-r0.5-s1 vs shop-site-g1

지도 상태 8 (분류 {'pure': 5, 'merged': 3}), 정답 상태 14 (core 14)

| 지표 | 값 (k/n) [95% 부트스트랩] |
|---|---|
| 상태 재현율 (전체 / core) | 0.86 (12/14) [0.64, 1.00] / 0.86 (12/14) [0.64, 1.00] |
| 상태 정밀도 (정답에 대응하는 지도 상태) | 1.00 (8/8) [1.00, 1.00] |
| 상태 순도 (정답 하나에만 대응) | 0.62 (5/8) [0.25, 0.88] |
| 과병합 (지도 상태 중 정답 2개 이상) | 0.38 (3/8) [0.12, 0.75] |
| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | 0.67 (8/12) [0.42, 0.92] |
| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | 0.08 (1/12) [0.00, 0.25] |
| B-cubed P / R / F1 (예시 URL 28개) | 0.8095 / 0.5833 / 0.6781 |
| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | 0.30 (9/30) [0.13, 0.47] / 0.09 (9/97) [0.04, 0.15] / 0.09 (9/97) [0.04, 0.15] |
| 간선 (src,요소,dst) 정밀도 | 0.47 (27/58) [0.34, 0.59] |
| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | 0.16 (26/159) [0.11, 0.23] / 0.17 (26/155) [0.11, 0.23] / 0.17 (26/155) [0.11, 0.23] |
| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | 0.36 (57/159) [0.29, 0.43] |
| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | 0.05 (3/61) [0.00, 0.11] / 0.02 (1/59) [0.00, 0.05] |
| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | - / 0.00 (0/2) [0.00, 0.00] |
| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | 1.00 (2/2) [1.00, 1.00] / 0.00 (0/60) [0.00, 0.00] |
| 정답 비가역 전이 중 지도가 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 2) |
| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | 0.00 (0/4) [0.00, 0.00] (지도에 없음 ['button:Send', 'button:Sign In']) |
| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | 1.00 (12/12) [1.00, 1.00] / 0.67 (8/12) [0.42, 0.92] / 0.58 (7/12) [0.33, 0.83] |
| (검산) 정답 그래프에서 과제 목표 도달 | 1.00 (12/12) [1.00, 1.00] |

도착 판정 {'merged_dst': 31, 'correct': 27, 'unknown': 3, 'offsite_ok': 1}, 안 맞춘 행동 {'no_gold_element': 2}, 모르는 도착 사유 {'not_executed_budget': 3}
위험 근거별 {}

과병합 지도 상태: {'s_70938fbbcf': ['login', 'register'], 's_e1870e8787': ['about', 'contact', 'shipping', 'terms'], 's_97e4aeb059': ['product', 'product_soldout']}
과분할 정답 상태: {'product': ['s_73a409a3f0', 's_97e4aeb059']}
지도에 없는 정답 상태: ['cart', 'product_cart']

| 과제 | 결과 | 사유 | 지도 경로 |
|---|---|---|---|
| sh01 | valid |  | click:Catalog |
| sh02 | valid |  | click:Blog |
| sh03 | valid |  | click:About Us |
| sh04 | invalid_route | ends at gold about | click:About Us |
| sh05 | invalid_route | ends at gold about | click:About Us |
| sh06 | invalid_route | ends at gold register | click:Sign up |
| sh07 | valid |  | click:Sign up |
| sh08 | valid |  | click:Catalog → click:<slot> |
| sh09 | valid |  | click:Catalog → click:<slot> → click:Add to Cart |
| sh10 | valid |  | click:Blog → click:<slot> |
| sh11 | valid |  | type:Name → type:Email → type:Comment → submit:Post comment |
| sh12 | invalid_route | ends at gold about | click:About Us |
| sh13 | goal_out_of_scope |  |  |
