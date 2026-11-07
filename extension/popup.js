// 확장 팝업: 이 탭이 설정(config.js)의 어느 지도에 해당하는지, 서버가 떠 있는지만 보여 준다. 페이지에는 아무것도 하지 않는다.
(function () {
  var c = globalThis.AXIS_EXT_CONFIG || { server: '', sites: [] };
  var $ = function (id) { return document.getElementById(id); };
  function glob(p) { return new RegExp('^' + p.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$'); }
  $('ver').textContent = 'v' + chrome.runtime.getManifest().version;
  $('lang').textContent = c.lang === 'en' ? 'English' : '한국어';
  chrome.tabs.query({ active: true, currentWindow: true }, function (tabs) {
    var url = tabs && tabs[0] && tabs[0].url || '';
    var hit = c.sites.filter(function (s) { return glob(s.match).test(url); })[0];
    $('site').textContent = hit ? hit.site : '설정에 없는 페이지';
    $('site').className = hit ? 'code' : '';
    if (!hit) $('hint').textContent = '이 페이지에는 도움 버튼이 뜨지 않아요. 사이트를 더하려면 설정을 보세요.';
    if (hit && hit.lang) $('lang').textContent = hit.lang === 'en' ? 'English' : '한국어';
  });
  var done = false;
  setTimeout(function () { if (!done) { done = true; bad('응답 없음'); } }, 3000);
  function bad(why) { $('srv').setAttribute('data-s', 'bad'); $('srv').textContent = '연결 안 됨 (' + why + ')'; }
  fetch(c.server + '/health').then(function (r) { return r.json(); }).then(function (j) {
    if (done) return;
    done = true;
    var n = (j.sites || []).length;
    $('srv').setAttribute('data-s', 'ok');
    $('srv').textContent = '연결됨, 지도 ' + n + '개';
  }).catch(function (e) { if (!done) { done = true; bad(String(e && e.message || e)); } });
  $('opt').addEventListener('click', function () { chrome.runtime.openOptionsPage(); });
})();
