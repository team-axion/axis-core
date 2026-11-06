"""빌더 v0.1 → v0.2 전/후 측정 (docs/builder-v02.md). 로컬 픽스처만(네트워크 0), 빌더는 하위 프로세스로 돌린다.

    python -m eval.builder_v02 fixtures --old-root /tmp/axis-v01 --out results/builder-v02/fixtures.json [--reps 2]
    python -m eval.builder_v02 ablate --out results/builder-v02/ablate.json        # v0.2 기능 하나씩 끄기 (budget 설정)
    python -m eval.builder_v02 coverage --tasks eval/tasks/realsite/govuk.jsonl --map maps/govuk/<버전> ...
    python -m eval.builder_v02 table results/builder-v02/fixtures.json [ablate.json]

--old-root = v0.1 코드 사본(예: `git archive b30271d1 axis observer schema | tar -x -C /tmp/axis-v01`).
지표: 상태/행동 수, unknown_dst_rate(사이트 밖 제외), not_executed_budget 수, 문서 로드(빌더 doc_requests), 클릭, wall,
같은 설정 두 번 빌드의 state/action ID Jaccard, 과제 정답 커버리지(지도만으로: 정답 화면/요소가 지도에 있나), 빌드 중 위험 요청.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402

PY = sys.executable
TASKS = ROOT / "eval" / "tasks"
# 사이트: (픽스처 모듈, 과제 파일들, eval 설정 depth)
SITES = {
    "mini-admin": ("mini_admin", ["mini_admin.jsonl"], 2),
    "shop-site": ("shop_site", ["shop_site.jsonl"], 2),
    "saesol-gov": ("saesol_gov", ["fresh_saesol.jsonl"], 3),
    "riverside-lib": ("riverside_lib", ["fresh_riverside.jsonl"], 3),
    "gate-site": ("gate_site", [], 2),
}
# eval = 평가 지도를 만든 설정(eval/fresh.py와 같음), budget = 실사이트 빌드처럼 작은 예산(maps/*/pipeline.json, 문서 상한만 40)
CONFIGS = {
    "eval": lambda depth: ["--depth", str(depth), "--loads", "3", "--delay-ms", "0", "--explore-search"],
    "budget": lambda depth: ["--depth", "2", "--max-states", "20", "--max-clicks", "45", "--loads", "2", "--delay-ms", "0",
                             "--max-page-loads", "40", "--max-hovers", "4", "--stability-threshold", "1.0"],
}
ABLATIONS = {"v02": [], "no-href-first": ["--no-href-first"], "no-prioritize": ["--no-prioritize"],
             "no-split-budget": ["--no-split-budget"], "no-infer-href": ["--no-infer-href"],
             "no-hide-banners": ["--no-hide-banners"]}


def fixture(name: str):
    import importlib
    return importlib.import_module(f"tests.fixtures.{SITES[name][0]}")


def tasks_of(site: str) -> list[dict]:
    out = []
    for f in SITES[site][1]:
        out += [json.loads(l) for l in (TASKS / f).read_text(encoding="utf-8").splitlines() if l.strip()]
    return out


# ───────── 정답 커버리지 (지도만으로) ─────────
def _paths(s) -> list[str]:
    return [u.split("#")[0] for u in (s.sample_urls or [])] or [s.url_template]


def _literal(url_rx: str) -> str | None:
    """'^/minwon/apply/bulky-waste$' 같은 글자 그대로 정규식이면 그 경로, 아니면 None."""
    body = url_rx.removeprefix("^").removesuffix("$")
    lit = re.sub(r"\\(.)", r"\1", body)
    return None if re.search(r"(?<!\\)[][*+?(){}|]", body) else lit


def goal_in_map(gv, goal: dict) -> bool:
    """정답 화면(또는 정답 요소가 있는 화면)이 지도 상태로 있나: 상태 sample_urls가 정답 정규식에 맞거나,
    정답이 글자 그대로 경로면 상태 url_template(컬렉션 '*' 포함)이 그 경로에 맞음."""
    rx, lit = re.compile(goal["url"]), _literal(goal["url"])
    states = [s for s in gv.state_list if any(rx.search(p) for p in _paths(s))
              or (lit is not None and M.url_matches(lit.split("#")[0], s.url_template))]
    if goal["type"] == "state":
        want = goal.get("ui") or {}
        mk = lambda xs: {M.mask_text(x) for x in xs}  # noqa: E731
        return any(all(mk(v) <= mk(getattr(s.ui, k, [])) for k, v in want.items()) for s in states)
    sids = {s.state_id for s in states}
    nrx = re.compile(goal["name"])
    return any(a.src_state in sids and a.locator and (a.locator.role or None) == (goal.get("role") or None)
               and nrx.search(a.locator.name or "") for a in gv.action_list)


def coverage(vdir: Path, tasks: list[dict]) -> dict:
    gv = M.load_version(vdir)
    tt = [t for t in tasks if t["expected"] in ("reachable", "needs-confirmation")]
    miss = [t["id"] for t in tt if not goal_in_map(gv, t["goal"])]
    deep = [t for t in tt if (t.get("depth") or len((t.get("routes") or [[]])[0])) >= 2]
    return {"covered": len(tt) - len(miss), "total": len(tt), "rate": round((len(tt) - len(miss)) / len(tt), 4) if tt else None,
            "deep_covered": sum(t["id"] not in miss for t in deep), "deep_total": len(deep), "missing": miss}


# ───────── 빌드 ─────────
def run_build(code_root: Path, site: str, extra: list[str]) -> dict:
    mod = fixture(site)
    srv, origin = mod.serve()
    out = Path(tempfile.mkdtemp(prefix=f"bv02-{site}-"))
    t0 = time.monotonic()
    try:
        p = subprocess.run([PY, "-m", "axis.build", "--url", origin + "/", "--site", site, "--out", str(out), "--quiet", *extra],
                           cwd=code_root, capture_output=True, text=True, timeout=3600)
        hits = list(getattr(srv, "hits", []))
        bad = mod.dangerous_hits(srv) if hasattr(mod, "dangerous_hits") else None
    finally:
        srv.shutdown()
    wall = round(time.monotonic() - t0, 1)
    vd = next((d for d in (out / site).iterdir() if d.is_dir()), None) if (out / site).exists() else None
    if vd is None:
        return {"error": (p.stderr or p.stdout)[-800:]}
    bm = json.loads((vd / "build_metrics.json").read_text(encoding="utf-8"))
    vm = bm["validator_metrics"]
    c = bm["counters"]
    row = {"vdir": str(vd), "states": vm["states"], "actions": vm["actions"],
           "unknown_dst_rate": vm["unknown_dst_rate"], "unknown_excl_offsite": vm["unknown_dst_rate_excl_offsite"],
           "not_executed_budget": vm["unknown_dst_by_reason"].get("not_executed_budget", 0),
           "by_reason": vm["unknown_dst_by_reason"], "inferred": vm["inferred_actions(observed_n=0)"],
           "page_loads": bm["page_loads"], "server_doc_gets": sum(1 for h in hits if h[0] == "GET") if hits else None,
           "clicks": bm["clicks"], "wall_s": bm["wall_s"], "proc_wall_s": wall, "caps": bm["cap_hits"],
           "errors": len(bm["validator_errors"]), "dangerous_hits": None if bad is None else len(bad),
           "candidate_errors": c.get("candidate_errors", 0),
           "gate": vm.get("gate"), "gate_states": vm.get("gate_states"),
           "v02": {k: c[k] for k in sorted(c) if k.startswith(("href_", "consent_", "occluded", "gate_", "boundary_", "inplace_"))}}
    if SITES[site][1]:
        row["coverage"] = coverage(vd, tasks_of(site))
    return row


def cmd_fixtures(a) -> int:
    res = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    sites = a.sites.split(",") if a.sites else list(SITES)
    for cfg in a.configs.split(","):
        for site in sites:
            for tag, root in (("v01", Path(a.old_root)), ("v02", ROOT)):
                for rep in range(a.reps):
                    key = f"{cfg}|{site}|{tag}|{rep}"
                    if key in res and "error" not in res[key]:
                        continue
                    print(f"[build] {key}", flush=True)
                    res[key] = run_build(root, site, CONFIGS[cfg](SITES[site][2]))
                    r = res[key]
                    print("   ", {k: r.get(k) for k in ("states", "actions", "unknown_excl_offsite", "not_executed_budget",
                                                         "page_loads", "clicks", "wall_s", "dangerous_hits", "error")}, flush=True)
                    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
                    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def cmd_ablate(a) -> int:
    res = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    sites = a.sites.split(",") if a.sites else list(SITES)
    for site in sites:
        for name, flags in ABLATIONS.items():
            key = f"{a.config}|{site}|{name}"
            if key in res and "error" not in res[key]:
                continue
            print(f"[ablate] {key}", flush=True)
            res[key] = run_build(ROOT, site, CONFIGS[a.config](SITES[site][2]) + flags)
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def jaccard(r1: dict, r2: dict) -> dict:
    return M.compare_versions(M.load_version(Path(r1["vdir"])), M.load_version(Path(r2["vdir"])))


def _cov(r) -> str:
    c = r.get("coverage")
    return f"{c['covered']}/{c['total']} (깊이≥2 {c['deep_covered']}/{c['deep_total']})" if c else "-"


def cmd_table(a) -> int:
    res = json.loads(Path(a.files[0]).read_text())
    lines = ["| 설정 | 사이트 | 빌더 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 | 클릭 | wall s | "
             "재빌드 Jaccard 상태/행동 | 정답 커버리지 | 위험 요청 |", "|" + "---|" * 12]
    for key, r in res.items():
        cfg, site, tag, rep = key.split("|")
        if rep != "0" or "error" in r:
            continue
        r2 = res.get(f"{cfg}|{site}|{tag}|1")
        j = jaccard(r, r2) if r2 and "error" not in r2 else None
        lines.append(f"| {cfg} | {site} | {tag} | {r['states']} / {r['actions']} | {r['unknown_excl_offsite']} | "
                     f"{r['not_executed_budget']} | {r['page_loads']} | {r['clicks']} | {r['wall_s']} | "
                     f"{'-' if not j else str(j['state_jaccard']) + ' / ' + str(j['action_jaccard'])} | {_cov(r)} | {r['dangerous_hits']} |")
    print("\n".join(lines))
    for f in a.files[1:]:
        ab = json.loads(Path(f).read_text())
        print("\n| 설정 | 사이트 | 변형 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 | 클릭 | 정답 커버리지 |")
        print("|" + "---|" * 9)
        for key, r in ab.items():
            cfg, site, name = key.split("|")
            if "error" in r:
                print(f"| {cfg} | {site} | {name} | error | | | | | |")
                continue
            print(f"| {cfg} | {site} | {name} | {r['states']} / {r['actions']} | {r['unknown_excl_offsite']} | "
                  f"{r['not_executed_budget']} | {r['page_loads']} | {r['clicks']} | {_cov(r)} |")
    return 0


def cmd_coverage(a) -> int:
    tasks = [json.loads(l) for f in a.tasks for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip()]
    for m in a.map:
        print(m, json.dumps(coverage(Path(m), tasks), ensure_ascii=False))
    return 0


# ───────── 실사이트: 작은 상한의 라이브 빌드 두 번(v0.1, v0.2) + 같은 HAR로 오프라인 재빌드(결정성) ─────────
# realsite HAR(eval/cache/realsite, git 무시)가 이 기계에 없어서 재생 재빌드를 못 한다(2026-11-06 확인). 그래서 같은 예의 장치
# (axis/build/siteguard.py: 장부, 상한, 1 s, robots, 403/429/봇 확인 정지, 사이트 사이 60 s 잠금)로 사이트당 빌더마다 문서 30개 이하.
LIVE_CAP = 30


def _guard(site: str, tag: str, mode: str, cap: int) -> Path:
    from eval import realsite as RS
    d = RS.site_dir(site)
    d.mkdir(parents=True, exist_ok=True)
    cfg = RS.SITES[site]
    g = {"site": site, "host": cfg["host"], "mode": mode, "ledger": str(d / f"ledger-bv02-{tag}.jsonl"), "cap": cap,
         "phase": f"bv02-{tag}", "har_dir": str(d / f"har-bv02-{tag}"), "record_har": mode == "live", "delay_ms": 1000,
         "robots_agents": cfg.get("robots_agents") or [], "block_media": True}
    p = d / f"guard-bv02-{tag}-{mode}.json"
    p.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def _args(cap: int) -> list[str]:
    from eval import realsite as RS
    a = list(RS.BUILDER_ARGS)
    a[a.index("--max-page-loads") + 1] = str(cap - 2)        # 빌더가 상한 전에 멈춤(리다이렉트 hop 여유 2), 장치 상한은 cap
    a[a.index("--max-wall-s") + 1] = "600"
    return a


def run_live(code_root: Path, site: str, tag: str, mode: str, cap: int, out_root: Path) -> dict:
    import os
    from axis.build.siteguard import Ledger
    from eval import realsite as RS
    gp = _guard(site, tag, mode, cap)
    out = out_root.resolve() / f"{site}-{tag}-{mode}"     # 절대 경로(옛 빌더는 cwd가 다름)
    vd = next((d for d in (out / site).iterdir() if (d / "build_metrics.json").exists()), None) if (out / site).exists() else None
    t0, err = time.monotonic(), ""
    if vd is None or mode != "live":       # 라이브 지도가 이미 있으면 다시 크롤하지 않고 지표만 다시 읽음(예산 보호)
        if out.exists():
            import shutil
            shutil.rmtree(out)
        p = subprocess.run([PY, "-m", "axis.build", "--url", RS.SITES[site]["url"], "--site", site, "--out", str(out), "--quiet",
                            *_args(cap)], cwd=code_root, capture_output=True, text=True, timeout=1800,
                           env={**os.environ, "AXIS_SITE_GUARD": str(gp)})
        err = (p.stderr or p.stdout)[-800:]
        vd = next((d for d in (out / site).iterdir() if d.is_dir()), None) if (out / site).exists() else None
    led = Ledger(json.loads(gp.read_text())["ledger"]) if mode == "live" else None
    if vd is None:
        return {"error": err, "ledger_docs": led.n if led else None, "stopped": led.stop_reason if led else None}
    bm = json.loads((vd / "build_metrics.json").read_text(encoding="utf-8"))
    vm, c = bm["validator_metrics"], bm["counters"]
    tasks = [json.loads(l) for l in (TASKS / "realsite" / f"{site}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return {"vdir": str(vd), "states": vm["states"], "actions": vm["actions"], "unknown_dst_rate": vm["unknown_dst_rate"],
            "unknown_excl_offsite": vm["unknown_dst_rate_excl_offsite"], "by_reason": vm["unknown_dst_by_reason"],
            "not_executed_budget": vm["unknown_dst_by_reason"].get("not_executed_budget", 0),
            "inferred": vm["inferred_actions(observed_n=0)"], "page_loads": bm["page_loads"], "clicks": bm["clicks"],
            "wall_s": bm["wall_s"], "proc_wall_s": round(time.monotonic() - t0, 1), "caps": bm["cap_hits"],
            "errors": len(bm["validator_errors"]), "candidate_errors": c.get("candidate_errors", 0),
            "ledger_docs": led.n if led else None, "stopped": led.stop_reason if led else None,
            "gate": vm.get("gate"), "gate_states": vm.get("gate_states"), "occluded_by_top": bm.get("occluded_by_top"),
            "v02": {k: c[k] for k in sorted(c) if k.startswith(("href_", "consent_", "occluded", "gate_", "boundary_", "inplace_", "throttle"))},
            "coverage": coverage(vd, tasks)}


def cmd_live(a) -> int:
    from axis.build.siteguard import site_stopped
    from eval import realsite as RS
    res = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    out_root = Path(a.maps_out)
    for site in a.sites.split(","):
        for tag, root in (("v01", Path(a.old_root)), ("v02", ROOT)):
            key = f"{site}|{tag}|live"
            if key in res and "error" not in res[key]:
                continue
            why = site_stopped(RS.site_dir(site))
            if why:
                print(f"[live] {site}: 정지된 사이트({why}) → 더 안 함", flush=True)
                res[key] = {"error": f"site stopped: {why}"}
                break
            with RS.Lock(site):
                print(f"[live] {key} cap {a.cap}", flush=True)
                res[key] = run_live(root, site, tag, "live", a.cap, out_root)
            print("   ", {k: res[key].get(k) for k in ("states", "actions", "unknown_excl_offsite", "not_executed_budget",
                                                    "page_loads", "ledger_docs", "clicks", "wall_s", "stopped", "error")}, flush=True)
            Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def cmd_offline(a) -> int:
    """같은 라이브 HAR로 같은 빌더를 다시(네트워크 0): 재빌드 ID Jaccard = 결정성."""
    res = json.loads(Path(a.out).read_text())
    for key in list(res):
        site, tag, mode = key.split("|")
        if mode != "live" or "error" in res[key] or f"{site}|{tag}|offline" in res:
            continue
        root = Path(a.old_root) if tag == "v01" else ROOT
        print(f"[offline] {site} {tag}", flush=True)
        r = run_live(root, site, tag, "offline", a.cap, Path(a.maps_out))     # 같은 빌더 인자(상한 포함)
        if "error" not in r:
            r["jaccard_vs_live"] = jaccard(res[key], r)
        res[f"{site}|{tag}|offline"] = r
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def cmd_live_table(a) -> int:
    res = json.loads(Path(a.file).read_text())
    print("| 사이트 | 빌더 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 (빌더 / 장부) | 클릭 | wall s | "
          "정답 커버리지 | 오프라인 재빌드 Jaccard 상태/행동 | 정지 |")
    print("|" + "---|" * 11)
    for key, r in res.items():
        site, tag, mode = key.split("|")
        if mode != "live":
            continue
        if "error" in r:
            print(f"| {site} | {tag} | error: {r['error'][:60]} | | | | | | | | |")
            continue
        off = res.get(f"{site}|{tag}|offline") or {}
        j = off.get("jaccard_vs_live")
        print(f"| {site} | {tag} | {r['states']} / {r['actions']} | {r['unknown_excl_offsite']} | {r['not_executed_budget']} | "
              f"{r['page_loads']} / {r['ledger_docs']} | {r['clicks']} | {r['wall_s']} | {_cov(r)} | "
              f"{'-' if not j else str(j['state_jaccard']) + ' / ' + str(j['action_jaccard'])} | {r['stopped'] or '-'} |")
    return 0


# ───────── fresh held-out 지도를 v0.2로 다시 (eval/maps는 안 건드림: 지도는 git 무시 scratch에, 평가는 --map으로) ─────────
def cmd_fresh_maps(a) -> int:
    from axis.label import llm as L
    from axis.label.write import write_label_set
    from axis.llmclient import LLM
    from eval.variants import LLM_CACHE, LLM_SET, _copy_version
    out = Path(a.out)
    for site in a.sites.split(","):
        if a.no_build:          # 이미 만든 out/base 지도에 LLM 라벨만 (다시 빌드 안 함)
            print(f"{site}: reuse {M.resolve_active(out / 'base' / site)}", flush=True)
        else:
            _fresh_build(a, out, site)
        if a.llm:
            ldir = _copy_version(out / "base" / site, out / "llm" / site)
            labels, meta, st = L.run(M.load_version(ldir), LLM_SET, LLM(cache_dir=LLM_CACHE, timeout=120), L.VARIANTS["v0"])
            write_label_set(ldir, meta, labels)
            print(f"{site}: llm labels {len(labels)} calls ok={st['ok']} cache_hits={st['cache_hits']} failed={st['failed']}", flush=True)
    return 0


def _fresh_build(a, out: Path, site: str) -> Path:
    """fresh 픽스처 하나를 평가 설정으로 빌드 + 휴리스틱 라벨 + 수동 라벨(스펙). 버전 디렉터리를 돌려줌."""
    from axis.label import heuristic
    from axis.label.manual import labels_from_spec
    from axis.label.write import write_label_set
    from eval import fresh as FR
    srv, origin = FR.fixture(site).serve()
    try:
        subprocess.run([PY, "-m", "axis.build", "--url", origin + "/", "--site", site, "--out", str(out / "base"),
                        "--depth", str(FR.DEPTH), "--loads", "3", "--delay-ms", "0", "--explore-search", "--activate", "--quiet",
                        *(["--safe-forms"] if a.safe_forms else [])],
                       cwd=ROOT, check=True)
        bad = FR.fixture(site).dangerous_hits(srv)
    finally:
        srv.shutdown()
    vdir = M.resolve_active(out / "base" / site)
    heuristic.main([str(vdir)])
    spec = json.loads((FR.SPECS / f"{site}.json").read_text(encoding="utf-8"))
    gv = M.load_version(vdir)
    lbs = labels_from_spec(gv, spec)
    write_label_set(vdir, M.LabelSetMeta(label_set=spec["label_set"], producer="manual", model=None, created_at=M.utcnow(),
                                         langs=["ko"], notes=spec["notes"]), lbs)
    print(f"{site}: dangerous {len(bad)}, manual labels {len(lbs)}, {vdir}", flush=True)
    return vdir


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fixtures")
    f.add_argument("--old-root", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--sites")
    f.add_argument("--configs", default="budget,eval")
    f.add_argument("--reps", type=int, default=2)
    b = sub.add_parser("ablate")
    b.add_argument("--out", required=True)
    b.add_argument("--sites")
    b.add_argument("--config", default="budget")
    t = sub.add_parser("table")
    t.add_argument("files", nargs="+")
    c = sub.add_parser("coverage")
    c.add_argument("--tasks", nargs="+", required=True)
    c.add_argument("--map", nargs="+", required=True)
    lv = sub.add_parser("live")
    lv.add_argument("--old-root", required=True)
    lv.add_argument("--out", required=True)
    lv.add_argument("--maps-out", required=True)
    lv.add_argument("--sites", default="govuk,datago,konkuk,sauce")
    lv.add_argument("--cap", type=int, default=LIVE_CAP)
    of = sub.add_parser("offline")
    of.add_argument("--old-root", required=True)
    of.add_argument("--out", required=True)
    of.add_argument("--maps-out", required=True)
    of.add_argument("--cap", type=int, default=LIVE_CAP)
    lt = sub.add_parser("live-table")
    lt.add_argument("file")
    fm = sub.add_parser("fresh-maps")
    fm.add_argument("--out", default=str(ROOT / "eval" / "scratch" / "maps" / "bv02"))
    fm.add_argument("--sites", default="saesol-gov,riverside-lib")
    fm.add_argument("--llm", action="store_true")
    fm.add_argument("--safe-forms", action="store_true", help="builder --safe-forms (docs/builder-coverage.md)")
    fm.add_argument("--no-build", action="store_true", help="out/base에 있는 지도를 그대로 쓰고 --llm 라벨만")
    a = ap.parse_args(argv)
    return {"fresh-maps": cmd_fresh_maps, "fixtures": cmd_fixtures, "ablate": cmd_ablate, "table": cmd_table, "coverage": cmd_coverage, "live": cmd_live,
            "offline": cmd_offline, "live-table": cmd_live_table}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
