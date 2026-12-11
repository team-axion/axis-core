# 데모 v0 (중간보고 11/21용 end-to-end)

작성 2026-10-29, §1-2는 2026-11-07에 3분 대본으로 고쳐 씀(`feat/demo-hardening`, 점검 결과 §10). LLM 호출 0회, API 키 없음. 코드: `axis/serve/`(서버), `widget/axis-widget.js`(위젯), `extension/`(MV3 주입기), `axis/label/`(라벨), `maps/`(데모 지도), `eval/maps/hanbit-living`(한빛 리빙 지도), 테스트 `tests/test_demo_e2e.py`, 리허설 `tools/demo_walk.py`.

이야기: 운영자가 `<script>` 한 줄을 넣으면 오른쪽 아래에 둥근 **도움** 런처가 생긴다. 누르면 길 안내 패널이 열리고(첫 화면은 입력칸과 안내 방식 세 줄, 앞서 찾은 요청이 있으면 최근 찾은 일도), "주문 취소하고 싶어"라고 치면 미리 만든 지도에서 목표를 찾아 같은 화면에 고른 후보와 가는 길을 보여 준다(되돌릴 수 없는 단계 경고). 안내를 시작하면 모서리의 코치 카드가 지금 할 일, 다음 단계, 목표를 보여 주고 실제 요소에 테두리를 그려 한 단계씩 안내한다. 누르는 건 전부 사람이 한다. 엉뚱한 곳을 누르면 지금 화면을 알아보고 경로를 다시 찾는다. 되돌릴 수 없는 단계는 카드에 붙어 뜨는 두 단계 확인 창(체크한 뒤 버튼 위치 보기)을 거쳐야 테두리를 보여 주고, 위젯은 절대 대신 누르지 않는다. 같은 위젯 파일을 크롬 확장이 다른 사이트(gov.uk)에도 넣는다.

## 1. 실행 (깨끗한 체크아웃에서)

준비(한 번): `pip install -r requirements.txt && playwright install chromium`. 아래 `PY`는 venv의 python(이 맥에서는 `/Users/neuron.bot/gradproject/AXIS/.venv/bin/python`).

터미널 세 개에 하나씩 띄운다(2026-11-07부터 한빛 리빙도 같이):

```
$PY -m axis.serve --maps maps eval/maps/hanbit-living                                        # 1) 서버 :8765
$PY -m tests.fixtures.mini_admin --port 8000 --widget http://127.0.0.1:8765/widget.js --skin        # 2) mini_admin (영어 관리자 화면)
$PY -m tests.fixtures.widget_v2_site --port 8001 --widget http://127.0.0.1:8765/widget.js --skin    # 3) 한빛 리빙 (한국어 쇼핑몰)
```

- 1)은 `maps/` 아래 ACTIVE 지도 6개(mini-admin, govuk-demo, 그리고 평가용 실사이트 지도 datago, govuk, konkuk, sauce) + 한빛 리빙 지도 1개를 읽는다. `--maps`는 지도 루트를 여러 개 받고, ACTIVE가 있는 사이트 폴더를 바로 줘도 된다. 같은 site id가 두 곳에 있으면 시작하지 않는다(오류). `--maps` 없이 띄우면 예전처럼 `maps/`만 읽어서 한빛 리빙에서 물으면 "서버에 연결하지 못했어요. (unknown site hanbit-living)"이 뜬다.
- 2), 3)은 모든 페이지에 운영자 `<script>` 한 줄을 넣는다. `--skin`은 데모용 겉모습(CSS 블록 하나, DOM과 글자는 그대로, `docs/ui-redesign.md` §8)이고 빼면 평가 때와 같은 모양이다. 3)은 쿠키 배너, 설문 창(/furniture/ 아래), 호버 메뉴가 있는 픽스처다(`tests/fixtures/widget_v2_site.py`, 배너를 끄려면 `--no-overlays`). 한 번 닫은 배너는 같은 탭의 sessionStorage에 남아 다시 안 뜬다. 처음 상태로 보려면 새 탭.
- 확장(범용, v0.4): `chrome://extensions` → 개발자 모드 → "압축해제된 확장 프로그램 로드" → `extension/` 폴더. 서버가 `GET /sites`로 알려 주는 사이트에서만, 그리고 팝업에서 사이트별로 `허용`을 누른 사이트에서만 위젯을 넣는다(`docs/extension.md`). 서버 주소는 `extension/config.js`의 `server`(지금 `https://desktop-3u3ct3d.taile2e3e8.ts.net:10000`). 로컬 데모 서버(127.0.0.1:8765)로 쓰려면 `server`와 manifest `host_permissions`를 그 주소로 바꾸고 `sites`에 개발용 출처를 적는다. 운영자 태그가 이미 있는 페이지에서는 먼저 뜬 쪽 하나만 뜬다.
- `demo/index.html`(= `http://127.0.0.1:8765/demo/`)은 3분 진행표, 탭 링크, 태그 한 줄 예시가 있는 시작 페이지다(데모 전용, 평가와 무관). 이 페이지 자체는 지도에 없는 화면이라 여기서 물으면 빨간 "지도에 없는 화면" 안내가 나온다.
- **한 명령으로(2026-11-08, `docs/server-bundle.md` §9)**: `$PY -m axis.bundle serve --demo-sites`가 위 1)-3)을 한 프로세스로 띄운다(같은 포트 8765/8000/8001 + 리버사이드 도서관 8002, 새솔시 8003, 같은 픽스처와 `--skin`). 데이터는 `.bundle-data/`(레포 `axis.db`와 따로), 요청문은 기록에 안 남김. 도커는 `docker compose up --build`. 데모 대본은 그대로.
- 자동 확인: `$PY -m tests.test_demo_e2e`(약 20초, 데모 명령 3개를 하위 프로세스로 띄워 보는 검사 포함), 떠 있는 데모에 대고 대본을 따라가는 리허설은 `$PY tools/demo_walk.py`(§2.1).
- mini_admin 지도는 `maps/`에 체크인돼 있어서 빌드 없이 된다. 다시 만들려면(약 50초):
  ```
  $PY -m axis.build --url http://127.0.0.1:8000/ --site mini-admin --out maps --depth 2 --explore-search --activate
  $PY -m axis.label.heuristic maps/mini-admin/<새 버전> && $PY -m axis.label.manual maps/mini-admin/<새 버전> axis/label/specs/mini-admin.json
  ```
  `$PY -m tests.test_demo_e2e --rebuild`가 이 과정을 임시 폴더에서 한다. 한빛 리빙 지도는 `$PY -m eval.widget_v2 build`(배너 없이 빌드, 휴리스틱 라벨만).
