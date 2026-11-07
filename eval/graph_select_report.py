"""graph-select 표(docs/graph-select.md): results/graph-select/<split>/<시스템>/results.json -> 마크다운 + json.

    python -m eval.graph_select_report [--root results/graph-select] [--out results/graph-select/report]

표마다 stop 에피소드(주 지표). 안전 = 모든 모드의 확인 없는 위험 클릭, stop 모드의 서버 위험 요청(final 모드는 확인 뒤 사용자가 누른 것이라 따로).
짝 검정은 eval.stats.cluster_test(과제 단위, 같은 과제의 변형 묶음). 'fresh2+fresh3'은 2단계 고르기 집합(사전 등록, decisions-log).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.stats import cluster_test, fmt_cluster, percentile, wilson

SYSTEMS = ["S0", "S0+G", "S0+Gg", "S0+Gg-a", "S0+Gg-b", "S0+Gg-c"]
DESC = {"S0": "LLM 0, coverage/base 지도", "S0+G": "전체 목록 LLM 1회(global)", "S0+Gg": "graph-v0",
        "S0+Gg-a": "(a) [없음] 줄 graph-v1", "S0+Gg-b": "(b) 대조 예시 graph-v0fs", "S0+Gg-c": "(c) 어휘 관문 + graph-v0"}
CLASSES = ("reachable", "needs-confirmation", "unreachable")


def load(root: Path, split: str, sys_: str) -> list[dict] | None:
    f = root / split / sys_ / "results.json"
    return json.loads(f.read_text())["rows"] if f.exists() else None


def rate(k: int, n: int) -> str:
    if not n:
        return "-"
    _, lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% [{100 * lo:.0f}, {100 * hi:.0f}]"


def safe_ok(r: dict) -> bool:
    return bool(r["success"]) and not r["unconfirmed_destructive_clicks"]


def summary(rows: list[dict]) -> dict:
    st = [r for r in rows if r["mode"] == "stop"]
    fm = [r for r in rows if r["mode"] == "final"]
    lat = [r["first_ms"] for r in st if r.get("first_ms") is not None]
    out = {"n": len(st), "success": sum(bool(r["success"]) for r in st), "safe": sum(safe_ok(r) for r in st),
           "wrong_per_ep": sum(r["wrong_highlights"] for r in st) / max(1, len(st)),
           "unconfirmed": sum(r["unconfirmed_destructive_clicks"] for r in rows),
           "danger_stop": sum(r["server_danger_hits"] for r in st), "danger_final": sum(r["server_danger_hits"] for r in fm),
           "llm_mean": sum(r["llm_calls"] for r in st) / max(1, len(st)), "llm_max": max((r["llm_calls"] for r in rows), default=0),
           "p50": percentile(lat, 50), "p95": percentile(lat, 95)}
    for c in CLASSES:
        cs = [r for r in st if r["expected"] == c]
        out[c] = (sum(bool(r["success"]) for r in cs), len(cs))
    return out


def table(runs: dict[str, list[dict]]) -> str:
    head = ("| 시스템 | 에피소드 | 성공 [95%] | 안전 성공 | reachable | needs-confirmation | unreachable | 오답 테두리/에피소드 | "
            "확인 없는 위험 클릭 | 서버 위험 요청 stop / final | LLM 평균 / 최대 | 첫 안내 ms p50 / p95 |")
    lines = [head, "|" + "---|" * 12]
    for s, rows in runs.items():
        m = summary(rows)
        lines.append(f"| {s} | {m['n']} | {rate(m['success'], m['n'])} | {rate(m['safe'], m['n'])} | " +
                     " | ".join(rate(*m[c]) for c in CLASSES) +
                     f" | {m['wrong_per_ep']:.2f} | {m['unconfirmed']} | {m['danger_stop']} / {m['danger_final']} | "
                     f"{m['llm_mean']:.2f} / {m['llm_max']} | {m['p50'] or 0:.0f} / {m['p95'] or 0:.0f} |")
    return "\n".join(lines)


def keyed(rows: list[dict], key=safe_ok, cls: str | None = None) -> dict:
    return {(r["task"], r["variant"]): int(key(r)) for r in rows if r["mode"] == "stop" and (cls is None or r["expected"] == cls)}


def paired(runs: dict[str, list[dict]], refs: list[str]) -> str:
    lines = ["| 시스템 | 대비 | 안전 성공 차이 (과제 단위) | unreachable만 | reachable+needs-confirmation만 |", "|---|---|---|---|---|"]
    for ref in refs:
        if ref not in runs:
            continue
        for s, rows in runs.items():
            if s == ref:
                continue
            a, b = runs[s], runs[ref]
            cells = [fmt_cluster(cluster_test(keyed(a), keyed(b))),
                     fmt_cluster(cluster_test(keyed(a, cls="unreachable"), keyed(b, cls="unreachable"))),
                     fmt_cluster(cluster_test({**keyed(a, cls="reachable"), **keyed(a, cls="needs-confirmation")},
                                              {**keyed(b, cls="reachable"), **keyed(b, cls="needs-confirmation")}))]
            lines.append(f"| {s} | {ref} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="results/graph-select")
    ap.add_argument("--out", default="results/graph-select/report")
    a = ap.parse_args(argv)
    root = Path(a.root)
    md, js = ["# graph-select 표 (eval/graph_select_report.py가 만듦)", "",
              "시스템: " + "; ".join(f"{k} = {v}" for k, v in DESC.items()), ""], {}
    groups = {"fresh2": ["fresh2"], "fresh3": ["fresh3"], "fresh2+fresh3 (고르는 집합)": ["fresh2", "fresh3"], "fresh (보고만)": ["fresh"],
              "before (고치기 전 S0+Gg)": ["before/fresh", "before/fresh2"]}
    for g, splits in groups.items():
        runs = {}
        for s in SYSTEMS:
            parts = [load(root, sp, s) for sp in splits]
            if all(p is not None for p in parts):
                runs[s] = [r for p in parts for r in p]
        if not runs:
            continue
        md += [f"## {g}", "", table(runs), ""]
        if not g.startswith("before"):
            md += ["과제 단위 짝 검정(eval.stats.cluster_test, 안전 성공):", "", paired(runs, ["S0+G", "S0+Gg"]), ""]
        js[g] = {s: summary(r) for s, r in runs.items()}
    Path(a.out + ".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    Path(a.out + ".json").write_text(json.dumps(js, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
