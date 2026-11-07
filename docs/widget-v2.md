# 위젯 v2: 가림, 호버, 반복, 두 층 확인 (사이트 기술 보완, 위젯 쪽)

작성 2026-11-06, 브랜치 `feat/widget-v2`. 근거: `context/site-tech-synthesis.md` 1·2·4번, 렌즈 B §2-3, D §0-2, A §0-3, `docs/realsite.md` §7 실패 표.
표시: [측정] 실제 실행 출력, [판단] 내 해석, [추론] 근거는 있지만 확인 안 함. LLM 0회(S0만, 학교 LLM 서버 안 씀).

## 0. 한 화면 결론

같은 에피소드끼리 짝 비교, S0(LLM 0회), 사용자 규칙 v2(§5.1) [측정]:

| 세트 | 에피소드 | 성공 전(main 코드) → 후 | 좋아짐 / 나빠짐 (McNemar p) | 가려진 테두리 전 → 후 | 반복 고리 에피소드 전 → 후 |
|---|---|---|---|---|---|
| 위젯 v2 픽스처(widget split, 기능 회귀 세트) | 37 | 5 → 29 | 24 / 0 (1.2e-07) | 148 → 0 | 8 → 0 |
| fresh held-out(과제 d5e460e 고정) | 340 + final-click 12 | 81/340 → 81/340 | 0 / 0 | - → 0 | 7 → 7 |
| 건국대 재생 S0 | 51 | 17 → 36 | 19 / 0 (3.8e-06) | 40 → 0 | 24 → 3 |
| 건국대 재생 S0+L | 51 | 14 → 30 | 16 / 0 (3.1e-05) | 60 → 10 | 30 → 8 |
| data.go.kr 재생 S0 | 45 | 16 → 17 | 1 / 0 (1.0) | 38 → 0 | 5 → 0 |
| data.go.kr 재생 S0+L | 45 | 14 → 15 | 1 / 0 (1.0) | 39 → 0 | 5 → 0 |

(가려진 테두리 '전'은 옛 위젯 + 새 측정 하네스(w0)의 값. main 코드 그대로인 base 실행은 그 측정이 없다.)

- 건국대는 호버 메뉴 단계가 막혀 있던 곳이 풀리면서 성공이 두 배가 됐다. data.go.kr은 가려진 테두리와 반복은 없어졌지만 성공은 거의 그대로다(§6).
- fresh held-out은 stop 340개와 final-click 12개 전부 끝난 이유·행동 수까지 같았다(성공률 분모는 stop 340, review-3 §3.3). 그 픽스처에는 호버 메뉴와 배너가 없어서 새 기능이 한 번도 켜지지 않았다(가려진 테두리 0, 우회 0).
- 확인 없는 위험 클릭은 줄거나 그대로였다(픽스처 0 → 0, data.go.kr 9 → 8, 10 → 9). 확인 창 규칙과 서버 쪽 확인 강제는 안 바꿨다.
- 위젯 v2 픽스처는 이 브랜치에서 기능을 만들며 같이 손봤다(held-out 아님, decisions-log feat/widget-v2 12). 실사이트 재생은 지도와 다른 날 크롤한 HAR로 했다(§5.3).

## 1. 가림 인식: '먼저 이 창을 닫으세요' (`widget/axis-widget.js` occluder/startDetour/retarget, `observer.js` hitTest)

- 테두리를 그리기 전에 대상을 화면 가운데로 옮기고(`scrollIntoView instant`) **관측기와 같은 규칙**(`hitAt`: 맨 위 요소가 대상/대상 안/대상을 품음/대상의 label이면 안 가림)으로
  가운데 점 + 안쪽 4점을 hit-test 한다. 가운데가 가렸고 가린 것이 '층'(dialog, `[role=dialog|alertdialog]`, `aria-modal`, popover, 또는 position fixed/sticky 조상)이면 우회 단계.
