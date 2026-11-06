#!/bin/bash
# wave 3a 하이브리드 실험(docs/decisions-log.md 사전 등록 E1/E2, docs/eval.md §18). fresh held-out(과제 d5e460e), mode stop + final.
#   bash eval/wave3a_runs.sh fresh     S1+M(v3, fresh-v2 S1-rep1 캐시) / S0+L+R(같은 커밋, fresh-v2 rerank 캐시) / S1-v3n / S1+M-v3n / S0+G
#   지도 LLM 라벨 사본이 없으면 먼저: python -m eval.variants llm-labels --sites saesol-gov,riverside-lib (캐시 eval/label/llm_cache)
cd "$(dirname "$0")/.." || exit 1
P=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
R=results/wave3a
K=(--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click)
L=(--map saesol-gov=eval/scratch/maps/llm/saesol-gov --map riverside-lib=eval/scratch/maps/llm/riverside-lib)
seed_cache() { mkdir -p "$2"; [ -d "$2/cache" ] || cp -r "$1" "$2/cache"; }   # 같은 LLM 답(캐시)에서 시작
run() { out=$1; shift; "$P" -m eval.run --tag "$(basename "$out")" --out "$out" "$@" | tail -1; }
case $1 in
  fresh)
    seed_cache results/fresh-v2/S1-rep1/cache $R/S1+M
    run $R/S1+M --systems S1+M "${K[@]}" --llm-cache $R/S1+M/cache
    seed_cache results/fresh-v2/S0+L+R/cache $R/S0+L+R
    run $R/S0+L+R --systems S0 "${K[@]}" "${L[@]}" --search rerank-reject --llm-cache $R/S0+L+R/cache
    run $R/S1-v3n --systems S1 "${K[@]}" --s1-prompt s1-v3n --llm-cache $R/S1-v3n/cache
    seed_cache $R/S1-v3n/cache $R/S1+M-v3n
    run $R/S1+M-v3n --systems S1+M "${K[@]}" --s1-prompt s1-v3n --llm-cache $R/S1+M-v3n/cache
    run $R/S0+G --systems S0 "${K[@]}" "${L[@]}" --search global --llm-cache $R/S0+G/cache ;;
  *) sed -n 2,5p "$0"; exit 1 ;;
esac
