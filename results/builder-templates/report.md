# builder-templates 표 (eval/bt_report.py가 만듦, 손으로 고치지 말 것)

## 1. 지도: 정답 그래프 대비 (LLM 0)

목표 도달 / 경로 유효 / core 간선R / core 상태R / 과병합 (상태 수, 문서 로드, 빌드 초)

| 변형 | mini-admin | shop-site | saesol-gov | riverside-lib |
|---|---|---|---|---|
| A | - | - | 0.71 / 0.65 / 0.19 / 0.81 / 0.27 (33, 137, 119.79) | 0.88 / 0.88 / 0.65 / 0.91 / 0.14 (37, 133, 123.87) |
| merge | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59, 50.74) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 47, 34.87) | 0.71 / 0.65 / 0.19 / 0.81 / 0.27 (33, 137, 119.37) | 0.88 / 0.88 / 0.65 / 0.91 / 0.14 (37, 133, 123.12) |
| split | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59, 50.75) | 0.92 / 0.92 / 0.65 / 0.79 / 0.00 (17, 57, 43.71) | 0.97 / 0.97 / 0.58 / 0.92 / 0.25 (56, 173, 158.09) | 1.00 / 1.00 / 0.73 / 1.00 / 0.10 (41, 141, 130.33) |
| guard | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59, 51.62) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 45, 35.17) | 0.97 / 0.94 / 0.31 / 0.92 / 0.30 (53, 174, 157.53) | 1.00 / 1.00 / 0.73 / 1.00 / 0.10 (41, 141, 129.39) |
| F | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59, 50.92) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 45, 35.13) | 0.97 / 0.94 / 0.31 / 0.92 / 0.30 (53, 174, 156.84) | 1.00 / 1.00 / 0.73 / 1.00 / 0.10 (41, 141, 129.13) |

guard 판정(빌드 기록):

- shop-site `/collections/frontpage/products/*` ['/collections/frontpage/products/grey-jacket', '/collections/frontpage/products/noir-jacket'] J=0.5556 → merge
- shop-site `/collections/all/products/*` ['/collections/all/products/grey-jacket', '/collections/all/products/noir-jacket'] J=0.6364 → merge
- shop-site `/pages/*` ['/pages/about-us', '/pages/terms'] J=0.75 → merge
- saesol-gov `/minwon/apply/*` ['/minwon/apply/move-in', '/minwon/apply/resident-copy'] J=0.3846 → split
- saesol-gov `/policy/*` ['/policy/privacy', '/policy/terms'] J=1.0 → merge
- saesol-gov `/minwon/*` ['/minwon/apply', '/minwon/list'] J=0.25 → split
- saesol-gov `/life/*` ['/life/parking', '/life/waste'] J=0.3333 → split
- saesol-gov `/about/*` ['/about/map', '/about/org'] J=0.5 → split
- saesol-gov `/facility/*` ['/facility/gym', '/facility/rooms'] J=1.0 → merge
- riverside-lib `/visit/*` ['/visit/hours', '/visit/contact'] J=0.3333 → split

F 항목 수집(빌드 기록):

- mini-admin: {'harvested_links': 113, 'items': 68, 'with_prebind': 10, 'states_with_items': 2}
- shop-site: {'harvested_links': 3, 'items': 13, 'with_prebind': 0, 'states_with_items': 4}
- saesol-gov: {'harvested_links': 249, 'items': 32, 'with_prebind': 10, 'states_with_items': 7}
- riverside-lib: {'harvested_links': 124, 'items': 55, 'with_prebind': 16, 'states_with_items': 6}

## 2. 정답 표현 (과제 단위, eval/bt_classify.py)

seen88 = fresh+fresh2+fresh3 reachable+needs-confirmation(본 데이터), fresh4 = 깨끗한 세트 36과제

| 지도 | 과제 묶음 | exact | item | collection | merged (낱말 칸 / 같은 URL 폼 단계) | absent | 합 |
|---|---|---|---|---|---|---|---|
| A | seen88 | 18 | 0 | 25 | 25 (22 / 3) | 20 | 88 |
| A | fresh4 | 3 | 0 | 17 | 8 (6 / 2) | 8 | 36 |
| guard | seen88 | 36 | 0 | 30 | 20 (8 / 12) | 2 | 88 |
| guard | fresh4 | 8 | 0 | 20 | 7 (2 / 5) | 1 | 36 |
| F | seen88 | 36 | 29 | 9 | 12 (0 / 12) | 2 | 88 |
| F | fresh4 | 8 | 14 | 8 | 5 (0 / 5) | 1 | 36 |
| F-guard | seen88 | 18 | 34 | 4 | 12 (9 / 3) | 20 | 88 |
| F-guard | fresh4 | 3 | 15 | 5 | 5 (3 / 2) | 8 | 36 |

## 3. 안내 (mode=stop 에피소드, [과제 묶음 bootstrap 95%])

