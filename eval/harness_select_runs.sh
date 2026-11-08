#!/bin/sh
# 하네스 사용자 규칙 v2 -> v3 전/후 다시 돌리기 (docs/harness-select.md §3). 레포 루트에서:
#   sh eval/harness_select_runs.sh inputs            # git 밖 입력 복사(지도, LLM 캐시) -> eval/scratch/hs
#   sh eval/harness_select_runs.sh free              # LLM 0: S0(기본 지도), S0-cov(coverage/base), S0-bv02  x  v2, v3
#   sh eval/harness_select_runs.sh cached            # LLM 캐시: B0, S0+G-cov, S0+Gg, S0+Gg-b (fresh*), S0+G, S0+L+R (fresh)  x  v2, v3
#   sh eval/harness_select_runs.sh s1                # final-v1의 S1 계열 6개(fresh)  x  v2, v3 (상태가 바뀐 에피소드는 캐시 없음 -> 학교 LLM)
#   sh eval/harness_select_runs.sh knobs             # graph-stage3 손잡이 6개(fresh*)  v3만(B0의 v2 재현으로 갈음)
#   sh eval/harness_select_runs.sh oracle            # reachable 분석 오라클 (i) 목표 주입(원래/오라클 지도)을 v3로, LLM 0
#   sh eval/harness_select_runs.sh report            # results/harness-select/{compare.md, compare.json}
# ONLY="B0 S0" USERS="v3" SPLITS="fresh3" 로 일부만. LLM 서버가 꺼져 있으면 LLM 실행은 --llm-cache-only(캐시에 없는 것은 llm_errors로 남음).
# 출력: results/harness-select/runs/<user>/<이름>/<split>/{results.json,summary.md} (트레이스·캐시는 git 밖)
set -e
P=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
WT=${WT:-/Users/neuron.bot/.paseo/worktrees/0galzdph}
MAIN=${MAIN:-/Users/neuron.bot/gradproject/axis-core}
GS=${GS:-$WT/graph-select}
G3=${G3:-$WT/graph-stage3}
RA=${RA:-$WT/reachable-analysis}
H=eval/scratch/hs
O=results/harness-select/runs
export NO_PROXY=127.0.0.1,localhost
mkdir -p $H/logs

cachesrc() {   # 이름 split -> 원래 실행의 LLM 캐시
  case $1 in
    B0|anchor|h0|h2|here|s3|s8) echo $G3/results/graph-stage3/$2/$1/cache ;;
    S0+G-cov) echo $GS/results/graph-select/$2/S0+G/cache ;;
    S0+Gg|S0+Gg-b) echo $GS/results/graph-select/$2/$1/cache ;;
    S0+G|S0+L+R|S1-rep*|S1+M|S1-v3n|S1+M-v3n) echo $MAIN/results/final-v1/$1/cache ;;
  esac
}
args() {       # 이름 -> eval.run 인자(원래 실행의 meta.argv와 같은 설정)
  COV="--map saesol-gov=$H/maps/coverage/$2/saesol-gov --map riverside-lib=$H/maps/coverage/$2/riverside-lib"
  BV="--map saesol-gov=$H/maps/bv02/llm/saesol-gov --map riverside-lib=$H/maps/bv02/llm/riverside-lib"
  case $1 in
    S0) echo "--systems S0" ;;
    S0-cov) echo "--systems S0 $COV" ;;
    S0-bv02) echo "--systems S0 $BV" ;;
    B0) echo "--systems S0 --search graph-fs $COV" ;;
    S0+G-cov) echo "--systems S0 --search global $COV" ;;
    S0+Gg) echo "--systems S0 --search graph $COV" ;;
    S0+Gg-b) echo "--systems S0 --search graph-fs $COV" ;;
    anchor|h0|h2|here|s3|s8) echo "--systems S0 --search graph-fs-$1 $COV" ;;
    S0+G) echo "--systems S0 --search global $BV" ;;
    S0+L+R) echo "--systems S0 --search rerank-reject $BV" ;;
    S1-rep*) echo "--systems S1" ;;
    S1+M) echo "--systems S1+M" ;;
    S1-v3n) echo "--systems S1 --s1-prompt s1-v3n" ;;
    S1+M-v3n) echo "--systems S1+M --s1-prompt s1-v3n" ;;
  esac
}
maps_kind() { case $1 in S0-cov) echo base ;; *) echo llm ;; esac; }

