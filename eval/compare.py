"""여러 실행 결과(results/*/results.json)를 한 표로: 변형끼리 성공률, 짝 비교, 비용/지연, 반복 간 결정성.

    python -m eval.compare results/rq1-dev/* --split dev --ref S0 --out results/rq1-dev/compare.md
    python -m eval.compare results/rq1-test/* --split test --ref S1-rep1 --repeats "S1=S1-rep1,S1-rep2,S1-rep3" --out ...

이름 = meta.tag(없으면 디렉터리 이름). 한 실행에 시스템이 여럿이면 "이름/시스템". 기본은 mode=stop 에피소드만.
--ref: 짝 비교 기준(에피소드 단위와 canonical 과제 단위 McNemar exact). --repeats: 같은 설정 반복 묶음(결정성 표).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

from eval.report import table
from eval.stats import mcnemar_exact, percentile, wilson

EXPECTED = ("reachable", "needs-confirmation", "unreachable")
VARIANTS = ("canonical", "colloquial", "formal", "typo", "ambiguous")


def load_runs(dirs: list[str], split: str | None, mode: str = "stop") -> dict[str, list[dict]]:
    runs = {}
    for d in dirs:
        p = Path(d) / "results.json"
        if not p.exists():
            continue
        j = json.loads(p.read_text(encoding="utf-8"))
        name = j["meta"].get("tag") or Path(d).name
        if name in runs or f"{name}/" in " ".join(runs):
            name = f"{name}@{Path(d).name}"          # 같은 tag가 둘이면 디렉터리 이름을 붙여 안 덮어씀
        systems = sorted({r["system"] for r in j["rows"]})
        for s in systems:
            rows = [r for r in j["rows"] if r["system"] == s and r["mode"] == mode and (not split or r["split"] == split)]
            runs[name if len(systems) == 1 else f"{name}/{s}"] = rows
    return runs


def pct(k: int, n: int, ci: bool = True) -> str:
    if not n:
        return "-"
    p, lo, hi = wilson(k, n)
    return f"{p:.0%} [{lo:.0%}, {hi:.0%}]" if ci else f"{p:.0%}"


def succ(rows, ci=True, **flt) -> str:
    rs = [r for r in rows if all(r[k] == v for k, v in flt.items())]
    return pct(sum(r["success"] for r in rs), len(rs), ci)


def lat(rows, key: str) -> tuple:
    xs = [r[key] for r in rows if r.get(key) is not None] if key == "first_ms" else [x for r in rows for x in r.get(key) or []]
    return percentile(xs, 50), percentile(xs, 95)


def f0(x) -> str:
    return "-" if x is None else f"{x:.0f}"


def success_table(runs: dict) -> str:
    head = ["변형", "성공", "reachable", "needs-conf", "unreachable", "can/col/for/typo/amb", "mini / shop"]
    body = []
    for name, rows in runs.items():
        body.append([name, f"{sum(r['success'] for r in rows)}/{len(rows)} = {succ(rows)}",
                     *(succ(rows, expected=e) for e in EXPECTED),
                     " / ".join(succ(rows, False, variant=v) for v in VARIANTS),
                     f"{succ(rows, False, site='mini-admin')} / {succ(rows, False, site='shop-site')}"])
    return table(head, body)


def cost_table(runs: dict) -> str:
    head = ["변형", "LLM 호출 합(에피소드당)", "토큰 합(입력/출력)", "첫 안내 p50/p95 ms", "다음 안내 p50/p95 ms",
            "오답 테두리/에피소드", "확인 없는 위험 클릭", "검색 top1/top3"]
    body = []
    for name, rows in runs.items():
        n = len(rows) or 1
        calls = sum(r["llm_calls"] for r in rows)
        g = [r for r in rows if r.get("has_map_gold")]
        rk = [r.get("retrieval_rank") for r in g]
        top = (f"{sum(x == 1 for x in rk) / len(rk):.0%} / {sum(x is not None and x <= 3 for x in rk) / len(rk):.0%}"
               if g and any(r["system"] == "S0" for r in rows) else "-")
        errs = sum(r.get("llm_errors", 0) for r in rows)
        body.append([name, f"{calls} ({calls / n:.2f})" + (f", 실패 {errs}" if errs else ""),
                     f"{sum(r['prompt_tokens'] for r in rows):,} / {sum(r['completion_tokens'] for r in rows):,}",
                     "{} / {}".format(*map(f0, lat(rows, "first_ms"))), "{} / {}".format(*map(f0, lat(rows, "turn_ms"))),
                     f"{sum(r['wrong_highlights'] for r in rows) / n:.2f}",
                     sum(r["unconfirmed_destructive_clicks"] for r in rows), top])
    return table(head, body)


def paired(a: list[dict], b: list[dict], canonical_only: bool = False) -> dict:
    ka = {(r["task"], r["variant"]): r["success"] for r in a if not canonical_only or r["variant"] == "canonical"}
    kb = {(r["task"], r["variant"]): r["success"] for r in b if not canonical_only or r["variant"] == "canonical"}
    keys = sorted(set(ka) & set(kb))
    oa = sum(ka[k] and not kb[k] for k in keys)
    ob = sum(kb[k] and not ka[k] for k in keys)
    return {"n": len(keys), "both": sum(ka[k] and kb[k] for k in keys), "only_a": oa, "only_b": ob,
            "p": mcnemar_exact(oa, ob)}


def fmt_p(p: float) -> str:
    return "<0.0001" if p < 1e-4 else f"{p:.4f}"


def paired_table(runs: dict, ref: str) -> str:
    head = ["변형 A", f"기준 B = {ref}", "짝 n (에피소드 / 과제)", "에피소드: A만 / B만 (p)", "canonical 과제: A만 / B만 (p)"]
    body = []
    for name, rows in runs.items():
        if name == ref:
            continue
        e, c = paired(rows, runs[ref]), paired(rows, runs[ref], True)
        body.append([name, ref, f"{e['n']} / {c['n']}", f"{e['only_a']} / {e['only_b']} (p={fmt_p(e['p'])})",
                     f"{c['only_a']} / {c['only_b']} (p={fmt_p(c['p'])})"])
    return table(head, body)


def episode_sig(r: dict) -> tuple:
    """반복 비교용 에피소드 결과 요약: 끝난 이유, 행동 수, 테두리 수, 오답 테두리, 확인 요청 수."""
    return (r["success"], r["end"], r["actions"], r["highlights"], r["wrong_highlights"], r["confirm_requests"])


def sd(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) if len(xs) > 1 else 0.0


def determinism_table(runs: dict, groups: dict[str, list[str]]) -> str:
    head = ["설정", "반복", "성공률 (반복별)", "평균 ± sd", "성공이 바뀐 에피소드", "결과 요약이 바뀐 에피소드",
            "LLM 호출 (반복별)", "첫 안내 p50 (반복별) ms", "첫 안내 p95 (반복별) ms"]
    body = []
    for g, names in groups.items():
        reps = [runs[n] for n in names if n in runs]
        if not reps:
            continue
        idx = [{(r["task"], r["variant"]): r for r in rows} for rows in reps]
        keys = sorted(set.intersection(*(set(i) for i in idx)))
        flips = sum(len({i[k]["success"] for i in idx}) > 1 for k in keys)
        diffs = sum(len({episode_sig(i[k]) for i in idx}) > 1 for k in keys)
        rates = [sum(i[k]["success"] for k in keys) / len(keys) for i in idx]
        body.append([g, len(reps), " / ".join(f"{x:.1%}" for x in rates),
                     f"{sum(rates) / len(rates):.1%} ± {sd(rates) * 100:.1f}%p",
                     f"{flips}/{len(keys)}", f"{diffs}/{len(keys)}",
                     " / ".join(str(sum(r["llm_calls"] for r in rows)) for rows in reps),
                     " / ".join(f0(lat(rows, "first_ms")[0]) for rows in reps),
                     " / ".join(f0(lat(rows, "first_ms")[1]) for rows in reps)])
    return table(head, body)


def failure_kind(r: dict) -> str | None:
    """실패 에피소드 분류(docs/eval.md §7과 같은 순서): 끝난 이유 + S0 검색 순위로만 정한다."""
    if r["success"]:
        return None
    if r["expected"] == "unreachable":
        return "unreachable인데 안내(오탐)"
    if r.get("covered_highlights"):
        return "위젯 막대 가림"
    if r["unconfirmed_destructive_clicks"] or r["end"] == "irreversible_without_confirm":
        return "확인 없는 위험 클릭"
    if r["system"] != "S0":
        return f"기타({r['end']})"
    if not r.get("has_map_gold"):
        return "지도에 정답 없음"
    rk = r.get("retrieval_rank")
    if rk is None:
        return "후보 0개/거절 -> not_found" if r["end"] == "not_found" else "정답이 후보에 없음"
    return "정답이 후보에 있지만 1위 아님" if rk > 1 else f"검색 1위 맞음, 그 뒤 실패({r['end']})"


def failure_table(runs: dict) -> str:
    cs = {n: Counter(filter(None, map(failure_kind, rows))) for n, rows in runs.items()}
    kinds = sorted({k for c in cs.values() for k in c}, key=lambda k: -sum(c[k] for c in cs.values()))
    return table(["변형", "실패", *kinds], [[n, sum(c.values()), *(c.get(k, 0) for k in kinds)] for n, c in cs.items()])


def end_table(runs: dict) -> str:
    ends = sorted({r["end"] for rows in runs.values() for r in rows})
    head = ["변형", *ends]
    return table(head, [[n, *(Counter(r["end"] for r in rows).get(e, 0) for e in ends)] for n, rows in runs.items()])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--split", default=None)
    ap.add_argument("--mode", default="stop")
    ap.add_argument("--ref", default=None)
    ap.add_argument("--repeats", action="append", default=[], help='"이름=실행1,실행2,실행3"')
    ap.add_argument("--out", default=None)
    ap.add_argument("--failures", action="store_true", help="실패 분류 표(§7 분류)")
    a = ap.parse_args(argv)
    runs = load_runs(a.dirs, a.split, a.mode)
    parts = [f"# 변형 비교 (split={a.split or 'all'}, mode={a.mode})\n", f"실행: {', '.join(f'{k} ({len(v)})' for k, v in runs.items())}\n",
             "## 성공률 (Wilson 95%)\n", success_table(runs), "\n## 비용 / 지연 / 안전\n", cost_table(runs),
             "\n## 끝난 이유\n", end_table(runs)]
    if a.failures:
        parts += ["\n## 실패 분류\n", failure_table(runs)]
    if a.ref and a.ref in runs:
        parts += ["\n## 짝 비교 (McNemar exact)\n", paired_table(runs, a.ref)]
    groups = {g.split("=", 1)[0]: g.split("=", 1)[1].split(",") for g in a.repeats}
    if groups:
        parts += ["\n## 반복 간 결정성\n", determinism_table(runs, groups)]
    md = "\n".join(parts) + "\n"
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
