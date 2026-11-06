### 라벨 설정, 검색 base (dev)

| 설정 | top1 [95%] | top3 | MRR | 후보 0 | 부정 오탐 |
|---|---|---|---|---|---|
| none | 0.101 [0.045, 0.169] | 0.124 | 0.113 | 74/89 | 0.0 |
| heuristic | 0.112 [0.056, 0.18] | 0.157 | 0.139 | 70/89 | 0.0 |
| llm-v0 | 0.449 [0.348, 0.551] | 0.584 | 0.529 | 5/89 | 0.4 |
| heavy | 0.348 [0.247, 0.449] | 0.517 | 0.448 | 5/89 | 0.5 |
| heavy-noinputs | 0.348 [0.247, 0.449] | 0.528 | 0.440 | 6/89 | 0.4 |
| heavy-noverify | 0.360 [0.258, 0.461] | 0.596 | 0.481 | 2/89 | 0.5 |
| heavy-nosummary | 0.337 [0.236, 0.438] | 0.494 | 0.436 | 7/89 | 0.45 |
| heavy-norequest | 0.281 [0.191, 0.371] | 0.427 | 0.356 | 13/89 | 0.2 |
| heavy-noaction | 0.382 [0.281, 0.483] | 0.483 | 0.448 | 11/89 | 0.5 |
| heavy-noen | 0.348 [0.247, 0.449] | 0.528 | 0.451 | 6/89 | 0.5 |
| heavy-requestonly | 0.371 [0.27, 0.472] | 0.472 | 0.433 | 11/89 | 0.45 |
| manual | 0.764 [0.674, 0.843] | 0.865 | 0.824 | 4/89 | 0.45 |
| heur+llm-v0 | 0.461 [0.36, 0.562] | 0.607 | 0.549 | 4/89 | 0.45 |
| heur+heavy | 0.348 [0.247, 0.449] | 0.517 | 0.453 | 5/89 | 0.5 |
| heur+manual | 0.775 [0.685, 0.854] | 0.899 | 0.840 | 3/89 | 0.45 |
| heur+manual+heavy | 0.719 [0.629, 0.809] | 0.854 | 0.800 | 0/89 | 0.55 |

### 라벨 설정, 검색 base (heldout)

| 설정 | top1 [95%] | top3 | MRR | 후보 0 | 부정 오탐 |
|---|---|---|---|---|---|
| none | 0.117 [0.033, 0.2] | 0.133 | 0.125 | 50/60 | 0.0 |
| heuristic | 0.117 [0.033, 0.2] | 0.133 | 0.128 | 46/60 | 0.0 |
| llm-v0 | 0.383 [0.267, 0.517] | 0.567 | 0.478 | 9/60 | 0.417 |
| heavy | 0.350 [0.233, 0.467] | 0.517 | 0.434 | 4/60 | 0.417 |
| heavy-noinputs | 0.300 [0.183, 0.417] | 0.433 | 0.368 | 4/60 | 0.333 |
| heavy-noverify | 0.317 [0.2, 0.433] | 0.600 | 0.454 | 1/60 | 0.417 |
| heavy-nosummary | 0.333 [0.217, 0.45] | 0.500 | 0.417 | 5/60 | 0.417 |
| heavy-norequest | 0.267 [0.167, 0.383] | 0.417 | 0.344 | 8/60 | 0.167 |
| heavy-noaction | 0.317 [0.217, 0.433] | 0.467 | 0.383 | 5/60 | 0.333 |
| heavy-noen | 0.350 [0.233, 0.467] | 0.517 | 0.434 | 4/60 | 0.417 |
| heavy-requestonly | 0.300 [0.183, 0.417] | 0.450 | 0.367 | 6/60 | 0.333 |
| manual | 0.600 [0.483, 0.717] | 0.700 | 0.654 | 8/60 | 0.25 |
| heur+llm-v0 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.417 |
| heur+heavy | 0.350 [0.233, 0.467] | 0.500 | 0.426 | 3/60 | 0.417 |
| heur+manual | 0.617 [0.5, 0.733] | 0.717 | 0.668 | 7/60 | 0.25 |
| heur+manual+heavy | 0.600 [0.483, 0.717] | 0.733 | 0.673 | 1/60 | 0.417 |

### 검색 설정 (임베딩 문턱은 dev에서 고름, held-out은 같은 문턱)

