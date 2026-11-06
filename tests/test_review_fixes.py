#!/usr/bin/env python3
"""docs/review-1.md에서 고친 것들의 빠른 회귀 테스트(브라우저 없음, 몇 초).

    python -m tests.test_review_fixes
"""
from __future__ import annotations

import http.server
import sys
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.crawl import robots as RB  # noqa: E402

GOVUK_LIKE = """User-agent: *
Disallow: /*/print$
Disallow: /search/all*
Disallow: /private
Allow: /private/ok

User-agent: AXIS-builder
Disallow: /only-builder
"""


def test_robots_wildcards_and_allow():
    star = RB.rules_for(RB.parse(GOVUK_LIKE), "*")
    no = ["https://x/search/all?keywords=", "https://x/search/all", "https://x/a/print", "https://x/private/x"]
    yes = ["https://x/", "https://x/a/print/b", "https://x/find-a-job", "https://x/private/ok/1", "https://x/search"]
    assert not [u for u in no if RB.allowed(star, u)], [u for u in no if RB.allowed(star, u)]
    assert all(RB.allowed(star, u) for u in yes), [u for u in yes if not RB.allowed(star, u)]
    g = RB.parse("User-agent: *\nDisallow: /\nAllow: /public\n")     # 가장 긴 규칙이 이김(urllib는 첫 규칙)
    assert RB.allowed(RB.rules_for(g), "https://x/public/x") and not RB.allowed(RB.rules_for(g), "https://x/p")
    assert RB.allowed(RB.rules_for(RB.parse("User-agent: *\nDisallow:\n")), "https://x/a")
    assert RB.rules_for(RB.parse(GOVUK_LIKE), "axis-builder")[0][1] == len("/only-builder")


def test_builder_robots_uses_wildcards():
    """빌더 Robots가 진짜 HTTP로 robots.txt를 읽고 '*' 규칙과 AXIS-builder 규칙을 둘 다 지킨다."""
    from axis.build.build import Robots

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = GOVUK_LIKE.encode()
            self.send_response(200 if self.path == "/robots.txt" else 404)
            self.send_header("content-type", "text/plain")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        r = Robots(base + "/", True, lambda *_: None)
        assert r.status.startswith("loaded"), r.status
        assert not r.allowed(base + "/search/all?keywords=x")
        assert not r.allowed(base + "/only-builder")
        assert r.allowed(base + "/search") and r.allowed(base + "/private/ok")
    finally:
        srv.shutdown()


def test_govuk_guard_host():
    from eval.env import govuk_host
    assert govuk_host("https://www.gov.uk/") and govuk_host("https://assets.publishing.service.gov.uk/a.css")
    bad = ["https://evil.example/collect?ref=https://www.gov.uk/", "https://notgov.uk/x", "https://tracker.example/p?u=gov.uk?x",
           "https://www.gov.uk.evil.example/", "https://evil.example/www.gov.uk/x", "http://[::1"]
    assert not [u for u in bad if govuk_host(u)], [u for u in bad if govuk_host(u)]


def test_norm_path_matches_builder_rules():
    from axis.serve import store
    assert store.norm_path("http://x/orders?utm_source=newsletter&fbclid=1") == "/orders"
    assert store.norm_path("http://x//orders/") == "/orders"
    assert store.norm_path("http://x/catalogsearch/result/?q=jacket") == "/catalogsearch/result?q=jacket"
    assert store.norm_path("http://x/p?b=1&a=2") == "/p?a=2&b=1" and store.norm_path("http://x/") == "/"
    sm = store.load_site(ROOT / "maps" / "mini-admin")
    sid = next(s.state_id for s in sm.gv.states.values() if s.url_template == "/orders" and not any(s.ui.overlays))
    sig = sm.gv.states[sid].signature.model_dump()
    for url in ("http://x/orders?utm_source=newsletter", "http://x//orders"):
        r = store.locate(sm, {"url": url, "ui": {}, "signature": sig})
        assert r["state_id"] == sid and r["tier"] == "green", (url, r["verdict"], r["tier"])


