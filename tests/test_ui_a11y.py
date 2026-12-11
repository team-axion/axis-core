#!/usr/bin/env python3
"""위젯 접근성 검사 (feat/ui-redesign, docs/ui-redesign.md §5): 키보드만으로 끝까지, aria-live, 포커스 관리, reduced-motion,
대비(계산된 색, 캔버스로 sRGB 변환), 누르는 곳 크기, 어두운/적대적 호스트 페이지, 문구 규칙.

    python -m tests.test_ui_a11y            # 약 30초, 로컬 픽스처만, LLM 0

axe-core는 이 venv에 없어서(내려받지 않음) 같은 기준을 직접 잰다: WCAG 2.2 1.4.3(글자 4.5:1), 1.4.11(UI 경계 3:1),
2.1.1(키보드), 2.4.3(포커스 순서), 2.4.7/2.4.11(포커스 보임), 2.5.8(누르는 곳, 여기서는 44px로 더 엄격), 4.1.3(상태 알림).
"""
from __future__ import annotations

import re
import sys
import time
import traceback
from pathlib import Path

from tests import test_demo_e2e as E
from tests.test_demo_e2e import W, CANCEL_Q, attr, open_and_ask, wait_attr, wait_highlight

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.fixtures import mini_admin  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS: dict = {}
CTX: dict = {}

# 위젯 안에서 지금 포커스가 있는 요소(shadow root 안)
ACTIVE = f"""() => {{ const a = {W}.shadowRoot.activeElement; if (!a) return document.activeElement === {W} ? 'host' :
  (document.activeElement && (document.activeElement.textContent || document.activeElement.tagName).trim().slice(0, 40));
  return (a.className || a.id || a.tagName) + '|' + (a.textContent || '').trim().slice(0, 40); }}"""

# 계산된 색을 캔버스로 sRGB로 바꿔 WCAG 대비를 잰다(oklch 그대로 나오는 값도 됨). 배경은 위로 올라가며 처음 불투명한 것
CONTRAST = f"""(scope) => {{
  const r = {W}.shadowRoot, cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const cx = cv.getContext('2d', {{willReadFrequently: true}});
  const rgb = (c) => {{ cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = c; cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; }};
  const lum = ([R, G, B]) => {{ const f = v => (v /= 255) <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    return 0.2126 * f(R) + 0.7152 * f(G) + 0.0722 * f(B); }};
  const ratio = (a, b) => {{ const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }};
  const bg = (e) => {{ for (let n = e; n && n !== r; n = n.parentNode instanceof ShadowRoot ? null : n.parentElement) {{
      const c = rgb(getComputedStyle(n).backgroundColor); if (c[3] > 0.95) return c; }} return null; }};
  const out = [];
  for (const e of r.querySelectorAll(scope)) {{
    if (!e.offsetParent && getComputedStyle(e).position !== 'fixed') continue;
    const own = Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own || e.classList.contains('q')) continue;   // .q = 칩 안의 따옴표(글자는 남기고 크기 0으로 숨김)
    const cs = getComputedStyle(e), fg = rgb(cs.color), b = bg(e);
    if (!b) {{ out.push({{el: e.className || e.tagName, text: e.textContent.trim().slice(0, 30), ratio: 0, why: 'no bg'}}); continue; }}
    out.push({{el: e.className || e.tagName, text: e.textContent.trim().slice(0, 30), ratio: Math.round(ratio(fg, b) * 100) / 100,
              size: parseFloat(cs.fontSize)}});
  }}
  return out; }}"""

SIZES = f"""() => Array.from({W}.shadowRoot.querySelectorAll('button, input:not(.ack), a, label:has(.ack)'))   // 체크박스는 감싼 label(44px)이 누르는 곳
  .filter(e => e.offsetParent !== null || getComputedStyle(e).position === 'fixed')
  .filter(e => e.getBoundingClientRect().width > 0)
  .map(e => {{ const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return {{ cls: e.className || e.tagName, h: Math.round(b.height), w: Math.round(b.width), font: parseFloat(cs.fontSize) }}; }})"""


