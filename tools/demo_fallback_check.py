#!/usr/bin/env python3
"""데모 중 문제가 났을 때 물러나는 길이 실제로 되는지 확인(진짜 LLM 호출 0, 외부 접속 0). 데모 포트(8765/8000/8001)는 안 씀.

    python tools/demo_fallback_check.py [--out results/demo-hardening/fallback.json]

1. vLLM이 502만 냄(가짜 서버) + 서버 --llm-rerank  -> /session 200, BM25 후보 그대로, 응답 llm.errors >= 1
2. vLLM 자리에 아무것도 없음(연결 거절) + --llm-rerank -> 위와 같음
3. 안내 중 서버 재시작 -> 새로 고친 페이지에서 위젯이 닫힌 상태(옛 토큰 401), 다시 물으면 미리보기
판정 기준은 results/demo-hardening/prereg.md B. 하나라도 어긋나면 exit 1.
"""
from __future__ import annotations

import argparse
import http.server
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="axis-fallback-"))


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(port: int, *extra: str) -> subprocess.Popen:
    pr = subprocess.Popen([sys.executable, "-m", "axis.serve", "--port", str(port), "--db", str(TMP / "axis.db"), *extra],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
            return pr
        except OSError:
            time.sleep(0.25)
    pr.terminate()
    raise RuntimeError("server did not start")


def session(port: int, site: str, query: str) -> tuple[dict, float]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/session", data=json.dumps({"site": site, "query": query}).encode(),
                                 headers={"content-type": "application/json"})
    t = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=30))
    return r, time.time() - t


class Bad502(http.server.BaseHTTPRequestHandler):
    hits = 0

    def log_message(self, *a):
        pass

    def _r(self):
        Bad502.hits += 1
        b = b"<html><body>502 Bad Gateway</body></html>"
        self.send_response(502)
        self.send_header("content-type", "text/html")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    do_GET = do_POST = _r


def llm_case(llm_url: str) -> dict:
    port = free_port()
    pr = start_server(port, "--llm-rerank", "--llm-url", llm_url)
    try:
        r, secs = session(port, "mini-admin", "주문 취소하고 싶어")
        out = {"top3": [c["text"] for c in r["candidates"][:3]], "secs": round(secs, 2),
               "llm_errors": (r.get("llm") or {}).get("errors"), "llm_calls_field": r["llm_calls"],
               "steps": len(r["plan"]["steps"])}
        out["ok"] = out["top3"][:1] == ["주문 취소하기"] and (out["llm_errors"] or 0) >= 1 and secs < 10 and out["steps"] == 3
        return out
    finally:
        pr.terminate()
        pr.wait(timeout=10)


def restart_case() -> dict:
    from playwright.sync_api import sync_playwright
    from tests.fixtures import mini_admin
    from tests.test_demo_e2e import W, attr, open_and_ask, phase, wait_highlight
    port = free_port()
    srv, origin = mini_admin.serve(0, f'<script src="http://127.0.0.1:{port}/widget.js" data-site="mini-admin" data-axis-test async></script>')
    pr = start_server(port)
    out: dict = {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 860})
            statuses = []
            page.on("response", lambda r: r.url.startswith(f"http://127.0.0.1:{port}/session") and statuses.append(r.status))
            page.goto(origin + "/")
            open_and_ask(page, "주문 취소하고 싶어")
            page.locator("axis-help .start").click()
            wait_highlight(page)
            out["before"] = {"phase": phase(page), "pos": attr(page, "data-pos")}
            pr.terminate()
            pr.wait(timeout=10)
            pr = start_server(port)                                   # 같은 포트로 다시(세션 키가 바뀜)
            page.reload()
            page.wait_for_function(f"() => {W} && {W}.getAttribute('data-ready') === '1'", timeout=10000)
            time.sleep(1.5)
            out["after_reload"] = {"phase": phase(page), "ring": attr(page, "data-hl"), "session_statuses": statuses[-3:]}
            open_and_ask(page, "주문 취소하고 싶어")
            out["reask_phase"] = phase(page)
            b.close()
        out["ok"] = (out["before"]["phase"] == "guide" and out["after_reload"]["phase"] in (None, "closed")
                     and out["after_reload"]["ring"] is None and 401 in statuses and out["reask_phase"] == "preview")
        return out
    finally:
        pr.terminate()
        pr.wait(timeout=10)
        srv.shutdown()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results" / "demo-hardening" / "fallback.json"))
    a = ap.parse_args()
    fake = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), Bad502)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    res = {}
    try:
        res["vllm_502"] = llm_case(f"http://127.0.0.1:{fake.server_address[1]}/v1")
        res["vllm_502"]["fake_502_hits"] = Bad502.hits
    finally:
        fake.shutdown()
    res["vllm_down"] = llm_case(f"http://127.0.0.1:{free_port()}/v1")
    res["server_restart"] = restart_case()
    shutil.rmtree(TMP, ignore_errors=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for k, v in res.items():
        print(("ok  " if v["ok"] else "FAIL") + f" {k}: {json.dumps(v, ensure_ascii=False)}")
    return 0 if all(v["ok"] for v in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