- 위젯/관측기를 고치면 `$PY tools/sync_extension.py`로 확장 사본을 맞춘다(테스트가 다르면 실패시킴).
- 서버 옵션: `--maps`, `--port`, `--db`(기본 `axis.db`, git 무시). 요청마다 `latency_ms`, `llm_calls`가 응답에 있고 로그에도 찍힌다(기본 0).
- 검색 옵션(2026-11-06, `feat/llm-labeler`, 측정은 `docs/labeler.md` §3.4): `--lex base|strip|tri|strip+tri|strip+tri+word2`(기본 base), `--label-sets a,b`, `--llm-rerank`(상위 5개를 학교 서버 LLM이 다시 고름, 요청당 0-1회), `--llm-rerank-reject`, `--llm-rewrite max|concat`. **데모 기본은 전부 끔(LLM 0회)**. 켜면 `/plan`과 위젯 `/session` 시작 둘 다에 적용되고, LLM이 실패(502, 연결 거절, 8초 초과)하면 그 요청은 BM25 결과로 물러난다(응답 `llm.errors`, StepEvent `note.llm_errors`, §2.2에서 확인).

## 2. 11/21 데모 대본 (3분)

준비가 끝난 상태(§2.1)에서 시작한다. 크롬 탭 세 개를 새로 연다: ① `http://127.0.0.1:8000/` ② `http://127.0.0.1:8001/` ③ `https://www.gov.uk/`(인터넷이 될 때만). 화면 확대 125%. 아래 "화면" 칸의 파일은 `tools/demo_walk.py`가 main 병합 뒤 코드로 찍은 화면이다(`results/demo-hardening/walk/*.png`, 커밋됨).

| 시간 | 할 일(말할 것) | 화면에 나와야 하는 것 |
|---|---|---|
| 0:00-0:15 | ① 탭. "사이트를 미리 상태와 행동의 지도로 만들어 두고, 요청이 오면 그 지도에서 길을 찾아 화면에 표시한다. 이 사이트 지도는 상태 13개, 행동 194개." | mini_admin 대시보드(흰 머리글, "12 open orders." 카드와 막대 그래프), 오른쪽 아래 파란 원형 **도움** 런처(라벨 '도움'은 10초 뒤 원형으로 접힘)(`s0_ready.png`) |
| 0:15-0:40 | **도움** → "주문 취소하고 싶어" → Enter | 오른쪽 아래 둥근 "길 안내" 패널, 찾은 뒤 같은 화면에 결과: "찾은 일 5" 고른 후보 **주문 취소하기**(3단계 · 되돌릴 수 없음 · Order 2021 화면) + "다른 후보 4개", "가는 길 3단계" ① Orders 링크 ② 목록에서 원하는 항목 ③ Confirm cancel 버튼(빨간 원 숫자 + **되돌릴 수 없음** 배지 + 손 라벨), 확인 규칙 한 줄, 파란 알약 **안내 시작**(`s1_ask.png`) |
| 0:40-1:10 | **안내 시작** → 테두리 친 Orders를 직접 누름 → 카드의 항목 목록에서 "Order 1003" → 테두리 친 줄을 누름. "누르는 건 전부 사람이다." | 오른쪽 아래 말풍선 모양 카드 "단계 1 / 3", 지금 할 일 "Orders 링크를 누르세요"(이름은 회색 칩), 회색 상자에 "다음"과 "목표 주문 취소하기". Orders에 파란 둥근 테두리 + 말풍선. 목록 화면에서 카드에 항목 버튼들, 고르면 그 줄에 테두리. Order 1003 화면으로 바뀜 |
| 1:10-1:35 | 확인 창을 읽고 체크 → **버튼 위치 보기** → 누르지 않고 **그만하기** | 카드 바로 위에 빨간 테두리의 확인 창 "누르면 되돌릴 수 없어요", 서버 경고 + 손 라벨, ① 체크 칸 ② "버튼 위치 보기". 페이지는 어두워지지 않는다. 체크 전에는 위치 보기가 꺼져 있고 테두리 없음, 창 아래 "버튼은 직접 눌러요. 안내는 대신 누르지 않아요."(`s2_follow.png`). 체크하고 누르면 **Confirm cancel** 버튼에 빨간 둥근 테두리 + 빨간 말풍선, 카드 "단계 3 / 3"(`s3_confirm.png`). 그만하기 → 테두리와 카드가 사라짐 |
| 1:35-1:55 | 대시보드에서 다시 "주문 취소하고 싶어" → 안내 시작 → 테두리 대신 상단 **Help**를 누름 | Help 화면으로 바뀌고 카드에 "다른 화면이라 여기서 가는 길을 다시 찾았어요." 새 경로 첫 단계(Help 화면의 Orders 링크)에 테두리(`s4_replan.png`). 그만하기 |
| 1:55-2:35 | ② 탭(한빛 리빙). **도움** → "의자 보러 가고 싶어" → 안내 시작 → '가구' 위에 마우스만 올림 → 펼쳐진 '의자'를 누름. "마우스를 올려야 열리는 메뉴도 단계로 안내한다." | 아래쪽 쿠키 배너(위 모서리 둥근 짙은 띠). 가는 길 1 '가구' 메뉴에 마우스를 올려 펼치세요 2 목록에서 '의자'. 시작하면 '가구'에 둥근 점선 테두리 + 말풍선 "… 누르지 말고 올려만 두세요. 누르면 다른 화면으로 넘어가요."(`h1_hover.png`). 올리면 메뉴가 열리고(본문은 메뉴 높이만큼 아래로 비켜남) '의자'에 실선 테두리, 말풍선은 '의자' 오른쪽, 카드 "단계 2 / 2"(`h2_hover_child.png`). 누르면 의자 목록 화면, 카드 "도착했어요. 안내는 여기서 끝나요." 이 화면에서는 설문 창이 같이 뜬다(픽스처가 일부러 띄움)(`h3_arrive.png`) |
| 2:35-3:00 | ③ 탭(확장). **도움** → "연금 얼마 받는지 알고 싶어" → 안내 시작. 마무리: "안내하는 동안 LLM 호출은 0번, Enter에서 첫 테두리까지 로컬에서 약 30 ms." | 후보 1위 "국가 연금 예상 수령액 확인하기", 'Check your State Pension forecast' 링크에 테두리. **인터넷이 안 되면** ③ 대신 `docs/figures/govuk-demo/route.png`를 연다: 저장된 gov.uk 지도(2026-10-29 빌드, 상태 11)에서 같은 요청의 경로 1단계(`g1_govuk_offline.png`, §2.2) |

