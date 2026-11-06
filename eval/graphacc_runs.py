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
    cmd = [PY, "-m", "eval.graphacc_build", "--min-vary", str(spec.get("min_vary", 3)), "--",
           "--url", origin + "/", "--site", site, "--out", str(out), "--explore-search", "--activate", "--quiet"]
    for k, v in args.items():
        cmd += [k, str(v)]
    env = {**os.environ, "PYTHONPATH": f"{code_root}:{ROOT}"}
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=code_root, env=env, capture_output=True, text=True)
        hits = getattr(fixture(site), "dangerous_hits", lambda s: [])(srv)
    finally:
        srv.shutdown()
    r = {"site": site, "variant": variant, "rc": p.returncode, "wall_s": round(time.time() - t0, 1),
         "dangerous_hits": len(hits), "tail": p.stdout.strip().splitlines()[-1:] if p.stdout else p.stderr[-300:]}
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
    a = ap.parse_args(argv)
    {"build": cmd_build, "measure": cmd_measure}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
