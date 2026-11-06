/*
 * AXIS in-page observer v0 (axis-observer/0.1)
 *
 * One script for both the builder (Playwright page.evaluate) and the widget (operator <script> or
 * extension content script). Plain page JS only: DOM, getComputedStyle, checkVisibility, ARIA attributes,
 * same-origin iframes, open shadow roots. No CDP, no network, no eval, no external deps.
 *
 * Usage
 *   page.evaluate(<this file's text>, opts)   -> the file is one expression that evaluates to the function
 *   <script src=observer.js>                  -> defines globalThis.axisObserve (and .resolve / .inspect)
 *   axisObserve(opts) -> JSON-safe object (see README in report.md)
 *
 * opts: { maxElements=5000, includeHidden=true, debug=false, maxNameLen=400, cleanRealm=true }
 *   debug=true keeps DOM references in globalThis.__axisObsNodes (index = element.i) for test harnesses.
 *   cleanRealm=false skips the hidden-iframe intrinsics (see "clean intrinsics" below).
 *
 * rev2 (2026-10-29)
 *   - ui.selected = role=tab + aria-selected=true, option inside listbox/combobox + aria-selected=true only.
 *     Checked checkbox/radio and native <select> choice are never in ui (form values must not create States).
 *     aria-current goes to ui.current.
 *   - main-world pollution defense: DOM/CSSOM reads and the string ops used for names/keys go through
 *     functions taken from a fresh same-origin about:blank iframe realm; every snapshot carries
 *     observer.integrity = {ok, clean_realm, polluted[], neutralized[], unprotected_polluted[]}.
 *   - signature.parts / part_features: disjoint per-region (landmark path) hashes and features; element.region.
 *   - axisObserve.stability(snapshots, opts): per-element {key_src, seen, loads}, per-region volatility.
 *
 * Accessible name: simplified accname 1.2 + HTML-AAM. Known deviations (on purpose or for cost):
 *   - values of embedded text inputs are NOT used inside names (privacy); select uses selected option label
 *   - aria-owns is ignored (DOM order only)
 *   - CSS ::before/::after only when `content` is a plain quoted string (no counters/attr())
 *   - whitespace between inline/block children approximated from computed `display`
 *   - no aria-description / tooltip semantics
 *   - name-from-content text is cut at maxNameLen chars
 */