def tab_to(page, pred, key="Tab", limit=40):
    """Tab(또는 Shift+Tab)을 눌러 pred(위젯 안 포커스 문자열)가 맞을 때까지. 누른 횟수를 돌려준다."""
    for i in range(1, limit + 1):
        page.keyboard.press(key)
        a = page.evaluate(ACTIVE) or ""
        if pred(a):
            return i
    raise AssertionError(f"{key} {limit}번 안에 못 감, 마지막 포커스 {page.evaluate(ACTIVE)}")


def live(page) -> str:
    return page.evaluate(f"() => {W}.shadowRoot.querySelector('.sr-live').textContent")


def test_keyboard_flow(page):
    """FAB부터 마지막 확인 창, 위험 버튼 테두리, 그만하기까지 마우스 없이. 위젯은 아무것도 누르지 않는다(POST 0)."""
    srv = CTX["srv"]
    srv.hits.clear()
    page.goto(CTX["origin"] + "/")
    wait_attr(page, "data-ready", "1")
    out, steps = {}, []
    page.locator("axis-help .fab").focus()                              # 페이지에서 Tab으로 오는 것과 같음(호스트가 문서 끝)
    page.keyboard.press("Enter")
    out["after_open"] = page.evaluate(ACTIVE)
    page.keyboard.type(CANCEL_Q)
    page.keyboard.press("Enter")
    wait_attr(page, "data-phase", "preview")
    out["tabs_to_start"] = tab_to(page, lambda a: a.startswith("start"))
    page.keyboard.press("Enter")
    wait_highlight(page)
    out["after_start"] = page.evaluate(ACTIVE)
    steps.append(live(page))
    tab_to(page, lambda a: a.startswith("goto"))
    page.keyboard.press("Enter")                                         # 테두리 친 요소로 포커스만
    out["page_focus_after_goto"] = page.evaluate("() => document.activeElement && document.activeElement.textContent.trim()")
    page.keyboard.press("Enter")                                         # 사용자가 직접 누름(키보드)
    page.wait_for_load_state("load")
    wait_attr(page, "data-phase", "pick")
    out["shift_tabs_to_item"] = tab_to(page, lambda a: a.startswith("pick|Order 1003"), key="Shift+Tab")
    page.keyboard.press("Enter")
    wait_highlight(page)
    out["after_pick"] = page.evaluate(ACTIVE)
    steps.append(live(page))
    tab_to(page, lambda a: a.startswith("goto"))
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_load_state("load")
    wait_attr(page, "data-phase", "confirm")
    page.wait_for_timeout(100)
    out["confirm_focus"] = page.evaluate(ACTIVE)
    steps.append(live(page))
    page.keyboard.press("Space")
    out["show_enabled"] = page.evaluate(f"() => !{W}.shadowRoot.querySelector('.dialog .show').disabled")
    tab_to(page, lambda a: a.startswith("show"))
    page.keyboard.press("Enter")
    wait_highlight(page)
    rect = [int(x) for x in attr(page, "data-hl-rect").split(",")]
    bb = page.locator("#cc").bounding_box()
    out["ring_on_cc"] = abs(bb["x"] - rect[0]) <= 2 and abs(bb["width"] - rect[2]) <= 2
    out["after_confirm"] = page.evaluate(ACTIVE)
    steps.append(live(page))
    out["focus_ring"] = page.evaluate(f"""() => {{ const a = {W}.shadowRoot.activeElement; const cs = getComputedStyle(a);
      return cs.outlineStyle + ' ' + cs.outlineWidth; }}""")
    tab_to(page, lambda a: a.startswith("stop"), key="Shift+Tab")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    out["after_stop"] = page.evaluate(ACTIVE)
    out["phase_after_stop"] = attr(page, "data-phase")
    out["posts"] = [h for h in srv.hits if h[0] != "GET"]
    out["live"] = steps
    RESULTS["keyboard_flow"] = out
    assert out["after_open"].startswith("axis-q") or "axis-q" in out["after_open"], out
    assert out["after_start"].startswith("text") and out["after_pick"].startswith("text"), out
    assert out["page_focus_after_goto"] == "Orders", out
    assert out["confirm_focus"].startswith("ack") and out["show_enabled"] and out["ring_on_cc"], out
    assert out["after_confirm"].startswith("text") and out["focus_ring"].startswith("solid"), out
    assert out["after_stop"].startswith("fab") and out["phase_after_stop"] == "closed" and not out["posts"], out
    assert steps[0].startswith("단계 1 / 3") and steps[1].startswith("단계 2 / 3"), steps
    assert steps[2].startswith("누르면 되돌릴 수 없어요") and steps[3].startswith("단계 3 / 3"), steps


