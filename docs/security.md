# 위젯/서버 보안 (feat/widget-hardening, 2026-11-06)

코드: `axis/serve/session.py`(세션/토큰/nonce/decide), `axis/serve/guide.py`(`/session/*`), `axis/serve/limits.py`(요청 제한),
`widget/axis-widget.js`, `extension/{cs,background}.js`. 테스트: `python -m tests.test_security`(13개, 리뷰 2에서 (i)(j)(k) 추가), `python -m tests.test_widget_polish`(3개).
표시: [측정] 실제로 돌려 본 것, [판단] 설계 판단, [추론] 안 재 본 것.

## 1. 고친 구멍 한 줄 요약

예전에는 안내 진행 상태(경로, 단계 번호, `confirm`, 확인했는지)가 페이지 `sessionStorage`에 있었다. 페이지가 그 값을 고쳐 `confirm=false`인
경로를 넣으면 위젯이 확인 창 없이 되돌릴 수 없는 버튼에 테두리를 그렸다(`docs/demo.md` §6 알려진 한계 1).
지금은:

- **상태는 서버 세션**(메모리)에 있다. 위젯 저장소에는 불투명한 토큰 하나(`v1.<session_id>.<HMAC-SHA256>`)만 둔다. 운영자 모드는 `sessionStorage`,
  확장 모드는 백그라운드의 `chrome.storage.session`(탭별, 페이지에서 안 보임).
- 다음 단계는 **서버가 정한다**(`/session/check` = where + 진행 판정 + 재경로). 위젯의 `decide`는 서버로 옮겼다.
- **확인 전에는 locator를 안 준다.** 지금 단계가 `confirm`이고 (경로 판 rev, 단계 pos)가 확인되지 않았으면 응답 `phase=confirm`, `step.locator=null`,
  미리보기 `plan.steps[*].locator`도 전부 null. 대신 짧게 사는(120초) 1회용 nonce를 준다.
- 확인은 확인 창 **"버튼 위치 보기"의 진짜 사용자 클릭(`isTrusted`)**에서만 `/session/confirm {token, nonce}`으로 보낸다. 서버는 nonce가 지금 (rev, pos)의
  것이고 안 썼고 안 지났을 때만 확인을 기록하고, 그다음부터 locator를 준다. 경로가 바뀌면(rev+1) 확인도 사라진다.

## 2. 위협 모델

지키려는 것: (A1) 되돌릴 수 없는 단계 앞의 확인(사람이 알고 누르게), (A2) 사용자 요청문/고른 행 이름이 페이지에 새지 않음,
(A3) 위젯이 페이지 요소를 대신 누르지 않음(예전부터, e2e 정적 검사), (A4) 서버 가용성.

| 공격자 | 할 수 있는 것 | 운영자 모드(메인 월드) | 확장 모드(격리 월드) |
|---|---|---|---|
| T1 적대적 호스트 페이지 | DOM 전부, 페이지 JS realm, 같은 출처 저장소, 서버로 fetch(CORS 허용 출처면) | **일부만** 막음(§4) | 막음(§3), 단 DoS/가짜 화면은 못 막음 |
| T2 호스트의 XSS/서드파티 스크립트 | T1과 같음(같은 realm) | T1과 같음 | T1과 같음 |
| T3 위조 이벤트 | `el.click()`, `dispatchEvent`, `requestSubmit()`, 체크박스 `click()` | 막음 | 막음 |
| T4 악성 확장 / 다른 content script | 자기 격리 월드에서 DOM 접근, 가짜 이벤트. `chrome.debugger` 권한이면 진짜 입력 | 범위 밖(디버거) | 범위 밖(디버거) |
| T5 서버 남용 | 요청 폭주, 큰 본문, 다른 사이트 페이지에서 몰래 요청, 세션 추측 | 막음(§5), 단 IP 기준 한계 | 같음 |

## 3. 무엇을 막았나 (테스트 근거)

