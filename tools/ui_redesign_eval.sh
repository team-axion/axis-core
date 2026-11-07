#!/usr/bin/env bash
# UI 리디자인 전/후 에피소드 비교용 S0 실행 (LLM 0회). 사용: bash tools/ui_redesign_eval.sh before|after [fresh fresh2 widget]
set -u
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
WHO=$1; shift
SPLITS=${*:-fresh fresh2 widget}
OUT=results/ui-redesign/$WHO
mkdir -p "$OUT"
git rev-parse --short HEAD > "$OUT/GIT"
for s in $SPLITS; do
  case $s in
    fresh)  T="eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl" ;;
    fresh2) T="eval/tasks/fresh2_saesol.jsonl eval/tasks/fresh2_riverside.jsonl" ;;
    widget) T="eval/tasks/widget_v2.jsonl" ;;
  esac
  echo "== $s $(date +%T)"
  $PY -m eval.run --tag S0 --out "$OUT/$s" --systems S0 --tasks $T --split $s --final-click 2>&1 | tail -2
done
