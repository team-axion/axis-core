#!/usr/bin/env python3
"""데모 리허설: 이미 떠 있는 데모 서버(:8765) + mini_admin(:8000) + 한빛 리빙(:8001)을 docs/demo.md §2 대본 순서대로
헤드리스 Chromium으로 따라가고, 단계마다 화면을 찍는다. 외부 접속 0(gov.uk는 저장된 지도에 /session만), LLM 0.

    python tools/demo_walk.py [--out results/demo-hardening/walk] [--headed] [--channel chrome]   # chrome = 설치된 Google Chrome

먼저 띄울 것(docs/demo.md §1):
    python -m axis.serve --maps maps eval/maps/hanbit-living
    python -m tests.fixtures.mini_admin --port 8000 --widget http://127.0.0.1:8765/widget.js
    python -m tests.fixtures.widget_v2_site --port 8001 --widget http://127.0.0.1:8765/widget.js

사람이 하는 일(클릭, 마우스 올리기)은 전부 진짜 마우스 입력. 위젯 shadow root를 읽으려고 init script가 위젯 <script>에
data-axis-test(테스트 훅)만 붙인다(동작은 같음, docs/decisions-log.md feat/widget-hardening 8).
끝나면 단계별 ok/실패와 화면 파일을 출력하고 하나라도 실패면 exit 1.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.test_demo_e2e import (W, attr, candidates, follow_until_last, hl_center, open_and_ask, phase,  # noqa: E402
                                 preview_steps, wait_attr, wait_highlight)

SERVER, MINI, HANBIT = "http://127.0.0.1:8765", "http://127.0.0.1:8000", "http://127.0.0.1:8001"
HOOK = r"""new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes)
  if (n.tagName === 'SCRIPT' && /\/widget\.js$/.test(n.src || '')) n.setAttribute('data-axis-test', ''); })
  .observe(document, {childList: true, subtree: true});"""


def bar(page) -> str:
    return page.evaluate(f"() => {{ const e = {W}.shadowRoot.querySelector('.bar'); return e && !e.hidden ? e.innerText : null; }}")


def tip(page):
    return page.evaluate(f"() => {{ const e = {W}.shadowRoot.querySelector('.tip'); return e && !e.hidden ? e.textContent : null; }}")


def ring_on(page, css, timeout=8000):
    """주 테두리(data-hl-rect)가 그 요소 위에 올 때까지 기다림(스크롤/우회가 끝난 뒤)."""
    page.wait_for_function("""(s) => { const h = document.querySelector('axis-help'), e = document.querySelector(s);
      if (!h || !e || h.hasAttribute('data-detour')) return false; const r = e.getBoundingClientRect();
      return h.getAttribute('data-hl-rect') === [r.left, r.top, r.width, r.height].map(Math.round).join(','); }""",
                           arg=css, timeout=timeout)
    return True


def mouse_to(page, css):
    b = page.locator(css).bounding_box()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=4)


def post(path, body):
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


# ───────────── 대본 순서 ─────────────
def s0_ready(page):
    h = json.load(urllib.request.urlopen(SERVER + "/health", timeout=5))
    assert {"mini-admin", "hanbit-living", "govuk-demo"} <= set(h["sites"]), h
    page.goto(MINI + "/")
    wait_attr(page, "data-ready", "1")
    return {"sites": h["sites"], "fab": page.locator("axis-help .fab").is_visible()}


def s1_ask(page):
    open_and_ask(page, "주문 취소하고 싶어")
    c, st = candidates(page), preview_steps(page)
    assert c[0] == "주문 취소하기" and len(st) == 3 and st[-1]["badge"], (c, st)
    return {"top3": c[:3], "steps": [s["text"][:40] for s in st], "last_badge": st[-1]["badgeText"]}


def s2_follow(page):
    page.locator("axis-help .start").click()
    wait_highlight(page)
    first = page.locator("axis-help .bar .msg").inner_text()
    trail = follow_until_last(page, pick_name="Order 1003")
    assert phase(page) == "confirm" and page.url.endswith("/orders/1003"), (trail, page.url)
    return {"first_msg": first, "trail": trail}


def s3_confirm(page):
    show = page.locator("axis-help .dialog .show")
    out = {"show_disabled_before_ack": show.is_disabled(), "ring_before_ack": attr(page, "data-hl")}
    assert out["show_disabled_before_ack"] and out["ring_before_ack"] is None, out
    page.locator("axis-help .dialog .ack").check()
    show.click()
    wait_highlight(page)
    _, _, r = hl_center(page)
    bb = page.locator("#cc").bounding_box()
    out["ring_on_confirm_cancel"] = abs(bb["x"] - r[0]) <= 2 and abs(bb["width"] - r[2]) <= 2
    assert out["ring_on_confirm_cancel"], (bb, r)
    return out


def s3b_stop(page):
    page.locator("axis-help .stop").click()
    page.wait_for_function(f"() => !{W}.hasAttribute('data-hl')")
    return {"phase": phase(page)}


def s4_replan(page):
    page.goto(MINI + "/")
    open_and_ask(page, "주문 취소하고 싶어")
    page.locator("axis-help .start").click()
    wait_highlight(page)
    page.locator("header nav a", has_text="Help").click()          # 테두리 아닌 곳
    page.wait_for_load_state("load")
    page.wait_for_function(f"() => {W} && {W}.hasAttribute('data-hl') && location.pathname === '/help'", timeout=10000)
    msg = page.locator("axis-help .bar .msg").inner_text()
    assert "다시 찾았어요" in msg, msg
    return {"msg": msg, "pos": attr(page, "data-pos"), "n": attr(page, "data-n")}


def s5_lost(page):
    page.goto(MINI + "/no-such-page")
    page.wait_for_function(f"() => {W} && {W}.getAttribute('data-tier') === 'red'", timeout=10000)
    out = {"phase": phase(page), "msg": page.locator("axis-help .bar .msg").inner_text()}
    assert out["phase"] == "lost", out
    return out


def s5b_stop(page):
    page.locator("axis-help .stop").click()
    page.wait_for_function(f"() => !{W}.hasAttribute('data-hl') && {W}.getAttribute('data-tier') !== 'red'")
    return {"phase": phase(page)}


def h1_hover(page):
    page.goto(HANBIT + "/")
    page.evaluate("() => sessionStorage.clear()")                    # 쿠키 배너/설문을 처음 상태로
    page.reload()
    open_and_ask(page, "의자 보러 가고 싶어")
    out = {"top3": candidates(page)[:3], "steps": [s["text"] for s in preview_steps(page)]}
    page.locator("axis-help .start").click()
    wait_highlight(page)
    out.update(kind=attr(page, "data-kind"), tip=tip(page))
    assert out["kind"] == "hover" and "누르지 말고 올려만" in out["tip"], out
    return out


def h2_hover_child(page):
    P, C = "nav li.mega:nth-of-type(1) > a", "nav li.mega:nth-of-type(1) .panel a[href='/furniture/chairs/']"
    mouse_to(page, P)
    wait_attr(page, "data-pos", "1")
    ring_on(page, C)
    return {"ring2": attr(page, "data-ring2-rect") is not None}


def h3_arrive(page):
    C = "nav li.mega:nth-of-type(1) .panel a[href='/furniture/chairs/']"
    mouse_to(page, C)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_url("**/furniture/chairs/")
    wait_attr(page, "data-phase", "done")
    out = {"msg": page.locator("axis-help .bar .msg").inner_text(), "survey_shown": page.locator("#survey").count()}
    assert "도착했어요" in out["msg"] and out["survey_shown"] == 1, out          # 설문 창은 픽스처가 띄움(대본에 적음)
    page.locator("axis-help .stop").click()
    return out


def h4_cookie(page):
    page.goto(HANBIT + "/")
    page.evaluate("() => sessionStorage.clear()")
    page.reload()
    open_and_ask(page, "매장 찾기")
    page.locator("axis-help .start").click()
    wait_attr(page, "data-detour", "close")
    out = {"text": page.locator("axis-help .bar .text").inner_text(), "tip": tip(page)}
    _, _, r = hl_center(page)
    bb = page.locator("#cookie .x").bounding_box()
    out["ring_on_close_x"] = abs(bb["x"] - r[0]) <= 2
    assert out["text"] == "먼저 이 창을 닫으세요" and out["ring_on_close_x"], out
    time.sleep(0.8)
    out["banner_still_there"] = page.locator("#cookie").count() == 1         # 위젯이 대신 안 닫음
    assert out["banner_still_there"], out
    return out


def h5_cookie_closed(page):
    mouse_to(page, "#cookie .x")
    page.mouse.down()
    page.mouse.up()
    ring_on(page, "footer a[href='/stores/']")
    out = {"text": page.locator("axis-help .bar .text").inner_text()}
    page.locator("axis-help .stop").click()
    return out


def g1_govuk_offline(page):
    """저장된 실사이트 지도(gov.uk, 2026-10-29 빌드)에 같은 요청: 네트워크 없이 후보와 경로만."""
    out = {}
    for q in ("연금 얼마 받는지 알고 싶어", "자동차세 내고 싶어"):
        r = post("/session", {"site": "govuk-demo", "query": q})
        out[q] = {"top": [c["text"] for c in r["candidates"][:2]], "steps": [s["text"] for s in r["plan"]["steps"]],
                  "llm_calls": r["llm_calls"]}
        post("/session/end", {"token": r["token"]})
    assert out["연금 얼마 받는지 알고 싶어"]["top"][0] == "국가 연금 예상 수령액 확인하기", out
    page.goto((ROOT / "docs" / "figures" / "govuk-demo" / "route.png").as_uri())
    return out


STEPS = [s0_ready, s1_ask, s2_follow, s3_confirm, s3b_stop, s4_replan, s5_lost, s5b_stop,
         h1_hover, h2_hover_child, h3_arrive, h4_cookie, h5_cookie_closed, g1_govuk_offline]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results" / "demo-hardening" / "walk"))
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--channel", help="chrome이면 Playwright Chromium 대신 이 맥에 설치된 Google Chrome")
    a = ap.parse_args()
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    res, foreign = {}, []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=not a.headed, channel=a.channel)
        print("browser", b.version, flush=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 860}, locale="ko-KR")
        ctx.add_init_script(HOOK)
        ctx.on("request", lambda r: foreign.append(r.url)
               if r.url.startswith("http") and not r.url.startswith(("http://127.0.0.1", "http://localhost")) else None)
        page = ctx.new_page()
        for fn in STEPS:
            t = time.time()
            try:
                res[fn.__name__] = {"ok": True, **(fn(page) or {})}
            except Exception as e:  # noqa: BLE001
                res[fn.__name__] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400],
                                    "tb": traceback.format_exc()[-800:]}
            res[fn.__name__]["secs"] = round(time.time() - t, 2)
            try:
                page.screenshot(path=str(out_dir / f"{fn.__name__}.png"))
            except Exception:  # noqa: BLE001
                pass
            print(("ok  " if res[fn.__name__]["ok"] else "FAIL") + f" {fn.__name__} ({res[fn.__name__]['secs']}s)", flush=True)
        b.close()
    res["_foreign_requests"] = foreign
    (out_dir / "walk.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    bad = [k for k, v in res.items() if isinstance(v, dict) and not v.get("ok", True)]
    print(f"{len(STEPS) - len(bad)}/{len(STEPS)} ok, 바깥 요청 {len(foreign)}, 화면 {out_dir}")
    return 1 if bad or foreign else 0


if __name__ == "__main__":
    sys.exit(main())
