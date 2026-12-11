// 백그라운드 서비스 워커.
//  1) content script가 서버로 보내는 요청을 대신 보낸다(설정의 서버 주소만).
//  2) 세션 토큰을 chrome.storage.session에 탭별로 둔다(페이지는 못 읽음, 브라우저를 닫으면 사라짐).
//  3) 서버 GET /sites(지도가 있는 사이트의 출처 -> site id)를 캐시하고, 사용자가 허용한 출처의 탭에만 위젯을 넣는다.
//     방문 주소는 서버로 보내지 않는다: 목록을 받아 와서 이 브라우저 안에서만 맞춘다.
importScripts('config.js');
var CFG = globalThis.AXIS_EXT_CONFIG;
var SERVER = String(CFG.server || '').replace(/\/+$/, '');
var SERVER_ORIGIN = (function () { try { return new URL(SERVER).origin; } catch (e) { return ''; } })();
var SITES_KEY = 'axisSites';
var FILES = ['config.js', 'observer.js', 'cs.js', 'axis-widget.js'];

function allowedUrl(u) { try { return !!SERVER_ORIGIN && new URL(u).origin === SERVER_ORIGIN; } catch (e) { return false; } }
function tabKey(sender, key) { return 'tab' + sender.tab.id + ':' + String(key); }
// 권한 패턴은 포트를 못 쓰므로 scheme://host/* (Chrome은 포트를 무시한다). 주입 판정은 아래에서 출처(포트 포함)가 정확히 같을 때만.
function permPattern(origin) { var u = new URL(origin); return u.protocol + '//' + u.hostname + '/*'; }

// ───── 사이트 목록(서버 + 설정의 개발용 sites) ─────
function fetchSites() {
  var ctl = new AbortController(), t = setTimeout(function () { ctl.abort(); }, 8000);
  return fetch(SERVER + '/sites', { signal: ctl.signal }).then(function (r) {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  }).finally(function () { clearTimeout(t); });
}
function merge(list) {
  var out = [], seen = {};
  (list || []).concat((CFG.sites || []).map(function (s) { return { site: s.site, origin: s.origin, version_id: null, dev: true }; }))
    .forEach(function (s) {
      if (!s || typeof s.site !== 'string' || typeof s.origin !== 'string') return;
      var o; try { o = new URL(s.origin).origin; } catch (e) { return; }
      if (o === SERVER_ORIGIN || seen[o]) return;       // 같은 출처가 여럿이면 첫 번째(서버가 이름순으로 줌)
      seen[o] = 1;
      out.push({ site: s.site, origin: o, version_id: s.version_id || null, dev: !!s.dev });
    });
  return out;
}
function getSites(force) {
  var ttl = (CFG.sitesTtlMin || 10) * 60000;
  return chrome.storage.local.get(SITES_KEY).then(function (st) {
    var c = st[SITES_KEY];
    if (!force && c && Date.now() - c.at < ttl) return { sites: merge(c.raw), at: c.at, error: null };
    return fetchSites().then(function (j) {
      var raw = (j && j.sites) || [], o = {};
      o[SITES_KEY] = { at: Date.now(), raw: raw };
      return chrome.storage.local.set(o).then(function () { return { sites: merge(raw), at: o[SITES_KEY].at, error: null }; });
    }).catch(function (e) {
      // 서버가 안 되면 마지막 목록을 쓴다(오래됐어도 위젯 자체가 서버를 못 만나면 스스로 안내한다)
      return { sites: merge(c && c.raw), at: c ? c.at : 0, error: String(e && e.message || e) };
    });
  });
}
function withPerm(list) {
  return Promise.all(list.map(function (s) {
    return chrome.permissions.contains({ origins: [permPattern(s.origin)] })
      .then(function (ok) { return Object.assign({}, s, { allowed: ok }); }, function () { return Object.assign({}, s, { allowed: false }); });
  }));
}

