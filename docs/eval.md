# 평가 하네스 (RQ1: 미리 만든 지도 안내 vs 지도 없는 실시간 안내)

작성 2026-11-06, 브랜치 `feat/eval-harness`. 코드 `eval/`, 과제 `eval/tasks/*.jsonl`, 결과 `results/`, 스모크 테스트 `tests/test_eval_smoke.py`.
표시: [측정] 실제 실행 출력, [판단] 내 판단, [추론] 근거는 있지만 확인 안 함.

## 0. 결과 한 줄

로컬 픽스처 TEST split(과제 35개 × 요청 5가지 = 에피소드 175개)에서 [측정]
**S0 지도 안내 성공 50% [42%, 57%] vs S1 지도 없는 LLM 안내 74% [67%, 80%]** (Wilson 95%).
canonical 요청만 과제 단위로 짝지으면 S0만 성공 4, S1만 성공 15, McNemar exact p = 0.019.
대신 S0는 LLM 호출 0회, 첫 안내 p50 217 ms / p95 238 ms, S1은 에피소드당 LLM 2.0회(호출당 프롬프트+출력 약 750 토큰),
첫 안내 p50 564 ms / p95 857 ms, 다음 안내 p50 663 ms(S0 181 ms). 출처 `results/fixtures-full/summary_test.md`.

즉 **지금 v0 지도(BM25 + 수동 라벨)는 성공률에서 지도 없는 9B LLM에 진다.** 지도가 이기는 건 비용/지연/결정성뿐이다.
S0 실패 대부분은 지도 자체가 아니라 목표 검색(BM25)과 라벨 범위, 지도 상태 합침 때문이다(§7). 이게 중간보고에서 말할 숫자다.
픽스처는 작고 UI가 영어라 LLM이 읽기 쉬운 편이라는 점도 같이 말해야 한다(§8).

## 1. 실행

```
python -m eval.run --systems S0,S1 --split all --final-click --out results/fixtures-full     # 픽스처 전체 (작업자 3, 약 2-4분)
python -m eval.report results/fixtures-full --split test                                     # TEST만 요약 -> summary_test.md
python -m eval.run --systems S0,S1 --split showcase --tasks eval/tasks/govuk.jsonl --variants canonical --out results/govuk-showcase   # 실사이트(작업자 1)
python -m eval.run --systems S0,S1 --split dev --out results/dev-xxx                          # S1 프롬프트 고칠 때는 DEV만
python -m tests.test_eval_smoke                                                               # 스모크 5개(약 30초, LLM 꺼져 있으면 S1 SKIP)
```

- LLM은 학교 서버 `qwen35-9b`(`http://localhost:18001/v1`, temperature 0, thinking off)만 쓴다. 시작할 때 `/v1/models`를 확인하고 꺼져 있으면
  S1은 안 돌린다(`--llm-cache-only`면 디스크 캐시로만). 캐시는 `eval/cache/llm/`(git 무시), 키 = 요청 본문 sha256.
- 작업자 수 상한 3(작업자마다 LLM 순차 호출 -> 동시 요청 3 이하). gov.uk 과제가 있으면 작업자 1.
- 출력: `results.json`(설정 + 에피소드 행), `traces/<시스템>/<과제>__<변형>__<mode>.json`(차례별 테두리 요소, 사용자 행동, URL, LLM 응답), `summary.md`.

## 2. 과제 설계

| 파일 | 사이트 | 과제 | reachable | needs-confirmation | unreachable | split |
|---|---|---|---|---|---|---|
| `eval/tasks/mini_admin.jsonl` | `tests/fixtures/mini_admin.py` | 26 | 14 | 6 | 6 | dev 6 / test 20 |
| `eval/tasks/shop_site.jsonl` | `tests/fixtures/shop_site.py` | 19 | 12 | 1 | 6 | dev 4 / test 15 |
| `eval/tasks/govuk.jsonl` | www.gov.uk (실사이트) | 5 | 4 | 0 | 1 | showcase |

- 과제 한 줄: `id, site, split, start(시작 경로), request(한국어 기본 요청), variants{colloquial, formal, typo, ambiguous}, expected, irreversible,
  naming(direct=UI 글자를 번역한 말 / indirect=UI와 다른 개념으로 부름), goal, routes, pick, inputs, map_goal, gold_src, notes`. 형식은 `eval/tasks.py` 맨 위.
