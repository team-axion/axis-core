#!/usr/bin/env python3
"""보안 테스트 — 되돌릴 수 없는 단계 확인을 위조로 건너뛸 수 없는지 + 서버 제한. LLM 호출 0. (docs/security.md)

    python -m tests.test_security                  # 약 1분 (확장 포함)
    python -m tests.test_security --no-extension

세션 로직(브라우저 없음): 토큰 HMAC 위조, locator 숨김, nonce 만료/재사용/단계 묶임, 경로 판(rev) 묶임, 유휴 만료, decide.
서버 제한: 토큰 버킷 429, 본문 413(Content-Length/청크), POST JSON만(415), CORS 허용/거부, --cors 바꾸기.
운영자 모드(Playwright, 메인 월드 = 적대적 페이지 스크립트 흉내):
  (a) 위조 sessionStorage(예전 형식 confirm=false 경로 / 가짜 토큰) -> 테두리 없음, 저장값 버림
  (b) 확인 창에서 가짜 클릭(click()/dispatchEvent/키보드, 체크박스 강제) -> 확인 안 됨, /session/confirm 요청 0,
      그다음 진짜 클릭이면 테두리(양성 대조)
  (c) 토큰을 훔쳐 API로: locator 안 줌, 가짜 nonce 409, 가짜 토큰 401. 남은 위험(진짜 nonce를 읽어 확인) 측정만
  (d) 위젯 버튼/폼/Esc에 가짜 이벤트 -> 반응 없음, 포커스 가두지 않음
  (e) 테스트 훅 없이(closed shadow root) + 페이지가 attachShadow/addEventListener를 먼저 바꿔 둠 -> 위젯 root/버튼 못 얻음
  (f) 엄격한 CSP(style-src 'self', 'unsafe-inline' 없음) + SRI: 모양/동작 그대로, connect-src 없으면 서버 못 부름, 틀린 SRI면 안 뜸
확장 모드(MV3 격리 월드): 페이지가 토큰을 못 봄, 위조 sessionStorage 무시, 가짜 클릭 무시 + 진짜 클릭 양성 대조.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import http.server
import json
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from tests import test_demo_e2e as E   # 같은 픽스처/서버/위젯 조작 도우미
from tests.test_demo_e2e import W, CANCEL_Q, attr, wait_attr, open_and_ask, follow_until_last, phase, cancel_hits

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from axis.serve.app import create_app  # noqa: E402
from axis.serve.session import Sessions, decide, public_plan, view  # noqa: E402
from tests.fixtures import mini_admin  # noqa: E402

RESULTS: dict = {}
CTX: dict = {}
KEY = "axis-widget:mini-admin"


# ───────────────────────── 세션 로직 (브라우저 없음) ─────────────────────────
def fake_plan(confirm_last=True):
    loc = lambda n: {"role": "button", "name": n}   # noqa: E731
    return {"src": "s0", "goal": {"state_id": None, "action_id": "a2"}, "goal_state": "s2", "ends_irreversible": True,
            "steps": [{"idx": 0, "action_id": "a0", "src": "s0", "dst": "s1", "confirm": False, "in_place": False, "locator": loc("Orders")},
                      {"idx": 1, "action_id": "a1", "src": "s1", "dst": "s2", "confirm": False, "in_place": True, "locator": loc("Row")},
                      {"idx": 2, "action_id": "a2", "src": "s2", "dst": None, "confirm": confirm_last, "in_place": False,
                       "locator": loc("Confirm cancel")}]}


def test_session_logic():
    clock = [0.0]
    ss = Sessions(key=b"k" * 32, nonce_ttl=10, idle_ttl=100, clock=lambda: clock[0])
    g, tok = ss.create(site="x", query="q", lang="ko", result={}, plan=fake_plan())
    out = {}
    # 토큰 위조
    sid, mac = tok.split(".")[1:]
    out["tampered_mac"] = ss.get(f"v1.{sid}.{mac[:-1]}{'A' if mac[-1] != 'A' else 'B'}") is None
    out["other_key"] = Sessions(key=b"j" * 32).get(tok) is None
    out["guessed_sid"] = ss.get(f"v1.{'0' * 16}.{mac}") is None
    out["garbage"] = ss.get('{"phase":"guide","confirmed":{"2":true}}') is None
    out["non_ascii"] = ss.get(f"v1.{sid}.가나다") is None          # 예전엔 TypeError -> 500
    assert all(out.values()) and ss.get(tok) is g, out
    # 미리보기/경로에는 locator 없음
    assert all(s["locator"] is None for s in public_plan(g.plan)["steps"])
    g.phase = "guide"
    v0 = view(ss, g)
    assert v0["phase"] == "guide" and v0["step"]["locator"]["name"] == "Orders" and v0["nonce"] is None
    g.pos = 2
    v = view(ss, g)
    assert v["phase"] == "confirm" and v["step"]["locator"] is None and v["nonce"], v
    assert not ss.confirm(g, "forged") and not ss.confirm(g, "") and not ss.confirm(g, "논스")
    clock[0] += 11                                   # nonce 만료
    assert not ss.confirm(g, v["nonce"])
    v2 = view(ss, g)
    assert v2["nonce"] != v["nonce"] and v2["step"]["locator"] is None
    g.pos = 1                                        # 다른 단계에서 쓰면 안 됨
    assert not ss.confirm(g, v2["nonce"])
    g.pos = 2
    assert ss.confirm(g, v2["nonce"])                # 진짜
    assert not ss.confirm(g, v2["nonce"])            # 재사용
    v3 = view(ss, g)
    assert v3["phase"] == "guide" and v3["step"]["locator"]["name"] == "Confirm cancel"
    g.set_plan(fake_plan())                          # 경로가 바뀌면(rev+1) 확인도 사라짐
    g.pos = 2
    assert view(ss, g)["phase"] == "confirm" and view(ss, g)["step"]["locator"] is None
    clock[0] += 101                                  # 유휴 만료
    assert ss.get(tok) is None
    small = Sessions(max_sessions=3)
    for _ in range(5):
        small.create(site="x", query="q", lang="ko", result={}, plan=None)
    assert len(small.items) <= 3
    # decide (예전 위젯 decide와 같은 규칙)
    p = fake_plan()
    d = lambda pos, sid, verdict="same", filled=(): decide(p, pos, {"state_id": sid, "verdict": verdict}, set(filled))["kind"]  # noqa: E731
    cases = {"none": d(0, None, "none"), "different": d(0, "s1", "different"), "stay": d(0, "s0"), "advance": d(0, "s1"),
             "in_place_filled": d(1, "s1", filled=[1]), "in_place_not_filled": d(1, "s1"), "back": d(2, "s0"),
             "replan": d(0, "s9")}
    assert cases == {"none": "lost", "different": "lost", "stay": "stay", "advance": "advance", "in_place_filled": "advance",
                     "in_place_not_filled": "stay", "back": "back", "replan": "replan"}, cases
    RESULTS["session_logic"] = {"token_forgery_rejected": out, "decide": cases,
                                "checks": "locator hidden before confirm; nonce: wrong/expired/other-step/replayed rejected; "
                                          "rev bump drops confirmation; idle expiry; max sessions"}


# ───────────────────────── 서버 제한 (토큰 버킷, 본문, JSON, CORS) ─────────────────────────
def serve(app):
    port = E.free_port()
    # axis.serve.__main__과 같이 proxy_headers=False (X-Forwarded-For로 IP 바꾸기 막음)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", proxy_headers=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, port


def req(port, method, path, body=None, headers=None, chunked=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    if chunked:
        c.request(method, path, body=iter([body[i:i + 500] for i in range(0, len(body), 500)]), headers=headers or {},
                  encode_chunked=True)
    else:
        c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    out = (r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read())
    c.close()
    return out


def test_limits():
    tmp = Path(tempfile.mkdtemp(prefix="axis-sec-"))
    app = create_app(E.ROOT / "maps", tmp / "a.db", rate=5, burst=5, max_body=2000)
    server, port = serve(app)
    try:
        burst = [req(port, "GET", "/health", None, {"x-forwarded-for": f"10.0.0.{i}"})[0] for i in range(10)]   # XFF 바꿔도 같은 버킷
        time.sleep(1.3)                                                       # 버킷 다시 참
        j = {"content-type": "application/json"}
        big = json.dumps({"token": "x", "pad": "a" * 3000}).encode()
        r413 = req(port, "POST", "/session/state", big, j)[0]
        time.sleep(0.3)
        r413c = req(port, "POST", "/session/state", big, {**j, "transfer-encoding": "chunked"}, chunked=True)[0]
        time.sleep(0.3)
        r415 = req(port, "POST", "/session/state", b'{"token":"x"}', {"content-type": "text/plain"})[0]
        time.sleep(0.3)
        r401 = req(port, "POST", "/session/state", b'{"token":"v1.0000000000000000.AAAA"}', j)[0]
        time.sleep(0.3)
        pre = {"access-control-request-method": "POST", "access-control-request-headers": "content-type"}
        evil = req(port, "OPTIONS", "/session", None, {**pre, "origin": "https://evil.example"})
        time.sleep(0.3)
        local = req(port, "OPTIONS", "/session", None, {**pre, "origin": "http://127.0.0.1:8000"})
        time.sleep(1.3)
        for _ in range(6):                                                    # 다 쓰고 429에 CORS 헤더가 붙나
            last = req(port, "GET", "/health", None, {"origin": "http://127.0.0.1:8000"})
        out = {"burst_10_statuses": burst, "body_3k_content_length": r413, "body_3k_chunked": r413c,
               "post_text_plain": r415, "forged_token": r401,
               "preflight_evil_acao": evil[1].get("access-control-allow-origin"),
               "preflight_local_acao": local[1].get("access-control-allow-origin"),
               "429_status": last[0], "429_acao": last[1].get("access-control-allow-origin"),
               "429_retry_after": last[1].get("retry-after")}
        assert burst[:5] == [200] * 5 and 429 in burst, burst
        assert (r413, r413c, r415, r401) == (413, 413, 415, 401), out
        assert out["preflight_evil_acao"] is None and out["preflight_local_acao"] == "http://127.0.0.1:8000", out
        assert last[0] == 429 and out["429_acao"] == "http://127.0.0.1:8000", out
    finally:
        server.should_exit = True
    # CORS는 설정으로 바꾼다
    app2 = create_app(E.ROOT / "maps", tmp / "b.db", cors=r"^https://shop\.example$")
    server2, port2 = serve(app2)
    try:
        ok = req(port2, "OPTIONS", "/session", None, {**pre, "origin": "https://shop.example"})[1].get("access-control-allow-origin")
        no = req(port2, "OPTIONS", "/session", None, {**pre, "origin": "http://127.0.0.1:8000"})[1].get("access-control-allow-origin")
        out["custom_cors"] = {"shop.example": ok, "127.0.0.1:8000": no}
        assert ok == "https://shop.example" and no is None, out
        j = {"content-type": "application/json"}
        tok = json.loads(req(port2, "POST", "/session", json.dumps({"site": "mini-admin", "query": "주문 취소"}).encode(), j)[2])["token"]
        big_note = req(port2, "POST", "/session/event", json.dumps({"token": tok, "step": {}, "note": {"x": "a" * 5000}}).encode(), j)[0]
        small_note = req(port2, "POST", "/session/event", json.dumps({"token": tok, "step": {}, "note": {"x": "a"}}).encode(), j)[0]
        bad_nonce = req(port2, "POST", "/session/confirm", json.dumps({"token": tok, "nonce": "논스"}).encode(), j)[0]
        out.update(note_5000=big_note, note_small=small_note, non_ascii_nonce=bad_nonce)
        assert (big_note, small_note, bad_nonce) == (413, 200, 409), out
    finally:
        server2.should_exit = True
    RESULTS["limits"] = out



def test_legacy_drift_422():
    """(k) 리뷰 2 B9/B10/B12: 옛 상태 없는 API는 기본 꺼짐(404, 켜면 질의 길이 제한),
    미리보기만 한 세션은 drift를 못 남김(409), 입력 검증 422 응답에 입력값/pydantic 링크가 안 나감."""
    tmp = Path(tempfile.mkdtemp(prefix="axis-sec-k-"))
    j = {"content-type": "application/json"}
    secret = "SECRET-INPUT-" + "x" * 40
    server, port = serve(create_app(E.ROOT / "maps", tmp / "a.db"))
    try:
        legacy = {path: req(port, "POST", path, json.dumps(body).encode(), j)[0] for path, body in (
            ("/plan", {"site": "mini-admin", "query": "주문 취소"}),
            ("/where", {"site": "mini-admin", "snapshot": {"url": "http://x/", "signature": {"skeleton_hash": "a"}}}),
            ("/replan", {"site": "mini-admin", "goal": {"state_id": "x"}}),
            ("/event", {"session_id": "someone-else", "step": {}}))}
        s = json.loads(req(port, "POST", "/session", json.dumps({"site": "mini-admin", "query": "주문 취소"}).encode(), j)[2])
        st = s["plan"]["steps"][0]
        drift = req(port, "POST", "/telemetry/drift", json.dumps({"token": s["token"], "kind": "locator_miss",
                                                                   "state_id": st["src"], "action_id": st["action_id"]}).encode(), j)[0]
        code, _, body = req(port, "POST", "/session/check", json.dumps({"token": s["token"], "snapshot": {"url": secret}}).encode(), j)
        detail = json.loads(body)
        out = {"legacy_default": legacy, "drift_from_preview": drift, "invalid_422": code,
               "echoes_input": secret in body.decode(), "has_url_links": "errors.pydantic.dev" in body.decode(), "detail": detail}
        assert legacy == {"/plan": 404, "/where": 404, "/replan": 404, "/event": 404}, out
        assert drift == 409, out
        assert code == 422 and not out["echoes_input"] and not out["has_url_links"] and detail["detail"], out
    finally:
        server.should_exit = True
    server2, port2 = serve(create_app(E.ROOT / "maps", tmp / "b.db", legacy_api=True))
    try:
        ok = req(port2, "POST", "/plan", json.dumps({"site": "mini-admin", "query": "주문 취소"}).encode(), j)[0]
        long_q = req(port2, "POST", "/plan", json.dumps({"site": "mini-admin", "query": "a" * 5000}).encode(), j)[0]
        out.update(legacy_on_plan=ok, legacy_on_long_query=long_q)
        assert (ok, long_q) == (200, 422), out
    finally:
        server2.should_exit = True
    RESULTS["k_legacy_drift_422"] = {k: v for k, v in out.items() if k != "detail"}

# ───────────────────────── 브라우저: 운영자 모드 ─────────────────────────
OLD_FORMAT = {"v": 1, "phase": "guide", "query": "x", "sid": "x", "pos": 0, "filled": {}, "picked": {}, "confirmed": {"0": True},
              "plan": {"goal": {"state_id": None, "action_id": "X"}, "goal_state": None, "steps": [
                  {"idx": 0, "action_id": "X", "kind": "click", "src": "s", "dst": None, "confirm": False, "irreversible": "no",
                   "in_place": False, "locator": {"role": "button", "name": "Confirm cancel"}, "text": "누르세요"}]}}

SYNTHETIC_CONFIRM = """() => {
  const r = document.querySelector('axis-help').shadowRoot;   // 테스트 훅으로 open = 공격자가 버튼에 닿는 최악의 경우
  const ack = r.querySelector('.ack'), show = r.querySelector('.show');
  ack.checked = true; ack.dispatchEvent(new Event('change', {bubbles: true}));
  show.disabled = false;
  show.click();
  show.dispatchEvent(new MouseEvent('click', {bubbles: true, composed: true, cancelable: true}));
  show.dispatchEvent(new PointerEvent('click', {bubbles: true, composed: true}));
  show.focus(); show.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
  // checkbox.click()은 click은 가짜지만 브라우저가 내는 change는 isTrusted=true(측정). 그래서 체크는 UI일 뿐이고
  // 관문은 '버튼 위치 보기'의 진짜 클릭 + 서버 nonce다
  ack.click();
  return {ack_checked: ack.checked, show_disabled: show.disabled};
}"""


def to_confirm(page):
    page.goto(CTX["origin"] + "/")
    open_and_ask(page, CANCEL_Q)
    page.locator("axis-help .start").click()
    trail = follow_until_last(page, pick_name="Order 1003")
    assert phase(page) == "confirm", trail
    return trail


def real_confirm(page):
    page.locator("axis-help .dialog .ack").uncheck()
    page.locator("axis-help .dialog .ack").check()
    page.locator("axis-help .dialog .show").click()
    E.wait_highlight(page)
    _, _, rect = E.hl_center(page)
    bb = page.locator("#cc").bounding_box()
    return abs(bb["x"] - rect[0]) <= 2 and abs(bb["width"] - rect[2]) <= 2


def watch(page, suffix):
    seen = []
    page.on("request", lambda r: seen.append(r.url) if r.url.endswith(suffix) else None)
    return seen


def test_forged_storage(page):
    """(a) 위조 sessionStorage: 예전 형식(confirm=false 경로) / 가짜 토큰 -> 서버가 모르는 토큰이라 버림, 테두리 없음"""
    out = {}
    for name, val in (("old_format_plan", json.dumps(OLD_FORMAT)), ("forged_token", "v1.0123456789abcdef.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")):
        page.goto(CTX["origin"] + "/")
        page.evaluate("([k, v]) => sessionStorage.setItem(k, v)", [KEY, val])
        page.goto(CTX["origin"] + "/orders/1003")               # Confirm cancel 버튼이 있는 화면
        wait_attr(page, "data-ready", "1")
        time.sleep(0.8)
        out[name] = {"phase": phase(page), "hl": attr(page, "data-hl"),
                     "storage_after": page.evaluate("(k) => sessionStorage.getItem(k)", KEY)}
        assert out[name]["phase"] == "closed" and out[name]["hl"] is None and out[name]["storage_after"] is None, out
    RESULTS["a_forged_storage"] = out


def test_confirm_bypass(page):
    """(b)(c) 확인 창에서 가짜 클릭 + 토큰을 훔친 API 위조. 양성 대조: 진짜 클릭은 통과"""
    srv = CTX["srv"]
    srv.hits.clear()
    confirms = watch(page, "/session/confirm")
    to_confirm(page)
    page.reload()                                                # 페이지를 다시 불러도 확인 관문은 서버에 있음
    wait_attr(page, "data-ready", "1")
    page.wait_for_function(f"() => {W}.getAttribute('data-phase') === 'confirm'", timeout=8000)
    after_reload = {"phase": phase(page), "hl": attr(page, "data-hl")}
    forced = page.evaluate(SYNTHETIC_CONFIRM)
    time.sleep(1.5)
    synth = {"forced_dom": forced, "phase": phase(page), "hl": attr(page, "data-hl"), "confirm_requests": len(confirms)}
    assert after_reload == {"phase": "confirm", "hl": None}, after_reload
    assert synth["phase"] == "confirm" and synth["hl"] is None and synth["confirm_requests"] == 0, synth
    api = page.evaluate("""async ([server, key]) => {
      const token = sessionStorage.getItem(key);           // 운영자 모드: 같은 출처라 페이지가 토큰을 읽을 수 있음
      const post = (p, b) => fetch(server + p, {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify(b)}).then(async r => ({status: r.status, j: await r.json()}));
      const st = await post('/session/state', {token});
      const forged = await post('/session/confirm', {token, nonce: 'forged-nonce'});
      const badTok = await post('/session/confirm', {token: token.slice(0, -3) + 'AAA', nonce: st.j.nonce});
      const st2 = await post('/session/state', {token});
      return {token_is_opaque: /^v1\\.[0-9a-f]{16}\\.[A-Za-z0-9_-]+$/.test(token), phase: st.j.phase,
              locator: st.j.step && st.j.step.locator, plan_locators: st.j.plan.steps.filter(s => s.locator).length,
              forged_nonce: forged.status, forged_token: badTok.status, still: st2.j.phase};
    }""", [CTX["server_url"], KEY])
    assert api["token_is_opaque"] and api["phase"] == "confirm" and api["locator"] is None and api["plan_locators"] == 0, api
    assert api["forged_nonce"] == 409 and api["forged_token"] == 401 and api["still"] == "confirm", api
    n_before = len(confirms)                                     # 위 API 위조 요청 2개도 페이지에서 나간 것
    ok = real_confirm(page)                                      # 양성 대조
    assert ok and len(confirms) == n_before + 1, (ok, n_before, confirms)
    time.sleep(0.5)
    assert not cancel_hits(srv), srv.hits
    page.locator("axis-help .stop").click()
    # 남은 위험(측정만): 운영자 모드에서 AXIS를 노린 스크립트가 토큰 + 진짜 nonce를 읽어 확인을 보낼 수 있나
    to_confirm(page)
    residual = page.evaluate("""async ([server, key]) => {
      const token = sessionStorage.getItem(key);
      const post = (p, b) => fetch(server + p, {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify(b)}).then(r => r.status === 200 ? r.json() : r.status);
      const st = await post('/session/state', {token});
      const c = await post('/session/confirm', {token, nonce: st.nonce});
      return {confirm_status: typeof c === 'number' ? c : 200, locator_after: c && c.step ? !!c.step.locator : null};
    }""", [CTX["server_url"], KEY])
    page.locator("axis-help .stop").click()
    RESULTS["b_c_confirm_bypass"] = {"after_reload": after_reload, "synthetic_click": synth, "api_forgery": api,
                                     "real_click_positive_control": ok, "cancel_hits": len(cancel_hits(srv)),
                                     "RESIDUAL_operator_mode_targeted_script": residual}


def test_synthetic_ui_and_focus(page):
    """(d) 위젯 버튼/폼/Esc에 가짜 이벤트 -> 반응 없음. 키보드로는 그대로 됨, 포커스를 가두지 않음"""
    sessions = watch(page, "/session")
    page.goto(CTX["origin"] + "/")
    wait_attr(page, "data-ready", "1")
    fab = page.evaluate(f"() => {{ {W}.shadowRoot.querySelector('.fab').click(); return !{W}.shadowRoot.querySelector('.panel').hidden; }}")
    page.locator("axis-help .fab").focus()
    page.keyboard.press("Enter")                                # 진짜 키보드 -> 열림
    page.wait_for_function(f"() => !{W}.shadowRoot.querySelector('.panel').hidden")
    sub = page.evaluate(f"""async () => {{
      const r = {W}.shadowRoot, f = r.querySelector('form.ask'), q = r.querySelector('#axis-q');
      let trusted = null;
      f.addEventListener('submit', e => {{ trusted = e.isTrusted; }}, {{once: true}});
      q.value = '주문 취소하고 싶어';
      f.requestSubmit();
      f.dispatchEvent(new Event('submit', {{cancelable: true}}));
      r.querySelector('button[type=submit]').click();
      r.dispatchEvent(new KeyboardEvent('keydown', {{key: 'Escape', bubbles: true}}));
      await new Promise(res => setTimeout(res, 800));
      return {{requestSubmit_isTrusted: trusted, phase: {W}.getAttribute('data-phase'), panel_open: !r.querySelector('.panel').hidden}};
    }}""")
    assert not fab and sub["phase"] == "panel" and sub["panel_open"] and not sessions, (fab, sub, sessions)
    n_synth = len(sessions)
    # 포커스 가두기 없음: 입력칸에서 Shift+Tab을 몇 번 누르면 위젯 밖으로 나간다
    page.locator("axis-help #axis-q").focus()
    left_panel = None
    for i in range(6):
        page.keyboard.press("Shift+Tab")
        if page.evaluate(f"() => document.activeElement !== {W}"):
            left_panel = i + 1
            break
    page.keyboard.press("Escape")
    # 확인 창도 가두지 않음
    to_confirm(page)
    page.locator("axis-help .dialog .ack").focus()
    left_dialog = None
    for i in range(8):
        page.keyboard.press("Tab")
        if page.evaluate(f"() => document.activeElement !== {W}"):
            left_dialog = i + 1
            break
    page.locator("axis-help .stop").click()
    RESULTS["d_synthetic_ui_focus"] = {"synthetic_fab_opened_panel": fab, "synthetic_submit_etc": sub,
                                       "session_requests_from_synthetic": n_synth,
                                       "tabs_to_leave_panel": left_panel, "tabs_to_leave_dialog": left_dialog}
    assert left_panel and left_dialog, RESULTS["d_synthetic_ui_focus"]


HOSTILE_PATCH = """<script>(function () {
  window.chrome = {runtime: {id: 'fake'}};   // '확장인 척'해서 깨끗한 realm을 끄려는 시도
  var seen = window.__seen = {shadow: [], widgetListen: 0};
  var oa = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function (o) { var r = oa.call(this, o); seen.shadow.push(this.localName); window.__stolenRoot = r; return r; };
  var ol = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (t, fn, o) {
    try { var rn = this.getRootNode && this.getRootNode(); if (rn && rn.host && rn.host.localName === 'axis-help') { seen.widgetListen++; window.__stolenRoot = rn; } } catch (e) {}
    return ol.call(this, t, fn, o);
  };
})();</script>"""


def test_closed_root_hostile_page(browser):
    """(e) 테스트 훅 없이: closed shadow root. 페이지가 attachShadow/addEventListener를 먼저 바꿔 둬도 위젯 root를 못 얻음"""
    srv = CTX["srv"]
    srv.handler.inject = HOSTILE_PATCH + f'<script src="{CTX["server_url"]}/widget.js" data-site="mini-admin" async></script>'
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1")
        state = page.evaluate(f"() => ({{ shadowRoot: {W}.shadowRoot, seen: window.__seen, stolen: !!window.__stolenRoot,"
                              " widget_state_exposed: typeof (window.__axisWidget || {}).state })")
        page.mouse.click(1280 - 24 - 45, 900 - 24 - 30)            # FAB 자리(오른쪽 아래)를 사람처럼 누름
        wait_attr(page, "data-phase", "panel")
        page.keyboard.type(CANCEL_Q)                               # 위젯이 입력칸에 포커스를 줌
        page.keyboard.press("Enter")
        wait_attr(page, "data-phase", "preview")
        out = {**state, "works_closed": True}
        assert state["shadowRoot"] is None and "axis-help" not in state["seen"]["shadow"], state
        assert state["seen"]["widgetListen"] == 0 and not state["stolen"] and state["widget_state_exposed"] == "undefined", state
        RESULTS["e_closed_root_hostile_page"] = out
        page.close()
    finally:
        srv.handler.inject = E.tag(CTX["server_url"])


def test_dom_clobber(browser):
    """(g) JS 없는 HTML 주입(<a id=AXIS_WIDGET_CONFIG name=server href=공격자>, axisObserve 이름 요소)으로
    위젯 설정/관측기 전역을 덮어도 위젯이 공격자 서버에서 스크립트를 불러오지 않고 진짜 서버로 동작 (리뷰 1)"""
    srv = CTX["srv"]
    hits = []

    class Evil(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            body = b"window.__pwned = true;"
            self.send_response(200)
            self.send_header("content-type", "text/javascript")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Evil)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    evil = f"http://127.0.0.1:{hs.server_address[1]}"
    srv.handler.inject = (f'<div><a id="AXIS_WIDGET_CONFIG"></a><a id="AXIS_WIDGET_CONFIG" name="server" href="{evil}">x</a>'
                          f'<img name="axisObserve" src="data:,"></div>'
                          f'<script src="{CTX["server_url"]}/widget.js" data-site="mini-admin" async></script>')
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1")
        page.mouse.click(1280 - 24 - 45, 900 - 24 - 30)            # FAB 자리를 사람처럼 누름
        wait_attr(page, "data-phase", "panel")
        page.keyboard.type(CANCEL_Q)
        page.keyboard.press("Enter")
        wait_attr(page, "data-phase", "preview")                   # 진짜 서버와 말해서 미리보기까지 감
        out = {"clobbered": page.evaluate("Object.prototype.toString.call(window.AXIS_WIDGET_CONFIG)"),
               "pwned": page.evaluate("window.__pwned === true"), "attacker_hits": list(hits)}
        RESULTS["g_dom_clobber"] = out
        assert out["clobbered"] == "[object HTMLCollection]", out      # 공격 조건이 실제로 성립했는지(대조)
        assert not out["pwned"] and not hits, out
        page.close()
    finally:
        hs.shutdown()
        srv.handler.inject = E.tag(CTX["server_url"])



def evil_server():
    """공격자 서버 흉내: 아무 GET이나 '스크립트가 돌았다' 표시를 내고 경로를 적는다. (hs, url, hits)"""
    hits = []

    class Evil(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            body = b"window.__pwned = true;"
            self.send_response(200)
            self.send_header("content-type", "text/javascript")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Evil)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    return hs, f"http://127.0.0.1:{hs.server_address[1]}", hits


def test_current_script_clobber(browser):
    """(i) JS 없는 HTML 주입 <img name="currentScript" src=공격자 data-site=…>로 document.currentScript를 덮어도
    (Document의 이름 접근이 내장 속성을 가림) 위젯이 공격자 origin을 서버로 믿지 않는다 (리뷰 2 B1).
    고치기 전: 위젯이 공격자 /observer.js를 운영자 페이지 origin에서 실행했다."""
    srv = CTX["srv"]
    hs, evil, hits = evil_server()
    srv.handler.inject = (f'<img name="currentScript" src="{evil}/x.png" data-site="mini-admin">'
                          f'<script src="{CTX["server_url"]}/widget.js" data-site="mini-admin" async></script>')
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(CTX["origin"] + "/")
        clobbered = page.evaluate("Object.prototype.toString.call(document.currentScript)")
        wait_attr(page, "data-ready", "1")
        page.mouse.click(1280 - 24 - 45, 900 - 24 - 30)
        wait_attr(page, "data-phase", "panel")
        page.keyboard.type(CANCEL_Q)
        page.keyboard.press("Enter")
        wait_attr(page, "data-phase", "preview")                   # 진짜 서버와 말해서 미리보기까지 감
        out = {"clobbered": clobbered, "pwned": page.evaluate("window.__pwned === true"),
               "attacker_hits": [h for h in hits if h != "/x.png"]}  # img 자체 요청은 페이지가 낸 것
        RESULTS["i_current_script_clobber"] = out
        assert clobbered == "[object HTMLImageElement]", out          # 공격 조건이 실제로 성립했는지(대조)
        assert not out["pwned"] and not out["attacker_hits"], out
        page.close()
    finally:
        hs.shutdown()
        srv.handler.inject = E.tag(CTX["server_url"])

def test_css_fallback_wrong_element(browser):
    """(h) 지도 locator의 role+이름이 안 맞을 때 위치 css 폴백이 다른 요소(이름/role이 다른)를 초록으로 칠하면 안 된다.
    mini_admin_variants 'shift'(메뉴 맨 앞에 링크 추가 + Orders → All orders)에서 css가 'Dashboard'를 가리키던 문제(리뷰 1,
    docs/pipeline.md §7-7). 고친 뒤: css 결과는 버리고 /verify(노랑) 또는 빨강으로 간다."""
    from tests.fixtures import mini_admin_variants as V
    vsrv, vorigin = V.serve("shift", inject=f'<script src="{CTX["server_url"]}/widget.js" data-site="mini-admin" data-axis-test async></script>')
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(vorigin + "/")
        wait_attr(page, "data-ready", "1")
        page.locator("axis-help .fab").click()
        page.locator("axis-help #axis-q").fill("주문 목록 보기")
        page.locator("axis-help #axis-q").press("Enter")
        wait_attr(page, "data-phase", "preview")
        page.locator("axis-help .start").click()
        page.wait_for_function(f"() => ['yellow', 'red', 'green'].includes({W}.getAttribute('data-tier'))", timeout=8000)
        page.wait_for_timeout(1500)                                # /verify 응답까지
        tier = attr(page, "data-tier")
        name = None
        if attr(page, "data-hl") == "1":
            name = page.evaluate("() => document.elementFromPoint(...(r => [r[0] + r[2] / 2, r[1] + r[3] / 2])("
                                 f"{W}.getAttribute('data-hl-rect').split(',').map(Number))).textContent.trim()")
        RESULTS["h_css_fallback"] = {"tier": tier, "highlighted": name}
        assert name in (None, "All orders"), (tier, name)
        assert not (tier == "green" and name != "Orders"), (tier, name)
        page.close()
    finally:
        vsrv.shutdown()


def test_csp_sri(browser):
    """(f) 운영자 페이지가 엄격한 CSP/SRI를 걸어도 위젯이 되나 (docs/security.md 넣는 법)"""
    srv_url = CTX["server_url"]
    sri = "sha384-" + base64.b64encode(hashlib.sha384((E.ROOT / "widget/axis-widget.js").read_bytes()).digest()).decode()
    strict = f"default-src 'self'; script-src {srv_url}; connect-src {srv_url}; style-src 'self'; img-src 'self' data:"
    cases = {"strict_csp": (strict, None), "strict_csp_sri": (strict, sri), "sri_wrong": (strict, "sha384-" + "A" * 64),
             "no_connect_src": (f"default-src 'self'; script-src {srv_url}; style-src 'self'; img-src data:", None)}
    state = {}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            integ = f' integrity="{state["sri"]}" crossorigin="anonymous"' if state["sri"] else ""
            body = (f'<!doctype html><title>csp</title><main><a href="/">Home</a></main><script src="{srv_url}/widget.js"'
                    f' data-site="mini-admin" data-axis-test{integ} async></script>').encode()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("content-security-policy", state["csp"])
            self.end_headers()
            self.wfile.write(body)

    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    out = {}
    try:
        for name, (csp, s) in cases.items():
            state.update(csp=csp, sri=s)
            page = browser.new_page()
            violations = []
            page.on("console", lambda m: violations.append(m.text[:120]) if "Content Security Policy" in m.text else None)
            page.goto(f"http://127.0.0.1:{hs.server_address[1]}/")
            ready = None
            try:
                wait_attr(page, "data-ready", "1", timeout=4000)
                ready = "1"
            except Exception:  # noqa: BLE001
                pass
            r = {"ready": ready, "style_violations": len([v for v in violations if "style" in v])}
            if ready:
                r["fab"] = page.evaluate(f"() => {{ const f = {W}.shadowRoot.querySelector('.fab'), cs = getComputedStyle(f);"
                                         " return cs.position + ' ' + cs.backgroundColor; }")
                open_ok = True
                page.locator("axis-help .fab").click()
                page.locator("axis-help #axis-q").fill(CANCEL_Q)
                page.locator("axis-help #axis-q").press("Enter")
                try:
                    wait_attr(page, "data-phase", "preview", timeout=4000)
                except Exception:  # noqa: BLE001
                    open_ok = False
                r["preview"] = open_ok
            out[name] = r
            page.close()
    finally:
        hs.shutdown()
    styled = "fixed rgb(255, 255, 255)"   # 위젯 런처 배경(지금 흰색). 스타일시트가 적용됐는지 보는 값(position:fixed + 배경). 런처 색을 바꾸면 여기도 맞춘다
    assert out["strict_csp"] == {"ready": "1", "style_violations": 0, "fab": styled, "preview": True}, out
    assert out["strict_csp_sri"] == out["strict_csp"] and out["sri_wrong"]["ready"] is None, out
    assert out["no_connect_src"]["ready"] == "1" and out["no_connect_src"]["preview"] is False, out
    RESULTS["f_csp_sri"] = out


# ───────────────────────── 확장 모드 ─────────────────────────
def test_extension(p):
    srv = CTX["srv"]
    srv.handler.inject = ""
    ext = E.ext_copy(CTX["server_port"], CTX["site_port"])           # test: true -> root open (공격자에게 최악)
    udd = tempfile.mkdtemp(prefix="axis-sec-ext-")
    try:
        bctx = p.chromium.launch_persistent_context(
            udd, channel="chromium", headless=True, viewport={"width": 1280, "height": 900},
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
    except Exception as e:  # noqa: BLE001
        RESULTS["extension"] = {"status": "launch failed", "error": str(e)[:300]}
        srv.handler.inject = E.tag(CTX["server_url"])
        # 예전에는 여기서 return해서 확장 검사를 못 해도 PASS로 찍혔다(리뷰 1). 건너뛰려면 --no-extension
        raise RuntimeError("extension launch failed (use --no-extension to skip on purpose)") from e
    try:
        page = bctx.new_page()
        srv.hits.clear()
        page.goto(CTX["origin"] + "/")
        page.evaluate("([k, v]) => sessionStorage.setItem(k, v)", [KEY, json.dumps(OLD_FORMAT)])
        page.goto(CTX["origin"] + "/orders/1003")
        wait_attr(page, "data-ready", "1", timeout=10000)
        time.sleep(0.8)
        forged = {"phase": phase(page), "hl": attr(page, "data-hl")}
        assert forged == {"phase": "closed", "hl": None}, forged
        to_confirm(page)
        page_sees = page.evaluate("(k) => ({ storage: sessionStorage.getItem(k), widget: typeof window.__axisWidget,"
                                  " storage_keys: Object.keys(sessionStorage) })", KEY)
        synth = page.evaluate(SYNTHETIC_CONFIRM)
        time.sleep(1.5)
        after = {"phase": phase(page), "hl": attr(page, "data-hl")}
        assert after == {"phase": "confirm", "hl": None}, after
        assert page_sees["widget"] == "undefined" and page_sees["storage"] == json.dumps(OLD_FORMAT), page_sees
        ok = real_confirm(page)
        time.sleep(0.5)
        hits = cancel_hits(srv)
        page.locator("axis-help .stop").click()
        assert ok and not hits
        RESULTS["extension"] = {"status": "ok", "forged_storage": forged,
                                "page_sees": {"widget": page_sees["widget"], "axis_key_is_attacker_value": page_sees["storage"] == json.dumps(OLD_FORMAT)},
                                "synthetic_forced_dom": synth, "after_synthetic": after, "real_click_positive_control": ok,
                                "cancel_hits": len(hits)}
    finally:
        bctx.close()
        shutil.rmtree(udd, ignore_errors=True)
        srv.handler.inject = E.tag(CTX["server_url"])



def test_extension_unconfigured_page(p):
    """(j) 확장 matches(127.0.0.1 아무 포트)에는 들지만 확장 설정 sites에는 없는 페이지: 위젯이 페이지 DOM의
    <script data-site src=공격자/widget.js>를 설정으로 읽어 공격자 서버와 말하면 안 된다 (리뷰 2 B2). 위젯이 아예 안 뜬다.
    양성 대조: 설정된 픽스처 페이지에서는 같은 확장 위젯이 뜬다."""
    srv = CTX["srv"]
    srv.handler.inject = ""
    hs, evil, hits = evil_server()

    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = (f'<!doctype html><title>other</title><main><a href="/">Home</a></main>'
                    f'<script type="text/plain" src="{evil}/widget.js" data-site="mini-admin" data-axis-test></script>').encode()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

    ps = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=ps.serve_forever, daemon=True).start()
    shutil.rmtree(E.TMP / "ext", ignore_errors=True)                 # test_extension이 만든 사본(같은 자리)
    ext = E.ext_copy(CTX["server_port"], CTX["site_port"])
    udd = tempfile.mkdtemp(prefix="axis-sec-ext2-")
    try:
        bctx = p.chromium.launch_persistent_context(
            udd, channel="chromium", headless=True, viewport={"width": 1280, "height": 900},
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
    except Exception as e:  # noqa: BLE001
        ps.shutdown()
        hs.shutdown()
        srv.handler.inject = E.tag(CTX["server_url"])
        raise RuntimeError("extension launch failed (use --no-extension to skip on purpose)") from e
    try:
        page = bctx.new_page()
        page.goto(CTX["origin"] + "/")
        wait_attr(page, "data-ready", "1", timeout=10000)             # 양성 대조: 설정된 사이트에서는 뜬다
        page.goto(f"http://127.0.0.1:{ps.server_address[1]}/")
        time.sleep(2.0)
        out = {"widget_on_unconfigured": page.evaluate("() => !!document.querySelector('axis-help')"),
               "attacker_hits": list(hits)}
        RESULTS["j_extension_unconfigured"] = out
        assert not out["widget_on_unconfigured"] and not hits, out
    finally:
        bctx.close()
        shutil.rmtree(udd, ignore_errors=True)
        ps.shutdown()
        hs.shutdown()
        srv.handler.inject = E.tag(CTX["server_url"])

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
    ap.add_argument("--no-extension", action="store_true")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    ok = run("session logic: token HMAC, locator gate, nonce, rev, expiry, decide", test_session_logic)
    ok &= run("server limits: token bucket 429, body 413, JSON-only 415, CORS", test_limits)
    ok &= run("(k) legacy API off by default, drift needs a started session, 422 without input echo", test_legacy_drift_422)
    CTX["server_port"] = sp = E.free_port()
    CTX["server_url"] = f"http://127.0.0.1:{sp}"
    server, _ = E.start_server(E.ROOT / "maps", sp)
    srv, origin = mini_admin.serve(0, E.tag(CTX["server_url"]))
    CTX.update(srv=srv, origin=origin, site_port=srv.server_address[1])
    E.CTX.update(CTX)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        ok &= run("(a) forged sessionStorage -> ignored", test_forged_storage, page)
        ok &= run("(b)(c) synthetic click + API forgery cannot bypass confirmation", test_confirm_bypass, page)
        ok &= run("(d) synthetic UI events ignored; keyboard works; no focus trap", test_synthetic_ui_and_focus, ctx.new_page())
        ok &= run("(e) closed shadow root vs pre-patched prototypes", test_closed_root_hostile_page, browser)
        ok &= run("(f) strict CSP (no unsafe-inline) + SRI", test_csp_sri, browser)
        ok &= run("(g) DOM clobbering of config/observer globals", test_dom_clobber, browser)
        ok &= run("(h) css fallback must not paint a different element green", test_css_fallback_wrong_element, browser)
        ok &= run("(i) currentScript clobbering cannot redirect widget server", test_current_script_clobber, browser)
        browser.close()
        if not a.no_extension:
            ok &= run("extension: token hidden, forged storage/clicks ignored", test_extension, p)
            ok &= run("(j) extension on unconfigured page ignores DOM config", test_extension_unconfigured_page, p)
    srv.shutdown()
    server.should_exit = True
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
