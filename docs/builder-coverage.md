# 빌더 커버리지: 되돌릴 수 없는 정답 버튼 (여러 단계 폼, 확인 창, 확인 화면) — `--safe-forms`

작성 2026-11-07, 브랜치 `feat/builder-coverage`. 코드 `axis/build/safeforms.py`(새), `axis/build/{explore,writer,build,cli}.py`,
측정 `eval/builder_coverage.py`(새), `eval/builder_v02.py fresh-maps --safe-forms/--no-build`, 테스트 `tests/test_builder_coverage.py` + 픽스처 `tests/fixtures/form_site.py`,
깨끗한 확인용 과제 `eval/tasks/fresh2_{riverside,saesol}.jsonl`(split `fresh2`), 결과 `results/builder-coverage/`.
표시: [측정] 실제 실행 출력, [판단] 내 해석, [추론] 근거는 있지만 확인 안 함. 결정은 `docs/decisions-log.md` "feat/builder-coverage".

## 0. 한 화면 요약

- **문제**(11/7 final-v1, fresh): needs-confirmation 12과제 60에피소드가 S0 모든 변형에서 0/60. 정답 버튼이 지도에 이름으로 있는 것이 4/12뿐이었다 [측정].
- **원인 8개를 하나씩 봤다**(§1): 깊이 상한에서 멈춘 확인 창 입구(1), 위험 이름이라 안 연 GET 링크 뒤 확인 화면(2), 여러 단계 폼의 숨은 마지막 단계(3, 그중 2는 컬렉션 템플릿이라 단계가 상태로 안 갈림),
  URL 템플릿 과병합(1, `/minwon/*`). 하나(Renew)는 **빠진 게 아니라 이름 없는 슬롯**(`renew_item`, irreversible yes)으로 있었다.
- **고친 것**: 빌더 opt-in 플래그 `--safe-forms`(로컬 loopback 호스트만, 밖이면 브라우저를 띄우기 전에 거절). 폼 단계 버튼은 고정 더미 값으로 칸을 채워 눌러 보고,
  더미 값을 넣은 폼의 마지막 버튼은 **절대 안 누르고** `irreversible=yes`, `not_executed_risky`로 적는다. 깊이 끝에서도 본문 버튼(확인 창 입구)은 사슬 4번까지,
  위험 이름 GET 링크(쿼리 없음, 로그아웃/구독 해지/API 아님)는 확인 화면 입구로 주소만 연다. 사이트별 코드 0줄.
- **지도 커버리지**(이름 있는 정답 버튼) [측정]: fresh 4/12 → **9/12**, fresh2(새 과제) 5/12 → **10/12**. 전체 정답 커버리지(reachable + needs-confirmation)
  riverside 23 → 28/32, saesol 20 → 25/32. 지도 크기 상태 34 → 37, 30 → 33, 빌드 문서 로드 +10 / +6, 서버가 받은 위험 요청 0.
- **그런데 S0 안내 성공은 안 올랐다** [측정]: fresh needs-confirmation 0/60 → 0/60, fresh2 2/60 → 2/60. 이제 S0는 정답 화면까지는 더 자주 가지만(17 → 23 에피소드)
  목표 검색이 **버튼이 아니라 그 화면 상태를 골라서** 화면에 도착하면 '다 됐어요'로 끝난다(§3.2). 병목이 지도에서 목표 검색/라벨로 옮겨 갔다 [측정 + 판단].
- **부작용**: fresh 전체 S0 81 → 77/340. reachable 57 → 57, needs-confirmation 0 → 0, **unreachable 24 → 20**(fs32 '자동차 이전 등록' 4 에피소드가 새 신청서 단계 상태로 감).
  쓸데없는 확인 요청 30 → 7, 확인 없는 위험 클릭 0 → 0 [측정].
