/*
 * AXIS 안내 위젯 v0 (axis-widget/0.1) — 의존성 없음, 빌드 없음, 파일 하나.
 *
 * 넣는 법
 *   운영자: <script src="http://127.0.0.1:8765/widget.js" data-site="mini-admin" async></script>  (메인 월드)
 *   확장:   content script가 globalThis.AXIS_WIDGET_CONFIG = {server, site, client:'extension', transport}를 먼저 둠
 *           (격리 월드. observer.js도 content script로 먼저 들어옴)
 * 일반 <script>와 content script 둘 다에서 돌아야 해서 ES module 문법(import/export)은 안 쓴다.
 *
 * 하는 일: 도움(FAB) → 요청 입력 → 서버 /plan(후보 + 경로) → 미리보기(되돌릴 수 없는 단계 경고) → 안내 시작 →
 *   단계마다 관측기 resolve로 실제 요소를 찾아 테두리 표시. 사용자가 누르면(클릭/입력/URL/DOM 변화) 관측기 스냅샷 →
 *   /where → 다음 단계 / 다시 경로(지도 안 다른 화면) / 신호등 메시지. 되돌릴 수 없는 단계는 확인 창이 먼저.
 *   위젯은 페이지 요소를 절대 대신 누르지 않는다(click()/dispatchEvent/submit 호출 없음).
 * 페이지를 옮겨 다녀도 이어지도록 진행 상태는 sessionStorage('axis-widget:<site>')에 둔다.
 */
