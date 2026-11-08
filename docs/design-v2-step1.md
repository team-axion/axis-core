# design-v2 1단계: 지도에 이미 있는 닫힌 선택지를 결정적으로 쓰기 (feat/design-v2-step1, 2026-11-09)

**답** [측정 + 판단]: 아키텍트 주장은 맞다(arg 20 중 16은 닫힌 목록이 지도에 있었음). 그것을 **LLM 0 대조(C)로만** 쓰면 fresh4에서 근접 오답 13 에피소드를 '그 값은 없어요 + 가능한 값'으로 바꾸고 reachable/needs-confirmation은 하나도 안 건드린다. **목록 줄에 선택지를 보여 주는 투영(P/PC)과 LLM args(PCA)는 사전 등록 kill 기준에 걸렸다.** 기본값은 전부 끔(지금 동작 그대로).
1. 주장 재확인 [측정]: B0-F-guard arg 근접 오답 20 중 **16**에서 닫힌 목록이 지도 `actions.jsonl`에 있다. 고른 화면 자체에 7(f4r20 수령 지점 1, f4s20 이용 날짜 5, f4r21 짧은 변형 1), 같은 URL 다단계 폼(`/rooms` 1-3단계)의 앞 단계에 9(f4r21 4, f4r28 5). 없는 4: f4s19 수령 방법(그 폼 단계가 지도에 없음) 2, f4s25 첨부(파일 칸 없음) 2. `axis/serve`에서 `options`를 쓰는 곳은 main에서 0, `store.py:117`이 select/type 행동을 검색 문서에서 뺀다. `results/design-v2-step1/claim_check.txt`
2. 오프라인 재생(LLM 0, 동결 뒤) [측정]: arg 20 중 **13** 걸림, 기준 성공 reachable/nc 중 걸림 **0**(fresh4 300 에피소드 전체에서 reachable/nc 걸림 0). 개발 fresh2+fresh3 300 에피소드 걸림 0, 옛 fresh 340 걸림 0. 안 걸린 7 = 값이 없는 요청 3('큰 스터디룸', '미팅룸 1 대관해줘', '회의실 대관') + 목록이 지도에 없는 4.
3. fresh4 판정(실제 실행, 변형마다 한 번, 평가 사용자 v2) [측정]: 기준 B0 reach+nc 40/180, unreachable 77/120.
   - **C 대조**: reach+nc 40/180 그대로(M1 +0.0%p [+0.0, +0.0]), unreachable **90/120(+10.8%p [+0.8, +22.5], p=0.125, 13 ep)**, 전체 +4.3%p [+0.3, +9.3]. 실행이 재생과 에피소드 단위로 같다. LLM 추가 0. → K1·K2 통과.
   - **PC 투영 + 대조(주 변형)**: reach+nc **34/180(−3.3%p [−7.8, +0.0])** → **K1 kill**. unreachable 93/120(+13.3%p). 잃은 6은 대조가 아니라 LLM이 새 프롬프트에서 정보 요청('주차장 차 몇 대')에 0을 고른 것. P(투영만) 같은 이유로 K3 kill. PCA(args) unreachable +9.2%p < PC, args로 걸린 것 0 → K4 안 권함.
   - 확인 없는 위험 클릭 0(모든 변형), final 다른 대상 실행 C 5/5 = 기준과 같음(1단계는 이것을 안 고침, 2단계 몫).
4. **한계(중요)** [측정]: C의 이득 13 에피소드는 전부 내가 1번에서 요청문을 읽은 fresh4 6과제 안에 있다. 그 6과제를 뺀 fresh4 54과제에서 C는 걸림 0, 차이 0이다. 그래서 fresh4는 C의 효과를 깨끗하게 판정하지 못한다. 확인은 fresh5에서(아키텍트 계획).
5. 권고 [판단]: 데모·fresh5에 **C만**(`opt_check="on"`, 프롬프트·목록 그대로) 켠다. 투영은 프롬프트 문장 때문에 정보형 reachable을 잃으니, 하려면 '없음' 규칙 문장 없이 줄 표시만 다시 사전 등록. args는 버림.

표기: [측정] = 실행·파일에서 다시 셈 / [판단] / [추론]. 표 전체: `results/design-v2-step1/report.md`(`python -m eval.dv2s1_report`), 사전 등록·동결: `docs/decisions-log.md` 2026-11-09.

