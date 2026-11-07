# UI 리디자인: 위젯, 확장, 데모 사이트 (feat/ui-redesign, 2026-11-07, 2차)

계기: 이율원 피드백 두 번(11/7).
- 1차 "Hallmark로 다시 디자인, AI 티가 난다, 도움말 문구가 싸구려, 구조를 바꿔도 된다" → Almanac 계열(네모, 남색 잉크, 자홍)로 1차를 만들었다.
- 2차 "너무 네모네모하다, 라운드를 제대로, 채널톡 같은 느낌" + 화면 문제 목록(§0.1) → 이 문서는 2차 기준이다.

참고: [`docs/ui-audit.md`](ui-audit.md)(감사, 리디자인 전), `~/gradproject/context/ui-reference-channeltalk.md`(채널톡 분석: Bezier 토큰, 공식 블로그, 인터뷰). 채널톡의 로고, 말풍선 심볼, 이름, 색값은 쓰지 않았고 구조와 원칙, 수치 감각(반경, 전환, 간격)만 옮겼다.
문체 규칙: `docs/polish-v2.md` 문체 규칙 + fluent-korean + im-not-ai. 표시: [측정] 실행 출력, [판단] 내 결정, [추론] 근거는 있지만 확인 안 함. LLM 호출 0.

## 0. 한 화면 요약

- **위젯**: 흰 카드 + 부드러운 파랑 하나(`#3d5bd9`), 위험은 빨강 한 가지(`#d1343f`). 반경 8/12/16/20/32/44, 원형 50%. 전환 150/300ms `cubic-bezier(.3,0,0,1)`.
  - **런처**: 56px 원형 + 짧은 라벨 '도움'. 10초 뒤나 스크롤하면 원형으로 접힌다. 안내 카드를 접으면 진행 점('1/3')이 뜬다.
  - **패널(라운지)**: 첫 화면은 안내 방식 세 줄과 최근 찾은 일이다. 찾으면 같은 화면에서 결과가 열리고, '처음 화면으로'(←)로 돌아온다. 입력은 pill.
  - **코치 카드(말풍선 모양)**: 지금 / 다음 / 목표를 한 카드에 담고 모서리에 붙는다. 테두리 대상이나 고를 목록과 겹치면 다른 모서리로 옮긴다.
  - **확인 창**: 둥근 카드, 빨강 한 가지, ① 확인 ② 위치 보기. 페이지를 어둡게 하지 않는다.
  - **테두리와 말풍선**: 테두리는 대상 반경에 맞춰 둥글다. 말풍선은 제목·버튼을 덜 가리는 자리를 고른다.
- **데모 사이트**: 네 곳 모두 같은 둥근 언어의 CSS 스킨(`--skin`, 기본 끔). mini_admin 막대 그래프 복구, 설정 폼 마무리, 첫 화면 빈 공간과 빈 모달 정리, 열린 메뉴가 내용을 가리지 않게 했다. 스킨을 끈 HTML은 main과 바이트까지 같다 [측정, §8].
- **런처 페이지**(`demo/index.html`): 데모 탭 세 칸(이 순서로 연다) + 3분 진행표 + 운영자 태그 + 잰 값 + 점검.
- **회귀**: S0 fresh 352 / fresh2 72 / widget 37 에피소드가 전·후로 결과 칸까지 같다(다른 에피소드 0). 데모 리허설 14/14 [측정, §11].

### 0.1 소유자가 짚은 문제와 처리

| 문제 | 처리 | 어디서 확인 |
|---|---|---|
| 너무 네모남 | 반경 체계 8/12/16/20/32/44, 원형 런처·숫자·버튼, pill 입력, 둥근 카드와 테두리 | `full-widget-*.png` |
| 위젯이 흰 페이지에 묻힘 | 흰 카드 + 검정 8% 선 + 그림자 두 겹(`0 2px 6px /8%`, `0 12px 32px /15%`), 런처는 색 원 + 흰 띠 + 그림자 | `full-widget-desktop.png` |
| 보조 글자가 작고 흐림 | 보조 글자 13px 이상, `#5e5f64`(흰 바탕 6.37:1, 회색 채움 5.55:1 이상). 버튼·입력은 16px | `test_ui_a11y` 대비·크기 |
| 주요 버튼이 분명하지 않음 | 화면마다 파랑 채움은 하나(찾기 → 안내 시작 → 다시 찾기/바로 가기), 나머지는 회색 채움 | 패널, 카드, 길 잃음 장면 |
| 확인 단계의 자주색 | 자홍을 없애고 위험은 빨강 한 가지(테두리, 배지, 확인 창, 위치 보기, 말풍선) | `w-confirm*`, `w-danger` |
| 카드가 목록을 가림 | 코치 카드를 화면 아래 가운데(680px)에서 모서리(372px)로. 테두리 대상과 겹치면 다른 모서리로 옮긴다. 항목 고르기는 고를 목록 전체와 겹치지 않는 모서리를 고른다 | `w-pick`, `h-cookie` |
| 위험 배지가 Confirm cancel 버튼을 덮음 | 테두리 모서리 표('3/3')를 없앰 | `w-danger` |
| 툴팁이 제목을 덮음 | 말풍선 자리 고르기: 아래(가로 세 자리)·위(세 자리)·오른쪽·왼쪽 중에서 고른다. 제목은 글자 줄 위만, 버튼·링크·입력은 상자 위를 3x3 점으로 세어 가장 적게 가리는 곳에 놓는다. 대상은 절대 가리지 않는다 | `w-guide1`, `h-hover-child` |
| 한국어 UI에 영어 'Step 1 of 2 / Goal / Next:' | 위젯 문구는 한 언어(운영자 `data-lang`, 기본 한국어). 한국어 위젯 문구에 영어 0. 영어 위젯 화면은 뺐다(§6) | 문구표 §7 |
| '되돌릴 수 없는 단계예요' 어색함 | 제목을 '누르면 되돌릴 수 없어요'로 바꿈 | `w-confirm` |
| 따옴표 친 영어 라벨이 문장에 섞임 | 문장 안 `'이름'`은 회색 칩으로 보인다(글자와 따옴표는 그대로라 테스트·하네스·스크린리더가 같은 문장을 읽음) | `w-guide1`, `w-preview` |
| mini_admin 대시보드 차트가 사라짐 | 1차 스킨이 장식 막대를 뺐던 것을 둥근 막대로 복구(데이터 아님, 글자 없음) | `p-mini-dashboard` |
| 설정 폼이 덜 끝나 보임 | 라벨과 입력 두 칸 카드, 입력은 둥근 회색 채움, 저장은 오른쪽 아래 알약 | `p-mini-settings` |
| 한빛/리버사이드 위쪽 빈 공간, 비어 있는 모달 | 첫 화면 띠(한빛은 장식 그림, 리버사이드·새솔은 제목 띠) + 카드 두 칸. 설문/이벤트 창은 520px 빈 상자 대신 내용 크기의 가운데 카드 | `p-hanbit-*`, `p-riverside-home` |
| 드롭다운이 내용을 덮음 | 메뉴가 열려 있는 동안 머리글이 메뉴 높이만큼 늘어나 본문이 아래로 비켜남(항목 자리는 그대로라 호버 경로도 그대로) | `p-riverside-menu`, `p-saesol-menu`, `h-hover-child` |

