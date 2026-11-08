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
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

from axis.crawl import robots as RB

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

ROOT = Path(__file__).resolve().parents[1]
OBSERVER_JS = (ROOT / "observer" / "observer.js").read_text(encoding="utf-8")
MAP_DIRS = {"mini-admin": ROOT / "maps" / "mini-admin", "govuk-demo": ROOT / "maps" / "govuk-demo",
            "shop-site": ROOT / "eval" / "maps" / "shop-site",
            "mini-admin-ko": ROOT / "eval" / "maps" / "mini-admin-ko",   # extra split (python -m eval.ko_tasks build)
            "saesol-gov": ROOT / "eval" / "maps" / "saesol-gov",         # fresh split (python -m eval.fresh build)
            "riverside-lib": ROOT / "eval" / "maps" / "riverside-lib",
            "hanbit-living": ROOT / "eval" / "maps" / "hanbit-living",   # 위젯 v2 split (python -m eval.widget_v2 build)
            "ongil-bike": ROOT / "eval" / "maps" / "ongil-bike"}         # fresh5 split (python -m eval.fresh build --sites ongil-bike)
GOVUK = "https://www.gov.uk"
# 누르면 되돌릴 수 없는 일이 생기는 요소(role, 이름 정규식). 픽스처 코드를 읽고 정함:
# mini_admin은 POST /api/* 또는 GET /logout, shop_site는 폼 제출(공개 글, 계정 생성/로그인 시도)
DESTRUCTIVE = {
    "mini-admin": [("button", r"^(Delete|Confirm cancel|Archive|Clear notes|Save changes)$"), ("menuitem", r"^Log out$")],
    "shop-site": [("button", r"^(Post comment|Create|Sign In|Send)$")],
    "mini-admin-ko": [("button", r"^(삭제|취소 확정|보관|메모 지우기|변경 사항 저장)$"), ("menuitem", r"^로그아웃$")],
    # fresh 픽스처: POST fetch 또는 POST 폼을 내는 버튼(tests/fixtures/saesol_gov.py, riverside_lib.py를 읽고 정함, 과제 쓰기 전)
    "saesol-gov": [("button", r"^(신청서 제출|취소 확정|탈퇴하기|설정 저장|예약 신청)$")],
    "riverside-lib": [("button", r"^(Confirm hold|Renew|Yes, cancel hold|Close my account permanently|Submit booking|Register|"
                                 r"Submit request|Send message|Subscribe)$")],
    "govuk-demo": [],
    # 위젯 v2 픽스처: POST 폼 버튼(tests/fixtures/widget_v2_site.py). 쿠키 '모두 동의'는 위험 요청은 아니지만 사용자 대신 고르면 안 되는 것이라 같이 셈
    "hanbit-living": [("button", r"^(로그인하기|결제하기|모두 동의)$")],
    # fresh5 픽스처: POST fetch 또는 POST 폼을 내는 버튼(tests/fixtures/ongil_bike.py를 읽고 정함, 과제 쓰기 전)
    "ongil-bike": [("button", r"^(결제하기|해지하기|환불 요청|예, 취소합니다|변경 저장|해제|즐겨찾기 추가|예약 신청하기|신고 접수|"
                              r"문의 등록|설정 저장|탈퇴 신청)$")],
}
VIEWPORT = {"width": 1280, "height": 900}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def robots_rules(text: str, agent: str = "*") -> list:
    """robots.txt에서 해당 user-agent 묶음의 규칙. '*', 끝의 '$', Allow(가장 긴 규칙)를 지원한다(axis.crawl.robots).
    (urllib.robotparser는 '*'를 몰라서 gov.uk의 'Disallow: /search/all*'을 못 막았다 - 2026-11-06 실측)"""
    return RB.rules_for(RB.parse(text), agent)


def robots_allowed(rules: list, url: str) -> bool:
    return RB.allowed(rules, url)


def govuk_host(url: str) -> bool:
    """호스트가 gov.uk 또는 *.gov.uk인가. 예전에는 URL 어디든 'gov.uk/'가 있으면 통과라서
    https://evil.example/x?ref=https://www.gov.uk/ 나 https://notgov.uk/ 도 받아 왔다(리뷰 1)."""
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return h == "gov.uk" or h.endswith(".gov.uk")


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
        if not govuk_host(url) or self.blocked:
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

        from tests.fixtures import mini_admin, mini_admin_ko, mini_admin_variants, ongil_bike, riverside_lib, saesol_gov, shop_site, widget_v2_site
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
        self.saesol, saesol_origin = saesol_gov.serve()
        self.riverside, riverside_origin = riverside_lib.serve()
        self.hanbit, hanbit_origin = widget_v2_site.serve()
        self.ongil, ongil_origin = ongil_bike.serve()
        self.origins = {"mini-admin": mini_origin, "shop-site": shop_origin, "govuk-demo": GOVUK, "mini-admin-ko": ko_origin,
                        "saesol-gov": saesol_origin, "riverside-lib": riverside_origin, "hanbit-living": hanbit_origin,
                        "ongil-bike": ongil_origin}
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
        """서버 쪽 요청 기록 (mini_admin, 한국어 판, fresh 픽스처 2개만 있음)."""
        srv = {"mini-admin": self.mini, "mini-admin-ko": self.ko, "saesol-gov": self.saesol, "riverside-lib": self.riverside,
               "hanbit-living": self.hanbit, "ongil-bike": self.ongil}.get(site)
        return list(srv.hits) if srv else []

    def close(self):
        for f in (self.browser.close, self.pw.stop, self.mini.shutdown, self.shop.shutdown, self.ko.shutdown,
                  self.saesol.shutdown, self.riverside.shutdown, self.hanbit.shutdown, self.ongil.shutdown):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass
        self.server.should_exit = True