def test_live_regions(page):
    """상태 알림: 찾기 결과(.status), 단계 메시지(.msg), 단계 바뀜(.sr-live, 단계가 바뀔 때만 글이 바뀜)."""
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    roles = page.evaluate(f"""() => {{ const r = {W}.shadowRoot, g = s => r.querySelector(s);
      return {{ status: [g('.status').getAttribute('role'), g('.status').getAttribute('aria-live')],
               msg: [g('.msg').getAttribute('role'), g('.msg').getAttribute('aria-live')],
               live: [g('.sr-live').getAttribute('aria-live'), g('.sr-live').getAttribute('aria-atomic')],
               dialog: [g('.dialog').getAttribute('role'), g('.dialog').getAttribute('aria-labelledby'), g('.dialog').getAttribute('aria-describedby')],
               ring: g('.ring').getAttribute('aria-hidden'), panel: [g('.panel').getAttribute('role'), g('.panel').getAttribute('aria-labelledby')] }}; }}""")
    page.locator("axis-help .start").click()
    wait_highlight(page)
    first = live(page)
    # 같은 단계를 다시 그려도(스크롤, DOM 변화) 알림 글은 그대로
    page.mouse.wheel(0, 200)
    page.wait_for_timeout(400)
    again = live(page)
    page.locator("axis-help .stop").click()
    RESULTS["live_regions"] = {"roles": roles, "first": first, "again": again}
    assert roles["status"] == ["status", "polite"] and roles["msg"] == ["status", "polite"], roles
    assert roles["live"] == ["polite", "true"] and roles["dialog"] == ["alertdialog", "axis-dlg-t", "axis-dlg-d"], roles
    assert roles["ring"] == "true" and roles["panel"] == ["dialog", "axis-title"], roles
    assert first.startswith("단계 1 / 3") and again == first, (first, again)


def test_reduced_motion(browser):
    out = {}
    for motion in ("reduce", "no-preference"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, reduced_motion=motion)
        page = ctx.new_page()
        page.goto(CTX["origin"] + "/")
        open_and_ask(page, CANCEL_Q)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        out[motion] = page.evaluate(f"""() => {{ const r = {W}.shadowRoot, ring = r.querySelector('.ring'), a = getComputedStyle(ring, '::after');
          return {{ ring: getComputedStyle(ring).transitionDuration, after: a.display + '/' + a.animationName,
                   button: getComputedStyle(r.querySelector('.stop')).transitionDuration,
                   prog: getComputedStyle(r.querySelector('.prog i')).transitionDuration }}; }}""")
        ctx.close()
    RESULTS["reduced_motion"] = out
    assert out["reduce"]["ring"] == "0s" and out["reduce"]["after"].startswith("none") and out["reduce"]["button"] == "0s", out
    assert out["reduce"]["prog"] == "0s" and out["no-preference"]["ring"] != "0s", out


def contrast_states(page, host_css=None) -> list:
    """패널(후보+경로), 단계 막대, 항목 고르기, 확인 창, 위험 말풍선에서 글자 대비를 모은다."""
    rows = []
    if host_css:
        page.add_init_script(f"document.addEventListener('DOMContentLoaded', () => {{ const s = document.createElement('style');"
                             f" s.textContent = {host_css!r}; document.head.appendChild(s); }});")
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    rows += page.evaluate(CONTRAST, ".panel *")
    page.locator("axis-help .start").click()
    wait_highlight(page)
    rows += page.evaluate(CONTRAST, ".bar *, .tip")
    E.click_highlight(page)
    wait_attr(page, "data-phase", "pick")
    rows += page.evaluate(CONTRAST, ".bar *")
    page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
    wait_highlight(page)
    E.click_highlight(page)
    wait_attr(page, "data-phase", "confirm")
    rows += page.evaluate(CONTRAST, ".dialog *")
    page.locator("axis-help .dialog .ack").check()
    rows += page.evaluate(CONTRAST, ".dialog .show")
    page.locator("axis-help .dialog .show").click()
    wait_highlight(page)
    rows += page.evaluate(CONTRAST, ".tip")
    page.locator("axis-help .stop").click()
    page.wait_for_timeout(100)
    rows += page.evaluate(CONTRAST, ".fab")
    return rows