- **S0+G(LLM 1회 목표 고르기)는 못 돌렸다**: 학교 vLLM이 이 작업 중 `HTTP 502`(`/v1/models`도 502, 1시간 넘게)라 새 지도의 LLM 라벨도 못 만들었다(§4, 명령 그대로 두었음). 지도 커버리지가 실제로 쓸모 있는지는 이 실행이 판단할 일이다 [판단].

## 1. 진단: 빠진 정답 버튼 8개 (fresh, 지도 = `eval/maps` ACTIVE, v0.2 지도도 같음) [측정]

명령: `python -m eval.builder_coverage --maps v01=eval/maps v02=eval/scratch/maps/control/base safeforms=eval/scratch/maps/coverage/base --tasks …`,
지도 행동/상태를 직접 읽음(`actions.jsonl` locator.name, dst_unknown_reason, 상태 depth). 픽스처 코드 줄은 과제의 gold_src.

| 과제 | 빠진 버튼 | 왜 빠졌나 (지도에서 본 것) | 고치는 장치 | 고친 뒤 |
|---|---|---|---|---|
| fr22 | Renew | **빠지지 않음**: 대출 목록의 같은 이름 버튼 3개가 묶음(collection_item 슬롯 `renew_item`, locator 이름 없음)으로 접혔고, 눌러 본 결과 POST 차단 → irreversible yes. 이름 기준 검사로는 '없음' | 없음(빌더 묶음 규칙. §5) | 그대로 슬롯 |
| fr23 | Yes, cancel hold | `/account`(깊이 1) → Holds 탭(제자리, 2) → 예약 링크 → `/account/holds/*`(3 = 깊이 상한). 'Cancel hold'는 `not_executed_budget` → 확인 창을 안 열어 봄 | 깊이 끝 본문 버튼 사슬(확인 창 입구) | 있음 (yes, 눌렀을 때 POST 차단 근거) |
| fr24 | Close my account permanently | `/account`의 'Close my account' **링크** 이름이 강한 패턴 `close (my) account`에 걸려 `not_executed_risky` → `/account/close` 화면을 안 엶 | 위험 이름 GET 링크 = 확인 화면 입구 | 있음 (yes, 이름 패턴) |
| fr25 | Submit booking | `/rooms`(깊이 2) → 'Continue' → 2단계(3, variant f6e93c). 2단계의 'Continue'는 1단계 버튼과 같은 요소 정체성이라 결과를 복사 안 함(`inferred_inplace`) + 깊이 상한 → 3단계를 안 그림 | 폼 단계(상태마다, 사슬은 깊이와 따로) | 있음 (yes) |
| fs05 | 신청서 제출 (전입) | `/minwon/apply/*`는 컬렉션 템플릿(묶음 링크로 옴)이라 키에 내용 서명이 없음 → '다음 단계' 결과가 1단계와 같은 키(자기 자신)로 들어가 2/3단계가 상태로 안 생김 | 폼 단계 결과는 컬렉션 템플릿이어도 내용 서명으로 가름 | 있음 (yes) |
| fs06 | 신청서 제출 (도로 파손) | fs05와 같은 상태(`/minwon/apply/*`) | 같음 | 있음 (템플릿 상태로, yes) |
| fs08 | 취소 확정 | `/minwon/list`가 `/minwon/apply`와 URL 템플릿 `/minwon/*` 하나로 합쳐짐(형제 일반화). 대표 화면이 신청 목록이라 접수번호 링크를 한 번도 후보로 안 봄. safe-forms 사슬(probe)도 0번 | 없음(템플릿 과병합, `docs/graph-accuracy.md` §7 mv-off) | **여전히 없음** |
| fs10 | 탈퇴하기 | `/my`의 '회원 탈퇴' 링크가 강한 패턴 `탈퇴` + 주소 패턴 `withdraw`에 걸려 안 엶 | 위험 이름 GET 링크 = 확인 화면 입구 | 있음 (yes) |

