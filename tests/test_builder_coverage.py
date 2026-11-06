#!/usr/bin/env python3
"""safe-forms(빌더 커버리지) 테스트 — 로컬 픽스처만(tests/fixtures/form_site.py), 외부 요청 0. 약 1분.

    python -m tests.test_builder_coverage

(1) 외부 사이트 거절: build_graph / CLI / Explorer 모두 loopback이 아니면 브라우저를 띄우기 전에 ValueError, siteguard 아래도 거절.
    확인 화면 입구 규칙(로그아웃/쿼리/API 주소는 안 엶), 단계/이전 이름 규칙
(2) 기본은 꺼짐: 플래그 없이 빌드하면 3단계 신청의 마지막 버튼, 확인 창 안 버튼, 계정 닫기 버튼, GET 폼 다음 화면이 지도에 없음,
    manifest에 safe_forms False
(3) 3단계 신청(컬렉션 템플릿 /permit/*): 1/2/3단계가 다른 상태, 'Done'은 irreversible=yes + not_executed_risky + 안 누름
    (서버가 GET /api/permit/done을 한 번도 안 받음), 단계 버튼 requires = 칸 행동
(4) 깊이 끝 확인 창(depth 2에서 /requests/7은 깊이 끝): 'Drop request' → 창 → 'Yes, drop it' yes, 계정 닫기 화면의 버튼 yes,
    'Log out'은 안 엶
(5) GET 폼 단계: /survey → /survey/next?topic=… → 'Finish'(POST) yes, 안 누름. 서버 네트워크 기록: POST/PUT/DELETE 0, /api/* 0, /logout 0
(6) 같은 설정 재빌드 state/action ID Jaccard 1.0
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build import safeforms as SF  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.build import summary  # noqa: E402
from axis.build.explore import Config, Explorer  # noqa: E402
from axis.build.risk import RiskRules  # noqa: E402
from tests.fixtures import form_site  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-builder-coverage-"))
FAST = dict(delay_ms=0, loads=2, depth=2, log=lambda *a: None)
CTX: dict = {}


def build(tag: str, **kw):
    srv, origin = form_site.serve()
    try:
        res = build_graph(origin + "/", "form", TMP / tag, **{**FAST, **kw})
    finally:
        srv.shutdown()
    print(f"    [{tag}] " + summary(res).replace("\n", "\n    "))
    errs = [w for w in res.metrics["warnings"] if w.startswith(("W_CANDIDATE_ERROR", "W_FORM_ERROR", "W_HOVER_ERROR"))]
    assert not errs, errs[:3]
    assert not res.metrics["validator_errors"], res.metrics["validator_errors"][:3]
    return res, M.load_version(res.version_dir), list(srv.hits)


def named(gv, name):
    return [a for a in gv.action_list if a.locator and a.locator.name == name]


def committing(hits) -> list:
    return [h for h in hits if h[0] in ("POST", "PUT", "DELETE", "PATCH")]


# ───────── (1) 외부 사이트 거절, 규칙 단위 ─────────
def test_1_refuses_external():
    t0 = time.monotonic()
    for url in ("https://example.org/", "http://10.0.0.5:8000/", "https://www.gov.uk/"):
        try:
            build_graph(url, "x", TMP / "never", safe_forms=True, log=lambda *a: None)
            raise AssertionError(f"safe_forms accepted {url}")
        except ValueError as e:
            assert "only allowed on local" in str(e), e
    assert time.monotonic() - t0 < 5, "refusal must happen before launching a browser"
    p = subprocess.run([sys.executable, "-m", "axis.build", "--url", "https://example.org/", "--site", "x",
                        "--out", str(TMP / "never"), "--safe-forms"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert p.returncode != 0 and "only allowed on local" in p.stderr, (p.returncode, p.stderr[-300:])
    assert not (TMP / "never").exists()

    class FakeBr:
        guard = None
    try:
        Explorer(FakeBr(), Config(safe_forms=True), RiskRules(), None, "https://example.org/")
        raise AssertionError("Explorer accepted a non-loopback start URL")
    except ValueError:
        pass
    FakeBr.guard = object()      # 실사이트 장부(siteguard) 아래에서는 loopback이어도 거절
    try:
        Explorer(FakeBr(), Config(safe_forms=True), RiskRules(), None, "http://127.0.0.1:9/")
        raise AssertionError("Explorer accepted safe_forms under siteguard")
    except ValueError:
        pass
    Explorer(type("B", (), {"guard": None})(), Config(safe_forms=True), RiskRules(), None, "http://127.0.0.1:9/")   # 로컬은 됨
    # 시작 주소가 loopback이어도 다른 호스트로 리다이렉트되면 거절(리뷰): 가짜 브라우저가 goto 뒤 외부 주소에 있음
    import asyncio

    class RedirBr:
        guard, doc_requests, origin = None, 0, None
        page = type("P", (), {"url": "https://app.example.com/"})()

        async def goto(self, url, *a):
            return 200
    ex = Explorer(RedirBr(), Config(safe_forms=True, delay_ms=0), RiskRules(), None, "http://127.0.0.1:9/")
    try:
        asyncio.run(ex.run("http://127.0.0.1:9/"))
        raise AssertionError("safe_forms followed a start redirect off loopback")
    except ValueError as e:
        assert "only allowed on local" in str(e), e
    # 확인 화면 입구 규칙
    assert SF.precommit_link_ok("Close my account", "http://127.0.0.1:9/account/close")
    assert SF.precommit_link_ok("회원 탈퇴", "http://127.0.0.1:9/my/withdraw")
    assert not SF.precommit_link_ok("Log out", "http://127.0.0.1:9/logout")
    assert not SF.precommit_link_ok("나가기", "http://127.0.0.1:9/auth/sign-out")
    assert not SF.precommit_link_ok("Delete", "http://127.0.0.1:9/items/5?action=delete")
    assert not SF.precommit_link_ok("Remove", "http://127.0.0.1:9/api/items/5/remove")
    assert not SF.precommit_link_ok("구독 해지", "http://127.0.0.1:9/mail/stop")
    for path in ("/items/5/delete", "/posts/3/destroy", "/holds/2/cancel", "/cart/clear", "/user_remove"):
        assert not SF.precommit_link_ok("Delete", "http://127.0.0.1:9" + path), path      # 주소 자체가 동작인 GET
    for n in ("Next", "Continue", "다음 단계", "다음", "계속", "Next step", "Next ›"):
        assert SF.is_step(n), n
    for n in ("Next steps for your application", "다음 공지 보기", "Submit", "Done", "Continue reading the full article"):
        assert not SF.is_step(n), n
    for n in ("Back", "이전 단계", "Previous"):
        assert SF.is_back(n), n
    print(f"    refused 3 URLs + CLI + Explorer in {time.monotonic() - t0:.1f}s")


# ───────── (2) 기본은 꺼짐 ─────────
def test_2_off_by_default():
    res, gv, hits = CTX["off"]
    for n in ("Done", "Yes, drop it", "Close my account permanently", "Finish"):
        assert not named(gv, n), (n, "present without --safe-forms")
    assert not any(s.url_template.startswith("/survey/next") for s in gv.state_list)
    assert sum(s.url_template == "/permit/*" for s in gv.state_list) == 1      # 1단계만 (빈 칸이면 'Next'가 안 넘어감)
    cfg = gv.manifest.builder.config
    assert cfg["safe_forms"] is False and cfg["safe_forms_rules"] == {"enabled": False}, cfg.get("safe_forms_rules")
    assert form_site.dangerous_hits(type("S", (), {"hits": hits})) == []
    print(f"    off: states {len(gv.state_list)}, none of the 4 final buttons, hits {len(hits)}")


# ───────── (3) 3단계 신청 ─────────
def test_3_wizard_final_button():
    res, gv, hits = CTX["on"]
    permit = [s for s in gv.state_list if s.url_template == "/permit/*"]
    assert len(permit) == 3 and len({s.variant for s in permit}) == 3, [(s.state_id, s.variant) for s in permit]
    done = named(gv, "Done")
    assert len(done) == 1, done
    d = done[0]
    assert d.risk.irreversible == "yes" and d.dst_state is None and d.dst_unknown_reason == "not_executed_risky", d
    assert any(e.source == "observed" and "never pressed" in e.detail for e in d.risk.evidence), d.risk.evidence
    assert d.observed_n == 0
    assert not [h for h in hits if h[1].startswith("/api/permit/done")], "final button was pressed"
    steps = [a for a in named(gv, "Next") if a.kind == "click" and gv.states[a.src_state].url_template == "/permit/*"]
    assert len(steps) == 2 and all(a.dst_state and a.dst_state != a.src_state for a in steps), steps
    assert all(a.requires for a in steps), "step buttons should require the form's field actions"
    req_kinds = {gv.actions[r].kind for a in steps for r in a.requires}
    assert req_kinds <= {"type", "select"}, req_kinds
    cfg = gv.manifest.builder.config
    assert cfg["safe_forms"] is True and cfg["safe_forms_rules"]["dummy_values"] == SF.DUMMY
    assert cfg["safe_forms_rules"]["commits_not_pressed"] >= 2
    print(f"    3 wizard states, 'Done' yes/not pressed, step requires {sorted(req_kinds)}")


# ───────── (4) 깊이 끝 확인 창, 확인 화면 입구 ─────────
def test_4_confirm_dialog_and_precommit_page():
    res, gv, hits = CTX["on"]
    yes = named(gv, "Yes, drop it")
    assert len(yes) == 1 and yes[0].risk.irreversible == "yes", yes
    src = gv.states[yes[0].src_state]
    assert src.url_template == "/requests/*" and any("Drop this request" in o for o in src.ui.overlays), src
    assert src.depth == 3 and FAST["depth"] == 2           # 깊이 상한 너머(제자리 사슬)
    opener = [a for a in named(gv, "Drop request") if a.dst_state == src.state_id]
    assert opener and opener[0].risk.irreversible == "no"
    close = named(gv, "Close my account permanently")
    assert len(close) == 1 and close[0].risk.irreversible == "yes" and close[0].dst_unknown_reason == "not_executed_risky"
    link = named(gv, "Close my account")
    assert link and link[0].dst_state and link[0].risk.irreversible == "no", link
    assert any(e.source == "label_regex" and "close" in e.detail.lower() for e in link[0].risk.evidence)
    out = named(gv, "Log out")
    assert out and out[0].dst_state is None and out[0].risk.irreversible == "yes", out
    assert not [h for h in hits if h[1].startswith("/logout")]
    print(f"    dialog state depth {src.depth}, 'Yes, drop it' yes, close-account page opened, logout not opened")


# ───────── (5) GET 폼 단계 + 네트워크 기록 ─────────
def test_5_get_form_step_and_network():
    res, gv, hits = CTX["on"]
    nxt = [s for s in gv.state_list if s.url_template.startswith("/survey/next")]
    assert len(nxt) == 1, [s.url_template for s in gv.state_list]
    fin = named(gv, "Finish")
    assert len(fin) == 1 and fin[0].kind == "submit" and fin[0].risk.irreversible == "yes" and fin[0].dst_state is None
    for tag in ("on", "off"):
        h = CTX[tag][2]
        assert committing(h) == [], (tag, committing(h))
        assert form_site.dangerous_hits(type("S", (), {"hits": h})) == [], tag
    gets = [p for m, p in hits if m == "GET" and "topic=" in p]
    assert gets and all(SF.DUMMY["text"].replace(" ", "+") in p for p in gets), gets      # 고정 더미 값만
    print(f"    /survey/next reached via GET ({gets[0]}), 'Finish' yes; POST/PUT/DELETE 0 in {len(hits)} hits")


# ───────── (6) 재빌드 결정성 ─────────
def test_6_rebuild_deterministic():
    _, gv2, hits2 = build("on2", safe_forms=True)
    c = M.compare_versions(CTX["on"][1], gv2)
    print(f"    rebuild: state J {c['state_jaccard']}, action J {c['action_jaccard']}, dst agree {c['dst_agreement']}")
    assert c["state_jaccard"] == 1.0 and c["action_jaccard"] == 1.0 and c["dst_agreement"] == 1.0, c
    assert committing(hits2) == []


def main() -> int:
    tests = [test_1_refuses_external]
    try:
        CTX["off"] = build("off")
        CTX["on"] = build("on", safe_forms=True)
        tests += [test_2_off_by_default, test_3_wizard_final_button, test_4_confirm_dialog_and_precommit_page,
                  test_5_get_form_step_and_network, test_6_rebuild_deterministic]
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
    total = 6
    print(f"\n{passed}/{total} passed (tmp maps: {TMP})")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
