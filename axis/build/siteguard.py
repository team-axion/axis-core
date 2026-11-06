"""실사이트 평가용 예의 장치 + 응답 기록/재생. 환경 변수 AXIS_SITE_GUARD(설정 JSON 경로)가 있을 때만 켜진다.

빌더(`python -m axis.build`, 파이프라인 하위 프로세스)와 파이프라인 replay 게이트, 평가(eval/realsite.py)가 같은 장치를 쓴다.
설정이 없으면 아무것도 안 바뀐다(빌더 기본 동작 그대로).

  mode=live     실제 사이트. 같은 사이트 문서 GET을 장부(ledger, jsonl, 프로세스 사이 누적)에 세고 상한(cap)에 닿으면 abort(hard).
                문서 요청 사이 delay_ms 이상. robots.txt 금지 경로 abort. 429 / Retry-After / cf-mitigated / 문서·xhr 403·503 /
                봇 확인 화면이면 장부에 stop을 쓰고 그 뒤 이 사이트 요청은 전부 abort(다시 시도·우회 안 함, 다른 프로세스도 시작 안 함).
                record_har=true면 컨텍스트 HAR(zip)을 har_dir에 남긴다(오프라인 재생용, git 무시 디렉터리).
  mode=offline  네트워크에 안 나감. har_dir의 HAR들에서 같은 GET URL 응답을 돌려주고, 없으면 abort. non-GET은 항상 abort.

설정 JSON: {"site", "host", "mode", "ledger", "cap", "phase", "har_dir", "record_har", "delay_ms", "robots_url", "robots_agents",
           "block_media"}
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from ..crawl import robots as RB

ENV = "AXIS_SITE_GUARD"
BOT_TITLE = re.compile(r"captcha|are you a robot|access denied|attention required|just a moment|"
                       r"잠시만 기다리|보안 문자|자동입력 방지|비정상적인 접근", re.I)
BOT_BODY = (b"/cdn-cgi/challenge-platform/", b"cf-chl-", b"_incapsula_resource", b"perimeterx")
DROP_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}
SKIP_TYPES = {"image", "media", "font"}
BLOCKED_SUBMIT = (b"<!doctype html><html lang=en><head><title>Blocked: form submission (evaluation)</title></head>"
                  b"<body><main><h1>Form submission blocked</h1></main></body></html>")
BLOCKED_NAV = b"<!doctype html><html lang=en><head><title>Blocked navigation (evaluation)</title></head><body><main><h1>Blocked: {why}</h1></main></body></html>"
NOT_RECORDED = b"<!doctype html><html lang=en><head><title>Not recorded (offline replay)</title></head><body><main><h1>Not recorded</h1></main></body></html>"


def same_site(url: str, host: str) -> bool:
    """host = www.gov.uk 면 gov.uk, *.gov.uk 를 같은 사이트로 본다(www. 를 뗀 등록 이름 기준)."""
    h = (urlparse(url).hostname or "").lower()
    base = host.lower().removeprefix("www.")
    return h == base or h.endswith("." + base)


class Ledger:
    """문서 로드 장부. 한 줄 = {"ts", "phase", "kind": doc|redirect|doc_offsite|blocked|robots|stop, "url", "status"?}.
    같은 사이트 doc/redirect 줄 수가 쓴 문서 로드 수다. stop 줄이 하나라도 있으면 그 사이트는 정지."""

    COUNTED = ("doc", "redirect")

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.n, self.stop_reason, self.last_ts = 0, None, 0.0
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._count(json.loads(line))

    def _count(self, row: dict):
        if row.get("kind") in self.COUNTED:
            self.n += 1
            self.last_ts = max(self.last_ts, row.get("ts", 0.0))
        elif row.get("kind") == "stop":
            self.stop_reason = self.stop_reason or row.get("reason")

    def add(self, **row):
        row = {"ts": round(time.time(), 3), **row}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        self._count(row)


SESSION_ID = re.compile(r";jsessionid=[^?#/]*", re.I)


def har_key(url: str) -> str:
    """재생 조회 키: 조각(#) 빼고, URL 안 세션 ID(;jsessionid=, konkuk 실측: 로드마다 다름) 빼기."""
    return SESSION_ID.sub("", url.split("#")[0])


def site_stopped(site_dir: Path) -> str | None:
    """사이트의 어느 단계 장부(ledger-*.jsonl)에든 stop이 있으면 그 이유. 빌드에서 정지된 사이트를 라이브/게이트가 다시 열지 않게(리뷰 지적)."""
    for p in sorted(Path(site_dir).glob("ledger-*.jsonl")):
        r = Ledger(p).stop_reason
        if r:
            return r
    return None


class HarStore:
    """HAR(zip 또는 .har) 여러 개에서 GET URL -> (status, headers, body). 같은 URL이면 처음 기록된 성공 응답(2xx가 3xx보다 우선).
    본문 없이 기록된 응답(HAR가 본문을 못 받은 것, konkuk 문서 10개 실측)은 못 쓴다 -> 재생에서 '크롤에 없음'."""

    def __init__(self, har_dir: str | Path):
        self.entries: dict[str, tuple[int, dict, bytes]] = {}
        # 기록 순서대로(크롤 먼저, replay 게이트 나중): 같은 URL은 먼저 기록된 응답을 쓴다
        self.files = sorted([*Path(har_dir).glob("*.har.zip"), *Path(har_dir).glob("*.har")], key=lambda p: p.stat().st_mtime)
        for p in self.files:
            self._load(p)

    def _load(self, p: Path):
        z = zipfile.ZipFile(p) if p.suffix == ".zip" else None
        har = json.loads(z.read("har.har") if z else p.read_bytes())
        for e in har["log"]["entries"]:
            req, resp = e["request"], e["response"]
            url, st = har_key(req["url"]), resp.get("status", 0)
            if req["method"] != "GET" or st <= 0:
                continue
            if url in self.entries and not (300 <= self.entries[url][0] < 400 and st < 300):
                continue                    # 같은 URL: 처음 것. 단 먼저 기록된 게 리다이렉트(SSO 쿠키 확인 등)고 이번이 성공이면 성공으로
                                            # (konkuk: index.do 302 -> SSO -> index.do 200, 302를 주면 재생에서 같은 고리를 돎)
            c = resp.get("content") or {}
            if c.get("_file") and z:
                body = z.read(c["_file"])
            elif c.get("text") is not None:
                body = __import__("base64").b64decode(c["text"]) if c.get("encoding") == "base64" else c["text"].encode()
            elif 300 <= st < 400:
                body = b""
            else:
                continue                    # 본문 없이 기록된 성공 응답(중간에 끊김 등)은 안 씀
            hd = {h["name"]: h["value"] for h in resp.get("headers", []) if h["name"].lower() not in DROP_HEADERS}
            self.entries[url] = (st, hd, body)

    def get(self, url: str):
        return self.entries.get(har_key(url))


class Guard:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.site, self.host, self.mode = cfg["site"], cfg["host"], cfg.get("mode", "live")
        self.phase, self.cap, self.delay = cfg.get("phase", ""), int(cfg.get("cap", 0)), cfg.get("delay_ms", 1000) / 1000
        self.ledger = Ledger(cfg["ledger"]) if cfg.get("ledger") else None
        self.har = HarStore(cfg["har_dir"]) if self.mode == "offline" else None
        self.robots = None
        self.missing: list[str] = []          # offline: HAR에 없어서 abort한 URL(같은 사이트 문서/xhr만 셈)
        self.served = 0
        self.blocked_submits: list[str] = []  # 평가: 사용자가 폼을 제출하려 해서 로컬로 막은 이동
        self.xorigin_frames: list[str] = []   # offline: 다른 출처 iframe 이동(HAR로 답하거나 abort, 네트워크로 안 넘김)
        if self.mode == "live":
            other = site_stopped(Path(cfg["ledger"]).parent)
            if other:
                raise PermissionError(f"{self.site}: 이미 정지된 사이트 ({other}) - 다시 시도하지 않음")
            self.robots = self._robots(cfg.get("robots_url") or f"https://{self.host}/robots.txt", cfg.get("robots_agents") or [])

    @classmethod
    def from_env(cls) -> "Guard | None":
        p = os.environ.get(ENV)
        return cls(json.loads(Path(p).read_text(encoding="utf-8"))) if p else None

    @staticmethod
    def _robots(url: str, extra_agents: list[str]):
        """AXIS-builder 묶음(없으면 '*'), '*' 묶음, 그리고 설정의 추가 묶음(예: '*' 없이 Googlebot만 있는 사이트)을 모두 지킨다."""
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "AXIS-builder"}), timeout=10) as r:
                g = RB.parse(r.read().decode("utf-8", "replace"))
            return [RB.rules_for(g, ag) for ag in ("AXIS-builder", "*", *extra_agents)]
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):        # 빌더 Robots와 같은 해석: 접근 거부면 전부 금지
                return [[(False, 1, RB._compile("/"))]]
            return None
        except Exception:  # noqa: BLE001 - 빌더 Robots와 같은 해석(못 읽으면 허용)
            return None

    @property
    def stopped(self) -> str | None:
        return self.ledger.stop_reason if self.ledger else None

    def har_kwargs(self) -> dict:
        """새 컨텍스트에 줄 HAR 기록 인자(live + record_har일 때만)."""
        if self.mode != "live" or not self.cfg.get("record_har"):
            return {}
        d = Path(self.cfg["har_dir"])
        d.mkdir(parents=True, exist_ok=True)
        return {"record_har_path": str(d / f"{self.phase}-{os.getpid()}-{int(time.time())}.har.zip")}

    # ── 판단(동기/비동기 공용) ──
    def decide(self, req, standalone: bool) -> tuple[str, object]:
        """-> ("abort", why) | ("fulfill", (status, headers, body)) | ("pass", wait_s).
        standalone=True: 뒤에 다른 route가 없음(평가). non-GET과 미디어를 여기서 막는다. False: 빌더 route가 뒤에서 막음."""
        url, method, rtype = req.url, req.method, req.resource_type
        if standalone and method != "GET" and rtype == "document" and _top(req):
            # 폼 제출(POST 이동)은 사이트에 안 보내고 로컬 빈 페이지로 답한다(abort하면 chrome-error에서 탭이 죽음, 실측).
            # 200으로 주는 이유: 라이브 정지 검사(403)에 안 걸리게. 평가에서는 blocked_submits로 센다
            self.blocked_submits.append(url[:200])
            return ("fulfill", (200, {"content-type": "text/html; charset=utf-8"}, BLOCKED_SUBMIT))
        if self.mode == "offline":
            if method != "GET":
                return ("abort", "non-GET")      # HEAD/OPTIONS 포함: 오프라인은 네트워크 0
            hit = self.har.get(url)
            if hit:
                self.served += 1
                return ("fulfill", hit)
            if rtype in ("document", "xhr", "fetch") and same_site(url, self.host):
                self.missing.append(url[:200])
            if rtype == "document" and standalone and _top(req):
                # 크롤에 없던 페이지로 이동: abort하면 chrome-error 페이지에서 위젯/관측기가 페이지를 죽이는 일이 있어서(실측)
                # 빈 404 페이지를 준다. 평가에서는 '크롤 밖으로 나감'으로 센다(har_missing)
                return ("fulfill", (404, {"content-type": "text/html; charset=utf-8"}, NOT_RECORDED))
            return ("abort", "not in HAR")
        mine = same_site(url, self.host)
        if self.stopped and mine:
            return ("abort", "site stopped")
        if standalone and method != "GET":
            return ("abort", "non-GET")
        if rtype in SKIP_TYPES and (standalone or self.cfg.get("block_media")):
            return ("abort", "media")        # 이미지/글꼴/미디어는 관측기가 안 씀(빌더 --block-media와 같게, replay 게이트에도)
        if rtype != "document" or method != "GET":
            return ("pass", 0.0)
        if not mine:
            if standalone and _top(req):
                return ("abort", "off-site navigation")
            self.ledger.add(phase=self.phase, kind="doc_offsite", url=url[:200])
            return ("pass", 0.0)
        if self.robots and not all(RB.allowed(r, url) for r in self.robots):
            self.ledger.add(phase=self.phase, kind="robots", url=url[:200])
            return ("abort", "robots.txt")
        if self.ledger.n >= self.cap:
            self.ledger.add(phase=self.phase, kind="blocked", url=url[:200])
            return ("abort", f"page-load cap {self.cap}")
        wait = max(0.0, self.delay - (time.time() - self.ledger.last_ts))
        self.ledger.add(phase=self.phase, kind="doc", url=url[:200], ts=round(time.time() + wait, 3))
        return ("pass", wait)

    def on_redirect(self, req):
        """리다이렉트 hop은 route를 안 거친다(빌더 실측) -> request 이벤트에서 센다(막을 수는 없음)."""
        if self.mode == "live" and req.redirected_from is not None and req.resource_type == "document" \
                and same_site(req.url, self.host):
            self.ledger.add(phase=self.phase, kind="redirect", url=req.url[:200])

    def check_response(self, status: int, headers: dict, rtype: str, url: str, body: bytes | None = None) -> str | None:
        """정지 조건이면 장부에 stop을 쓰고 이유를 돌려준다."""
        if self.mode != "live" or not same_site(url, self.host) or self.stopped:
            return None
        h = {k.lower(): v for k, v in headers.items()}
        why = None
        if status == 429 or "cf-mitigated" in h or ("retry-after" in h and status >= 400):
            why = f"HTTP {status} {url[:100]}"
        elif status in (403, 503) and rtype in ("document", "xhr", "fetch"):
            why = f"HTTP {status} {url[:100]}"
        elif body is not None and rtype == "document":
            head = body[:60000]
            m = re.search(rb"<title[^>]*>(.*?)</title>", head, re.S | re.I)
            title = m.group(1).decode("utf-8", "replace") if m else ""
            if BOT_TITLE.search(title) or any(b in head for b in BOT_BODY):
                why = f"bot challenge {title.strip()[:60]!r} at {url[:100]}"
        if why:
            self.ledger.add(phase=self.phase, kind="stop", reason=why)
            print(f"  !!! SITE STOP {self.site}: {why}", flush=True)
        return why

    def summary(self) -> dict:
        return {"site": self.site, "mode": self.mode, "phase": self.phase, "cap": self.cap,
                "doc_loads": self.ledger.n if self.ledger else 0, "stopped": self.stopped,
                "served_from_har": self.served, "missing_in_har": len(self.missing)}


