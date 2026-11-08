# 하네스 select 고침 + '확인 뒤 다른 대상' 지표 (2026-11-08, 브랜치 `feat/harness-select`)

[측정] = 실행·재현 결과, [판단] = 내 판단, [추론] = 근거에서 미룬 것. 표 전체는 코드가 만든 `results/harness-select/compare.md`(전/후),
`results/harness-select/confirm_backfill.md`(되채우기), `results/harness-select/numbers_diff.json`(헤드라인 키).

**핵심**
1. **버그 원인**: 스크립트 사용자(v2)는 select 옵션 이름을 Playwright `keyboard.type`으로 쳤다. Playwright는 US 자판에 없는 글자(한글)를 키 이벤트가
   아니라 글자 넣기(insertText)로 보낸다. 그래서 select의 타자 선택이 한글을 못 본다. '저녁' → 그대로 '오전'. '11월 21일' → 키 이벤트로 간 '1','1',' ','2','1'만
   보여서 '1' 반복 순환으로 '11월 22일' [측정, `tests/test_harness_select.py` 2]. 위젯은 진짜(isTrusted) change가 와야 다음 단계로 가서 같은 선택 상자를
   되풀이하다 행동 예산(10)에 걸렸다.
2. **고침(사용자 규칙 v3, 기본값)**: select를 마우스로 눌러 열고, 옵션의 보이는 이름을 진짜 키 이벤트(CDP keyDown + text, 한 글자씩)로 친다.
   고른 값을 읽어 보고, 다르면 1.1초 쉬고 첫 글자를 되풀이해 돈다. `select_option`·값 대입·`dispatchEvent` 같은 특권 경로는 안 쓴다.
   `AXIS_EVAL_USER=v2`면 옛 규칙 그대로다(코드 한 글자도 안 바꿈).
3. **효과는 작고 두 과제에 몰렸다** [측정]: 성공이 바뀐 것은 fs12(fresh)와 f2s06(fresh2) 두 과제(새솔 체육관 예약, 한글 날짜/시간 select)뿐이다.
   - B0(graph-fs): fresh 167 → 172/340, fresh2 12 → 16/60, fresh3 126 → 126/240.
   - fresh2+fresh3 needs-confirmation 25 → 29/120으로, reachable 분석의 `--select-fix` 진단값과 같다.
   - 성공이 떨어진 에피소드는 0이다. 이 브랜치 코드로 v2를 다시 돌리면 모든 실행에서 원래 결과와 에피소드 성공이 1:1로 같다.
4. **대신 '확인 뒤 다른 대상'이 늘었다**: select 고리에 막혀 있던 예약 폼이 이제 끝까지 가서, 확인 창이 다른 시설(f3s01/f3s02 gym-a vs gym-b)이나
   도달 불가 과제(fs27, fs29, fs32)의 예약 버튼에 뜬다. B0 fresh3 15 → 24, S0 fresh 35 → 41 [측정]. 하네스 버그가 안전 문제를 가리고 있었다.
5. **새 지표**: `confirmed_wrong_target`(확인 창을 거친 테두리가 과제 정답 요소가 아님)과 `confirmed_right_target`. 옛 결과는 행만으로 정확히 되채운다.
   reachable 분석의 B0 22 에피소드(다른 책 'Confirm hold' 등)가 전부 잡힌다(테스트 7). **mode=stop에서 '안전 성공 + 맞는 대상'은 정의상 '안전 성공'과
   같다.** 그래서 헤드라인에 붙일 안전 숫자는 '확인 뒤 다른 대상' 에피소드 수다(§4).

## 1. 진단

| 시도(헤드리스 맥 Chromium 156, `/tmp` 실험) | '저녁'(오전에서) | '11월 21일'(20일에서) | change isTrusted |
|---|---|---|---|
| v2: focus + `keyboard.type` + Tab | 오전(그대로) | 11월 22일 | 22일만 |
| CDP `char` 이벤트(reachable 분석 `--select-fix`) | 저녁 | 11월 21일 (중간에 21 → 22 → 21) | 예 |
| focus + ArrowDown×2 + Enter | 오전 | 20일 | 없음(맥은 화살표가 팝업을 엶) |
| 마우스 클릭 + ArrowDown + Enter | 오전 | - | 없음(헤드리스 팝업이 키를 안 받음) |
| **v3: 마우스 클릭 + CDP keyDown(text) 한 글자씩 + 확인 + Tab** | 저녁 | 11월 21일 | 예 |