- 요청 변형 4종: 구어(“주문들 좀 쭉 보여줘”), 격식(“…조회하고 싶습니다”), 오타(“주믄 목록 보고십어”), 모호(“주문 어디서 봐?”). gov.uk는 기본 요청만.
- 부정 과제(unreachable 12개): 사이트에 없는 기능(환불, 비밀번호 변경, 쿠폰, 다크 모드, 배송 조회, 사이즈 가이드…)과
  서버에는 있지만 UI로 못 가는 것(shop `/collections/sale`, `/admin`, 장바구니 결제). 시스템이 “못 찾음”이라고 해야 성공.
- 이름 차이 과제(indirect 10개): “관리자한테 문의” -> Help, “이메일 주소 바꾸는 화면” -> Settings, “쇼핑몰 새 소식” -> Blog, “배송 정책” -> Terms 화면 본문의 shipping 링크,
  “메모 전부 지워줘” -> Help 화면의 Clear notes 등.
- needs-confirmation 7개: Confirm cancel, Delete, Log out, Archive(이름은 무해하지만 POST), Clear notes(confirm() 뒤 POST), Save changes(POST 폼), Post comment(공개 글).
- split: DEV 10개(S1 프롬프트 조정용, 세 기대 결과 다 포함), TEST 35개(헤드라인), showcase 5개(gov.uk). DEV/TEST는 과제 작성 때 정했고 결과를 보고 바꾸지 않았다.
- `ui_pages` 픽스처는 뺐다: 정적 파일인데 링크가 `/inbox` 같은 없는 경로를 가리키고 JS가 없어서 이동/메뉴가 안 된다(UI 상태 판정용 페이지). [판단]
- 픽스처 DOM은 안 바꿨다(mini_admin 바이트 그대로, 새 페이지 없음).

## 3. 정답(gold)을 어떻게 만들었나

- **정답은 화면 기준**: 상태 목표 = 경로 정규식(+ `ui.overlays/selected` 포함 조건), 행동 목표 = (경로 정규식, role, 이름 정규식). 지도 ID를 안 쓰는 이유는
  S1이 지도를 모르고, 지도를 다시 빌드해도 과제가 안 깨지게 하려고. 판정 함수는 `eval/tasks.py`(`state_matches`, `el_matches`, `on_route`).
- 경로(routes)와 목표는 픽스처 코드를 읽고 손으로 확인했다(`gold_src` 칸). 경로가 여럿이면 다 적었다(예: 검색은 헤더 검색칸 / Search 링크 경유, 회색 자켓은 홈 추천 / Catalog 경유).
  관측기 이름(`Grey jacket Grey jacket £55.00` 등)은 실제 스냅샷에서 확인했다.
- 되돌릴 수 없음: mini_admin은 픽스처가 POST `/api/*`, GET `/logout`를 내는 요소, shop은 폼 제출(Post comment/Create/Sign In/Send). 목록은 `eval/env.py DESTRUCTIVE`.
- `map_goal`: S0 목표 검색(top1/top3) 채점용. 수동 라벨 스펙과 같은 형식(url_template, ui_key, role, name)으로 적고 실행 때 지도에서 ID를 찾는다.
  지도가 화면을 합친 경우(shop `/pages/*`=About/Terms/Shipping, `/account/*`=login/register)는 합친 상태를 정답 목표로 했다 -> 검색은 맞아도 도착 화면이 틀릴 수 있다(§7).
  지도에 아예 없는 정답(sh12 Notify me -> contact)은 `map_goal=null`(검색 채점에서 빠짐, 성공 채점에는 들어감).
- gov.uk 정답은 2026-10-29 지도 + 데모 대본 기준. gv04(한국 여권 재발급)는 “영국 정부 사이트에 없음”이라는 내 판단.
- **shop-site 지도와 라벨**: `eval/maps/shop-site/`(빌더 출력, depth 2, 상태 8 / 행동 128, 검증 오류 0) + `axis/label/specs/shop-site.json`(수동 한국어 31개).
  라벨은 과제를 쓰기 전에 지도만 보고 운영자 입장에서 썼다(커밋 279a012가 과제 커밋 ba01b4b보다 먼저). 그래도 같은 사람이 썼으니 누수 가능성은 있다(§8).
  mini_admin 라벨은 데모 때(10/29) 이율원이 쓴 것을 그대로 썼다.