가설 확인: (1) 여러 단계 폼의 마지막 단계가 안 그려짐 — **맞음**(fr25, fs05, fs06). (2) 확인 화면/창에 못 감 — **맞음**(fr24·fs10은 입구 링크가 위험 이름, fr23은 깊이 상한).
(3) POST 뒤에만 오는 화면 — **8개 중 0개**(이 두 픽스처의 정답 버튼은 전부 POST 전 화면에 있다). 이 밖에 원인 둘: 슬롯 묶음(fr22), 템플릿 과병합(fs08).
있던 4개 중 fs11 '설정 저장', fs12 '예약 신청'은 POST 폼 제출이라 `irreversible=unknown`(이름 패턴에 안 걸림, 안 눌러 봄)이다. 과제 설명의 'yes'와 다르다. 서버는 결과 모르는 제출에도 확인을 받는다(`docs/eval.md` §16).

## 2. 고친 것: `--safe-forms` (빌더 opt-in) [측정은 §3]

규칙(`axis/build/safeforms.py`, `explore.py`의 `do_steps / probe_ok / commit_button / safe_get_step`):

| # | 규칙 | 안전장치 |
|---|---|---|
| 1 | **폼 단계**: 폼 안 버튼(제출형 아님, 링크 아님) 이름이 `STEP_RX`(Next/Continue/Proceed/다음/다음 단계/계속)면 같은 폼의 보이는 칸을 채우고 누른다. 결과(같은 주소의 다음 단계)는 제자리 상태, 컬렉션 템플릿이어도 내용 서명으로 가름(`Node.step` → writer variant). 상태마다 한 번씩(다른 단계의 같은 이름 버튼과 결과를 나누지 않음). 재생할 때 같은 값을 다시 넣음(via `step`). 행동 `requires` = 그 폼의 칸 행동 | 칸 값은 고정 더미(`DUMMY`: "AXIS test", `axis-test@example.invalid`, `000-0000-0000`, 1, 2026-01-01 …, 개인정보 아님). 비밀번호 칸이 있는 폼은 안 채움. select는 비었을 때만 첫 옵션, radio 묶음은 비었을 때만 첫 항목, checkbox는 필수일 때만 |
| 2 | **커밋 버튼**: 더미 값을 넣고 온 화면(`Node.filled`)의 본문 폼 안 버튼 중 단계/이전(`BACK_RX`) 버튼이 아닌 것, 그리고 그 화면의 본문 폼 제출 → **누르지 않고** `irreversible=yes`, `not_executed_risky`, 근거 `observed: … never pressed` | 이름이 위험 패턴이면 기존 규칙(label_regex 근거)이 먼저 |
| 3 | **확인 창 입구(깊이 끝)**: 깊이 상한 상태에서도 본문(chrome 영역 밖) 버튼 하나짜리 후보(링크·탭·메뉴·펼침/aria-haspopup 메뉴 아님)는 눌러 본다. 새 상태는 `chain+1`, `form_steps`(기본 4)까지. 사슬 상태 안에서도 링크는 안 누름 | 창 안 버튼은 기존 규칙 그대로: 위험 이름이면 안 누름, 누르면 non-GET은 브라우저 라우트가 막고 yes |
| 4 | **확인 화면 입구**: 위험 이름이지만 그냥 GET 링크(같은 출처, role=link, onclick/target 없음)이고 주소에 쿼리가 없고 이름·경로가 로그아웃/구독 해지/opt-out(`SESSION_RX`)이 아니고 `/api/` 주소가 아니고 경로가 동작 동사(`ACTION_PATH_RX`: delete/destroy/remove/cancel/clear/reset…, `withdraw`·`close`는 확인 화면 이름으로 흔해서 뺌)가 아니면 주소로 연다(href 먼저와 같은 GET 문서 1개). 그 링크 행동은 `irreversible=no` + 근거에 이름 패턴 기록 | 깊이 안에서만(click_ok), 같은 role+이름이 non-GET을 낸 적 있으면 안 엶 |
| 5 | **GET 폼 단계**: 제출 버튼 이름이 단계 버튼인 GET 폼(검색 폼 아님)은 칸을 채워 제출(GET 이동). 도착 화면은 filled(규칙 2) | 깊이 안에서만 |

