"""실사이트 S0+G 목표 고르기만 오프라인으로(사전 등록 E2, 실사이트 HAR가 없어 에피소드 재생 불가).

    python -m eval.realsite_global --out results/wave3a/realsite-S0+G [--sites govuk,datago,konkuk,sauce]

과제·변형마다 요청문으로 지도(maps/<site> ACTIVE, 라벨 전부 = 실사이트 S0+L과 같은 지도)에서 S0+G 검색(LLM 1회)을 하고,
1위 후보가 과제 정답 목표(map_goal)인지, 도달 불가 과제면 후보를 비웠는지(= 못 찾음) 본다. 같은 표에 기존 실사이트
S0+L+R 실행(results/realsite/main)의 검색 결과(retrieval_rank, 후보 수)를 나란히 둔다. 에피소드 성공이 아니라 검색 지표다.
LLM 응답은 --out/cache에 저장(같은 명령 = LLM 0회).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

SITES = ["govuk", "datago", "konkuk", "sauce"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--sites", default=",".join(SITES))
    a = ap.parse_args(argv)
    from axis.serve.search import LLMStats, SearchConfig
    from axis.serve.store import goal_key, load_site, search_goals
    from eval.realsite import TASK_DIR
    out = Path(a.out)
    cfg = SearchConfig(global_pick=True, cache_dir=str((out / "cache").resolve()), llm_timeout=60)
    rows = []
    for site in a.sites.split(","):
        sm = load_site(ROOT / "maps" / site)
        ref = {(r["task"], r["variant"]): r for r in json.loads(
            (ROOT / "results/realsite/main" / site / "S0+L+R/results.json").read_text(encoding="utf-8"))["rows"]
            if r["mode"] == "stop"}
        for t in T.load_tasks([TASK_DIR / f"{site}.jsonl"]):
            gold = [tuple(k) for k in T.map_goal_keys(t, sm)] if t.get("map_goal") else []
            for v, q in [("canonical", t["request"]), *t.get("variants", {}).items()]:
                st = LLMStats()
                cands = search_goals(sm, q, 5, cfg, st)
                top = goal_key(cands[0]["goal"]) if cands else None
                r0 = ref.get((t["id"], v), {})
                rows.append({"site": site, "task": t["id"], "variant": v, "expected": t["expected"], "has_gold": bool(gold),
                             "g_top1": top in gold if top else False, "g_empty": not cands, "g_llm_calls": st.calls,
                             "g_llm_errors": len(st.errors), "g_tokens_in": st.tokens_in,
                             "lr_top1": r0.get("retrieval_rank") == 1, "lr_empty": (r0.get("said_not_found") and r0.get("highlights") == 0) if r0 else None,   # 후보는 정답 있는 과제만 기록돼서
                             "lr_success": r0.get("success"), "lr_seen": bool(r0)})
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} requests, LLM calls {sum(r['g_llm_calls'] for r in rows)}, errors {sum(r['g_llm_errors'] for r in rows)} -> {out}/rows.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
