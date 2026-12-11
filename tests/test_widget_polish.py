#!/usr/bin/env python3
"""위젯 다듬기 확인 — data-lang ko/en, "길을 모르겠어요"(지금 화면에서 다시 찾기), prefers-reduced-motion, 글자 16px/누르는 곳 44px.

    python -m tests.test_widget_polish            # 약 20초, 로컬 픽스처만, LLM 0
"""
from __future__ import annotations

import json
import re
import sys
import time
import traceback

from tests import test_demo_e2e as E
from tests.test_demo_e2e import W, CANCEL_Q, attr, wait_attr, open_and_ask, wait_highlight

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.fixtures import mini_admin  # noqa: E402

RESULTS: dict = {}
CTX: dict = {}
HANGUL = re.compile(r"[가-힣]")
# 위젯이 직접 쓴 문구(지도 라벨에서 온 후보/힌트 글자는 뺌)
CHROME_TEXT = f"""() => {{ const r = {W}.shadowRoot, q = s => Array.from(r.querySelectorAll(s));
  return q('.fab, .head h2, .head .x, .ask label, .ask button, .cands h3, .preview h3, .preview .start, .badge, .count, .stop,'
           + ' .bar .msg, .extra button, .dialog h2, .dialog label, .dialog button, .small')
    .filter(e => e.offsetParent !== null || e.closest('.dialog:not([hidden])')).map(e => e.textContent.trim())
    .concat(q('[aria-label]').map(e => e.getAttribute('aria-label')), q('[placeholder]').map(e => e.getAttribute('placeholder'))); }}"""
SIZES = f"""() => Array.from({W}.shadowRoot.querySelectorAll('button, input, a')).filter(e => e.offsetParent !== null)
  .map(e => {{ const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return {{ cls: e.className || e.tagName, h: Math.round(b.height), w: Math.round(b.width), font: parseFloat(cs.fontSize) }}; }})"""


def with_tag(extra: str):
    CTX["srv"].handler.inject = (f'<script src="{CTX["server_url"]}/widget.js" data-site="mini-admin" data-axis-test {extra} async>'
                                 "</script>")


def test_lang_en(browser):
    with_tag('data-lang="en"')
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    try:
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1")
        fab = page.locator("axis-help .fab")
        out = {"fab": fab.inner_text().strip(), "fab_aria": fab.get_attribute("aria-label"), "lang": attr(page, "lang")}
        open_and_ask(page, CANCEL_Q)
        steps = page.locator("axis-help .preview ol li").all_inner_texts()
        texts = page.evaluate(CHROME_TEXT)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        texts += page.evaluate(CHROME_TEXT)
        out.update(steps=steps, count=page.locator("axis-help .count").inner_text(),
                   tip=page.evaluate(f"() => {W}.shadowRoot.querySelector('.tip').textContent"),
                   hangul_in_widget_text=[x for x in texts if HANGUL.search(x or "")])
        page.locator("axis-help .stop").click()
        assert out["fab"] == "" and out["fab_aria"].startswith("Help") and out["lang"] == "en" and out["count"] == "Step 1 of 3", out
        assert steps[0].startswith("Press the 'Orders' link") and "Cannot be undone" in steps[-1], steps
        assert not out["hangul_in_widget_text"], out["hangul_in_widget_text"]
        RESULTS["lang_en"] = out
    finally:
        page.close()
        E.CTX["srv"].handler.inject = E.tag(CTX["server_url"])


def test_im_lost(page):
    """안내 중 "길을 모르겠어요" -> 서버가 지금 화면에서 목표까지 다시 짬(rev+1), 테두리 다시."""
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    page.locator("axis-help .start").click()
    wait_highlight(page)
    rev0 = page.evaluate("() => window.__axisWidget.state().rev")
    btn = page.locator("axis-help .bar .imlost")
    label = btn.inner_text()
    page.goto(CTX["origin"] + "/help")                     # 다른 화면으로 와서(재경로는 자동이지만) 눌러 본다
    page.wait_for_function(f"(h) => {W} && {W}.getAttribute('data-src0') === h && {W}.hasAttribute('data-hl')",
                           arg=CTX["help_state"], timeout=10000)
    rev1 = page.evaluate("() => window.__axisWidget.state().rev")
    page.locator("axis-help .bar .imlost").click()
    page.wait_for_function(f"(r) => window.__axisWidget.state().rev > r && {W}.hasAttribute('data-hl')", arg=rev1, timeout=8000)
    out = {"button": label, "rev": [rev0, rev1, page.evaluate("() => window.__axisWidget.state().rev")],
           "msg": page.locator("axis-help .bar .msg").inner_text(), "src0": attr(page, "data-src0"),
           "phase": attr(page, "data-phase")}
    page.locator("axis-help .stop").click()
    assert out["button"] == "길을 모르겠어요" and out["msg"] == "가는 길을 다시 찾았어요." and out["phase"] == "guide", out
    assert out["src0"] == CTX["help_state"], out
    RESULTS["im_lost"] = out


