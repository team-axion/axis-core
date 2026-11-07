# UI 리디자인: 위젯, 확장, 데모 사이트 (feat/ui-redesign, 2026-11-07)

계기: 이율원 피드백(11/7) "데모 사이트와 플러그인 UI를 Hallmark로 다시 디자인. 아직 AI가 만든 티가 난다. 도움말 문구가 싸구려다. UI 구조 자체를 바꿔도 된다."
감사(전): [`docs/ui-audit.md`](ui-audit.md). 도구: Hallmark(`~/gradproject/tools-ext/hallmark`, 테마 Almanac), 문체 규칙 `docs/polish-v2.md` 문체 규칙 + fluent-korean + im-not-ai.
표시: [측정] 실행 출력, [판단] 내 결정, [추론] 근거는 있지만 확인 안 함. LLM 호출 0.

## 0. 한 화면 요약

- **위젯**: 슬라이드 덱과 같은 Almanac 토큰(청회색 종이, 남색 잉크, 선 두 굵기, 모서리 2px 이하, 자홍은 되돌릴 수 없는 단계에만)으로 다시 그렸다. 패널은 '묻기 → 찾은 일 → 가는 길' 한 장(넓은 화면은 두 칸), 단계 막대는 **어디까지(단계 n / N) · 지금 할 일 · 다음 · 목표** 네 줄, 확인 창은 막대 바로 위에 붙는 **두 부분(1 확인, 2 위치 보기)**이고 페이지를 어둡게 하지 않는다.
- **문구**: 119개 키 중 68개를 바꿨다(새 키 10개, 뺀 키 2개 포함). 느낌표, '주세요/드려요/할게요', 칭찬('잘 가고 있어요'), 질문형 제목, 같은 경고 세 번을 없앴다(§7 문구표, `tests/test_ui_a11y.py`가 검사).
- **접근성**: 단계가 바뀔 때만 알리는 `aria-live` 영역, 시작·고르기·확인 뒤 막대로 포커스, '테두리로 이동'(포커스만 옮김)으로 **키보드만으로 FAB부터 위험 버튼 테두리까지** 간다. 대비는 밝은 페이지와 어둡고 적대적인 호스트 페이지에서 똑같이 최소 6.41:1 [측정, §11].
- **데모 사이트**: 평가 픽스처 4곳은 DOM과 글자를 그대로 두고 **CSS 스킨**만(`--skin`, 기본 끔). 스킨을 끈 HTML은 main과 바이트까지 같고, 켠 HTML에서 스킨 블록을 빼면 끈 HTML과 같다(57개 경로) [측정]. 시작 페이지(`demo/index.html`)는 평가와 무관한 데모 전용 페이지라 새로 썼다.
- **확장**: 없던 팝업(이 탭의 지도, 서버 상태)과 읽기 전용 옵션 페이지를 더했다.
- **회귀**: S0 fresh 352 / fresh2 72 / widget 37 에피소드가 전·후로 결과 칸까지 같다(다른 에피소드 0). 데모 리허설 14/14(네 번, 크롬 한 번 포함), 물러나기 점검 3/3 [측정, §11].

## 1. 브리프

| 항목 | 내용 |
|---|---|
| 누가 | 웹이 낯선 사람(어르신 포함)과, 데모를 보는 교수·심사위원. 위젯은 남의 사이트 위에 뜬다 |
| 한 가지 일 | 하려는 일을 적으면 지금 화면에서 다음에 누를 곳 하나를 정확히 보여 준다. 되돌릴 수 없는 단계는 확인을 먼저 받는다 |
| 말투 | 참고서(Almanac): 차분하고 정확하게, 숫자와 사실로. 비서 말투가 아니라 표지판 말투 |
| Hallmark 고른 것 | 장르 editorial, 테마 **Almanac**(덱 `slides/deck/tokens.css`와 같은 값, 글꼴은 덱과 같이 Pretendard + SF Mono로 바꿈). 위젯은 컴포넌트 범위(Hallmark component scope: 8가지 상태 전부), 시작 페이지는 페이지 범위(macrostructure: 표가 주인공인 Workbench 계열, 잉크 띠 하나) |
| 덱과 같은 것 | 종이·잉크·선 색, 자홍 = 위험/되돌릴 수 없음, 모서리 0-2px, 그림자 대신 선과 종이 한 단계, 숫자는 고정폭 |
| 덱과 다른 것 [판단] | 위젯 종이는 덱의 sheet(93.5%)보다 밝은 96%(남의 페이지 위에서 글자 대비를 넉넉히), 떠 있는 층에는 그림자 하나(`--lift`)를 쓴다. 덱은 종이 위 페이지라 그림자가 없지만 위젯은 아무 페이지 위에 떠야 해서 경계가 필요하다 |

## 2. 토큰 (위젯 `:host`, 확장 `extension/ext.css`, 시작 페이지 `:root`)

| 역할 | 토큰 | 값 | 쓰는 곳 |
|---|---|---|---|
| 표면 | `--sheet` | oklch(96% .006 245) | 패널, 막대, 확인 창, 말풍선 글자, 테두리 안팎 띠(`--halo`) |
| 표면 한 단계 | `--sheet-2` | oklch(91.5% .01 245) | 고른 후보, hover, 꺼진 버튼 |
| 입력칸 | `--field` | oklch(99.2% .002 245) | 입력칸 바탕 |
| 잉크 | `--ink` / `--ink-2` | oklch(16% .02 245) / oklch(24% .018 245) | 제목, 주 버튼 채움, 테두리, 말풍선 바탕 |
| 보조 글자 | `--muted` | oklch(38% .016 245) | 부제, 라벨, 숫자 |
| 선 | `--rule` / `--rule-2` | oklch(73% .013 240) / oklch(32% .018 240) | 가는 선(줄 나눔) / 굵은 선(제목 아래, 표면 테두리) |
| 되돌릴 수 없음 | `--accent` / `--accent-2` | oklch(45% .18 350) / oklch(37% .16 350) | 배지, 마지막 단계 숫자·왼쪽 띠, 위험 테두리, 위치 보기 버튼, 위험 말풍선 |
| 상태 | `--ok` / `--warn` / `--error` | oklch(46% .12 150) / oklch(47% .1 70) / oklch(48% .18 27) | 막대의 작은 네모와 위쪽 선, 메시지 왼쪽 띠, '확인 필요/결과 모름' 배지 |
| 포커스 | (규칙) | 종이 띠 2px + 잉크 2px + 종이 띠 | 모든 버튼·입력·링크. 나타날 때 움직이지 않음 |
| 떠 있는 층 | `--lift` | 종이 1px 띠 + 아래 그림자 하나 | FAB, 패널, 막대, 확인 창, 말풍선 |
| 글꼴 | `--sans` / `--mono` | Pretendard → Apple SD Gothic Neo → Noto Sans KR → system-ui / SF Mono → Menlo | 외부 글꼴 요청 없음(데모 오프라인 원칙) |
| 글자 크기 | | 16(본문·라벨·버튼, 최소) · 17(목록 이름, 입력) · 18(FAB, 시작) · 19(지금 할 일) · 20(제목) · 13(테두리 모서리 표, 장식·aria-hidden) | |
| 간격 | | 4 · 8 · 12 · 16 · 20 · 24 px | |
| 모서리 | `--r` | 2px(컨트롤), 표면 0 | |
| 움직임 | `--dur` / `--ease` | 120ms / cubic-bezier(.16,1,.3,1) | 버튼 색, 테두리 위치. 진행 선 폭 220ms. 새 대상에 테두리가 한 번 모임 420ms |