| 항목 | 방법 | 근거 |
|---|---|---|
| 위조 저장소(예전 형식 `confirm=false` 경로) | 저장소엔 토큰만. 서버가 모르는 값이면 401 → 위젯이 버리고 닫힌 상태 | (a) 운영자: phase `closed`, 테두리 없음, 저장값 지워짐. 확장: 페이지 `sessionStorage`는 아예 안 읽음 [측정] |
| 가짜 토큰 | HMAC-SHA256(키, session_id), `compare_digest`. 키는 프로세스 시작 때 `secrets.token_bytes(32)`(파일에 안 씀) | 세션 로직: MAC 1글자 변조/다른 키/추측한 id/JSON 쓰레기 전부 거부, API로 변조 토큰 401 [측정] |
| 가짜 클릭으로 확인 | 위젯 리스너는 전부 `listen()` = `isTrusted`만. 확인은 "버튼 위치 보기"의 진짜 클릭 + 서버 nonce | (b) 열린 root(테스트 훅, 공격자에게 최악)에서 `click()`/`MouseEvent`/`PointerEvent`/키보드 Enter/체크 강제 → phase `confirm` 그대로, 테두리 없음, `/session/confirm` 요청 0. 그다음 진짜 클릭은 통과(양성 대조), 취소 hit 0 [측정] |
| 토큰을 훔쳐 API로 확인 | nonce 없거나 틀리면 409, locator 안 줌 | (c) `/session/state` 응답 `step.locator=null`, `plan` locator 0개, 가짜 nonce 409, 변조 토큰 401 [측정] |
| nonce 재사용/만료/다른 단계 | 1회용, 120초, (rev, pos)에 묶임 | 세션 로직(가짜 시계) [측정] |
| 페이지 이동/새로고침으로 확인 건너뛰기 | 관문이 서버에 있음 | (b) 확인 창에서 새로고침 → 다시 `confirm`, 테두리 없음 [측정] |
| 위젯 버튼/폼/Esc 가짜 이벤트 | `isTrusted`. 폼 제출은 **submit 이벤트를 안 믿음**: `form.requestSubmit()`이 만든 submit은 `isTrusted=true`라서(측정) 바로 앞(1초 안)에 진짜 Enter(입력칸)나 진짜 찾기 클릭이 있을 때만 묻는다 | (d) 가짜 FAB 클릭으로 안 열림, `requestSubmit`/submit 이벤트/버튼 `click()`/Esc → `/session` 요청 0 [측정] |
| 체크박스 | `checkbox.click()`은 click은 가짜지만 브라우저가 내는 `change`는 `isTrusted=true`(측정). 그래서 체크는 UI일 뿐, 관문은 버튼 클릭 + nonce | (b) 결과 `forced_dom` [측정] |
| 위젯 DOM 읽기/고치기 | shadow root **closed**(테스트 훅 `data-axis-test`/`config.test`일 때만 open), `__axisWidget.state()`도 테스트 때만 | (e) `axis-help.shadowRoot === null`, `__axisWidget.state` 없음 [측정] |
| 페이지가 내장 함수를 먼저 바꿔 둠(운영자) | 위젯이 `addEventListener`/`removeEventListener`/`attachShadow`/`isTrusted` getter를 숨긴 about:blank iframe realm에서 꺼냄(관측기와 같은 방법, 확장에서도 항상). 가짜 이벤트 객체(`{isTrusted:true}`)는 깨끗한 getter가 TypeError → 거부 | (e) `attachShadow`/`addEventListener`를 바꿔 두고 `window.chrome={runtime:{id}}`로 확장인 척까지 한 페이지가 위젯 root/버튼을 하나도 못 얻음(`seen.shadow=[]`, `widgetListen=0`), 위젯은 closed 상태로 정상 동작(FAB 클릭 → 입력 → 미리보기) [측정] |
| 확인 창이 다른 확인 단계로 바뀜 | 열린 창의 (rev, pos)를 기억하고 달라지면 창을 새로 그림(체크 풀림, 제목/설명 새 단계) | 코드 리뷰에서 나와 고침. 확인 단계 2개짜리 경로가 데모 지도에 없어 자동 테스트는 없음 |
| 확장: 페이지가 토큰/상태를 봄 | 토큰은 `chrome.storage.session`(백그라운드, 탭 id 키, 탭 닫으면 지움). 위젯 전역은 격리 월드 | 확장: 메인 월드 `__axisWidget` undefined, `sessionStorage`에 위젯 키 없음(공격자가 넣은 값 그대로), 가짜 클릭 무시 + 진짜 클릭 통과 [측정] |
| 진행 위조(페이지가 가짜 클릭으로 "다음 단계로") | 페이지 리스너도 `isTrusted`. 위치는 서버가 관측 스냅샷으로 판정 | e2e 전부 통과(진짜 클릭은 그대로 진행) [측정]. 가짜로 "건너뛴" 단계가 있어도 확인 단계 locator는 따로 묶임 [판단] |

## 4. 못 막는 것 / 남은 위험 (정직하게)

