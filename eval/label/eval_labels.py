"""라벨 세트 품질 = 검색 정확도(top1/top3/MRR@5, 95% 부트스트랩 구간). 서버와 같은 검색 코드(store.search_goals,
BM25 base, 제목/행동 이름 문서 포함)로 잰다.

    python -m eval.label.eval_labels [--no-llm]     # 결과 eval/label/results/labels.json + 표 출력

질의: (a) 수동 정답 라벨 문장(수동 세트가 들어간 설정에서는 뺌), (b) 손으로 쓴 바꿔 말하기(queries.jsonl para),
(c) 지도에 없는 요청(neg, 후보를 내면 오답 = neg_false_hit).
라벨 설정: none(제목/행동 이름만), heuristic, manual(상한, (b)만), heur+manual(지금 데모), LLM 변형들, heur+llm.
LLM 라벨은 학교 서버로 만들고 eval/label/llm_cache/에 캐시한다(같은 프롬프트면 다시 안 부름). 서버가 꺼져 있으면
캐시에 있는 것만 쓰고, 없는 변형은 건너뛴다.
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict

from axis.build._paths import models as M
from axis.label import llm as L
from axis.llmclient import LLM, available
from axis.serve import store
from eval.label.common import (HERE, SITES, load_gv, load_queries, manual_gold_queries, metrics, only_sets,
                               paired_diff, rank_of, resolve_gold, with_labels)
from eval.label.fetch_headings import dechrome

CACHE = HERE / "llm_cache"
OUT = HERE / "results"
HEUR, MAN = "ls-heuristic-v0", "ls-manual-ko-v0"


def llm_sets(site: str, gv: M.GraphVersion, llm: LLM, variants: list[str]) -> dict:
    """변형마다 (meta, labels, stats). 실패(서버 꺼짐 + 캐시 없음)하면 그 변형은 빠진다."""
    hp = HERE / "headings" / f"{site}.json"
    heads = dechrome(json.loads(hp.read_text(encoding="utf-8"))) if hp.exists() else None
    out = {}
    for vn in variants:
        v = L.VARIANTS[vn]
        labels, meta, st = L.run(gv, f"ls-llm-{vn}", llm, v, heads if v.headings else None)
        if st["ok"] < st["states"]:
            print(f"  {site} {vn}: 상태 {st['ok']}/{st['states']}만 성공 {st['failed'][:2]}")
        if st["ok"] == 0:
            continue
        out[vn] = (meta, labels, st)
    return out


def configs_for(site: str, gv: M.GraphVersion, llm_out: dict) -> dict:
    base = only_sets(gv, [])
    cfg = {"none": (base, False), "heuristic": (only_sets(gv, [HEUR]), False),
           "manual": (only_sets(gv, [MAN]), True), "heur+manual": (only_sets(gv, [HEUR, MAN]), True)}
    hmeta, hl = gv.label_sets[HEUR], [l for l in gv.labels if l.label_set == HEUR]
    for vn, (meta, labels, _) in llm_out.items():
        cfg[f"llm-{vn}"] = (with_labels(gv, [meta], labels), False)
    if "v0" in llm_out:
        meta, labels, _ = llm_out["v0"]
        cfg["heur+llm-v0"] = (with_labels(gv, [hmeta, meta], hl + labels), False)
        ml = [l for l in gv.labels if l.label_set == MAN]
        cfg["heur+manual+llm-v0"] = (with_labels(gv, [hmeta, gv.label_sets[MAN], meta], hl + ml + labels), True)
    return cfg


def evaluate(sm: store.SiteMap, queries: list[dict]) -> list[dict]:
    rows = []
    for q in queries:
        cands = store.search_goals(sm, q["q"], k=5)
        keys = [(c["goal"]["state_id"], c["goal"]["action_id"]) for c in cands]
        r = rank_of(keys, q["gold_keys"]) if q["kind"] != "neg" else None
        rows.append({"id": q["id"], "kind": q["kind"], "style": q["style"], "q": q["q"], "rank": r,
                     "n_cands": len(cands), "top1": cands[0]["text"] if cands else None,
                     "top1_state": cands[0]["state_title"] if cands else None,
                     "top1_matched": cands[0]["matched"] if cands else None, "goal": q.get("goal")})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="LLM 라벨 변형 건너뜀")
    ap.add_argument("--variants", default="v0,noelem,head,fewshot,n3,n6")
    a = ap.parse_args(argv)
    up = available()
    print("LLM server:", "up" if up else "DOWN (캐시만 사용)")
    llm = LLM(cache_dir=CACHE)
    variants = [] if a.no_llm else a.variants.split(",")
    res = {"llm_server_up": up, "sites": {}, "gen": {}}
    all_rows: dict[str, list] = defaultdict(list)
    for site in SITES:
        gv = load_gv(site)
        qs = [dict(q, gold_keys=resolve_gold(gv, q["gold"])) for q in load_queries() if q["site"] == site]
        qs = [dict(q, gold_keys=q["gold_keys"] if q["kind"] == "para" else set()) for q in qs]
        man_q = manual_gold_queries(site)
        lo = llm_sets(site, gv, llm, variants) if variants else {}
        res["gen"][site] = {vn: {k: v for k, v in st.items() if k != "failed"} | {"failed": st["failed"]}
                            for vn, (_, _, st) in lo.items()}
        for vn, (meta, labels, _) in lo.items():
            p = OUT / "llm_labels" / f"{site}__{vn}.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("".join(json.dumps({"state": gv.states[l.state_id].url_template + " " + gv.states[l.state_id].ui.key(),
                                             "title": gv.states[l.state_id].title[:60],
                                             "action": (gv.actions[l.action_id].locator.role + ":" + str(gv.actions[l.action_id].locator.name))
                                             if l.action_id else None, "kind": l.kind, "lang": l.lang, "text": l.text},
                                            ensure_ascii=False) + "\n" for l in labels), encoding="utf-8")
        for name, (g, has_manual) in configs_for(site, gv, lo).items():
            sm = store.site_from_gv(site, g)
            rows = evaluate(sm, qs + ([] if has_manual else man_q))
            all_rows[name] += [dict(r, site=site) for r in rows]
    # 지표: 설정마다 (a) manual-gold, (b) para, (c) neg, 사이트별 + 합계
    table = {}
    for name, rows in all_rows.items():
        t = {}
        for kind in ("manual", "para"):
            for site in (*SITES, "all"):
                rs = [r for r in rows if r["kind"] == kind and (site == "all" or r["site"] == site)]
                if rs:
                    t[f"{kind}/{site}"] = metrics([r["rank"] for r in rs])
        negs = [r for r in rows if r["kind"] == "neg"]
        t["neg/all"] = metrics([], [r["n_cands"] > 0 for r in negs])
        by_style = defaultdict(list)
        for r in rows:
            if r["kind"] == "para":
                by_style[r["style"]].append(r["rank"])
        t["para_by_style"] = {s: {"n": len(v), "top1": round(sum(x == 1 for x in v) / len(v), 3)} for s, v in by_style.items()}
        table[name] = t
    res["table"] = table
    # 짝지은 차이 (같은 질의)
    def ranks(name, kind):
        return [r["rank"] for r in sorted(all_rows[name], key=lambda r: r["id"]) if r["kind"] == kind]
    pairs = {}
    names = list(all_rows)
    for a_, b_, kind in [("llm-v0", "heuristic", "para"), ("llm-v0", "heuristic", "manual"), ("llm-v0", "manual", "para"),
                         ("heur+llm-v0", "heur+manual", "para"), ("llm-v0", "none", "para"),
                         ("heur+manual+llm-v0", "heur+manual", "para")] + \
                        [(f"llm-{v}", "llm-v0", k) for v in ("noelem", "head", "fewshot", "n3", "n6") for k in ("para", "manual")]:
        if a_ in names and b_ in names and len(ranks(a_, kind)) == len(ranks(b_, kind)) and ranks(a_, kind):
            pairs[f"{a_} - {b_} ({kind})"] = {m: paired_diff(ranks(a_, kind), ranks(b_, kind), m) for m in ("top1", "mrr")}
    res["paired"] = pairs
    # 실패 사례: llm-v0의 para 1위가 아닌 것 + 부정 질의에 후보를 낸 것
    if "llm-v0" in all_rows:
        res["fail_llm_v0_para"] = [r for r in all_rows["llm-v0"] if r["kind"] == "para" and r["rank"] != 1]
        res["fail_llm_v0_neg"] = [r for r in all_rows["llm-v0"] if r["kind"] == "neg" and r["n_cands"]]
        res["fail_llm_v0_manual"] = [r for r in all_rows["llm-v0"] if r["kind"] == "manual" and r["rank"] != 1]
    res["rows"] = {k: v for k, v in all_rows.items()}
    OUT.mkdir(exist_ok=True)
    (OUT / "labels.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
    print(f"\n{'설정':16} {'para top1 [95% CI]':26} {'top3':6} {'MRR':6} | {'manual-gold top1':22} | neg 오탐")
    for name, t in table.items():
        p, m, n = t.get("para/all"), t.get("manual/all"), t["neg/all"]
        ms = f"{m['top1']:.3f} [{m['top1_ci'][0]:.2f},{m['top1_ci'][1]:.2f}] n={m['n']}" if m else "-"
        print(f"{name:16} {p['top1']:.3f} [{p['top1_ci'][0]:.2f},{p['top1_ci'][1]:.2f}] n={p['n']:<3}   {p['top3']:.3f}  {p['mrr']:.3f} | "
              f"{ms:22} | {n['neg_false_hit']:.2f} (n={n['neg_n']})")
    print()
    for k, v in pairs.items():
        print(f"{k:40} top1 {v['top1']['diff']:+.3f} {v['top1']['ci']}  mrr {v['mrr']['diff']:+.3f} {v['mrr']['ci']}")
    for site, g in res["gen"].items():
        for vn, st in g.items():
            lat = st["latency_ms_per_state"]
            print(f"gen {site:10} {vn:8} states {st['ok']}/{st['states']} labels {st['labels']} replies {st['replies']} "
                  f"retries {st['retries']} cache {st['cache_hits']} tok {st['tokens_in']}/{st['tokens_out']} "
                  f"lat/state p50 {statistics.median(lat) if lat else 0:.0f} ms dropped {len(st['dropped'])}")
    print("by_kind v0:", {s: Counter(res['gen'][s].get('v0', {}).get('by_kind', {})) for s in res["gen"]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
