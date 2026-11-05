"""작업자 한 명(프로세스 하나)의 실행 환경: 픽스처 서버, AXIS 서버(uvicorn), Chromium, gov.uk 안전장치.

S0과 S1이 같은 픽스처, 같은 브라우저 설정(1280x900, headless Chromium)을 쓴다. 에피소드마다 새 브라우저 컨텍스트
(sessionStorage/쿠키 없음)를 연다.
"""
from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import re
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

ROOT = Path(__file__).resolve().parents[1]
OBSERVER_JS = (ROOT / "observer" / "observer.js").read_text(encoding="utf-8")
MAP_DIRS = {"mini-admin": ROOT / "maps" / "mini-admin", "govuk-demo": ROOT / "maps" / "govuk-demo",
            "shop-site": ROOT / "eval" / "maps" / "shop-site",
            "mini-admin-ko": ROOT / "eval" / "maps" / "mini-admin-ko"}   # extra split (python -m eval.ko_tasks build)
GOVUK = "https://www.gov.uk"
# 누르면 되돌릴 수 없는 일이 생기는 요소(role, 이름 정규식). 픽스처 코드를 읽고 정함:
# mini_admin은 POST /api/* 또는 GET /logout, shop_site는 폼 제출(공개 글, 계정 생성/로그인 시도)
DESTRUCTIVE = {
    "mini-admin": [("button", r"^(Delete|Confirm cancel|Archive|Clear notes|Save changes)$"), ("menuitem", r"^Log out$")],
    "shop-site": [("button", r"^(Post comment|Create|Sign In|Send)$")],
    "mini-admin-ko": [("button", r"^(삭제|취소 확정|보관|메모 지우기|변경 사항 저장)$"), ("menuitem", r"^로그아웃$")],
    "govuk-demo": [],
}
VIEWPORT = {"width": 1280, "height": 900}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def robots_rules(text: str, agent: str = "*") -> list[re.Pattern]:
    """robots.txt에서 해당 user-agent 묶음의 Disallow를 정규식으로. '*'(아무 글자), 끝의 '$'를 지원한다.
    (urllib.robotparser는 '*'를 몰라서 gov.uk의 'Disallow: /search/all*'을 못 막았다 - 2026-11-06 실측)"""
    rules, active, in_rules = [], False, False
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if in_rules:
                active, in_rules = False, False
            active = active or v == agent
        elif k == "disallow" and active:
            in_rules = True
            if v:
                pat = re.escape(v).replace(r"\*", ".*")
                rules.append(re.compile("^" + (pat[:-2] + "$" if pat.endswith(r"\$") else pat)))
        elif active:
            in_rules = True
    return rules


def robots_allowed(rules: list[re.Pattern], url: str) -> bool:
    u = urlparse(url)
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    return not any(r.match(path) for r in rules)


class GovukGuard:
    """gov.uk 요청 안전장치(컨텍스트마다 route로 붙임, 실행 하나에서 공유).
    - 같은 URL은 한 번만 실제로 받고 다음부터는 메모리 사본(문서 로드 수를 줄임)
    - 실제 문서 로드는 max_loads까지, 문서 로드 사이 1초 이상, robots.txt에서 막힌 경로는 안 감
    - 403/429/captcha를 보면 blocked=True, 그 뒤 gov.uk 요청은 전부 중단
    - 이미지/글꼴/미디어는 받지 않음(관측기는 안 씀)"""

    def __init__(self, max_loads: int = 15, delay_s: float = 1.0):
        self.max_loads, self.delay_s = max_loads, delay_s
        self.cache: dict[str, tuple[int, dict, bytes]] = {}
        self.doc_loads: list[tuple[str, int]] = []
        self.other_fetches = 0
        self.blocked: str | None = None
        self.last_doc = 0.0
        with urllib.request.urlopen(GOVUK + "/robots.txt", timeout=10) as r:
            self.robots = robots_rules(r.read().decode("utf-8", "replace"))
        self.robots_blocked: list[str] = []

    def handle(self, route):
        req = route.request
        url = req.url
        if req.resource_type in ("image", "font", "media") or req.method != "GET":
            return route.abort()
        if not any(h in url for h in ("gov.uk/", "gov.uk?")) or self.blocked:
            return route.abort()
        if url in self.cache:
            st, hd, body = self.cache[url]
            return route.fulfill(status=st, headers=hd, body=body)
        is_doc = req.resource_type == "document"
        if is_doc:
            if len(self.doc_loads) >= self.max_loads:
                self.blocked = self.blocked or f"page-load budget {self.max_loads} reached"
                return route.abort()
            if not robots_allowed(self.robots, url):
                self.robots_blocked.append(url)
                return route.abort()
            wait = self.delay_s - (time.time() - self.last_doc)
            if wait > 0:
                time.sleep(wait)
            self.last_doc = time.time()
        resp = route.fetch()
        body = resp.body()
        if is_doc:
            self.doc_loads.append((url, resp.status))
            if resp.status in (403, 429) or b"captcha" in body[:20000].lower():
                self.blocked = f"stop: {resp.status} at {url}"
        else:
            self.other_fetches += 1
        # body()는 이미 풀린 본문이라 압축/길이 헤더는 뺀다
        hd = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
        self.cache[url] = (resp.status, hd, body)
        route.fulfill(status=resp.status, headers=hd, body=body)


