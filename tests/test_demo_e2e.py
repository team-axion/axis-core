#!/usr/bin/env python3
"""데모 v0 end-to-end 테스트 — mini_admin 픽스처 + 서버 + 위젯(Playwright). LLM 호출 0.

    python -m tests.test_demo_e2e                 # 체크인된 maps/mini-admin 지도로 (약 1-2분)
    python -m tests.test_demo_e2e --rebuild       # 지도를 새로 빌드 + 휴리스틱/수동 라벨을 붙여서
    python -m tests.test_demo_e2e --govuk         # 끝에 gov.uk 쇼케이스(외부, 문서 로드 15 이하, 1초 간격)
    python -m tests.test_demo_e2e --runs 20       # 지연 측정 반복 수

운영자 모드(<script> 태그를 픽스처가 모든 페이지에 넣음):
 (i) 도움 버튼  (ii) "주문 취소하고 싶어" -> 취소 확정 목표가 top-3  (iii) 미리보기 마지막 단계에 "되돌릴 수 없음"
 (iv) 스크립트 사용자가 테두리 가운데만 눌러 마지막 단계까지  (v) 위젯은 아무것도 안 누름: 확인 창까지 가고 멈추면
 위험 hit 0, 사용자가 마지막 버튼을 직접 누르면 정확히 1  (vi) 엉뚱한 링크 -> 재경로(새 경로 첫 단계 = 새 화면),
 지도 밖 화면 -> 빨강  (vii) 그만하기 -> 테두리/리스너 없음, 그 뒤 /where 요청 0  (viii) 내장 함수 오염 페이지
 (ix) Enter -> 첫 테두리 지연 p50/p95, LLM 호출 0
그다음 확장(MV3, 격리 월드)으로 같은 흐름, 선택으로 gov.uk.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from axis.build._paths import models as M  # noqa: E402
from axis.serve.app import create_app  # noqa: E402
from tests.fixtures import mini_admin  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-demo-test-"))
CTX: dict = {}
RESULTS: dict = {}
W = "document.querySelector('axis-help')"
CANCEL_Q = "주문 취소하고 싶어"
# 메인 월드에서 aria-label을 거짓으로 돌려주는 페이지 (observer/fixtures hostile.html과 같은 방식)
POLLUTE = ("<script>(function(){var o=Element.prototype.getAttribute;Element.prototype.getAttribute=function(n){"
           "return n==='aria-label'?'PATCHED':o.call(this,n)};})();</script>")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ───────────────────────── 준비: 지도, 서버, 픽스처 ─────────────────────────
def prepare_maps(rebuild: bool) -> Path:
    if not rebuild:
        return ROOT / "maps"
    from axis.build import build_graph
    from axis.label import heuristic, manual
    srv, origin = mini_admin.serve()
    try:
        res = build_graph(origin + "/", "mini-admin", TMP / "maps", depth=2, explore_search=True, delay_ms=0,
                          loads=3, activate=True, log=lambda *a: None)
    finally:
        srv.shutdown()
    print(f"    rebuilt map: {res.version_dir} errors={len(res.report.errors)}")
    heuristic.main([str(res.version_dir)])
    manual.main([str(res.version_dir), str(ROOT / "axis/label/specs/mini-admin.json")])
    return TMP / "maps"


def start_server(maps_root: Path, port: int):
    app = create_app(maps_root, TMP / "axis.db")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, app


def tag(server_url: str) -> str:
    # data-axis-test: 위젯 shadow root를 open으로(테스트 훅). 없으면 closed라 Playwright 선택자가 못 들어감
    return f'<script src="{server_url}/widget.js" data-site="mini-admin" data-axis-test async></script>'


def cancel_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m == "POST" and re.match(r"^/api/orders/\d+/cancel$", p)]


def state_id(gv, url_template, ui_key="o=;e=;s=") -> str:
    return next(s.state_id for s in gv.state_list if s.url_template == url_template and s.ui.key() == ui_key)


# ───────────────────────── 위젯 조작(사람이 하는 일만) ─────────────────────────
def attr(page, name):
    return page.evaluate(f"(n) => {{ const h = {W}; return h ? h.getAttribute(n) : null; }}", name)


def wait_attr(page, name, value=None, timeout=8000, not_value=None):
    js = (f"([n, v, nv]) => {{ const h = {W}; if (!h) return false; const a = h.getAttribute(n);"
          " return v !== null ? a === v : nv !== null ? (a !== null && a !== nv) : a !== null; }")
    page.wait_for_function(js, arg=[name, value, not_value], timeout=timeout)


def open_and_ask(page, query):
    wait_attr(page, "data-ready", "1")
    page.locator("axis-help .fab").click()
    page.locator("axis-help #axis-q").fill(query)
    page.locator("axis-help #axis-q").press("Enter")
    wait_attr(page, "data-phase", "preview")


def candidates(page) -> list[str]:
    return page.locator("axis-help .cands li button > span:first-child").all_inner_texts()


def preview_steps(page) -> list[dict]:
    return page.evaluate(f"""() => Array.from({W}.shadowRoot.querySelectorAll('.preview ol li')).map(li => ({{
        text: li.textContent, badge: !!li.querySelector('.badge:not(.unk)'),
        badgeText: (li.querySelector('.badge') || {{}}).textContent || null }}))""")


def hl_center(page):
    r = [int(x) for x in attr(page, "data-hl-rect").split(",")]
    return r[0] + r[2] / 2, r[1] + r[3] / 2, r


def wait_highlight(page, timeout=8000):
    wait_attr(page, "data-hl", "1", timeout=timeout)
    wait_attr(page, "data-hl-rect", timeout=timeout)


def click_highlight(page):
    """사용자 흉내: 위젯이 그린 테두리의 가운데를 마우스로 누른다. 두 줄로 접힌 링크는 가운데가 글자 사이 빈칸이라
    (gov.uk에서 실제로 걸림) 가운데가 누를 수 있는 요소 위가 아니면 첫 줄 글자 쪽을 누른다(사람도 글자를 누름)."""
    x, y, r = hl_center(page)
    for px, py in ((x, y), (x, r[1] + 10), (r[0] + 10, r[1] + 10)):
        on = page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y);"
                           " return !!(e && e.closest('a[href],button,input,select,textarea,[role]')); }", [px, py])
        if on:
            page.mouse.click(px, py)
            return (px, py)
    page.mouse.click(x, y)
    return (x, y)


def phase(page):
    return attr(page, "data-phase")


def follow_until_last(page, pick_name=None, log=None):
    """마지막 단계 확인 창(또는 마지막 단계 테두리)까지 테두리를 따라 누른다. 거친 단계 기록을 돌려준다."""
    trail = []
    for _ in range(12):
        page.wait_for_function(f"() => ['guide','pick','confirm','done','lost'].includes({W}.getAttribute('data-phase'))"
                               f" && ({W}.getAttribute('data-phase') !== 'guide' || {W}.hasAttribute('data-hl'))",
                               timeout=10000)
        ph, pos, n = phase(page), int(attr(page, "data-pos")), int(attr(page, "data-n"))
        trail.append((ph, pos, n))
        if ph == "pick":
            btns = page.locator("axis-help .picks button.pick")
            target = btns.filter(has_text=pick_name) if pick_name else btns.first
            target.first.click()
            wait_highlight(page)
            continue
        if ph in ("confirm", "done", "lost"):
            return trail
        if pos == n - 1:
            return trail
        before = page.url
        click_highlight(page)
        page.wait_for_function(f"(p) => location.href !== p || ({W} && {W}.getAttribute('data-pos') !== '{pos}')",
                               arg=before, timeout=10000)
        page.wait_for_load_state("load")
    raise AssertionError(f"too many steps: {trail}")


# ───────────────────────── 테스트 ─────────────────────────
def test_static_no_click():
    """(v) 정적 근거: 위젯 코드에 페이지 요소를 대신 누르는 호출이 없다."""
    src = (ROOT / "widget/axis-widget.js").read_text(encoding="utf-8")
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith(("*", "//", "/*")))
    bad = [p for p in (r"\.click\(\)", r"dispatchEvent", r"\.submit\(", r"requestSubmit", r"new MouseEvent",
                       r"new KeyboardEvent", r"(?<!\$\('#axis-q'\))\.value\s*=") if re.search(p, code)]
    assert not bad, bad
    RESULTS["static_no_click_calls"] = "0 (click()/dispatchEvent/submit/requestSubmit/MouseEvent/.value= 없음)"


def test_fab_and_candidates(page):
    """(i)(ii)(iii)"""
    page.goto(CTX["origin"] + "/")
    wait_attr(page, "data-ready", "1")
    fab = page.locator("axis-help .fab")
    assert fab.is_visible() and fab.inner_text().strip() == "" and (fab.get_attribute("aria-label") or "").strip() != "", (fab.inner_text(), fab.get_attribute("aria-label"))   # 로고만(글자 없음)
    open_and_ask(page, CANCEL_Q)
    cands = candidates(page)
    # 진행 상태는 서버 세션에 있고 sessionStorage에는 토큰뿐이라, 테스트 훅(data-axis-test)의 state()로 읽는다
    r = page.evaluate("() => window.__axisWidget.state().result")
    goals = [c["goal"]["action_id"] for c in r["candidates"]]
    assert CTX["cancel_action"] in goals[:3], (goals, CTX["cancel_action"])
    steps = preview_steps(page)
    assert steps and steps[-1]["badge"] and steps[-1]["badgeText"] == "되돌릴 수 없음", steps
    assert not any(s["badge"] for s in steps[:-1]), steps
    warn = page.locator("axis-help .preview .warn").inner_text()
    RESULTS["i-iii"] = {"fab": "logo only", "candidates_top3": cands[:3],
                        "cancel_goal_rank": goals.index(CTX["cancel_action"]) + 1,
                        "preview": [s["text"] for s in steps], "warning": warn,
                        "server_latency_ms": r["latency_ms"]}


def test_follow_and_no_click(page):
    """(iv)(v) A: 확인 창까지 따라가고 마지막 버튼은 안 누름 -> hit 0. B: 사용자가 직접 누름 -> hit 정확히 1."""
    srv = CTX["srv"]
    out = {}
    for variant in ("A_stop_before_final", "B_user_clicks_final"):
        srv.hits.clear()
        page.goto(CTX["origin"] + "/")
        open_and_ask(page, CANCEL_Q)
        page.locator("axis-help .start").click()
        trail = follow_until_last(page, pick_name="Order 1003")
        assert phase(page) == "confirm", trail
        assert attr(page, "data-hl") is None, "확인 전에는 테두리가 없어야 함"
        assert page.locator("axis-help .dialog").is_visible()
        show = page.locator("axis-help .dialog .show")
        assert show.is_disabled()
        page.locator("axis-help .dialog .ack").check()
        show.click()
        wait_highlight(page)
        x, y, rect = hl_center(page)
        bb = page.locator("#cc").bounding_box()
        assert abs(bb["x"] - rect[0]) <= 2 and abs(bb["width"] - rect[2]) <= 2, (bb, rect)   # 테두리 = 진짜 버튼
        assert page.url.endswith("/orders/1003"), page.url
        time.sleep(1.0)                                    # 위젯이 뭔가 눌렀다면 이 사이에 요청이 나갔을 것
        hits_before = len(cancel_hits(srv))
        posts_before = [h for h in srv.hits if h[0] != "GET"]
        if variant.startswith("A"):
            page.locator("axis-help .stop").click()
            time.sleep(0.5)
            assert hits_before == 0 and not posts_before, srv.hits
            out[variant] = {"trail": trail, "cancel_hits": len(cancel_hits(srv)), "non_get_hits": posts_before}
        else:
            assert hits_before == 0, srv.hits
            page.mouse.click(x, y)                         # 사람이 직접 누름
            page.wait_for_function(f"() => {W}.getAttribute('data-phase') === 'done'", timeout=5000)
            time.sleep(0.8)
            hits = cancel_hits(srv)
            assert len(hits) == 1, srv.hits
            out[variant] = {"trail": trail, "cancel_hits": len(hits), "hit": hits[0],
                            "bar": page.locator("axis-help .bar .msg").inner_text()}
            page.locator("axis-help .stop").click()
    RESULTS["iv-v"] = out


def test_type_step(page):
    """(x) 입력 단계: 입력칸만 표시하고 값은 안 채움 -> 사용자가 직접 입력 -> 제출 버튼 표시 -> 결과 화면 도착"""
    page.goto(CTX["origin"] + "/orders")
    open_and_ask(page, "상품 검색하고 싶어")
    kinds = [s["text"] for s in preview_steps(page)]
    page.locator("axis-help .start").click()
    wait_highlight(page)
    step0 = page.locator("axis-help .bar .text").inner_text()
    tip = page.evaluate(f"() => {W}.shadowRoot.querySelector('.tip').textContent")
    _, _, rect = hl_center(page)
    box = page.locator("header input[type=search]")
    bb = box.bounding_box()
    assert abs(bb["x"] - rect[0]) <= 2, (bb, rect)
    assert box.input_value() == "", "위젯이 값을 채우면 안 됨"
    click_highlight(page)
    page.keyboard.type("widget")                       # 사용자 값 (위젯은 모름)
    page.keyboard.press("Tab")                         # change 이벤트 -> 다음 단계
    page.wait_for_function(f"() => {W}.getAttribute('data-pos') === '1' && {W}.hasAttribute('data-hl')", timeout=8000)
    step1 = page.locator("axis-help .bar .text").inner_text()
    click_highlight(page)
    page.wait_for_load_state("load")
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'done'", timeout=8000)
    stored = page.evaluate("() => sessionStorage.getItem('axis-widget:mini-admin')")
    RESULTS["x_type_step"] = {"preview": kinds, "step0": step0, "tip": tip, "step1": step1, "final_url": page.url,
                              "widget_storage_after_done": stored,
                              "query_value_in_db": CTX["db_has"]("widget")}
    assert "/search?q=widget" in page.url and RESULTS["x_type_step"]["query_value_in_db"] is False
    page.locator("axis-help .stop").click()


def test_keyboard(page):
    """(xi) 키보드: FAB에 포커스 -> Enter로 열림, 입력칸으로 포커스, Esc로 닫히고 FAB로 돌아옴. aria 속성."""
    page.goto(CTX["origin"] + "/")
    wait_attr(page, "data-ready", "1")
    fab = page.locator("axis-help .fab")
    fab.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(f"() => !{W}.shadowRoot.querySelector('.panel').hidden")
    focused = page.evaluate(f"() => {W}.shadowRoot.activeElement && {W}.shadowRoot.activeElement.id")
    expanded = fab.get_attribute("aria-expanded")
    page.keyboard.press("Escape")
    page.wait_for_function(f"() => {W}.shadowRoot.querySelector('.panel').hidden")
    back = page.evaluate(f"() => {W}.shadowRoot.activeElement && {W}.shadowRoot.activeElement.className")
    voice = page.locator("axis-help .voice")
    RESULTS["xi_keyboard"] = {"focus_after_open": focused, "aria_expanded_open": expanded, "focus_after_esc": back,
                              "fab_aria_label": fab.get_attribute("aria-label"),
                              "voice_count": voice.count(),
                              "info_aria": page.locator("axis-help .info").get_attribute("aria-label")}
    # 음성 입력은 브라우저 음성 인식(Web Speech API)이 있을 때만 버튼이 있고(headless Chromium에는 있음), 눌러 볼 수 있어야 한다
    assert focused == "axis-q" and expanded == "true" and back == "fab" and voice.count() == 1 and not voice.is_disabled()
    assert RESULTS["xi_keyboard"]["info_aria"] == "안내 방식 보기"


def test_detour_and_unknown(page):
    """(vi) 엉뚱한 링크 -> 재경로, 지도 밖 -> 빨강"""
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    page.locator("axis-help .start").click()
    wait_highlight(page)
    src0_before = attr(page, "data-src0")
    page.locator("header nav a", has_text="Help").click()        # 하이라이트 아닌 곳
    page.wait_for_load_state("load")
    page.wait_for_function(f"(h) => {W} && {W}.getAttribute('data-src0') === h && {W}.hasAttribute('data-hl')",
                           arg=CTX["help_state"], timeout=10000)
    msg = page.locator("axis-help .bar .msg").inner_text()
    replan = {"src0_before": src0_before, "src0_after": attr(page, "data-src0"), "help_state": CTX["help_state"],
              "pos": attr(page, "data-pos"), "n": attr(page, "data-n"), "msg": msg}
    page.goto(CTX["origin"] + "/no-such-page")                     # 지도 밖 (404 페이지)
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-tier') === 'red'", timeout=10000)
    red = {"phase": phase(page), "tier": attr(page, "data-tier"),
           "msg": page.locator("axis-help .bar .msg").inner_text(),
           "restart_button": page.locator("axis-help .bar .restart").count(),
           "home_link": page.locator("axis-help .bar a.home").get_attribute("href")}
    assert red["phase"] == "lost" and red["restart_button"] == 1, red
    page.locator("axis-help .stop").click()
    RESULTS["vi"] = {"replan": replan, "unknown": red}


def test_stop(page):
    """(vii) 그만하기 -> 테두리/리스너 제거, 그 뒤 클릭해도 /where 요청 없음"""
    wheres = []
    # 위젯은 이제 /session/check로 위치를 묻는다(/where는 도구용으로 남음). 둘 다 센다
    page.on("request", lambda r: wheres.append(r.url) if r.url.endswith(("/where", "/session/check")) else None)
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    page.locator("axis-help .start").click()
    wait_highlight(page)
    listeners_on = attr(page, "data-listeners")
    page.locator("axis-help .stop").click()
    wait_attr(page, "data-phase", "closed")
    st = {"listeners_while_guiding": listeners_on, "listeners_after": attr(page, "data-listeners"),
          "hl_after": attr(page, "data-hl"),
          "ring_hidden": page.evaluate(f"() => {W}.shadowRoot.querySelector('.ring').hidden"),
          "session_storage": page.evaluate("() => sessionStorage.getItem('axis-widget:mini-admin')")}
    n0 = len(wheres)
    page.locator("main button", has_text="Open filters").click()   # 안내 중이면 /where가 나갔을 클릭
    page.locator("main [role=tab]", has_text="Activity").click()
    time.sleep(1.2)
    st["where_requests_after_stop"] = len(wheres) - n0
    assert st["listeners_after"] == "0" and st["hl_after"] is None and st["ring_hidden"], st
    assert int(listeners_on) > 0 and st["where_requests_after_stop"] == 0 and st["session_storage"] is None, st
    RESULTS["vii"] = st


def test_polluted(browser):
    """(viii) 메인 월드 내장 함수 오염 페이지"""
    CTX["srv"].handler.inject = POLLUTE + tag(CTX["server_url"])
    try:
        page = browser.new_page()
        page.goto(CTX["origin"] + "/")
        open_and_ask(page, CANCEL_Q)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        _, _, rect = hl_center(page)
        bb = page.locator("header nav a", has_text="Orders").bounding_box()
        ok = abs(bb["x"] - rect[0]) <= 2 and abs(bb["y"] - rect[1]) <= 2
        RESULTS["viii"] = {"integrity": attr(page, "data-integrity"),
                           "notice": page.locator("axis-help .bar .integrity").inner_text(),
                           "page_sees_PATCHED": page.evaluate("document.querySelector('nav').getAttribute('aria-label')"),
                           "first_highlight_on_orders_link": ok}
        assert ok, (bb, rect)
        page.locator("axis-help .stop").click()
        page.close()
    finally:
        CTX["srv"].handler.inject = tag(CTX["server_url"])


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, round(p / 100 * (len(xs) - 1))))]


def test_latency(page, runs):
    """(ix) Enter -> 첫 테두리. 위젯 안 측정: preview_ms(Enter→미리보기) + highlight_ms(시작 클릭→테두리)."""
    rows = []
    for _ in range(runs):
        page.goto(CTX["origin"] + "/")
        t0 = time.perf_counter()
        open_and_ask(page, CANCEL_Q)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        wall = (time.perf_counter() - t0) * 1000
        lat = json.loads(attr(page, "data-latency"))
        rows.append({**{k: lat.get(k) for k in ("preview_ms", "highlight_ms", "first_highlight_ms", "server_ms")},
                     "playwright_wall_ms": wall})
        page.locator("axis-help .stop").click()
    out = {}
    for k in ("first_highlight_ms", "preview_ms", "highlight_ms", "server_ms", "playwright_wall_ms"):
        xs = [r[k] for r in rows if r[k] is not None]
        out[k] = {"p50": round(pct(xs, 50), 1), "p95": round(pct(xs, 95), 1), "max": round(max(xs), 1), "n": len(xs)}
    RESULTS["ix_latency"] = out


def test_db_and_llm():
    con = sqlite3.connect(TMP / "axis.db")
    q = lambda s: con.execute(s).fetchall()   # noqa: E731
    RESULTS["db"] = {
        "sessions": q("SELECT COUNT(*) FROM sessions")[0][0],
        "step_events": q("SELECT COUNT(*) FROM step_events")[0][0],
        "llm_calls_sum": q("SELECT COALESCE(SUM(llm_calls),0) FROM step_events")[0][0],
        "by_outcome": dict(q("SELECT outcome, COUNT(*) FROM step_events GROUP BY outcome")),
        "by_verdict": dict(q("SELECT locate_verdict, COUNT(*) FROM step_events GROUP BY locate_verdict")),
        "by_tier": dict(q("SELECT COALESCE(tier,'-'), COUNT(*) FROM step_events GROUP BY tier")),
        "by_ground": dict(q("SELECT COALESCE(ground_result,'-'), COUNT(*) FROM step_events GROUP BY ground_result")),
        "clients": dict(q("SELECT client, COUNT(*) FROM sessions GROUP BY client")),
    }
    con.close()
    assert RESULTS["db"]["llm_calls_sum"] == 0
    assert not CTX["foreign_requests"], CTX["foreign_requests"][:5]


# ───────────────────────── 확장(MV3) ─────────────────────────
def ext_copy(server_port: int, site_port: int) -> Path:
    """extension/을 임시로 복사해 테스트 서버·사이트 포트로 설정만 바꾼다(원본은 운영 서버 주소, 개발용 sites 비어 있음).
    허용 팝업은 자동 시험이 못 누르므로, 이 사본에서만 loopback 호스트 권한을 manifest에 미리 둔다."""
    from tools.sync_extension import stale
    assert not stale(), f"extension 사본이 오래됨: python tools/sync_extension.py ({stale()})"
    d = TMP / "ext"
    shutil.copytree(ROOT / "extension", d)
    cfg = (d / "config.js").read_text()
    cfg = re.sub(r"server:\s*'[^']+'", f"server: 'http://127.0.0.1:{server_port}'", cfg)
    cfg = cfg.replace("sites: []", f"sites: [{{ origin: 'http://127.0.0.1:{site_port}', site: 'mini-admin' }}]")
    cfg = cfg.replace("  lang: 'ko',", "  lang: 'ko',\n  test: true,")   # shadow root open (테스트 훅)
    (d / "config.js").write_text(cfg)
    man = json.loads((d / "manifest.json").read_text())
    man["host_permissions"] = [f"http://127.0.0.1:{server_port}/*", "http://127.0.0.1/*"]
    (d / "manifest.json").write_text(json.dumps(man, ensure_ascii=False))
    return d


def test_extension(p):
    srv = CTX["srv"]
    srv.handler.inject = ""              # 운영자 태그 없음: 확장만 넣음
    ext = ext_copy(CTX["server_port"], CTX["site_port"])
    udd = tempfile.mkdtemp(prefix="axis-ext-ud-")
    try:
        bctx = p.chromium.launch_persistent_context(
            udd, channel="chromium", headless=True, viewport={"width": 1280, "height": 900},
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
    except Exception as e:  # noqa: BLE001
        RESULTS["extension"] = {"status": "launch failed", "error": str(e)[:300]}
        srv.handler.inject = tag(CTX["server_url"])
        # 예전에는 여기서 return해서 확장 검사를 못 해도 PASS로 찍혔다(리뷰 1). 건너뛰려면 --no-extension
        raise RuntimeError("extension launch failed (use --no-extension to skip on purpose)") from e
    try:
        # 위젯은 서비스 워커가 탭 로드 완료를 보고 넣는다(정적 content script가 아님): 워커가 뜬 뒤에 페이지를 연다
        sw = bctx.service_workers[0] if bctx.service_workers else bctx.wait_for_event("serviceworker", timeout=15000)
        for _ in range(50):                  # 워커 스크립트가 끝까지 실행돼 리스너가 달린 뒤에(그 전에 온 탭 이벤트는 사라진다)
            if sw.evaluate("() => typeof getSites") == "function":
                break
            time.sleep(0.1)
        sw.evaluate("() => getSites(true).then(() => 1)")      # 사이트 목록을 미리 받아 둠(첫 탭 로드가 목록 요청을 기다리지 않게)
        RESULTS["extension_sw"] = sw.url.rsplit("/", 1)[-1]
        page = bctx.new_page()
        srv.hits.clear()
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1", timeout=10000)
        main_world = page.evaluate("() => ({observer: typeof window.axisObserve, widget: typeof window.__axisWidget})")
        open_and_ask(page, CANCEL_Q)
        cands = candidates(page)
        page.locator("axis-help .start").click()
        trail = follow_until_last(page, pick_name="Order 1003")
        assert phase(page) == "confirm", trail
        page.locator("axis-help .dialog .ack").check()
        page.locator("axis-help .dialog .show").click()
        wait_highlight(page)
        _, _, rect = hl_center(page)
        bb = page.locator("#cc").bounding_box()
        time.sleep(1.0)
        hits = cancel_hits(srv)
        lat = json.loads(attr(page, "data-latency") or "{}")
        page.locator("axis-help .stop").click()
        RESULTS["extension"] = {"status": "ok (headless chromium, persistent context, --load-extension)",
                                "main_world_sees": main_world, "candidates_top3": cands[:3], "trail": trail,
                                "final_highlight_matches_button": abs(bb["x"] - rect[0]) <= 2,
                                "cancel_hits_before_user_click": len(hits),
                                "integrity": attr(page, "data-integrity"), "latency": lat}
        assert main_world == {"observer": "undefined", "widget": "undefined"}, main_world
        assert not hits and abs(bb["x"] - rect[0]) <= 2
    finally:
        bctx.close()
        shutil.rmtree(udd, ignore_errors=True)
        srv.handler.inject = tag(CTX["server_url"])


# ───────────────────────── gov.uk 쇼케이스 (선택, 외부) ─────────────────────────
def test_govuk(p, max_docs=15):
    import urllib.robotparser
    rp = urllib.robotparser.RobotFileParser("https://www.gov.uk/robots.txt")
    rp.read()
    paths = ["/", "/check-state-pension"]
    allowed = {x: rp.can_fetch("*", "https://www.gov.uk" + x) for x in paths}
    if not all(allowed.values()):
        RESULTS["govuk"] = {"status": "skipped: robots.txt disallows", "allowed": allowed}
        return
    ext = ext_copy(CTX["server_port"], CTX["site_port"]) if not (TMP / "ext").exists() else TMP / "ext"
    udd = tempfile.mkdtemp(prefix="axis-ext-gov-")
    bctx = p.chromium.launch_persistent_context(
        udd, channel="chromium", headless=True, viewport={"width": 1280, "height": 900}, locale="en-GB",
        args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
    docs, statuses = [], []
    out = {"robots": allowed}

    def on_resp(r):
        if r.request.resource_type == "document" and r.frame == r.frame.page.main_frame:
            docs.append(r.url)
            statuses.append(r.status)

    try:
        page = bctx.new_page()
        page.on("response", on_resp)

        def guard():
            t = (page.title() or "").lower()
            if any(s in (429, 403) for s in statuses) or "just a moment" in t or "captcha" in t:
                raise RuntimeError(f"blocked: statuses={statuses} title={t}")
            assert len(docs) <= max_docs, docs

        page.goto("https://www.gov.uk/", wait_until="load")
        guard()
        wait_attr(page, "data-ready", "1", timeout=15000)
        for q in ("연금 얼마 받는지 알고 싶어", "자동차세 내고 싶어"):
            open_and_ask(page, q)
            cands = candidates(page)
            page.locator("axis-help .start").click()
            wait_highlight(page, timeout=15000)
            _, _, rect = hl_center(page)
            text = page.locator("axis-help .bar .text").inner_text()
            name = re.search(r"'([^']+)'", text).group(1)
            bb = page.get_by_role("link", name=name, exact=True).first.bounding_box()
            out[q] = {"candidates_top3": cands[:3], "step": text, "rect": rect,
                      "rect_matches_link": bool(bb) and abs(bb["x"] - rect[0]) <= 3,
                      "latency": json.loads(attr(page, "data-latency"))}
            if q.startswith("연금"):
                time.sleep(1.0)
                click_highlight(page)                     # 사람처럼 직접 눌러 다음 화면(문서 로드 1)
                page.wait_for_load_state("load")
                guard()
                page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'done'", timeout=15000)
                out[q]["after_click"] = {"url": page.url, "phase": phase(page),
                                         "msg": page.locator("axis-help .bar .msg").inner_text()}
                page.locator("axis-help .stop").click()
                time.sleep(1.0)
                page.goto("https://www.gov.uk/", wait_until="load")
                guard()
                wait_attr(page, "data-ready", "1", timeout=15000)
            else:
                page.locator("axis-help .stop").click()
        out["status"] = "ok"
    except Exception as e:  # noqa: BLE001
        out["status"] = f"stopped: {str(e)[:300]}"
    finally:
        out["document_loads"] = len(docs)
        out["documents"] = docs
        out["statuses"] = statuses
        bctx.close()
        shutil.rmtree(udd, ignore_errors=True)
    RESULTS["govuk"] = out


# ───────────────────────── 실행 ─────────────────────────
def test_demo_commands():
    """docs/demo.md 준비 명령 그대로(하위 프로세스): 서버가 지도 루트 + 사이트 폴더(hanbit-living)를 같이 읽고,
    한빛 리빙 픽스처가 운영자 <script>를 넣고, 저장된 실사이트 지도(govuk-demo)는 네트워크 없이 경로를 낸다. LLM 0."""
    import subprocess
    import urllib.request
    from axis.serve.store import load_all
    py, sp, hp = sys.executable, free_port(), free_port()
    try:
        load_all([ROOT / "maps", ROOT / "maps" / "mini-admin"])
        raise AssertionError("같은 site id 두 번이면 ValueError여야 함")
    except ValueError:
        pass
    assert list(load_all(ROOT / "eval" / "maps" / "hanbit-living")) == ["hanbit-living"]   # 사이트 폴더를 바로 줘도 됨
    procs = [subprocess.Popen([py, "-m", "axis.serve", "--maps", "maps", "eval/maps/hanbit-living", "--port", str(sp),
                               "--db", str(TMP / "cmd.db")], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
             subprocess.Popen([py, "-m", "tests.fixtures.widget_v2_site", "--port", str(hp),
                               "--widget", f"http://127.0.0.1:{sp}/widget.js"], cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]

    def get(url):
        return urllib.request.urlopen(url, timeout=5).read().decode()

    def post(path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{sp}{path}", data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=10))
    try:
        for _ in range(60):
            try:
                health = json.loads(get(f"http://127.0.0.1:{sp}/health"))
                html = get(f"http://127.0.0.1:{hp}/")
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise AssertionError(f"demo commands did not start: {[p.poll() for p in procs]}")
        tag_html = f'<script src="http://127.0.0.1:{sp}/widget.js" data-site="hanbit-living" async></script>'
        hb = post("/session", {"site": "hanbit-living", "query": "의자 보러 가고 싶어"})
        gov = post("/session", {"site": "govuk-demo", "query": "연금 얼마 받는지 알고 싶어"})
        out = {"sites": health["sites"], "tag_once": html.count(tag_html),
               "hanbit_top": hb["candidates"][0]["text"], "hanbit_kinds": [s["kind"] for s in hb["plan"]["steps"]],
               "govuk_top": gov["candidates"][0]["text"], "govuk_steps": [s["text"] for s in gov["plan"]["steps"]],
               "llm_calls": hb["llm_calls"] + gov["llm_calls"]}
        RESULTS["demo_commands"] = out
        assert {"mini-admin", "govuk-demo", "hanbit-living"} <= set(out["sites"]), out
        assert out["tag_once"] == 1, out
        assert out["hanbit_top"] == "의자 화면 열기" and out["hanbit_kinds"][0] == "hover", out
        assert out["govuk_top"] == "국가 연금 예상 수령액 확인하기" and "State Pension" in out["govuk_steps"][0], out
        assert out["llm_calls"] == 0, out
    finally:
        for pr in procs:
            pr.terminate()
        for pr in procs:
            try:
                pr.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pr.kill()


def run(name, fn, *a):
    t = time.time()
    try:
        fn(*a)
        print(f"PASS {name} ({time.time() - t:.1f}s)")
        return True
    except Exception:  # noqa: BLE001
        print(f"FAIL {name} ({time.time() - t:.1f}s)")
        traceback.print_exc()
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--govuk", action="store_true")
    ap.add_argument("--no-extension", action="store_true")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    maps_root = prepare_maps(a.rebuild)
    gv = M.load_version(M.resolve_active(maps_root / "mini-admin"))
    CTX["cancel_action"] = next(x.action_id for x in gv.action_list if x.locator and x.locator.name == "Confirm cancel")
    CTX["help_state"] = state_id(gv, "/help")
    CTX["server_port"] = sp = free_port()
    CTX["server_url"] = f"http://127.0.0.1:{sp}"
    server, _ = start_server(maps_root, sp)
    srv, origin = mini_admin.serve(0, tag(CTX["server_url"]))
    CTX.update(srv=srv, origin=origin, site_port=srv.server_address[1], foreign_requests=[])

    def db_has(text):   # axis.db 어디에도 사용자 입력값이 없어야 함 (질문문 query는 제외하고 step_events만 봄)
        con = sqlite3.connect(TMP / "axis.db")
        rows = con.execute("SELECT * FROM step_events").fetchall()
        con.close()
        return any(text in str(v) for r in rows for v in r)
    CTX["db_has"] = db_has
    print(f"maps={maps_root} server={CTX['server_url']} site={origin} db={TMP / 'axis.db'}")
    ok = run("static: widget has no click/dispatch/submit calls", test_static_no_click)
    ok &= run("demo commands: --maps maps + hanbit-living, hanbit <script>, stored gov.uk map offline", test_demo_commands)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.on("request", lambda r: CTX["foreign_requests"].append(r.url)
               if urlparse(r.url).hostname not in ("127.0.0.1", "localhost") else None)
        page = ctx.new_page()
        ok &= run("i-iii FAB, top-3 cancel goal, irreversible badge", test_fab_and_candidates, page)
        ok &= run("iv-v follow highlights; widget never clicks (hit 0 / user click hit 1)", test_follow_and_no_click, page)
        ok &= run("vi detour -> replan; unknown page -> red", test_detour_and_unknown, page)
        ok &= run("x type step: highlight input, user types, submit", test_type_step, page)
        ok &= run("xi keyboard + aria", test_keyboard, page)
        ok &= run("vii stop removes highlight + listeners", test_stop, ctx.new_page())
        ok &= run("viii polluted natives page", test_polluted, ctx)
        ok &= run(f"ix latency x{a.runs}", test_latency, page, a.runs)
        browser.close()
        ok &= run("db: step events + llm_calls=0 + no non-local requests", test_db_and_llm)
        if not a.no_extension:
            ok &= run("extension (MV3 isolated world) same flow", test_extension, p)
        if a.govuk:
            run("gov.uk showcase (optional, external)", test_govuk, p)
    srv.shutdown()
    server.should_exit = True
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    print("ALL PASS" if ok else "SOME FAILED", f"(tmp {TMP})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
