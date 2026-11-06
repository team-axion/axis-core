"""docs/labeler-v1.md 표 만들기(저장된 결과만 읽음, LLM 0회).

    python -m eval.label.heavy_tables > eval/label/results/heavy_tables.md

임베딩 문턱은 사전 등록 규칙(decisions-log labeler-v1 7)으로 dev에서 고른다: 같은 라벨의 BM25 base보다 부정 오탐이 크지 않은 문턱 중
dev top1 최대, 없으면 가장 높은 문턱. 고른 문턱의 held-out 값을 함께 낸다(held-out으로는 고르지 않음).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

RES = Path(__file__).resolve().parent / "results"
LABEL_ORDER = ["none", "heuristic", "llm-v0", "heavy", "heavy-noinputs", "heavy-noverify", "heavy-nosummary", "heavy-norequest",
               "heavy-noaction", "heavy-noen", "heavy-requestonly", "manual", "heur+llm-v0", "heur+heavy", "heur+manual",
               "heur+manual+heavy"]


def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def pick_threshold(dev: dict, family: str, base_fp: float) -> str | None:
    """family 예: 'hybrid-e5-large', 'hybrid-e5-large+mf-sum' -> 고른 설정 이름."""
    pat = re.compile("^" + re.escape(family).replace("@", "") .replace(r"\+mf\-sum", "") + r"@([0-9.]+)" +
                     (r"\+mf-sum$" if family.endswith("+mf-sum") else "$"))
    cands = [(n, m) for n, m in dev.items() if pat.match(n)]
    if not cands:
        return None
    ok = [(n, m) for n, m in cands if (m.get("neg_false_hit") or 0) <= base_fp + 1e-9]
    if ok:
        return max(ok, key=lambda nm: (nm[1]["top1"], float(pat.match(nm[0]).group(1))))[0]
    return max(cands, key=lambda nm: float(pat.match(nm[0]).group(1)))[0]


def pick_e2e(d: dict, lab: str = "heur+heavy") -> str:
    """사전 등록 규칙 9: dev에서 lab의 LLM 0회 설정 중 base 대비 top1 짝 차이가 가장 크고 그 하한 > 0이면 그 이름, 아니면 'base'.
    임베딩 설정은 규칙 7로 고른 문턱만 후보."""
    dev = d["search"].get("dev", {}).get(lab, {})
    base_fp = d["label"]["dev"][lab]["base"].get("neg_false_hit") or 0
    cands = [n for n in ("mf-sum", "mf-req", "mf-max", "neg") if n in dev]
    cands += [n for fam in ("dense-minilm", "hybrid-minilm", "dense-e5-large", "hybrid-e5-large")
              if (n := pick_threshold(dev, fam, base_fp))]
    best, best_lo = "base", 0.0
    for n in cands:
        diff = d["diffs"].get("dev", {}).get(f"{lab}: {n} - base")
        if diff and diff["top1"]["ci"][0] > best_lo:
            best, best_lo = n, diff["top1"]["ci"][0]
    return best


def main() -> int:
    import sys
    d = json.loads((RES / "heavy.json").read_text(encoding="utf-8"))
    if "--pick-e2e" in sys.argv:
        print(pick_e2e(d))
        return 0
    out = []
    for which in ("dev", "heldout"):
        lab = d["label"].get(which, {})
        out += [f"### 라벨 설정, 검색 base ({which})", "",
                "| 설정 | top1 [95%] | top3 | MRR | 후보 0 | 부정 오탐 |", "|---|---|---|---|---|---|"]
        for n in [x for x in LABEL_ORDER if x in lab] + [x for x in lab if x not in LABEL_ORDER]:
            m = lab[n]["base"]
            out.append(f"| {n} | {f3(m['top1'])} [{m['top1_ci'][0]}, {m['top1_ci'][1]}] | {f3(m['top3'])} | {f3(m['mrr'])} | "
                       f"{m['zero_cand']}/{m['n']} | {m.get('neg_false_hit')} |")
        out.append("")
    families = ["dense-minilm", "hybrid-minilm", "hybrid-minilm+mf-sum", "dense-e5-large", "hybrid-e5-large", "hybrid-e5-large+mf-sum"]
    out += ["### 검색 설정 (임베딩 문턱은 dev에서 고름, held-out은 같은 문턱)", "",
            "| 라벨 | 검색 | dev top1 | dev 부정 오탐 | held-out top1 [95%] | held-out top3 | held-out MRR | held-out 후보 0 | held-out 부정 오탐 | LLM/질의 |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    chosen = {}
    for lab in d["search"].get("dev", {}):
        dev, ho = d["search"]["dev"][lab], d["search"].get("heldout", {}).get(lab, {})
        base_dev = d["label"]["dev"][lab]["base"]
        names = ["base"] + [n for n in ("mf-sum", "mf-req", "mf-max", "neg") if n in dev]
        for fam in families:
            n = pick_threshold(dev, fam, base_dev.get("neg_false_hit") or 0)
            if n:
                names.append(n)
                chosen.setdefault(lab, {})[fam] = n
        names += [n for n in ("rerank-reject", "rerank-reject-v1", "global") if n in dev]
        for n in names:
            md = base_dev if n == "base" else dev[n]
            mh = d["label"]["heldout"][lab]["base"] if n == "base" else ho.get(n)
            if not mh:
                continue
            out.append(f"| {lab} | {n} | {f3(md['top1'])} | {md.get('neg_false_hit')} | {f3(mh['top1'])} [{mh['top1_ci'][0]}, "
                       f"{mh['top1_ci'][1]}] | {f3(mh['top3'])} | {f3(mh['mrr'])} | {mh['zero_cand']}/{mh['n']} | "
                       f"{mh.get('neg_false_hit')} | {mh['llm_calls_per_q']} |")
    out += ["", "### 짝지은 차이 (top1, 같은 질의, 부트스트랩 95%)", ""]
    for which in ("dev", "heldout"):
        for k, v in d["diffs"].get(which, {}).items():
            fam_ok = ":" not in k or any(k.split(": ")[1].startswith(c + " ") for c in
                                         ["mf-sum", "mf-req", "mf-max", "neg", "rerank-reject", "rerank-reject-v1", "global"]
                                         + [n for c in chosen.values() for n in c.values()])
            if fam_ok:
                t = v["top1"]
                out.append(f"- {which} {k}: {t['diff']:+.3f} [{t['ci'][0]:+.3f}, {t['ci'][1]:+.3f}]")
    rp = RES / "realsite_heavy.json"
    if rp.exists():
        r = json.loads(rp.read_text(encoding="utf-8"))["summary"]
        out += ["", "### 실사이트 목표 검색 (204 요청, 정답 있는 151 / 도달 불가 42)", "",
                "| 시스템 | top1 [Wilson] | top3 | MRR | 후보 0 | 1위 오답 | 도달 불가에 후보 | LLM 호출 | 기존 실행과 같은 후보 |",
                "|---|---|---|---|---|---|---|---|---|"]
        for n, m in r.items():
            out.append(f"| {n} | {f3(m['top1'])} [{m['top1_wilson'][0]}, {m['top1_wilson'][1]}] | {f3(m['top3'])} | {f3(m['mrr'])} | "
                       f"{m['zero_cand']}/{m['n']} | {m['wrong_top1']} | {m['unreach_fp']}/{m['n_unreach']} | {m['llm_calls']} | "
                       f"{m['same_as_run'][0]}/{m['same_as_run'][1]} |")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