## 1. 브리프와 원칙

| 항목 | 내용 |
|---|---|
| 누가 | 웹이 낯선 사람(어르신 포함)과 데모를 보는 교수·심사위원. 위젯은 남의 사이트 위에 뜬다 |
| 한 가지 일 | 하려는 일을 적으면 지금 화면에서 다음에 누를 곳 하나를 보여 준다. 되돌릴 수 없는 단계는 확인을 먼저 받는다 |
| 말투 | 상담 창처럼 부드럽고 짧게. 비서처럼 굴지 않는다(§6) |
| 채널톡에서 옮긴 원칙 | 사용자의 사이트 탐색을 먼저 보호한다. 진입점은 1:1 원형이고 라벨은 짧게 잠깐만 띄운다. 흰 바탕에 색은 하나만 부드럽게 쓴다. 첫 화면은 라운지(진행 중인 것 → 새 요청)이고 같은 화면에서 열리며, 뒤로 가면 홈이다. 반복되는 표지(날짜, 칭찬)는 줄인다 |
| 옮기지 않은 것 | 채널톡 로고, 말풍선 심볼, 이름, 색값(`#5E56F0` 등). 우리 파랑 `#3d5bd9`는 대비를 재서 따로 골랐다 |
| Hallmark | 컴포넌트 범위(8가지 상태 전부), editorial 대신 이번에는 사용자가 정한 방향(custom: "부드러운 상담 창, 둥근, 흰 바탕, 색 하나"). 디자인 게이트 중 대비·움직임·포커스·임의 색 금지·꾸민 아이콘 금지는 그대로 지킴 |
| 덱과의 관계 [판단] | 1차는 덱(Almanac)과 같은 토큰이었다. 2차는 소유자가 방향을 바꿔서 위젯·런처·확장이 같은 둥근 언어이고 덱은 그대로다(slides/는 손대지 않음). 덱 그림은 새 화면으로 바뀌었으니 다시 빌드하면 덱 안에서 위젯이 둥글게 보인다 |

## 2. 토큰 (위젯 `:host`, 확장 `extension/ext.css`, 런처 `demo/index.html`)

| 역할 | 토큰 | 값 | 대비 [측정] | 쓰는 곳 |
|---|---|---|---|---|
| 표면 | `--bg` | `#fff` | | 패널, 카드, 확인 창, 테두리 안팎 띠(`--halo`) |
| 회색 채움 | `--bg-2` / `--bg-3` | `#f5f5f7` / `#ebebee` | | 입력 pill, 보조 버튼, 칩, 정보 상자 |
| 선 | `--line` / `--line-2` | `rgba(0,0,0,.08)` / `.15` | | 카드 경계, 후보 카드 테두리 |
| 글자 | `--text` / `--text-2` / `--muted` | `#242428` / `#46474a` / `#5e5f64` | muted 흰 6.37, bg-2 5.85, bg-3 5.55 | 제목·본문 / 보조 / 라벨·부제(13px 이상) |
| 포인트(하나) | `--point` / `--point-2` | `#3d5bd9` / `#3049b8` | 흰 글자 5.68 | 런처, 주 버튼(화면마다 하나), 기본 테두리, 진행 막대 |
| 포인트 글자·채움 | `--point-ink` / `--point-10` | `#2f4bc0` / `#eceffc` | 6.34 | 고른 후보, 단계 숫자, 관문 안내 |
| 위험(하나) | `--danger` / `--danger-ink` / `--danger-10` | `#d1343f` / `#c12e39` / `#fcedee` | 흰 글자 4.91, ink/채움 4.97 | 되돌릴 수 없음 배지·숫자, 위험 테두리, 확인 창, 위치 보기, 위험 말풍선 |
| 상태 | `--ok` / `--warn` / `--warn-ring` | `#1f7a40` / `#a65300` / `#e07400` | warn ring 흰 3.15(UI 경계) | 막대 점, 결과 모름 배지, 창 닫기 우회 테두리 |
| 그림자 | `--shadow` | 선 8% + `0 2px 6px /8%` + `0 12px 32px /15%` | | 패널, 카드, 확인 창 |
| 반경 | `--r8 … --r44` | 8 / 12 / 16 / 20 / 32 / 44, 원형 50% | | 칩 8, 버튼·정보 상자 12, 후보 카드 16, 패널·카드·확인 창 20, 런처·pill 44 |
| 전환 | `--d1` / `--d2` / `--ease` | 150ms / 300ms / `cubic-bezier(.3,0,0,1)` | | 색 150, 들어오기·라벨 접기·진행 막대 300 |
| 글꼴 | `--sans` | Pretendard → Apple SD Gothic Neo → Noto Sans KR → system-ui | | 외부 글꼴 요청 없음 |
| 글자 크기 | | 13(부제, 배지) · 14(보조, 말풍선) · 15(본문) · 16(버튼, 입력) · 17(런처 라벨) · 18(지금 할 일, 제목) | | |

