"""무거운 라벨(labeler-v1) 품질 + 검색 설정 평가. docs/labeler.md와 같은 방법(같은 지도 버전, 같은 search_goals, 같은 지표).

    python -m eval.label.eval_heavy [--sets dev,heldout] [--no-llm] [--dense minilm,e5-large]
    # 결과 eval/label/results/heavy.json + heavy_rows.jsonl, 표 출력. 캐시(eval/label/llm_cache_heavy)가 있으면 LLM 0회

질의: dev = eval/label/queries.jsonl(바꿔 말하기 89 + 부정 20, 라벨러 v0 때 고정), heldout = queries_heldout.jsonl
(60 + 부정 12, 무거운 라벨을 만들기 전에 고정, 커밋 a64fb6f1). 프롬프트/가중치/임계값은 dev만 보고 골랐다.
라벨 설정(A 표, 검색 base): none, heuristic, llm-v0, heavy(최종), 절제(입력 noinputs / 관점 -summary -request -action -en /
검증 noverify), manual(상한), heur+llm-v0, heur+heavy, heur+manual, heur+manual+heavy.
검색 설정(B 표): heur+heavy, heur+llm-v0 위에서 base, 다필드(mf-*), 임베딩(dense, hybrid), neg_reject, LLM rerank-reject(v0/v1), global.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import time
from pathlib import Path

from axis.build._paths import models as M
from axis.label import heavy as H
from axis.label import llm as L
from axis.llmclient import LLM, available
from axis.serve import store
from axis.serve.search import SearchConfig
from eval.label.common import HERE, SITES, load_gv, metrics, only_sets, paired_diff, rank_of, resolve_gold, with_labels

CACHE = HERE / "llm_cache_heavy"
V0_CACHE = HERE / "llm_cache"
OUT = HERE / "results"
HEUR, MAN, HEAVY = "ls-heuristic-v0", "ls-manual-ko-v0", "ls-heavy-v1"
QFILES = {"dev": "queries.jsonl", "heldout": "queries_heldout.jsonl"}


def load_qs(which: str, site: str, gv: M.GraphVersion) -> list[dict]:
    rows = [json.loads(l) for l in (HERE / QFILES[which]).read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    for r in rows:
        if r["site"] != site or r["kind"] not in ("para", "neg"):
            continue
        r = dict(r)
        r["gold_keys"] = resolve_gold(gv, r["gold"]) if r["kind"] == "para" else set()
        out.append(r)
    return out


def heavy_sets(site: str, gv: M.GraphVersion, llm: LLM) -> dict:
    """variant -> (meta, 최종 라벨, 검증 전 라벨, 통계). 라벨은 results/heavy_labels/에도 남김(사람이 읽기용)."""
    out = {}
    for vn in ("full", "noinputs"):
        t0 = time.perf_counter()
        labels, meta, st = H.run(gv, HEAVY, llm, H.VARIANTS[vn])
        st["wall_s_measured"] = round(time.perf_counter() - t0, 1)
        if st["ok"] == 0:
            print(f"  {site} heavy-{vn}: 상태 0개 성공(LLM 꺼짐 + 캐시 없음?) -> 건너뜀")
            continue
        r0 = st.pop("round0_labels")
        p = OUT / "heavy_labels" / f"{site}__{vn}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(lb.model_dump(mode="json", exclude_none=True), ensure_ascii=False) + "\n"
                             for lb in labels), encoding="utf-8")
        out[vn] = (meta, labels, r0, st)
        print(f"  {site} heavy-{vn}: {json.dumps({k: v for k, v in st.items() if k not in ('weak_states',)}, ensure_ascii=False)[:400]}")
    return out


def label_configs(gv: M.GraphVersion, heavy: dict, v0: tuple | None) -> dict:
    """이름 -> (지도 사본, 수동 세트 포함 여부). 수동 세트가 들어간 설정은 '상한'(질의를 쓴 사람이 같은 지도를 봄)."""
    hm, hl = gv.label_sets[HEUR], [l for l in gv.labels if l.label_set == HEUR]
    mm, ml = gv.label_sets[MAN], [l for l in gv.labels if l.label_set == MAN]
    cfg = {"none": only_sets(gv, []), "heuristic": only_sets(gv, [HEUR]), "manual": only_sets(gv, [MAN]),
           "heur+manual": only_sets(gv, [HEUR, MAN])}
    if v0:
        cfg["llm-v0"] = with_labels(gv, [v0[0]], v0[1])
        cfg["heur+llm-v0"] = with_labels(gv, [hm, v0[0]], hl + v0[1])
    if "full" in heavy:
        meta, labels, r0, _ = heavy["full"]
        cfg["heavy"] = with_labels(gv, [meta], labels)
        cfg["heavy-noverify"] = with_labels(gv, [meta], r0)
        for view in ("summary", "request", "action", "en"):
            cfg[f"heavy-no{view}"] = with_labels(gv, [meta], [l for l in labels if l.view != view])
        cfg["heavy-requestonly"] = with_labels(gv, [meta], [l for l in labels if l.view in ("request", None)])
        cfg["heur+heavy"] = with_labels(gv, [hm, meta], hl + labels)
        cfg["heur+manual+heavy"] = with_labels(gv, [hm, mm, meta], hl + ml + labels)
    if "noinputs" in heavy:
        meta, labels, _, _ = heavy["noinputs"]
        cfg["heavy-noinputs"] = with_labels(gv, [meta], labels)
    return cfg


SEARCHES = {
    "base": SearchConfig(),
    "mf-sum": SearchConfig(fields="mf-sum"),
    "mf-req": SearchConfig(fields="mf-req"),
    "mf-max": SearchConfig(fields="mf-max"),
    "neg": SearchConfig(neg_reject=True),
}
DENSE_MINS = {"minilm": (0.5, 0.6, 0.7), "e5-large": (0.8, 0.83, 0.86)}
LLM_SEARCHES = {
    "rerank-reject": dict(rerank=True, rerank_reject=True),
    "rerank-reject-v1": dict(rerank=True, rerank_reject=True, rerank_prompt="rerank-v1"),
    "global": dict(global_pick=True),
}


def evaluate(sm: store.SiteMap, qs: list[dict], cfg: SearchConfig) -> list[dict]:
    rows = []
    for q in qs:
        st = store.LLMStats()
        t0 = time.perf_counter()
        cands = store.search_goals(sm, q["q"], k=5, cfg=cfg, stats=st)
        ms = (time.perf_counter() - t0) * 1000
        keys = [(c["goal"]["state_id"], c["goal"]["action_id"]) for c in cands]
        rows.append({"id": q["id"], "kind": q["kind"], "style": q["style"], "q": q["q"],
                     "rank": rank_of(keys, q["gold_keys"]) if q["kind"] == "para" else None,
                     "n_cands": len(cands), "top1": cands[0]["text"] if cands else None,
                     "top1_state": cands[0]["state_title"] if cands else None,
                     "top1_matched": cands[0]["matched"] if cands else None, "ms": round(ms, 2),
                     "llm_calls": st.calls, "llm_cached": st.cached, "llm_ms": st.ms, "llm_errors": len(st.errors)})
    return rows


def summarize(rows: list[dict]) -> dict:
    para = [r for r in rows if r["kind"] == "para"]
    neg = [r for r in rows if r["kind"] == "neg"]
    m = metrics([r["rank"] for r in para], [r["n_cands"] > 0 for r in neg])
    m["zero_cand"] = sum(r["n_cands"] == 0 for r in para)
    ms = sorted(r["ms"] for r in rows)
    m["search_ms_p50"] = ms[len(ms) // 2] if ms else None
    m["llm_calls_per_q"] = round(sum(r["llm_calls"] for r in rows) / max(len(rows), 1), 2)
    m["by_style"] = {}
    for st in sorted({r["style"] for r in para}):
        xs = [r["rank"] == 1 for r in para if r["style"] == st]
        m["by_style"][st] = round(sum(xs) / len(xs), 3)
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="dev,heldout")
    ap.add_argument("--no-llm", action="store_true", help="LLM 검색 설정(rerank/global) 건너뜀")
    ap.add_argument("--dense", default="minilm,e5-large", help="임베딩 모델(쉼표, '' = 끔): minilm, e5-large")
    a = ap.parse_args(argv)
    up = available()
    print("LLM 서버:", "켜짐" if up else "꺼짐(캐시만)")
    kw = {"timeout": 180} if up else {"timeout": 3, "retries": 0}     # 꺼져 있으면 캐시만(연결이 매달려도 3초)
    llm_h, llm_v0 = LLM(cache_dir=CACHE, **kw), LLM(cache_dir=V0_CACHE, **kw)
    result: dict = {"label": {}, "search": {}, "heavy_stats": {}, "diffs": {}}
    all_rows = []
    rows_by: dict[tuple, list] = {}
    searches = dict(SEARCHES)
    for dn in [x for x in a.dense.split(",") if x]:
        for th in DENSE_MINS[dn]:      # 코사인 문턱: dev에서 고름(부정 오탐이 base보다 크지 않은 것 중 top1 최대, decisions-log)
            searches[f"dense-{dn}@{th}"] = SearchConfig(dense=dn, dense_min=th)
            searches[f"hybrid-{dn}@{th}"] = SearchConfig(dense=dn, dense_min=th, hybrid=True)
            searches[f"hybrid-{dn}@{th}+mf-sum"] = SearchConfig(dense=dn, dense_min=th, hybrid=True, fields="mf-sum")
    if not a.no_llm:
        for n, kw in LLM_SEARCHES.items():
            searches[n] = SearchConfig(**kw, cache_dir=str(CACHE / "search"), llm_timeout=60)
    for site in SITES:
        gv = load_gv(site)
        heavy = heavy_sets(site, gv, llm_h) if up or CACHE.exists() else {}   # 서버 꺼짐 + 캐시 없음 = 무거운 라벨 없이(기준선만)
        result["heavy_stats"][site] = {vn: {k: v for k, v in x[3].items()} for vn, x in heavy.items()}
        v0l, v0m, v0st = L.run(gv, "ls-llm-v0", llm_v0, L.VARIANTS["v0"])
        v0 = (v0m, v0l) if v0st["ok"] else None
        cfgs = label_configs(gv, heavy, v0)
        sms = {n: store.site_from_gv(site, g) for n, g in cfgs.items()}
        for which in a.sets.split(","):
            qs = load_qs(which, site, gv)
            for n, sm in sms.items():
                rows_by.setdefault((which, n, "base"), []).extend(r | {"site": site} for r in evaluate(sm, qs, SearchConfig()))
            for n in ("heur+heavy", "heur+llm-v0", "heur+manual"):
                if n not in sms:
                    continue
                for sn, cfg in searches.items():
                    if sn == "base" or (cfg.uses_llm and not up and not (CACHE / "search").exists()):
                        continue
                    if cfg.uses_llm and n == "heur+manual":   # 손 라벨 + rerank는 docs/labeler.md §3.4에 이미 있음(호출 절약)
                        continue
                    try:
                        rs = evaluate(sms[n], qs, cfg)
                    except ImportError as e:
                        print("임베딩 건너뜀:", e)
                        continue
                    rows_by.setdefault((which, n, sn), []).extend(r | {"site": site} for r in rs)
    for (which, n, sn), rows in sorted(rows_by.items()):
        result["label" if sn == "base" else "search"].setdefault(which, {}).setdefault(n, {})[sn] = summarize(rows)
        all_rows += [r | {"set": which, "labels": n, "search": sn} for r in rows]
    # 짝지은 차이(top1, 같은 질의)
    for which in a.sets.split(","):
        def ranks(n, sn="base"):
            return [r["rank"] for r in rows_by.get((which, n, sn), []) if r["kind"] == "para"]
        pairs = [("heavy", "llm-v0"), ("heavy", "manual"), ("heavy", "heuristic"), ("heur+heavy", "heur+llm-v0"),
                 ("heavy-noinputs", "heavy"), ("heavy-noverify", "heavy"), ("heavy-nosummary", "heavy"),
                 ("heavy-norequest", "heavy"), ("heavy-noaction", "heavy"), ("heavy-noen", "heavy"),
                 ("heur+manual+heavy", "heur+manual")]
        d = {}
        for x, y in pairs:
            if ranks(x) and ranks(y):
                d[f"{x} - {y}"] = {m: paired_diff(ranks(x), ranks(y), m) for m in ("top1", "mrr")}
        for sn in searches:
            if sn != "base" and ranks("heur+heavy", sn):
                d[f"heur+heavy: {sn} - base"] = {m: paired_diff(ranks("heur+heavy", sn), ranks("heur+heavy"), m) for m in ("top1", "mrr")}
            if sn != "base" and ranks("heur+llm-v0", sn):
                d[f"heur+llm-v0: {sn} - base"] = {"top1": paired_diff(ranks("heur+llm-v0", sn), ranks("heur+llm-v0"), "top1")}
        result["diffs"][which] = d
    OUT.mkdir(exist_ok=True)
    (OUT / "heavy.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (OUT / "heavy_rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in all_rows), encoding="utf-8")
    for which in a.sets.split(","):
        print(f"\n== {which}: 라벨 설정 (검색 base) ==")
        print("| 설정 | top1 [95%] | top3 | MRR | 후보 0 | 부정 오탐 |")
        for n, d in result["label"].get(which, {}).items():
            m = d["base"]
            print(f"| {n} | {m['top1']:.3f} [{m['top1_ci'][0]}, {m['top1_ci'][1]}] | {m['top3']:.3f} | {m['mrr']:.3f} | "
                  f"{m['zero_cand']} | {m.get('neg_false_hit')} |")
        print(f"\n== {which}: 검색 설정 ==")
        print("| 라벨 | 검색 | top1 [95%] | top3 | MRR | 후보 0 | 부정 오탐 | LLM/질의 | ms p50 |")
        for n, d in result["search"].get(which, {}).items():
            for sn, m in d.items():
                print(f"| {n} | {sn} | {m['top1']:.3f} [{m['top1_ci'][0]}, {m['top1_ci'][1]}] | {m['top3']:.3f} | {m['mrr']:.3f} | "
                      f"{m['zero_cand']} | {m.get('neg_false_hit')} | {m['llm_calls_per_q']} | {m['search_ms_p50']} |")
        print(f"\n== {which}: 짝지은 차이 ==")
        for k, v in result["diffs"][which].items():
            print(k, {m: f"{x['diff']:+.3f} [{x['ci'][0]:+.3f}, {x['ci'][1]:+.3f}]" for m, x in v.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
