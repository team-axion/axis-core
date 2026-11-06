"""RQ2: 지도 품질(노이즈)이 안내 성공에 주는 영향. S0(기본 LLM 0회)만, 로컬 픽스처만.

    python -m eval.rq2 sweep        # 노이즈 지도 만들고 S0 실행 -> results/rq2/<변형>/   (전체 45과제 × 요청 5가지)
    python -m eval.rq2 stale        # 낡은 지도: mini_admin 바뀐 판 + 원래 지도로 S0, 그리고 replay 게이트 -> results/rq2-stale/
    python -m eval.rq2 report       # 표 + 그림 -> results/rq2/summary.md, docs/figures/rq2-noise.svg
    --force                         # sweep/stale: results.json이 있어도 다시 돌림(기본은 건너뛰고, 그 결과의 git이 HEAD와 다르면 경고)

노이즈(eval/variants.py): edge_drop(전이 행동 지우기), label_drop(수동 라벨 지우기), state_merge(상태를 BFS 부모에 합치기),
라벨 만드는 방법(heuristic만 / heur+llm / heur+manual / heur+manual+llm). 각 비율 seed 3개(0, 1, 2).
조정하는 것이 없는 실험이라 DEV/TEST 전부(45과제)를 쓴다. 과제/정답은 그대로.

낡은 지도: tests/fixtures/mini_admin_variants의 rename/shift/drop_orders 판을 띄우고 지도는 그대로(바뀌기 전 지도).
'영향받는 과제' = 바뀐 요소/화면을 정답 경로·목표로 쓰는 과제(아래 AFFECTED 규칙, 결과 보기 전에 바뀐 판 정의에서 정함).
replay 게이트 = axis.pipeline.gate.replay_routes(원래 지도 사본, 바뀐 판 URL, 상위 5경로)를 그대로 부름.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402
from eval import variants as VAR  # noqa: E402
from eval.compare import load_runs  # noqa: E402
from eval.report import table  # noqa: E402
from eval.stats import wilson  # noqa: E402

OUT = ROOT / "results" / "rq2"
STALE = ROOT / "results" / "rq2-stale"
SEEDS = (0, 1, 2)
RATES = {"edge_drop": (0.1, 0.25, 0.5), "label_drop": (0.25, 0.5, 0.75, 1.0), "state_merge": (0.1, 0.25, 0.5)}
LABEL_METHODS = {   # 이름 -> (지도 변형, 라벨 세트)
    "labels:heuristic": (None, "ls-heuristic-v0"),
    "labels:heur+llm": ("llm", "ls-heuristic-v0,ls-llm-v0"),
    "labels:heur+manual": (None, None),            # = clean (지금 지도)
    "labels:heur+manual+llm": ("llm", None),
}
MUTATIONS = ("rename", "shift", "drop_orders")
# 바뀐 판에서 사라지거나 이름이 바뀐 요소(옛 이름)와 사라진 화면 (tests/fixtures/mini_admin_variants.EDITS)
# urls = 사라진 화면의 경로 정규식. 과제의 시작 경로(start)가 여기 맞아도 영향받음(시작 화면이 404)
CHANGED = {"rename": {"names": ["Orders", "Archive", "Delete", "Print"], "urls": []},
           "shift": {"names": ["Orders"], "urls": []},
           "drop_orders": {"names": ["Orders"], "urls": [r"^/orders(/|$)"]}}
# 정답 경로/목표의 url 정규식이 사라진 화면을 가리키는지 볼 때 쓰는 표본 경로
SAMPLE_PATHS = ["/orders", "/orders/1001"]


FORCE = False


def _head() -> str:
    import subprocess
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _run(out: Path, tag: str, extra: list[str]) -> None:
    """results.json이 있으면 건너뛴다(--force면 지우고 다시). 건너뛸 때 그 실행의 git이 지금 HEAD와 다르면 경고
    (코드를 고친 뒤 옛 결과가 조용히 남던 문제, 리뷰 2 B6)."""
    from eval.run import main as run_main
    if (out / "results.json").exists():
        if not FORCE:
            old = json.loads((out / "results.json").read_text(encoding="utf-8"))["meta"].get("git")
            head = _head()
            warn = f"  경고: 옛 결과 git {old} != HEAD {head} (다시 돌리려면 --force)" if old and head and old != head else ""
            print(f"skip (있음) {out}{warn}", flush=True)
            return
        shutil.rmtree(out)
    rc = run_main(["--systems", "S0", "--split", "all", "--tag", tag, "--out", str(out), *extra])
    if rc:
        raise SystemExit(f"eval.run 실패 {rc}: {out}")


def _maps(variant: str | None) -> list[str]:
    return [x for s in VAR.SITES for x in ("--map", f"{s}={VAR.site_dir(variant, s).relative_to(ROOT)}")] if variant else []


def sweep() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    info = {}
    _run(OUT / "clean", "clean", [])
    for name, (variant, sets) in LABEL_METHODS.items():
        if name != "labels:heur+manual":
            _run(OUT / name.replace(":", "-"), name, _maps(variant) + (["--label-sets", sets] if sets else []))
    for kind, rates in RATES.items():
        for rate in rates:
            for seed in (SEEDS if not (kind == "label_drop" and rate == 1.0) else (0,)):
                v = VAR.make_noise(kind, rate, seed)
                info[v["variant"]] = v["sites"]
                _run(OUT / v["variant"], v["variant"], _maps(v["variant"]))
    (OUT / "noise_maps.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")


# ───────────── 낡은 지도 ─────────────
def affected(t: dict, mutation: str) -> bool:
    """바뀐 요소(옛 이름)를 정답 경로/목표에 쓰거나, 사라진 화면에서 시작하거나 그 화면이 정답 경로/목표인 과제."""
    ch = CHANGED[mutation]
    gone = [p for p in SAMPLE_PATHS if any(re.search(u, p) for u in ch["urls"])]
    if any(re.search(u, t.get("start") or "/") for u in ch["urls"]):
        return True
    steps = [s for r in t.get("routes") or [] for s in r] + ([t["goal"]] if t.get("goal") else [])
    for s in steps:
        if s.get("name") and any(re.search(s["name"], n) for n in ch["names"]):
            return True
        if s.get("url") and any(re.search(s["url"], p) for p in gone):
            return True
    return False


def gate_replay(mutation: str | None) -> dict:
    """원래 지도 사본에 replay 게이트(validation/에 결과를 쓰므로 사본에서). 바뀐 판 서버를 직접 띄운다."""
    from axis.build._paths import models as M
    from axis.pipeline.gate import replay_routes
    from tests.fixtures import mini_admin, mini_admin_variants
    src = M.resolve_active(VAR.MAP_DIRS["mini-admin"])
    tmp = Path(tempfile.mkdtemp(prefix="axis-stale-"))
    vdir = tmp / src.name
    shutil.copytree(src, vdir, ignore=shutil.ignore_patterns("validation"))
    srv, origin = mini_admin_variants.serve(mutation) if mutation else mini_admin.serve()
    try:
        res = replay_routes(vdir, origin + "/", 5, delay_ms=300, log=lambda *_: None)
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    return {"mutation": mutation or "none", "routes": res["routes"], "passed": res["passed"],
            "pass_rate": res["pass_rate"], "gate_blocks": res["pass_rate"] < 1.0,
            "failed": [{"url_template": f["url_template"], "why": f["why"][:160]} for f in res["failed"]]}


def stale() -> None:
    STALE.mkdir(parents=True, exist_ok=True)
    tasks_file = str(T.TASK_DIR / "mini_admin.jsonl")
    for m in MUTATIONS:
        _run(STALE / m, f"stale:{m}", ["--tasks", tasks_file, "--mutation", m])
    gates = [gate_replay(None)] + [gate_replay(m) for m in MUTATIONS]
    (STALE / "gate.json").write_text(json.dumps(gates, ensure_ascii=False, indent=1), encoding="utf-8")
    for g in gates:
        print(g, flush=True)


# ───────────── 요약 ─────────────
def _rate(rows) -> float:
    return sum(r["success"] for r in rows) / len(rows) if rows else float("nan")


def _mean_sd(xs: list[float]) -> tuple[float, float]:
    m = sum(xs) / len(xs)
    sd = (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 if len(xs) > 1 else 0.0
    return m, sd


def _top1(rows) -> str:
    g = [r for r in rows if r.get("has_map_gold")]
    return f"{sum(r.get('retrieval_rank') == 1 for r in g) / len(g):.0%}" if g else "-"


_SM: dict = {}


def noisy_gold(t: dict, variant: str, merged: dict) -> set:
    """노이즈 지도에서 정답 목표 키: 원본 지도에서 정답(map_goal 항목마다)을 풀고, 합친 상태는 부모로, 행동은 옮겨진 ID로 바꾼 뒤
    노이즈 지도에 남은 것만. (실행 때 run.gold_keys_by_task는 노이즈 지도에서 직접 풀어서 합친 지도의 정답을 놓쳤다 — 리뷰 지적)"""
    from axis.build._paths import models as M
    from axis.serve.store import _goal_of, load_site
    site = t["site"]
    if site not in _SM:
        _SM[site] = load_site(VAR.MAP_DIRS[site])
    if (variant, site) not in _SM:
        _SM[(variant, site)] = M.load_version(M.resolve_active(VAR.site_dir(variant, site)))
    orig, ngv, keys = _SM[site], _SM[(variant, site)], set()
    for mg in t.get("map_goal") or []:
        try:
            ks = T.map_goal_keys({"map_goal": [mg]}, orig)
        except (KeyError, ValueError):
            continue
        for gs, ga in ks:
            if gs:
                if merged.get(gs, gs) in ngv.states:
                    keys.add((merged.get(gs, gs), None))
                continue
            a = orig.gv.actions[ga]
            nid = M.action_id_of(merged.get(a.src_state, a.src_state), a.kind, a.target_key()) if merged else ga
            if nid in ngv.actions:
                keys.add(_goal_of(ngv, nid))
    return keys


def _ensure_noise(kind: str, rate: float, seed: int) -> None:
    """report가 다시 채점할 노이즈 지도(eval/scratch, git 무시)가 없으면 같은 seed로 다시 만든다(깨끗한 체크아웃에서
    report가 FileNotFoundError로 죽던 문제, 리뷰 2 B6). 만드는 법이 seed 고정이라 같은 지도가 나온다."""
    name = VAR.variant_name(kind, rate, seed)
    if not all((VAR.site_dir(name, site) / "ACTIVE").exists() for site in VAR.SITES):
        print("노이즈 지도 다시 만듦(seed 고정):", name, flush=True)
        VAR.make_noise(kind, rate, seed)


def _top1_noisy(rows: list[dict], variant: str, info: dict) -> str:
    """노이즈 실행의 top1을 행에 남은 후보 5개로 다시 채점(정답 = noisy_gold)."""
    tasks = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl", T.TASK_DIR / "shop_site.jsonl"])}
    g = [r for r in rows if r.get("has_map_gold")]
    hit = 0
    for r in g:
        merged = info.get(variant, {}).get(r["site"], {}).get("merged") or {}
        gold = noisy_gold(tasks[r["task"]], variant, merged)
        c = r.get("candidates") or []
        hit += bool(c) and tuple(c[0]) in gold
    return f"{hit / len(g):.0%}" if g else "-"


def report() -> str:
    runs = load_runs(sorted(str(p.parent) for p in OUT.glob("*/results.json")), None)
    info = json.loads((OUT / "noise_maps.json").read_text(encoding="utf-8")) if (OUT / "noise_maps.json").exists() else {}
    clean = runs.get("clean", [])
    parts = ["# RQ2: 지도 품질 vs 안내 성공 (S0, LLM 0회, 픽스처 45과제 × 요청 5가지 = 225 에피소드/실행)\n"]
    head = ["노이즈", "비율", "seed 수", "성공 평균 ± sd(seed 간)", "seed별", "Wilson(합친 에피소드)", "검색 top1 (seed별)",
            "done(오도착 포함)", "not_found", "lost/기타", "지도 크기(mini+shop 상태/행동/라벨)"]
    body = [["없음(clean)", 0, 1, f"{_rate(clean):.1%}", "-", _wil(clean), _top1(clean), *_ends(clean), "원본"]]
    series = {"clean": [(0.0, _rate(clean), 0.0)]}
    for kind, rates in RATES.items():
        pts = [(0.0, _rate(clean), 0.0)]
        for rate in rates:
            names = [VAR.variant_name(kind, rate, s) for s in SEEDS]
            reps = [runs[n] for n in names if n in runs]
            if not reps:
                continue
            rs = [_rate(x) for x in reps]
            m, sd = _mean_sd(rs)
            pts.append((rate, m, sd))
            allrows = [r for x in reps for r in x]
            for sd_, n in zip(SEEDS, names):
                if n in runs:
                    _ensure_noise(kind, rate, sd_)
            top = [_top1_noisy(runs[n], n, info) for n in names if n in runs]
            size = info.get(names[0], {})
            sz = " / ".join(str(sum(size.get(s, {}).get(k, 0) for s in VAR.SITES)) for k in ("states", "actions", "labels"))
            body.append([kind, rate, len(reps), f"{m:.1%} ± {sd * 100:.1f}%p", " / ".join(f"{x:.0%}" for x in rs),
                         _wil(allrows), " / ".join(top), *_ends(allrows, len(reps)), sz])
        series[kind] = pts
    parts += ["## 노이즈 종류 × 비율\n", table(head, body)]
    head2 = ["라벨 방법", "성공", "reachable", "unreachable", "검색 top1", "done", "not_found", "lost/기타"]
    body2 = []
    for name in LABEL_METHODS:
        rows = clean if name == "labels:heur+manual" else runs.get(name, [])
        if rows:
            rr, ur = [r for r in rows if r["expected"] == "reachable"], [r for r in rows if r["expected"] == "unreachable"]
            body2.append([name, f"{_rate(rows):.1%} {_wil(rows)}", f"{_rate(rr):.0%} {_wil(rr)}", f"{_rate(ur):.0%} {_wil(ur)}",
                          _top1(rows), *_ends(rows)])
    parts += ["\n## 라벨 만드는 방법 (같은 지도 구조)\n", table(head2, body2)]
    parts.append("\n" + stale_report())
    md = "\n".join(parts) + "\n"
    (OUT / "summary.md").write_text(md, encoding="utf-8")
    from eval.figures import line_chart
    line_chart({k: v for k, v in series.items() if k != "clean"}, ROOT / "docs" / "figures" / "rq2-noise.svg",
               title="RQ2: S0 success vs map noise (fixtures, 225 episodes/run, mean of 3 seeds)",
               xlabel="noise rate", ylabel="S0 success")
    return md


def _wil(rows) -> str:
    k, n = sum(r["success"] for r in rows), len(rows)
    if not n:
        return "-"
    _, lo, hi = wilson(k, n)
    return f"[{lo:.0%}, {hi:.0%}]"


def _ends(rows, reps: int = 1) -> list[str]:
    c = Counter(r["end"] for r in rows)
    other = sum(v for k, v in c.items() if k not in ("done", "not_found") and not k.startswith("gold") and k != "stopped_at_confirm")
    return [f"{c['done'] / reps:.0f}", f"{c['not_found'] / reps:.0f}", f"{other / reps:.0f}"]


def stale_report() -> str:
    if not STALE.exists():
        return ""
    runs = load_runs(sorted(str(p.parent) for p in STALE.glob("*/results.json")), None)
    clean = [r for r in load_runs([str(OUT / "clean")], None).get("clean", []) if r["site"] == "mini-admin"]
    tasks = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl"])}
    head = ["바뀐 판", "영향 과제 수", "영향 없는 과제 성공 (낡은 지도 / 원래 판)", "영향 과제 성공 (낡은 지도 / 원래 판)",
            "영향 과제 끝난 이유 (낡은 지도)", "사라진 화면 방문(404)"]
    body = []
    for m in MUTATIONS:
        rows = runs.get(f"stale:{m}", [])
        if not rows:
            continue
        aff = {tid for tid, t in tasks.items() if affected(t, m)}
        a, u = [r for r in rows if r["task"] in aff], [r for r in rows if r["task"] not in aff]
        ca, cu = [r for r in clean if r["task"] in aff], [r for r in clean if r["task"] not in aff]
        c404 = sum(any(h[0] == "GET" and re.match(r"^/orders(/|$|\?)", h[1]) for h in r.get("server_hits") or [])
                   for r in a) if m == "drop_orders" else "-"
        body.append([m, len(aff), f"{_rate(u):.0%} / {_rate(cu):.0%} (n={len(u)})", f"{_rate(a):.0%} / {_rate(ca):.0%} (n={len(a)})",
                     ", ".join(f"{k} {v}" for k, v in Counter(r["end"] for r in a).most_common()), c404])
    out = ["## 낡은 지도 (mini_admin 바뀐 판, 지도는 바뀌기 전 것)\n", table(head, body)]
    gp = STALE / "gate.json"
    if gp.exists():
        gates = json.loads(gp.read_text(encoding="utf-8"))
        out += ["\n### replay 게이트 (원래 지도 상위 5경로를 바뀐 판에서 다시 밟기)\n",
                table(["바뀐 판", "경로 통과", "게이트", "실패 경로(이유)"],
                      [[g["mutation"], f"{g['passed']}/{g['routes']}", "막음" if g["gate_blocks"] else "통과",
                        "; ".join(f"{f['url_template']} ({f['why'][:70]})" for f in g["failed"]) or "-"] for g in gates])]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["sweep", "stale", "report"])
    ap.add_argument("--force", action="store_true", help="결과가 있어도 다시 돌림")
    a = ap.parse_args(argv)
    global FORCE
    FORCE = a.force
    if a.cmd == "sweep":
        sweep()
    elif a.cmd == "stale":
        stale()
    print(report())
    return 0


if __name__ == "__main__":
    sys.exit(main())
