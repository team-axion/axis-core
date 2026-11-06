# 지도 완전성 결과 (자동 생성: python -m eval.completeness_report, 손으로 고치지 말 것)

해석과 한계는 docs/map-completeness.md. LLM 호출 0.

## 1. 픽스처: 정답 대비 완전성, 설정별 [측정]

칸: 문서 로드(빌더가 센 문서 요청), 상태R = core 정답 상태 재현율, 과병합 = 지도 상태 중 정답 둘 이상을 먹은 몫, 간선R = core 전이 (src, 요소, dst) 재현율,
종류별 = 출발이 core인 정답 전이 중 도착까지 맞은 몫(commit은 요소 발견), 목표 = 과제 정답 목표가 지도에 있음 / 있고 plan()으로 감 / 그 경로가 정답에서도 맞음,
확인 목표 = needs-confirmation 과제의 목표 도달. `-` = 그 종류 정답 전이 없음.

### mini-admin

| 설정 | 문서 로드 | 상태 | 상태R | 과병합 | 간선R | link | nav | form_step | modal | inplace | collection | commit 발견 | 목표 있음 | 목표 도달 | 경로 유효 | 확인 목표 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eval-map | 0 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| base | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| base-r2 | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| d1 | 37 | 11 | 0.83 | 0.00 | 0.71 | 1.00 | 0.73 | - | 0.18 | 0.71 | 0.50 | 1.00 (5) | 0.95 | 0.95 | 0.95 | 1.00 |
| d3 | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| loads1 | 49 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| pl20 | 18 | 5 | 0.42 | 0.00 | 0.18 | 0.67 | 0.19 | - | 0.00 | 0.00 | 0.17 | 0.60 (5) | 0.40 | 0.40 | 0.40 | 0.50 |
| pl40 | 37 | 11 | 0.83 | 0.00 | 0.71 | 1.00 | 0.73 | - | 0.18 | 0.71 | 0.50 | 1.00 (5) | 0.95 | 0.95 | 0.95 | 1.00 |
| pl80 | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| mv-off | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| sf | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| sf+mv-off | 59 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |
| rs-budget | 49 | 13 | 0.92 | 0.00 | 0.83 | 1.00 | 0.81 | - | 0.18 | 1.00 | 1.00 | 1.00 (5) | 1.00 | 1.00 | 1.00 | 1.00 |

### shop-site

| 설정 | 문서 로드 | 상태 | 상태R | 과병합 | 간선R | link | nav | form_step | modal | inplace | collection | commit 발견 | 목표 있음 | 목표 도달 | 경로 유효 | 확인 목표 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eval-map | 41 | 8 | 0.86 | 0.38 | 0.23 | 0.00 | 0.23 | - | - | - | 0.50 | 0.75 (4) | 1.00 | 1.00 | 0.67 | 1.00 |
| base | 47 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| base-r2 | 47 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| d1 | 28 | 7 | 0.71 | 0.14 | 0.23 | 0.00 | 0.24 | - | - | - | 0.25 | 0.00 (4) | 0.83 | 0.83 | 0.58 | 0.00 |
| d3 | 47 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| loads1 | 37 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| pl20 | 17 | 5 | 0.36 | 0.00 | 0.20 | 0.00 | 0.21 | - | - | - | 0.25 | 0.00 (4) | 0.42 | 0.42 | 0.42 | 0.00 |
| pl40 | 39 | 9 | 0.86 | 0.22 | 0.28 | 0.20 | 0.28 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| pl80 | 47 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| mv-off | 57 | 17 | 0.79 | 0.00 | 0.65 | 0.60 | 0.65 | - | - | - | 1.00 | 0.25 (4) | 0.92 | 0.92 | 0.92 | 1.00 |
| sf | 47 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |
| sf+mv-off | 57 | 17 | 0.79 | 0.00 | 0.65 | 0.60 | 0.65 | - | - | - | 1.00 | 0.25 (4) | 0.92 | 0.92 | 0.92 | 1.00 |
| rs-budget | 37 | 9 | 0.86 | 0.22 | 0.30 | 0.20 | 0.30 | - | - | - | 0.50 | 0.25 (4) | 1.00 | 1.00 | 0.75 | 1.00 |

### saesol-gov

