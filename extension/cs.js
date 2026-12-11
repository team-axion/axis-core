// content script (격리 월드): 설정에서 이 페이지의 site id를 찾고, 위젯이 서버와 말할 통로와 저장소를 둔다.
// 페이지 출처에서 127.0.0.1로 직접 fetch하면 CORS/로컬 네트워크 접근 제한에 걸릴 수 있어서 백그라운드 서비스 워커가 대신 fetch한다.
// 세션 토큰은 페이지 sessionStorage가 아니라 백그라운드의 chrome.storage.session(탭별)에 둔다.
(function () {
  var c = globalThis.AXIS_EXT_CONFIG;
  // 어느 사이트인지는 background가 서버 목록(+사용자가 허용한 출처)으로 정해 이 파일보다 먼저 AXIS_EXT_HIT로 둔다.
  var hit = globalThis.AXIS_EXT_HIT;
  if (!c || !hit || typeof hit.site !== 'string') {
    // 위젯이 페이지 DOM에서 설정을 찾지 않게 표시(리뷰 2 B2)
    globalThis.AXIS_WIDGET_CONFIG = Object.freeze({ off: true });
    return;
  }
  function msg(m) {
    return new Promise(function (resolve, reject) {
      chrome.runtime.sendMessage(m, function (r) {
        if (chrome.runtime.lastError) return reject(new Error(chrome.runtime.lastError.message));
        if (!r || !r.ok) {
          var e = new Error((r && r.error) || 'no response');
          e.status = r && r.status;
          return reject(e);
        }
        resolve(r.json);
      });
    });
  }
  globalThis.AXIS_WIDGET_CONFIG = {
    server: c.server, site: hit.site, client: 'extension', lang: hit.lang || c.lang, test: c.test === true,
    transport: function (path, body) { return msg({ axis: true, url: c.server + path, body: body }); },
    store: {
      get: function (k) { return msg({ axisStore: 'get', key: k }); },
      set: function (k, v) { return msg({ axisStore: 'set', key: k, value: v }); },
      remove: function (k) { return msg({ axisStore: 'remove', key: k }); }
    }
  };
})();
