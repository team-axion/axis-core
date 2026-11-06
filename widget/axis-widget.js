/*
 * AXIS 안내 위젯 v0 (axis-widget/0.2) — 의존성 없음, 빌드 없음, 파일 하나.
 *
 * 넣는 법
 *   운영자: <script src="http://127.0.0.1:8765/widget.js" data-site="mini-admin" [data-lang="en"] async></script>  (메인 월드)
 *   확장:   content script가 globalThis.AXIS_WIDGET_CONFIG = {server, site, client:'extension', transport, store, lang}를 먼저 둠
 *           (격리 월드. observer.js도 content script로 먼저 들어옴)
 *   테스트: data-axis-test(운영자) / config.test(확장)일 때만 shadow root를 open으로, __axisWidget.state()를 노출.
 * 일반 <script>와 content script 둘 다에서 돌아야 해서 ES module 문법(import/export)은 안 쓴다.
 *
 * 하는 일: 도움(FAB) → 요청 입력 → 서버 /session(후보 + 경로) → 미리보기(되돌릴 수 없는 단계 경고) → 안내 시작 →
 *   단계마다 관측기 resolve로 실제 요소를 찾아 테두리 표시. 사용자가 누르면(클릭/입력/URL/DOM 변화) 관측기 스냅샷 →
 *   /session/check(서버가 where + 다음 단계 판정 + 재경로) → 다음 단계 / 신호등 메시지.
 *   위젯은 페이지 요소를 절대 대신 누르지 않는다(click()/dispatchEvent/submit 호출 없음).
 * 보안(docs/security.md): 경로/단계/확인 상태는 서버 세션에 있고, 저장소에는 불투명한 토큰 하나만 둔다
 *   (운영자 sessionStorage, 확장 chrome.storage.session). 되돌릴 수 없는 단계의 locator는 서버가 확인 전에는 안 준다.
 *   확인은 확인 창 버튼의 진짜 사용자 클릭(isTrusted)에서만 1회용 nonce와 함께 서버에 기록한다.
 *   위젯이 반응하는 사용자 이벤트는 전부 isTrusted만 받는다.
 */