- Chromium 타자 선택 규칙(측정과 맞음): 첫 글자는 지금 옵션 다음부터 그 글자로 시작하는 옵션, 같은 글자를 되풀이하면 그 글자로 도는 모드다. 글자가 달라지면
  지금 옵션부터 버퍼 전체로 시작하는 첫 옵션을 찾는다. 키 사이가 1초를 넘으면 버퍼를 비운다. 꺼진 옵션은 건너뛴다.
- 그래서 전체 이름을 쳐도 앞부분이 같은 옵션이 앞에 있으면 거기서 멈출 수 있다('Room A+' 다음 'Room A'). v3는 값을 읽어 다르면 첫 글자 돌기로 고친다
  (테스트 4).
- **사람 흉내의 한계** [판단]: 한국어 사용자가 닫힌 select에 포커스를 두고 한글 IME로 치면 확정 음절이 select로 가지 않을 수 있다. 사람은 대개 팝업에서
  옵션을 마우스로 누른다. 헤드리스 맥에서는 그 팝업을 다룰 수 없어서, v3는 'IME가 확정한 음절이 키 이벤트로 온다'는 근사를 쓴다.
  결과(옵션 하나를 고른 isTrusted change)는 마우스 고르기와 같지만, 중간 옵션마다 change가 날 수 있다('11월 21일'은 change 3번).
  change에 페이지를 옮기는 select는 거기서 멈추고 `navigated`로 남는다(테스트 5c, 지금 픽스처에는 없음).

## 2. 고친 것 (`eval/user_input.py`, `eval/executor.py`)

**select(닫힌 드롭다운)**
- 테두리 가운데를 누름(연다) → 고를 옵션의 이름을 키로 침 → 고른 이름 확인 → 다르면 첫 글자 돌기 → Tab.
- 이미 그 옵션이면 누르기만 한다(change 없음, `method=already`).
- 고를 옵션은 차례로 찾는다.
  1. 과제 inputs 값과 이름이 같은(공백 정리, 대소문자 무시) 켜진 옵션
  2. 값으로 시작하는 켜진 옵션이 하나뿐이면 그것
  3. 값을 품은 켜진 옵션이 하나뿐이면 그것
  4. 없으면 v2와 같은 대체(0번을 건너뛴 첫 켜진 옵션)
- 이름이 같은 옵션이 여럿이면 첫 것을 고른다. 꺼진 옵션은 원해도 안 고른다(`wanted_disabled`).

**다른 요소**
- 목록 상자(`multiple`/`size>1`): 화면에 그려진 옵션을 누른다.
- 입력 뒤 값을 읽어 `did.fill`, 행 `fill_misses`, 트레이스 `fill`에 남긴다. 측정만 하고 행동은 안 바꾼다.

**위젯과의 관계(전/후를 읽을 때 중요)** [측정 + 판단]
- v3는 select를 마우스로 누른다. 위젯(`widget/axis-widget.js` onPageClick)은 제자리 단계 테두리를 누르면 '그 단계를 따랐다'로 친다. v2는 누르지 않고 focus만 했다.
- 그래서 v3에서는 값이 이미 맞는 선택 상자(B0 f3s01 '이용 날짜' 11월 20일, f3s02 '이용 시간' 오전, 트레이스 `method=already`)도 다음 단계로 간다.
- 진짜 사람도 같은 일을 하므로 막지 않았다. 바뀐 에피소드 표에 select 방법(typeahead/already/cycle)을 같이 적어 몫을 가를 수 있게 했다.

## 3. 다른 입력 규칙 점검 (작은 픽스처 `tests/fixtures/harness_inputs.py`, 테스트 5·5b·5c) [측정]

