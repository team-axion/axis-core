// 확장 팝업: 서버가 알려 준 '지도가 있는 사이트' 목록과 이 탭의 상태를 보여 주고, 사이트별로 허용을 받는다.
// 허용(chrome.permissions.request)은 사용자가 이 팝업에서 누를 때만 일어난다. 페이지에는 아무것도 하지 않는다.
(function () {
  var c = globalThis.AXIS_EXT_CONFIG || { server: '' };
  var $ = function (id) { return document.getElementById(id); };
  var tabOrigin = '';
  $('ver').textContent = 'v' + chrome.runtime.getManifest().version;
  $('lang').textContent = c.lang === 'en' ? 'English' : '한국어';
  function pat(origin) { var u = new URL(origin); return u.protocol + '//' + u.hostname + '/*'; }
  function bad(why) { $('srv').setAttribute('data-s', 'bad'); $('srv').textContent = '연결 안 됨 (' + why + ')'; }
  function render(r) {
    var ul = $('list'); ul.textContent = '';
    if (r.error) bad(r.error); else { $('srv').setAttribute('data-s', 'ok'); $('srv').textContent = '연결됨, 지도 ' + r.sites.length + '개'; }
    if (!r.sites.length) { var e = document.createElement('li'); e.className = 'empty'; e.textContent = '지도가 있는 사이트가 없어요.'; ul.appendChild(e); }
    var here = r.sites.filter(function (s) { return s.origin === tabOrigin; })[0];
    $('site').textContent = here ? here.site + (here.allowed ? '' : ' (허용 필요)') : '지도가 없는 페이지';
    $('site').className = here ? 'code' : '';
    r.sites.forEach(function (s) {
      var li = document.createElement('li'), box = document.createElement('div'), n = document.createElement('div'), o = document.createElement('div');
      n.className = 'n'; n.textContent = s.site; o.className = 'o'; o.textContent = s.origin;
      box.appendChild(n); box.appendChild(o); li.appendChild(box);
      if (s.allowed) { var on = document.createElement('span'); on.className = 'on'; on.textContent = '허용됨'; li.appendChild(on); }
      else {
        var b = document.createElement('button'); b.type = 'button'; b.textContent = '허용';
        b.addEventListener('click', function () {
          chrome.permissions.request({ origins: [pat(s.origin)] }, function (ok) { load('get'); });   // 사용자가 누른 직후에만 호출
        });
        li.appendChild(b);
      }
      ul.appendChild(li);
    });
  }
  function load(kind) {
    chrome.runtime.sendMessage({ axisSites: kind }, function (r) {
      if (chrome.runtime.lastError || !r || !r.ok) { bad(chrome.runtime.lastError ? chrome.runtime.lastError.message : '응답 없음'); return; }
      render(r);
    });
  }
  chrome.tabs.query({ active: true, currentWindow: true }, function (tabs) {
    try { tabOrigin = new URL(tabs && tabs[0] && tabs[0].url || '').origin; } catch (e) { tabOrigin = ''; }
    load('get');
  });
  $('refresh').addEventListener('click', function () { load('refresh'); });
})();
