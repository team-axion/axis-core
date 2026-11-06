"""지도 완전성 실험 묶음 (docs/map-completeness.md). 지도는 eval/scratch/completeness/(git 무시), 결과는 results/map-completeness/.

    python -m eval.completeness_runs build [--sites ...] [--variants base,d1,...] [--jobs 3]   # 픽스처 설정별 빌드 + 발견 기록
    python -m eval.completeness_runs fixtures                                                 # 정답 대비 완전성 표(LLM 0)
    python -m eval.completeness_runs realsite [--fetch]                                       # 실사이트 추정치(지도만 + 선택 HTML 받기)
    python -m eval.completeness_runs report                                                   # results/map-completeness/summary.md

build: 픽스처마다 서버를 띄우고 이 체크아웃의 빌더로 설정별 지도를 만든다(eval.completeness_build 감싸개, 빌더 코드 안 바꿈).
  변형 = 평가 지도 설정(graph-accuracy 기본과 같음: depth 2/3, loads 3, 문턱 0.8, --explore-search) 대비 하나만 바꿈.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCRATCH = ROOT / "eval" / "scratch" / "completeness"
RESULTS = ROOT / "results" / "map-completeness"
PY = sys.executable
SITES = ("mini-admin", "shop-site", "saesol-gov", "riverside-lib")
BASE_DEPTH = {"mini-admin": 2, "shop-site": 2, "saesol-gov": 3, "riverside-lib": 3}
# 실사이트 파이프라인 빌더 인자(maps/*/pipeline.json)에서 예의 장치(delay/robots/쿠키 정규식)만 뺀 것
RS_BUDGET = {"--depth": 2, "--max-states": 20, "--max-clicks": 45, "--loads": 2, "--stability-threshold": 1.0,
             "--max-page-loads": 110, "--max-hovers": 4}


def variants(site: str) -> dict[str, dict]:
    """변형 이름 -> 빌더 인자 덮어쓰기(+ min_vary, safe_forms, replace=True면 기본 인자 대신)."""
    d = BASE_DEPTH[site]
    return {"base": {}, "base-r2": {}, "d1": {"--depth": 1}, f"d{d + 1}": {"--depth": d + 1},
            "loads1": {"--loads": 1}, "pl20": {"--max-page-loads": 20}, "pl40": {"--max-page-loads": 40},
            "pl80": {"--max-page-loads": 80}, "mv-off": {"min_vary": 1000}, "sf": {"safe_forms": True},
            "sf+mv-off": {"safe_forms": True, "min_vary": 1000}, "rs-budget": {**RS_BUDGET, "replace": True}}


def fixture(site: str):
    from eval.graphgold.check import fixture_module
    return fixture_module(site)


def vdir_of(variant: str, site: str) -> Path | None:
    from axis.build._paths import models as M
    sd = SCRATCH / variant / site
    return M.resolve_active(sd) if (sd / "ACTIVE").exists() else None


def trace_of(variant: str, site: str) -> Path:
    return SCRATCH / variant / f"{site}.trace.json"


def build_one(site: str, variant: str, spec: dict) -> dict:
    out = SCRATCH / variant
    if vdir_of(variant, site):
        return {"site": site, "variant": variant, "skipped": True}
    if spec.get("replace"):
        args = {"--explore-search": None, "--delay-ms": 0}
    else:
        args = {"--depth": BASE_DEPTH[site], "--loads": 3, "--stability-threshold": 0.8, "--delay-ms": 0,
                "--explore-search": None}
    args |= {k: v for k, v in spec.items() if k.startswith("--")}
    if spec.get("safe_forms"):
        args["--safe-forms"] = None
    srv, origin = fixture(site).serve()
    cmd = [PY, "-m", "eval.completeness_build", "--trace", str(trace_of(variant, site)),
           "--min-vary", str(spec.get("min_vary", 3)), "--",
           "--url", origin + "/", "--site", site, "--out", str(out), "--activate", "--quiet"]
    for k, v in args.items():
        cmd += [k] + ([] if v is None else [str(v)])
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        hits = getattr(fixture(site), "dangerous_hits", lambda s: [])(srv)
    finally:
        srv.shutdown()
    r = {"site": site, "variant": variant, "rc": p.returncode, "wall_s": round(time.time() - t0, 1),
         "dangerous_hits": len(hits), "args": cmd[cmd.index("--url"):],
         "tail": p.stdout.strip().splitlines()[-1:] if p.stdout else p.stderr[-300:]}
    print(json.dumps(r, ensure_ascii=False), flush=True)
    return r


def cmd_build(a) -> int:
    jobs = []
    for site in a.sites.split(","):
        vs = variants(site)
        for n in (a.variants.split(",") if a.variants else vs):
            if n in vs:
                jobs.append((site, n, vs[n]))
    with ThreadPoolExecutor(a.jobs) as ex:
        log = list(ex.map(lambda j: build_one(*j), jobs))
    p = RESULTS / "builds.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        for r in log:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0 if all(r.get("skipped") or r["rc"] == 0 for r in log) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--sites", default=",".join(SITES))
    b.add_argument("--variants", default="")
    b.add_argument("--jobs", type=int, default=3)
    fx = sub.add_parser("fixtures")
    fx.add_argument("--boot", type=int, default=1000)
    rs = sub.add_parser("realsite")
    rs.add_argument("--fetch", action="store_true", help="HTML만 예의 있게 받기(사이트당 상한, docs §3)")
    sub.add_parser("report")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        return cmd_build(a)
    if a.cmd == "fixtures":
        from eval import completeness_gold as CG
        return CG.run_all(a.boot)
    if a.cmd == "realsite":
        from eval import completeness_realsite as CR
        return CR.run_all(fetch=a.fetch)
    from eval import completeness_report as REP
    return REP.main()


if __name__ == "__main__":
    sys.exit(main())