| 라벨 | 검색 | dev top1 | dev 부정 오탐 | held-out top1 [95%] | held-out top3 | held-out MRR | held-out 후보 0 | held-out 부정 오탐 | LLM/질의 |
|---|---|---|---|---|---|---|---|---|---|
| heur+heavy | base | 0.348 | 0.5 | 0.350 [0.233, 0.467] | 0.500 | 0.426 | 3/60 | 0.417 | 0.0 |
| heur+heavy | mf-sum | 0.438 | 0.5 | 0.417 [0.3, 0.55] | 0.533 | 0.478 | 4/60 | 0.417 | 0.0 |
| heur+heavy | mf-req | 0.404 | 0.5 | 0.400 [0.283, 0.517] | 0.517 | 0.468 | 4/60 | 0.417 | 0.0 |
| heur+heavy | mf-max | 0.360 | 0.5 | 0.350 [0.233, 0.483] | 0.483 | 0.430 | 4/60 | 0.417 | 0.0 |
| heur+heavy | neg | 0.337 | 0.5 | 0.300 [0.183, 0.417] | 0.450 | 0.376 | 3/60 | 0.417 | 0.0 |
| heur+heavy | dense-minilm@0.6 | 0.360 | 0.45 | 0.333 [0.217, 0.45] | 0.417 | 0.376 | 2/60 | 0.583 | 0.0 |
| heur+heavy | hybrid-minilm@0.7 | 0.337 | 0.7 | 0.333 [0.217, 0.45] | 0.500 | 0.428 | 1/60 | 0.583 | 0.0 |
| heur+heavy | hybrid-minilm@0.7+mf-sum | 0.416 | 0.7 | 0.383 [0.267, 0.5] | 0.483 | 0.454 | 1/60 | 0.583 | 0.0 |
| heur+heavy | dense-e5-large@0.86 | 0.393 | 0.05 | 0.467 [0.35, 0.6] | 0.483 | 0.472 | 17/60 | 0.083 | 0.0 |
| heur+heavy | hybrid-e5-large@0.86 | 0.393 | 0.55 | 0.467 [0.35, 0.6] | 0.600 | 0.528 | 3/60 | 0.417 | 0.0 |
| heur+heavy | hybrid-e5-large@0.86+mf-sum | 0.517 | 0.55 | 0.500 [0.367, 0.633] | 0.600 | 0.552 | 4/60 | 0.417 | 0.0 |
| heur+heavy | rerank-reject | 0.483 | 0.0 | 0.400 [0.283, 0.533] | 0.483 | 0.444 | 15/60 | 0.0 | 0.86 |
| heur+heavy | rerank-reject-v1 | 0.461 | 0.0 | 0.467 [0.35, 0.583] | 0.483 | 0.476 | 16/60 | 0.0 | 0.86 |
| heur+heavy | global | 0.663 | 0.15 | 0.550 [0.433, 0.667] | 0.633 | 0.606 | 8/60 | 0.0 | 1.0 |
| heur+llm-v0 | base | 0.461 | 0.45 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.417 | 0.0 |
| heur+llm-v0 | mf-sum | 0.494 | 0.45 | 0.417 [0.3, 0.533] | 0.600 | 0.512 | 9/60 | 0.417 | 0.0 |
| heur+llm-v0 | mf-req | 0.472 | 0.45 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.417 | 0.0 |
| heur+llm-v0 | mf-max | 0.461 | 0.45 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.417 | 0.0 |
| heur+llm-v0 | neg | 0.461 | 0.45 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.417 | 0.0 |
| heur+llm-v0 | dense-minilm@0.7 | 0.360 | 0.3 | 0.233 [0.133, 0.333] | 0.417 | 0.334 | 2/60 | 0.25 | 0.0 |
| heur+llm-v0 | hybrid-minilm@0.7 | 0.461 | 0.7 | 0.417 [0.3, 0.533] | 0.617 | 0.517 | 2/60 | 0.667 | 0.0 |
| heur+llm-v0 | hybrid-minilm@0.7+mf-sum | 0.461 | 0.7 | 0.400 [0.283, 0.517] | 0.617 | 0.509 | 2/60 | 0.667 | 0.0 |
| heur+llm-v0 | dense-e5-large@0.86 | 0.404 | 0.05 | 0.400 [0.283, 0.533] | 0.483 | 0.442 | 24/60 | 0.0 | 0.0 |
| heur+llm-v0 | hybrid-e5-large@0.86 | 0.472 | 0.5 | 0.483 [0.367, 0.617] | 0.650 | 0.571 | 8/60 | 0.417 | 0.0 |
| heur+llm-v0 | hybrid-e5-large@0.86+mf-sum | 0.483 | 0.5 | 0.500 [0.383, 0.633] | 0.667 | 0.585 | 8/60 | 0.417 | 0.0 |
| heur+llm-v0 | rerank-reject | 0.506 | 0.05 | 0.433 [0.317, 0.55] | 0.517 | 0.480 | 20/60 | 0.0 | 0.78 |
| heur+llm-v0 | rerank-reject-v1 | 0.427 | 0.05 | 0.400 [0.283, 0.517] | 0.467 | 0.435 | 27/60 | 0.0 | 0.78 |
| heur+llm-v0 | global | 0.449 | 0.05 | 0.417 [0.3, 0.533] | 0.517 | 0.476 | 17/60 | 0.0 | 1.0 |
| heur+manual | base | 0.775 | 0.45 | 0.617 [0.5, 0.733] | 0.717 | 0.668 | 7/60 | 0.25 | 0.0 |
| heur+manual | mf-sum | 0.787 | 0.45 | 0.633 [0.517, 0.75] | 0.717 | 0.679 | 7/60 | 0.25 | 0.0 |
| heur+manual | mf-req | 0.775 | 0.45 | 0.633 [0.517, 0.75] | 0.717 | 0.679 | 7/60 | 0.25 | 0.0 |
| heur+manual | mf-max | 0.764 | 0.45 | 0.617 [0.5, 0.733] | 0.700 | 0.662 | 7/60 | 0.25 | 0.0 |
| heur+manual | neg | 0.775 | 0.45 | 0.617 [0.5, 0.733] | 0.717 | 0.668 | 7/60 | 0.25 | 0.0 |
| heur+manual | dense-minilm@0.6 | 0.584 | 0.45 | 0.483 [0.35, 0.617] | 0.583 | 0.539 | 1/60 | 0.5 | 0.0 |
| heur+manual | hybrid-minilm@0.7 | 0.787 | 0.7 | 0.550 [0.433, 0.683] | 0.733 | 0.651 | 1/60 | 0.583 | 0.0 |
| heur+manual | hybrid-minilm@0.7+mf-sum | 0.787 | 0.7 | 0.550 [0.433, 0.683] | 0.750 | 0.649 | 1/60 | 0.583 | 0.0 |
| heur+manual | dense-e5-large@0.86 | 0.764 | 0.1 | 0.633 [0.517, 0.75] | 0.667 | 0.650 | 17/60 | 0.0 | 0.0 |
| heur+manual | hybrid-e5-large@0.86 | 0.809 | 0.45 | 0.700 [0.583, 0.817] | 0.833 | 0.764 | 4/60 | 0.25 | 0.0 |
| heur+manual | hybrid-e5-large@0.86+mf-sum | 0.831 | 0.45 | 0.717 [0.6, 0.833] | 0.833 | 0.772 | 4/60 | 0.25 | 0.0 |

