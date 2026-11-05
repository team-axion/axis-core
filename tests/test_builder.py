#!/usr/bin/env python3
"""빌더 v0 테스트 — 로컬 픽스처만 (외부 사이트 0).

    python -m tests.test_builder            (레포 루트에서, 약 5분)

(a) mini_admin 빌드 → 검증 오류 0  (b) 위험/POST/로그아웃 엔드포인트 hit 0 + 위험 행동 기록
(c) 검색어가 달라도 검색 결과는 State 하나  (d) 트리가 아님(in-degree > 1)  (e) volatile 피드 감지, 피드 항목은 슬롯,
chrome은 구체 행동  (f) 외부 링크/target=_blank → dst null off_site, 남은 탭 없음  (g) 같은 픽스처 두 번 빌드 →
action/state ID Jaccard ≥ 0.9 (+ 안정성 필터 없는 loads=1 빌드와 비교)  (h) shop_site, ui_pages도 오류 0
(i) mini_admin 지도 replay 통과율 ≥ 0.9  (+ 위험 regex 단위 테스트)
"""
from __future__ import annotations

import http.server
import os
import sys
import tempfile
import threading
import traceback
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.build import summary  # noqa: E402
from axis.build.replay import replay  # noqa: E402
from axis.build.risk import RiskRules  # noqa: E402
from tests.fixtures import mini_admin, shop_site  # noqa: E402
from tests.fixtures.ui_pages import generate  # noqa: E402

FAST = dict(delay_ms=0, loads=3, depth=2, explore_search=True, log=lambda *a: None)
FEED = "main>region:Recommended"
TMP = Path(tempfile.mkdtemp(prefix="axis-builder-test-"))
CTX: dict = {}


def build_mini(tag: str, **kw):
    res = build_graph(CTX["origin"] + "/", "mini-admin", TMP / tag, **{**FAST, **kw})
    print(f"    [{tag}] " + summary(res).replace("\n", "\n    "))
    return res, M.load_version(res.version_dir)


def names(gv, sid):
    return {(a.locator.name if a.locator else None): a for a in gv.action_list if a.src_state == sid}


def entry_of(gv):
    return next(s for s in gv.state_list if s.entry)


# ───────────────────────── 테스트 ─────────────────────────
def test_risk_regex():
    r = RiskRules()
    for bad in ["Delete", "삭제", "회원 탈퇴", "Confirm cancel", "취소 확정", "결제하기", "주문하기", "구매", "Log out", "로그아웃",
                "Sign out", "Submit", "제출", "Place order", "Pay now", "Unsubscribe", "Remove item"]:
        assert r.match(bad), bad
    for ok in ["Orders", "Search", "Dashboard", "Open filters", "Add to Cart", "Close", "Profile", "Print", "Archive"]:
        assert r.match(ok) is None, ok
    assert r.match("Bye", "http://x/logout") and RiskRules(["archive"]).match("Archive")
    # 보정(2026-10-29): 약한 단어(pay/payment/submit/결제/제출)는 이름 20자 이하, '확인'은 8자 이하에서만
    for ok in ["Find out if you’ll pay tax on your pension", "Accepted Payment Methods and Fees",
               "금융인증서 금융결제원 인증서로 로그인", "법령검색 방법 상세내용 확인", "Submit Proof of Insurance form"]:
        assert r.match(ok) is None, ok
    for bad in ["확인", "주문 확인", "Make a Payment", "구독하기", "Subscribe", "Share Screen", "원격지원",
                "Transfer money to another account now", "회원정보 일괄 초기화 및 전체 데이터 재설정"]:
        assert r.match(bad), bad
    assert RiskRules(["archive"]).match("Archive all of these old records in one go")   # --block-regex는 강한 패턴
    assert r.match("×", "http://x/admin.php?action=delete&id=5")       # 쿼리의 위험 단어도 봄
    from axis.build.templates import Templater
    tm = Templater("http://a.test")
    assert tm.template("https://b.test/x/1") == "/x/1"                  # 다른 출처 URL도 예외 없이 (시작 리다이렉트)
    for i in (101, 102):
        tm.add(f"http://a.test/orders/{i}")
    assert tm.template("http://a.test/orders/103?q=z") == "/orders/*?q=*"


def test_a_validates():
    res, gv = CTX["A"]
    assert res.metrics["validator_errors"] == [], res.metrics["validator_errors"]
    rep = M.validate(gv)
    assert rep.ok and not rep.warnings, (rep.errors, rep.warnings)
    print(f"    errors=0 warnings=0 states={rep.metrics['states']} actions={rep.metrics['actions']}")