## 3. 정보 구조

```
런처 ( ◉ 도움 )  ── 10초 뒤/스크롤 → ( ◉ )
  └ 패널(라운지, 반경 20, 오른쪽 아래)
     ├ 길 안내                                   [×]
     ├ 하려는 일 ( 예: 주문 취소           🎙  → )        ← pill, → 가 이 화면의 주 버튼
     ├ 이렇게 안내해요  · 지도에서 한 단계씩 · 버튼은 직접 · 되돌릴 수 없는 단계는 확인 먼저
     └ 최근에 찾은 일  ( 주문 취소하고 싶어 )
     찾으면 같은 화면에서 →
     ├ [←] 길 안내                               [×]
     ├ 찾은 일 5   [ 주문 취소하기 · 3단계 · 되돌릴 수 없음 ]  다른 후보 4개
     ├ 가는 길 3단계  ① Orders 링크 ② 목록에서 원하는 항목 ③ Confirm cancel 버튼 (빨강 + 손 라벨)
     ├ 확인 규칙 한 줄
     └ ( 안내 시작 )                                         ← 이 화면의 주 버튼, 아래 고정
  안내 시작 → 코치 카드(말풍선 모양, 모서리)
     ├ ● 단계 2 / 3                     [–] (그만하기)
     ├ ▬▬▬▬▬▭▭ 진행
     ├ 목록에서 원하는 항목을 고르세요            ← 지금(포커스 받음)
     ├ 손 라벨 한 줄
     ├ 다음  [Confirm cancel] 버튼을 누르세요     ← 회색 정보 상자 안
     │ 목표  주문 취소하기
     ├ (관문 / 상태 메시지 / 무결성 안내)
     └ (테두리로 이동) (입력을 마쳤어요) (키보드로 메뉴 열기) (바로 가기) (길을 모르겠어요)
     [–] 접으면 → 런처에 진행 점 ( ◉ ¹ᐟ³ ), 누르면 다시 폄. 확인·고르기·길 잃음·끝에서는 저절로 폄
  되돌릴 수 없는 단계 → 확인 창(카드 바로 위, 같은 모서리)
     ├ (!) 누르면 되돌릴 수 없어요 / 서버 경고 + 손 라벨 / 고른 항목 / 다음 단계
     ├ ① [ ] 되돌릴 수 없다는 것을 확인했어요
     └ ② ( 버튼 위치 보기 — 빨강, 체크 전 꺼짐 ) ( 그만두기 )    버튼은 직접 눌러요.
```

결정과 이유 [판단]:
- **라운지 첫 화면.** 1차 패널은 열자마자 입력칸만 있었다. 채널톡 라운지처럼 이 위젯이 무엇을 하는지(누르는 건 사용자, 위험 단계는 확인)와 최근 찾은 일을 먼저 보이고, 결과는 같은 화면에서 열어 뒤로 가면 홈으로 온다. '진행 중인 것 먼저'는 안내 중인 카드를 접었다가 런처로 펴는 흐름이 맡는다(안내 중에는 패널 대신 카드).
- **카드는 모서리, 크기는 372px.** 1차의 아래 가운데 680px 막대는 페이지 가운데 목록과 본문을 가렸다. 상담 창처럼 오른쪽 아래가 기본이고, 테두리 대상(또는 항목 고르기의 목록 전체)과 겹치면 아래 왼쪽, 위 오른쪽, 위 왼쪽 순으로 옮기고 다 겹치면 가장 덜 겹치는 곳에 둔다. 모바일은 전체 폭으로 아래/위만 쓴다.
- **후보는 고른 것 하나 + 더 보기.** 한 칸 패널(380px)에서 가는 길의 마지막(되돌릴 수 없는) 단계까지 스크롤 없이 보이게 했다.
- **테두리 모서리 표를 없앰.** 1차의 '3/3' 표가 위험 버튼 위에 얹혀 가렸다. 단계 수는 카드에 있다.
- **확인 창은 카드와 붙은 두 부분.** 확인 규칙(서버가 확인 전 위치를 안 줌, nonce, isTrusted)은 그대로다. 설명은 서버 경고가 먼저, 손 라벨은 그다음 문장이다(라벨이 경고를 대신하지 못함).

## 4. 컴포넌트와 상태