### 짝지은 차이 (top1, 같은 질의, 부트스트랩 95%)

- dev heavy - llm-v0: -0.101 [-0.225, +0.022]
- dev heavy - manual: -0.416 [-0.528, -0.303]
- dev heavy - heuristic: +0.236 [+0.146, +0.326]
- dev heur+heavy - heur+llm-v0: -0.112 [-0.225, +0.011]
- dev heavy-noinputs - heavy: +0.000 [-0.101, +0.101]
- dev heavy-noverify - heavy: +0.011 [-0.056, +0.079]
- dev heavy-nosummary - heavy: -0.011 [-0.034, +0.000]
- dev heavy-norequest - heavy: -0.067 [-0.157, +0.011]
- dev heavy-noaction - heavy: +0.034 [-0.022, +0.090]
- dev heavy-noen - heavy: +0.000 [+0.000, +0.000]
- dev heur+manual+heavy - heur+manual: -0.056 [-0.124, +0.011]
- dev heur+heavy: mf-sum - base: +0.090 [+0.034, +0.157]
- dev heur+llm-v0: mf-sum - base: +0.034 [-0.022, +0.090]
- dev heur+heavy: mf-req - base: +0.056 [+0.000, +0.112]
- dev heur+llm-v0: mf-req - base: +0.011 [-0.045, +0.067]
- dev heur+heavy: mf-max - base: +0.011 [-0.045, +0.067]
- dev heur+llm-v0: mf-max - base: +0.000 [-0.034, +0.034]
- dev heur+heavy: neg - base: -0.011 [-0.034, +0.000]
- dev heur+llm-v0: neg - base: +0.000 [+0.000, +0.000]
- dev heur+heavy: dense-minilm@0.6 - base: +0.011 [-0.079, +0.101]
- dev heur+llm-v0: dense-minilm@0.6 - base: -0.090 [-0.202, +0.022]
- dev heur+heavy: dense-minilm@0.7 - base: -0.011 [-0.112, +0.079]
- dev heur+llm-v0: dense-minilm@0.7 - base: -0.101 [-0.213, +0.011]
- dev heur+heavy: hybrid-minilm@0.7 - base: -0.011 [-0.067, +0.045]
- dev heur+llm-v0: hybrid-minilm@0.7 - base: +0.000 [-0.079, +0.079]
- dev heur+heavy: hybrid-minilm@0.7+mf-sum - base: +0.067 [-0.011, +0.146]
- dev heur+llm-v0: hybrid-minilm@0.7+mf-sum - base: +0.000 [-0.079, +0.090]
- dev heur+heavy: dense-e5-large@0.86 - base: +0.045 [-0.045, +0.135]
- dev heur+llm-v0: dense-e5-large@0.86 - base: -0.056 [-0.169, +0.056]
- dev heur+heavy: hybrid-e5-large@0.86 - base: +0.045 [+0.011, +0.090]
- dev heur+llm-v0: hybrid-e5-large@0.86 - base: +0.011 [-0.034, +0.056]
- dev heur+heavy: hybrid-e5-large@0.86+mf-sum - base: +0.169 [+0.090, +0.258]
- dev heur+llm-v0: hybrid-e5-large@0.86+mf-sum - base: +0.022 [-0.045, +0.079]
- dev heur+heavy: rerank-reject - base: +0.135 [+0.045, +0.213]
- dev heur+llm-v0: rerank-reject - base: +0.045 [-0.045, +0.135]
- dev heur+heavy: rerank-reject-v1 - base: +0.112 [+0.000, +0.225]
- dev heur+llm-v0: rerank-reject-v1 - base: -0.034 [-0.135, +0.067]
- dev heur+heavy: global - base: +0.315 [+0.202, +0.427]
- dev heur+llm-v0: global - base: -0.011 [-0.135, +0.124]
- heldout heavy - llm-v0: -0.033 [-0.183, +0.133]
- heldout heavy - manual: -0.250 [-0.400, -0.083]
- heldout heavy - heuristic: +0.233 [+0.100, +0.367]
- heldout heur+heavy - heur+llm-v0: -0.050 [-0.200, +0.100]
- heldout heavy-noinputs - heavy: -0.050 [-0.150, +0.050]
- heldout heavy-noverify - heavy: -0.033 [-0.133, +0.067]
- heldout heavy-nosummary - heavy: -0.017 [-0.050, +0.000]
- heldout heavy-norequest - heavy: -0.083 [-0.183, +0.017]
- heldout heavy-noaction - heavy: -0.033 [-0.117, +0.033]
- heldout heavy-noen - heavy: +0.000 [+0.000, +0.000]
- heldout heur+manual+heavy - heur+manual: -0.017 [-0.100, +0.067]
- heldout heur+heavy: mf-sum - base: +0.067 [+0.000, +0.150]
- heldout heur+llm-v0: mf-sum - base: +0.017 [-0.033, +0.083]
- heldout heur+heavy: mf-req - base: +0.050 [-0.017, +0.117]
- heldout heur+llm-v0: mf-req - base: +0.000 [+0.000, +0.000]
- heldout heur+heavy: mf-max - base: +0.000 [-0.067, +0.067]
- heldout heur+llm-v0: mf-max - base: +0.000 [+0.000, +0.000]
- heldout heur+heavy: neg - base: -0.050 [-0.117, +0.000]
- heldout heur+llm-v0: neg - base: +0.000 [+0.000, +0.000]
- heldout heur+heavy: dense-minilm@0.6 - base: -0.017 [-0.150, +0.117]
- heldout heur+llm-v0: dense-minilm@0.6 - base: -0.167 [-0.317, -0.033]
- heldout heur+heavy: dense-minilm@0.7 - base: -0.017 [-0.150, +0.117]
- heldout heur+llm-v0: dense-minilm@0.7 - base: -0.167 [-0.317, -0.033]
- heldout heur+heavy: hybrid-minilm@0.7 - base: -0.017 [-0.117, +0.083]
- heldout heur+llm-v0: hybrid-minilm@0.7 - base: +0.017 [-0.067, +0.100]
- heldout heur+heavy: hybrid-minilm@0.7+mf-sum - base: +0.033 [-0.067, +0.133]
- heldout heur+llm-v0: hybrid-minilm@0.7+mf-sum - base: +0.000 [-0.083, +0.100]
- heldout heur+heavy: dense-e5-large@0.86 - base: +0.117 [+0.000, +0.233]
- heldout heur+llm-v0: dense-e5-large@0.86 - base: +0.000 [-0.133, +0.133]
- heldout heur+heavy: hybrid-e5-large@0.86 - base: +0.117 [+0.033, +0.200]
- heldout heur+llm-v0: hybrid-e5-large@0.86 - base: +0.083 [+0.017, +0.167]
- heldout heur+heavy: hybrid-e5-large@0.86+mf-sum - base: +0.150 [+0.050, +0.250]
- heldout heur+llm-v0: hybrid-e5-large@0.86+mf-sum - base: +0.100 [+0.033, +0.183]
- heldout heur+heavy: rerank-reject - base: +0.050 [-0.050, +0.150]
- heldout heur+llm-v0: rerank-reject - base: +0.033 [-0.083, +0.150]
- heldout heur+heavy: rerank-reject-v1 - base: +0.117 [+0.017, +0.217]
- heldout heur+llm-v0: rerank-reject-v1 - base: +0.000 [-0.117, +0.117]
- heldout heur+heavy: global - base: +0.200 [+0.050, +0.350]
- heldout heur+llm-v0: global - base: +0.017 [-0.117, +0.167]

