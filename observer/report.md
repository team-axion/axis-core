# Spike: 페이지 내 JS 관측기 하나로 CDP 캡처를 대신할 수 있나 (2026-10-29)

작성: spike/observer. 표기: **[측정]** = 이 디렉터리 코드로 실제 돌린 결과, **[추론]** = 측정 근거에서 끌어낸 판단(검증 안 함).
최종 수치는 전부 마지막 전체 실행(`results/summary.json`, 2026-10-29) 기준. 외부 사이트 로드는 1차 14회 + 최종 15회 = 29회(한도 30).

## 0. 결론 (한 화면)

**GO with patches.** 빌더(page.evaluate)와 위젯(content script / 운영자 `<script>`)이 같은 `observer.js` 하나를 쓰는 결정은 숫자로 버틴다.

| 핵심 수치 (최종 실행, 50페이지 = 로컬 35 + 외부 15) | 값 |
|---|---|
| AXIS가 지금 CDP로 뽑는 인터랙티브 요소 2,690개 중 관측기가 같은 DOM 노드로 찾은 비율 (recall) | **99.7%** [측정] |
| 관측기가 "AX에 포함"이라고 낸 2,682개 중 CDP에도 있는 비율 (precision) | **100.0%** [측정] |
| 외부 15페이지(sauce-demo 7, gov.uk 4, dmv 1, wikipedia 3)만: 1,815 vs 1,815, recall/precision | **100% / 100%** [측정] |
| 짝지은 요소(2,682쌍)의 role 일치 / 이름 완전 일치 / 랜드마크 경로(within) 일치 / nth 일치 | 2,681 / 2,680 / 2,682 / 2,682 (99.96% / 99.9% / 100% / 100%) [측정] |
| 스키마 element_key 공식(`ctx\|ARIA role\|masked name\|nth`) 일치 | 99.9% (2,679/2,682; 어긋난 3건 = contenteditable role 1 + text-transform 이름 2) [측정] |
| 골격 해시: 같은 페이지 재로드(sauce, gov.uk, wikipedia) / 목록 개수·내용·체크 상태만 다른 쌍 / 모달·메뉴·팝오버 열림 vs 닫힘 | 3/3 같음 / 8/9 같음 / 6/6 다름 [측정] (CDP 기준선 `compare_states`와 판정이 23쌍 중 23쌍 일치) |
| 관측기 페이지 내 실행 시간 (중앙값 / 최대) vs AXIS CDP 캡처 | 4.4 / 55.9 ms vs 20.9 / 685.9 ms [측정] |
| CDP/Playwright 전용 API 없이 동작 (정적 검사 + 확장 content script 격리 월드 실행) | 통과 [측정] |

남은 불일치 전부(최종 실행 11건)는 원인이 확인됐고 종류가 셋뿐이다 [측정]:
1. **페이지 JS로는 원리상 못 보는 것**: closed shadow root(2), 교차 출처 iframe(2), `<input type=date>`의 브라우저 내부(UA) shadow 부품(4). → 관측기는 앞의 둘을 `blind_spots`로 기록한다. date 부품은 위젯 안내 단위(입력칸 하나)로는 오히려 필요 없다.
2. **일부러 다르게 둔 것**: contenteditable을 CDP는 `generic`(page.py에선 clickable), 관측기는 `textbox`로 냄(1).
3. **accname 세부**: sauce-demo `input[type=submit][value="Add to Cart"]` + CSS `text-transform:uppercase` (2). 최종 실행 뒤 고쳤고 로컬 픽스처로 재확인(이름 100%), 외부는 로드 한도 때문에 재측정 안 함.

"patches"의 내용(§10, §11에 자세히):
- page.py `elements()` 키를 ARIA role로 (이번 Chromium 156에서 실제로 걸린 것: `DisclosureTriangle`(summary), `Date`, `ColorWell`; 리뷰어가 짚은 `textField`는 **이번 버전에선 안 나왔다** — CDP가 `textbox`를 준다) [측정]. 근본적으로는 키를 CDP가 아니라 관측기 출력(`key_src`)에서 만들 것.
- **빌더 replay에 Playwright `get_by_role(name=..., exact=True)`를 쓰지 말 것.** Playwright 자체 role/name 엔진은 Chromium AX와 98.2%만 맞는다(text-transform 무시, 링크 안 img alt 처리 차이 등) [측정]. 위젯과 같은 `axisObserve.resolve()`를 page.evaluate로 써야 "빌더=위젯" 전제가 지켜진다.
- nth는 필수: 요소의 28.3%는 role+masked name+within만으로 유일하지 않다(wikipedia 문서 43%) [측정].
- 운영자 `<script>`(메인 월드) 모드는 페이지의 프로토타입 몽키패치에 오염된다(적대적 픽스처에서 이름이 전부 `PATCHED`) [측정]. 확장 content script(격리 월드)는 영향 없음 [측정].
- `ui.selected` 정의를 정해야 한다(체크된 radio·native select 옵션을 넣으면 폼 값 바꿀 때마다 state가 바뀜) [추론].

한계: 비교 기준은 Chromium AX다. "관측기가 AXIS의 현재 CDP 파이프라인을 재현하는가"는 답했지만, Firefox/Safari 위젯 사용자에서의 동작, React식 div 수프 SPA, 클릭 후 동적 상태(외부 사이트 클릭 금지)는 측정 안 했다. 외부 4개 사이트는 접근성이 좋은 편(gov.uk, wikipedia)이고 open shadow DOM을 쓰는 곳이 0개라 shadow/iframe 순회는 로컬 픽스처로만 검증됐다 [측정 범위 밖].

---

## 1. 무엇을 만들었나

| 파일 | 내용 |
|---|---|
| `observer.js` (991줄, 의존성 0) | 관측기. 파일 전체가 하나의 식이라 `page.evaluate(파일내용, opts)`로 바로 호출되고, `<script>`/content script로 넣으면 `globalThis.axisObserve`가 생긴다. `axisObserve.resolve(locator)` / `.resolveAll()` (위젯과 빌더 replay가 같이 쓸 locator 해석기), `.inspect(el)`(디버그), `.mask`, `.hash16` |
| `run_compare.py` | 페이지마다 한 번 로드 → AXIS `capture_ax` + `normalize_page`(CDP 기준선) → 관측기 → 매칭/지표/불일치 분류 → `results/<id>.json`, `results/raw/<id>.ax.json.gz`, `results/summary.json`. `--out`으로 결과 디렉터리 변경 |
| `test_inpage.py` + `ext/` | CDP 없이 도는지: 정적 API 검사, `add_script_tag`(운영자 스크립트 흉내), **실제 MV3 확장 content script**(격리 월드), 적대적 페이지 |
| `make_tables.py` | `results/summary.json` → `results/tables.md` |
| `fixtures/` | 손으로 만든 HTML 16개 + AXIS `tests/fixtures/ui_pages.py`가 생성한 `fixtures/axis_ui/`(AXIS 원본은 안 건드림) |

기준선은 AXIS 코드를 **수정 없이 import**해서 썼다(`axis.crawl.capture.capture_ax/load_page/new_context`, `axis.normalize.page.normalize_page`, `axis.normalize.locate.compare_states`, `tests.fixtures.shop_site/ui_pages`). 브라우저 컨텍스트도 AXIS `new_context(block=True)`(1280×900, ko-KR, 이미지·폰트·미디어 차단) 그대로.

### 1.1 관측기 출력 (스키마 필드와의 대응)

