#!/usr/bin/env bash
# labeler-v1의 LLM이 필요한 단계를 한 번에(재개 가능). docs/labeler-v1.md §8 '미실행: LLM 필요'.
#   bash tools/run_labeler_v1_llm_stage.sh            # 끝난 단계는 건너뜀(결과 파일이 있으면), 캐시가 있으면 LLM 다시 안 부름
#   FORCE=1 bash tools/run_labeler_v1_llm_stage.sh    # 결과 파일이 있어도 다시(캐시는 그대로 써서 대부분 LLM 0회)
# - LLM: 학교 서버 qwen35-9b(localhost:18001)만, temperature 0, thinking off, 동시 3 이하(axis/llmclient 세마포어 + 작업자 3).
#   유료 API 없음. 서버가 꺼져 있으면 아무것도 안 하고 끝냄(exit 3).
# - 캐시: eval/label/llm_cache_heavy/(무거운 라벨 + 평가 rerank/global, 커밋 대상), results/labeler-v1/fresh/*/cache(끝에서 끝 rerank/global).
#   중간에 죽으면 그냥 다시 실행: 받은 응답은 캐시에서 읽는다.
# - 예상 LLM 호출(첫 실행, docs/labeler-v1.md §8 표): 라벨 생성 약 280 + 다시 만들기 최대 약 330, 평가 rerank/global 약 1,100,
#   실사이트 +R 약 400, fresh +R 약 290 + +G 340. 합계 약 2,400-2,800회(대부분 출력 20토큰짜리 고르기).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
FORCE=${FORCE:-0}
V=eval/scratch/maps
FR=results/labeler-v1/fresh
K="--tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click"
H="--map saesol-gov=$V/heavy/saesol-gov --map riverside-lib=$V/heavy/riverside-lib"
LOG=results/labeler-v1/llm_stage.log
mkdir -p results/labeler-v1
step() { echo "== $(date +%T) $*" | tee -a "$LOG"; }
done_() { [ "$FORCE" != 1 ] && [ -e "$1" ]; }
run() { local out=$1; shift; if done_ "$out/results.json"; then step "건너뜀 $out"; return; fi
        "$PY" -m eval.run --tag "$(basename "$out")" --out "$out" "$@" 2>&1 | tail -2 | tee -a "$LOG"; }

if ! curl -s -m 10 localhost:18001/v1/models | grep -q qwen35-9b; then
  echo "LLM 서버(localhost:18001) 꺼짐 -> 아무것도 안 함"; exit 3
fi
step "0. 라이브 스모크(상태 1개)"; "$PY" -m tests.test_label_heavy 2>&1 | tail -3 | tee -a "$LOG"
step "1. 라벨/검색 평가 dev+held-out (무거운 라벨 생성: 데모 지도 2개 x full/noinputs)"
done_ eval/label/results/heavy.done || { "$PY" -m eval.label.eval_heavy 2>&1 | tee eval/label/results/heavy_eval.log | tail -5;
                                       touch eval/label/results/heavy.done; }
"$PY" -m eval.label.heavy_tables > eval/label/results/heavy_tables.md
PICK=$("$PY" -m eval.label.heavy_tables --pick-e2e); step "   규칙 9로 고른 LLM 0회 검색: $PICK"
step "2. 실사이트 목표 검색(무거운 라벨 4곳 + rerank-reject)"
done_ eval/label/results/realsite_heavy.done || { "$PY" -m eval.label.eval_realsite 2>&1 | tee eval/label/results/realsite_eval.log | tail -12;
                                                touch eval/label/results/realsite_heavy.done; }
"$PY" -m eval.label.heavy_tables > eval/label/results/heavy_tables.md
step "3. fresh 지도 사본(ls-heavy-v1)"
done_ $V/heavy/riverside-lib/ACTIVE || "$PY" -m eval.variants heavy-labels --sites saesol-gov,riverside-lib 2>&1 | tail -3 | tee -a "$LOG"
step "4. fresh 끝에서 끝"
run $FR/S0+Lh --systems S0 $K $H
run $FR/S0+Lh+R --systems S0 $K $H --search rerank-reject --llm-cache $FR/S0+Lh+R/cache
run $FR/S0+Lh+G --systems S0 $K $H --search global --llm-cache $FR/S0+Lh+G/cache
[ "$PICK" = base ] || run "$FR/S0+Lh+$PICK" --systems S0 $K $H --search "$PICK"
step "5. 표 + 실패 표본(분류 칸은 사람이 채움)"
"$PY" -m eval.label.heavy_e2e_report | tee -a "$LOG" | tail -20
"$PY" -m eval.label.heavy_failures --labels heur+heavy --realsite S0+Lh --fresh $FR/S0+Lh --n 25 \
  --out eval/label/results/failures_heavy_sample.md > /dev/null
step "끝. 문서 반영: docs/labeler-v1.md §8 체크리스트"
