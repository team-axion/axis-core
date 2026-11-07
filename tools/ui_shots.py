#!/usr/bin/env python3
"""UI 감사/리디자인용 화면 찍기: 데모 사이트와 위젯의 모든 보이는 상태를 1440x900, 390x844 두 크기로 찍는다.

    python tools/ui_shots.py --out docs/ui-audit/before            # 리디자인 전 (스킨 옵션이 없는 코드에서도 돎)
    python tools/ui_shots.py --out docs/ui-redesign/after --skin   # 리디자인 뒤 (픽스처에 데모 스킨)
    python tools/ui_shots.py --only w-confirm,h-hover --sizes desktop

서버(axis.serve, 지도 maps + eval/maps/hanbit-living)는 빈 포트에 하위 프로세스로, 픽스처는 이 프로세스 안에서 띄운다.
LLM 0회, 바깥 접속 0. 사람이 하는 일(FAB, 입력, 테두리 누르기, 마우스 올리기)만 Playwright로 흉내 낸다.
위젯 shadow root를 읽으려고 운영자 태그에 data-axis-test를 붙인다(동작은 같음).
관문 안내 장면은 서버 응답에 gate/notice를 붙여서(tests/test_widget_v2.py gate_patch와 같은 방법) 만든다.
"""
from __future__ import annotations

import argparse
import inspect
import json
import os
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.fixtures import mini_admin, riverside_lib, saesol_gov, widget_v2_site  # noqa: E402

W = "document.querySelector('axis-help')"
SIZES = {"desktop": (1440, 900), "mobile": (390, 844)}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def kw(fn, **want):
    """옛 코드(스킨 옵션 없음)에서도 돌게: 함수가 받는 인자만 넘긴다."""
    ok = inspect.signature(fn).parameters
    return {k: v for k, v in want.items() if k in ok}


class Demo:
    def __init__(self, skin: bool):
        self.sp = free_port()
        self.server = f"http://127.0.0.1:{self.sp}"
        db = Path("/tmp") / f"axis-ui-shots-{self.sp}.db"
        self.proc = subprocess.Popen([sys.executable, "-m", "axis.serve", "--maps", "maps", "eval/maps/hanbit-living",
                                      "--port", str(self.sp), "--db", str(db)], cwd=ROOT,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", self.sp), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        tag = lambda site, extra="": (f'<script src="{self.server}/widget.js" data-site="{site}" data-axis-test {extra} async>'
                                      "</script>")
        self.mini_srv, self.mini = mini_admin.serve(0, tag("mini-admin"), **kw(mini_admin.serve, skin=skin))
        self.mini_en_srv, self.mini_en = mini_admin.serve(0, tag("mini-admin", 'data-lang="en"'), **kw(mini_admin.serve, skin=skin))
        self.hb_srv, self.hanbit = widget_v2_site.serve(0, True, tag("hanbit-living"), **kw(widget_v2_site.serve, skin=skin))
        self.rv_srv, self.riverside = riverside_lib.serve(0, **kw(riverside_lib.serve, skin=skin))
        self.ss_srv, self.saesol = saesol_gov.serve(0, **kw(saesol_gov.serve, skin=skin))

    def close(self):
        for s in (self.mini_srv, self.mini_en_srv, self.hb_srv, self.rv_srv, self.ss_srv):
            s.shutdown()
        self.proc.terminate()


# ───────────── 위젯 조작 (옛/새 위젯 둘 다 있는 선택자와 data-* 만) ─────────────
def ready(page):
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'", timeout=15000)


def ask(page, q, wait_preview=True):
    ready(page)
    page.locator("axis-help .fab").click()
    page.locator("axis-help #axis-q").fill(q)
    page.locator("axis-help #axis-q").press("Enter")
    if wait_preview:
        page.wait_for_function(f"() => {W}.getAttribute('data-phase') === 'preview'", timeout=10000)
    else:
        page.wait_for_function(f"() => {{ const s = {W}.shadowRoot.querySelector('.status').textContent;"
                               " return s && s !== '찾는 중…'; }", timeout=10000)


def start(page):
    page.locator("axis-help .start").click()
    hl(page)


def hl(page, timeout=10000):
    page.wait_for_function(f"() => {W}.hasAttribute('data-hl') && {W}.hasAttribute('data-hl-rect')", timeout=timeout)
    page.wait_for_timeout(250)


def attr(page, name):
    return page.evaluate(f"() => {W}.getAttribute('{name}')")


