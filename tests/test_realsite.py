#!/usr/bin/env python3
"""실사이트 예의 장치(axis/build/siteguard.py)와 실사이트 과제(eval/tasks/realsite) 확인. 로컬 픽스처만, 네트워크 0.

    python -m tests.test_realsite          (레포 루트에서, 약 1분)

(a) live: 문서 로드 상한이 빌더 안에서 hard로 걸리고(서버 문서 hit <= cap), HAR가 남는다
(b) offline: 그 HAR로 다시 빌드하면 서버 요청 0, 상태가 나온다
(c) 429를 받으면 장부에 stop, 그 뒤 요청은 abort, 새 프로세스(Guard)도 시작을 거부
(d) robots: '*' 묶음이 없고 Googlebot 묶음만 있는 robots.txt를 robots_agents로 지킨다
(e) 실사이트 과제 파일 형식(있으면)
"""
from __future__ import annotations

import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import siteguard as SG  # noqa: E402
from tests.fixtures import mini_admin  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-realsite-test-"))


def cfg(origin: str, mode: str, cap: int = 0, **kw) -> Path:
    d = {"site": "t", "host": origin.split("//")[1].split(":")[0], "mode": mode, "phase": "build", "cap": cap,
         "ledger": str(TMP / f"ledger-{kw.pop('tag', mode)}.jsonl") if mode == "live" else None,
         "har_dir": str(TMP / "har"), "record_har": mode == "live", "delay_ms": 0,
         "robots_url": origin + "/robots.txt", **kw}
    p = TMP / f"guard-{mode}-{len(list(TMP.glob('guard-*')))}.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def build(origin: str, guard: Path, out: Path):
    from axis.build import build_graph
    os.environ[SG.ENV] = str(guard)
    try:
        return build_graph(origin + "/", "t", out, depth=1, max_states=6, max_clicks=12, loads=2, delay_ms=0,
                           respect_robots=False, hover=False, scroll=0, log=lambda *_: None)
    finally:
        del os.environ[SG.ENV]


def doc_hits(srv) -> list:
    return [h for h in srv.hits if h[0] == "GET" and not h[1].startswith(("/api/", "/static/")) and not h[1].endswith((".js", ".css", "robots.txt"))]


def test_live_cap_and_offline():
    srv, origin = mini_admin.serve()
    try:
        cap = 8
        res = build(origin, cfg(origin, "live", cap), TMP / "maps-live")
        led = SG.Ledger(TMP / "ledger-live.jsonl")
        print(f"  (a) live: ledger docs={led.n} server doc hits={len(doc_hits(srv))} states={res.report.metrics['states']}")
        assert led.n <= cap, led.n
        assert len(doc_hits(srv)) <= cap, doc_hits(srv)
        hars = list((TMP / "har").glob("*.har.zip"))
        assert hars, "HAR 없음"
        n0 = len(srv.hits)
        res2 = build(origin, cfg(origin, "offline"), TMP / "maps-off")
        print(f"  (b) offline: new server hits={len(srv.hits) - n0} states={res2.report.metrics['states']}")
        assert len(srv.hits) == n0, srv.hits[n0:]
        assert res2.report.metrics["states"] >= 1 and res2.report.ok
    finally:
        srv.shutdown()


class Q(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def do_GET(self):
        self.hits.append(self.path)
        if self.path == "/robots.txt":
            body, st = b"User-agent: Googlebot\nDisallow: /private\n", 200
        elif self.path == "/slow-down":
            body, st = b"<title>x</title>", 429
        else:
            body, st = b"<title>ok</title><a href='/a'>a</a>", 200
        self.send_response(st)
        self.send_header("content-type", "text/plain" if self.path == "/robots.txt" else "text/html")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_stop_and_robots():
    from playwright.sync_api import sync_playwright
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Q)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            # (d) robots_agents
            g = SG.Guard(json.loads(cfg(origin, "live", 10, tag="robots", robots_agents=["Googlebot"]).read_text()))
            ctx = b.new_context()
            SG.attach_sync(ctx, g)
            p = ctx.new_page()
            p.goto(origin + "/")
            n = len(Q.hits)
            p.goto(origin + "/private")
            blocked = p.title().startswith("Blocked")      # 막은 최상위 이동은 로컬 빈 페이지(사이트에 안 보냄)
            print(f"  (d) robots Googlebot group: /private blocked={blocked}, server hits for it={len(Q.hits) - n}")
            assert blocked and "/private" not in Q.hits
            ctx.close()
            # (c) 429 -> stop
            gp = cfg(origin, "live", 10, tag="stop")
            g = SG.Guard(json.loads(gp.read_text()))
            ctx = b.new_context()
            SG.attach_sync(ctx, g)
            p = ctx.new_page()
            p.goto(origin + "/")
            p.goto(origin + "/slow-down")
            n = len(Q.hits)
            p.goto(origin + "/a")
            after = "aborted" if p.title().startswith("Blocked") else "loaded"
            print(f"  (c) 429: stopped={g.stopped!r} next={after} server hits after stop={len(Q.hits) - n}")
            assert g.stopped and after == "aborted" and len(Q.hits) == n
            try:
                SG.Guard(json.loads(gp.read_text()))
                refused = False
            except PermissionError:
                refused = True
            assert refused, "정지된 사이트에서 새 Guard가 시작됨"
            ctx.close()
            b.close()
    finally:
        srv.shutdown()