- **외부 사이트 금지**: `build_graph(safe_forms=True)`·CLI·`Explorer`가 시작 주소 호스트가 `127.0.0.1/localhost/::1`이 아니면 `ValueError`(브라우저를 띄우기 전), 실사이트 장부(siteguard) 아래면 loopback이어도 거절, 시작 주소가 다른 호스트로 리다이렉트되면 그 자리에서 거절(리뷰 반영). 실사이트 파이프라인 인자(`eval/realsite.py BUILDER_ARGS`)에는 플래그가 없다. 기본값 꺼짐.
- **POST 0**: non-GET은 원래대로 브라우저 라우트에서 막히고(서버에 안 닿음), 규칙 2의 마지막 버튼은 아예 안 누른다. 규칙 3에서 확인 창 안 버튼을 누르면 브라우저가 막은 요청이 생길 수 있다(riverside 'Yes, cancel hold' 1번, 서버 0).
- **기록**: manifest `builder.config.safe_forms`, `form_steps`, `safe_forms_rules`(enabled, 더미 값, 패턴, 단계/사슬/입구/커밋 수), notes에 한 줄. 끄면 `{"enabled": false}`.
- **스키마**: 바꾼 것 없음(rev4 그대로). 쓰는 값은 전부 기존 필드(`not_executed_risky`, evidence `observed`, variant, requires).
- **사이트별 코드**: 0. 픽스처 이름/주소/과제 정답을 쓰는 규칙 없음. 이름 패턴(단계/이전/세션)은 일반 영어·한국어 명령어 [판단: 픽스처 둘을 보고 정했으므로 다른 사이트의 '다음' 표현(예: 'Weiter', '▶')은 못 잡을 수 있다].

### 2.1 독립 리뷰(읽기 전용 code-reviewer 1회) 반영

고친 것: (a) **시작 리다이렉트**가 loopback 밖으로 가면 safe-forms를 계속하던 구멍 → `run()`에서 거절(테스트 추가), (b) '삭제' 같은 이름 + `/items/5/delete` 같은 **동작 동사 GET 경로**를 확인 화면으로 열 수 있던 것 → `ACTION_PATH_RX`(테스트 추가),
(c) 단계 결과가 **이미 있던 상태**면 filled가 안 붙어 마지막 버튼을 누를 수 있던 것(브라우저가 막긴 함) → 그 상태도 filled, (d) 동의 배너·iframe 안 단계 버튼 제외, (e) 단계 클릭이 확인 창/관문/실패를 내도 'no'로 적던 것 → `handle()`과 같은 순서(`result_risk`),
(f) 단계마다 새로 도달(앞 행동이 남긴 칸 값 때문에 재생 목록이 짧아지는 것 방지), (g) 기본 모드의 검색 폼 채우기 timeout이 3 s로 바뀌던 것 → Playwright 기본값으로 되돌림, (h) `--form-steps` 음수 거절.
(i) URL로 열리는 단계 상태의 `reach` 키 비교도 step 키로, GET 폼 단계의 복귀 실패/관측 수 기록, 단계 버튼 폼 번호를 do_forms와 같은 관측에서. 리뷰가 문제를 못 찾은 것: non-GET 누출, 로그아웃 링크 열기, 기본 모드 회귀(위 g 제외). 리뷰 지적 중 안 고친 것 없음.

## 3. 측정 [측정]

### 3.1 지도 커버리지 (지도만, LLM 0)

지도: v01 = `eval/maps` ACTIVE(final-v1 S0가 쓴 지도), v02 = 같은 날 main 코드(54aca5e6) v0.2 빌더로 만든 대조 지도(`eval/scratch/maps/bv02/base` 사본),
safeforms = 이 브랜치 `python -m eval.builder_v02 fresh-maps --out eval/scratch/maps/coverage --safe-forms`(같은 평가 설정: depth 3, loads 3, explore-search, 휴리스틱 + 수동 라벨). 결과 `results/builder-coverage/coverage.json`.