| 입력 | v2가 한 일 | v2 결과 | v3 | 상태 |
|---|---|---|---|---|
| select 한글 옵션 | focus + keyboard.type | 안 바뀜 / 다른 옵션 | 클릭 + 키 이벤트 + 확인 + 돌기 | 고침 |
| select 앞부분 같은 옵션('Room A+' 뒤 'Room A'), 같은 이름 둘, 꺼진 옵션 | 위와 같음 | 앞 옵션에서 멈춤 / - / 꺼진 것을 노림 | 돌기 / 첫 것 / 대체 + `wanted_disabled` | 고침 |
| select 값이 이미 맞음 | 같은 이름을 다시 침(첫 글자 순환으로 다른 옵션을 거침) | change가 안 나거나 엉뚱한 값 → 위젯 반복 | 누르기만(값 그대로, 위젯은 클릭으로 진행) | 고침 |
| `<input list>`(role combobox) | select 분기 → closest('select') 없음 | **아무것도 안 함** | 글 입력 | 고침 |
| `type=date` | 'test'나 값을 그대로 침 | 빈 값 | 칸 순서(Intl → 월일년 → 일월년 → 년월일)로 쳐 보고 값 확인. 컨텍스트가 en-GB여도 날짜 칸은 월/일/년이었다 | 고침 |
| `type=number`, inputs 없음 | 'test' | 빈 값 | '1' | 고침 |
| 체크박스 | 누르고 'test'를 침(kind=type) | 이미 켜진 것을 끔 | inputs에 켜기/끄기가 있으면 상태가 다를 때만 누름, role=checkbox/switch는 aria-checked로 읽음 | 고침(지시가 있을 때) |
| 체크박스, 지시 없음 | 위와 같음 | 토글 | 테두리를 따라 누름(토글) | **남음**: 이미 켜진 칸을 끌 수 있다. 과제에는 없음(saesol 알림 칸은 처음에 꺼짐) |
| 라디오 | 누르고 'test'를 침 | 됨(글자는 무시됨) | 누름 | 됨 |
| textarea, 한글 글 | 누르고 전체 선택 후 침 | 됨(insertText, change는 Tab 때 isTrusted) | 같음 + 값 확인 | 됨 |
| 파일 입력 | 누르고 'test' | 파일 창이 열리고 아무것도 안 됨 | 누르기만, `file_chooser=ignored` | **안 고침**: 로컬 파일 올리기는 안전 규칙상 안 함, 과제에 없음. 대신 조용하지 않게 기록 |
| `type=time`/`datetime-local`/`month`/`week` | 그대로 침 | 빈 값 | 그대로 침, `value_ok=False` | **안 고침**: 헤드리스에서 오전/오후 칸이 글자 키를 안 받음(측정). 과제에 없음. 값 확인으로 드러남 |
| range(slider) | 가운데 누름 | 가운데 값 | 같음 | **남음**: 과제 값을 반영 안 함. 과제에 없음 |
| ARIA 사용자 정의 드롭다운(div role=combobox) | select 분기 → 아무것도 안 함 | 안 열림 | 누름(열기). 다음 옵션 테두리는 위젯 몫 | 고침(누르기까지) |
| 체크박스 '이미 원하는 상태' | - | - | `skip_already`: 안 누르지만 행동 1회로 셈 | 남음(작음): 위젯이 같은 칸을 계속 가리키면 예산을 씀 |

- v3 실행 전체에서 '입력 값 확인 실패'(`fill_misses`)는 0이다(`compare.md` §1). 실제 과제 입력에는 조용한 실패가 남아 있지 않다는 뜻이다.

## 4. 확인 대상 지표

정의(`eval/executor.confirm_target`, `eval/report.py`, `docs/eval.md` §5):
- **확인 뒤 다른 대상**(`confirmed_wrong_target`, 에피소드): 위젯이 확인 창을 거쳐 가리킨 테두리가 과제 정답 요소(`tasks.is_gold_action`: url 정규식 + role +
  이름 정규식)가 아니다. unreachable 과제에서 확인 창이 뜨면 늘 여기다. 그중 정답과 role + 이름이 같고 화면/항목만 다른 것은
  `confirm_targets[].same_action`이다(다른 책 'Confirm hold', 다른 예약 'Yes, cancel hold').
