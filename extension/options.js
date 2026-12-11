// 확장 옵션: 서버가 알려 준 사이트 목록과 허용 상태를 보여 주기만 한다(읽기 전용).
(function () {
  var c = globalThis.AXIS_EXT_CONFIG || { server: '' };
  document.getElementById('ver').textContent = 'v' + chrome.runtime.getManifest().version;
  document.getElementById('server').textContent = c.server;
  var tb = document.getElementById('sites');
  function row(cells) {
    var tr = document.createElement('tr');
    cells.forEach(function (v, i) { var td = document.createElement('td'); td.textContent = v; if (i < 2) td.className = 'code'; tr.appendChild(td); });
    tb.appendChild(tr);
  }
  chrome.runtime.sendMessage({ axisSites: 'refresh' }, function (r) {
    if (chrome.runtime.lastError || !r || !r.ok) { row(['(서버에 연결하지 못했어요)', '', '']); return; }
    if (r.error) row(['(서버 응답 없음, 마지막 목록을 보여 줘요)', '', r.error]);
    if (!r.sites.length) row(['(지도가 있는 사이트가 없어요)', '', '']);
    r.sites.forEach(function (s) { row([s.origin, s.site, s.allowed ? '허용됨' : '허용 필요']); });
  });
})();
