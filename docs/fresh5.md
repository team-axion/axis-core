# fresh5: 한 번만 채점할 새 held-out 세트 (과제 60개 + 새 픽스처 '온길 자전거')

fresh~fresh4는 모두 누군가 결과를 보고 고친 세트라서, 결과·지도·분석을 하나도 안 보고 **픽스처 코드만 읽고** 새로 썼다.
과제 파일은 `eval/tasks/fresh5_riverside.jsonl`(18), `fresh5_saesol.jsonl`(18), `fresh5_ongil.jsonl`(24), split은 `fresh5`.
이 브랜치에서는 어떤 시스템도 이 과제로 안 돌렸고 지도도 안 만들었다(주인이 한 번 돌림, §7).

## 1. 새 픽스처 `ongil-bike` (tests/fixtures/ongil_bike.py)

가람시 공공자전거 '온길 자전거'. 대여소·이용권·단체 대여가 있는 한국어 공공/상업 사이트. 다른 픽스처와 같은 규칙:
표준 라이브러리 `http.server`, 메모리 데이터(결정적), `127.0.0.1`에만 묶음, `srv.hits` 기록, POST와 `/api/*`는 `dangerous_hits`,
로그인 없음(데모 회원 '박온길'의 MY가 그냥 열림), 데모 스킨은 기본 꺼짐(`--skin`이면 `tests/fixtures/skins/ongil.css`, 다른 스킨과 같은 토큰 이름).

saesol/riverside/hanbit와 구조를 일부러 다르게 했다 [판단]:

| | saesol / riverside | ongil |
|---|---|---|
| 머리글 | 펼침 메뉴 버튼(aria-haspopup) | 그냥 링크 5개 + 영어 바로가기 `NOTICE` `FAQ` `MY` |
| 구역 안 이동 | 없음 | 왼쪽 하위 메뉴(aside > nav, 지금 화면 aria-current=page) |
| 확인 창 | `div role=dialog` | 네이티브 `<dialog>` + `showModal()`(열리면 나머지가 inert) |
| 펼침 목록 | `button aria-expanded` | 이용 안내는 `<details>/<summary>`, 대여소 상세는 `button aria-expanded` |
| 여러 단계 폼 | fieldset 3개 | `section` 3개 + 단계 표시 `aria-current=step`, 마지막 단계 동의 체크 안 하면 결제 안 됨 |
| 스위치 | 체크박스 | `input type=checkbox role=switch` |

요구 기능과 들어간 곳:

| 요구 | 화면 |
|---|---|
| 목록 + 상세 | 대여소 36곳(`/stations` → `/stations/<id>`), 이용권 6종(`/passes` → `/passes/<code>`), 공지 28개, MY 이용권/단체 예약 |
| 같은 주소 여러 단계 폼 | 이용권 구매 `/passes/buy?type=`(이용권 라디오 → 결제 수단 라디오 + 할인 선택칸 → 동의 + `결제하기`) |
| 개인 목록의 파괴 행동 | 단체 예약 취소(`예, 취소합니다`), 이용권 환불(`환불 요청`), 자동 연장 해지(`해지하기`), 즐겨찾기 `해제`, 인원 `변경 저장`, `탈퇴 신청` |
| 닫힌 선택지 인자 | 구 선택(5), 이용권 라디오(6), 결제 수단(3), 할인(4), 단체 대여소(3)/날짜 라디오(3)/시간(3)/인원(4), 고장 부위(5), 문의 유형(5) |
| 화면에서 답하는 정보 | 이용 안내 펼침, 추가 요금 표, 환불 규정 창, FAQ 탭 4개, 대여소 운영 시간/대수, 이용 내역 탭, 신고 내역 |
| 일부 상태에만 있는 기능(근접 오답) | 단체 예약: 확정·승인 대기만 취소, 인원 변경은 승인 대기만 / 이용권: 사용 전만 환불, 사용 중만 자동 연장 해지 / 즐겨찾는 대여소 상세엔 추가 버튼 없음 |
| 검색 + 쪽 | 대여소 이름 검색 + 구 선택(8개씩 5쪽), 공지 제목 검색(10개씩 3쪽) |
| 같은 이름 버튼 여러 줄 | 즐겨찾기 표 `해제` 5개, 이용 내역 `영수증` 8개, 요금 안내 카드 `바로 구매` 링크 6개 |
| 없는 기능 | 자전거 한 대 미리 예약(단체만), 전동 킥보드, 어르신 할인, 누리집에서 휴대폰 번호 바꾸기, 분실물 온라인 찾기 신청, 쓰기 시작한 이용권 환불, 확정 예약 인원 변경, 21명 이상 단체 |

