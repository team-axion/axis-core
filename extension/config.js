// 확장 설정. 서버가 GET /sites로 주는 '지도가 있는 사이트'에만 도움 버튼이 뜬다(사이트 목록을 이 파일에 적지 않는다).
// server: AXIS 서버 주소(https, 또는 개발용 loopback). 바꾸면 manifest.json host_permissions도 같은 주소로, chrome://extensions에서 새로고침.
// lang: 'ko' | 'en'.  sitesTtlMin: 서버 사이트 목록을 캐시하는 분.
// sites: 개발용으로 서버 목록에 더할 출처 [{ origin: 'http://127.0.0.1:8000', site: 'mini-admin' }]. 배포본은 빈 목록.
// test: true면 shadow root open (자동 테스트용. 배포본에 있으면 scripts/check_release.py·pack_extension.py가 막음)
globalThis.AXIS_EXT_CONFIG = {
  server: 'https://desktop-3u3ct3d.taile2e3e8.ts.net:10000',
  lang: 'ko',
  sitesTtlMin: 10,
  sites: []
};
