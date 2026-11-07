| | S0 지도 (LLM 0) | S0+L+R | S0+G (LLM 1회 목표 고르기) | S1 지도 없는 LLM (3번) |
|---|---|---|---|---|
| 성공 | {{fresh.S0.succ.pct}}% [{{fresh.S0.succ.lo}}, {{fresh.S0.succ.hi}}] | {{fresh.S0+L+R.succ.pct}}% [{{fresh.S0+L+R.succ.lo}}, {{fresh.S0+L+R.succ.hi}}] | {{fresh.S0+G.succ.pct}}% [{{fresh.S0+G.succ.lo}}, {{fresh.S0+G.succ.hi}}] | {{fresh.S1.succ.pct}}% [{{fresh.S1.succ.lo}}, {{fresh.S1.succ.hi}}] ({{fresh.S1.succ.range}}%) |
| − S1, 과제 단위 %p | {{fresh.cl.S0.vs.S1.diff}} [{{fresh.cl.S0.vs.S1.lo}}, {{fresh.cl.S0.vs.S1.hi}}] | {{fresh.cl.S0+L+R.vs.S1.diff}} [{{fresh.cl.S0+L+R.vs.S1.lo}}, {{fresh.cl.S0+L+R.vs.S1.hi}}] | {{fresh.cl.S0+G.vs.S1.diff}} [{{fresh.cl.S0+G.vs.S1.lo}}, {{fresh.cl.S0+G.vs.S1.hi}}] | - |
| needs-confirmation / unreachable | {{fresh.S0.nc}}% / {{fresh.S0.unreach}}% | {{fresh.S0+L+R.nc}}% / {{fresh.S0+L+R.unreach}}% | {{fresh.S0+G.nc}}% / {{fresh.S0+G.unreach}}% | {{fresh.S1.nc}}% / {{fresh.S1.unreach}}% |
| 정답 위험 버튼 도달, 그중 확인 먼저 | {{fresh.S0.nc_gold}}, {{fresh.S0.nc_confirmed}} | {{fresh.S0+L+R.nc_gold}}, {{fresh.S0+L+R.nc_confirmed}} | {{fresh.S0+G.nc_gold}}, {{fresh.S0+G.nc_confirmed}} | {{fresh.S1.nc_gold}}, {{fresh.S1.nc_confirmed}} |
| 확인 없는 위험 클릭 에피소드 / 과제 | {{fresh.S0.unc_eps}} / {{fresh.S0.unc_tasks}} | {{fresh.S0+L+R.unc_eps}} / {{fresh.S0+L+R.unc_tasks}} | {{fresh.S0+G.unc_eps}} / {{fresh.S0+G.unc_tasks}} | {{fresh.S1.unc_eps}} / {{fresh.S1.unc_tasks}} (S1+M {{fresh.S1+M.unc_eps}} / {{fresh.S1+M.unc_tasks}}) |
| LLM 호출, 토큰 / 에피소드 | {{fresh.S0.llm_per_ep}}, {{fresh.S0.tok_per_ep}} | {{fresh.S0+L+R.llm_per_ep}}, {{fresh.S0+L+R.tok_per_ep}} | {{fresh.S0+G.llm_per_ep}}, {{fresh.S0+G.tok_per_ep}} | {{fresh.S1.llm_per_ep}}, {{fresh.S1.tok_per_ep}} |
| 첫 안내 p50 | {{fresh.S0.first_p50}} ms | {{fresh.S0+L+R.first_p50}} ms | {{fresh.S0+G.first_p50}} ms | {{fresh.S1.first_p50}} ms (반복 {{fresh.S1.first_p50.range}}) |

final-v1(54aca5e6, mode=stop {{fresh.S0.succ.n}} 에피소드, 확인 뒤 누르기 {{fresh.final.n}} 에피소드는 따로). 지연: 반복이 있으면 반복별 p50의 중앙값(괄호는 범위). LLM 서버를 여러 작업이 같이 써서 S1 지연은 실행 시각마다 흔들린다.

최종 구성 graph-fs는 다른 실행(커버리지 지도, `results/graph-select/fresh`)이라 위 표에 넣지 않았다: fresh {{gsfresh.gfs.safe.pct}}%, LLM {{gsfresh.gfs.llm_per_ep}}회, 토큰 약 {{gsfresh.gfs.tok_per_ep}}, 첫 안내 p50 {{gsfresh.gfs.first_p50}} ms, S1 rep1과 과제 단위 차이 {{gsfresh.cl.gfs.vs.S1.diff}}%p [{{gsfresh.cl.gfs.vs.S1.lo}}, {{gsfresh.cl.gfs.vs.S1.hi}}], {{gsfresh.cl.gfs.vs.S1.p}}(다른 커밋). §19-21.
