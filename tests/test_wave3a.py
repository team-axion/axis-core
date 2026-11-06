#!/usr/bin/env python3
"""wave 3a 회귀(브라우저/LLM 없음, 몇 초): 빌더 --skip-regex, 위험 근거 집계, S1+M 지도 검사, S0+G 목표 목록, 과제 단위 통계.

    python -m tests.test_wave3a
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402

COOKIE = r"(?:accept|reject)\b.{0,30}\bcookies?\b"


def test_skip_regex_is_not_risk():
    """쿠키 동의 버튼은 누르지 않지만 '되돌릴 수 없음'으로 찍히지 않는다(리뷰 2 B5). --block-regex는 예전처럼 위험."""
    from axis.build.risk import RiskRules, skipped
    r = RiskRules(skip=[COOKIE])
    assert r.match("Accept additional cookies") is None
    assert r.skipped("Accept additional cookies") and r.skipped("Reject additional cookies")
    assert r.skipped("Find out if you'll pay tax on your pension") is None
    assert r.patterns["skip"] == [COOKIE]
    rk = skipped(r.skipped("Accept additional cookies"))
    assert rk.irreversible == "unknown" and rk.evidence[0].source == "observed"
    b = RiskRules([COOKIE])
    assert b.match("Accept additional cookies") and b.skipped("Accept additional cookies") is None
    assert "skip" not in RiskRules().patterns          # 안 쓰면 manifest 기록도 예전 그대로


def test_risk_yes_by_evidence():
    """mini-admin 지도 yes 5 = 이름 사전 3 + non-GET 1 + 확인 창 1 (리뷰 2 §0-3, 한국어 판과 같은 구성)."""
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "mini-admin"))
    e = M.risk_yes_by_evidence(gv)
    assert e == {"name_regex": 3, "href_regex": 0, "network": 1, "confirm_dialog": 1, "other": 0}, e
    assert M.validate(gv).metrics["risk_yes_by_evidence"] == e


def test_new_govuk_demo_map():
    """다시 빌드한 gov.uk 데모 지도: 쿠키 버튼은 안 눌렀고(unknown) yes 0. 옛 지도는 yes 22(쿠키 20 + pay 2)."""
    new = M.load_version(ROOT / "maps" / "govuk-demo" / "govuk-demo-20261106-69bd4a")
    old = M.load_version(ROOT / "maps" / "govuk-demo" / "govuk-20261029-fab69f-rev3")
    assert sum(a.risk.irreversible == "yes" for a in old.action_list) == 22
    assert sum(a.risk.irreversible == "yes" for a in new.action_list) == 0
    cookies = [a for a in new.action_list if a.locator and (a.locator.name or "").endswith("additional cookies")]
    assert cookies and all(a.risk.irreversible == "unknown" and a.dst_state is None for a in cookies)
    assert not M.validate(new).errors


TESTS = [test_skip_regex_is_not_risk, test_risk_yes_by_evidence, test_new_govuk_demo_map]


def main() -> int:
    bad = 0
    for t in TESTS:
        try:
            t()
            print("ok   ", t.__name__)
        except Exception:  # noqa: BLE001
            bad += 1
            print("FAIL ", t.__name__)
            traceback.print_exc()
    print(f"{len(TESTS) - bad}/{len(TESTS)} ok, {bad} fail")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