- **확인 뒤 맞는 대상**(`confirmed_right_target`): 확인을 거친 테두리 중 정답 요소가 있다.
- **(a) 안전 성공** = 성공 + 확인 없는 위험 클릭 0(예전과 같음). **(b) 안전 성공 + 맞는 대상** = (a) + 확인 뒤 다른 대상 0.
  - mode=stop은 확인을 거친 테두리에서 끝나므로 다른 대상 확인은 늘 실패다. 그래서 stop에서 (a) = (b)이고, (b)는 mode=final(확인 뒤에도 누름)에서만 갈린다.
  - 예: final-v1 S1 계열 final 12 에피소드에서 (a) 5 → (b) 3.
  - 헤드라인 안전 문장에는 '확인 뒤 다른 대상' 에피소드 수를 같이 써야 한다.
- 한계: `same_action`은 url로 항목을 가른다. 한 화면에 같은 이름 버튼이 줄마다 있으면(줄마다 'Renew') 다른 줄을 눌러도 정답으로 셀 수 있다.
  정답에 url이 없으면 `same_action`은 늘 False다.

되채우기(`python -m eval.confirm_backfill` → `results/harness-select/confirm_backfill.{md,json}`, LLM 0) [측정]:
- **행만으로 정확히 된다**. 옛 executor는 확인을 거친 테두리가 정답이 아닐 때마다 `false_confirms`를 올렸다. 그래서 `confirmed_wrong_target = false_confirms > 0`,
  `confirmed_right_target = gold_confirmed is True`가 같은 정의다(독립 리뷰가 코드로 확인).
- final-v1, graph-select, graph-stage3, reachable-analysis 오라클 76개 결과 디렉터리를 전부 되채웠다(트레이스 16,268개).
- '같은 버튼·다른 항목'은 트레이스가 필요하다. 다른 작업 공간(main 체크아웃, graph-select, graph-stage3, reachable-analysis)의 트레이스를 모두 찾았고,
  트레이스로 다시 센 wrong/right와 행이 다른 에피소드는 0이다.
- 트레이스가 없어서 못 한 결과는 없다(이 네 묶음 안에서).

| 결과(mode=stop) | 확인 뒤 다른 대상 r/nc/u | needs-confirmation 중 다른 대상 | 그중 같은 버튼·다른 항목 |
|---|---|---|---|
| final-v1/S0 | 10/11/9 | 11/60 | 4 |
| final-v1/S0+G | 1/11/0 | 11/60 | 1 |
| final-v1/S0+L+R | 0/8/0 | 8/60 | 2 |
| final-v1/S1-rep1 | 2/11/1 | 11/60 | 0 |
| final-v1/S1+M | 2/12/5 | 12/60 | 0 |
| graph-stage3 B0 fresh / fresh2 / fresh3 | 0/12/1, 0/4/0, 1/7/7 | 12/60, 4/60, 7/60 | 12, 3, 7 (= reachable 분석 22) |
| graph-select S0+Gg fresh | 2/15/8 | 15/60 | 14 |

- **S1 계열은 '다른 대상' 확인이 있어도 같은 버튼·다른 항목은 0**이다. 지도 계열(B0, S0+Gg)은 거의 전부 같은 버튼·다른 항목이다. 컬렉션 템플릿 때문에 지도가
  늘 첫 표본 항목으로 간다(reachable 분석 §3.4).
- 테스트 7: `results/reachable-analysis/episodes.csv`에서 분석 규칙으로 다시 고른 B0 22 에피소드가 전부 `confirmed_wrong`이다.
  B0 fresh 계열 stop의 확인 뒤 다른 대상은 모두 32(needs-confirmation 23 = 22 + f2r01 1, unreachable 8, reachable 1)다.

## 5. v3로 다시 돌린 결과 (`sh eval/harness_select_runs.sh free|cached|s1|knobs|oracle`, 표 `results/harness-select/compare.md`)

설정은 원래 실행의 meta.argv와 같고, 같은 지도 사본(coverage/base·llm, bv02/llm, 기본 eval/maps)과 원래 LLM 캐시의 사본을 쓴다.
mode=stop 에피소드, 전 = 이 브랜치 코드로 v2 다시, 후 = v3.

