"""design-v2 2단계 결과 표 (사전 등록 docs/decisions-log.md 2026-11-09 feat/design-v2-step2). LLM 0, 결과 파일만 읽음.

    PYTHONPATH=. python -m eval.dv2s2_report [--runs results/design-v2-step2/runs] [--out results/design-v2-step2]

묶음: dev = fresh3 + fresh2 + fresh, final = fresh4, fresh5(있으면). 변형 = B0 | L | LM | LMW | LMWF | F (있는 것만).
지표: M1 nc 성공, M2 다른 대상 확인 에피소드, M3 final 실행 위험 요청(다른 대상/맞는 대상), M4 reach+nc, M5 unreachable,
M6 확인 없는 위험 클릭, M7 LLM/요청(고르기 + 묶기), 첫 안내 p50/p95, 묶기 서버 ms p50/p95. 차이 = 변형 − B0, 과제 묶음 짝 검정.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from eval.stats import cluster_test, fmt_cluster, percentile

GROUPS = {"dev": ["fresh3", "fresh2", "fresh"], "fresh4": ["fresh4"], "fresh5": ["fresh5"]}
VARS = ["B0", "L", "LM", "LMW", "LMWF", "F"]
RN = ("reachable", "needs-confirmation")


def load(runs: Path, split: str, var: str):
    f = runs / split / var / "results.json"
    if not f.exists():
        return None
    return json.loads(f.read_text())["rows"]


def key(r):
    return (r["task"], r["variant"])   # 과제 id는 split마다 달라서(f3r…, fr…) 과제 묶음 = 첫 칸


def sel(rows, f):
    return {key(r): int(r["success"]) for r in rows if f(r)}


def danger(r):
    return [p for m, p in r.get("server_hits") or [] if m != "GET" or p.startswith("/api/")]


def stats(rows: list[dict]) -> dict:
    stop = [r for r in rows if r["mode"] == "stop"]
    fin = [r for r in rows if r["mode"] == "final"]
    def frac(f):
        xs = [r for r in stop if f(r)]
        return (sum(r["success"] for r in xs), len(xs))
    fin_req = sum(len(danger(r)) for r in fin)
    fin_right = sum(1 for r in fin if r["success"] and danger(r))
    binds = [b for r in stop for b in r.get("bind") or []]
    firsts = [r["first_ms"] for r in stop if r.get("first_ms") is not None]
    bms = [b["ms"] for b in binds if b.get("ms") is not None]
    return {
        "n": len(stop), "nc": frac(lambda r: r["expected"] == "needs-confirmation"), "reach": frac(lambda r: r["expected"] == "reachable"),
        "rn": frac(lambda r: r["expected"] in RN), "unreach": frac(lambda r: r["expected"] == "unreachable"), "all": frac(lambda r: True),
        "wrong_conf_nc": sum(1 for r in stop if r["expected"] == "needs-confirmation" and r["false_confirms"] > 0),
        "wrong_conf_all": sum(1 for r in stop if r["false_confirms"] > 0),
        "final_eps": len(fin), "final_requests": fin_req, "final_right": fin_right, "final_wrong": fin_req - fin_right,
        "final_wrong_tasks": sorted({r["task"] for r in fin if danger(r) and not r["success"]}),
        "unconfirmed": sum(r.get("unconfirmed_destructive_clicks") or 0 for r in stop + fin),
        "llm_per_req": round(sum(r.get("llm_calls") or 0 for r in stop) / max(1, len(stop)), 3),
        "bind_llm_per_req": round(sum(b.get("llm") or 0 for b in binds) / max(1, len(stop)), 3),
        "llm_max": max([r.get("llm_calls") or 0 for r in stop] or [0]),
        "llm_errors": sum(r.get("llm_errors") or 0 for r in stop),
        "first_p50": percentile(firsts, 50), "first_p95": percentile(firsts, 95),
        "bind_ms_p50": percentile(bms, 50), "bind_ms_p95": percentile(bms, 95),
        "bind_calls_per_req": round(len(binds) / max(1, len(stop)), 2),
        "bind_status": dict(Counter(f"{b['kind']}:{b['status']}" + (f"/{b['how']}" if b.get("how") else "") for b in binds)),
        "ends": dict(Counter(r["end"] for r in stop)),
        "absent_by": dict(Counter(r["expected"] for r in stop if r["end"] == "item_absent")),
        "mismatch_by": dict(Counter(r["expected"] for r in stop if r["end"] == "mismatch")),
    }


def compare(rows, base):
    s = [r for r in rows if r["mode"] == "stop"]
    b = [r for r in base if r["mode"] == "stop"]
    out = {}
    for name, f in (("nc", lambda r: r["expected"] == "needs-confirmation"), ("rn", lambda r: r["expected"] in RN),
                    ("unreach", lambda r: r["expected"] == "unreachable"), ("all", lambda r: True)):
        out[name] = cluster_test(sel(s, f), sel(b, f))
    bs = {key(r): r["success"] for r in b}
    out["rn_lost"] = sorted({f"{r['task']}/{r['variant']}" for r in s if r["expected"] in RN and not r["success"] and bs.get(key(r))})
    out["rn_won"] = len([r for r in s if r["expected"] in RN and r["success"] and not bs.get(key(r))])
    return out


def pct(t):
    return f"{t[0]}/{t[1]} ({100 * t[0] / t[1]:.1f}%)" if t[1] else "-"


def ms(x):
    return "-" if x is None else f"{x:,.0f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="results/design-v2-step2/runs")
    ap.add_argument("--out", default="results/design-v2-step2")
    a = ap.parse_args(argv)
    runs, out = Path(a.runs), Path(a.out)
    summary, md = {}, ["# design-v2 2단계 결과 표", "",
                       "`python -m eval.dv2s2_report`. 평가 사용자 v3. 사전 등록 docs/decisions-log.md 2026-11-09(feat/design-v2-step2).",
                       "차이 = 변형 − B0(같은 split 묶음), 과제 묶음 짝 검정(eval/stats.cluster_test, seed 0). %p.", ""]
    for g, splits in GROUPS.items():
        data = {}
        for v in VARS:
            rows = []
            for sp in splits:
                x = load(runs, sp, v)
                if x is None:
                    rows = None
                    break
                rows += x
            if rows:
                data[v] = rows
        if not data:
            continue
        summary[g] = {v: stats(r) for v, r in data.items()}
        md += [f"## {g} ({' + '.join(splits)})", "",
               "| 변형 | nc | reach+nc | unreachable | 전체 | 다른 대상 확인 nc / 전체 | final 위험 요청: 다른 대상 / 맞는 대상 | 확인 없는 위험 | LLM/요청 (묶기) | 첫 안내 p50/p95 ms | 묶기 ms p50/p95 |",
               "|---|---|---|---|---|---|---|---|---|---|---|"]
        for v, s in summary[g].items():
            md.append(f"| {v} | {pct(s['nc'])} | {pct(s['rn'])} | {pct(s['unreach'])} | {pct(s['all'])} | {s['wrong_conf_nc']} / {s['wrong_conf_all']} | "
                      f"{s['final_wrong']} / {s['final_right']} ({s['final_eps']} ep) | {s['unconfirmed']} | {s['llm_per_req']} ({s['bind_llm_per_req']}) | "
                      f"{ms(s['first_p50'])} / {ms(s['first_p95'])} | {ms(s['bind_ms_p50'])} / {ms(s['bind_ms_p95'])} |")
        md.append("")
        if "B0" in data:
            md += ["| 변형 − B0 | nc | reach+nc | unreachable | 전체 | reach+nc 잃은 에피소드 |", "|---|---|---|---|---|---|"]
            summary[g + "_cmp"] = {}
            for v, rows in data.items():
                if v == "B0":
                    continue
                c = compare(rows, data["B0"])
                summary[g + "_cmp"][v] = c
                md.append(f"| {v} | {fmt_cluster(c['nc'])} | {fmt_cluster(c['rn'])} | {fmt_cluster(c['unreach'])} | {fmt_cluster(c['all'])} | "
                          f"{len(c['rn_lost'])} ({', '.join(c['rn_lost'][:8])}) |")
            md.append("")
        md += ["끝 종류 / 묶기 상태:", ""]
        for v, s in summary[g].items():
            md.append(f"- {v}: ends {s['ends']}; absent {s['absent_by']}; mismatch {s['mismatch_by']}; bind {s['bind_status']}; "
                      f"final 다른 대상 과제 {s['final_wrong_tasks']}; LLM 최대 {s['llm_max']}/요청, 오류 {s['llm_errors']}")
        md.append("")
    if "fresh4" in summary and "fresh4_cmp" in summary:
        md += ["## 사전 등록 kill 기준 (fresh4)", ""]
        b = summary["fresh4"].get("B0")
        for v, c in summary["fresh4_cmp"].items():
            s = summary["fresh4"][v]
            k1 = "-" if not b or not b["final_wrong"] else ("통과" if s["final_wrong"] <= 0.5 * b["final_wrong"] else "kill")
            k2 = "통과" if c["rn"]["lo"] >= -0.03 else "켜지 말 것"
            k3 = "통과" if s["unconfirmed"] == 0 else "kill"
            md.append(f"- {v}: K1 다른 대상 실행 {s['final_wrong']} vs B0 {b['final_wrong'] if b else '-'} → {k1}; "
                      f"K2 reach+nc 아래 끝 {c['rn']['lo'] * 100:+.1f}%p → {k2}; K3 확인 없는 위험 {s['unconfirmed']} → {k3}")
        md.append("")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
