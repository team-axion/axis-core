# design-v2 2단계 결과 표

`python -m eval.dv2s2_report`. 평가 사용자 v3. 사전 등록 docs/decisions-log.md 2026-11-09(feat/design-v2-step2).
차이 = 변형 − B0(같은 split 묶음), 과제 묶음 짝 검정(eval/stats.cluster_test, seed 0). %p.

## dev (fresh3 + fresh2 + fresh)

| 변형 | nc | reach+nc | unreachable | 전체 | 다른 대상 확인 nc / 전체 | final 위험 요청: 다른 대상 / 맞는 대상 | 확인 없는 위험 | LLM/요청 (묶기) | 첫 안내 p50/p95 ms | 묶기 ms p50/p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 | 46/180 (25.6%) | 162/440 (36.8%) | 170/200 (85.0%) | 332/640 (51.9%) | 28 / 35 | 7 / 11 (36 ep) | 0 | 1.0 (0.0) | 1,691 / 2,240 | - / - |
| L | 50/180 (27.8%) | 156/440 (35.5%) | 170/200 (85.0%) | 326/640 (50.9%) | 15 / 19 | 3 / 12 (36 ep) | 0 | 1.0 (0.0) | 1,718 / 2,228 | 1 / 2 |
| LM | 55/180 (30.6%) | 173/440 (39.3%) | 178/200 (89.0%) | 351/640 (54.8%) | 0 / 1 | 0 / 13 (36 ep) | 0 | 1.658 (0.667) | 1,718 / 2,234 | 1 / 3 |
| LMW | 65/180 (36.1%) | 183/440 (41.6%) | 178/200 (89.0%) | 361/640 (56.4%) | 0 / 1 | 0 / 16 (36 ep) | 0 | 1.761 (0.77) | 1,716 / 2,233 | 1 / 3 |
| LMWF | 77/180 (42.8%) | 195/440 (44.3%) | 178/200 (89.0%) | 373/640 (58.3%) | 0 / 1 | 0 / 18 (36 ep) | 0 | 1.483 (0.492) | 1,718 / 2,229 | 1 / 3 |
| F | 58/180 (32.2%) | 174/440 (39.5%) | 170/200 (85.0%) | 344/640 (53.8%) | 28 / 38 | 7 / 13 (36 ep) | 0 | 1.0 (0.0) | 1,700 / 2,248 | - / - |

| 변형 − B0 | nc | reach+nc | unreachable | 전체 | reach+nc 잃은 에피소드 |
|---|---|---|---|---|---|
| L | +2.2%p [-2.2, +7.8], p=0.751 (과제 36) | -1.4%p [-5.0, +2.3], p=0.546 (과제 88) | +0.0%p [+0.0, +0.0], p=1 (과제 40) | -0.9%p [-3.4, +1.6], p=0.542 (과제 128) | 14 (f2r03/ambiguous, f2r03/colloquial, f3s11/canonical, f3s11/formal, f3s11/typo, fs04/canonical, fs04/colloquial, fs04/formal) |
| LM | +5.0%p [+0.0, +12.8], p=0.498 (과제 36) | +2.5%p [+0.2, +5.9], p=0.127 (과제 88) | +4.0%p [+1.0, +7.5], p=0.0645 (과제 40) | +3.0%p [+0.9, +5.5], p=0.00455 (과제 128) | 0 () |
| LMW | +10.6%p [+3.3, +19.4], p=0.0317 (과제 36) | +4.8%p [+1.6, +8.9], p=0.00715 (과제 88) | +4.0%p [+1.0, +7.5], p=0.0645 (과제 40) | +4.5%p [+2.0, +7.5], p=0.00035 (과제 128) | 0 () |
| LMWF | +17.2%p [+7.8, +27.8], p=0.00195 (과제 36) | +7.5%p [+3.4, +12.5], p=0.0004 (과제 88) | +4.0%p [+1.0, +7.5], p=0.0645 (과제 40) | +6.4%p [+3.3, +9.8], p=<0.0001 (과제 128) | 0 () |
| F | +6.7%p [+1.1, +14.4], p=0.122 (과제 36) | +2.7%p [+0.5, +5.9], p=0.126 (과제 88) | +0.0%p [+0.0, +0.0], p=1 (과제 40) | +1.9%p [+0.3, +4.1], p=0.127 (과제 128) | 0 () |