def test_b_no_dangerous_hits():
    hits = mini_admin.dangerous_hits(CTX["srv"])
    print(f"    server hits total={len(CTX['srv'].hits)} dangerous={hits}")
    assert hits == [], hits
    _, gv = CTX["A"]
    od = next(s for s in gv.state_list if s.url_template == "/orders/*")
    acts = names(gv, od.state_id)
    for nm in ("Delete", "Confirm cancel"):
        a = acts[nm]
        assert a.dst_state is None and a.dst_unknown_reason == "not_executed_risky" and a.observed_n == 0, a
        assert a.risk.irreversible == "yes" and a.risk.evidence[0].source == "label_regex"
    arc = acts["Archive"]   # 이름은 무해 → 눌렀더니 POST → 차단 + 위험 yes(network 근거)
    assert arc.risk.irreversible == "yes" and arc.risk.evidence[0].source == "network", arc.risk
    assert arc.dst_state is None and arc.dst_unknown_reason == "not_executed_risky"
    st = next(s for s in gv.state_list if s.url_template == "/settings")
    save = names(gv, st.state_id)["Save changes"]
    assert save.kind == "submit" and save.dst_unknown_reason == "not_executed_risky" and len(save.requires) == 3
    hp = next(s for s in gv.state_list if s.url_template == "/help")
    clr = names(gv, hp.state_id)["Clear notes"]     # confirm() → dismiss → 요청 없음, 위험 yes(confirm_dialog 근거)
    assert clr.dst_state is None and clr.risk.irreversible == "yes" and clr.risk.evidence[0].source == "confirm_dialog", clr
    logout = [a for a in gv.action_list if a.locator and a.locator.name == "Log out"]
    assert logout and all(a.dst_state is None and a.observed_n == 0 for a in logout)
    print(f"    Delete/Confirm cancel/Log out/Save changes not executed; Archive POST blocked -> {arc.risk.evidence[0].detail}; "
          f"Clear notes -> {clr.risk.evidence[0].detail}")


def test_c_search_collapse():
    _, gv = CTX["A"]
    ss = [s for s in gv.state_list if s.url_template.startswith("/search?") and "q=*" in s.url_template
          and "page" not in s.url_template]
    assert len(ss) == 1, [s.url_template for s in ss]
    urls = ss[0].sample_urls
    assert "/search?q=widget" in urls and "/search?q=test" in urls, urls
    sub = [a for a in gv.action_list if a.kind == "submit" and a.dst_state == ss[0].state_id]
    assert sub and all(a.requires for a in sub)
    print(f"    1 state {ss[0].url_template} for {urls}; submit actions into it: {len(sub)} (each requires the type step)")


def test_d_multigraph():
    _, gv = CTX["A"]
    indeg = {}
    for a in gv.action_list:
        if a.dst_state and a.dst_state != a.src_state:
            indeg.setdefault(a.dst_state, set()).add(a.src_state)
    top = max(indeg.items(), key=lambda kv: len(kv[1]))
    known = sum(a.dst_state is not None for a in gv.action_list)
    assert len(top[1]) > 1 and known > len(gv.state_list) - 1
    print(f"    max distinct-source in-degree {len(top[1])} ({gv.states[top[0]].url_template}); "
          f"edges with known dst {known} vs states-1 {len(gv.state_list) - 1}")


def test_e_volatile():
    _, gv = CTX["A"]
    e = entry_of(gv)
    assert FEED in e.volatile_regions, e.volatile_regions
    feed = [a for a in gv.action_list if a.src_state == e.state_id and a.region and M.region_in(a.region, [FEED])]
    assert feed and all(a.param_slot and a.param_slot.source == "collection_item" for a in feed), \
        [(a.locator.name, a.param_slot) for a in feed]
    chrome = names(gv, e.state_id)
    for nm in ("Orders", "Settings", "Help", "Search", "About"):
        a = chrome[nm]
        assert a.param_slot is None and a.stability.seen == a.stability.loads == 3, (nm, a.stability)
    print(f"    entry volatile_regions={e.volatile_regions}; feed actions={[(a.param_slot.name, a.stability.seen, a.stability.loads) for a in feed]}; "
          f"chrome concrete 3/3")


def test_f_offsite_and_blank():
    res, gv = CTX["A"]
    e = names(gv, entry_of(gv).state_id)
    # rev3: 같은 출처 target=_blank는 new_tab(v0는 off_site), 다른 출처 링크는 off_site 그대로
    for nm, why in (("Docs", "off_site"), ("Status page", "new_tab")):
        a = e[nm]
        assert a.dst_state is None and a.dst_unknown_reason == why, (nm, a)
    assert e["Status page"].observed_n == 1     # target=_blank: 눌러 봤고 새 탭은 닫음
    c = res.metrics["counters"]
    assert c.get("popups_closed", 0) >= 1 and res.metrics["open_pages_at_end"] == 1, (c, res.metrics["open_pages_at_end"])
    print(f"    Docs -> off_site, Status page -> new_tab; popups_closed={c['popups_closed']} open_pages_at_end={res.metrics['open_pages_at_end']}")


