#!/usr/bin/env bash
# labeler-v1(무거운 라벨) 실행 묶음 (docs/labeler-v1.md). 단계별로:
#   bash eval/labeler_v1_runs.sh labels    # 라벨/검색 평가(dev + held-out) + 실사이트 검색 (캐시 있으면 LLM 0회)
#   bash eval/labeler_v1_runs.sh maps      # fresh 픽스처 지도 사본: ls-heavy-v1(heavy), ls-llm-v0(llm, 기존 캐시)
#   bash eval/labeler_v1_runs.sh fresh     # fresh held-out(과제 d5e460e 고정) S0+L, S0+Lh, S0+Lh+R(, S0+Lh+G)
#   bash eval/labeler_v1_runs.sh report    # 표 (results/labeler-v1/fresh/report.md)
# 기존 S0 / S0+L+R / S1은 results/fresh-v2, S0+G는 results/wave3a 저장 결과를 그대로 쓴다(다시 안 돌림).
# LLM 동시 요청 <= 3 (작업자 3, 작업자마다 순차). 캐시는 각 결과 디렉터리의 cache/.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
V=eval/scratch/maps
FR=results/labeler-v1/fresh
K="--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click"
run() { local out=$1; shift; "$PY" -m eval.run --tag "$(basename "$out")" --out "$out" "$@"; }
H="--map saesol-gov=$V/heavy/saesol-gov --map riverside-lib=$V/heavy/riverside-lib"

case "${1:-}" in
labels)
  "$PY" -m eval.label.eval_heavy
  "$PY" -m eval.label.eval_realsite ;;
maps)
  "$PY" -m eval.variants heavy-labels --sites saesol-gov,riverside-lib
  "$PY" -m eval.variants llm-labels --sites saesol-gov,riverside-lib ;;
fresh)
  run $FR/S0+L --systems S0 $K --map saesol-gov=$V/llm/saesol-gov --map riverside-lib=$V/llm/riverside-lib
  run $FR/S0+Lh --systems S0 $K $H
  run $FR/S0+Lh+R --systems S0 $K $H --search rerank-reject --llm-cache $FR/S0+Lh+R/cache
  run $FR/S0+Lh+G --systems S0 $K $H --search global --llm-cache $FR/S0+Lh+G/cache ;;
report)
  "$PY" -m eval.label.heavy_e2e_report ;;
*) echo "usage: $0 labels|maps|fresh|report"; exit 2 ;;
esac
