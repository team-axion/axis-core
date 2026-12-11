# 확장 프로그램 v0.4 (범용, 서버 사이트 목록 기반)

서버가 `GET /sites`로 알려 주는 '지도가 있는 사이트'에서만, 사용자가 사이트별로 허용한 경우에만 도움 버튼(위젯)을 넣는다.
서버(팀 공용): `https://desktop-3u3ct3d.taile2e3e8.ts.net:10000`. API 명세는 팀 문서 `api.md`(/sites, /session, /session/check ...).

## 흐름

1. background 서비스 워커가 `GET /sites`를 받아 `chrome.storage.local`에 캐시한다(10분, `config.js sitesTtlMin`). 설치·브라우저 시작 때 새로 받는다. 서버가 안 되면 마지막 목록을 쓴다.
2. 팝업(툴바 아이콘)이 목록과 허용 상태를 보여 준다. `허용`을 누르면 `chrome.permissions.request`가 그 사이트 하나만 묻는다(크롬 권한 창). 허용 전에는 그 사이트에 아무것도 넣지 않는다.
3. 탭 로드가 끝나면(`tabs.onUpdated`) 그 탭의 출처가 목록에 있고 허용된 경우에만 `chrome.scripting.executeScript`로 `config.js, observer.js, cs.js, axis-widget.js`를 격리 월드에 넣는다. 방문 주소는 서버로 보내지 않는다(목록을 받아 와서 브라우저 안에서만 맞춘다).
4. 위젯의 서버 요청(`/session`, `/session/check` ...)은 background가 대신 보낸다(설정의 서버 출처만). 세션 토큰은 `chrome.storage.session`에 탭별로 둔다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `config.js` | `server`, `lang`, `sitesTtlMin`, 개발용 `sites`(배포본은 빈 목록) |
| `manifest.json` | `host_permissions` = 서버 하나, `optional_host_permissions` = http/https 전체(사이트별 사용자 허용), 정적 content script 없음 |
| `background.js` | 사이트 목록 캐시, 권한 확인, 주입, 서버 요청 대행, 토큰 저장 |
| `cs.js` | background가 둔 `AXIS_EXT_HIT`(site, lang)로 위젯 설정을 만든다 |
| `popup.*`, `options.*` | 목록, 허용 버튼, 서버 상태 |

## 배포 검사(`axis/bundle/release.py`)가 바뀐 점

- `permissions`에 `scripting` 추가. `optional_host_permissions`는 `http://*/*`, `https://*/*` 두 패턴만. `config.js`의 `sites`는 비어 있어야 한다.
- 정적 `content_scripts`가 없어서 `<all_urls>`/all_frames 검사는 그대로 두되 해당 없음.

## 알려진 한계 [확인 안 한 것 포함]

- 허용 팝업은 자동 시험이 못 누른다. 시험(`tests/test_demo_e2e.py`)은 사본 manifest에 loopback 호스트 권한을 미리 넣는다. 사람이 크롬에서 허용을 눌러 보는 점검은 따로 필요하다.
- 권한 패턴은 포트를 못 써서 `https://lib.seoul.go.kr/*`처럼 호스트 단위로 받는다. 주입은 출처(포트 포함)가 서버 목록과 정확히 같을 때만 한다.
- 같은 사이트의 `www` 유무가 다르면(`museum.go.kr` vs `www.museum.go.kr`) 서버 목록의 출처와 달라 안 뜬다. 서버 지도의 `base_url` 기준이다.
- SPA 주소 변경만 있는 이동은 새 로드가 아니라서 재주입은 없다(이미 넣은 위젯이 계속 동작).
- 설치된 일반 Chrome 157은 명령줄 `--load-extension`을 무시해서 자동 점검은 Chromium에서만 했다.
