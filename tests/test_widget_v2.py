#!/usr/bin/env python3
"""위젯 v2 회귀 — 가림 인식('먼저 창을 닫으세요'), 동의 창은 대신 안 고름, Esc 안내, 이름 없는 대상 설명, 호버 복합 단계
(점선 부모 + 실선 자식, 자동 다음, 메뉴 닫히면 다시, 키보드, 바로 가기), 반복 3번 멈춤, 관문 인라인 안내, 서버 쪽 보조(브라우저 없음).

    python -m tests.test_widget_v2            # 약 1분, 로컬 픽스처(tests/fixtures/widget_v2_site.py)만, LLM 0

위젯은 eval 하네스와 같은 방법으로 넣는다(Playwright init script + transport, test=true라 shadow root open). 사용자 행동은 전부
진짜 입력(page.mouse / keyboard). 위젯은 페이지 요소를 대신 누르지 않는다: 쿠키 배너는 사용자가 누르기 전까지 남아 있어야 한다.
"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

W = "document.querySelector('axis-help')"
RESULTS: dict = {}
CTX: dict = {}


def attr(page, name):
    return page.evaluate(f"(n) => {W} && {W}.getAttribute(n)", name)


def wait_js(page, js: str, timeout=8000):
    page.wait_for_function(js, timeout=timeout)


def wait_attr(page, name, value, timeout=8000):
    page.wait_for_function(f"([n, v]) => {W} && {W}.getAttribute(n) === v", arg=[name, value], timeout=timeout)


def shadow_text(page, sel):
    return page.evaluate(f"(s) => {{ const e = {W}.shadowRoot.querySelector(s); return e && !e.hidden ? e.textContent : null; }}", sel)


def rect_of(page, css):
    return page.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); "
                         "return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(','); }", css)


def ring_on(page, css):
    """주 테두리(data-hl-rect)가 그 요소 위인가."""
    return attr(page, "data-hl-rect") == rect_of(page, css)


def wait_ring(page, css, timeout=8000):
    """주 테두리가 그 요소로 옮겨 갈 때까지(우회가 끝나고 원래 단계)."""
    page.wait_for_function("""(s) => { const h = document.querySelector('axis-help'), e = document.querySelector(s);
      if (!h || !e || h.hasAttribute('data-detour')) return false; const r = e.getBoundingClientRect();
      return h.getAttribute('data-hl-rect') === [r.left, r.top, r.width, r.height].map(Math.round).join(','); }""", arg=css, timeout=timeout)
    return True


def session(path: str, query: str, patch=None, init=None):
    """새 컨텍스트 + 위젯 + 요청 -> (ctx, page, sys). patch(path, body, res)로 서버 응답을 고칠 수 있다(관문 시험)."""
    from eval.systems.map_widget import MapWidget
    env = CTX["env"]
    sysm = MapWidget(env)
    if patch:
        orig = sysm._send
        sysm._send = lambda p, b: patch(p, b, orig(p, b))
    ctx = env.new_context("hanbit-living")
    if init:
        ctx.add_init_script(init)
    sysm.setup(ctx, "hanbit-living")
    page = ctx.new_page()
    page.goto(CTX["origin"] + path)
    turn = sysm.begin(page, query)
    return ctx, page, sysm, turn


# ───────────── 가림 ─────────────
def test_cookie_close():
    """쿠키 배너가 바닥글 링크를 가림 -> 닫기(×, 이름 '닫기')만 가리킴. 동의/거부는 안 가리킴. 사용자가 누르면 원래 단계로."""
    ctx, page, _, turn = session("/", "매장 찾기")
    try:
        wait_attr(page, "data-detour", "close")
        out = {"turn": turn.kind, "ring_on_x": ring_on(page, "#cookie .x"), "text": shadow_text(page, ".bar .text"),
               "tip": shadow_text(page, ".tip"), "ring_cls": page.evaluate(f"() => {W}.shadowRoot.querySelector('.ring').className")}
        page.wait_for_timeout(800)
        out["banner_still_there"] = page.evaluate("() => !!document.getElementById('cookie')")   # 위젯이 대신 안 닫음
        out["choice_made"] = page.evaluate("() => sessionStorage.getItem('hb-cookie')")
        page.locator("#cookie .x").click()                    # 사용자(진짜 클릭)
        out["after_ring_on_target"] = wait_ring(page, "footer a:nth-of-type(2)")
        assert out["ring_on_x"] and out["text"] == "먼저 이 창을 닫으세요" and "닫기" in out["tip"] and "detour" in out["ring_cls"], out
        assert out["banner_still_there"] and out["choice_made"] is None, out
        assert out["after_ring_on_target"], out
        RESULTS["cookie_close"] = out
    finally:
        ctx.close()


def test_consent_choose():
    """닫기 없이 동의/거부만 있는 배너: 테두리 없이 '직접 고르세요' 안내만. 어느 버튼에도 테두리를 그리지 않는다."""
    ctx, page, _, turn = session("/", "매장 찾기", init="sessionStorage.setItem('hb-strict', '1')")
    try:
        wait_attr(page, "data-detour", "choose")
        page.wait_for_timeout(500)
        out = {"turn": turn.kind, "hl": attr(page, "data-hl"), "msg": shadow_text(page, ".bar .msg"),
               "banner": page.evaluate("() => !!document.getElementById('cookie')")}
        assert turn.kind == "overlay" and turn.note == "choose" and out["hl"] is None, out
        assert "직접 고르세요" in (out["msg"] or "") and out["banner"], out
        page.locator("#cookie .rej").click()                   # 사용자가 고르면 이어서
        out["after"] = wait_ring(page, "footer a:nth-of-type(2)")
        assert out["after"], out
        RESULTS["consent_choose"] = out
    finally:
        ctx.close()


def test_consent_later_not_pointed():
    """동의 창의 '나중에'도 고르기(거절)라 닫기로 안 본다: 동의/거부/나중에만 있으면 여전히 '직접 고르세요'."""
    ctx, page, _, turn = session("/", "매장 찾기", init="sessionStorage.setItem('hb-strict', 'later')")
    try:
        wait_attr(page, "data-detour", "choose")
        out = {"later_btn": page.evaluate("() => !!document.querySelector('#cookie .later')"), "hl": attr(page, "data-hl")}
        assert out["later_btn"] and out["hl"] is None, out
        RESULTS["consent_later"] = out
    finally:
        ctx.close()


def test_survey_dialog_return():
    """설문 창이 본문 링크를 가림 -> '닫기' 버튼. 창이 (클릭 없이) 사라져도 MutationObserver로 원래 단계로."""
    ctx, page, _, turn = session("/furniture/", "공방 이야기 읽고 싶어")
    try:
        wait_attr(page, "data-detour", "close")
        out = {"ring_on_close": ring_on(page, "#survey .close-sv"), "tip": shadow_text(page, ".tip")}
        page.evaluate("() => __hb.gone('survey')")             # 페이지가 스스로 창을 닫음(타이머 등)
        out["back_on_target"] = wait_ring(page, "main a[href='/story/']")
        assert out["ring_on_close"] and "Esc" in out["tip"] and out["back_on_target"], out
        RESULTS["survey_return"] = out
    finally:
        ctx.close()


def test_escape_only():
    """닫기 버튼 없는 창: Esc 안내. 사용자가 Esc를 누르면 원래 단계."""
    ctx, page, _, turn = session("/events/", "가을 특가 이벤트 보고 싶어")
    try:
        wait_attr(page, "data-detour", "escape")
        out = {"turn": turn.kind, "msg": shadow_text(page, ".bar .msg"), "hl": attr(page, "data-hl")}
        page.keyboard.press("Escape")
        out["after"] = wait_ring(page, "main a[href='/events/fall/']")
        assert turn.kind == "overlay" and "Esc" in (out["msg"] or "") and out["hl"] is None and out["after"], out
        RESULTS["escape_only"] = out
    finally:
        ctx.close()


def test_late_dialog():
    """테두리를 그린 뒤에 뜬 창(타이머 설문)도 잡아서 '먼저 창을 닫으세요'로 바꾼다."""
    ctx, page, _, turn = session("/", "회사 소개 보고 싶어", init="sessionStorage.setItem('hb-cookie', '1')")
    try:
        wait_ring(page, "footer a:nth-of-type(1)")
        page.evaluate("""() => { const d = document.createElement('div'); d.id = 'late'; d.setAttribute('role', 'dialog');
          d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;height:300px;background:#fff;z-index:70';
          d.innerHTML = '<p>설문에 참여해 주세요</p><button type="button" aria-label="설문 닫기">×</button>'; document.body.appendChild(d);
          d.querySelector('button').onclick = () => d.remove(); }""")
        wait_attr(page, "data-detour", "close")
        out = {"ring_on_close": ring_on(page, "#late button")}
        page.locator("#late button").click()
        out["back"] = wait_ring(page, "footer a:nth-of-type(1)")
        assert out["ring_on_close"] and out["back"], out
        RESULTS["late_dialog"] = out
    finally:
        ctx.close()


def test_fixed_menu_cover():
    """닫을 것 없는 고정 메뉴(퀵메뉴)가 대상을 가림: Esc 안내/우회 없이 테두리 + '일부 가려져 있어요'."""
    quick = ("sessionStorage.setItem('hb-cookie', '1'); document.addEventListener('DOMContentLoaded', () => {"
             " const q = document.createElement('div'); q.className = 'float-box';"
             " q.style.cssText = 'position:fixed;left:0;bottom:0;width:260px;height:160px;background:#eee;z-index:40';"
             " q.innerHTML = '<a href=\"/events/\">빠른 메뉴</a>'; document.body.appendChild(q); });")
    ctx, page, _, turn = session("/", "회사 소개 보고 싶어", init=quick)
    try:
        wait_attr(page, "data-covered", "1")
        out = {"detour": attr(page, "data-detour"), "on": ring_on(page, "footer a:nth-of-type(1)"), "msg": shadow_text(page, ".bar .msg")}
        assert out["detour"] is None and out["on"] and "화면에 붙어 있는 메뉴" in (out["msg"] or ""), out
        RESULTS["fixed_menu_cover"] = out
    finally:
        ctx.close()


def test_unnamed_target():
    """이름 없는 아이콘 버튼: 위치/영역/아이콘만으로 설명(이름은 안 지어냄)."""
    ctx, page, _, turn = session("/", "장바구니 보기")
    try:
        wait_attr(page, "data-hl", "1")
        out = {"tip": shadow_text(page, ".tip"), "text": shadow_text(page, ".bar .text"), "on": ring_on(page, "button.cart")}
        assert out["on"] and "이름 없는 요소: 화면 오른쪽 위, 머리글 안의 아이콘" in out["tip"], out
        assert "장바구니" not in out["tip"] and "이름 없는 요소" in out["text"], out
        RESULTS["unnamed"] = out
    finally:
        ctx.close()


# ───────────── 호버 ─────────────
def mouse_to(page, css):
    b = page.locator(css).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=4)


def test_hover_composite():
    """호버 단계: 부모 점선 + '누르지 말고 올려만' -> 마우스 올림 -> 자식 보이면 자동 다음(서버 pos 1), 부모는 둘째 점선 테두리.
    마우스를 치우면(메뉴 닫힘) 부모를 다시 가리키고, 다시 올리면 자식."""
    ctx, page, _, turn = session("/", "의자 보러 가고 싶어")
    try:
        P, C = "nav li.mega:nth-of-type(1) > a", "nav li.mega:nth-of-type(1) .panel a[href='/furniture/chairs/']"
        out = {"kind": attr(page, "data-kind"), "ring_cls": page.evaluate(f"() => {W}.shadowRoot.querySelector('.ring').className"),
               "tip": shadow_text(page, ".tip"), "on_parent": ring_on(page, P)}
        assert out["kind"] == "hover" and "hover" in out["ring_cls"] and out["on_parent"], out
        assert "누르지 말고 올려만" in out["tip"], out
        mouse_to(page, P)
        wait_attr(page, "data-pos", "1")
        wait_js(page, f"() => {W}.hasAttribute('data-ring2-rect')")
        out.update(child_on=ring_on(page, C), ring2_parent=attr(page, "data-ring2-rect") == rect_of(page, P))
        assert out["child_on"] and out["ring2_parent"], out
        page.mouse.move(640, 700)                             # 메뉴 닫힘
        wait_attr(page, "data-hover", "reopen")
        out.update(reopen_on_parent=ring_on(page, P), reopen_tip=shadow_text(page, ".tip"))
        mouse_to(page, P)
        wait_attr(page, "data-hover", "child")
        out["child_again"] = ring_on(page, C)
        assert out["reopen_on_parent"] and "다시 마우스를" in out["reopen_tip"] and out["child_again"], out
        page.mouse.move(640, 700)
        page.reload()                                         # 메뉴 안 단계에서 페이지를 새로 열어도(위젯 새로 시작) 부모를 다시 가리킴
        wait_attr(page, "data-hover", "reopen", timeout=10000)
        out["after_reload_on_parent"] = ring_on(page, P)
        assert out["after_reload_on_parent"] and attr(page, "data-pos") == "1", out
        mouse_to(page, P)
        wait_attr(page, "data-hover", "child")
        mouse_to(page, C)
        page.mouse.down(); page.mouse.up()                    # 사용자가 자식을 누름
        page.wait_for_url("**/furniture/chairs/")
        wait_attr(page, "data-phase", "done")
        out["done"] = True
        RESULTS["hover_composite"] = out
    finally:
        ctx.close()


def test_hover_keyboard():
    """키보드 대안: '키보드로 메뉴 열기' -> 부모에 포커스(:focus-within으로 열림) -> 자동 다음."""
    ctx, page, _, turn = session("/", "배송 조회하고 싶어")
    try:
        page.locator("axis-help .kbopen").click()
        wait_attr(page, "data-pos", "1")
        out = {"focus": page.evaluate("() => document.activeElement.textContent"), "msg": shadow_text(page, ".bar .msg"),
               "child_on": ring_on(page, "a[href='/help/delivery/']")}
        assert out["focus"] == "고객센터" and out["child_on"], out
        RESULTS["hover_keyboard"] = out
    finally:
        ctx.close()


def test_hover_direct():
    """메뉴가 안 열리는 페이지(:hover 막힘): 마우스를 올리고 잠시 뒤 '바로 가기'. 위젯은 사용자가 그 버튼을 눌러야만 이동."""
    ctx, page, _, turn = session("/", "의자 보러 가고 싶어")
    try:
        page.add_style_tag(content=".mega .panel{display:none!important}")
        mouse_to(page, "nav li.mega:nth-of-type(1) > a")
        wait_attr(page, "data-direct", "1", timeout=6000)
        out = {"url_before": page.url, "note": page.evaluate(f"() => {W}.shadowRoot.querySelector('.extra').textContent")}
        page.wait_for_timeout(300)
        assert page.url == out["url_before"], "위젯이 스스로 이동함"
        page.locator("axis-help .direct").click()
        page.wait_for_url("**/furniture/chairs/")
        wait_attr(page, "data-phase", "done")
        out["went"] = page.url
        assert "바로 가기" in out["note"], out
        RESULTS["hover_direct"] = out
    finally:
        ctx.close()


# ───────────── 반복 ─────────────
def test_repeat_stop():
    """테두리를 눌러도 앞으로 안 감(페이지가 링크를 막음) -> 같은 단계 3번째에서 멈추고 고르게 함(다시 찾기/가는 길 보기/그만)."""
    ctx, page, _, turn = session("/", "자주 묻는 질문 보고 싶어")
    try:
        page.locator("#cookie .x").click()                    # 배너는 먼저 사용자가 닫음
        wait_ring(page, "footer a[href='/faq/']")
        page.evaluate("() => document.querySelector(\"footer a[href='/faq/']\").addEventListener('click', e => e.preventDefault())")
        for _ in range(3):                                    # 엉뚱한 곳 클릭은 반복으로 안 셈
            page.locator("main h1").click()
            page.wait_for_timeout(500)
        out0 = {"stuck_after_stray": attr(page, "data-stuck")}
        assert out0["stuck_after_stray"] is None, out0
        for _ in range(2):
            page.locator("footer a[href='/faq/']").click()
            page.wait_for_timeout(700)
        wait_attr(page, "data-stuck", "1")
        out = {"phase": attr(page, "data-phase"), "hl": attr(page, "data-hl"), "count": shadow_text(page, ".count"),
               "buttons": page.evaluate(f"() => Array.from({W}.shadowRoot.querySelectorAll('.extra button')).map(b => b.textContent)")}
        page.locator("axis-help .route-toggle").click()
        out["route"] = page.evaluate(f"() => Array.from({W}.shadowRoot.querySelectorAll('.route li')).map(l => l.textContent)")
        page.locator("footer a[href='/faq/']").click()          # 멈춘 뒤에는 조용히 다시 그리지 않음
        page.wait_for_timeout(700)
        out["hl_after_click"] = attr(page, "data-hl")
        assert out["phase"] == "lost" and out["hl"] is None and out["count"] == "길을 잃었어요", out
        assert out["buttons"][:3] == ["여기서 다시 찾기", "가는 길 보기", "안내 그만하기"], out
        assert out["route"] and out["route"][0].endswith("← 지금") and out["hl_after_click"] is None, out
        page.locator("axis-help .restart").click()             # 다시 찾기 -> 다시 안내
        wait_attr(page, "data-hl", "1")
        RESULTS["repeat_stop"] = out
    finally:
        ctx.close()


# ───────────── 관문 ─────────────
def gate_patch(path, body, res):
    """feat/builder-v02의 step_payload처럼 gate/notice를 붙이고 hint에도 notice를 이어 붙인다('장바구니'로 가는 단계만)."""
    note = "누르면 신청서 화면으로 가요. 내용을 보내기 전에는 아무 일도 일어나지 않아요."
    def fix(st):
        if st and (st.get("dst_title") == "장바구니"):
            st.update(gate="apply", notice=note, hint=note)
    for st in ((res.get("plan") or {}).get("steps") or []) + [res.get("step")]:
        fix(st)
    return res


def test_gate_inline():
    """관문 단계(gate=apply, 확인 필요 없음): 모달 없이 단계 옆 한 줄 + 미리보기 배지. hint에 같은 글이 있어도 한 번만."""
    ctx, page, _, turn = session("/", "장바구니 보기", patch=gate_patch)
    try:
        wait_attr(page, "data-gate", "apply")
        out = {"gate": shadow_text(page, ".bar .gate"), "dialog_hidden": page.evaluate(f"() => {W}.shadowRoot.querySelector('.dialog').hidden"),
               "text": shadow_text(page, ".bar .text"), "hint": shadow_text(page, ".bar .hint"), "phase": attr(page, "data-phase")}
        assert out["phase"] == "guide" and out["dialog_hidden"] and out["gate"].startswith("누르면 신청서 화면"), out
        assert "신청서" not in out["text"], out                 # hint에서 같은 글은 뺌
        assert "신청서" not in (out["hint"] or ""), out         # feat/ui-redesign: 손 라벨은 .hint 줄로 옮겨서 거기도 봄
        RESULTS["gate_inline"] = out
    finally:
        ctx.close()


def test_gate_missing_field():
    """gate 칸이 없는 지도(main의 rev3)에서는 관문 줄이 안 보이고 기존대로."""
    ctx, page, _, turn = session("/", "회사 소개 보고 싶어")
    try:
        wait_attr(page, "data-hl", "1")
        out = {"gate": shadow_text(page, ".bar .gate"), "attr": attr(page, "data-gate")}
        assert out["gate"] is None and out["attr"] is None, out
        RESULTS["gate_missing"] = out
    finally:
        ctx.close()


def test_preview_gate_badge():
    """미리보기: 관문 단계에 '신청 화면' 배지(빨간 되돌릴 수 없음 배지 아님)."""
    from eval.systems.map_widget import MapWidget
    env = CTX["env"]
    sysm = MapWidget(env)
    orig = sysm._send
    sysm._send = lambda p, b: gate_patch(p, b, orig(p, b))
    ctx = env.new_context("hanbit-living")
    sysm.setup(ctx, "hanbit-living")
    page = ctx.new_page()
    try:
        page.goto(CTX["origin"] + "/")
        page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'")
        page.locator("axis-help .fab").click()
        page.locator("axis-help #axis-q").fill("장바구니 보기")
        page.locator("axis-help #axis-q").press("Enter")
        wait_attr(page, "data-phase", "preview")
        badges = page.evaluate(f"() => Array.from({W}.shadowRoot.querySelectorAll('.preview .badge')).map(b => [b.className, b.textContent])")
        assert badges == [["badge gate", "신청 화면"]], badges
        RESULTS["preview_gate_badge"] = badges
    finally:
        ctx.close()


# ───────────── 서버 쪽 (브라우저 없음) ─────────────
def test_server_parts():
    from axis.serve.session import decide, public_step
    from axis.serve.store import load_site, locate, make_plan
    sm = load_site(ROOT / "eval" / "maps" / "hanbit-living")
    gv = sm.gv
    home = next(s.state_id for s in gv.state_list if s.url_template == "/" and not s.ui.expanded)
    chairs = next(s.state_id for s in gv.state_list if s.url_template == "/furniture/*")
    p = make_plan(sm, home, {"state_id": chairs})
    st = p["steps"]
    out = {"kinds": [s["kind"] for s in st], "hover": st[0].get("hover")}
    assert out["kinds"] == ["hover", "click"] and out["hover"] == {"parent_click": "navigates", "child_url": "/furniture/*"}, out
    other_hover = next(s.state_id for s in gv.state_list if s.url_template == "/" and s.ui.expanded and s.state_id != st[1]["src"])
    w = lambda sid, cands=(): {"state_id": sid, "verdict": "same", "candidates": [{"state_id": c, "verdict": "uncertain"} for c in cands]}  # noqa: E731
    # 위젯이 '메뉴가 열림'을 알리면(filled) 다른 메뉴의 호버 화면으로 보여도 후보에 기대 화면이 있으면 다음으로
    out["adv"] = decide(p, 0, w(other_hover, [st[1]["src"]]), {0})["kind"]
    out["no_fill"] = decide(p, 0, w(other_hover, [st[1]["src"]]), set())["kind"]    # 옛 위젯(알림 없음): 예전 규칙 그대로
    out["stay_base"] = decide(p, 1, w(home), {0})["kind"]                            # 호버 다음 단계에서 기본 화면으로 보임: 뒤로 안 감
    out["back_old"] = decide(p, 1, w(home), set())["kind"]
    p3 = {"goal": {}, "goal_state": "Z", "steps": [{"kind": "hover", "src": "A", "in_place": False},
                                                    {"kind": "click", "src": "H", "in_place": False},
                                                    {"kind": "click", "src": "C", "in_place": False}]}
    out["forward_first"] = decide(p3, 1, w("C", ["A"]), {0})     # 앞으로 가는 판정이 '호버 다음 단계 그대로'보다 먼저
    assert out["forward_first"] == {"kind": "advance", "pos": 2}, out
    assert out["adv"] == "advance" and out["no_fill"] == "replan" and out["stay_base"] == "stay" and out["back_old"] == "back", out
    # 지도에 없는 창(설문)이 떠 있으면 그 창을 빼고 맞춤
    fur = next(s for s in gv.state_list if s.url_template == "/furniture")
    snap = {"url": "/furniture/", "ui": {"overlays": ["dialog:고객 만족도 설문"]}, "signature": fur.signature.model_dump(mode="json")}
    loc = locate(sm, snap)
    out["locate_ignored"] = loc.get("ignored_overlays")
    assert loc["state_id"] and gv.states[loc["state_id"]].url_template == "/furniture" and out["locate_ignored"] == ["dialog:고객 만족도 설문"], loc
    # 반대: 지도는 창이 뜬 화면만 아는데(data.go.kr 설문) 사용자가 닫음 -> 그 창을 넣어 맞춤
    dg = load_site(ROOT / "maps" / "datago")
    home = next(s for s in dg.gv.state_list if s.ui.overlays and s.url_template == "/")
    ui_closed = {**home.ui.model_dump(mode="json"), "overlays": []}
    loc2 = locate(dg, {"url": "/", "ui": ui_closed, "signature": home.signature.model_dump(mode="json")})
    out["missing"] = loc2.get("missing_overlays")
    assert loc2["state_id"] == home.state_id and out["missing"] == list(home.ui.overlays), loc2
    # 다음 단계 locator는 확인이 필요 없을 때만
    nxt = {"locator": {"name": "x"}, "confirm": True}
    assert public_step(nxt, not nxt["confirm"])["locator"] is None
    RESULTS["server_parts"] = out


def main() -> int:
    from eval.env import Env
    CTX["env"] = Env()
    CTX["origin"] = CTX["env"].origins["hanbit-living"]
    tests = [test_server_parts, test_cookie_close, test_consent_choose, test_consent_later_not_pointed, test_survey_dialog_return, test_escape_only, test_late_dialog, test_fixed_menu_cover,
             test_unnamed_target, test_hover_composite, test_hover_keyboard, test_hover_direct, test_repeat_stop,
             test_gate_inline, test_gate_missing_field, test_preview_gate_badge]
    ok = 0
    t0 = time.time()
    try:
        for t in tests:
            try:
                t()
                ok += 1
                print(f"PASS {t.__name__}")
            except Exception:  # noqa: BLE001
                print(f"FAIL {t.__name__}")
                traceback.print_exc()
        hits = CTX["env"].hits("hanbit-living")
        post = [h for h in hits if h[0] != "GET"]
        print(f"fixture POST hits {len(post)}")
        if post:
            ok -= 1
    finally:
        CTX["env"].close()
    print(f"{ok}/{len(tests)} passed in {time.time() - t0:.0f}s")
    return 0 if ok == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