def test_contrast(browser):
    """위젯 글자 4.5:1 이상(모든 글자 16px 이상이라 큰 글자 예외 없이), 밝은 페이지와 어두운/적대적 페이지에서 똑같이."""
    out = {}
    hostile = ("html,body{background:#05070d!important;color:#fff!important;font-size:11px!important;line-height:3!important}"
               "*{color:#f0f!important;letter-spacing:.3em}button{background:#0f0!important}")
    for name, css in (("plain", None), ("dark_hostile", hostile)):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        rows = contrast_states(page, css)
        ctx.close()
        low = [r for r in rows if r["ratio"] < 4.5]
        out[name] = {"pairs": len(rows), "min": min(r["ratio"] for r in rows), "low": low[:8], "rows": rows,
                     "min_size": min(r.get("size") or 99 for r in rows)}
    # 테두리/포커스/FAB 경계(3:1): 잉크와 종이 띠, 종이 띠와 어두운 페이지
    ui = out.setdefault("ui", {})
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    page.goto(CTX["origin"] + "/")
    wait_attr(page, "data-ready", "1")
    ui.update(page.evaluate(f"""() => {{ const r = {W}.shadowRoot, cs = getComputedStyle(r.host);
      const cv = document.createElement('canvas'); cv.width = cv.height = 1; const cx = cv.getContext('2d');
      const rgb = c => {{ cx.clearRect(0,0,1,1); cx.fillStyle = c; cx.fillRect(0,0,1,1); return Array.from(cx.getImageData(0,0,1,1).data); }};
      const lum = ([R,G,B]) => {{ const f = v => (v /= 255) <= 0.04045 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); return 0.2126*f(R)+0.7152*f(G)+0.0722*f(B); }};
      const ratio = (a, b) => {{ const x = lum(rgb(a)), y = lum(rgb(b)); return Math.round((Math.max(x,y)+0.05)/(Math.min(x,y)+0.05)*100)/100; }};
      const v = n => getComputedStyle(r.querySelector('.fab')).getPropertyValue(n).trim();
      return {{ text_on_bg: ratio(v('--text'), v('--bg')), muted_on_bg2: ratio(v('--muted'), v('--bg-2')), muted_on_bg3: ratio(v('--muted'), v('--bg-3')),
               white_on_point: ratio('#fff', v('--point')), white_on_danger: ratio('#fff', v('--danger')),
               danger_ink_on_tint: ratio(v('--danger-ink'), v('--danger-10')), point_ink_on_tint: ratio(v('--point-ink'), v('--point-10')),
               warn_on_tint: ratio(v('--warn'), v('--warn-10')), point_ring_on_white: ratio(v('--point'), '#fff'),
               danger_ring_on_white: ratio(v('--danger'), '#fff'), warn_ring_on_white: ratio(v('--warn-ring'), '#fff'),
               halo_on_black: ratio(v('--halo'), '#000'), ring_on_white: ratio(v('--ring'), '#fff'), white_on_brand_ink: ratio('#fff', v('--brand-ink')) }}; }}"""))
    ctx.close()
    RESULTS["contrast"] = {k: ({kk: vv for kk, vv in v.items() if kk != "rows"} if isinstance(v, dict) else v) for k, v in out.items()}
    assert not out["plain"]["low"] and not out["dark_hostile"]["low"], out
    assert out["plain"]["pairs"] == out["dark_hostile"]["pairs"] and out["plain"]["min"] == out["dark_hostile"]["min"], out
    assert all(v >= 3 for v in ui.values()), ui   # 테두리 색(대상 경계)은 3:1
    text_pairs = [k for k in ui if not k.endswith("ring_on_white") and k != "halo_on_black"]
    assert all(ui[k] >= 4.5 for k in text_pairs), {k: ui[k] for k in text_pairs}
    small = [r for r in out["plain"]["rows"] if r.get("size") and r["size"] < 13]
    assert not small, small[:6]   # 보조 글자 13px 이상


