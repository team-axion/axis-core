"""builder-templates 실험 묶음 (docs/builder-templates.md). 지도는 eval/scratch/bt/<변형>/<site>(git 무시), 결과는 results/builder-templates/.

    python -m eval.bt_runs calibrate                      # τ 고르기: DEV(shop-site)만. split 빌드의 낱말 칸 인스턴스 쌍 J + 정답 상태 같음 여부
    python -m eval.bt_runs build --variants merge,split,guard,F [--sites ...] [--jobs 3] [--tag r2]
    python -m eval.bt_runs score [--variants ...]         # 정답 그래프 대비(eval.completeness_gold) -> results/builder-templates/graph/

빌드 설정(사전 등록): reachable-analysis의 coverage 지도와 같음 = depth(사이트별 BASE_DEPTH: mini-admin/shop 2, saesol/riverside 3),
loads 3, 문턱 0.8, --explore-search, --safe-forms(로컬 픽스처만), form_steps 4, delay 0, 문서 상한 1000. 변형마다 아래 인자만 더함.
크롤 0(로컬 픽스처), LLM 0.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCRATCH = ROOT / "eval" / "scratch" / "bt"
RESULTS = ROOT / "results" / "builder-templates"
PY = sys.executable
SITES = ("mini-admin", "shop-site", "saesol-gov", "riverside-lib")
DEV_SITES = ("shop-site",)       # τ는 여기서만 고른다(mini-admin에는 낱말 칸 템플릿이 없음)
BASE_DEPTH = {"mini-admin": 2, "shop-site": 2, "saesol-gov": 3, "riverside-lib": 3}
TAU_FILE = RESULTS / "tau.json"


def tau() -> float:
    return json.loads(TAU_FILE.read_text(encoding="utf-8"))["tau"]


def variants() -> dict[str, list[str]]:
    g = ["--word-templates", "guard", "--word-guard-tau", str(tau()) if TAU_FILE.exists() else "0.5"]
    items, titles = ["--harvest-items", "30"], ["--title-pattern"]
    return {"merge": [], "split": ["--word-templates", "split"], "guard": g,
            "F": g + items + titles, "F-items": g + titles, "F-guard": items + titles, "F-titles": g + items}


def fixture(site: str):
    from eval.graphgold.check import fixture_module
    return fixture_module(site)


def site_dir(variant: str, site: str) -> Path:
    return SCRATCH / variant / site


def vdir_of(variant: str, site: str) -> Path | None:
    from axis.build._paths import models as M
    sd = site_dir(variant, site)
    return M.resolve_active(sd) if (sd / "ACTIVE").exists() else None


def build_one(site: str, variant: str, extra: list[str], out_root: Path = SCRATCH) -> dict:
    out = out_root / variant
    if (out / site / "ACTIVE").exists():
        return {"site": site, "variant": variant, "skipped": True}
    srv, origin = fixture(site).serve()
    cmd = [PY, "-m", "axis.build", "--url", origin + "/", "--site", site, "--out", str(out), "--activate", "--quiet",
           "--depth", str(BASE_DEPTH[site]), "--loads", "3", "--stability-threshold", "0.8", "--delay-ms", "0",
           "--explore-search", "--safe-forms", "--form-steps", "4", "--max-page-loads", "1000", *extra]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        hits = getattr(fixture(site), "dangerous_hits", lambda s: [])(srv)
    finally:
        srv.shutdown()
    r = {"site": site, "variant": variant, "rc": p.returncode, "wall_s": round(time.time() - t0, 1),
         "dangerous_hits": len(hits), "args": extra, "tail": (p.stdout.strip().splitlines() or [p.stderr[-300:]])[:2]}
    print(json.dumps(r, ensure_ascii=False), flush=True)
    return r


def cmd_build(a) -> int:
    vs = variants()
    root = SCRATCH if not a.tag else SCRATCH / a.tag
    jobs = [(s, v, vs[v], root) for v in a.variants.split(",") for s in a.sites.split(",")]
    with ThreadPoolExecutor(a.jobs) as ex:
        log = list(ex.map(lambda j: build_one(*j), jobs))
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "builds.jsonl").open("a", encoding="utf-8") as f:
        for r in log:
            f.write(json.dumps({**r, "tag": a.tag or ""}, ensure_ascii=False) + "\n")
    return 0 if all(r.get("skipped") or (r["rc"] == 0 and r["dangerous_hits"] == 0) for r in log) else 1


# ───────────── τ 고르기 (DEV만) ─────────────
def main_features(sig) -> set:
    from axis.build._paths import models as M
    return {f for r, fs in (sig.part_features or {}).items()
            if r.split(">")[0].split(":")[0].split("#")[0] not in M.CHROME_REGIONS for f in fs}


def cmd_calibrate(a) -> int:
    """DEV 픽스처를 split으로 빌드(낱말 칸 인스턴스가 각자 상태 = 각자 관측 서명) → merge였다면 같은 낱말 칸 템플릿이 됐을
    인스턴스 쌍마다 J(본문 구조 Jaccard, 빌더 guard와 같은 식)와 '같은 정답 상태인가'(eval/graphgold). τ 후보 = 관측된 J 사이 중간값들,
    balanced accuracy 최대 구간의 가운데(동점 구간이 여럿이면 가장 낮은 구간)."""
    from axis.build._paths import models as M
    from axis.build.templates import word_wildcard_at
    from axis.crawl.urls import url_templates
    pairs = []
    for site in DEV_SITES:
        if vdir_of("split", site) is None:
            build_one(site, "split", variants()["split"])
        gv = M.load_version(vdir_of("split", site))
        gold = json.loads((ROOT / "eval" / "graphgold" / f"{site}.json").read_text(encoding="utf-8"))
        nav = [s for s in gv.state_list if not s.ui.overlays and not s.ui.expanded and not s.ui.selected and not s.entry]
        urls = {s.state_id: "http://h" + (s.sample_urls[0] if s.sample_urls else s.url_template) for s in nav}
        merged = url_templates(sorted(set(urls.values())))

        def gold_of(path: str):
            ids = [g["id"] for g in gold["states"] if not any(g["ui"].values()) and re.fullmatch(g["url"], path)]
            return ids[0] if len(ids) == 1 else None
        for x, y in itertools.combinations(nav, 2):
            ux, uy = urls[x.state_id], urls[y.state_id]
            t = merged[ux]
            if t != merged[uy] or not word_wildcard_at(ux, "/" + t.split("/", 1)[1]):
                continue
            gx, gy = gold_of(ux[8:]), gold_of(uy[8:])
            if gx is None or gy is None:
                continue
            fx, fy = main_features(x.signature), main_features(y.signature)
            j = 1.0 if not fx and not fy else len(fx & fy) / len(fx | fy)
            pairs.append({"site": site, "template": "/" + t.split("/", 1)[1], "a": ux[8:], "b": uy[8:], "gold_a": gx,
                          "gold_b": gy, "same": gx == gy, "jaccard": round(j, 4)})
    js = sorted({p["jaccard"] for p in pairs})
    cands = [0.0] + [round((p + q) / 2, 4) for p, q in zip(js, js[1:])] + [1.0001]

    def bacc(t: float) -> float:
        pos = [p for p in pairs if p["same"]]
        neg = [p for p in pairs if not p["same"]]
        tpr = sum(p["jaccard"] >= t for p in pos) / len(pos) if pos else 1.0
        tnr = sum(p["jaccard"] < t for p in neg) / len(neg) if neg else 1.0
        return round((tpr + tnr) / 2, 4)
    scores = [(t, bacc(t)) for t in cands]
    best = max(s for _, s in scores)
    # 최고 점수인 연속 구간들 중 가장 낮은 구간의 가운데: 그 구간 = [이전 J, 다음 J) 사이 후보들
    top = [t for t, s in scores if s == best]
    lo_run = [top[0]]
    for t in top[1:]:
        if cands.index(t) == cands.index(lo_run[-1]) + 1:
            lo_run.append(t)
        else:
            break
    choice = lo_run[len(lo_run) // 2] if len(lo_run) % 2 else round((lo_run[len(lo_run) // 2 - 1] + lo_run[len(lo_run) // 2]) / 2, 4)
    out = {"tau": choice, "balanced_accuracy": best, "dev_sites": list(DEV_SITES), "n_pairs": len(pairs),
           "n_same": sum(p["same"] for p in pairs), "candidates": scores, "pairs": pairs,
           "rule": "docs/decisions-log.md builder-templates 사전 등록 1"}
    RESULTS.mkdir(parents=True, exist_ok=True)
    TAU_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("tau", "balanced_accuracy", "n_pairs", "n_same")}, ensure_ascii=False))
    for p in pairs:
        print(f"  {p['template']:18} {p['a']:28} {p['b']:28} same={p['same']!s:5} J={p['jaccard']}")
    return 0


# ───────────── 정답 그래프 대비 (LLM 0) ─────────────
MAIN = ("goal_reachable", "path_valid", "triple_recall_core", "state_recall_core", "over_merge", "states", "doc_loads")


def cmd_score(a) -> int:
    from eval import completeness_gold as CG
    heads = []
    for v in a.variants.split(","):
        for site in a.sites.split(","):
            vd = vdir_of(v, site)
            if vd is None:
                print(f"missing build {v}/{site}", file=sys.stderr)
                continue
            r = CG.completeness(vd, site, a.boot)
            bm = json.loads((vd / "build_metrics.json").read_text(encoding="utf-8"))
            h = CG.headline({**r, "variant": v}) | {"wall_s": bm.get("wall_s"), "word_guard": bm.get("word_guard"),
                                                     "items": bm.get("items"), "version": vd.name}
            out = RESULTS / "graph" / v / f"{site}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps({**r, "variant": v}, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
            heads.append(h)
            print(json.dumps({k: h.get(k) for k in ("variant", "site", *MAIN, "wall_s")}, ensure_ascii=False), flush=True)
    hp = RESULTS / "graph" / "headline.json"           # 앞서 잰 다른 (변형, 사이트)는 그대로 두고 이번 것만 바꿈
    old = json.loads(hp.read_text(encoding="utf-8")) if hp.exists() else []
    new = {(h["variant"], h["site"]) for h in heads}
    hp.write_text(json.dumps([h for h in old if (h["variant"], h["site"]) not in new] + heads, ensure_ascii=False, indent=1,
                             default=str) + "\n", encoding="utf-8")
    return 0


def cmd_label(a) -> int:
    """안내용 지도 라벨: before 지도(coverage/base)와 같은 세트 = ls-heuristic-v0 + ls-manual-ko-v0(스펙 그대로, 지도에 없는 상태/행동은
    건너뜀 — 새 상태에 손 라벨을 새로 쓰지 않음). --llm이면 ls-llm-v0도(학교 LLM, axis.label.llm 기본 설정, 디스크 캐시)."""
    for v in a.variants.split(","):
        for site in a.sites.split(","):
            vd = vdir_of(v, site)
            if vd is None:
                continue
            have = {x.name.split(".meta")[0] for x in (vd / "labels").glob("*.meta.json")} if (vd / "labels").exists() else set()
            steps = []
            if "ls-heuristic-v0" not in have:
                steps.append([PY, "-m", "axis.label.heuristic", str(vd)])
            if "ls-manual-ko-v0" not in have:
                steps.append([PY, "-m", "axis.label.manual", str(vd), f"axis/label/specs/{site}.json", "--skip-missing"])
            if a.llm and "ls-llm-v0" not in have:
                steps.append([PY, "-m", "axis.label.llm", str(vd), "--label-set", "ls-llm-v0"])
            for cmd in steps:
                p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT)})
                tail = (p.stdout.strip().splitlines() or [p.stderr.strip()[-300:]])
                print(v, site, cmd[2], "rc", p.returncode, "|", " ; ".join(x for x in tail if not x.startswith("skipped"))[-300:],
                      "| skipped", sum(x.startswith("skipped") for x in tail), flush=True)
                if p.returncode:
                    return 1
    return 0


def cmd_determinism(a) -> int:
    """F를 두 번 빌드(SCRATCH/F, SCRATCH/r2/F)해서 상태/행동 ID 집합이 같은지 + compare_versions + 항목 집합."""
    from axis.build._paths import models as M
    out = []
    for site in a.sites.split(","):
        x, y = vdir_of(a.variant, site), None
        sd = SCRATCH / "r2" / a.variant / site
        if (sd / "ACTIVE").exists():
            y = M.resolve_active(sd)
        if x is None or y is None:
            continue
        ga, gb = M.load_version(x), M.load_version(y)
        cv = M.compare_versions(ga, gb)
        out.append({"site": site, "a": x.name, "b": y.name, "same_state_ids": set(ga.states) == set(gb.states),
                    "same_action_ids": set(ga.actions) == set(gb.actions),
                    "same_items": {i.item_id for i in ga.items} == {i.item_id for i in gb.items},
                    "states": [len(ga.states), len(gb.states)], "actions": [len(ga.actions), len(gb.actions)],
                    "items": [len(ga.items), len(gb.items)], **{k: cv[k] for k in ("state_jaccard", "action_jaccard", "dst_agreement")}})
        print(json.dumps(out[-1], ensure_ascii=False))
    (RESULTS / "determinism.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--sites", default=",".join(SITES))
    b.add_argument("--variants", default="merge,split,guard,F")
    b.add_argument("--jobs", type=int, default=3)
    b.add_argument("--tag", default="", help="다시 빌드(결정성 확인)용 하위 디렉터리")
    sub.add_parser("calibrate")
    sc = sub.add_parser("score")
    sc.add_argument("--sites", default=",".join(SITES))
    sc.add_argument("--variants", default="merge,split,guard,F")
    sc.add_argument("--boot", type=int, default=1000)
    lb = sub.add_parser("label")
    lb.add_argument("--sites", default="saesol-gov,riverside-lib")
    lb.add_argument("--variants", default="F")
    lb.add_argument("--llm", action="store_true")
    dt = sub.add_parser("determinism")
    dt.add_argument("--sites", default=",".join(SITES))
    dt.add_argument("--variant", default="F")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        return cmd_build(a)
    if a.cmd == "score":
        return cmd_score(a)
    if a.cmd == "label":
        return cmd_label(a)
    if a.cmd == "determinism":
        return cmd_determinism(a)
    return cmd_calibrate(a)


if __name__ == "__main__":
    sys.exit(main())