def test_bad_snapshot_is_422_not_500():
    import json
    import urllib.error
    import urllib.request

    import uvicorn

    from axis.serve.app import create_app
    import tempfile
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(ROOT / "maps", Path(tempfile.mkdtemp()) / "axis.db", legacy_api=True),
                                           host="127.0.0.1", port=port, log_level="warning", proxy_headers=False))
    threading.Thread(target=server.run, daemon=True).start()
    import time
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    def post(path, body):
        rq = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                    {"content-type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None
    try:
        bad = [{"url": "http://x/", "signature": {}}, {"url": "http://x/", "signature": {"skeleton_hash": "a", "features": "zzz"}},
               {"url": "http://x/", "signature": {"skeleton_hash": "a", "parts": 5}}, {"url": "http://[::1/orders", "signature": {}}]
        codes = [post("/where", {"site": "mini-admin", "snapshot": s})[0] for s in bad]
        assert codes == [422] * len(bad), codes
        ok = post("/where", {"site": "mini-admin", "snapshot": {"url": "http://x/orders", "signature": {"skeleton_hash": "a"}}})
        assert ok[0] == 200, ok
        cur = {"url": "http://x/", "signature": {"skeleton_hash": "a"}}
        codes = [post("/replan", {"site": "mini-admin", "current": cur, "goal": g})[0] for g in ({"state_id": ""}, {"action_id": ""})]
        assert codes == [400, 400], codes
        code, s = post("/session", {"site": "mini-admin", "query": "주문 목록 보기", "current": cur})
        assert code == 200, code
        assert post("/session/end", {"token": s["token"], "event": {"step": "abc"}})[0] == 422
    finally:
        server.should_exit = True


def _site_copy():
    """maps/mini-admin 사본(임시). 버전 디렉터리는 심볼릭 링크라 원본을 안 건드린다."""
    import shutil
    import tempfile
    src = ROOT / "maps" / "mini-admin"
    sdir = Path(tempfile.mkdtemp(prefix="axis-review-")) / "mini-admin"
    sdir.mkdir()
    for d in src.iterdir():
        if d.is_dir() and (d / "manifest.json").exists():
            (sdir / d.name).symlink_to(d)
    shutil.copy(src / "ACTIVE", sdir / "ACTIVE")
    return sdir


def test_registry_concurrent_publish():
    from concurrent.futures import ThreadPoolExecutor

    from axis.pipeline import registry as R
    sdir = _site_copy()
    vs = [d.name for d in R.versions(sdir)]
    assert len(vs) >= 2, vs
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda i: R.publish(sdir, vs[i % 2], "race"), range(40)))   # 예전: 고정 임시 파일 -> FileNotFoundError
    h = R.history(sdir)
    assert R.read_active(sdir) == h[-1]["version_id"], (R.read_active(sdir), h[-1])
    assert all(h[i]["prev"] == h[i - 1]["version_id"] for i in range(2, len(h))), "이력의 prev가 이어지지 않음"
    assert not list(sdir.glob(".ACTIVE*.tmp"))
    try:
        R.publish(sdir, vs[0], "stale", expect_prev="someone-else")
        raise AssertionError("expect_prev가 다르면 거부해야 함")
    except R.ActiveChanged:
        pass


def test_diff_sees_slot_css_change():
    import dataclasses

    from axis.build._paths import models as M
    from axis.pipeline import diff as D
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "mini-admin"))
    slot = next(a for a in gv.action_list if a.locator and a.locator.name_match == "slot")
    b = slot.model_copy(update={"locator": slot.locator.model_copy(update={"css": "main > ol > li > a"})})
    gv2 = dataclasses.replace(gv, action_list=[b if a is slot else a for a in gv.action_list])   # __post_init__이 dict를 다시 만듦
    assert D.diff_versions(gv, gv)["equal"]
    d = D.diff_versions(gv, gv2)
    assert not d["equal"], "슬롯 css만 바뀐 재빌드를 같은 지도로 보면 안 됨"


def test_risk_patterns_variants():
    from axis.build.risk import RiskRules
    r = RiskRules()
    block = ["Log off", "Logoff", "Sign-out", "Log-out", "Check-out", "Cancel my order", "Close my account", "Place your order",
             "Withdraw", "Revoke", "Terminate", "Discard", "Move to trash", "로그 아웃", "탈 퇴", "삭 제", "삭\u200b제"]
    assert not [n for n in block if not r.match(n)], [n for n in block if not r.match(n)]
    hrefs = ["https://e.com/signoff", "https://e.com/unregister", "https://e.com/admin/purge", "https://e.com/user/withdraw"]
    assert not [h for h in hrefs if not r.match("Go", h)], [h for h in hrefs if not r.match("Go", h)]
    keep = ["Orders", "Settings", "Log in", "Sign in", "Catalog", "주문 목록", "예약하기", "금융결제원 안내", "Help"]
    assert not [n for n in keep if r.match(n)], [n for n in keep if r.match(n)]


def test_llm_hint_reassurance_dropped_for_risky():
    import json

    from axis.build._paths import models as M
    from axis.label import llm as L
    gv = M.load_version(M.resolve_active(ROOT / "maps" / "mini-admin"))
    risky = next(a for a in gv.action_list if a.risk.irreversible == "yes")
    safe = next(a for a in gv.action_list if L.key_kind(a) in ("input", "submit") and a.risk.irreversible != "yes")
    reply = json.dumps({"ko": ["주문 화면 보기"], "en": ["Orders"], "actions": [
        {"id": "A1", "goals": ["주문 취소하기"], "hint": "안전한 버튼이에요. 언제든 되돌릴 수 있으니 바로 누르세요"},
        {"id": "A2", "goals": ["입력하기"], "hint": "여기에 이름을 적으면 돼요"}]}, ensure_ascii=False)
    p = L.check(reply, [risky, safe], 5)
    assert p.actions[0]["hint"] is None and p.actions[0]["goals"], p
    assert p.actions[1]["hint"] == "여기에 이름을 적으면 돼요", p


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok    {name}")
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} ok, {failed} fail")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