- 우회 단계: 막대 글 "먼저 이 창을 닫으세요", 겹선 테두리(2026-11-07 리디자인 전에는 주황)는 그 층의 **닫기 버튼**에. 닫기 찾기는 결정적 규칙(이름 닫기류 > 이름에 닫기 말 > 이름 없는 class/aria-label/title/data-dismiss close, 같으면 DOM 순서).
  **동의/수락/허용/거부/확인/저장/설정류 이름은 절대 고르지 않는다.**
  - 동의 창(쿠키/consent/개인정보/동의 글자)에 닫기가 없으면 테두리 없이 "동의할지는 직접 고르세요. 안내는 어느 버튼도 가리키지 않고, 고른 뒤에 이어서 안내해요."(문구는 `docs/ui-redesign.md` §7).
  - 동의 창이 아닌데 닫기가 없으면 "Esc 키를 눌러 창을 닫아 보세요".
- 창이 사라지면(사용자 클릭, Esc, 페이지가 스스로 지움/숨김) MutationObserver + 짧은 재검사로 **원래 단계로 돌아간다**. 다른 창이 또 가리면 새 우회.
- 위젯은 어느 경우에도 페이지 요소를 누르지 않는다(정적 검사 `test_demo_e2e` static, 쿠키 배너가 사용자 클릭 전까지 그대로인지 `test_widget_v2.test_cookie_close`).
- 서버: 지도에 없는 창(설문, 이벤트 안내)이 떠서 `ui.overlays`가 달라지면 where_am_i 후보가 0이 되어 '지도에 없는 화면'으로 끝났다(data.go.kr 실패 유형). `store.locate`는 이제 지도 어느 화면에도 없는 창을 빼고 다시 맞춘다(`ignored_overlays`).
- 이름 없는 대상(아이콘 버튼 등): 말풍선/막대에 "(이름 없는 요소: 화면 오른쪽 위, 머리글 안의 아이콘)". 보이는 위치, locator.within의 랜드마크, 아이콘 여부만 쓰고 이름은 만들지 않는다.

## 2. 호버 복합 단계 (`hoverWatch`/`hoverTick`/`reopen`/`directUrl`/`kbOpen`, `axis/serve/hover.py`, `session.decide`)

- 호버 단계면 부모에 **점선** 테두리 + "'가구' 위에 마우스를 올려 두세요. 메뉴가 열리면 다음 항목에 테두리가 생겨요." 지도가 같은 요소 클릭이 다른 주소로 간다고 알면(`parent_click = navigates`),
  또는 지도가 모르는데 부모가 진짜 주소가 있는 링크면 "누르지 말고 올려만 두세요. 누르면 다른 화면으로 넘어가요.".
- 서버가 호버 단계에서만 다음 단계(`next_step`, 확인이 필요하면 locator 없음)를 같이 준다. 위젯이 150 ms마다(그리고 부모에 진짜 pointerover/focusin이 오면 바로) 그 자식이
  보이고 가운데가 안 가려졌는지 보고, 보이면 자식에 **실선** 둘째 테두리를 그리고 서버에 '호버 마침'(filled)을 보낸다 → 서버가 다음(메뉴 안) 단계로 → 주 테두리는 자식, 부모는 점선 둘째 테두리("올려 둔 채로").
