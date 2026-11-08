#!/bin/bash
# design-v2 2단계 실행(사전 등록 docs/decisions-log.md 2026-11-09, 문서 docs/design-v2-step2.md). 사용: bash eval/dv2s2_runs.sh <변형> <split...>
#   변형: B0(graph-fs, 기준을 사용자 v3로 다시) | L(live 묶기) | LM(+ LLM live 고르기) | LMW(+ walk, 주 변형) | LW(개발 ablation)
#   지도: builder-templates F-guard(eval/scratch/bt -> 그 작업 공간, 읽기만). 평가 사용자 v3(AXIS_EVAL_USER, 바꾸려면 USER_RULES=v2).
#   LLM 캐시(git 밖 eval/scratch/dv2s2/cache/<split>/<변형>): 기준 B0-F-guard 실행 캐시 사본에서 시작(고르기 1회는 hit),
#   묶기 LLM 호출만 새로(학교 vLLM, 작업자 3 = 동시 3 이하). 결과: results/design-v2-step2/runs/<split>/<변형>/results.json (트레이스 git 밖)
#   TASKS=파일들 을 주면 그 과제만(개발 부분 실행), OUT으로 결과 위치 바꿈.
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
BT=${BT:-$HOME/.paseo/worktrees/0galzdph/builder-templates}
OUT=${OUT:-results/design-v2-step2/runs}
UR=${USER_RULES:-v3}
CACHE=eval/scratch/dv2s2/cache
M=eval/scratch/bt/F-guard
mkdir -p eval/scratch
[ -e eval/scratch/bt ] || ln -s "$BT/eval/scratch/bt" eval/scratch/bt
var=$1; shift
case $var in
  B0) search=graph-fs ;;
  L) search=graph-fs-L ;;
  LM) search=graph-fs-LM ;;
  LMW) search=graph-fs-LMW ;;
  LW) search=graph-fs-LW ;;
  LMWF) search=graph-fs-LMWF ;;
  F) search=graph-fs-F ;;
  *) echo "모르는 변형 $var"; exit 2 ;;
esac
for split in "$@"; do
  out=$OUT/$split/$var
  [ -f "$out/results.json" ] && [ -z "$FORCE" ] && { echo "skip $out"; continue; }
  c=$CACHE/$split/$var
  if [ ! -d "$c" ]; then
    mkdir -p "$(dirname "$c")"
    cp -R "$BT/results/builder-templates/guide/$split/B0-F-guard/cache" "$c"
  fi
  code=$(curl -s -m 5 -o /dev/null -w "%{http_code}" localhost:18001/v1/models || true)
  if [ "$code" != 200 ] && [ "$var" != B0 ] && [ "$var" != L ] && [ "$var" != F ]; then
    echo "LLM 서버 $code — 나중에 다시: bash eval/dv2s2_runs.sh $var $split"; exit 1
  fi
  tasks=${TASKS:-"eval/tasks/${split}_saesol.jsonl eval/tasks/${split}_riverside.jsonl"}
  mkdir -p "$out"
  AXIS_EVAL_USER=$UR PYTHONPATH=. $PY -m eval.run --tag "dv2s2-$var" --out "$out" --systems S0 --final-click --search "$search" \
    --llm-cache "$c" --map saesol-gov=$M/saesol-gov --map riverside-lib=$M/riverside-lib \
    --tasks $tasks --split "$split" > "$out.log" 2>&1 \
    || { echo "FAIL $out"; tail -5 "$out.log"; exit 1; }
  echo "$out $(grep -h '^done' "$out.log")"
done