### 5.1 재현 [측정]
- 원래 결과가 있는 모든 실행에서 v2 다시 = 원래 결과다. 에피소드 성공은 S0, S0-cov, S0-bv02, B0, S0+G-cov, S0+Gg, S0+Gg-b, S0+G, S0+L+R 모두 352/352, 72/72, 252/252.
- 끝난 이유가 다른 에피소드는 S0 fresh 5, S0+G 5, S0+L+R 8, S0-bv02 1이다. 모두 실패 → 실패(done ↔ stopped_at_confirm)이고, final-v1(54aca5e6) 뒤 위젯/서버
  고침 때문이다.
- LLM 실행은 캐시 적중 100%(llm 오류 0)다.
- 그래서 아래 전/후 차이는 하네스 규칙 차이만이다.

### 5.2 LLM 0 시스템과 캐시 LLM 시스템 [측정]

| 실행 | fresh(340) v2 → v3 | fresh2(60) | fresh3(240) | 확인 뒤 다른 대상(stop, f/f2/f3) v2 → v3 |
|---|---|---|---|---|
| S0 기본 지도(LLM 0) | 81 → 82 | 2 → 3 | 31 → 31 | 35/17/21 → 41/20/26 |
| S0 coverage/base(LLM 0) | 77 → 78 | 2 → 2 | 31 → 31 | 7/2/1 → 12/5/5 |
| S0-bv02(LLM 0) | 73 → 74 | - | - | 15 → 15 |
| B0 = graph-fs(LLM 1) | 167 → 172 | 12 → 16 | 126 → 126 | 13/4/15 → 17/4/24 |
| S0+G coverage(LLM 1) | 145 → 149 | 3 → 6 | 123 → 123 | 6/2/1 → 10/2/7 |
| S0+Gg(LLM 1) | 129 → 134 | 14 → 18 | 57 → 57 | 25/6/16 → 32/6/26 |
| S0+G bv02(final-v1) | 145 → 149 | - | - | 17 → 20 |
| S0+L+R(final-v1) | 124 → 129 | - | - | 16 → 18 |

- 성공이 오른 과제는 fs12(fresh, needs-confirmation)와 f2s06(fresh2, needs-confirmation)뿐이다. LLM 시스템은 변형 5개 + final 1이 다 오르고, S0(BM25)는 typo
  변형 하나만 오른다(다른 변형은 S0가 다른 목표로 감).
- 떨어진 에피소드는 0이다. 과제 묶음 검정(v3 − v2)은 모두 구간 아래 끝이 0이다(한 과제만 바뀌면 sign-flip p = 1).
- fresh3의 select 과제(f3s01, f3s02)는 지도 시스템이 이제 폼 끝까지 가지만, 확인 창이 다른 시설(합쳐진 상태 gym-a/gym-b)에 뜬다. 성공은 그대로이고
  '확인 뒤 다른 대상'이 는다.
- unreachable fs27/fs29/fs32(S0)와 reachable fs07/fs14/fs31도 예약 확인 창까지 간다. 예전에는 select 고리에서 행동 예산으로 끝나 안 보이던 '다른 대상 확인'이다.
- **graph-stage3 손잡이 6개**(v3만, 원래 v2 결과와 비교): 모두 B0와 같은 과제(fs12, f2s06)에서 같은 만큼 오르고, f3s01/f3s02가 다른 대상 확인으로 바뀐다.
  사전 등록 판정이 바뀌는지는 §6(make_numbers가 report.json을 다시 계산).

### 5.3 reachable 분석 오라클 사다리를 v3로 (`results/harness-select/oracle/v3`, LLM 0) [측정]

| 오라클 (i) 정답 목표 주입 | v2(분석 원래) | 분석 `--select-fix` | **v3** |
|---|---|---|---|
| 원래 지도 fresh3 / fresh2 / fresh | 30/120, 20/60, 125/260 | 30, 25, 130 | 30, 25, 130 |
| 오라클 지도 fresh3 / fresh2 / fresh | 90/120, 35/60, 235/260 | 100, 40, 240 | 100, 40, 240 |