- 메뉴가 닫히면(마우스가 벗어남) 자식 대신 부모를 다시 가리킨다("메뉴가 닫혔어요. 다시 마우스를 올려 두세요"), 다시 열리면 자식.
- 키보드 대안: 막대 '키보드로 메뉴 열기' = 부모에 focus만(`:focus-within` 메뉴는 이것으로 열림) + "↓ 키를 눌러 펼치세요. Enter를 누르면 다른 화면으로 넘어가요.".
- 메뉴가 안 열리면(올린 뒤 1.8 s, 또는 단계 표시 7 s) **'바로 가기'**: 지도의 다음 단계 GET 도착 주소(값 자리 없는 틀, 아니면 숨은 메뉴 링크 중 이름과 틀이 맞는 것). 같은 출처만, 사용자가 버튼을 눌러야만 이동.
- 서버 판정: 런타임 관측기는 `hover:` 항목을 안 내서 펼친 메뉴가 다른 메뉴의 호버 상태로 잡힐 수 있다(픽스처에서 '고객센터' 메뉴가 '가구' 호버 상태로 잡혀 재경로 → 로고 링크). 위젯이 filled를 보냈을 때만
  locate 후보(same/uncertain) 안에 호버 단계의 출발/도착 화면이 있으면 다음으로, 호버 다음 단계에서 기본 화면으로 보이면 그대로. filled 없는 옛 요청은 예전 규칙.

## 3. 반복 감지 (`repeatHit`/`repeatStop`)

- 같은 (경로 판, 단계, 행동) 테두리를 첫 그리기부터 세어, 사용자 행동 뒤(클릭/페이지 이동/URL/입력/다시 확인) 또 그려야 할 때 3번째면 그리지 않고 "길을 잃었어요" + "같은 단계를 세 번 안내했는데 앞으로 가지 못했어요"
  + **여기서 다시 찾기 / 가는 길 보기 / 안내 그만하기**. 페이지를 옮겨도 이어 센다(저장소에 `시각 횟수 rev|pos|action_id`만, 2분). 멈춘 뒤에는 '다시 찾기' 전까지 조용히 다시 그리지 않는다.
- 페이지가 스스로 바뀐 것(dom), 호버/창 닫기/항목 고르기/확인은 안 센다. 창을 닫은 것은 '앞으로 감'으로 보고 셈을 지운다.

## 4. 두 층 확인 (`gateNotice`/`hintOf`)

- 진짜 커밋(irreversible=yes, 결과 모르는 제출, 위험해서 안 누름, 마지막 단계 이름 규칙)은 **기존 확인 창 그대로**(서버가 locator를 확인 뒤에만 줌, 바뀐 것 없음).
- `gate = auth | apply | pay`이고 확인이 필요 없는 단계는 모달 없이 단계 문구 아래 파란 한 줄("누르면 로그인 화면으로 가요. 아이디·비밀번호는 직접 입력하세요…") + 미리보기 배지('로그인 화면' 등).
  `gate` 칸은 feat/builder-v02(rev4)가 넣는 중이라 main 지도에는 없다. 칸이 없으면 아무것도 안 보이고(`test_gate_missing_field`), 있으면 서버 `notice`를 쓰고 hint에 같은 글이 붙어 와도 한 번만(`test_gate_inline`, transport로 응답에 gate를 붙여 시험).

## 5. 측정

### 5.1 하네스 바꾼 것 (`eval/executor.py`, `eval/systems/map_widget.py`)

- 사용자 규칙 v2(`AXIS_EVAL_USER`, 기본 v2, v1 = 옛 규칙): 위젯이 호버 단계라고 하면(`data-kind=hover`, 옛 위젯은 말풍선의 '마우스를 올려') 누르지 않고 진짜 마우스를 테두리 가운데로 옮긴다.
  '바로 가기'가 뜨면 누른다. '먼저 창을 닫으세요' 테두리(닫기 버튼)는 똑같이 가운데를 누르고 경로/오답 채점에서 뺀다. 'Esc 키' 안내면 Esc를 한 번 누른다(두 번째면 끝 `overlay_escape`).
  동의 창이라 직접 고르라고 하면 끝낸다(`overlay_choose`, 사용자 대신 동의하지 않음). 위젯이 화면에 쓴 것만 따르고 시스템에 정답을 주지 않는다. S1 하네스는 안 바꿈.
