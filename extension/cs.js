// content script (격리 월드): 설정에서 이 페이지의 site id를 찾고, 위젯이 서버와 말할 통로를 둔다.
// 페이지 출처에서 127.0.0.1로 직접 fetch하면 CORS/로컬 네트워크 접근 제한에 걸릴 수 있어서 백그라운드 서비스 워커가 대신 fetch한다.
(function () {
  var c = globalThis.AXIS_EXT_CONFIG;
  function glob(p) { return new RegExp('^' + p.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$'); }
  var hit = c && c.sites.filter(function (s) { return glob(s.match).test(location.href); })[0];
  if (!hit) return;
  globalThis.AXIS_WIDGET_CONFIG = {
    server: c.server, site: hit.site, client: 'extension',
    transport: function (path, body) {
      return new Promise(function (resolve, reject) {
        chrome.runtime.sendMessage({ axis: true, url: c.server + path, body: body }, function (r) {
          if (chrome.runtime.lastError) return reject(new Error(chrome.runtime.lastError.message));
          if (!r || !r.ok) return reject(new Error((r && r.error) || 'no response'));
          resolve(r.json);
        });
      });
    }
  };
})();