(function () {
  'use strict';
  var G = globalThis;
  // 같은 월드에서 두 번, 또는 운영자 <script> + 확장(다른 월드)이 둘 다 넣으면 먼저 붙은 하나만 쓴다
  if (G.__axisWidget || document.querySelector('axis-help')) return;
  var VERSION = 'axis-widget/0.1';

  // ───────────── 설정 ─────────────
  function readConfig() {
    if (G.AXIS_WIDGET_CONFIG) return G.AXIS_WIDGET_CONFIG;
    var s = document.currentScript || document.querySelector('script[src*="widget.js"][data-site]');
    if (!s || !s.getAttribute('data-site')) return null;
    return { server: new URL(s.src, location.href).origin, site: s.getAttribute('data-site'), client: 'widget' };
  }
  var cfg = readConfig();
  if (!cfg) return;
  var send = cfg.transport || function (path, body) {
    return fetch(cfg.server + path, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body), keepalive: path === '/event' }).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || r.status); return j; });
    });
  };
  var TIMEOUT_MS = 8000;
  function api(path, body) {   // 서버가 멈춰도 안내가 영원히 '확인 중'에 걸리지 않게
    return Promise.race([send(path, body), new Promise(function (_, rej) {
      setTimeout(function () { rej(new Error('응답 시간 초과')); }, TIMEOUT_MS);
    })]);
  }
  var KEY = 'axis-widget:' + cfg.site;

  // ───────────── 상태 (sessionStorage에 저장되는 부분) ─────────────
  var S = load() || fresh();
  function fresh() {
    return { v: 1, phase: 'closed', query: '', sid: null, result: null, plan: null, pos: 0, filled: {}, picked: {},
      confirmed: {}, tier: null, msg: '', lastDid: null, lat: {}, entryUrl: null };
  }
  function load() { try { return JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) { return null; } }
  function save() { try { sessionStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* 저장 못 해도 이 페이지 안에서는 동작 */ } }
  function forget() { try { sessionStorage.removeItem(KEY); } catch (e) { /* ignore */ } }

  // ───────────── 관측기 ─────────────
  function ensureObserver() {
    if (G.axisObserve) return Promise.resolve();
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
      var cs = loc.css ? document.querySelectorAll(loc.css) : [];
      if (cs.length === 1) return { el: cs[0], result: 'fuzzy', via: 'css' };
    } catch (x) { /* bad css */ }
    try {
      var x = loc.xpath && document.evaluate(loc.xpath, document, null, 9, null).singleNodeValue;
      if (x) return { el: x, result: 'fuzzy', via: 'xpath' };
    } catch (x2) { /* bad xpath */ }
    return { el: null, result: 'miss', via: null };
  }

  // ───────────── UI (Shadow DOM, <html> 바로 아래에 붙여서 관측기(body만 봄)에 안 잡힘) ─────────────
  var host = document.createElement('axis-help');
  host.setAttribute('style', 'all: initial !important; display: block !important;');
  var root = host.attachShadow({ mode: 'open' });
  root.innerHTML = [
    '<style>',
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
    '@media (prefers-reduced-motion:reduce){.ring,.prog i,button{transition:none}.ring::after{animation:none;display:none}}',
    '@media (max-width:520px){.fab{right:16px;bottom:16px}.panel{right:16px;bottom:92px}}',
    '</style>',
    '<button class="fab" type="button" aria-expanded="false" aria-controls="axis-panel" aria-label="도움: 길 안내 열기">도움</button>',
    '<section class="panel" id="axis-panel" role="dialog" aria-modal="false" aria-labelledby="axis-title" hidden>',
    ' <div class="head"><h2 id="axis-title">무엇을 하고 싶으세요?</h2><button type="button" class="x" aria-label="안내 창 닫기">닫기</button></div>',
    ' <form class="ask"><label for="axis-q">하고 싶은 일을 적고 Enter를 누르세요</label>',
    '  <div class="row"><input id="axis-q" type="text" autocomplete="off" placeholder="예: 주문 취소하고 싶어">',
    '  <span title="준비 중"><button type="button" class="voice" disabled aria-disabled="true" aria-label="음성 입력 (준비 중)">음성</button></span>',
    '  <button type="submit" class="primary">찾기</button></div></form>',
    ' <p class="status" role="status" aria-live="polite"></p>',
    ' <p class="note integrity" hidden></p>',
    ' <div class="cands" hidden><h3>이런 일을 찾았어요</h3><ul class="c"></ul></div>',
    ' <div class="preview" hidden><h3>가는 길 미리보기</h3><ol></ol><p class="warn" hidden></p>',
    '  <div class="row"><button type="button" class="start primary">안내 시작</button></div></div>',
    '</section>',
    '<section class="bar" role="region" aria-label="AXIS 단계 안내" hidden>',
    ' <div class="bar-top"><span class="tier" aria-hidden="true"></span><span class="count"></span>',
    '  <button type="button" class="stop">그만하기</button></div>',
    ' <div class="prog" aria-hidden="true"><i></i></div>',
    ' <p class="text"></p><p class="msg" role="status" aria-live="polite"></p><p class="note integrity" hidden></p><div class="extra"></div>',
    '</section>',
    '<div class="ring" hidden></div><div class="tip" hidden></div>',
    '<div class="dialog" role="alertdialog" aria-modal="false" aria-labelledby="axis-dlg-t" aria-describedby="axis-dlg-d" hidden>',
    ' <h2 id="axis-dlg-t">되돌릴 수 없는 단계예요</h2><p id="axis-dlg-d"></p>',
    ' <label><input type="checkbox" class="ack"> 되돌릴 수 없다는 걸 이해했어요</label>',
    ' <div class="row"><button type="button" class="show primary" disabled>버튼 위치 보기</button><button type="button" class="cancel">그만두기</button></div>',
    ' <p class="small">위젯은 버튼을 대신 누르지 않아요. 누를지는 직접 정하세요.</p>',
    '</div>'
  ].join('\n');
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
  function on(t, type, fn, opt) { t.addEventListener(type, fn, opt); L.push([t, type, fn, opt]); }
  function offAll() {
    L.forEach(function (x) { x[0].removeEventListener(x[1], x[2], x[3]); });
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

  // ───────────── 사용자 행동 감지 (위젯은 누르지 않고 듣기만) ─────────────
  function cur() { return S.plan && S.plan.steps[S.pos]; }
  function isHl(t) { return hl.el && t && (t === hl.el || hl.el.contains(t)); }
  function onPageClick(e) {
    if (inWidget(e) || S.phase !== 'guide') return;
    var step = cur(), followed = isHl(e.target);
    S.lastDid = followed ? 'followed' : 'other';
    if (followed && step && (step.in_place || (!step.dst && S.pos === S.plan.steps.length - 1))) {
      if (!step.dst) { save(); return finish('action'); }       // 목표 = 행동 (도착 화면을 지도가 모름): 사용자가 직접 누름
      S.filled[S.pos] = true;
    }
    save();
    later('click', 350);
  }
  function onPageInput(e) {
    var step = cur();
    if (S.phase !== 'guide' || !step || !isHl(e.target) || (step.kind !== 'type' && step.kind !== 'select')) return;
    if (step.kind === 'select' || (e.target.value || '').trim()) {
      S.filled[S.pos] = true;
      S.lastDid = 'followed';
      save();
      later('input', 100);
    }
  }
  function onPageKey(e) {
    var step = cur();
    if (e.key === 'Enter' && step && step.kind === 'type' && isHl(e.target) && (e.target.value || '').trim()) {
      S.filled[S.pos] = true;   // Enter로 폼이 바로 제출되면 다음 페이지에서 이어짐
      S.lastDid = 'followed';
      save();
    }
  }

  // ───────────── 진행 판정 ─────────────
  // w = /where 결과. 다음 위치를 정한다(순수 함수).
  function decide(plan, pos, w, filled) {
    var steps = plan.steps, n = steps.length, sid = w.state_id, j;
    if (!sid || w.verdict === 'none' || w.verdict === 'different') return { kind: 'lost' };
    if (plan.goal.state_id && sid === plan.goal_state) return { kind: 'goal' };
    if (pos < n && sid === steps[pos].src) {
      if (steps[pos].in_place && filled[pos]) return pos + 1 < n ? { kind: 'advance', pos: pos + 1 } : { kind: 'goal' };
      return { kind: 'stay', pos: pos };
    }
    for (j = pos + 1; j < n; j++) if (steps[j].src === sid) return { kind: 'advance', pos: j };
    for (j = 0; j < pos; j++) if (steps[j].src === sid) return { kind: 'back', pos: j };   // 그 화면의 첫 단계부터(입력칸 먼저)
    return { kind: 'replan' };
  }

  // epoch: 그만하기/끝/새 질문/시작 때 올린다. 그 전에 나간 /where·/replan 응답은 도착해도 버린다
  // (안 그러면 그만한 안내가 응답 하나로 되살아나 sessionStorage에 다시 저장됨).
  var busy = false, again = null, epoch = 0;
  function bump() { epoch++; busy = false; again = null; }
  function check(reason) {
    if (!S.plan || ['guide', 'lost', 'pick', 'confirm'].indexOf(S.phase) < 0) return Promise.resolve();
    if (busy) { again = reason; return Promise.resolve(); }
    busy = true;
    var my = epoch;
    return doCheck(reason, my).catch(function (err) {
      if (my !== epoch) return;
      setTier('red', '서버와 연결이 안 돼요: ' + err.message);
      render();
    }).then(function () {
      if (my !== epoch) return;
      busy = false;
      if (again) { var r = again; again = null; return check(r); }
    });
  }
  function doCheck(reason, my) {
    var t0 = performance.now(), sn = snap(), step = cur();
    showIntegrity(sn.obs.integrity);
    var expected = step ? step.src : S.plan.goal_state;
    var tw = performance.now();
    return api('/where', { site: cfg.site, snapshot: brief(sn.obs), expected_state: expected }).then(function (w) {
      if (my !== epoch) return;
      var locMs = performance.now() - tw, d = decide(S.plan, S.pos, w, S.filled), did = S.lastDid || 'none';
      S.lastDid = null;
      var ev = { expected_state: expected, observed_state: w.state_id, observed_skeleton: sn.obs.signature.skeleton_hash,
        locate_verdict: w.verdict, locate_score: w.score, tier: w.tier, user_did: did, outcome: 'ok' };
      var note = { plan_step: S.pos, n_steps: S.plan.steps.length, reason: reason, decision: d.kind };
      var lat = { capture_ms: sn.ms, locate_ms: locMs };
      if (d.kind === 'goal') { post(ev, lat, t0, note, 'goal_reached'); return finish('state'); }
      if (d.kind === 'lost') {
        clearHl();
        S.phase = 'lost';
        setTier('red', w.verdict === 'none' ? '지도에 없는 화면이에요. 여기서 다시 찾거나 시작 화면으로 가세요.'
          : '예상한 화면과 많이 달라요. 여기서 다시 찾거나 시작 화면으로 가세요.');
        post(ev, lat, t0, note, 'fallback');
        save(); render(); drift('unexpected_state', sn, step, w);
        return;
      }
      if (d.kind === 'replan') {
        var tr = performance.now();
        return api('/replan', { site: cfg.site, session_id: S.sid, current: brief(sn.obs), goal: S.plan.goal }).then(function (r) {
          if (my !== epoch) return;
          lat.plan_ms = performance.now() - tr;
          if (!r.plan) {
            clearHl(); S.phase = 'lost';
            setTier('red', '여기서 목표로 가는 길이 지도에 없어요.');
            post(ev, lat, t0, note, 'fallback'); save(); render();
            return;
          }
          S.plan = r.plan; S.pos = 0; S.filled = {}; S.picked = {}; S.confirmed = {};
          S.phase = 'guide';
          setTier(w.tier, '다른 화면으로 오셨네요. 여기서 가는 길을 다시 찾았어요.');
          ev.action_id = r.plan.steps[0] && r.plan.steps[0].action_id;
          post(ev, lat, t0, note, 'replan'); drift('replan_loop', sn, step, w);
          return showStep(sn, ev, lat, t0, note, true);
        });
      }
      S.pos = d.pos;
      S.phase = 'guide';
      setTier(w.tier, d.kind === 'back' ? '앞 단계 화면으로 돌아오셨어요. 여기서 이어서 안내할게요.'
        : w.tier === 'green' ? '잘 가고 있어요.' : '화면이 조금 달라 보여요. 확인해 주세요.');
      return showStep(sn, ev, lat, t0, note, false);
    });
  }

  // 현재 단계 표시: 되돌릴 수 없으면 확인 창 먼저, 슬롯이면 항목 고르기, 아니면 요소 찾아 테두리
  function showStep(sn, ev, lat, t0, note, alreadyLogged) {
    var step = cur();
    note.plan_step = S.pos;
    if (!step) { if (!alreadyLogged) post(ev, lat, t0, note, 'ok'); return finish('state'); }
    ev.action_id = step.action_id;
    if (step.confirm && !S.confirmed[S.pos]) {
      clearHl(); S.phase = 'confirm'; save(); render();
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
        save(); render();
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
      setTier('red', '이 화면에서 안내할 요소를 찾지 못했어요. 화면을 확인하고 "다시 확인"을 눌러 주세요.');
      ev.tier = 'red'; drift('locator_miss', sn, step);
    } else highlight(g.el, step);
    save(); render();
    if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
  }

  function post(ev, lat, t0, note, outcome) {
    if (!S.sid) return;
    ev.outcome = outcome;
    lat.total_ms = performance.now() - t0;
    ev.latency = {};
    Object.keys(lat).forEach(function (k) { ev.latency[k] = Math.round(lat[k] * 100) / 100; });
    api('/event', { session_id: S.sid, step: ev, note: note }).catch(function () { /* 기록 실패는 안내를 막지 않음 */ });
  }

  // drift 텔레메트리 + 런타임 검증 폴백(R3, docs/pipeline.md). ID/판정만 보내고 질의는 안 보낸다.
  // locator_miss면 /verify에 관측기 요소(이름은 숫자 마스킹, href는 경로만)를 주고, 서버가 비슷한 요소를 고르면 노란 테두리.
  // 같은 안내·단계는 한 번만 묻고 결과를 재사용한다(검사마다 요청/이벤트가 쌓이지 않게). 비가역/위험/슬롯은 서버가 lost.
  var driftSeen = {};
  function drift(kind, sn, step, w) {
    var vid = S.result && S.result.version_id, plan = S.plan, pos = S.pos;
    if (!vid || (kind === 'locator_miss' && !step.locator)) return;     // navigate 단계는 요소가 없음
    var ev = { site: cfg.site, version_id: vid, kind: kind, session_id: S.sid || null,
      state_id: step ? step.src : S.plan.goal_state, action_id: step ? step.action_id : null };
    function report(x) { api('/telemetry/drift', Object.assign(ev, x)).catch(function () { /* 기록 실패는 안내를 막지 않음 */ }); }
    if (kind === 'replan_loop') { S.nReplan = (S.nReplan || 0) + 1; if (S.nReplan === 3) report({ replans: 3 }); return; }
    if (kind !== 'locator_miss') return report({ verdict: w.verdict, score: w.score });
    var key = S.sid + '|' + pos + '|' + step.action_id, p = driftSeen[key];
    if (!p) {
      var els = sn.obs.elements.filter(Boolean).map(function (e) {
        var h = null;
        try { h = e.href ? new URL(e.href).pathname : null; } catch (x) { /* bad href */ }
        return { i: e.i, role: e.role, name: G.axisObserve.mask(e.name || '').slice(0, 200), within: e.within,
          region: e.region, href: h, vis: e.vis, frame_path: e.frame_path };
      });
      p = driftSeen[key] = api('/verify', { site: cfg.site, version_id: vid, action_id: step.action_id, elements: els })
        .then(function (v) {   // 요소 번호는 이 스냅샷 기준이라 노드 목록을 같이 둔다
          report({ verdict: v.verdict, recovered: v.verdict === 'alternative' });
          return v.verdict === 'alternative' && v.version_match ? sn.nodes[v.element.i] : null;
        }, function () { report({ verdict: 'lost', recovered: false }); return null; });
    }
    p.then(function (node) {   // 그사이 안내/단계/화면이 바뀌었거나 진짜 요소를 찾았으면 버림
      if (!node || !node.isConnected || S.plan !== plan || S.pos !== pos || S.phase !== 'guide' || hl.el) return;
      highlight(node, step);
      setTier('yellow', '지도와 이름이 조금 달라요. 비슷한 요소를 표시했어요. 맞는지 확인하고 누르세요.');
      save(); render();
    });
  }

  function finish(how) {
    bump();
    clearHl();
    var step = cur();
    S.phase = 'done';
    setTier('green', how === 'action' ? '직접 누르셨어요. 결과는 사이트 화면에서 확인하세요. 안내를 마칩니다.'
      : '도착했어요! 안내를 마칩니다.');
    if (how === 'action' && step) {
      post({ action_id: step.action_id, user_did: 'followed', locate_verdict: 'none', tier: 'green' }, {}, performance.now(),
        { plan_step: S.pos, n_steps: S.plan.steps.length, reason: 'click', decision: 'goal_action_clicked' }, 'goal_reached');
    }
    offAll();
    forget();
    render();
  }

  function stop(byUser) {
    if (S.sid && byUser && S.plan) {
      var step = cur();
      post({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
        { plan_step: S.pos, reason: 'stop', decision: 'stop' }, 'abort');
    }
    bump();
    offAll();
    clearHl();
    forget();
    var q = S.query;
    S = fresh();
    S.query = q;
    render();
    $('.fab').focus();
  }

  // ───────────── 하이라이트 ─────────────
  function highlight(target, step) {
    var same = hl.el === target;
    hl.el = target; hl.step = step;
    if (!same) { try { target.scrollIntoView({ block: 'center', inline: 'nearest' }); } catch (e) { /* old browsers */ } }
    $('.ring').classList.toggle('danger', step.irreversible === 'yes');
    var tip = step.text;
    if (step.kind === 'type' && step.slot) tip += step.slot.placeholder ? ' (입력칸 안내 문구: "' + step.slot.placeholder + '")' : '';
    if (step.kind === 'select' && step.slot && step.slot.options) tip += ' (고를 수 있는 값: ' + step.slot.options.slice(0, 6).join(', ') + ')';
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
  var lastRect = '';
  function place() {
    if (!hl.el) return;
    if (!hl.el.isConnected) { clearHl(); later('dom', 50); return; }
    var r = hl.el.getBoundingClientRect(), ring = $('.ring'), tip = $('.tip');
    var key = [r.left, r.top, r.width, r.height].join(',');
    if (key === lastRect && !ring.hidden) return;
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
    var msg = state === 'polluted' ? '주의: 이 페이지가 브라우저 기본 기능을 바꿔 놓아서 안내가 틀릴 수 있어요.'
      : state === 'neutralized' ? '참고: 이 페이지가 브라우저 기본 기능 일부를 바꿨지만, 영향을 받지 않게 우회했어요.' : '';
    $$('.integrity').forEach(function (n) { n.textContent = msg; n.hidden = !msg; });
  }

  // ───────────── 질문 → 후보 + 경로 미리보기 ─────────────
  function ask(q) {
    q = (q || '').trim();
    if (!q) return;
    bump();
    var my = epoch;
    S = Object.assign(fresh(), { phase: 'panel', query: q });
    S.lat = { t_enter: performance.now() };
    setStatus('찾는 중…');
    var sn = snap();
    showIntegrity(sn.obs.integrity);
    return api('/plan', { site: cfg.site, query: q, current: brief(sn.obs), client: cfg.client }).then(function (r) {
      if (my !== epoch) return;
      delete r.current;          // 관측 URL(쿼리 포함)은 저장하지 않음
      S.sid = r.session_id; S.result = r; S.plan = r.plan; S.entryUrl = r.entry_url;
      S.lat.server_ms = r.latency_ms.total_ms;
      setStatus(r.candidates.length ? '' : '이 사이트 지도에서 찾지 못했어요. 다른 말로 적어 보세요.');
      S.phase = r.plan ? 'preview' : 'panel';
      render();
      S.lat.preview_ms = Math.round((performance.now() - S.lat.t_enter) * 10) / 10;
      save();
    }).catch(function (err) { setStatus('서버와 연결이 안 돼요: ' + err.message); });
  }
  function choose(i) {
    var c = S.result.candidates[i];
    setStatus('경로 찾는 중…');
    var sn = snap();
    return api('/replan', { site: cfg.site, session_id: S.sid, current: brief(sn.obs), goal: c.goal }).then(function (r) {
      if (!r.plan) { setStatus('여기서는 그 일로 가는 길이 지도에 없어요.'); return; }
      S.result.chosen = i; S.plan = r.plan; S.phase = 'preview';
      setStatus(''); save(); render();
    });
  }
  function start() {
    bump();
    S.phase = 'guide'; S.pos = 0;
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
    var dlgWasHidden = $('.dialog').hidden;
    $('.dialog').hidden = p !== 'confirm';
    host.setAttribute('data-phase', p);
    host.setAttribute('data-pos', String(S.pos));
    host.setAttribute('data-n', String(S.plan ? S.plan.steps.length : 0));
    host.setAttribute('data-tier', S.tier || '');
    host.setAttribute('data-src0', S.plan && S.plan.steps[0] ? S.plan.steps[0].src : '');
    host.setAttribute('data-session', S.sid || '');
    host.setAttribute('data-listeners', String(L.length));
    host.setAttribute('data-latency', JSON.stringify(S.lat || {}));
    if (hl.el) host.setAttribute('data-hl', '1'); else { host.removeAttribute('data-hl'); host.removeAttribute('data-hl-rect'); }
    renderPanel();
    if (guiding) renderBar();
    if (p === 'confirm' && dlgWasHidden) renderDialog();   // 열려 있는 동안 다시 그리면 체크가 풀림
  }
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
        b.appendChild(el('span', { class: 'sub' }, c.state_title + ' · ' + (c.reachable ? c.n_steps + '단계' : '여기서 갈 수 없음') +
          (c.ends_irreversible ? ' · 되돌릴 수 없음' : '')));
        if (!c.reachable) b.disabled = true;
        b.addEventListener('click', function () { choose(i); });
        ul.appendChild(el('li')).appendChild(b);
      });
    }
    if (!prev.hidden) {
      var ol = prev.querySelector('ol');
      ol.textContent = '';
      S.plan.steps.forEach(function (s) {
        var li = el('li', {}, s.text);
        if (s.irreversible === 'yes') li.appendChild(el('span', { class: 'badge' }, '되돌릴 수 없음'));
        else if (s.confirm) li.appendChild(el('span', { class: 'badge unk' }, '확인 필요'));
        else if (s.warning) li.appendChild(el('span', { class: 'badge unk' }, '결과 모름'));
        if (s.hint) li.appendChild(el('span', { class: 'sub' }, s.hint));
        ol.appendChild(li);
      });
      if (!S.plan.steps.length) ol.appendChild(el('li', {}, '이미 그 화면에 있어요.'));
      var last = S.plan.steps[S.plan.steps.length - 1], warn = prev.querySelector('.warn');
      warn.hidden = !(last && last.warning);
      warn.textContent = last && last.warning ? '마지막 단계 주의: ' + last.warning + ' 그 단계에서는 확인을 먼저 받고, 버튼은 직접 누르셔야 해요.' : '';
    }
  }
  function renderBar() {
    var step = cur(), n = S.plan ? S.plan.steps.length : 0, bar = $('.bar'), extra = $('.extra');
    bar.setAttribute('data-t', S.tier || '');
    $('.tier').setAttribute('data-t', S.tier || '');
    $('.count').textContent = S.phase === 'done' ? '안내 끝' : S.phase === 'lost' ? '길을 잃었어요' : '단계 ' + (S.pos + 1) + ' / ' + n;
    $('.prog i').style.setProperty('--p', (S.phase === 'done' ? 100 : n ? Math.round(100 * Math.min(S.pos + 1, n) / n) : 0) + '%');
    $('.text').textContent = S.phase === 'done' || S.phase === 'lost' || !step ? '' : step.text + (step.hint ? ' — ' + step.hint : '');
    $('.msg').textContent = (S.tier === 'yellow' ? '확인해 주세요: ' : '') + (S.msg || '');
    $('.stop').textContent = S.phase === 'done' ? '닫기' : '그만하기';
    extra.textContent = '';
    if (S.phase === 'pick') renderPick(extra, step);
    if (S.phase === 'lost') {
      var row = extra.appendChild(el('div', { class: 'row' }));
      var again = row.appendChild(el('button', { type: 'button', class: 'restart primary' }, '여기서 다시 찾기'));
      again.addEventListener('click', restartHere);
      if (S.entryUrl) row.appendChild(el('a', { href: S.entryUrl, class: 'home' }, '시작 화면으로 가기'));
    }
    if (S.phase === 'guide' && S.tier === 'red' && !hl.el) {
      var b = extra.appendChild(el('button', { type: 'button', class: 'retry' }, '다시 확인'));
      b.addEventListener('click', function () { check('retry'); });
    }
    if (S.phase === 'guide' && step && step.in_place && (step.kind === 'type' || step.kind === 'select')) {
      var d = extra.appendChild(el('button', { type: 'button', class: 'filled' }, '입력을 마쳤어요'));
      d.addEventListener('click', function () { S.filled[S.pos] = true; S.lastDid = 'followed'; save(); check('filled'); });
    }
  }
  function renderPick(extra, step) {
    extra.appendChild(el('p', { class: 'sub' }, '어느 항목인가요? 이름을 눌러 고르면 그 줄을 표시해 드려요.'));
    var f = extra.appendChild(el('input', { type: 'text', class: 'filter', 'aria-label': '항목 이름으로 찾기', placeholder: '이름으로 찾기' }));
    var box = extra.appendChild(el('div', { class: 'picks', role: 'list' }));
    function fill() {
      var q = f.value.trim().toLowerCase();
      box.textContent = '';
      (S.pickItems || []).filter(function (n) { return !q || n.toLowerCase().indexOf(q) >= 0; }).forEach(function (n) {
        var b = box.appendChild(el('div', { role: 'listitem' })).appendChild(el('button', { type: 'button', class: 'pick' }, n));
        b.addEventListener('click', function () {
          S.picked[step.idx] = n; S.phase = 'guide'; S.lastDid = null; save();
          var sn = snap(), t0 = performance.now();
          showStep(sn, { tier: S.tier, locate_verdict: 'same', user_did: 'followed' }, {}, t0,
            { plan_step: S.pos, reason: 'pick', decision: 'pick' }, false);
        });
      });
      if (!box.children.length) box.appendChild(el('p', { class: 'sub' }, '맞는 항목이 없어요.'));
    }
    f.addEventListener('input', fill);
    fill();
  }
  function renderDialog() {
    var step = cur();
    $('#axis-dlg-t').textContent = step.irreversible === 'yes' ? '되돌릴 수 없는 단계예요' : '결과를 되돌리지 못할 수도 있는 단계예요';
    $('#axis-dlg-d').textContent = (step.hint ? step.hint + '. ' : '') + (step.warning || '') + ' (다음 단계: ' + step.text + ')';
    var ack = $('.ack'), show = $('.show');
    ack.checked = false; show.disabled = true;
    setTimeout(function () { ack.focus(); }, 0);
  }
  function restartHere() {
    var sn = snap();
    return api('/replan', { site: cfg.site, session_id: S.sid, current: brief(sn.obs), goal: S.plan.goal }).then(function (r) {
      S.entryUrl = r.entry_url || S.entryUrl;
      if (!r.plan || r.from_entry) {
        setTier('red', '이 화면은 지도에 없어서 여기서는 길을 못 찾아요. "시작 화면으로 가기"를 눌러 주세요.');
        render(); return;
      }
      S.plan = r.plan; S.pos = 0; S.filled = {}; S.picked = {}; S.confirmed = {}; S.phase = 'guide';
      save(); return check('restart');
    });
  }

  // ───────────── 위젯 자체 버튼 ─────────────
  $('.fab').addEventListener('click', function () {
    if (S.phase === 'closed') S.phase = 'panel';
    else if (S.phase === 'panel' || S.phase === 'preview') S.phase = 'closed';
    render();
    if (!$('.panel').hidden) $('#axis-q').focus();
  });
  $('.x').addEventListener('click', function () { S.phase = 'closed'; render(); $('.fab').focus(); });
  $('.ask').addEventListener('submit', function (e) { e.preventDefault(); ask($('#axis-q').value); });
  $('.start').addEventListener('click', function () { start(); });
  $('.stop').addEventListener('click', function () { stop(S.phase !== 'done'); });
  $('.ack').addEventListener('change', function () { $('.show').disabled = !$('.ack').checked; });
  $('.show').addEventListener('click', function () {
    S.confirmed[S.pos] = true; S.phase = 'guide'; save();
    var sn = snap();
    showStep(sn, { tier: 'green', locate_verdict: 'same', user_did: 'followed', expected_state: cur().src }, {}, performance.now(),
      { plan_step: S.pos, reason: 'confirm', decision: 'confirmed' }, false);
    attach();
  });
  $('.cancel').addEventListener('click', function () {
    var step = cur();
    post({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
      { plan_step: S.pos, reason: 'confirm', decision: 'user_reject' }, 'user_reject');
    S.sid = null; stop(false);
  });
  root.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !$('.panel').hidden) { S.phase = 'closed'; render(); $('.fab').focus(); }
  });

  // ───────────── 시작 ─────────────
  G.__axisWidget = { version: VERSION, config: { server: cfg.server, site: cfg.site, client: cfg.client },
    state: function () { return JSON.parse(JSON.stringify(S)); }, stop: function () { stop(true); }, decide: decide };
  function mount() {
    document.documentElement.appendChild(host);
    ensureObserver().then(function () {
      showIntegrity(G.axisObserve.integrity ? G.axisObserve.integrity() : null);
      if (['guide', 'pick', 'confirm', 'lost'].indexOf(S.phase) >= 0 && S.plan) {
        if (S.phase !== 'confirm') S.phase = 'guide';
        render(); attach(); check('load');
      } else {
        S = fresh();             // 안내 중이 아니면 새 페이지에서는 닫힌 상태로 시작(지난 미리보기는 버림)
        forget();
        render();
      }
      host.setAttribute('data-ready', '1');
    }).catch(function (err) {
      render(); setStatus('관측기를 못 불러왔어요: ' + err.message); host.setAttribute('data-ready', 'error');
    });
  }
  if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
})();