// ───── 주입 ─────
function setHit(hit) {
  if (globalThis.__axisExtInjected) return false;
  globalThis.__axisExtInjected = true;
  globalThis.AXIS_EXT_HIT = hit;
  return true;
}
function maybeInject(tabId, url) {
  if (!/^https?:/i.test(url || '')) return Promise.resolve();
  var o; try { o = new URL(url).origin; } catch (e) { return Promise.resolve(); }
  if (o === SERVER_ORIGIN) return Promise.resolve();
  return getSites(false).then(function (r) {
    var hit = r.sites.filter(function (s) { return s.origin === o; })[0];
    if (!hit) return null;
    return chrome.permissions.contains({ origins: [permPattern(o)] }).then(function (ok) { return ok ? hit : null; });
  }).then(function (hit) {
    if (!hit) return null;
    return chrome.scripting.executeScript({ target: { tabId: tabId }, func: setHit, args: [{ site: hit.site, lang: CFG.lang }] })
      .then(function (res) {
        if (!res || !res[0] || !res[0].result) return null;              // 이미 넣었음
        return chrome.scripting.executeScript({ target: { tabId: tabId }, files: FILES });
      });
  }).catch(function (e) {  /* 탭이 닫혔거나 주입 불가 페이지 */ });
}
chrome.tabs.onUpdated.addListener(function (tabId, info, tab) {
  if (info.status === 'complete' && tab && tab.url) maybeInject(tabId, tab.url);
});
function sweepTabs() {
  chrome.tabs.query({}, function (tabs) { (tabs || []).forEach(function (t) { if (t.url) maybeInject(t.id, t.url); }); });
}
chrome.permissions.onAdded.addListener(sweepTabs);
// 확장을 설치/재시작할 때 이미 열려 있던 탭에도 넣는다(탭 로드 이벤트를 못 받았으니까)
chrome.runtime.onInstalled.addListener(function () { getSites(true).then(sweepTabs); });
chrome.runtime.onStartup.addListener(function () { getSites(true).then(sweepTabs); });

// ───── 메시지 ─────
chrome.runtime.onMessage.addListener(function (msg, sender, reply) {
  if (msg && msg.axisSites && !sender.tab) {                    // 팝업/옵션 페이지 전용(content script는 못 부름)
    getSites(msg.axisSites === 'refresh').then(function (r) {
      return withPerm(r.sites).then(function (sites) { reply({ ok: true, sites: sites, at: r.at, error: r.error, server: SERVER }); });
    });
    return true;
  }
  if (msg && msg.axisStore && sender.tab) {
    var k = tabKey(sender, msg.key), st = chrome.storage.session, o = {};
    var p = msg.axisStore === 'get' ? st.get(k).then(function (r) { return r[k] || null; })
      : msg.axisStore === 'set' ? (o[k] = String(msg.value), st.set(o)) : st.remove(k);
    p.then(function (v) { reply({ ok: true, json: v === undefined ? null : v }); },
      function (e) { reply({ ok: false, error: String(e && e.message || e) }); });
    return true;
  }
  if (!msg || !msg.axis || !allowedUrl(msg.url)) return false;
  fetch(msg.url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(msg.body) })
    .then(function (r) {
      return r.json().then(function (j) { reply(r.ok ? { ok: true, json: j } : { ok: false, status: r.status, error: j.detail || String(r.status) }); });
    })
    .catch(function (e) { reply({ ok: false, error: String(e && e.message || e) }); });
  return true;   // 비동기 reply
});
// 탭을 닫으면 그 탭 토큰도 지운다
chrome.tabs.onRemoved.addListener(function (tabId) {
  chrome.storage.session.get(null).then(function (all) {
    var dead = Object.keys(all).filter(function (k) { return k.indexOf('tab' + tabId + ':') === 0; });
    if (dead.length) chrome.storage.session.remove(dead);
  });
});