| 설정 | 문서 로드 | 상태 | 상태R | 과병합 | 간선R | link | nav | form_step | modal | inplace | collection | commit 발견 | 목표 있음 | 목표 도달 | 경로 유효 | 확인 목표 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eval-map | 157 | 30 | 0.79 | 0.23 | 0.18 | 0.15 | 0.18 | 0.00 | 0.50 | 0.07 | 0.43 | 0.25 (8) | 0.65 | 0.65 | 0.58 | 0.33 |
| base | 130 | 30 | 0.79 | 0.23 | 0.18 | 0.15 | 0.18 | 0.00 | 0.50 | 0.07 | 0.43 | 0.25 (8) | 0.65 | 0.65 | 0.58 | 0.33 |
| base-r2 | 130 | 30 | 0.79 | 0.23 | 0.18 | 0.15 | 0.18 | 0.00 | 0.50 | 0.07 | 0.43 | 0.25 (8) | 0.65 | 0.65 | 0.58 | 0.33 |
| d1 | 46 | 14 | 0.46 | 0.29 | 0.06 | 0.09 | 0.07 | 0.00 | 0.00 | 0.03 | 0.07 | 0.00 (8) | 0.23 | 0.23 | 0.19 | 0.00 |
| d4 | 133 | 30 | 0.79 | 0.23 | 0.19 | 0.15 | 0.18 | 0.00 | 0.50 | 0.07 | 0.43 | 0.25 (8) | 0.65 | 0.65 | 0.58 | 0.33 |
| loads1 | 110 | 30 | 0.79 | 0.23 | 0.18 | 0.15 | 0.18 | 0.00 | 0.50 | 0.07 | 0.43 | 0.25 (8) | 0.65 | 0.65 | 0.58 | 0.33 |
| pl20 | 17 | 4 | 0.29 | 0.25 | 0.01 | 0.03 | 0.01 | 0.00 | 0.00 | 0.00 | 0.07 | 0.00 (8) | 0.13 | 0.13 | 0.13 | 0.00 |
| pl40 | 40 | 13 | 0.42 | 0.23 | 0.06 | 0.09 | 0.07 | 0.00 | 0.00 | 0.03 | 0.07 | 0.00 (8) | 0.23 | 0.23 | 0.19 | 0.00 |
| pl80 | 79 | 21 | 0.63 | 0.29 | 0.11 | 0.09 | 0.11 | 0.00 | 0.50 | 0.05 | 0.29 | 0.12 (8) | 0.45 | 0.45 | 0.39 | 0.17 |
| mv-off | 156 | 49 | 0.88 | 0.18 | 0.55 | 0.55 | 0.61 | 0.00 | 0.50 | 0.09 | 0.57 | 0.25 (8) | 0.71 | 0.71 | 0.71 | 0.33 |
| sf | 137 | 33 | 0.81 | 0.27 | 0.19 | 0.18 | 0.19 | 0.00 | 0.50 | 0.07 | 0.43 | 0.50 (8) | 0.71 | 0.71 | 0.65 | 0.50 |
| sf+mv-off | 173 | 56 | 0.92 | 0.25 | 0.58 | 0.61 | 0.64 | 0.00 | 1.00 | 0.09 | 0.57 | 1.00 (8) | 0.97 | 0.97 | 0.97 | 1.00 |
| rs-budget | 93 | 25 | 0.73 | 0.28 | 0.14 | 0.15 | 0.14 | 0.00 | 0.50 | 0.05 | 0.36 | 0.12 (8) | 0.52 | 0.52 | 0.45 | 0.17 |

### riverside-lib