(function (root) {
  'use strict';

  var VERSION = 'axis-observer/0.2';

  var LANDMARK = { banner: 1, navigation: 1, main: 1, complementary: 1, contentinfo: 1, search: 1, form: 1, region: 1, dialog: 1, alertdialog: 1 };
  // page.py INTERACTIVE (ARIA side). listbox/tree/grid are containers, their items are interactive.
  var INTERACTIVE = { button: 1, link: 1, textbox: 1, searchbox: 1, combobox: 1, checkbox: 1, radio: 1, switch: 1, tab: 1,
    menuitem: 1, menuitemcheckbox: 1, menuitemradio: 1, option: 1, slider: 1, spinbutton: 1, treeitem: 1 };
  var NAME_FROM_CONTENT = { button: 1, cell: 1, checkbox: 1, columnheader: 1, gridcell: 1, heading: 1, link: 1, menuitem: 1,
    menuitemcheckbox: 1, menuitemradio: 1, option: 1, radio: 1, row: 1, rowheader: 1, switch: 1, tab: 1, tooltip: 1,
    treeitem: 1 };
  var STRUCT = { list: 1, listitem: 1, table: 1, row: 1, rowgroup: 1, grid: 1, treegrid: 1, tablist: 1, tabpanel: 1, menu: 1,
    menubar: 1, listbox: 1, tree: 1, toolbar: 1, feed: 1, radiogroup: 1, article: 1 };
  var LISTLIKE = { list: 1, listbox: 1, grid: 1, table: 1, rowgroup: 1, feed: 1, tree: 1, treegrid: 1, menu: 1 };
  var ROLES = ('alert alertdialog application article banner blockquote button caption cell checkbox code columnheader combobox ' +
    'complementary contentinfo definition deletion dialog directory document emphasis feed figure form generic grid gridcell group ' +
    'heading img insertion link list listbox listitem log main mark marquee math menu menubar menuitem menuitemcheckbox ' +
    'menuitemradio meter navigation none note option paragraph presentation progressbar radio radiogroup region row rowgroup ' +
    'rowheader scrollbar search searchbox separator slider spinbutton status strong subscript superscript switch tab table ' +
    'tablist tabpanel term textbox time timer toolbar tooltip tree treegrid treeitem').split(' ');
  var ROLESET = {};
  ROLES.forEach(function (r) { ROLESET[r] = 1; });
  // functional roles whose names go into the skeleton (link/option/treeitem names are content, so dropped)
  var FUNCTIONAL = { button: 1, textbox: 1, searchbox: 1, combobox: 1, checkbox: 1, radio: 1, switch: 1, tab: 1, menuitem: 1,
    menuitemcheckbox: 1, menuitemradio: 1, slider: 1, spinbutton: 1, clickable: 1 };
  var BLOCKISH = /^(block|flex|grid|list-item|table|table-row|table-cell|flow-root|table-caption|inline-block|inline-flex|inline-grid)$/;
  var SECTIONING = { article: 1, aside: 1, main: 1, nav: 1, section: 1 };
  var SECTIONING_ROLES = { article: 1, complementary: 1, main: 1, navigation: 1, region: 1 };

  // ───────────────────────── clean intrinsics (main-world pollution defense, best effort) ─────────────────────────
  // In operator-<script> / builder page.evaluate mode the observer shares the page's realm, so a page that patches
  // Element.prototype.getAttribute etc. silently corrupts names and keys (measured: hostile.html -> 'PATCHED').
  // A same-origin about:blank iframe gets a fresh realm; its functions work on our document's nodes (WebIDL brand
  // checks are per interface, not per realm) and keep working after the iframe is removed (measured, Chromium 156).
  // R = null -> plain property access (old behaviour). Protected reads are listed in PROTECTED; everything else the
  // observer touches (Array/Object/Set/WeakMap/Math built-ins, many element IDL properties such as .value/.checked/
  // .labels/.href) still comes from the page realm and is only covered by the integrity check.
  var R = null, REALM_INFO = { clean_realm: false, how: 'not built', ms: 0 };
  var GETTERS = [['Node', 'nodeType'], ['Node', 'parentNode'], ['Node', 'parentElement'], ['Node', 'firstChild'],
    ['Node', 'lastChild'], ['Node', 'nextSibling'], ['Node', 'textContent'], ['Element', 'localName'],
    ['Element', 'shadowRoot'], ['Element', 'assignedSlot'], ['Element', 'previousElementSibling'], ['CharacterData', 'data'],
    ['ShadowRoot', 'host']];
  var METHODS = [['Element', 'getAttribute'], ['Element', 'hasAttribute'], ['Element', 'matches'], ['Element', 'closest'],
    ['Element', 'querySelector'], ['Element', 'querySelectorAll'], ['Element', 'getBoundingClientRect'],
    ['Element', 'getClientRects'], ['Element', 'checkVisibility'], ['Node', 'getRootNode'], ['Node', 'contains'],
    ['Document', 'querySelector'], ['Document', 'querySelectorAll'], ['Document', 'getElementById'],
    ['Document', 'elementFromPoint'], ['DocumentFragment', 'querySelector'], ['DocumentFragment', 'querySelectorAll'],
    ['DocumentFragment', 'getElementById'], ['ShadowRoot', 'elementFromPoint'], ['HTMLSlotElement', 'assignedNodes'],
    ['HTMLSlotElement', 'assignedElements'], ['CSSStyleDeclaration', 'getPropertyValue'],
    ['String', 'normalize'], ['String', 'replace'], ['String', 'trim'], ['String', 'toLowerCase'], ['String', 'split'],
    ['String', 'indexOf']];
  var PROTECTED = {};
  GETTERS.concat(METHODS).forEach(function (p) { PROTECTED[p[0] + '.prototype.' + p[1]] = 1; });
  PROTECTED['window.getComputedStyle'] = 1;

  function buildRealm(doc) {
    var t0 = now(), f = null;
    try {
      f = doc.createElement('iframe');
      f.setAttribute('aria-hidden', 'true');
      f.setAttribute('tabindex', '-1');
      f.style.cssText = 'display:none!important';
      (doc.documentElement || doc.body).appendChild(f);
      var W = f.contentWindow;
      // catches a naive fake (page hands back its own window/realm). A page that patches the contentWindow getter to
      // return a crafted object with native-looking toString is NOT detectable from here (best effort only).
      if (!W || W === root || W.Element === root.Element || W.Function === root.Function) throw new Error('iframe realm is not separate');
      var r = { W: W, apply: W.Reflect.apply, gOPD: W.Object.getOwnPropertyDescriptor, toString: W.Function.prototype.toString,
        g: {}, m: {}, WS: new W.RegExp('\\s+', 'g'), NUM: new W.RegExp(NUM_SRC, 'gu'), WS1: new W.RegExp('\\s+'),
        getComputedStyle: W.getComputedStyle };
      GETTERS.forEach(function (p) {
        var d = W[p[0]] && W.Object.getOwnPropertyDescriptor(W[p[0]].prototype, p[1]);
        if (d && d.get) r.g[p[0] + '.' + p[1]] = d.get;
      });
      METHODS.forEach(function (p) {
        var fn = W[p[0]] && W[p[0]].prototype[p[1]];
        if (typeof fn === 'function') r.m[p[0] + '.' + p[1]] = fn;
      });
      // the realm itself must look native to its own toString (a fake realm built from page objects would not)
      if (r.apply(r.toString, r.m['Element.getAttribute'], []).indexOf('[native code]') < 0) throw new Error('iframe realm getAttribute not native');
      r.apply(W.Element.prototype.remove, f, []);
      REALM_INFO = { clean_realm: true, how: 'about:blank iframe', ms: +(now() - t0).toFixed(2) };
      return r;
    } catch (e) {
      try { if (f && f.parentNode) f.parentNode.removeChild(f); } catch (e2) { /* ignore */ }
      REALM_INFO = { clean_realm: false, how: 'failed: ' + String(e && e.message || e), ms: +(now() - t0).toFixed(2) };
      return null;
    }
  }
  // getter / method through the clean realm (or plain access when R is null)
  function G(iface, name, o) { var fn = R && R.g[iface + '.' + name]; return fn ? R.apply(fn, o, []) : o[name]; }
  function M(iface, name, o, args) {
    var fn = R && R.m[iface + '.' + name];
    if (fn) return R.apply(fn, o, args || []);
    return o[name].apply(o, args || []);
  }
  function nt(n) { return G('Node', 'nodeType', n); }
  function kidNodes(n) {            // child nodes (any type) as a plain array, document order
    var out = [];
    for (var c = G('Node', 'firstChild', n); c; c = G('Node', 'nextSibling', c)) out.push(c);
    return out;
  }
  function kidEls(n) { return kidNodes(n).filter(function (c) { return nt(c) === 1; }); }
  function fragOrDoc(n) { var t = nt(n); return t === 9 ? 'Document' : t === 11 ? 'DocumentFragment' : 'Element'; }
  function qs(n, sel) { return M(fragOrDoc(n), 'querySelector', n, [sel]); }
  function qsa(n, sel) { return M(fragOrDoc(n), 'querySelectorAll', n, [sel]); }
  function byId(n, id) {
    if (nt(n) === 1) n = n.ownerDocument;          // detached subtree: root is an Element (old code did the same)
    return n ? M(fragOrDoc(n), 'getElementById', n, [id]) : null;
  }
  function shadowHost(n) { if (nt(n) !== 11) return null; try { return G('ShadowRoot', 'host', n) || null; } catch (e) { return null; } }
  function sTrim(s) { return R ? R.apply(R.m['String.trim'], s, []) : s.trim(); }
  function sLower(s) { return R ? R.apply(R.m['String.toLowerCase'], s, []) : s.toLowerCase(); }
  function sSplitWs(s) { return R ? R.apply(R.m['String.split'], s, [R.WS1]) : s.split(/\s+/); }

  // ───────────────────────── text utils (same rules as page.py / models.py) ─────────────────────────
  var WS = /\s+/g;
  var NUM_SRC = '\\p{Nd}+(?:[.,:\\/\\-]\\p{Nd}+)*';
  var NUM = new RegExp(NUM_SRC, 'gu');
  function normWs(s) {
    s = s == null ? '' : '' + s;
    if (R) return R.apply(R.m['String.trim'], R.apply(R.m['String.replace'], R.apply(R.m['String.normalize'], s, ['NFKC']), [R.WS, ' ']), []);
    return s.normalize('NFKC').replace(WS, ' ').trim();
  }
  function mask(s) { var n = normWs(s); return R ? R.apply(R.m['String.replace'], n, [R.NUM, '#']) : n.replace(NUM, '#'); }

  // 64-bit-ish string hash (two 32-bit FNV/murmur mixes) -> 16 hex. Same in builder and widget since both run this file.
  function hash16(str) {
    var h1 = 0xdeadbeef ^ 0, h2 = 0x41c6ce57 ^ 0;
    for (var i = 0; i < str.length; i++) {
      var ch = str.charCodeAt(i);
      h1 = Math.imul(h1 ^ ch, 2654435761);
      h2 = Math.imul(h2 ^ ch, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    var a = (h1 >>> 0).toString(16), b = (h2 >>> 0).toString(16);
    return ('00000000' + b).slice(-8) + ('00000000' + a).slice(-8);
  }

  function now() { return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now(); }

  // ───────────────────────── per-run caches ─────────────────────────
  var styleCache = null;
  function gcs(el, pseudo) {
    var win = el.ownerDocument && el.ownerDocument.defaultView;
    if (!win) return null;
    if (R) return R.apply(R.getComputedStyle, R.W, pseudo ? [el, pseudo] : [el]);
    return win.getComputedStyle(el, pseudo);
  }
  function pv(d, p) { return M('CSSStyleDeclaration', 'getPropertyValue', d, [p]); }
  function cs(el) {
    var s = styleCache.get(el);
    if (s === undefined) {
      var d = null;
      try { d = gcs(el); } catch (e) { d = null; }
      s = d ? { display: pv(d, 'display'), visibility: pv(d, 'visibility'), textTransform: pv(d, 'text-transform'),
        cursor: pv(d, 'cursor'), clip: pv(d, 'clip'), clipPath: pv(d, 'clip-path') } : null;
      styleCache.set(el, s);
    }
    return s;
  }

  function attr(el, n) { return el && nt(el) === 1 ? M('Element', 'getAttribute', el, [n]) : null; }
  function hasAttr(el, n) { return M('Element', 'hasAttribute', el, [n]); }
  function tag(el) { return nt(el) === 1 ? (G('Element', 'localName', el) || '') : ''; }
  function parentEl(el) { return G('Node', 'parentElement', el); }

  function parentComposed(el) {
    var sl = G('Element', 'assignedSlot', el);
    if (sl) return sl;
    var pe = parentEl(el);
    if (pe) return pe;
    var p = G('Node', 'parentNode', el);
    return p ? shadowHost(p) : null;          // shadow root -> host
  }

  function hasAncestorTag(el, tags, roleSet) {
    var p = parentComposed(el);
    while (p) {
      if (tags[tag(p)]) return true;
      var r = attr(p, 'role');
      if (r && roleSet[sSplitWs(sTrim(r))[0]]) return true;
      p = parentComposed(p);
    }
    return false;
  }

  // ───────────────────────── role ─────────────────────────
  function isFocusable(el) {
    if (hasAttr(el, 'tabindex') && !isNaN(parseInt(attr(el, 'tabindex'), 10))) return true;
    if (el.isContentEditable && (!parentEl(el) || !parentEl(el).isContentEditable)) return true;
    return false;
  }

  function hasName(el) {
    return !!(sTrim(attr(el, 'aria-label') || '') || sTrim(attr(el, 'aria-labelledby') || '') || sTrim(attr(el, 'title') || ''));
  }

  function implicitRole(el) {
    var t = tag(el);
    switch (t) {
      case 'a': case 'area': return hasAttr(el, 'href') ? 'link' : 'generic';
      case 'button': return 'button';
      case 'summary': return 'button';
      case 'select': return (el.multiple || el.size > 1) ? 'listbox' : 'combobox';
      case 'textarea': return 'textbox';
      case 'option': return 'option';
      case 'input': {
        var ty = sLower(attr(el, 'type') || 'text');
        if (ty === 'hidden') return null;
        if (ty === 'button' || ty === 'submit' || ty === 'reset' || ty === 'image' || ty === 'file' || ty === 'color') return 'button';
        if (ty === 'checkbox') return 'checkbox';
        if (ty === 'radio') return 'radio';
        if (ty === 'range') return 'slider';
        if (ty === 'number') return 'spinbutton';
        if (hasAttr(el, 'list')) return 'combobox';
        if (ty === 'search') return 'searchbox';
        return 'textbox';   // text,email,tel,url,password, date-ish (Chromium: Date/InputTime/DateTime) -> textbox
      }
      case 'img': return attr(el, 'alt') === '' && !hasName(el) ? 'presentation' : 'img';
      case 'h1': case 'h2': case 'h3': case 'h4': case 'h5': case 'h6': return 'heading';
      case 'ul': case 'ol': case 'menu': return 'list';
      case 'li': return 'listitem';
      case 'table': return 'table';
      case 'tr': return 'row';
      case 'thead': case 'tbody': case 'tfoot': return 'rowgroup';
      case 'td': return 'cell';
      case 'th': return 'columnheader';
      case 'nav': return 'navigation';
      case 'main': return 'main';
      case 'search': return 'search';
      case 'header': return hasAncestorTag(el, SECTIONING, SECTIONING_ROLES) ? 'generic' : 'banner';
      case 'footer': return hasAncestorTag(el, SECTIONING, SECTIONING_ROLES) ? 'generic' : 'contentinfo';
      case 'aside': return (hasAncestorTag(el, SECTIONING, SECTIONING_ROLES) && !hasName(el)) ? 'generic' : 'complementary';
      case 'section': return hasName(el) ? 'region' : 'generic';
      case 'form': return 'form';
      case 'dialog': return 'dialog';
      case 'details': case 'fieldset': case 'optgroup': return 'group';
      case 'article': return 'article';
      case 'iframe': case 'frame': return 'Iframe';
      case 'hr': return 'separator';
      case 'progress': return 'progressbar';
      case 'output': return 'status';
      case 'p': return 'paragraph';
    }
    if (el.isContentEditable && (!parentEl(el) || !parentEl(el).isContentEditable)) return 'textbox';
    return 'generic';
  }

  function nativelyFocusable(el) {
    var t = tag(el);
    if ((t === 'a' || t === 'area') && hasAttr(el, 'href')) return true;
    return t === 'button' || t === 'input' || t === 'select' || t === 'textarea' || t === 'summary';
  }

  function roleOf(el) {
    var r = attr(el, 'role');
    if (r) {
      var toks = sSplitWs(sLower(sTrim(r)));
      for (var i = 0; i < toks.length; i++) {
        var tk = toks[i];
        if (!ROLESET[tk]) continue;
        if ((tk === 'none' || tk === 'presentation') && (nativelyFocusable(el) || isFocusable(el) || hasName(el))) break; // conflict -> implicit
        if (tk === 'presentation') tk = 'none';
        return tk;
      }
    }
    return implicitRole(el);
  }

  // ───────────────────────── hidden / visibility ─────────────────────────
  function checkVis(el, o) {
    if (R ? R.m['Element.checkVisibility'] : typeof el.checkVisibility === 'function') return M('Element', 'checkVisibility', el, [o || {}]);
    // fallback: offsetParent approximation
    var s = cs(el);
    return !!s && s.display !== 'none' && (M('Element', 'getClientRects', el).length > 0 || s.display === 'contents');
  }

  // hidden for the accessibility tree (what Chromium drops): display:none subtree, visibility:hidden, aria-hidden, inert
  function outsideModal(el, ctx) {
    return !!(ctx.modal && !ctx.modal.contains(el) && !el.contains(ctx.modal));
  }

  function axHidden(el, ctx) {
    if (ctx.ariaHidden || ctx.inert || ctx.frameHidden) return true;
    if (outsideModal(el, ctx)) return true;   // showModal(): everything outside the modal dialog is inert
    var s = cs(el);
    if (!s) return true;
    if (s.display === 'contents') return false;
    if (!checkVis(el)) return true;
    if (s.visibility === 'hidden' || s.visibility === 'collapse') return true;
    return false;
  }

  function nodeHiddenForName(el) {
    if (attr(el, 'aria-hidden') === 'true') return true;
    var s = cs(el);
    if (!s) return true;
    if (s.display === 'none') return true;
    if (s.visibility === 'hidden' || s.visibility === 'collapse') return true;
    return false;
  }

  // ───────────────────────── accessible name ─────────────────────────
  function rootOf(el) { return M('Node', 'getRootNode', el); }

  // hit-test rule shared by visibility() (flags.covered) and hitTest() (widget occlusion check): the element on top at (x, y)
  // covers el unless it is el, inside el, contains el, or is el's <label>. Returns the covering element or null.
  var LAYER_SEL = 'dialog,[role=dialog],[role=alertdialog],[aria-modal=true],[popover]';
  function hitAt(el, x, y, doc) {
    var rt = rootOf(el), hit = null;
    try { hit = nt(rt) === 11 ? M('ShadowRoot', 'elementFromPoint', rt, [x, y]) : M('Document', 'elementFromPoint', doc, [x, y]); } catch (e) { hit = null; }
    if (!hit || hit === el || M('Node', 'contains', el, [hit]) || M('Node', 'contains', hit, [el])) return null;
    var lab = M('Element', 'closest', hit, ['label']);
    return lab && lab.control === el ? null : hit;
  }

  function idRefs(el, a) {
    var v = attr(el, a);
    if (!v) return [];
    var r = rootOf(el), out = [];
    sSplitWs(sTrim(v)).forEach(function (id) {
      var n = byId(r, id);
      if (n) out.push(n);
    });
    return out;
  }

  function pseudoText(el, which) {
    var s;
    try { s = gcs(el, which); } catch (e) { return ''; }
    if (!s) return '';
    var c = pv(s, 'content');
    if (!c || c === 'none' || c === 'normal') return '';
    var m = /^"((?:[^"\\]|\\.)*)"$/.exec(c);
    return m ? m[1].replace(/\\(.)/g, '$1') : '';
  }

  // name computation; returns {name, src}
  function computeName(el, role, opts) {
    var st = { visited: new Set(), max: opts.maxNameLen };
    var r = nameRec(el, st, { root: el, role: role, labelledby: false, recursing: false });
    var name = normWs(r.text);
    if (name.length > opts.maxNameLen) name = name.slice(0, opts.maxNameLen);
    return { name: name, src: r.src };
  }

  function applyTransform(text, el) {
    var s = el && cs(el);
    var tt = s && s.textTransform;
    if (!tt || tt === 'none') return text;
    if (tt === 'uppercase') return text.toUpperCase();
    if (tt === 'lowercase') return text.toLowerCase();
    if (tt === 'capitalize') return text.replace(/(^|\s)(\S)/g, function (m, a, b) { return a + b.toUpperCase(); });
    return text;
  }

  function textOfControl(el) {
    var t = tag(el);
    if (t === 'select') {
      var o = el.selectedOptions && el.selectedOptions[0];
      return o ? (o.label || o.textContent || '') : '';
    }
    var role = roleOf(el);
    if (role === 'slider' || role === 'spinbutton' || role === 'progressbar') return attr(el, 'aria-valuetext') || attr(el, 'aria-valuenow') || '';
    return ''; // textbox values deliberately not read (privacy deviation)
  }

  function nameRec(el, st, c) {
    if (st.visited.has(el)) return { text: '', src: null };
    st.visited.add(el);
    var role = c.recursing ? roleOf(el) : c.role;
    // A. hidden (unless reached through aria-labelledby: then the referenced root may be hidden)
    if (c.recursing && nodeHiddenForName(el)) return { text: '', src: null };
    // B. aria-labelledby
    if (!c.labelledby) {
      var refs = idRefs(el, 'aria-labelledby');
      if (refs.length) {
        var parts = refs.map(function (n) {
          return nameRec(n, st, { root: n, role: roleOf(n), labelledby: true, recursing: false, viaLb: true }).text;
        });
        var j = normWs(parts.join(' '));
        if (j) return { text: j, src: 'aria-labelledby' };
      }
    }
    // C. embedded control inside a label/content traversal
    if (c.recursing && el !== c.root) {
      var t0 = tag(el);
      if (t0 === 'select' || role === 'combobox' || role === 'listbox' || role === 'slider' || role === 'spinbutton') return { text: textOfControl(el), src: 'embedded' };
      if (role === 'textbox' || role === 'searchbox') return { text: '', src: 'embedded' };
    }
    // D. aria-label
    var al = sTrim(attr(el, 'aria-label') || '');
    if (al && !(c.recursing && (role === 'none' || role === 'generic') && false)) return { text: al, src: 'aria-label' };
    // E. native
    var t = tag(el);
    if (!c.recursing || c.viaLb) {
      if (t === 'input') {
        var ty = sLower(attr(el, 'type') || 'text');
        if (ty === 'button' || ty === 'submit' || ty === 'reset') {
          // Chromium: explicit value is NOT text-transformed, the default label is (measured: sauce-demo 'Add to Cart' vs 'SUBMIT')
          if (el.value) return { text: el.value, src: 'value' };
          var dv = ty === 'submit' ? 'Submit' : ty === 'reset' ? 'Reset' : '';
          if (dv) return { text: applyTransform(dv, el), src: 'value-default' };
        }
        if (ty === 'image') {
          var ia = attr(el, 'alt') || attr(el, 'value');
          if (ia) return { text: ia, src: 'alt' };
        }
      }
      if (t === 'input' || t === 'textarea' || t === 'select' || t === 'meter' || t === 'progress' || t === 'output') {
        var labs = el.labels ? Array.prototype.slice.call(el.labels) : [];
        if (labs.length) {
          var lt = normWs(labs.map(function (l) {
            return contentText(l, st, { root: el, recursing: true, labelledby: c.labelledby });
          }).join(' '));
          if (lt) return { text: lt, src: 'label' };
        }
      }
      if (t === 'img' || t === 'area' || (t === 'input' && sLower(attr(el, 'type') || '') === 'image')) {
        var alt = attr(el, 'alt');
        if (alt && sTrim(alt)) return { text: alt, src: 'alt' };
      }
      if (t === 'fieldset') {
        var lg = qs(el, ':scope > legend');
        if (lg) { var lgt = contentText(lg, st, { root: el, recursing: true }); if (lgt) return { text: lgt, src: 'legend' }; }
      }
      if (t === 'figure') {
        var fc = qs(el, ':scope > figcaption');
        if (fc) { var fct = contentText(fc, st, { root: el, recursing: true }); if (fct) return { text: fct, src: 'figcaption' }; }
      }
      if (t === 'table') {
        var cap = el.caption;
        if (cap) { var ct = contentText(cap, st, { root: el, recursing: true }); if (ct) return { text: ct, src: 'caption' }; }
      }
      if (t === 'svg') {
        var ti = qs(el, ':scope > title');
        if (ti && sTrim(G('Node', 'textContent', ti))) return { text: G('Node', 'textContent', ti), src: 'svg-title' };
      }
    }
    // in content traversal, img alt counts
    if (c.recursing && (t === 'img' || t === 'area')) {
      var alt2 = attr(el, 'alt');
      if (alt2) return { text: alt2, src: 'alt' };
    }
    if (c.recursing && t === 'svg') {
      var ti2 = qs(el, ':scope > title');
      if (ti2 && sTrim(G('Node', 'textContent', ti2))) return { text: G('Node', 'textContent', ti2), src: 'svg-title' };
    }
    // F. name from content
    if (NAME_FROM_CONTENT[role] || c.recursing || c.labelledby || c.viaLb) {
      var txt = contentText(el, st, { root: c.root, recursing: true, labelledby: c.labelledby || c.viaLb });
      if (txt) return { text: txt, src: 'contents' };
    }
    // G. tooltip / placeholder
    var ttl = sTrim(attr(el, 'title') || '');
    if (ttl) return { text: ttl, src: 'title' };
    var ph = sTrim(attr(el, 'placeholder') || attr(el, 'aria-placeholder') || '');
    if (ph && (t === 'input' || t === 'textarea' || role === 'textbox' || role === 'searchbox' || role === 'combobox')) return { text: ph, src: 'placeholder' };
    return { text: '', src: null };
  }

  function contentText(el, st, c) {
    var out = [];
    var before = pseudoText(el, '::before');
    if (before) out.push(before);
    var kids = [];
    var sr = G('Element', 'shadowRoot', el);
    if (sr) kids = kidNodes(sr);
    else if (tag(el) === 'slot') {
      try { kids = M('HTMLSlotElement', 'assignedNodes', el, [{ flatten: false }]); } catch (e) { kids = []; }  // svg <slot>
      if (!kids.length) kids = kidNodes(el);
    } else kids = kidNodes(el);
    var len = 0;
    for (var i = 0; i < kids.length && len < st.max; i++) {
      var k = kids[i];
      var kt = nt(k);
      if (kt === 3) {
        var pe = parentEl(k);
        if (pe) { var ps = cs(pe); if (ps && (ps.visibility === 'hidden' || ps.visibility === 'collapse')) continue; }
        var kd = G('CharacterData', 'data', k);
        var dt = pe ? applyTransform(kd, pe) : kd;
        out.push(dt); len += dt.length;
      } else if (kt === 1) {
        if (tag(k) === 'script' || tag(k) === 'style' || tag(k) === 'template' || tag(k) === 'noscript') continue;
        var r = nameRec(k, st, { root: c.root, recursing: true, labelledby: c.labelledby });
        var ks = cs(k), blk = (ks && BLOCKISH.test(ks.display)) || /^(img|svg|input|select|textarea|button|video|canvas|iframe)$/.test(tag(k));
        if (r.text) {
          var pre = '', post = '';
          if (!blk && r.src === 'contents') {
            var fc = G('Node', 'firstChild', k), lc = G('Node', 'lastChild', k);
            if (fc && nt(fc) === 3 && /^\s/.test(G('CharacterData', 'data', fc))) pre = ' ';
            if (lc && nt(lc) === 3 && /\s$/.test(G('CharacterData', 'data', lc))) post = ' ';
          }
          out.push(blk ? ' ' + r.text + ' ' : pre + r.text + post);
          len += r.text.length;
        } else if (!nodeHiddenForName(k) && /^\s+$/.test(G('Node', 'textContent', k) || '')) {
          out.push(' ');
        }
      }
    }
    var after = pseudoText(el, '::after');
    if (after) out.push(after);
    return normWs(out.join(''));
  }

  // ───────────────────────── states ─────────────────────────
  function triAttr(el, a) {
    var v = attr(el, a);
    if (v == null || v === '' || v === 'undefined') return undefined;
    if (v === 'true') return true;
    if (v === 'false') return false;
    return v; // 'mixed', 'page', ...
  }

  function statesOf(el, role, ctx) {
    var s = {};
    var t = tag(el);
    var ex = triAttr(el, 'aria-expanded');
    if (t === 'summary' && parentEl(el) && tag(parentEl(el)) === 'details') ex = parentEl(el).open;
    if (ex !== undefined) s.expanded = ex;
    var sel = triAttr(el, 'aria-selected');
    if (t === 'option' && sel === undefined) sel = !!el.selected;
    if (sel !== undefined) s.selected = sel;
    var ch = triAttr(el, 'aria-checked');
    if (t === 'input' && (el.type === 'checkbox' || el.type === 'radio')) ch = el.indeterminate ? 'mixed' : !!el.checked;
    if (ch !== undefined) s.checked = ch;
    var pr = triAttr(el, 'aria-pressed');
    if (pr !== undefined) s.pressed = pr;
    var cu = triAttr(el, 'aria-current');
    if (cu !== undefined && cu !== false) s.current = cu;
    var dis = false;
    try { dis = M('Element', 'matches', el, [':disabled']); } catch (e) { dis = false; }
    if (!dis && (attr(el, 'aria-disabled') === 'true' || ctx.ariaDisabled)) dis = true;
    if (dis) s.disabled = true;
    var hp = attr(el, 'aria-haspopup');
    if (hp && hp !== 'false') s.haspopup = hp === 'true' ? 'menu' : hp;
    if (attr(el, 'aria-modal') === 'true') s.modal = true;
    if (t === 'dialog' && safeMatchesG(el, ':modal')) s.modal = true;
    if (attr(el, 'aria-invalid') && attr(el, 'aria-invalid') !== 'false') s.invalid = true;
    if (el.required || attr(el, 'aria-required') === 'true') s.required = true;
    return s;
  }

  function safeMatchesG(el, sel) { try { return M('Element', 'matches', el, [sel]); } catch (e) { return false; } }

  // ───────────────────────── fallbacks ─────────────────────────
  function cssEscape(s) {
    if (typeof CSS !== 'undefined' && CSS.escape) return CSS.escape(s);
    return String(s).replace(/[^a-zA-Z0-9_-]/g, function (ch) { return '\\' + ch; });
  }

  function looksGenerated(id) { return /\d{4,}|[a-f0-9]{8,}|^:r|^ember|^react|__/.test(id); }

  function cssPath(el) {
    var r = rootOf(el);
    var parts = [];
    var cur = el;
    for (var depth = 0; cur && cur.nodeType === 1 && depth < 12; depth++) {
      var t = tag(cur);
      if (cur.id && !looksGenerated(cur.id)) {
        var sel = '#' + cssEscape(cur.id);
        try { if (qsa(r, sel).length === 1) { parts.unshift(sel); return parts.join(' > '); } } catch (e) { /* ignore */ }
      }
      var tid = attr(cur, 'data-testid') || attr(cur, 'data-test');
      if (tid) {
        var s2 = t + '[data-testid="' + tid.replace(/"/g, '\\"') + '"]';
        if (attr(cur, 'data-test')) s2 = t + '[data-test="' + tid.replace(/"/g, '\\"') + '"]';
        try { if (qsa(r, s2).length === 1) { parts.unshift(s2); return parts.join(' > '); } } catch (e) { /* ignore */ }
      }
      var pn = G('Node', 'parentNode', cur);
      var p = parentEl(cur) || (pn && nt(pn) === 11 ? pn : null);
      if (!p) { parts.unshift(t); break; }
      var same = 0, idx = 0;
      kidEls(p).forEach(function (k) { if (tag(k) === t) { same++; if (k === cur) idx = same; } });
      // top of a shadow root: ':scope >' does not anchor in a ShadowRoot (Chromium 156, measured), ':not(* *)' does
      parts.unshift((same > 1 ? t + ':nth-of-type(' + idx + ')' : t) + (nt(p) === 11 ? ':not(* *)' : ''));
      if (nt(p) === 11) break;          // selector is relative to the shadow root (see shadow_path)
      cur = p;
    }
    return parts.join(' > ');
  }

  function xPath(el) {
    if (rootOf(el) !== el.ownerDocument) return null;   // inside shadow DOM: no xpath
    var parts = [];
    for (var cur = el; cur && nt(cur) === 1; cur = parentEl(cur)) {
      var idx = 1, ct = tag(cur);
      for (var s = G('Element', 'previousElementSibling', cur); s; s = G('Element', 'previousElementSibling', s)) if (tag(s) === ct) idx++;
      parts.unshift(ct + '[' + idx + ']');
    }
    return '/' + parts.join('/');
  }

  function valueKind(el, role) {
    var t = tag(el), ty = sLower(attr(el, 'type') || '');
    if (t === 'select' || role === 'combobox' || role === 'listbox' || role === 'radio' || role === 'checkbox' || role === 'switch') return 'enum';
    if (ty === 'password') return 'password';
    if (ty === 'email') return 'email';
    if (ty === 'number' || role === 'spinbutton' || role === 'slider') return 'number';
    if (/^(date|datetime-local|month|week|time)$/.test(ty)) return 'date';
    if (role === 'searchbox' || ty === 'search' || /search|query|검색/i.test((attr(el, 'name') || '') + ' ' + (attr(el, 'aria-label') || '') + ' ' + (attr(el, 'placeholder') || ''))) return 'search_query';
    if (role === 'textbox') return 'free_text';
    return null;
  }

  function interactionOf(role, st) {
    if (role === 'link') return 'click';
    if (role === 'textbox' || role === 'searchbox') return 'type';
    if (role === 'combobox' || role === 'option' || role === 'listbox') return 'select';
    if (role === 'checkbox' || role === 'radio' || role === 'switch' || role === 'menuitemcheckbox' || role === 'menuitemradio') return 'toggle';
    if (role === 'slider' || role === 'spinbutton') return 'set_value';
    if (st.expanded !== undefined || st.haspopup) return 'expand';
    return 'click';
  }

  // ───────────────────────── main ─────────────────────────
  function observe(opts) {
    opts = opts || {};
    opts.maxElements = opts.maxElements || 5000;
    opts.maxNameLen = opts.maxNameLen || 400;
    var includeHidden = opts.includeHidden !== false;
    var T = { start: now(), walk: 0, names: 0, vis: 0 };
    styleCache = new WeakMap();
    var top = (opts.document || document);
    var win = top.defaultView;
    if (opts.cleanRealm === false) R = null;
    else if (!R || R.doc !== top) { R = buildRealm(top); if (R) R.doc = top; }
    var integrity = checkIntegrity(win);

    var elements = [], nodes = [], blind = [], skelLandmarks = [];
    var counts = { roles: {}, headings: {}, landmarks: {}, iframes_same_origin: 0, iframes_cross_origin: 0, shadow_open: 0,
      closed_shadow_suspects: 0, nodes_visited: 0, pointer_only: 0 };
    var overlays = [], expanded = [], selected = [], current = [];
    var regionSeen = {}, regionNodes = [];

    function inc(o, k) { o[k] = (o[k] || 0) + 1; }

    // ctx: { within:[{role,name}], frame:[css], shadow:[css], ariaHidden, inert, frameHidden, ariaDisabled, off:{x,y}, doc }
    // returns list of skeleton nodes {r, k:[...], g?}
    function walk(el, ctx, out) {
      if (elements.length >= opts.maxElements) return { inter: false };
      counts.nodes_visited++;
      var t = tag(el);
      if (t === 'script' || t === 'style' || t === 'template' || t === 'noscript' || t === 'head' || t === 'meta' || t === 'link') return { inter: false };
      var tw0 = now();
      var role = roleOf(el);
      var ariaHidden = ctx.ariaHidden || attr(el, 'aria-hidden') === 'true';
      var inert = ctx.inert || el.inert === true || hasAttr(el, 'inert');
      var ariaDisabled = ctx.ariaDisabled || (attr(el, 'aria-disabled') === 'true' && !INTERACTIVE[role]);
      var c = ctx;
      if (ariaHidden !== ctx.ariaHidden || inert !== ctx.inert || ariaDisabled !== ctx.ariaDisabled) {
        c = Object.assign({}, ctx, { ariaHidden: ariaHidden, inert: inert, ariaDisabled: ariaDisabled });
      }
      T.walk += now() - tw0;

      var isLandmark = !!LANDMARK[role];
      var isInter = !!INTERACTIVE[role];
      var isHeading = role === 'heading';
      var isStruct = !!STRUCT[role];
      var hidden = null;
      function getHidden() {
        if (hidden === null) { var tv = now(); hidden = axHidden(el, c); T.vis += now() - tv; }
        return hidden;
      }

      // landmark context for descendants
      var childCtx = c;
      var lmName = '';
      if (isLandmark && !(role === 'dialog' && t === 'dialog' && !el.open)) {
        var tn = now();
        lmName = computeName(el, role, opts).name;
        T.names += now() - tn;
        // region key = landmark path; token = role(:masked name if <= 40 chars), same token as the skeleton.
        // Siblings with the same key get '#2', '#3' ... (document order). Elements outside landmarks: 'page'.
        var rk = (c.region === 'page' ? '' : c.region + '>') + role + (lmName && mask(lmName).length <= 40 ? ':' + mask(lmName) : '');
        // hidden landmarks are numbered separately ('#hidden', '#hidden2') so they never shift visible keys
        var lmHid = getHidden(), ck = (lmHid ? 'h|' : 'v|') + rk, sfx = lmHid ? '#hidden' : '#';
        if (regionSeen[ck]) { regionSeen[ck]++; rk = rk + sfx + regionSeen[ck]; } else { regionSeen[ck] = 1; if (lmHid) rk += '#hidden'; }
        childCtx = Object.assign({}, c, { within: c.within.concat([lmName ? { role: role, name: lmName } : { role: role }]), region: rk });
        if (!getHidden()) {
          inc(counts.landmarks, role);
          if (role === 'dialog' || role === 'alertdialog') overlays.push(role + ':' + mask(lmName));
        }
      }

      // iframe
      if (role === 'Iframe') {
        var fdoc = null, err = null;
        try { fdoc = el.contentDocument; } catch (e) { err = String(e && e.message || e); }
        var src = el.src || attr(el, 'src') || '';
        if (fdoc && fdoc.documentElement) {
          counts.iframes_same_origin++;
          var r = M('Element', 'getBoundingClientRect', el);
          var fctx = Object.assign({}, c, {
            frame: c.frame.concat([cssPath(el)]), shadow: [], doc: fdoc, modal: modalOf(fdoc),
            frameHidden: c.frameHidden || getHidden(),
            off: { x: c.off.x + r.left + el.clientLeft, y: c.off.y + r.top + el.clientTop }
          });
          var fout = [];
          if (fdoc.body) walk(fdoc.body, fctx, fout);
          if (!getHidden()) out.push({ r: 'iframe', k: fout });
          return { inter: false };
        }
        counts.iframes_cross_origin++;
        blind.push({ kind: 'cross_origin_iframe', reason: err ? 'contentDocument threw: ' + err : 'contentDocument is null (cross-origin or sandboxed)',
          src: src, frame_path: c.frame.concat([cssPath(el)]), hidden: getHidden() });
        if (!getHidden()) out.push({ r: 'iframe-x', k: [] });
        return { inter: false };
      }

      // closed shadow root suspects: custom element, no open shadow root, no light children, but rendered with size
      if (t.indexOf('-') > 0 && !G('Element', 'shadowRoot', el) && kidEls(el).length === 0 && !sTrim(G('Node', 'textContent', el) || '')) {
        var rr = M('Element', 'getBoundingClientRect', el);
        if (rr.width > 0 && rr.height > 0 && !getHidden()) {
          counts.closed_shadow_suspects++;
          blind.push({ kind: 'closed_shadow_suspect', reason: 'custom element renders with size but exposes no open shadowRoot and no light DOM',
            tag: t, css: cssPath(el), frame_path: c.frame, box: { x: Math.round(rr.left + c.off.x), y: Math.round(rr.top + c.off.y), w: Math.round(rr.width), h: Math.round(rr.height) } });
        }
      }

      var myOut = [];
      var kidsRes = { inter: false };
      // recurse first (post-order needed for clickable promotion) but record element index order pre-order
      var preIndex = null;
      if (isInter || (role === 'generic' || role === 'group' || role === 'none' || role === 'paragraph') && (isFocusable(el))) {
        preIndex = elements.length;
        elements.push(null);   // placeholder to keep document order
        nodes.push(el);
      }
      var sub = [];
      var childInter = false;
      (function () {
        var res = walkChildrenTracked(el, childCtx, sub);
        childInter = res;
      })();

      var promote = false;
      if (preIndex !== null && !isInter) {
        // page.py collapse(): focusable generic/group/none with a name and no interactive descendants -> 'clickable'
        promote = !childInter;
      }

      if (preIndex !== null && (isInter || promote)) {
        var erole = isInter ? role : 'clickable';
        var tn2 = now();
        var nm = computeName(el, erole, opts);
        T.names += now() - tn2;
        if (!isInter && !nm.name) {
          elements[preIndex] = undefined;   // unnamed focusable generic: not an element (same as page.py)
        } else {
          var tv2 = now();
          var hid = getHidden();
          var selEl = (t === 'option') ? M('Element', 'closest', el, ['select']) : null;
          if (selEl) hid = axHidden(selEl, c);
          var vis = visibility(el, c, hid);
          T.vis += now() - tv2;
          var st = statesOf(el, erole, c);
          var rec = {
            role: isInter ? erole : null,
            name: nm.name,
            name_src: nm.src,
            within: c.within,
            states: st,
            vis: vis.flags,
            box: vis.box,
            tag: t,
            interaction: interactionOf(erole, st),
            frame_path: c.frame,
            shadow_path: c.shadow,
            region: c.region,
          };
          if (t === 'a' && el.href) rec.href = el.href;
          if (t === 'input') rec.input_type = sLower(attr(el, 'type') || 'text');
          var vk = valueKind(el, erole);
          if (vk) rec.value_kind = vk;
          var ph = attr(el, 'placeholder');
          if (ph) rec.placeholder = ph;
          if (t === 'select') rec.options = Array.prototype.slice.call(el.options, 0, 50).map(function (o) { return normWs(o.label || o.textContent); });
          if (t === 'option' && selEl) rec.native_option = true;
          rec._el = el;
          elements[preIndex] = rec;
          if (!vis.flags.ax_included) { /* hidden elements are still listed (widget may need them) */ }
          else {
            inc(counts.roles, rec.role || 'clickable');
            var lbl = (rec.role || 'clickable') + ':' + mask(rec.name);
            if (st.expanded === true) expanded.push(lbl);
            // rev2 ui.selected: tab + aria-selected=true, or option inside listbox/combobox + aria-selected=true.
            // Never: checked checkbox/radio, native <select> choice, treeitem/gridcell/row selection (form/content values).
            if (attr(el, 'aria-selected') === 'true' && (rec.role === 'tab' ||
                (rec.role === 'option' && !rec.native_option && M('Element', 'closest', el, ['[role=listbox],[role=combobox]'])))) selected.push(lbl);
            if (st.current) current.push(lbl);      // aria-current (page/step/location/date/time/true) -> ui.current
          }
          isInter = true;
        }
      }

      // overlays: popover / visible menu & listbox (page.py OVERLAY = dialog, alertdialog, menu, listbox)
      if (!isLandmark && (role === 'menu' || role === 'listbox' || safeMatches(el, ':popover-open')) && t !== 'select' && !getHidden()) {
        var r2 = M('Element', 'getBoundingClientRect', el);
        if (r2.width > 0 && r2.height > 0) overlays.push((role === 'generic' ? 'popover' : role) + ':' + mask(computeName(el, role, opts).name));
      }
      if (!isLandmark && attr(el, 'aria-modal') === 'true' && !getHidden()) overlays.push(role + ':' + mask(computeName(el, role, opts).name));

      // skeleton
      if (isHeading && !getHidden()) inc(counts.headings, 'h' + (attr(el, 'aria-level') || (/^h[1-6]$/.test(t) ? t[1] : '2')));
      var token = null;
      if (isLandmark && !getHidden()) token = role + (lmName && mask(lmName).length <= 40 ? ':' + mask(lmName) : '');
      else if (isHeading && !getHidden()) token = 'h' + (attr(el, 'aria-level') || (/^h[1-6]$/.test(t) ? t[1] : '2'));
      else if (isInter && preIndex !== null && elements[preIndex] && elements[preIndex].vis.ax_included) {
        var er = elements[preIndex];
        var rn = er.role || 'clickable';
        token = rn + (FUNCTIONAL[rn] && mask(er.name).length <= 40 ? ':' + mask(er.name) : '');
      } else if (isStruct && !getHidden()) token = role;
      if (token) {
        var node = { r: token, k: sub };
        if (isLandmark) { node.reg = childCtx.region; regionNodes.push(node); }
        if (isLandmark && c.within.length === 0) skelLandmarks.push(node);
        out.push(node);
      } else if (sub.length >= 2 && (role === 'generic' || role === 'group' || role === 'none' || role === 'paragraph')) {
        out.push({ r: 'g', k: sub });
      } else {
        for (var q = 0; q < sub.length; q++) out.push(sub[q]);
      }
      return { inter: isInter || childInter };
    }

    function walkChildrenTracked(el, ctx, out) {
      var any = false;
      var kids;
      function w(k, cx) { var r = walk(k, cx, out); if (r && r.inter) any = true; }
      var sr = G('Element', 'shadowRoot', el);
      if (sr) {
        counts.shadow_open++;
        var sctx = Object.assign({}, ctx, { shadow: ctx.shadow.concat([cssPath(el)]) });
        kids = kidEls(sr);
        for (var i = 0; i < kids.length; i++) w(kids[i], sctx);
        return any;
      }
      if (tag(el) === 'slot') {
        var as = [];
        try { as = M('HTMLSlotElement', 'assignedElements', el, [{ flatten: false }]); } catch (e) { as = []; }  // svg <slot>
        if (as.length) {
          var lctx = Object.assign({}, ctx, { shadow: ctx.shadow.slice(0, -1) });
          for (var j = 0; j < as.length; j++) w(as[j], lctx);
          return any;
        }
      }
      kids = kidEls(el);
      for (var k = 0; k < kids.length; k++) w(kids[k], ctx);
      return any;
    }

    function safeMatches(el, sel) { return safeMatchesG(el, sel); }

    function visibility(el, ctx, hidden) {
      var f = { ax_included: !hidden };
      var s = cs(el);
      var r = M('Element', 'getBoundingClientRect', el);
      var docEl = (ctx.doc || top).documentElement;
      var vw = (ctx.doc || top).defaultView.innerWidth, vh = (ctx.doc || top).defaultView.innerHeight;
      if (ctx.ariaHidden) f.aria_hidden = true;
      if (ctx.inert) f.inert = true;
      if (outsideModal(el, ctx)) { f.inert = true; f.outside_modal = true; }
      if (ctx.frameHidden) f.frame_hidden = true;
      if (s && s.visibility !== 'visible') f.visibility_hidden = true;
      if (!checkVis(el)) f.display_none = true;
      else if (!checkVis(el, { opacityProperty: true })) f.opacity0 = true;
      if (r.width === 0 || r.height === 0) f.size0 = true;
      var sx = (ctx.doc || top).defaultView.scrollX, sy = (ctx.doc || top).defaultView.scrollY;
      if (!f.display_none && !f.size0 && (r.right + sx <= 0 || r.bottom + sy <= 0 || r.left + sx >= Math.max(docEl.scrollWidth, vw) + 1000)) f.offscreen = true;
      if (s && !f.display_none && ((r.width <= 1 && r.height <= 1) || s.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%\)/.test(s.clipPath || ''))) f.clipped = true;
      f.in_viewport = !f.display_none && r.bottom > 0 && r.right > 0 && r.top < vh && r.left < vw && r.width > 0 && r.height > 0;
      if (f.ax_included && f.in_viewport && !f.opacity0 && !f.clipped) {
        var cx = Math.min(Math.max(r.left + r.width / 2, 0), vw - 1), cy = Math.min(Math.max(r.top + r.height / 2, 0), vh - 1);
        var hit = hitAt(el, cx, cy, ctx.doc || top);
        if (hit) {
          f.covered = true;
          var ov = M('Element', 'closest', hit, [LAYER_SEL]);
          f.covered_by = describe(ov || hit);
        }
      }
      f.visible = !!(f.ax_included && !f.opacity0 && !f.size0 && !f.offscreen && !f.clipped && !f.display_none);
      return { flags: f, box: { x: Math.round(r.left + ctx.off.x + (ctx.frame.length ? 0 : win.scrollX)), y: Math.round(r.top + ctx.off.y + (ctx.frame.length ? 0 : win.scrollY)), w: Math.round(r.width), h: Math.round(r.height) } };
    }

    function describe(el) {
      var s = tag(el);
      if (el.id) s += '#' + el.id;
      var r = attr(el, 'role');
      if (r) s += '[role=' + r + ']';
      var cl = (attr(el, 'class') || '').trim().split(/\s+/).slice(0, 2).filter(Boolean);
      if (cl.length) s += '.' + cl.join('.');
      return s;
    }

    var rootCtx = { within: [], frame: [], shadow: [], ariaHidden: false, inert: false, frameHidden: false, ariaDisabled: false, off: { x: 0, y: 0 }, doc: top,
      modal: modalOf(top), region: 'page' };
    var skel = [];
    if (top.body) walk(top.body, rootCtx, skel);

    // pointer-only candidates: cursor:pointer elements with no interactive role and no interactive ancestor/descendant
    // (custom widgets neither CDP AX nor this observer treats as actionable) -- only a count, it's a heuristic
    try {
      var all = top.body ? qsa(top.body, 'div,span,li,img,svg,i') : [];
      var lim = Math.min(all.length, 4000);
      for (var pi = 0; pi < lim; pi++) {
        var pe = all[pi];
        var ps = cs(pe);
        if (!ps || ps.cursor !== 'pointer') continue;
        if (parentEl(pe) && cs(parentEl(pe)) && cs(parentEl(pe)).cursor === 'pointer') continue;
        if (M('Element', 'closest', pe, ['a[href],button,input,select,textarea,summary,[role],[tabindex]'])) continue;
        if (qs(pe, 'a[href],button,input,select,textarea,summary,[tabindex]')) continue;
        counts.pointer_only++;
      }
    } catch (e) { /* ignore */ }

    // compact, finalize elements: nth among same (role, masked name, landmark path)
    var finalEls = [], seen = {};
    for (var i = 0; i < elements.length; i++) {
      var e = elements[i];
      if (!e) continue;
      var ctxs = 'page' + e.within.map(function (w) { return '>' + (w.name ? w.role + ':' + mask(w.name) : w.role); }).join('');
      var base = ctxs + '|' + (e.role || 'clickable') + '|' + mask(e.name);
      // nth over ax_included elements only (hidden ones get their own counter so visible nth is stable)
      var nk = (e.vis.ax_included ? 'v|' : 'h|') + e.frame_path.join('>') + '|' + base;
      var nth = seen[nk] || 0;
      seen[nk] = nth + 1;
      e.name_masked = mask(e.name);
      e.ctx = ctxs;
      e.nth = nth;
      e.key_src = base + '|' + nth;     // element_key = sha1(key_src)[:12] (schema §3, computed by builder; widget via crypto.subtle)
      // schema Locator = {role, name, name_match:'masked', within, nth, css, xpath, frame_path} (all present on the element)
      e.css = cssPath(e._el);
      e.xpath = xPath(e._el);
      if (!includeHidden && !e.vis.ax_included) continue;
      e.i = finalEls.length;
      finalEls.push(e);
    }
    var domNodes = finalEls.map(function (e) { return e._el; });
    finalEls.forEach(function (e) { delete e._el; });

    // skeleton: collapse runs of identical siblings (count-insensitive), hash
    // mode 0 = full skeleton; mode 1 = region-cut: a nested landmark (another region) is a placeholder token, so
    // per-region part hashes are disjoint and a volatile child region does not change its parent's hash.
    function sig(n, nameless, mode, isTop) {
      mode = mode || 0;
      if (mode === 1 && n.reg && !isTop) return (nameless ? n.r.split(':')[0] : n.r) + '[R]';
      var mk = '_s' + mode + (nameless ? '1' : '0');
      if (n[mk] !== undefined) return n[mk];
      var r = nameless ? n.r.split(':')[0] : n.r;
      var lp = !!LISTLIKE[n.r.split(':')[0]];
      var ks = collapseKids(n.k, nameless || lp, lp, mode);
      var v = r + (ks.length ? '(' + ks.join(',') + ')' : '');
      if (!isTop) n[mk] = v;
      return v;
    }
    // items of list-like parents always collapse (even a single item), so 1 / 5 / 20 items give the same skeleton
    function collapseKids(kids, nameless, listParent, mode) {
      var sigs = kids.map(function (k) { return sig(k, nameless, mode); });
      var nl = kids.map(function (k) { return sig(k, true, mode); });
      var out = [];
      for (var a = 0; a < kids.length;) {
        var b = a + 1;
        while (b < kids.length && nl[b] === nl[a]) b++;
        if (b - a >= 2 || listParent) out.push(nl[a] + '*'); else out.push(sigs[a]);
        a = b;
      }
      // drop consecutive duplicates produced by collapse
      return out.filter(function (s, idx) { return idx === 0 || s !== out[idx - 1]; });
    }
    var tsk = now();
    var skelTop = collapseKids(skel, false);
    var skeletonStr = skelTop.join(',');
    var features = {}, partFeatures = {};
    function feat(nodes, path, nameless, listParent, reg) {
      var nl = nodes.map(function (k) { return sig(k, true); });
      for (var a = 0; a < nodes.length; a++) {
        if (a > 0 && nl[a] === nl[a - 1]) continue;
        var rep = listParent || (a + 1 < nodes.length && nl[a + 1] === nl[a]);
        var nm = (nameless || rep) ? nodes[a].r.split(':')[0] : nodes[a].r;
        var p = path + '/' + nm + (rep ? '*' : '');
        var fh = hash16(p).slice(0, 8);
        var rg = nodes[a].reg || reg;
        features[fh] = 1;
        var lp = !!LISTLIKE[nodes[a].r.split(':')[0]];
        feat(nodes[a].k, p, nameless || rep || lp, lp, rg);
      }
    }
    feat(skel, '', false, false, 'page');
    // per-region features (own pass; hashes live in their own space, not a subset of `features`): a landmark node is
    // never skipped or '*'-collapsed against an identical sibling landmark, and siblings are compared region-cut,
    // so each region's features depend only on that region (and its path).
    function featR(nodes, path, nameless, listParent, reg) {
      var nl = nodes.map(function (k) { return sig(k, true, 1); });
      for (var a = 0; a < nodes.length; a++) {
        var isReg = !!nodes[a].reg;
        if (!isReg && a > 0 && nl[a] === nl[a - 1] && !nodes[a - 1].reg) continue;
        var rep = !isReg && (listParent || (a + 1 < nodes.length && nl[a + 1] === nl[a] && !nodes[a + 1].reg));
        var nm = isReg ? nodes[a].r : ((nameless || rep) ? nodes[a].r.split(':')[0] : nodes[a].r);
        var p = path + '/' + nm + (rep ? '*' : '');
        var rg = isReg ? nodes[a].reg : reg;
        (partFeatures[rg] = partFeatures[rg] || {})[hash16(p).slice(0, 8)] = 1;
        var lp = !!LISTLIKE[nodes[a].r.split(':')[0]];
        featR(nodes[a].k, p, isReg ? lp : (nameless || rep || lp), lp, rg);
      }
    }
    featR(skel, '', false, false, 'page');
    // parts: region key -> hash16 of the region-cut skeleton ('page' = everything outside landmarks, with landmark
    // placeholders). Disjoint, so a builder can drop volatile regions (State.volatile_regions) and still compare the rest.
    var parts = { page: hash16(sig({ r: 'page', k: skel }, false, 1, true)) };
    regionNodes.forEach(function (n) { parts[n.reg] = hash16(sig(n, false, 1, true)); });
    var pf = {};
    Object.keys(partFeatures).sort().forEach(function (k) { pf[k] = Object.keys(partFeatures[k]).sort(); });
    var tskel = now() - tsk;

    if (opts.debug) root.__axisObsNodes = domNodes;

    var vp = { w: win.innerWidth, h: win.innerHeight, sx: win.scrollX, sy: win.scrollY };
    var out = {
      observer: VERSION,
      url: top.location ? top.location.href : '',
      title: top.title,
      viewport: vp,
      ui: { overlays: uniqSort(overlays), expanded: uniqSort(expanded), selected: uniqSort(selected), current: uniqSort(current) },
      signature: { skeleton_hash: hash16(skeletonStr), features: Object.keys(features).sort(), parts: parts, part_features: pf },
      integrity: integrity,
      counts: counts,
      blind_spots: blind,
      elements: finalEls,
      timing_ms: { total: +(now() - T.start).toFixed(2), names: +T.names.toFixed(2), visibility: +T.vis.toFixed(2), skeleton: +tskel.toFixed(2) },
    };
    if (opts.skeletonString) out.signature.skeleton = skeletonStr;
    counts.elements = finalEls.length;
    counts.elements_ax = finalEls.filter(function (e) { return e.vis.ax_included; }).length;
    counts.elements_visible = finalEls.filter(function (e) { return e.vis.visible; }).length;
    counts.elements_covered = finalEls.filter(function (e) { return e.vis.covered; }).length;
    return out;
  }

  function modalOf(doc) {
    try { return qs(doc, 'dialog:modal') || null; } catch (e) { return null; }
  }

  // ───────────────────────── integrity check ─────────────────────────
  // Are the page-realm natives the observer could touch still native? Uses the clean realm's Function.prototype.toString
  // (the page's own toString could lie). Limits: a Proxy around a native, or a patch installed with a native-looking
  // toString in the *clean* realm, is not detectable from page JS; instance-level shadowing is checked only on
  // document / documentElement / body.
  var INTEGRITY_TARGETS = (function () {
    var t = [];
    GETTERS.forEach(function (p) { t.push([p[0], p[1], 'get']); });
    METHODS.forEach(function (p) { t.push([p[0], p[1], 'value']); });
    [['HTMLElement', 'isContentEditable', 'get'], ['HTMLElement', 'inert', 'get'], ['Element', 'id', 'get'],
      ['HTMLInputElement', 'value', 'get'], ['HTMLInputElement', 'checked', 'get'], ['HTMLInputElement', 'labels', 'get'],
      ['HTMLSelectElement', 'selectedOptions', 'get'], ['HTMLSelectElement', 'options', 'get'],
      ['HTMLAnchorElement', 'href', 'get'], ['HTMLIFrameElement', 'contentDocument', 'get'],
      ['Node', 'ownerDocument', 'get'], ['Document', 'createElement', 'value'],
      ['Array', 'map', 'value'], ['Array', 'forEach', 'value'], ['Array', 'filter', 'value'], ['Array', 'join', 'value'],
      ['Array', 'push', 'value'], ['Array', 'concat', 'value'], ['Array', 'slice', 'value'],
      ['Function', 'toString', 'value'], ['Function', 'call', 'value'], ['Function', 'apply', 'value'],
      ['RegExp', 'test', 'value'], ['RegExp', 'exec', 'value'], ['WeakMap', 'get', 'value'], ['WeakMap', 'set', 'value'],
      ['Set', 'has', 'value'], ['Set', 'add', 'value'], ['String', 'slice', 'value']].forEach(function (x) { t.push(x); });
    return t;
  })();
  var STATIC_TARGETS = [['Object', 'assign'], ['Object', 'keys'], ['Reflect', 'apply'], ['Math', 'imul'], ['JSON', 'stringify']];

  function checkIntegrity(win) {
    var t0 = now();
    var polluted = [];
    var toStr = R ? function (f) { return R.apply(R.toString, f, []); } : function (f) { return Function.prototype.toString.call(f); };
    function isNative(fn) {
      if (typeof fn !== 'function') return false;
      try { return toStr(fn).indexOf('[native code]') >= 0; } catch (e) { return false; }
    }
    var gOPD = R ? R.gOPD : Object.getOwnPropertyDescriptor;
    var checked = 0;
    INTEGRITY_TARGETS.forEach(function (x) {
      var C = win[x[0]];
      if (!C || !C.prototype) return;
      checked++;
      var name = x[0] + '.prototype.' + x[1];
      var d = gOPD(C.prototype, x[1]);
      if (!d) { polluted.push(name + ' (missing)'); return; }
      if (x[2] === 'get') { if (!isNative(d.get)) polluted.push(name + (d.get ? ' (getter replaced)' : ' (accessor -> data property)')); }
      else if (!isNative(d.value)) polluted.push(name + ' (replaced)');
    });
    STATIC_TARGETS.forEach(function (x) {
      var O = win[x[0]];
      if (!O) return;
      checked++;
      if (!isNative(O[x[1]])) polluted.push(x[0] + '.' + x[1] + ' (replaced)');
    });
    checked++;
    if (!isNative(win.getComputedStyle)) polluted.push('window.getComputedStyle (replaced)');
    // instance-level shadowing on the nodes every walk starts from
    var doc = win.document;
    [['document', doc], ['documentElement', doc && doc.documentElement], ['body', doc && doc.body]].forEach(function (p) {
      if (!p[1]) return;
      ['getAttribute', 'hasAttribute', 'querySelector', 'querySelectorAll', 'getElementById', 'children', 'childNodes', 'firstChild'].forEach(function (k) {
        checked++;
        if (gOPD(p[1], k)) polluted.push(p[0] + '.' + k + ' (own property shadows prototype)');
      });
    });
    var neutralized = [], unprotected = [];
    polluted.forEach(function (p) {
      var key = p.split(' ')[0];
      // with a clean realm the observer calls prototype functions directly, so instance-level shadowing is bypassed too
      if (R && (PROTECTED[key] || /^(document|documentElement|body)\./.test(key))) neutralized.push(p); else unprotected.push(p);
    });
    return { ok: unprotected.length === 0, clean_realm: !!R, realm: REALM_INFO, checked: checked, polluted: polluted,
      neutralized: neutralized, unprotected_polluted: unprotected, ms: +(now() - t0).toFixed(2) };
  }

  // ───────────────────────── stability over N loads (pure; builder: same page loaded N times) ─────────────────────────
  // snaps: array of observer outputs of the same URL. Element identity = frame_path + key_src (role|masked name|ctx|nth).
  // Returns per-element {key_src, frame_path, region, role, name_masked, seen, loads, stable, decision} and per-region
  // {region, elements, unstable, ratio, volatile, part_hash_variants, slot}. Builder rule (schema §2.2 rev2):
  //   stable (seen/loads >= threshold) -> 'concrete'
  //   unstable, region has >= 2 unstable elements of the slot role -> 'collapse' into ONE collection_item slot per region
  //   otherwise unstable -> 'drop' (one-off content link / ad / rotating banner)
  //   region volatile when unstable/elements > volatileRatio
  function stability(snaps, o) {
    o = o || {};
    var thr = o.threshold == null ? 0.8 : o.threshold, vr = o.volatileRatio == null ? 0.5 : o.volatileRatio;
    var loads = snaps.length, byKey = {}, order = [];
    snaps.forEach(function (s) {
      var once = {};
      s.elements.forEach(function (e) {
        if (!e.vis.ax_included) return;
        var k = e.frame_path.join('>') + '#' + e.key_src;
        if (once[k]) return;
        once[k] = 1;
        if (!byKey[k]) { byKey[k] = { key_src: e.key_src, frame_path: e.frame_path, region: e.region || 'page', role: e.role || null,
          name_masked: e.name_masked, seen: 0, loads: loads }; order.push(k); }
        byKey[k].seen++;
      });
    });
    var regions = {};
    order.forEach(function (k) {
      var e = byKey[k];
      e.stable = e.seen / loads >= thr;
      var r = regions[e.region] = regions[e.region] || { region: e.region, elements: 0, unstable: 0, roles: {} };
      r.elements++;
      if (!e.stable) { r.unstable++; r.roles[e.role || 'clickable'] = (r.roles[e.role || 'clickable'] || 0) + 1; }
    });
    Object.keys(regions).forEach(function (k) {
      var r = regions[k];
      r.ratio = +(r.unstable / r.elements).toFixed(4);
      r.volatile = r.ratio > vr;
      var hv = {};
      snaps.forEach(function (s) { var h = s.signature.parts && s.signature.parts[k]; hv[h || '-'] = 1; });
      r.part_hash_variants = Object.keys(hv).length;
      var best = null;
      Object.keys(r.roles).sort().forEach(function (ro) { if (best === null || r.roles[ro] > r.roles[best] || (r.roles[ro] === r.roles[best] && ro === 'link')) best = ro; });
      r.slot = best && r.roles[best] >= 2 ? { role: best === 'clickable' ? null : best, members: r.roles[best] } : null;
      delete r.roles;
    });
    var els = order.map(function (k) {
      var e = byKey[k], r = regions[e.region];
      e.decision = e.stable ? 'concrete' : (r.slot && (e.role || null) === r.slot.role ? 'collapse' : 'drop');
      return e;
    });
    var regs = Object.keys(regions).sort().map(function (k) { return regions[k]; });
    return { loads: loads, threshold: thr, volatile_ratio: vr, elements: els, regions: regs,
      volatile_regions: regs.filter(function (r) { return r.volatile; }).map(function (r) { return r.region; }) };
  }

  function uniqSort(a) { var s = {}; a.forEach(function (x) { s[x] = 1; }); return Object.keys(s).sort(); }

  // ───────────────────────── locator resolver (widget + builder replay use the same code) ─────────────────────────
  // returns {index, candidates, via} against a fresh observation (or a given one)
  function sameWithin(a, b) {
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i].role !== b[i].role) return false;
      if (mask(a[i].name || '') !== mask(b[i].name || '')) return false;
    }
    return true;
  }
  function resolve(loc, obs) {
    obs = obs || observe({});
    var cands = obs.elements.filter(function (e) {
      if (!e.vis.ax_included) return false;
      if ((e.role || null) !== (loc.role || null)) return false;
      if ((loc.frame_path || []).join('>') !== e.frame_path.join('>')) return false;
      if (!sameWithin(e.within, loc.within || [])) return false;
      if (loc.name_match === 'exact') return e.name === loc.name;
      if (loc.name_match === 'slot') return true;
      return mask(e.name) === mask(loc.name || '');
    });
    if (cands.length === 1) return { index: cands[0].i, candidates: 1, via: 'role_name' };
    if (cands.length > 1) {
      var n = loc.nth || 0;
      return { index: n < cands.length ? cands[n].i : null, candidates: cands.length, via: 'role_name_nth' };
    }
    return { index: null, candidates: 0, via: 'miss' };
  }
  // css fallback (schema rev3 Locator.shadow_path): walk frame_path (same-origin iframes) then shadow_path (open shadow
  // roots, outermost first); loc.css is relative to the innermost root. Returns the matching elements (may be empty).
  function queryCss(loc) {
    if (!loc || !loc.css) return [];
    var r = document;
    try {
      (loc.frame_path || []).forEach(function (sel) { var f = r && qs(r, sel); r = f ? f.contentDocument : null; });
      (loc.shadow_path || []).forEach(function (sel) { var h = r && qs(r, sel); r = h ? G('Element', 'shadowRoot', h) : null; });
      return r ? Array.prototype.slice.call(qsa(r, loc.css)) : [];
    } catch (e) { return []; }
  }
  function resolveAll(locs) {
    var obs = observe({});
    return locs.map(function (l) { return resolve(l, obs); });
  }

  // debug: explain how the observer sees an arbitrary element (used by the comparison harness)
  function inspect(el) {
    styleCache = new WeakMap();
    // Nodes handed in from CDP can live in a user-agent shadow root (e.g. <input type=date> spinbuttons).
    // Page JS can never reach those; calling getRootNode() on them hangs the renderer (Chromium 156, measured), so bail out.
    var shadowMode = null;
    for (var q = el; q; q = q.parentNode) {
      if (q.nodeType === 11 && q.host) {
        var h = q.host;
        if (h.shadowRoot === q) { shadowMode = shadowMode || 'open'; q = h; continue; }
        if (/^(input|select|textarea|video|audio|meter|progress|img|marquee|details|summary)$/.test(tag(h))) {
          return { ua_shadow: true, host_tag: tag(h), tag: tag(el), interactive: false, ax_hidden: false };
        }
        shadowMode = 'closed';
        q = h;
      }
      if (!q.parentNode) break;
    }
    var role = roleOf(el);
    var ah = false, inert = false;
    for (var p = el; p; p = parentComposed(p)) {
      if (attr(p, 'aria-hidden') === 'true') ah = true;
      if (p.inert || hasAttr(p, 'inert')) inert = true;
    }
    var ctx = { ariaHidden: ah, inert: inert, frameHidden: false };
    var nm = computeName(el, INTERACTIVE[role] ? role : 'clickable', { maxNameLen: 400 });
    var s = cs(el);
    return { role: role, interactive: !!INTERACTIVE[role], focusable: isFocusable(el) || nativelyFocusable(el), name: nm.name, name_src: nm.src,
      ax_hidden: axHidden(el, ctx), aria_hidden: ah, inert: inert, display: s && s.display, visibility: s && s.visibility,
      check_visibility: checkVis(el), tag: tag(el), in_shadow: !!shadowMode, shadow_closed: shadowMode === 'closed',
      in_native_select: !!(el.closest && el.closest('select')), outer: (el.outerHTML || '').slice(0, 200) };
  }

  // widget occlusion check: hit-test el's center (the observer's flags.covered rule) and 4 inner points.
  // -> {measured, covered (center covered), free (uncovered points of n), hit, layer}. layer = the covering dialog/popover
  // (LAYER_SEL) or the nearest position:fixed/sticky ancestor of hit (cookie banner, sticky bar); null for a plain sibling.
  function hitTest(el) {
    styleCache = new WeakMap();
    var doc = el.ownerDocument || document, win = doc.defaultView || root;
    var r = M('Element', 'getBoundingClientRect', el), vw = win.innerWidth, vh = win.innerHeight;
    var out = { measured: false, covered: false, free: 0, n: 0, hit: null, layer: null };
    var cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (!r.width || !r.height || cx < 0 || cy < 0 || cx >= vw || cy >= vh) return out;
    out.measured = true;
    [[0.5, 0.5], [0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]].forEach(function (p, i) {
      var x = Math.min(Math.max(r.left + r.width * p[0], 0), vw - 1), y = Math.min(Math.max(r.top + r.height * p[1], 0), vh - 1);
      var h = hitAt(el, x, y, doc);
      out.n++;
      if (!h) out.free++;
      else if (i === 0) { out.covered = true; out.hit = h; }
    });
    if (out.hit) {
      out.layer = M('Element', 'closest', out.hit, [LAYER_SEL]);
      for (var p = out.hit; !out.layer && p && nt(p) === 1 && tag(p) !== 'body'; p = parentComposed(p)) {
        var pos = null;
        try { pos = pv(gcs(p), 'position'); } catch (e) { pos = null; }
        if (pos === 'fixed' || pos === 'sticky') out.layer = p;
      }
    }
    return out;
  }

  observe.resolve = resolve;
  observe.resolveAll = resolveAll;
  observe.hitTest = hitTest;
  observe.queryCss = queryCss;
  observe.inspect = inspect;
  observe.mask = mask;
  observe.hash16 = hash16;
  observe.stability = stability;
  observe.integrity = function () { if (!R) { R = buildRealm(document); if (R) R.doc = document; } return checkIntegrity(root); };
  observe.version = VERSION;
  root.axisObserve = observe;
  return observe;
})(typeof globalThis !== 'undefined' ? globalThis : this)