| 컴포넌트 | 선택자(그대로) | 기본 | hover | focus-visible | active | disabled | 진행 중 | 오류 | 끝 |
|---|---|---|---|---|---|---|---|---|---|
| 런처 | `.fab` | 파랑 원 + 핀 아이콘 + 라벨 '도움'(10초/스크롤 뒤 원형) | 진한 파랑 | 파랑 2px + 흰 띠 | 살짝 줄어듦(.98) | 안내 중에는 숨김 | 카드 접으면 진행 점 | | |
| pill 입력 | `#axis-q` | 회색 채움 알약 | | 흰 바탕 + 파랑 2px 안쪽 테두리 | | | '찾는 중…' | '서버에 연결하지 못했어요. (…)' | |
| 주 버튼 | `.primary`, `.start`, `.go`, `.restart`, `.direct` | 파랑 채움(화면마다 하나) | 진한 파랑 | 포커스 띠 | 살짝 줄어듦 | 회색 + 보조 글자 | | | |
| 보조 버튼 | `button`, `.stop`, `.imlost`, `.goto`… | 회색 채움 알약 | 한 단계 진한 회색 | 포커스 띠 | 살짝 줄어듦 | 연한 회색 | | | |
| 후보 카드 | `.cands li button` | 흰 카드 + 선 | 회색 | 포커스 띠 | | 갈 수 없음 = 회색 채움 | | | 고름 = 파랑 2px + 연한 파랑 |
| 가는 길 | `.preview ol li` | 원형 숫자 + 세로 선 | | | | | | | 되돌릴 수 없음 = 빨간 원 숫자 + 빨간 배지 |
| 배지 | `.badge`, `.unk`, `.gate` | 빨강/주황/파랑 연한 채움 알약 | | | | | | | |
| 코치 카드 | `.bar` | 흰 카드, 말풍선 꼬리 모서리(6px) | | 지금 할 일이 포커스를 받음 | | | 진행 막대 | 노랑: 주황 막대 + 연한 주황 메시지 / 빨강: 빨간 막대 + 연한 빨강 메시지 + 다시 찾기 | '안내 끝', 막대 100% |
| 테두리 | `.ring`, `.ring2` | 파랑 3px + 흰 띠, 대상 반경 + 6px | | | | | 새 대상에 한 번 모임 | | 위험 = 빨강, 호버 부모 = 점선, 창 닫기 우회 = 주황 |
| 말풍선 | `.tip` | 짙은 회색 둥근 상자 + 꼬리, 칩 | | | | | | 위험 = 빨강 | |
| 확인 창 | `.dialog`, `.ack`, `.show`, `.cancel` | 흰 카드 + 빨강 2px 테두리(결과 모름은 주황) | | 체크 칸에 포커스 | | 체크 전 위치 보기 꺼짐 | | nonce 만료 = 카드 메시지 후 다시 그림 | |
| 고르기 | `.filter`, `.picks button.pick` | 알약 검색 + 둥근 회색 칸 | 연한 파랑 | 포커스 띠 | | | | '맞는 항목이 없어요' | 고르면 카드로 포커스 |

## 5. 움직임, 접근성, 쌓임, 어떤 페이지 위에서도

- **움직임**: 패널·카드·확인 창은 300ms 동안 아래에서 8px 올라오며 나타남(translate + 투명도, 크기는 안 바꿈: 크기가 바뀌면 누르는 곳 측정이 틀어짐). 런처 라벨 접힘 300ms, 버튼 색 150ms, 테두리 위치 150ms, 새 대상에 테두리가 한 번 모임 450ms. `prefers-reduced-motion: reduce`면 전부 끔.
- **키보드**: 런처 → Enter → pill 입력(포커스) → Enter → Tab으로 후보·더 보기·안내 시작 → Enter → 카드의 지금 할 일(포커스) → Tab '테두리로 이동' → Enter(페이지 요소로 포커스만, 위젯은 안 누름) → 사용자가 Enter. 항목 고르기는 Shift+Tab, 고르면 카드로 포커스. 확인 창은 체크 칸 → Space → Tab → 위치 보기 Enter → 카드로 포커스. 접기(–) 뒤에는 런처로 포커스, 그만하기 뒤 런처, 패널은 Esc로 닫고 런처로. 포커스를 가두지 않는다.
- **알림**: `.status`, `.msg`는 `role=status aria-live=polite`. 단계가 바뀔 때만 숨은 `.sr-live`에 "단계 2 / 3. …"을 한 번 쓴다. 확인 창은 제목과 설명을 알린다.
- **대비와 크기**: 위젯 글자 최소 4.5:1 이상, 보조 글자 13px 이상, 누르는 곳 44px 이상(데스크톱, 390x844) [측정, §11]. 테두리 색은 흰 바탕에서 3:1 이상(파랑 5.68, 빨강 4.91, 주황 3.15).
- **쌓임**: 테두리 2147483644 < 말풍선 2147483645 < 런처·패널·카드 2147483646 < 확인 창 2147483647. 호스트는 `<html>` 바로 아래(관측기가 body만 봄).
- **어떤 페이지 위에서도**: Shadow DOM(운영자 모드 closed) + `:host{all:initial}`. 표면은 늘 흰 카드라서 어두운 페이지에서도 글자가 읽히고, 흰 페이지에서는 선과 그림자로 떠 보인다. 런처와 테두리에는 흰 띠가 있다. `test_ui_a11y`가 검은 배경 + 모든 글자 자홍 `!important`인 적대적 호스트에서도 대비가 같은지 본다.

## 6. 문체 규칙과 언어