def test_targets(browser):
    """누르는 곳 44px 이상, 글자 16px 이상: 데스크톱과 모바일(390x844), 패널/막대/고르기/확인 창."""
    out = {}
    for vp in ((1280, 900), (390, 844)):
        ctx = browser.new_context(viewport={"width": vp[0], "height": vp[1]})
        page = ctx.new_page()
        page.goto(CTX["origin"] + "/")
        open_and_ask(page, CANCEL_Q)
        sizes = page.evaluate(SIZES)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        sizes += page.evaluate(SIZES)
        E.click_highlight(page)
        wait_attr(page, "data-phase", "pick")
        sizes += page.evaluate(SIZES)
        page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
        wait_highlight(page)
        E.click_highlight(page)
        wait_attr(page, "data-phase", "confirm")
        sizes += page.evaluate(SIZES)
        # 모바일: 확인 창과 막대가 화면 안에 있고 서로 안 겹침
        geo = page.evaluate(f"""() => {{ const r = {W}.shadowRoot, d = r.querySelector('.dialog').getBoundingClientRect(),
          b = r.querySelector('.bar').getBoundingClientRect();
          return {{ dialog: [d.left, d.top, d.right, d.bottom].map(Math.round), bar: [b.left, b.top, b.right, b.bottom].map(Math.round),
                   overlap: !(d.bottom <= b.top || b.bottom <= d.top), vw: innerWidth, vh: innerHeight }}; }}""")
        page.locator("axis-help .stop").click()
        ctx.close()
        small = [s for s in sizes if s["font"] < 16 or (s["cls"] not in ("filter",) and s["h"] < 44)]
        out[f"{vp[0]}x{vp[1]}"] = {"controls": len(sizes), "too_small": small, "confirm_geometry": geo}
        assert not small, small
        assert not geo["overlap"] and geo["dialog"][0] >= 0 and geo["dialog"][2] <= geo["vw"] and geo["dialog"][1] >= 0, geo
    RESULTS["targets"] = out


