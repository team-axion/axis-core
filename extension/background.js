// 백그라운드 서비스 워커: content script의 서버 요청을 대신 보내고(host_permissions의 서버 주소만),
// 위젯 세션 토큰을 chrome.storage.session에 탭별로 둔다(페이지는 못 읽음, 브라우저를 닫으면 사라짐).
var ALLOWED = /^http:\/\/(127\.0\.0\.1|localhost):8765\//;
function tabKey(sender, key) { return 'tab' + sender.tab.id + ':' + String(key); }
chrome.runtime.onMessage.addListener(function (msg, sender, reply) {
  if (msg && msg.axisStore && sender.tab) {
    var k = tabKey(sender, msg.key), st = chrome.storage.session, o = {};
    var p = msg.axisStore === 'get' ? st.get(k).then(function (r) { return r[k] || null; })
      : msg.axisStore === 'set' ? (o[k] = String(msg.value), st.set(o)) : st.remove(k);
    p.then(function (v) { reply({ ok: true, json: v === undefined ? null : v }); },
      function (e) { reply({ ok: false, error: String(e && e.message || e) }); });
    return true;
  }
  if (!msg || !msg.axis || !ALLOWED.test(msg.url)) return false;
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