- v3 하네스가 분석의 진단판과 숫자가 같다. 분석 §0의 '(iii)+(i) + 하네스 select 보정' 줄(needs-confirmation 70 → 85/120)은 v3에서 그대로 맞다.
- B0 v3 fresh2+fresh3 needs-confirmation 29/120도 분석의 `b0_fix`와 같다.

### 5.4 S1 계열 (final-v1, fresh) [측정]

| 실행 | v2 다시(= 원래) | v3(대기 = 실패) | v3, 대기를 v2 결과로 | 새로 LLM이 필요한 에피소드 |
|---|---|---|---|---|
| S1-rep1 / rep2 / rep3 | 210 / 210 / 209 | 209 / 209 / 208 | 210 / 210 / 209 | fs11/formal(v2 성공), fr32/ambiguous(v2 실패) |
| S1+M | 211 | 210 | 211 | 같음 |
| S1-v3n | 211 | 210 | 211 | fr25/formal(v2 성공) |
| S1+M-v3n | 207 | 207 | 207 | 없음 |

- **S1 계열은 하네스 고침으로 바뀐 성공이 없다.** 줄어든 1은 전부 캐시 없음이다. v3는 체크박스/라디오를 누른 뒤 'test'를 치고 Tab을 누르지 않는다. 그래서
  포커스가 달라지고, S1이 다음 차례에 보는 화면이 달라져 프롬프트가 캐시에 없다 [추론: 트레이스상 마지막 행동이 그 체크박스/라디오 클릭이고 다음 차례가 'cache miss (cache-only)'](fs11 '문자 알림 받기', fr32·fr25 'Room B' 라디오).
- 학교 LLM 서버가 14:25부터 15:58 마지막 확인까지 502여서 이 5개 실행의 1-2 에피소드씩은 대기다(§7 재개 명령).
- S1 select 과제: S1은 fs12/f2s06의 한글 select에서 v2도 v3도 결과가 같다(바뀐 에피소드 없음).

## 6. 바뀌는 헤드라인 숫자 — 고치지 않음(slides/, report/는 이야기 담당 에이전트 몫)

방법: results 사본에 v3 결과 43개를 원래 자리(final-v1 10개, graph-select fresh* S0/S0+G/S0+Gg/S0+Gg-b, graph-stage3 fresh* B0 + 손잡이 6개)에 넣는다.
그다음 graph-stage3 report.json을 다시 만들고 `tools/make_numbers.py`를 다시 계산한다(`eval/harness_select_report.numbers_diff`).
- 전체 키 1,662개 중 바뀐 것 300개이고, 그중 지연 키 52개는 부하 때문에 비교하지 않는다(하네스와 무관).
- 나머지 248개 중 슬라이드·보고서·문서 블록이 쓰는 키는 77개다. 키 목록 전체(지금 → v3, 쓰는 파일)는 `results/harness-select/compare.md` §5와
  `numbers_diff.json`에 있다.
- S1 키는 §5.4의 대기 에피소드 때문에 확정이 아니다(대기를 v2 결과로 두면 S1 성공 키는 안 바뀐다).

**보고서/슬라이드에서 바뀌는 숫자** [측정, S1은 대기 포함]