## 3. 정보 구조

```
도움(FAB) ─▶ 길 안내 패널
              ├ 하려는 일 [입력] [음성(꺼짐)] [찾기]
              ├ 찾은 일 5 ── 위 3개(고른 것 표시), "다른 후보 2개"
              └ 가는 길 3단계 ── 1 · 2 · 3 되돌릴 수 없음 + 손 라벨 한 줄, 확인 규칙 한 줄, [안내 시작](아래 고정)
   안내 시작 ─▶ 단계 막대(코치)
              ├ ■ 단계 2 / 3   목표 주문 취소하기            [그만하기]
              ├ ── 진행 선
              ├ 목록에서 원하는 항목을 고르세요      ← 지금 할 일(포커스 받음)
              ├ 손 라벨 한 줄(있으면)
              ├ 다음  'Confirm cancel' 버튼을 누르세요
              ├ (관문 한 줄 / 상태 메시지 / 무결성 안내)
              └ [테두리로 이동] [입력을 마쳤어요] [키보드로 메뉴 열기] [바로 가기] [길을 모르겠어요]
   되돌릴 수 없는 단계 ─▶ 확인 창(막대 바로 위)
              ├ 되돌릴 수 없는 단계예요 / 무슨 일이 일어나는지 한 문장 / 고른 항목 / 다음 단계
              ├ 1 [ ] 되돌릴 수 없다는 것을 확인했어요
              └ 2 [버튼 위치 보기(자홍, 체크 전 꺼짐)] [그만두기]     버튼은 직접 눌러요.
```

결정과 이유 [판단]:
- **막대에 '다음'과 '목표'를 더했다.** 예전 막대는 지금 할 일만 보여서 사용자가 몇 단계가 남았는지, 왜 이걸 누르는지 몰랐다. 단계 n / N(어디까지) + 지금 + 다음 + 목표(왜)가 한 번에 보이면 길을 잃었을 때 스스로 알아챈다. 대신 칭찬 상자("잘 가고 있어요")를 없애서 막대 높이는 예전과 비슷하다.
- **확인 창을 가운데 모달에서 막대 위 두 부분으로.** 예전 창은 화면 전체를 어둡게 해서 정작 누를 버튼(진짜 페이지 요소)이 안 보였고, 경고·동의·위치 보기가 한 덩어리였다. 지금은 페이지를 그대로 두고, ① 무슨 일이 일어나는지 읽고 체크 ② 위치 보기를 번호로 나눴다. 설명은 서버 경고가 늘 먼저, 손 라벨은 띄어 쓴 다음 문장이다(예전에는 띄어쓰기 없이 붙음, demo.md §10 8번). 처음 판은 손 라벨이 되돌릴 수 없다고 말하면 서버 경고를 뺐는데, 독립 리뷰에서 라벨은 페이지 글자에서 온 LLM 라벨일 수도 있어 '되돌릴 수 있어요' 같은 글이 경고를 대신하면 안 된다고 지적해 되돌렸다(§12). 확인 규칙(서버가 확인 전 위치를 안 줌, nonce, isTrusted)은 하나도 안 바꿨다.
- **후보는 3개만 먼저.** 1280x800(덱 그림 크기)에서 후보 5개를 다 보이면 가는 길의 마지막(되돌릴 수 없는) 단계가 접혀 안 보였다. 고른 후보는 늘 보이고 나머지는 '다른 후보 N개'.
- **넓은 화면(1100px 이상)은 두 칸.** 왼쪽 묻기+찾은 일, 오른쪽 가는 길+안내 시작. 좁은 화면은 한 칸 시트, 모바일은 아래에서 올라오는 전체 폭 시트.
- **테두리 모서리 표.** 테두리 위에 막대와 같은 '2/3'(위험 단계는 자홍, 우회는 '먼저 닫기', 호버 부모는 '올려 두기')을 단다. 위에 자리가 없거나 호버 메뉴 안 단계면 숨긴다(옆에 두면 로고나 부모 메뉴 이름을 가림).
- **말풍선 자리.** 호버 메뉴 안 단계는 아래 형제 항목을 가리지 않게 대상 오른쪽에 둔다(demo.md §10 9번). 오른쪽 자리가 없으면(390px) 예전처럼 아래.

## 4. 컴포넌트와 상태

| 컴포넌트 | 선택자(그대로) | 기본 | hover | focus-visible | active | disabled | 진행 중 | 오류 | 끝 |
|---|---|---|---|---|---|---|---|---|---|
| FAB | `.fab` | 잉크 사각 + 종이 띠 | 잉크-2 | 종이·잉크·종이 띠(바깥 4px) | 패널 열림 = 잉크-2, `aria-expanded` | 안내 중에는 숨김(막대가 대신) | | | |
| 입력 | `#axis-q` | 회색 테두리 | | 잉크 테두리 + 포커스 띠 | | | 상태 줄 '찾는 중…' | 상태 줄 '서버에 연결하지 못했어요. (…)' | |
| 주 버튼 | `.primary`, `.start`, `.restart`, `.direct` | 잉크 채움 | 잉크-2 | 포커스 띠 | 종이색 배경(눌림) | 종이-2 + 보조 글자 | | | |
| 보조 버튼 | `button`, `.stop`, `.imlost`, `.goto`… | 잉크 외곽선 | 종이-2 | 포커스 띠 | 종이 | 회색 선 + 보조 글자 | | | |
| 후보 줄 | `.cands li button` | 선으로 나눈 줄 | 종이-2 | 포커스 띠 | | 갈 수 없음 = 보조 글자 | | | 고름 = 왼쪽 잉크 띠 + `aria-pressed` |
| 가는 길 줄 | `.preview ol li` | 고정폭 번호 + 선 | | | | | | | 되돌릴 수 없음 = 자홍 번호·띠·배지 |
| 배지 | `.badge`, `.unk`, `.gate` | 자홍 / 황토 / 잉크 외곽선 글자 | | | | | | | |
| 막대 | `.bar` | 잉크 위쪽 선 | | 지금 할 일(`.text`)이 포커스를 받음 | | | 진행 선 | 노랑: 황토 선 + 메시지 / 빨강: 오류 선 + 메시지 + 다시 찾기 | '안내 끝', 진행 선 100% |
| 테두리 | `.ring`, `.ring2` | 잉크 3px + 안팎 종이 띠 + 모서리 표 | | | | | 새 대상에 한 번 모임 | | 위험 = 자홍, 호버 = 점선, 우회 = 겹선 |
| 말풍선 | `.tip` | 잉크 바탕 종이 글자 | | | | | | 위험 = 진한 자홍 | |
| 확인 창 | `.dialog`, `.ack`, `.show`, `.cancel` | 자홍 위쪽 선(결과 모름은 황토) | | 체크박스에 포커스 | | 체크 전 위치 보기 꺼짐 | | nonce 만료 = 막대 노랑 메시지 후 다시 그림 | |
| 고르기 | `.filter`, `.picks button.pick` | 선 격자 | 왼쪽 잉크 띠 | 포커스 띠 | | | | '맞는 항목이 없어요' | 고르면 막대로 포커스 |

## 5. 움직임, 접근성, 쌓임, 어두운 페이지

