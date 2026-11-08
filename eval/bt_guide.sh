#!/bin/bash
# builder-templates 안내 실행(docs/builder-templates.md §4). 사용: bash eval/bt_guide.sh <시스템> <지도 변형> <split...>
#   시스템: S0(BM25, LLM 0, --search base) | B0(graph-fs, LLM 1회, --search graph-fs, 지도에 ls-llm-v0 필요)
#   지도 변형: eval/scratch/bt/<변형>/<site> (A = reachable-analysis coverage/base, A-llm = coverage/llm, F, F-items, F-guard, F-titles)
#   결과: results/builder-templates/guide/<split>/<시스템>-<변형>/results.json (트레이스·LLM 캐시는 git 무시)
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
OUT=${OUT:-results/builder-templates/guide}
sys=$1; var=$2; shift 2
search=$([ "$sys" = B0 ] && echo graph-fs || echo base)
M=eval/scratch/bt/$var
for split in "$@"; do
  out=$OUT/$split/$sys-$var
  [ -f "$out/results.json" ] && [ -z "$FORCE" ] && { echo "skip $out"; continue; }
  mkdir -p "$out"
  PYTHONPATH=. $PY -m eval.run --tag "$sys-$var" --out "$out" --systems S0 --final-click --search "$search" --llm-cache "$out/cache" \
    --map saesol-gov=$M/saesol-gov --map riverside-lib=$M/riverside-lib \
    --tasks eval/tasks/${split}_saesol.jsonl eval/tasks/${split}_riverside.jsonl --split "$split" > "$out.log" 2>&1 \
    || { echo "FAIL $out"; tail -5 "$out.log"; exit 1; }
  echo "$out $(grep -h '^done' "$out.log")"
done
