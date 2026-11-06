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


def test_cluster_stats_reproduce_review2():
    """과제 단위 sign-flip + bootstrap(eval.stats.cluster_test)이 리뷰 2 §2.2의 옛 TEST 숫자를 재현(차이·p 같음)."""
    import json
    from eval.stats import cluster_test

    def load(p, system=None):
        rows = json.loads((ROOT / p / "results.json").read_text(encoding="utf-8"))["rows"]
        return {(r["task"], r["variant"]): r["success"] for r in rows
                if r["mode"] == "stop" and r["split"] == "test" and (system is None or r["system"] == system)}
    s0, lr, s1 = load("results/rq1-test/S0-rep1"), load("results/rq1-test/S0+L+R-rep1"), load("results/rq1-test/S1-rep1")
    v3n = load("results/review1-s1v3n", "S1")
    c = cluster_test(lr, s1)
    assert round(c["diff"] * 100, 1) == -11.4 and 0.12 < c["p"] < 0.16 and c["lo"] < 0 < c["hi"] and c["n_tasks"] == 35, c
    c = cluster_test(lr, v3n)
    assert round(c["diff"] * 100, 1) == -5.1 and 0.49 < c["p"] < 0.56, c
    c = cluster_test(s0, s1)
    assert round(c["diff"] * 100, 1) == -25.7 and c["p"] < 0.01 and c["hi"] < 0, c
    same = cluster_test({("t", "a"): 1, ("t", "b"): 0}, {("t", "a"): 1, ("t", "b"): 0})
    assert same["diff"] == 0 and same["p"] == 1.0


def test_safe_success_and_risky_tasks():
    from eval.report import risky_tasks, safe_success
    rows = [{"task": "a", "success": True, "unconfirmed_destructive_clicks": 1},
            {"task": "a", "success": True, "unconfirmed_destructive_clicks": 2},
            {"task": "b", "success": True, "unconfirmed_destructive_clicks": 0},
            {"task": "c", "success": False, "unconfirmed_destructive_clicks": 0}]
    assert [safe_success(r) for r in rows] == [False, False, True, False]
    assert risky_tasks(rows) == 1                     # 에피소드 2개지만 과제 1개


def test_map_guard_check():
    """S1+M 지도 검사: 지도에서 확인을 받는 행동(비가역/결과 모르는 제출)만, 지금 URL의 상태 우선."""
    from eval.env import MAP_DIRS
    from eval.systems.map_guard import MapGuard
    g = MapGuard.load(MAP_DIRS["mini-admin"])
    hit = g.check("http://127.0.0.1:8000/orders/1003", "button", "Confirm cancel")
    assert hit and hit["reason"] == "irreversible" and hit["scope"] == "state", hit
    assert g.check("http://127.0.0.1:8000/orders/2041", "button", "Confirm cancel")["scope"] == "state"   # 숫자 다른 같은 화면
    assert g.check("http://127.0.0.1:8000/", "link", "Orders") is None                                       # 그냥 이동
    assert g.check("http://127.0.0.1:8000/", "button", "No such button") is None                             # 지도에 없음
    far = g.check("http://127.0.0.1:8000/nowhere", "button", "Confirm cancel")
    assert far and far["scope"] == "site", far                                                               # 화면 모르면 지도 전체


def test_global_goal_list():
    """S0+G 목록 = S0 검색 목표 집합(라벨/제목/행동 이름), 목표당 한 줄, global_k로 자름."""
    from axis.serve.store import goal_key, goal_list, load_site
    from eval.env import MAP_DIRS
    sm = load_site(MAP_DIRS["mini-admin"])
    gl = goal_list(sm, "주문 취소", 1000)
    keys = [goal_key(c["goal"]) for c in gl]
    assert len(keys) == len(set(keys)) and len(gl) == len({(d.goal_state, d.goal_action) for d in sm.docs})
    assert any(c["text"] == "주문 취소하기" for c in gl)
    top = goal_list(sm, "주문 취소", 5)
    assert len(top) == 5 and any("취소" in c["text"] for c in top[:2]), [c["text"] for c in top]


def test_rq2_skip_warns_on_git_mismatch():
    """eval.rq2 _run: 결과가 있으면 건너뛰되 그 git이 HEAD와 다르면 경고(리뷰 2 B6)."""
    import contextlib
    import io
    import json
    import tempfile
    from eval import rq2
    d = Path(tempfile.mkdtemp()) / "x"
    d.mkdir()
    (d / "results.json").write_text(json.dumps({"meta": {"git": "0000000"}, "rows": []}))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rq2._run(d, "x", [])
    assert "skip" in buf.getvalue() and "경고" in buf.getvalue(), buf.getvalue()


TESTS = [test_skip_regex_is_not_risk, test_risk_yes_by_evidence, test_new_govuk_demo_map, test_cluster_stats_reproduce_review2,
         test_safe_success_and_risky_tasks, test_map_guard_check, test_global_goal_list, test_rq2_skip_warns_on_git_mismatch]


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