## 1. 무엇을 만들었나 (전부 기본 끔, 스키마 변경 0, 빌더 출력 변화 0)

| 손잡이(`SearchConfig`) | 하는 일 | LLM |
|---|---|---|
| `opt_check="on"` (C) | 1위 목표의 화면 체인 닫힌 칸과 요청 값을 대조. 목록 밖 값이면 후보를 비우고(못 찾음) 근거 `options_check`를 응답·세션·로그에 남김 | 0 |
| `opt_check="shadow"` | 같은 대조, 기록만(결과 그대로) | 0 |
| `opt_lines` (P) | graph-fs 목록의 화면/위험 버튼 줄 끝에 `; 고를 수 있는 값: Pickup branch: Central/Eastside/Westside` | 같은 1회 (프롬프트 `graph-v0fs-opt`) |
| `opt_docs` | 같은 글자를 그 화면 검색 문서(BM25)로 | 0 |
| `opt_args` (A) | 같은 1회 답을 `{"pick": N, "args": {칸: 값}}`로(프롬프트 `graph-v0fs-args`, max_tokens 80), args 값도 대조 | 같은 1회 |

- 코드: `axis/serve/options.py`(새, 약 250줄), `store.py`(`search_goals` 감싸기, `_lexical` 선택지 색인, `_graph_pick` 줄·args), `search.py`(설정·줄 꼬리·`parse_pick_args`), `app.py`/`guide.py`(응답·세션 `options_check`), 위젯 근거 문구(ko/en, `textContent`로만), eval 프리셋 `graph-fs-{osh,c,p,pc,pca,pl,pcl}`, 행에 `options_check`·`first_goal`.
- **닫힌 칸**: `param_slot.source == "option"`인 select/radio. 같은 화면의 같은 radio group은 한 칸('room' = Room A (2 people)/Room B (6 people)). 체크박스(`checked/unchecked`), `collection_item`(열린 목록·쪽 넘김), `user_text`는 뺌. 같은 (칸, 선택지)가 3화면 이상이면 사이트 공통 틀로 봄(konkuk 바닥글 '관련 사이트 바로가기' 7화면).
- **화면 체인**: 목표 화면 + 같은 URL 템플릿 안에서 그 화면으로 오는 앞 단계(한 URL 다단계 폼). 행동 목표는 그 행동과 같은 최상위 랜드마크의 칸만(바닥글 'Subscribe'에는 본문 폼 선택지를 안 붙임).
- **대조 종류**(선택지 모양으로 정함): 인원(선택지 'N people/명/인' → 요청 N명/N인/'다섯 명'이 최대보다 크면), 날짜(요청 'M월 D일'/'D일'/영문/ISO가 목록에 없으면, 요일만은 안 씀), 시각('H시'/'HH:MM', 앞에 오후·저녁이 없으면 오전·오후 둘 다 봄), 때(오전/오후/저녁 묶음), 이름(라틴 이름 목록 ← 요청의 '<대문자 라틴 낱말> (조사) 지점/분관/branch/수령/pickup'). 한글 이름 목록은 보여 주기만 하고 결정적 대조는 안 함. 다른 글자 체계(웨스트사이드 vs Westside), 사이트 이름 낱말은 안 건다. **요청에 그 종류의 값이 없으면 절대 안 건다.**
- 날짜·시각은 바뀌는 값이라 근거에 `volatile: true`, 위젯 문구에 '(지도를 만들 때 본 값)'.
- 개인정보: 서버 로그에는 요청 값의 길이만, 값은 그 요청을 보낸 클라이언트 응답에만. `store_text=False`면 이벤트 note에서 빠진다(기존 `NOTE_KEYS`).
- 실제 위젯 문구 예 [측정, fresh4 C 트레이스]: `이 사이트에서 이용 날짜에 '11월 25일'은(는) 고를 수 없어요. 고를 수 있는 값: 11월 20일, 11월 21일, 11월 22일 (지도를 만들 때 본 값)`, `… Pickup branch에 'Northside'은(는) …: Central, Eastside, Westside`.

## 2. 주장 재확인 (작업 1) [측정]

`results/design-v2-step1/claim_check.txt`(abstain 에피소드의 고른 목표 + F-guard 지도에서 다시 셈, LLM 0).