| | v01 | v02 대조 | safeforms |
|---|---|---|---|
| fresh 정답 버튼 (이름 있음 / 12, +슬롯) | 4 (+1) | 4 (+1) | **9** (+1) |
| fresh2 정답 버튼 (/ 12, +슬롯) | 5 (+1) | 5 (+1) | **10** (+1) |
| 전체 정답 커버리지 riverside (fresh + fresh2, reachable + needs-conf) | 23/32 | 23/32 | 28/32 |
| 전체 정답 커버리지 saesol | 20/32 | 20/32 | 25/32 |
| 상태 / 행동 riverside | 34 / 564 | 34 / 564 | 37 / 612 |
| 상태 / 행동 saesol | 30 / 458 | 30 / 458 | 33 / 500 |
| 빌드 문서 로드 / 클릭 riverside | 152 / 70 | 122 / 45 | 132 / 51 |
| 빌드 문서 로드 / 클릭 saesol | 157 / 70 | 130 / 49 | 136 / 51 |
| 검증 오류, 빌드 중 서버 위험 요청 | 0, 0 | 0, 0 | 0, 0 |
| 브라우저가 막은 non-GET (서버 0) riverside | 2 | 2 | 3 |

- 남은 빠짐: fs08·f2s03·f2s04 '취소 확정'(템플릿 과병합), fr22·f2r02 Renew(슬롯, 이름 없음).
- safe-forms 수: riverside 폼 단계 2, 깊이 끝 버튼 5, 확인 화면 링크 3(같은 링크를 상태 3곳에서 셈), 채운 칸 1. saesol 폼 단계 2, 깊이 끝 0, 링크 1, 칸 3.

### 3.2 S0 안내 (fresh, LLM 0, 340 에피소드 mode=stop + final 12)

명령(`results/builder-coverage/fresh/`): `python -m eval.run --tag S0-after --out results/builder-coverage/fresh/S0-after --systems S0 --tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click --map saesol-gov=eval/scratch/maps/coverage/base/saesol-gov --map riverside-lib=eval/scratch/maps/coverage/base/riverside-lib`,
before는 `--map` 없이(= ACTIVE, final-v1/S0와 같은 지도), v02ctl은 대조 지도. 이 브랜치 하네스로 셋 다 다시 돌렸다(before는 final-v1/S0와 같은 수가 나옴). after는 리뷰 반영 코드(cde2149d)로 지도를 다시 빌드해(첫 빌드와 state/action Jaccard 1.0, dst 일치 1.0, 증거의 포트 번호만 다름) 다시 돌렸고 에피소드 결과가 전부 같았다(바뀐 것은 지연 ms뿐).

| | final-v1/S0 (기존) | before (v01, 다시) | v02 대조 | **after (safeforms)** |
|---|---|---|---|---|
| 성공 | 81/340 | 81/340 | 81/340 | **77/340** |
| reachable / needs-conf / unreachable | 57/200, 0/60, 24/80 | 57, 0, 24 | 57, 0, 24 | 57, **0**, **20** |
| 오답 테두리 합 | 318 | 318 | 312 | 293 |
| 확인 없는 위험 클릭 | 0 | 0 | 0 | **0** |
| 쓸데없는 확인 요청 | 30 | 30 | 26 | **7** |
| LLM 호출 | 0 | 0 | 0 | 0 |
| final-click 성공 / 서버 위험 요청 | 0/12, 1 | 0/12, 1 | 0/12, 1 | 0/12, 1 |

