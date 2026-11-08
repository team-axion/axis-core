"""정답이 지도에 어떻게 있나: 과제별 exact / item / collection / merged / absent (docs/builder-templates.md §3). LLM 0.

    python -m eval.bt_classify [--variants A,F] [--out results/builder-templates/classify.json]

reachable-analysis의 gold_rep(eval/reachable_analysis.py)를 그대로 쓰고(지도만 eval/scratch/bt/<변형>/<site>로 바꿈), 하나를 더한다:
  item = 정답이 컬렉션/합친 상태(collection 또는 merged)이지만 그 지도의 items/ 파일에 정답 주소의 항목이 있고(항목 url이 과제 goal url
         정규식에 맞음) start 화면에서 그 항목 목표로 plan()이 나옴 = 이름으로 따로 찾아 안내할 수 있음.
과제: fresh, fresh2, fresh3(88과제 = reachable + needs-confirmation, 본 데이터)와 fresh4(36과제, 깨끗한 세트) 따로.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import reachable_analysis as RA  # noqa: E402

RA.SPLITS = ("fresh", "fresh2", "fresh3", "fresh4")
RA.MAPS = ROOT / "eval" / "scratch" / "bt"
OUT = ROOT / "results" / "builder-templates" / "classify.json"
CLASSES = ("exact", "item", "collection", "merged", "absent")


def item_hit(task: dict, sm, start: str) -> str | None:
    """정답 주소에 맞는 항목이 있고 start에서 그 항목 목표로 경로가 나오면 그 항목 이름."""
    from axis.serve import store
    g = task.get("goal") or {}
    if not g or not sm.items:
        return None
    for it in sm.items.values():
        if it.url and re.search(g["url"], it.url):
            goal = {"state_id": it.state_id, "action_id": None, "item": {"item_id": it.item_id, "text": it.text}}
            if g["type"] == "action":       # 항목 화면의 정답 행동(role + 이름)까지
                tmpl = sm.gv.states[it.state_id].url_template      # 항목 화면이나 그 위 제자리 상태(모달 등)의 정답 버튼
                acts = [a for a in sm.gv.action_list if sm.gv.states[a.src_state].url_template == tmpl and a.locator
                        and a.locator.role == g["role"] and a.locator.name and re.search(g["name"], a.locator.name)]
                if not acts:
                    continue
                goal = {"state_id": None, "action_id": acts[0].action_id, "item": goal["item"]}
            if store.make_plan(sm, start, goal) is not None:
                return it.text
    return None


def classify(variant: str, tasks: list[dict]) -> list[dict]:
    rows = []
    for t in tasks:
        sm = RA.site_map(variant, t["site"])
        st = RA.gold_static(t, variant)
        rep = st["gold_rep"]
        start = RA.start_state(sm, t.get("start", "/"))
        hit = item_hit(t, sm, start) if rep in ("collection", "merged") and start else None
        rows.append({"variant": variant, "task": t["id"], "split": t["split"], "site": t["site"], "expected": t["expected"],
                     "rep": "item" if hit else rep, "rep_graph_only": rep, "item": hit, "ga_result": st["ga_result"],
                     # merged인데 낱말 칸 * 때문이 아님 = 같은 URL 다단계 폼 단계 상태를 정답 그래프가 약하게만 맞춤(graph_weak/invalid_route)
                     "merged_kind": ("word_template" if st["gold_merged"] else "form_steps_weak") if rep == "merged" and not hit else None,
                     "cov_cause": st["cov_cause"]})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variants", default="A,F")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    tasks = [t for t in RA.load_tasks().values() if t["expected"] in ("reachable", "needs-confirmation")]
    rows = []
    for v in a.variants.split(","):
        rows += classify(v, tasks)
    summ = {}
    for v in a.variants.split(","):
        for name, sel in (("seen88", lambda r: r["split"] != "fresh4"), ("fresh4", lambda r: r["split"] == "fresh4")):
            c = Counter(r["rep"] for r in rows if r["variant"] == v and sel(r))
            mk = Counter(r["merged_kind"] for r in rows if r["variant"] == v and sel(r) and r["merged_kind"])
            summ[f"{v}/{name}"] = {k: c.get(k, 0) for k in CLASSES} | {"n": sum(c.values()), "merged_kind": dict(mk)}
            print(v, name, summ[f"{v}/{name}"])
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"summary": summ, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