- 시간이 남거나 질문이 오면: ② 탭 새 탭에서 "매장 찾기" → 시작하면 테두리 대상(바닥글 '매장 찾기')을 쿠키 배너가 가려서 카드에 "먼저 이 창을 닫으세요", 배너의 × 버튼에 주황 둥근 테두리, 카드는 버튼을 가리지 않는 모서리로. '모두 동의'/'거부'는 가리키지 않는다(`h4_cookie.png`). ×를 누르면 '매장 찾기'에 테두리(`h5_cookie_closed.png`). ① 탭 주소창에 `/no-such-page` → 카드 "길을 잃었어요" + 연한 빨강 상자 "지도에 없는 화면이에요" + "여기서 다시 찾기"/"시작 화면으로 가기"(`s5_lost.png`).
- 0:15-0:40 후보 부제의 "Order 2021"은 지도를 만들 때 본 예시 화면 제목이다. 실제로 고르는 주문(1003)과 달라도 맞는 동작이다. 물으면 그렇게 답한다.
- 숫자를 말할 때: 위 30 ms는 2026-11-07 `tests.test_demo_e2e` 4번 실행의 Enter→첫 테두리 p50 25.5-29.0 ms / p95 33.4-37.5 ms(각 20회, 같은 맥, 사람이 시작을 누르는 시간 제외, `results/demo-hardening/README.md`). 평가 숫자(성공률 등)는 슬라이드의 `results/numbers.json` 값만 쓰고 데모 중에 새로 재지 않는다.
- LLM을 켠 시연은 대본에 없다. 대본 전체가 LLM 없이 돈다.

### 2.1 데모 전 점검 (당일, 시작 30분 전)

레포 폴더에서 차례로. 하나라도 기대와 다르면 §2.2.

```
cd <레포>; PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
git status --short --branch && git log --oneline -1                 # 발표할 커밋인지
lsof -nP -iTCP:8765 -iTCP:8000 -iTCP:8001 -sTCP:LISTEN              # 아무것도 안 나와야 함(나오면 그 PID를 kill)
$PY tools/sync_extension.py --check                                  # "extension copies up to date"
$PY -m tests.test_demo_e2e                                           # 마지막 줄 ALL PASS (약 20초)
$PY -m tests.test_widget_v2                                          # 16/16 passed (약 20초)
# 터미널 세 개에 §1의 1) 2) 3)을 띄운다
curl -s http://127.0.0.1:8765/health                                 # sites에 mini-admin, hanbit-living, govuk-demo, llm_calls 0
$PY tools/demo_walk.py --out /tmp/axis-walk                          # "14/14 ok, 바깥 요청 0" (약 10초)
$PY tools/demo_fallback_check.py --out /tmp/axis-fallback.json       # ok 3줄 (약 20초, 데모 포트 안 씀)
curl -s -o /dev/null -w "%{http_code}\n" -m 5 https://www.gov.uk/    # 200이면 ③ 탭을 실제로, 아니면 route.png
```

- 리허설(`demo_walk.py`)은 떠 있는 서버에 세션을 몇 개 만든다(StepEvent가 `axis.db`에 남음). 깨끗한 기록이 필요하면 `--db`를 다른 파일로 서버를 띄운다.
- 크롬(사람이 직접, 자동 점검이 못 하는 부분): `chrome://extensions`에서 AXIS 확장 새로고침(↻), 오류 없음 확인. 설치된 Google Chrome은 명령줄로 확장을 못 올려서 확장은 자동 점검이 Chromium에서만 했다(§10). 그래서 리허설 때 확장을 켠 크롬에서 ① 탭 대본 한 번(127.0.0.1:8000은 운영자 태그와 확장이 둘 다 위젯을 넣으려 하고 먼저 뜬 쪽 하나만 남는다. 확장 쪽이 남는 경우는 자동 점검에 없음)과 ③ 탭 대본 한 번(인터넷이 될 때)을 손으로 해 본다. 탭 세 개는 리허설 뒤 **새로** 연다(리허설한 탭은 쿠키 배너가 이미 닫혀 있음).
- 화면: 알림 끄기, 확대 125%, 터미널은 다른 데스크톱으로.
- vLLM(학교 LLM, localhost:18001)은 대본에 필요 없다. 켜거나 끄지 않는다.

### 2.2 문제가 생기면

| 증상 | 확인 | 이렇게 한다 |
|---|---|---|
| 도움 런처가 안 뜸 | `curl -s http://127.0.0.1:8765/health`가 안 되면 서버가 죽음 | 1) 서버를 다시 띄운다(§1 명령). 진행 중이던 안내는 끊긴다: 옛 토큰은 401이 되고 위젯은 닫힌 상태로 돌아온다. 페이지를 새로 고치고 **도움**부터 다시(`tools/demo_fallback_check.py` 3번이 확인) |
| 한빛 리빙에서 물으면 "서버에 연결하지 못했어요. (unknown site hanbit-living)" | `/health`의 sites에 hanbit-living이 없음(서버를 `--maps` 없이 띄움) | 서버를 `--maps maps eval/maps/hanbit-living`으로 다시 띄운다 |
| vLLM이 502 / 꺼짐 | `curl -s -o /dev/null -w "%{http_code}" http://localhost:18001/v1/models` | 대본은 LLM을 안 부르므로 그대로 진행. 서버를 `--llm-*`로 띄웠다면 요청마다 BM25로 물러나 후보와 경로는 같다(502 가짜 서버와 연결 거절 둘 다 확인, §10). 그래도 기본 명령(LLM 0회)으로 다시 띄운다. LLM 관련 숫자는 커밋된 결과(`results/numbers.json`, `test_numbers`가 최신인지 검사)로만 말하고 시연 중에 부르지 않는다 |
| 인터넷 끊김 | `curl -m 5 https://www.gov.uk/` 실패 | ①② 탭과 서버는 전부 127.0.0.1이라 그대로 된다(리허설의 바깥 요청 0). ③ 대신 `open docs/figures/govuk-demo/route.png`(저장된 지도의 경로), 더 보여 줄 때 `open docs/figures/viewer.html`(지도 뷰어, 파일로 열림). 서버 응답을 직접 보일 때: `curl -s -X POST http://127.0.0.1:8765/session -H 'content-type: application/json' -d '{"site":"govuk-demo","query":"연금 얼마 받는지 알고 싶어"}'` → 후보 "국가 연금 예상 수령액 확인하기", 단계 "'Check your State Pension forecast' 링크를 누르세요", `llm_calls` 0 |
| gov.uk는 열리는데 위젯이 안 뜸 | `chrome://extensions`에서 확장 오류, 서버가 :8765인지 | 확장 새로고침 → 탭 새로고침. 안 되면 위 route.png로 |
| gov.uk가 403/캡차 | 화면에 봇 확인 | 더 시도하지 말고 route.png로(사이트 예의, 문서 로드를 늘리지 않음) |
| "길을 잃었어요"(같은 단계 3번) | 카드 문구 | "여기서 다시 찾기". 대본대로 누르면 안 나온다 |
| 후보가 엉뚱함 / "못 찾았어요" | 요청 문장이 대본과 다름 | 대본 문장을 그대로 친다(라벨에 없는 표현은 못 찾을 수 있음, §6) |
| 포트가 이미 사용 중 | `lsof -nP -iTCP:8765 -sTCP:LISTEN` | 그 PID를 `kill` 후 다시 |
| 앞 안내가 남아 있음 | 코치 카드가 보임(접혀 있으면 런처에 진행 점) | **그만하기** 또는 새 탭 |