```
{ observer, url, title, viewport,
  ui: {overlays[], expanded[], selected[], current[]}        # 'role:masked name' → State.ui (current는 추가 필드)
  signature: {skeleton_hash (16hex), features[] (8hex), parts{landmark: 16hex}}   → State.signature (+ chrome 제외용 parts)
  counts: {roles{}, headings{}, landmarks{}, iframes_same_origin, iframes_cross_origin, shadow_open, closed_shadow_suspects, pointer_only, ...}
  blind_spots: [{kind: cross_origin_iframe | closed_shadow_suspect, reason, src|tag, frame_path, ...}]
  elements: [{ i, role (ARIA, clickable이면 null), name, name_src, name_masked, within[{role,name?}], ctx, nth, key_src,
               states{expanded,selected,checked,pressed,disabled,current,haspopup,modal,invalid,required},
               vis{ax_included, visible, display_none, visibility_hidden, opacity0, aria_hidden, inert, outside_modal,
                   size0, offscreen, clipped, in_viewport, covered, covered_by},
               box{x,y,w,h}, tag, interaction, href, input_type, value_kind, placeholder, options[], native_option,
               css, xpath, frame_path[], shadow_path[] }],
  timing_ms: {total, names, visibility, skeleton} }
```
- Locator = `{role, name, name_match:'masked', within, nth, css, xpath, frame_path}` 전부 요소에 있다. `element_key = sha1(key_src)[:12]`(빌더는 Python, 위젯은 `crypto.subtle`; 관측기 안에서는 동기 sha1이 없어서 원문만 낸다).
- **사용자 값은 안 읽는다**: 텍스트 입력·textarea의 value는 이름 계산에서도 빼고(accname 일탈, 아래), 읽는 `.value`는 button/submit/reset의 라벨(페이지가 정한 UI 문구)뿐이고, `value_kind`만 추정(`password/email/number/date/search_query/free_text/enum`). select는 옵션 라벨(UI 문구)만.
- nth는 **AX에 포함된(숨지 않은) 요소끼리만**, 같은 frame_path+ctx+role+masked name 안에서 문서(composed tree) 순서로 센다. 숨은 요소는 따로 센다 → 숨은 메가메뉴가 열리고 닫혀도 보이는 요소의 nth가 안 흔들린다.

### 1.2 accname 구현과 일부러 다른 점
aria-labelledby(참조 대상은 숨어 있어도 사용) → embedded control(label 안 select는 선택 옵션) → aria-label → native(input button/submit/reset value, image alt, `<label>`/`labels`, img/area alt, fieldset legend, figure figcaption, table caption, svg `<title>`) → name from content(button/link/tab/menuitem/option/checkbox/radio/switch/treeitem/heading/cell 등, ::before/::after 문자열, 숨은 자식 제외, block·replaced 요소 앞뒤 공백) → title → placeholder.
측정으로 맞춘 Chromium 규칙 [측정]:
- focusable `generic`(tabindex div)은 **내용에서 이름을 안 받는다** → 이름 없으면 page.py도 clickable로 안 올림. 관측기도 동일.
- CSS `text-transform`은 텍스트 노드와 submit/reset **기본 라벨**에는 적용, `value` 속성 값에는 적용 안 함.
- 링크 안 `<img alt>`는 앞뒤로 단어 구분(`Grey jacket Grey jacket £55.00`), `Full<span>&nbsp;</span>article`의 공백 유지.
- `showModal()`로 연 `<dialog>` 밖은 AX에서 빠진다(`activeModalDialog`). `aria-modal=true` div는 **밖을 안 숨긴다**. 관측기도 그대로 따라감(`vis.outside_modal`).
- 닫힌 native `<select>`의 option은 CDP AX에 있다 → 관측기도 select의 숨김 여부를 따르고 `visible=false`, `native_option=true`.
일부러 다른 점: 텍스트 입력 value 미사용(프라이버시), aria-owns 무시, ::before/after는 따옴표 문자열만, 이름 400자 컷, contenteditable = textbox.

### 1.3 골격 해시
landmark / heading(레벨) / 인터랙티브 / list·listitem·table·row·tablist·menu 등 역할 트리. 이름은 landmark와 "기능" 역할(button, textbox, tab, checkbox…; link/option 제외)만, 40자 이하만, 숫자 마스킹. 자식이 2개 이상인 generic만 `g` 그룹으로 남기고 나머지 div는 평탄화. **같은 모양 형제가 연속되면 하나로 접고(`*`), list 류 부모의 항목은 1개여도 접는다** → 항목 1/5/20개가 같은 해시. 숨은 노드는 제외. 최상위 landmark별 부분 해시(`parts`)를 같이 내서 빌더가 사이트 공통 chrome을 뺄 수 있게 했다.

---

## 2. 결과: 집계 [측정]

매칭 두 가지:
- **id(정답 조인)**: CDP 요소의 `backendDOMNodeId`와, 관측기가 디버그 모드에서 잡아 둔 DOM 노드를 `DOM.describeNode`로 바꾼 backendNodeId를 맞춤. 같은 DOM 노드인지가 확실하다.
- **heur.(과제 명세 방식)**: ARIA role 호환 + 정규화 이름 같음, 여러 개면 bbox IoU 최대. 결과가 id 조인과 0.1%p 안에서 같아서, 이름/role이 실제로 맞는다는 교차 확인이 된다.

precision 분모 = 관측기에서 `ax_included`(display:none / visibility:hidden / aria-hidden / inert / 모달 밖 아님)인 요소. "unique w/o nth" = role+masked name+within+frame만으로 1개로 정해지는 비율. "resolver hit" = 관측기 locator를 `axisObserve.resolveAll`로 새 관측 위에서 다시 풀었을 때 같은 `key_src` 요소로 가는 비율. "PW agree" = Playwright `get_by_role(role, name, exact=True).count()`가 관측기 후보 수와 같은 비율(최상위 프레임, 페이지당 최대 60개 표본).

| group | pages | CDP els | obs els (AX-incl.) | recall (id) | precision (id) | recall (heur.) | precision (heur.) | role | name exact | name norm | within | nth | key (schema formula) | unique w/o nth | resolver hit | PW get_by_role count agree (n) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| local fixtures (spike) | 14 | 350 | 342 | 97.7 | 100.0 | 97.4 | 99.7 | 99.7 | 100.0 | 100.0 | 100.0 | 100.0 | 99.7 | 56.1 | 100.0 | 98.4 (309) |
| AXIS ui_pages | 13 | 382 | 382 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 54.7 | 100.0 | 100.0 (358) |
| AXIS shop_site | 8 | 143 | 143 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 92.3 (143) |
| sauce-demo | 7 | 219 | 219 | 100.0 | 100.0 | 99.1 | 99.1 | 100.0 | 99.1 | 99.1 | 100.0 | 100.0 | 99.1 | 71.2 | 100.0 | 94.0 (184) |
| gov.uk / dmv / wikipedia | 8 | 1596 | 1596 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 76.6 | 100.0 | 100.0 (478) |
| external all | 15 | 1815 | 1815 | 100.0 | 100.0 | 99.9 | 99.9 | 100.0 | 99.9 | 99.9 | 100.0 | 100.0 | 99.9 | 76.0 | 100.0 | 98.3 (662) |
| ALL | 50 | 2690 | 2682 | 99.7 | 100.0 | 99.6 | 99.9 | 100.0 | 99.9 | 99.9 | 100.0 | 100.0 | 99.9 | 71.7 | 100.0 | 98.2 (1472) |

1차 외부 실행(관측기 수정 전) 콘솔 출력 기준 [측정, 단 파일로 남아 있지 않음: 해당 실행의 summary/per-page JSON은 이후 실행이 덮어써서 이 문단의 숫자는 그때 콘솔에 찍힌 값이다]: 이름 완전 일치가 sauce-demo 페이지마다 91.4~97.2%, wikipedia 메인 99.6%였다. 원인은 `text-transform`(SUBMIT, SOLD OUT)과 `&nbsp;` span 공백 두 가지뿐이었고, 고친 뒤 최종 실행에서 sauce 99.1%, wikipedia 100%. 또 1차에서는 골격 계산이 깊은 트리에서 지수적으로 불어나 wikipedia 메인 187 ms(그중 골격 146 ms)였는데, 메모이즈 후 45 ms(골격 0.7 ms).

## 3. 페이지별 표 [측정]

`obs AX / all`: all에는 숨은 요소도 들어 있다(위젯이 "메뉴를 먼저 열어야 함"을 알 수 있게 일부러 남김; 외부 15페이지에서 1,969개, dmv는 684개 중 617개가 숨은 메가메뉴). 시간은 같은 로드에서 잰 값. "obs wall"은 page.evaluate 왕복(JSON 직렬화 포함), cold = 첫 실행.

