"""fresh held-out 평가(새 픽스처 2개)의 지도 만들기. 과제는 eval/tasks/fresh_*.jsonl(따로 씀, 결과 보기 전에 git에 고정).

    python -m eval.fresh build [--sites saesol-gov,riverside-lib]   # 빌더 -> 휴리스틱 라벨 -> 수동 라벨(스펙) -> ACTIVE
    python -m eval.fresh labels                                      # 수동 라벨만 다시 (지도는 그대로)

빌더 설정은 옛 평가 지도(mini-admin-ko)와 같고 depth만 3: 두 사이트 다 상단 메뉴가 펼침 메뉴라 메뉴 열기가 한 단계를 먹는다
(docs/decisions-log.md, 과제를 보기 전에 정함). 수동 라벨 스펙 axis/label/specs/<site>.json은 과제를 보기 전에 지도만 보고 씀.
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
SPECS = ROOT / "axis" / "label" / "specs"
SITES = ("saesol-gov", "riverside-lib")
DEPTH = 3


def fixture(site: str):
    from tests.fixtures import ongil_bike, riverside_lib, saesol_gov
    return {"saesol-gov": saesol_gov, "riverside-lib": riverside_lib, "ongil-bike": ongil_bike}[site]


def build(site: str) -> None:
    srv, origin = fixture(site).serve()
    try:
        subprocess.run([sys.executable, "-m", "axis.build", "--url", origin + "/", "--site", site, "--out", str(MAPS),
                        "--depth", str(DEPTH), "--loads", "3", "--delay-ms", "0", "--explore-search", "--activate", "--quiet"],
                       cwd=ROOT, check=True)
        bad = fixture(site).dangerous_hits(srv)
    finally:
        srv.shutdown()
    print(f"{site}: builder dangerous hits {len(bad)} {bad[:3]}")
    from axis.build._paths import models as M
    from axis.label import heuristic
    heuristic.main([str(M.resolve_active(MAPS / site))])
    labels(site)


def labels(site: str) -> None:
    from axis.build._paths import models as M
    from axis.label.manual import labels_from_spec
    from axis.label.write import write_label_set
    spec_file = SPECS / f"{site}.json"
    vdir = M.resolve_active(MAPS / site)
    if not spec_file.exists():
        print(f"{site}: 수동 라벨 스펙 없음 ({spec_file.relative_to(ROOT)}), 휴리스틱만")
        return
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    gv = M.load_version(vdir)
    lbs = labels_from_spec(gv, spec)
    meta = M.LabelSetMeta(label_set=spec["label_set"], producer="manual", model=None, created_at=M.utcnow(),
                          langs=["ko"], notes=spec["notes"])
    write_label_set(vdir, meta, lbs)
    rep = M.validate(M.load_version(vdir))
    print(f"{vdir.relative_to(ROOT)}: manual labels {len(lbs)}, errors {rep.errors}, warnings {len(rep.warnings)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["build", "labels"])
    ap.add_argument("--sites", default=",".join(SITES))
    a = ap.parse_args(argv)
    for s in a.sites.split(","):
        build(s) if a.cmd == "build" else labels(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