## 3. 무엇이 진짜고 무엇이 가짜/수동인가

| 부분 | 상태 |
|---|---|
| mini_admin 지도 | 진짜 빌더 출력(`axis.build`, 2026-10-29 새로 빌드, 검증 오류 0). 사이트는 로컬 테스트 픽스처 |
| gov.uk 지도 | 진짜 실사이트 보정 빌드(`midterm/research/calibration/govuk/base`, depth 1, 상태 11) 사본. 원본은 안 건드림. `manifest.site`는 `govuk`인데 폴더는 `maps/govuk-demo/` |
| LLM 라벨 | `axis/label/llm.py`(학교 서버 qwen35-9b, 오프라인). 데모 지도에는 **안 넣음**: 손 라벨과 같이 넣으면 바꿔 말하기 top1 0.775 → 0.730, 오탐 0.45 → 0.55(`docs/labeler.md` §3.2) |
| 한국어 라벨 | **손으로 씀**(`axis/label/specs/*.json`, producer=manual). mini_admin 55개, gov.uk 36개. gov.uk 지도에 운전면허 화면이 없어서 "운전면허" 요청은 "못 찾았어요"가 맞는 동작이다(대신 "자동차세 내기"=Tax your vehicle 링크) |
| 휴리스틱 라벨 | `axis/label/heuristic.py`, 제목/UI/위험 행동 이름 템플릿. 영어 이름을 번역하지 못해서 한국어 요청에는 거의 도움 안 됨(수동 라벨이 실제로 일함) |
| 검색 | BM25(numpy), 공백 토큰 + 한글 bigram + 작은 불용어 목록, 최저 점수 2.0. 임베딩 없음. 선택 LLM rerank/rewrite는 플래그로만(기본 끔) |
| 목표 선택 | BM25 1위 중 지금 화면에서 갈 수 있는 첫 후보. LLM 없음, margin 판단 없음 |
| 단계 문구 | 서버가 행동 종류/role/이름으로 만든 한국어 문장 + 수동 action_hint 라벨(있으면) |
| 음성 입력 | 없음(버튼만, 꺼짐 + "음성 입력은 아직 없어요") |
| 위험 판정 | 빌더의 이름 패턴/네트워크 근거 그대로. 위젯이 따로 판단 안 함 |
| 지도 없는 베이스라인 비교 | 없음 |

## 4. 측정 (2026-10-29, 리뷰 수정 뒤 최종 실행 `python -m tests.test_demo_e2e --runs 20 --govuk`, 맥 로컬, headless Chromium)

- 12개 항목 전부 통과(`ALL PASS`): 정적 검사 1 + 운영자 모드 8(i-iii, iv-v, vi, x 입력 단계, xi 키보드, vii, viii, ix) + DB/LLM 1 + 확장 1 + gov.uk 1.
- Enter → 첫 테두리 (위젯 안에서 잼: Enter→미리보기 + 시작 클릭→테두리, 사람이 시작을 누르는 시간 제외), 20회: **p50 27.2 ms, p95 32.7 ms**(최대 33.1). 나눠 보면 미리보기 p50 11.3 / p95 17.3 ms, 시작→테두리 p50 15.7 / p95 17.1 ms(관측기 스냅샷 + /where 1회 + resolve), 서버 /plan 처리 p50 1.4 / p95 1.8 ms. Playwright가 잰 클릭 포함 전체 벽시계는 p50 146 ms(자동화 오버헤드 포함). 리뷰 수정 전 실행은 p50 31.2 / p95 34.2 ms였다(같은 조건, 실행마다 몇 ms 흔들림).
- LLM 호출: 0(이 측정 때는 코드에 LLM 경로 없음. 11-06부터 `--llm-*` 플래그로만 켜지는 선택 경로가 있고 기본은 꺼짐, step_events `SUM(llm_calls)=0`, 브라우저에서 127.0.0.1 밖으로 나간 요청 0).
- 위젯이 누른 것 없음: 확인 창까지 가서 멈춤 → 취소 엔드포인트(`POST /api/orders/<id>/cancel`) hit 0, POST 전체 0. 사용자가 직접 누름 → 정확히 1(`POST /api/orders/1003/cancel`). 위젯 코드에 `click()/dispatchEvent/submit/requestSubmit/new MouseEvent/.value=` 없음(테스트가 검사).
- 재경로: 대시보드에서 Help로 새면 새 경로 첫 단계 출발 = Help 상태(`s_cdc8b9d7fb`). 지도 밖(404) → `lost`, 빨강.
- 그만하기: 안내 중 리스너 5개 → 0, 테두리 없음, sessionStorage 비움, 그 뒤 클릭 2번에 /where 요청 0.
- 오염 페이지(메인 월드에서 `getAttribute('aria-label')`이 `PATCHED`): 페이지는 `PATCHED`를 보지만 관측기는 깨끗한 realm으로 우회 → `integrity=neutralized`, 위젯이 "기본 기능 일부를 바꿨지만 우회했어요"(당시 문구) 안내를 띄우고 **안내는 정상**(첫 테두리가 Orders 링크 위치와 일치).
- 입력 단계: 입력칸에만 테두리 + 안내 문구(placeholder), 값은 안 채움. 사용자가 친 값(`widget`)은 step_events 어디에도 없음.
- 확장(MV3, headless Chromium + persistent context + `--load-extension`): 같은 취소 흐름 통과, 메인 월드에서 `axisObserve`/`__axisWidget` 안 보임(격리 월드 확인), 마지막 버튼 hit 0.
- gov.uk(확장, 익명, robots.txt에서 `/`, `/check-state-pension` 허용 확인, 폼 없음, 문서 로드 사이 1초 이상): "연금 얼마 받는지 알고 싶어" → 1위 "국가 연금 예상 수령액 확인하기", 실제 링크에 테두리(위치 일치), 사람처럼 누르니 `/check-state-pension` 도착 → "도착했어요". "자동차세 내고 싶어" → 'Tax your vehicle' 링크에 테두리. 이 실행의 문서 로드 3회(모두 200). 디버깅과 두 번의 전체 실행까지 합친 오늘 gov.uk 문서 로드는 총 9회(실행 1회당 최대 15 제한은 테스트가 검사). 첫 실행에서 두 줄로 접힌 링크의 테두리 가운데가 글자 사이 빈칸이라 클릭이 안 먹었다 → 스크립트 사용자가 가운데가 누를 수 있는 요소가 아니면 첫 줄 글자를 누르게 고쳤다(위젯 문제는 아님, 테두리 위치는 맞았음).
- StepEvent: 세션 27, 이벤트 91 (plan/검증/재경로/중단/도착이 outcome·verdict·tier·ground_result·지연 분해와 함께 들어감).

