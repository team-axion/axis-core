#!/usr/bin/env bash
# RQ1 지도 쪽 개선 / RQ2 노이즈 / 비용·결정성 실행 묶음 (docs/eval.md §11-13). 단계별로:
#   bash eval/rq_runs.sh labels      # LLM 라벨 지도 사본 (eval/scratch/maps/llm, 캐시 eval/label/llm_cache)
#   bash eval/rq_runs.sh dev         # S0 변형 6개 DEV (rerank 방식 고르기)
#   bash eval/rq_runs.sh test        # 최종 변형 TEST 1번씩 + S0/S0+L+R/S1 반복 3번
#   bash eval/rq_runs.sh rq2         # 노이즈 지도 S0 (전체 45과제)
#   bash eval/rq_runs.sh stale       # 낡은 지도: mini_admin 바뀐 판에서 S0 (+ eval.rq2 gate로 replay 게이트)
# LLM 동시 요청 <= 3 (작업자 3, 작업자마다 순차). 캐시는 각 결과 디렉터리의 cache/ (반복마다 새 캐시 = 다시 부름).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
V=eval/scratch/maps
L="--map mini-admin=$V/llm/mini-admin --map shop-site=$V/llm/shop-site"
RR_MODE=${RR_MODE:-rerank}      # DEV에서 고른 rerank 방식 (docs/decisions-log.md)

run() { local out=$1; shift; "$PY" -m eval.run --tag "$(basename "$out")" --out "$out" "$@"; }

case "${1:-}" in
labels)
  "$PY" -m eval.variants llm-labels ;;
dev)
  D=results/rq1-dev
  run $D/S0 --systems S0 --split dev
  run $D/S0+L --systems S0 --split dev $L
  run $D/S0+R --systems S0 --split dev --search rerank --llm-cache $D/S0+R/cache
  run $D/S0+RR --systems S0 --split dev --search rerank-reject --llm-cache $D/S0+RR/cache
  run $D/S0+L+R --systems S0 --split dev $L --search rerank --llm-cache $D/S0+L+R/cache
  run $D/S0+L+RR --systems S0 --split dev $L --search rerank-reject --llm-cache $D/S0+L+RR/cache ;;
test)
  T=results/rq1-test
  for i in 1 2 3; do
    run $T/S0-rep$i --systems S0 --split test --final-click
    run $T/S0+L+R-rep$i --systems S0 --split test --final-click $L --search $RR_MODE --llm-cache $T/S0+L+R-rep$i/cache
    run $T/S1-rep$i --systems S1 --split test --final-click --llm-cache $T/S1-rep$i/cache
  done
  run $T/S0+L --systems S0 --split test --final-click $L
  run $T/S0+R --systems S0 --split test --final-click --search $RR_MODE --llm-cache $T/S0+R/cache ;;
rq2)
  "$PY" -m eval.rq2 sweep ;;
stale)
  "$PY" -m eval.rq2 stale ;;
*)
  sed -n 2,8p "$0"; exit 2 ;;
esac