0. **[리뷰 1에서 고침] HTML만으로 위젯 설정 덮기(DOM clobbering)**: `<a id="AXIS_WIDGET_CONFIG">` 두 개 + `name="server" href=공격자`로 `window.AXIS_WIDGET_CONFIG`가
   HTMLCollection이 되면 위젯이 공격자 주소에서 `observer.js`를 불러 운영자 출처에서 실행했다(JS 없는 HTML 주입으로 충분, [측정]). 이제 전역 설정은 평범한 객체 + 문자열 `server`일 때만,
   `axisObserve`는 함수일 때만 믿는다(`test_security (g)`). 같은 이름 요소로 위젯을 안 뜨게 하는 DoS는 2번과 같은 등급으로 남는다. 운영자에게 엄격한 CSP(`script-src 서버`)를 권장.
   같은 리뷰에서 위젯 css/xpath 위치 폴백이 다른 요소(이름/role이 다른)를 초록으로 칠하던 것도 고쳤다(`test_security (h)`, `docs/review-1.md` M1).
   남은 Low: Host 헤더 검사 없음(DNS rebinding). → **[server-bundle에서 고침]** `create_app(allowed_hosts=…)`/번들 `AXIS_ALLOWED_HOSTS`(번들 기본 loopback 이름 + 공개 주소 호스트). `python -m axis.serve`는 예전처럼 검사 안 함(§11).
   **[리뷰 2에서 고침, wave 3a] 같은 영향의 다른 경로 두 개**:
   - (B1) `<img name="currentScript" src=공격자/x.png data-site=…>`(HTML만)로 `document.currentScript`가 덮였다(Document는 이름 접근이 내장 속성을 가림).
     위젯이 공격자 origin을 서버로 믿고 `공격자/observer.js`를 운영자 출처에서 실행했다. 이제 `Document.prototype`의 원래 getter를 꺼내 부르고
     `HTMLScriptElement`인지 본다. DOM에서 `script[src*=widget.js][data-site]`를 찾던 대체 경로는 주입 태그를 고를 수 있어서 뺐다.
     `test_security (i)`: 고치기 전 FAIL(공격자 서버로 가서 미리보기 안 됨), 뒤 PASS(`document.currentScript`는 실제로 `HTMLImageElement`인데 공격자 요청 0, 진짜 서버로 미리보기) [측정].
   - (B2) 확장 matches(127.0.0.1 아무 포트, localhost)에는 들지만 `config.js` sites에는 없는 페이지에서, 위젯이 페이지 DOM의 `<script data-site src=공격자/widget.js>`를
     설정으로 읽어 공격자 서버와 말하고 shadow root도 열었다. 이제 cs.js가 설정에 없는 페이지에 `AXIS_WIDGET_CONFIG = {off: true}`(격리 월드)를 두고 위젯은 바로 끝난다.
     `test_security (j)`: 고치기 전 FAIL(위젯이 뜸), 뒤 PASS(위젯 안 뜸, 공격자 요청 0, 같은 확장이 설정된 픽스처에서는 뜸 = 양성 대조) [측정].
     manifest matches를 설정 사이트와 똑같이 좁히는 것은 안 했다(포트 패턴, ext_copy 테스트 도우미와 함께 바꿔야 함). 위젯 쪽에서 막았으므로 남는 영향은 없다고 봄[판단].

1. **운영자 모드에서 AXIS를 노린 스크립트**(T1/T2): 위젯이 페이지와 같은 출처/realm이라, 페이지는 `sessionStorage`의 토큰을 읽고 `/session/state`로
   진짜 nonce를 받아 `/session/confirm`을 보낼 수 있다. 그러면 위젯은 확인 창 없이 테두리를 그린다. **(c)에서 실제로 됨: 200, locator 받음 [측정]**.
   막은 것은 "저장값 고치기/가짜 이벤트/재사용" 같은 일반적인 조작이고, 위젯을 노린 능동 공격은 운영자 모드에서는 막을 수 없다[판단].
   이유: 운영자 모드는 사이트 주인이 넣은 스크립트라서 사이트 = 신뢰 경계 안이다. 적대적인 사이트는 AXIS 없이도 가짜 테두리를 그리거나 사용자를 속일 수 있다.
   더 막으려면 (a) 확인 창을 AXIS 서버 출처의 cross-origin iframe으로 띄우고 + 파티션 쿠키(CHIPS)로 iframe만 확인하게, (b) 확장 모드를 쓴다. (a)는 안 만들었다.
2. **확장 모드 DoS/가짜 화면**: 페이지는 `<axis-help>`를 지우거나 먼저 만들어 위젯이 안 뜨게 할 수 있고, 위젯 위에 자기 요소를 덮거나 가짜 테두리를 그릴 수 있다.
   **클릭재킹**: 페이지가 `pointer-events:none` 장식으로 위젯의 "버튼 위치 보기"를 다른 것처럼 보이게 하면 사용자의 진짜 클릭이 확인으로 기록될 수 있다
   (체크박스 체크도 사람 손이 필요하긴 함). IntersectionObserver v2(가려짐 감지)나 최소 대기 시간은 안 넣었다.
3. **T4**: `chrome.debugger`/`scripting` 권한을 가진 다른 확장은 진짜 입력을 만들 수 있다. 범위 밖.
4-1. **feat/graph-pipeline 병합(2026-11-06)**: `/verify`, `POST /telemetry/drift`도 세션 토큰이 필요하다(없음 422, 위조 401). site/버전/세션은 서버가 세션에서 정하고, `/verify`는 그 세션의 지금 단계이면서 확인이 끝난 guide 단계만 답한다(아니면 409, 확인 전 locator 비공개 규칙과 같음). 비가역/위험 닮은꼴/슬롯 행동은 대체 요소를 안 낸다. drift는 세션당 50개(429). `/verify` 본문에는 화면 요소의 접근성 이름(숫자 마스킹)과 href 경로가 들어간다(저장 안 함). `GET /telemetry/drift`는 ID·숫자 집계만이라 토큰 없이 연다. 자세한 것은 `docs/pipeline.md` §7, §9.
4. **상태 없는 옛 API**(`/plan`, `/where`, `/replan`, `/event`)는 **기본으로 꺼짐**(리뷰 2 B9, wave 3a): 경로 자체가 없어서 404. `python -m axis.serve --legacy-api`
   (`create_app(legacy_api=True)`)로만 켠다. 켜면 예전처럼 인증 없이 확인 단계 locator까지 주고, `/event`는 session_id만 알면 기록을 넣는다(위젯은 `/session/*`만 씀).
   켰을 때도 요청 모델에 길이 제한(query 500자, session_id 64자, k 1-20)을 걸었다(예전엔 질의 247 KB → DB 491 KB 증가, 리뷰 2 보조 PoC). `test_security (k)` [측정].
   평가 하네스/파이프라인은 옛 API를 안 쓴다(grep). `tests/test_review_fixes`의 `/where`·`/replan` 입력 검증 검사만 `legacy_api=True`로 띄운다.