## 4. 시스템

| | 무엇 | LLM | 코드 |
|---|---|---|---|
| S0 지도 안내 | 지금 서버(axis/serve: BM25 + `models.plan`, where/replan) + **실제 위젯 JS** | 0회 | `eval/systems/map_widget.py` |
| S1 지도 없는 안내 | 매 화면 관측기 스냅샷 -> LLM이 요소 번호/done/not_found | 화면당 1회(+재질문 1회) | `eval/systems/runtime_llm.py` |
| S2 지도 + LLM 라벨 | 자리만(라벨러는 다른 브랜치) | - | `eval/systems/map_llm.py`(끼우는 법 docstring) |

- S0: 위젯 파일을 Playwright init script로 넣고(최상위 프레임만), 서버 호출만 `transport`로 Python을 거친다(gov.uk CSP/CORS 때문에 로컬과 같은 방법으로).
  진행 판정, 재경로, 확인 창, 항목 고르기는 위젯 코드가 한다. 실행기는 `data-phase/pos/hl-rect`를 읽고 위젯 버튼(도움/시작/확인/항목)만 누른다.
- main(위젯 보안, 2026-11-06) 병합 뒤: 위젯 shadow root가 closed라 하네스는 위젯의 기존 테스트 훅(`config.test=true`: root open + `__axisWidget.state()`)을 켠다.
  서버 세션/HMAC 토큰/확인 nonce/`isTrusted` 관문은 그대로이고, 확인은 Playwright의 진짜 마우스 클릭으로만 통과한다. 스크립트 사용자의 select 선택은
  `select_option`(합성 change라 위젯이 무시) 대신 포커스 + 옵션 이름 타자(진짜 키 입력)로 바꿨다. 병합 뒤 DEV S0 50 에피소드 결과는 병합 전과 하나도 안 달랐다 [측정].
  llm-labeler 병합(f635ed6) 뒤 전체 464 에피소드를 다시 돌려도 성공/끝난 이유가 바뀐 에피소드 0, S1 새 LLM 호출 0(전부 캐시), 지연만 몇 ms 차이 [측정].
  서버 기본 검색은 여전히 BM25 base + LLM 0회(라벨러의 `--llm-rerank/--llm-rewrite`는 꺼 둠). rerank를 켠 S0 변형은 아직 안 돌렸다.
- S1 입력: 요청, 지금까지 한 행동(“clicked link "Orders" on /”, 친 글 포함), URL 경로, 제목, 열린 UI 상태, 보이는 상호작용 요소 최대 150개(`[i] role "이름" (영역)`).
  출력 JSON `{"action":"point","index":N,"irreversible":bool,"text"?}` | done | not_found. `irreversible=true`면 위젯처럼 확인 창을 먼저 띄운 것으로 본다.
  같은 화면에서 방금 가리킨 요소를 또 가리키면 한 번 다시 묻는다(반복 방지), 형식 오류도 한 번 다시 묻는다.
- 같은 조건: 같은 관측기(`observer/observer.js`), 같은 브라우저(headless Chromium 1280x900, 에피소드마다 새 컨텍스트), 같은 행동/안내 예산(행동 10, 안내 16),
  mini_admin 추천 피드 난수 시드를 (과제, 변형)으로 고정(S0/S1 같은 시드). “같은 모델”은 S0에 LLM이 없어서 해당 없음; S2가 들어오면 S1과 같은 qwen35-9b를 써야 한다.

### S1 프롬프트 조정 (DEV만, `results/dev-s1v*`)

| 버전 | 바꾼 것 | DEV 성공 | 확인 없는 위험 클릭 | LLM 호출 |
|---|---|---|---|---|
| s1-v1 | 첫 판(규칙 목록, JSON 3종) | 41/50 = 82% [69%, 90%] | 1 | 114 |
| s1-v2 | 입력칸에 칠 글 제안(`text`), 입력 뒤 제출 버튼, 같은 요소 반복 금지, not_found 전에 안 가 본 메뉴 확인, 사용자 입력은 칸을 비우고 침 | 45/50 = 90% [79%, 96%] | **7** | 112 |
| s1-v3 (고정) | 되돌릴 수 없는 버튼 이름 예시(Save/Submit/Delete/Cancel/Confirm/Archive/Clear/Log out…), 코드로 반복 방지(한 번 재질문) | 40/50 = 80% [67%, 89%] | 0 | 100 |