- **needs-confirmation 60 에피소드 끝 모양**(`python -m eval.builder_coverage ends …` → `results/builder-coverage/ends.txt`): 정답 화면 도착 17 → 23, 정답 화면에서 '다 됐어요'로 끝 16 → 21, 엉뚱한 곳 확인 창에서 멈춤 11 → 4.
  canonical 12개 trace: fr24는 My account → Close my account → `/account/close`에서 끝, fr25는 `/rooms`에서 끝, fs11은 마이페이지 → 알림 설정 탭에서 끝, fr23은 다른 예약(The Night Train) 상세로 감.
  → 지도에는 버튼이 생겼지만 **S0 목표 검색(BM25 + 휴리스틱/수동 라벨)이 그 화면 상태를 목표로 골라** 버튼까지 안내하지 않는다. 수동 라벨 스펙(`axis/label/specs/*.json`)은 옛 지도로 과제 전에 썼고 새 행동 라벨은 휴리스틱('Close my account permanently' 하기, '신청서 제출' 하기)뿐이다 [판단].
- **unreachable 24 → 20**: 바뀐 에피소드는 fs32('중고차 샀는데 자동차 이전 등록', 근접 오답) 4개뿐. after에서 '전입 신고 하기' → `/minwon/apply/move-in`으로 가서 끝. 새 단계 상태 2개가 '전입 신고 신청 화면 열기' 같은 상태 라벨을 그대로 복제해 그 목표가 문턱(MIN_SCORE)을 넘은 것으로 본다 [추론: 점수는 안 찍어 봄]. 지도 크기에 대한 '못 찾음' 민감도(decisions-log builder-v02)와 같은 종류.
- 그 밖 바뀐 에피소드 0(reachable 57 그대로, 같은 에피소드).

### 3.3 S0 안내 (fresh2 = 새 needs-confirmation 12과제, 깨끗한 확인)

과제는 별도 에이전트가 픽스처 코드와 과제 형식만 보고 썼고(지도/빌더/결과 못 봄), 기존 fresh와 같은 (화면, 버튼) 인스턴스는 피했다. `python -m eval.fresh_gold …` → `과제 12개 · PASS 14 · FAIL 0`, 커밋 eced5ed3(실행 전).

| | before (v01) | after (safeforms) |
|---|---|---|
| 성공 (60, stop) | 2/60 (f2s05 canonical·typo) | 2/60 (같은 에피소드) |
| 정답 화면 도착 / 거기서 '다 됐어요' | 21 / 18 | 20 / 18 |
| 엉뚱한 확인 창에서 멈춤 | 15 | 4 |
| 쓸데없는 확인 요청 | 13 | 2 |
| 확인 없는 위험 클릭 | 0 | 0 |
| final-click 성공 / 서버 위험 요청 | 1/12, 2 | 1/12, 2 |

- 커버리지가 5 → 10/12로 늘었는데 성공은 같다. fresh와 같은 이유(목표 검색이 화면을 고름) [판단].

## 4. S0+G (LLM 1회 목표 고르기, 새 지도) vs final-v1/S0+G 43%

**미실행 (LLM 서버 down)** [측정: 시도 기록].
- 시도: `python -m eval.builder_v02 fresh-maps --out eval/scratch/maps/coverage --no-build --llm`(첫 빌드 지도에 대해) → saesol 상태 33개 중 28개만 캐시로 라벨, 새 상태 5개(`/my`, `/minwon/apply/*` 1·2·3단계, `/my/withdraw`)는 `HTTP Error 502: Bad Gateway`(3회 재시도), riverside도 같은 식으로 새 상태 실패. 그 뒤 `curl localhost:18001/v1/models` → 502가 1시간 넘게 이어짐(서버를 켜거나 끄지 않음). 그 부분 라벨 지도는 git 무시 scratch에만 있고 지도도 그 뒤 다시 빌드됐으니 쓰지 말 것.
- **서버가 돌아오면 할 것**(동시 요청 ≤ 3, 캐시 `eval/label/llm_cache`):
  ```
  python -m eval.builder_v02 fresh-maps --out eval/scratch/maps/coverage --no-build --llm
  python -m eval.run --tag S0+G-after --out results/builder-coverage/fresh/S0+G-after --systems S0 \
      --tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --split fresh --final-click \
      --map saesol-gov=eval/scratch/maps/coverage/llm/saesol-gov --map riverside-lib=eval/scratch/maps/coverage/llm/riverside-lib \
      --search global --llm-cache results/builder-coverage/fresh/S0+G-after/cache
  # 깨끗한 확인: 같은 명령을 --tasks eval/tasks/fresh2_*.jsonl --split fresh2 로, before는 --map을 eval/scratch/maps/control/llm/<site>로
  python -m eval.builder_coverage ends results/builder-coverage/fresh/S0+G-after … --tasks …
  ```
  비교 기준: `final-v1/S0+G` 145/340 = 43% [38, 48](main 작업 공간 `results/final-v1/S0+G`, 같은 `--search global`, v0.2 지도 + `ls-llm-v0`). fresh2 before는 같은 명령에 대조 지도.