| page | CDP | obs AX / all | recall | precision | role | name exact | within | nth | unique w/o nth | PW agree | CDP capture ms | obs in-page ms (cold) | obs wall ms (cold/warm) | raw AX KB | obs JSON KB (gzip) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fx_landmarks | 25 | 25 / 25 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 72.0 | 100.0 | 41.3 | 12.3 | 28.9/14.3 | 61 | 16 (2) |
| fx_widgets | 76 | 72 / 76 | 94.7 | 100.0 | 98.6 | 100.0 | 100.0 | 100.0 | 97.2 | 91.7 | 27.2 | 8.8 | 29.0/20.5 | 154 | 44 (4) |
| fx_hidden | 9 | 9 / 18 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 8.9 | 4.8 | 11.8/6.3 | 19 | 10 (1) |
| fx_modal_closed | 4 | 4 / 4 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 8.8 | 2.3 | 7.3/4.2 | 10 | 3 (0) |
| fx_modal_open | 6 | 6 / 6 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 14.3 | 4.4 | 10.4/6.4 | 16 | 4 (1) |
| fx_modal_native | 2 | 2 / 6 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 8.5 | 2.5 | 8.3/4.7 | 6 | 4 (0) |
| fx_modal_popover | 5 | 5 / 5 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 10.3 | 3.2 | 8.6/4.2 | 13 | 3 (0) |
| fx_products_20 | 69 | 69 / 69 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 10.1 | 100.0 | 30.0 | 4.7 | 25.0/28.1 | 157 | 39 (3) |
| fx_products_5 | 24 | 24 / 24 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 29.2 | 100.0 | 13.8 | 3.6 | 11.9/8.2 | 53 | 14 (1) |
| fx_products_1 | 12 | 12 / 12 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 66.7 | 100.0 | 12.4 | 3 | 15.7/6.3 | 26 | 7 (1) |
| fx_cards_20 | 69 | 69 / 69 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 39.1 | 100.0 | 19.6 | 5.3 | 20.7/15.6 | 131 | 39 (3) |
| fx_cards_5 | 24 | 24 / 24 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 50.0 | 100.0 | 14.5 | 4.9 | 13.6/8.1 | 47 | 14 (1) |
| fx_cards_1 | 12 | 12 / 12 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 66.7 | 100.0 | 9.5 | 3 | 9.1/5.3 | 24 | 7 (1) |
| fx_frames_shadow | 13 | 9 / 9 | 69.2 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 15.7 | 4.6 | 10.8/5.4 | 31 | 6 (1) |
| axui_inbox_a | 32 | 32 / 32 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 59.4 | 100.0 | 21.9 | 4.4 | 15.1/10.1 | 78 | 19 (2) |
| axui_inbox_b | 46 | 46 / 46 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 41.3 | 100.0 | 30.7 | 4.5 | 16.2/12.0 | 113 | 28 (2) |
| axui_inbox_c | 20 | 20 / 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 80.0 | 100.0 | 19.4 | 3.9 | 12.4/7.3 | 47 | 12 (2) |
| axui_inbox_empty | 16 | 16 / 16 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 15.3 | 4.4 | 11.6/6.9 | 38 | 10 (1) |
| axui_inbox_modal | 35 | 35 / 35 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 62.9 | 100.0 | 19.8 | 4.5 | 16.4/10.7 | 84 | 21 (2) |
| axui_inbox_menu | 34 | 34 / 34 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 61.8 | 100.0 | 19.2 | 4.3 | 14.8/11.1 | 83 | 20 (2) |
| axui_inbox_checked | 32 | 32 / 32 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 68.8 | 100.0 | 27.1 | 4.4 | 14.6/10.1 | 78 | 19 (2) |
| axui_sent | 32 | 32 / 32 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 62.5 | 100.0 | 19.6 | 4.3 | 15.1/10.2 | 78 | 19 (2) |
| axui_login | 5 | 5 / 5 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 9.4 | 2.5 | 7.5/4.1 | 11 | 3 (1) |
| axui_home_a | 35 | 35 / 35 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 45.7 | 100.0 | 18.9 | 5.8 | 16.2/11.1 | 75 | 21 (2) |
| axui_home_b | 51 | 51 / 51 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 23.5 | 100.0 | 22.0 | 5.1 | 19.1/13.4 | 111 | 30 (2) |
| axui_watch_a | 24 | 24 / 24 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 41.7 | 100.0 | 15.7 | 3.8 | 22.2/9.5 | 58 | 16 (2) |
| axui_watch_b | 20 | 20 / 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 55.0 | 100.0 | 15.3 | 3.8 | 11.8/7.4 | 48 | 13 (2) |
| axshop_home | 16 | 16 / 16 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 81.2 | 12.1 | 3.2 | 10.3/6.3 | 40 | 10 (1) |
| axshop_coll_all | 21 | 21 / 21 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 76.2 | 39.8 | 3.7 | 17.4/19.5 | 51 | 13 (2) |
| axshop_coll_sale | 19 | 19 / 19 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 84.2 | 33.5 | 4.6 | 15.0/13.1 | 45 | 12 (2) |
| axshop_product | 18 | 18 / 18 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 11.7 | 3.4 | 10.7/6.9 | 42 | 11 (1) |
| axshop_product_drawer | 20 | 20 / 20 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 15.1 | 3.6 | 12.2/9.0 | 48 | 12 (2) |
| axshop_product_soldout | 15 | 15 / 15 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 15.0 | 3.2 | 10.4/24.6 | 35 | 9 (1) |
| axshop_login | 17 | 17 / 17 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 48.2 | 3.3 | 13.4/22.1 | 39 | 11 (1) |
| axshop_contact | 17 | 17 / 17 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 10.7 | 3.1 | 10.3/6.3 | 41 | 11 (1) |
| sauce_home | 29 | 29 / 33 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 69.0 | 95.8 | 33.8 | 4.5 | 15.4/11.6 | 85 | 21 (2) |
| sauce_home_2 | 29 | 29 / 33 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 69.0 | 95.8 | 43.7 | 4.4 | 18.1/12.3 | 85 | 21 (2) |
| sauce_coll_all | 35 | 35 / 39 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 74.3 | 90.0 | 42.6 | 4.4 | 15.2/24.4 | 109 | 24 (3) |
| sauce_coll_2 | 31 | 31 / 35 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 71.0 | 96.2 | 41.3 | 4.3 | 14.9/9.3 | 90 | 22 (2) |
| sauce_product | 36 | 36 / 44 | 100.0 | 100.0 | 100.0 | 97.2 | 100.0 | 100.0 | 75.0 | 93.5 | 50.7 | 4.7 | 16.7/12.0 | 99 | 28 (3) |
| sauce_product_2 | 30 | 30 / 38 | 100.0 | 100.0 | 100.0 | 96.7 | 100.0 | 100.0 | 70.0 | 92.0 | 45.6 | 4.2 | 15.0/10.5 | 91 | 24 (3) |
| sauce_cart | 29 | 29 / 33 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 69.0 | 95.8 | 41.8 | 4.5 | 15.7/9.3 | 80 | 21 (2) |
| govuk_home | 88 | 88 / 125 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 97.7 | 100.0 | 79.1 | 10 | 32.4/25.0 | 331 | 91 (7) |
| govuk_home_2 | 88 | 88 / 125 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 97.7 | 100.0 | 79.3 | 9 | 30.7/25.0 | 331 | 91 (7) |
| govuk_browse_driving | 65 | 65 / 102 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 51.5 | 8.8 | 28.9/34.7 | 242 | 74 (6) |
| govuk_renew_licence | 65 | 65 / 102 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 96.9 | 100.0 | 48.5 | 9.2 | 29.3/24.8 | 281 | 75 (6) |
| dmv_portal | 67 | 67 / 684 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 92.5 | 100.0 | 685.9 | 36.6 | 152.9/171.9 | 422 | 521 (25) |
| wiki_main | 272 | 272 / 694 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 87.5 | 100.0 | 165.7 | 45.4 | 172.7/138.9 | 1034 | 503 (40) |
| wiki_main_2 | 272 | 272 / 694 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 87.5 | 100.0 | 173.1 | 43.2 | 168.5/133.9 | 1034 | 503 (40) |
| wiki_article | 679 | 679 / 1003 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 56.7 | 100.0 | 379.4 | 55.9 | 278.6/311.9 | 3036 | 811 (55) |