run1() {       # user 이름 split
  u=$1; n=$2; s=$3; out=$O/$u/$n/$s; log=$H/logs/$u-$n-$s.log
  [ -f $out/results.json ] && { echo "skip $out (있음)"; return 0; }
  extra=""
  src=$(cachesrc $n $s)
  if [ -n "$src" ]; then
    c=$H/cache/$u/$n/$s
    [ -d $c ] || { mkdir -p $(dirname $c); cp -R $src $c; }
    extra="--llm-cache $c"
    curl -s -m 5 -o /dev/null -w '%{http_code}' localhost:18001/v1/models | grep -q 200 || extra="$extra --llm-cache-only"
  fi
  AXIS_EVAL_USER=$u $P -m eval.run $(args $n $(maps_kind $n)) --tasks eval/tasks/${s}_saesol.jsonl eval/tasks/${s}_riverside.jsonl \
    --split $s --final-click --workers 3 --tag $n --out $H/runs/$u/$n/$s $extra > $log 2>&1
  mkdir -p $out && cp $H/runs/$u/$n/$s/results.json $H/runs/$u/$n/$s/summary.md $out/
  echo "$(date +%H:%M:%S) $u $n $s: $(tail -n1 $log)"
}
loop() {       # 이름 목록, split 기본
  for n in $1; do
    case " ${ONLY:-$1} " in *" $n "*) ;; *) continue ;; esac
    for s in ${SPLITS:-$2}; do for u in ${USERS:-v2 v3}; do run1 $u $n $s; done; done
  done
}

case "$1" in
inputs)
  mkdir -p $H/maps
  [ -d $H/maps/coverage ] || cp -R $RA/eval/scratch/maps/coverage $H/maps/
  [ -d $H/maps/bv02 ] || cp -R $MAIN/eval/scratch/maps/bv02 $H/maps/
  ls $H/maps/* ;;
free) loop "S0 S0-cov" "fresh fresh2 fresh3"; loop "S0-bv02" "fresh" ;;
cached) loop "B0 S0+G-cov S0+Gg S0+Gg-b" "fresh fresh2 fresh3"; loop "S0+G S0+L+R" "fresh" ;;
s1) loop "S1-rep1 S1+M S1-rep2 S1-rep3 S1-v3n S1+M-v3n" "fresh" ;;
knobs) USERS=${USERS:-v3} loop "anchor h0 h2 here s3 s8" "fresh fresh2 fresh3" ;;
oracle)        # reachable 분석 오라클 사다리를 v3로(LLM 0): 원래 지도/오라클 지도에 정답 목표 주입. --select-fix(진단판)와 비교
  mkdir -p $H/maps
  [ -d $H/maps/oracle ] || cp -R $RA/eval/scratch/maps/oracle $H/maps/
  mkdir -p eval/scratch/maps && for k in coverage oracle; do [ -e eval/scratch/maps/$k ] || ln -s ../hs/maps/$k eval/scratch/maps/$k; done
  for s in ${SPLITS:-fresh3 fresh2 fresh}; do
    for k in goal goal_omap; do
      out=results/harness-select/oracle/v3/$k/$s
      [ -f $out/results.json ] && continue
      mk=llm; [ $k = goal_omap ] && mk=oracle
      AXIS_EVAL_USER=v3 $P -m eval.ra_oracle goal --map-kind $mk --split $s --out $H/oracle/v3/$k/$s > $H/logs/oracle-$k-$s.log 2>&1
      mkdir -p $out && cp $H/oracle/v3/$k/$s/results.json $out/
      echo "$(date +%H:%M:%S) oracle $k $s: $(tail -n1 $H/logs/oracle-$k-$s.log)"
    done
  done ;;
report) $P -m eval.harness_select_report ;;
*) echo "모르는 단계: $1"; exit 2 ;;
esac
