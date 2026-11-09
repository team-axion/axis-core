#!/bin/bash
# fresh5 한 번 판정(사전 등록 docs/decisions-log.md 2026-11-09 eval/fresh5-judge). 사용: bash eval/fresh5_judge.sh
set -e
PY=${PY:-/Users/neuron.bot/gradproject/AXIS/.venv/bin/python}
BT=${BT:-$HOME/.paseo/worktrees/0galzdph/builder-templates/eval/scratch/bt/F-guard}
OUT=results/fresh5-judge
MAPDIR=eval/scratch/fresh5/F-guard
export PYTHONPATH=. AXIS_EVAL_USER=v3
mkdir -p $OUT $MAPDIR
echo "== 1) ongil-bike 지도 빌드 (F-guard 설정)"
if [ ! -f $MAPDIR/ongil-bike/ACTIVE ]; then
$PY - <<'PYEOF'
import subprocess, sys, json
from pathlib import Path
from tests.fixtures import ongil_bike
srv, origin = ongil_bike.serve()
try:
    cmd=[sys.executable,"-m","axis.build","--url",origin+"/","--site","ongil-bike","--out","eval/scratch/fresh5/F-guard","--activate","--quiet",
         "--depth","3","--loads","3","--stability-threshold","0.8","--delay-ms","0","--explore-search","--safe-forms","--form-steps","4",
         "--max-page-loads","1000","--harvest-items","30","--title-pattern"]
    p=subprocess.run(cmd,capture_output=True,text=True)
    hits=ongil_bike.dangerous_hits(srv)
    print(json.dumps({"rc":p.returncode,"dangerous_hits":len(hits),"tail":(p.stdout.strip().splitlines() or [p.stderr[-300:]])[:3]},ensure_ascii=False))
    sys.exit(0 if p.returncode==0 and not hits else 1)
finally:
    srv.shutdown()
PYEOF
fi
VD=$($PY - <<'PYEOF'
from axis.build._paths import models as M
from pathlib import Path
print(M.resolve_active(Path("eval/scratch/fresh5/F-guard/ongil-bike")))
PYEOF
)
echo "ongil version dir: $VD"
echo "== 2) 라벨 (heuristic + ls-llm-v0)"
[ -d "$VD/labels" ] && ls $VD/labels | grep -q "ls-heuristic-v0" || $PY -m axis.label.heuristic "$VD"
ls $VD/labels 2>/dev/null | grep -q "ls-llm-v0" || $PY -m axis.label.llm "$VD" --label-set ls-llm-v0
T="eval/tasks/fresh5_riverside.jsonl eval/tasks/fresh5_saesol.jsonl eval/tasks/fresh5_ongil.jsonl"
MAPS="--map saesol-gov=$BT/saesol-gov --map riverside-lib=$BT/riverside-lib --map ongil-bike=$MAPDIR/ongil-bike"
run() { name=$1; shift
  [ -f $OUT/$name/results.json ] && { echo "skip $name"; return; }
  mkdir -p $OUT/$name
  $PY -m eval.run --tag "fresh5-$name" --out $OUT/$name --final-click --split fresh5 --tasks $T $MAPS --llm-cache $OUT/$name/cache "$@" > $OUT/$name.log 2>&1 || { echo "FAIL $name"; tail -5 $OUT/$name.log; exit 1; }
  echo "$name $(grep -h '^done' $OUT/$name.log)"
}
echo "== 3) 판정 실행 (시스템마다 한 번)"
run S0 --systems S0 --search base
run B0 --systems S0 --search graph-fs
run LMWF --systems S0 --search graph-fs-LMWF
sleep 60
run S1 --systems S1 --s1-prompt s1-v3n
sleep 60
run S1+M --systems S1+M --s1-prompt s1-v3n
echo DONE