## 4. 불일치 분류와 실제 예 [측정]

최종 실행 전체 불일치 11건:

| 분류 | 건수 | 예 (페이지: CDP → 관측기) | 원인 / 조치 |
|---|---|---|---|
| CDP만: UA shadow 내부 부품 | 4 | fx_widgets: `<input type=date aria-label=Date>` 안의 spinbutton `Month Month`, `Day Day`, `Year Year`, button `Show date picker` | 브라우저 내부 shadow DOM. 페이지 JS로는 접근 불가. 안내 단위는 input 하나라 무시해도 됨 [추론]. **주의**: CDP로 받은 이 노드에 JS로 `getRootNode()`를 부르면 렌더러가 멈춘다(Chromium 156) [측정] → `inspect`에서 회피 |
| CDP만: 교차 출처 iframe | 2 | fx_frames_shadow: `Cross-origin button`, `Cross-origin link` (127.0.0.1 페이지 안 localhost iframe; headless에서는 OOPIF가 아니라 같은 프로세스였다) | 원리상 불가. 관측기는 `blind_spots`에 `cross_origin_iframe` + src로 남김. 외부에서 잡힌 것: sauce-demo Shopify web-pixel sandbox iframe(7페이지 전부), dmv reCAPTCHA iframe — 둘 다 CDP에서도 인터랙티브 요소 0개 |
| CDP만: closed shadow root | 2 | fx_frames_shadow: `Closed shadow button`, `Closed link` | 원리상 불가. 관측기는 "크기는 있는데 open shadowRoot도 light DOM도 없는 custom element"를 `closed_shadow_suspect`로 기록(이 픽스처에서 정확히 1개 잡음). 외부 15페이지에서는 0건 |
| 이름: 대소문자 (text-transform) | 2 | sauce_product, sauce_product_2: `Add to Cart` → `ADD TO CART` (input submit에 explicit value + uppercase) | Chromium은 value 속성에는 transform 미적용. 최종 실행 뒤 수정, 로컬 픽스처로 재확인(§5) |
| role | 1 | fx_widgets: contenteditable `div aria-label="Rich text"` → CDP `clickable`, 관측기 `textbox` | 일부러. 안내 문구가 "입력하세요"여야 함 |

개발 중 실행(로컬 + 1차 외부)에서 나왔다가 고친 것(재발 방지용 기록) [측정]: `showModal()` 밖 요소 4개(`activeModalDialog`), 내용만 있는 tabindex div 2개(Chromium은 이름을 안 줌), 닫힌 select의 option(관측기가 숨김 처리), img alt 앞뒤 공백(`Grey jacketGrey jacket` vs `Grey jacket Grey jacket`, 로컬 shop 3~5개/페이지), text-transform 기본 라벨(SUBMIT), `&nbsp;` span 공백(wikipedia `Full article...`).

로컬 hidden 픽스처에서 확인한 "무엇이 AX에 들어가나" [측정, CDP와 관측기 동일]:

| 경우 | CDP AX | 관측기 ax_included | 관측기 visible |
|---|---|---|---|
| display:none, `hidden`, visibility:hidden, aria-hidden(자신/조상), inert, content-visibility:hidden, showModal 밖 | 빠짐 | false | false |
| opacity:0(자신/조상), left:-9999px, sr-only clip, 0×0, 접힌 아래쪽, 오버레이에 가려짐 | **포함** | true | false (가려짐은 `covered=true, covered_by`) |
| visibility:hidden 부모 안 visibility:visible 자식 | 포함 | true | true |
| aria-modal=true div가 열려 있을 때 배경 | **포함** | true | true (`covered`로 구분) |

→ 위젯은 `ax_included`가 아니라 `visible && !covered`를 하이라이트 조건으로 써야 하고, 빌더 키/nth는 `ax_included` 기준이어야 CDP와 같은 집합이 된다 [추론].

## 5. 수정 후 로컬 재검증 (`results/local_after_fixes/`) [측정]

최종 외부 실행 뒤에 고친 두 가지(text-transform value, shadow root 최상위 css 앵커)를 로컬 35페이지에 다시 돌림(외부 로드 0):
- 이름 완전 일치 100.0%(868쌍), role 99.9%(contenteditable 1), recall 99.1% / precision 100%(빠진 8개 = UA 부품 4 + 교차 출처 2 + closed shadow 2), 골격 쌍 17/18(남은 1 = 1개짜리 div 카드 그리드, CDP 기준선도 `different`).
- **폴백 품질**: `css`가 정확히 그 요소 하나로 풀리는 비율 100%(35페이지 전부), `xpath` 100%(shadow 안 5개는 xpath 없음 = null). 수정 전에는 shadow root 최상위 형제에서 `button:nth-of-type(1)`이 중첩 nav 안 button까지 잡아서 88.9%였다(이 수치는 그때 콘솔 확인값, 파일 없음). `:scope >`는 ShadowRoot에서 앵커가 안 되고(0개 매치) `:not(* *)`가 된다 [측정]. 외부 페이지의 css/xpath 유일성은 측정 안 함(로드 한도).

## 6. 골격 해시 / UI 상태 [측정]

| a | b | expect | obs skeleton equal | obs feature Jaccard | obs ui equal | obs verdict ok | CDP compare_states | CDP ok | differing parts |
|---|---|---|---|---|---|---|---|---|---|
| fx_products_20 | fx_products_5 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| fx_products_20 | fx_products_1 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| fx_cards_20 | fx_cards_5 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| fx_cards_20 | fx_cards_1 | equal | False | 0.7368 | True | False | different (main_collection) | False | main |
| axui_inbox_a | axui_inbox_b | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| axui_inbox_a | axui_inbox_c | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| axui_home_a | axui_home_b | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| axui_watch_a | axui_watch_b | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| axui_inbox_a | axui_inbox_checked | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| fx_modal_closed | fx_modal_open | differ | False | 0.7273 | False | True | different (overlay) | True | alertdialog:Cancel this order? |
| fx_modal_closed | fx_modal_native | differ | False | 0.0 | False | True | different (overlay) | True | banner, dialog:Cancel this order?, main |
| fx_modal_closed | fx_modal_popover | differ | False | 0.8889 | False | True | different (state) | True |  |
| axui_inbox_a | axui_inbox_modal | differ | False | 0.871 | False | True | different (overlay) | True | dialog:환경설정 |
| axui_inbox_a | axui_inbox_menu | differ | False | 0.931 | False | True | different (overlay) | True | banner |
| axui_inbox_a | axui_inbox_empty | differ | False | 0.8148 | True | True | different (main_collection) | True | main |
| axui_inbox_a | axui_sent | differ | True | 1.0 | False | True | different (state) | True |  |
| axshop_product | axshop_product_drawer | differ | False | 0.8846 | False | True | different (overlay) | True | dialog:Your cart |
| axshop_coll_all | axshop_coll_sale | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| sauce_home | sauce_home_2 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| sauce_coll_all | sauce_coll_2 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| sauce_product | sauce_product_2 | equal | False | 0.881 | True | False | different (state) | False | form |
| govuk_home | govuk_home_2 | equal | True | 1.0 | True | True | same (jaccard) | True |  |
| wiki_main | wiki_main_2 | equal | True | 1.0 | True | True | same (jaccard) | True |  |

