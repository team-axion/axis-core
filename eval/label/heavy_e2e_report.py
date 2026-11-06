"""fresh held-out 끝에서 끝 표(labeler-v1). 저장된 실행 결과만 읽는다(LLM 0회).

    python -m eval.label.heavy_e2e_report   # -> results/labeler-v1/fresh/report.md + report.json

시스템: 기존 S0, S0+L+R, S1-rep1(results/fresh-v2), S0+G(results/wave3a), 새 S0+L, S0+Lh, S0+Lh+R, S0+Lh+G(results/labeler-v1/fresh).
성공은 mode=stop 340 에피소드, Wilson 95%. 짝 비교는 과제 단위 sign-flip + cluster bootstrap(eval.stats.cluster_test).
"""
from __future__ import annotations

import json
from pathlib import Path

from eval.stats import cluster_test, fmt_cluster, percentile, wilson

ROOT = Path(__file__).resolve().parents[2]
RUNS = {"S0": "results/fresh-v2/S0", "S0+L": "results/labeler-v1/fresh/S0+L", "S0+L+R": "results/fresh-v2/S0+L+R",
        "S0+G": "results/wave3a/S0+G", "S0+Lh": "results/labeler-v1/fresh/S0+Lh", "S0+Lh+R": "results/labeler-v1/fresh/S0+Lh+R",
        "S0+Lh+G": "results/labeler-v1/fresh/S0+Lh+G", "S1": "results/fresh-v2/S1-rep1"}
PAIRS = [("S0+Lh", "S0"), ("S0+Lh", "S0+L"), ("S0+Lh+R", "S0+L+R"), ("S0+Lh+G", "S0+G"), ("S0+Lh+R", "S1"), ("S0+Lh+G", "S1"),
         ("S0+L", "S0"), ("S0+L+E", "S0+L"), ("S0+L+E", "S0+L+R")]


def load(p: str) -> list[dict] | None:
    f = ROOT / p / "results.json"
    return [r for r in json.loads(f.read_text(encoding="utf-8"))["rows"] if r["mode"] == "stop"] if f.exists() else None


def main() -> int:
    for d in sorted((ROOT / "results/labeler-v1/fresh").glob("*/results.json")):   # S0+L+E, S0+Lh+<규칙 9 설정> 등
        RUNS.setdefault(d.parent.name, str(d.parent.relative_to(ROOT)))
    for x in [n for n in RUNS if n.startswith("S0+Lh+") and n not in ("S0+Lh+R", "S0+Lh+G")]:
        PAIRS.append((x, "S0+Lh"))
    data = {k: v for k, p in RUNS.items() if (v := load(p))}
    out, lines = {}, ["# labeler-v1 fresh held-out (mode=stop)", "",
                      "| 시스템 | 성공 [95%] | reachable / needs-conf / unreachable | 검색 top1 / top3 (정답 있는 것) | 후보 0 | LLM 호출/에피소드 | 토큰/에피소드 | 첫 안내 p50 |",
                      "|---|---|---|---|---|---|---|---|"]
    for n, rows in data.items():
        k = sum(r["success"] for r in rows)
        p, lo, hi = wilson(k, len(rows))
        by = {e: [r["success"] for r in rows if r["expected"] == e] for e in ("reachable", "needs-confirmation", "unreachable")}
        g = [r for r in rows if r.get("has_map_gold")]
        t1 = sum(r.get("retrieval_rank") == 1 for r in g) / max(len(g), 1)
        t3 = sum((r.get("retrieval_rank") or 99) <= 3 for r in g) / max(len(g), 1)
        z = sum(not r.get("candidates") for r in g)
        calls = sum(r.get("llm_calls", 0) for r in rows) / len(rows)
        tok = sum(r.get("prompt_tokens", 0) + r.get("completion_tokens", 0) for r in rows) / len(rows)
        p50 = percentile([r.get("first_ms") for r in rows], 50)
        out[n] = {"n": len(rows), "success": k, "rate": p, "ci": [lo, hi], "top1": t1, "top3": t3, "zero_cand": z,
                  "llm_calls": calls, "tokens": tok, "first_ms_p50": p50,
                  "by_expected": {e: sum(v) / max(len(v), 1) for e, v in by.items()}}
        lines.append(f"| {n} | {k}/{len(rows)} = {p:.0%} [{lo:.0%}, {hi:.0%}] | "
                     + " / ".join(f"{sum(v) / max(len(v), 1):.0%}" for v in by.values())
                     + (f" | {t1:.0%} / {t3:.0%} (n={len(g)}) | {z} | " if g else " | - | - | ") + f"{calls:.2f} | {tok:,.0f} | {p50:,.0f} ms |")
    lines += ["", "## 과제 단위 짝 비교 (cluster_test)", ""]
    out["pairs"] = {}
    for a, b in PAIRS:
        if a in data and b in data:
            c = cluster_test({(r["task"], r["variant"]): int(r["success"]) for r in data[a]},
                             {(r["task"], r["variant"]): int(r["success"]) for r in data[b]})
            out["pairs"][f"{a} - {b}"] = c
            lines.append(f"- {a} − {b}: {fmt_cluster(c)}")
    d = ROOT / "results/labeler-v1/fresh"
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
