"""지도 완전성 후속(docs/map-completeness.md §9): `--word-templates` 플래그를 픽스처 4곳에서 사전 등록대로 잰다.

    python -m eval.completeness2_runs build [--jobs 3]   # 4곳 × {base, mv-off, wt-split, wt-verify} = 16 빌드 (eval/scratch/completeness2/)
    python -m eval.completeness2_runs score              # 정답 대비 → results/map-completeness-2/{<variant>/<site>.json, headline.json, checks.json, summary.md}

빌드/채점 코드는 eval/completeness_runs.py, eval/completeness_gold.py 그대로(출력 위치만 다름). 크롤 0(로컬 픽스처), LLM 0.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import completeness_runs as CR  # noqa: E402

SCRATCH = ROOT / "eval" / "scratch" / "completeness2"
RESULTS = ROOT / "results" / "map-completeness-2"
OLD = ROOT / "results" / "map-completeness" / "fixtures"
VARIANTS = {"base": {}, "mv-off": {"min_vary": 1000}, "wt-split": {"--word-templates": "split"},
            "wt-verify": {"--word-templates": "verify"}}
MAIN = ("goal_reachable", "path_valid", "triple_recall_core", "doc_loads")
AUX = ("goal_in_map", "state_recall_core", "over_merge", "states")


def cmd_build(a) -> int:
    CR.SCRATCH = SCRATCH            # build_one/vdir_of/trace_of가 모듈 전역을 읽음
    jobs = [(s, v, VARIANTS[v]) for s in CR.SITES for v in VARIANTS]
    with ThreadPoolExecutor(a.jobs) as ex:
        log = list(ex.map(lambda j: CR.build_one(*j), jobs))
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "builds.jsonl").open("a", encoding="utf-8") as f:
        for r in log:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0 if all(r.get("skipped") or r["rc"] == 0 for r in log) else 1


def _d(a, b):
    """a − b, 둘 중 하나가 None(분모 0인 비율)이면 None."""
    return None if a is None or b is None else a - b


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def cmd_score(a) -> int:
    from eval import completeness_gold as CG
    from eval.completeness_realsite import stability
    CR.SCRATCH = SCRATCH
    heads, checks = [], {"base_reproduces_committed": [], "split_equals_mvoff": [], "builds": []}
    for v in VARIANTS:
        for s in CR.SITES:
            vd = CR.vdir_of(v, s)
            if vd is None:
                print(f"missing build {v}/{s}", file=sys.stderr)
                return 1
            r = CG.completeness(vd, s, a.boot)
            r["variant"] = v
            bm = json.loads((vd / "build_metrics.json").read_text())
            r["word_template_counters"] = {k: v2 for k, v2 in (bm.get("counters") or {}).items() if k.startswith("word_template")}
            p = RESULTS / v / f"{s}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
            h = CG.headline(r) | {"word_template_counters": r["word_template_counters"]}
            heads.append(h)
            print(json.dumps({k: h[k] for k in ("variant", "site", *MAIN, *AUX)}, ensure_ascii=False), flush=True)
    by = {(h["variant"], h["site"]): h for h in heads}
    # 확인 (i): 새 base = 커밋된 base(§2.1)
    for s in CR.SITES:
        old = CG.headline({**json.loads((OLD / "base" / f"{s}.json").read_text()), "variant": "base"})
        keys = (*MAIN, *AUX)
        diff = {k: [old[k], by[("base", s)][k]] for k in keys if old[k] != by[("base", s)][k]}
        checks["base_reproduces_committed"].append({"site": s, "same": not diff, "diff": diff})
    # 확인 (ii): wt-split = mv-off (같은 지도)
    for s in CR.SITES:
        st = stability(CR.vdir_of("mv-off", s), CR.vdir_of("wt-split", s), "wt-split vs mv-off")
        checks["split_equals_mvoff"].append({"site": s, "state_key_jaccard": st["state_key_jaccard"],
                                             "action_key_jaccard": st["action_key_jaccard"],
                                             "id_state_jaccard": st["id_state_jaccard"], "id_action_jaccard": st["id_action_jaccard"]})
    # 확인 (iii): rc 0, 위험 요청 0 (이번 빌드 기록의 마지막 줄들)
    seen = {}
    for line in (RESULTS / "builds.jsonl").read_text().splitlines():
        r = json.loads(line)
        if not r.get("skipped"):
            seen[(r["variant"], r["site"])] = r
    checks["builds"] = [{"variant": v, "site": s, "rc": r["rc"], "dangerous_hits": r["dangerous_hits"], "wall_s": r["wall_s"]}
                        for (v, s), r in sorted(seen.items())]
    (RESULTS / "headline.json").write_text(json.dumps(heads, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    checks["checks_pass"] = checks_pass(checks)
    (RESULTS / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (RESULTS / "summary.md").write_text(summary(by, checks), encoding="utf-8")
    print((RESULTS / "summary.md").read_text())
    return 0 if checks["checks_pass"] else 1


def decide(by: dict) -> dict:
    """사전 등록 규칙(§9.2): 경로 유효 평균 이득 > 0 이고 어떤 픽스처에서도 목표 도달이 안 떨어짐.
    둘 다 되면 경로 유효 이득 차이 ≤ 0.02 → 문서 로드 적은 쪽, 아니면 이득 큰 쪽."""
    out = {}
    for v in ("wt-split", "wt-verify"):
        d_path = _mean([_d(by[(v, s)]["path_valid"], by[("base", s)]["path_valid"]) for s in CR.SITES])
        d_load = sum((by[(v, s)]["doc_loads"] or 0) - (by[("base", s)]["doc_loads"] or 0) for s in CR.SITES)
        drops = [s for s in CR.SITES if (_d(by[(v, s)]["goal_reachable"], by[("base", s)]["goal_reachable"]) or 0) < 0]
        out[v] = {"d_path_valid_mean": d_path, "d_doc_loads_sum": d_load, "goal_reach_drops": drops,
                  "qualifies": d_path is not None and d_path > 0 and not drops}
    q = [v for v in out if out[v]["qualifies"]]
    if not q:
        pick = None
    elif len(q) == 1:
        pick = q[0]
    else:
        a, b = q
        if abs(out[a]["d_path_valid_mean"] - out[b]["d_path_valid_mean"]) <= 0.02:
            pick = min(q, key=lambda v: out[v]["d_doc_loads_sum"])
        else:
            pick = max(q, key=lambda v: out[v]["d_path_valid_mean"])
    return {"candidates": out, "pick": pick}


def checks_pass(checks: dict) -> bool:
    return (all(r["same"] for r in checks["base_reproduces_committed"])
            and all(r["state_key_jaccard"] == 1.0 and r["action_key_jaccard"] == 1.0 for r in checks["split_equals_mvoff"])
            and all(r["rc"] == 0 and r["dangerous_hits"] == 0 for r in checks["builds"]) and len(checks["builds"]) == 16)


def summary(by: dict, checks: dict) -> str:
    def f(x):
        return "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))
    L = ["# map-completeness-2: `--word-templates` 픽스처 재측정 (자동 생성, eval/completeness2_runs.py)", "",
         "목표 도달 / 경로 유효 / core 간선R / core 상태R / 과병합 (상태 수, 문서 로드)", "",
         "| 설정 | " + " | ".join(CR.SITES) + " | 평균 (도달 / 경로 / 간선R), 로드 합 |", "|---|" + "---|" * (len(CR.SITES) + 1)]
    for v in VARIANTS:
        cells = []
        for s in CR.SITES:
            h = by[(v, s)]
            cells.append(f"{f(h['goal_reachable'])} / {f(h['path_valid'])} / {f(h['triple_recall_core'])} / "
                         f"{f(h['state_recall_core'])} / {f(h['over_merge'])} ({h['states']}, {h['doc_loads']})")
        m = [_mean([by[(v, s)][k] for s in CR.SITES]) for k in ("goal_reachable", "path_valid", "triple_recall_core")]
        cells.append(f"{f(m[0])} / {f(m[1])} / {f(m[2])}, {sum(by[(v, s)]['doc_loads'] for s in CR.SITES)}")
        L.append(f"| {v} | " + " | ".join(cells) + " |")
    L += ["", "base 대비 (평균 Δ: 도달 / 경로 / 간선R, 로드 합 Δ)", ""]
    for v in ("mv-off", "wt-split", "wt-verify"):
        d = [_mean([_d(by[(v, s)][k], by[("base", s)][k]) for s in CR.SITES]) for k in ("goal_reachable", "path_valid", "triple_recall_core")]
        dl = sum((by[(v, s)]["doc_loads"] or 0) - (by[("base", s)]["doc_loads"] or 0) for s in CR.SITES)
        L.append(f"- {v}: " + " / ".join("-" if x is None else f"{x:+.3f}" for x in d) + f", 로드 {dl:+d}")
    L += ["", "verify 카운터(열어 본 두 번째 인스턴스 / 갈라짐 / 같은 상태 키(폼 칸 서명) / 그 밖 / 열기 실패):", ""]
    for s in CR.SITES:
        c = by[("wt-verify", s)]["word_template_counters"]
        L.append(f"- {s}: " + " / ".join(str(c.get(f"word_template_{k}", 0)) for k in ("probes", "split", "confirmed", "other", "probe_failed")))
    dec = decide(by)
    ok = checks_pass(checks)
    L += ["", f"확인 (i)-(iii) 통과: **{ok}**" + ("" if ok else " — 사전 등록대로 아래 숫자를 결과로 쓰지 않음"), "",
          "## 사전 등록 규칙 결과", "", "```", json.dumps(dec, ensure_ascii=False, indent=1), "```", "",
          "## 확인", "", "```", json.dumps(checks, ensure_ascii=False, indent=1), "```", ""]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--jobs", type=int, default=3)
    sc = sub.add_parser("score")
    sc.add_argument("--boot", type=int, default=1000)
    a = ap.parse_args(argv)
    return cmd_build(a) if a.cmd == "build" else cmd_score(a)


if __name__ == "__main__":
    sys.exit(main())
