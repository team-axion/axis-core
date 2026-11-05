"""Speculation Rules / link prefetch 끄기 (보정 보고서 F3).

Chromium의 speculation rules prefetch/prerender는 브라우저 네트워크 쪽에서 나가서 Playwright route/request 이벤트에
안 잡힌다(실측: dmv, sauce, 로컬 재현). 그러면 non-GET 차단·robots·위험 검사 밖에서 문서 요청이 나가고 문서 로드를
적게 센다. Chromium 플래그로는 못 껐다(보정 때 8가지 조합). 그래서 페이지 쪽에서 규칙이 등록되기 전에 무력화한다.

  1. init script(모든 문서, 페이지 스크립트보다 먼저):
     - MutationObserver: 파서가 넣는 <script type=speculationrules>는 </script>에서 "prepare" 전에 microtask checkpoint가
       있어서(HTML 파서 규칙) 그때 type을 바꾸면 규칙이 등록되지 않는다(로컬 실측: 서버 prefetch hit 0).
     - DOM 삽입 메서드(appendChild 등)를 감싸서 JS가 넣는 규칙 스크립트/링크도 넣기 전에 바꾼다(삽입 즉시 prepare되므로
       MutationObserver로는 늦음). HTMLScriptElement.supports('speculationrules')는 false.
     - <link rel=prefetch|prerender>는 rel을 지운다.
     관측기 integrity 대상(observer.js INTEGRITY_TARGETS)에는 이 메서드들이 없어서 integrity는 그대로다.
  2. route: Sec-Purpose/Purpose: prefetch|prerender 헤더가 붙은 요청은 abort (남은 link prefetch 안전망).
  3. 확인: 스냅샷마다 navigation 항목의 deliveryType이 'navigational-prefetch'면 세고 경고(HTTP Speculation-Rules
     헤더처럼 1로 못 막는 경우를 놓치지 않게).
"""
from __future__ import annotations

GUARD_JS = r"""(() => {
  if (window.__axisNoPrefetch) return;
  window.__axisNoPrefetch = { blocked: 0 };
  const RX = /(^|\s)(prefetch|prerender)(\s|$)/i;
  const fix = (n) => {
    if (!n || (n.nodeType !== 1 && n.nodeType !== 11)) return;
    const all = n.nodeType === 1 ? [n] : [];
    if (n.querySelectorAll) all.push(...n.querySelectorAll('script,link'));
    for (const e of all) {
      if (e.localName === 'script' && (e.getAttribute('type') || '').trim().toLowerCase() === 'speculationrules') {
        e.setAttribute('type', 'text/x-axis-blocked-speculationrules'); window.__axisNoPrefetch.blocked++;
      } else if (e.localName === 'link' && RX.test(e.getAttribute('rel') || '')) {
        e.setAttribute('rel', 'x-axis-blocked'); window.__axisNoPrefetch.blocked++;
      }
    }
  };
  // 빈 <script>를 넣고 나중에 type/글자를 바꾸는 경우도: script의 type 속성 변경, script 안 글자 추가를 봄
  new MutationObserver((ms) => { for (const m of ms) {
    if (m.type === 'attributes') fix(m.target);
    else { for (const x of m.addedNodes) fix(x); if (m.target.localName === 'script') fix(m.target); } } })
    .observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['type', 'rel'] });
  const ts = Object.getOwnPropertyDescriptor(HTMLScriptElement.prototype, 'type');
  if (ts && ts.set) Object.defineProperty(HTMLScriptElement.prototype, 'type', { get: ts.get, configurable: true,
    set(v) { return ts.set.call(this, String(v).trim().toLowerCase() === 'speculationrules' ? 'text/x-axis-blocked-speculationrules' : v); } });
  const wrap = [[Node, ['appendChild', 'insertBefore', 'replaceChild']],
                [Element, ['append', 'prepend', 'before', 'after', 'replaceWith', 'insertAdjacentElement', 'replaceChildren']],
                [Document, ['append', 'prepend', 'replaceChildren']], [DocumentFragment, ['append', 'prepend', 'replaceChildren']],
                [CharacterData, ['before', 'after', 'replaceWith']]];
  for (const [I, names] of wrap) {
    for (const m of names) {
      const o = I.prototype[m];
      if (typeof o !== 'function') continue;
      Object.defineProperty(I.prototype, m, { value: function (...a) { for (const x of a) fix(x); return o.apply(this, a); },
                                              writable: true, configurable: true });
    }
  }
  if (typeof HTMLScriptElement !== 'undefined' && HTMLScriptElement.supports) {
    const o = HTMLScriptElement.supports.bind(HTMLScriptElement);
    HTMLScriptElement.supports = (t) => (t === 'speculationrules' ? false : o(t));
  }
})();"""

# 문서 하나에 한 번: timeOrigin(문서 정체성), deliveryType, 막은 규칙 수. 문자열로만 (페이지가 Map을 바꿔도 되게)
NAV_JS = """() => { const n = performance.getEntriesByType('navigation')[0] || {};
  return JSON.stringify([String(performance.timeOrigin), (n.activationStart > 0 ? 'prerender' : String(n.deliveryType || '')),
                         (window.__axisNoPrefetch && window.__axisNoPrefetch.blocked) || 0]); }"""


def is_prefetch(headers: dict) -> bool:
    v = (headers.get("sec-purpose") or headers.get("purpose") or "").lower()
    return "prefetch" in v or "prerender" in v
