"""지도 정확도 실험 묶음 (docs/graph-accuracy.md). 지도는 eval/scratch/graphacc/(git 무시, 같은 명령이면 같은 지도), 결과는
results/graph-accuracy/.

    python -m eval.graphacc_runs build [--sites ...] [--variants base,d1,...] [--jobs 4] [--code-root DIR]
    python -m eval.graphacc_runs measure [--groups builds,eval,rq2] [--locators]
    python -m eval.graphacc_runs report

build: 픽스처마다 서버를 띄우고 빌더(지금 체크아웃의 axis/build, 또는 --code-root의 다른 체크아웃)로 설정별 지도를 만든다.
  변형 = 기본(평가 지도와 같은 설정) 대비 하나만 바꿈: 깊이, 안정성 로드/문턱, 문서 로드 상한(예산 곡선), 템플릿 형제 하한(합치기 규칙).
  feat/builder-v02 다시 재기: python -m eval.graphacc_runs build --code-root <v02 worktree> --tag v02 && ... measure --tag v02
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

SCRATCH = ROOT / "eval" / "scratch" / "graphacc"
RESULTS = ROOT / "results" / "graph-accuracy"
GOLD = ROOT / "eval" / "graphgold"
PY = sys.executable
SITES = ("mini-admin", "shop-site", "saesol-gov", "riverside-lib", "mini-admin-ko")
BASE_DEPTH = {"mini-admin": 2, "shop-site": 2, "mini-admin-ko": 2, "saesol-gov": 3, "riverside-lib": 3}


def variants(site: str) -> dict[str, dict]:
    """변형 이름 -> {args: 빌더 인자 덮어쓰기, min_vary}."""
    d = BASE_DEPTH[site]
    v = {"base": {}, "base-r2": {}}
    for k in (1, 2, 3, 4):
        if k != d:
            v[f"d{k}"] = {"--depth": k}
    v |= {"loads1": {"--loads": 1}, "loads5": {"--loads": 5},
          "loads5-thr0.6": {"--loads": 5, "--stability-threshold": 0.6},
          "loads5-thr1.0": {"--loads": 5, "--stability-threshold": 1.0}}
    for n in (20, 40, 80, 160):
        v[f"pl{n}"] = {"--max-page-loads": n}
    v["mv2"] = {"min_vary": 2}
    v["mv-off"] = {"min_vary": 1000}
    return v


def fixture(site: str):
    from eval.graphgold.check import fixture_module
    return fixture_module(site)


def map_root(tag: str, variant: str) -> Path:
    return SCRATCH / tag / variant


def build_one(site: str, variant: str, spec: dict, tag: str, code_root: Path) -> dict:
    out = map_root(tag, variant)
    site_dir = out / site
    if (site_dir / "ACTIVE").exists():
        return {"site": site, "variant": variant, "skipped": True}
    args = {"--depth": BASE_DEPTH[site], "--loads": 3, "--stability-threshold": 0.8, "--delay-ms": 0}
    args |= {k: v for k, v in spec.items() if k.startswith("--")}
    srv, origin = fixture(site).serve()
    cmd = [PY, str(ROOT / "eval" / "graphacc_build.py"), "--min-vary", str(spec.get("min_vary", 3)), "--",
           "--url", origin + "/", "--site", site, "--out", str(out), "--explore-search", "--activate", "--quiet"]
    for k, v in args.items():
        cmd += [k, str(v)]
    env = {**os.environ, "AXIS_CODE_ROOT": str(code_root)}
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=code_root, env=env, capture_output=True, text=True)
        hits = getattr(fixture(site), "dangerous_hits", lambda s: [])(srv)
    finally:
        srv.shutdown()
    r = {"site": site, "variant": variant, "rc": p.returncode, "wall_s": round(time.time() - t0, 1),
         "dangerous_hits": len(hits), "code_root": str(code_root),
         "tail": p.stdout.strip().splitlines()[-1:] if p.stdout else p.stderr[-300:]}
    print(json.dumps(r, ensure_ascii=False), flush=True)
    return r


def cmd_build(a):
    code_root = Path(a.code_root).resolve() if a.code_root else ROOT
    jobs = []
    for site in a.sites.split(","):
        vs = variants(site)
        names = [n for n in (a.variants.split(",") if a.variants else vs) if n in vs]
        if site == "mini-admin-ko" and not a.variants:
            names = ["base"]
        jobs.append((site, names))
    log = []

    def run_site(site, names):
        return [build_one(site, n, variants(site)[n], a.tag, code_root) for n in names]

    with ThreadPoolExecutor(a.jobs) as ex:
        for res in ex.map(lambda j: run_site(*j), jobs):
            log += res
    p = RESULTS / f"builds-{a.tag}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        for r in log:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ───────────── 재기 ─────────────
def gold_of(site: str) -> dict:
    return json.loads((GOLD / f"{site}.json").read_text(encoding="utf-8"))


def measure_one(vdir: Path, site: str, out: Path, locators: bool = False, locator_sample: int = 0) -> dict:
    from eval import graph_accuracy as GA
    from axis.build._paths import models as M
    if (vdir / "ACTIVE").exists():
        vdir = M.resolve_active(vdir)
    r = GA.evaluate(vdir, gold_of(site), GA.load_tasks_for(site), boot=1000)
    if locators:
        from eval.graph_locators import locator_validity
        r["locators"] = locator_validity(r["_match"], site, sample=locator_sample)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(GA.to_jsonable(r), ensure_ascii=False, indent=1, default=list) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(GA.markdown(r), encoding="utf-8")
    return r


def eval_maps() -> dict:
    """평가(RQ1/RQ2/fresh)에 실제로 쓴 지도(eval/env.py MAP_DIRS의 ACTIVE)."""
    from eval.env import MAP_DIRS
    return {s: MAP_DIRS[s] for s in SITES if s in MAP_DIRS}


def cmd_measure(a):
    groups = a.groups.split(",")
    sites = [s for s in a.sites.split(",") if (GOLD / f"{s}.json").exists()]
    runs = RESULTS / "runs" / a.tag
    if "eval" in groups:
        for site, d in eval_maps().items():
            if site in sites:
                measure_one(Path(d), site, runs / "eval" / f"{site}.json", a.locators, a.locator_sample)
                print("eval", site, flush=True)
    if "builds" in groups:
        for site in sites:
            for v in variants(site):
                d = map_root(a.tag, v) / site
                if (d / "ACTIVE").exists():
                    loc = a.locators and v == "base"
                    measure_one(d, site, runs / "builds" / v / f"{site}.json", loc, a.locator_sample)
                    print("builds", v, site, flush=True)
    if "rq2" in groups:
        cmd_rq2(a)


def cmd_rq2(a):
    """RQ2 노이즈 지도(eval/variants.py, seed 고정 = results/rq2와 같은 지도)를 다시 만들고 정확도를 잰다."""
    from eval import rq2 as RQ
    from eval import variants as VAR
    runs = RESULTS / "runs" / a.tag / "rq2"
    for kind, rates in RQ.RATES.items():
        if kind == "label_drop":       # 라벨만 지움 -> 그래프 구조는 원본과 같음
            continue
        for rate in rates:
            for seed in RQ.SEEDS:
                v = VAR.make_noise(kind, rate, seed)
                for site in v["sites"]:
                    measure_one(VAR.SCRATCH / v["variant"] / site, site, runs / v["variant"] / f"{site}.json")
                print("rq2", v["variant"], flush=True)
    for site, d in eval_maps().items():
        if site in ("mini-admin", "shop-site"):
            measure_one(Path(d), site, runs / "clean" / f"{site}.json")


# ───────────── 실패 원인: 그래프냐 아니냐 ─────────────
ATTR_RUNS = {   # 결과 파일 -> 그 실행이 쓴 지도(사이트별). 지도는 실행 때와 같은 버전(ACTIVE, 불변)
    "fresh-v2/S0": "results/fresh-v2/S0/results.json",
    "fixes-v2/S0-after": "results/fixes-v2/S0-after/results.json",
    "rq1-extra-ko/S0": "results/rq1-extra-ko/S0/results.json",
}


def cmd_attribute(a):
    """S0 실패 에피소드마다: 그 과제의 지도 경로 검사(graph_accuracy paths)가 실패면 '그래프 원인'.
    통과하면 검색(retrieval_rank가 있으면 1위 아님) 또는 위젯/실행 쪽. unreachable 과제 실패는 따로 셈."""
    from collections import Counter

    from eval import graph_accuracy as GA
    out, lines = {}, []
    paths = {}
    for site, d in eval_maps().items():
        if (GOLD / f"{site}.json").exists():
            from axis.build._paths import models as M
            r = GA.evaluate(M.resolve_active(Path(d)), gold_of(site), GA.load_tasks_for(site), boot=0)
            paths[site] = {row["id"]: row for row in r["paths"]["rows"]}
    for name, f in ATTR_RUNS.items():
        rows = [r for r in json.loads((ROOT / f).read_text(encoding="utf-8"))["rows"]
                if r["system"] == "S0" and r["mode"] == "stop" and r["site"] in paths]
        fails = [r for r in rows if not r["success"]]
        cls = Counter()
        detail = Counter()
        for r in fails:
            if r["expected"] == "unreachable":
                cls["unreachable_task(그래프 판정 밖)"] += 1
                continue
            pr = paths[r["site"]].get(r["task"])
            res = pr["result"] if pr else "no_task"
            if res not in ("valid", "goal_out_of_scope", "gold_unmapped", "no_task"):
                cls["graph"] += 1
                detail[res] += 1
            elif res == "valid" and pr.get("graph_weak"):
                cls["graph_weak(유효지만 합쳐진 상태/접힌 슬롯 경유)"] += 1
            elif res == "valid" and r.get("retrieval_rank") not in (None, 1):
                cls["retrieval(경로는 유효, 검색 1위 아님)"] += 1
            elif res == "valid":
                cls["not_graph(경로 유효: 검색/위젯/실행)"] += 1
            else:
                cls[f"unscored({res})"] += 1
        reach_fail = sum(v for k, v in cls.items() if not k.startswith("unreachable"))
        weak = cls["graph_weak(유효지만 합쳐진 상태/접힌 슬롯 경유)"]
        out[name] = {"episodes": len(rows), "failed": len(fails), "classes": dict(cls), "graph_detail": dict(detail),
                     "graph_share_of_reachable_failures": round(cls["graph"] / reach_fail, 4) if reach_fail else None,
                     "graph_share_upper": round((cls["graph"] + weak) / reach_fail, 4) if reach_fail else None}
        print(name, json.dumps(out[name], ensure_ascii=False), flush=True)
    (RESULTS / "attribution.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--sites", default=",".join(SITES))
    b.add_argument("--variants", default="")
    b.add_argument("--jobs", type=int, default=4)
    b.add_argument("--tag", default="main", help="지도 묶음 이름(빌더 코드 판). eval/scratch/graphacc/<tag>/")
    b.add_argument("--code-root", default="", help="다른 체크아웃의 빌더로 빌드(예: feat/builder-v02 worktree)")
    me = sub.add_parser("measure")
    me.add_argument("--groups", default="eval,builds,rq2")
    me.add_argument("--sites", default=",".join(SITES))
    me.add_argument("--tag", default="main")
    me.add_argument("--locators", action="store_true", help="eval 지도와 builds/base 지도에서 locator replay(느림)")
    me.add_argument("--locator-sample", type=int, default=0)
    sub.add_parser("attribute")
    a = ap.parse_args(argv)
    {"build": cmd_build, "measure": cmd_measure, "attribute": cmd_attribute}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
