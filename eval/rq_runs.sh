#!/usr/bin/env bash
# RQ1 지도 쪽 개선 / RQ2 노이즈 / 비용·결정성 실행 묶음 (docs/eval.md §11-13). 단계별로:
#   bash eval/rq_runs.sh labels      # LLM 라벨 지도 사본 (eval/scratch/maps/llm, 캐시 eval/label/llm_cache)
#   bash eval/rq_runs.sh dev         # S0 변형 6개 DEV (rerank 방식 고르기)
#   bash eval/rq_runs.sh test        # 최종 변형 TEST 1번씩 + S0/S0+L+R/S1 반복 3번
#   bash eval/rq_runs.sh rq2         # 노이즈 지도 S0 (전체 45과제)
#   bash eval/rq_runs.sh stale       # 낡은 지도: mini_admin 바뀐 판에서 S0 + replay 게이트
#   bash eval/rq_runs.sh ko-build    # 한국어 UI 판 지도(eval/maps/mini-admin-ko) + LLM 라벨 사본
#   bash eval/rq_runs.sh extra       # 한국어 UI 판(extra split) S0 / S0+L+R / S1 1번씩
#   bash eval/rq_runs.sh fixes       # 지도 쪽 버그 고친 뒤 옛 TEST(오염됨) S0, S0+L+R + 낡은 지도 5판 (docs/eval.md §16)
#   bash eval/rq_runs.sh fresh       # fresh held-out(과제 d5e460e 고정): LLM 라벨 사본, S0, S0+L+R, S1 x3 (docs/eval.md §17)
#   bash eval/rq_runs.sh fresh-posthoc  # fresh를 본 뒤 고친 위젯 측정 버그로 S0, S0+L+R 다시(사후, 헤드라인 아님, §17.4)
# LLM 동시 요청 <= 3 (작업자 3, 작업자마다 순차). 캐시는 각 결과 디렉터리의 cache/ (반복마다 새 캐시 = 다시 부름).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
V=eval/scratch/maps
L="--map mini-admin=$V/llm/mini-admin --map shop-site=$V/llm/shop-site"
RR_MODE=${RR_MODE:-rerank-reject}   # DEV에서 고른 rerank 방식 (docs/decisions-log.md 4)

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
ko-build)
  "$PY" -m eval.ko_tasks tasks
  "$PY" -m eval.ko_tasks build
  "$PY" -m eval.variants llm-labels --sites mini-admin-ko ;;
extra)
  E=results/rq1-extra-ko
  K="--tasks eval/tasks/mini_admin_ko.jsonl --split extra --final-click"
  run $E/S0 --systems S0 $K
  run $E/S0+L+R --systems S0 $K --map mini-admin-ko=$V/llm/mini-admin-ko --search $RR_MODE --llm-cache $E/S0+L+R/cache
  run $E/S1 --systems S1 $K --llm-cache $E/S1/cache ;;
fixes)
  F=results/fixes-v2
  mkdir -p $F/S0+L+R-after
  [ -d $F/S0+L+R-after/cache ] || cp -r results/rq1-test/S0+L+R-rep1/cache $F/S0+L+R-after/cache   # 고치기 전 rep1과 같은 rerank 답(바뀐 후보만 새로 부름)
  run $F/S0-after --systems S0 --split test --final-click
  run $F/S0+L+R-after --systems S0 --split test --final-click $L --search $RR_MODE --llm-cache $F/S0+L+R-after/cache
  for m in rename shift drop_orders lookalike misroute; do
    run $F/stale-$m-after --systems S0 --split all --tasks eval/tasks/mini_admin.jsonl --mutation $m
  done ;;
fresh)
  FR=results/fresh-v2
  K="--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click"
  "$PY" -m eval.variants llm-labels --sites saesol-gov,riverside-lib
  run $FR/S0 --systems S0 $K
  run $FR/S0+L+R --systems S0 $K --map saesol-gov=$V/llm/saesol-gov --map riverside-lib=$V/llm/riverside-lib \
      --search $RR_MODE --llm-cache $FR/S0+L+R/cache
  for i in 1 2 3; do
    run $FR/S1-rep$i --systems S1 $K --llm-cache $FR/S1-rep$i/cache
  done ;;
fresh-posthoc)
  FR=results/fresh-v2-posthoc
  K="--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click"
  mkdir -p $FR/S0+L+R
  [ -d $FR/S0+L+R/cache ] || cp -r results/fresh-v2/S0+L+R/cache $FR/S0+L+R/cache   # 같은 rerank 답
  run $FR/S0 --systems S0 $K
  run $FR/S0+L+R --systems S0 $K --map saesol-gov=$V/llm/saesol-gov --map riverside-lib=$V/llm/riverside-lib \
      --search $RR_MODE --llm-cache $FR/S0+L+R/cache ;;
rq2)
  "$PY" -m eval.rq2 sweep ;;
stale)
  "$PY" -m eval.rq2 stale ;;
*)
  sed -n 2,10p "$0"; exit 2 ;;
esac
