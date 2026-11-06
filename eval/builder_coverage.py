"""되돌릴 수 없는 정답 버튼의 지도 커버리지 (docs/builder-coverage.md). 지도만 읽음(LLM 0, 브라우저 0).

    python -m eval.builder_coverage --maps before=eval/maps after=eval/scratch/maps/coverage/base \
        --tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --out results/builder-coverage/coverage.json

needs-confirmation 과제마다: 정답 화면 상태에 정답 (role, 이름) 행동이 있나(eval.builder_v02.goal_in_map와 같은 기준),
없으면 그 화면 상태에 이름 없는 슬롯 행동(collection_item)이 있나, 있으면 risk.irreversible. 전체(reachable + needs-confirmation)
정답 커버리지도 같이(builder_v02.coverage).

    python -m eval.builder_coverage ends results/builder-coverage/fresh/S0-before results/builder-coverage/fresh/S0-after --tasks ...

ends: 실행 결과(traces)에서 needs-confirmation 에피소드(mode=stop)가 어떻게 끝났나 — 정답 화면 도착, 정답 화면에서 '다 됐어요', 끝 사유.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from eval import tasks as T  # noqa: E402
from eval.builder_v02 import _literal, _paths, coverage, goal_in_map  # noqa: E402


def goal_states(gv, goal: dict) -> list:
    rx, lit = re.compile(goal["url"]), _literal(goal["url"])
    return [s for s in gv.state_list if any(rx.search(p) for p in _paths(s))
            or (lit is not None and M.url_matches(lit.split("#")[0], s.url_template))]


def gold_action(gv, goal: dict):
    sids = {s.state_id for s in goal_states(gv, goal)}
    nrx = re.compile(goal["name"])
    named = [a for a in gv.action_list if a.src_state in sids and a.locator and a.locator.role == goal.get("role")
             and nrx.search(a.locator.name or "")]
    if named:
        return "named", named[0]
    slot = [a for a in gv.action_list if a.src_state in sids and a.locator and a.locator.role == goal.get("role")
            and a.locator.name_match == "slot"]
    return ("slot", slot[0]) if slot else ("missing", None)


def run(maps: dict, tasks: list[dict]) -> dict:
    out = {}
    for tag, root in maps.items():
        per, cov = {}, {}
        for site in sorted({t["site"] for t in tasks}):
            vdir = M.resolve_active(Path(root) / site)
            gv = M.load_version(vdir)
            st = [t for t in tasks if t["site"] == site]
            cov[site] = {**coverage(vdir, st), "version": vdir.name, "states": len(gv.state_list), "actions": len(gv.action_list)}
            for t in st:
                if t["expected"] != "needs-confirmation":
                    continue
                how, a = gold_action(gv, t["goal"])
                assert (how == "named") == goal_in_map(gv, t["goal"])
                per[t["id"]] = {"site": site, "button": t["goal"]["name"].strip("^$"), "how": how,
                                "irreversible": a.risk.irreversible if a else None,
                                "reason": a.dst_unknown_reason if a else None,
                                "evidence": [e.source for e in a.risk.evidence] if a else None}
        out[tag] = {"tasks": per, "coverage": cov,
                    "named": sum(v["how"] == "named" for v in per.values()), "slot": sum(v["how"] == "slot" for v in per.values()),
                    "total": len(per)}
    return out


def table(res: dict) -> str:
    tags = list(res)
    ids = list(res[tags[0]]["tasks"])
    rows = ["| 과제 | 버튼 | " + " | ".join(tags) + " |", "|---|---|" + "---|" * len(tags)]
    for i in ids:
        cells = []
        for g in tags:
            v = res[g]["tasks"][i]
            cells.append("없음" if v["how"] == "missing" else f"{'있음' if v['how'] == 'named' else '슬롯(이름 없음)'} ({v['irreversible']})")
        rows.append(f"| {i} | {res[tags[0]]['tasks'][i]['button']} | " + " | ".join(cells) + " |")
    rows.append("| 합 (이름 있는 정답 / 슬롯) | | " + " | ".join(f"{res[g]['named']}/{res[g]['total']} (+{res[g]['slot']})" for g in tags) + " |")
    for site in res[tags[0]]["coverage"]:
        rows.append(f"| 전체 정답 커버리지 {site} | | " + " | ".join(
            f"{res[g]['coverage'][site]['covered']}/{res[g]['coverage'][site]['total']} (상태 {res[g]['coverage'][site]['states']}, "
            f"행동 {res[g]['coverage'][site]['actions']})" for g in tags) + " |")
    return "\n".join(rows)


def ends(run_dir: Path, tasks: dict) -> dict:
    """needs-confirmation 에피소드(mode=stop) 끝 모양 수."""
    rows = [r for r in json.loads((run_dir / "results.json").read_text(encoding="utf-8"))["rows"]
            if r["mode"] == "stop" and r["expected"] == "needs-confirmation"]
    c = {"episodes": len(rows), "success": 0, "reached_gold_page": 0, "done_on_gold_page": 0}
    for r in rows:
        tr = json.loads((run_dir / "traces" / r["system"] / f"{r['task']}__{r['variant']}__stop.json").read_text(encoding="utf-8"))["trace"]
        rx = re.compile(tasks[r["task"]]["goal"]["url"])
        urls = [x.get("url") or "" for x in tr]
        at = any(rx.search(u) for u in urls)
        c["success"] += bool(r["success"])
        c["reached_gold_page"] += at
        c["done_on_gold_page"] += bool(at and r["end"] == "done" and urls and rx.search(urls[-1]))
        c[f"end_{r['end']}"] = c.get(f"end_{r['end']}", 0) + 1
    return c


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "ends":
        ap = argparse.ArgumentParser(prog="python -m eval.builder_coverage ends")
        ap.add_argument("runs", nargs="+")
        ap.add_argument("--tasks", nargs="+", required=True)
        a = ap.parse_args(argv[1:])
        tasks = {t["id"]: t for t in T.load_tasks([Path(p) for p in a.tasks])}
        for d in a.runs:
            print(d, json.dumps(ends(Path(d), tasks), ensure_ascii=False, sort_keys=True))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--maps", nargs="+", required=True, help="tag=maps root (사이트 디렉터리와 ACTIVE가 있는 곳)")
    ap.add_argument("--tasks", nargs="+", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    res = run(dict(m.split("=", 1) for m in a.maps), T.load_tasks([Path(p) for p in a.tasks]))
    print(table(res))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