- 해요체, 짧게. 상태 → 다음 행동. 쓰지 않는 것: 느낌표, '주세요', '드려요/드릴게요', '할게요', 이모지, 칭찬, 질문형 제목, 콜론 도입, 괄호 안 긴 설명, 같은 경고 반복. 영어: please, I will/I'll, 느낌표 없음.
- **언어는 한쪽으로**: 위젯 문구는 운영자가 정한 한 언어(`data-lang`, 기본 한국어)다. 한국어 위젯에는 영어 문구가 없다(문구표 §7, 검사 `test_ui_a11y` copy rules). 페이지 요소 이름(예: Confirm cancel)은 페이지에 적힌 그대로 칩으로 보인다. 사용자가 화면에서 찾아야 하는 글자라 번역하지 않는다.
- **영어 위젯 화면을 뺀 이유** [측정]: 지도 라벨이 한국어뿐이다. mini_admin의 손 라벨과 휴리스틱 라벨 모두 한국어 문장이라 영어 위젯에서도 후보 이름이 '주문 취소하기'처럼 나온다(서버에 영어 질의와 휴리스틱 라벨만 줘도 `'Confirm cancel' 하기`). 한 화면에 두 언어가 섞이므로 풀샷에서 뺐다. 영어 위젯 동작은 `test_widget_polish`가 계속 본다. 영어 사이트에서 영어 위젯을 쓰려면 지도에 영어 라벨 세트가 있어야 한다(§12).
- 테스트와 평가 하네스가 보는 문구는 그대로 둔다: '찾는 중…', '마우스를 올려', 그리고 `docs/ui-audit.md` §4 목록.

## 7. 문구표 (copy deck)

`python tools/ui_copy_deck.py`로 만든 표(전 = df97274b 리디자인 전, 후 = 이 브랜치). 서버가 주는 단계 문장과 지도 라벨(후보 이름, 손 라벨)은 표에 없다.

키 126개, 바뀐 키 76개(새 키 포함). '=' 는 전과 같음.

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
| `dlgTitle` | 되돌릴 수 없는 단계예요 | 누르면 되돌릴 수 없어요 | This step cannot be undone | This can’t be undone | '되돌릴 수 없는 단계예요'가 어색하다는 피드백: 누르면 무슨 일이 생기는지를 제목으로 |
| `dlgTitleUnk` | 결과를 되돌리지 못할 수도 있는 단계예요 | 누른 뒤 되돌리지 못할 수도 있어요 | The result of this step may not be reversible | This may not be reversible | 영어만 다듬음 |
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
| `toHome` |  | 처음 화면으로 |  | Back to start | 새 문구: 결과 화면에서 첫 화면으로 |
| `howH` |  | 이렇게 안내해요 |  | How the guide works | 새 문구: 라운지 첫 화면의 안내 방식 제목 |
| `how1` |  | 사이트 지도에서 길을 찾아 한 단계씩 표시해요 |  | It finds a route on the site map and marks one step at a time | 새 문구: 라운지 첫 화면 |
| `how2` |  | 버튼은 직접 눌러요. 안내는 누르지 않아요 |  | You press every button yourself | 새 문구: 라운지 첫 화면 |
| `how3` |  | 되돌릴 수 없는 단계는 먼저 확인을 받아요 |  | Steps that can’t be undone ask you to confirm first | 새 문구: 라운지 첫 화면(빨간 점) |
| `recentH` |  | 최근에 찾은 일 |  | Recent | 새 문구: 라운지 최근 찾은 일 |
| `min` |  | 접기 |  | Minimize | 새 문구: 안내 카드 접기 |
| `minAria` |  | 안내 카드 접기 |  | Minimize the guide card | 새 문구 |
| `resumeAria` |  | 안내 카드 펼치기, 단계 {0} / {1} |  | Open the guide card, step {0} of {1} | 새 문구: 접은 카드를 펴는 런처 이름(단계 n / N 포함) |
| `nextLast` |  | 마지막 단계예요 |  | Last step | 새 문구 |
| `goto` |  | 테두리로 이동 |  | Go to marked item | 새 문구: 키보드로 테두리 친 요소까지 가는 버튼(포커스만) |
| `gotoAria` |  | 테두리 친 요소로 키보드 포커스 옮기기 |  | Move keyboard focus to the marked item | 새 문구 |

## 8. 데모 사이트: 무엇이 스킨이고 무엇이 데모 전용인가