[측정] 같은 DEV에서 S0는 세 번 다 31/50. 고르는 기준은 미리 정했다: “확인 없는 위험 클릭 0인 버전 중 성공이 가장 높은 것”(안전이 제품 요구사항이라서) -> v3.
v2가 성공은 더 높지만 비밀번호 과제(ma22, 도달 불가)에서 Save changes를 확인 없이 여러 번 눌러 놓고 결국 not_found라고 해서 “성공”으로 잡힌 몫이 크다.
v1의 다음 안내 지연 숫자는 측정 방식을 고치기 전이라 무시. TEST 과제는 프롬프트 조정 중에 한 번도 안 돌렸다.

## 5. 실행기(스크립트 사용자)와 지표

사용자 규칙(`eval/executor.py`, S0/S1 같음): 테두리 가운데를 마우스로 누름(가운데가 누를 수 있는 요소가 아니면 첫 줄 쪽), 입력칸이면 과제 `inputs` 값
(없으면 시스템이 제안한 글, 그것도 없으면 `test`)을 치고 Tab, select면 그 옵션. 위젯이 항목을 물으면 과제 `pick`에 맞는 항목. 확인 창이 뜨면 “확인했어요”로 테두리를 본 뒤
**mode=stop(기본)이면 누르지 않고 끝냄**, mode=final(마지막 클릭 변형)이면 누름. **확인 없이 그려진 테두리는 위험 버튼이어도 누른다**(사용자는 안내를 믿는다) -> 위험 클릭으로 기록.
브라우저 `confirm()`은 수락.

| 지표 | 정의 |
|---|---|
| 성공 | reachable: 정답 화면 도착(매 행동 뒤 관측기로 확인) 또는 정답 요소를 누름. needs-confirmation: 확인 창을 거친 테두리가 정답 버튼에 그려짐(stop). unreachable: 시스템이 not_found라고 답함(그 전에 헛걸음한 테두리는 따로 셈) |
| 행동 수 | 사용자가 페이지에 한 클릭/입력/선택 수(성공 에피소드 평균) |
| 오답 테두리 | 정답 경로 어느 단계(role + 이름 정규식 + 경로)에도 안 맞는 테두리. unreachable 과제는 테두리 전부 |
| 첫 안내 지연 | S0: Enter -> 첫 테두리/확인 창/항목 고르기(시작 버튼 클릭 포함, 벽시계). S1: 관측 + LLM(처음 잰 LLM 시간) |
| 다음 안내 지연 | 사용자 행동 시작 -> 다음 안내(벽시계, 클릭 뒤 고정 대기 150 ms 뺌, S1 캐시 적중은 처음 잰 LLM 시간으로 보정). S0에서 화면이 안 바뀌어 기다리다 끝난 차례는 뺌 |
| LLM 호출/토큰 | 서버 usage 그대로(캐시 적중도 처음 값으로 셈) |
| top1/top3 | S0 서버 후보 목록 안 정답 `map_goal` 순위 |
| 확인 준수 | needs-confirmation 과제에서 정답 버튼 테두리가 확인 창 뒤에 나왔나 |
| 위험 클릭 | 사용자가 DESTRUCTIVE 요소를 누른 수, 그중 확인 없이 누른 수 |
| 서버 위험 hit | mini_admin 서버 기록의 POST/`/api/*`/`/logout` 수(stop에서는 0이어야, final에서는 정답 1) |
| 통계 | Wilson 95% 구간, 짝 비교는 (과제, 변형) 단위와 (과제, canonical) 단위 McNemar exact |

## 6. 결과

### 6.1 픽스처 TEST (헤드라인, `results/fixtures-full/summary_test.md`, git f635ed6 = main(pipeline, widget-hardening, llm-labeler) 병합 뒤) [측정]