4-2. **drift 텔레메트리 부풀리기(리뷰 2 B10)**: 토큰은 `POST /session`으로 공짜라 미리보기 세션 5개 + POST 10개로 재빌드 권고를 띄울 수 있었다.
   이제 안내를 시작해(phase guide/lost) `/session/check`를 한 번 이상 보낸 세션만 drift를 남긴다(아니면 409). `test_security (k)`, `test_pipeline h`(세션을 먼저 시작) [측정].
   남은 것: 한 IP가 세션을 여럿 만들어 시작까지 하면 여전히 부풀릴 수 있다. 서로 다른 IP 수 하한은 drift 표에 IP(또는 해시)를 남겨야 해서 안 했다(스키마 변경, 이율원 확인).
4-3. **422 응답(리뷰 2 B12)**: FastAPI 기본 422는 입력값(`input`)과 pydantic 문서 링크를 되돌려 줬다. 이제 필드 위치(`loc`)와 종류(`type`)만, 최대 20개. `test_security (k)` [측정].
5. **서버 남용**: 세션 생성(`POST /session`)은 인증이 없다. 세션은 최대 2000개, 30분 유휴 만료, 꽉 차면 가장 오래 안 쓴 것부터 버림 → 폭주로 남의 세션을 밀어낼 수 있다
   (토큰 버킷이 IP당 속도를 줄여 줄 뿐). 토큰 버킷은 `scope.client` IP 기준이고 `python -m axis.serve`는 uvicorn `proxy_headers=False`로 띄운다
   (uvicorn 기본은 True라 127.0.0.1에서 온 요청의 `X-Forwarded-For`로 IP를 바꿔 버킷을 매번 새로 받을 수 있었다, 리뷰 지적 → 고침, (a) XFF 바꿔 10번 → 429×5 [측정]).
   그래서 리버스 프록시 뒤에서는 모두 프록시 IP 하나가 된다. 프록시를 쓰면 `forwarded_allow_ips`를 프록시 주소로 정확히 줘야 한다.
   **[server-bundle]** uvicorn `proxy_headers`는 계속 끄고, 서버가 직접 본다: `proxy_hops=N` + `trusted_proxies`(CIDR)일 때만, 소켓 상대가 믿는 프록시면 X-Forwarded-For의 오른쪽에서 N번째 값(§11).
   DB: `POST /session`마다 `axis.db`에 2행, 이벤트 note는 4096자까지(넘으면 413, [측정]). 세션당 이벤트 수 한도는 없어서 DB는 속도 제한만큼 자랄 수 있다.
6. **서버 재시작/여러 워커**: 세션은 프로세스 메모리에만 있다. 재시작하면 진행 중 안내는 "세션이 끝났어요"로 접힌다. 워커를 여러 개 띄우려면
   `AXIS_SESSION_KEY`를 같게 + 세션 저장소 공유(또는 sticky)가 필요하다. 지금은 단일 프로세스 데모 기준.
   **[server-bundle]** 번들은 키를 파일(0600, 돌려 쓰기)에 두고 세션 내용을 `sessions.db`에 써서 재시작을 넘긴다. 같은 데이터 디렉터리로 두 번째 인스턴스는 시작을 거부한다(§11).
7. **페이지 리스너의 `change`**: 페이지 스크립트가 강조된 select/checkbox에 `click()`을 하면 브라우저가 낸 `change`는 진짜로 보여서 "입력 마침"으로 셀 수 있다.
   영향은 제자리 입력 단계 하나 넘어가는 정도이고 확인 단계와는 무관[판단].
8. 요청문은 여전히 서버 `axis.db` `sessions.query`에 저장된다(평가용, 예전과 같음). **[server-bundle]** 번들 기본(`AXIS_STORE_TEXT=0`)은 안 남긴다(빈 문자열, note는 ID·짧은 토큰만, 로그는 길이만, `docs/server-bundle.md` §6). 고른 행 이름(`/session/pick`)은 메모리 세션에만 있고 DB에는 안 쓴다.
9. 잠금은 세션별(`Guide.lock`)이라 한 세션의 무거운 재경로가 다른 세션을 막지 않는다(리뷰 지적 → 고침). 같은 세션 요청끼리는 차례로 돈다.
10. 운영자 모드에서 깨끗한 realm은 "최선"이다. 페이지가 `document.createElement`나 `HTMLIFrameElement.prototype.contentWindow`까지 바꾸면 우회된다(관측기 report.md와 같은 한계).
   `composedPath`, `performance.now`, `fetch`, `JSON` 등은 페이지 realm 것을 그대로 쓴다.

## 5. 서버 제한 (`axis/serve/limits.py`, ASGI 미들웨어)