def click_ring(page):
    r = [int(x) for x in attr(page, "data-hl-rect").split(",")]
    x, y = r[0] + r[2] / 2, r[1] + r[3] / 2
    if not page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y); return !!(e && e.closest('a,button,input,[role]')); }", [x, y]):
        x, y = r[0] + 10, r[1] + 10
    page.mouse.click(x, y)


def wait_phase(page, *ph, timeout=10000):
    page.wait_for_function(f"(p) => p.includes({W}.getAttribute('data-phase'))", arg=list(ph), timeout=timeout)


def to_confirm(page, base):
    page.goto(base + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)
    click_ring(page)                                   # Orders
    wait_phase(page, "pick")
    page.locator("axis-help .picks button.pick", has_text="Order 1003").first.click()
    hl(page)
    click_ring(page)                                   # Order 1003 줄
    wait_phase(page, "confirm")
    page.wait_for_timeout(300)


# ───────────── 장면 ─────────────
def s_page(path, origin_key):
    def run(page, d):
        page.goto(getattr(d, origin_key) + path)
        page.wait_for_load_state("load")
        page.wait_for_timeout(300)
    return run


HOOK = r"""new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes)
  if (n.tagName === 'SCRIPT' && /\/widget\.js$/.test(n.src || '')) n.setAttribute('data-axis-test', ''); })
  .observe(document, {childList: true, subtree: true});"""


def landing(page, d):
    """시작 페이지는 :8765 주소가 박혀 있다: 그 요청을 이 실행의 서버로 돌리고, 위젯 태그에 테스트 훅만 붙인다."""
    page.route("http://127.0.0.1:8765/**", lambda r: r.continue_(url=r.request.url.replace(":8765", f":{d.sp}")))
    page.add_init_script(HOOK)
    page.goto(d.server + "/demo/")


def s_landing(page, d):
    landing(page, d)
    ready(page)
    page.wait_for_timeout(300)


def s_landing_panel(page, d):
    landing(page, d)
    ready(page)
    page.locator("axis-help .fab").click()
    page.wait_for_timeout(300)


def s_viewer(page, d):
    page.goto((ROOT / "docs/figures/viewer.html").as_uri())
    page.wait_for_timeout(800)


def s_riverside_menu(page, d):
    page.goto(d.riverside + "/")
    page.locator(".mbtn").first.click()
    page.wait_for_timeout(200)


def s_saesol_menu(page, d):
    page.goto(d.saesol + "/")
    page.locator(".mbtn").first.click()
    page.wait_for_timeout(200)


def s_panel_empty(page, d):
    page.goto(d.mini + "/")
    ready(page)
    page.locator("axis-help .fab").click()
    page.wait_for_timeout(250)


def s_preview(page, d):
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    page.wait_for_timeout(250)


def s_notfound(page, d):
    page.goto(d.mini + "/")
    ask(page, "날씨 알려줘", wait_preview=False)
    page.wait_for_timeout(250)


def s_offline(page, d):
    page.route("**/session", lambda r: r.abort())
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어", wait_preview=False)
    page.wait_for_timeout(250)


def s_guide1(page, d):
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)


def s_pick(page, d):
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)
    click_ring(page)
    wait_phase(page, "pick")
    page.wait_for_timeout(300)


def s_confirm(page, d):
    to_confirm(page, d.mini)


def s_confirm_checked(page, d):
    to_confirm(page, d.mini)
    page.locator("axis-help .dialog .ack").check()
    page.wait_for_timeout(150)


def s_danger(page, d):
    to_confirm(page, d.mini)
    page.locator("axis-help .dialog .ack").check()
    page.locator("axis-help .dialog .show").click()
    hl(page)


def s_done_action(page, d):
    s_danger(page, d)
    click_ring(page)
    wait_phase(page, "done")
    page.wait_for_timeout(300)


def s_replan(page, d):
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)
    page.locator("header nav a", has_text="Help").click()
    page.wait_for_load_state("load")
    page.wait_for_function(f"() => /다시 찾았어요/.test({W}.shadowRoot.querySelector('.msg').textContent) && {W}.hasAttribute('data-hl')",
                           timeout=10000)
    page.wait_for_timeout(250)


def s_lost(page, d):
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)
    page.goto(d.mini + "/no-such-page")
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-tier') === 'red'", timeout=10000)
    page.wait_for_timeout(250)


def s_type(page, d):
    page.goto(d.mini + "/orders")
    ask(page, "상품 검색하고 싶어")
    start(page)


def s_en(page, d):
    page.goto(d.mini_en + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)


def s_en_preview(page, d):
    page.goto(d.mini_en + "/")
    ask(page, "주문 취소하고 싶어")
    page.wait_for_timeout(250)