| 설정 | 문서 로드 | 상태 | 상태R | 과병합 | 간선R | link | nav | form_step | modal | inplace | collection | commit 발견 | 목표 있음 | 목표 도달 | 경로 유효 | 확인 목표 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| eval-map | 152 | 34 | 0.85 | 0.12 | 0.59 | 0.71 | 0.60 | 0.00 | 0.67 | 0.14 | 0.89 | 0.73 (41) | 0.78 | 0.72 | 0.72 | 0.50 |
| base | 122 | 34 | 0.85 | 0.12 | 0.59 | 0.76 | 0.60 | 0.00 | 0.67 | 0.14 | 0.89 | 0.73 (41) | 0.78 | 0.72 | 0.72 | 0.50 |
| base-r2 | 122 | 34 | 0.85 | 0.12 | 0.59 | 0.76 | 0.60 | 0.00 | 0.67 | 0.14 | 0.89 | 0.73 (41) | 0.78 | 0.72 | 0.72 | 0.50 |
| d1 | 38 | 12 | 0.27 | 0.08 | 0.15 | 0.14 | 0.20 | 0.00 | 0.00 | 0.04 | 0.22 | 0.24 (41) | 0.38 | 0.38 | 0.38 | 0.33 |
| d4 | 128 | 35 | 0.88 | 0.11 | 0.63 | 0.81 | 0.63 | 0.00 | 1.00 | 0.16 | 0.89 | 0.78 (41) | 0.84 | 0.78 | 0.78 | 0.67 |
| loads1 | 101 | 34 | 0.85 | 0.12 | 0.59 | 0.76 | 0.60 | 0.00 | 0.67 | 0.14 | 0.89 | 0.73 (41) | 0.78 | 0.72 | 0.72 | 0.50 |
| pl20 | 17 | 4 | 0.12 | 0.00 | 0.04 | 0.14 | 0.02 | 0.00 | 0.00 | 0.00 | 0.22 | 0.12 (41) | 0.25 | 0.25 | 0.25 | 0.17 |
| pl40 | 38 | 12 | 0.27 | 0.08 | 0.15 | 0.14 | 0.20 | 0.00 | 0.00 | 0.04 | 0.22 | 0.24 (41) | 0.38 | 0.38 | 0.38 | 0.33 |
| pl80 | 78 | 23 | 0.58 | 0.09 | 0.37 | 0.62 | 0.38 | 0.00 | 0.33 | 0.10 | 0.44 | 0.46 (41) | 0.59 | 0.59 | 0.59 | 0.50 |
| mv-off | 130 | 38 | 0.94 | 0.08 | 0.67 | 0.76 | 0.70 | 0.00 | 0.67 | 0.17 | 0.89 | 0.83 (41) | 0.84 | 0.84 | 0.84 | 0.58 |
| sf | 133 | 37 | 0.91 | 0.14 | 0.65 | 0.95 | 0.65 | 0.00 | 1.00 | 0.16 | 0.89 | 0.85 (41) | 0.94 | 0.88 | 0.88 | 0.92 |
| sf+mv-off | 141 | 41 | 1.00 | 0.10 | 0.73 | 0.95 | 0.75 | 0.00 | 1.00 | 0.19 | 0.89 | 0.95 (41) | 1.00 | 1.00 | 1.00 | 1.00 |
| rs-budget | 81 | 28 | 0.73 | 0.11 | 0.47 | 0.67 | 0.50 | 0.00 | 0.33 | 0.10 | 0.78 | 0.63 (41) | 0.72 | 0.66 | 0.66 | 0.50 |

## 2. 빠진 것의 원인 (픽스처, 설정 base / eval-map) [측정 + 규칙 판단]

원인 하나씩(우선순위 risky > form_step > over_merge > budget > 나머지, `eval/completeness_gold.py`). 빠진 core 정답 상태는 부모가 빠진 경우 부모 원인을 물려받음(via_upstream).