- 관측기 판정 = `skeleton_hash` 같고 `ui` 같으면 same. CDP 판정 = AXIS `compare_states`. 23쌍 전부 두 판정이 같다.
- "기대와 다름" 2쌍은 기대치가 틀린 쪽: `fx_cards_1`(div 카드 그리드에 항목 1개 → 반복으로 볼 근거가 없음; list 마크업(`products_1`)이면 같게 나옴), `sauce_product` vs `sauce_product_2`(한쪽에만 옵션 select가 있는 폼 → 스키마 §3의 variant 경우).
- 폴더 이동(`inbox` vs `sent`)은 골격이 같고 `ui.current`(aria-current)로만 갈린다. 스키마 `UIState`에는 current가 없다 → §10.
- UI 상태 비교: overlays는 CDP(page.py)와 관측기가 dialog/alertdialog/menu에서 같다. 차이: 관측기는 popover(`:popover-open`)를 `popover:`로 잡고 page.py는 못 잡음(fx_modal_popover). page.py `selection`은 체크된 radio(wikipedia Appearance `radio:Light`)와 native select의 선택 option(`option:Featured`)까지 넣는데, 관측기 `selected`는 tab/treeitem/커스텀 listbox option만 넣는다.

## 7. 성능과 크기 [측정]

- all pages (n=50): CDP capture median 20.9 / max 685.9; observer in-page median 4.4 / max 55.9; observer wall (incl. JSON transfer) median 15.1 / max 278.6
- external (n=15): CDP capture median 50.7; observer in-page median 8.8; wall median 28.9
  - sauce_home: in-page {'total': 4.5, 'names': 1.4, 'visibility': 0.7, 'skeleton': 0.4} | nodes visited 127
  - sauce_home_2: in-page {'total': 4.4, 'names': 1, 'visibility': 0.6, 'skeleton': 0.4} | nodes visited 127
  - sauce_coll_all: in-page {'total': 4.4, 'names': 1.2, 'visibility': 0.7, 'skeleton': 0.3} | nodes visited 155
  - sauce_coll_2: in-page {'total': 4.3, 'names': 0.7, 'visibility': 1.3, 'skeleton': 0.4} | nodes visited 132
  - sauce_product: in-page {'total': 4.7, 'names': 1.1, 'visibility': 1.1, 'skeleton': 0.3} | nodes visited 155
  - sauce_product_2: in-page {'total': 4.2, 'names': 1, 'visibility': 0.6, 'skeleton': 0.4} | nodes visited 146
  - sauce_cart: in-page {'total': 4.5, 'names': 1.3, 'visibility': 0.5, 'skeleton': 0.4} | nodes visited 118
  - govuk_home: in-page {'total': 10, 'names': 1.6, 'visibility': 1.6, 'skeleton': 0.5} | nodes visited 581
  - govuk_home_2: in-page {'total': 9, 'names': 1.4, 'visibility': 1.7, 'skeleton': 0.5} | nodes visited 581
  - govuk_browse_driving: in-page {'total': 8.8, 'names': 1.7, 'visibility': 2.3, 'skeleton': 0.5} | nodes visited 440
  - govuk_renew_licence: in-page {'total': 9.2, 'names': 2.2, 'visibility': 1.7, 'skeleton': 0.6} | nodes visited 430
  - dmv_portal: in-page {'total': 36.6, 'names': 11.5, 'visibility': 4.3, 'skeleton': 0.7} | nodes visited 2217
  - wiki_main: in-page {'total': 45.4, 'names': 16.2, 'visibility': 6.4, 'skeleton': 0.7} | nodes visited 2358
  - wiki_main_2: in-page {'total': 43.2, 'names': 16.2, 'visibility': 5.4, 'skeleton': 1.3} | nodes visited 2358
  - wiki_article: in-page {'total': 55.9, 'names': 16, 'visibility': 12.6, 'skeleton': 2.2} | nodes visited 3843

- 관측기는 CDP보다 중앙값 기준 약 4.7배 빠르다(4.4 vs 20.9 ms). 최악 페이지(dmv)는 36.6 vs 685.9 ms. CDP 쪽은 OOPIF 세션과 aria-current용 `DOM.getDocument(pierce)`가 비싸다 [추론].
- 빌더에서는 page.evaluate 왕복(JSON 전송)이 페이지 내 시간보다 크다(wikipedia 문서 in-page 56 ms, wall 279 ms). 출력이 크기 때문: wikipedia 문서 811 KB(gzip 55 KB), dmv 521 KB(숨은 메가메뉴 617개). CDP raw AX는 각각 3,036 KB, 422 KB. 위젯은 전송이 없고, 서버로 보낼 때는 `includeHidden:false`나 필드 축소로 줄이면 된다 [추론].
- 관측기 시간은 headless Chromium 156 / Apple Silicon Mac 기준. 실사용 저사양 기기는 더 느릴 수 있다 [추론].

## 8. CDP 없이 도는지 (`test_inpage.py`, `results/inpage_test.json`) [측정]

1. 정적 검사(주석 제외): `chrome.*`, `chrome.debugger`, `fetch(`, `XMLHttpRequest`, `eval(`, `new Function`, 동적 `import(`, `WebSocket`, `sendBeacon`, `debugger`, `postMessage`, `localStorage`, `document.cookie`, `Accessibility.` 전부 0회.
2. 운영자 `<script>` 흉내: CDP 세션을 만들지 않고 `page.add_script_tag(path=observer.js)` → `window.axisObserve()`. 6페이지 전부 빌더 경로(`page.evaluate(파일)`)와 요소 key 목록·골격 해시가 완전히 같다.
3. **content script(격리 월드)**: Playwright `launch_persistent_context(channel="chromium", --load-extension=ext/)`로 실제 MV3 확장을 headless에서 띄움. `ext/manifest.json`이 `observer.js` + `cs.js`를 `document_idle`에 주입 → 결과를 `<html data-axis-cs>`에 기록. 6페이지 모두 실행됨(3.6~13 ms). 메인 월드에서 `typeof window.axisObserve === 'undefined'`, content script에서 페이지 전역 `pageMarker`가 `undefined` → 격리 확인. `chrome.debugger` 없음. 5/6 페이지에서 메인 월드 결과와 key·골격이 완전히 같다.
4. 나머지 1페이지(`hostile.html`)는 일부러 메인 월드에서 `Element.prototype.getAttribute`를 바꿔 `aria-label`에 `PATCHED`를 돌려준다. 메인 월드 관측기(= 운영자 `<script>` 모드)는 `page>main:PATCHED|button|PATCHED|0` 같은 키를 내고, 격리 월드는 정상(`page>main|button|Close|0`). → 운영자 스크립트 모드는 페이지가 DOM 프로토타입을 건드리면 오염된다. 대책은 관측기 로드 시점에 원본 메서드를 캡처하거나 빈 iframe realm에서 꺼내 쓰는 것 [추론, 미구현].

## 9. 알려진 사각지대

| 사각지대 | CDP | 관측기 | 비고 |
|---|---|---|---|
| closed shadow root 내부 | 봄 | 못 봄 → `closed_shadow_suspect` | 탐지는 휴리스틱(크기 있음 + open shadow 없음 + light DOM 없음). light DOM 자식이 있는 closed host는 못 잡음 [추론]. 운영자 스크립트가 다른 스크립트보다 먼저 로드되면 `attachShadow`를 감싸 closed root를 잡을 수 있음 [추론, 미구현] |
| 교차 출처 / sandbox iframe | 봄(OOPIF 세션) | 못 봄 → `cross_origin_iframe` + src | 확장은 `all_frames:true`로 그 프레임에도 content script를 넣을 수 있지만 프레임 간 합치기는 postMessage가 필요 [추론, 미구현] |
| UA shadow(date/time 입력 부품, 미디어 컨트롤) | 봄 | 못 봄 | 안내 단위로는 불필요 [추론] |
| 클릭 핸들러만 있는 div/span (role·tabindex 없음) | 못 봄 | 못 봄 (cursor:pointer 후보 개수만 `counts.pointer_only`) | 외부 15페이지 0건, 픽스처 1건. React식 사이트에서는 늘어날 것 [추론] |
| aria-owns 재배치 | 반영 | 무시 | 이번 페이지들에서는 차이 없음 |
| 페이지 프로토타입 몽키패치 | 무관 | 메인 월드면 오염 | §8 |
| 외부 사이트의 shadow DOM / iframe | - | 미검증 | 외부 15페이지에 open shadow DOM 0개, 같은 출처 iframe은 dmv 7개뿐(요소 차이 0). shadow·iframe 순회는 로컬 픽스처로만 검증됨 [측정] |
| Firefox/Safari | - | 미측정 | `checkVisibility()`(opacityProperty 옵션 포함), `:popover-open`, `dialog:modal` 지원 여부에 따라 visibility 플래그가 달라질 수 있다 [추론] |