(function () {
  'use strict';
  var G = globalThis;
  // 같은 월드에서 두 번, 또는 운영자 <script> + 확장(다른 월드)이 둘 다 넣으면 먼저 붙은 하나만 쓴다
  if (G.__axisWidget || document.querySelector('axis-help')) return;
  var VERSION = 'axis-widget/0.2';

  // ───────────── 설정 ─────────────
  function readConfig() {
    // 평범한 객체 + 문자열 server만 믿는다. <a id="AXIS_WIDGET_CONFIG" name="server" href=…> 두 개로 전역을 HTMLCollection으로
    // 덮으면(DOM clobbering, JS 없이 HTML만으로) server가 공격자 주소가 되고 observer.js를 거기서 불러 스크립트가 돌았다(리뷰 1)
    var c = G.AXIS_WIDGET_CONFIG;
    var plain = c && typeof c === 'object' &&
        (Object.getPrototypeOf(c) === Object.prototype || Object.getPrototypeOf(c) === null);
    // 확장 content script(cs.js)가 이 페이지는 설정에 없다고 표시함: 페이지 DOM의 <script data-site>를 설정으로 읽지 않는다(리뷰 2 B2)
    if (plain && c.off === true) return null;
    if (plain && typeof c.server === 'string') return c;
    // document.currentScript는 <img name="currentScript" src=공격자 data-site=…> 같은 HTML만으로 덮인다(Document 이름 접근이
    // 내장 속성을 가림, 리뷰 2 B1). 원래 getter를 Document.prototype에서 꺼내 부르고 진짜 <script>인지 본다.
    // 'script[src*=widget.js]'를 DOM에서 찾던 대체 경로는 주입된 태그를 고를 수 있어서 뺐다(일반 <script>/async에서는 currentScript가 있음)
    var s = null;
    try {
      var d = Object.getOwnPropertyDescriptor(Document.prototype, 'currentScript');
      s = d && d.get ? d.get.call(document) : null;
    } catch (e) { s = null; }
    if (!(s instanceof HTMLScriptElement) || !s.getAttribute('data-site')) return null;
    return { server: new URL(s.src, location.href).origin, site: s.getAttribute('data-site'), client: 'widget',
      lang: s.getAttribute('data-lang'), test: s.hasAttribute('data-axis-test') };
  }
  var cfg = readConfig();
  if (!cfg) return;
  var TEST = cfg.test === true;

  // ───────────── 말 (data-lang="ko"|"en", 기본 ko). 단계 문구는 서버가 lang에 맞춰 줌, 후보/힌트는 지도 라벨 그대로 ─────────────
  var STR = {
    ko: {
      fab: '도움', fabAria: '도움: 길 안내 열기', title: '무엇을 하고 싶으세요?', close: '닫기', closeAria: '안내 창 닫기',
      askLabel: '하고 싶은 일을 적고 Enter를 누르세요', askPh: '예: 주문 취소하고 싶어', voice: '음성', voiceSoon: '준비 중',
      voiceAria: '음성 입력 (준비 중)', find: '찾기', candsH: '이런 일을 찾았어요', previewH: '가는 길 미리보기', start: '안내 시작',
      barAria: 'AXIS 단계 안내', stop: '그만하기', dlgTitle: '되돌릴 수 없는 단계예요', dlgTitleUnk: '결과를 되돌리지 못할 수도 있는 단계예요',
      ack: '되돌릴 수 없다는 걸 이해했어요', ackUnk: '되돌리지 못할 수도 있다는 걸 이해했어요', show: '버튼 위치 보기', cancel: '그만두기',
      dlgSmall: '위젯은 버튼을 대신 누르지 않아요. 누를지는 직접 정하세요.', dlgNext: ' (다음 단계: {0})',
      timeout: '응답 시간 초과', noServer: '서버와 연결이 안 돼요: {0}', expired: '안내 세션이 끝났어요. 다시 물어봐 주세요.',
      lostNone: '지도에 없는 화면이에요. 여기서 다시 찾거나 시작 화면으로 가세요.',
      lostDiff: '예상한 화면과 많이 달라요. 여기서 다시 찾거나 시작 화면으로 가세요.',
      noRoute: '여기서 목표로 가는 길이 지도에 없어요.',
      loop: '같은 곳을 맴돌고 있어요. 사이트가 지도와 달라졌을 수 있어요. 여기서 다시 찾거나 시작 화면으로 가세요.', replanned: '다른 화면으로 오셨네요. 여기서 가는 길을 다시 찾았어요.',
      restarted: '지금 화면에서 가는 길을 다시 찾았어요.',
      restartNoRoute: '이 화면은 지도에 없어서 여기서는 길을 못 찾아요. "시작 화면으로 가기"를 눌러 주세요.',
      back: '앞 단계 화면으로 돌아오셨어요. 여기서 이어서 안내할게요.', onTrack: '잘 가고 있어요.',
      looksDiff: '화면이 조금 달라 보여요. 확인해 주세요.', checkPrefix: '확인해 주세요: ',
      miss: '이 화면에서 안내할 요소를 찾지 못했어요. 화면을 확인하고 "다시 확인"을 눌러 주세요.',
      similar: '지도와 이름이 조금 달라요. 비슷한 요소를 표시했어요. 맞는지 확인하고 누르세요.',
      doneAction: '직접 누르셨어요. 결과는 사이트 화면에서 확인하세요. 안내를 마칩니다.', doneState: '도착했어요! 안내를 마칩니다.',
      confirmAgain: '확인 시간이 지났어요. 확인 창에서 다시 눌러 주세요.',
      polluted: '주의: 이 페이지가 브라우저 기본 기능을 바꿔 놓아서 안내가 틀릴 수 있어요.',
      neutralized: '참고: 이 페이지가 브라우저 기본 기능 일부를 바꿨지만, 영향을 받지 않게 우회했어요.',
      searching: '찾는 중…', notFound: '이 사이트 지도에서 찾지 못했어요. 다른 말로 적어 보세요.', routing: '경로 찾는 중…',
      chooseNoRoute: '여기서는 그 일로 가는 길이 지도에 없어요.', nSteps: '{0}단계', unreachable: '여기서 갈 수 없음',
      irrev: '되돌릴 수 없음', needConfirm: '확인 필요', unknownResult: '결과 모름', already: '이미 그 화면에 있어요.',
      lastWarn: '마지막 단계 주의: {0} 그 단계에서는 확인을 먼저 받고, 버튼은 직접 누르셔야 해요.',
      done: '안내 끝', lost: '길을 잃었어요', stepOf: '단계 {0} / {1}', closeBar: '닫기',
      restart: '여기서 다시 찾기', home: '시작 화면으로 가기', retry: '다시 확인', filled: '입력을 마쳤어요',
      imLost: '길을 모르겠어요', imLostAria: '길을 모르겠어요: 지금 화면에서 가는 길을 다시 찾기',
      pickQ: '어느 항목인가요? 이름을 눌러 고르면 그 줄을 표시해 드려요.', pickFilterAria: '항목 이름으로 찾기',
      pickFilterPh: '이름으로 찾기', pickNone: '맞는 항목이 없어요.',
      tipPh: ' (입력칸 안내 문구: "{0}")', tipOpts: ' (고를 수 있는 값: {0})', noObserver: '관측기를 못 불러왔어요: {0}'
    },
    en: {
      fab: 'Help', fabAria: 'Help: open step-by-step guide', title: 'What would you like to do?', close: 'Close',
      closeAria: 'Close the guide', askLabel: 'Describe what you want to do and press Enter',
      askPh: 'e.g. I want to cancel my order', voice: 'Voice', voiceSoon: 'Coming soon', voiceAria: 'Voice input (coming soon)',
      find: 'Search', candsH: 'Here is what I found', previewH: 'Route preview', start: 'Start guide',
      barAria: 'AXIS step guide', stop: 'Stop', dlgTitle: 'This step cannot be undone',
      dlgTitleUnk: 'The result of this step may not be reversible', ack: 'I understand this cannot be undone', ackUnk: 'I understand this may not be reversible',
      show: 'Show me the button', cancel: 'Cancel',
      dlgSmall: 'The guide never presses buttons for you. You decide whether to press it.', dlgNext: ' (next step: {0})',
      timeout: 'Request timed out', noServer: 'Cannot reach the server: {0}', expired: 'The guide session ended. Please ask again.',
      lostNone: 'This page is not on the map. Search again from here or go to the start page.',
      lostDiff: 'This page looks very different from what was expected. Search again from here or go to the start page.',
      noRoute: 'The map has no route from here to the goal.',
      loop: 'We are going in circles. The site may have changed since the map was made. Search again from here or go to the start page.',
      replanned: 'You are on a different page. I found a new route from here.',
      restarted: 'I found a new route from this page.',
      restartNoRoute: 'This page is not on the map, so I cannot find a route from here. Please use "Go to start page".',
      back: 'You went back to an earlier step. I will continue from here.', onTrack: 'You are on track.',
      looksDiff: 'This page looks a little different. Please check.', checkPrefix: 'Please check: ',
      miss: 'I could not find the element to show on this page. Check the page and press "Check again".',
      similar: 'The name differs a little from the map. I marked a similar element. Check it before you press it.',
      doneAction: 'You pressed it yourself. Check the result on the site. The guide is finished.',
      doneState: 'You have arrived! The guide is finished.',
      confirmAgain: 'The confirmation timed out. Please press the button in the dialog again.',
      polluted: 'Warning: this page changed built-in browser functions, so the guide may be wrong.',
      neutralized: 'Note: this page changed some built-in browser functions, but the guide worked around it.',
      searching: 'Searching…', notFound: 'Nothing found on this site map. Try different words.', routing: 'Finding a route…',
      chooseNoRoute: 'The map has no route from here to that task.', nSteps: '{0} steps', unreachable: 'Not reachable from here',
      irrev: 'Cannot be undone', needConfirm: 'Needs confirmation', unknownResult: 'Unknown result', already: 'You are already on that page.',
      lastWarn: 'Last step warning: {0} You will be asked to confirm first, and you must press the button yourself.',
      done: 'Guide finished', lost: 'Lost', stepOf: 'Step {0} of {1}', closeBar: 'Close',
      restart: 'Search again from here', home: 'Go to start page', retry: 'Check again', filled: 'I have filled it in',
      imLost: "I'm lost", imLostAria: "I'm lost: find the route again from this page",
      pickQ: 'Which item? Pick a name and I will show that row.', pickFilterAria: 'Find an item by name',
      pickFilterPh: 'Find by name', pickNone: 'No matching items.',
      tipPh: ' (field hint: "{0}")', tipOpts: ' (possible values: {0})', noObserver: 'Could not load the observer: {0}'
    }
  };
  var LANG = STR[cfg.lang] ? cfg.lang : 'ko';
  function t(k) {
    var s = STR[LANG][k], i;
    for (i = 1; i < arguments.length; i++) s = s.split('{' + (i - 1) + '}').join(String(arguments[i]));
    return s;
  }
  function esc(x) { return String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  var send = cfg.transport || function (path, body) {
    return fetch(cfg.server + path, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body), keepalive: path === '/session/event' || path === '/session/end' }).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) { var e = new Error(j.detail || r.status); e.status = r.status; throw e; }
        return j;
      });
    });
  };
  var TIMEOUT_MS = 8000;
  function api(path, body) {   // 서버가 멈춰도 안내가 영원히 '확인 중'에 걸리지 않게
    return Promise.race([send(path, body), new Promise(function (_, rej) {
      setTimeout(function () { rej(new Error(t('timeout'))); }, TIMEOUT_MS);
    })]);
  }
  function sapi(path, body) { return api('/session' + path, Object.assign({ token: S.token }, body || {})); }
  function noop() { /* 기록 실패는 안내를 막지 않음 */ }
  var KEY = 'axis-widget:' + cfg.site;

  // ───────────── 깨끗한 내장 함수 (운영자 모드: 페이지가 먼저 바꿔 둔 addEventListener/attachShadow를 피함, 최선) ─────────────
  // 관측기와 같은 방법: 숨긴 about:blank iframe realm에서 꺼내 쓰고 iframe은 바로 지운다. 확장(격리 월드)에서도 똑같이 한다
  // (페이지가 window.chrome을 꾸며 '확장인 척'해서 이 길을 끄지 못하게).
  var N = natives();
  function natives() {
    var n = { listen: EventTarget.prototype.addEventListener, unlisten: EventTarget.prototype.removeEventListener,
      attach: Element.prototype.attachShadow, trusted: null,
      apply: function (f, o, a) { return f.apply(o, a); }, how: 'page' };
    var f = null;
    try {
      f = document.createElement('iframe');
      f.setAttribute('aria-hidden', 'true'); f.setAttribute('tabindex', '-1');
      f.style.cssText = 'display:none!important';
      document.documentElement.appendChild(f);
      var W = f.contentWindow;
      if (W && W.EventTarget !== G.EventTarget) {
        n.listen = W.EventTarget.prototype.addEventListener;
        n.unlisten = W.EventTarget.prototype.removeEventListener;
        n.attach = W.Element.prototype.attachShadow;
        n.trusted = W.Object.getOwnPropertyDescriptor(new W.Event('x'), 'isTrusted').get;
        n.apply = W.Reflect.apply;
        n.how = 'clean';
      }
    } catch (e) { /* 못 만들면 페이지 realm 함수 그대로 */ }
    try { if (f && f.parentNode) f.parentNode.removeChild(f); } catch (e) { /* ignore */ }
    return n;
  }
  // 진짜 사용자 입력만: 가짜 객체({isTrusted:true})는 깨끗한 getter가 TypeError를 내서 걸러진다
  function isTrusted(e) {
    try { return (N.trusted ? N.apply(N.trusted, e, []) : e.isTrusted) === true; } catch (x) { return false; }
  }
  function listen(target, type, fn, opt) {   // 위젯 자기 버튼/입력: isTrusted 아닌 이벤트는 무시
    N.apply(N.listen, target, [type, function (e) { if (isTrusted(e)) return fn.call(this, e); }, opt]);
  }

  // ───────────── 저장소: 불투명한 세션 토큰 하나만 (확장은 cfg.store = chrome.storage.session 경유) ─────────────
  var store = cfg.store || {
    get: function (k) { try { return Promise.resolve(sessionStorage.getItem(k)); } catch (e) { return Promise.resolve(null); } },
    set: function (k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* 저장 못 해도 이 페이지 안에서는 동작 */ } return Promise.resolve(); },
    remove: function (k) { try { sessionStorage.removeItem(k); } catch (e) { /* ignore */ } return Promise.resolve(); }
  };

  // ───────────── 상태 (메모리에만. 진짜 상태는 서버 세션) ─────────────
  var S = fresh();
  function fresh() {
    return { phase: 'closed', query: '', token: null, sid: null, result: null, plan: null, pos: 0, rev: 0, step: null,
      picked: {}, nonce: null, filledNow: null, tier: null, msg: '', lastDid: null, lat: {}, entryUrl: null };
  }
  function save() { if (S.token) store.set(KEY, S.token).catch(noop); }
  function forget() { store.remove(KEY).catch(noop); }
  // 서버 view -> 메모리 상태. 경로 판(rev)이 바뀌면 고른 항목도 버린다
  function apply(v) {
    if (v.rev !== S.rev) S.picked = {};
    Object.keys(v.picked || {}).forEach(function (k) { S.picked[k] = v.picked[k]; });
    S.rev = v.rev; S.plan = v.plan; S.pos = v.pos; S.step = v.step; S.nonce = v.nonce || null;
    S.entryUrl = v.entry_url || S.entryUrl;
    S.phase = v.phase === 'preview' ? 'preview' : v.phase;
  }

  // ───────────── 관측기 ─────────────
  function ensureObserver() {
    if (typeof G.axisObserve === 'function') return Promise.resolve();   // 같은 이름 요소로 덮인 전역은 무시
    return new Promise(function (res, rej) {
      var s = document.createElement('script');
      s.src = cfg.server + '/observer.js';
      s.onload = function () { res(); };
      s.onerror = function () { rej(new Error('observer.js load failed')); };
      (document.head || document.documentElement).appendChild(s);
    });
  }
  function snap() {
    var t = performance.now();
    var o = G.axisObserve({ debug: true });
    return { obs: o, nodes: G.__axisObsNodes || [], ms: performance.now() - t };
  }
  function brief(o) { return { url: o.url, ui: o.ui, signature: o.signature }; }

  // locator → 실제 요소. 관측기 resolve(role+이름+within+nth) → css → xpath. 슬롯은 같은 후보 중 고른 이름.
  function sameWithin(a, b) {
    var m = G.axisObserve.mask;
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i].role !== b[i].role || m(a[i].name || '') !== m(b[i].name || '')) return false;
    return true;
  }
  function slotItems(loc, o, nodes) {
    // 빌더 slot 바인딩과 같은 규칙: 같은 role + within + frame, AX에 포함, locator.css(묶음 css)에 맞는 것
    var c = o.elements.filter(function (e) {
      return e.vis.ax_included && (e.role || null) === (loc.role || null) &&
        (loc.frame_path || []).join('>') === e.frame_path.join('>') && sameWithin(e.within, loc.within || []);
    });
    if (loc.css) {
      var byCss = c.filter(function (e) { try { return nodes[e.i].matches(loc.css); } catch (x) { return false; } });
      if (byCss.length) c = byCss;
    }
    return c.filter(function (e) { return e.vis.visible !== false && e.name; });
  }
  function ground(step, o, nodes) {
    var loc = step.locator;
    if (!loc) return { el: null, result: 'miss', via: null };
    if (loc.name_match === 'slot') {
      var want = S.picked[step.idx];
      var items = slotItems(loc, o, nodes);
      var hit = items.filter(function (e) { return e.name === want; })[0];
      return hit ? { el: nodes[hit.i], result: 'slot_bound', via: 'slot' } : { el: null, result: 'miss', via: 'slot', items: items };
    }
    var r = G.axisObserve.resolve(loc, o);
    if (r.index != null && nodes[r.index]) return { el: nodes[r.index], result: 'exact', via: 'role_name' };
    try {   // 폴백 css가 여러 요소(행마다 같은 버튼)에 맞으면 엉뚱한 줄을 가리킬 수 있어서 딱 하나일 때만
      var cs = !loc.css ? [] : G.axisObserve.queryCss ? G.axisObserve.queryCss(loc) : document.querySelectorAll(loc.css);   // frame/shadow 경로 따라감
      if (cs.length === 1 && sameElement(cs[0], loc, o, nodes)) return { el: cs[0], result: 'fuzzy', via: 'css' };
    } catch (x) { /* bad css */ }
    try {
      var x = loc.xpath && document.evaluate(loc.xpath, document, null, 9, null).singleNodeValue;
      if (x && sameElement(x, loc, o, nodes)) return { el: x, result: 'fuzzy', via: 'xpath' };
    } catch (x2) { /* bad xpath */ }
    return { el: null, result: 'miss', via: null };     // → /verify(노랑, 비가역은 서버가 대체 안 줌) 또는 빨강
  }
  // 위치(css/xpath) 폴백은 자리만 같은 다른 요소를 집을 수 있다(메뉴 앞에 링크가 끼면 'Dashboard'를 초록으로, 리뷰 1).
  // 관측기가 본 role과 (마스킹한) 이름이 locator와 같을 때만 같은 요소로 본다(within/nth만 바뀐 경우)
  function sameElement(el, loc, o, nodes) {
    var m = G.axisObserve.mask;
    for (var i = 0; i < o.elements.length; i++) {
      var e = o.elements[i];
      if (nodes[e.i] === el) return (e.role || null) === (loc.role || null) && m(e.name || '') === m(loc.name || '');
    }
    return false;
  }

  // ───────────── UI (Shadow DOM, <html> 바로 아래에 붙여서 관측기(body만 봄)에 안 잡힘) ─────────────
  var host = document.createElement('axis-help');
  // CSSOM으로(엄격한 CSP style-src에서도 됨. setAttribute('style')은 막힘, 측정)
  host.style.setProperty('all', 'initial', 'important');
  host.style.setProperty('display', 'block', 'important');
  host.setAttribute('lang', LANG);
  host.setAttribute('data-lang', LANG);
  // closed: 페이지가 위젯 입력칸/버튼에 손대지 못하게. 테스트(data-axis-test / config.test)만 open
  var root = N.apply(N.attach, host, [{ mode: TEST ? 'open' : 'closed' }]);
  var CSS = [
    // 글자 크기 16px 이상, 누르는 곳 44px 이상. 위젯 표면은 항상 불투명 흰색이라 어두운/밝은 페이지 둘 다에서 읽힌다.
    ':host{all:initial;color-scheme:light}',
    '*{box-sizing:border-box;font-family:"Pretendard",-apple-system,BlinkMacSystemFont,system-ui,"Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif;letter-spacing:normal;text-transform:none;-webkit-font-smoothing:antialiased;word-break:keep-all}',
    '[hidden]{display:none!important}',
    'button{font:inherit;font-size:16px;font-weight:650;line-height:1.25;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 18px;border-radius:12px;border:1.5px solid #8492a6;background:#fff;color:#0f172a;transition:background-color .12s,border-color .12s,box-shadow .12s}',
    'button:hover{background:#f1f5f9;border-color:#64748b}',
    'button:focus-visible,input:focus-visible,a:focus-visible{outline:3px solid #c2410c;outline-offset:2px}',
    'button[disabled],button[disabled]:hover{cursor:not-allowed;background:#eef1f5;border-color:#d5dbe3;color:#475569}',
    'button.primary{background:#1d4ed8;color:#fff;border-color:#1d4ed8;box-shadow:0 1px 2px rgba(15,23,42,.18)}',
    'button.primary:hover{background:#1e40af;border-color:#1e40af}',
    'button.primary[disabled]{background:#e2e8f0;border-color:#e2e8f0;color:#475569;box-shadow:none}',
    // FAB: 흰 테두리 그림자로 어두운 페이지에서도 보임
    '.fab{position:fixed;right:24px;bottom:24px;z-index:2147483646;min-height:60px;padding:0 26px 0 18px;gap:10px;border:0;border-radius:999px;background:#1d4ed8;color:#fff;font-size:20px;font-weight:800;letter-spacing:.02em;box-shadow:0 0 0 3px #fff,0 10px 30px rgba(15,23,42,.38)}',
    '.fab::before{content:"";width:28px;height:28px;flex:none;background:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27white%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Ccircle cx=%2712%27 cy=%2712%27 r=%279.5%27/%3E%3Cpath d=%27M9.3 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.4-2.7 4%27/%3E%3Cpath d=%27M12 17.6v.2%27/%3E%3C/svg%3E") center/contain no-repeat}',
    '.fab:hover{background:#1e40af;border:0}.fab[aria-expanded=true]{background:#1e3a8a}',
    '.fab:focus-visible{outline:4px solid #c2410c;outline-offset:4px}','.head .x:focus-visible{outline-color:#fff}',
    // 패널
    '.panel{position:fixed;right:24px;bottom:100px;z-index:2147483646;width:min(440px,calc(100vw - 32px));max-height:calc(100vh - 124px);overflow:auto;overscroll-behavior:contain;background:#fff;color:#0f172a;border:1px solid #cbd5e1;border-radius:20px;padding:0 22px 22px;box-shadow:0 0 0 1px rgba(255,255,255,.35),0 24px 60px rgba(15,23,42,.38);font-size:17px;line-height:1.5}',
    '.head{position:sticky;top:0;z-index:1;display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 -22px 18px;padding:14px 14px 14px 22px;background:#1d4ed8;color:#fff;border-radius:19px 19px 0 0}',
    '.panel h2{font-size:20px;font-weight:800;margin:0;line-height:1.3}',
    '.head .x{background:rgba(255,255,255,.14);border-color:rgba(255,255,255,.45);color:#fff;padding:0 16px}',
    '.head .x:hover{background:rgba(255,255,255,.26);border-color:#fff}',
    '.panel h3{font-size:16px;font-weight:750;color:#334155;margin:22px 0 10px}',
    '.row{display:flex;gap:8px;align-items:center;margin-top:8px}',
    'label{font-size:16px;color:#334155;font-weight:600}',
    'input[type=text]{flex:1;min-width:0;height:52px;font:inherit;font-size:18px;padding:0 14px;border:1.5px solid #64748b;border-radius:12px;color:#0f172a;background:#fff}',
    'input[type=text]::placeholder{color:#64748b}',
    'input[type=text]:focus-visible{outline:3px solid #c2410c;outline-offset:1px;border-color:#1d4ed8}',
    '.ask .row button{min-height:52px}',
    '.voice::before{content:"";width:18px;height:18px;background:currentColor;-webkit-mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Crect x=%279%27 y=%273%27 width=%276%27 height=%2711%27 rx=%273%27/%3E%3Cpath d=%27M5 11a7 7 0 0 0 14 0M12 18v3%27/%3E%3C/svg%3E") center/contain no-repeat;mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Crect x=%279%27 y=%273%27 width=%276%27 height=%2711%27 rx=%273%27/%3E%3Cpath d=%27M5 11a7 7 0 0 0 14 0M12 18v3%27/%3E%3C/svg%3E") center/contain no-repeat}',
    '.status{margin:10px 0 0;font-size:16px;color:#334155}.status:empty{margin:0}',
    'ul,ol{margin:0;padding-left:20px}',
    // 후보
    'ul.c{list-style:none;padding:0;display:grid;gap:8px}',
    'ul.c button{width:100%;display:block;text-align:left;padding:12px 44px 12px 16px;border:1.5px solid #8492a6;border-radius:14px;color:#0f172a;background:#fff;position:relative;font-size:17px;font-weight:700}',
    'ul.c button:hover{border-color:#93a4c3;background:#f8fafc}',
    'ul.c button[aria-pressed=true]{border:2px solid #1d4ed8;background:#eff4ff}',
    'ul.c button[aria-pressed=true]::after{content:"";position:absolute;right:14px;top:50%;width:22px;height:22px;margin-top:-11px;border-radius:50%;background:#1d4ed8 url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27white%27 stroke-width=%273%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27m5 12.5 4.5 4.5L19 7.5%27/%3E%3C/svg%3E") center/14px no-repeat}',
    'ul.c button[disabled]{opacity:.7}',
    '.sub{display:block;margin-top:2px;font-size:16px;font-weight:500;color:#475569;line-height:1.45}',
    // 가는 길: 번호 매긴 단계 + 세로 연결선
    '.preview ol{list-style:none;padding:0;counter-reset:st}',
    '.preview ol li{counter-increment:st;position:relative;margin:0;padding:4px 0 18px 48px;min-height:52px;font-size:17px;font-weight:600;color:#0f172a}',
    '.preview ol li::before{content:counter(st);position:absolute;left:0;top:0;width:34px;height:34px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#1d4ed8;color:#fff;font-size:16px;font-weight:800}',
    '.preview ol li::after{content:"";position:absolute;left:16px;top:38px;bottom:2px;width:2px;background:#cbd5e1;border-radius:2px}',
    '.preview ol li:last-child{padding-bottom:4px}.preview ol li:last-child::after{display:none}',
    '.preview ol li:has(.badge:not(.unk))::before{background:#b91c1c;box-shadow:0 0 0 4px #fee2e2}',
    '.preview .sub{margin-top:4px}',
    '.badge{display:inline-flex;align-items:center;gap:4px;vertical-align:1px;background:#b91c1c;color:#fff;font-size:16px;font-weight:800;line-height:1;border-radius:999px;padding:5px 10px 5px 8px;margin-left:8px;white-space:nowrap}',
    '.badge::before{content:"";width:14px;height:14px;background:currentColor;-webkit-mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M12 3 2 20h20z%27/%3E%3Cpath d=%27M12 10v4.5M12 17.2v.3%27/%3E%3C/svg%3E") center/contain no-repeat;mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M12 3 2 20h20z%27/%3E%3Cpath d=%27M12 10v4.5M12 17.2v.3%27/%3E%3C/svg%3E") center/contain no-repeat}',
    '.badge.unk{background:#fef3c7;color:#78350f;box-shadow:inset 0 0 0 1px #d97706}',
    '.warn{position:relative;background:#fef2f2;border:1px solid #fecaca;border-left:5px solid #b91c1c;color:#7f1d1d;border-radius:12px;padding:12px 14px 12px 46px;margin:14px 0 4px;font-size:16px;font-weight:550;line-height:1.5}',
    '.warn::before{content:"";position:absolute;left:14px;top:13px;width:22px;height:22px;background:#b91c1c;-webkit-mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M12 3 2 20h20z%27/%3E%3Cpath d=%27M12 10v4.5M12 17.2v.3%27/%3E%3C/svg%3E") center/contain no-repeat;mask:url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M12 3 2 20h20z%27/%3E%3Cpath d=%27M12 10v4.5M12 17.2v.3%27/%3E%3C/svg%3E") center/contain no-repeat}',
    '.note{background:#fffbeb;border:1px solid #f59e0b;color:#713f12;border-radius:12px;padding:10px 12px;margin:10px 0;font-size:16px;line-height:1.45}',
    '.preview .start{width:100%;min-height:56px;font-size:19px;font-weight:800;margin-top:12px;border-radius:14px}',
    // 아래 단계 막대: 위쪽 색 띠 = 신호등
    '.bar{--tc:#1d4ed8;position:fixed;left:50%;transform:translateX(-50%);bottom:16px;z-index:2147483646;width:min(760px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto;background:#fff;color:#0f172a;border:1px solid #cbd5e1;border-radius:18px;padding:16px 20px 18px;box-shadow:inset 0 5px 0 var(--tc),0 0 0 1px rgba(255,255,255,.35),0 18px 50px rgba(15,23,42,.38);font-size:17px;line-height:1.45}',
    // 테두리 대상이 아래쪽에 있으면(바닥글, 쪽 번호) 막대를 위로 옮긴다(place → dockBar). 막대가 대상을 가리면 사용자 클릭이 위젯에 떨어진다
    '.bar[data-dock=top]{top:16px;bottom:auto}',
    '.bar[data-t=green]{--tc:#15803d}.bar[data-t=yellow]{--tc:#a16207}.bar[data-t=red]{--tc:#b91c1c;border-color:#fca5a5}',
    '.bar-top{display:flex;align-items:center;gap:12px;margin-top:2px}',
    '.count{font-weight:800;flex:1;font-size:16px;color:#334155}',
    '.tier{width:16px;height:16px;border-radius:50%;background:#94a3b8;flex:none;box-shadow:0 0 0 4px #e2e8f0}',
    '.tier[data-t=green]{background:#16a34a;box-shadow:0 0 0 4px #dcfce7}.tier[data-t=yellow]{background:#a16207;box-shadow:0 0 0 4px #fef9c3}.tier[data-t=red]{background:#dc2626;box-shadow:0 0 0 4px #fee2e2}',
    ':host([data-phase=lost]) .prog{display:none}',
    '.prog{height:6px;margin:12px 0 4px;background:#e2e8f0;border-radius:6px;overflow:hidden}.prog i{display:block;height:100%;width:var(--p,0%);background:var(--tc);border-radius:6px;transition:width .25s}',
    '.bar .text{margin:10px 0 4px;font-size:19px;font-weight:750;line-height:1.4;color:#0f172a}.bar .text:empty{display:none}',
    '.bar .msg{margin:6px 0 0;font-size:16px;color:#14532d;border-radius:12px;padding:8px 12px;background:#f0fdf4;border:1px solid #bbf7d0}',
    '.bar .msg:empty{padding:0;border:0;margin:0;background:none}',
    '.bar[data-t=yellow] .msg{color:#713f12;background:#fefce8;border-color:#facc15}',
    '.bar[data-t=red] .msg{color:#7f1d1d;background:#fef2f2;border-color:#fca5a5;font-weight:600}',
    '.extra:empty{display:none}.extra{margin-top:10px}.extra .row{flex-wrap:wrap}.extra > .sub{margin:0 0 8px}',
    '.extra .filter{width:100%;height:48px;font-size:17px}',
    '.picks{max-height:228px;overflow:auto;margin-top:8px;display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:8px;padding:2px}',
    '.pick{width:100%;justify-content:flex-start;text-align:left;font-weight:650}',
    '.pick:hover{border-color:#1d4ed8;background:#eff4ff}',
    'a.home{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;border-radius:12px;border:1.5px solid #1d4ed8;color:#1d4ed8;font-size:16px;font-weight:700;text-decoration:none;background:#fff}',
    'a.home:hover{background:#eff4ff}',
    // 테두리: 요소 바깥에(가리지 않음) 파랑 + 흰 띠 + 진한 바깥선 → 밝은/어두운 페이지 둘 다 보임
    '.ring{position:fixed;z-index:2147483645;pointer-events:none;border:3px solid #1d4ed8;border-radius:10px;box-shadow:0 0 0 2px #fff,0 0 0 5px #1e3a8a,0 8px 24px rgba(15,23,42,.3);transition:left .12s ease-out,top .12s ease-out,width .12s ease-out,height .12s ease-out}',
    '.ring::after{content:"";position:absolute;inset:-8px;border-radius:15px;border:3px solid #3b82f6;opacity:0;animation:axis-pulse 1.6s ease-out infinite}',
    '.ring.danger{border-color:#dc2626;box-shadow:0 0 0 2px #fff,0 0 0 5px #7f1d1d,0 8px 24px rgba(127,29,29,.35)}',
    '.ring.danger::after{border-color:#ef4444}',
    '@keyframes axis-pulse{0%{opacity:.9;transform:scale(1)}70%{opacity:0;transform:scale(1.06)}100%{opacity:0;transform:scale(1.06)}}',
    '.tip{position:fixed;z-index:2147483646;pointer-events:none;max-width:360px;background:#0f172a;color:#fff;font-size:16px;font-weight:600;line-height:1.45;border-radius:12px;padding:10px 14px;border:1px solid rgba(255,255,255,.35);box-shadow:0 10px 30px rgba(15,23,42,.35)}',
    '.tip::before{content:"";position:absolute;left:var(--ax,20px);width:12px;height:12px;background:#0f172a;transform:rotate(45deg);border:1px solid rgba(255,255,255,.35)}',
    '.tip[data-side=below]::before{top:-7px;border-right:0;border-bottom:0}.tip[data-side=above]::before{bottom:-7px;border-left:0;border-top:0}',
    '.ring.danger + .tip{background:#7f1d1d}.ring.danger + .tip::before{background:#7f1d1d}',
    // 확인 창: 그림자로 화면을 어둡게(클릭은 막지 않음 = 기존 동작 그대로)
    '.dialog{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);z-index:2147483647;width:min(480px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto;background:#fff;color:#0f172a;border:0;border-top:6px solid #b91c1c;border-radius:20px;padding:24px;box-shadow:0 0 0 100vmax rgba(15,23,42,.5),0 24px 60px rgba(0,0,0,.4);font-size:17px;line-height:1.5}',
    '.dialog h2{display:flex;align-items:center;gap:10px;font-size:21px;font-weight:800;margin:0 0 10px;color:#991b1b;line-height:1.3}',
    '.dialog h2::before{content:"";width:36px;height:36px;flex:none;border-radius:50%;background:#fee2e2 url("data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27%23b91c1c%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M12 3 2 20h20z%27/%3E%3Cpath d=%27M12 10v4.5M12 17.2v.3%27/%3E%3C/svg%3E") center/20px no-repeat}',
    '.dialog p{margin:0 0 14px}',
    '.dialog label{display:flex;align-items:center;gap:12px;min-height:56px;padding:10px 14px;margin:4px 0 6px;border:1.5px solid #fca5a5;background:#fef2f2;border-radius:14px;color:#7f1d1d;font-size:17px;font-weight:700;cursor:pointer}',
    '.dialog label:has(.ack:checked){border-color:#b91c1c}',
    '.dialog .ack{width:24px;height:24px;margin:0;flex:none;accent-color:#b91c1c}',
    '.dialog .row{margin-top:14px;flex-wrap:wrap}',
    '.dialog .show{flex:1;background:#b91c1c;border-color:#b91c1c;color:#fff}.dialog .show:hover{background:#991b1b;border-color:#991b1b}',
    '.dialog .show[disabled]{background:#e2e8f0;border-color:#e2e8f0;color:#475569}',
    '.small{font-size:16px;color:#475569;margin:14px 0 0!important}',
    // 넓은 화면: 후보(왼쪽)와 가는 길(오른쪽)을 한 번에 (DOM 순서 = 보이는 순서)
    '@media (min-width:1100px) and (min-height:600px){.panel:has(.preview:not([hidden])){width:min(800px,calc(100vw - 48px));display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);column-gap:24px;align-items:start}',
    ' .panel > *{grid-column:1/-1}.panel:has(.preview:not([hidden])) > .cands{grid-column:1;grid-row:10}.panel:has(.preview:not([hidden])) > .preview{grid-column:2;grid-row:10}}',
    '@media (prefers-reduced-motion:reduce){*,*::before,*::after{transition:none!important;animation:none!important}.ring::after{display:none}}',
    '@media (max-width:520px){.fab{right:16px;bottom:16px}.panel{right:16px;bottom:92px}}'
  ].join('\n');
  root.innerHTML = [
    '<button class="fab" type="button" aria-expanded="false" aria-controls="axis-panel" aria-label="' + esc(t('fabAria')) + '">' + esc(t('fab')) + '</button>',
    '<section class="panel" id="axis-panel" role="dialog" aria-modal="false" aria-labelledby="axis-title" hidden>',
    ' <div class="head"><h2 id="axis-title">' + esc(t('title')) + '</h2><button type="button" class="x" aria-label="' + esc(t('closeAria')) + '">' + esc(t('close')) + '</button></div>',
    ' <form class="ask"><label for="axis-q">' + esc(t('askLabel')) + '</label>',
    '  <div class="row"><input id="axis-q" type="text" autocomplete="off" placeholder="' + esc(t('askPh')) + '">',
    '  <span title="' + esc(t('voiceSoon')) + '"><button type="button" class="voice" disabled aria-disabled="true" aria-label="' + esc(t('voiceAria')) + '">' + esc(t('voice')) + '</button></span>',
    '  <button type="submit" class="primary">' + esc(t('find')) + '</button></div></form>',
    ' <p class="status" role="status" aria-live="polite"></p>',
    ' <p class="note integrity" hidden></p>',
    ' <div class="cands" hidden><h3>' + esc(t('candsH')) + '</h3><ul class="c"></ul></div>',
    ' <div class="preview" hidden><h3>' + esc(t('previewH')) + '</h3><ol></ol><p class="warn" hidden></p>',
    '  <div class="row"><button type="button" class="start primary">' + esc(t('start')) + '</button></div></div>',
    '</section>',
    '<section class="bar" role="region" aria-label="' + esc(t('barAria')) + '" hidden>',
    ' <div class="bar-top"><span class="tier" aria-hidden="true"></span><span class="count"></span>',
    '  <button type="button" class="stop">' + esc(t('stop')) + '</button></div>',
    ' <div class="prog" aria-hidden="true"><i></i></div>',
    ' <p class="text"></p><p class="msg" role="status" aria-live="polite"></p><p class="note integrity" hidden></p><div class="extra"></div>',
    '</section>',
    '<div class="ring" hidden></div><div class="tip" hidden></div>',
    '<div class="dialog" role="alertdialog" aria-modal="false" aria-labelledby="axis-dlg-t" aria-describedby="axis-dlg-d" hidden>',
    ' <h2 id="axis-dlg-t">' + esc(t('dlgTitle')) + '</h2><p id="axis-dlg-d"></p>',
    ' <label><input type="checkbox" class="ack"> <span class="ack-t">' + esc(t('ack')) + '</span></label>',
    ' <div class="row"><button type="button" class="show primary" disabled>' + esc(t('show')) + '</button><button type="button" class="cancel">' + esc(t('cancel')) + '</button></div>',
    ' <p class="small">' + esc(t('dlgSmall')) + '</p>',
    '</div>'
  ].join('\n');
  // 스타일: 만든 스타일시트(adoptedStyleSheets)는 CSP style-src 'unsafe-inline' 없이도 적용된다(측정).
  // 안 되는 환경이면 <style>로(엄격한 CSP에서는 모양 없이 동작만 함)
  (function () {
    try {
      var sh = new CSSStyleSheet();
      sh.replaceSync(CSS);
      root.adoptedStyleSheets = [sh];
      if (root.adoptedStyleSheets.length === 1) return;
    } catch (e) { /* 아래로 */ }
    var st = document.createElement('style');
    st.textContent = CSS;
    root.insertBefore(st, root.firstChild);
  })();
  function $(sel) { return root.querySelector(sel); }
  function $$(sel) { return Array.prototype.slice.call(root.querySelectorAll(sel)); }
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text != null) e.textContent = text;
    return e;
  }

  // ───────────── 안내 중 리스너 (그만하기에서 전부 뗀다) ─────────────
  var L = [], timers = { url: null, raf: null, later: null }, mo = null, hl = { el: null, step: null };
  function on(tg, type, fn, opt) { N.apply(N.listen, tg, [type, fn, opt]); L.push([tg, type, fn, opt]); }
  function offAll() {
    L.forEach(function (x) { N.apply(N.unlisten, x[0], [x[1], x[2], x[3]]); });
    L = [];
    if (mo) { mo.disconnect(); mo = null; }
    clearInterval(timers.url); clearTimeout(timers.later); cancelAnimationFrame(timers.raf);
    timers = { url: null, raf: null, later: null };
  }
  function inWidget(e) { return (e.composedPath ? e.composedPath() : []).indexOf(host) >= 0; }

  function attach() {
    if (L.length) return;
    on(document, 'click', onPageClick, true);
    on(document, 'change', onPageInput, true);
    on(document, 'keydown', onPageKey, true);
    on(window, 'scroll', place, true);
    on(window, 'resize', place);
    var href = location.href;
    timers.url = setInterval(function () { if (location.href !== href) { href = location.href; check('url'); } }, 400);
    mo = new MutationObserver(function (recs) {
      var relevant = recs.some(function (r) { return r.type === 'attributes' || (hl.el && !hl.el.isConnected); });
      if (relevant) later('dom', 300);
    });
    mo.observe(document.body || document.documentElement, { subtree: true, childList: true, attributes: true,
      attributeFilter: ['aria-expanded', 'aria-selected', 'hidden', 'open', 'aria-hidden'] });
  }
  function later(reason, msDelay) {
    clearTimeout(timers.later);
    timers.later = setTimeout(function () { check(reason); }, msDelay);
  }

  // ───────────── 사용자 행동 감지 (위젯은 누르지 않고 듣기만, isTrusted만) ─────────────
  // 페이지 스크립트가 만든 가짜 클릭/입력(el.click(), dispatchEvent)은 진행으로 안 친다(URL/DOM 변화 감시는 그대로)
  function cur() { return S.step; }
  function isHl(tg) { return hl.el && tg && (tg === hl.el || hl.el.contains(tg)); }
  function markFilled() { var st = cur(); if (st) S.filledNow = { pos: S.pos, action_id: st.action_id }; }
  // 테두리를 누르면 그 클릭이 다른 페이지로 넘어가도 '따라 눌렀음'을 서버에 알리도록 짧게 남긴다(서버 맴돌기 감지가 씀:
  // 지도대로 눌렀는데 같은 화면으로 돌아옴). 다음 check가 보내면 지운다
  var DID_KEY = KEY + ':did', DID_TTL_MS = 10000;
  function onPageClick(e) {
    if (!isTrusted(e) || inWidget(e) || S.phase !== 'guide') return;
    var step = cur(), followed = isHl(e.target);
    S.lastDid = followed ? 'followed' : 'other';
    if (followed) store.set(DID_KEY, String(Date.now())).catch(noop);
    if (followed && step && (step.in_place || (!step.dst && S.pos === S.plan.steps.length - 1))) {
      if (!step.dst) return finish('action', null, navTarget(e.target));   // 목표 = 행동 (도착 화면을 지도가 모름): 사용자가 직접 누름
      markFilled();
    }
    later('click', 350);
  }
  function onPageInput(e) {
    var step = cur();
    if (!isTrusted(e) || S.phase !== 'guide' || !step || !isHl(e.target) || (step.kind !== 'type' && step.kind !== 'select')) return;
    if (step.kind === 'select' || (e.target.value || '').trim()) {
      markFilled();
      S.lastDid = 'followed';
      later('input', 100);
    }
  }
  function onPageKey(e) {
    var step = cur();
    if (isTrusted(e) && e.key === 'Enter' && step && step.kind === 'type' && isHl(e.target) && (e.target.value || '').trim()) {
      markFilled();   // Enter로 폼이 바로 제출되면 다음 페이지에서 서버가 이어 감
      S.lastDid = 'followed';
    }
  }

  // ───────────── 진행 판정 (서버 /session/check가 where + 다음 단계 + 재경로를 정함) ─────────────
  // epoch: 그만하기/끝/새 질문/시작/확인 때 올린다. 그 전에 나간 응답은 도착해도 버린다
  // (안 그러면 그만한 안내가 응답 하나로 되살아남).
  var busy = false, again = null, epoch = 0;
  function bump() { epoch++; busy = false; again = null; }
  function check(reason) {
    if (!S.token || ['guide', 'lost', 'pick', 'confirm'].indexOf(S.phase) < 0) return Promise.resolve();
    if (busy) { again = again === 'restart' ? again : reason; return Promise.resolve(); }
    busy = true;
    var my = epoch;
    return doCheck(reason, my).catch(function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      setTier('red', t('noServer', err.message));
      render();
    }).then(function () {
      if (my !== epoch) return;
      busy = false;
      if (again) { var r = again; again = null; return check(r); }
    });
  }
  function doCheck(reason, my) {
    var t0 = performance.now(), sn = snap(), step = cur();   // step = 확인 전 단계(drift 같은 훅이 씀)
    showIntegrity(sn.obs.integrity);
    var body = { snapshot: brief(sn.obs), reason: reason, did: S.lastDid || 'none', filled: S.filledNow,
      restart: reason === 'restart' };
    if (body.did !== 'none') store.remove(DID_KEY).catch(noop);
    var tw = performance.now();
    return sapi('/check', body).then(function (v) {
      if (my !== epoch) return;
      var locMs = performance.now() - tw, w = v.where, did = S.lastDid || 'none', d = v.decision;
      S.lastDid = null; S.filledNow = null;
      apply(v);
      var ev = { expected_state: v.expected_state, observed_state: w.state_id, observed_skeleton: sn.obs.signature.skeleton_hash,
        locate_verdict: w.verdict, locate_score: w.score, tier: w.tier, user_did: did, outcome: 'ok' };
      var note = { plan_step: S.pos, n_steps: S.plan ? S.plan.steps.length : 0, reason: reason, decision: d };
      var lat = { capture_ms: sn.ms, locate_ms: locMs };
      if (d === 'goal') return finish('state', evBody(ev, lat, t0, note, 'goal_reached'));
      if (d === 'lost' || d === 'noroute' || d === 'restart_noroute' || d === 'loop') {
        clearHl();
        S.phase = 'lost';
        setTier('red', d === 'noroute' ? t('noRoute') : d === 'restart_noroute' ? t('restartNoRoute') : d === 'loop' ? t('loop')
          : w.verdict === 'none' ? t('lostNone') : t('lostDiff'));
        post(ev, lat, t0, note, 'fallback');
        render(); if (d !== 'loop') drift('unexpected_state', sn, step, w);
        return;
      }
      if (d === 'replan' || d === 'restart') {
        setTier(w.tier, d === 'replan' ? t('replanned') : t('restarted'));
        ev.action_id = S.plan.steps[0] && S.plan.steps[0].action_id;
        post(ev, lat, t0, note, 'replan'); if (d === 'replan') drift('replan_loop', sn, step, w);
        return showStep(sn, ev, lat, t0, note, true);
      }
      if (['stay', 'advance', 'back'].indexOf(d) < 0) { render(); return; }   // preview/done: 할 일 없음
      setTier(w.tier, d === 'back' ? t('back') : w.tier === 'green' ? t('onTrack') : t('looksDiff'));
      return showStep(sn, ev, lat, t0, note, false);
    });
  }

  // 현재 단계 표시: 확인 전(서버가 locator를 안 줌)이면 확인 창, 슬롯이면 항목 고르기, 아니면 요소 찾아 테두리
  function showStep(sn, ev, lat, t0, note, alreadyLogged) {
    var step = cur();
    note.plan_step = S.pos;
    if (!step) {
      return finish('state', alreadyLogged ? null : evBody(ev, lat, t0, note, 'ok'));
    }
    ev.action_id = step.action_id;
    if (S.phase === 'confirm') {
      clearHl(); render();
      if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
      return;
    }
    var tg = performance.now();
    if (step.locator && step.locator.name_match === 'slot' && !S.picked[step.idx]) {
      var items = slotItems(step.locator, sn.obs, sn.nodes);
      var hint = step.slot_hint && items.filter(function (e) { return e.name.trim() === step.slot_hint; });
      if (hint && hint.length === 1) S.picked[step.idx] = hint[0].name;     // 힌트와 정확히 같은 이름 하나면 그걸로
      else {
        clearHl(); S.phase = 'pick'; S.pickItems = items.map(function (e) { return e.name; }).slice(0, 50);
        render();
        if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
        return;
      }
    }
    var g = ground(step, sn.obs, sn.nodes);
    lat.ground_ms = performance.now() - tg;
    if (g.el && g.el === hl.el && S.phase === 'guide' && note.reason === 'dom') { place(); return; }   // 바뀐 것 없음
    ev.ground_result = g.result; ev.ground_via = g.via;
    S.phase = 'guide';
    if (!g.el) {
      clearHl();
      setTier('red', t('miss'));
      ev.tier = 'red'; drift('locator_miss', sn, step);
    } else highlight(g.el, step);
    render();
    if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
  }

  function evBody(ev, lat, t0, note, outcome) {
    ev.outcome = outcome;
    lat.total_ms = performance.now() - t0;
    ev.latency = {};
    Object.keys(lat).forEach(function (k) { ev.latency[k] = Math.round(lat[k] * 100) / 100; });
    return { step: ev, note: note };
  }
  function post(ev, lat, t0, note, outcome) {
    if (!S.token) return;
    sapi('/event', evBody(ev, lat, t0, note, outcome)).catch(noop);
  }
  // 세션 끝: 마지막 기록을 같이 보내서(순서 보장) 서버가 기록하고 세션을 지운다
  function end(event) {
    if (S.token) sapi('/end', { event: event || null }).catch(noop);
    S.token = null;
    forget();
  }

  // drift 텔레메트리 + 런타임 검증 폴백(R3, docs/pipeline.md). 둘 다 세션 토큰으로 보내고, site/버전/세션은 서버가 정한다.
  // ID/판정만 보내고 질의는 안 보낸다. locator_miss면 /verify에 후보 요소(이름은 숫자 마스킹, 랜드마크는 role만,
  // href는 경로+쿼리(긴 값은 *))를 주고, 서버가 비슷한 요소를 고르면 노란 테두리. 같은 경로 판·단계는 한 번만 묻되,
  // 칠하기 직전에 지금 화면에서 그 요소의 이름/role이 서버가 본 것과 같은지 다시 본다. 비가역/위험/슬롯/확인 전은 서버가 안 줌.
  var driftSeen = {};
  function hrefOf(e) {
    try {
      var u = new URL(e.href);
      return G.axisObserve.mask(u.pathname + u.search.replace(/=([^&]{25,})/g, '=*')).slice(0, 300);
    } catch (x) { return null; }
  }
  function drift(kind, sn, step, w) {
    var tok = S.token, sid = S.sid, my = epoch, rev = S.rev, pos = S.pos;
    if (!tok || (kind === 'locator_miss' && !(step && step.locator))) return;   // navigate 단계는 요소가 없음
    var ev = { kind: kind, state_id: step ? step.src : null, action_id: step ? step.action_id : null };
    function report(x) { api('/telemetry/drift', Object.assign({ token: tok }, ev, x)).catch(noop); }
    if (kind === 'replan_loop') {   // 서버가 경로 판(rev) ≥ 3일 때만 받는다(페이지마다 S가 새로 시작해서 rev로 셈)
      if (rev >= 3 && !driftSeen['loop|' + sid]) { driftSeen['loop|' + sid] = 1; report({}); }
      return;
    }
    if (kind !== 'locator_miss') return report({ verdict: w.verdict, score: w.score });
    var key = sid + '|' + rev + '|' + pos + '|' + step.action_id, p = driftSeen[key];
    if (!p) {
      var fp = (step.locator.frame_path || []).join('>'), mask = G.axisObserve.mask;
      var els = sn.obs.elements.filter(function (e) {   // 서버가 보는 후보만(본문 256 KiB 한도 안에)
        return e && e.name && e.vis.visible !== false && e.vis.ax_included && e.frame_path.join('>') === fp;
      }).slice(0, 800).map(function (e) {
        return { i: e.i, role: e.role, name: mask(e.name).slice(0, 200), region: e.region, href: e.href ? hrefOf(e) : null,
          within: (e.within || []).map(function (l) { return { role: l.role }; }),
          vis: { visible: e.vis.visible, ax_included: e.vis.ax_included }, frame_path: e.frame_path };
      });
      p = driftSeen[key] = api('/verify', { token: tok, action_id: step.action_id, elements: els })
        .then(function (v) {   // 요소 번호는 이 스냅샷 기준이라 그 스냅샷의 노드 + 서버가 본 이름/role을 돌려준다
          report({ verdict: v.verdict, recovered: v.verdict === 'alternative' });
          if (v.verdict !== 'alternative' || !v.version_match) return null;
          return { node: sn.nodes[v.element.i], name: v.element.name, role: v.element.role };
        }, function () { report({ verdict: 'lost', recovered: false }); return null; });
    }
    p.then(function (r) {   // 그사이 세션/경로 판/단계/phase가 바뀌었거나 진짜 요소를 찾았으면 버림
      if (!r || !r.node || !r.node.isConnected || S.sid !== sid || epoch !== my || S.rev !== rev || S.pos !== pos ||
          S.phase !== 'guide' || hl.el || !S.step || S.step.action_id !== step.action_id) return;
      var now = snap(), e = now.obs.elements.filter(function (x) { return x && now.nodes[x.i] === r.node; })[0];
      if (!e || (e.role || null) !== (r.role || null) || G.axisObserve.mask(e.name || '').slice(0, 200) !== r.name) {
        delete driftSeen[key];   // 요소가 바뀌었음(같은 노드에 다른 이름 등): 다음 검사에서 다시 묻는다
        return;
      }
      highlight(r.node, S.step);
      setTier('yellow', t('similar'));
      render();
    });
  }

  var DONE_KEY = KEY + ':done', DONE_TTL_MS = 15000;
  // 누른 요소가 페이지를 옮기면 그 주소(경로만): 링크 href, 제출 버튼이면 폼 action. fetch만 하는 버튼은 null
  function navTarget(tg) {
    try {
      var a = tg.closest('a[href]'), b = !a && tg.closest('button,input[type=submit]');
      var to = a ? a.href : (b && b.form && b.type === 'submit') ? b.form.action : null;
      return to ? new URL(to, location.href).pathname : null;
    } catch (x) { return null; }
  }
  function finish(how, event, navTo) {
    bump();
    clearHl();
    var step = cur();
    S.phase = 'done';
    setTier('green', how === 'action' ? t('doneAction') : t('doneState'));
    if (how === 'action' && step) {
      event = evBody({ action_id: step.action_id, user_did: 'followed', locate_verdict: 'none', tier: 'green' }, {}, performance.now(),
        { plan_step: S.pos, n_steps: S.plan.steps.length, reason: 'click', decision: 'goal_action_clicked' }, 'goal_reached');
      // 마지막 단계가 링크/제출이면 바로 다음 페이지로 넘어가서 이 '안내 끝' 막대가 사라지고 새 페이지 위젯은 닫힌 채로 뜬다
      // (토큰은 end()가 지움). 그 도착 경로에서만 끝 막대를 이어 보여 주도록 짧게 사는 표시를 남긴다(시각 + 경로, 15초)
      if (navTo) store.set(DONE_KEY, Date.now() + ' ' + navTo).catch(noop);
    }
    end(event);
    offAll();
    render();
  }

  function stop(byUser, event) {
    if (!event && byUser && S.plan && S.token) {
      var step = cur();
      event = evBody({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
        { plan_step: S.pos, reason: 'stop', decision: 'stop' }, 'abort');
    }
    end(event);
    bump();
    offAll();
    clearHl();
    var q = S.query;
    S = fresh();
    S.query = q;
    render();
    $('.fab').focus();
  }
  function expired() {   // 서버가 세션을 모름(만료/재시작/위조 토큰): 조용히 접고 다시 묻게
    S.token = null;
    stop(false);
    S.phase = 'panel';
    render();
    setStatus(t('expired'));
  }

  // ───────────── 하이라이트 ─────────────
  function highlight(target, step) {
    var same = hl.el === target;
    hl.el = target; hl.step = step;
    if (!same) { try { target.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (e) { /* old browsers */ } }
    $('.ring').classList.toggle('danger', step.irreversible === 'yes');
    var tip = step.text;
    if (step.kind === 'type' && step.slot) tip += step.slot.placeholder ? t('tipPh', step.slot.placeholder) : '';
    if (step.kind === 'select' && step.slot && step.slot.options) tip += t('tipOpts', step.slot.options.slice(0, 6).join(', '));
    $('.tip').textContent = tip;
    $('.ring').hidden = false; $('.tip').hidden = false;
    place();
    if (S.lat.t_start && !S.lat.highlight_ms) {
      S.lat.highlight_ms = Math.round((performance.now() - S.lat.t_start) * 10) / 10;
      S.lat.first_highlight_ms = Math.round((S.lat.preview_ms + S.lat.highlight_ms) * 10) / 10;
    }
    loop();
  }
  function clearHl() {
    hl.el = null; hl.step = null;
    $('.ring').hidden = true; $('.tip').hidden = true;
    cancelAnimationFrame(timers.raf);
  }
  // 단계 막대가 테두리와 겹치면 막대를 반대쪽(위/아래)으로. 양쪽 다 겹치면(아주 큰 요소, 낮은 창) 아래 그대로
  function dockBar(r) {
    var bar = $('.bar');
    if (bar.hidden) return;
    var m = 16, gap = 12, h = bar.offsetHeight, w = bar.offsetWidth, bl = (innerWidth - w) / 2;
    var y0 = r.top - gap, y1 = r.bottom + gap;
    var across = r.right + gap > bl && r.left - gap < bl + w;
    function hits(top) { return across && y1 > top && y0 < top + h; }
    var want = !hits(innerHeight - m - h) ? 'bottom' : !hits(m) ? 'top' : 'bottom';
    if ((bar.getAttribute('data-dock') || 'bottom') !== want) bar.setAttribute('data-dock', want);
  }
  var lastRect = '';
  function place() {
    if (!hl.el) return;
    if (!hl.el.isConnected) { clearHl(); later('dom', 50); return; }
    var r = hl.el.getBoundingClientRect(), ring = $('.ring'), tip = $('.tip');
    dockBar(r);
    var key = [r.left, r.top, r.width, r.height].join(',');
    // 같은 자리여도 render()가 data-hl-rect를 지웠으면 다시 씀(항목 고르기 뒤 같은 요소로 돌아오면 테두리는 그려졌는데
    // data-hl-rect만 없어서 하네스가 기다리다 timeout, fresh S0 8개)
    if (key === lastRect && !ring.hidden && host.hasAttribute('data-hl-rect')) return;
    lastRect = key;
    var pad = 6;   // 테두리는 요소 바깥에 (요소를 가리지 않음)
    ring.style.left = (r.left - pad) + 'px'; ring.style.top = (r.top - pad) + 'px';
    ring.style.width = (r.width + 2 * pad) + 'px'; ring.style.height = (r.height + 2 * pad) + 'px';
    host.setAttribute('data-hl-rect', [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(','));
    var below = r.bottom + 16 + tip.offsetHeight < innerHeight - 8;
    var tl = Math.max(8, Math.min(r.left - pad, innerWidth - tip.offsetWidth - 8));
    tip.style.left = tl + 'px';
    tip.style.top = (below ? r.bottom + pad + 12 : Math.max(8, r.top - pad - 12 - tip.offsetHeight)) + 'px';
    tip.setAttribute('data-side', below ? 'below' : 'above');   // 말풍선 꼬리 방향/위치 (모양만)
    tip.style.setProperty('--ax', Math.max(12, Math.min(r.left + Math.min(r.width / 2, 28) - tl - 6, tip.offsetWidth - 24)) + 'px');
  }
  function loop() {
    cancelAnimationFrame(timers.raf);
    (function tick() { place(); if (hl.el) timers.raf = requestAnimationFrame(tick); })();
  }

  // ───────────── 무결성(운영자 모드에서 페이지가 내장 함수를 바꿨나) ─────────────
  function showIntegrity(ig) {
    if (!ig) return;
    var state = !ig.ok ? 'polluted' : (ig.polluted && ig.polluted.length ? 'neutralized' : 'ok');
    host.setAttribute('data-integrity', state);
    var msg = state === 'polluted' ? t('polluted') : state === 'neutralized' ? t('neutralized') : '';
    $$('.integrity').forEach(function (n) { n.textContent = msg; n.hidden = !msg; });
  }

  // ───────────── 질문 → 후보 + 경로 미리보기 (서버 세션 만들기) ─────────────
  function ask(q) {
    q = (q || '').trim();
    if (!q) return;
    bump();
    var my = epoch;
    if (S.token) sapi('/end', {}).catch(noop);   // 시작 안 한 이전 질문의 세션
    S = Object.assign(fresh(), { phase: 'panel', query: q });
    S.lat = { t_enter: performance.now() };
    setStatus(t('searching'));
    var sn = snap();
    showIntegrity(sn.obs.integrity);
    return api('/session', { site: cfg.site, query: q, current: brief(sn.obs), client: cfg.client, lang: LANG }).then(function (r) {
      if (my !== epoch) return;
      S.token = r.token; S.sid = r.session_id; S.result = r; S.plan = r.plan; S.rev = r.rev; S.entryUrl = r.entry_url;
      S.lat.server_ms = r.latency_ms.total_ms;
      // 후보는 있는데 여기서 갈 수 있는 것이 하나도 없으면(plan 없음) 빈 상태로 두지 않고 말해 준다(fresh fr14 '문의')
      setStatus(!r.candidates.length ? t('notFound') : r.plan ? '' : t('chooseNoRoute'));
      S.phase = r.plan ? 'preview' : 'panel';
      render();
      S.lat.preview_ms = Math.round((performance.now() - S.lat.t_enter) * 10) / 10;
    }).catch(function (err) { setStatus(t('noServer', err.message)); });
  }
  function choose(i) {
    setStatus(t('routing'));
    var sn = snap(), my = epoch;
    return sapi('/choose', { i: i, current: brief(sn.obs) }).then(function (v) {
      if (my !== epoch) return;
      if (!v.plan || v.chosen !== i) { setStatus(t('chooseNoRoute')); return; }
      S.result.chosen = i; apply(v);
      setStatus(''); render();
    }).catch(function (err) { if (err.status === 401) return expired(); setStatus(t('noServer', err.message)); });
  }
  function start() {
    bump();
    S.phase = 'guide'; S.pos = 0; S.step = S.plan && S.plan.steps[0] || null;
    S.lat.t_start = performance.now();
    setTier('green', '');
    save(); render(); attach();
    return check('start');
  }

  // ───────────── 그리기 ─────────────
  function setStatus(t) { $('.status').textContent = t; }
  function setTier(t, msg) { S.tier = t; S.msg = msg; }
  function render() {
    var p = S.phase, guiding = ['guide', 'confirm', 'pick', 'lost', 'done'].indexOf(p) >= 0;
    $('.panel').hidden = !(p === 'panel' || p === 'preview');
    $('.fab').setAttribute('aria-expanded', String(!$('.panel').hidden));
    $('.fab').hidden = guiding;
    $('.bar').hidden = !guiding;
    var dlgWasHidden = $('.dialog').hidden, key = S.rev + ':' + S.pos;
    $('.dialog').hidden = p !== 'confirm';
    host.setAttribute('data-phase', p);
    host.setAttribute('data-pos', String(S.pos));
    host.setAttribute('data-n', String(S.plan ? S.plan.steps.length : 0));
    host.setAttribute('data-tier', S.tier || '');
    host.setAttribute('data-src0', S.plan && S.plan.steps[0] ? S.plan.steps[0].src : '');
    if (TEST) host.setAttribute('data-session', S.sid || '');
    host.setAttribute('data-listeners', String(L.length));
    host.setAttribute('data-latency', JSON.stringify(S.lat || {}));
    if (hl.el) host.setAttribute('data-hl', '1'); else { host.removeAttribute('data-hl'); host.removeAttribute('data-hl-rect'); }
    renderPanel();
    if (guiding) renderBar();
    if (hl.el && guiding) dockBar(hl.el.getBoundingClientRect());
    // 열려 있는 동안 다시 그리면 체크가 풀려서 같은 단계면 안 그림. 다른 확인 단계로 바뀌었으면(rev/pos) 반드시 새로 그림
    if (p === 'confirm' && (dlgWasHidden || dlgKey !== key)) renderDialog();
    dlgKey = p === 'confirm' ? key : null;
  }
  var dlgKey = null;
  function renderPanel() {
    var r = S.result, cands = $('.cands'), prev = $('.preview');
    cands.hidden = !(r && r.candidates.length);
    prev.hidden = !(S.phase === 'preview' && S.plan);
    if (!cands.hidden) {
      var ul = cands.querySelector('ul');
      ul.textContent = '';
      r.candidates.forEach(function (c, i) {
        var b = el('button', { type: 'button', 'aria-pressed': String(i === r.chosen), 'data-i': String(i) });
        b.appendChild(el('span', {}, c.text));
        b.appendChild(el('span', { class: 'sub' }, c.state_title + ' · ' + (c.reachable ? t('nSteps', c.n_steps) : t('unreachable')) +
          (c.ends_irreversible ? ' · ' + t('irrev') : '')));
        if (!c.reachable) b.disabled = true;
        listen(b, 'click', function () { choose(i); });
        ul.appendChild(el('li')).appendChild(b);
      });
    }
    if (!prev.hidden) {
      var ol = prev.querySelector('ol');
      ol.textContent = '';
      S.plan.steps.forEach(function (s) {
        var li = el('li', {}, s.text);
        if (s.irreversible === 'yes') li.appendChild(el('span', { class: 'badge' }, t('irrev')));
        else if (s.confirm) li.appendChild(el('span', { class: 'badge unk' }, t('needConfirm')));
        else if (s.warning) li.appendChild(el('span', { class: 'badge unk' }, t('unknownResult')));
        if (s.hint) li.appendChild(el('span', { class: 'sub' }, s.hint));
        ol.appendChild(li);
      });
      if (!S.plan.steps.length) ol.appendChild(el('li', {}, t('already')));
      var last = S.plan.steps[S.plan.steps.length - 1], warn = prev.querySelector('.warn');
      warn.hidden = !(last && last.warning);
      warn.textContent = last && last.warning ? t('lastWarn', last.warning) : '';
    }
  }
  function renderBar() {
    var step = cur(), n = S.plan ? S.plan.steps.length : 0, bar = $('.bar'), extra = $('.extra');
    bar.setAttribute('data-t', S.tier || '');
    $('.tier').setAttribute('data-t', S.tier || '');
    $('.count').textContent = S.phase === 'done' ? t('done') : S.phase === 'lost' ? t('lost') : t('stepOf', S.pos + 1, n);
    $('.prog i').style.setProperty('--p', (S.phase === 'done' ? 100 : n ? Math.round(100 * Math.min(S.pos + 1, n) / n) : 0) + '%');
    $('.text').textContent = S.phase === 'done' || S.phase === 'lost' || !step ? '' : step.text + (step.hint ? ' — ' + step.hint : '');
    $('.msg').textContent = (S.tier === 'yellow' ? t('checkPrefix') : '') + (S.msg || '');
    $('.stop').textContent = S.phase === 'done' ? t('closeBar') : t('stop');
    extra.textContent = '';
    if (S.phase === 'pick') renderPick(extra, step);
    if (S.phase === 'lost') {
      var row = extra.appendChild(el('div', { class: 'row' }));
      var again = row.appendChild(el('button', { type: 'button', class: 'restart primary' }, t('restart')));
      listen(again, 'click', restartHere);
      if (S.entryUrl) row.appendChild(el('a', { href: S.entryUrl, class: 'home' }, t('home')));
    }
    var acts = el('div', { class: 'row' });
    if (S.phase === 'guide' && S.tier === 'red' && !hl.el) {
      var b = acts.appendChild(el('button', { type: 'button', class: 'retry' }, t('retry')));
      listen(b, 'click', function () { check('retry'); });
    }
    if (S.phase === 'guide' && step && step.in_place && (step.kind === 'type' || step.kind === 'select')) {
      var d = acts.appendChild(el('button', { type: 'button', class: 'filled' }, t('filled')));
      listen(d, 'click', function () { markFilled(); S.lastDid = 'followed'; check('filled'); });
    }
    if (S.phase === 'guide' || S.phase === 'pick') renderImLost(acts);
    if (acts.children.length) extra.appendChild(acts);
  }
  // 안내 중 "길을 모르겠어요": 지금 화면에서 목표까지 경로를 다시 짠다(서버 restart)
  function renderImLost(row) {
    var b = row.appendChild(el('button', { type: 'button', class: 'imlost', 'aria-label': t('imLostAria') }, t('imLost')));
    listen(b, 'click', restartHere);
  }
  function renderPick(extra, step) {
    extra.appendChild(el('p', { class: 'sub' }, t('pickQ')));
    var f = extra.appendChild(el('input', { type: 'text', class: 'filter', 'aria-label': t('pickFilterAria'), placeholder: t('pickFilterPh') }));
    var box = extra.appendChild(el('div', { class: 'picks', role: 'list' }));
    function fill() {
      var q = f.value.trim().toLowerCase();
      box.textContent = '';
      (S.pickItems || []).filter(function (n) { return !q || n.toLowerCase().indexOf(q) >= 0; }).forEach(function (n) {
        var b = box.appendChild(el('div', { role: 'listitem' })).appendChild(el('button', { type: 'button', class: 'pick' }, n));
        listen(b, 'click', function () {
          S.picked[step.idx] = n; S.phase = 'guide'; S.lastDid = null;
          sapi('/pick', { pos: S.pos, action_id: step.action_id, name: n }).catch(noop);   // 페이지를 옮겨도 기억
          var sn = snap(), t0 = performance.now();
          showStep(sn, { tier: S.tier, locate_verdict: 'same', user_did: 'followed' }, {}, t0,
            { plan_step: S.pos, reason: 'pick', decision: 'pick' }, false);
        });
      });
      if (!box.children.length) box.appendChild(el('p', { class: 'sub' }, t('pickNone')));
    }
    listen(f, 'input', fill);
    fill();
  }
  function renderDialog() {
    var step = cur();
    $('#axis-dlg-t').textContent = step.irreversible === 'yes' ? t('dlgTitle') : t('dlgTitleUnk');
    $('.ack-t').textContent = step.irreversible === 'yes' ? t('ack') : t('ackUnk');
    $('#axis-dlg-d').textContent = (step.hint ? step.hint + '. ' : '') + (step.warning || '') + t('dlgNext', step.text);
    var ack = $('.ack'), show = $('.show');
    ack.checked = false; show.disabled = true;
    setTimeout(function () { ack.focus(); }, 0);
  }
  function restartHere() { clearHl(); return check('restart'); }

  // ───────────── 위젯 자체 버튼 (전부 listen = isTrusted만) ─────────────
  listen($('.fab'), 'click', function () {
    if (S.phase === 'closed') S.phase = 'panel';
    else if (S.phase === 'panel' || S.phase === 'preview') S.phase = 'closed';
    render();
    if (!$('.panel').hidden) $('#axis-q').focus();
  });
  listen($('.x'), 'click', function () { S.phase = 'closed'; render(); $('.fab').focus(); });
  // 제출은 항상 막고(페이지 이동 방지), 바로 앞에 진짜 사용자 입력(입력칸 Enter / 찾기 버튼 클릭)이 있을 때만 묻는다.
  // submit 이벤트 자체는 스크립트의 form.requestSubmit()에서도 isTrusted=true라서(측정, Chromium) 믿지 않는다
  var intent = 0;
  listen($('#axis-q'), 'keydown', function (e) { if (e.key === 'Enter') intent = performance.now(); });
  listen($('.ask button[type=submit]'), 'click', function () { intent = performance.now(); });
  N.apply(N.listen, $('.ask'), ['submit', function (e) {
    e.preventDefault();
    var fresh = intent > 0 && performance.now() - intent < 1000;
    intent = 0;
    if (fresh) ask($('#axis-q').value);
  }]);
  listen($('.start'), 'click', function () { start(); });
  listen($('.stop'), 'click', function () { stop(S.phase !== 'done'); });
  listen($('.ack'), 'change', function () { $('.show').disabled = !$('.ack').checked; });
  listen($('.show'), 'click', confirmStep);
  listen($('.cancel'), 'click', function () {
    var step = cur();
    stop(false, evBody({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
      { plan_step: S.pos, reason: 'confirm', decision: 'user_reject' }, 'user_reject'));
  });
  listen(root, 'keydown', function (e) {
    if (e.key === 'Escape' && !$('.panel').hidden) { S.phase = 'closed'; render(); $('.fab').focus(); }
  });
  // 확인 창 "버튼 위치 보기": 진짜 클릭 + 체크 + 서버가 준 1회용 nonce. 서버가 확인을 기록해야 locator를 준다
  function confirmStep() {
    if (S.phase !== 'confirm' || !$('.ack').checked || !S.nonce) return;
    bump();
    var my = epoch;
    $('.show').disabled = true;
    return sapi('/confirm', { nonce: S.nonce }).then(function (v) {
      if (my !== epoch) return;
      apply(v);
      var sn = snap();
      showStep(sn, { tier: 'green', locate_verdict: 'same', user_did: 'followed', expected_state: cur().src }, {}, performance.now(),
        { plan_step: S.pos, reason: 'confirm', decision: 'confirmed' }, false);
      attach();
    }).catch(function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      setTier('yellow', t('confirmAgain'));   // nonce 만료/불일치: 서버에서 새로 받아 창을 다시 그림
      $('.dialog').hidden = true;
      return check('confirm');
    });
  }

  // ───────────── 시작 ─────────────
  G.__axisWidget = { version: VERSION, config: { server: cfg.server, site: cfg.site, client: cfg.client, lang: LANG } };
  if (TEST) { G.__axisWidget.state = function () { return JSON.parse(JSON.stringify(S)); }; G.__axisWidget.natives = N.how; }
  // 저장된 토큰이 있으면 서버에 지금 상태를 물어 이어 간다. 서버가 모르는 토큰(만료/위조)은 조용히 버림
  function resume(token, didMark) {
    if (!token) return Promise.resolve(render());
    S.token = token;
    return sapi('/state', {}).then(function (v) {
      if (['guide', 'confirm', 'lost'].indexOf(v.phase) < 0) throw new Error('not guiding');
      S.sid = v.session_id; S.query = v.query; S.result = v.result;
      apply(v);
      var age = Date.now() - Number(didMark);
      if (age >= 0 && age < DID_TTL_MS) S.lastDid = 'followed';   // 앞 페이지에서 테두리를 누르고 넘어옴
      render(); attach(); check('load');
    }).catch(function () { S = fresh(); forget(); render(); });
  }
  function resumeDone(mark) {   // 바로 앞 페이지에서 사용자가 마지막 단계를 직접 누르고 넘어옴: 끝 막대만 다시 보여 줌
    store.remove(DONE_KEY).catch(noop);
    var sp = mark.indexOf(' '), age = Date.now() - Number(mark.slice(0, sp));
    if (!(sp > 0 && age >= 0 && age < DONE_TTL_MS && mark.slice(sp + 1) === location.pathname)) return false;
    S.phase = 'done';
    setTier('green', t('doneAction'));
    render();
    return true;
  }
  function mount() {
    document.documentElement.appendChild(host);
    Promise.all([ensureObserver(), store.get(KEY), store.get(DONE_KEY), store.get(DID_KEY)]).then(function (x) {
      showIntegrity(G.axisObserve.integrity ? G.axisObserve.integrity() : null);
      if (typeof x[1] !== 'string' && typeof x[2] === 'string' && resumeDone(x[2])) return;
      return resume(typeof x[1] === 'string' ? x[1] : null, x[3]);
    }).then(function () {
      host.setAttribute('data-ready', '1');
    }, function (err) {
      render(); setStatus(t('noObserver', err.message)); host.setAttribute('data-ready', 'error');
    });
  }
  if (document.body) mount(); else N.apply(N.listen, document, ['DOMContentLoaded', mount]);
})();
