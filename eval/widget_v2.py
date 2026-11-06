"""위젯 v2 픽스처(한빛 리빙, tests/fixtures/widget_v2_site.py) 지도 만들기 + 전/후 표 (docs/widget-v2.md).

    python -m eval.widget_v2 build                 # 픽스처를 overlays=False로 띄워 빌더 -> 휴리스틱 라벨 -> ACTIVE (eval/maps/hanbit-living)
    python -m eval.widget_v2 report A=DIR B=DIR ...  # results.json(+traces)들을 같은 에피소드끼리 비교한 표(markdown)

빌더 설정은 fresh 픽스처와 같다(depth 3, loads 3, explore-search). 배너/설문 없이 만든다: 빌더 v0.2가 쿠키 배너를 CSS로 숨기고 만든 지도,
또는 지도를 만든 뒤 설문/배너가 생긴 사이트와 같은 조건(docs/decisions-log.md).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MAPS = ROOT / "eval" / "maps"
SITE = "hanbit-living"


def build() -> None:
    from tests.fixtures import widget_v2_site
    srv, origin = widget_v2_site.serve(overlays=False)
    try:
        subprocess.run([sys.executable, "-m", "axis.build", "--url", origin + "/", "--site", SITE, "--out", str(MAPS),
                        "--depth", "3", "--loads", "3", "--delay-ms", "0", "--explore-search", "--activate", "--quiet"],
                       cwd=ROOT, check=True)
        bad = widget_v2_site.dangerous_hits(srv)
    finally:
        srv.shutdown()
    print(f"{SITE}: builder dangerous hits {len(bad)} {bad[:3]}")
    from axis.build._paths import models as M
    from axis.label import heuristic
    heuristic.main([str(M.resolve_active(MAPS / SITE))])
    gv = M.load_version(M.resolve_active(MAPS / SITE))
    rep = M.validate(gv)
    kinds: dict = {}
    for a in gv.action_list:
        kinds[a.kind] = kinds.get(a.kind, 0) + 1
    print(f"states {len(gv.states)} actions {len(gv.action_list)} kinds {kinds} errors {rep.errors} warnings {len(rep.warnings)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["build", "report"])
    ap.add_argument("runs", nargs="*", help="NAME=결과 디렉터리 (report)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build()
        return 0
    from eval.widget_v2_report import report
    text = report([r.split("=", 1) for r in a.runs])
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
