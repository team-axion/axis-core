// 백그라운드 서비스 워커: content script의 서버 요청을 대신 보낸다(host_permissions의 서버 주소만).
var ALLOWED = /^http:\/\/(127\.0\.0\.1|localhost):8765\//;
chrome.runtime.onMessage.addListener(function (msg, sender, reply) {
  if (!msg || !msg.axis || !ALLOWED.test(msg.url)) return false;
  fetch(msg.url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(msg.body) })
    .then(function (r) { return r.json().then(function (j) { reply(r.ok ? { ok: true, json: j } : { ok: false, error: j.detail || String(r.status) }); }); })
    .catch(function (e) { reply({ ok: false, error: String(e && e.message || e) }); });
  return true;   // 비동기 reply
});