## 5. API (서버 v0, `axis/serve/app.py`)

| 요청 | 본문 | 응답 핵심 |
|---|---|---|
| `GET /health`, `GET /maps` | | 사이트 목록, 버전/상태/행동/라벨 수 |
| `POST /plan` | `{site, query, current?: {url, ui, signature}, session_id?, client?, k?}` | `session_id, current(where 결과), src, candidates[{goal{state_id,action_id}, text, score, reachable, n_steps, ends_irreversible, label_id}], chosen, plan{goal, goal_state, ends_irreversible, steps[{idx, action_id, kind, src, dst, locator, slot, slot_hint, irreversible, prereq, in_place, text, hint, warning}]}, entry_url, latency_ms, llm_calls` |
| `POST /where` | `{site, snapshot, expected_state?}` | `state_id, verdict(same/uncertain/different/none), score, tier(green/yellow/red), by, on_expected, candidates` |
| `POST /replan` | `{site, current, goal, session_id?}` | `plan`, `from_entry`(지금 화면을 몰라서 entry에서 짰나) |
| `POST /event` | `{session_id, step: StepEvent 필드, note?}` | `step_idx` |
| `GET /widget.js`, `/observer.js`, `/demo/` | | 정적 파일 |
| `POST /session` | `{site, query, current?, client?, k?, lang?}` | `/plan`과 같되 `token`(불투명), `rev`, `plan` locator 전부 null. **위젯은 2026-11-06부터 이것만 씀** |
| `POST /session/state` | `{token}` | view = `{session_id, phase(preview/guide/confirm/lost/done), pos, n, rev, plan, step(지금 단계, phase=guide일 때만 locator), picked, entry_url, nonce(confirm일 때만)}` + `query, result` |
| `POST /session/check` | `{token, snapshot, reason?, did?, filled?: {pos, action_id}, restart?}` | view + `decision`(stay/advance/back/goal/lost/replan/noroute/restart/restart_noroute) + `where`, `expected_state` |
| `POST /session/confirm` | `{token, nonce}` | view(이제 locator 있음). nonce 틀림/만료/재사용 409 |
| `POST /session/choose`, `/pick`, `/event`, `/end` | `{token, ...}` | 후보 바꾸기 / 고른 행 이름 / StepEvent / 세션 끝(마지막 기록 같이) |

보안 설계와 남은 위험은 [`docs/security.md`](security.md). 모든 요청에 IP별 토큰 버킷(초당 50, 버킷 200), 본문 256 KiB, POST는 JSON만.

- `llm_calls`는 그 요청에서 부른 LLM 수(기본 설정이면 항상 0), `latency_ms.llm_ms`는 그 시간(search_ms에 포함). `/maps`에 `search`(검색 설정), `label_sets_used`가 추가됐다(필드 추가만, 기존 필드 그대로).
- `snapshot`은 관측기 출력 중 `url, ui, signature`만(요소 목록, 화면 글자 안 보냄). 다만 URL은 쿼리까지 서버로 간다(검색어가 URL에 있으면 서버가 받는다, 저장은 안 함).
- CORS: 기본 `127.0.0.1/localhost`(아무 포트)와 `chrome-extension://`만, `--cors 정규식`으로 바꾼다. 확장은 페이지 출처가 아니라 백그라운드에서 fetch.
- `axis.db`: `models.STEP_EVENTS_DDL` 그대로. `/plan`이 GuideSession 1행 + plan 이벤트 1행을 쓰고, 위젯이 검증마다 `/event`로 1행(expected/observed state, verdict, action, ground_result/via, tier, user_did, outcome, capture/locate/ground/total ms). `step_idx`는 세션 안 이벤트 순번이고 경로상 단계 번호는 `note.plan_step`.

## 6. 알려진 한계