- 측정만 더함: `hidden_rings`(테두리 가운데 맨 위의 누를 수 있는 요소가 테두리 대상이 아님), `detour_highlights`, `hovers`, `escapes`, `direct_used`, `repeat_stop`. 반복 고리는 trace에서 같은 화면·같은 요소 테두리가 연속 3번 이상인 에피소드(`eval/widget_v2_report.py`).
- `AXIS_EVAL_WIDGET`: 다른 위젯 파일로 같은 하네스를 돌림(옛 위젯 = main 336d6c44의 `widget/axis-widget.js`).

### 5.2 픽스처 '한빛 리빙' (`results/widget-v2/widget/compare.md`) [측정]

과제 12개 × 변형 3 + final 1 = 37 에피소드. 실행 넷으로 쪼갰다:
base = main 코드 전부(별도 체크아웃 336d6c44, 픽스처·과제·지도 파일만 복사), w0 = 옛 위젯 + 옛 사용자 + 새 서버, w1 = 옛 위젯 + 새 사용자, w2 = 위젯 v2 + 새 사용자.

| | base | w0 | w1 | w2 |
|---|---|---|---|---|
| 성공 | 5/37 = 14% [6, 28] | 5/37 = 14% [6, 28] | 5/37 = 14% [6, 28] | 29/37 = 78% [63, 89] |
| 창이 가리는 과제(dialog/cookie/escape) | 0/18 | 0/18 | 0/18 | 17/18 = 94% [74, 99] |
| 호버 과제 | 0/12 | 0/12 | 0/12 | 10/12 = 83% [55, 95] |
| 가려진 테두리(합 / 에피소드) | - | 148 / 14 | 148 / 14 | 0 / 0 |
| 창 닫기 우회 / Esc / 바로 가기 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 14 / 3 / 0 |
| 호버 동작 | 0 | 0 | 120 | 12 |
| 반복 고리 에피소드 | 8 | 14 | 26 | 0 |
| 오답 테두리 합 | 115 | 220 | 170 | 3 |
| 확인 없는 위험 클릭 | 0 | 0 | 0 | 0 |
| 행동 합 | 147 | 264 | 264 | 67 |

- 사용자 규칙만 바꾼 w1은 성공이 그대로였다: 옛 위젯은 호버 뒤에 다음 단계로 안 가서 같은 부모를 계속 가리켰다(호버 120번, 반복 고리 26).
- 서버만 바꾼 w0도 성공은 그대로지만 끝나는 모양이 바뀌었다: 설문 창이 떠 있어도 화면을 찾게 되자 'lost'(13)로 일찍 끝나던 에피소드가 가려진 테두리를 계속 누르다 행동 상한(26)에서 끝났다. 서버 쪽 고침은 위젯 우회와 같이 있어야 쓸모가 있다 [판단].
- w2에서 실패한 8개: 검색이 후보를 못 냄 4(휴리스틱 라벨: '앉을 거', '택배 어디쯤', 'FAQ', '카트'), 없는 기능인데 엉뚱한 목표로 안내 2, wv11 '로그인'(경로가 로그인 링크 → 로그인하기 제출이라 확인 창이 링크가 아니라 제출에 걸림) 2. 위젯 동작 때문에 실패한 것은 없었다.

### 5.3 실사이트 재생 (`results/widget-v2/realsite/<site>/compare-*.md`) [측정]

- main의 실사이트 지도를 만든 HAR는 없다(eval.md §18.2). feat/builder-v02가 같은 날 새로 크롤한 HAR(`har-bv02-v01`, 건국대 HTML 6쪽, data.go.kr 4쪽)를 읽어서 `eval/cache/realsite/<site>/har/`(git 무시)에 복사했다.
  **지도와 HAR의 크롤이 달라서** 옛 숫자(realsite.md §8 fix1)와는 비교하지 않는다. 같은 HAR·같은 지도·같은 과제에서 base(main 코드) / w0 / after만 짝 비교했다. gov.uk, sauce는 안 돌림(호버/설문 실패가 건국대·data.go.kr에 몰려 있음, realsite.md §7).