| 사이트 | 설정 | 빠진 core 상태 | 상태 원인 | 못 맞춘 전이(출발 core, commit/off_site 뺌) | 전이 원인 |
|---|---|---|---|---|---|
| mini-admin | eval-map | 1 (부모 원인 0) | {'off_site': 1} | 30 | {'off_site': 11, 'upstream_missing': 10, 'interaction_not_copied': 9} |
| mini-admin | base | 1 (부모 원인 0) | {'off_site': 1} | 30 | {'off_site': 11, 'upstream_missing': 10, 'interaction_not_copied': 9} |
| mini-admin | sf | 1 (부모 원인 0) | {'off_site': 1} | 30 | {'off_site': 11, 'upstream_missing': 10, 'interaction_not_copied': 9} |
| shop-site | eval-map | 2 (부모 원인 0) | {'requires_state': 2} | 119 | {'template_over_merge': 92, 'upstream_missing': 24, 'unvisited_budget': 2, 'not_observed': 1} |
| shop-site | base | 2 (부모 원인 0) | {'requires_state': 2} | 109 | {'template_over_merge': 64, 'upstream_missing': 24, 'not_observed': 21} |
| shop-site | sf | 2 (부모 원인 0) | {'requires_state': 2} | 109 | {'template_over_merge': 64, 'upstream_missing': 24, 'not_observed': 21} |
| saesol-gov | eval-map | 11 (부모 원인 5) | {'template_over_merge': 6, 'wrong_dst': 4, 'risky_skipped': 1} | 540 | {'template_over_merge': 280, 'upstream_missing': 124, 'interaction_not_copied': 85, 'not_observed': 42, 'unvisited_budget': 7, 'wrong_dst': 1, 'risky_skipped': 1} |
| saesol-gov | base | 11 (부모 원인 5) | {'template_over_merge': 6, 'wrong_dst': 4, 'risky_skipped': 1} | 540 | {'template_over_merge': 280, 'upstream_missing': 124, 'interaction_not_copied': 85, 'not_observed': 42, 'unvisited_budget': 7, 'wrong_dst': 1, 'risky_skipped': 1} |
| saesol-gov | sf | 10 (부모 원인 5) | {'template_over_merge': 6, 'wrong_dst': 4} | 536 | {'template_over_merge': 282, 'upstream_missing': 112, 'interaction_not_copied': 90, 'not_observed': 44, 'unvisited_budget': 7, 'wrong_dst': 1} |
| riverside-lib | eval-map | 5 (부모 원인 0) | {'template_over_merge': 3, 'risky_skipped': 1, 'unvisited_budget': 1} | 172 | {'interaction_not_copied': 74, 'template_over_merge': 50, 'upstream_missing': 35, 'unvisited_budget': 8, 'risky_skipped': 3, 'not_observed': 2} |
| riverside-lib | base | 5 (부모 원인 0) | {'template_over_merge': 3, 'risky_skipped': 1, 'unvisited_budget': 1} | 171 | {'interaction_not_copied': 74, 'template_over_merge': 50, 'upstream_missing': 35, 'unvisited_budget': 7, 'risky_skipped': 3, 'not_observed': 2} |
| riverside-lib | sf | 3 (부모 원인 0) | {'template_over_merge': 3} | 156 | {'interaction_not_copied': 79, 'template_over_merge': 53, 'upstream_missing': 18, 'unvisited_budget': 4, 'not_observed': 2} |

base 합계: 상태 {'template_over_merge': 9, 'wrong_dst': 4, 'requires_state': 2, 'risky_skipped': 2, 'off_site': 1, 'unvisited_budget': 1}, 전이 {'template_over_merge': 394, 'upstream_missing': 193, 'interaction_not_copied': 168, 'not_observed': 65, 'unvisited_budget': 14, 'off_site': 11, 'risky_skipped': 4, 'wrong_dst': 1}

## 3. 행동 종류별 (base, 4 픽스처 합) [측정]

| 종류 | 정답 전이 | 요소 발견 | 도착까지 맞음 | 못 맞춘 원인 |
|---|---|---|---|---|
| nav | 771 | 0.50 | 0.37 | {'template_over_merge': 291, 'upstream_missing': 131, 'not_observed': 50, 'off_site': 11} |
| inplace_ui | 302 | 0.66 | 0.12 | {'interaction_not_copied': 156, 'template_over_merge': 66, 'upstream_missing': 39, 'unvisited_budget': 6} |
| off_site | 111 | 0.58 | 0.58 | {'template_over_merge': 26, 'upstream_missing': 19, 'not_observed': 2} |
| link | 62 | 0.61 | 0.40 | {'template_over_merge': 14, 'upstream_missing': 9, 'not_observed': 9, 'risky_skipped': 4} |
| commit | 58 | 0.66 | 0.66 | {'template_over_merge': 9, 'upstream_missing': 9, 'not_observed': 2} |
| other | 49 | 0.57 | 0.37 | {'upstream_missing': 12, 'template_over_merge': 9, 'unvisited_budget': 6, 'interaction_not_copied': 4} |
| collection_item | 33 | 0.73 | 0.67 | {'not_observed': 6, 'template_over_merge': 4, 'wrong_dst': 1} |
| modal_opener | 16 | 0.88 | 0.31 | {'interaction_not_copied': 8, 'upstream_missing': 2, 'unvisited_budget': 1} |
| form_step | 10 | 0.20 | 0.00 | {'template_over_merge': 10} |

## 4. 포화: 문서 로드 대비 발견 (픽스처 base 빌드의 발견 기록) [측정]

상태 = 그 시점까지 만든 상태 수(끝 템플릿 합치기 전), 본 URL = 후보 요소에서 본 같은 출처 href(방문 안 한 것 포함).
'50% 로드에서' = 전체 문서 로드의 절반을 썼을 때 최종 상태 수의 몇 %를 찾았나. '마지막 20%' = 마지막 20% 로드 동안 새 상태 수.

