"""데모 화면 스크린샷 (docs/demo-assets/*.png). 서버 :8765 + mini_admin :8000을 띄우고 Playwright로 찍는다.

    python tools/demo_screens.py                      # 전부 → docs/demo-assets/
    python tools/demo_screens.py --only orders,w-pick --out /tmp/shots

demo/index.html이 127.0.0.1:8765/8000을 직접 가리켜서 포트는 고정이다(이미 떠 있으면 실패).
위젯 흐름은 사람이 하는 일(FAB 누르기, 입력, 테두리 가운데 누르기)만 Playwright로 흉내 낸다.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from axis.serve.app import create_app  # noqa: E402
from tests.fixtures import mini_admin  # noqa: E402

SERVER, SITE = "http://127.0.0.1:8765", "http://127.0.0.1:8000"
SKIN = True
W = "document.querySelector('axis-help')"
WIDE, NARROW = {"width": 1280, "height": 800}, {"width": 900, "height": 800}


def start():
    app = create_app(ROOT / "maps", Path(tempfile.mkdtemp(prefix="axis-shots-")) / "axis.db")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    srv, _ = mini_admin.serve(8000, f'<script src="{SERVER}/widget.js" data-site="mini-admin" data-axis-test async></script>',
                              skin=SKIN)   # 데모 스킨(CSS만, feat/ui-redesign). --no-skin이면 기본 테마
    return server, srv


def ready(page):
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'", timeout=10000)


def ask(page, q):
    ready(page)
    page.locator("axis-help .fab").click()
    page.locator("axis-help #axis-q").fill(q)
    page.locator("axis-help #axis-q").press("Enter")
    page.wait_for_function(f"() => {W}.getAttribute('data-phase') === 'preview'", timeout=8000)


def wait_hl(page):
    page.wait_for_function(f"() => {W}.hasAttribute('data-hl') && {W}.hasAttribute('data-hl-rect')", timeout=8000)


def click_hl(page):
    x, y, w, h = [int(v) for v in page.evaluate(f"() => {W}.getAttribute('data-hl-rect')").split(",")]
    page.mouse.click(x + w / 2, y + h / 2)


def settle(page, ms=350):
    page.mouse.move(2, 2)        # hover 흔적 없애기
    page.wait_for_timeout(ms)


def to_confirm(page):
    page.goto(SITE + "/")
    ask(page, "주문 취소하고 싶어")
    page.locator("axis-help .start").click()
    wait_hl(page)
    click_hl(page)                                   # Orders
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'pick'", timeout=8000)
    page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
    wait_hl(page)
    click_hl(page)                                   # Order 1003 줄
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'confirm'", timeout=8000)


# 이름 → (viewport, 동작). 동작은 page를 받아 찍을 상태를 만든다.
def scenarios():
    S = {}

    def page_at(path, extra=None):
        def go(page):
            page.goto(SITE + path)
            ready(page)
            if extra:
                extra(page)
            settle(page)
        return go

    S["01-dashboard"] = (WIDE, page_at("/"))
    S["02-dashboard-account-menu"] = (WIDE, page_at("/", lambda p: p.locator("#acct").click()))
    S["03-dashboard-filters-dialog"] = (WIDE, page_at("/", lambda p: (p.locator("#openf").click(), p.locator("#closef").focus())))
    S["04-dashboard-activity-tab"] = (WIDE, page_at("/", lambda p: p.locator("#t2").click()))
    S["05-orders"] = (WIDE, page_at("/orders"))
    S["06-order-detail"] = (WIDE, page_at("/orders/1003"))
    S["07-search-empty"] = (WIDE, page_at("/search"))
    S["08-search-results"] = (WIDE, page_at("/search?q=widget"))
    S["09-settings"] = (WIDE, page_at("/settings", lambda p: p.locator("input[name=name]").focus()))
    S["10-help"] = (WIDE, page_at("/help"))
    S["11-profile"] = (WIDE, page_at("/profile"))
    S["n01-dashboard-900"] = (NARROW, page_at("/"))
    S["n02-orders-900"] = (NARROW, page_at("/orders"))
    S["n03-order-detail-900"] = (NARROW, page_at("/orders/1003"))
    S["n04-settings-900"] = (NARROW, page_at("/settings"))
    S["n05-search-results-900"] = (NARROW, page_at("/search?q=widget"))

    def w_preview(page):
        page.goto(SITE + "/")
        ask(page, "주문 취소하고 싶어")
        settle(page)
    S["w1-panel-candidates-preview"] = (WIDE, w_preview)
    S["w1n-panel-900"] = (NARROW, w_preview)

    def w_preview_scrolled(page):   # 사람이 패널을 아래로 굴린 모습 (가는 길 + 안내 시작)
        w_preview(page)
        page.evaluate(f"() => {{ const p = {W}.shadowRoot.querySelector('.panel'); p.scrollTop = p.scrollHeight; }}")
        settle(page)
    S["w1n2-panel-900-scrolled"] = (NARROW, w_preview_scrolled)

    def w_guide(page):
        page.goto(SITE + "/")
        ask(page, "주문 취소하고 싶어")
        page.locator("axis-help .start").click()
        wait_hl(page)
        settle(page, 600)
    S["w2-guide-step1-highlight"] = (WIDE, w_guide)
    S["w2n-guide-900"] = (NARROW, w_guide)

    def w_pick(page):
        page.goto(SITE + "/")
        ask(page, "주문 취소하고 싶어")
        page.locator("axis-help .start").click()
        wait_hl(page)
        click_hl(page)
        page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'pick'", timeout=8000)
        settle(page)
    S["w3-pick-item"] = (WIDE, w_pick)

    def w_row(page):
        w_pick(page)
        page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
        wait_hl(page)
        settle(page, 600)
    S["w4-guide-row-highlight"] = (WIDE, w_row)

    def w_confirm(page):
        to_confirm(page)
        settle(page)
    S["w5-confirm-dialog"] = (WIDE, w_confirm)

    def w_danger(page):
        to_confirm(page)
        page.locator("axis-help .dialog .ack").check()
        page.locator("axis-help .dialog .show").click()
        wait_hl(page)
        settle(page, 600)
    S["w6-danger-highlight"] = (WIDE, w_danger)

    def w_replan(page):
        page.goto(SITE + "/")
        ask(page, "주문 취소하고 싶어")
        page.locator("axis-help .start").click()
        wait_hl(page)
        page.locator("header nav a", has_text="Help").click()
        page.wait_for_function(f"() => {W} && {W}.hasAttribute('data-hl') && /다시 찾았어요/.test({W}.shadowRoot.querySelector('.msg').textContent)",
                               timeout=8000)
        settle(page, 600)
    S["w7-replan"] = (WIDE, w_replan)

    def w_lost(page):
        page.goto(SITE + "/")
        ask(page, "주문 취소하고 싶어")
        page.locator("axis-help .start").click()
        wait_hl(page)
        page.goto(SITE + "/no-such-page")
        page.wait_for_function(f"() => {W} && {W}.getAttribute('data-phase') === 'lost'", timeout=8000)
        settle(page)
    S["w8-lost-red"] = (WIDE, w_lost)

    # 시작 페이지의 운영자 태그에는 테스트 훅이 없다(진짜 태그 그대로): 찍을 때만 data-axis-test를 붙여 shadow root를 읽는다
    HOOK = r"""new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes)
      if (n.tagName === 'SCRIPT' && /\/widget\.js$/.test(n.src || '')) n.setAttribute('data-axis-test', ''); })
      .observe(document, {childList: true, subtree: true});"""

    def landing(page):
        page.add_init_script(HOOK)
        page.goto(SERVER + "/demo/")
        ready(page)
        settle(page)
    S["d1-landing"] = (WIDE, landing)
    S["d1n-landing-900"] = (NARROW, landing)

    def landing_panel(page):
        page.add_init_script(HOOK)
        page.goto(SERVER + "/demo/")
        ask(page, "주문 취소하고 싶어")
        settle(page)
    S["d2-landing-dark-panel"] = (WIDE, landing_panel)   # 파일 이름은 그대로(덱/문서가 가리킴). 지금 시작 페이지는 밝은 Almanac + 잉크 띠
    return S


# 위젯 안에서 보이는 글자의 가장 작은 크기, 보이는 버튼/입력/링크의 가장 작은 높이·너비 (어르신 기준: 글자 16px, 누르는 곳 44px)
AUDIT = """() => { const h = document.querySelector('axis-help'); if (!h) return null; const r = h.shadowRoot;
  const vis = (e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  let minFont = 99, fontAt = '', minTap = 999, tapAt = '';
  const walker = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const e = n.parentElement; if (!n.textContent.trim() || !e || !vis(e) || e.closest('[hidden]') || e.closest('style') || e.classList.contains('q')) continue;
    const f = parseFloat(getComputedStyle(e).fontSize); if (f < minFont) { minFont = f; fontAt = (e.className || e.tagName) + ': ' + n.textContent.trim().slice(0, 24); } }
  for (const e of r.querySelectorAll('button, input, a')) { if (!vis(e) || e.closest('[hidden]')) continue;
    if (e.type === 'checkbox') { const l = e.closest('label').getBoundingClientRect(); if (l.height < minTap) { minTap = l.height; tapAt = 'label(checkbox)'; } continue; }
    const b = e.getBoundingClientRect(), m = Math.min(b.width, b.height); if (m < minTap) { minTap = m; tapAt = (e.className || e.tagName) + ': ' + (e.textContent || e.placeholder || '').trim().slice(0, 20); } }
  return { minFont, fontAt, minTap: Math.round(minTap), tapAt }; }"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "demo-assets"))
    ap.add_argument("--only", default="")
    ap.add_argument("--full", action="store_true", help="전체 페이지 높이로")
    ap.add_argument("--no-skin", action="store_true", help="데모 스킨 없이(평가와 같은 기본 테마)")
    a = ap.parse_args()
    global SKIN
    SKIN = not a.no_skin
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    only = [s for s in a.only.split(",") if s]
    server, srv = start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            for name, (vp, act) in scenarios().items():
                if only and not any(name.startswith(o) or o in name for o in only):
                    continue
                ctx = b.new_context(viewport=vp, device_scale_factor=1, locale="ko-KR")
                page = ctx.new_page()
                try:
                    act(page)
                    page.screenshot(path=str(out / f"{name}.png"), full_page=a.full)
                    au = page.evaluate(AUDIT)
                    print("ok  ", name, (out / f"{name}.png").stat().st_size // 1024, "KB",
                          f"| widget min font {au['minFont']}px ({au['fontAt']}), min tap {au['minTap']}px ({au['tapAt']})" if au else "")
                except Exception as e:  # noqa: BLE001
                    print("FAIL", name, type(e).__name__, str(e)[:200])
                ctx.close()
            b.close()
    finally:
        srv.shutdown()
        server.should_exit = True


if __name__ == "__main__":
    main()
