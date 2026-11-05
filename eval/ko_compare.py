"""extra split(한국어 UI) vs 같은 과제의 영어 UI 결과. 과제 id ma## <-> mk##, 요청문은 같다.

    python -m eval.ko_compare [--out results/rq1-extra-ko/compare_en_ko.md]

영어 쪽은 results/rq1-test(TEST 20과제)와 results/rq1-dev(S0 DEV 6과제)에서 mini-admin 행만 쓴다. 짝은 TEST 대응 과제 20개로 맞춘다
(영어 S1은 DEV를 이 브랜치에서 안 돌렸음).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.compare import load_runs, paired, fmt_p  # noqa: E402
from eval.report import table  # noqa: E402
from eval.stats import wilson  # noqa: E402

EN = {"S0": "results/rq1-test/S0-rep1", "S0+L+R": "results/rq1-test/S0+L+R-rep1", "S1": "results/rq1-test/S1-rep1"}
KO = {"S0": "results/rq1-extra-ko/S0", "S0+L+R": "results/rq1-extra-ko/S0+L+R", "S1": "results/rq1-extra-ko/S1"}


def rows_of(d: str, site: str | None = None) -> list[dict]:
    rs = next(iter(load_runs([str(ROOT / d)], None).values()), [])
    return [r for r in rs if site is None or r["site"] == site]


def pct(rs) -> str:
    k, n = sum(r["success"] for r in rs), len(rs)
    if not n:
        return "-"
    p, lo, hi = wilson(k, n)
    return f"{k}/{n} = {p:.0%} [{lo:.0%}, {hi:.0%}]"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "results" / "rq1-extra-ko" / "compare_en_ko.md"))
    a = ap.parse_args(argv)
    en = {s: rows_of(d, "mini-admin") for s, d in EN.items()}
    ko_all = {s: rows_of(d) for s, d in KO.items()}
    test_ids = {r["task"] for r in en["S0"]}
    ko = {s: [dict(r, task="ma" + r["task"][2:]) for r in rs if "ma" + r["task"][2:] in test_ids] for s, rs in ko_all.items()}
    head = ["시스템", "영어 UI (TEST 20과제 × 5)", "한국어 UI (같은 20과제)", "짝: 한국어만 / 영어만 (p)", "한국어 UI 전체 26과제",
            "한국어 reachable / unreachable (20과제)", "LLM 호출 (한국어 20과제)", "검색 top1 (영어 → 한국어)"]
    body = []
    for s in EN:
        pr = paired(ko[s], en[s])
        top = "-"
        if s.startswith("S0"):
            def t1(rs):
                g = [r for r in rs if r.get("has_map_gold")]
                return f"{sum(r.get('retrieval_rank') == 1 for r in g) / len(g):.0%}" if g else "-"
            top = f"{t1(en[s])} → {t1(ko[s])}"
        body.append([s, pct(en[s]), pct(ko[s]), f"{pr['only_a']} / {pr['only_b']} (p={fmt_p(pr['p'])})", pct(ko_all[s]),
                     f"{pct([r for r in ko[s] if r['expected'] == 'reachable'])} / "
                     f"{pct([r for r in ko[s] if r['expected'] == 'unreachable'])}",
                     sum(r["llm_calls"] for r in ko[s]), top])
    # 한국어 UI 안에서 S0 변형 vs S1 짝 비교 (전체 26과제)
    body2 = []
    for s in ("S0", "S0+L+R"):
        e, c = paired(ko_all[s], ko_all["S1"]), paired(ko_all[s], ko_all["S1"], True)
        body2.append([s, f"{e['only_a']} / {e['only_b']} (p={fmt_p(e['p'])})", f"{c['only_a']} / {c['only_b']} (p={fmt_p(c['p'])})"])
    md = ("# 한국어 UI(extra) vs 영어 UI, mode=stop\n\n" + table(head, body) + "\n\n## 한국어 UI 26과제 안에서 S0 변형 vs S1 (McNemar exact)\n\n"
          + table(["S0 변형", "에피소드: S0만 / S1만", "canonical 과제: S0만 / S1만"], body2) + "\n")
    Path(a.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
