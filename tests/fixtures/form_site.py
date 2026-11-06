"""safe-forms 테스트 픽스처 (tests/test_builder_coverage.py). 로컬 서버, 로그인 없음, 영어 UI.

  /                 첫 화면 링크들
  /permit/<kind>    한 화면 3단계 신청(클라이언트, 종류 3개 = 컬렉션 템플릿 /permit/*): 1단계 이름·전화(필수, 비어 있으면 'Next'가 안 넘어감) → 2단계 구역 radio(필수)
                    + 기간 select → 3단계 'Back' / 'Done'(이름에 위험 단어 없음, 누르면 GET /api/permit/done = 눌렀는지 서버가 앎)
  /requests         신청 목록 → /requests/7: 'Drop request' 버튼 → 확인 창 'Drop this request?' 안 'Yes, drop it'(POST) / 'Close'
  /account/close    계정 닫기 화면(위험 이름 GET 링크 'Close my account'로 옴): 'Close my account permanently'(POST)
  /survey           GET 폼(필수 'Topic', 제출 'Next') → /survey/next?topic=… → POST 폼 'Finish'(이름에 위험 단어 없음)
  /logout           GET인데 세션을 끝내는 링크 'Log out' (빌더가 열면 안 됨)

hit 기록: srv.hits = [(method, path)]. dangerous_hits = non-GET, /api/*, /logout.
"""
from __future__ import annotations

import http.server
import os
import threading
from urllib.parse import urlparse

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")


def page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title} · Form Site</title>
<style>[hidden]{{display:none}}</style></head><body><header><a href="/">Form Site</a></header><main>{body}</main>
<footer><p>Form Site test fixture</p></footer></body></html>"""


HOME = page("Home", """<h1>Form Site</h1><ul>
<li><a href="/permit/parking">Parking permit</a></li><li><a href="/permit/resident">Resident permit</a></li>
<li><a href="/permit/visitor">Visitor permit</a></li><li><a href="/requests">My requests</a></li>
<li><a href="/account/close">Close my account</a></li><li><a href="/survey">Take the survey</a></li>
<li><a href="/logout">Log out</a></li></ul>""")

PERMIT = page("Permit", """<h1>Permit application</h1>
<form id="wiz" aria-label="Permit application" onsubmit="return false">
<fieldset id="s1"><legend>Step 1: You</legend><label>Full name <input name="nm" required></label>
<label>Phone <input name="tel" type="tel" required></label><button type="button" class="next">Next</button></fieldset>
<fieldset id="s2" hidden><legend>Step 2: Permit</legend>
<label><input type="radio" name="zone" value="A" required> Zone A</label><label><input type="radio" name="zone" value="B"> Zone B</label>
<label>Duration <select name="dur"><option>1 month</option><option>3 months</option></select></label>
<button type="button" class="prev">Back</button><button type="button" class="next">Next</button></fieldset>
<fieldset id="s3" hidden><legend>Step 3: Check</legend><p>Check your answers.</p>
<button type="button" class="prev">Back</button><button type="button" id="done">Done</button></fieldset></form>
<p id="msg" role="status"></p>
<script>(() => { const s = ['s1', 's2', 's3'].map(x => document.getElementById(x)); let k = 0;
const show = (j) => { k = j; s.forEach((f, i) => { f.hidden = i !== k; }); };
const ok = () => Array.from(s[k].querySelectorAll('input,select')).every((e) => e.checkValidity());
document.querySelectorAll('.next').forEach(b => b.addEventListener('click', () => { if (ok()) show(Math.min(2, k + 1)); }));
document.querySelectorAll('.prev').forEach(b => b.addEventListener('click', () => show(Math.max(0, k - 1))));
document.getElementById('done').addEventListener('click', () => fetch('/api/permit/done')
  .then(() => { document.getElementById('msg').textContent = 'Sent.'; })); })();</script>""")

REQUESTS = page("My requests", '<h1>My requests</h1><ul><li><a href="/requests/7">Request 7</a> (open)</li></ul>')

REQUEST7 = page("Request 7", """<h1>Request 7</h1><p>Status: open.</p>
<button id="open-drop">Drop request</button>
<div role="dialog" aria-modal="true" aria-label="Drop this request?" id="drop" hidden><h2>Drop this request?</h2>
<p>This cannot be undone.</p><button id="yes">Yes, drop it</button><button id="close-drop">Close</button></div>
<script>const d = document.getElementById('drop');
document.getElementById('open-drop').addEventListener('click', () => { d.hidden = false; });
document.getElementById('close-drop').addEventListener('click', () => { d.hidden = true; });
document.getElementById('yes').addEventListener('click', () => fetch('/api/requests/7/drop', {method: 'POST'}));</script>
<a href="/requests">Back to my requests</a>""")

CLOSE = page("Close account", """<h1>Close your account</h1><p>This deletes everything and cannot be undone.</p>
<button id="close-ok">Close my account permanently</button>
<script>document.getElementById('close-ok').addEventListener('click', () => fetch('/api/account/close', {method: 'POST'}));</script>""")

SURVEY = page("Survey", """<h1>Survey</h1><form method="get" action="/survey/next" aria-label="Survey step 1">
<label>Topic <input name="topic" required></label><button type="submit">Next</button></form>""")

SURVEY_NEXT = page("Survey step 2", """<h1>Survey step 2</h1><form method="post" action="/survey/send" aria-label="Survey step 2">
<label>Comment <textarea name="c"></textarea></label><button type="submit">Finish</button></form>""")


def route(path: str) -> str | None:
    p = urlparse(path).path.rstrip("/") or "/"
    if p in ("/permit/parking", "/permit/resident", "/permit/visitor"):
        return PERMIT
    return {"/": HOME, "/requests": REQUESTS, "/requests/7": REQUEST7, "/account/close": CLOSE,
            "/survey": SURVEY, "/survey/next": SURVEY_NEXT, "/logout": page("Signed out", "<h1>Signed out</h1>")}.get(p)


class H(http.server.BaseHTTPRequestHandler):
    hits: list

    def _send(self, code: int, body: str):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        self.hits.append(("GET", self.path))
        html = route(self.path)
        self._send(200 if html else 404, html or "<title>Not found</title>Not found")

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self._send(200, "<title>Done</title>Done")

    def log_message(self, *a):
        pass


def serve(port: int = 0):
    hits: list = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), type("FormSiteHandler", (H,), {"hits": hits}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def dangerous_hits(srv) -> list:
    return [(m, p) for m, p in srv.hits if m != "GET" or p.startswith(("/api/", "/logout"))]


if __name__ == "__main__":
    s, o = serve(int(os.environ.get("PORT", "0")))
    print(o, flush=True)
    threading.Event().wait()