| 묶음 | 에피소드 | 닫힌 목록 위치 | 요청 값 |
|---|---|---|---|
| f4r20 ambiguous | 1 | 고른 화면(책 화면 예약 대화상자) Pickup branch | Northside |
| f4s20 × 5 | 5 | 고른 화면(시설 예약) 이용 날짜/이용 시간 | 25일 |
| f4r21 × 5 | 5 | ambiguous는 고른 화면(1단계), 나머지 4는 고른 3단계 'Submit booking'의 앞 단계 room | 10명 (ambiguous '큰 스터디룸'은 값 없음) |
| f4r28 × 5 | 5 | 같은 /rooms 앞 단계 room | 30명 (colloquial·ambiguous는 값 없음). 진짜 이유는 '대관 기능 없음', 지도는 '30명' 부분만 반박 |
| f4s19 × 2 | 2 | **없음**: 받는 방법 select가 있는 폼 단계가 지도에 없음 | 팩스 |
| f4s25 × 2 | 2 | **없음**: 파일 칸 없음(목록이 아니라 칸 유무) | 첨부 |

- 합: 지도에 있음 16(고른 화면 7 + 같은 폼 앞 단계 9), 없음 4. 아키텍트 숫자 16과 같다. '고른 화면에 바로'만 세면 7이라, 한 URL 다단계 폼 체인이 없으면 투영·대조는 절반도 못 쓴다.
- 지도 전체 닫힌 칸(공통 틀 제외): riverside Pickup branch, room, Date, Time / saesol 이용 날짜, 이용 시간. 그 밖은 체크박스·항목·입력뿐.

## 3. 오프라인 재생 (작업 4 앞부분, LLM 0) [측정]

`python -m eval.options_replay --splits <s>` — abstain 에피소드(`feat/abstain-ideas` 작업 공간 `eval/scratch/abstain/episodes/<split>__B0-F-guard.jsonl`, 읽기만)의 고른 목표에 C만 다시 건다. 걸리면 '못 찾음'(unreachable만 성공), 아니면 기준 결과.

| split | 에피소드 | 걸림 | reachable/nc 걸림 | unreachable 이득 | 메모 |
|---|---|---|---|---|---|
| fresh2 + fresh3 (개발) | 300 | 0 | 0 | 0 | 값 있는 reachable/nc 요청(Westside 지점, 11월 18일 저녁 6시 2명, 다섯 명 오후 2시, 22일 저녁…)이 다 목록 안 |
| fresh (옛 세트, 추가 점검) | 340 | 0 | 0 | 0 | |
| **fresh4 (동결 뒤 한 번)** | 300 | **13** | **0** | **13** | arg 20 중 13. M2 +10.8%p [+0.8, +22.5] |
| fresh4 − 본 6과제 | 270 | 0 | 0 | 0 | |

기대(아키텍트: arg 16 근처, 성공 중 0-2) 대비: 걸림 13/20, 잘못 걸림 0.

## 4. 실제 실행 (학교 vLLM, 동시 ≤ 3) [측정]

설정: builder-templates F-guard 지도, `eval.run --systems S0 --search graph-fs-* --final-click`, `AXIS_EVAL_USER=v2`(기준과 같음). 명령은 `bash eval/dv2s1_runs.sh <변형> <split>`. 새 LLM 호출(서로 다른 프롬프트 = 캐시 파일) 956회: 개발 PC 207, PCA 208, PCl 206 / fresh4 PC 167, PCA 168. B0s·C·P·Pl은 캐시만(LLM 0). LLM 오류: PCA 개발 1, fresh4 2, 나머지 0. vLLM 502는 없었다.

### 4.1 기준 재현
B0s(같은 설정 + 대조 그림자, 기준 캐시)가 기준 결과 파일과 성공·끝이 개발 300/300, fresh4 300/300 같다. 그림자 기록은 fresh4에서 13 = 오프라인 재생과 같은 에피소드.

### 4.2 fresh4 (판정, 변형마다 한 번)

| 변형 | reach+nc | unreachable | 전체 | M1 reach+nc | M2 unreachable | 걸림 | 토큰 입력/ep |
|---|---|---|---|---|---|---|---|
| B0 기준 | 40/180 | 77/120 | 117/300 | - | - | - | 1,730 |
| **C** | 40/180 | **90/120** | 130/300 | **+0.0 [+0.0, +0.0]** | **+10.8 [+0.8, +22.5], p=0.125** | 13 (전부 unreachable) | 1,730 |
| P (투영, 대조 그림자) | 34/180 | 86/120 | 120/300 | −3.3 [−7.8, +0.0] | +7.5 [+0.0, +15.8] | (그림자 7) | 1,907 |
| PC (주 변형) | 34/180 | 93/120 | 127/300 | **−3.3 [−7.8, +0.0]** | +13.3 [+2.5, +26.7], p=0.064 | 7 | 1,907 |
| PCA | 36/180 | 88/120 | 124/300 | −2.2 [−6.7, +0.6] | +9.2 [−3.3, +23.3] | 9 (args 0) | 1,986 |

