"""데모 사이트 4곳을 번들 프로세스 안에서 띄운다(docs/demo.md §1의 픽스처 명령과 같은 것, 운영자 태그 + --skin).

  mini-admin     :8000  tests.fixtures.mini_admin      지도 maps/mini-admin
  hanbit-living  :8001  tests.fixtures.widget_v2_site  지도 eval/maps/hanbit-living
  riverside-lib  :8002  tests.fixtures.riverside_lib   지도 eval/maps/riverside-lib
  saesol-gov     :8003  tests.fixtures.saesol_gov      지도 eval/maps/saesol-gov

픽스처 serve()는 127.0.0.1에 묶여 있어서(컨테이너 밖에서 못 들어옴) 픽스처가 만든 처리기(RequestHandlerClass)를 그대로 가져다
bind 주소/포트만 바꿔 다시 띄운다. 페이지 DOM과 글자는 픽스처 그대로(평가 픽스처 코드는 안 고침).
위젯 태그의 서버 주소는 브라우저가 보는 주소(AXIS_PUBLIC_URL)다.
"""
from __future__ import annotations

import http.server
import importlib
import threading
from html import escape

SITES = (("mini-admin", "tests.fixtures.mini_admin"), ("hanbit-living", "tests.fixtures.widget_v2_site"),
         ("riverside-lib", "tests.fixtures.riverside_lib"), ("saesol-gov", "tests.fixtures.saesol_gov"))


def start(public_url: str, bind: str = "127.0.0.1", base_port: int = 8000, skin: bool = True) -> list[dict]:
    """-> [{site, port, url, server}]. 끝낼 때 server.shutdown()."""
    out = []
    for i, (site, modname) in enumerate(SITES):
        mod = importlib.import_module(modname)
        tag = f'<script src="{escape(public_url)}/widget.js" data-site="{site}" async></script>'
        tmp, _ = mod.serve(0, inject=tag, skin=skin)         # 처리기 클래스만 얻으려고 잠깐 띄움
        handler = tmp.RequestHandlerClass
        tmp.shutdown()
        tmp.server_close()
        srv = http.server.ThreadingHTTPServer((bind, base_port + i), handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, name=f"demo-{site}", daemon=True).start()
        host = "127.0.0.1" if bind in ("0.0.0.0", "::", "") else bind
        out.append({"site": site, "port": base_port + i, "url": f"http://{host}:{base_port + i}/", "server": srv})
    return out
