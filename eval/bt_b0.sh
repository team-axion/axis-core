#!/bin/bash
# builder-templates B0(graph-fs, LLM 1회/요청) 재개 — 학교 LLM 서버가 200일 때만. 사용: bash eval/bt_b0.sh
#   1) 새 지도(F-guard = 최종 설정, F = 가드 포함)에 ls-llm-v0 라벨(axis.label.llm, 같은 라벨러, 디스크 캐시, 사이트당 상태 수만큼 호출)
#   2) B0 실행: A-llm(전, fresh/fresh2/fresh3은 graph-stage3 캐시 사본에서 시작), F-guard, F × fresh4 fresh3 fresh2 fresh
#   3) 표 다시 만들기(eval.bt_report)
# 동시 요청: eval.run 작업자 3(공유 서버 규칙: 최대 3 동시). 실행 사이에 서버가 내려가면 그 실행은 FAIL로 멈춘다(결과 파일 안 씀).
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
code=$(curl -s -m 5 -o /dev/null -w "%{http_code}" localhost:18001/v1/models || true)
[ "$code" = 200 ] || { echo "LLM 서버 $code — 나중에 다시"; exit 1; }
PYTHONPATH=. $PY -m eval.bt_runs label --variants F-guard,F --llm
bash eval/bt_guide.sh B0 A-llm fresh4 fresh3 fresh2 fresh
bash eval/bt_guide.sh B0 F-guard fresh4 fresh3 fresh2 fresh
bash eval/bt_guide.sh B0 F fresh4 fresh3 fresh2 fresh
PYTHONPATH=. $PY -m eval.bt_report > /dev/null && echo "report: results/builder-templates/report.md"
