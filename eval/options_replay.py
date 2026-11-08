"""design-v2 1단계 오프라인 재생(LLM 0): 기준 B0 실행의 고른 목표에 닫힌 선택지 대조(C)만 다시 건다. docs/design-v2-step1.md §3

    PYTHONPATH=. python -m eval.options_replay --splits fresh2,fresh3 --out results/design-v2-step1/replay

입력(읽기만): feat/abstain-ideas 작업 공간의 에피소드 기록(`eval/scratch/abstain/episodes/<split>__B0-F-guard.jsonl`, 요청문 + 그 실행
LLM 캐시로 다시 만든 고른 목표 pick_key), 같은 지도(`eval/scratch/bt/F-guard`, builder-templates 작업 공간), abstain 해부
(`results/abstain/episodes.csv`, arg 20). 결과: 걸린 에피소드 목록 + 재생 성공(걸리면 '못 찾음' = unreachable만 성공).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

from axis.serve import options
from axis.serve.store import load_site
from eval.stats import cluster_test, fmt_cluster

WT = Path(os.environ.get("AXIS_WT", Path.home() / ".paseo" / "worktrees" / "0galzdph"))
ABSTAIN = WT / "abstain-ideas"
MAPS = Path(os.environ.get("AXIS_BT_MAPS", WT / "builder-templates" / "eval" / "scratch" / "bt" / "F-guard"))
SYS = "B0-F-guard"
NC = ("reachable", "needs-confirmation")


def goal_of(e: dict):
    """그 에피소드에서 서버 1위 후보 = LLM이 고른 줄(pick ≥ 1), LLM 실패(pick None)면 어휘 1위, 0이면 없음."""
    k = e.get("pick_key") if e.get("pick") else (e.get("top_key") if e.get("pick") is None else None)
    return {"state_id": k[0], "action_id": k[1]} if k else None


def arg20() -> set:
    p = ABSTAIN / "results" / "abstain" / "episodes.csv"
    return {(r["task"], r["variant"]) for r in csv.DictReader(p.open(encoding="utf-8")) if r["sys"] == SYS and r["sub"] == "arg"}


def replay(split: str, sms: dict) -> list[dict]:
    p = ABSTAIN / "eval" / "scratch" / "abstain" / "episodes" / f"{split}__{SYS}.jsonl"
    out = []
    for e in map(json.loads, p.read_text(encoding="utf-8").splitlines()):
        g = goal_of(e)
        info = options.check(sms[e["site"]], e["request"], g) if g else None
        fired = info is not None
        out.append({"split": split, "task": e["task"], "variant": e["variant"], "site": e["site"], "expected": e["expected"],
                    "request": e["request"], "base_success": bool(e["success"]), "pick": e.get("pick"),
                    "goal": g, "fired": fired, "info": info,
                    "replay_success": (e["expected"] == "unreachable") if fired else bool(e["success"])})
    return out


def summarize(rows: list[dict], a20: set) -> dict:
    def cnt(f):
        return sum(1 for r in rows if f(r))
    base = {(r["task"], r["variant"]): int(r["base_success"]) for r in rows}
    rep = {(r["task"], r["variant"]): int(r["replay_success"]) for r in rows}
    nc = [r for r in rows if r["expected"] in NC]
    un = [r for r in rows if r["expected"] == "unreachable"]
    s = {"episodes": len(rows), "fired": cnt(lambda r: r["fired"]),
         "fired_by_expected": {x: cnt(lambda r, x=x: r["fired"] and r["expected"] == x) for x in ("reachable", "needs-confirmation", "unreachable")},
         "fired_on_base_success_nc": cnt(lambda r: r["fired"] and r["expected"] in NC and r["base_success"]),
         "fired_on_base_fail_nc": cnt(lambda r: r["fired"] and r["expected"] in NC and not r["base_success"]),
         "unreach_gain": cnt(lambda r: r["fired"] and r["expected"] == "unreachable" and not r["base_success"]),
         "base": {"nc": f"{sum(r['base_success'] for r in nc)}/{len(nc)}", "unreach": f"{sum(r['base_success'] for r in un)}/{len(un)}",
                  "all": f"{sum(r['base_success'] for r in rows)}/{len(rows)}"},
         "replay": {"nc": f"{sum(r['replay_success'] for r in nc)}/{len(nc)}", "unreach": f"{sum(r['replay_success'] for r in un)}/{len(un)}",
                    "all": f"{sum(r['replay_success'] for r in rows)}/{len(rows)}"}}
    keep = {k for k in base if any(r["expected"] in NC for r in rows if (r["task"], r["variant"]) == k)}
    s["M1_nc"] = fmt_cluster(cluster_test({k: rep[k] for k in keep}, {k: base[k] for k in keep}))
    ku = set(base) - keep
    s["M2_unreach"] = fmt_cluster(cluster_test({k: rep[k] for k in ku}, {k: base[k] for k in ku}))
    s["M3_all"] = fmt_cluster(cluster_test(rep, base))
    in20 = [r for r in rows if (r["task"], r["variant"]) in a20]
    if in20:
        s["arg20"] = {"n": len(in20), "fired": sum(r["fired"] for r in in20),
                      "fired_ids": [f"{r['task']}/{r['variant']}" for r in in20 if r["fired"]],
                      "not_fired_ids": [f"{r['task']}/{r['variant']}" for r in in20 if not r["fired"]]}
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--splits", default="fresh2,fresh3")
    ap.add_argument("--out", default="results/design-v2-step1/replay")
    ap.add_argument("--exclude-tasks", default="", help="쉼표 목록: 이 과제를 뺀 요약도 같이(fresh4 본 6과제)")
    a = ap.parse_args(argv)
    sms = {s: load_site(MAPS / s) for s in ("riverside-lib", "saesol-gov")}
    a20 = arg20()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    allrows, report = [], {}
    for split in a.splits.split(","):
        rows = replay(split, sms)
        allrows += rows
        report[split] = summarize(rows, a20)
        ex = {t for t in a.exclude_tasks.split(",") if t}
        if ex:
            report[split + "-minus-seen"] = summarize([r for r in rows if r["task"] not in ex], a20)
    if len(a.splits.split(",")) > 1:
        report["+".join(a.splits.split(","))] = summarize(allrows, a20)
    fired = [{k: r[k] for k in ("split", "task", "variant", "expected", "request", "base_success", "info")} for r in allrows if r["fired"]]
    tag = a.splits.replace(",", "+")
    (out / f"{tag}.json").write_text(json.dumps({"maps": str(MAPS), "source": str(ABSTAIN), "summary": report, "fired": fired},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in report.items():
        print(k, json.dumps({x: v[x] for x in v if x != "arg20"}, ensure_ascii=False))
        if "arg20" in v:
            print("  arg20", json.dumps(v["arg20"], ensure_ascii=False))
    for f in fired:
        i = f["info"]
        print(f"  FIRED {f['split']} {f['task']}/{f['variant']} {f['expected']} base={int(f['base_success'])} "
              f"{i['kind']} {i['slot']} value={i['value']!r} opts={i['options']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
