#!/bin/bash
# 실사이트 평가 실행 묶음 (docs/realsite.md §13). 빌드(실사이트)는 여기 없음: python -m eval.realsite build --site S 를 사이트마다 한 번.
#   bash eval/realsite_runs.sh main    오프라인 재생, 4곳 × S0/S0+L/S0+L+R/S1 → results/realsite/main  (네트워크 0, LLM: S1과 +R)
#   bash eval/realsite_runs.sh live    라이브 확인(사이트당 상한 40, 한 번만): replay 게이트 + S0+L canonical reachable
#   bash eval/realsite_runs.sh fix     S0 계열 다시 → results/realsite/fix1 (서버 수정 뒤)
#   bash eval/realsite_runs.sh rq2     같은 크롤로 재빌드/노이즈 지도 + S0+L + 오프라인 게이트 → results/realsite/rq2
#   bash eval/realsite_runs.sh report  표 다시 쓰기
cd "$(dirname "$0")/.." || exit 1
P=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
SITES="govuk datago konkuk sauce"
LC=eval/cache/realsite-llm
ids() { case $1 in
  govuk) echo rs-gv01,rs-gv02,rs-gv03,rs-gv04,rs-gv05,rs-gv06,rs-gv07,rs-gv08,rs-gv09,rs-gv10;;
  datago) echo rs-dg01,rs-dg02,rs-dg03,rs-dg04,rs-dg05,rs-dg06,rs-dg07,rs-dg08,rs-dg09;;
  konkuk) echo rs-kk01,rs-kk02,rs-kk03,rs-kk04,rs-kk05,rs-kk06,rs-kk07,rs-kk08,rs-kk09,rs-kk10,rs-kk11;;
  sauce) echo rs-sc01,rs-sc02,rs-sc03,rs-sc04,rs-sc05,rs-sc06;;
esac; }
s0fam() {   # $1 = 결과 루트
  for s in $SITES; do O=$1/$s
    $P -m eval.realsite run --sites $s --systems S0 --label-sets ls-heuristic-v0 --tag S0 --out $O/S0 | tail -1
    $P -m eval.realsite run --sites $s --systems S0 --tag S0+L --out $O/S0+L | tail -1
    $P -m eval.realsite run --sites $s --systems S0 --search rerank-reject --tag S0+L+R --llm-cache $LC --out $O/S0+L+R | tail -1
  done
}
case $1 in
  main) s0fam results/realsite/main
        for s in $SITES; do $P -m eval.realsite run --sites $s --systems S1 --tag S1 --llm-cache $LC --out results/realsite/main/$s/S1 | tail -1; done;;
  live) R=results/realsite/live; mkdir -p $R
        for s in $SITES; do
          [ -f $R/regate-$s.json ] || $P -m eval.realsite regate --site $s --out $R/regate-$s.json
          $P -m eval.realsite run --sites $s --systems S0 --live --task-ids $(ids $s) --variants canonical --tag "S0+L live" --out $R/$s | tail -2
        done
        $P -m eval.realsite status --out $R/politeness.json > /dev/null;;
  fix)  s0fam results/realsite/fix1;;
  rq2)  OUT=eval/maps/realsite-rq2; R=results/realsite/rq2; mkdir -p $R
        for s in $SITES; do
          $P -m eval.realsite rebuild --site $s --variant d1 --llm-labels -- --depth 1 > $R/rebuild-$s-d1.log 2>&1
          for spec in "state_merge 0.25" "state_merge 0.5" "edge_drop 0.5"; do set -- $spec; $P -m eval.realsite noise --site $s --kind $1 --rate $2 --seed 0 | tail -1; done
        done
        for d in $OUT/*/; do v=$(basename $d); s=${v%%-*}
          $P -m eval.realsite run --sites $s --systems S0 --map $s=$d --tag "S0+L@$v" --out $R/$v | tail -1
          $P -m eval.realsite regate --site $s --offline --vdir $d$(cat $d/ACTIVE) --out $R/$v/regate.json > /dev/null 2>&1
        done
        for s in $SITES; do $P -m eval.realsite regate --site $s --offline --out $R/base-$s-regate.json > /dev/null 2>&1; done;;
  report) $P -m eval.realsite_report results/realsite/main/*/* --ref S1 --out results/realsite/main/summary.md --failures results/realsite/main/failures.md > /dev/null
          $P -m eval.realsite_report results/realsite/fix1/*/* results/realsite/main/*/S1 --ref S1 --out results/realsite/fix1/summary.md > /dev/null;;
  *) sed -n 2,8p "$0"; exit 1;;
esac