def _top(req) -> bool:
    try:
        return req.frame.parent_frame is None
    except Exception:  # noqa: BLE001
        return True


# ── 비동기 붙이기 (빌더 Browser, 파이프라인 replay 게이트) ──
async def attach_async(br) -> "Guard | None":
    """Browser.start() 끝에서 부른다. 빌더 route보다 나중에 등록 → 먼저 실행되고, 통과면 fallback으로 빌더 route에 넘김."""
    g = br.guard
    if g is None:
        return None

    from . import prefetch as PF
    from .templates import origin_of

    async def route(r):
        req = r.request
        # offline: 빌더 route가 막고 기록하는 요청(non-GET = 위험 근거, prefetch, 다른 출처 '최상위' 이동)만 빌더에 넘긴다(빌더는 전부 abort).
        # 다른 출처 iframe 이동은 넘기면 빌더가 continue_()로 네트워크에 보낸다(리뷰 지적, konkuk 망 안내 iframe) -> 여기서 HAR/abort
        xorigin = bool(br.origin and req.is_navigation_request() and origin_of(req.url) != br.origin)
        if g.mode == "offline" and (req.method not in ("GET", "HEAD", "OPTIONS") or PF.is_prefetch(req.headers)
                                    or (xorigin and _top(req))):
            return await r.fallback()
        if g.mode == "offline" and xorigin:
            g.xorigin_frames.append(req.url[:200])
        act, arg = g.decide(req, standalone=False)
        if act == "abort":
            return await r.abort()
        if act == "fulfill":
            st, hd, body = arg
            if req.resource_type == "document":
                br.doc_requests += 1       # 빌더 route를 안 거치므로 여기서 센다(--max-page-loads가 라이브와 같게 걸리게)
            return await r.fulfill(status=st, headers=hd, body=body)
        if arg:
            await asyncio.sleep(arg)
        return await r.fallback()

    async def on_resp(resp):
        req = resp.request
        body = None
        if req.resource_type == "document" and resp.status < 300 and same_site(resp.url, g.host):
            try:
                body = await resp.body()
            except Exception:  # noqa: BLE001
                body = None
        g.check_response(resp.status, resp.headers, req.resource_type, resp.url, body)

    await br.ctx.route("**/*", route)
    br.ctx.on("request", g.on_redirect)
    if g.mode == "live":
        br.ctx.on("response", on_resp)
    return g