def test_launcher_lounge_ring(browser):
    """런처는 로고만(글자 없음, 스크롤해도 그대로), 라운지(첫 화면) → 같은 화면 결과 → '처음 화면으로', 안내 카드 접기/펴기, 테두리 반경이 대상 반경을 따름."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    out = {}
    try:
        page.goto(CTX["origin"] + "/search?q=widget")                       # 스크롤할 만큼 긴 화면
        wait_attr(page, "data-ready", "1")
        fab = page.locator("axis-help .fab")
        out["launcher"] = page.evaluate(f"""() => {{ const f = {W}.shadowRoot.querySelector('.fab'), b = f.getBoundingClientRect(), s = f.querySelector('svg.fi');
          return [Math.round(b.width), Math.round(b.height), f.innerText.trim(), !!s, f.getAttribute('aria-label'), getComputedStyle(f).backgroundColor]; }}""")
        page.mouse.wheel(0, 400)                                            # 스크롤해도 모양이 안 바뀐다(예전에는 라벨이 접혔음)
        page.wait_for_timeout(300)
        out["launcher_after_scroll"] = [round(fab.bounding_box()["width"]), round(fab.bounding_box()["height"]), fab.inner_text().strip()]
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1")
        page.locator("axis-help .fab").click()
        vis = f"""() => {{ const r = {W}.shadowRoot, h = s => r.querySelector(s).hidden;
          return {{ home: !h('.home'), back: !h('.back'), cands: !h('.cands') }}; }}"""
        out["home"] = page.evaluate(vis)
        page.locator("axis-help #axis-q").fill(CANCEL_Q)
        page.locator("axis-help #axis-q").press("Enter")
        wait_attr(page, "data-phase", "preview")
        out["results"] = page.evaluate(vis)
        page.locator("axis-help .back").click()
        page.wait_for_timeout(150)
        out["after_back"] = page.evaluate(vis)
        out["query_kept"] = page.locator("axis-help #axis-q").input_value()
        out["recent"] = page.evaluate(f"() => {W}.shadowRoot.querySelector('.again').textContent")
        open_and_ask_again = page.locator("axis-help #axis-q")
        open_and_ask_again.press("Enter")
        wait_attr(page, "data-phase", "preview")
        page.locator("axis-help .start").click()
        wait_highlight(page)
        out["ring"] = page.evaluate(f"""() => {{ const r = {W}.shadowRoot.querySelector('.ring'), [x, y, w, h] = {W}.getAttribute('data-hl-rect').split(',').map(Number);
          const t = document.elementFromPoint(x + w / 2, y + h / 2).closest('a,button') || document.elementFromPoint(x + w / 2, y + h / 2);
          const tr = parseFloat(getComputedStyle(t).borderTopLeftRadius) || 0;
          return {{ ring: parseFloat(getComputedStyle(r).borderTopLeftRadius), target: tr, expect: Math.max(8, Math.min(tr + 6, (h + 12) / 2)) }}; }}""")
        page.locator("axis-help .bar .min").click()
        page.wait_for_timeout(150)
        out["minimized"] = page.evaluate(f"""() => {{ const r = {W}.shadowRoot; return {{ bar: !r.querySelector('.bar').hidden,
          fab: !r.querySelector('.fab').hidden, dot: (r.querySelector('.fdot') || {{}}).textContent || null, ring: {W}.hasAttribute('data-hl') }}; }}""")
        page.locator("axis-help .fab").click()
        page.wait_for_timeout(150)
        out["restored"] = page.evaluate(f"() => !{W}.shadowRoot.querySelector('.bar').hidden && {W}.shadowRoot.querySelector('.fab').hidden")
        page.locator("axis-help .stop").click()
    finally:
        ctx.close()
    RESULTS["launcher_lounge_ring"] = out
    w_, h_, txt, svg, aria, bg = out["launcher"]
    assert (w_, h_) == (56, 56) and txt == "" and svg and aria == "AXIS 열기" and bg == "rgb(255, 255, 255)", out   # 로고만(글자 없음), 지금 흰 바탕
    assert out["launcher_after_scroll"] == [56, 56, ""], out
    assert out["home"] == {"home": False, "back": False, "cands": False}, out   # 안내 방식은 (i) 팝오버로 옮겼고, 최근에 찾은 일이 없으면 첫 화면 칸은 비어 숨김
    assert out["results"] == {"home": False, "back": True, "cands": True}, out
    assert out["after_back"] == {"home": True, "back": False, "cands": False} and out["query_kept"] == CANCEL_Q, out
    assert out["recent"] == CANCEL_Q, out
    assert abs(out["ring"]["ring"] - out["ring"]["expect"]) < 0.6, out
    assert out["minimized"] == {"bar": False, "fab": True, "dot": "1/3", "ring": True} and out["restored"], out


def test_dialog_on_screen(browser):
    """낮은 창(카드 + 확인 창이 세로로 안 들어감): 확인 창이 화면 가운데로 오고 화면 밖으로 안 나감(리뷰 2차: 왼쪽 모서리 카드일 때 -162px로 밀렸음)."""
    out = {}
    for vp, dock in (((1280, 560), "bl"), ((1280, 560), "br"), ((390, 600), None)):
        ctx = browser.new_context(viewport={"width": vp[0], "height": vp[1]})
        page = ctx.new_page()
        try:
            page.goto(CTX["origin"] + "/")
            open_and_ask(page, CANCEL_Q)
            page.locator("axis-help .start").click()
            wait_highlight(page)
            E.click_highlight(page)
            wait_attr(page, "data-phase", "pick")
            page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
            wait_highlight(page)
            E.click_highlight(page)
            wait_attr(page, "data-phase", "confirm")
            if dock:   # 카드 모서리를 정해 두고 다시 자리 잡기(창 크기 바뀜 이벤트)
                page.evaluate(f"(d) => {{ {W}.shadowRoot.querySelector('.bar').setAttribute('data-dock', d); window.dispatchEvent(new Event('resize')); }}", dock)
            page.wait_for_timeout(450)
            g = page.evaluate(f"""() => {{ const r = {W}.shadowRoot, d = r.querySelector('.dialog'), b = d.getBoundingClientRect(),
              s = r.querySelector('.dialog .show').getBoundingClientRect();
              return {{ place: d.getAttribute('data-place'), rect: [b.left, b.top, b.right, b.bottom].map(Math.round),
                       show: [s.left, s.right].map(Math.round), vw: innerWidth, vh: innerHeight }}; }}""")
            out[f"{vp[0]}x{vp[1]}-{dock}"] = g
            assert g["rect"][0] >= 0 and g["rect"][2] <= g["vw"] and g["show"][0] >= 0 and g["show"][1] <= g["vw"], g
        finally:
            ctx.close()
    RESULTS["dialog_on_screen"] = out


def test_copy_rules():
    """문구 규칙(docs/ui-redesign.md §6): 위젯 문구 표(STR)에 느낌표, '주세요/드려요/할게요/드릴게요', 이모지, please, 'I will' 없음."""
    src = (ROOT / "widget" / "axis-widget.js").read_text(encoding="utf-8")
    block = src[src.index("  var STR = {"):src.index("  var LANG = STR")]
    vals = re.findall(r":\s*(['\"])(.*?)(?<!\\)\1", block)
    texts = [v for _, v in vals]
    bad = [x for x in texts if re.search(r"!|주세요|드려요|드릴게요|할게요|해 드|[\U0001F300-\U0001FAFF]|\bplease\b|\bI will\b|\bI'll\b", x, re.I)]
    # 같은 언어 안에서 키가 두 번 나오면 뒤엣것이 앞엣것을 조용히 덮는다(2차에서 'back'이 그랬음)
    dup = {}
    for lang in ("ko", "en"):
        part = block[block.index(f"    {lang}: {{"):]
        part = part[:part.index("\n    }")] if lang == "ko" else part
        part = re.sub(r"region:\s*\{[^}]*\}", "region: {}", part)   # 안쪽 객체(영역 이름표)의 키는 따로
        keys = re.findall(r"(?:^|[{,]\s*)([A-Za-z_][A-Za-z0-9_]*):\s*['\"\[{]", part, re.M)
        dup[lang] = sorted({k for k in keys if keys.count(k) > 1})
    RESULTS["copy_rules"] = {"strings": len(texts), "bad": bad, "duplicate_keys": dup}
    assert len(texts) > 150 and not bad, bad
    assert not dup["ko"] and not dup["en"], dup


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
    CTX["server_port"] = sp = E.free_port()
    CTX["server_url"] = f"http://127.0.0.1:{sp}"
    server, _ = E.start_server(E.ROOT / "maps", sp)
    srv, origin = mini_admin.serve(0, E.tag(CTX["server_url"]))
    CTX.update(srv=srv, origin=origin)
    E.CTX.update(srv=srv, origin=origin, server_url=CTX["server_url"])
    ok = True
    try:
        ok &= run("copy rules: no '!', '주세요/드려요/할게요', emoji, please in widget strings", test_copy_rules)
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 900})
            ok &= run("keyboard only: FAB -> ask -> start -> goto -> pick -> confirm -> stop, widget never clicks", test_keyboard_flow, page)
            ok &= run("aria-live: status/msg/sr-live roles, step change announced once", test_live_regions, page)
            page.close()
            ok &= run("prefers-reduced-motion: ring/button/progress transitions 0s, arrive animation off", test_reduced_motion, b)
            ok &= run("contrast >= 4.5:1 on plain and dark/hostile host pages, UI edges >= 3:1", test_contrast, b)
            ok &= run("targets >= 44px, text >= 16px, desktop + 390x844, confirm not over bar", test_targets, b)
            ok &= run("launcher label folds on scroll, lounge -> results -> back, minimize card, ring follows target radius", test_launcher_lounge_ring, b)
            ok &= run("confirm dialog stays on screen in short viewports (card docked left/right, mobile)", test_dialog_on_screen, b)
            b.close()
    finally:
        srv.shutdown()
        server.should_exit = True
    for k, v in RESULTS.items():
        print(f"  {k}: {v}"[:600])
    print("ALL PASS" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