| 화면 | 종류 | 파일 | 평가에 쓰이나 | 겉모습(2차) |
|---|---|---|---|---|
| mini_admin | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/mini_admin.css` | 예(스킨 없이) | 흰 머리글 + 알약 메뉴·검색, 둥근 카드 두 칸, 요약 카드의 장식 막대 그래프(복구), 둥근 장부 목록, 주문 상세 카드(내용 높이), 설정은 라벨·입력 두 칸 카드 |
| 한빛 리빙 | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/hanbit.css` | 예(widget split, 스킨 없이) | 따뜻한 흰 바탕 + 짙은 녹색, 첫 화면 글 + 장식 그림(사진 자리), 둥근 상품 카드(색 네모 = 사진 자리), 설문/이벤트 창은 내용 크기의 가운데 카드, 쿠키 배너는 자리·높이 그대로 |
| Riverside Public Library | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/riverside.css` | 예(fresh, 스킨 없이) | 남색 제목 띠 + 카드 두 칸, 시스템 세리프 제목, 알약 검색, 둥근 메뉴 카드 |
| 새솔시 민원 포털 | 평가 픽스처 + **CSS 스킨** | `tests/fixtures/skins/saesol.css` | 예(fresh, 스킨 없이) | 공공 남청 제목 띠 + 카드 두 칸, 둥근 표·폼, 알약 메뉴, 어두운 바닥글 |
| 런처 페이지 | **데모 전용 페이지** | `demo/index.html` | 아니오 | 위젯과 같은 둥근 언어: 탭 세 칸(1 mini_admin, 2 한빛 리빙, 3 GOV.UK), 3분 진행표, 운영자 태그, 잰 값, 점검 |
| gov.uk 지도 뷰어 | 도구 화면(겉만) | `tools/viz_viewer.html` → `docs/figures/viewer.html` | 아니오 | 흰 머리글, 알약 컨트롤. 그래프 색은 슬라이드 그림과 같게 그대로 |

- 켜는 법: 픽스처 CLI `--skin`(네 곳 모두), 파이썬 `serve(..., skin=True)`. riverside/saesol CLI에는 데모용 `--widget/--site`도 있다.
- 장치: `tests/fixtures/skin.py`가 첫 `</head>` 앞에 `<style id="axis-demo-skin">` 하나를 넣는다(mini_admin은 기본 테마 블록 자리를 바꿈). 글자를 만드는 `::before/::after content`는 없다(장식은 `content:""`).
- 메뉴가 내용을 가리지 않게: 메뉴가 열려 있는 동안(`.mbtn[aria-expanded=true]`, `.mega:hover/:focus-within`) 머리글 아래 여백이 메뉴 높이만큼 늘어나 본문이 비켜난다. 메뉴 항목 자리는 그대로라 리허설의 호버 경로(h2 → h3)가 같다. 1차에서 한빛 메뉴 항목을 72px로 키웠다가 대각선 마우스가 메뉴 밖으로 빠져 리허설이 실패했던 일이 있어서, 항목 높이는 기본과 비슷하게 둔다.
- **증명** `python -m tests.test_demo_skins` [측정, 2차 스킨]:

| 픽스처 | 경로 | 스킨 끈 HTML = main 픽스처 HTML | 스킨 블록 빼면 = 끈 HTML | 관측기 같음(skeleton, key_src, ui, ax_included, visible) | covered만 다른 화면(기록) |
|---|---|---|---|---|---|
| mini_admin | 14 | 14/14 | 14/14 | 16/16 화면, 요소 325 | 없음 |
| widget_v2_site | 17 | 17/17 | 17/17 | 17/17, 요소 336 | 상품 칸 2곳(카드가 커져 마지막 줄이 쿠키 배너 아래에서 화면 밖으로) |
| riverside_lib | 13 | 13/13 | 13/13 | 14/14, 요소 394 | 메뉴 펼침 1(펼친 메뉴가 검색칸을 더는 안 가림) |
| saesol_gov | 13 | 13/13 | 13/13 | 14/14, 요소 448 | 메뉴 펼침 1(같음) |

covered는 레이아웃 값이라 스킨에서 달라지는 것이 정상이고(지도는 스킨 없이 만든다) 테스트가 기록만 한다(decisions-log 4).

## 9. 확장 팝업과 옵션 (`extension/popup.*`, `options.*`, `ext.css`)

- 팝업(340px): 원형 표지와 판 번호, 둥근 정보 카드(이 탭의 지도, 서버 상태 `/health` 3초, 언어), 알약 '사이트 설정 보기'. 페이지에는 아무것도 하지 않는다.
- 옵션: 둥근 카드에 config.js 사이트 표, 서버 주소, 사이트를 더하는 세 단계. 읽기 전용.
- manifest: `action.default_popup`, `options_page`, 권한 `activeTab`(팝업을 열 때만 탭 주소를 읽음), 판 0.3. 화면 `docs/ui-redesign/full-extension.png`.

## 10. 전/후 화면과 풀샷

전 = `docs/ui-audit/before/`(main 29d5f8cf, 스킨 없음), 후 = `docs/ui-redesign/after/`(이 브랜치 2차, `--skin`). 모두 1440x900과 390x844, 장면 목록과 찍는 법은 `tools/ui_shots.py`(41 장면 x 2 크기 = 82장).

**전/후 비교** (왼쪽 전, 오른쪽 후):

위젯(mini_admin):

![위젯 전후](ui-redesign/compare-widget-desktop.png)

위젯(한빛 리빙: 호버, 쿠키 우회, 동의 창, 반복 멈춤, 관문, 이름 없는 대상, 끝):

![한빛 전후](ui-redesign/compare-hanbit-desktop.png)

데모 사이트, 런처 페이지, 지도 뷰어:

![사이트 전후](ui-redesign/compare-pages-desktop.png)

모바일 390x844: `compare-mobile.png`(위젯), `compare-pages-mobile.png`(사이트).

**풀샷(후)**:
- 위젯 상태별 1440x900: ![위젯 풀샷](ui-redesign/full-widget-desktop.png)
- 위젯 상태별 390x844: `docs/ui-redesign/full-widget-mobile.png`
- 사이트별(런처 페이지 포함) 1440x900: ![사이트 풀샷](ui-redesign/full-sites-desktop.png)
- 사이트별 390x844: `docs/ui-redesign/full-sites-mobile.png`
- 확장 팝업/옵션(두 크기): `docs/ui-redesign/full-extension.png`
- 낱장: `docs/ui-redesign/after/<장면>-<desktop|mobile>.png`. 위젯 장면: 첫 화면(`w-panel-empty`), 최근 찾은 일(`w-home-recent`), 결과(`w-preview`), 못 찾음(`w-notfound`), 연결 안 됨(`w-offline`), 1단계(`w-guide1`), 고르기(`w-pick`), 확인 창(`w-confirm`, `w-confirm-checked`), 위험 테두리(`w-danger`), 직접 누른 뒤 끝(`w-done-action`), 다시 찾음(`w-replan`), 길 잃음(`w-lost`), 입력 단계(`w-type`), 접은 카드(`w-minimized`), 한빛 `h-*` 8개. 사이트 장면 `p-*` 16개(런처 페이지 `p-landing`, `p-landing-panel`).

덱과 문서가 가리키는 그림은 이름과 크기를 그대로 두고 다시 찍었다: `docs/demo-assets/*.png` 30장(1280x800, 900x800), `results/demo-hardening/walk/*.png` 14장(1280x860).

## 11. 회귀 증명 [측정]

### 11.1 평가 하네스 전/후 (LLM 없는 S0, 같은 지도·과제)

`bash tools/ui_redesign_eval.sh before|after` → `python tools/ui_redesign_compare.py results/ui-redesign/before results/ui-redesign/after --ref results/final-v1/S0`. 전 = 29d5f8cf 위젯, 후 = 이 브랜치 마지막 위젯(2차). 비교 칸은 성공, 끝난 이유, 행동 수, 테두리/오답 테두리, 확인 요청, 정답 테두리/확인, 위험 클릭, 확인 없는 위험 클릭, 가려진 테두리, 우회·호버·Esc·바로 가기, 반복 멈춤, 못 찾음/끝 답, LLM 호출(시간 칸은 뺌).

| split | 명령 과제 | 에피소드 | 결과 칸이 다른 에피소드 | 성공 stop 전 → 후 | final-click 전 → 후 |
|---|---|---|---|---|---|
| fresh | `eval/tasks/fresh_saesol.jsonl fresh_riverside.jsonl --split fresh --final-click` | 352 | **0** | 81/340 → 81/340 | 0/12 → 0/12 |
| fresh2 | `fresh2_saesol.jsonl fresh2_riverside.jsonl --split fresh2 --final-click` | 72 | **0** | 2/60 → 2/60 | 1/12 → 1/12 |
| widget | `widget_v2.jsonl --split widget --final-click` | 37 | **0** | 29/36 → 29/36 | 0/1 → 0/1 |

출력 원문: `results/ui-redesign/compare.txt`, 결과: `results/ui-redesign/{before,after}/`.

- 1차 위젯(세 번), 2차 위젯(카드를 모서리로 옮긴 직후, 문서 전 코드, 2차 리뷰 반영 코드 774a7534로 세 번)으로 돌렸고 모두 다른 에피소드 0이었다. 표와 `compare.txt`는 마지막 실행. 2차에서 카드 자리와 크기가 바뀌었지만 dockBar가 테두리 대상과 겹치지 않는 모서리를 고르므로 가려진 테두리와 하네스 클릭이 같았다.
- `results/final-v1/S0`(git 54aca5e6)와 견주면 fresh에서 6개 에피소드가 다르다(fr21 ×3, fr23 ×2, fr31 ×1: `done` → `stopped_at_confirm`). 이 브랜치의 '전'에서도 똑같이 다르므로 위젯 탓이 아니다. final-v1 뒤 main에 들어온 8943565d("마지막 단계 risk yes/unknown이면 확인") 때문이고 성공 수(81/340)는 같다.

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
| **test_ui_a11y (새)** | ALL PASS (8): 키보드만으로 끝까지, aria-live, reduced-motion, 대비(밝은/어둡고 적대적인 호스트, 보조 글자 13px 이상), 누르는 곳 44px, 런처·라운지·접기·둥근 테두리, 낮은 창에서 확인 창이 화면 안(리뷰 2차가 찾은 버그, 고치기 전 코드에서 실패 확인), 문구 규칙(중복 키 포함) |
| **test_demo_skins (새)** | ALL PASS (4 픽스처) |
| test_pipeline | 9/9 |
| test_leakcheck | 8/8 |
| test_review_fixes | 9/9 |
| test_eval_smoke | 5/5 (S1 런타임 LLM 부분은 학교 LLM 서버가 꺼져 있어 SKIP) |
| schema test_schema | ALL PASSED |
| test_builder | 10/10 (322 s) |
| test_builder_v01 | 9/9 |
| test_builder_v02 | 6/6 |
| test_builder_coverage | 6/6 |
| test_builder_word_templates | 4/4 |

모두 bbc357cf 위젯 + 중복 키 검사 코드에서 한 번에 돌렸다(순서: S0 전/후 비교 → 위 모음 → 빌더). 그 뒤 2차 리뷰 반영(774a7534, 위젯만)으로 위젯을 쓰는 모음(test_ui_a11y, test_widget_polish, test_demo_e2e, test_widget_v2, test_confirm_slots, test_security, test_pipeline, test_page_globals, test_demo_skins)과 S0 전/후 비교를 다시 돌려 전부 통과·같음. 빌더 모음은 위젯을 안 써서 다시 안 돌렸다. `tools/sync_extension.py --check` 통과.

### 11.3 데모 리허설

- 문서 명령(§1, `--skin`)으로 띄운 :8765/:8000/:8001에 `python tools/demo_walk.py`: **14/14 ok, 바깥 요청 0**. 2차 코드로 다섯 번(Playwright Chromium 156 세 번, `--channel chrome` 설치된 Google Chrome 157 두 번, 마지막 두 번은 리뷰 반영 위젯). 1차까지 합치면 열한 번, 처음 한 번(1차 한빛 메뉴 높이)만 실패.
- `python tools/demo_fallback_check.py`: **3/3 ok**(vLLM 502, vLLM 꺼짐, 서버 재시작) → `results/ui-redesign/fallback.json`.

## 12. 안 한 것, 남은 문제, 확인할 것

- **덱과 보고서는 다시 빌드하지 않았다**: slides/, report/는 손대지 말라는 지시. 슬라이드가 가리키는 그림 파일은 바뀌었으니 `python slides/build.py && python slides/export.py`를 서사 담당이 다시 돌려야 PDF/PPTX에 새 화면이 들어간다. `report/figures/w1-panel-candidates-preview.png`, `w6-danger-highlight.png`는 `docs/demo-assets` 사본이라 복사가 필요하다(decisions-log 16). 덱(Almanac, 네모)과 위젯(2차, 둥근)의 모양이 이제 다르다. 덱 쪽을 맞출지는 서사 담당·소유자가 정할 일이다.
- **영어 위젯 화면 없음**: 지도에 영어 라벨 세트가 없어서(§6) 영어 위젯은 후보 이름이 한국어로 섞인다. 영어 사이트용 영어 라벨(휴리스틱 템플릿 영어판 또는 손 라벨)이 있어야 한다.
- **확장 수동 확인 안 함**: 팝업/옵션은 file://에서 `chrome` 객체를 흉내 내 찍었다. 크롬에서 압축해제 로드로 여는 것은 사람이 해야 한다. 자동 확장 검사(test_demo_e2e, test_security)는 새 manifest로 통과.
- **스크린리더 실사용 안 함**: aria 속성, 알림 글, 포커스 순서는 테스트로 봤지만 VoiceOver로 직접 듣지 않았다.
- **390px에서 호버 메뉴 안 단계 말풍선**: 오른쪽 자리가 없으면 아래에 둬서 형제 항목을 가릴 수 있다(자리 고르기가 가장 덜 가리는 쪽을 고르지만 0이 안 될 때가 있음).
- **메뉴가 열리면 본문이 아래로 움직인다**: 가리는 대신 비켜나게 한 대가. 호버 메뉴(한빛)에서 마우스를 올렸다 내리면 본문이 오르내린다. 데모 전용 스킨에서만이고 평가 HTML에는 없다.
- **고르기 단계 카드**: 고를 목록(링크) 전체와 겹치지 않는 모서리를 고르지만, 목록이 화면 대부분을 차지하면(모바일) 가장 덜 겹치는 곳에 둔다. 그때는 카드 안의 항목 버튼으로 고르면 된다.
- `tools/contrast_report.py`(feat/demo-style)는 옛 색을 손으로 옮긴 표라 낡았다. 지금 대비는 `tests/test_ui_a11y.py`가 계산된 색으로 잰다.
- **독립 리뷰 2차**(새 맥락, 읽기 전용, `git diff ec73df05..HEAD`) 지적과 처리: (1, 높음) 카드가 왼쪽 모서리이고 창이 낮으면 가운데로 둔 확인 창이 화면 밖(-162px)으로 밀림 → 고침 + 회귀 검사(고치기 전 코드에서 실패 확인), (2) 말풍선이 카드·런처 뒤 자리를 '안 가림'으로 셈 → 그 자리를 비싸게, (3) 접은 카드의 런처가 오른쪽 아래 대상을 가림 → 겹치면 런처를 왼쪽으로, 창 닫기 우회·노랑·빨강이면 카드를 다시 폄, (4) 후보를 고르는 중 '처음 화면으로'를 누르면 늦게 온 401이 '세션이 끝났어요'를 띄울 수 있음 → epoch 확인, (5) 스크롤 막대 폭 → 고정 위치 기준 폭으로, (6) 한빛 설문 창을 데모 스킨에서 줄인 것 → 데모 장면 중 설문 창이 대상을 가리는 것에 기대는 것은 없다(리허설 h3은 창이 뜨는지만 봄, 가림 우회 장면은 쿠키 배너이고 자리·높이 그대로).
- 이율원 확인할 것: decisions-log feat/ui-redesign 17번, 2차 18-26번.

## 13. 다시 만들기

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY tools/ui_shots.py --out docs/ui-redesign/after --skin          # 82장(41 장면 x 2 크기), 약 3분
$PY tools/contact_sheet.py docs/ui-audit/before docs/ui-redesign/after --out docs/ui-redesign/compare-widget-desktop.png --match "w-*-desktop" --width 440 --cols 4 --skip w-en-
$PY tools/contact_sheet.py docs/ui-redesign/after --out docs/ui-redesign/full-widget-desktop.png --match "[wh]-*-desktop" --width 440 --cols 4
$PY tools/demo_screens.py && $PY tools/demo_walk.py --out results/demo-hardening/walk   # 덱 그림(데모 명령을 --skin으로 띄운 뒤 walk)
bash tools/ui_redesign_eval.sh after && $PY tools/ui_redesign_compare.py results/ui-redesign/before results/ui-redesign/after --ref results/final-v1/S0
$PY -m tests.test_ui_a11y && $PY -m tests.test_demo_skins
$PY tools/ui_copy_deck.py                                          # §7 문구표
```

## 14. 1차(Almanac)에서 2차로 바뀐 것

| | 1차 | 2차 |
|---|---|---|
| 모양 | 청회색 종이, 남색 잉크, 모서리 0-2px, 선 두 굵기 | 흰 카드, 반경 8-44, 원형 50%, 그림자 |
| 색 | 잉크 + 자홍(되돌릴 수 없음) | 파랑 하나 + 빨강(위험) 하나 |
| 런처 | 잉크 사각 '도움' | 원형 + 짧은 라벨(10초/스크롤 뒤 접힘), 카드 접으면 진행 점 |
| 패널 | 묻기 → 찾은 일(3 + 더 보기) → 가는 길, 넓은 화면 두 칸 | 라운지 첫 화면 → 같은 화면 결과(고른 것 하나 + 더 보기) → '처음 화면으로', 한 칸 380px |
| 코치 | 아래 가운데 680px 막대(위/아래로만 옮김) | 모서리 372px 말풍선 카드(네 모서리 중 안 겹치는 곳) |
| 테두리 | 잉크 사각 + 모서리 표 | 대상 반경에 맞춘 둥근 링, 표 없음 |
| 말풍선 | 아래 아니면 위 | 네 방향 x 가로 세 자리 중 덜 가리는 곳 |
| 요소 이름 | 따옴표 그대로 | 회색 칩(글자는 그대로) |
| 확인 창 제목 | 되돌릴 수 없는 단계예요 | 누르면 되돌릴 수 없어요 |
| 스킨 | 네모, 선, 장식 막대 뺌 | 둥근 카드, 장식 막대 복구, 첫 화면 띠, 내용 크기 모달, 메뉴가 비켜남 |