def s_home_recent(page, d):
    """라운지: 한 번 찾고 '처음 화면으로' 돌아온 첫 화면(최근 찾은 일)."""
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    page.locator("axis-help .back").click()
    page.wait_for_timeout(300)


def s_minimized(page, d):
    """안내 카드를 접어 런처에 진행 점만 남긴 상태(테두리는 그대로)."""
    page.goto(d.mini + "/")
    ask(page, "주문 취소하고 싶어")
    start(page)
    page.locator("axis-help .bar .min").click()
    page.wait_for_timeout(400)


def s_h_hover(page, d):
    page.goto(d.hanbit + "/")
    page.evaluate("() => window.__hb && window.__hb.gone('cookie', 'hb-cookie')")
    ask(page, "의자 보러 가고 싶어")
    start(page)


def s_h_hover_child(page, d):
    s_h_hover(page, d)
    b = page.locator("nav .mega > a").first.bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=4)
    page.wait_for_function(f"() => {W}.getAttribute('data-pos') === '1' && {W}.hasAttribute('data-hl')", timeout=8000)
    page.wait_for_timeout(300)


def s_h_done(page, d):
    s_h_hover_child(page, d)
    click_ring(page)
    page.wait_for_load_state("load")
    wait_phase(page, "done")
    page.wait_for_timeout(400)


def s_h_cookie(page, d):
    page.goto(d.hanbit + "/")
    ask(page, "매장 찾기")
    page.locator("axis-help .start").click()
    page.wait_for_function(f"() => {W}.getAttribute('data-detour') === 'close' && {W}.hasAttribute('data-hl')", timeout=10000)
    page.wait_for_timeout(300)


def s_h_consent(page, d):
    page.add_init_script("sessionStorage.setItem('hb-strict', '1')")
    page.goto(d.hanbit + "/")
    ask(page, "매장 찾기")
    page.locator("axis-help .start").click()
    page.wait_for_function(f"() => {W}.getAttribute('data-detour') === 'choose'", timeout=10000)
    page.wait_for_timeout(300)


def s_h_stuck(page, d):
    page.goto(d.hanbit + "/")
    page.evaluate("() => window.__hb && window.__hb.gone('cookie', 'hb-cookie')")
    ask(page, "자주 묻는 질문 보고 싶어")
    start(page)
    page.evaluate("() => document.querySelector(\"footer a[href='/faq/']\").addEventListener('click', e => e.preventDefault())")
    for _ in range(2):
        page.locator("footer a[href='/faq/']").click()
        page.wait_for_timeout(700)
    page.wait_for_function(f"() => {W}.getAttribute('data-stuck') === '1'", timeout=8000)
    page.locator("axis-help .route-toggle").click()
    page.wait_for_timeout(250)


def s_h_gate(page, d):
    note = "누르면 신청서 화면으로 가요. 내용을 보내기 전에는 아무 일도 일어나지 않아요."

    def patch(route):
        r = route.fetch()
        try:
            res = r.json()
        except Exception:  # noqa: BLE001
            return route.fulfill(response=r)
        for st in ((res.get("plan") or {}).get("steps") or []) + [res.get("step")]:
            if st and st.get("dst_title") == "장바구니":
                st.update(gate="apply", notice=note, hint=note)
        route.fulfill(response=r, body=json.dumps(res), headers={**r.headers, "content-type": "application/json"})
    page.route("**/session**", patch)
    page.goto(d.hanbit + "/")
    page.evaluate("() => window.__hb && window.__hb.gone('cookie', 'hb-cookie')")
    ask(page, "장바구니 보기")
    page.locator("axis-help .start").click()
    page.wait_for_function(f"() => {W}.getAttribute('data-gate') === 'apply' && {W}.hasAttribute('data-hl')", timeout=10000)
    page.wait_for_timeout(300)


def s_h_unnamed(page, d):
    page.goto(d.hanbit + "/")
    page.evaluate("() => window.__hb && window.__hb.gone('cookie', 'hb-cookie')")
    ask(page, "장바구니 보기")
    start(page)


def s_popup(page, d):
    pop = ROOT / "extension" / "popup.html"
    if not pop.exists():
        raise FileNotFoundError("extension/popup.html 없음(리디자인 전에는 팝업이 없었다)")
    stub = ("window.chrome = {runtime: {getManifest: () => ({version: '0.3', name: 'AXIS 안내'}), openOptionsPage: () => {}},"
            " tabs: {query: (q, cb) => cb([{url: 'http://127.0.0.1:8000/orders'}])}};")
    page.add_init_script(stub)
    def health(r):   # 팝업은 확장 출처라 CORS가 없지만 file:// 로 찍으니 응답에 허용 헤더를 붙인다
        res = r.fetch(url=r.request.url.replace(":8765", f":{d.sp}"))
        r.fulfill(response=res, headers={**res.headers, "access-control-allow-origin": "*"})
    page.route("http://127.0.0.1:8765/**", health)
    page.goto(pop.as_uri())
    page.wait_for_timeout(600)