| 사이트 | 설정 | 문서 로드 | 상태 | 25% 로드 | 50% 로드 | 75% 로드 | 마지막 20% 새 상태 | 본 URL(끝) | 마지막 20% 새 URL |
|---|---|---|---|---|---|---|---|---|---|
| mini-admin | base | 59 | 13 | 23% | 69% | 92% | 1 | 57 | 19 |
| mini-admin | sf | 59 | 13 | 23% | 69% | 92% | 1 | 55 | 17 |
| mini-admin | rs-budget | 49 | 13 | 31% | 77% | 92% | 1 | 53 | 7 |
| shop-site | base | 47 | 10 | 30% | 70% | 90% | 1 | 19 | 1 |
| shop-site | sf | 47 | 10 | 30% | 70% | 90% | 1 | 19 | 1 |
| shop-site | rs-budget | 37 | 10 | 30% | 80% | 90% | 0 | 19 | 1 |
| saesol-gov | base | 130 | 31 | 32% | 58% | 81% | 6 | 56 | 19 |
| saesol-gov | sf | 137 | 34 | 32% | 56% | 79% | 7 | 56 | 19 |
| saesol-gov | rs-budget | 93 | 26 | 35% | 62% | 88% | 2 | 56 | 19 |
| riverside-lib | base | 122 | 34 | 26% | 53% | 76% | 6 | 66 | 22 |
| riverside-lib | sf | 133 | 37 | 27% | 51% | 78% | 8 | 66 | 16 |
| riverside-lib | rs-budget | 81 | 28 | 25% | 57% | 75% | 5 | 66 | 31 |

![saturation](../../docs/figures/completeness-saturation-fixtures.svg)

## 5. 빌더 변경별 완전성 이득 / 추가 문서 로드 (base 대비, 4 픽스처) [측정]

Δ = 변형 − base(사이트별 차이의 평균). '100 로드당' = Δ목표 도달 / (Δ문서 로드 합 / 100), 로드가 줄면 '줄인 로드의 값'.

| 변형 | Δ문서 로드(합) | Δ목표 도달(평균) | Δ경로 유효 | Δ간선R core | Δcommit 발견 | Δ상태R core | Δ과병합 | 100 로드당 Δ목표 도달 |
|---|---|---|---|---|---|---|---|---|
| base-r2 (n=4) | +0 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | - |
| d1 (n=4) | -209 | -0.245 | -0.237 | -0.187 | -0.247 | -0.282 | -0.015 | +0.117 |
| depth +1 (n=4) | +9 | +0.016 | +0.016 | +0.012 | +0.012 | +0.008 | -0.001 | +0.173 |
| loads1 (n=4) | -61 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | -0.000 |
| pl20 (n=4) | -289 | -0.542 | -0.463 | -0.368 | -0.377 | -0.557 | -0.081 | +0.188 |
| pl40 (n=4) | -204 | -0.203 | -0.195 | -0.174 | -0.184 | -0.256 | -0.009 | +0.100 |
| pl80 (n=4) | -95 | -0.080 | -0.080 | -0.074 | -0.098 | -0.107 | +0.005 | +0.084 |
| mv-off (n=4) | +44 | +0.027 | +0.105 | +0.197 | +0.024 | +0.029 | -0.078 | +0.060 |
| sf (n=4) | +18 | +0.055 | +0.055 | +0.018 | +0.093 | +0.020 | +0.014 | +0.307 |
| sf+mv-off (n=4) | +72 | +0.130 | +0.209 | +0.220 | +0.242 | +0.054 | -0.056 | +0.181 |
| rs-budget (n=4) | -98 | -0.048 | -0.048 | -0.041 | -0.056 | -0.045 | +0.009 | +0.049 |

## 6. 카드의 '단어 칸 *' 표시 vs 정답 과병합 (픽스처 eval-map + base, 페이지 상태) [측정]

TP 19, FP 10, FN 8 → 정밀도 0.66, 재현율 0.70. (정답 없는 실사이트에서 과병합 '노출'로만 쓰는 근거)

## 7. 실사이트 추정 (정답 없음) [측정, 추정치는 추론 포함]

### 7.1 지도 카드 (지도만)