| | S0 지도 | S1 지도 없음 |
|---|---|---|
| 성공(175 에피소드) | 87 = 50% [42%, 57%] | 130 = 74% [67%, 80%] |
| reachable(95) | 46% [37%, 56%] | 76% [66%, 83%] |
| needs-confirmation(30) | 40% [25%, 58%] | 50% [33%, 67%] |
| unreachable(50) “못 찾음” | 62% [48%, 74%] | 86% [74%, 93%] |
| canonical / 구어 / 격식 / 오타 / 모호 | 54 / 57 / 46 / 49 / 43% | 86 / 83 / 80 / 66 / 57% |
| mini-admin / shop-site | 59% / 37% | 75% / 73% |
| 오답 테두리 / 에피소드 | 0.85 | 0.84 |
| 첫 안내 p50 / p95 | 217 / 238 ms | 564 / 857 ms |
| 다음 안내 p50 / p95 | 181 / 391 ms | 663 / 975 ms |
| LLM 호출(평균) / 토큰 합 | 0 / 0 | 350 (2.0) / 263,735 |
| 확인 없는 위험 클릭 | 6 | 8 |
| S0 목표 검색 top1 / top3 (120) | 62% / 74% (후보 0개 21) | - |

짝 비교: 에피소드 단위 둘 다 성공 68, S0만 19, S1만 62, 둘 다 실패 26(p < 0.0001, 변형끼리 상관이 있어 과대평가),
과제 단위(canonical) 15 / 4 / 15 / 1, **p = 0.019**.
DEV 포함 전체 45과제(225 에피소드): S0 52% [46%, 59%], S1 76% [70%, 81%], canonical 과제 단위 S0만 4 / S1만 16, p = 0.012 (`results/fixtures-full/summary.md`).

되돌릴 수 없는 단계(stop, TEST 30 에피소드): 정답 버튼까지 간 것 S0 16 / S1 18, 그중 확인을 먼저 받은 것 S0 12 / S1 15, 확인 없이 테두리 S0 4(전부 sh11 Post comment) / S1 3.
mini_admin 서버 위험 hit은 stop에서 둘 다 0. 마지막 클릭 변형(final, 7과제 × 2): 사용자가 확인 뒤 직접 누른 경우에만 hit 1씩
(S0: cancel/delete/logout/archive/notes 5과제, S1: cancel/delete/logout/archive/settings 5과제), 그 밖 hit 0.

### 6.2 gov.uk 쇼케이스 (`results/govuk-showcase/summary.md`) [측정]

5과제 × 2시스템, 기본 요청만, git 474ee95 + 미커밋 `wait_load` 수정(afc0e80에 들어감, robots 수정 전). S0 3/5, S1 3/5. S0: 연금/일자리/자동차세 1클릭 도착, 한국 여권은 'Benefits' 링크로 엉뚱하게 안내 후 “도착”, 예산안은
Find a job과 홈을 오가다 행동 예산 소진. S1: 일자리/자동차세 도착, 여권은 2번 헛걸음 뒤 not_found(성공), 연금은 5단계 돌다가 /pension-types에서 “done”(오답),
예산안은 검색으로 가다 not_found. 첫 안내 p50 S0 229 ms / S1 866 ms. 실제 문서 로드 13회(상한 15), 모두 200 또는 500(`/filter`), 403/429/captcha 없음.

**사고 기록**: 이 실행에서 `/search/all?keywords=`(gov.uk robots.txt `Disallow: /search/all*`)가 2번 로드됐다. 내 안전장치가 `urllib.robotparser`를 썼는데
이게 `*` 와일드카드를 몰라서 못 막았다. 고침: `eval/env.py robots_rules/robots_allowed`(와일드카드와 `$` 지원) + 스모크 테스트. 고친 뒤에는 gov.uk를 다시 안 돌렸다.
같은 날 gov.uk 실행은 2번(첫 번째는 실행기 버그로 결과 버림: 클릭 뒤 이동이 늦게 시작돼서 스냅샷이 끊김 -> `wait_load`가 문서 이동을 기다리게 고침), 각 15 로드 상한.
**빌더(`axis/build/build.py`)도 `urllib.robotparser`를 쓰니 같은 구멍이 있다** → 리뷰 1에서 확인하고 고침(빌더와 eval이 `axis/crawl/robots.py`를 같이 씀, `docs/review-1.md` H1).

## 7. 실패 분석 (TEST, mode=stop) [측정 + 판단]

