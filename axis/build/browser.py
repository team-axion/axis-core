"""브라우저 쪽: 컨텍스트, 요청/팝업/다이얼로그 기록, wait-for-stability, 관측기 실행, locator 해석과 클릭.

관측은 observer.js(page.evaluate) 하나만 쓴다. CDP, page.accessibility, get_by_role는 쓰지 않는다.
안전망: non-GET 요청은 라우트에서 전부 abort하고 기록한다(빌더가 서버 상태를 바꾸지 않게).
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ._paths import OBSERVER_JS, obs_stability
from .templates import origin_of

VIEWPORT = {"width": 1280, "height": 900}   # axis.crawl.capture.new_context와 같음
LOCALE = "ko-KR"
MEDIA = {"image", "media", "font"}

# 페이지가 전역 Map을 바꾸면(실측: www.nl.go.kr) Playwright 메인 월드 스크립트가 객체/배열 인자를 못 풀고
# ("TypeError: refs.set is not a function" at parseEvaluationResultValue), 객체 반환값은 에러 없이 None이 된다
# (Playwright 1.64.1, 로컬 재현). 그때만 인자/반환을 JSON 문자열(스칼라)로 주고받는 경로로 바꾼다.
# 기본 경로로 쓰지 않는 이유: 페이지의 JSON/toJSON(Prototype.js 등)을 타게 되고, 관측기 integrity 결과도 그 함수를 거친다.
_SERIALIZER_BROKEN = ("parseEvaluationResultValue", "serializeAsCallArgument")
_JSON_CALLS: dict[str, str] = {}


def _json_call(js: str) -> str:
    w = _JSON_CALLS.get(js)
    if w is None:
        w = _JSON_CALLS[js] = ("async (s) => JSON.stringify(await (" + js + ")(JSON.parse(s)), "
                               "(k, v) => v === undefined ? null : v)")
    return w


# 관측 직후 각 요소의 폼/target 정보 (관측기가 안 내는 DOM 사실. 요소 순서 = __axisObsNodes = element.i)
EXTRAS_JS = """() => {
  const nodes = globalThis.__axisObsNodes || [];
  const forms = Array.from(document.forms);
  const info = nodes.map((el) => {
    const f = el.form || (el.closest ? el.closest('form') : null);
    const t = el.localName || '', ty = ((el.getAttribute && el.getAttribute('type')) || '').toLowerCase();
    const submit = !!f && ((t === 'button' && (ty === '' || ty === 'submit')) || (t === 'input' && (ty === 'submit' || ty === 'image')));
    return { form: f ? forms.indexOf(f) : -1, submit };
  });
  const fs = forms.map((f) => ({ method: (f.getAttribute('method') || 'get').toLowerCase(), action: Object.getOwnPropertyDescriptor(HTMLFormElement.prototype, 'action').get.call(f),
                                 search: f.getAttribute('role') === 'search' || !!f.querySelector('input[type=search]') }));
  return { info, forms: fs };
}"""
# 해석 결과에 실제로 고른 요소의 role/name/href를 붙인다 → 누르기 직전에 위험/출처/robots를 다시 검사
PICKED = "r.el = r.index == null ? null : (({role, name, href}) => ({role, name, href: href || null}))(o.elements[r.index]); return r;"
RESOLVE_JS = "(loc) => { const f = (" + OBSERVER_JS + "); const o = f({debug: true}); const r = f.resolve(loc, o); " + PICKED + " }"
NODE_JS = "(i) => (globalThis.__axisObsNodes || [])[i] || null"
# 슬롯 locator(name_match=slot): 관측기 resolve와 같은 후보(role + within + frame) 중 css(슬롯 묶음 css)에 맞는 것의 k번째.
# = 스키마 §2.3 ③ "slot이면 within 안 같은 role 후보 중 param_slot 바인딩으로 고름". 빌더/replay는 k번째로 바인딩한다.
SLOT_JS = """([loc, k]) => { const f = (""" + OBSERVER_JS + """); const o = f({debug: true});
  const m = f.mask, nodes = globalThis.__axisObsNodes;
  const same = (a, b) => a.length === b.length && a.every((w, i) => w.role === b[i].role && m(w.name || '') === m(b[i].name || ''));
  const c = o.elements.filter((e) => e.vis.ax_included && (e.role || null) === (loc.role || null)
    && (loc.frame_path || []).join('>') === e.frame_path.join('>') && same(e.within, loc.within || []));
  let pick = c;
  if (loc.css) { try { pick = c.filter((e) => nodes[e.i].matches(loc.css)); } catch (e) { pick = []; } }
  const r = { index: k < pick.length ? pick[k].i : null, candidates: pick.length, via: 'slot' }; """ + PICKED + " }"


@dataclass
class Tracker:
    """요청/팝업/다이얼로그/응답 기록. 클릭 하나마다 reset()."""
    inflight: set = field(default_factory=set)
    last_net: float = field(default_factory=time.monotonic)
    nonget: list = field(default_factory=list)      # (method, url) - 전부 abort, 클릭 탓으로 볼 것만(같은 출처, beacon 아님)
    nonget_other: list = field(default_factory=list)  # abort했지만 클릭 탓으로 안 봄 (분석 beacon, 다른 출처)
    offsite_nav: list = field(default_factory=list)  # 다른 출처로 가는 문서 이동 - abort
    websockets: list = field(default_factory=list)  # 웹소켓 - 서버에 연결 안 함
    popups: list = field(default_factory=list)      # 열렸다 닫힌 새 탭 URL
    dialogs: list = field(default_factory=list)     # (type, message) - 전부 dismiss
    main_status: int | None = None

    def reset(self):
        self.nonget, self.nonget_other, self.offsite_nav, self.websockets = [], [], [], []
        self.popups, self.dialogs, self.main_status = [], [], None


class Browser:
    def __init__(self, pw, headless: bool = True, block_media: bool = False):
        self.pw, self.headless, self.block_media = pw, headless, block_media
        self.t = Tracker()
        self.page_loads = 0
        self.origin: str | None = None     # 정하면 다른 출처 문서 이동을 막고, non-GET을 이 출처 기준으로 클릭 탓으로 봄
        self.background: set = set()       # 페이지를 열기만 해도 나가는 non-GET (method, path) - 분석 beacon 등
        self.json_mode = False             # Playwright 직렬화가 깨진 페이지를 만나면 True (call 참고)

    async def start(self):
        self.browser = await self.pw.chromium.launch(headless=self.headless)
        # service worker를 막아야 페이지 요청이 전부 route를 거친다 (SW가 처리한 요청은 route에 안 걸림)
        self.ctx = await self.browser.new_context(viewport=VIEWPORT, locale=LOCALE, accept_downloads=False,
                                                  service_workers="block")
        await self.ctx.route("**/*", self._route)
        await self.ctx.route_web_socket("**", self._ws)    # 서버에 연결 안 함 (웹소켓으로 상태를 바꾸는 앱 대비)
        self.ctx.on("page", self._on_page)
        self.page = await self.ctx.new_page()
        self._wire(self.page)
        ua = await self.page.evaluate("() => navigator.userAgent")
        self.fingerprint = {"browser": f"chromium/{self.browser.version}", "user_agent": ua,
                            "viewport": f"{VIEWPORT['width']}x{VIEWPORT['height']}", "locale": LOCALE}
        return self

    async def close(self):
        await self.browser.close()

    async def close_strays(self) -> int:
        """이벤트를 놓친 새 탭이 남아 있으면 닫는다."""
        n = 0
        for p in list(self.ctx.pages):
            if p is not self.page:
                self.t.popups.append(p.url)
                await p.close()
                n += 1
        return n

    def _wire(self, page):
        page.on("request", self._start)
        page.on("requestfinished", self._done)
        page.on("requestfailed", self._done)
        page.on("response", self._on_response)
        page.on("dialog", self._on_dialog)

    def _ws(self, ws):
        self.t.websockets.append(ws.url)

    def _start(self, r):
        if r.resource_type in ("eventsource", "websocket"):   # 오래 열려 있는 연결은 대기 계산에서 뺌
            return
        self.t.inflight.add(id(r))
        self.t.last_net = time.monotonic()

    def _done(self, r):
        self.t.inflight.discard(id(r))
        self.t.last_net = time.monotonic()

    def _on_response(self, resp):
        if resp.request.is_navigation_request() and resp.frame == self.page.main_frame:
            self.t.main_status = resp.status

    async def _on_dialog(self, d):
        self.t.dialogs.append((d.type, d.message[:200]))
        try:
            await d.dismiss()
        except Exception:  # noqa: BLE001
            pass

    async def _on_page(self, p):
        if p is getattr(self, "page", None) or not hasattr(self, "page"):
            return
        try:
            await p.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:  # noqa: BLE001
            pass
        self.t.popups.append(p.url)
        await p.close()

    @staticmethod
    def _top(req) -> bool:
        """최상위 프레임 이동인가. 새 탭의 첫 이동은 프레임이 아직 없어서 예외 → 최상위로 본다."""
        try:
            return req.frame.parent_frame is None
        except Exception:  # noqa: BLE001
            return True

    async def _route(self, route):
        req = route.request
        if req.method not in ("GET", "HEAD", "OPTIONS"):
            mine = self.origin is None or (origin_of(req.url) == self.origin and req.resource_type != "ping"
                                           and (req.method, urlparse(req.url).path) not in self.background)
            (self.t.nonget if mine else self.t.nonget_other).append((req.method, req.url))
            await route.abort()
        elif self.origin and req.is_navigation_request() and self._top(req) and origin_of(req.url) != self.origin:
            self.t.offsite_nav.append(req.url)
            await route.abort()
        elif self.block_media and req.resource_type in MEDIA:
            await route.abort()
        else:
            await route.continue_()

    async def call(self, js: str, arg=None):
        """page.evaluate(js, arg). 우리 스크립트는 전부 객체를 돌려주므로, Playwright 직렬화가 깨진 게 보이면
        (UtilityScript 예외 또는 객체 대신 None) 이 브라우저는 그 뒤로 JSON 문자열 경로를 쓴다."""
        if not self.json_mode:
            try:
                out = await self.page.evaluate(js, arg)
            except Exception as e:  # noqa: BLE001
                if not any(k in str(e) for k in _SERIALIZER_BROKEN):
                    raise
                out = None
            if out is not None:
                return out
            self.json_mode = True
        out = await self.page.evaluate(_json_call(js), json.dumps(arg))
        return None if out is None else json.loads(out)

    # ── 대기 / 이동 ──
    async def settle(self, quiet_ms: int = 500, max_ms: int = 8000) -> dict:
        """wait-for-stability: 요청이 quiet_ms 동안 없고 DOM 변이가 quiet_ms 동안 없을 때까지, 최대 max_ms.
        DOM 쪽(MutationObserver, observer/stability.py QUIET_JS)과 네트워크 쪽(진행 중 요청 수)을 동시에 기다린다."""
        t0 = time.monotonic()
        left = lambda: max(0.0, max_ms / 1000 - (time.monotonic() - t0))  # noqa: E731
        net_quiet = lambda: not self.t.inflight and time.monotonic() - self.t.last_net >= quiet_ms / 1000  # noqa: E731
        while left() > 0:
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=max(1, left() * 1000))
                js = asyncio.ensure_future(self.call(obs_stability.QUIET_JS, [quiet_ms, max(quiet_ms, int(left() * 1000))]))
                while left() > 0 and not net_quiet():
                    await asyncio.sleep(0.05)
                r = await js
                if not net_quiet() and left() > 0:
                    continue
                r["waited_ms"] = int((time.monotonic() - t0) * 1000)
                r["timed_out"] = r["timed_out"] or left() <= 0
                return r
            except Exception:  # noqa: BLE001 - 대기 중 페이지 이동(컨텍스트 파괴) → 다시 기다림
                await asyncio.sleep(0.05)
        return {"waited_ms": max_ms, "mutations": None, "timed_out": True}

    async def goto(self, url: str, quiet_ms: int, max_ms: int) -> int | None:
        self.t.main_status = None
        self.t.inflight.clear()
        self.page_loads += 1
        before = len(self.t.nonget)
        resp = await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await self.settle(quiet_ms, max_ms)
        # 클릭 없이 로드만으로 나간 non-GET = 배경 요청. 이후 클릭 때 같은 (method, path)는 클릭 탓으로 안 봄 (차단은 그대로)
        for m, u in self.t.nonget[before:]:
            self.background.add((m, urlparse(u).path))
        self.t.nonget_other += self.t.nonget[before:]
        del self.t.nonget[before:]
        return resp.status if resp else self.t.main_status

    # ── 관측 ──
    async def observe(self) -> tuple[dict, dict]:
        obs = await self.call(OBSERVER_JS, {"debug": True})
        extras = await self.call(EXTRAS_JS)
        return obs, extras

    async def handle(self, loc: dict, pick: int = 0):
        """locator → 관측기 resolve(위젯과 같은 코드) → 그 요소의 핸들. 못 찾으면 (None, resolve 결과).
        슬롯 locator면 pick번째 후보."""
        if loc.get("name_match") == "slot":
            r = await self.call(SLOT_JS, [loc, pick])
        else:
            r = await self.call(RESOLVE_JS, loc)
        if r.get("index") is None:
            return None, r
        h = await self.page.evaluate_handle(NODE_JS, r["index"])
        return h.as_element(), r
