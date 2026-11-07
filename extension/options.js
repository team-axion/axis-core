// 확장 옵션: config.js 내용을 표로 보여 주기만 한다(읽기 전용).
(function () {
  var c = globalThis.AXIS_EXT_CONFIG || { server: '', sites: [] };
  document.getElementById('ver').textContent = 'v' + chrome.runtime.getManifest().version;
  document.getElementById('server').textContent = c.server;
  var tb = document.getElementById('sites');
  c.sites.forEach(function (s) {
    var tr = document.createElement('tr');
    [s.match, s.site, (s.lang || c.lang) === 'en' ? 'English' : '한국어'].forEach(function (v, i) {
      var td = document.createElement('td');
      td.textContent = v;
      if (i < 2) td.className = 'code';
      tr.appendChild(td);
    });
    tb.appendChild(tr);
  });
})();