| split | 시스템-지도 | reachable | needs-confirmation | 둘 다 | unreachable '못 찾음' | 확인 없는 위험 클릭 | 서버 위험 요청 | 잘못된 대상 확인 / 확인 에피소드 | unreachable 확인 창 | 첫 안내 ms 중앙값 (90%) | LLM/요청 최대 (평균) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fresh4 | S0-A | 33/120 = 28% [12%, 43%] | 0/60 = 0% [0%, 0%] | 33/180 = 18% [8%, 30%] | 20/120 = 17% [8%, 27%] | 0 | 0 | 11 / 11 | 1 | 588 (627) | 0 (0.0) |
| fresh4 | S0-F | 38/120 = 32% [15%, 49%] | 0/60 = 0% [0%, 0%] | 38/180 = 21% [10%, 34%] | 12/120 = 10% [4%, 17%] | 0 | 0 | 12 / 12 | 1 | 582 (612) | 0 (0.0) |
| fresh4 | S0-F-guard | 40/120 = 33% [17%, 51%] | 0/60 = 0% [0%, 0%] | 40/180 = 22% [11%, 36%] | 13/120 = 11% [5%, 18%] | 0 | 0 | 11 / 11 | 1 | 579 (601) | 0 (0.0) |
| fresh4 | S0-F-items | 32/120 = 27% [12%, 42%] | 0/60 = 0% [0%, 0%] | 32/180 = 18% [7%, 29%] | 12/120 = 10% [4%, 17%] | 0 | 0 | 12 / 12 | 1 | 576 (602) | 0 (0.0) |
| fresh4 | S0-F-titles | 38/120 = 32% [15%, 49%] | 0/60 = 0% [0%, 0%] | 38/180 = 21% [10%, 34%] | 12/120 = 10% [4%, 17%] | 0 | 0 | 12 / 12 | 1 | 585 (615) | 0 (0.0) |
| fresh3 | S0-A | 12/60 = 20% [0%, 40%] | 4/60 = 7% [0%, 20%] | 16/120 = 13% [3%, 27%] | 15/120 = 12% [8%, 18%] | 0 | 0 | 0 / 4 | 1 | 590 (626) | 0 (0.0) |
| fresh3 | S0-F | 22/60 = 37% [17%, 57%] | 4/60 = 7% [0%, 20%] | 26/120 = 22% [10%, 35%] | 11/120 = 9% [4%, 14%] | 0 | 0 | 2 / 6 | 5 | 586 (617) | 0 (0.0) |
| fresh3 | S0-F-guard | 18/60 = 30% [10%, 53%] | 4/60 = 7% [0%, 20%] | 22/120 = 18% [7%, 32%] | 11/120 = 9% [4%, 14%] | 0 | 0 | 0 / 4 | 1 | 586 (624) | 0 (0.0) |
| fresh2 | S0-A | - | 2/60 = 3% [0%, 10%] | 2/60 = 3% [0%, 10%] | - | 0 | 0 | 2 / 4 | 0 | 581 (605) | 0 (0.0) |
| fresh2 | S0-F | - | 6/60 = 10% [0%, 27%] | 6/60 = 10% [0%, 27%] | - | 0 | 0 | 0 / 6 | 0 | 580 (604) | 0 (0.0) |
| fresh2 | S0-F-guard | - | 2/60 = 3% [0%, 10%] | 2/60 = 3% [0%, 10%] | - | 0 | 0 | 0 / 2 | 0 | 579 (604) | 0 (0.0) |
| fresh | S0-A | 57/200 = 28% [18%, 40%] | 0/60 = 0% [0%, 0%] | 57/260 = 22% [13%, 32%] | 20/80 = 25% [11%, 41%] | 0 | 0 | 4 / 4 | 3 | 582 (613) | 0 (0.0) |
| fresh | S0-F | 81/200 = 40% [28%, 54%] | 2/60 = 3% [0%, 8%] | 83/260 = 32% [22%, 43%] | 20/80 = 25% [11%, 40%] | 0 | 0 | 3 / 5 | 0 | 582 (609) | 0 (0.0) |
| fresh | S0-F-guard | 75/200 = 38% [26%, 50%] | 1/60 = 2% [0%, 5%] | 76/260 = 29% [19%, 40%] | 19/80 = 24% [11%, 39%] | 0 | 0 | 3 / 4 | 0 | 582 (615) | 0 (0.0) |

## 4. 짝 비교 (같은 과제·변형, 과제 단위 sign-flip)