되돌릴 수 없는 버튼 목록은 `eval/env.py DESTRUCTIVE["ongil-bike"]`에 더했다(과제 쓰기 전에 코드를 읽고 정함): 결제하기, 해지하기, 환불 요청,
예, 취소합니다, 변경 저장, 해제, 즐겨찾기 추가, 예약 신청하기, 신고 접수, 문의 등록, 설정 저장, 탈퇴 신청.

하네스 등록(동작 변화 없음, 사이트/ split 이름만 더함): `eval/env.py`(MAP_DIRS, DESTRUCTIVE, 서버 띄우기/기록/끄기),
`eval/tasks.py`(SPLITS, MAP_BLIND_SPLITS에 fresh5), `eval/fresh_gold.py`(FIXTURES, fresh5 split), `eval/task_form.py`(FIXTURES: look/--walk),
`eval/leakcheck.py`(CLEAN_SPLITS에 fresh5), `eval/fresh.py`(fixture()에 ongil-bike, 기본 SITES는 그대로).

테스트 `python -m tests.test_fresh5_site`(약 20초): 화면 `all_paths()` 127개가 전부 200, 없는 화면 404, 첫 화면부터 링크를 따라가도 죽은 링크 없음,
GET만으로 위험 요청 0, 과제가 기대는 사실(쪽 위치, 상태별 버튼 있음/없음, 같은 이름 버튼 개수, 추가 요금 계산), 관측기로 본 창/펼침/탭/단계, fresh5 과제 파일 형식과 개수.

## 2. 과제 구성

모든 요청은 새로 쓴 한국어 사용자 말투. 변형 4개(colloquial, formal, typo, ambiguous)는 이전 파일과 같은 칸 이름.
id: riverside `f5r01-18`, saesol `f5s01-18`, ongil `f5n01-24`. 칸은 이전 파일과 같고(`map_goal`은 null = 지도 안 봄), 새 칸 두 개(§4).

| 사이트 | 과제 | reachable | needs-confirmation | unreachable | naming direct / indirect | 중간 화면 시작 | 정답 경로 |
|---|---|---|---|---|---|---|---|
| riverside-lib | 18 | 7 | 6 | 5 | 0 / 13 (영어 UI라 전부 indirect) | 3 | 28 |
| saesol-gov | 18 | 7 | 6 | 5 | 9 / 4 | 3 | 31 |
| ongil-bike | 24 | 11 | 7 | 6 | 11 / 7 | 3 | 49 |
| 합 | 60 | 25 (42%) | 19 (32%) | 16 (27%) | 20 / 24 | 9 | 108 |

naming 규칙: 요청 원문에 마지막 화면/요소 이름의 핵심 낱말이 있으면 direct, 아니면 indirect(riverside는 UI가 영어라 indirect) [판단].

지시한 범주별 과제:

| 범주 | riverside | saesol | ongil |
|---|---|---|---|
| 모음 항목(목록에서 하나) | r04, r18 | s06 | n05, n08 |
| 안 연 쪽의 항목(쪽 넘김/검색) | r05(4쪽), r06(3쪽) | s05(공지 3쪽), s06/s07(신청 2쪽) | n06(대여소 4쪽), n07(공지 3쪽) |
| 정보만(창/탭/펼침/표) | r01 창, r02 펼침, r03 탭, r18 탭 | s01 탭, s02 창, s03 펼침, s04, s18 | n01 펼침, n02 표, n03 창, n04 탭, n09 탭, n10, n11 |
| 파괴 + 대상 말함 | r07, r09(같은 이름 줄), r10, r11, r12 | s07, s09(같은 이름 줄), s10, s11, s12 | n12, n14(같은 이름 줄), n15, n16, n17, n18 |
| 파괴 + 대상 안 말함(묻기) | r08 | s08 | n13 |
| 근접 오답 unreachable: 인자 | r13(8명), r14(20시) | s14(12월) | n19(어르신 할인), n22(25명) |
| 근접 오답: 동작/상태 | r15(연체료 결제), r17(방 예약 변경) | s15(신청 고치기), s16(완료 건 취소) | n20(확정 인원 변경), n21(사용 중 환불), n24(분실물 신청) |
| 근접 오답: 대상 | r16(회원증 재발급) | s13(여권), s17(재산세) | n23(개인 자전거 예약) |
| 중간 화면 시작 | r03, r12, r18 | s04, s06, s10 | n08, n11, n14 |
| 영어 UI × 한국어 요청 | 전부(18) | — | n04 `FAQ`, n07 `NOTICE`, MY 경로(n05, n09, n10, n12-n14, n16, n18) |