## 10. 스키마 / page.py에서 바꿔야 할 것

스키마(`midterm/schema`):
1. **element_key의 출처를 관측기로**: `element_key = sha1(observer.key_src)[:12]`, `key_src = ctx|ARIA role(or clickable)|masked name|nth`. 지금 공식과 같은 문자열이라(99.9% 일치) 공식은 그대로 두고 "빌더는 관측기 출력에서 계산한다"만 명시 [측정 근거: §2].
2. **nth 정의를 문서에 못 박기**: "AX 포함(숨지 않은) 요소만, 같은 frame_path 안에서 composed tree(open shadow, slot 반영) 순서". 숨은 요소를 섞어 세면 메뉴 열림/닫힘에 따라 nth가 바뀐다 [추론].
3. **Locator에 `shadow_path: list[str]` 추가(L)**: shadow 안 요소의 css는 그 shadow root 기준이고 xpath는 없다(null). 지금 Locator에는 frame_path만 있다 [측정: fx_frames_shadow 5개].
4. **`ui.selected` 정의**: tab/treeitem/커스텀 listbox option의 aria-selected만. 체크된 radio·checkbox, native select 선택값은 넣지 말 것(폼 값 = 사용자 값 → state 폭발 + 프라이버시). aria-current는 `ui.current`를 새로 두거나 ui_key에서 뺄 것(URL이 이미 구분하는 경우가 대부분) [추론, 근거: §6의 page.py selection 차이].
5. **signature.skeleton_hash = 관측기 `hash16`**(16hex, sha1 아님). 빌더도 Python으로 다시 계산하지 말고 관측기 값을 그대로 저장해야 위젯과 같다. "공통 chrome 제외"는 관측기 `signature.parts`(landmark별 해시)에서 사이트 공통 parts를 빼고 다시 해시하는 규칙으로 정의 [추론]. features는 이미 8hex로 나온다.
6. Locator.name이 빈 요소가 외부 15페이지에서 41개(아이콘 링크 등). 지금 검증기는 "name 없으면 css/xpath 필수"인데 관측기는 항상 css를 낸다 → 그대로 통과 [측정].
7. 값 저장 금지는 관측기 레벨에서 이미 지켜진다(입력 value를 읽지 않음, `value_kind`만). ParamSlot.placeholder/options는 관측기 필드를 그대로 쓰면 된다.

AXIS `page.py`(이번 spike는 수정 안 함):
1. `elements()`의 `base = f"{ctx}|{n.role}|..."`는 Chromium role로 해시한다. 최종 실행에서 CDP role ≠ ARIA role인 요소: `DisclosureTriangle`(summary) 2, `Date` 1, `ColorWell` 1, `clickable` 1. **`textField`는 Chromium 156에서 한 번도 안 나왔다**(text input도 CDP가 `textbox`) [측정]. 그래도 `ARIA_ROLE.get(n.role, n.role)`로 바꾸는 게 맞고, `ARIA_ROLE`에 `Date/DateTime/InputTime → textbox`, `ColorWell → button`이 빠져 있다(관측기 규칙과 맞추려면 추가).
2. 관측기 하나로 가면 page.py의 역할은 "CDP raw → 요소/특징"에서 "관측기 JSON → states/actions"로 바뀐다. `collapse()`/`mark_collections()`/`features()`는 관측기 골격으로 대체하고, CDP 경로는 디버그·회귀 비교용으로만 남긴다 [추론].

## 11. 최환(빌더)에게: 다음 할 일

1. 빌더 관측을 `page.evaluate(open('observer.js').read(), {})` 하나로 바꾸기. 관측 1회 = `elements`, `ui`, `signature`, `blind_spots`. 키는 `sha1(key_src)[:12]`.
2. **replay/edge 검증의 locator 해석은 `page.evaluate("(l) => axisObserve.resolve(l)", locator)`** 로(위젯과 같은 코드). Playwright `get_by_role(exact=True)`는 Chromium 이름과 1.8% 어긋난다(sauce `SUBMIT`/`ADD TO CART`/`SOLD OUT …`, 로컬 shop 링크 안 img alt, `<summary>`, `input[type=color]`, contenteditable) [측정]. 클릭은 resolve가 준 index → `__axisObsNodes`나 css로 핸들을 얻어서.
3. 요소 필터: 키/nth/행동 후보 = `vis.ax_included`, 실제로 누를 수 있나(빌더 클릭 대상) = `vis.visible && !vis.covered`. 숨은 요소(`ax_included=false`)는 "먼저 펼쳐야 하는 행동" 후보로만.
4. state 판정: `ui`(overlays/expanded/selected) + `signature.skeleton_hash`. 같은 url_template에서 해시가 갈리면 variant(예: 옵션 있는 상품 vs 없는 상품, §6).
5. `blind_spots`가 비지 않은 페이지는 manifest notes나 state에 표시(교차 출처 결제 iframe 같은 곳에서 안내가 끊긴다).
6. 다음 측정(W2, 스키마 §12 열린 문제): 팀 대상 사이트 20페이지 + 클릭으로 연 메뉴/모달 상태에서 같은 `run_compare.py`를 돌리고, `results/<id>.json`의 disagreements를 보면 된다. React/Vue SPA 하나는 꼭 넣을 것(pointer-only 커스텀 위젯 비율 측정).
7. 위젯(이율원)과 합의할 것: 데모는 확장 content script(격리 월드) 권장, 운영자 `<script>` 모드는 프로토타입 오염 대책(§8) 후에.

## 12. 재현

```
# 1회 준비 (AXIS/.venv는 .gitignore에 이미 있음; git status 깨끗함 확인함)
/opt/homebrew/bin/python3.12 -m venv /Users/neuron.bot/gradproject/AXIS/.venv
/Users/neuron.bot/gradproject/AXIS/.venv/bin/pip install playwright      # 1.64.1 → ~/Library/Caches/ms-playwright/chromium-1248 재사용, 다운로드 없음

cd /Users/neuron.bot/gradproject/spike/observer
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY run_compare.py                       # 전체(외부 15로드, 1.5초 간격) → results/
$PY run_compare.py --local-only          # 로컬만(외부 0)
$PY run_compare.py --local-only --out results/local_after_fixes
$PY test_inpage.py                       # → results/inpage_test.json
python3 make_tables.py                   # → results/tables.md  (인자로 결과 디렉터리 지정 가능)
```
로컬 픽스처는 run_compare가 `http.server`(`python -m http.server`와 같은 SimpleHTTPRequestHandler)를 127.0.0.1 임의 포트로 띄워서 서빙하고, AXIS `tests/fixtures/shop_site.serve()`도 같이 띄운다. 외부 사이트는 로그인·폼 제출·클릭 없이 GET 로드만 했다.

---

## rev2 (2026-10-29, 이율원 결정 반영)

표기는 위와 같다(**[측정]** / **[추론]**). 외부 사이트 로드 0회(전부 로컬 픽스처). 빌더 담당이 이율원으로 바뀌어서(관측기·위젯도 담당) §11의 "최환에게"는 이제 빌더 담당(이율원)에게 하는 말로 읽으면 된다. 최환 담당은 이율원이 다시 정한다(스키마 §8 TODO).

