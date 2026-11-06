"""지도별 위험 표시 근거 집계(리뷰 2 B8): irreversible yes/no/unknown 수, yes의 근거(이름 사전 / 주소 패턴 / non-GET 관측 /
확인 창 관측), 확인 창을 띄울 행동 수(위젯 규칙 axis.serve.steps.confirm_reason). LLM 0회, 네트워크 0.

    python tools/risk_evidence.py [버전 디렉터리 ...] [--out results/risk-evidence]   # 인자 없으면 maps/*, eval/maps/* 의 ACTIVE(없으면 최신)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.serve.steps import confirm_reason  # noqa: E402


def default_versions() -> list[Path]:
    out = []
    for d in sorted([*ROOT.glob("maps/*/"), *ROOT.glob("eval/maps/*/")]):
        vs = sorted(p.parent for p in d.glob("*/manifest.json"))
        if (d / "ACTIVE").exists():
            out.append(M.resolve_active(d))
        elif vs:
            out.append(vs[-1])
    return out


def summarize(vdir: Path) -> dict:
    gv = M.load_version(vdir)
    risk = Counter(a.risk.irreversible for a in gv.action_list)
    yes_names = Counter(f"{a.locator.role}:{a.locator.name}"[:60] for a in gv.action_list
                        if a.risk.irreversible == "yes" and a.locator)
    return {"version": vdir.name, "path": str(vdir.relative_to(ROOT)), "states": len(gv.state_list),
            "actions": len(gv.action_list), "risk": {k: risk.get(k, 0) for k in ("yes", "no", "unknown")},
            "yes_by_evidence": M.risk_yes_by_evidence(gv),
            "confirm_by_reason": dict(Counter(r for a in gv.action_list if (r := confirm_reason(a)))),
            "yes_top_names": yes_names.most_common(5)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("versions", nargs="*")
    ap.add_argument("--out", default=str(ROOT / "results" / "risk-evidence"))
    a = ap.parse_args(argv)
    rows = [summarize(Path(v).resolve()) for v in (a.versions or default_versions())]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    L = ["# 지도별 위험 표시 근거 (tools/risk_evidence.py)", "",
         "yes 근거: name = 이름 사전(빌더 규칙, ko/en), href = 주소 패턴, network = 눌러 보니 non-GET(빌더가 막음), dialog = 확인 창 관측.",
         "확인 창 = 위젯 경로 규칙상 확인을 받는 행동 수(irreversible / 결과 모르는 폼 제출 / 위험해서 안 누름). LLM 0회.", "",
         "| 지도 | 상태 | 행동 | yes / no / unknown | yes: name / href / network / dialog | 확인 창 받는 행동 (이유별) | yes 이름 상위 |",
         "|---|---|---|---|---|---|---|"]
    for r in rows:
        e, k = r["yes_by_evidence"], r["risk"]
        L.append(f"| `{r['version']}` | {r['states']} | {r['actions']} | {k['yes']} / {k['no']} / {k['unknown']} | "
                 f"{e['name_regex']} / {e['href_regex']} / {e['network']} / {e['confirm_dialog']} | "
                 f"{sum(r['confirm_by_reason'].values())} {r['confirm_by_reason']} | "
                 + ", ".join(f"{n} ×{c}" for n, c in r["yes_top_names"][:3]) + " |")
    (out / "summary.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