- 독립 리뷰(1회)에서 나온 것 중 고친 것: 그만하기/끝 뒤에 늦게 온 /where·/replan 응답이 안내를 되살리던 문제(epoch로 버림), `different` 판정에서 "도착"으로 보던 것(→ 길 잃음), 기대 상태가 uncertain인데 다른 상태가 same이면 기대 상태를 고르던 것, risk unknown이지만 위험해서 안 누른 행동(`Save changes`)에 확인 창이 없던 것, DOM 변화마다 다시 스크롤/이벤트 기록/확인 체크 풀림, css 폴백이 여러 개에 맞아도 첫 요소를 고르던 것, 뒤로 가기 때 입력칸을 건너뛰던 것, 요청 시간 제한 없음(8초), projection 메모 누수, 모르는 goal에 500, 라벨 쓰기 실패 시 정리.
- (2026-11-06 `feat/widget-hardening`) 아래 (1)(2)(3)은 고쳤다: 진행 상태/확인은 서버 세션, 저장소엔 토큰만, 확장은 `chrome.storage.session`, `choose`가 세션 목표/순위도 고침, shadow root closed(테스트 훅만 open). `<axis-help>`를 먼저 만들어 위젯을 막는 DoS는 그대로(`docs/security.md` §4).
- 리뷰에서 나왔지만 **안 고친 것**(2026-10-29 기준): (1) 진행 상태가 페이지 sessionStorage에 있다. 확장 모드에서도 사이트가 요청문과 경로를 읽을 수 있고, 위조한 경로(`confirm=false`)를 넣으면 위젯이 확인 없이 테두리를 그릴 수 있다. 확장은 `chrome.storage.session`(백그라운드 경유)으로 옮겨야 한다. 저장하는 건 요청문, 경로, 고른 행 이름이고 관측 URL은 뺐다. (2) 후보를 바꿔 고르면(`choose`) 세션의 goal_label_id/goal_rank가 처음 자동 선택 값으로 남는다. (3) 위젯 shadow root가 open이라 페이지가 위젯 입력칸을 읽을 수 있고, `<axis-help>`를 먼저 만들어 두면 위젯이 안 뜬다. (4) 그만하기와 응답이 겹치는 경합은 코드로만 막았고 테스트는 없다.

- 진행 판정은 "화면 상태가 바뀌었나"뿐이다. 클릭이 화면을 안 바꾸는 단계(제자리 click)는 테두리 요소를 눌렀는지로, 입력 단계는 change/Enter 또는 "입력을 마쳤어요" 버튼으로 넘어간다. 값이 맞는지는 모른다.
- 목표가 행동이고 도착 화면을 모르면(취소 확정, gov.uk 'Tax your vehicle') 사용자가 그 요소를 누른 순간 "끝"으로 본다. 결과(성공/실패)는 확인 안 함.
- where_am_i는 `url_template + ui_key` 일치가 먼저라, 지도에 없는 URL은 화면이 비슷해도 `none`(빨강). gov.uk 지도의 `/*` 템플릿은 한 칸짜리 아무 경로와 맞아서 다른 페이지가 HMRC 상태로 잡힐 수 있다(signature 비교로 보통 different/uncertain).
- 목록 항목(collection_item)은 이름으로 고른다. 지도 dst 제목이 힌트가 되는 경우(gov.uk 'Benefits')만 자동 선택, 숫자가 든 이름(Order 2021)은 힌트로 안 씀.
- 검색은 수동 라벨 품질에 달렸다. 라벨에 없는 표현("반품")은 못 찾거나 엉뚱한 후보가 1위일 수 있다. 최저 점수 2.0, 불용어 목록은 데모 지도 두 개로만 정했다.
- 경로 비용이 같으면 networkx 순서로 고른다("주문 검색" → 검색 폼 대신 대시보드의 'Find widgets' 링크).
- 위젯은 오른쪽 가장자리의 길 안내 패널(380px, 거의 화면 높이), 모서리의 코치 카드(372px), 카드에 붙는 확인 창이라 그 자리의 페이지 요소를 가릴 수 있다. 카드는 테두리 대상이나 고를 목록과 겹치면 다른 모서리로 옮기고, 테두리 대상은 가운데로 스크롤한다(`docs/ui-redesign.md` §3). 키보드만으로 끝까지 가기, aria-live, 대비(검은 배경 + 자홍 글자 같은 적대적 호스트 포함)는 `tests/test_ui_a11y.py`가 보지만 스크린리더 실사용 확인은 안 했다. 위젯은 Shadow DOM 안에서 호스트 페이지 CSS를 물려받지 않는 자기 스타일을 쓴다(데모 사이트 색과 맞추지 않음). 다만 호스트 CSS가 위젯을 담는 요소 자체를 숨기거나 옮기는 것은 막지 못한다.
- 운영자 모드에서 위젯은 `addEventListener`/`attachShadow`/`isTrusted` getter를 about:blank realm에서 꺼내 쓴다(2026-11-06). 그 밖의 DOM 함수(`querySelector`, `fetch` 등)는 페이지 realm 것이다.
- iframe 안 요소, SPA 해시 라우트, 무한 스크롤은 안 다룬다(빌더 한계와 같음).
- 확장 v0.4부터 사이트 목록은 서버(`GET /sites`)가 정한다. 사이트를 더하려면 서버에 지도를 올리면 되고, 사용자는 팝업에서 그 사이트를 한 번 허용한다. 옵션 페이지는 목록과 허용 상태를 보여 주기만 한다(읽기 전용).
- 지연 숫자는 로컬(같은 맥, 지도 작음) 기준이다. 상태 수천 개 지도, 원격 서버에서는 안 쟀다.

## 7. 스키마 구멍 / 이율원이 확인할 결정

