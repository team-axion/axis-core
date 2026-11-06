"""브라우저 쪽: 컨텍스트, 요청/팝업/다이얼로그 기록, wait-for-stability, 관측기 실행, locator 해석과 클릭.

관측은 observer.js(page.evaluate) 하나만 쓴다. CDP, page.accessibility, get_by_role는 쓰지 않는다.
안전망: non-GET 요청은 라우트에서 전부 abort하고 기록한다(빌더가 서버 상태를 바꾸지 않게).
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlparse

from . import prefetch as PF
from . import settle as ST
from . import siteguard as SG
from ._paths import OBSERVER_JS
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
  // 호버로만 열리는 메뉴 후보: nav/header 안 링크·버튼인데 aria-expanded가 없고, aria-haspopup이 있거나
  // 자기를 품은 li 안에 숨은(display none/visibility hidden/hidden) 링크 묶음이 있음 (CSS :hover, mouseenter 메뉴)
  const hoverHint = (el) => {
    if (!el.matches || !el.matches('a,button,[role=menuitem],[role=link],[role=button]') || el.hasAttribute('aria-expanded')) return false;
    if (!el.closest('nav,header,[role=navigation],[role=menubar],[role=banner]')) return false;
    const hp = el.getAttribute('aria-haspopup');
    if (hp && hp !== 'false') return true;
    const box = el.closest('li');      // 메뉴 항목 칸. li가 없으면 aria-haspopup만 믿음 (header 전체를 칸으로 보면 오탐)
    if (!box) return false;
    for (const s of box.querySelectorAll('ul,ol,div,section,nav')) {
      if (s.contains(el) || !s.querySelector('a[href],button')) continue;
      const cs = getComputedStyle(s);
      if (s.hidden || cs.display === 'none' || cs.visibility === 'hidden') return true;
    }
    return false;
  };
  const info = nodes.map((el) => {
    const f = el.form || (el.closest ? el.closest('form') : null);
    const t = el.localName || '', ty = ((el.getAttribute && el.getAttribute('type')) || '').toLowerCase();
    const submit = !!f && ((t === 'button' && (ty === '' || ty === 'submit')) || (t === 'input' && (ty === 'submit' || ty === 'image')));
    // rev3: radio 묶음 키 (input name 속성 / radiogroup 이름. DOM 식별자, 사용자 값 아님)
    let group = null;
    if (ty === 'radio' && t === 'input') group = el.getAttribute('name') || null;
    else if (el.getAttribute && el.getAttribute('role') === 'radio') {
      const g = el.closest('[role=radiogroup]'); group = g ? (g.getAttribute('aria-label') || g.id || 'radiogroup') : null; }
    // v0.2: js = 링크인데 동작이 JS에 달린 표시(onclick 속성, target이 새 창/다른 프레임) → href 먼저(주소로 열기) 대상에서 뺌.
    // consent = 쿠키/동의 배너 안(BANNER_JS가 표시) → 절대 안 누름
    const tg = (el.getAttribute && (el.getAttribute('target') || '').toLowerCase()) || '';
    const js = !!(el.hasAttribute && (el.hasAttribute('onclick') || (tg && tg !== '_self' && tg !== '_top')));
    const consent = !!(el.closest && el.closest('[data-axis-consent]'));
    return { form: f ? forms.indexOf(f) : -1, submit, group, hover: hoverHint(el), js, consent };
  });
  const fs = forms.map((f) => ({ method: (f.getAttribute('method') || 'get').toLowerCase(), action: Object.getOwnPropertyDescriptor(HTMLFormElement.prototype, 'action').get.call(f),
                                 search: f.getAttribute('role') === 'search' || !!f.querySelector('input[type=search]') }));
  // v0.2 관문(gate) 근거: 화면 DOM 사실만(값은 안 읽음). 보이는 비밀번호 칸(머리글/메뉴/바닥글/옆 칸 밖), 카드 autocomplete,
  // 폼 action·iframe 주소(PG/SSO 호스트 판정용), 폼마다 보이는 칸 수/필수 칸 수/제출 버튼 이름
  const vis = (e) => { if (!e.getClientRects().length) return false; const c = getComputedStyle(e); return c.visibility !== 'hidden' && c.display !== 'none'; };
  const chrome = 'header,nav,footer,aside,[role=banner],[role=navigation],[role=contentinfo],[role=complementary]';
  const fieldSel = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]):not([type=reset]),select,textarea';
  const page = {
    password: Array.from(document.querySelectorAll('input[type=password]')).filter((e) => vis(e) && !e.closest(chrome)).length,
    cc: Array.from(document.querySelectorAll('input[autocomplete*="cc-"]')).filter(vis).map((e) => e.getAttribute('autocomplete')).slice(0, 3),
    targets: [...fs.map((f) => f.action), ...Array.from(document.querySelectorAll('iframe[src]')).map((e) => e.src)].filter((u) => /^https?:/.test(u || '')).slice(0, 20),
    forms: forms.map((f, k) => { const fl = Array.from(f.querySelectorAll(fieldSel)).filter(vis);
      const b = f.querySelector('button:not([type=button]):not([type=reset]),input[type=submit],input[type=image]');
      return { method: fs[k].method, search: fs[k].search, fields: fl.length, required: fl.filter((e) => e.required || e.getAttribute('aria-required') === 'true').length,
               submit: b ? ((b.innerText || b.value || b.getAttribute('aria-label') || '') + '').trim().slice(0, 40) : '' }; }).slice(0, 10),
  };
  return { info, forms: fs, page };
}"""
# v0.2 쿠키/동의 배너 (BannerClick 식 결정 규칙, 클릭 0): 동의 단어가 있는 글자 → 위로 올라가며 position fixed/sticky 조상
# 또는 id/class/aria-label이 cookie|consent류인 조상을 찾는다(글자 1,500자 이하, main을 품지 않음). 찾은 배너는 data-axis-consent로
# 표시(빌더가 그 안 버튼을 안 누름). fixed/sticky면 화면을 가리는 배너라 CSS로 숨긴다(display:none, 요청/서버 상태 0).
# 페이지 흐름 안의 배너(gov.uk 머리 배너)는 아무것도 안 가리니 숨기지 않고 표시만 한다.
BANNER_JS = """(hide) => {
  const WORDS = /cookie|쿠키|consent|gdpr|개인정보\\s*(?:수집|처리)[^.]{0,30}동의|이용\\s*동의/i;
  const NAMEY = /cookie|consent|cmp|gdpr|onetrust|cookiebot|didomi|usercentrics|qc-cmp|cc-window|cc-banner/i;
  const out = { detected: 0, fixed: 0, hidden: 0, texts: [] };
  if (!document.body) return out;
  const seen = new Set();
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n = 0;
  for (let t = tw.nextNode(); t && n < 400; t = tw.nextNode()) {
    if (!WORDS.test(t.nodeValue || '')) continue;
    n++;
    let best = null, fixed = false;
    for (let e = t.parentElement, d = 0; e && e !== document.body && d < 12; e = e.parentElement, d++) {
      const cs = getComputedStyle(e), txt = (e.innerText || '').length;
      // 배너가 아님: 너무 김, 본문/메뉴를 품음, 링크가 많음(sticky 머리글 안 'Cookies' 링크로 메뉴 전체를 숨기지 않게)
      if (txt > 1500 || e.matches('header,nav,[role=banner],[role=navigation]') || e.querySelector('main,[role=main],nav,[role=navigation]')
          || e.querySelectorAll('a[href]').length > 10) break;
      const named = NAMEY.test((e.id || '') + ' ' + (typeof e.className === 'string' ? e.className : '') + ' ' + (e.getAttribute('aria-label') || ''));
      if (cs.position === 'fixed' || cs.position === 'sticky') { best = e; fixed = true; }
      else if (named && !fixed) best = e;
    }
    if (!best || seen.has(best)) continue;
    seen.add(best);
    if (best.hasAttribute('data-axis-consent')) continue;
    best.setAttribute('data-axis-consent', fixed ? 'fixed' : 'inflow');
    out.detected++;
    out.texts.push(((best.innerText || '').replace(/\\s+/g, ' ').trim()).slice(0, 60));
    if (fixed) out.fixed++;
  }
  if (hide && !document.getElementById('axis-consent-hide')) {
    out.hidden = document.querySelectorAll('[data-axis-consent=fixed]').length;
    if (out.hidden) {
      const st = document.createElement('style'); st.id = 'axis-consent-hide';
      st.textContent = '[data-axis-consent=fixed]{display:none !important}';
      (document.head || document.documentElement).appendChild(st);
    }
  }
  return out;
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
    inflight: dict = field(default_factory=dict)    # id(request) -> (시작 시각, path, xhr/fetch인가)
    last_net: float = field(default_factory=time.monotonic)
    long_paths: set = field(default_factory=set)    # 롱폴링/폴링으로 본 path - 대기 계산에서 뺌 (settle.py)
    starts: Counter = field(default_factory=Counter)  # 이번 대기 안에서 path별 요청 시작 수 (폴링 판정)
    nonget: list = field(default_factory=list)      # (method, url) - 전부 abort, 클릭 탓으로 볼 것만(같은 출처, beacon 아님)
    nonget_nav: list = field(default_factory=list)  # 그중 최상위 문서 이동(POST 폼 제출 등) - post_navigation 판정
    nonget_other: list = field(default_factory=list)  # abort했지만 클릭 탓으로 안 봄 (분석 beacon, 다른 출처)
    offsite_nav: list = field(default_factory=list)  # 다른 출처로 가는 문서 이동 - abort
    websockets: list = field(default_factory=list)  # 웹소켓 - 서버에 연결 안 함
    popups: list = field(default_factory=list)      # 열렸다 닫힌 새 탭 URL
    dialogs: list = field(default_factory=list)     # (type, message) - 전부 dismiss
    main_status: int | None = None
    main_retry_after: str | None = None             # v0.2: 최상위 문서 응답의 Retry-After (429/503 감속)
    redirects: list = field(default_factory=list)   # v0.2: 이번 행동 중 문서 리다이렉트 hop URL (SSO 경계 판정)

    def reset(self):
        self.nonget, self.nonget_nav, self.nonget_other, self.offsite_nav, self.websockets = [], [], [], [], []
        self.popups, self.dialogs, self.main_status, self.main_retry_after, self.redirects = [], [], None, None, []


class Browser:
    def __init__(self, pw, headless: bool = True, block_media: bool = False):
        self.pw, self.headless, self.block_media = pw, headless, block_media
        self.t = Tracker()
        self.page_loads = 0                # goto 횟수
        self.doc_requests = 0              # 실제로 나간 문서 GET (최상위 + iframe + 새 탭 + 리다이렉트 hop). 서버 문서 hit와 같아야 함
        self.prefetch_blocked = 0          # route에서 막은 prefetch/prerender 요청
        self.known_noisy: dict[str, list[str]] = {}   # path -> 도는 영역 css (settle.py)
        self.settle_stats = Counter()      # calls / timeouts / waited_ms / noisy_ignored
        self.offsite_redirects: list[str] = []   # 같은 출처에서 시작해 다른 출처로 간 리다이렉트 hop (route 밖, 못 막음)
        self.origin: str | None = None     # 정하면 다른 출처 문서 이동을 막고, non-GET을 이 출처 기준으로 클릭 탓으로 봄
        self.background: set = set()       # 페이지를 열기만 해도 나가는 non-GET (method, path) - 분석 beacon 등
        self.json_mode = False             # Playwright 직렬화가 깨진 페이지를 만나면 True (call 참고)
        self.guard = SG.Guard.from_env()   # 실사이트 평가용 예의 장치/HAR 기록·재생 (AXIS_SITE_GUARD 있을 때만, siteguard.py)

    async def start(self):
        self.browser = await self.pw.chromium.launch(headless=self.headless)
        # service worker를 막아야 페이지 요청이 전부 route를 거친다 (SW가 처리한 요청은 route에 안 걸림)
        self.ctx = await self.browser.new_context(viewport=VIEWPORT, locale=LOCALE, accept_downloads=False,
                                                  service_workers="block",
                                                  **(self.guard.har_kwargs() if self.guard else {}))
        await self.ctx.add_init_script(PF.GUARD_JS)       # speculation rules / link prefetch 끄기 (prefetch.py)
        await self.ctx.route("**/*", self._route)
        self.ctx.on("request", self._ctx_request)
        await self.ctx.route_web_socket("**", self._ws)    # 서버에 연결 안 함 (웹소켓으로 상태를 바꾸는 앱 대비)
        self.ctx.on("page", self._on_page)
        await SG.attach_async(self)                        # 빌더 route보다 나중에 등록 → 먼저 실행 (설정 없으면 아무것도 안 함)
        self.page = await self.ctx.new_page()
        self._wire(self.page)
        ua = await self.page.evaluate("() => navigator.userAgent")
        self.fingerprint = {"browser": f"chromium/{self.browser.version}", "user_agent": ua,
                            "viewport": f"{VIEWPORT['width']}x{VIEWPORT['height']}", "locale": LOCALE}
        return self

    async def close(self):
        if self.guard:
            await self.ctx.close()                         # HAR 기록은 컨텍스트를 닫을 때 써진다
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

    def _ctx_request(self, r):
        """리다이렉트 hop은 route를 안 거친다(실측) → 여기서 센다. 다른 출처로 가는 hop은 막을 수 없어서 기록만."""
        if r.redirected_from is not None and r.resource_type == "document" and r.method == "GET":
            self.doc_requests += 1
            self.t.redirects.append(r.url[:300])
            if self.origin and origin_of(r.url) != self.origin:
                self.offsite_redirects.append(r.url[:200])

    def _start(self, r):
        # 오래 열려 있는 연결은 대기 계산에서 뺌. media(video/audio range 스트림)도: 끝까지 버퍼링하느라 안 끝나고
        # DOM 구조와 무관 (konkuk 자동재생 mp4 2개가 206 range 요청으로 열려 있었음, HAR 기록)
        if r.resource_type in ("eventsource", "websocket", "media"):
            return
        long = r.resource_type in ST.LONG_TYPES
        path = (origin_of(r.url), urlparse(r.url).path)     # 출처까지 (제3자 롱폴링이 이 사이트 path를 가리지 않게)
        if long and path in self.t.long_paths:              # 문서/스크립트/이미지는 늘 기다림 (같은 path여도)
            return
        if long:
            self.t.starts[path] += 1
            if self.t.starts[path] > ST.POLL_N:
                self.t.long_paths.add(path)                 # 한 번 대기 안에서 같은 path를 계속 부름 = 폴링
                return
        self.t.inflight[id(r)] = (time.monotonic(), path, long)
        self.t.last_net = time.monotonic()

    def _done(self, r):
        if self.t.inflight.pop(id(r), None) is not None:
            self.t.last_net = time.monotonic()

    def net_quiet(self, quiet_ms: int) -> bool:
        now = time.monotonic()
        for k, (t0, path, xf) in list(self.t.inflight.items()):
            if xf and now - t0 > ST.LONG_MS / 1000:          # 롱폴링: 그 path는 앞으로도 뺌
                self.t.long_paths.add(path)
                del self.t.inflight[k]
        return not self.t.inflight and now - self.t.last_net >= quiet_ms / 1000

    def _on_response(self, resp):
        if resp.request.is_navigation_request() and resp.frame == self.page.main_frame:
            self.t.main_status = resp.status
            self.t.main_retry_after = resp.headers.get("retry-after")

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
        if PF.is_prefetch(req.headers):
            self.prefetch_blocked += 1
            await route.abort()
        elif req.method not in ("GET", "HEAD", "OPTIONS"):
            mine = self.origin is None or (origin_of(req.url) == self.origin and req.resource_type != "ping"
                                           and (req.method, urlparse(req.url).path) not in self.background)
            (self.t.nonget if mine else self.t.nonget_other).append((req.method, req.url))
            if mine and req.is_navigation_request() and self._top(req):
                self.t.nonget_nav.append((req.method, req.url))
            await route.abort()
        elif self.origin and req.is_navigation_request() and origin_of(req.url) != self.origin and \
                (self._top(req) or origin_of(req.frame.url) == self.origin):
            # 최상위 이동, 또는 같은 출처 iframe이 다른 출처로 이동(iframe 클릭) → 막음. 처음부터 제3자인 iframe(광고 등)은 그대로
            self.t.offsite_nav.append(req.url)
            await route.abort()
        elif self.block_media and req.resource_type in MEDIA:
            await route.abort()
        else:
            if req.resource_type == "document" and req.method == "GET":
                self.doc_requests += 1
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
        """wait-for-stability v0.1 (settle.py): DOM 변이(도는 영역 무시)와 네트워크(롱폴링/폴링 무시)가 quiet_ms 동안
        조용할 때까지, 최대 max_ms. 둘을 동시에 기다린다. 찾은 도는 영역은 path별로 기억해서 다음 대기에 처음부터 뺀다."""
        t0 = time.monotonic()
        left = lambda: max(0.0, max_ms / 1000 - (time.monotonic() - t0))  # noqa: E731
        self.t.starts.clear()
        while left() > 0:
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=max(1, left() * 1000))
                path = urlparse(self.page.url).path
                js = asyncio.ensure_future(self.call(ST.SETTLE_JS, [quiet_ms, max(quiet_ms, int(left() * 1000)),
                                                                    self.known_noisy.get(path, []), ST.MAX_NOISY_DESC]))
                while left() > 0 and not self.net_quiet(quiet_ms):
                    await asyncio.sleep(0.05)
                r = await js
                if not self.net_quiet(quiet_ms) and left() > 0:
                    continue
                if r.get("noisy"):
                    known = self.known_noisy.setdefault(path, [])
                    known += [c for c in r["noisy"] if c not in known][:max(0, ST.KNOWN_PER_PATH - len(known))]
                r["waited_ms"] = int((time.monotonic() - t0) * 1000)
                r["timed_out"] = r["timed_out"] or left() <= 0
                self.settle_stats.update(calls=1, timeouts=int(r["timed_out"]), waited_ms=r["waited_ms"],
                                         ignored_mutations=int(r.get("ignored") or 0))
                return r
            except Exception:  # noqa: BLE001 - 대기 중 페이지 이동(컨텍스트 파괴) → 다시 기다림
                await asyncio.sleep(0.05)
        self.settle_stats.update(calls=1, timeouts=1, waited_ms=max_ms)
        return {"waited_ms": max_ms, "mutations": None, "timed_out": True}

    async def goto(self, url: str, quiet_ms: int, max_ms: int) -> int | None:
        self.t.main_status, self.t.main_retry_after = None, None
        self.t.inflight.clear()
        self.page_loads += 1
        before = len(self.t.nonget)
        try:
            await self.page.mouse.move(0, 0)      # 지난 클릭/호버 자리에 커서가 남아 새 페이지 메뉴를 열지 않게
        except Exception:  # noqa: BLE001
            pass
        resp = await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await self.settle(quiet_ms, max_ms)
        # 클릭 없이 로드만으로 나간 non-GET = 배경 요청. 이후 클릭 때 같은 (method, path)는 클릭 탓으로 안 봄 (차단은 그대로)
        for m, u in self.t.nonget[before:]:
            self.background.add((m, urlparse(u).path))
        self.t.nonget_other += self.t.nonget[before:]
        del self.t.nonget[before:]
        return resp.status if resp else self.t.main_status

    # ── 관측 ──
    async def hide_banners(self, hide: bool) -> dict:
        """쿠키/동의 배너 감지·표시(새로 찾은 것만 셈), hide=True면 가리는(fixed/sticky) 배너를 CSS로 숨김. 누르지 않는다.
        결과 {detected, fixed, hidden, texts}."""
        try:
            return await self.call(BANNER_JS, hide) or {}
        except Exception:  # noqa: BLE001 - 이동 중 컨텍스트 파괴 등: 이번 관측은 숨김 없이
            return {}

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
        fp = loc.get("frame_path") or []
        if not fp:
            h = await self.page.evaluate_handle(NODE_JS, r["index"])
            return h.as_element(), r
        # iframe 안 요소: 핸들을 그 프레임 컨텍스트에서 만들어야 Playwright가 좌표를 맞게 잡는다(최상위에서 만든 핸들은
        # 클릭이 TimeoutError, 로컬 실측). 관측기 노드 목록은 최상위 창에 있으니 window.top에서 꺼낸다(같은 출처만).
        fr = self.page.main_frame
        for css in fp:
            fe = await fr.query_selector(css)
            fr = await fe.content_frame() if fe else None
            if fr is None:
                return None, {**r, "index": None, "via": "frame_miss"}
        h = await fr.evaluate_handle("(i) => window.top.__axisObsNodes[i] || null", r["index"])
        return h.as_element(), r