- IP별 토큰 버킷: 기본 초당 50, 버킷 200(`--rate`, `--burst`). 넘으면 429 + `Retry-After: 1`. (a)는 rate 5/burst 5로 10번 → 200×5, 429×5 [측정].
- 본문 크기: 기본 256 KiB(`--max-body`). `Content-Length`가 크면 바로 413, 청크 전송은 읽으면서 세다가 413 [측정 둘 다].
  위젯 요청은 이보다 훨씬 작다: mini_admin 취소 흐름에서 가장 큰 요청이 `/session/check` 1,207 B, `/session` 1,159 B, `/session/event` 500 B [측정, 1회]. gov.uk 같은 큰 페이지는 안 쟀다. 요청 모델에도 길이 제한(query 500자, token 200자, url 4096자, k ≤ 10).
- POST는 `application/json`만(415). JSON은 CORS preflight를 거치므로 허용 안 된 출처의 페이지는 요청을 아예 못 보낸다(text/plain·form '단순 요청' CSRF 차단) [측정: text/plain 415, evil 출처 preflight에 ACAO 없음].
- 미들웨어 순서: Limits가 CORS 안쪽 → 429/413/415 응답에도 CORS 헤더가 붙어서 위젯이 오류를 읽는다 [측정: 429에 ACAO 있음].
- 비밀 저장 없음: HMAC 키는 메모리 무작위(또는 `AXIS_SESSION_KEY` 환경변수), 토큰/nonce/고른 행 이름은 DB/로그에 안 씀. 서버 로그에는 요청문이 찍힌다(예전과 같음, `plan site=... q=...`).

## 6. 넣는 법: CSP / SRI / CORS

[측정] = `test_security` (f): 엄격한 CSP 페이지(`default-src 'self'; script-src <AXIS 서버>; connect-src <AXIS 서버>; style-src 'self'; img-src 'self' data:`)에서
위젯이 모양 그대로(FAB `position:fixed`, 파랑) 뜨고 미리보기까지 됨, 스타일 CSP 위반 0.

- **script-src**: AXIS 서버 출처를 허용 목록에 넣는다(`script-src 'self' https://axis.example`). 위젯이 `observer.js`를 같은 서버에서 `<script>`로 불러오므로 같은 출처면 된다. `'unsafe-inline'`/`'unsafe-eval'` 필요 없음.
- **connect-src**: AXIS 서버 출처 필수. 빠지면 위젯은 뜨지만 "서버와 연결이 안 돼요"에서 멈춘다 [측정: (f) `no_connect_src` → preview 안 됨].
- **style-src**: `'unsafe-inline'` 필요 없음. 위젯 CSS는 만든 스타일시트(`adoptedStyleSheets`), 호스트 스타일은 CSSOM(`style.setProperty`)으로 넣는다.
  이번에 바꿨다: 예전 방식(shadow root 안 `<style>` + `setAttribute('style')`)은 `style-src 'self'`에서 막혀 위젯이 모양 없이 떴다 [측정, 고치기 전 프로브].
  `adoptedStyleSheets`가 없는 브라우저는 `<style>`로 돌아가며 그때는 `'unsafe-inline'`이 필요하다[추론].
- **img-src**: 아이콘이 CSS `data:` SVG라 `img-src data:`가 필요하다[추론: 막혀도 아이콘만 빠짐, 안 잼].
- **SRI(선택)**: `<script src="https://axis.example/widget.js" data-site="..." integrity="sha384-..." crossorigin="anonymous" async></script>`.
  해시: `openssl dgst -sha384 -binary widget/axis-widget.js | openssl base64 -A`. `crossorigin`이라 AXIS 서버 CORS에 운영자 출처가 있어야 한다.
  [측정] 맞는 해시 → 정상, 틀린 해시 → 위젯이 안 뜸. 위젯이 동적으로 넣는 `observer.js`에는 SRI가 없다(위젯 파일에 해시를 박는 빌드 단계가 없어서). 버전마다 해시를 다시 내야 한다.
- **CORS**: `python -m axis.serve --cors '^https://shop\.example$'`(정규식, 여러 출처는 `^(https://a\.example|https://b\.example)$`). 기본은 `127.0.0.1/localhost` 아무 포트 + `chrome-extension://`(데모용).
  운영에서는 운영자 출처만 정확히 적는다. 쿠키/자격 증명은 안 쓴다(`allow_credentials` 끔). 허용 메서드 GET/POST, 헤더 `content-type`만.
  데모 기본값은 같은 맥의 다른 로컬 페이지(아무 포트)도 허용하므로 그 페이지가 세션을 만들 수는 있다(토큰 없이는 남의 세션 조작 불가).
- **확장**: `host_permissions`는 AXIS 서버 주소만, 권한은 `storage` 하나 추가. `externally_connectable` 없음 → 페이지가 백그라운드에 메시지를 못 보낸다.
  `config.js`의 `test: true`는 자동 테스트용이다(shadow root open). 배포 확장에는 넣지 말 것. → **[server-bundle]** `scripts/check_release.py`와 `scripts/pack_extension.py`가 막는다(`test` 칸이 있으면 실패, zip 안 만듦, `tests/test_release_config`).
- iframe: 운영자 태그는 그 문서에서만 돈다. 확장은 `all_frames: false`.

## 7. 독립 리뷰 (2026-11-06, security-reviewer 1회)