| 사이트 | 버전 | 상태 | 문서 로드 | cap | 도착 모름(사이트 안) | 예산 frontier | 위험 건너뜀 | 상호작용 뒤 상태 | 여는 행동 결과 모름 | 단어 '*' 상태 | entry 도달 | 게이트 제안 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| govuk | govuk-20261106-33660c | 18 | 101 | max_clicks,max_states,page_budget | 0.61 | 0.46 | 42 | 0.11 | 0.00 | 0.38 | 0.94 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |
| datago | datago-20261106-8023fa | 18 | 74 | max_clicks,page_budget | 0.87 | 0.58 | 32 | 0.39 | 0.00 | 0.00 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share |
| konkuk | konkuk-20261106-427652 | 8 | 75 | max_clicks,page_budget | 0.90 | 0.52 | 17 | 0.62 | 0.00 | 0.67 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |
| sauce | sauce-20261106-12b701 | 10 | 116 | max_page_loads | 0.20 | 0.06 | 24 | 0.00 | - | 0.10 | 1.00 | 통과 |
| dmv | dmv-20261106-829ece | 5 | 44 | site_stopped | 0.79 | 0.66 | 9 | 0.40 | 0.00 | 0.67 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |

### 7.2 도착 모름 사유 묶음, 깊이별 frontier (c)

| 사이트 | 사유 묶음 | 깊이별 (상태 / 전이 / 모름) |
|---|---|---|
| govuk | {'unvisited_budget': 298, 'off_site': 69, 'risky_skipped': 42, 'interaction_not_copied': 32, 'dynamic_js': 17} | d0: 1 / 35 / 17; d1: 16 / 653 / 428; d2: 1 / 22 / 13 |
| datago | {'unvisited_budget': 341, 'off_site': 110, 'interaction_not_copied': 73, 'dynamic_js': 64, 'risky_skipped': 32} | d0: 1 / 47 / 27; d1: 10 / 394 / 351; d2: 7 / 254 / 242 |
| konkuk | {'off_site': 166, 'unvisited_budget': 165, 'dynamic_js': 91, 'risky_skipped': 17, 'interaction_not_copied': 14} | d0: 1 / 70 / 61; d1: 7 / 415 / 392 |
| sauce | {'off_site': 86, 'risky_skipped': 24, 'unvisited_budget': 13, 'robots': 6} | d0: 1 / 26 / 10; d1: 6 / 180 / 75; d2: 3 / 95 / 44 |
| dmv | {'unvisited_budget': 85, 'off_site': 29, 'risky_skipped': 9, 'dynamic_js': 4, 'interaction_not_copied': 4} | d0: 1 / 40 / 31; d1: 4 / 118 / 100 |

### 7.3 상호작용 뒤에만 있는 것 (d)

| 사이트 | 상태 종류 | 상호작용 뒤 상태 몫 | 상호작용 뒤 전이 몫 | 여는 행동(결과 모름) | 여는 요소 결과 한 번도 못 봄 |
|---|---|---|---|---|---|
| govuk | {'page': 16, 'menu': 2} | 0.11 | 0.10 | 34 (32) | 0/2 |
| datago | {'page': 11, 'modal': 7} | 0.39 | 0.43 | 83 (73) | 0/10 |
| konkuk | {'hover': 4, 'page': 3, 'tab': 1} | 0.62 | 0.55 | 19 (14) | 0/5 |
| sauce | {'page': 10} | 0.00 | 0.00 | 0 (0) | 0/0 |
| dmv | {'page': 3, 'modal': 2} | 0.40 | 0.18 | 6 (4) | 0/2 |

### 7.4 HTML 링크 BFS 포화 (a) + 독립 표본 (b)

