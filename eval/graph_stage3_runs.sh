#!/bin/bash
# graph-stage3 ablation(사전 등록 docs/graph-stage3.md §1). 사용: bash eval/graph_stage3_runs.sh <키...> [fresh]
#   키: B0(graph-fs) s3 s8 h0 h2 here anchor. 마지막 인자가 fresh면 fresh(보고만)도.
# 지도: eval/scratch/maps/coverage/llm/<site>(graph-select 작업 공간 사본, git 무시). LLM 캐시는 결과 디렉터리 cache/(git 무시)
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
OUT=${OUT:-results/graph-stage3}
M=eval/scratch/maps/coverage/llm
run() {  # run <split> <tag> <search> <tasks...>
  split=$1; tag=$2; search=$3; shift 3
  out=$OUT/$split/$tag
  [ -f "$out/results.json" ] && [ -z "$FORCE" ] && { echo "skip $out"; return; }
  mkdir -p "$out"
  $PY -m eval.run --tag "$tag" --out "$out" --systems S0 --final-click --search "$search" --llm-cache "$out/cache" \
    --map saesol-gov=$M/saesol-gov --map riverside-lib=$M/riverside-lib --tasks "$@" --split "$split" > "$out.log" 2>&1 \
    || { echo "FAIL $out"; tail -5 "$out.log"; return 1; }
  echo "$out $(grep -h '^done' "$out.log")"
}
key() { [ "$1" = B0 ] && echo graph-fs || echo "graph-fs-$1"; }   # macOS bash 3.2: 연관 배열 없음
splits="fresh2 fresh3"
keys=""
for a in "$@"; do [ "$a" = fresh ] && splits="fresh" || keys="$keys $a"; done
for k in $keys; do
  for s in $splits; do
    run $s "$k" "$(key $k)" eval/tasks/${s}_saesol.jsonl eval/tasks/${s}_riverside.jsonl
  done
done