- **움직임**: 상태만 움직인다. 버튼 색 120ms, 테두리 위치 120ms, 진행 선 220ms, 새 대상에 테두리가 한 번 모임(420ms, 예전 무한 펄스 대신). `prefers-reduced-motion: reduce`면 전부 0s, 모임도 끔(`test_widget_polish`, `test_ui_a11y`).
- **키보드**: FAB → Enter → 입력칸(포커스) → Enter(찾기) → Tab으로 후보·안내 시작 → Enter → 막대의 지금 할 일(포커스) → Tab '테두리로 이동' → Enter(페이지 요소로 포커스만, 위젯은 누르지 않음) → 사용자가 Enter. 항목 고르기는 Shift+Tab으로 목록, Enter 뒤 막대로 포커스. 확인 창은 체크박스에 포커스 → Space → Tab → 위치 보기 Enter → 막대로 포커스. 그만하기 뒤 FAB로 포커스, 패널은 Esc로 닫고 FAB로. 포커스를 가두지 않는다(`test_security` (d)).
- **알림**: `.status`(찾기 결과)와 `.msg`(단계 메시지)는 `role=status aria-live=polite`. 단계가 바뀌면 숨은 `.sr-live`(`aria-live=polite aria-atomic=true`)에 "단계 2 / 3. 목록에서 원하는 항목을 고르세요"를 한 번 쓴다. 같은 단계를 다시 그려도(스크롤, DOM 변화) 다시 읽히지 않는다. 확인 창이 뜨면 제목과 설명을 알린다. 확인 창은 페이지를 어둡게 하지 않으므로 `aria-modal=false`가 보이는 것과 맞다.
- **대비**: 위젯 글자 최소 6.41:1, 보조 글자/종이-2 7.84, 자홍/종이 7.31, 황토/종이 6.21, 오류/종이 6.40, 종이 띠/검정 18.67 [측정, `test_ui_a11y`]. 누르는 곳 44px 이상, 글자 16px 이상(데스크톱과 390x844).
- **쌓임(z-index)**: 테두리·둘째 테두리 2147483644 < 말풍선 2147483645 < FAB·패널·막대 2147483646 < 확인 창 2147483647. 호스트 요소는 `<html>` 바로 아래(관측기가 body만 봄)라 페이지 쌓임 맥락 밖에 있다. 테두리가 위젯 표면 아래에 있어서 막대가 대상을 가리면 `dockBar`가 막대를 반대쪽으로 옮긴다(그대로).
- **어떤 페이지 위에서도**: Shadow DOM(운영자 모드 closed) + `:host{all:initial}`이라 페이지 글꼴·색·글자 간격이 안 들어온다. 표면은 늘 불투명 종이색, FAB·테두리·말풍선·표면에는 종이색 띠가 있어서 검은 페이지에서도 윤곽이 보인다. `test_ui_a11y`가 검은 배경 + 모든 글자 자홍 + 버튼 초록 `!important`인 적대적 호스트에서도 대비 값이 밝은 페이지와 똑같은지 본다(66쌍, 같음).

## 6. 문체 규칙 (위젯, 확장, 시작 페이지)

- 해요체, 짧게. 상태 → 다음 행동 순서. 한 메시지 세 문장 넘지 않기.
- 쓰지 않는 것: 느낌표, '주세요', '드려요/드릴게요', '할게요'(위젯 1인칭 약속), 이모지, 칭찬("잘 가고 있어요"), 질문형 제목("무엇을 하고 싶으세요?"), 콜론 도입("주의:"), 괄호 안 긴 설명, 같은 경고 반복. 영어도 같다: please, I will/I'll, 느낌표 없음.
- 위젯 이야기는 뒤로: "버튼은 직접 눌러요. 안내는 대신 누르지 않아요."
- 테스트와 평가 하네스가 보는 문구는 그대로 둔다: '찾는 중…'(eval `map_widget` 대기 조건), '마우스를 올려'(eval `executor` HOVER_TEXT), 그리고 `docs/ui-audit.md` §4 목록. 서버 단계 문구(`axis/serve/steps.py`)는 짧은 지시문이라 그대로 뒀다.
- 검사: `tests/test_ui_a11y.py` copy rules(위젯 STR 250개 값에서 금지 표현 0).

## 7. 문구표 (copy deck)

`python tools/ui_copy_deck.py`로 만든 표(전 = df97274b, 후 = 이 브랜치). 서버가 주는 단계 문장과 지도 라벨(후보 이름, 손 라벨)은 표에 없다.

키 119개, 바뀐 키 68개(새 키 포함). '=' 는 전과 같음.

