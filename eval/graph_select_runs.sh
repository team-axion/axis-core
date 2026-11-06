#!/bin/bash
# graph-select 재측정(docs/graph-select.md). 사용: bash eval/graph_select_runs.sh safety|fresh3|cands
# 지도: eval/scratch/maps/coverage/{base,llm}/<site> (builder-coverage 산출물, git 무시). LLM 캐시는 결과 디렉터리 cache/(git 무시)
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
OUT=${OUT:-results/graph-select}
M=eval/scratch/maps/coverage
run() {  # run <split> <tag> <search> <maps: base|llm> <tasks...>
  split=$1; tag=$2; search=$3; maps=$4; shift 4
  out=$OUT/$split/$tag
  [ -f "$out/results.json" ] && [ -z "$FORCE" ] && { echo "skip $out"; return; }
  $PY -m eval.run --tag "$tag" --out "$out" --systems S0 --final-click --search "$search" --llm-cache "$out/cache" \
    --map saesol-gov=$M/$maps/saesol-gov --map riverside-lib=$M/$maps/riverside-lib --tasks "$@" --split "$split" > "$out.log" 2>&1 \
    || { echo "FAIL $out"; tail -5 "$out.log"; return 1; }
  echo "$out $(grep -h '^done' "$out.log")"
}
F="eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl"
F2="eval/tasks/fresh2_saesol.jsonl eval/tasks/fresh2_riverside.jsonl"
F3="eval/tasks/fresh3_saesol.jsonl eval/tasks/fresh3_riverside.jsonl"
mkdir -p $OUT/fresh $OUT/fresh2 $OUT/fresh3
case "$1" in
  safety)   # 1단계: 고친 위젯/하네스로 S0, S0+G, S0+Gg (fresh, fresh2)
    for s in fresh2 fresh; do
      T=$([ $s = fresh ] && echo $F || echo $F2)
      run $s S0 base base $T; run $s S0+G global llm $T; run $s S0+Gg graph llm $T
    done ;;
  fresh3)   # 2단계 기준선(fresh3)
    run fresh3 S0 base base $F3; run fresh3 S0+G global llm $F3; run fresh3 S0+Gg graph llm $F3 ;;
  cands)    # 2단계 후보 (a) (b) (c): fresh2, fresh3로 고르고 fresh는 보고만
    for s in fresh2 fresh3 fresh; do
      T=$([ $s = fresh ] && echo $F || ([ $s = fresh2 ] && echo $F2 || echo $F3))
      run $s S0+Gg-a graph-v1 llm $T; run $s S0+Gg-b graph-fs llm $T; run $s S0+Gg-c graph-gate llm $T
    done ;;
esac
