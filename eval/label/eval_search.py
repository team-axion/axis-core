"""검색 설정 비교: 어휘 옵션(LLM 0회) vs LLM 질의 바꿔 쓰기 / 상위 5개 다시 고르기. 정확도 이득 대 추가 지연.

    python -m eval.label.eval_search [--probe 15]      # 결과 eval/label/results/search.json + 표 출력

라벨 설정 두 개에서 잰다: heur+manual(지금 데모 지도), heur+llm-v0(수동 라벨 없는 새 사이트 상황, 라벨은 eval_labels와
같은 캐시). 질의 = 바꿔 말하기(para) + 수동 정답 문장(manual, heur+llm-v0에서만) + 부정(neg).
LLM 지연은 캐시에 남은 첫 호출 값(동시 3개로 돌린 값)이다. --probe N은 캐시 없이 한 번에 1개씩 N개 질의를 다시 불러서
순차 지연을 따로 잰다(공유 서버라 다른 에이전트 부하에 따라 흔들림).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import time
from collections import defaultdict

import numpy as np

from axis.label import llm as L
from axis.llmclient import LLM, available
from axis.serve import store
from axis.serve.search import LEX, LLMStats, SearchConfig
from eval.label.common import (HERE, SITES, load_gv, load_queries, manual_gold_queries, metrics, only_sets,
                               paired_diff, rank_of, resolve_gold, with_labels)

CACHE = HERE / "llm_cache"
HEUR, MAN = "ls-heuristic-v0", "ls-manual-ko-v0"
CONFIGS = {
    "base": SearchConfig(),
    "lex:strip": SearchConfig(lex=LEX["strip"]),
    "lex:tri": SearchConfig(lex=LEX["tri"]),
    "lex:strip+tri": SearchConfig(lex=LEX["strip+tri"]),
    "lex:strip+tri+word2": SearchConfig(lex=LEX["strip+tri+word2"]),
    "llm:rewrite-max": SearchConfig(rewrite="max"),
    "llm:rewrite-concat": SearchConfig(rewrite="concat"),
    "llm:rerank": SearchConfig(rerank=True),
    "llm:rerank-reject": SearchConfig(rerank=True, rerank_reject=True),
    "llm:rewrite-max+rerank": SearchConfig(rewrite="max", rerank=True),
}


def label_configs(site: str, gv, llm: LLM) -> dict:
    out = {"heur+manual": only_sets(gv, [HEUR, MAN])}
    labels, meta, st = L.run(gv, "ls-llm-v0", llm, L.VARIANTS["v0"])
    if st["ok"]:
        hl = [l for l in gv.labels if l.label_set == HEUR]
        out["heur+llm-v0"] = with_labels(gv, [gv.label_sets[HEUR], meta], hl + labels)
    return out


def run_one(sm, q, cfg, llm):
    st = LLMStats()
    t = time.perf_counter()
    cands = store.search_goals(sm, q["q"], 5, cfg, st, llm)
    wall = (time.perf_counter() - t) * 1000
    keys = [(c["goal"]["state_id"], c["goal"]["action_id"]) for c in cands]
    return {"id": q["id"], "kind": q["kind"], "style": q["style"], "q": q["q"],
            "rank": rank_of(keys, q["gold_keys"]) if q["kind"] != "neg" else None, "n_cands": len(cands),
            "llm_calls": st.calls, "llm_ms": round(st.ms, 1), "errors": st.errors,
            "lex_ms": round(wall - st.ms, 2) if not st.calls else None,   # LLM 없을 때만 어휘 검색 시간
            "top1": cands[0]["text"] if cands else None}


def pct(v, p):
    return round(float(np.percentile(v, p)), 1) if len(v) else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", type=int, default=15, help="캐시 없이 순차로 지연 재는 질의 수(0 = 안 함)")
    ap.add_argument("--min-scores", default="1,1.5,2,3,4", help="부정 질의 임계값 sweep(어휘 설정만)")
    a = ap.parse_args(argv)
    up = available()
    print("LLM server:", "up" if up else "DOWN (캐시만 사용, 없는 호출은 실패로 기록되고 어휘 결과로 물러남)")
    llm = LLM(cache_dir=CACHE, timeout=60)
    rows = defaultdict(list)          # (label_cfg, search_cfg) -> rows
    sms = {}
    for site in SITES:
        gv = load_gv(site)
        qs = [dict(q, gold_keys=resolve_gold(gv, q["gold"]) if q["kind"] == "para" else set())
              for q in load_queries() if q["site"] == site]
        man_q = manual_gold_queries(site)
        for lname, g in label_configs(site, gv, llm).items():
            for cname, cfg in CONFIGS.items():
                sm = store.site_from_gv(site, g, lex=cfg.lex)
                sms[(site, lname, cfg.lex.name)] = sm
                todo = qs + ([] if lname == "heur+manual" else man_q)
                with cf.ThreadPoolExecutor(3 if cfg.uses_llm else 1) as ex:
                    rs = list(ex.map(lambda q: run_one(sm, q, cfg, llm if cfg.uses_llm else None), todo))
                rows[(lname, cname)] += [dict(r, site=site) for r in rs]
    res = {"llm_server_up": up, "table": {}, "paired": {}, "sweep": {}}
    print(f"\n{'라벨':12} {'검색':24} {'para top1 [95% CI]':24} {'MRR':6} {'manual top1':12} {'neg 오탐':8} "
          f"{'LLM/q':6} {'LLM ms p50/p95':16} {'어휘 ms p50':10} 오류")
    for (lname, cname), rs in rows.items():
        para = [r["rank"] for r in rs if r["kind"] == "para"]
        man = [r["rank"] for r in rs if r["kind"] == "manual"]
        neg = [r["n_cands"] > 0 for r in rs if r["kind"] == "neg"]
        mp, mm = metrics(para), metrics(man) if man else None
        mn = metrics([], neg)
        llm_ms = [r["llm_ms"] for r in rs if r["llm_calls"]]
        lex_ms = [r["lex_ms"] for r in rs if r["lex_ms"] is not None]
        calls = sum(r["llm_calls"] for r in rs) / len(rs)
        errs = sum(len(r["errors"]) for r in rs)
        t = {"para": mp, "manual": mm, "neg": mn, "llm_calls_per_query": round(calls, 2),
             "llm_ms_p50": pct(llm_ms, 50), "llm_ms_p95": pct(llm_ms, 95), "lex_ms_p50": pct(lex_ms, 50),
             "lex_ms_p95": pct(lex_ms, 95), "llm_errors": errs,
             "para_by_style": {s: round(float(np.mean([r["rank"] == 1 for r in rs if r["kind"] == "para" and r["style"] == s])), 3)
                               for s in sorted({r["style"] for r in rs if r["kind"] == "para"})}}
        res["table"][f"{lname} | {cname}"] = t
        man_s = f"{mm['top1']:.3f}" if mm else "-"
        print(f"{lname:12} {cname:24} {mp['top1']:.3f} [{mp['top1_ci'][0]:.2f},{mp['top1_ci'][1]:.2f}]      {mp['mrr']:.3f}  "
              f"{man_s:12} {mn['neg_false_hit']:.2f}     "
              f"{calls:<6.2f} {str(t['llm_ms_p50'])+'/'+str(t['llm_ms_p95']):16} {str(t['lex_ms_p50']):10} {errs}")
        if cname != "base":
            for kind in ("para", "manual"):
                ra = [r["rank"] for r in sorted(rs, key=lambda r: r["id"]) if r["kind"] == kind]
                rb = [r["rank"] for r in sorted(rows[(lname, "base")], key=lambda r: r["id"]) if r["kind"] == kind]
                if ra and len(ra) == len(rb):
                    res["paired"][f"{lname} | {cname} - base ({kind})"] = {m: paired_diff(ra, rb, m) for m in ("top1", "mrr")}
    print()
    for k, v in res["paired"].items():
        print(f"{k:58} top1 {v['top1']['diff']:+.3f} {v['top1']['ci']}  mrr {v['mrr']['diff']:+.3f} {v['mrr']['ci']}")
    # 임계값 sweep (어휘 설정만, 같은 데이터로 고르면 낙관적이라 참고용)
    for lname in ("heur+manual", "heur+llm-v0"):
        for cname in ("base", "lex:strip", "lex:strip+tri"):
            if (lname, cname) not in rows:
                continue
            cfg = CONFIGS[cname]
            out = []
            for ms in [float(x) for x in a.min_scores.split(",")]:
                old, store.MIN_SCORE = store.MIN_SCORE, ms
                try:
                    rr = []
                    for site in SITES:
                        gv = load_gv(site)
                        sm = sms[(site, lname, cfg.lex.name)]
                        for q in load_queries():
                            if q["site"] != site:
                                continue
                            gk = resolve_gold(gv, q["gold"]) if q["kind"] == "para" else set()
                            rr.append(run_one(sm, dict(q, gold_keys=gk), cfg, None))
                finally:
                    store.MIN_SCORE = old
                p = [r["rank"] for r in rr if r["kind"] == "para"]
                n = [r["n_cands"] > 0 for r in rr if r["kind"] == "neg"]
                out.append({"min_score": ms, "para_top1": metrics(p)["top1"], "neg_false_hit": metrics([], n)["neg_false_hit"]})
            res["sweep"][f"{lname} | {cname}"] = out
            print(f"sweep {lname:12} {cname:16}", " ".join(f"{o['min_score']}:{o['para_top1']:.3f}/{o['neg_false_hit']:.2f}" for o in out))
    # 순차 지연 probe (캐시 없음)
    if a.probe and up:
        site = "mini-admin"
        gv = load_gv(site)
        sm = sms[(site, "heur+manual", "base")]
        qs = [q for q in load_queries("para") if q["site"] == site][: a.probe]
        lat = {"rewrite": [], "rerank": [], "base_total": []}
        nocache = LLM(timeout=60)
        for q in qs:
            for name, cfg in (("rewrite", SearchConfig(rewrite="max")), ("rerank", SearchConfig(rerank=True))):
                st = LLMStats()
                t = time.perf_counter()
                store.search_goals(sm, q["q"], 5, cfg, st, nocache)
                if st.calls and not st.errors:
                    lat[name].append((time.perf_counter() - t) * 1000)
            t = time.perf_counter()
            store.search_goals(sm, q["q"], 5)
            lat["base_total"].append((time.perf_counter() - t) * 1000)
        res["probe"] = {k: {"n": len(v), "p50": pct(v, 50), "p95": pct(v, 95)} for k, v in lat.items()}
        print("probe (순차, 캐시 없음, search_goals 전체 벽시계 ms):", res["probe"])
    res["rows"] = {f"{k[0]} | {k[1]}": v for k, v in rows.items()}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "search.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=list),
                                                  encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