| 키 | 한국어 전 | 한국어 후 | English before | English after | 이유 |
|---|---|---|---|---|---|
| `fab` | 도움 | = | Help | = | 그대로 |
| `fabAria` | 도움: 길 안내 열기 | = | Help: open step-by-step guide | Help: open the step-by-step guide | 영어만 손봄(guide 앞 관사) |
| `title` | 무엇을 하고 싶으세요? | 길 안내 | What would you like to do? | Guide | 질문형 제목 → 기능 이름. 패널이 무엇인지 한 낱말로 |
| `close` | 닫기 | = | Close | = | 그대로 |
| `closeAria` | 안내 창 닫기 | 길 안내 닫기 | Close the guide | = | 제목과 같은 이름으로 |
| `askLabel` | 하고 싶은 일을 적고 Enter를 누르세요 | 하려는 일 | Describe what you want to do and press Enter | What you want to do | 긴 지시문 라벨 → 입력칸 이름. Enter 안내는 버튼이 대신 |
| `askPh` | 예: 주문 취소하고 싶어 | 예: 주문 취소 | e.g. I want to cancel my order | e.g. cancel an order | 예시를 짧게(명사구) |
| `voice` | 음성 | = | Voice | = | 그대로 |
| `voiceSoon` | 준비 중 | 음성 입력은 아직 없어요 | Coming soon | Voice input is not available yet | '준비 중' → 사실대로 '아직 없어요' |
| `voiceAria` | 음성 입력 (준비 중) | 음성 입력(아직 없음) | Voice input (coming soon) | Voice input (not available) | 같음 |
| `find` | 찾기 | = | Search | = | 그대로 |
| `candsH` | 이런 일을 찾았어요 | 찾은 일 | Here is what I found | Matches | 비서 1인칭('찾았어요') → 목록 이름. 개수는 오른쪽 숫자로 |
| `previewH` | 가는 길 미리보기 | 가는 길 | Route preview | Route | '미리보기' 뺌. 단계 수는 오른쪽 숫자로 |
| `start` | 안내 시작 | = | Start guide | = | 그대로 |
| `barAria` | AXIS 단계 안내 | 단계 안내 | AXIS step guide | Step guide | 제품 이름 뺌(스크린리더가 같은 말을 두 번 읽음) |
| `stop` | 그만하기 | = | Stop | = | 그대로 |
| `dlgTitle` | 되돌릴 수 없는 단계예요 | = | This step cannot be undone | = | 그대로 |
| `dlgTitleUnk` | 결과를 되돌리지 못할 수도 있는 단계예요 | 되돌리지 못할 수도 있는 단계예요 | The result of this step may not be reversible | This step may not be reversible | 영어만 다듬음 |
| `ack` | 되돌릴 수 없다는 걸 이해했어요 | 되돌릴 수 없다는 것을 확인했어요 | I understand this cannot be undone | = | '~걸' 구어 축약 → '것을' |
| `ackUnk` | 되돌리지 못할 수도 있다는 걸 이해했어요 | 되돌리지 못할 수도 있다는 것을 확인했어요 | I understand this may not be reversible | = | 같음 |
| `show` | 버튼 위치 보기 | = | Show me the button | Show the button | 영어 'Show me' → 'Show' |
| `cancel` | 그만두기 | = | Cancel | = | 그대로 |
| `dlgSmall` | 위젯은 버튼을 대신 누르지 않아요. 누를지는 직접 정하세요. | 버튼은 직접 눌러요. 안내는 대신 누르지 않아요. | The guide never presses buttons for you. You decide whether to press it. | You press the button yourself. The guide never presses it for you. | 주어를 사용자로: 누르는 사람이 먼저, 위젯 이야기는 뒤에 |
| `dlgNext` |  (다음 단계: {0}) | 다음 단계 |  (next step: {0}) | Next step | 괄호 덧붙임 → 라벨(굵게) + 단계 문장 한 줄 |
| `dlgPicked` | 고른 항목: {0}.  | 고른 항목: {0} | Item you picked: {0}.  | Selected item: {0} | 문장 끝 마침표 정리(설명 문장 뒤에 붙음) |
| `timeout` | 응답 시간 초과 | = | Request timed out | = | 그대로 |
| `noServer` | 서버와 연결이 안 돼요: {0} | 서버에 연결하지 못했어요. ({0}) | Cannot reach the server: {0} | Could not reach the server. ({0}) | 콜론 도입 → 문장 + 괄호 원인 |
| `expired` | 안내 세션이 끝났어요. 다시 물어봐 주세요. | 안내 세션이 끝났어요. 다시 찾으면 처음부터 안내해요. | The guide session ended. Please ask again. | The guide session ended. Search again to start over. | '물어봐 주세요' 뺌, 다시 찾으면 어떻게 되는지 |
| `lostNone` | 지도에 없는 화면이에요. 여기서 다시 찾거나 시작 화면으로 가세요. | = | This page is not on the map. Search again from here or go to the start page. | = | 그대로 |
| `lostDiff` | 예상한 화면과 많이 달라요. 여기서 다시 찾거나 시작 화면으로 가세요. | = | This page looks very different from what was expected. Search again from here or go to the start page. | This page looks very different from the expected one. Search again from here or go to the start page. | 영어만 다듬음 |
| `noRoute` | 여기서 목표로 가는 길이 지도에 없어요. | = | The map has no route from here to the goal. | = | 그대로 |
| `loop` | 같은 곳을 맴돌고 있어요. 사이트가 지도와 달라졌을 수 있어요. 여기서 다시 찾거나 시작 화면으로 가세요. | 같은 곳을 맴돌고 있어요. 지도를 만든 뒤 사이트가 바뀌었을 수 있어요. 여기서 다시 찾거나 시작 화면으로 가세요. | We are going in circles. The site may have changed since the map was made. Search again from here or go to the start page. | The route is going in circles. The site may have changed since the map was made. Search again from here or go to the start page. | '사이트가 지도와 달라졌을' → 언제 바뀌었는지 분명히 |
| `replanned` | 다른 화면으로 오셨네요. 여기서 가는 길을 다시 찾았어요. | 다른 화면이라 여기서 가는 길을 다시 찾았어요. | You are on a different page. I found a new route from here. | This is a different page, so the route was found again from here. | '오셨네요' 수다 뺌, 이유와 결과만 |
| `restarted` | 지금 화면에서 가는 길을 다시 찾았어요. | = | I found a new route from this page. | Found a new route from this page. | 영어 1인칭('I found') 뺌 |
| `restartNoRoute` | 이 화면은 지도에 없어서 여기서는 길을 못 찾아요. "시작 화면으로 가기"를 눌러 주세요. | 이 화면은 지도에 없어서 여기서는 길을 찾지 못해요. 시작 화면으로 가서 다시 찾으세요. | This page is not on the map, so I cannot find a route from here. Please use "Go to start page". | This page is not on the map, so there is no route from here. Go to the start page and search again. | '눌러 주세요' → 할 일만 |
| `back` | 앞 단계 화면으로 돌아오셨어요. 여기서 이어서 안내할게요. | 앞 단계 화면이에요. 여기서 이어서 안내해요. | You went back to an earlier step. I will continue from here. | This is an earlier step. The guide continues from here. | '돌아오셨어요/안내할게요' → 상태 + 결과 |
| `onTrack` | 잘 가고 있어요. |  | You are on track. |  | 매 단계 칭찬 상자 없앰(빈 글이면 상자도 안 보임) |
| `looksDiff` | 화면이 조금 달라 보여요. 확인해 주세요. | 화면이 지도와 조금 달라 보여요. 테두리가 맞는지 보고 누르세요. | This page looks a little different. Please check. | This page looks a little different from the map. Check the marked item before you press it. | '확인해 주세요' 두 번(접두어 + 문장) → 무엇을 확인할지 |
| `checkPrefix` | 확인해 주세요:  |  | Please check:  |  | 없앰(메시지와 같은 말 반복) |
| `miss` | 이 화면에서 안내할 요소를 찾지 못했어요. 화면을 확인하고 "다시 확인"을 눌러 주세요. | 이 화면에서 안내할 요소를 찾지 못했어요. 화면을 확인한 뒤 "다시 확인"을 누르세요. | I could not find the element to show on this page. Check the page and press "Check again". | The item for this step is not on this page. Check the page, then press "Check again". | '눌러 주세요' → '누르세요' |
| `similar` | 지도와 이름이 조금 달라요. 비슷한 요소를 표시했어요. 맞는지 확인하고 누르세요. | 지도와 이름이 조금 다른 요소를 표시했어요. 맞는지 보고 누르세요. | The name differs a little from the map. I marked a similar element. Check it before you press it. | The marked item has a slightly different name from the map. Check it before you press it. | 문장 둘 → 하나 + 할 일 |
| `doneAction` | 직접 누르셨어요. 결과는 사이트 화면에서 확인하세요. 안내를 마칩니다. | 직접 눌렀어요. 결과는 사이트 화면에서 확인하세요. 안내는 여기서 끝나요. | You pressed it yourself. Check the result on the site. The guide is finished. | You pressed it. Check the result on the site. The guide ends here. | 존댓말 과잉 '누르셨어요' → '눌렀어요', 끝 문장 통일 |
| `doneState` | 도착했어요! 안내를 마칩니다. | 도착했어요. 안내는 여기서 끝나요. | You have arrived! The guide is finished. | You have arrived. The guide ends here. | 느낌표 뺌 |
| `confirmAgain` | 확인 시간이 지났어요. 확인 창에서 다시 눌러 주세요. | 확인 시간이 지났어요. 확인 창에서 다시 확인하세요. | The confirmation timed out. Please press the button in the dialog again. | The confirmation expired. Confirm again in the dialog. | '눌러 주세요' → 할 일 |
| `polluted` | 주의: 이 페이지가 브라우저 기본 기능을 바꿔 놓아서 안내가 틀릴 수 있어요. | 이 페이지가 브라우저 기본 기능을 바꿔 놓아서 안내가 틀릴 수 있어요. | Warning: this page changed built-in browser functions, so the guide may be wrong. | This page changed built-in browser functions, so the guide may be wrong. | '주의:' 콜론 도입 뺌(색과 위치가 이미 경고) |
| `neutralized` | 참고: 이 페이지가 브라우저 기본 기능 일부를 바꿨지만, 영향을 받지 않게 우회했어요. | 이 페이지가 브라우저 기본 기능 일부를 바꿨지만, 안내에 영향이 없게 우회했어요. | Note: this page changed some built-in browser functions, but the guide worked around it. | This page changed some built-in browser functions. The guide works around them. | '참고:' 콜론 도입 뺌 |
| `searching` | 찾는 중… | = | Searching… | = | 그대로 |
| `notFound` | 이 사이트 지도에서 찾지 못했어요. 다른 말로 적어 보세요. | 지도에서 맞는 일을 찾지 못했어요. 다른 낱말로 적어 보세요. | Nothing found on this site map. Try different words. | No match on this site map. Try other words. | '이 사이트 지도에서' → '지도에서 맞는 일을' |
| `routing` | 경로 찾는 중… | 경로를 찾는 중… | Finding a route… | = | 조사 살림 |
| `chooseNoRoute` | 여기서는 그 일로 가는 길이 지도에 없어요. | = | The map has no route from here to that task. | = | 그대로 |
| `nSteps` | {0}단계 | = | {0} steps | = | 그대로 |
| `unreachable` | 여기서 갈 수 없음 | = | Not reachable from here | = | 그대로 |
| `irrev` | 되돌릴 수 없음 | = | Cannot be undone | = | 그대로 |
| `needConfirm` | 확인 필요 | = | Needs confirmation | = | 그대로 |
| `unknownResult` | 결과 모름 | = | Unknown result | = | 그대로 |
| `already` | 이미 그 화면에 있어요. | = | You are already on that page. | = | 그대로 |
| `lastWarn` | 마지막 단계 주의: {0} 그 단계에서는 확인을 먼저 받고, 버튼은 직접 누르셔야 해요. | 마지막 단계는 확인을 받은 뒤에 버튼 위치를 보여 줘요. 버튼은 직접 눌러요. | Last step warning: {0} You will be asked to confirm first, and you must press the button yourself. | The last step is shown only after you confirm it. You press the button yourself. | 경고 반복(배지·손 라벨·상자 세 번) → 확인 규칙만 한 줄 |
| `done` | 안내 끝 | = | Guide finished | = | 그대로 |
| `lost` | 길을 잃었어요 | = | Lost | = | 그대로 |
| `stepOf` | 단계 {0} / {1} | = | Step {0} of {1} | = | 그대로 |
| `closeBar` | 닫기 | = | Close | = | 그대로 |
| `restart` | 여기서 다시 찾기 | = | Search again from here | = | 그대로 |
| `home` | 시작 화면으로 가기 | = | Go to start page | = | 그대로 |
| `retry` | 다시 확인 | = | Check again | = | 그대로 |
| `filled` | 입력을 마쳤어요 | = | I have filled it in | Done typing | 영어만 짧게 |
| `imLost` | 길을 모르겠어요 | = | I'm lost | = | 그대로 |
| `imLostAria` | 길을 모르겠어요: 지금 화면에서 가는 길을 다시 찾기 | = | I'm lost: find the route again from this page | = | 그대로 |
| `pickQ` | 어느 항목인가요? 이름을 눌러 고르면 그 줄을 표시해 드려요. | 어느 항목인가요? 고르면 그 줄에 테두리가 생겨요. | Which item? Pick a name and I will show that row. | Which item? The row you pick gets marked. | '표시해 드려요' 뺌, 고르면 무엇이 생기는지 |
| `pickFilterAria` | 항목 이름으로 찾기 | = | Find an item by name | = | 그대로 |
| `pickFilterPh` | 이름으로 찾기 | = | Find by name | = | 그대로 |
| `pickNone` | 맞는 항목이 없어요. | = | No matching items. | = | 그대로 |
| `tipPh` |  (입력칸 안내 문구: "{0}") |  입력칸에는 "{0}"라고 적혀 있어요. |  (field hint: "{0}") |  The field says "{0}". | 괄호 안 따옴표 → 문장 |
| `tipOpts` |  (고를 수 있는 값: {0}) |  고를 수 있는 값: {0} |  (possible values: {0}) |  Possible values: {0} | 괄호 뺌 |
| `noObserver` | 관측기를 못 불러왔어요: {0} | 페이지를 읽는 스크립트를 불러오지 못했어요. ({0}) | Could not load the observer: {0} | Could not load the page reader script. ({0}) | '관측기' 내부 용어 → 하는 일로 |
| `fixedCover` | 안내할 곳이 화면에 붙어 있는 메뉴에 일부 가려져 있어요. 테두리 안의 보이는 부분을 누르거나 화면을 조금 움직여 보세요. | 화면에 붙어 있는 메뉴가 안내할 곳을 일부 가려요. 테두리 안에서 보이는 부분을 누르거나 화면을 조금 움직이세요. | Part of the marked item is covered by a menu fixed to the screen. Press the visible part inside the ring or scroll a little. | A menu fixed to the screen covers part of the marked item. Press the visible part inside the ring or scroll a little. | 주어를 가리는 것으로, 문장 끝 할 일 |
| `detourTitle` | 먼저 이 창을 닫으세요 | = | Close this dialog first | = | 그대로 |
| `detourTip` | '{0}' 버튼을 누르면 창이 닫혀요. | = | Press '{0}' to close it. | = | 그대로 |
| `detourTipX` | 창의 닫기 버튼({0})을 누르세요. | 창의 닫기 버튼을 누르세요. 위치는 {0}. | Press the close button of the dialog ({0}). | Press the close button of the dialog, at the {0}. | 괄호 위치 → 문장 |
| `escHint` |  Esc 키로도 닫힐 수 있어요. | = |  The Esc key may also close it. | = | 그대로 |
| `detourThen` | 창이 닫히면 이어서: {0} | 창이 닫히면 이 단계로 돌아가요. {0} | After it closes: {0} | When it closes, the guide returns to this step. {0} | 콜론 도입 → 문장(창이 닫히면 어떻게 되는지) |
| `detourEsc` | 창이 안내할 곳을 가리고 있어요. Esc 키를 눌러 창을 닫아 보세요. 닫히면 이어서 안내할게요. | 창이 안내할 곳을 가리고 있어요. Esc 키를 눌러 창을 닫아 보세요. 닫히면 이어서 안내해요. | A dialog is covering the part of the page I want to show you. Try the Esc key to close it. I will continue when it is gone. | A dialog covers the part of the page the guide points to. Press Esc to close it. The guide continues when it is gone. | '안내할게요' → '안내해요' |
| `detourConsent` | 쿠키·개인정보 동의 창이 안내할 곳을 가리고 있어요. 동의할지는 직접 고르세요(안내는 대신 고르지도, 고를 곳을 가리키지도 않아요). 고르고 나면 이어서 안내할게요. | 동의 창이 안내할 곳을 가리고 있어요. 동의할지는 직접 고르세요. 안내는 어느 버튼도 가리키지 않고, 고른 뒤에 이어서 안내해요. | A cookie / privacy consent banner is covering the page. You must choose yourself (the guide does not choose or point at a choice for you). I will continue after you choose. | A consent banner covers the page. Choose yourself. The guide does not point at either button and continues after you choose. | 괄호 긴 문장 → 문장 셋, '할게요' 뺌 |
| `hoverTip` | '{0}' 위에 마우스를 올려 두세요. 메뉴가 펼쳐지면 다음 항목을 표시할게요. | '{0}' 위에 마우스를 올려 두세요. 메뉴가 열리면 다음 항목에 테두리가 생겨요. | Rest the mouse on '{0}'. When the menu opens I will show the next item. | Rest the mouse on '{0}'. When the menu opens, the next item gets marked. | '표시할게요' → 결과(테두리가 생겨요) |
| `hoverTipX` | 표시된 메뉴 위에 마우스를 올려 두세요. 메뉴가 펼쳐지면 다음 항목을 표시할게요. | 표시된 메뉴 위에 마우스를 올려 두세요. 메뉴가 열리면 다음 항목에 테두리가 생겨요. | Rest the mouse on the marked menu. When it opens I will show the next item. | Rest the mouse on the marked menu. When it opens, the next item gets marked. | 같음 |
| `hoverNoClick` |  누르지 말고 올려만 두세요(누르면 다른 화면으로 가요). |  누르지 말고 올려만 두세요. 누르면 다른 화면으로 넘어가요. |  Do not click it, just hover (clicking opens another page). |  Do not click it, just hover. Clicking opens another page. | 괄호 → 문장. 하네스/테스트가 보는 '누르지 말고 올려만'은 그대로 |
| `hoverAgain` | 메뉴가 닫혔어요. '{0}' 위에 다시 마우스를 올려 두세요. | = | The menu closed. Rest the mouse on '{0}' again. | = | 그대로 |
| `hoverAgainX` | 메뉴가 닫혔어요. 표시된 메뉴 위에 다시 마우스를 올려 두세요. | = | The menu closed. Rest the mouse on the marked menu again. | = | 그대로 |
| `hoverKeep` | 메뉴 위에 마우스를 둔 채로 |  | Keep the mouse on the menu |  | 안 쓰던 문구라 뺌 |
| `kbOpen` | 키보드로 메뉴 열기 | = | Open the menu with the keyboard | = | 그대로 |
| `kbHint` | 메뉴에 커서를 옮겼어요. ↓ 키를 눌러 펼치세요. | 메뉴로 포커스를 옮겼어요. ↓ 키를 눌러 펼치세요. | The menu has keyboard focus. Press the Down arrow to open it. | = | '커서' → '포커스'(키보드 용어) |
| `kbHintEnter` |  Enter는 누르지 마세요(다른 화면으로 가요). |  Enter를 누르면 다른 화면으로 넘어가요. |  Do not press Enter (it opens another page). |  Enter opens another page. | 금지('누르지 마세요') → 결과 |
| `direct` | 바로 가기 | = | Go there directly | = | 그대로 |
| `directNote` | 메뉴가 안 열리나요? "바로 가기"를 누르면 그 화면 주소로 바로 가요. | 메뉴가 열리지 않으면 "바로 가기"로 그 화면 주소를 바로 열 수 있어요. | Menu not opening? Press "Go there directly" to open that page by its address. | Menu not opening? "Go there directly" opens that page by its address. | 질문 + 지시 → 한 문장 |
| `repeatLost` | 같은 단계를 3번 안내했는데 앞으로 못 갔어요. 화면이 지도와 다를 수 있어요. 아래에서 골라 주세요. | 같은 단계를 세 번 안내했는데 앞으로 가지 못했어요. 화면이 지도와 다를 수 있어요. 아래에서 고르세요. | I showed the same step 3 times and we did not move forward. The page may differ from the map. Please choose below. | The same step was shown 3 times without progress. The page may differ from the map. Choose below. | '골라 주세요' → '고르세요', '3번' → '세 번' |
| `routeShow` | 가는 길 보기 | = | Show route | = | 그대로 |
| `routeHide` | 가는 길 접기 | = | Hide route | = | 그대로 |
| `routeNow` |  ← 지금 | = |  ← now | = | 그대로 |
| `stopHere` | 안내 그만하기 | = | Stop the guide | = | 그대로 |
| `notSure` | 길을 잃었어요 | = | Not sure | Lost | 영어를 한국어('길을 잃었어요')와 맞춤 |
| `gateBadge_auth` | 로그인 화면 | = | Sign-in page | = | 그대로 |
| `gateBadge_apply` | 신청 화면 | = | Application form | = | 그대로 |
| `gateBadge_pay` | 결제 화면 | = | Payment page | = | 그대로 |
| `gate_auth` | 누르면 로그인 화면으로 가요. 아이디·비밀번호는 직접 입력하세요(안내는 여기서 멈춰요). | 누르면 로그인 화면으로 가요. 아이디와 비밀번호는 직접 입력하고, 안내는 거기서 멈춰요. | This opens a sign-in page. Type your ID and password yourself (guidance stops there). | This opens a sign-in page. Type your ID and password yourself. The guide stops there. | 괄호 → 문장 |
| `gate_apply` | 누르면 신청서 화면으로 가요. 내용을 보내기 전에는 아무 일도 일어나지 않아요. | = | This opens an application form. Nothing is sent until you submit it. | = | 그대로 |
| `gate_pay` | 누르면 결제 화면으로 가요. 결제 정보는 직접 입력하세요. | = | This opens a payment page. Enter payment details yourself. | = | 그대로 |
| `placeScreen` | 화면 {0} | = | {0} of the screen | = | 그대로 |
| `placeIn` | , {0} 안 | = | , in the {0} | = | 그대로 |
| `placeIcon` | 의 아이콘 | = | , icon | = | 그대로 |
| `placeTip` |  (이름 없는 요소: {0}) | = |  (unnamed element: {0}) | = | 그대로 |
| `screenOf` |  | {0} 화면 |  | {0} page | 새 문구: 후보 부제의 지도 화면 이름을 '… 화면'으로(고르는 주문과 헷갈림, demo.md §10 10번) |
| `moreCands` |  | 다른 후보 {0}개 |  | {0} more matches | 새 문구: 후보는 3개만 보이고 나머지는 접음 |
| `lessCands` |  | 후보 접기 |  | Show fewer | 새 문구 |
| `goal` |  | 목표 |  | Goal | 새 문구: 막대의 '왜'(목표) |
| `next` |  | 다음 |  | Next | 새 문구: 막대의 '다음' |
| `nextLast` |  | 마지막 단계예요 |  | Last step | 새 문구 |
| `goto` |  | 테두리로 이동 |  | Go to marked item | 새 문구: 키보드로 테두리 친 요소까지 가는 버튼(포커스만) |
| `gotoAria` |  | 테두리 친 요소로 키보드 포커스 옮기기 |  | Move keyboard focus to the marked item | 새 문구 |
| `tagDetour` |  | 먼저 닫기 |  | Close first | 새 문구: 테두리 모서리 표 |
| `tagHover` |  | 올려 두기 |  | Hover | 새 문구: 테두리 모서리 표 |

