#!/usr/bin/env python3
"""빌더 v0.2 테스트 — 로컬 픽스처만(tests/fixtures/gate_site.py, mini_admin), 외부 요청 0. 약 3-4분.

    python -m tests.test_builder_v02

(1) robots.txt 받기: 2xx 규칙 / 404 허용 / 500·연결 지연(시간 초과)·403 금지 / 503+Retry-After 한 번 쉬고 다시 / 429 계속이면 금지,
    siteguard도 같은 해석, 빌더는 robots가 전부 금지면 시작 안 함
(2) 감속: 429 + Retry-After면 쉬고(요청 간격 ≥ 1 s) 한 번 다시, 403이면 정지 뒤 요청 0
(3) 관문/경계/배너: 로그인·신청·결제 화면 gate, 로그인 화면은 안 펼침(/find-id hit 0), IdP 링크 auth_boundary, 동의 POST 0,
    고정 배너에 가려졌던 링크가 행동으로 남음(--no-hide-banners면 빠짐), 위험 요청 0, 검증 오류 0
(4) href 먼저 + 템플릿 추론이 같은 결과에 문서 로드를 덜 씀(mini_admin, gate_site), 재빌드 ID Jaccard 1.0
(5) 서버 두 층 확인: 관문 → 인라인 안내(모달 아님), 도착 화면을 본 '…신청 안내' 링크는 이름 규칙 모달 안 뜸, 옛 지도는 그대로
(6) gates 단위: 호스트/경로 분류, 화면 사실 → gate
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build import gates as GT  # noqa: E402
from axis.build import robotsfetch as RF  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.build import Robots, summary  # noqa: E402
from tests.fixtures import gate_site, mini_admin  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-builder-v02-"))
FAST = dict(delay_ms=0, loads=2, depth=2, log=lambda *a: None)
CTX: dict = {}


def build(origin: str, tag: str, path: str = "/", **kw):
    res = build_graph(origin + path, "gate", TMP / tag, **{**FAST, **kw})
    print(f"    [{tag}] " + summary(res).replace("\n", "\n    "))
    errs = [w for w in res.metrics["warnings"] if w.startswith(("W_CANDIDATE_ERROR", "W_FORM_ERROR", "W_HOVER_ERROR"))]
    assert not errs, errs[:3]          # 후보 처리 예외는 행동을 조용히 빼므로 0이어야 함
    return res, M.load_version(res.version_dir)


def by_name(gv, name):
    return [a for a in gv.action_list if a.locator and a.locator.name == name]


def doc_gets(srv, after: float = 0.0) -> list:
    return [h for h in srv.hits if h[0] == "GET" and h[1] != "/robots.txt" and h[2] > after]


# ───────── (1) robots ─────────
def test_1_robots():
    waits = []
    out = {}
    for mode in ("ok", "404", "500", "403", "503-once", "429", "slow"):
        srv, origin = gate_site.serve(robots_mode=mode)
        try:
            rules, status = RF.fetch(origin + "/robots.txt", ["AXIS-builder", "*"], timeout=1, sleep=waits.append,
                                     log=lambda *a: None)
            out[mode] = (rules is None, rules == RF.DISALLOW_ALL, status, srv.robots_hits)
        finally:
            srv.shutdown()
    for k, v in out.items():
        print(f"    {k}: allow_all={v[0]} disallow_all={v[1]} hits={v[3]} ({v[2]})")
    assert out["ok"][:2] == (False, False) and "loaded" in out["ok"][2]
    assert out["404"][:2] == (True, False)
    for m in ("500", "403", "429", "slow"):
        assert out[m][1], (m, out[m])           # RFC 9309: 5xx/도달 불가 → 전부 금지 (예전: 전부 허용)
    assert out["503-once"][:2] == (False, False) and out["503-once"][3] == 2      # 한 번 쉬고 다시 받아 규칙 적용
    assert out["429"][3] == 2 and waits == [1.0, 1.0], waits                     # Retry-After: 1 존중, 최대 2번
    # siteguard도 같은 해석(예전: 5xx면 None = 전부 허용)
    from axis.build.siteguard import Guard
    srv, origin = gate_site.serve(robots_mode="500")
    try:
        assert Guard._robots(origin + "/robots.txt", []) == RF.DISALLOW_ALL
        r = Robots(origin + "/", True, log=lambda *a: None)
        assert not r.allowed(origin + "/news") and "disallow all" in r.status
        try:
            build(origin, "robots500", respect_robots=True)
            raise AssertionError("build should refuse when robots.txt is a 5xx")
        except PermissionError as e:
            print(f"    build refused: {e}")
        assert not doc_gets(srv), srv.hits
    finally:
        srv.shutdown()


# ───────── (2) 감속 / 정지 ─────────
def test_2_throttle_and_stop():
    srv, origin = gate_site.serve()
    try:
        res, gv = build(origin, "throttle", "/throttle/", respect_robots=True)
        slow = [h for h in srv.hits if h[1] == "/throttle/slow"]
        c = res.metrics["counters"]
        print(f"    slow hits={len(slow)} gap={slow[1][2] - slow[0][2]:.2f}s throttle_waits={c.get('throttle_waits')} caps={res.metrics['cap_hits']}")
        assert c.get("throttle_waits") == 1 and len(slow) >= 2 and slow[1][2] - slow[0][2] >= 1.0
        assert "site_stopped" not in res.metrics["cap_hits"]
        assert any(s.url_template.startswith("/throttle/") and s.title == "느린 곳" for s in gv.state_list)
    finally:
        srv.shutdown()
    srv, origin = gate_site.serve()
    try:
        res, gv = build(origin, "deny", "/deny/", respect_robots=True)
        t403 = next(h[2] for h in srv.hits if h[1] == "/deny/no")
        after = doc_gets(srv, t403)
        print(f"    403 -> caps={res.metrics['cap_hits']} status={res.metrics['build_status']} requests after 403: {after}")
        assert "site_stopped" in res.metrics["cap_hits"] and not after
        assert res.metrics["build_status"] == "partial"
    finally:
        srv.shutdown()


# ───────── (3) 관문 / 경계 / 배너 ─────────
def test_3_gates_boundary_banner():
    res, gv = CTX["gate"]
    srv = CTX["srv"]
    st = {s.url_template: s for s in gv.state_list}
    print(f"    gates: {[(t, s.gate) for t, s in st.items() if s.gate]} dangerous={gate_site.dangerous_hits(srv)}")
    assert res.metrics["validator_errors"] == [] and not gate_site.dangerous_hits(srv)
    assert (st["/login"].gate, st["/apply"].gate, st["/pay"].gate) == ("auth", "apply", "pay")
    assert not [a for a in gv.action_list if a.src_state in (st["/login"].state_id, st["/pay"].state_id)]   # 경계는 안 펼침
    idp = by_name(gv, "통합 로그인(구글)")[0]
    assert idp.dst_state is None and idp.dst_unknown_reason == "auth_boundary" and idp.risk.gate == "auth"
    assert idp.risk.evidence[0].source == "host_list"
    login = by_name(gv, "로그인")[0]
    assert login.dst_state == st["/login"].state_id and login.risk.gate == "auth"
    assert any(e.source == "dst_form" for e in login.risk.evidence)
    info = by_name(gv, "분쟁조정 신청 안내")[0]
    assert info.dst_state == st["/guide/apply-info"].state_id and info.risk.gate is None
    # 배너에 가려졌던 링크가 행동으로 남음, 동의 버튼은 행동 없음
    assert by_name(gv, "도움말") and by_name(gv, "문의 안내") and not by_name(gv, "모든 쿠키 허용")
    assert "consent banner detected" in gv.manifest.notes and gv.manifest.builder.config["consent_banners"]["docs_hidden"] >= 1
    c = res.metrics["counters"]
    assert c["occluded_before_hide"] > 0 and c["occluded_after_hide"] == 0
    vm = res.metrics["validator_metrics"]
    assert vm["gate"]["auth"] >= 2 and vm["gate_states"] == {"auth": 1, "apply": 1, "pay": 1}
    # 배너를 안 숨기면 가려진 링크가 조용히 빠진다(v0.1 동작)
    srv2, origin2 = gate_site.serve()
    try:
        _, gv2 = build(origin2, "nohide", hide_banners=False)
        print(f"    no-hide: 도움말 actions={len(by_name(gv2, '도움말'))}")
        assert not by_name(gv2, "도움말") and not gate_site.dangerous_hits(srv2)
    finally:
        srv2.shutdown()


# ───────── (4) href 먼저: 문서 로드 / 결정성 ─────────
def test_4_href_first_loads():
    res, gv = CTX["gate"]
    srv2, origin2 = gate_site.serve()
    try:
        res2, gv2 = build(origin2, "gate-rebuild")
        r_old, gv_old = build(origin2, "gate-clickmode", href_first=False, prioritize=False, infer_href=False, split_budget=False)
    finally:
        srv2.shutdown()
    j = M.compare_versions(gv, gv2)
    s_new, s_old = {s.state_id for s in gv.state_list}, {s.state_id for s in gv_old.state_list}
    print(f"    rebuild jaccard state={j['state_jaccard']} action={j['action_jaccard']}; docs v0.2={res.metrics['page_loads']} "
          f"click-mode={r_old.metrics['page_loads']}, same states={s_new == s_old}")
    assert j["state_jaccard"] == 1.0 and j["action_jaccard"] == 1.0
    assert s_old <= s_new and res.metrics["page_loads"] < r_old.metrics["page_loads"]
    srv, origin = mini_admin.serve()
    try:
        kw = dict(depth=2, loads=3, explore_search=True)
        a, ga = build(origin, "mini-v02", **kw)
        b, gb = build(origin, "mini-click", href_first=False, prioritize=False, infer_href=False, split_budget=False, **kw)
        bad = mini_admin.dangerous_hits(srv)
    finally:
        srv.shutdown()
    sa, sb = {s.state_id for s in ga.state_list}, {s.state_id for s in gb.state_list}
    print(f"    mini_admin docs v0.2={a.metrics['page_loads']} click-mode={b.metrics['page_loads']} states {len(sa)} vs {len(sb)} "
          f"common {len(sa & sb)} dangerous={bad}")
    assert a.metrics["page_loads"] < b.metrics["page_loads"] and sb <= sa and not bad


# ───────── (5) 서버 두 층 확인 ─────────
def test_5_serve_two_layer():
    from axis.label.manual import find_action, find_state
    from axis.serve.store import load_site, make_plan
    res, gv = CTX["gate"]
    sm = load_site(res.version_dir.parent)
    home = find_state(sm.gv, "/", "o=;e=;s=")
    got = {}
    for name in ("로그인", "신청하기", "분쟁조정 신청 안내", "통합 로그인(구글)", "소식"):
        a = find_action(sm.gv, home.state_id, {"role": "link", "name": name})
        last = make_plan(sm, home.state_id, {"state_id": None, "action_id": a.action_id})["steps"][-1]
        got[name] = (last["confirm"], last["gate"], bool(last["notice"]), last["dst_checked"])
    print(f"    last step (confirm, gate, notice, dst_checked): {got}")
    assert got["로그인"] == (False, "auth", True, True)
    assert got["신청하기"] == (False, "apply", True, True)
    assert got["분쟁조정 신청 안내"] == (False, None, False, True)        # rs-dg08 같은 이름 오탐: 도착 근거가 이김
    assert got["통합 로그인(구글)"] == (False, "auth", True, True)
    assert got["소식"] == (False, None, False, True)
    # 옛 지도(rev3, 관문 판정 없음)는 이름 규칙 그대로
    sm2 = load_site(ROOT / "maps" / "sauce")
    h2 = find_state(sm2.gv, "/", "o=;e=;s=")
    a = find_action(sm2.gv, h2.state_id, {"role": "link", "name": "Log In"})
    last = make_plan(sm2, h2.state_id, {"state_id": None, "action_id": a.action_id})["steps"][-1]
    assert last["confirm"] is True and last["gate"] is None and last["dst_checked"] is False


# ───────── (6) gates 단위 ─────────
def test_6_gate_rules():
    cases = {"https://accounts.google.com/o/oauth2/auth": "auth", "https://sso.anyid.go.kr/login?x=1": "auth",
             "https://www.access.service.gov.uk/login/signin": "auth", "https://example.org/oauth/authorize?client_id=1": "auth",
             "https://stdpay.inicis.com/pay": "pay", "https://example.org/": None, "https://www.example.org/about": None}
    got = {u: GT.classify_target(u)[0] for u in cases}
    assert got == cases, got
    assert GT.gate_of_page({"password": 1})[0] == "auth"
    assert GT.gate_of_page({"cc": ["cc-number"], "password": 1})[0] == "pay"
    assert GT.gate_of_page({"forms": [{"method": "post", "search": False, "fields": 3, "required": 3, "submit": "신청하기"}]})[0] == "apply"
    assert GT.gate_of_page({"forms": [{"method": "get", "search": True, "fields": 1, "required": 0, "submit": "검색"}]})[0] is None
    assert GT.gate_of_page({"forms": [{"method": "post", "search": False, "fields": 1, "required": 1, "submit": "Post comment"}]})[0] is None


def main() -> int:
    tests = [test_6_gate_rules, test_1_robots, test_2_throttle_and_stop]
    srv, origin = gate_site.serve()
    CTX["srv"] = srv
    try:
        CTX["gate"] = build(origin, "gate", activate=True)
        tests += [test_3_gates_boundary_banner, test_4_href_first_loads, test_5_serve_two_layer]
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    passed = 0
    for t in tests:
        print(f"- {t.__name__}")
        t0 = time.monotonic()
        try:
            t()
            passed += 1
            print(f"    ok ({time.monotonic() - t0:.0f}s)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    srv.shutdown()
    total = 6
    print(f"\n{passed}/{total} passed (tmp maps: {TMP})")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
