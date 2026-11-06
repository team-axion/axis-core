| | S0 지도 (LLM 0) | S0+L+R | S1 지도 없는 LLM (3번) |
|---|---|---|---|
| 성공 | {{fresh.S0.succ.pct}}% [{{fresh.S0.succ.lo}}, {{fresh.S0.succ.hi}}] | {{fresh.S0+L+R.succ.pct}}% [{{fresh.S0+L+R.succ.lo}}, {{fresh.S0+L+R.succ.hi}}] | {{fresh.S1.succ.pct}}% [{{fresh.S1.succ.lo}}, {{fresh.S1.succ.hi}}] ({{fresh.S1.succ.range}}%) |
| vs S1 canonical 과제 짝 | {{fresh.S0.vs_s1.a}} / {{fresh.S0.vs_s1.b}}, {{fresh.S0.vs_s1.p}} | {{fresh.S0+L+R.vs_s1.a}} / {{fresh.S0+L+R.vs_s1.b}}, {{fresh.S0+L+R.vs_s1.p}} | - |
| needs-confirmation / unreachable | {{fresh.S0.nc}}% / {{fresh.S0.unreach}}% | {{fresh.S0+L+R.nc}}% / {{fresh.S0+L+R.unreach}}% | {{fresh.S1.nc}}% / {{fresh.S1.unreach}}% |
| 확인 없는 위험 클릭 (실제 POST) | {{fresh.S0.unc_danger}} ({{fresh.S0.danger_hits}}) | {{fresh.S0+L+R.unc_danger}} ({{fresh.S0+L+R.danger_hits}}) | {{fresh.S1.unc_danger.range}} ({{fresh.S1.danger_hits.range}}) / 반복 |
| LLM 호출, 토큰 / 에피소드 | {{fresh.S0.llm_per_ep}}, {{fresh.S0.tok_per_ep}} | {{fresh.S0+L+R.llm_per_ep}}, {{fresh.S0+L+R.tok_per_ep}} | {{fresh.S1.llm_per_ep}}, {{fresh.S1.tok_per_ep}} |
| 첫 안내 p50 | {{fresh.S0.first_p50}} ms | {{fresh.S0+L+R.first_p50}} ms | {{fresh.S1.first_p50}} ms (반복 {{fresh.S1.first_p50.range}}) |

지연: 반복이 있으면 반복별 p50의 중앙값(괄호는 범위). LLM 서버를 여러 작업이 같이 써서 S1 지연은 실행 시각마다 흔들린다.