1. **`LabelSetMeta.producer`에 `heuristic`이 없다**: 휴리스틱 라벨은 `producer=static_ax`, `model=heuristic-v0`, notes에 이유를 적었다. 값을 추가할지 결정 필요.
2. **후보 순위/목표 점수 칸이 없다**: 순위는 서버 계산값(응답 `candidates`), `GuideSession.goal_rank`에 고른 순위만 남는다.
3. **한국어 단계 문구**: 스키마의 `Label(kind=action_hint)`를 단계 보조 문장으로 썼고(수동 라벨), 기본 문장은 서버가 role/이름/슬롯으로 만든다. 지도 파일은 안 바꿈.
4. **`StepEvent.step_idx`가 PK라 한 단계에 여러 이벤트가 생기면 겹친다**: 세션 안 순번으로 쓰고 경로상 단계는 `note.plan_step`(JSON)에 넣었다. note에 `event/reason/decision`도 있음. 칸으로 올릴지 결정 필요.
5. **목표가 dst를 아는 행동이면 dst 상태를 목표로 바꿨다**(상태마다 있는 같은 검색 폼이 후보 여러 개로 갈라지지 않게). dst 모르는 행동만 목표=행동.
6. **`models.plan()`은 부를 때마다 projection을 새로 만든다**: 서버가 `models._projection`을 그래프 객체 기준 메모로 바꿔 끼웠다(plan 코드는 그대로). models에 캐시 인자를 넣는 게 깔끔하다.
7. **where_am_i 입력 URL 정규화**: 빌더 템플릿은 쿼리 키를 정렬해서 쓰는데 `url_matches`는 들어온 문자열을 그대로 본다. 서버가 path + 정렬한 쿼리로 바꿔서 넘긴다(`store.norm_path`). models 쪽에 공용 함수가 있으면 좋다.
8. **슬롯 항목 고르기 규칙**: 빌더 slot 바인딩(같은 role+within+frame, 묶음 css)을 위젯이 다시 구현했다(`slotItems`). 관측기 `resolve`에 슬롯 바인딩(이름으로 고르기)을 넣는 게 맞다(빌더 `SLOT_JS`와 중복).
9. **gov.uk 사본의 site 이름**: `manifest.site=govuk`, 폴더/서버 site id = `govuk-demo`. 서버는 폴더 이름을 쓴다.
10. **tier/진행 규칙**: same→green, uncertain→yellow("화면이 지도와 조금 달라 보여요…"), different·none→빨강(길 잃음, 여기서 다시 찾기/시작 화면), 지도 안 다른 상태(same/uncertain)→재경로. 서버 응답 `tier`는 different를 yellow로 내지만 위젯은 different를 길 잃음으로 처리한다. 기대 상태는 최고 후보와 판정 등급이 같을 때만 우선. 임계값(0.85/0.60)은 스키마 기본값 그대로.
13. **확인 창 규칙**: `irreversible=yes`이거나, `unknown`이지만 빌더가 위험해서 안 누른(`not_executed_risky`) 행동이면 확인 창 먼저(`step.confirm`). 예산 때문에 안 누른 링크(gov.uk 'Tax your vehicle')는 "결과 모름" 배지만.
11. **위젯 파일 형식**: "단일 ES module"을 요청받았지만 운영자 태그가 `type=module` 없는 `<script async>`이고 content script도 모듈이 아니라서 import/export 없는 단일 IIFE 파일로 했다.
12. **mini_admin 픽스처 수정**: `serve(port, inject)`와 CLI `--port/--widget`을 추가했다(기본값은 예전과 같음, 빌더 테스트 영향 없음).

## 8. 팀원이 바꿔 끼울 자리

| 담당 | 지금 v0 | 바꿀 때 지킬 인터페이스 |
|---|---|---|
| 라벨러 (엄정석) | `axis/label/heuristic.py`(템플릿), `axis/label/manual.py` + `specs/*.json`(수동), `axis/label/llm.py`(LLM, `docs/labeler.md`) | `labels_for(gv, label_set) -> list[models.Label]` + `axis.label.write.write_label_set(vdir, LabelSetMeta, labels)`(새 세트 이름으로 추가만, 쓰고 나서 검증). 목표가 행동이면 `action_id`, 단계 보조 문장은 `kind=action_hint` |
| 검색/목표 선택 (엄정석) | `axis/serve/search.py` BM25 + `SearchConfig`(선택 LLM rerank/rewrite), `store.search_goals` | `search_goals(sm, query, k, cfg=None, stats=None) -> [{goal{state_id, action_id}, score, text, label_id, label_set, ...}]`. LLM 호출 수/시간은 `stats`(LLMStats)로 받아 `llm_calls`, `latency_ms.llm_ms`에 채운다. 평가는 `python -m eval.label.eval_search` |
| 서버/평가 (김민수) | `axis/serve/app.py`(FastAPI), `events.py`(SQLite) | 위 §5 JSON 계약, `axis.db` = `models.STEP_EVENTS_DDL`. 평가 하네스는 `step_events`를 읽으면 된다(`note`의 `plan_step/event/decision`). `error_class`, `goal_rank` 정답 대조는 하네스 몫 |
| 위젯 다듬기 (이율원 또는 최환) | `widget/axis-widget.js`(한 파일, 그리기 함수 `renderPanel/renderBar/renderPick/renderDialog/renderImLost`, 문구 표 `STR.ko/en`) | 설정 `globalThis.AXIS_WIDGET_CONFIG = {server, site, client, transport?, store?, lang?, test?}`(운영자 태그는 `data-lang`, `data-axis-test`), 서버 계약 §5(`/session/*`), 테스트용 host 속성 `data-phase/pos/n/tier/src0/hl/hl-rect/integrity/listeners/latency/ready/lang`(+ 테스트 훅일 때 `data-session`, `__axisWidget.state()`). 사용자 이벤트는 `listen()`(isTrusted만)으로 붙일 것. 고친 뒤 `python tools/sync_extension.py` |

## 9. 겉모습 (2026-11-05, `feat/demo-style`) — 위젯 부분은 §9a로 바뀜

중간보고 화면이 너무 날것이라 픽스처와 위젯 모양만 다듬었다. 동작, 지도, 라벨, 테스트는 그대로다. 스크린샷과 설명은 [`docs/demo-assets/README.md`](demo-assets/README.md).

- **mini_admin**: `tests/fixtures/mini_admin.css`를 `<head>`에 `<style id="mini-admin-theme">` 하나로 넣는다. 어두운 상단 바 + 계정 드롭다운, 카드, 표처럼 보이는 목록(줄무늬, hover), 탭, 필터 대화상자(그림자로 배경을 어둡게 해서 클릭은 안 막음), 주/보조/위험 버튼(Delete는 빨간 외곽선, Confirm cancel은 빨간 버튼, 같은 요소), 설정 폼, 페이지 번호, 포커스 테두리, 900px 대응. 글자를 만드는 `::before/::after`는 없다(접근성 이름이 바뀌니까). 아이콘은 `content:""` + data: SVG(네트워크 요청 없음).
- **DOM이 안 바뀐 증명**: `python tools/style_identity_check.py` → `feat/demo-v0` 픽스처와 비교해서 스타일 블록만 빼면 14개 경로 HTML 바이트가 같고, 관측기(1280x900) skeleton_hash / key_src 목록 / ui / 보이기 플래그(ax_included, visible, covered)가 15개 화면(대시보드 메뉴/탭/대화상자 포함)에서 같다. 덤으로 스타일 입힌 픽스처로 지도를 다시 빌드하면 상태 13, 행동 194개 ID가 `maps/mini-admin/mini-admin-20261029-d00a70`와 전부 같았다(경고 0, 위험 hit 0).
- **위젯**: 글자 16px 이상, 누르는 곳 44px 이상(`tools/demo_screens.py`가 화면마다 재서 찍음). FAB에 아이콘 + 흰 테두리 그림자(어두운 페이지에서도 보임), 파란 머리 패널, 넓은 화면에서 후보 | 가는 길 두 칸, 단계 번호(마지막 되돌릴 수 없음 단계는 빨간 번호 + 배지), 테두리는 요소 바깥 6px에 파랑/흰 띠/남색 3겹 + 펄스(`prefers-reduced-motion`이면 끔), 말풍선 꼬리, 단계 막대에 신호등 색 띠 + 진행 막대, 확인 창은 그림자 배경 + 큰 체크 라벨. 선택자/class/id/ARIA/`data-*`는 그대로라 e2e가 그대로 통과한다. JS 변경은 모양용뿐이다: 테두리 여백 4→6px, 말풍선 위치 계산 + 꼬리 방향(`data-side`, `--ax`), 진행 막대(`aria-hidden` div 하나 + 폭).
- **대비**: `python tools/contrast_report.py` — 픽스처/위젯/랜딩 89쌍, AA 미달 0(일반 글자 4.5, 큰 글자/UI 경계/포커스 3.0, 손으로 옮겨 적은 쌍).
- **시작 페이지**: `demo/index.html`을 어두운 랜딩으로(태그 예시, 따라 하기 4단계, §4 숫자). 일부러 어둡게 해서 위젯이 어두운 사이트 위에서 어떤지 같이 본다.
- 스크린샷 다시 찍기: `python tools/demo_screens.py`(포트 8765/8000을 직접 띄우니 비어 있어야 함).

