#!/bin/sh
# reachable 실패 분석 재현 (docs/reachable-analysis.md §재현). 레포 루트에서:  sh eval/ra_runs.sh [inputs|omap|oracles|cands|s1|report]
#   inputs  : git 밖 입력 복사(지도 coverage/{base,llm}, 실행 트레이스/LLM 캐시) - 다른 작업 공간 경로는 환경 변수로 바꿀 수 있음
#   omap    : 오라클 지도 만들기(LLM 0, 픽스처 브라우저)
#   oracles : 오라클 (i) 목표 주입(원래 지도 / 오라클 지도), 오라클 지도 + BM25, 원래 지도 + BM25(재현 확인)  LLM 0
#   cands   : 오라클 (ii) 후보 주입(graph-fs, LLM 필요: 학교 서버 localhost:18001)
#   s1      : (선택) S1을 fresh2/fresh3에 1회(LLM 필요) - 하이브리드 상한을 fresh2/3에서도 계산하려면
#   report  : episodes.csv + 표(eval.reachable_analysis, eval.ra_report)
set -e
P=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
GS=${GS:-/Users/neuron.bot/.paseo/worktrees/0galzdph/graph-select}
G3=${G3:-/Users/neuron.bot/.paseo/worktrees/0galzdph/graph-stage3}
MAIN=${MAIN:-/Users/neuron.bot/gradproject/axis-core}
R=eval/scratch/ra
O=results/reachable-analysis/oracle
mkdir -p $R/logs

case "${1:-all}" in
inputs|all)
  mkdir -p eval/scratch/maps $R/runs
  [ -d eval/scratch/maps/coverage ] || cp -R $GS/eval/scratch/maps/coverage eval/scratch/maps/
  for s in fresh fresh2 fresh3; do
    mkdir -p $R/runs/$s
    [ -d "$R/runs/$s/S0" ] || cp -R "$GS/results/graph-select/$s/S0" "$GS/results/graph-select/$s/S0+G" $R/runs/$s/
    [ -d "$R/runs/$s/B0" ] || cp -R $G3/results/graph-stage3/$s/B0 $R/runs/$s/B0
  done
  [ -d $R/runs/fresh/S1-rep1 ] || cp -R $MAIN/results/final-v1/S1-rep1 $R/runs/fresh/S1-rep1
  ;;
esac
case "${1:-all}" in
omap|all)
  $P -m eval.ra_oracle_map --report results/reachable-analysis/oracle_map_build.json > $R/logs/omap.log 2>&1
  cat $R/logs/omap.log ;;
esac
case "${1:-all}" in
oracles|all)
  # 이름 = 결과 디렉터리(results/reachable-analysis/oracle/<이름>/<split>) = episodes.csv 열 oracle_<이름>
  for s in ${SPLITS:-fresh3 fresh2 fresh}; do
    run() { k=$1; shift; $P -m eval.ra_oracle "$@" --split $s --out $R/oracle2/$k/$s > $R/logs/$k-$s.log 2>&1
            mkdir -p $O/$k/$s && cp $R/oracle2/$k/$s/results.json $O/$k/$s/results.json; tail -n1 $R/logs/$k-$s.log; }
    want() { case " ${ONLY:-base_orig b0 goal goal_omap base_omap base_llm b0_fix goal_fix goal_omap_fix} " in *" $1 "*) return 0;; esac; return 1; }
    want base_orig     && run base_orig     base --map-kind base                       # 재현 확인: S0 실제와 같아야 함
    want b0            && run b0            b0   --map-kind llm --llm-cache $R/runs/$s/B0/cache   # 재현 확인: B0 실제와 같아야 함(LLM은 캐시)
    want goal          && run goal          goal --map-kind llm
    want goal_omap     && run goal_omap     goal --map-kind oracle
    want base_omap     && run base_omap     base --map-kind oracle
    want base_llm      && run base_llm      base --map-kind llm                        # 대조: base_omap과 같은 라벨(LLM 지도) + 원래 지도
    want b0_fix        && run b0_fix        b0   --map-kind llm --llm-cache $R/runs/$s/B0/cache --select-fix
    want goal_fix      && run goal_fix      goal --map-kind llm --select-fix
    want goal_omap_fix && run goal_omap_fix goal --map-kind oracle --select-fix
  done ;;
esac
case "${1:-all}" in
cands)
  # LLM 캐시는 B0 캐시 사본에서 시작(목록이 같으면 같은 답이지만, 정답을 붙인 목록은 새 질문이라 대부분 새로 부름)
  for s in fresh3 fresh2 fresh; do
    mkdir -p $R/oracle2/cands-cache/$s
    [ -d $R/oracle2/cands-cache/$s/rerank ] || cp -R $R/runs/$s/B0/cache/rerank $R/oracle2/cands-cache/$s/rerank
    $P -m eval.ra_oracle cands --split $s --llm-cache $R/oracle2/cands-cache/$s --out $R/oracle2/cands/$s > $R/logs/cands-$s.log 2>&1
    mkdir -p $O/cands/$s && cp $R/oracle2/cands/$s/results.json $O/cands/$s/results.json
    tail -n1 $R/logs/cands-$s.log
  done ;;
esac
case "${1:-all}" in
s1)
  for s in fresh2 fresh3; do
    $P -m eval.run --systems S1 --tasks eval/tasks/${s}_saesol.jsonl eval/tasks/${s}_riverside.jsonl --split $s \
      --llm-cache $R/s1/$s/cache --out $R/s1/$s > $R/logs/s1-$s.log 2>&1
    mkdir -p results/reachable-analysis/s1/$s && cp $R/s1/$s/results.json results/reachable-analysis/s1/$s/results.json
  done ;;
esac
case "${1:-all}" in
report|all)
  $P -m eval.reachable_analysis episodes
  $P -m eval.ra_report ;;
esac