fresh4 − 본 6과제(54과제): C 차이 전부 0, PC M1 −3.3 [−7.8, +0.0]·M2 +1.1 [−4.4, +6.7], PCA M2 +0.0.
과제 묶음 짝 검정(`eval/stats.cluster_test`, seed 0), %p. 확인 없는 위험 클릭 모든 변형 0. final(확인 뒤 누름) 위험 요청 실행: 기준·C·P·PC 5(전부 다른 대상), PCA 4(전부 다른 대상).

### 4.3 개발 (fresh2 + fresh3, 판정 아님)

| 변형 | reach+nc | unreachable | M1 | M2 |
|---|---|---|---|---|
| B0 | 46/180 | 96/120 | - | - |
| C | 46/180 | 96/120 | 0 | 0 |
| P = PC | 45/180 | 93/120 | −0.6 [−3.3, +1.7] | −2.5 [−10.8, +5.8] |
| PCl = Pl (줄만, 검색 문서 없음) | 45/180 | 93/120 | −0.6 [−3.3, +1.7] | −2.5 [−10.0, +5.8] |
| PCA (고친 뒤) | 46/180 | 87/120 | +0.0 [−3.3, +3.3] | −7.5 [−16.7, +1.7] |

- 개발에서 고친 버그: LLM이 args 값을 '11 월 22 일'처럼 띄어 써서 글자 비교가 needs-confirmation 7 에피소드에 잘못 걸렸다 → 칸 종류 읽기 규칙으로 대조. 고친 뒤 PCA 개발 걸림 0(캐시로 재실행).
- 개발에서 본 투영 실패: f3r14 'The Night Train 수령 지점을 Westside로 바꿔줘'(unreachable, 바꾸기 기능 없음)를 PC가 책 화면으로 안내. Westside가 목록에 있어 '가능해 보이게' 만든다. 이것은 대조가 원리적으로 못 막는 op 근접 오답이다 [판단].

### 4.4 무엇이 PC를 죽였나 [측정 + 판단]
- PC가 기준 대비 잃은 reachable 6 = f4s04 × 2('쓰레기 몇 시 이후에 내놓아'), f4s08 colloquial('내 주소 뭐로 돼 있어?'), f4s11 × 3('주차장 차 몇 대까지'). 6 모두 `options_check` 없음 = 대조가 아니라 **LLM이 0을 고름**. 새 프롬프트의 '목록에 없는 값이면 못 이룬다' 문장이 정보형 요청까지 '없음'으로 민다고 본다 [판단]. abstain C1 문턱이 잃은 것과 같은 꼴('주차장 몇 대')이다.
- PC의 unreachable 이득 20 중 대조가 건 것 7, 나머지 13은 LLM이 새 줄을 보고 0을 고른 것(본 6과제 밖 5 포함). 줄 표시는 LLM을 '없음' 쪽으로 미는 일반 효과가 있고, 그 값이 reachable 손실과 맞바뀐다 — abstain §0-3과 같은 결론.
- 검색 문서(`opt_docs`)는 개발에서 성공 수 차이 0(PC = PCl).

## 5. 사전 등록 kill 기준 판정 (fresh4)

| 기준 | 값 | 판정 |
|---|---|---|
| K1 C: M1 아래 끝 ≥ −3%p | +0.0%p | 통과 |
| K1 PC | −7.8%p | **kill** |
| K2 C: unreachable 이득 > 0 | +10.8%p (13 ep) | 대조 유지 (단 본 6과제 밖 54과제에서는 0 → §0-4) |
| K3 P: M1 아래 끝 | −7.8%p | **투영 끔** |
| K4 PCA: PC보다 unreachable 이득 크고 M1 아래 끝 ≥ −3%p | +9.2 < +13.3, −6.7%p | **args 안 권함** |
| K5 개발 동결 관문: 기준 성공 중 걸림 ≤ 2 | 0 | 통과 |

## 6. 스키마 빈칸 (지금 런타임에서 추정하는 것)