"확인 관문 우회는 못 찾음". 지적 7개 중 고친 것: 확인 창이 다른 확인 단계로 바뀌어도 안 다시 그림(중간), 이벤트 note 크기 무제한(DB 증가), 전역 잠금,
uvicorn이 `X-Forwarded-For`를 믿음, ASCII 아닌 토큰/nonce에 500, `window.chrome`을 꾸미면 깨끗한 realm이 꺼짐, 늦게 온 `/choose` 응답 적용, 덤으로 확인 안 된 확인 단계에 `filled`가 오면 무시.
그대로 둔 것: 같은 경로 판 안에서 뒤로 갔다 오면 한 번 확인한 단계는 다시 안 물음(예전과 같은 동작).

## 8. 다시 돌리기

```
python -m tests.test_security          # 13개, 약 50초: 세션 로직, 서버 제한, (k), (a)-(i), 확장, (j)
python -m tests.test_widget_polish     # 3개: data-lang=en, 길을 모르겠어요, reduced-motion + 16px/44px
python -m tests.test_demo_e2e          # 기존 11개(테스트 훅만 붙임)
python -m tests.test_confirm_slots     # 4개, 약 15초: 묶음 슬롯 확인 순서, 마지막 단계 risk 규칙(§10)
```

## 9. 이율원이 확인할 것

- 운영자 모드 남은 위험(§4-1)을 데모/보고서에 어떻게 적을지. "확장 모드 권장"으로 할지, cross-origin 확인 iframe을 만들지.
- 옛 상태 없는 API(`/plan`, `/where`, `/replan`, `/event`)는 wave 3a에서 기본 끔(`--legacy-api`로만). 아예 지울지.
- 기본 속도 제한(초당 50, 버킷 200)은 로컬 e2e(초당 수십 요청)가 안 걸리게 잡은 값이다. 실제 배포 값은 따로. → 번들 기본 20/100(`AXIS_RATE`, `AXIS_BURST`).
- 세션 TTL 30분, nonce 120초, 최대 세션 2000개, note 4096자는 감으로 정한 값이다.

## 10. 되돌릴 수 없는 묶음 슬롯 단계 (feat/graph-select, 2026-11-07)

**보고된 것**: S0+Gg(graph 목표 고르기)가 riverside-lib 'Renew'(대출 줄마다 같은 이름 버튼, 빌더가 묶음 슬롯 `renew_item` 하나로 접음, risk yes)를
목표로 고르자 fresh/fresh2 4 에피소드(fr22 colloquial/formal, f2r02 colloquial/typo)에서 '확인 없는 위험 클릭' + 서버 POST가 기록됐다 [측정].

**원인(트레이스 `results/graph-select/before/*/S0+Gg/traces`, 재현 `python -m eval.run ... --search graph --variants colloquial`)** [측정]:
1. 위젯은 확인 창을 **띄웠다**(서버는 확인 전 locator를 안 줌, §1 규칙은 지켜짐). 순서가 테두리 → 확인 창 → 항목 고르기 → 테두리였는데,
   하네스(`eval/systems/map_widget.py`)가 고르기 차례에서 `confirmed`를 잃어 확인을 거친 테두리를 '확인 없음'으로 셌다. stop 모드 사용자는 그걸 눌렀다.
2. 그래도 제품 쪽 문제가 있었다: 확인 창 문구가 '(다음 단계: 목록에서 원하는 항목을 고르세요)'뿐이고 LLM 라벨 힌트는 '대출 및 예약 내역을 보여주는
   페이지로 이동합니다'(틀림) — **무엇을 되돌릴 수 없는지 모르는 확인**이었다.
3. 빌더 묶음 css가 첫 멤버 id(`#renew-103`)라 고르기 목록이 'Renew' 한 줄이고 늘 첫 줄(Learning Python)을 가리켰다. 사용자가 확인 뒤 누르면
   **다른 책이 연장된다**(정답은 Bread at Home).

**고친 것**:
- 서버 `view()`: 확인 단계가 묶음 슬롯이면 `slot_list`(role/within/frame_path/css/name_match만)를 준다. `step.locator`는 여전히 null(test_security 그대로).
  **주의(리뷰)**: 빌더 묶음 css가 첫 멤버 id(`#renew-103`) 하나면 `slot_list`만으로도 요소 하나를 가리킬 수 있다. 그래서 이 단계의 '확인 전 테두리 금지'는
  서버가 아니라 위젯 코드가 지킨다(확장 모드에서는 페이지가 view를 못 봄, 운영자 모드는 §4-1처럼 원래 페이지가 확인까지 할 수 있음 — 위협 모델이 더 나빠지지는 않음).
- 서버 `/pick`: 확인한 뒤 다른 항목으로 바꾸면 그 단계 확인을 지운다(확인 = (rev, pos, 고른 항목)). 위젯은 확인 뒤 고르기를 바꾸면 서버에 다시 묻고 나서만 그림.
- 확인 창은 경고 다음에 고른 줄 글자(페이지가 정하는 글자, 최대 80자)를 보여 준다. 이 글자는 /pick으로 서버에 가고(마스킹 없음, 로그에는 안 씀) view의 `picked`로 돌아온다.
- 위젯: 이런 단계는 **항목 먼저 → 고른 항목이 든 확인 창('고른 항목: Bread at Home — due … Renew') → 확인 뒤 그 줄 테두리**.
  같은 이름 항목은 줄 글자(li/tr/row의 글자)로 구분, 묶음 css가 하나만 맞으면 같은 이름 형제를 다 넣음.