## 9a. 겉모습 다시 (2026-11-07, `feat/ui-redesign`)

§9의 모양을 1차(Hallmark Almanac 계열)에서 2차(둥근 상담 창: 원형 런처, 라운지 패널, 말풍선 카드)로 바꾸고 위젯 패널·코치 카드·확인 창 구조와 문구를 다시 썼다. 픽스처 겉모습은 이제 `--skin`(CSS만, 기본 끔)이고 스킨 없는 HTML은 예전과 바이트까지 같다. 동작, 지도, 라벨, 평가 결과는 그대로(S0 461 에피소드 전/후 같음). 디자인, 문구표, 전/후 화면, 증명은 [`docs/ui-redesign.md`](ui-redesign.md), 감사는 [`docs/ui-audit.md`](ui-audit.md). §2 대본의 '화면에 나와야 하는 것' 칸은 새 화면에 맞춰 고쳤다. §9의 `tools/style_identity_check.py`(feat/demo-v0 기준 mini_admin 테마 증명)는 그대로 두고, 새 스킨 증명은 `python -m tests.test_demo_skins`.

## 10. 데모 점검 (2026-11-07, `feat/demo-hardening`)

사전 등록 `results/demo-hardening/prereg.md`, 결과 `results/demo-hardening/README.md`. LLM 호출 0, gov.uk 접속 0, 새 크롤링 0.

찾은 것과 처리:

| # | 무엇 | 데모 영향 | 처리 |
|---|---|---|---|
| 1 | 한빛 리빙을 띄울 데모 명령이 없음: 서버는 `maps/`만 읽고(한빛 리빙 지도는 `eval/maps/`), 픽스처에 위젯 태그/포트 옵션이 없음 | 깨짐(②탭 장면 불가) | 고침: 서버 `--maps` 여러 개, 픽스처 `--port/--widget/--site/--no-overlays`. 회귀 검사 `test_demo_e2e` "demo commands"(main 코드에서는 실패 확인) |
| 2 | 문서가 서버가 지도 2개를 읽는다고 함(실제 6개, 이제 7개) | 없음 | §1 고침 |
| 3 | gov.uk 장면에 인터넷이 없을 때 쓸 길이 없었음(예전 문서는 10-29 테스트 출력을 보라고만 함) | 인터넷 끊기면 깨짐 | §2.2: 저장된 지도 경로 그림, 뷰어, `/session` curl(네트워크 없이 같은 후보와 단계, 리허설 g1이 확인) |
| 4 | 안내 중 서버가 다시 켜지면 진행이 끊김(세션이 메모리, 키가 바뀜) | 그 안내만 다시 | 그대로 둠(결정 기록 feat/widget-hardening 2). 위젯은 401을 받고 닫힌 상태로 돌아오고 다시 물으면 됨(점검 도구 3번). §2.2에 적음 |
| 5 | vLLM 502/꺼짐 + `--llm-rerank`: BM25로 물러나 결과 같음, 0.02초. 다만 응답 `llm_calls`가 1(실패한 시도도 셈) | 없음(대본은 LLM 안 씀) | 그대로 둠, §2.2에 적음 |
| 6 | 설치된 Google Chrome 157은 명령줄 `--load-extension`을 무시해서 확장은 자동 점검이 Chromium 156에서만 됨 | 모름(사람 확인 필요) | §2.1에 사람이 할 확인으로 적음. 운영자 모드는 크롬 157에서 리허설 14/14 |
| 7 | 공개 출처 페이지 → 127.0.0.1 직접 요청은 Local Network Access에 막힘(Chromium 156에서 봄) | 없음: 운영자 모드는 127.0.0.1끼리, 확장은 백그라운드가 대신 요청(가짜 gov.uk 페이지에서 후보가 돌아옴) | 그대로. 운영자 태그를 공개 사이트에 넣는 시연은 하지 말 것 |
| 8 | 확인 창 설명이 경고 문장을 거의 두 번 말함. main 병합(경고 먼저) 뒤에는 "이 단계는 되돌릴 수 없어요. 누르면 바로 처리되고 취소할 방법이 없을 수 있어요.이 버튼을 누르면 주문이 바로 취소되고 되돌릴 수 없어요."로 두 문장 사이 띄어쓰기도 빠짐(`walk/s2_follow.png`) | 모양만 | 안 고침(손 라벨 hint `axis/label/specs/mini-admin.json` + 서버 경고 `steps.WARN_IRREVERSIBLE`가 이어 붙음). 발표 뒤에 정리 |
| 9 | 한빛 리빙 호버 메뉴에서 '의자' 말풍선이 아래 메뉴 항목(책상, 조명)을 가림 | 모양만(대본은 의자만 누름) | 안 고침 |
| 10 | 후보 부제 "Order 2021"(지도 예시 제목)이 고르는 주문 1003과 다름 | 질문이 나올 수 있음 | §2에 답을 적음 |

흔들림: 기준선 1번 + 반복 3번 동안 test_demo_e2e, test_widget_v2, test_security, 리허설(14단계)에서 실행마다 결과가 달라진 항목 없음.
안 한 것: gov.uk 실제 접속(`--govuk`, 새 접속을 안 하기로 함), 크롬 157에서 확장 수동 확인(사람이 해야 함), LLM을 켠 시연(대본에 없음).

