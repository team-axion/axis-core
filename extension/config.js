// 확장 설정: 페이지 주소 패턴 -> 지도 site id. 위에서부터 처음 맞는 것. 바꾸면 chrome://extensions에서 새로고침.
// 패턴의 '*'는 아무 글자. 맞는 게 없으면 위젯을 안 넣는다. (manifest content_scripts.matches도 같이 넓혀야 함)
// lang: 'ko' | 'en' (사이트별로 sites[i].lang도 됨). test: true면 shadow root open (자동 테스트용. 배포본에 있으면 scripts/check_release.py·pack_extension.py가 막음)
globalThis.AXIS_EXT_CONFIG = {
  server: 'http://127.0.0.1:8765',
  lang: 'ko',
  sites: [
    { match: 'http://127.0.0.1:8000/*', site: 'mini-admin' },
    { match: 'https://www.gov.uk/*', site: 'govuk-demo' }
  ]
};