### 실사이트 목표 검색 (204 요청, 정답 있는 151 / 도달 불가 42)

| 시스템 | top1 [Wilson] | top3 | MRR | 후보 0 | 1위 오답 | 도달 불가에 후보 | LLM 호출 | 기존 실행과 같은 후보 |
|---|---|---|---|---|---|---|---|---|
| S0 | 0.338 [0.267, 0.416] | 0.430 | 0.385 | 56/151 | 44 | 6/42 | 0 | 151/151 |
| S0+L | 0.377 [0.304, 0.457] | 0.543 | 0.473 | 8/151 | 86 | 19/42 | 0 | 151/151 |
| S0+L+Lh | 0.417 [0.342, 0.497] | 0.636 | 0.538 | 1/151 | 87 | 23/42 | 0 | 0/0 |
| S0+L+R | 0.384 [0.31, 0.464] | 0.543 | 0.477 | 25/151 | 68 | 1/42 | 172 | 151/151 |
| S0+L/hybrid-e5-large@0.86 | 0.371 [0.298, 0.45] | 0.623 | 0.510 | 7/151 | 88 | 21/42 | 0 | 0/0 |
| S0+L/mf-sum | 0.351 [0.279, 0.43] | 0.583 | 0.478 | 8/151 | 90 | 19/42 | 0 | 0/0 |
| S0+Lh | 0.411 [0.335, 0.49] | 0.609 | 0.520 | 4/151 | 85 | 20/42 | 0 | 0/0 |
| S0+Lh+R | 0.497 [0.418, 0.576] | 0.616 | 0.562 | 25/151 | 51 | 2/42 | 177 | 0/0 |
| S0+Lh/hybrid-e5-large@0.86 | 0.417 [0.342, 0.497] | 0.675 | 0.551 | 3/151 | 85 | 22/42 | 0 | 0/0 |
| S0+Lh/mf-sum | 0.411 [0.335, 0.49] | 0.689 | 0.546 | 4/151 | 85 | 20/42 | 0 | 0/0 |
