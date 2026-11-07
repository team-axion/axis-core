"""graph-stage3 진단(결과 해석용, 고르기에 안 씀): 손잡이가 LLM이 보는 목록을 실제로 얼마나 바꾸나. LLM 0.

    python -m eval.graph_stage3_diag [--splits fresh2 fresh3] [--out results/graph-stage3/diag.json]

요청(과제 × 변형)마다 B0(graph-fs) 목록과 손잡이 목록을 비교: 목록이 같은 비율, 상위 화면 집합이 같은 비율, 목록 길이,
상한 60에 걸린 비율, B0 목록에 없던 목표가 들어온 수. here는 과제 start 주소와 sample_urls/url_template이 맞는 지도 상태를 출발로 쓴다
(못 맞추면 entry). anchor는 앵커 점수가 생긴 화면 수와 그중 상위 화면에 새로 든 수도 센다.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from axis.serve import store
from axis.serve.search import SearchConfig
from eval.run import SEARCH

KEYS = ["s3", "s8", "h0", "h2", "here", "anchor"]
SITES = (("saesol", "saesol-gov"), ("riverside", "riverside-lib"))


def start_state(sm, path: str):
    if path in ("/", ""):
        return sm.entry
    for sid, s in sm.gv.states.items():
        if path in (s.sample_urls or []):
            return sid
    for sid, s in sm.gv.states.items():
        pat = "^" + re.escape(s.url_template).replace(r"\*", "[^/]+") + "$"
        if re.match(pat, path):
            return sid
    return None


def lst(sm, q, cfg: SearchConfig, here=None):
    best = store._lexical(sm, q)
    rank = store._with_anchor(sm, q, best) if cfg.graph_anchor else best
    gl = store.graph_list(sm, rank, cfg.graph_states, cfg.graph_cap, cfg.graph_hops, here if cfg.graph_here else None)
    return [store.goal_key(c["goal"]) for c in gl]


def top_states(sm, keys):
    return {k[0] or sm.gv.actions[k[1]].src_state for k in keys}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", nargs="+", default=["fresh2", "fresh3"])
    ap.add_argument("--out", default="results/graph-stage3/diag.json")
    a = ap.parse_args(argv)
    sms = {sid: store.load_site(Path(f"eval/scratch/maps/coverage/llm/{sid}")) for _, sid in SITES}
    reqs = []
    for sp in a.splits:
        for f, sid in SITES:
            for line in Path(f"eval/tasks/{sp}_{f}.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    reqs += [(sid, t["id"], t.get("start", "/"), v) for v in [t["request"], *t["variants"].values()]]   # canonical = request
    base = SearchConfig(**SEARCH["graph-fs"])
    out: dict = {"n_requests": len(reqs)}
    b_lists = {}
    for sid, tid, start, q in reqs:
        b_lists[(tid, q)] = lst(sms[sid], q, base)
    out["B0"] = {"len_mean": sum(map(len, b_lists.values())) / len(reqs),
                 "at_cap": sum(len(v) >= base.graph_cap for v in b_lists.values()) / len(reqs),
                 "fallback_full": sum(not store._lexical(sms[sid], q) for sid, _, _, q in reqs)}
    unmatched_start = set()
    for k in KEYS:
        cfg = SearchConfig(**SEARCH[f"graph-fs-{k}"])
        same = same_top = new_goals = 0
        lens = []
        mid = mid_same = 0
        for sid, tid, start, q in reqs:
            sm = sms[sid]
            here = None
            if k == "here":
                here = start_state(sm, start)
                if here is None:
                    unmatched_start.add((tid, start))
            kl = lst(sm, q, cfg, here)
            bl = b_lists[(tid, q)]
            lens.append(len(kl))
            same += kl == bl
            same_top += top_states(sm, kl) == top_states(sm, bl)
            new_goals += len(set(kl) - set(bl))
            if start not in ("/", ""):
                mid += 1
                mid_same += kl == bl
        out[k] = {"same_list": same / len(reqs), "same_states": same_top / len(reqs), "len_mean": sum(lens) / len(lens),
                  "new_goals_per_req": new_goals / len(reqs), "mid_requests": mid, "mid_same_list": mid_same / max(1, mid)}
    out["here_unmatched_start"] = sorted(unmatched_start)
    # anchor: 앵커 점수가 생긴 화면, 그중 B0 상위 화면 밖에서 새로 든 화면
    got = entered = 0
    for sid, tid, start, q in reqs:
        sm = sms[sid]
        sc = store.anchor_scores(sm, q)
        got += bool(sc)
        best = store._lexical(sm, q)
        b = top_states(sm, lst(sm, q, SearchConfig(**{**SEARCH["graph-fs"], "graph_hops": 0})))
        a_ = top_states(sm, lst(sm, q, SearchConfig(**{**SEARCH["graph-fs"], "graph_hops": 0, "graph_anchor": True})))
        entered += bool(a_ - b)
        _ = best
    out["anchor_detail"] = {"requests_with_anchor_score": got, "requests_top_states_changed": entered}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1, default=list))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
