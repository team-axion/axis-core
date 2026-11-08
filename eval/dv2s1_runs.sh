#!/bin/bash
# design-v2 1단계 실행(사전 등록 docs/decisions-log.md 2026-11-09, 문서 docs/design-v2-step1.md). 사용: bash eval/dv2s1_runs.sh <변형> <split...>
#   변형: B0s(graph-fs + 대조 그림자, 기준 재현) | C(graph-fs + 대조) | PC(투영 + 대조, 주 변형) | P(투영 + 대조 그림자) | PCA(PC + args)
#         | PCl/Pl(개발 ablation: 줄 표시만, 검색 문서 없음)
#   지도: builder-templates F-guard(eval/scratch/bt -> 그 작업 공간, 읽기만). 평가 사용자 v2(기준 B0-F-guard와 같음).
#   LLM 캐시(git 밖 eval/scratch/dv2s1/cache): B0s/C는 기준 실행 캐시 사본(전부 hit이면 LLM 0), P는 PC 캐시 사본, PC/PCA는 새로(학교 vLLM, 작업자 3).
#   결과: results/design-v2-step1/runs/<split>/<변형>/results.json (트레이스 git 밖)
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
BT=${BT:-$HOME/.paseo/worktrees/0galzdph/builder-templates}
OUT=${OUT:-results/design-v2-step1/runs}
CACHE=eval/scratch/dv2s1/cache
M=eval/scratch/bt/F-guard
[ -e eval/scratch/bt ] || ln -s "$BT/eval/scratch/bt" eval/scratch/bt
var=$1; shift
case $var in
  B0s) search=graph-fs-osh; seed=bt ;;
  C) search=graph-fs-c; seed=bt ;;
  PC) search=graph-fs-pc; seed=new ;;
  P) search=graph-fs-p; seed=PC ;;
  PCA) search=graph-fs-pca; seed=new ;;
  PCl) search=graph-fs-pcl; seed=new ;;      # 개발 ablation: 검색 문서 없이 줄 표시만
  Pl) search=graph-fs-pl; seed=PCl ;;
  *) echo "모르는 변형 $var"; exit 2 ;;
esac
for split in "$@"; do
  out=$OUT/$split/$var
  [ -f "$out/results.json" ] && [ -z "$FORCE" ] && { echo "skip $out"; continue; }
  c=$CACHE/$split/$var
  if [ ! -d "$c" ]; then
    mkdir -p "$(dirname "$c")"
    case $seed in
      bt) cp -R "$BT/results/builder-templates/guide/$split/B0-F-guard/cache" "$c" ;;
      PC|PCl) cp -R "$CACHE/$split/$seed" "$c" ;;
      new) mkdir -p "$c" ;;
    esac
  fi
  if [ "$seed" = new ]; then
    code=$(curl -s -m 5 -o /dev/null -w "%{http_code}" localhost:18001/v1/models || true)
    [ "$code" = 200 ] || { echo "LLM 서버 $code — 나중에 다시: bash eval/dv2s1_runs.sh $var $split"; exit 1; }
  fi
  mkdir -p "$out"
  AXIS_EVAL_USER=v2 PYTHONPATH=. $PY -m eval.run --tag "dv2s1-$var" --out "$out" --systems S0 --final-click --search "$search" \
    --llm-cache "$c" --map saesol-gov=$M/saesol-gov --map riverside-lib=$M/riverside-lib \
    --tasks eval/tasks/${split}_saesol.jsonl eval/tasks/${split}_riverside.jsonl --split "$split" > "$out.log" 2>&1 \
    || { echo "FAIL $out"; tail -5 "$out.log"; exit 1; }
  echo "$out $(grep -h '^done' "$out.log")"
done