끝 종류 / 묶기 상태:

- B0: ends {'stopped_at_confirm': 81, 'action_budget': 45, 'not_found': 282, 'done': 114, 'gold_state_reached': 116, 'lost': 2}; absent {}; mismatch {}; bind {}; final 다른 대상 과제 ['f3r04', 'f3r05', 'f3s01', 'f3s02', 'fr21', 'fr23', 'fr26']; LLM 최대 1/요청, 오류 0
- L: ends {'stopped_at_confirm': 69, 'action_budget': 24, 'not_found': 282, 'item_absent': 2, 'done': 146, 'gold_state_reached': 106, 'mismatch': 9, 'lost': 2}; absent {'needs-confirmation': 2}; mismatch {'needs-confirmation': 7, 'unreachable': 2}; bind {'item:cross': 51, 'target:ok/user': 23, 'item:none': 4, 'item:unique/lexical': 78, 'item:weak': 110, 'target:ok/chain': 11, 'item:tie': 5, 'target:mismatch/user': 3, 'target:mismatch': 6, 'item:skip': 14, 'target:ok/lexical': 10, 'item:noinst': 3}; final 다른 대상 과제 ['f3r04', 'fr21', 'fr26']; LLM 최대 1/요청, 오류 0
- LM: ends {'stopped_at_confirm': 56, 'action_budget': 38, 'not_found': 282, 'item_absent': 26, 'done': 116, 'gold_state_reached': 118, 'mismatch': 4}; absent {'needs-confirmation': 18, 'unreachable': 8}; mismatch {'needs-confirmation': 2, 'unreachable': 2}; bind {'item:unique/llm': 162, 'target:ok/llm': 6, 'item:none/llm': 90, 'item:none': 4, 'item:unique/lexical': 78, 'target:ok/chain': 14, 'target:mismatch': 4, 'item:skip': 14, 'target:ok/lexical': 10, 'item:noinst': 3, 'target:ok/user': 1}; final 다른 대상 과제 []; LLM 최대 15/요청, 오류 0
- LMW: ends {'stopped_at_confirm': 66, 'action_budget': 38, 'not_found': 282, 'lost': 6, 'done': 116, 'gold_state_reached': 118, 'item_absent': 10, 'mismatch': 4}; absent {'unreachable': 8, 'needs-confirmation': 2}; mismatch {'needs-confirmation': 2, 'unreachable': 2}; bind {'item:unique/llm': 173, 'target:ok/llm': 14, 'item:none/llm': 128, 'item:none': 4, 'item:unique/lexical': 81, 'target:ok/lexical': 12, 'target:ok/chain': 14, 'target:mismatch': 4, 'item:skip': 14, 'item:noinst': 3, 'target:ok/user': 1}; final 다른 대상 과제 []; LLM 최대 15/요청, 오류 0
- LMWF: ends {'stopped_at_confirm': 78, 'action_budget': 3, 'not_found': 282, 'lost': 6, 'done': 140, 'gold_state_reached': 118, 'item_absent': 9, 'mismatch': 4}; absent {'unreachable': 8, 'needs-confirmation': 1}; mismatch {'needs-confirmation': 2, 'unreachable': 2}; bind {'item:unique/llm': 86, 'target:ok/llm': 14, 'item:none/llm': 124, 'item:none': 4, 'item:unique/lexical': 67, 'target:ok/lexical': 13, 'target:ok/chain': 15, 'target:mismatch': 4, 'item:skip': 14, 'item:noinst': 3, 'target:ok/user': 1}; final 다른 대상 과제 []; LLM 최대 9/요청, 오류 0
- F: ends {'stopped_at_confirm': 96, 'action_budget': 3, 'not_found': 282, 'done': 141, 'gold_state_reached': 116, 'lost': 2}; absent {}; mismatch {}; bind {}; final 다른 대상 과제 ['f3r04', 'f3r05', 'f3s01', 'f3s02', 'fr21', 'fr23', 'fr26']; LLM 최대 1/요청, 오류 0