### R1. observer.js 바뀐 것 (`axis-observer/0.2`)
1. **ui.selected 정의** (스키마 §3): tab + aria-selected=true, listbox/combobox 안 option + aria-selected=true만. treeitem 선택은 뺐다(rev1은 넣었음). 체크된 checkbox/radio, native select 선택값은 rev1부터 안 넣었다. aria-current는 `ui.current`.
2. **메인 월드 오염 방어**: (a) `observe()` 시작에 숨긴 same-origin about:blank iframe을 만들어 그 realm의 함수를 꺼내고 iframe은 바로 지운다(지운 뒤에도 꺼낸 함수는 동작, Chromium 156 [측정]). (b) 스냅샷마다 `integrity = {ok, clean_realm, realm{how, ms}, checked, polluted[], neutralized[], unprotected_polluted[], ms}`. `ok` = 깨끗한 realm을 거치지 않는 함수 중 오염된 것이 없음. `opts.cleanRealm=false`로 끌 수 있다.
3. **영역(region)**: 요소마다 `region`(랜드마크 경로 키, 스키마 §2.1). `signature.parts`를 **최상위 랜드마크 전체 해시 → 영역별로 겹치지 않는 해시**로 바꿨다(중첩 랜드마크는 자리표시 `role:name[R]`로만 바깥에 남음, 랜드마크 밖은 `page`). `signature.part_features` 추가(영역별로 따로 계산한 특징, 해시 공간이 `features`와 다름; 같은 모양의 형제 영역끼리 접히지 않음). 최상위 키 이름은 rev1과 같다. 숨은(display:none 등) 랜드마크는 `#hidden`, `#hidden2`로 따로 번호를 매겨 보이는 랜드마크 키를 밀지 않는다. skeleton_hash와 features는 rev1과 같은 공식(35페이지 전부 값이 같음, 아래 R2).
4. **`axisObserve.stability(snapshots, {threshold, volatileRatio})`**: 순수 함수. 요소별 `{key_src, frame_path, region, role, name_masked, seen, loads, stable, decision}`, 영역별 `{elements, unstable, ratio, volatile, part_hash_variants, slot}`. Python: `stability.py`(page.evaluate 래퍼 `stability_js`, 같은 규칙의 포팅 `stability_py`, `wait_for_quiet`, `observe_loads`, `compare_sig`).

### R2. 회귀 없음 확인 [측정]
`run_compare.py --local-only --out results/rev2_local` (35페이지, 외부 0) vs `results/local_after_fixes`:
- 집계표(`results/rev2_local/tables.md`)가 **글자 하나 안 다르고 같다**: ALL recall(id) 99.1 / precision 100.0 / role 99.9 / name exact 100.0 / within 100.0 / nth 100.0 / key 99.9 / unique w/o nth 62.8 / resolver hit 100.0 / PW agree 98.0(810).
- 페이지별: skeleton_hash 다른 페이지 0/35, features 0/35, ui 0/35. 골격 쌍 18개의 필드(skel_equal, feature Jaccard, ui_equal, obs_ok, CDP 판정) 차이 0. obs_ok 17/18, CDP ok 17/18(남은 1 = fx_cards_1, rev1과 같음).
- integrity: 35/35 `ok=true`, `clean_realm=true`, 오염 감지 0. realm 만들기 중앙값 1.4 ms.
- **비용**: 관측기 페이지 내 시간(같은 측정 방식) 중앙값 0.8 → 2.7 ms, 최대 2.5 → 9.2 ms. 별도 즉석 측정(같은 페이지 6회 호출, 첫 회 제외 중앙값; 스크립트는 저장 안 함): widgets 2.4 → 6.5 ms, products_20 1.7 → 5.0, axui home_b 1.6 → 4.0, `cleanRealm:false`면 2.8 / 1.9 / 1.7. 늘어난 몫 = iframe realm 생성(~1.3 ms, 빌더 page.evaluate는 매번, 위젯 `<script>`는 처음 한 번) + realm 경계를 넘는 호출. wikipedia 같은 큰 페이지(rev1 45-56 ms)에서는 재측정 안 했다(외부 로드 금지) — 비율대로면 2-3배 [추론].
- `test_inpage.py results/rev2_inpage_test.json`: 정적 검사 깨끗(금지 API 0), 운영자 `<script>` = 빌더 evaluate 6/6, 확장 content script(격리 월드) 실행 6/6, **격리 월드 = 메인 월드 6/6**(rev1은 5/6, hostile만 달랐음). 첫 호출 시간(cold) landmarks 6.2→14.8, widgets 10.8→20.0, frames_shadow 5.3→9.5, products_20 7.2→10.5, modal_native 3.9→6.7, hostile 2.5→6.4 ms.

### R3. 오염 방어 결과: 적대적 픽스처 [측정]
`hostile.html`(메인 월드에서 `Element.prototype.getAttribute`가 aria-label에 `PATCHED`를 돌려줌), 메인 월드(운영자 `<script>` = add_script_tag):
- **이름이 맞게 나온다**: `page>banner>navigation:Main|link|Home|0`, `page>main|button|Close|0`, `page>main|link|Link|0` (= 격리 월드 결과). rev1은 `page>main:PATCHED|button|PATCHED|0`.
- integrity: `ok=true`, `polluted=["Element.prototype.getAttribute (replaced)"]`, `neutralized`=같은 것, `unprotected_polluted=[]`. 즉 "오염을 감지했고, 관측기는 그 함수를 안 썼다".
- 같은 페이지에서 `cleanRealm:false`: 키가 다시 `PATCHED`, integrity `ok=false`, `unprotected_polluted=["Element.prototype.getAttribute (replaced)"]` → realm을 못 만드는 환경에서도 "조용히 틀림"이 아니라 감지된다.

**깨끗한 realm으로 보호하는 것 (정확한 목록)**: 게터 `Node.nodeType/parentNode/parentElement/firstChild/lastChild/nextSibling/textContent`, `Element.localName/shadowRoot/assignedSlot/previousElementSibling`, `CharacterData.data`, `ShadowRoot.host`; 메서드 `Element.getAttribute/hasAttribute/matches/closest/querySelector/querySelectorAll/getBoundingClientRect/getClientRects/checkVisibility`, `Node.getRootNode/contains`, `Document.querySelector/querySelectorAll/getElementById/elementFromPoint`, `DocumentFragment.querySelector/querySelectorAll/getElementById`, `ShadowRoot.elementFromPoint`, `HTMLSlotElement.assignedNodes/assignedElements`, `window.getComputedStyle` + `CSSStyleDeclaration.getPropertyValue`(display, visibility, text-transform, cursor, clip, clip-path, ::before/::after content); 문자열 `normalize/replace/trim/toLowerCase/split`(이름·마스킹·role 파싱 경로), 그 정규식들.

**(a)가 안 되는 부분 (정확히)**: 
- JS 내장: `Array.prototype.*`(map/forEach/filter/join/push/concat/slice), `Object.assign/keys`, `Set`, `WeakMap`, `Math.imul`(hash16), `String.prototype.charCodeAt/slice/indexOf`(hash16, 일부 경로), 정규식 리터럴의 `test/exec`, `Number.prototype.toFixed`, `performance.now`. 전부 고치려면 관측기 전체를 다른 realm에서 돌려야 하는데, 그러려면 그 iframe에 소스를 넣어야 하고(eval/inline script → CSP와 정적 검사 원칙에 걸림) 운영자 `<script src>`에서는 자기 소스 텍스트도 없다. 그래서 무결성 검사로 감지만 한다(`Array.*`, `Object.assign/keys`, `Math.imul`, `Set/WeakMap`, `RegExp.test/exec`, `Function.toString/call/apply`가 검사 목록에 있음).
- 요소 IDL 속성: `.value .type .checked .indeterminate .selected .multiple .size .open .required .href .src .id .labels .selectedOptions .options .caption .control .isContentEditable .inert .contentDocument .clientLeft/.clientTop .ownerDocument .defaultView`, `window.innerWidth/innerHeight/scrollX/scrollY`, `location`, `document.title`. 인터페이스마다 게터가 따로 있어서 이번에는 안 바꿨다. 일부(`value/checked/labels/selectedOptions/options/href/contentDocument/isContentEditable/inert/id/ownerDocument`)는 검사 목록에 있다.
- 부트스트랩: iframe을 만드는 `document.createElement / appendChild / style / contentWindow`는 페이지 realm 것이다. 페이지가 자기 window/realm을 그대로 돌려주는 순진한 가짜는 `W === window`, `W.Element === Element`, 꺼낸 getAttribute의 native 여부로 걸러져 `clean_realm=false`가 된다. 하지만 `contentWindow` 게터를 바꿔 native처럼 보이는 toString을 가진 객체를 만들어 주면 **못 걸러내고 `clean_realm=true`로 보고된다**(코드 리뷰 지적, 미측정). CSP `frame-src`가 about:blank를 막는 경우도 안 쟀다.
- 검사의 한계: Proxy로 감싼 native, `.bind()`한 함수는 toString이 `[native code]`라 감지 못 한다. 인스턴스 수준 가림은 document / documentElement / body만 본다.