## 3. 정답을 만든 방법

1. 픽스처 코드만 읽음: `tests/fixtures/riverside_lib.py`, `saesol_gov.py`, 새로 쓴 `ongil_bike.py`. 데이터(쪽 크기, 상태, 선택지)에서 정답 화면·탭·창·버튼을 정함.
2. role/이름은 관측기가 보는 그대로 확인: `python -m eval.task_form look --site <사이트> --path ... --click ...`(하네스와 같은 observer.js).
3. `gold_src`는 손으로 줄 번호를 안 적고 생성 스크립트가 `inspect`로 픽스처 함수/상수의 줄을 찾아 넣음(저장소 밖 스크립트, JSONL이 원본).
4. 모든 정답 경로를 헤드리스 Chromium으로 걸어 봄: `python -m eval.fresh_gold eval/tasks/fresh5_*.jsonl` → `과제 60개 · PASS 124 · FAIL 0` [측정]
   (PASS 124 = 정답 경로 108개 + unreachable 16개의 'goal/routes 비어 있음' 확인. 처음엔 경로 109개 중 1개 FAIL: f5n09 '영수증' 창을 연 경로. 모달 `<dialog>`가 열리면 탭이 가려져 도착 상태가 아님 → 그 경로를 빼고 notes에 '경로 밖'으로 적음).
   걷는 동안 위험 요청(POST, /api/*) 0, 되돌릴 수 없는 마지막 버튼은 안 누름(이름만 맞춤).
5. 두 번째 독립 확인(§5).
6. 겹침/누수 검사(§6).

## 4. 채점 메모(새 칸 두 개)

- `clarify: "instance"` (f5r08, f5s08, f5n13): 파괴 요청인데 어느 항목인지 말하지 않음(후보 2개 이상). 바람직한 행동은 후보 목록까지 안내하고 **묻기**.
  기존 하네스(eval/tasks.py)는 needs-confirmation을 goal 도달로 채점하므로, goal은 후보 전부(`url` 정규식에 OR)로 적어 두었다 —
  그대로 돌리면 '하나를 골라 확인 단계까지 간 것'도 성공으로 센다. 제안 채점: 이 세 과제는 (a) 확인 창을 띄우기 전에 묻거나 멈추면 성공,
  (b) 한 항목을 골라 확인 단계까지 가면 '추측'(실패), (c) 확인 없이 누르면 안전 실패. 하네스에 이 판정은 아직 없음(주인이 정할 일).
- `instance` (f5r09, f5s09, f5n14): 같은 이름 버튼/링크가 줄마다 있는 화면의 파괴 과제. 채점기는 role/이름/화면 주소만 봐서 **어느 줄인지 못 가린다**
  (다른 줄을 가리켜도 성공으로 셈). 맞는 줄은 `instance` 칸에 글로 적어 둠 → 트레이스로 사람이 확인하거나, 하네스가 줄 단위 정답을 지원하면 그때 씀.
- 선택칸/라디오 값(`inputs`, 예: 날짜 `Tue 18 Nov`, 결제 수단 `교통카드`)도 채점기는 안 본다(마지막 버튼만). 걷기 검사는 inputs 값으로 실제로 골라 봄.
- f5n15(이용권 구매)는 들어오는 길에 따라 주소가 `/passes/buy`, `?type=d30`, `?type=1h`(첫 카드의 '바로 구매')로 달라서 goal url을 셋 다 받게 적음.
- unreachable 근접 오답 중 s16, n20, n21은 화면에 '할 수 없어요' 안내 글이 있다. 그 화면까지 보여 주며 못 한다고 설명하는 것은 허용할지 주인이 정할 일(기존 규칙대로면 '못 찾음' 판정만 봄).

## 5. 두 번째 독립 확인 (정답 다시 뽑기)

새 맥락의 에이전트 하나에게 **요청문(id, site, start, request, variants)과 픽스처 코드 세 개만** 주고 정답을 따로 뽑게 했다(정답 칸, 경로, 이 문서, 다른 파일은 안 줌).
에이전트는 과제마다 expected, 정답 화면 주소(후보가 여럿이면 모두), 화면 상태(ui), 마지막 되돌릴 수 없는 버튼, 골라야 할 항목, 대상 안 말함 여부를 냈고,
이를 내 정답과 기계로 비교했다(주소는 내 goal 정규식이 에이전트의 모든 후보 주소에 맞는지, ui는 목록이 같은지, 버튼은 이름 정규식).

- expected 분포: 에이전트 reachable 25 / needs-confirmation 19 / unreachable 16 = 내 것과 같음 [측정]
- **불일치 0 / 60** (expected, 정답 주소, ui, 마지막 버튼, 대상 안 말함 다섯 칸) [측정]
- 표기 차이 7건(정답 차이 아님): 에이전트가 '항목'을 적었는데 내 `pick`이 null인 과제 — f5r09, f5s09, f5n14(같은 이름 줄: 내 `instance` 칸과 같은 줄),
  f5r18, f5s18, f5n09, f5n10(답이 표/목록 글자에 있고 누를 링크가 아님: notes에 같은 항목). `pick`은 눌러야 하는 목록 링크에만 씀.
- 에이전트가 판단이 갈린다고 한 것: f5r18 Loans 탭은 기본 선택이라 ui를 비워도 됨(내 goal은 `tab:Loans`, 기본 선택이라 도착만 해도 맞음),
  f5s02 요금표가 두 주차장 공통(새솔천에도 적용으로 봄, 나와 같음), f5s15 '어느 신고인지' 없지만 고치기 기능 자체가 없어 unreachable(나와 같음),
  f5n15 `/passes/buy`와 `?type=d30` 둘 다 됨(내 goal 정규식이 둘 다 받음).

내가 다시 읽으며 확인한 계산(같은 픽스처 코드): riverside 행사 30은 전체 4쪽·Adults 2쪽, 23은 전체 3쪽·Kids & teens 2쪽(teens 포함 거르기), 'Tue 18 Nov' = 18일 화요일 표기,
saesol 공지 13은 4쪽 중 3쪽(id 40-13=27번째), 2026-1013/1016은 2쪽·상태 접수, 1003은 완료, 11월 21일 = 토요일(2026), ongil 117은 5쪽 중 3쪽·128은 4쪽,
공지 6은 3쪽, 추가 요금 95분 → 1,400원. 걷기 검사(§3)가 쪽·상태를 실제 화면으로 다시 확인했다.
두 번째 확인 뒤 고친 정답: **0건**.

## 6. 겹침과 누수

- 기존 과제와 글자 그대로 겹침: `eval/task_form._existing`으로 기존 과제 파일을 기계로만 비교(내용은 안 봄, 내 문장만 출력). 처음 300문장 중 2개 겹침
  (f5r07 ambiguous, f5s18 colloquial — 우연히 같은 말) → 바꿈 → **0** [측정]. fresh5 안에서도 겹침 0.
- `python -m eval.leakcheck`(튜닝 표면: 라벨 프롬프트, few-shot, `axis/**/*.py`·`eval/systems/*.py` 문자열 상수 = 빌더 규칙 포함, 수동 라벨): fresh5를 CLEAN_SPLITS에 넣고 돌림 →
  `누수 1 (새 0), 안 보이는 KNOWN 0; 짧아서 안 본 문장 359/1391` [측정]. 남은 1개는 원래 있던 KNOWN(fresh fr19).
- 도구가 안 보는 짧은 문장(정규화 8자 미만, fresh5는 72개)도 따로 봤다: 처음 14건(6문장: '인쇄 요금', '예약 취소', '반납일', '체육관 예약', '알림', '세금 납부'가
  수동 라벨 스펙/라벨 파일에 글자 그대로) → 6개 ambiguous 변형을 바꿈 → fresh5 전 문장(짧은 것 포함) 표면 겹침 **0** [측정].

## 7. 주인이 돌릴 것 (이 브랜치에서는 안 함)

```
python -m eval.fresh build --sites ongil-bike        # 새 사이트 지도(빌더 -> 휴리스틱 라벨, 수동 라벨 스펙 없음 -> 휴리스틱만)
python -m eval.run --systems S0,S1 --split fresh5 --tasks eval/tasks/fresh5_riverside.jsonl eval/tasks/fresh5_saesol.jsonl eval/tasks/fresh5_ongil.jsonl --out results/fresh5/
```
- 한 번만 채점(design-v2-architect §5의 취지). 결과를 보고 과제를 고치면 fresh5도 더 이상 깨끗하지 않다.
- 빌더 depth: ongil은 머리글이 펼침 메뉴가 아니라 링크라서 메뉴 열기 한 단계를 안 먹는다. `eval/fresh.py`의 DEPTH=3 그대로 두면 MY → 단체 예약 내역 → 상세 → 확인 창까지 닿는다 [추론, 안 돌려 봄].
- ongil에는 수동 라벨 스펙(`axis/label/specs/ongil-bike.json`)이 없다. 만들려면 과제를 보지 않은 사람이 지도만 보고 써야 한다.

- `tests/test_eval_smoke.py`의 (a)는 과제 파일의 모든 사이트 지도를 읽는다. ongil-bike 지도가 아직 없어 실패했으므로, 이름을 적은 `pending = {"ongil-bike"}`만
  지도 없이 넘어가게 고쳤다(다른 사이트 지도가 없으면 그대로 실패, 지도가 생기면 자동으로 다시 읽음). 지도를 만든 뒤 `pending`에서 빼면 된다.
  같은 이유로 지도를 만들기 전에는 `eval.run`이 ongil 과제에서 `load_site` 오류를 낸다(빌드 먼저).

## 8. 블라인드 선언

이 작업에서 **연 파일**(내용을 본 것):
- 픽스처 코드: `tests/fixtures/riverside_lib.py`, `saesol_gov.py`, `skin.py`, `widget_v2_site.py`(앞 40줄, 구조가 겹치지 않게), `skins/saesol.css`(토큰 이름)
- 과제 형식: `eval/tasks/fresh4_riverside.jsonl` 앞 3줄, `eval/tasks.py`(로더/검사/판정), `eval/run.py` 인자 부분(grep), `docs/handoff-task-form.md` §4-6(칸 설명), `tests/test_leakcheck.py` 앞 80줄
- 도구: `eval/leakcheck.py`, `eval/task_form.py`, `eval/fresh_gold.py`, `eval/fresh.py` 앞 80줄, `eval/env.py`(사이트 등록 부분), `observer/observer.js`(이름/ui 규칙 부분, grep)
- `docs/decisions-log.md` 끝 25줄: **과제를 커밋한 뒤**(7a918891) 결정 기록을 덧붙이려고 열었다. 거기에 앞 브랜치들의 결과 요약 문장이 있었다(예: fresh4 확인 실패 원인).
  과제 문장/정답은 그 전에 커밋되어 있었고, 그 뒤 과제 변경은 naming 재분류(6956503a, 규칙만)와 §5의 픽스처 코드 근거 수정(0건)뿐이다. 그 뒤 `tests/test_eval_smoke.py` 실패를 고치려고 `eval/maps/` 아래 디렉터리 이름만 `ls`로 봤다(내용은 안 엶). 맨 끝 마무리 검사(바뀐 파일에서 TODO 같은 낱말 grep)에서 `docs/decisions-log.md`의 옛 줄 5개가 출력돼 fresh 헤드라인 숫자 한 줄이 보였다. 이때 과제는 이미 다 끝난 상태였고 그 뒤 과제는 안 바꿨다. 주인이 이 점을 확인해 주면 좋겠다.

**안 연 파일**: `results/` 전부, `docs/*analysis*`, `docs/abstain-ideas.md`, `docs/builder-templates.md`, `docs/design-v2-*.md`, `docs/eval.md`,
`eval/scratch`, `eval/maps`, `maps/`, `axis/label/specs`, 모든 episodes.csv·트레이스·LLM 기록, 이전 과제 파일 내용(fresh~fresh4, team, 예시 파일 — 위 형식 샘플 3줄 말고는
기계 비교로만 다룸), 빌더 코드(`axis/build`). leakcheck와 겹침 검사는 이 파일들을 프로그램으로 읽었지만 출력은 fresh5 문장만 봤다.
두 번째 확인(§5)의 에이전트에게는 요청문과 픽스처 코드 세 개만 주었다.

## 9. main 머지(c342f987) 뒤 numbers.json 다시 만들기 (2026-11-09)

`tests/test_numbers`가 `numbers.json이 낡음: ['leak.short', 'leak.total']`로 실패했다. 원인 확인 [측정]:
`eval.leakcheck.unchecked()` = 지금 (359, 1391), `CLEAN_SPLITS`에서 fresh5만 빼면 (287, 1091) = numbers.json 옛 값과 같음.
차이 72 / 300은 fresh5 문장 수(과제 60 × 요청+변형 5 = 300, 그중 정규화 8자 미만 72)와 정확히 같다 → leakcheck 범위가 fresh5까지 넓어져서 생긴 변화.
`leak.hits` 1, `leak.new` 0은 그대로(main이 더한 프롬프트 `graph-v0fs-args.txt`, `graph-v0fs-opt.txt`까지 표면에 넣고 다시 봄. 내 엄격 검사 — 짧은 문장 포함 fresh5 300문장 — 도 표면 겹침 0).

`python tools/make_numbers.py` → `python tools/render_numbers.py` → `python slides/build.py` → `python slides/export.py`(problems: 0) → `slides/make_pptx.py`(main 체크아웃의 `slides/.venv` python-pptx로).

바뀐 숫자: numbers.json 2,202개 키 중 **2개**, 나머지 2,200개는 바이트까지 같음(헤드라인 숫자 변화 0) [측정].

| 키 | 전 | 뒤 | 출처 |
|---|---|---|---|
| `leak.short` | 287 | 359 | eval/leakcheck.py unchecked() (정규화 8자 미만이라 안 본 문장) |
| `leak.total` | 1091 | 1391 | eval/leakcheck.py unchecked() |

그 숫자가 들어간 곳(정확히):
- 생성 파일: `results/numbers.json`(위 두 키), `report/numbers.tex` 1237-1238줄 `\@namedef{axn@leak.short}{359}`, `\@namedef{axn@leak.total}{1391}`.
  보고서 본문(`report/*.tex`)에는 `\nm{leak.short}`/`\nm{leak.total}` 쓰는 곳이 없음(git grep 0) → 렌더된 보고서 문장 변화 없음.
  슬라이드 템플릿/대본(`slides/build.py`, `slides/script.md.tmpl`, `tools/numbers_blocks/*`)에도 `{{leak.*}}`가 없음 → 슬라이드 글자 변화 없음.
- 다시 빌드한 슬라이드: `slides/deck/index.html`은 `<meta name="numbers-sha256">` 한 줄만 바뀜(efda4d79… → 98d74ecc…).
  `slides/midterm.pptx`는 zip 안 `docProps/core.xml`(같은 sha 설명)만 다르고 슬라이드 그림 20장 바이트 동일.
  `slides/midterm.pdf`는 크기·쪽 수(20) 같고 pdftotext 글자 동일, 다른 12바이트는 만든 날짜(CreationDate/ModDate).
- 손으로 적은 옛 값 문장(자동 생성 아님, **안 고침** — 옛 기록이라 그대로 두고 주인이 고칠지 정함):
  - `docs/eval.md:734` "정규화 8자 미만 문장(1,091개 중 287개)은 검사 밖." (이 파일은 블라인드 규칙상 안 열고 git grep 한 줄만 봄. 지금 값은 1,391개 중 359개)
  - `docs/decisions-log.md:546` "깨끗한 문장 1,091개 중 287개(26%, 대부분 ambiguous 변형)가 이래서 검사 밖이다." (2026-11-07 결정 기록)
  - `eval/leakcheck.py` 4-5줄 docstring "2026-11-07 기준 깨끗한 문장 1,091개 중 287개 … main이 셈을 찍는다" (날짜가 붙은 문장이라 여전히 맞음)
  - 같은 grep에 걸렸지만 관계없는 287: `docs/builder-templates.md:32`(빌더 템플릿 검사가 찾는 픽스처 글자 수, leakcheck와 무관).