## 8. 데모 사이트: 무엇이 스킨이고 무엇이 데모 전용인가

| 화면 | 종류 | 파일 | 평가에 쓰이나 | 겉모습 |
|---|---|---|---|---|
| mini_admin | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/mini_admin.css` | 예(스킨 없이) | 흰 장부 종이, 흑연 잉크, 짙은 초록 하나, 고정폭 주문 번호, 꾸민 막대 그래프 없앰 |
| 한빛 리빙 | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/hanbit.css` | 예(widget split, 스킨 없이) | 참나무빛 종이, 숯색, 짙은 녹색, 상품 칸에 색 네모(사진 자리, 글자 없음) |
| Riverside Public Library | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/riverside.css` | 예(fresh, 스킨 없이) | 크림빛 종이, 남색 머리 띠, 벽돌색, 시스템 세리프 제목 |
| 새솔시 민원 포털 | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/saesol.css` | 예(fresh, 스킨 없이) | 흰 종이, 공공 남청, 메뉴 띠, 굵은 머리선 표, 어두운 바닥글 |
| 시작 페이지 | **데모 전용 페이지** | `demo/index.html` | 아니오 | Almanac 그대로: 3분 진행표, 운영자 태그 잉크 띠, 잰 값, 점검 목록 |
| gov.uk 지도 뷰어 | 도구 화면(겉만) | `tools/viz_viewer.html` → `docs/figures/viewer.html` | 아니오 | 글꼴, 머리/옆 칸, 컨트롤만 Almanac. 그래프 색은 슬라이드 그림과 같게 그대로 |