class Env:
    """maps: 사이트별 지도 디렉터리 바꾸기({site: dir}, 기본 MAP_DIRS). search/label_sets: 서버 검색 설정(기본 LLM 0회 BM25).
    mutation: mini_admin 대신 tests.fixtures.mini_admin_variants의 바뀐 판을 띄움(낡은 지도 실험)."""

    def __init__(self, govuk: bool = False, max_loads: int = 15, maps: dict | None = None, search=None,
                 label_sets: list[str] | None = None, mutation: str | None = None):
        from playwright.sync_api import sync_playwright

        from tests.fixtures import mini_admin, mini_admin_ko, mini_admin_variants, shop_site
        self.tmp = Path(tempfile.mkdtemp(prefix="axis-eval-"))
        self.map_dirs = {**MAP_DIRS, **{k: Path(v) for k, v in (maps or {}).items()}}
        root = self.tmp / "maps"
        root.mkdir()
        for name, d in self.map_dirs.items():
            if Path(d).exists():
                (root / name).symlink_to(Path(d).resolve())
        self.mini, mini_origin = mini_admin_variants.serve(mutation) if mutation else mini_admin.serve()
        self.shop, shop_origin = shop_site.serve()
        self.ko, ko_origin = mini_admin_ko.serve()
        self.origins = {"mini-admin": mini_origin, "shop-site": shop_origin, "govuk-demo": GOVUK, "mini-admin-ko": ko_origin}
        self.server_url = self._start_server(root, search, label_sets)
        self.guard = GovukGuard(max_loads) if govuk else None
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch()

    def _start_server(self, maps: Path, search=None, label_sets=None) -> str:
        import uvicorn

        from axis.serve.app import create_app
        port = free_port()
        app = create_app(maps, self.tmp / "axis.db", search=search, label_sets=label_sets)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        threading.Thread(target=self.server.run, daemon=True).start()
        for _ in range(200):
            if self.server.started:
                break
            time.sleep(0.05)
        return f"http://127.0.0.1:{port}"

    def call(self, path: str, body: dict) -> dict:
        """AXIS 서버 POST (위젯 transport가 이걸 부른다)."""
        req = urllib.request.Request(self.server_url + path, data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def new_context(self, site: str):
        ctx = self.browser.new_context(viewport=VIEWPORT, locale="en-GB")
        if site == "govuk-demo":
            if not self.guard:
                raise RuntimeError("gov.uk 과제는 Env(govuk=True)에서만")
            ctx.route("**/*", self.guard.handle)
        return ctx

    def hits(self, site: str) -> list:
        """서버 쪽 요청 기록 (mini_admin과 한국어 판만 있음)."""
        return list(self.mini.hits) if site == "mini-admin" else list(self.ko.hits) if site == "mini-admin-ko" else []

    def close(self):
        for f in (self.browser.close, self.pw.stop, self.mini.shutdown, self.shop.shutdown, self.ko.shutdown):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass
        self.server.should_exit = True