def test_reduced_motion_and_sizes(browser):
    out = {}
    for motion in ("reduce", "no-preference"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, reduced_motion=motion)
        page = ctx.new_page()
        page.goto(CTX["origin"] + "/orders")
        open_and_ask(page, "상품 검색하고 싶어")             # 입력 단계: '입력을 마쳤어요' + '길을 모르겠어요' 버튼이 보임
        panel_sizes = page.evaluate(SIZES)
        page.locator("axis-help .start").click()
        wait_highlight(page)
        time.sleep(0.2)
        css = page.evaluate(f"""() => {{ const r = {W}.shadowRoot, ring = r.querySelector('.ring');
          return {{ ring_transition: getComputedStyle(ring).transitionDuration,
                   pulse: getComputedStyle(ring, '::after').animationName + '/' + getComputedStyle(ring, '::after').display,
                   prog: getComputedStyle(r.querySelector('.prog i')).transitionDuration }}; }}""")
        bar_sizes = page.evaluate(SIZES)
        page.locator("axis-help .stop").click()
        ctx.close()
        sizes = panel_sizes + bar_sizes
        small = [s for s in sizes if s["font"] < 16 or (s["cls"] not in ("filter",) and s["h"] < 44)]
        out[motion] = {"css": css, "n_controls": len(sizes), "too_small": small,
                       "bar_buttons": sorted({s["cls"] for s in bar_sizes})}
        assert not small, small
    assert out["reduce"]["css"]["ring_transition"] == "0s" and out["reduce"]["css"]["pulse"].endswith("/none"), out
    assert out["no-preference"]["css"]["ring_transition"] != "0s", out
    assert "imlost" in out["reduce"]["bar_buttons"] and "filled" in out["reduce"]["bar_buttons"], out
    RESULTS["reduced_motion_sizes"] = out


def test_info_popover_and_voice(browser):
    """제목 옆 (i)가 안내 방식을 팝오버로 보여 주고(Esc/바깥 누름으로 닫힘), 음성 버튼은 브라우저 음성 인식에 이어지며 없으면 빠진다."""
    fake = """class FakeSR { constructor() { window.__rec = this; } start() { setTimeout(() => {
        if (window.__err) { this.onerror({ error: window.__err }); } else { this.onresult({ results: [[{ transcript: '주문 취소하고 싶어' }]] }); } this.onend(); }, 150); }
      stop() { this.onend(); } }
      window.SpeechRecognition = FakeSR; window.webkitSpeechRecognition = FakeSR;"""
    hidden = f"() => {W}.shadowRoot.querySelector('.howpop').hidden"
    out = {}
    with_tag("")
    for name, init in (("ok", fake), ("denied", fake + " window.__err = 'not-allowed';"),
                       ("none", "delete window.SpeechRecognition; delete window.webkitSpeechRecognition;")):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.add_init_script(init)
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1")
        page.locator("axis-help .fab").click()
        if name == "ok":
            assert page.evaluate(hidden), "팝오버는 처음에 닫혀 있다"
            page.locator("axis-help .info").click()
            assert not page.evaluate(hidden) and page.locator("axis-help .info").get_attribute("aria-expanded") == "true"
            body = page.evaluate(f"() => {W}.shadowRoot.querySelector('.howpop').textContent")
            assert body.startswith("도움말") and "되돌릴 수 없는 단계" in body, body   # 제목은 형이 "도움말"로 바꿈
            page.keyboard.press("Escape")                         # Esc는 팝오버만 닫고 패널은 둔다
            assert page.evaluate(hidden) and not page.evaluate(f"() => {W}.shadowRoot.querySelector('.panel').hidden")
            page.locator("axis-help .info").click()
            page.mouse.click(40, 400)                             # 페이지를 누르면 닫힌다
            assert page.evaluate(hidden)
            page.locator("axis-help .voice").click()
            page.wait_for_function(f"() => {W}.shadowRoot.querySelector('#axis-q').value === '주문 취소하고 싶어'")
            page.wait_for_function(f"() => {W}.shadowRoot.querySelector('.voice').getAttribute('aria-pressed') === 'false'")
            out["voice_text"] = page.locator("axis-help #axis-q").input_value()
            assert page.evaluate(f"() => !{W}.shadowRoot.querySelector('.panel .preview') || {W}.shadowRoot.querySelector('.preview').hidden"), "음성은 입력칸만 채우고 자동으로 찾지 않는다"
        elif name == "denied":
            page.locator("axis-help .voice").click()
            page.wait_for_function(f"() => {W}.shadowRoot.querySelector('.status').textContent.includes('마이크 권한')")
            out["denied"] = page.evaluate(f"() => {W}.shadowRoot.querySelector('.status').textContent")
        else:
            out["none_voice_buttons"] = page.locator("axis-help .voice").count()
            assert out["none_voice_buttons"] == 0, "음성 인식이 없는 브라우저에는 마이크 버튼이 없다"
        ctx.close()
    RESULTS["info_voice"] = out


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
    from axis.build._paths import models as M
    gv = M.load_version(M.resolve_active(E.ROOT / "maps" / "mini-admin"))
    CTX["help_state"] = E.state_id(gv, "/help")
    CTX["server_port"] = sp = E.free_port()
    CTX["server_url"] = f"http://127.0.0.1:{sp}"
    server, _ = E.start_server(E.ROOT / "maps", sp)
    srv, origin = mini_admin.serve(0, E.tag(CTX["server_url"]))
    CTX.update(srv=srv, origin=origin)
    E.CTX.update(CTX)
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        ok &= run("data-lang=en: all widget UI strings + server step text", test_lang_en, browser)
        ok &= run("I'm lost: restart planning from the current page", test_im_lost, page)
        ok &= run("prefers-reduced-motion + font>=16px / tap>=44px", test_reduced_motion_and_sizes, browser)
        ok &= run("info popover + voice input", test_info_popover_and_voice, browser)
        browser.close()
    srv.shutdown()
    server.should_exit = True
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