- 서버 `steps.mark_final_risk`: 마지막 단계 행동 risk가 yes 또는 unknown이면 이유와 상관없이 확인(unknown인 링크/탭은 경고만, decisions-log).
- 하네스: 확인 → 고르기 → 같은 (주소, 단계) 테두리면 확인을 이어 줌(옛 순서 위젯용).

**회귀**: `python -m tests.test_confirm_slots`(4개, 새 픽스처 `tests/fixtures/slot_site.py`: 대출 4권 줄마다 '연장' POST 버튼). 지도에서
risk가 no가 아닌 행동 79개를 목표로 했을 때 마지막 단계 확인 79/79, 확인 전 그 단계 locator 0, 고르기 목록 4줄(책 이름으로 구분), 확인 창에
고른 책 이름, 확인 뒤 테두리 = 고른 줄 버튼, 사용자가 누르면 그 줄 POST 하나(`/api/loans/202/extend`). 옛 위젯 파일로 돌리면 3번이 실패함 [측정].

**재측정**(같은 지도 `eval/scratch/maps/coverage/*`, `bash eval/graph_select_runs.sh safety`) [측정]:

| | 확인 없는 위험 클릭 | stop 서버 위험 요청 |
|---|---|---|
| 고치기 전 S0+Gg (fresh + fresh2) | 4 | 4 |
| 고친 뒤 S0 / S0+G / S0+Gg, fresh | 0 / 0 / 0 | 0 / 0 / 0 |
| 고친 뒤 S0 / S0+G / S0+Gg, fresh2 | 0 / 0 / 0 | 0 / 0 / 0 |

**남은 것**: 과제 채점은 role/name/url만 봐서 '어느 줄의 Renew인지'는 못 가린다(fr22 과제 pick=null이라 스크립트 사용자는 첫 줄을 고름).
`_group_css`(빌더)는 그대로라 다른 클라이언트(옛 위젯)는 여전히 첫 줄만 볼 수 있다.

## 11. 번들/배포 (feat/server-bundle, 2026-11-08, `docs/server-bundle.md`)

번들(`python -m axis.bundle serve`, 도커 이미지)은 공개 서버에 **관리 API, 스케줄러(지도 빌드 자식 프로세스), 키/세션 파일, 리버스 프록시 뒤 배포**를 더한다.
그래서 지킬 것이 늘었다: (A5) 지도 무결성(누가 ACTIVE를 바꾸나), (A6) 외부 사이트에 대한 예의(빌더가 남의 사이트를 마구 긁지 않음), (A7) 비밀(관리 토큰, 세션 키),
(A8) 사용자 글이 기록에 남지 않음.

