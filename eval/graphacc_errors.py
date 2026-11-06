"""평가 지도(eval/env.py MAP_DIRS)의 틀린 상태/간선/경로 목록(사람이 읽고 원인을 분류하는 원자료).

    python -m eval.graphacc_errors mini-admin shop-site saesol-gov riverside-lib mini-admin-ko > results/graph-accuracy/errors-eval.txt
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from axis.build._paths import models as M  # noqa: E402
from eval import graph_accuracy as GA  # noqa: E402
from eval.env import MAP_DIRS  # noqa: E402
for s in sys.argv[1:]:  # noqa: C901
    g=json.load(open(f"eval/graphgold/{s}.json")); gv=M.load_version(M.resolve_active(MAP_DIRS[s]))
    r=GA.evaluate_gv(gv,g,GA.load_tasks_for(s),boot=0); m=r["_match"]
    st={x['id']:x for x in g['states']}
    print("=====",s, gv.manifest.version_id, "map states", len(gv.state_list))
    print("MERGED:", {sid:(gv.states[sid].url_template, gv.states[sid].ui.key()[:50], v) for sid,v in r['states']['merged'].items()})
    print("SPLIT:", {k:[(gv.states[x].url_template,gv.states[x].ui.key()[:40],gv.states[x].variant) for x in v] for k,v in r['states']['split'].items()})
    print("MISSING core:", [x for x in r['states']['missing_gold'] if st[x]['tier']=='core'])
    print("UNMATCHED map:", r['states']['unmatched_map'])
    print("COMBO map:", sum(1 for v in m.cat.values() if v=='combo'))
    bad=Counter()
    for a in gv.action_list:
        t=m.act.get(a.action_id)
        if not t: continue
        o=GA.outcome(m,a,t)
        if o in ("wrong_dst","merged_dst"):
            bad[(o, t['src'], a.locator.role, str(a.locator.name)[:40], t['dst'], m.canon(a.dst_state)[:70])]+=1
    print("EDGE outcomes", r['edges']['outcomes'])
    for k,v in sorted(bad.items(), key=lambda kv:-kv[1]): print("EDGE",v,k)
    nog=Counter((m.canon(a.src_state)[:30], a.locator.role, str(a.locator.name)[:40]) for a in gv.action_list if m.act_note.get(a.action_id)=="no_gold_element")
    print("NO_GOLD_ELEMENT", nog.most_common(12))
    for row in r['paths']['rows']:
        if row['result'] not in ('valid',): print("PATH",row['id'],row['result'],row.get('why'),row.get('gold_goal'),row.get('plan'))