def s_options(page, d):
    opt = ROOT / "extension" / "options.html"
    if not opt.exists():
        raise FileNotFoundError("extension/options.html 없음")
    page.add_init_script("window.chrome = {runtime: {getManifest: () => ({version: '0.3'})}};")
    page.goto(opt.as_uri())
    page.wait_for_timeout(400)


STATES = {
    # 데모 사이트(위젯 없이 또는 FAB만)
    "p-landing": s_landing, "p-landing-panel": s_landing_panel, "p-govuk-viewer": s_viewer,
    "p-mini-dashboard": s_page("/", "mini"), "p-mini-orders": s_page("/orders", "mini"),
    "p-mini-order": s_page("/orders/1003", "mini"), "p-mini-settings": s_page("/settings", "mini"),
    "p-hanbit-home": s_page("/", "hanbit"), "p-hanbit-chairs": s_page("/furniture/chairs/", "hanbit"),
    "p-hanbit-item": s_page("/item/101", "hanbit"), "p-hanbit-events": s_page("/events/", "hanbit"),
    "p-riverside-home": s_page("/", "riverside"), "p-riverside-menu": s_riverside_menu,
    "p-riverside-catalog": s_page("/catalog?q=river", "riverside"),
    "p-saesol-home": s_page("/", "saesol"), "p-saesol-menu": s_saesol_menu,
    # 위젯 (mini_admin)
    "w-panel-empty": s_panel_empty, "w-preview": s_preview, "w-notfound": s_notfound, "w-offline": s_offline,
    "w-guide1": s_guide1, "w-pick": s_pick, "w-confirm": s_confirm, "w-confirm-checked": s_confirm_checked,
    "w-danger": s_danger, "w-done-action": s_done_action, "w-replan": s_replan, "w-lost": s_lost, "w-type": s_type,
    "w-home-recent": s_home_recent, "w-minimized": s_minimized,
    # 영어 장면(w-en-*)은 2차에서 뺐다: 지도 라벨이 한국어뿐이라 영어 위젯에 한국어 후보 이름이 섞인다(docs/ui-redesign.md §6)
    # 위젯 (한빛 리빙)
    "h-hover": s_h_hover, "h-hover-child": s_h_hover_child, "h-done": s_h_done, "h-cookie": s_h_cookie,
    "h-consent": s_h_consent, "h-stuck": s_h_stuck, "h-gate": s_h_gate, "h-unnamed": s_h_unnamed,
    # 확장
    "x-popup": s_popup, "x-options": s_options,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skin", action="store_true", help="픽스처에 데모 스킨(리디자인 뒤 코드만)")
    ap.add_argument("--only", default="")
    ap.add_argument("--sizes", default="desktop,mobile")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = [n for n in STATES if not a.only or n in a.only.split(",")]
    d = Demo(a.skin)
    log = {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            for size in a.sizes.split(","):
                w, h = SIZES[size]
                for n in names:
                    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
                    page = ctx.new_page()
                    f = out / f"{n}-{size}.png"
                    try:
                        STATES[n](page, d)
                        page.screenshot(path=str(f))
                        log[f.name] = "ok"
                    except Exception as e:  # noqa: BLE001
                        log[f.name] = f"FAIL {type(e).__name__}: {str(e).splitlines()[0][:160]}"
                        try:
                            page.screenshot(path=str(f))
                        except Exception:  # noqa: BLE001
                            pass
                        if os.environ.get("UI_SHOTS_TRACE"):
                            traceback.print_exc()
                    print(f"{log[f.name][:60]:60s} {f.name}")
                    ctx.close()
            b.close()
    finally:
        d.close()
    prev = out / "shots.json"   # --only로 일부만 다시 찍으면 앞 기록에 덮어 합친다
    merged = {**(json.loads(prev.read_text(encoding="utf-8")) if prev.exists() else {}), **log}
    prev.write_text(json.dumps(dict(sorted(merged.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    bad = [k for k, v in log.items() if v != "ok"]
    print(f"{len(log) - len(bad)}/{len(log)} ok -> {out}")


if __name__ == "__main__":
    main()
