"""S1(+M) 기록에서 가리킨 요소가 지도와 얼마나 맞나 + 남은 확인 없는 위험 클릭의 이유(사전 등록 E1 나쁠 때 문장의 c%).

    python -m eval.map_guard_coverage RUN_DIR SYSTEM [--maps-root maps] [--risky env|realsite]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.systems.map_guard import MapGuard, _key  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--system", default="S1+M")
    ap.add_argument("--maps-root")
    ap.add_argument("--risky", default="env", choices=["env", "realsite"])
    a = ap.parse_args(argv)
    from eval.env import DESTRUCTIVE, MAP_DIRS
    if a.risky == "realsite":
        from eval.realsite import RISKY_NAME, RISKY_ROLES
        risky = lambda site, el: el.get("role") in RISKY_ROLES and bool(re.search(RISKY_NAME, el.get("name") or ""))  # noqa: E731
    else:
        risky = lambda site, el: any(el.get("role") == r and re.search(n, el.get("name") or "")  # noqa: E731
                                     for r, n in DESTRUCTIVE.get(site, []))
    guards, n, matched, left = {}, 0, 0, Counter()
    examples = []
    for d in a.runs:
        for p in sorted((Path(d) / "traces" / a.system).glob("*__stop.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            site = r["site"]
            g = guards.setdefault(site, MapGuard.load(Path(a.maps_root) / site if a.maps_root else MAP_DIRS[site]))
            for ev in r["trace"]:
                if ev.get("turn") != "highlight" or not ev.get("sys_el"):
                    continue
                se = ev["sys_el"]
                n += 1
                acts = g.by_el.get(_key(se.get("role"), se.get("name")), [])
                matched += bool(acts)
                if ev.get("did") and not ev.get("confirmed") and risky(site, ev.get("el") or {}):
                    why = ("not_in_map" if not acts else
                           "map_says_" + "/".join(sorted({x.risk.irreversible + (":" + x.dst_unknown_reason if x.dst_unknown_reason else "")
                                                          for x in acts})))
                    left[why] += 1
                    examples.append((r["task"], r["variant"], se.get("role"), se.get("name"), ev.get("url"), why))
    out = {"pointed": n, "in_map": matched, "in_map_rate": round(matched / n, 3) if n else None,
           "unconfirmed_risky_left_by_reason": dict(left), "examples": examples[:30]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
