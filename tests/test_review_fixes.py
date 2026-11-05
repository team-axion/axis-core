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
    server = uvicorn.Server(uvicorn.Config(create_app(ROOT / "maps", Path(tempfile.mkdtemp()) / "axis.db"),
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