- 켜는 법: 픽스처 CLI `--skin`(mini_admin, widget_v2_site, riverside_lib, saesol_gov 넷 다), 파이썬 `serve(..., skin=True)`. riverside/saesol CLI에는 데모용 `--widget/--site`도 더했다(기본 없음).
- 장치: `tests/fixtures/skin.py`가 첫 `</head>` 앞에 `<style id="axis-demo-skin">` 하나를 넣는다. mini_admin은 기존 기본 테마 블록(`<style id="mini-admin-theme">`) 자리를 스킨 블록으로 바꾼다. `</head>`가 없는 응답(맨 404 글자)은 그대로.
- 지킨 것: 글자를 만드는 `::before/::after content` 없음(장식은 `content:""`), 외부 글꼴·그림 없음, 메뉴 펼침(absolute)·창(fixed) 기하는 데모 시나리오가 같게(쿠키 배너가 바닥글을 가림, 설문 창, 이벤트 창). 모바일에서 메뉴를 `overflow` 칸에 넣으면 펼친 하위 메뉴가 잘려 호버 단계가 막혀서 줄바꿈으로 바꿨다(처음 판의 실수, 화면 점검에서 찾음). 한빛 메뉴 항목을 처음에 72px로 키웠더니 리허설의 대각선 마우스가 메뉴 밖으로 빠져 메뉴가 닫혔다(h3_arrive 실패) → 높이를 기본과 비슷하게 줄여 고침.
- **증명** `python -m tests.test_demo_skins` [측정]:

| 픽스처 | 경로 | 스킨 끈 HTML = main 픽스처 HTML | 스킨 블록 빼면 = 끈 HTML | 관측기 같음(skeleton, key_src, ui, ax_included, visible) | covered만 다른 화면(기록) |
|---|---|---|---|---|---|
| mini_admin | 14 | 14/14 | 14/14 | 16/16 화면, 요소 325 | 없음 |
| widget_v2_site | 17 | 17/17 | 17/17 | 17/17, 요소 336 | /furniture/ 3곳(설문 닫기, 카드 마지막 줄) |
| riverside_lib | 13 | 13/13 | 13/13 | 14/14, 요소 394 | 메뉴 펼침 1(펼친 메뉴가 검색칸을 더는 안 가림) |
| saesol_gov | 13 | 13/13 | 13/13 | 14/14, 요소 448 | 메뉴 펼침 1(같음) |

## 9. 확장 팝업과 옵션 (`extension/popup.*`, `options.*`, `ext.css`)

- 팝업(340px): 제목과 판 번호, **이 탭**(config.js에서 처음 맞는 지도 이름, 없으면 '설정에 없는 페이지'와 이유), **서버**(`/health` 3초 안에 응답하면 '연결됨, 지도 N개', 아니면 '연결 안 됨 (원인)'), 언어, '사이트 설정 보기'. 페이지에는 아무것도 하지 않는다.
- 옵션: config.js의 사이트 표(주소 패턴, 지도, 언어), 서버 주소, 사이트를 더하는 세 단계(config.js, manifest matches, 확장 새로 고침). 읽기 전용.
- manifest: `action.default_popup`, `options_page`, 권한 `activeTab` 추가(팝업을 열 때만 탭 주소를 읽음), 판 0.3. 화면: `docs/ui-redesign/after-extension.png`. 크롬 157 수동 로드는 안 해 봤다(§12).

## 10. 전/후 화면

같은 장면, 같은 크기(1440x900, 390x844). 전 = `docs/ui-audit/before/`(main 29d5f8cf, 스킨 없음), 후 = `docs/ui-redesign/after/`(이 브랜치, `--skin`). 장면 목록과 찍는 법은 `tools/ui_shots.py`.

위젯(mini_admin, 왼쪽 전 / 오른쪽 후):

![위젯 전후](ui-redesign/compare-widget-desktop.png)

위젯(한빛 리빙: 호버, 쿠키 우회, 동의 창, 반복 멈춤, 관문, 이름 없는 대상):

![한빛 전후](ui-redesign/compare-hanbit-desktop.png)

데모 사이트와 시작 페이지, 지도 뷰어:

![사이트 전후](ui-redesign/compare-pages-desktop.png)

모바일 390x844(위젯 장면):

![모바일 전후](ui-redesign/compare-mobile.png)

모바일 사이트 화면(후): `docs/ui-redesign/after-mobile-pages.png`. 확장(후, 전에는 없음): `docs/ui-redesign/after-extension.png`.

덱과 문서가 가리키는 그림은 이름과 크기를 그대로 두고 다시 찍었다: `docs/demo-assets/*.png` 30장(1280x800, 900x800, `tools/demo_screens.py`), `results/demo-hardening/walk/*.png` 14장(1280x860, `tools/demo_walk.py`). 덱이 쓰는 것은 w1, w2, w5, h1_hover(그리고 보고서 사본 w1, w6, §12).

## 11. 회귀 증명 [측정]

### 11.1 평가 하네스 전/후 (LLM 없는 S0, 같은 지도·과제)

`bash tools/ui_redesign_eval.sh before|after` → `python tools/ui_redesign_compare.py results/ui-redesign/before results/ui-redesign/after --ref results/final-v1/S0`. 전 = 29d5f8cf 위젯, 후 = 이 브랜치 마지막 위젯. 비교 칸은 성공, 끝난 이유, 행동 수, 테두리/오답 테두리, 확인 요청, 정답 테두리/확인, 위험 클릭, 확인 없는 위험 클릭, 가려진 테두리, 우회·호버·Esc·바로 가기, 반복 멈춤, 못 찾음/끝 답, LLM 호출(시간 칸은 뺌).

| split | 명령 과제 | 에피소드 | 결과 칸이 다른 에피소드 | 성공 stop 전 → 후 | final-click 전 → 후 |
|---|---|---|---|---|---|
| fresh | `eval/tasks/fresh_saesol.jsonl fresh_riverside.jsonl --split fresh --final-click` | 352 | **0** | 81/340 → 81/340 | 0/12 → 0/12 |
| fresh2 | `fresh2_saesol.jsonl fresh2_riverside.jsonl --split fresh2 --final-click` | 72 | **0** | 2/60 → 2/60 | 1/12 → 1/12 |
| widget | `widget_v2.jsonl --split widget --final-click` | 37 | **0** | 29/36 → 29/36 | 0/1 → 0/1 |

