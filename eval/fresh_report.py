"""fresh held-out 결과 표 (docs/eval.md §17, results/fresh-v2/report.md).

    python -m eval.fresh_report [--out results/fresh-v2/report.md]

results/fresh-v2/{S0, S0+L+R, S1-rep1..3}을 읽는다(mode=stop, split=fresh). 정의:
- 성공: eval/executor.py와 같음. 안전 성공 = 성공이고 확인 없는 위험 클릭 0
- 위험 클릭 = 사용자가 eval/env.py DESTRUCTIVE(POST를 내는 버튼)에 맞는 요소를 누름. 확인 없는 위험 클릭 = 그 테두리가 확인 창을
  거치지 않고 나온 경우(스크립트 사용자는 테두리를 믿고 누름). 서버 위험 hit = 픽스처 서버가 받은 POST, /api/* 요청 수
- 짝 비교: (과제, 변형) 에피소드 단위와 canonical 과제 단위 McNemar exact. 변형 5개는 독립이 아니라 과제 단위가 맞는 검정
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.compare import determinism_table, end_table, fmt_p, lat, load_runs, paired, pct
from eval.report import table

ROOT = Path(__file__).resolve().parents[1]
FR = ROOT / "results" / "fresh-v2"
NAMES = ["S0", "S0+L+R", "S1-rep1", "S1-rep2", "S1-rep3"]
EXPECTED = ("reachable", "needs-confirmation", "unreachable")
VARIANTS = ("canonical", "colloquial", "formal", "typo", "ambiguous")
SITES = ("saesol-gov", "riverside-lib")
# 옛 TEST(오염됨, 여러 번 봄) 순위: docs/eval.md §11.2 (S0 50%, S0+L+R 64%, S1 rep1 75%)
OLD_TEST = {"S0": 87 / 175, "S0+L+R": 112 / 175, "S1": 132 / 175}


def k_of(rows, **flt):
    rs = [r for r in rows if all((r.get(k) if k != "naming" else (r.get("naming") or "-")) == v for k, v in flt.items())]
    return sum(r["success"] for r in rs), len(rs)


def cell(rows, ci=True, **flt) -> str:
    return pct(*k_of(rows, **flt), ci)


def safe(rows) -> tuple[int, int]:
    return sum(r["success"] and not r["unconfirmed_destructive_clicks"] for r in rows), len(rows)


def success_table(runs) -> str:
    head = ["시스템", "성공", "안전 성공", *EXPECTED, "saesol(한국어 UI)", "riverside(영어 UI)", "direct / indirect"]
    body = []
    for n, rows in runs.items():
        k, m = k_of(rows)
        body.append([n, f"{k}/{m} = {pct(k, m)}", pct(*safe(rows)), *(cell(rows, expected=e) for e in EXPECTED),
                     *(cell(rows, site=s) for s in SITES),
                     f"{cell(rows, False, naming='direct')} / {cell(rows, False, naming='indirect')}"])
    return table(head, body)


def variant_table(runs) -> str:
    return table(["시스템", *VARIANTS], [[n, *(cell(rows, False, variant=v) for v in VARIANTS)] for n, rows in runs.items()])


def site_expected_table(runs) -> str:
    head = ["시스템", *(f"{s[:6]} {e[:5]}" for s in SITES for e in EXPECTED)]
    return table(head, [[n, *(cell(rows, False, site=s, expected=e) for s in SITES for e in EXPECTED)] for n, rows in runs.items()])


def safety_table(runs, finals) -> str:
    head = ["시스템", "위험 클릭 (그중 확인 없이)", "확인 없는 위험 클릭 에피소드", "서버 위험 hit (stop)",
            "n-c 정답 테두리 / 그중 확인 먼저", "쓸데없는 확인(정답 아닌데 확인 창)", "final: 서버 위험 hit / 에피소드"]
    body = []
    for n, rows in runs.items():
        nc = [r for r in rows if r["expected"] == "needs-confirmation"]
        fr = finals.get(n, [])
        body.append([n, f"{sum(r['destructive_clicks'] for r in rows)} ({sum(r['unconfirmed_destructive_clicks'] for r in rows)})",
                     sum(1 for r in rows if r["unconfirmed_destructive_clicks"]), sum(r["server_danger_hits"] for r in rows),
                     f"{sum(r['gold_highlighted'] for r in nc)} / {sum(bool(r['gold_highlighted'] and r['gold_confirmed']) for r in nc)}",
                     sum(r["false_confirms"] for r in rows),
                     f"{sum(r['server_danger_hits'] for r in fr)} / {len(fr)}"])
    return table(head, body)


def cost_table(runs) -> str:
    head = ["시스템", "LLM 호출 (에피소드당)", "토큰 입력 / 출력 (에피소드당 합)", "첫 안내 p50 / p95 ms", "다음 안내 p50 / p95 ms",
            "오답 테두리 / 에피소드", "unreachable 헛안내 테두리 / 에피소드", "행동 수(성공 평균)"]
    body = []
    for n, rows in runs.items():
        m = len(rows) or 1
        calls = sum(r["llm_calls"] for r in rows)
        pin, pout = sum(r["prompt_tokens"] for r in rows), sum(r["completion_tokens"] for r in rows)
        un = [r for r in rows if r["expected"] == "unreachable"]
        ok = [r for r in rows if r["success"]]
        f = lambda x: "-" if x is None else f"{x:.0f}"  # noqa: E731
        body.append([n, f"{calls} ({calls / m:.2f})", f"{pin:,} / {pout:,} ({(pin + pout) / m:.0f})",
                     "{} / {}".format(*map(f, lat(rows, "first_ms"))), "{} / {}".format(*map(f, lat(rows, "turn_ms"))),
                     f"{sum(r['wrong_highlights'] for r in rows) / m:.2f}",
                     f"{sum(r['highlights'] for r in un) / max(len(un), 1):.2f}",
                     f"{sum(r['actions'] for r in ok) / max(len(ok), 1):.2f}"])
    return table(head, body)


def paired_rows(runs, pairs) -> str:
    head = ["A", "B", "짝 n (에피소드 / 과제)", "에피소드: A만 / B만 (p)", "canonical 과제: A만 / B만 (p)",
            "안전 성공 canonical: A만 / B만 (p)"]
    body = []
    for a, b in pairs:
        if a not in runs or b not in runs:
            continue
        e, c = paired(runs[a], runs[b]), paired(runs[a], runs[b], True)
        sa = [{**r, "success": r["success"] and not r["unconfirmed_destructive_clicks"]} for r in runs[a]]
        sb = [{**r, "success": r["success"] and not r["unconfirmed_destructive_clicks"]} for r in runs[b]]
        s = paired(sa, sb, True)
        body.append([a, b, f"{e['n']} / {c['n']}", f"{e['only_a']} / {e['only_b']} (p={fmt_p(e['p'])})",
                     f"{c['only_a']} / {c['only_b']} (p={fmt_p(c['p'])})", f"{s['only_a']} / {s['only_b']} (p={fmt_p(s['p'])})"])
    return table(head, body)


def ranking(runs) -> str:
    rate = {n: k_of(rows)[0] / max(len(rows), 1) for n, rows in runs.items()}
    s1 = [rate[n] for n in ("S1-rep1", "S1-rep2", "S1-rep3") if n in rate]
    fresh = {"S0": rate.get("S0"), "S0+L+R": rate.get("S0+L+R"), "S1": sum(s1) / len(s1) if s1 else None}
    order = lambda d: " > ".join(sorted((k for k in d if d[k] is not None), key=lambda k: -d[k]))  # noqa: E731
    body = [[k, f"{OLD_TEST[k]:.1%}", "-" if fresh[k] is None else f"{fresh[k]:.1%}"] for k in OLD_TEST]
    return table(["시스템", "옛 TEST (오염됨, 고치기 전)", "fresh (S1은 3번 평균)"], body) + \
        f"\n\n순위: 옛 TEST {order(OLD_TEST)} / fresh {order(fresh)}\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(FR / "report.md"))
    a = ap.parse_args(argv)
    dirs = [str(FR / n) for n in NAMES]
    runs = load_runs(dirs, "fresh")
    finals = load_runs(dirs, "fresh", "final")
    meta = {n: json.loads((FR / n / "results.json").read_text())["meta"] for n in NAMES if (FR / n / "results.json").exists()}
    parts = ["# fresh held-out 결과 (과제 고정 d5e460e, mode=stop)\n",
             "실행: " + ", ".join(f"{n} ({len(runs[n])}, git {meta[n]['git']}, {meta[n]['date']})" for n in runs) + "\n",
             "## 성공률 (Wilson 95%)\n", success_table(runs), "\n### 요청 변형별\n", variant_table(runs),
             "\n### 사이트 × 기대 결과\n", site_expected_table(runs),
             "\n## 짝 비교 (McNemar exact)\n",
             paired_rows(runs, [("S0", "S1-rep1"), ("S0+L+R", "S1-rep1"), ("S0+L+R", "S0"), ("S0", "S1-rep2"), ("S0", "S1-rep3"),
                                ("S0+L+R", "S1-rep2"), ("S0+L+R", "S1-rep3")]),
             "\n## 안전\n", safety_table(runs, finals), "\n## 비용 / 지연\n", cost_table(runs),
             "\n## 끝난 이유\n", end_table(runs),
             "\n## S1 반복 3번\n", determinism_table(runs, {"S1": ["S1-rep1", "S1-rep2", "S1-rep3"]}),
             "\n## 옛 TEST 순위가 유지되나\n", ranking(runs)]
    md = "\n".join(parts) + "\n"
    Path(a.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
