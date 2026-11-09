#!/usr/bin/env python3
"""(design-v2 2단계) live 항목 묶기 e2e — 실제 위젯 + 서버(bind="on", form_pos, LLM 0) + 데모 픽스처 4곳, Playwright.

    PYTHONPATH=. python -m tests.test_live_binding_e2e        (약 1분, 스크린샷 docs/design-v2-step2/*.png)

시나리오(화면 크기 1440x900, 390x844 둘 다)
  A riverside  'Night Sky Atlas 책 예약 확정하기' @ /catalog/new: 목록 줄을 서버가 묶음(고르기 없음) -> 책 화면 -> 확인 창에
               '누를 대상: Night Sky Atlas' -> 확인 뒤 그 책의 Confirm hold 테두리. 위험 요청은 사용자가 누를 때만 1
  B riverside  같은 요청 @ /catalog/item/101(The Quiet River 화면): 확인 창 대신 '대상이 달라요' 멈춤, 테두리 없음, 위험 요청 0
  C riverside  '책 예약 확정하기'(대상 없음) @ /catalog/new: 추측하지 않고 후보 목록 + '어느 항목인지가 없어요' -> 사용자가 고른 줄이
               확인 창 대상(직접 고른 항목)
  D riverside  'The Midnight Library 책 예약 확정하기'(목록에 없음): '목록에 없어요', 테두리 없음
  E mini-admin '주문 1005 취소하고 싶어': 주문 목록에서 1005 줄을 묶고 확인 창 대상이 그 주문
  F saesol     '소강당 예약 신청' @ /facility/gym: 같은 '예약하기' 줄 둘 중 소강당 줄을 묶음(지도 첫 표본 대강당 아님),
               예약 화면은 이름을 안 보여서 확인 창 대상 = 앞 단계에서 묶은 줄(chain)
  G hanbit     '오크 의자 자세히 보고 싶어' @ /furniture/chairs: 한글 목록에서 '오크 의자' 줄을 바로 테두리(고르기 없음)
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from axis.serve.app import create_app  # noqa: E402
from axis.serve.search import SearchConfig  # noqa: E402
from tests.fixtures import mini_admin, riverside_lib, saesol_gov, widget_v2_site  # noqa: E402

W = "document.querySelector('axis-help')"
SHOTS = ROOT / "docs" / "design-v2-step2"
VIEWPORTS = [(1440, 900), (390, 844)]
TMP = Path(tempfile.mkdtemp(prefix="axis-live-e2e-"))


def free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server():
    root = TMP / "maps"
    root.mkdir()
    for name, src in (("riverside-lib", "eval/maps/riverside-lib"), ("saesol-gov", "eval/maps/saesol-gov"),
                      ("hanbit-living", "eval/maps/hanbit-living"), ("mini-admin", "maps/mini-admin")):
        (root / name).symlink_to(ROOT / src)
    app = create_app(root, TMP / "axis.db", search=SearchConfig(bind="on", form_pos=True), reload_s=0)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}"


def attr(page, name):
    return page.evaluate(f"(n) => {{ const h = {W}; return h ? h.getAttribute(n) : null; }}", name)


def wait_phase(page, phases, timeout=10000):
    page.wait_for_function(f"(ps) => {{ const h = {W}; if (!h) return false; const p = h.getAttribute('data-phase');"
                           " return ps.includes(p) && (p !== 'guide' || h.hasAttribute('data-hl-rect')); }",
                           arg=phases, timeout=timeout)
    return attr(page, "data-phase")


def ask(page, query, want_action=None):
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'", timeout=15000)
    page.locator("axis-help .fab").click()
    page.locator("axis-help #axis-q").fill(query)
    page.locator("axis-help #axis-q").press("Enter")
    page.wait_for_function(f"() => {W}.getAttribute('data-phase') === 'preview'", timeout=15000)
    if want_action:      # 원하는 후보(검색 순위가 아니라 묶기를 시험)가 1위가 아니면 사용자가 후보를 고름
        st = page.evaluate("() => __axisWidget.state()")
        cands = st["result"]["candidates"]
        k = next(i for i, c in enumerate(cands) if want_action(c))
        if st["result"]["chosen"] != k:
            if page.locator("axis-help .cands .more").count():
                page.locator("axis-help .cands .more").click()     # '다른 후보 N개'
            page.locator(f"axis-help .cands li button[data-i='{k}']").click()
            page.wait_for_function(f"(k) => __axisWidget.state().result.chosen === k", arg=k, timeout=8000)
    page.locator("axis-help .start").click()


def click_ring(page):
    x, y, w, h = [int(v) for v in attr(page, "data-hl-rect").split(",")]
    before, pos = page.url, attr(page, "data-pos")
    page.mouse.click(x + min(w / 2, 40), y + h / 2)
    page.wait_for_function(f"([u, p]) => location.href !== u || ({W} && ({W}.getAttribute('data-pos') !== p || "
                           f"{W}.getAttribute('data-phase') !== 'guide'))", arg=[before, pos], timeout=10000)
    page.wait_for_load_state("load")


def follow(page, stop=("confirm", "mismatch", "absent", "pick", "done", "lost"), max_steps=8):
    for _ in range(max_steps):
        ph = wait_phase(page, ["guide", *stop])
        if ph in stop:
            return ph
        click_ring(page)
    raise AssertionError("too many steps")


def bar_text(page) -> str:
    return page.evaluate(f"() => {W}.shadowRoot.querySelector('.bar').innerText")


def dlg_text(page) -> str:
    return page.locator("axis-help #axis-dlg-d").inner_text()


def shot(page, name, vp):
    page.wait_for_timeout(700)        # 확인 창/카드가 들어오는 움직임이 끝난 뒤
    if vp:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}-{vp[0]}x{vp[1]}.png"))


def confirm_hold(c) -> bool:
    return (c.get("text") or "").startswith("책 예약 확정")


def scenario_a(br, srv_url, vp, out):
    srv, origin = riverside_lib.serve(inject=f'<script src="{srv_url}/widget.js" data-site="riverside-lib" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/catalog/new")
        ask(page, "Night Sky Atlas 책 예약 확정하기", confirm_hold)
        ph = follow(page)
        assert ph == "confirm", ph
        st = page.evaluate("() => __axisWidget.state()")
        assert "Night Sky Atlas" in page.url or "/catalog/item/119" in page.url, page.url
        d = dlg_text(page)
        assert "누를 대상: Night Sky Atlas" in d and d.index("되돌릴 수 없") < d.index("누를 대상"), d   # 경고 먼저
        assert not st.get("pickItems"), "고르기 없이 서버가 묶어야 함"
        shot(page, "confirm-target", vp)
        assert not riverside_lib.dangerous_hits(srv)
        page.locator("axis-help .dialog .ack").check()
        page.locator("axis-help .dialog .show").click()
        wait_phase(page, ["guide"])
        x, y, w, h = [int(v) for v in attr(page, "data-hl-rect").split(",")]
        name = page.evaluate("([x, y]) => (document.elementFromPoint(x, y).closest('button') || {}).textContent", [x + w / 2, y + h / 2])
        assert name == "Confirm hold", name
        assert not riverside_lib.dangerous_hits(srv)          # 위젯은 안 누름
        page.mouse.click(x + w / 2, y + h / 2)
        page.wait_for_timeout(300)
        assert riverside_lib.dangerous_hits(srv) == [("POST", "/api/holds/119")], srv.hits   # 사용자가 누른 그 책 하나
        out["A"] = {"dialog": d, "post": riverside_lib.dangerous_hits(srv)}
        page.close()
    finally:
        srv.shutdown()


def scenario_b(br, srv_url, vp, out):
    srv, origin = riverside_lib.serve(inject=f'<script src="{srv_url}/widget.js" data-site="riverside-lib" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/catalog/item/101")
        ask(page, "Night Sky Atlas 책 예약 확정하기", confirm_hold)
        ph = follow(page)
        assert ph == "mismatch", ph
        t = bar_text(page)
        assert "night sky atlas" in t.lower() and "The Quiet River" in t and "달라 보여요" in t, t
        assert attr(page, "data-hl") is None and page.locator("axis-help .dialog").is_hidden()
        shot(page, "mismatch-stop", vp)
        assert not riverside_lib.dangerous_hits(srv)
        out["B"] = {"bar": t}
        page.close()
    finally:
        srv.shutdown()


def scenario_c(br, srv_url, vp, out):
    srv, origin = riverside_lib.serve(inject=f'<script src="{srv_url}/widget.js" data-site="riverside-lib" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/catalog/new")
        ask(page, "책 예약 확정하기", confirm_hold)
        ph = follow(page)
        assert ph == "pick", ph
        t = bar_text(page)
        assert "어느 항목인지가 없어요" in t, t
        items = page.locator("axis-help .picks button.pick").all_inner_texts()
        assert len(items) >= 5 and attr(page, "data-hl") is None, items     # 추측해서 테두리를 그리지 않음
        shot(page, "pick-candidates", vp)
        page.locator("axis-help .picks button.pick", has_text="Soup Season").click()
        ph = follow(page)
        assert ph == "confirm", ph
        d = dlg_text(page)
        assert "누를 대상: Soup Season" in d and "직접 고른" in d, d
        assert not riverside_lib.dangerous_hits(srv)
        out["C"] = {"items": items[:8], "dialog": d}
        page.close()
    finally:
        srv.shutdown()


def scenario_d(br, srv_url, vp, out):
    srv, origin = riverside_lib.serve(inject=f'<script src="{srv_url}/widget.js" data-site="riverside-lib" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/catalog/new")
        ask(page, "The Midnight Library 책 예약 확정하기", confirm_hold)
        ph = follow(page)
        assert ph == "absent", ph
        t = bar_text(page)
        assert "midnight library" in t.lower() and "안 보여요" in t, t
        assert attr(page, "data-hl") is None
        shot(page, "absent", vp)
        out["D"] = {"bar": t}
        page.close()
    finally:
        srv.shutdown()


def scenario_e(br, srv_url, vp, out):
    srv, origin = mini_admin.serve(inject=f'<script src="{srv_url}/widget.js" data-site="mini-admin" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/")
        ask(page, "주문 1005 취소하고 싶어", lambda c: (c.get("text") or "").startswith("주문 취소"))
        ph = follow(page)
        assert ph == "confirm", (ph, bar_text(page))
        d = dlg_text(page)
        assert "누를 대상:" in d and "1005" in d.split("누를 대상:")[1], d
        assert "/orders/1005" in page.url, page.url
        assert not [h for h in srv.hits if h[0] == "POST"], srv.hits
        out["E"] = {"dialog": d, "url": page.url}
        page.close()
    finally:
        srv.shutdown()


def scenario_f(br, srv_url, vp, out):
    srv, origin = saesol_gov.serve(inject=f'<script src="{srv_url}/widget.js" data-site="saesol-gov" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/facility/gym")
        ask(page, "새솔 체육관 소강당 예약 신청", lambda c: (c.get("text") or "").startswith("시설 예약 신청")
            or "예약 신청" in (c.get("matched") or ""))
        ph = follow(page)
        assert "f=gym-b" in page.url, (page.url, ph, bar_text(page))   # 지도 첫 표본(대강당 gym-a)이 아니라 요청한 소강당 줄
        assert ph == "confirm", (ph, bar_text(page))
        d = dlg_text(page)
        assert "소강당" in d and "앞 단계에서 고른 줄" in d, d
        assert not saesol_gov.dangerous_hits(srv)
        out["F"] = {"dialog": d, "url": page.url}
        page.close()
    finally:
        srv.shutdown()


def scenario_g(br, srv_url, vp, out):
    srv, origin = widget_v2_site.serve(overlays=False, inject=f'<script src="{srv_url}/widget.js" data-site="hanbit-living" data-axis-test async></script>')
    try:
        page = br.new_page(viewport={"width": vp[0], "height": vp[1]})
        page.goto(origin + "/furniture/chairs/")
        ask(page, "오크 의자 자세히 보고 싶어")
        ph = wait_phase(page, ["guide", "pick", "absent", "lost", "done"])
        assert ph == "guide", (ph, bar_text(page))
        x, y, w, h = [int(v) for v in attr(page, "data-hl-rect").split(",")]
        # 테두리 사각형과 같은 자리의 링크(작은 화면에서는 안내 막대가 가운데를 가릴 수 있어서 hit-test 대신 자리로 찾음)
        name = page.evaluate("""([x, y, w, h]) => { const a = Array.from(document.querySelectorAll('a')).find(e => {
            const r = e.getBoundingClientRect(); return Math.abs(r.left - x) < 12 && Math.abs(r.top - y) < 12 && Math.abs(r.width - w) < 24; });
            return a ? a.textContent : null; }""", [x, y, w, h])
        assert name and "오크 의자" in name, name
        out["G"] = {"ring": name}
        page.close()
    finally:
        srv.shutdown()


SCENARIOS = [scenario_a, scenario_b, scenario_c, scenario_d, scenario_e, scenario_f, scenario_g]


def main() -> int:
    server, url = start_server()
    fails, out = 0, {}
    try:
        with sync_playwright() as p:
            br = p.chromium.launch()
            for vp in VIEWPORTS:
                for sc in SCENARIOS:
                    try:
                        sc(br, url, vp, out)
                        print(f"PASS {sc.__name__} {vp[0]}x{vp[1]}")
                    except Exception:  # noqa: BLE001
                        fails += 1
                        print(f"FAIL {sc.__name__} {vp[0]}x{vp[1]}")
                        traceback.print_exc()
            br.close()
    finally:
        server.should_exit = True
    for k, v in sorted(out.items()):
        print(k, {a: (str(b)[:160]) for a, b in v.items()})
    print(f"e2e {len(SCENARIOS) * len(VIEWPORTS) - fails} ok, {fails} fail")
    return fails


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