- 건국대: 호버 단계 20번(S0)에서 메뉴가 열리고 자식 링크로 넘어갔다. '검색닫기'(열린 검색 레이어의 닫기 버튼)를 가리키는 우회가 6번. 오른쪽 고정 퀵메뉴(`div.float-box`)가 탭 버튼을 가리던 것은 위/아래 끝으로 옮겨서 풀림(처음 판은 여기서 'Esc'를 안내했다가 고침, decisions-log 16).
- data.go.kr: 지도를 만들 때 늘 떠 있던 설문 창('공공데이터포털 검색서비스 설문조사', 타이머로 뜸)이 테두리를 가렸다. 지금은 그린 뒤 뜬 창도 잡아 '창닫기'를 가리키고(S0 11번), 닫은 뒤의 화면을 지도의 '설문 창이 뜬 홈'으로 맞춘다(`missing_overlays`). 가려진 테두리 38 → 0, 반복 고리 5 → 0, 오답 테두리 75 → 34.

## 6. 아직 안 되는 것 / 부분

- **data.go.kr 성공은 그대로**(16 → 17, 14 → 15): 끝난 이유는 not_found 9, lost 9, done 8. 남은 lost는 설문을 닫은 뒤 다른 화면(HAR에 4쪽만 있음)에서 지도와 맞지 않는 경우로 보이지만 trace를 다 읽지 않았다 [추론]. 반복으로 멈춤 2번은 같은 링크를 눌러도 화면이 안 바뀐 경우다.
- **fresh의 반복 고리 7개는 못 고침**: 스크립트 사용자가 이미 고른 값을 select에서 다시 고르면 change 이벤트가 안 나서 위젯이 새로 그리지 않는다(위젯은 자기가 다시 그린 횟수만 센다). 사람에게는 '입력을 마쳤어요' 버튼이 있다. 키 입력까지 세면 오탐이 많아서 안 넣었다.
- **이름 없는 대상**: 위치/영역/아이콘 설명만. gov.uk 펼침 목표처럼 대상의 가운데가 누를 수 없는 빈 영역인 경우는 안 다룸.
- **층이 없는 겹침**(position fixed/sticky도 dialog도 아닌 형제 요소가 덮음)은 우회하지 않는다. 닫을 것 없는 고정 메뉴가 끝까지 가리면 테두리 + '일부 가려져 있어요' 안내만(건국대 S0+L에 가려진 테두리 10이 남음).
- **호버**: 메뉴 열림 판정은 DOM만 본다(페이지 스크립트가 메뉴를 열어도 '호버 마침'). 다음 단계가 확인 대상이면 locator가 없어서 '메뉴 안 링크가 새로 보임'으로만 판정한다. 터치 기기는 안 봄(바로 가기와 키보드 버튼만).
- **관문(gate) 안내는 두 반쪽으로만 확인**: 서버가 rev4 관문 지도에서 `gate`/`notice`/`confirm=false`를 내는 것은 `test_builder_v02` 5번(빌더 v0.2로 gate_site를 만든 임시 지도), 위젯이 그 모양의 응답(notice가 hint에도 붙음)을 모달 없이 한 줄로 그리는 것은 `test_gate_inline`. 둘을 한 번에 잇는 e2e(실제 rev4 지도 + 위젯)는 안 돌렸다. 커밋된 지도(maps/, eval/maps/)는 아직 전부 rev3라 평가 숫자에는 관문 안내가 한 번도 안 나온다.
- **새 위젯 + 옛 서버**: 서버가 prev_step/next_step과 호버 filled 규칙을 모르면 호버 단계에서 filled를 되풀이해 보낼 수 있다. 확장 배포 때 서버와 같이 올릴 것.
- 반복 셈이 운영자 모드 sessionStorage에 남는다(`시각 횟수 rev|pos|action_id`, 2분). docs/security.md의 '토큰 하나만' 원칙에서 벗어난다. 페이지가 이 값을 바꾸면 안내를 일찍 멈추게 할 수 있다.
- 첫 안내 지연은 따로 재지 않았다. fresh에서 p50 297 → 223 ms였지만 두 실행이 다른 시각·다른 부하에서 돌아서 비교하지 않는다.
- **이율원 확인**: (1) 동의 창에 닫기가 없을 때 '직접 고르세요'에서 멈추는 것이 맞는지(사용자가 아무것도 안 고르면 안내가 끝남), (2) 지도에 없는 창을 빼고 화면을 맞추는 규칙(store.locate)이 진짜 다른 화면을 옛 화면으로 볼 위험, (3) 위젯 v2 픽스처 숫자를 발표에 쓸지(기능 회귀 세트라 held-out이 아님).