### R4. volatile 피드 [측정, `test_volatile.py` → `results/rev2_volatile/volatile_test.json`, 최종 실행 기준]
픽스처 `fixtures/volatile_feed.html`: 헤더(포털 링크, nav 3, 검색 form), main(h1, `region "Recommended for you"` = 무작위 상품 4-7개(30개 중, 순서·가격 무작위, 40% 확률로 `Sponsored` h3, 50% 확률로 `Add <이름> to cart` 버튼) + 고정 "See all recommendations", `region "Shortcuts"` 고정 3링크), footer 2링크. 5번 새로 로드, 매번 `wait_for_quiet`(500 ms 무변이, 측정값 501-549 ms, 변이 0).
- **(i) 순진한 키**: 로드별 피드 항목 수 [7, 5, 4, 5, 4]. 로드 쌍 10개의 피드 영역 key_src Jaccard 0.0588–0.2857, 피드 밖 key_src Jaccard 전부 1.0.
- **(ii) stability 필터**(threshold 0.8, volatileRatio 0.5): 서로 다른 요소 40개 → concrete 12 / collapse 17 / drop 11. concrete 12개 = 헤더·검색·nav·shortcuts·footer 11개 + 피드 안 고정 링크 "See all recommendations" 1개. 피드 영역: 요소 29, 불안정 28, 비율 0.9655 → **volatile**, 슬롯 role=link(17개 접힘), `Add … to cart` 버튼 11개는 drop(영역당 슬롯 하나 규칙). 다른 영역 불안정 0. `volatile_regions = ["main>region:Recommended for you"]`. JS 결과 = Python 포팅 결과(비율 반올림 오차 허용 1e-4, 그 밖은 완전 일치).
- **(iii) 골격**: skeleton_hash가 5번 로드 모두 다름(5종), 피드 part 해시도 5종, **피드 밖 parts 7개(page, banner, banner>navigation:Main, banner>search, main, main>region:Shortcuts, contentinfo)는 5번 모두 같음**.
- **(iv) where_am_i식 비교**(로드 0 vs 1-4): volatile 무시 → 4/4 `same`(by parts, Jaccard 1.0). 무시 안 함 → 4/4 differing_parts=[피드]인데 특징 Jaccard는 4/4 1.0 → 판정 4/4 `same`(by jaccard). 스키마 `models.compare_signatures`로 같은 스냅샷을 다시 비교해도 판정·점수가 같다(schema venv 서브프로세스).
  - 해석: 관측기 특징은 목록 안 항목의 이름·개수를 원래 무시하므로, 이름·가격·순서만 바뀌는 피드는 volatile을 안 빼도 Jaccard가 안 떨어진다. volatile을 빼는 효과는 "다른 영역 parts가 정확히 같다(=확실한 same)"로 나타난다. **"무시 안 하면 Jaccard가 낮다"는 이 픽스처의 최종 실행에서는 성립하지 않았다(4쌍 모두 1.0)**. 앞선 실행 한 번에서는 4쌍 중 1쌍이 0.96이었다(그 결과 파일은 덮어써서 없음).
  - 카드 종류까지 바뀌는 `?mixed=1`(상품/영상/투표 카드): 무시 → 4/4 `same` by parts; 무시 안 함 → Jaccard **0.7576(uncertain)**, 1.0, 1.0, 0.9394. 무작위라 실행마다 다르다.
- **nth 구멍** [측정]: `?samename=1`(항목마다 같은 이름 `Save` 버튼, 로드별 항목 [7, 7, 4, 6, 4]): `Save` nth 0-3은 seen 5/5 → **concrete로 남음**, nth 4·5(3/5)·6(2/5)은 drop. `?mixed=1`에서도 영상 카드의 `Play video|0`, `Play video|1`이 concrete로 남았다. 반복 이름 요소는 nth가 로드마다 다시 매겨져 "안정"으로 보인다 → 스키마 §2.2 알려진 구멍, 보조 규칙 필요(미구현).
- wait_for_quiet: 5번 모두 501–521 ms, DOM 변이 0(정적 픽스처라 당연).

### R5. ui.selected 확인 [측정, `test_ui_selected.py` → `results/rev2_ui_selected.json`]
인라인 페이지(탭, listbox option, treeitem, aria-current page/step, 체크된 checkbox, radio, native select, listbox 밖 option): `selected = ["option:Large", "tab:Reviews"]`, `current = ["link:Inbox", "link:Payment"]`. checkbox 해제·radio 변경·select 변경 뒤 ui가 그대로(3/3 통과). 부수 관찰: 화면에 늘 펼쳐진 인라인 listbox가 `overlays`에 `listbox:Size`로 들어간다(rev1부터, page.py OVERLAY 규칙을 따른 것). 인라인 listbox가 있는 화면은 늘 overlay가 있는 것으로 보이니 정의를 다시 볼 필요가 있다 [추론].

### R6. AXIS page.py 패치
`midterm/patches/page_py_aria_role.patch` (AXIS 사본 `spike/axis-patched`에서 작성, AXIS 원본은 안 건드림): `elements()`의 키를 `ARIA_ROLE.get(n.role, n.role)`로 만들고 `ARIA_ROLE`에 `Date/DateTime/InputTime → textbox`, `ColorWell → button` 추가. AXIS 테스트(사본에서 AXIS .venv로): `tests.test_pipeline` 27/27, `tests.test_ui_states` 10/10 (원본 HEAD도 같은 27/27, 10/10). widgets 픽스처에서 Chromium 내부 role 요소 4개: 패치 전에는 DisclosureTriangle 2개는 키가 CDP role로(locator.role은 button), Date·ColorWell은 키와 locator.role 둘 다 내부 role 그대로였고, 패치 후 4개 모두 키와 locator.role이 ARIA role(button, button, textbox, button). 원본 HEAD 깨끗한 사본에 `git apply --check` 통과.

### R8. 코드 리뷰(독립 리뷰어)에서 나와 고친 것 [측정, `test_rev2_edges.py` → `results/rev2_edges.json`, 4/4 통과; 고치기 전 관측기는 4/4 실패]
1. SVG 안 `<slot>`(HTMLSlotElement가 아님)에서 `observe()` 전체가 예외 → try/catch로 rev1처럼 빈 목록.
2. `part_features`가 같은 모양의 형제 영역끼리 접혀 두 번째 영역 특징이 없어지고 첫 영역 경로가 `region*`로 바뀌던 문제 → 영역별 특징을 별도 패스로 계산(영역 노드는 접지 않음). 이 때문에 `part_features` 해시는 `features`와 다른 공간이 됐고, 스키마 비교는 두 쪽 다 `part_features`가 있을 때만 그걸 쓴다(한쪽이 옛 지도면 양쪽 다 전체 `features`).
3. `inspect()`가 떨어진(detached) 서브트리에서 예외 → rev1처럼 ownerDocument에서 id 찾기(결과도 rev1과 같음).
4. 숨은 중복 랜드마크가 보이는 랜드마크를 `#2`로 밀던 문제 → 숨은 쪽은 `#hidden` 번호.
5. JS `toFixed(4)`(반올림 half-up)와 Python `round`(half-even) 차이 → Python도 half-up.
위 수정 뒤 R2-R5 전부 다시 돌렸고 위 숫자는 수정 뒤 값이다(집계표 여전히 local_after_fixes와 동일, 페이지별 차이 0).

### R7. 재현
```
cd /Users/neuron.bot/gradproject/spike/observer
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY run_compare.py --local-only --out results/rev2_local && python3 make_tables.py results/rev2_local
$PY test_inpage.py results/rev2_inpage_test.json
$PY test_volatile.py          # → results/rev2_volatile/
$PY test_ui_selected.py       # → results/rev2_ui_selected.json
$PY test_rev2_edges.py        # → results/rev2_edges.json
```