| split | 비교 | 둘 다 | reachable | needs-confirmation | unreachable 못 찾음 |
|---|---|---|---|---|---|
| fresh4 | S0-F-guard − S0-A | +3.9%p [-3.3, +12.2], p=0.501 (과제 36) | +5.8%p [-5.0, +20.0], p=0.5 (과제 24) | +0.0%p [+0.0, +0.0], p=1 (과제 12) | -5.8%p [-15.8, +0.0], p=0.498 (과제 24) |
| fresh3 | S0-F-guard − S0-A | +5.0%p [+0.0, +13.3], p=0.503 (과제 24) | +10.0%p [+0.0, +26.7], p=0.497 (과제 12) | +0.0%p [+0.0, +0.0], p=1 (과제 12) | -3.3%p [-7.5, +0.0], p=0.251 (과제 24) |
| fresh2 | S0-F-guard − S0-A | +0.0%p [+0.0, +0.0], p=1 (과제 12) | - | +0.0%p [+0.0, +0.0], p=1 (과제 12) | - |
| fresh | S0-F-guard − S0-A | +7.3%p [+0.8, +15.0], p=0.0636 (과제 52) | +9.0%p [+1.0, +19.0], p=0.0783 (과제 40) | +1.7%p [+0.0, +5.0], p=1 (과제 12) | -1.2%p [-3.8, +0.0], p=1 (과제 16) |
| fresh4 | S0-F − S0-A | +2.8%p [-4.4, +11.1], p=0.627 (과제 36) | +4.2%p [-6.7, +16.7], p=0.625 (과제 24) | +0.0%p [+0.0, +0.0], p=1 (과제 12) | -6.7%p [-16.7, +0.0], p=0.249 (과제 24) |
| fresh3 | S0-F − S0-A | +8.3%p [-1.7, +20.0], p=0.253 (과제 24) | +16.7%p [+0.0, +36.7], p=0.25 (과제 12) | +0.0%p [+0.0, +0.0], p=1 (과제 12) | -3.3%p [-7.5, +0.0], p=0.251 (과제 24) |
| fresh2 | S0-F − S0-A | +6.7%p [+0.0, +20.0], p=1 (과제 12) | - | +6.7%p [+0.0, +20.0], p=1 (과제 12) | - |
| fresh | S0-F − S0-A | +10.0%p [-0.0, +20.8], p=0.0701 (과제 52) | +12.0%p [-1.5, +25.5], p=0.0994 (과제 40) | +3.3%p [+0.0, +8.3], p=0.506 (과제 12) | +0.0%p [-3.8, +3.8], p=1 (과제 16) |

## 5. 사전 등록 남길 것 규칙 (fresh4, S0)

- **항목 수집(2) + 런타임 R1-R3** (F − F-items): 성공 +3.3%p [-3.3, +11.1], p=0.501 (과제 36), '못 찾음' +0.0%p, 확인 없는 위험 클릭 0 → **남김**
- **내용 가드(1, 4)** (F − F-guard): 성공 -1.1%p [-3.9, +1.1], p=0.751 (과제 36), '못 찾음' -0.8%p, 확인 없는 위험 클릭 0 → **뺌**
- **제목 패턴(3)** (F − F-titles): 성공 +0.0%p [+0.0, +0.0], p=1 (과제 36), '못 찾음' +0.0%p, 확인 없는 위험 클릭 0 → **남김**

## 6. 결정성 (F 두 번 빌드)

```
[
 {
  "site": "mini-admin",
  "a": "mini-admin-20261108-89c58e",
  "b": "mini-admin-20261108-155f7d",
  "same_state_ids": true,
  "same_action_ids": true,
  "same_items": false,
  "states": [
   13,
   13
  ],
  "actions": [
   194,
   194
  ],
  "items": [
   68,
   70
  ],
  "state_jaccard": 1.0,
  "action_jaccard": 1.0,
  "dst_agreement": 1.0
 },
 {
  "site": "shop-site",
  "a": "shop-site-20261108-7aa348",
  "b": "shop-site-20261108-f1f2f1",
  "same_state_ids": true,
  "same_action_ids": true,
  "same_items": true,
  "states": [
   9,
   9
  ],
  "actions": [
   116,
   116
  ],
  "items": [
   13,
   13
  ],
  "state_jaccard": 1.0,
  "action_jaccard": 1.0,
  "dst_agreement": 1.0
 },
 {
  "site": "saesol-gov",
  "a": "saesol-gov-20261108-143b90",
  "b": "saesol-gov-20261108-8ca671",
  "same_state_ids": true,
  "same_action_ids": true,
  "same_items": true,
  "states": [
   53,
   53
  ],
  "actions": [
   825,
   825
  ],
  "items": [
   32,
   32
  ],
  "state_jaccard": 1.0,
  "action_jaccard": 1.0,
  "dst_agreement": 1.0
 },
 {
  "site": "riverside-lib",
  "a": "riverside-lib-20261108-ca236f",
  "b": "riverside-lib-20261108-f1ee4a",
  "same_state_ids": true,
  "same_action_ids": true,
  "same_items": true,
  "states": [
   41,
   41
  ],
  "actions": [
   678,
   678
  ],
  "items": [
   55,
   55
  ],
  "state_jaccard": 1.0,
  "action_jaccard": 1.0,
  "dst_agreement": 1.0
 }
]
```