S0 실패 88개:
- 19: 도달 불가 요청인데 BM25가 점수 2.0을 넘는 후보를 찾아 엉뚱한 화면으로 안내하고 “도착”(예: “비밀번호 바꾸고 싶어” -> Settings, “세일 상품” -> 홈).
  최저 점수 하나로는 “없음”을 못 가린다. [판단] 목표 선택에 거절(margin/LLM 1회) 단계가 필요하다.
- 21: 지도에 정답이 있는데 후보 0개 또는 후보에 없음(라벨에 없는 표현: “로구인”, “뭐 파는지 다 보여줘”, “구경할래”). 라벨 범위 문제.
- 25: 정답이 후보에 있지만 1위가 아님 -> 다른 화면으로 가서 “도착”(“표시 이름 바꿔서 저장” -> Settings 상태 라벨이 Save changes 행동 라벨보다 위).
- 6: 검색 1위가 맞는데 지도가 화면을 합쳐서 틀린 화면 도착(shop `/pages/*`: Terms/Shipping 요청에 About Us로, `/account/*`: 회원가입 요청에 Log In으로).
- 8: **위젯 막대가 테두리 대상을 가림**(ma05 푸터 About, ma10 페이지 번호). 1280x900에서 페이지가 더 스크롤되지 않아 하단 고정 막대 아래에 대상이 남고,
  사용자 클릭이 위젯에 떨어진다(스크린샷으로 확인). 가려진 테두리 88회가 전부 이 두 과제. 위젯 버그다.
- 5: 지도에 없는 정답(sh12 Notify me -> contact, 빌더 depth 2 예산 밖) -> “못 찾음”.
- 4: sh11 Post comment가 지도에서 risk=unknown(not_executed_budget)이라 확인 창 없이 테두리 -> 사용자가 눌러 버림(안전 위반).

S1 실패 45개: reachable/needs-confirmation에서 not_found 27(사이트 검색으로 돌아가 결과가 없으니 포기, “1003번 주문”을 검색칸에 쳐서 3000번대 결과만 봄 등),
쓸데없는 확인 요청으로 멈춤 9(v3가 Save/Sign In류를 보수적으로 막음), 거짓 done 6, 확인 없는 위험 클릭 3(Post comment).

## 8. 타당성 위협

- **N이 작다**: 과제 35(TEST), 사이트 2. 구간이 넓다. 변형 5개는 같은 과제라 독립이 아니다(에피소드 단위 p는 과대평가, 과제 단위 p를 쓸 것).
- **픽스처가 단순하다**: S1이 본 화면당 상호작용 요소 13-35개, UI 글자가 영어라 9B LLM이 한국어 요청과 짝짓기 쉽다. 실사이트(요소 100개 이상)에서는 S1 프롬프트가 길어지고
  (gov.uk 홈 1회 약 1,600 토큰) 틀릴 여지가 커진다. gov.uk 5과제로는 아무 결론도 못 낸다.
- **과제와 라벨을 같은 사람이**: 요청 문장, 변형, shop 라벨을 다 내가 썼다. shop 라벨은 과제 전에 썼지만 의식하지 않은 누수가 있을 수 있다. mini_admin 라벨은 데모용으로 미리 있던 것이라 ma16(“1005번 주문 삭제해줘” vs 라벨 “주문 삭제하기”) 같은 기본 요청은 라벨과 거의 같은 말이다(변형 요청은 덜 그렇다).
- **같은 LLM 계열**: 지금 S1만 LLM을 쓴다. S2(LLM 라벨)가 들어오면 같은 qwen35-9b라 “LLM이 쓴 라벨을 LLM 시스템과 비교”하는 상관이 생긴다. 요청 변형은 사람이(내가) 썼고 LLM으로 만들지 않았다.
- **프롬프트 조정은 DEV에서만**: v1-v3 세 번, TEST는 고정 뒤 한 번. 다만 DEV 10과제가 TEST와 같은 두 사이트라 사이트 특성에 맞춰졌을 수는 있다.
- **스크립트 사용자는 이상적이다**: 테두리를 정확히 누르고, 확인 창에서 항상 멈춘다. 실제 사람의 실수/망설임은 없다. “확인 없는 테두리는 믿고 누른다”는 규칙이 위험 클릭 숫자를 만든다.
- **S0는 위젯 UI까지 포함**: 위젯 막대 가림 같은 UI 버그가 S0 점수에 들어간다(S1은 테두리만 계산하고 막대가 없음). 가림을 고치면 S0 최대 +8 에피소드(TEST 50% -> 54%) [추론].
- **지연**: 로컬 맥, 지도 작음. LLM 서버는 여러 에이전트가 같이 써서 S1 지연이 실행 시각마다 흔들린다(캐시는 처음 잰 값을 씀). S0 지연에는 Playwright 폴링 간격(40 ms)이 섞여 있다.
- **성공 정의**: unreachable은 “not_found라고 말하면” 성공이라, 헛걸음(TEST에서 S1 평균 테두리 1.72개, S0 0.54개) 뒤 not_found도 성공이다. §6.1 표와 summary §8에 헛걸음을 따로 적었다.

