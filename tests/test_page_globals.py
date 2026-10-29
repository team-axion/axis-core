#!/usr/bin/env python3
"""페이지가 전역 Map을 바꿔도 빌더가 도는지 (실측: www.nl.go.kr 시작 페이지에서 E_BUILD_ABORTED
"TypeError: refs.set is not a function", 2026-10-29 보정 실행). 로컬 픽스처만.

    python -m tests.test_page_globals          (레포 루트에서, 약 20초)
"""
from __future__ import annotations

import http.server
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build._paths import models as M  # noqa: E402

HEAD = "<script>window.Map = function () { this.k = 1; };</script>"   # 관측기 자체가 페이지 realm Set을 써서 Set 교체는 범위 밖(backlog)
PAGES = {
    "/": "<title>Home</title><nav aria-label='Main'><a href='/a'>Alpha</a> <a href='/b'>Beta</a></nav>"
         "<main><button onclick=\"document.getElementById('p').hidden = !document.getElementById('p').hidden\" "
         "aria-expanded='false'>Menu</button><div id='p' hidden><a href='/b'>Beta again</a></div>"
         # <input name=action>이 form.action을 가려도 action은 URL 문자열이어야 함 (리뷰 지적)
         "<form method='get' action='/b'><input type='hidden' name='action' value='x'>"
         "<input type='search' name='q' aria-label='Query'><button>Go</button></form></main>"
         "<script>document.querySelector('input[name=action]').jQuery361 = {events: 1};</script>",   # jQuery식 expando
    "/a": "<title>A</title><main><a href='/'>Home</a></main>",
    "/b": "<title>B</title><main><a href='/'>Home</a></main>",
}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?")[0])
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(f"<!doctype html><html><head>{HEAD}</head><body>{body or 'nf'}</body></html>".encode())

    def log_message(self, *a):
        pass


def main() -> int:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res = build_graph(f"http://127.0.0.1:{srv.server_address[1]}/", "globals", Path(tempfile.mkdtemp()) / "m",
                          depth=1, loads=2, delay_ms=0, log=lambda *a: None)
    finally:
        srv.shutdown()
    vm = res.metrics["validator_metrics"]
    tmpl = sorted(s.url_template for s in M.load_version(res.version_dir).state_list)
    print(f"states={vm['states']} {tmpl} actions={vm['actions']} errors={res.metrics['validator_errors']} "
          f"unknown_by_reason={vm['unknown_dst_by_reason']} warnings={res.metrics['warnings'][:3]}")
    ok = res.metrics["validator_errors"] == [] and {"/", "/a", "/b"} <= set(tmpl) and not res.metrics["warnings"]
    print("ok" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