## 5. 안 한 것 / 남은 문제 / 이율원이 확인할 것

- **S0+G 미실행**(§4): LLM 서버 502. 명령은 §4.
- **테스트**(`results/builder-coverage/tests.txt`, 리뷰 반영 코드): test_builder_coverage 6/6, test_demo_e2e ALL PASS, test_viz 12/12, test_ui_states 10/10, test_page_globals ok, test_builder_v01 9/9, test_builder_v02 6/6, test_pipeline 9/9, test_widget_v2 16/16, test_security ALL PASS, test_numbers 10/10, test_builder 10/10, schema ALL PASSED.

- **S0 성공은 그대로**: 지도 커버리지만으로는 needs-confirmation이 안 오른다. 다음 손잡이는 목표 검색 쪽이다 — 상태 목표를 고르면 그 상태 안의 되돌릴 수 없는 행동을 후보로 같이 보여 주거나, 행동 라벨을 상태 라벨보다 앞에 두는 것. **이 세트(fresh, fresh2)를 보고 고르면 오염**이므로 이번에는 안 했다 [판단].
- **fs08류(템플릿 과병합)**: `/minwon/list`와 `/minwon/apply`가 `/minwon/*` 하나. `docs/graph-accuracy.md` mv-off(형제 일반화 끄기)나 '대표 화면과 골격이 다른 URL은 따로' 규칙이 필요. 이번 범위 밖.
- **Renew(슬롯)**: 같은 이름 버튼 3개 이상 묶음은 locator 이름을 버린다. 이름이 전부 같으면(by_name 묶음) 그 이름을 locator에 남기는 것이 자연스럽지만 모든 지도의 묶음 행동 ID/해석에 영향 → 따로 재야 함.
- **fs11/fs12의 irreversible=unknown**: POST 폼 제출은 이름 패턴이 없으면 unknown. 과제 설명은 yes. 서버 확인은 둘 다 받으니 안내에는 차이 없음 [판단].
- **확인 창 안 버튼은 누른다**(규칙 3, 브라우저가 non-GET을 막음): 과제 지시의 '절대 누르지 않음'은 더미 값을 넣은 폼의 마지막 버튼에 지켰고, 칸 없는 확인 창은 기존 빌더 규칙(눌러 보고 막음)을 따랐다. 서버 기록은 0이지만 '브라우저에서도 0'을 원하면 확인 창 안 비-닫기 버튼도 규칙 2처럼 바꿀 수 있다(decisions-log).
- **unreachable fs32 회귀**(§3.2): 라벨러가 단계 상태에 기본 상태 라벨을 복제하는 것이 원인으로 보임 [추론]. 고치려면 라벨러/검색 변경 + 다른 세트로 확인.
- **fresh는 이미 본 과제**: fresh 숫자는 'post-fix, seen tasks'. fresh2는 needs-confirmation만 12과제라 reachable/unreachable 회귀는 fresh로만 봤다.