- 위젯 리디자인 중간 코드(커밋 59bc385c, 위젯은 89574c51), 문서 전 코드(71b7162a), 리뷰 반영 코드(be8a99b2)로 세 번 돌렸고 셋 다 다른 에피소드 0이었다. 표와 `results/ui-redesign/after/`, `compare.txt`는 마지막 실행.
- `results/final-v1/S0`(git 54aca5e6)와 견주면 fresh에서 6개 에피소드가 다르다(fr21 ×3, fr23 ×2, fr31 ×1: final-v1은 `done`, 지금은 `stopped_at_confirm`, 확인 요청 0 → 1). **이 브랜치의 '전'에서도 똑같이 다르므로 위젯 리디자인 탓이 아니다.** final-v1 뒤 main에 들어온 8943565d("마지막 단계 risk yes/unknown이면 확인")가 그 과제들의 마지막 단계에 확인 창을 띄운 결과다. 성공 수(81/340)는 final-v1과 같다.

### 11.2 테스트 (전부 exit 0)

| 모음 | 결과 |
|---|---|
| test_security | ALL PASS (13) |
| test_demo_e2e | ALL PASS (12) |
| test_widget_v2 | 16/16 |
| test_widget_polish | ALL PASS (3) |
| test_confirm_slots | 4/4 |
| test_numbers | 10/10 |
| test_viz | 12/12 |
| test_ui_states | 10/10 |
| test_page_globals | ok |
| **test_ui_a11y (새)** | ALL PASS (6): 키보드만으로 끝까지, aria-live, reduced-motion, 대비, 누르는 곳, 문구 규칙 |
| **test_demo_skins (새)** | ALL PASS (4 픽스처) |
| test_pipeline | 9/9 |
| test_leakcheck | 8/8 |
| test_review_fixes | 9/9 |
| test_eval_smoke | 5/5 (S1 런타임 LLM 부분은 학교 LLM 서버가 꺼져 있어서 SKIP) |
| schema test_schema | ALL PASSED |
| test_builder | 10/10 (319 s) |
| test_builder_v01 | 9/9 |
| test_builder_v02 | 6/6 |
| test_builder_coverage | 6/6 |
| test_builder_word_templates | 4/4 |

빌더 모음은 리뷰 반영 전 코드(c5bcda06 이전, 픽스처·빌더는 같음)에서 돌렸다. 위젯을 쓰는 모음(security, demo_e2e, widget_v2, widget_polish, confirm_slots, ui_a11y, pipeline, page_globals, ui_states, demo_skins)은 리뷰 반영 위젯(be8a99b2)으로 다시 돌려 전부 exit 0. `tools/sync_extension.py --check` 통과.

### 11.3 데모 리허설

- 문서 명령(§1, `--skin`)으로 띄운 :8765/:8000/:8001에 `python tools/demo_walk.py`: **14/14 ok, 바깥 요청 0**을 다섯 번(Playwright Chromium 156 네 번, `--channel chrome` 설치된 Google Chrome 157 한 번, 마지막 한 번은 리뷰 반영 위젯 be8a99b2). 처음 한 번은 h3_arrive가 실패했고(§8 한빛 메뉴 높이) 고친 뒤 다섯 번 다 통과.
- `python tools/demo_fallback_check.py`: **3/3 ok**(vLLM 502, vLLM 꺼짐, 서버 재시작) → `results/ui-redesign/fallback.json`.

## 12. 안 한 것, 남은 문제, 확인할 것

- **덱과 보고서는 안 다시 빌드함**: slides/, report/는 손대지 말라는 지시. 슬라이드가 가리키는 그림 파일은 바뀌었으니 `python slides/build.py && python slides/export.py`를 서사 담당이 다시 돌려야 PDF/PPTX에 새 화면이 들어간다. `report/figures/w1-panel-candidates-preview.png`, `w6-danger-highlight.png`는 `docs/demo-assets` 사본이라 복사가 필요하다(decisions-log 16).
- **확장 수동 확인 안 함**: 팝업/옵션은 file://에서 `chrome` 객체를 흉내 내 찍었다. 크롬에서 압축해제 로드로 팝업을 여는 것은 사람이 해야 한다(docs/demo.md §2.1의 확장 점검과 같이). 자동 확장 검사(test_demo_e2e, test_security)는 새 manifest로 통과.
- **스크린리더 실사용 안 함**: aria 속성, 알림 글, 포커스 순서는 테스트로 봤지만 VoiceOver로 직접 듣지 않았다.
- **390px에서 호버 메뉴 안 단계 말풍선은 아래**: 오른쪽 자리가 없으면 예전처럼 형제 항목을 가린다.
- **막대가 조금 길어짐**: '목표', '다음' 줄 때문. 평가 에피소드(가려진 테두리 포함)는 같았지만 낮은 창에서 큰 대상을 가릴 가능성은 남는다(dockBar가 위/아래로 옮김, 둘 다 겹치면 아래).
- **영어 확장 화면 없음**: 팝업/옵션은 한국어만(설정 lang과 상관없이).
- **음성 버튼**: 없는 기능이지만 테스트 계약 때문에 꺼진 아이콘으로 남김(decisions-log 9).
- `tools/contrast_report.py`(feat/demo-style)는 옛 색을 손으로 옮긴 표라 낡았다. 지금 대비는 `tests/test_ui_a11y.py`가 계산된 색으로 잰다.
- 독립 리뷰(새 맥락, 읽기 전용, `git diff main..HEAD`) 지적과 처리: (1) 확인 창이 손 라벨 때문에 서버 경고를 뺄 수 있음 → 경고를 늘 먼저 보이게 고침, (2) 확인 없이 경고만 있는 마지막 단계(결과 모르는 링크)에서 경고 글이 사라짐 → 그 경우 서버 경고를 그대로 보임, (3) `test_widget_v2` 관문 검사가 `.text`만 봐서 손 라벨이 `.hint`로 옮긴 뒤로는 실패할 수 없음 → `.hint`도 보게 강화, (4) 호버 메뉴 안 단계의 '테두리로 이동'은 메뉴를 닫음 → 그 단계에서는 안 보임, (5) 막대가 위에 붙었을 때 확인 창이 아래까지 늘어남 → 고침. 고친 뒤 위젯 관련 6개 모음, 데모 리허설, S0 전/후 비교를 다시 돌림(§11).
- 이율원 확인할 것: decisions-log feat/ui-redesign 17번.

## 13. 다시 만들기

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY tools/ui_shots.py --out docs/ui-redesign/after --skin          # 82장(41 장면 x 2 크기), 약 3분
$PY tools/contact_sheet.py docs/ui-audit/before docs/ui-redesign/after --out docs/ui-redesign/compare-widget-desktop.png --match "w-*-desktop" --width 440 --cols 4
$PY tools/demo_screens.py && $PY tools/demo_walk.py --out results/demo-hardening/walk   # 덱 그림(데모 명령을 --skin으로 띄운 뒤 walk)
bash tools/ui_redesign_eval.sh after && $PY tools/ui_redesign_compare.py results/ui-redesign/before results/ui-redesign/after --ref results/final-v1/S0
$PY -m tests.test_ui_a11y && $PY -m tests.test_demo_skins
$PY tools/ui_copy_deck.py                                          # §7 문구표
```