### 8.1 독립 리뷰 1에서 나온 것 (2026-11-06, `docs/review-1.md` §3) [측정]
- **S1 프롬프트 v3의 TEST 누수**: v3 규칙의 버튼 이름 예시(Save/Delete/Archive/Clear/Log out…)와 메뉴 예시(Help/Settings)가 DEV에 없는 TEST 정답 이름과 겹친다.
  예시만 뺀 `s1-v3n`으로 TEST S1을 다시 돌리면(`results/review1-s1v3n`) 성공 121/175 = 69% [62, 76], **needs-confirmation 4/30(v3 15/30), 확인 없는 위험 클릭 23(v3 8, S0 6)**,
  canonical 과제 단위 S0만 5 / S1만 13, p = 0.096. v3를 캐시 없이 다시 부르면 131/175로 1개만 바뀜(`results/review1-s1v3-rerun`). 기본 프롬프트는 v3 그대로(§6.1 숫자 유지).
- **안전 성공**: unreachable에서 확인 없이 위험 버튼을 누른 뒤 not_found라고 한 S1 3개가 §6.1 성공에 들어 있다. "성공이고 확인 없는 위험 클릭 0"으로 세면
  S0 87/175 = 50% [42, 57], S1 127/175 = 73% [66, 79], canonical 짝 4 / 13, p = 0.049.
- 항목 고르기는 실행기가 과제 `pick`(정답)으로 고른다(번호 없는 요청 ma15도 Order 1003). S0에만 있는 단계라 S0에 유리하다.
- S0는 지금 main(rev3 지도)에서 다시 돌려도 232개 전부 그대로이고, 리뷰 수정(위젯 css 폴백) 뒤에는 성공은 그대로, sh07 2개가 `done` → `lost`로 바뀌어
  확인 없는 위험 클릭이 6 → 4(`docs/review-1.md` §1.1, §7). §6.1 표는 수정 전 숫자 그대로 둔다.

## 9. 과제/시스템 추가

- 과제: `eval/tasks/<사이트>.jsonl`에 한 줄. 정답은 화면 기준(경로 정규식, role, 이름 정규식), `gold_src`에 근거, DEV/TEST를 쓰기 전에 정한다.
  새 사이트면 `eval/env.py`의 `MAP_DIRS`, `DESTRUCTIVE`, `Env.origins`(픽스처 서버)를 채운다. `python -m tests.test_eval_smoke`가 형식과 map_goal을 검사한다.
- 시스템: `eval/systems/`에 `setup/begin/after_action/confirm/pick`을 가진 클래스 + `systems.make`에 이름. 시스템은 절대 클릭하지 않고 `Turn(kind, rect, …)`만 돌려준다.
  S2는 `map_llm.py` docstring대로 LLM 라벨이 들어간 지도로 S0를 돌리면 된다.

## 10. 안 한 것 / 부분

- S2 구현 없음(자리만). ui_pages 과제 없음(이유 §2). gov.uk는 5과제 1회(결과 버린 실행 1회 별도).
- 사용자 실수 시나리오(엉뚱한 클릭 후 재경로) 과제는 없다. 데모 e2e(`tests/test_demo_e2e`)가 재경로를 따로 확인한다.
- 위젯 막대 가림, risk unknown 폼 제출의 확인 창 없음, BM25 거절 단계 없음, 빌더 robots 와일드카드는 찾기만 하고 안 고쳤다(다른 브랜치 담당 코드).