# ── 동기 붙이기 (평가 컨텍스트) ──
def attach_sync(ctx, g: Guard):
    def route(r):
        act, arg = g.decide(r.request, standalone=True)
        if act == "abort":
            if r.request.resource_type == "document" and _top(r.request):
                # 막은 최상위 이동(다른 사이트 링크, robots, 상한, 정지)은 로컬 빈 페이지로(사이트에 안 보냄, chrome-error에서 탭이 죽는 것 방지)
                body = BLOCKED_NAV.replace(b"{why}", str(arg).encode()[:60])
                return r.fulfill(status=200, headers={"content-type": "text/html; charset=utf-8"}, body=body)
            return r.abort()
        if act == "fulfill":
            st, hd, body = arg
            return r.fulfill(status=st, headers=hd, body=body)
        if arg:
            time.sleep(arg)
        return r.continue_()

    def on_resp(resp):
        req = resp.request
        body = None
        if req.resource_type == "document" and resp.status < 300 and same_site(resp.url, g.host):
            try:
                body = resp.body()
            except Exception:  # noqa: BLE001
                body = None
        g.check_response(resp.status, resp.headers, req.resource_type, resp.url, body)

    ctx.route("**/*", route)
    ctx.route_web_socket("**", lambda ws: None)     # 웹소켓은 사이트에 연결 안 함(route는 웹소켓을 못 잡음, 빌더와 같게)
    ctx.on("request", g.on_redirect)
    if g.mode == "live":
        ctx.on("response", on_resp)
