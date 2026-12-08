#!/bin/bash
# Gemini 4 Hydrogen 민감도 실행(사전 등록 docs/gemini-hydrogen.md). 사용: bash eval/gemini_runs.sh <split> <시스템...>   시스템: B0 LMWF S1 S1+M
# 먼저 별도 터미널에서: python tools/agy_shim.py --port 18101 --model gemini-4-hydrogen-low --log <jsonl>
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
BT=${BT:-$HOME/.paseo/worktrees/0galzdph/builder-templates/eval/scratch/bt/F-guard}
OUT=${OUT:-results/gemini-hydrogen}
export PYTHONPATH=. AXIS_EVAL_USER=v3 AXIS_LLM_URL=http://127.0.0.1:18101/v1 AXIS_LLM_MODEL=gemini-4-hydrogen-low AXIS_LLM_TIMEOUT=90
split=$1; shift
tasks=""
for site in riverside saesol ongil; do f=eval/tasks/${split}_${site}.jsonl; [ -f $f ] && tasks="$tasks $f"; done
MAPS="--map saesol-gov=$BT/saesol-gov --map riverside-lib=$BT/riverside-lib"
[ -d eval/maps/ongil-bike ] && MAPS="$MAPS --map ongil-bike=eval/maps/ongil-bike"
for name in "$@"; do
  out=$OUT/$split/$name
  [ -f $out/results.json ] && { echo "skip $out"; continue; }
  case $name in
    B0) a="--systems S0 --search graph-fs" ;;
    LMWF) a="--systems S0 --search graph-fs-LMWF" ;;
    S1) a="--systems S1 --s1-prompt s1-v3n" ;;
    S1+M) a="--systems S1+M --s1-prompt s1-v3n" ;;
    *) echo "모르는 시스템 $name"; exit 2 ;;
  esac
  curl -s -m 5 localhost:18101/v1/models >/dev/null || { echo "agy 어댑터가 안 떠 있음"; exit 1; }
  mkdir -p $out
  $PY -m eval.run --tag "gem-$name" --out $out --final-click --split $split --tasks $tasks $MAPS --llm-cache $out/cache $a > $out.log 2>&1 \
    || { echo "FAIL $out"; tail -5 $out.log; exit 1; }
  echo "$out $(grep -h '^done' $out.log)"
done
