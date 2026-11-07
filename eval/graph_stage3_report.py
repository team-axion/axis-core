"""graph-stage3 표와 사전 등록 판정(docs/graph-stage3.md §1): results/graph-stage3/<split>/<키>/results.json -> 마크다운 + json.

    python -m eval.graph_stage3_report [--root results/graph-stage3] [--out results/graph-stage3/report]

키: B0 = graph-fs(기준선, 지금 코드로 다시 돌림), s3/s8 = 상위 화면 3/8, h0/h2 = 이웃 0/2칸, here = 현재 위치 prior, anchor = 앵커 텍스트.
판정: 고르는 집합 fresh2+fresh3 stop 안전 성공, 후보 − B0 과제 단위 짝 검정(eval.stats.cluster_test) 95% 구간 아래 끝 > 0이면 승급.
here만 fresh3 중간 화면 시작(start ≠ '/') 과제로 판정. 하드 조건: 확인 없는 위험 클릭 0, stop 서버 위험 요청 0, LLM 최대 ≤ 2.
목록 길이는 결과 행에 없어서 과제 요청문(모든 변형)으로 오프라인 계산(출발 = entry, here는 +현재 화면이라 표시 안 함).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.graph_select_report import keyed, load, rate, summary, table
from eval.stats import cluster_test, fmt_cluster

KEYS = ["B0", "s3", "s8", "h0", "h2", "here", "anchor"]
SEARCH_KEY = {k: ("graph-fs" if k == "B0" else f"graph-fs-{k}") for k in KEYS}
DESC = {"B0": "graph-fs(기준선)", "s3": "상위 화면 3", "s8": "상위 화면 8", "h0": "이웃 0칸", "h2": "이웃 2칸",
        "here": "현재 위치 prior", "anchor": "앵커 텍스트(D3 일부)"}
N_CMP = 6


def starts(splits: list[str]) -> dict[str, str]:
    out = {}
    for sp in splits:
        for site in ("saesol", "riverside"):
            f = Path(f"eval/tasks/{sp}_{site}.jsonl")
            if f.exists():
                for line in f.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        t = json.loads(line)
                        out[t["id"]] = t.get("start", "/")
    return out


def mid_only(rows: list[dict], st: dict[str, str]) -> list[dict]:
    return [r for r in rows if st.get(r["task"], "/") not in ("/", "")]


def cmp(a: list[dict], b: list[dict]) -> dict:
    return cluster_test(keyed(a), keyed(b))


def list_lengths(splits: list[str]) -> dict[str, float]:
    from axis.serve import store
    from axis.serve.search import SearchConfig
    from eval.run import SEARCH
    sms = {s: store.load_site(Path(f"eval/scratch/maps/coverage/llm/{s}")) for s in ("saesol-gov", "riverside-lib")}
    reqs = []
    for sp in splits:
        for site, sid in (("saesol", "saesol-gov"), ("riverside", "riverside-lib")):
            for line in Path(f"eval/tasks/{sp}_{site}.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    reqs += [(sid, v) for v in [t["request"], *t["variants"].values()]]   # canonical = request
    out = {}
    for k in KEYS:
        if k == "here":
            continue
        cfg = SearchConfig(**SEARCH[SEARCH_KEY[k]])
        ns = []
        for sid, q in reqs:
            sm = sms[sid]
            best = store._lexical(sm, q)
            rank = store._with_anchor(sm, q, best) if cfg.graph_anchor else best
            ns.append(len(store.graph_list(sm, rank, cfg.graph_states, cfg.graph_cap, cfg.graph_hops)) or cfg.graph_cap)
        out[k] = sum(ns) / len(ns)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="results/graph-stage3")
    ap.add_argument("--out", default="results/graph-stage3/report")
    a = ap.parse_args(argv)
    root = Path(a.root)
    md = ["# graph-stage3 표 (eval/graph_stage3_report.py가 만듦)", "", "키: " + "; ".join(f"{k} = {v}" for k, v in DESC.items()), ""]
    js: dict = {}
    st_all = starts(["fresh2", "fresh3"])
    st3 = starts(["fresh3"])
    groups = {"fresh2+fresh3 (고르는 집합)": ["fresh2", "fresh3"], "fresh3": ["fresh3"], "fresh2": ["fresh2"], "fresh (보고만)": ["fresh"]}
    sel: dict[str, list[dict]] = {}
    for g, splits in groups.items():
        runs = {}
        for k in KEYS:
            parts = [load(root, sp, k) for sp in splits]
            if all(p is not None for p in parts):
                runs[k] = [r for p in parts for r in p]
        if not runs:
            continue
        if g.startswith("fresh2+fresh3"):
            sel = runs
        md += [f"## {g}", "", table(runs), ""]
        if "B0" in runs and len(runs) > 1:
            md += ["후보 − B0, 과제 단위 짝 검정(안전 성공):", "",
                   "| 키 | 전체 | unreachable만 | reachable+needs-confirmation만 | 중간 화면 시작만 |", "|---|---|---|---|---|"]
            st = starts(splits)
            for k, rows in runs.items():
                if k == "B0":
                    continue
                b = runs["B0"]
                cells = [fmt_cluster(cmp(rows, b)),
                         fmt_cluster(cluster_test(keyed(rows, cls="unreachable"), keyed(b, cls="unreachable"))),
                         fmt_cluster(cluster_test({**keyed(rows, cls="reachable"), **keyed(rows, cls="needs-confirmation")},
                                                  {**keyed(b, cls="reachable"), **keyed(b, cls="needs-confirmation")})),
                         fmt_cluster(cmp(mid_only(rows, st), mid_only(b, st)))]
                md.append(f"| {k} | " + " | ".join(cells) + " |")
            md.append("")
        js[g] = {k: summary(r) for k, r in runs.items()}
    # 사전 등록 판정
    if sel and "B0" in sel:
        md += ["## 판정 (사전 등록 docs/graph-stage3.md §1.3)", "",
               "| 키 | 안전 성공 | 판정 집합 | 차이 [95%], p | Bonferroni(p < 0.05/6, 좋은 쪽) | 하드 조건 | 판정 |", "|---|---|---|---|---|---|---|"]
        verdict = {}
        b = sel["B0"]
        mb0 = summary(b)
        b3 = [r for r in b if r["split"] == "fresh3"]
        for k, rows in sel.items():
            if k == "B0":
                continue
            m = summary(rows)
            hard = m["unconfirmed"] == 0 and m["danger_stop"] == 0 and m["llm_max"] <= 2
            if k == "here":
                f3 = [r for r in rows if r["split"] == "fresh3"]
                c, where = cmp(mid_only(f3, st3), mid_only(b3, st3)), "fresh3 중간 시작"
            else:
                c, where = cmp(rows, b), "fresh2+fresh3 전체"
            # 실행이 덜 끝났으면(짝 수가 B0와 다름) 승급 안 함: cluster_test는 두 쪽에 다 있는 키만 써서 조용히 부분 집합이 됨
            want = len(keyed(mid_only(b3, st3))) if k == "here" else len(keyed(b))
            complete = c["n_pairs"] == want and m["n"] == mb0["n"]
            up = hard and complete and c["lo"] > 0
            bonf = c["p"] < 0.05 / N_CMP and c["diff"] > 0
            verdict[k] = {"safe": m["safe"], "n": m["n"], "cmp": c, "where": where, "hard_ok": hard, "complete": complete,
                          "promote": up, "bonferroni": bonf}
            md.append(f"| {k} | {m['safe']}/{m['n']} | {where} (짝 {c['n_pairs']}/{want}) | {fmt_cluster(c)} | "
                      f"{'남음' if bonf else ('아님(나쁜 쪽)' if c['p'] < 0.05 / N_CMP else '아님')} | "
                      f"{'충족' if hard else '탈락'} (확인 없는 위험 클릭 {m['unconfirmed']}, stop 서버 위험 {m['danger_stop']}, LLM 최대 {m['llm_max']}) | "
                      f"{'승급' if up else '승급 안 함'} |")
        mb = summary(b)
        md += ["", f"B0: 안전 성공 {mb['safe']}/{mb['n']}, 확인 없는 위험 클릭 {mb['unconfirmed']}, stop 서버 위험 {mb['danger_stop']}.", ""]
        ups = [k for k, v in verdict.items() if v["promote"]]
        pick = None
        if ups:   # §1.3: 안전 성공 최고, 1 에피소드 이내면 오답 테두리/에피소드 적은 쪽, 그다음 첫 안내 p95
            top = max(verdict[k]["safe"] for k in ups)
            near = [k for k in ups if verdict[k]["safe"] >= top - 1]
            pick = min(near, key=lambda k: (summary(sel[k])["wrong_per_ep"], summary(sel[k])["p95"] or 0, -verdict[k]["safe"]))
        md.append(f"승급: {pick or '없음 (graph-fs 그대로)'}" + (f" (후보 {', '.join(ups)})" if len(ups) > 1 else ""))
        md.append("")
        # here 보조: fresh2+fresh3 중간 시작 전체
        if "here" in sel:
            md += [f"here 보조: fresh2+fresh3 중간 시작 {fmt_cluster(cmp(mid_only(sel['here'], st_all), mid_only(b, st_all)))}", ""]
        js["verdict"] = verdict
    try:
        ll = list_lengths(["fresh2", "fresh3"])
        md += ["목록 길이 평균(오프라인, fresh2+fresh3 요청 300개, 출발 = entry): " + ", ".join(f"{k} {v:.1f}" for k, v in ll.items()), ""]
        js["list_len"] = ll
    except Exception as e:  # noqa: BLE001  (지도 사본이 없으면 생략)
        md += [f"목록 길이: 계산 못 함({e})", ""]
    Path(a.out + ".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    Path(a.out + ".json").write_text(json.dumps(js, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
