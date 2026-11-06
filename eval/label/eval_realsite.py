"""실사이트 4곳에서 무거운 라벨의 목표 검색만 오프라인으로 잰다(HAR 재생 캐시가 없어 에피소드 재실행 불가, docs/realsite.md §13,
wave 3a §18.2와 같은 사정).

    python -m eval.label.eval_realsite [--sites govuk,datago,konkuk,sauce] [--no-llm]
    # 결과 eval/label/results/realsite_heavy.json(+ _rows.jsonl). 무거운 라벨/LLM 응답 캐시: eval/label/llm_cache_heavy

요청 = 실사이트 과제의 204 에피소드 요청(eval.realsite.episodes, 같은 변형). 지도 = maps/<site> ACTIVE(빌드 그대로),
라벨 설정: S0 = 휴리스틱만, S0+L = 휴리스틱 + ls-llm-v0(지도에 있는 것), S0+Lh = 휴리스틱 + ls-heavy-v1(이 스크립트가 사본에 만듦).
+R = rerank-reject(rerank-v0, 실사이트 S0+L+R과 같은 설정). 기존 S0/S0+L 실행(results/realsite/main)의 서버 후보 목록과
이 스크립트의 S0/S0+L 후보가 같은지도 센다(같으면 검색 단계는 재생 없이 재현된다는 근거).
지표: 정답 있는 요청의 top1/top3/MRR, 후보 0개(= 실패 표 '검색: 후보 0개'), 1위 오답(= '검색 오탐'의 상한),
도달 불가 요청에서 후보를 냄(= '없는 기능인데 안내'의 상한).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from axis.build._paths import ROOT, models as M
from axis.label import heavy as H
from axis.llmclient import LLM, available
from axis.serve import store
from axis.serve.search import SearchConfig
from eval import tasks as T
from eval.label.common import HERE, metrics, with_labels
from eval.realsite import TASK_DIR, episodes
from eval.stats import wilson

CACHE = HERE / "llm_cache_heavy"
OUT = HERE / "results"
SITES = ["govuk", "datago", "konkuk", "sauce"]
VARIANTS = ["canonical", "colloquial", "ambiguous", "en"]
HEUR, LLM0, HEAVY = "ls-heuristic-v0", "ls-llm-v0", "ls-heavy-v1"


def parse_search(name: str) -> SearchConfig:
    if name.startswith("mf-"):
        return SearchConfig(fields=name)
    if name == "neg":
        return SearchConfig(neg_reject=True)
    mode, rest = name.split("-", 1)
    model, th = rest.split("@")
    return SearchConfig(dense=model, dense_min=float(th), hybrid=mode == "hybrid")


def configs(gv: M.GraphVersion, heavy: tuple | None) -> dict:
    sets = lambda names: with_labels(gv, [gv.label_sets[n] for n in names], [l for l in gv.labels if l.label_set in names])  # noqa: E731
    out = {"S0": sets([HEUR]), "S0+L": sets([HEUR, LLM0])}
    if heavy:
        meta, labels = heavy
        hm = gv.label_sets[HEUR]
        out["S0+Lh"] = with_labels(gv, [hm, meta], [l for l in gv.labels if l.label_set == HEUR] + labels)
        out["S0+L+Lh"] = with_labels(gv, [hm, gv.label_sets[LLM0], meta],
                                     [l for l in gv.labels if l.label_set in (HEUR, LLM0)] + labels)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites", default=",".join(SITES))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--extra-search", default="mf-sum,hybrid-e5-large@0.86",
                    help="LLM 0회 검색 설정(쉼표): mf-sum|mf-req|mf-max|neg|hybrid-<모델>@<문턱>|dense-<모델>@<문턱>. 문턱은 dev에서 고른 값")
    a = ap.parse_args(argv)
    up = available()
    llm = LLM(cache_dir=CACHE, **({"timeout": 180} if up else {"timeout": 3, "retries": 0}))
    rr = SearchConfig(rerank=True, rerank_reject=True, cache_dir=str(CACHE / "search-realsite"), llm_timeout=60)
    rows, stats = [], {}
    for site in a.sites.split(","):
        gv = M.load_version(M.resolve_active(ROOT / "maps" / site))
        t0 = time.perf_counter()
        if not up and not CACHE.exists():      # 서버 꺼짐 + 캐시 없음: 무거운 라벨 없이 S0/S0+L만
            labels, meta, st = [], None, {"ok": 0, "skipped": "LLM 꺼짐, 캐시 없음", "round0_labels": []}
        else:
            labels, meta, st = H.run(gv, HEAVY, llm)
        st.pop("round0_labels")
        st["wall_s_measured"] = round(time.perf_counter() - t0, 1)
        stats[site] = st
        print(site, json.dumps({k: v for k, v in st.items() if k != "weak_states"}, ensure_ascii=False)[:300], flush=True)
        if st["ok"]:
            p = OUT / "heavy_labels" / f"realsite-{site}.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("".join(json.dumps(lb.model_dump(mode="json", exclude_none=True), ensure_ascii=False) + "\n"
                                 for lb in labels), encoding="utf-8")
        cfgs = configs(gv, (meta, labels) if st["ok"] else None)
        sms = {n: store.site_from_gv(site, g) for n, g in cfgs.items()}
        ref = {}
        for tag in ("S0", "S0+L", "S0+L+R"):
            rp = ROOT / "results/realsite/main" / site / tag / "results.json"
            if rp.exists():
                ref[tag] = {(r["task"], r["variant"]): r for r in json.loads(rp.read_text(encoding="utf-8"))["rows"]
                            if r["mode"] == "stop"}
        tasks = T.load_tasks([TASK_DIR / f"{site}.jsonl"])
        searches = {n: (n, SearchConfig()) for n in sms}
        for ex in [x for x in a.extra_search.split(",") if x]:
            for lab in ("S0+L", "S0+Lh"):
                if lab in sms:
                    searches[f"{lab}/{ex}"] = (lab, parse_search(ex))
        if not a.no_llm and (up or (CACHE / "search-realsite").exists()):
            for n in ("S0+L", "S0+Lh"):
                if n in sms:
                    searches[f"{n}+R"] = (n, rr)
        for t, v, q in episodes(tasks, VARIANTS):
            gold = [tuple(k) for k in T.map_goal_keys(t, sms["S0"])] if t.get("map_goal") else []
            for sys_name, (lab, cfg) in searches.items():
                st2 = store.LLMStats()
                cands = store.search_goals(sms[lab], q, 5, cfg, st2)
                keys = [(c["goal"]["state_id"], c["goal"]["action_id"]) for c in cands]
                r = next((i + 1 for i, kk in enumerate(keys) if kk in gold), None)
                row = {"site": site, "task": t["id"], "variant": v, "expected": t["expected"], "system": sys_name,
                       "has_gold": bool(gold), "rank": r, "n_cands": len(cands), "q": q,
                       "top1": cands[0]["text"] if cands else None, "top1_state": cands[0]["state_title"] if cands else None,
                       "llm_calls": st2.calls, "llm_errors": len(st2.errors), "tokens_in": st2.tokens_in}
                old = ref.get(sys_name, {}).get((t["id"], v))
                if old is not None and old.get("candidates") is not None:
                    row["same_as_run"] = [list(k) for k in keys] == [list(k) for k in old["candidates"]]
                if old is not None and "retrieval_rank" in old and sys_name == "S0+L+R":
                    row["run_rank"] = old["retrieval_rank"]
                rows.append(row)
    summ = {}
    for sysn in sorted({r["system"] for r in rows}):
        rs = [r for r in rows if r["system"] == sysn]
        g = [r for r in rs if r["has_gold"]]
        un = [r for r in rs if r["expected"] == "unreachable"]
        m = metrics([r["rank"] for r in g], [r["n_cands"] > 0 for r in un])
        k1 = sum(r["rank"] == 1 for r in g)
        p, lo, hi = wilson(k1, len(g))
        m.update({"top1_wilson": [round(lo, 3), round(hi, 3)], "zero_cand": sum(r["n_cands"] == 0 for r in g),
                  "wrong_top1": sum(r["n_cands"] > 0 and r["rank"] != 1 for r in g),
                  "unreach_fp": sum(r["n_cands"] > 0 for r in un), "n_unreach": len(un),
                  "llm_calls": sum(r["llm_calls"] for r in rs), "tokens_in": sum(r["tokens_in"] for r in rs),
                  "same_as_run": [sum(bool(r.get("same_as_run")) for r in rs), sum("same_as_run" in r for r in rs)],
                  "by_site": {s: round(sum(r["rank"] == 1 for r in g if r["site"] == s) /
                                       max(sum(r["site"] == s for r in g), 1), 3) for s in SITES}})
        summ[sysn] = m
    OUT.mkdir(exist_ok=True)
    (OUT / "realsite_heavy.json").write_text(json.dumps({"summary": summ, "heavy_stats": stats}, ensure_ascii=False, indent=1,
                                                       default=str), encoding="utf-8")
    (OUT / "realsite_heavy_rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                                   encoding="utf-8")
    print("| 시스템 | top1 [Wilson] | top3 | MRR | 후보 0 | 1위 오답 | 도달 불가에 후보 | LLM 호출 | 기존 실행과 같은 후보 |")
    for n, m in summ.items():
        print(f"| {n} | {m['top1']:.3f} [{m['top1_wilson'][0]}, {m['top1_wilson'][1]}] | {m['top3']:.3f} | {m['mrr']:.3f} | "
              f"{m['zero_cand']}/{m['n']} | {m['wrong_top1']} | {m['unreach_fp']}/{m['n_unreach']} | {m['llm_calls']} | "
              f"{m['same_as_run'][0]}/{m['same_as_run'][1]} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
