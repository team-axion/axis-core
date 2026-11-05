"""wait-for-stability v0.1: DOM 변이 + 네트워크 조용함, 둘 다 상한 있음.

v0(observer/stability.py QUIET_JS + 진행 중 요청 0)는 캐러셀/시계/롱폴링 페이지에서 늘 상한(8 s)에 걸렸다
(konkuk 빌드 383 s, 보정 보고서 F6). v0.1은 "계속 바뀌는 곳"을 무시한다.

DOM 쪽 (SETTLE_JS, 페이지 안):
  - aria-live/marquee/timer/log/status, aria-roledescription=carousel 안 변이는 처음부터 무시.
  - 같은 요소(또는 그 부모)의 속성/글자만 바뀌는 변이가 3번 쌓이고 첫 번째와 300 ms 이상 떨어져 있으면 그 요소를
    "도는 영역"(noisy)으로 보고 그 안 변이를 무시한다(슬라이드 class 토글, transform, 시계 글자). 마운트 때 한꺼번에
    속성을 여러 번 바꾸는 경우(프레임워크 렌더)는 300 ms 조건으로 거른다. 자식 요소가 붙는 변이(목록 렌더)는 이 판정에 안 쓴다.
    후손 300개 넘는 요소, body/html은 noisy로 안 본다(앱 전체를 무시하지 않게).
  - 찾은 noisy 영역의 css는 돌려주고, 빌더가 같은 경로(path)를 다시 열 때 처음부터 무시한다(known).
네트워크 쪽 (Tracker, Python):
  - xhr/fetch/other가 LONG_MS 넘게 안 끝나면 롱폴링(또는 스트림)으로 보고 그 path를 무시한다(그 뒤 같은 path 요청도).
    이미지/스크립트/스타일/폰트/문서는 화면에 영향이 있어서 끝까지 기다린다(상한까지). media는 처음부터 뺀다.
  - 한 번의 대기 안에서 같은 path 요청이 POLL_N번 넘게 시작되면 폴링으로 보고 무시한다.
  - eventsource/websocket은 v0처럼 처음부터 뺀다.
"""
from __future__ import annotations

LONG_MS = 2500      # 이보다 오래 열린 xhr/fetch = 롱폴링 (보통 API 응답은 이보다 짧다는 가정, 실측 아님)
POLL_N = 4          # 한 번 대기 안에서 같은 path가 이만큼 넘게 시작되면 폴링
LONG_TYPES = ("xhr", "fetch", "other")
MAX_NOISY_DESC = 300
KNOWN_PER_PATH = 10

SETTLE_JS = """([quietMs, maxMs, known, maxDesc]) => new Promise((resolve) => {
  const t0 = performance.now();
  let last = t0, n = 0, ign = 0;
  const per = new Map(), noisy = new Set();
  for (const sel of known || []) { try { document.querySelectorAll(sel).forEach((e) => noisy.add(e)); } catch (e) { /* bad css */ } }
  const LIVE = '[aria-live=polite],[aria-live=assertive],[role=marquee],[role=timer],[role=log],[role=status],[aria-roledescription*=carousel i]';
  const under = (e) => { for (let x = e; x; x = x.parentNode || x.host) if (noisy.has(x)) return true; return false; };
  const textOnly = (m) => m.type === 'childList' && [...m.addedNodes, ...m.removedNodes].every((x) => x.nodeType === 3);
  const big = (k) => k === document.body || k === document.documentElement || k.getElementsByTagName('*').length > maxDesc;
  const mo = new MutationObserver((recs) => {
    for (const m of recs) {
      const t = m.target.nodeType === 1 ? m.target : m.target.parentElement;
      if (!t) continue;
      if (under(t) || (t.closest && t.closest(LIVE))) { ign++; continue; }
      if (m.type !== 'childList' || textOnly(m)) {
        for (const k of [t, t.parentElement]) {
          if (!k || noisy.has(k)) continue;
          const now = performance.now(), p = per.get(k) || [0, now];
          p[0]++;
          per.set(k, p);
          if (p[0] >= 3 && now - p[1] >= 300 && !big(k)) noisy.add(k);
        }
        if (under(t)) { ign++; continue; }
      }
      n++;
      last = performance.now();
    }
  });
  mo.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  const css = (e) => {
    if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) return '#' + CSS.escape(e.id);
    const parts = [];
    for (let x = e; x && x.nodeType === 1 && x !== document.body && parts.length < 8; x = x.parentElement) {
      const p = x.parentElement, t = x.localName;
      const same = p ? [...p.children].filter((k) => k.localName === t) : [x];
      parts.unshift(same.length > 1 ? t + ':nth-of-type(' + (same.indexOf(x) + 1) + ')' : t);
    }
    return 'body > ' + parts.join(' > ');
  };
  const tick = () => {
    const now = performance.now();
    if (now - last >= quietMs || now - t0 >= maxMs) {
      mo.disconnect();
      const found = [...noisy].filter((e) => e.isConnected).slice(0, 10).map(css);
      resolve({ waited_ms: Math.round(now - t0), mutations: n, ignored: ign, noisy: found, timed_out: now - last < quietMs });
    } else setTimeout(tick, 50);
  };
  setTimeout(tick, 50);
})"""