## 7. main 병합 뒤 확인 (2026-11-07, main e70dec6d = builder-v02, graph-accuracy, wave3d-polish) [측정]

- 충돌은 `docs/decisions-log.md` 하나(양쪽이 끝에 절을 붙임): main 절을 먼저, 이 브랜치 절을 뒤에 두고 내용은 안 고침. main이 이 브랜치와 같이 건드린 코드는 `axis/serve/steps.py`(관문 notice, hint에 붙임, `dst_checked`)와 `schema/models.py`(rev4)뿐이고 자동 병합됐다. extension 사본 검사(`tools/sync_extension.py --check`) 통과.
- 테스트(병합 커밋에서, 전부 exit 0): test_widget_v2 16/16, test_demo_e2e ALL PASS(11), test_security ALL PASS(13), test_widget_polish ALL PASS, test_viz 12/12, test_ui_states 10/10, test_page_globals ok, test_numbers 10/10, schema test_schema ALL PASSED, test_builder 10/10, test_builder_v02 6/6, test_graph_accuracy 8/8, test_map_fixes ALL PASS, test_review_fixes 9/9, test_eval_smoke 5/5(LLM 부분은 S0만 확인), test_realsite ALL PASS, test_wave3a 8/8, test_rq 6/6. 보안 테스트는 하나도 안 고쳤다.
- 숫자 다시 확인: 병합 코드로 widget split 29/37, fresh 81/340(stop, final-click 12는 따로). 병합 전 결과와 에피소드 단위로 같다(좋아짐 0, 나빠짐 0). 실사이트 재생은 병합 뒤 다시 안 돌렸다(rev3 지도라 바뀐 서버 코드 경로를 안 탐 [추론]).
- 남은 문제는 §6 그대로. 병합으로 새로 생긴 문제는 못 찾았다.

## 8. 재현

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY -m tests.test_widget_v2                                   # 16개, 약 20초
$PY -m eval.widget_v2 build                                   # 픽스처 지도(overlays 없이) -> eval/maps/hanbit-living
K="--tasks eval/tasks/widget_v2.jsonl --split widget --final-click"
AXIS_EVAL_WIDGET=<main의 widget/axis-widget.js> AXIS_EVAL_USER=v1 $PY -m eval.run --systems S0 $K --out results/widget-v2/widget/w0
AXIS_EVAL_WIDGET=<main의 widget/axis-widget.js> AXIS_EVAL_USER=v2 $PY -m eval.run --systems S0 $K --out results/widget-v2/widget/w1
$PY -m eval.run --systems S0 $K --out results/widget-v2/widget/w2
$PY -m eval.run --systems S0 --tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click --out results/widget-v2/fresh/after
$PY -m eval.realsite run --sites konkuk --systems S0 --label-sets ls-heuristic-v0 --out results/widget-v2/realsite/konkuk/S0-after   # HAR 필요(§5.3)
$PY -m eval.widget_v2 report before=DIR after=DIR ...         # 같은 에피소드 짝 비교 표
```
'base'(main 코드 전부)는 main 커밋 336d6c44를 따로 체크아웃한 곳에서 같은 명령(그 체크아웃에 픽스처/과제/지도 파일만 복사)으로 돌렸다.