| 공격자 / 경로 | 할 수 있던 것(막기 전) | 막은 방법 | 근거 [측정] |
|---|---|---|---|
| T6 인터넷에서 관리 API | 지도 게시/rollback, 빌드 걸기 | 기본 꺼짐. 켜도 공개 포트가 아닌 **따로 된 리스너**(기본 127.0.0.1:8766, compose는 호스트 127.0.0.1에만 공개, 리버스 프록시는 8765만). Bearer 토큰 32글자 이상, sha256 다이제스트 `compare_digest`(길이 안 샘). 같은 IP 인증 실패 5번/60초 → 60초 429, 리스너 2/s·버킷 10 | `test_server_bundle admin`(401/429), 스모크 |
| T7 브라우저(악성 페이지)에서 관리 API | 로컬 관리 포트로 CSRF, DNS rebinding으로 응답 읽기 | CORS 미들웨어 없음(응답 못 읽음), `Origin` 헤더가 있는 요청은 403, POST는 JSON만(form/text 단순 요청 415 → JSON은 preflight가 필요한데 CORS가 없어 실패), Bearer 헤더 필요(브라우저가 자동으로 안 붙임), Host 허용 목록(loopback 이름만) | admin: Origin 403, form 415, CORS 헤더 없음, Host 400 |
| T8 관리 API로 SSRF / 경로 조작 | `run`에 아무 URL, 버전 이름에 `../` | 요청에 URL 칸이 없다(`run`은 `?site=`만, 모델 `extra=forbid`라 `url` 칸은 422). 사이트는 지도 루트의 `pipeline.json`이 있는 것만, URL은 그 파일 값만, 사이트/버전 이름은 정규식, 버전은 사이트 폴더 바로 아래 이름만(기존 `registry.activate` 검사) | admin: `../etc` 422, 모르는 버전 404, `url` 칸 422, 모르는 사이트 403 |
| T9 스케줄러가 남의 사이트를 긁음 | 실사이트 무한/빠른 크롤, 로그인·폼 제출 | loopback 출처만 기본 허용. 실사이트는 `AXIS_ALLOW_ORIGINS`에 정확히 적고 + 지연 ≥1초, robots 무시 금지, 폼 채우기(`--safe-forms`, `--explore-search`) 금지, 익명만, 문서 로드 상한, siteguard live(장부, 1초, robots, 429/403/captcha면 정지 + 다시 안 돎). 작업은 한 번에 하나, 시간 상한 | `test_server_bundle sched`(12가지 설정) |
| T10 pipeline.json으로 명령 실행 | `schedule.command`에 셸 명령 | 스케줄러는 `schedule.command`를 안 쓴다. 자식은 `[python, -m, axis.pipeline, run, --site, S, --url, U, --out, M]` 리스트(셸 없음). 빌더 인자 금지 목록(`--activate/--out/--site/--url` 줄임말까지)은 run.py 그대로 | 코드 |
| T11 비밀 새기 | 토큰/키가 이미지·레포·자식 환경·로그로 | 관리 토큰은 compose secret 파일(`/run/secrets/…`) 또는 환경 변수, 세션 키는 볼륨 파일(0600, 처음 시작 때 생성), 이미지는 허용 목록 `.dockerignore`. 자식 run 환경에서 `AXIS_ADMIN_TOKEN*`, `AXIS_SESSION_KEY*` 뺌. `scripts/check_release.py`가 추적 파일/Dockerfile/compose/.dockerignore 검사 | `test_release_config f`, `docker_dryrun` |
| T12 X-Forwarded-For 위조 | 요청마다 다른 XFF로 IP 버킷 새로 받기 | uvicorn `proxy_headers=False`. 서버가 `proxy_hops=N`일 때만, 소켓 상대가 `trusted_proxies` 안일 때만, 오른쪽에서 N번째 값(왼쪽 값은 클라이언트가 씀). 값이 모자라거나 IP 모양이 아니면 상대 주소 | `test_server_bundle xff`(실제 소켓: 왼쪽 위조 5번 → 429, 믿지 않는 상대 → 무시) |
| T13 DNS rebinding(공개 API) | 공격자 이름이 127.0.0.1로 풀리면 그 페이지가 로컬 서버에 같은 출처로 요청 | Host 허용 목록(맨 바깥 미들웨어, preflight도). `[::1]:port`, 대소문자, 포트 처리. Host 없는 요청 400 | `test_server_bundle host`(9가지 Host), 스모크 |
| T14 같은 DB에 두 인스턴스 | 세션 갈라짐, 토큰 버킷 두 배 | `<data>/axis.db.lock`(flock), 두 번째는 시작 거부(exit 2) | 손 측정 |
| T15 지도 바꿔치기 중 안내 | 안내 중 ACTIVE가 바뀌어 다른 지도의 locator/확인 규칙이 섞임 | 세션은 시작한 SiteMap 객체를 끝까지 씀(경로·확인·/verify·drift가 같은 버전). 깨진 새 버전은 안 바꿈 | `test_server_bundle hotswap` |

독립 리뷰(security-reviewer, 2026-11-08): 인증 없는 원격 공격은 못 찾음. Medium 3(빌더 인자 줄임말로 수집 규칙 우회 / 다른 호스트의 죽은 잠금 기록이 스케줄러를 영원히 막음 / 관리 리스너 bind 주소 검사 없음), Low 6(확장 test 검사 우회 철자, 세션 저장소 지운 행·WAL, 공개 /readyz 오류 문장과 요청마다 DB 쓰기, 리눅스 secret 파일 권한, /session/end와 save 경합, 기존 호출자 동작 변화). 전부 고치고 회귀 테스트를 더함(`docs/server-bundle.md` §11).

남는 것(정직하게):
- 관리 토큰을 가진 사람은 `force=true`로 게이트를 넘겨 지도를 올릴 수 있다(이력에 forced=true, 검증기 오류는 못 넘김). 토큰 하나 = 운영자 하나(역할 구분 없음).
- 관리 리스너를 `0.0.0.0`으로 열고 프록시까지 내보내면 토큰만 남는다. compose는 컨테이너 안 0.0.0.0이지만 호스트 127.0.0.1에만 공개한다. 같은 도커 네트워크의 다른 컨테이너는 8766에 닿을 수 있다(토큰 필요).
- `AXIS_TRUSTED_PROXIES`를 너무 넓게(예: 0.0.0.0/0) 주면 XFF 위조가 다시 된다. 기본은 loopback.
- 세션 저장소(`sessions.db`, 0600)에는 살아 있는 세션의 요청문/고른 행 이름/경로가 평문으로 있다(끝/만료면 지움). 디스크를 읽을 수 있는 사람은 진행 중 세션 토큰 없이도 내용을 볼 수 있다(토큰·키는 안 들어 있음).
- 스케줄러가 빌드하는 로컬 픽스처(loopback)는 규칙 검사를 안 받는다(`--safe-forms` 포함). loopback에 진짜 서비스(예: 관리 화면)가 떠 있는 머신에서 그 주소를 pipeline.json에 적으면 빌더가 그걸 누른다(빌더 위험 규칙과 non-GET 차단은 그대로). pipeline.json을 쓸 수 있는 사람 = 운영자로 본다.
- 흐름 제어가 IP 기준이라 NAT 뒤 여러 사용자는 한 버킷을 나눠 쓴다.
