# map-completeness-2: `--word-templates` 픽스처 재측정 (자동 생성, eval/completeness2_runs.py)

목표 도달 / 경로 유효 / core 간선R / core 상태R / 과병합 (상태 수, 문서 로드)

| 설정 | mini-admin | shop-site | saesol-gov | riverside-lib | 평균 (도달 / 경로 / 간선R), 로드 합 |
|---|---|---|---|---|---|
| base | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 47) | 0.65 / 0.58 / 0.18 / 0.79 / 0.23 (30, 130) | 0.72 / 0.72 / 0.59 / 0.85 / 0.12 (34, 122) | 0.84 / 0.76 / 0.48, 358 |
| mv-off | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59) | 0.92 / 0.92 / 0.65 / 0.79 / 0.00 (17, 57) | 0.71 / 0.71 / 0.55 / 0.88 / 0.18 (49, 156) | 0.84 / 0.84 / 0.67 / 0.94 / 0.08 (38, 130) | 0.87 / 0.87 / 0.67, 402 |
| wt-split | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59) | 0.92 / 0.92 / 0.65 / 0.79 / 0.00 (17, 57) | 0.71 / 0.71 / 0.55 / 0.88 / 0.18 (49, 156) | 0.84 / 0.84 / 0.67 / 0.94 / 0.08 (38, 130) | 0.87 / 0.87 / 0.67, 402 |
| wt-verify | 1.00 / 1.00 / 0.83 / 0.92 / 0.00 (13, 59) | 1.00 / 0.75 / 0.30 / 0.86 / 0.22 (9, 47) | 0.65 / 0.58 / 0.18 / 0.79 / 0.23 (30, 131) | 0.72 / 0.72 / 0.59 / 0.85 / 0.12 (34, 122) | 0.84 / 0.76 / 0.48, 359 |

base 대비 (평균 Δ: 도달 / 경로 / 간선R, 로드 합 Δ)

- mv-off: +0.026 / +0.105 / +0.197, 로드 +44
- wt-split: +0.026 / +0.105 / +0.197, 로드 +44
- wt-verify: +0.000 / +0.000 / +0.000, 로드 +1

verify 카운터(열어 본 두 번째 인스턴스 / 갈라짐 / 같은 상태 키(폼 칸 서명) / 그 밖 / 열기 실패):

- mini-admin: 0 / 0 / 0 / 0 / 0
- shop-site: 0 / 0 / 0 / 0 / 0
- saesol-gov: 1 / 0 / 1 / 0 / 0
- riverside-lib: 0 / 0 / 0 / 0 / 0

확인 (i)-(iii) 통과: **True**

## 사전 등록 규칙 결과

```
{
 "candidates": {
  "wt-split": {
   "d_path_valid_mean": 0.1052,
   "d_doc_loads_sum": 44,
   "goal_reach_drops": [
    "shop-site"
   ],
   "qualifies": false
  },
  "wt-verify": {
   "d_path_valid_mean": 0.0,
   "d_doc_loads_sum": 1,
   "goal_reach_drops": [],
   "qualifies": false
  }
 },
 "pick": null
}
```

## 확인

```
{
 "base_reproduces_committed": [
  {
   "site": "mini-admin",
   "same": true,
   "diff": {}
  },
  {
   "site": "shop-site",
   "same": true,
   "diff": {}
  },
  {
   "site": "saesol-gov",
   "same": true,
   "diff": {}
  },
  {
   "site": "riverside-lib",
   "same": true,
   "diff": {}
  }
 ],
 "split_equals_mvoff": [
  {
   "site": "mini-admin",
   "state_key_jaccard": 1.0,
   "action_key_jaccard": 1.0,
   "id_state_jaccard": 1.0,
   "id_action_jaccard": 1.0
  },
  {
   "site": "shop-site",
   "state_key_jaccard": 1.0,
   "action_key_jaccard": 1.0,
   "id_state_jaccard": 1.0,
   "id_action_jaccard": 1.0
  },
  {
   "site": "saesol-gov",
   "state_key_jaccard": 1.0,
   "action_key_jaccard": 1.0,
   "id_state_jaccard": 1.0,
   "id_action_jaccard": 1.0
  },
  {
   "site": "riverside-lib",
   "state_key_jaccard": 1.0,
   "action_key_jaccard": 1.0,
   "id_state_jaccard": 1.0,
   "id_action_jaccard": 1.0
  }
 ],
 "builds": [
  {
   "variant": "base",
   "site": "mini-admin",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 51.3
  },
  {
   "variant": "base",
   "site": "riverside-lib",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 108.7
  },
  {
   "variant": "base",
   "site": "saesol-gov",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 112.7
  },
  {
   "variant": "base",
   "site": "shop-site",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 35.1
  },
  {
   "variant": "mv-off",
   "site": "mini-admin",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 51.3
  },
  {
   "variant": "mv-off",
   "site": "riverside-lib",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 115.1
  },
  {
   "variant": "mv-off",
   "site": "saesol-gov",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 136.6
  },
  {
   "variant": "mv-off",
   "site": "shop-site",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 44.7
  },
  {
   "variant": "wt-split",
   "site": "mini-admin",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 51.3
  },
  {
   "variant": "wt-split",
   "site": "riverside-lib",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 114.1
  },
  {
   "variant": "wt-split",
   "site": "saesol-gov",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 136.5
  },
  {
   "variant": "wt-split",
   "site": "shop-site",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 45.0
  },
  {
   "variant": "wt-verify",
   "site": "mini-admin",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 51.3
  },
  {
   "variant": "wt-verify",
   "site": "riverside-lib",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 109.3
  },
  {
   "variant": "wt-verify",
   "site": "saesol-gov",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 112.6
  },
  {
   "variant": "wt-verify",
   "site": "shop-site",
   "rc": 0,
   "dangerous_hits": 0,
   "wall_s": 35.3
  }
 ],
 "checks_pass": true
}
```