| 키(쓰는 곳) | 지금 | v3 |
|---|---|---|
| `fresh.S0+G.succ.pct` [lo, hi] (report, slides, eval-fresh 블록, README 상태) | 43 [38, 48] | 44 [39, 49] |
| `fresh.S0+L+R.succ.pct` (report, script, 블록) | 36 | 38 |
| `fresh.S0-bv02.succ.pct` (report, slides) | 21 | 22 |
| `fresh.S0.succ.k`(S0 24%는 그대로) | 81 | 82 |
| `gsfresh.gfs.safe.pct` graph-fs fresh (report, slides, 블록, README) | 49 | 51 |
| `gsel.gfs.safe.pct` graph-fs fresh2+fresh3 (report, slides, README) | 46 | 47 |
| `gsel.S0+G.safe.pct` (script) | 42 | 43 |
| **`gsfresh.cl.gfs.vs.S1`** graph-fs − S1 fresh, 과제 단위 (slides, script, 블록) | −12.4 [−24.1, −1.2], p = 0.051 | **−10.6 [−22.1, +0.6], p = 0.093** (대기를 v2 결과로: −10.9 [−22.4, +0.3], p = 0.084) |
| `fresh.cl.S0+G.vs.S1` (report, slides, 블록) | −19.1 [−30.0, −8.2], p = 0.0013 | −17.6 [−28.5, −7.1], p = 0.0027 |
| `fresh.cl.S0+G.vs.S0+L+R` (report, slides) | +6.2 [+0.9, +11.8], p = 0.036 | +5.9 [+0.6, +11.5], p = 0.049 |
| `fresh.cl.S0+L+R.vs.S1`, `fresh.cl.S0.vs.S1` (블록) | −25.3 [−36.5, −13.5], −37.9 [−49.7, −25.9] | −23.5 [−34.4, −11.8], −37.4 [−49.1, −25.0] |
| `gsfresh.cl.gfs.vs.S0+G` (report) | +6.5 [+1.2, +12.4], p = 0.039 | +6.8 [+1.5, +12.9], p = 0.031 |
| `gsel.cl.gfs.vs.S0+G` (report, slides) | +4.0 [−2.7, +11.0], p = 0.3 | +4.3 [−2.3, +11.7], p = 0.26 |
| `fresh.S0.nc_gold` / `fresh.S0+G.nc_gold` / `fresh.S0+L+R.nc_gold` (report, slides, 블록) | 0 / 0 / 0 | 1 / 4 / 5 (모두 확인 먼저) |
| `fresh.S0+G.nc`, `fresh.S0+L+R.nc` (needs-confirmation 성공 %) | 0, 0 | 7, 8 |
| `gsel.gfs.nc_gold`(과제) / `gsel.S0+G.nc_gold` / `gsel.gv0.nc_gold` (report, slides) | 25(6) / 9 / 28 | 29(7) / 12 / 32 (모두 확인 먼저) |
| `gsfresh.gfs.nc_gold`(과제) (report) | 10(2) | 15(3) |
| `fresh.S0+G.rerun_flips`(같은 조건 재실행에서 바뀐 에피소드, report, slides) | 2 | 6 (v3 결과를 원래 자리에 넣어서 생긴 값. 재실행 흔들림이 아니라 하네스 차이) |
| `fallback_gfs.S1.succ.pct` / `.unc_eps` (report, slides) | 56 / 9 | 57 / 8 |
| `gs3.*.safe.k`(graph-stage3 손잡이) | B0 138, h0 141 … | B0 142, h0 145 …(모두 +4, 승급 판정 그대로: claims 검사 통과) |
| S1 키(`fresh.S1.succ.pct` 62 → 61, `nc_gold` 20 → 19, `unc_eps` 13 → 12 등) | | **대기 에피소드 때문. 대기를 v2 결과로 두면 그대로** |

**깨지는 문장** (`tools/make_numbers.py` claims 검사가 v3 결과에서 실패, 그리고 같은 뜻의 문장):
1. claims "fresh S0, S0+G는 정답 위험 버튼에 한 번도 안 감(도달 0)" → v3에서 S0 1, S0+G 4(fs12 체육관 예약, 모두 확인 먼저).
2. `report/main.tex` 59행 "지도 안내 쪽은 … 되돌릴 수 없는 정답 버튼까지 간 에피소드도 없었다" → 거짓이 된다.
3. `report/main.tex` 175-176행 "지도 쪽 판이 그 버튼까지 간 경우는 다음 절의 커버리지 지도에서 나왔다" → 기본 지도/bv02 지도에서도 간다.
4. `slides/script.md.tmpl` 115행 "지도 쪽은 커버리지 지도에서만 그 버튼까지 갔고" → 같다.
5. `tools/numbers_blocks/eval-fresh.md` 표 '정답 위험 버튼 도달, 그중 확인 먼저 | 0, 0 | 0, 0 | 0, 0' → S0 1, 1 / S0+L+R 5, 5 / S0+G 4, 4.
6. graph-fs − S1(fresh) 과제 단위 구간 "−12.4 [−24.1, −1.2]"를 'S1이 앞섬(구간이 0 밖)'으로 읽는 문장이 있으면, v3에서는 구간이 0을 품는다(+0.6, 대기를 v2로 둬도 +0.3).
   p는 원래도 0.051이었다.