받기: 익명 GET, robots 지킴, 2 s 간격, 사이트당 상한 60(robots.txt·사이트맵·리다이렉트 포함). BFS는 JS 없이 HTML 링크만이라 빌더 크롤과 다르다.
표본 맞춤: 정확 = 지도가 방문한 URL, 템플릿 = 정확 또는 페이지 상태 url_template에 맞음, 좁은 템플릿 = 첫 칸 '*' 템플릿(/*) 빼고.

| 사이트 | 요청(상한) | BFS 쪽 | 템플릿(받은 쪽) | 마지막 20% 새 템플릿/쪽 | 발견 URL / 템플릿 | 사이트맵 URL | 사이트맵 표본: 정확 / 템플릿 / 좁은 | 링크 표본: 정확 / 템플릿 / 좁은 | Chapman 템플릿 수(사이트맵) | 지도 몫 |
|---|---|---|---|---|---|---|---|---|---|---|
| govuk | 60 (60) | 56 | 23 | 0.46 | 1542 / 350 | 50000 | 0/60 / 0/60 [0.0, 0.0602] / 0/60 [0.0, 0.0602] | 0/60 / 9/60 [0.081, 0.2611] / 2/60 [0.0092, 0.1136] | 152.0 [24, 346.0] (m=0, 불안정) | 0.11 [0.0462, 0.6667] |
| datago | 60 (60) | 57 | 49 | 0.82 | 130 / 93 | 0 | - | 4/60 / 4/60 [0.0262, 0.1593] / 4/60 [0.0262, 0.1593] | -  | -  |
| konkuk | 4 (60) | 0 | - | - | - / - | 0 | - | 0/1 / 0/1 [0.0, 0.7935] / 0/1 [0.0, 0.7935] | -  | -  |
| sauce | 36 (60) | 27 | 13 | 0.00 | 29 / 15 | 17 | 5/17 / 5/17 [0.1328, 0.5313] / 5/17 [0.1328, 0.5313] | 9/29 / 11/29 [0.2269, 0.56] / 11/29 [0.2269, 0.56] | 10.4 [10, 12.0] | 0.86 [0.7524, 0.9] |
| dmv | - | not fetched (site stopped with HTTP 403 during the realsite build) | | | | | | | | |

![realsite saturation](../../docs/figures/completeness-saturation-realsite.svg)

### 7.5 빌드 사이 안정성 (e)

| 사이트 | 두 빌드 | 상태 수 | 상태 키 Jaccard | 행동 키 Jaccard | 공통 행동 dst 일치 | ID Jaccard 상태/행동 | 한쪽에만 있는 상태(예) |
|---|---|---|---|---|---|---|---|
| mini-admin | 픽스처 같은 설정 두 번 | [13, 13] | 1.0 | 1.0 | 1.00 (146) | 1.0 / 1.0 |  |
| shop-site | 픽스처 같은 설정 두 번 | [8, 8] | 1.0 | 1.0 | 1.00 (85) | 1.0 / 1.0 |  |
| saesol-gov | 픽스처 같은 설정 두 번 | [30, 30] | 1.0 | 1.0 | 1.00 (267) | 1.0 / 1.0 |  |
| riverside-lib | 픽스처 같은 설정 두 번 | [33, 33] | 1.0 | 1.0 | 1.00 (329) | 1.0 / 1.0 |  |
| govuk | 같은 크롤 HAR, 빌더 depth 2 vs 1(오프라인 재빌드) | [18, 18] | 1.0 | 1.0 | 1.00 (218) | 1.0 / 1.0 |  |
| datago | 같은 크롤 HAR, 빌더 depth 2 vs 1(오프라인 재빌드) | [18, 16] | 0.5455 | 0.5766 | 0.98 (64) | 0.5455 / 0.577 | /llm/sch/curation/curationList.do [o=;e=;s=]; /tcs/eds/ctm/selectContestDataList.do [o=;e=;s=]; / [o=;e=;s=tab:공지사항 선택됨,tab:인기 데이터 파일 데이터,tab:최신 데이터 파일 데이터]; /  |
| konkuk | 같은 크롤 HAR, 빌더 depth 2 vs 1(오프라인 재빌드) | [7, 6] | 0.8571 | 0.8168 | 1.00 (35) | 0.875 / 0.8407 | /*/*/subview.do [o=;e=;s=] |
| sauce | 같은 크롤 HAR, 빌더 depth 2 vs 1(오프라인 재빌드) | [9, 7] | 0.7778 | 0.731 | 1.00 (75) | 0.5455 / 0.5272 | /blogs/news/* [o=;e=;s=]; /products/flower-print-jeans [o=;e=;s=] |
| govuk-demo | 같은 설정(depth 1, 상태 12, 클릭 30, 문서 44), 2026-10-29 vs 11-06 라이브, 빌더 0.1 vs 0.1.1 | [11, 11] | 0.8333 | 0.8317 | 1.00 (45) | 0.8333 / 0.8357 | /government/*/* [o=;e=;s=]; /cost-of-living [o=;e=;s=] |

### 7.6 실사이트 과제 목표가 지도에 있나 + S0 실패 나누기 (f, LLM 0)

목표 위치: state/action = 정답 화면/요소가 지도에 있음, link_only = 정답으로 가는 링크만 있음(도착 모름), not_in_map = 없음. S0 = results/realsite/fix1(마지막 단계 확인 수정 뒤, 휴리스틱 라벨).

| 사이트 | 과제(unreachable 뺌) | 목표 위치 | 지도에 있고 plan() 됨 | 작성자 map_goal과 일치 | S0 에피소드: 위치/결과 | S0 실패 끝 모양 |
|---|---|---|---|---|---|---|
| govuk | 12 | {'state': 8, 'link_only': 1, 'not_in_map': 1, 'action': 2} | 10 | 12/12 | {'in_map/fail': 32, 'in_map/success': 8, 'link_only/fail': 4, 'not_in_map/fail': 4} | {'in_map/not_found': 25, 'in_map/done': 5, 'link_only/not_found': 3, 'link_only/error': 1, 'not_in_map/not_found': 3, 'not_in_map/action_budget': 1, 'in_map/error': 2} |
| datago | 12 | {'state': 9, 'action': 3} | 12 | 12/12 | {'in_map/fail': 26, 'in_map/success': 10} | {'in_map/not_found': 3, 'in_map/done': 8, 'in_map/error': 4, 'in_map/action_budget': 6, 'in_map/stopped_at_confirm': 5} |
| konkuk | 14 | {'action': 13, 'not_in_map': 1} | 13 | 14/14 | {'in_map/fail': 30, 'in_map/success': 9, 'not_in_map/fail': 3} | {'in_map/action_budget': 24, 'in_map/not_found': 3, 'in_map/lost': 1, 'not_in_map/not_found': 1, 'not_in_map/done': 1, 'not_in_map/lost': 1, 'in_map/stopped_at_confirm': 2} |
| sauce | 9 | {'state': 5, 'action': 4} | 9 | 9/9 | {'in_map/fail': 28, 'in_map/success': 8} | {'in_map/not_found': 25, 'in_map/stopped_at_confirm': 3} |

## 8. 완전성 카드 한 줄씩 (지도만 부분, 게이트 제안은 적용 안 함)

| 사이트 | 버전 | 상태 | 문서 로드 | cap | 도착 모름(사이트 안) | 예산 frontier | 위험 건너뜀 | 상호작용 뒤 상태 | 여는 행동 결과 모름 | 단어 '*' 상태 | entry 도달 | 게이트 제안 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mini-admin | mini-admin-20261106-f31999 | 13 | 59 | - | 0.15 | 0.00 | 6 | 0.23 | 0.00 | 0.00 | 1.00 | 통과 |
| shop-site | shop-site-20261106-c3323f | 9 | 47 | - | 0.09 | 0.01 | 0 | 0.00 | - | 0.56 | 1.00 | 미달: suspect_template_share |
| saesol-gov | saesol-gov-20261106-b2d8a9 | 30 | 130 | - | 0.41 | 0.02 | 3 | 0.37 | 0.08 | 0.42 | 1.00 | 미달: suspect_template_share |
| riverside-lib | riverside-lib-20261106-021619 | 34 | 122 | - | 0.43 | 0.02 | 42 | 0.35 | 0.20 | 0.09 | 0.97 | 통과 |
| govuk | govuk-20261106-33660c | 18 | 101 | max_clicks,max_states,page_budget | 0.61 | 0.46 | 42 | 0.11 | 0.00 | 0.38 | 0.94 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |
| datago | datago-20261106-8023fa | 18 | 74 | max_clicks,page_budget | 0.87 | 0.58 | 32 | 0.39 | 0.00 | 0.00 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share |
| konkuk | konkuk-20261106-427652 | 8 | 75 | max_clicks,page_budget | 0.90 | 0.52 | 17 | 0.62 | 0.00 | 0.67 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |
| sauce | sauce-20261106-12b701 | 10 | 116 | max_page_loads | 0.20 | 0.06 | 24 | 0.00 | - | 0.10 | 1.00 | 통과 |
| dmv | dmv-20261106-829ece | 5 | 44 | site_stopped | 0.79 | 0.66 | 9 | 0.40 | 0.00 | 0.67 | 1.00 | 미달: unknown_rate_excl_offsite, budget_frontier_share, suspect_template_share |