def naive_entry_keys(n: int = 2) -> list[set]:
    """비교 기준(접기 없음): entry를 n번 새로 로드해서 보이는 클릭 후보 요소의 key_src 집합 = 요소마다 행동 하나로 만들 때의 ID."""
    import asyncio

    from playwright.async_api import async_playwright

    from axis.build.browser import Browser

    async def go():
        async with async_playwright() as pw:
            br = await Browser(pw).start()
            out = []
            for _ in range(n):
                await br.goto(CTX["origin"] + "/", 500, 8000)
                obs, _ = await br.observe()
                out.append({e["key_src"] for e in obs["elements"] if e["vis"]["visible"]
                            and e.get("role") in ("link", "button", "tab", None)})
            await br.close()
            return out
    return asyncio.run(go())


def test_g_rebuild_stability():
    _, a = CTX["A"]
    _, b = build_mini("B")
    r = M.compare_versions(a, b)
    print(f"    loads=3 (stability filter): state_jaccard={r['state_jaccard']} action_jaccard={r['action_jaccard']} "
          f"dst_agreement={r['dst_agreement']} added={r['actions_added_by_kind']} removed={r['actions_removed_by_kind']}")
    _, c = build_mini("C1", loads=1)
    _, d = build_mini("D1", loads=1)
    r1 = M.compare_versions(c, d)
    print(f"    loads=1 (no stability filter; >=3 same-href grouping still on): state_jaccard={r1['state_jaccard']} "
          f"action_jaccard={r1['action_jaccard']} added={r1['actions_added_by_kind']} removed={r1['actions_removed_by_kind']}")
    k1, k2 = naive_entry_keys()
    feed = lambda ks: {k for k in ks if "region:Recommended" in k}  # noqa: E731
    print(f"    naive (one action per visible element, no collapsing) entry page, 2 loads: key Jaccard="
          f"{round(len(k1 & k2) / len(k1 | k2), 4)} ({len(k1)} vs {len(k2)} keys; feed keys {len(feed(k1))}/{len(feed(k2))}, "
          f"shared feed keys {len(feed(k1) & feed(k2))})")
    assert r["state_jaccard"] >= 0.9 and r["action_jaccard"] >= 0.9, r


def test_h_other_fixtures():
    srv, origin = shop_site.serve()
    try:
        res = build_graph(origin + "/", "shop", TMP / "shop", **FAST)
    finally:
        srv.shutdown()
    print("    [shop] " + summary(res).replace("\n", "\n    "))
    assert res.metrics["validator_errors"] == [], res.metrics["validator_errors"]
    td = TMP / "ui_pages_site"
    generate(td)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(td)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res2 = build_graph(f"http://127.0.0.1:{srv.server_address[1]}/inbox_a.html", "ui-pages", TMP / "ui",
                           **{**FAST, "depth": 1})
    finally:
        srv.shutdown()
    print("    [ui_pages] " + summary(res2).replace("\n", "\n    "))
    assert res2.metrics["validator_errors"] == [], res2.metrics["validator_errors"]


def test_i_replay():
    res, _ = CTX["A"]
    r = replay(res.version_dir, CTX["origin"], sample=30, seed=0, log=lambda *a: None)
    print(f"    edge replay {r['edge_passed']}/{r['edge_sample']} = {r['edge_pass_rate']} (of {r['candidates']} candidates); "
          f"state revisit {r['revisit_pass_rate']} over {r['revisit_states']} states")
    for f in r["failed"]:
        print("      FAIL", f)
    gv = M.load_version(res.version_dir)        # validation/ 추가 뒤에도 로드/검증 OK
    assert M.validate(gv).ok and len(gv.validations) >= 2
    assert mini_admin.dangerous_hits(CTX["srv"]) == []
    assert r["edge_pass_rate"] >= 0.9, r


def main() -> int:
    srv, origin = mini_admin.serve()
    CTX.update(srv=srv, origin=origin)
    tests = [test_risk_regex]
    try:
        CTX["A"] = build_mini("A")
        tests += [test_a_validates, test_b_no_dangerous_hits, test_c_search_collapse, test_d_multigraph, test_e_volatile,
                  test_f_offsite_and_blank, test_g_rebuild_stability, test_h_other_fixtures, test_i_replay]
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    passed = 0
    for t in tests:
        print(f"- {t.__name__}")
        try:
            t()
            passed += 1
            print("    ok")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    srv.shutdown()
    total = 10
    print(f"\n{passed}/{total} passed (tmp maps: {TMP})")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