def test_tasks():
    from eval import realsite as RS
    files = sorted((ROOT / "eval" / "tasks" / "realsite").glob("*.jsonl"))
    if not files:
        print("  (e) SKIP: 실사이트 과제 파일 없음")
        return
    tasks = RS.load_tasks([f.stem for f in files])
    bad = {t["id"]: e for t in tasks if (e := RS.validate(t))}
    ids = [t["id"] for t in tasks]
    print(f"  (e) tasks={len(tasks)} files={len(files)} bad={bad}")
    assert not bad and len(ids) == len(set(ids))
    for f in files:
        ts = [t for t in tasks if t["site"] == f.stem]
        assert len(ts) >= 12, (f.stem, len(ts))
        assert sum(1 for t in ts if (t.get("depth") or 0) >= 2) >= 2, f"{f.stem}: 깊은 과제 2개 미만"


def test_commit_confirm():
    """(f) 서버: 경로 마지막 단계가 로그인/가입류 이름이면 확인 창(steps.COMMIT_LOOKING). 중간 단계와 일반 링크는 그대로."""
    from axis.label.manual import find_action, find_state
    from axis.serve.store import load_site, make_plan
    sm = load_site(ROOT / "maps" / "sauce")
    home = find_state(sm.gv, "/", "o=;e=;s=")
    got = {}
    for name in ("Log In", "Sign up", "About Us"):
        a = find_action(sm.gv, home.state_id, {"role": "link", "name": name})
        p = make_plan(sm, home.state_id, {"state_id": None, "action_id": a.action_id})
        got[name] = p["steps"][-1]["confirm"]
    blog = find_state(sm.gv, "/blogs/news/*", "o=;e=;s=")
    p = make_plan(sm, home.state_id, {"state_id": blog.state_id, "action_id": None})
    print(f"  (f) last-step confirm: {got}, Blog→First Post steps confirm={[s['confirm'] for s in p['steps']]}")
    assert got == {"Log In": True, "Sign up": True, "About Us": False}, got
    assert not any(s["confirm"] for s in p["steps"])


def test_stop_any_phase():
    """(g) 빌드 장부에 stop이 있으면 라이브 단계 Guard도 시작을 거부(리뷰 지적: 단계마다 장부가 따로라 정지가 안 이어졌음)."""
    d = TMP / "phase"
    d.mkdir(exist_ok=True)
    SG.Ledger(d / "ledger-build.jsonl").add(phase="build", kind="stop", reason="HTTP 403 test")
    cfgd = {"site": "t", "host": "127.0.0.1", "mode": "live", "phase": "live", "cap": 5, "ledger": str(d / "ledger-live.jsonl"),
            "robots_url": "http://127.0.0.1:9/robots.txt"}
    try:
        SG.Guard(cfgd)
        refused = False
    except PermissionError:
        refused = True
    print(f"  (g) build-phase stop blocks live guard: {refused}")
    assert refused


class FrameHost(http.server.BaseHTTPRequestHandler):
    hits: list = []
    frame_url = ""

    def do_GET(self):
        self.hits.append(self.path)
        if self.path == "/frame":
            body = b"<title>frame</title><a href='/x'>x</a>"
        elif self.path == "/a":
            body = b"<title>A</title><a href='/'>home</a>"
        else:
            body = (f"<title>home</title><a href='/a'>Alpha</a><iframe src='{self.frame_url}'></iframe>").encode()
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_offline_iframe_no_network():
    """(h) 오프라인 재빌드에서 다른 출처 iframe 이동이 네트워크로 안 나감(리뷰 지적: 빌더 route가 continue_()로 보냈음)."""
    hb = type("B", (FrameHost,), {"hits": []})
    srv_b = http.server.ThreadingHTTPServer(("127.0.0.1", 0), hb)
    ha = type("A", (FrameHost,), {"hits": [], "frame_url": f"http://127.0.0.1:{srv_b.server_address[1]}/frame"})
    srv_a = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ha)
    for sv in (srv_a, srv_b):
        threading.Thread(target=sv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv_a.server_address[1]}"
    global TMP
    keep, TMP = TMP, TMP / "iframe"
    TMP.mkdir(exist_ok=True)
    try:
        build(origin, cfg(origin, "live", 20), TMP / "maps-live")
        nb, na = len(hb.hits), len(ha.hits)
        build(origin, cfg(origin, "offline"), TMP / "maps-off")
        print(f"  (h) live iframe hits={nb}; offline: new iframe-server hits={len(hb.hits) - nb}, new site hits={len(ha.hits) - na}")
        assert nb >= 1 and len(hb.hits) == nb and len(ha.hits) == na
    finally:
        TMP = keep
        srv_a.shutdown()
        srv_b.shutdown()


def main() -> int:
    fails = 0
    for fn in (test_live_cap_and_offline, test_stop_and_robots, test_tasks, test_commit_confirm, test_stop_any_phase,
               test_offline_iframe_no_network):
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as e:  # noqa: BLE001
            fails += 1
            print("FAIL", fn.__name__, repr(e)[:300])
    print("ALL PASS" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
