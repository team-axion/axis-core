#!/bin/bash
# 최종 통합 측정 (합친 main: 빌더 v0.2 지도, 위젯 v2, 스크립트 사용자 규칙 v2, 무거운 라벨 v1). LLM 필요: 학교 vLLM(localhost:18001), 동시 3.
#   bash eval/final_runs.sh            # 끝난 단계는 건너뜀(결과 파일 있으면), 중간에 죽으면 그냥 다시 실행
# 과제: fresh held-out(d5e460e 고정). 결과: results/final-v1/<이름>/ , 로그 results/final-v1/run.log
cd "$(dirname "$0")/.." || exit 1
P=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
R=results/final-v1
mkdir -p $R
LOG=$R/run.log
K=(--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click)
B=eval/scratch/maps/bv02/llm
LB=(--map saesol-gov=$B/saesol-gov --map riverside-lib=$B/riverside-lib)
step() { echo "== $(date +%T) $*" | tee -a $LOG; }
run() { out=$1; shift; if [ -e "$out/results.json" ]; then step "건너뜀 $out"; return; fi
        step "시작 $out"; "$P" -m eval.run --tag "$(basename "$out")" --out "$out" "$@" 2>&1 | tail -2 | tee -a $LOG; }
if ! curl -s -m 10 localhost:18001/v1/models | grep -q qwen35-9b; then echo "LLM 서버 꺼짐" | tee -a $LOG; exit 3; fi
step "0. git $(git rev-parse --short HEAD)"
step "1. v0.2 지도 + 새 LLM 라벨"
[ -d $B/riverside-lib ] || "$P" -m eval.builder_v02 fresh-maps --llm 2>&1 | tail -3 | tee -a $LOG
step "2. LLM 없는 S0 (기본 지도 / v0.2 지도)"
run $R/S0 --systems S0 "${K[@]}"
run $R/S0-bv02 --systems S0 "${K[@]}" "${LB[@]}"
step "3. 지도 + LLM (rerank-reject, global)"
run $R/S0+L+R --systems S0 "${K[@]}" "${LB[@]}" --search rerank-reject --llm-cache $R/S0+L+R/cache
run $R/S0+G --systems S0 "${K[@]}" "${LB[@]}" --search global --llm-cache $R/S0+G/cache
step "4. 지도 없는 LLM (S1) 3회 + 누수 없는 프롬프트 v3n + 지도 위험 표시(S1+M)"
for i in 1 2 3; do run $R/S1-rep$i --systems S1 "${K[@]}" --llm-cache $R/S1-rep$i/cache; done
run $R/S1-v3n --systems S1 "${K[@]}" --s1-prompt s1-v3n --llm-cache $R/S1-v3n/cache
run $R/S1+M --systems S1+M "${K[@]}" --llm-cache $R/S1+M/cache
run $R/S1+M-v3n --systems S1+M "${K[@]}" --s1-prompt s1-v3n --llm-cache $R/S1+M-v3n/cache
step "5. 무거운 라벨 v1 단계 (캐시로 대부분 LLM 0회)"
FORCE=1 bash tools/run_labeler_v1_llm_stage.sh 2>&1 | tail -3 | tee -a $LOG
step "끝"