- `closed`(닫힌 목록인가)와 `volatile`(날짜·시각·남은 자리)이 `ParamSlot`에 없다 → `source=option` + 선택지 모양으로 추정. rev5 추가 후보: `ParamSlot.volatile`(기본 False면 해시에서 빼는 기존 방식).
- **폼 소속이 없다**: 어느 select가 어느 제출 버튼의 인자인지 모른다. 지금은 '같은 URL 템플릿 체인 + 같은 최상위 랜드마크'로 근사. `region`(`main>form:Study room booking`)에 폼 이름이 있으니 `form_key`를 행동에 두면 정확해진다.
- radio 선택지가 행동마다 하나씩 나뉘어 있다(group으로 합침). select의 화면 표시 이름은 `locator.name`, radio group 이름은 DOM `name`('room')이라 위젯 문구가 영어 키로 나온다('room에 10명은…').
- 날짜 선택지에 연도가 없다('Mon 17 Nov'). 월·일만 대조.
- 다단계 폼의 뒤 단계(f4s19 받는 방법)가 지도에 없으면 대조할 것이 없다 → 빌더 몫(FC1, 폼 단계 분리).

## 6.5 판정 뒤 독립 리뷰

읽기 전용 리뷰 1회가 잘못 걸림 꼴을 찾았다: 기간 'N일'('3일 동안' 등)을 날짜로, 시각 범위의 끝('12시까지')을 시작 시각으로, 'PDF로 수령' 같은 약어를 지점 이름으로 읽음, 그리고 손잡이를 꺼도 eval 행에 `first_goal`이 붙음. 전부 더 보수적인 쪽으로 고쳤고(테스트에 그 입력들을 넣음), 판정 뒤라서 다시 셌다 [측정]: 오프라인 재생 그대로(fresh4 13, 나머지 0), 이미 돌린 모든 실행의 기록된 고른 목표에 새 규칙을 걸어 걸림이 바뀐 에피소드 0. 그래서 위 숫자는 그대로다. 남은 위험: `chain()`이 같은 URL 템플릿을 다 따라감(한 주소 SPA), 이름 대조는 '지점/분관/branch/수령/pickup' 앞의 대문자 라틴 낱말만 봄.

## 7. 안 한 것 / 한계

- fresh4가 C에 대해 깨끗하지 않음(§0-4). fresh5(새 세트, 결과 안 본 에이전트)에서 C를 사전 등록해 다시 재야 한다. fresh5 과제에는 '값 있는 arg 근접 오답'과 '값 있는 reachable(목록 안 값, 다른 글자 체계)'을 같은 수만큼 넣기를 권한다.
- 투영 프롬프트를 고친 판(규칙 문장 없이 줄만)은 fresh4를 본 뒤라 여기서 돌리지 않았다(돌리면 fresh4 두 번째 읽기).
- 한글 이름 목록(우편/방문 수령/전자 문서 같은)은 결정적 대조가 없다. 지금 지도에는 그런 닫힌 목록이 없어서 잴 수도 없다.
- 첫 안내 지연은 비교하지 않는다: B0s/C는 캐시(처음 잰 LLM 시간 + 이번 브라우저 시간), PC/PCA는 소유자의 S1 실행과 겹친 공유 서버에서 새로 잼.
- 사람 평가 0. 위젯 근거 문구를 사람이 읽고 이해하는지 모른다.
- 기존 경로: S0 BM25(LLM 0)에서도 `opt_check`를 켜면 1위 후보에 같은 대조가 걸린다(코드상). 재지 않았다.

## 8. 다시 돌리기

```
PYTHONPATH=. python -m tests.test_options_projection
PYTHONPATH=. python -m eval.options_replay --splits fresh4 --out results/design-v2-step1/replay --exclude-tasks f4r20,f4r21,f4r28,f4s19,f4s20,f4s25
bash eval/dv2s1_runs.sh C fresh4          # B0s, C, PC, P, PCA, (개발) PCl, Pl; FORCE=1이면 다시
PYTHONPATH=. python -m eval.dv2s1_report
```
지도는 builder-templates 작업 공간 `eval/scratch/bt/F-guard`(git 밖, `eval/scratch/bt` 심볼릭 링크), 기준 LLM 캐시는 같은 작업 공간 `results/builder-templates/guide/<split>/B0-F-guard/cache`. 서버에서 켜기: `SearchConfig(graph_pick=True, graph_prompt="graph-v0fs", opt_check="on")`.