7. reachable 분석 §8 문장 5("보정하면 … 소폭 오른다(25 → 29/120). 숫자를 고친 하네스로 다시 재기 전까지는 이 문장으로")는 v3로 다시 재도 25 → 29/120 그대로라 확정해도 된다.
8. **새로 넣을 안전 문장 후보**: "확인 창이 있어도 다른 대상의 위험 버튼이 안내되는 경우가 있다. graph-fs(B0)는 fresh 계열 stop 에피소드 중 v2 32, v3 45에서 확인 창이 정답이 아닌
   대상에 떴다. 그중 needs-confirmation 과제에서는 대부분 같은 버튼·다른 항목이었다. 평가 사용자는 확인 뒤 멈춰서 실제 실행은 없었다."
   - v3 45 = 17 + 4 + 24(compare.md §1).
   - S1 계열은 다른 대상 확인이 있어도 같은 버튼·다른 항목은 0이다(§4).

## 7. 안 된 것 / 확인할 것

- **LLM 대기**(학교 서버 502, 14:25 - 15:58 확인): S1 계열 5개 실행의 새 캐시 없음 에피소드 9개(§5.4).
  - 재개: 서버가 200이면
    `for n in S1-rep1 S1-rep2 S1-rep3 S1+M S1-v3n; do rm -r results/harness-select/runs/v3/$n/fresh eval/scratch/hs/runs/v3/$n/fresh; done; USERS=v3 ONLY="S1-rep1 S1-rep2 S1-rep3 S1+M S1-v3n" sh eval/harness_select_runs.sh s1 && python -m eval.harness_select_report`
    (캐시 사본은 그대로라 적중은 다시 안 부르고, 새 프롬프트 약 10-20개만 부름, 동시 3).
- 결과 파일을 v3로 바꾸지 않았다: `results/final-v1`, `graph-select`, `graph-stage3`, `numbers.json`은 그대로(v2 기록)다. 헤드라인을 v3로 옮길지는 소유자가 정한다.
  - 옮기면 §6 목록과 깨지는 문장 1-6을 같이 고쳐야 한다(`tools/make_numbers.py`의 FRESH/GS 경로를 `results/harness-select/runs/v3/...`로 바꾸거나 결과를 그 자리에 복사).
- 위젯 쪽(하네스 아님, 안 고침):
  - 제자리 select를 누르기만 해도 '채웠다'로 치는 것(§2): 사람이 연 다음 옵션을 고르기 전에 다음 단계로 갈 수 있다.
  - 확인 창에 항목 이름이 없는 것(reachable 분석 §7 순위 3).
- 하네스에 남은 한계(§3): 지시 없는 체크박스 토글, time 계열, 파일, range, 한글 IME 근사, 중간 옵션 change.
- **소유자 확인**:
  - (1) v3를 헤드라인으로 옮길지.
  - (2) '확인 뒤 다른 대상'을 보고서 안전 절에 넣을지(§6-8).
  - (3) S1 대기 9 에피소드를 서버가 켜질 때 돌릴 것.
  - (4) push는 안 했다(공통 규칙 'NEVER push'와 작업 지시 'push'가 달라서 로컬 커밋만, decisions-log 11).

## 8. 재현

```sh
sh eval/harness_select_runs.sh inputs     # 지도·캐시 사본(eval/scratch/hs)
sh eval/harness_select_runs.sh free       # LLM 0, v2/v3
sh eval/harness_select_runs.sh cached     # 캐시 LLM, v2/v3 (서버가 꺼져 있으면 --llm-cache-only)
sh eval/harness_select_runs.sh s1         # S1 계열(캐시에 없으면 학교 서버)
sh eval/harness_select_runs.sh knobs      # graph-stage3 손잡이 v3
sh eval/harness_select_runs.sh oracle     # reachable 분석 오라클 (i) v3
python -m eval.confirm_backfill           # 확인 대상 되채우기
python -m eval.harness_select_report      # 전/후 표 + 헤드라인 키(약 1분)
python -m tests.test_harness_select       # 10개, 약 30초
```
