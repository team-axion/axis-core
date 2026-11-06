# 평가 하네스 (RQ1: 미리 만든 지도 안내 vs 지도 없는 실시간 안내)

작성 2026-11-06, 브랜치 `feat/eval-harness`. 코드 `eval/`, 과제 `eval/tasks/*.jsonl`, 결과 `results/`, 스모크 테스트 `tests/test_eval_smoke.py`.
표시: [측정] 실제 실행 출력, [판단] 내 판단, [추론] 근거는 있지만 확인 안 함.

## 0. 결과 한 줄

**2026-11-06 갱신(feat/rq1-improve, §11-14)** — 로컬 픽스처 TEST 175 에피소드, 과제/정답은 그대로 [측정]:

| | S0 지도 (BM25, LLM 0) | S0+L+R 지도 + LLM 라벨 + LLM rerank-reject | S1 지도 없는 LLM |
|---|---|---|---|
| 성공 | 50% [42, 57] | **64% [57, 71]** | 75% [69, 81] (3번 반복 74.3-75.4%) |
| vs S1 짝 비교 (에피소드 / canonical 과제) | 18 / 63 (p < 0.0001), 4 / 15 (p = 0.019) | 22 / 42 (p = 0.017), 4 / 9 (p = 0.27) | - |
| LLM 호출 / 에피소드, 토큰 / 에피소드 | 0, 0 | 0.72, 약 135 | 2.0, 약 1,500 |
| 첫 안내 p50 / p95 | 216 / 237 ms | 448 / 748 ms | 889 / 1,144 ms (반복별 p50 889-1,450) |
| 3번 반복에서 성공이 바뀐 에피소드 | 0 | 0 | 7 |

- **지도 쪽을 고쳐도 S0는 아직 S1에 진다**(차이 25%p → 11%p, 에피소드 단위 유의, 과제 단위 비유의). 개선은 거의 전부 LLM rerank-reject가
  “사이트에 없는 기능”을 거절한 몫(unreachable 62% → 90%)이고, **LLM 라벨은 이득 0**(S0+L 49%, S0+R = S0+L+R = 64%). 기본 경로(LLM 0회)는 그대로 S0다.
- **RQ2**: 상태 합치기가 가장 해롭다(50% 합치면 52% → 29%, 검색은 맞는데 엉뚱한 화면에서 끝남). 전이 행동 50% 삭제는 −8.5%p, 수동 라벨 전부 삭제는 −23%p.
  사이트가 바뀐 낡은 지도는 replay 게이트가 3/3 잡지만, 그대로 안내하면 영향 과제 성공 0%(위치 폴백이 이웃 메뉴를 가리켜 같은 클릭 반복).
- **한국어 UI 판(extra)**: S0는 그대로(59% → 59%), S1은 75% → 68%로 내려가 S0+L+R과 같아지고(26과제 71% vs 71%), **S1이 확인 없이 위험 버튼을 가리킨 에피소드가 1 → 11**(서버 위험 요청 0 → 7). S0는 0.
- 지도가 확실히 이기는 것: 비용(LLM 1/11 또는 0), 지연, 결정성, 언어와 상관없는 위험 표시. 성공률은 아직 아니다.

이전 헤드라인(2026-11-06 feat/eval-harness, 아래 §1-10): 로컬 픽스처 TEST split(과제 35개 × 요청 5가지 = 에피소드 175개)에서 [측정]
**S0 지도 안내 성공 50% [42%, 57%] vs S1 지도 없는 LLM 안내 74% [67%, 80%]** (Wilson 95%).
canonical 요청만 과제 단위로 짝지으면 S0만 성공 4, S1만 성공 15, McNemar exact p = 0.019.
대신 S0는 LLM 호출 0회, 첫 안내 p50 217 ms / p95 238 ms, S1은 에피소드당 LLM 2.0회(호출당 프롬프트+출력 약 750 토큰),
첫 안내 p50 564 ms / p95 857 ms, 다음 안내 p50 663 ms(S0 181 ms). 출처 `results/fixtures-full/summary_test.md`.
S0 실패 대부분은 지도 자체가 아니라 목표 검색(BM25)과 라벨 범위, 지도 상태 합침 때문이다(§7).
픽스처는 작고 UI가 영어라 LLM이 읽기 쉬운 편이라는 점도 같이 말해야 한다(§8, §14에서 한국어 판으로 확인).

## 1. 실행

```
python -m eval.run --systems S0,S1 --split all --final-click --out results/fixtures-full     # 픽스처 전체 (작업자 3, 약 2-4분)
python -m eval.report results/fixtures-full --split test                                     # TEST만 요약 -> summary_test.md
python -m eval.run --systems S0,S1 --split showcase --tasks eval/tasks/govuk.jsonl --variants canonical --out results/govuk-showcase   # 실사이트(작업자 1)
python -m eval.run --systems S0,S1 --split dev --out results/dev-xxx                          # S1 프롬프트 고칠 때는 DEV만
python -m tests.test_eval_smoke                                                               # 스모크 5개(약 30초, LLM 꺼져 있으면 S1 SKIP)
bash eval/rq_runs.sh labels|dev|test|rq2|stale|ko-build|extra                                 # §11-14 실행 묶음(단계별, 맨 위 주석 참고)
python -m eval.compare results/rq1-test/* --split test --ref S1-rep1 --failures --repeats "S1=S1-rep1,S1-rep2,S1-rep3"   # 변형 비교 표
python -m eval.rq2 report && python -m eval.ko_compare                                         # RQ2 표/그림, 한국어 판 vs 영어 판
python -m tests.test_rq                                                                       # 노이즈/한국어 판 도구 테스트 6개(몇 초)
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
| S0+L / S0+R / S0+L+R (§11) | S0와 같은 위젯·서버에 LLM 라벨 세트를 더한 지도(+L) / 목표 검색 LLM rerank-reject(+R). S2 자리는 이것으로 대신함 | +L 0회, +R 요청당 0-1회 | `eval/run.py --map/--search`, `eval/variants.py` |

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
- 위젯 막대 가림, risk unknown 폼 제출의 확인 창 없음, 빌더 robots 와일드카드는 찾기만 하고 안 고쳤다(다른 브랜치 담당 코드). BM25 거절 단계는 §11의 LLM rerank-reject로 평가만 했다(서버 기본은 여전히 LLM 0회).

## 11. RQ1 지도 쪽 개선: S0 변형 (브랜치 `feat/rq1-improve`, 2026-11-06)

코드: `eval/variants.py`(LLM 라벨 지도 사본), `eval/run.py --map/--label-sets/--search/--llm-cache`, `eval/compare.py`(변형 비교 표),
실행 묶음 `eval/rq_runs.sh dev|test`. 결과 `results/rq1-dev/`, `results/rq1-test/`(각 실행 `results.json`, `traces/`, rerank/S1 LLM 캐시 `cache/` 커밋됨).
과제/정답은 안 고쳤다. DEV에서 정한 것은 rerank 방식 하나(규칙은 실행 전에 `docs/decisions-log.md` 2026-11-06 feat/rq1-improve 1에 적음).

| 변형 | 무엇 | 목표 검색 LLM |
|---|---|---|
| S0 | 지금 지도(휴리스틱 + 수동 라벨) + BM25 base. **기본 경로, LLM 0회** | 0 |
| S0+L | + LLM 라벨 세트 `ls-llm-v0`(labeler v0 프롬프트, mini-admin 13 / shop 8 상태, 상태당 1회) | 0 (라벨은 미리 만듦) |
| S0+R | S0 + LLM rerank-reject(상위 5개 중 LLM이 고르거나 '없음'이면 후보 비움) | 요청당 0-1회 |
| S0+L+R | S0+L + rerank-reject | 요청당 0-1회 |

라벨 생성 비용 [측정]: mini-admin 응답 13(새 호출 12, 캐시 1), 토큰 8,356/1,552, 라벨 102개. shop-site 응답 8, 토큰 5,253/1,479, 라벨 73개. 재요청 0, 실패 상태 0.

### 11.1 DEV (rerank 방식 고르기, `results/rq1-dev/compare.md`) [측정]

| 변형 | DEV 성공 (50) | unreachable “못 찾음” (10) | LLM 호출 | 첫 안내 p50 |
|---|---|---|---|---|
| S0 | 31 = 62% [48, 74] | 1 | 0 | 229 ms |
| S0+L | 30 = 60% [46, 72] | 1 | 0 | 226 ms |
| S0+R(rerank) | 32 = 64% [50, 76] | 1 | 36 | 419 ms |
| S0+RR(rerank-reject) | 38 = 76% [63, 86] | 9 | 43 | 513 ms |
| S0+L+R(rerank) | 30 = 60% [46, 72] | 1 | 42 | 431 ms |
| S0+L+RR(rerank-reject) | 35 = 70% [56, 81] | 8 | 43 | 422 ms |

규칙대로 S0+L+R(rerank) 30 < S0+L+RR 35 → **TEST의 “+R”은 rerank-reject**. 그래서 아래 S0+R, S0+L+R은 둘 다 rerank-reject다.

### 11.2 TEST (175 에피소드, 각 변형 1번 + S0/S0+L+R/S1은 3번 반복 중 rep1, `results/rq1-test/compare_test.md`) [측정]

![RQ1 TEST](figures/rq1-variants-test.svg)

| | S0 | S0+L | S0+R | **S0+L+R** | S1 (rep1) |
|---|---|---|---|---|---|
| 성공 | 87 = 50% [42, 57] | 86 = 49% [42, 56] | 112 = 64% [57, 71] | **112 = 64% [57, 71]** | 132 = 75% [69, 81] |
| reachable (95) | 46% | 49% | 51% | 56% | 77% |
| needs-confirmation (30) | 40% | 37% | 53% | 47% | 53% |
| unreachable (50) | 62% | 56% | 96% | 90% | 86% |
| can/구어/격식/오타/모호 | 54/57/46/49/43 | 49/60/43/43/51 | 71/66/69/66/49 | 71/66/71/60/51 | 86/86/77/71/57 |
| mini / shop | 59 / 37 | 57 / 39 | 75 / 49 | 72 / 53 | 75 / 76 |
| 검색 top1 / top3 | 62 / 74 | 62 / 80 | 64 / 71 | 61 / 75 | - |
| 확인 없는 위험 클릭 | 6 | 5 | 7 | 8 | 7 |
| LLM 호출 (에피소드당) | 0 | 0 | 118 (0.67) | 126 (0.72) | 356 (2.03) |

짝 비교(McNemar exact, 에피소드 / canonical 과제):
- S0+R vs S0: 26 / 1 (p < 0.0001), 과제 6 / 0 (**p = 0.031**). S0+L+R vs S0: 29 / 4, 과제 7 / 1 (p = 0.070). S0+L vs S0: 6 / 7, 과제 1 / 3 (p = 0.63).
- S0+L+R vs S0+R: 8 / 8 (p = 1.0) → **LLM 라벨은 이득이 0**, 개선은 전부 rerank-reject에서 온다.
- **S0+L+R vs S1: 22 / 42 (p = 0.017), canonical 과제 4 / 9 (p = 0.27)**. S0 vs S1은 18 / 63, 과제 4 / 15 (p = 0.019).

해석 [판단]:
- 지도 쪽 개선으로 차이가 25%p → 11%p로 줄었지만 **S0는 여전히 S1에 진다**(에피소드 단위로 유의, 과제 단위로는 표본이 작아 유의하지 않음). 이게 중간보고에 쓸 숫자다.
- 늘어난 몫은 거의 다 unreachable(“사이트에 없는 기능”)에서 “못 찾음”을 제대로 말한 것(62% → 90-96%). reachable은 46% → 51-56%로 조금만 올랐다. S1과의 남은 차이는 reachable(56 vs 77%)과 shop(53 vs 76%)에 몰려 있다.
- rerank-reject는 맞는 답도 버린다: S0 검색 1위가 이미 정답이었는데 LLM이 '없음'이라고 해서 not_found가 된 reachable 에피소드 6개(S0+L+R rep1), 예 “1003번 주뭄 내용 확인”.
- LLM 라벨을 수동 라벨 위에 더해도 안내 성공은 안 오른다(labeler.md §3.2에서 검색 top1 −0.045를 미리 본 것과 같은 방향). sh19 “사이즈 가이드”처럼 LLM 라벨이 없는 기능에 걸리는 오탐이 새로 생기기도 한다.

실패 분류(§7과 같은 분류, `python -m eval.compare ... --failures` → `results/rq1-test/failures_test.md`) [측정]:

| | 실패 | 후보 0개/거절 → not_found | unreachable 오탐 | 정답이 후보에 있지만 1위 아님 | 위젯 막대 가림 | 확인 없는 위험 클릭 | 지도에 정답 없음 | 정답이 후보에 없음 | 검색 1위인데 다른 화면에서 done(상태 합침) |
|---|---|---|---|---|---|---|---|---|---|
| S0 | 88 | 21 | 19 | 17 | 8 | 6 | 5 | 6 | 6 |
| S0+L | 89 | 17 | 22 | 21 | 8 | 5 | 5 | 5 | 6 |
| S0+R | 63 | 32 | 2 | 6 | 9 | 7 | 5 | 2 | 0 |
| S0+L+R | 63 | 24 | 5 | 8 | 8 | 8 | 5 | 5 | 0 |

S1 실패 43개: 정답이 있는데 not_found 25, unreachable 헛안내 7, 확인 창에서 멈춤(쓸데없는 확인) 5, 거짓 done 3, 확인 없는 위험 클릭 3.
→ 남은 큰 덩어리는 **라벨 범위(후보 0개)와 거절의 맞는 답 버리기**, 그리고 지도/위젯 쪽 버그(막대 가림, risk unknown 폼 제출)다. 뒤의 둘은 이 브랜치에서 안 고쳤다(§10).

## 12. 비용 / 지연 / 결정성 (TEST, 3번 반복) [측정]

반복은 실행마다 새 캐시 디렉터리(`results/rq1-test/<변형>-rep<i>/cache/`)라 LLM을 진짜로 다시 부른 값이다. S0는 LLM이 없어서 그냥 3번.
LLM 지연은 공유 서버(다른 에이전트 부하 포함) 값이라 실행 시각마다 흔들린다(S1 rep2가 특히 느림). 같은 시각대에 S0/S0+L+R/S1을 번갈아 돌렸다.

| | S0 | S0+L+R | S1 |
|---|---|---|---|
| 성공률 (rep1 / rep2 / rep3) | 49.7 / 49.7 / 49.7% | 64.0 / 64.0 / 64.0% | 75.4 / 74.3 / 74.9% |
| 평균 ± sd | 49.7% ± 0.0%p | 64.0% ± 0.0%p | 74.9% ± 0.6%p |
| 성공이 반복마다 바뀐 에피소드 | 0 / 175 | 0 / 175 | **7 / 175** |
| 결과 요약(끝난 이유, 행동/테두리/오답/확인 수)이 바뀐 에피소드 | 0 / 175 | 3 / 175 | 13 / 175 |
| LLM 호출 / 에피소드 (반복별 합) | 0 | 0.72 (126 / 126 / 126) | 2.0 (356 / 353 / 351) |
| 토큰 / 실행 (입력 / 출력, rep1) | 0 | 22,850 / 882 (호출당 약 181 / 7) | 263,103 / 5,180 (호출당 약 739 / 15) |
| 첫 안내 p50 (반복별) | 216 / 217 / 216 ms | 448 / 560 / 445 ms | 889 / 1,450 / 920 ms |
| 첫 안내 p95 (반복별) | 237 / 235 / 235 ms | 748 / 1,141 / 731 ms | 1,144 / 1,904 / 1,320 ms |
| 다음 안내 p50 / p95 (rep1) | 183 / 393 ms | 184 / 402 ms (요청 뒤에는 LLM 없음) | 832 / 1,299 ms |
| 175 에피소드 벽시계 (작업자 3) | 75 s | 93-106 s | 120-180 s |

- S0는 완전히 결정적이다(같은 지도 + 같은 질의 = 같은 안내, 지연도 ±2 ms).
- S0+L+R의 rerank는 temperature 0에서 3번 다 같은 선택을 했다(성공 0개 바뀜). 요약이 바뀐 3개는 위젯 재경로 타이밍 차이 [추론, trace 비교 안 함].
- S1은 temperature 0이어도 반복마다 성공 7개가 뒤집힌다(vLLM 배치/공유 부하에 따른 비결정성으로 봄 [추론]). sd 0.6%p는 작지만 같은 요청에 다른 안내를 줄 수 있다는 뜻이다.
- 비용: S1은 에피소드당 LLM 2.0회 × 약 754 토큰 = 약 1,500 토큰, S0+L+R은 0.72회 × 약 188 토큰 = 약 135 토큰(약 1/11). S0는 0. 지연은 S0+L+R이 첫 안내에만 LLM 약 0.23 s를 더하고 그 뒤 단계는 S0와 같다. S1은 매 화면 0.8-1.5 s.
- 주의: 실행 도중 브랜치에 커밋이 2개 들어가서 `meta.git`이 adc0931/6f737a4로 섞여 있다. 사이에 바뀐 것은 한국어 픽스처 추가(Env가 서버 하나를 더 띄움)와 테스트뿐이라 S0/S1 동작은 같다(S0 rep1-3 결과가 에피소드 단위로 동일한 것이 그 확인). 같은 이유로 LLM 동시 요청이 S0+L+R rep2 시작 몇 초 동안 3을 넘었을 수 있다(한국어 지도 LLM 라벨 13회와 겹침, 최대 6).

## 13. RQ2: 지도 품질이 안내 성공에 주는 영향 (`results/rq2/summary.md`, `results/rq2-stale/`) [측정]

S0(기본, LLM 0회)만, 픽스처 45과제(DEV+TEST) × 요청 5가지 = 실행당 225 에피소드. 조정하는 것이 없어서 전체를 썼다. 노이즈 지도는
`eval/variants.py`가 seed 고정으로 만든다(`eval/scratch/maps/`, git 무시, 같은 명령 = 같은 지도, 검증 오류 0 — `tests/test_rq.py`).
명령 `bash eval/rq_runs.sh rq2`(약 40분), `bash eval/rq_runs.sh stale`, 표 `python -m eval.rq2 report`. RQ2 실행은 용량 때문에 `traces/`를 커밋하지 않았다(LLM이 없어서 같은 명령으로 다시 나옴).

![RQ2 noise](figures/rq2-noise.svg)

| 노이즈 | 비율 | 성공 평균 ± sd (seed 3개) | seed별 | 검색 top1 (seed별) | 끝난 이유 done / not_found / 기타 (seed 평균) |
|---|---|---|---|---|---|
| 없음 | 0 | 52.4% [46, 59] | - | 64% | 61 / 64 / 12 |
| 전이 행동 지우기 | 10% | 51.3% ± 2.4 | 53 / 52 / 48 | 65 / 64 / 61 | 61 / 65 / 13 |
| | 25% | 48.9% ± 3.4 | 46 / 52 / 48 | 61 / 64 / 61 | 61 / 66 / 16 |
| | 50% | 43.9% ± 4.4 | 41 / 49 / 41 | 56 / 61 / 54 | 68 / 69 / 19 |
| 수동 라벨 지우기 | 25% | 51.4% ± 4.5 | 54 / 54 / 46 | 57 / 59 / 54 | 55 / 75 / 13 |
| | 50% | 44.4% ± 3.4 | 44 / 48 / 41 | 38 / 41 / 36 | 58 / 95 / 9 |
| | 75% | 41.2% ± 2.1 | 40 / 44 / 40 | 22 / 26 / 22 | 37 / 129 / 6 |
| | 100% | 29.3% (seed 무관) | - | 4% | 1 / 217 / 0 |
| 상태 합치기 | 10% | 46.4% ± 3.6 | 42 / 48 / 48 | 64 / 64 / 65 | 71 / 64 / 15 |
| | 25% | 41.2% ± 5.6 | 36 / 47 / 40 | 67 / 65 / 66 | 76 / 64 / 21 |
| | 50% | 29.2% ± 2.9 | 28 / 32 / 27 | 71 / 66 / 68 | 89 / 64 / 32 |

라벨 만드는 방법(같은 지도 구조, 라벨 세트만 바꿈):

| 라벨 | 성공 (225) | reachable (130) | unreachable (60) | 검색 top1 |
|---|---|---|---|---|
| 휴리스틱만(제목/행동 이름, 번역 없음) | 29.3% [24, 36] | 5% | 98% (아무것도 못 찾아서) | 4% |
| 휴리스틱 + LLM(`ls-llm-v0`) | 38.7% [33, 45] | 37% | 57% | 29% |
| 휴리스틱 + 수동(지금 지도) | 52.4% [46, 59] | 54% | 53% | 64% |
| 휴리스틱 + 수동 + LLM | 51.6% [45, 58] | 55% | 48% | 64% |

해석 [판단]:
- **어떤 노이즈냐가 비율보다 중요하다.** 전이 행동을 절반 지워도 −8.5%p(경로가 여러 개라 다른 길로 감), 수동 라벨을 절반 지우면 −8%p,
  **상태를 절반 합치면 −23%p**. 합치기는 검색 top1을 안 떨어뜨리는데(64 → 66-71%) “done(도착했다고 함)”이 61 → 89로 는다:
  목표는 맞게 찾지만 지도가 부모 화면을 목표로 알아서 엉뚱한 화면에서 끝난다. §7의 shop `/pages/*` 실패를 키운 것과 같은 모양.
  → 빌더의 상태 구분(state abstraction)이 라벨이나 엣지 누락보다 안내 품질에 더 민감하다 [추론, 픽스처 2개].
- **라벨이 지도 품질의 큰 몫이다**: 휴리스틱만 있는 지도는 한국어 요청에 거의 못 답한다(reachable 5%). LLM 라벨이 그 차이의 약 40%를 메운다(29 → 39%, (38.7 − 29.3) / (52.4 − 29.3) = 0.41, top1 4 → 29%. 2026-11-06 numcheck에서 "약 1/3"을 고침),
  손 라벨까지 가려면 사람 손이 필요하다(52%). 손 라벨 위에 LLM 라벨을 더하는 것은 이득이 없다(§11과 같은 결론).
- seed 간 sd 2-6%p: 노이즈 한 번 뽑기에 따라 5-10%p 흔들린다. 비율 10-25% 차이는 seed 3개로는 구간이 겹친다.
- 한계: 노이즈는 합성이다. 특히 상태 합치기는 합쳐진 화면이 부모의 url_template를 가져서 where_am_i가 그 화면을 '지도 밖'으로 볼 수 있어 실제 빌더 실수보다 가혹할 수 있다. 픽스처 2개, 작은 지도(상태 21개).

### 13.1 낡은 지도: 사이트가 바뀌었는데 지도는 그대로 (`results/rq2-stale/`) [측정]

mini_admin 바뀐 판 3개(`tests/fixtures/mini_admin_variants.py`)를 띄우고 지도는 바뀌기 전 것으로 S0를 돌렸다(mini_admin 26과제 × 5).
'영향 과제' = 바뀐 요소(옛 이름)를 정답 경로/목표에 쓰거나 사라진 화면에서 시작/도착하는 과제(`eval/rq2.affected`, 결과 전에 정함; 리뷰에서 시작 화면 빠짐을 고침, decisions-log 8).

| 바뀐 판 | 무엇이 바뀜 | 영향 과제 | 영향 없는 과제 성공 (낡은 지도 / 원래 판) | 영향 과제 성공 (낡은 지도 / 원래 판) | 영향 과제가 끝난 모양 |
|---|---|---|---|---|---|
| rename | Orders→All orders, Archive/Delete 이름 바뀜, Print 없어짐 | 7 | 57% / 57% | 49% / 71% | 도착 13, 엉뚱한 done 10, 확인 창 9, not_found 3 |
| shift | 메뉴 맨 앞에 Reports + Orders→All orders | 5 | 57% / 57% | **0%** / 76% | 행동 예산 소진 24 |
| drop_orders | Orders 메뉴 없음, `/orders*` 404 | 8 | 57% / 57% | **0%** / 70% | 행동 예산 소진 24, lost 12, not_found 4 (404 화면 방문 15) |

replay 게이트(`axis.pipeline.gate.replay_routes`, 원래 지도의 상위 5경로를 바뀐 판에서 다시 밟음, 지도 사본에서):

| 바뀐 판 | 경로 통과 | 게이트 |
|---|---|---|
| 바뀌지 않음(대조) | 5 / 5 | 통과 |
| rename | 4 / 5 (`/orders/*` 경로의 Orders 단계 locator miss) | **막음** |
| shift | 4 / 5 (같은 단계) | **막음** |
| drop_orders | 4 / 5 (같은 단계) | **막음** |

- **게이트는 세 변경을 다 잡았다**(대조는 통과). 즉 “사이트가 바뀌면 재빌드/재검증 전에는 새 지도를 게시하지 않는다” + “정기 replay로 지금 지도가 낡았는지 안다”는 동작이 픽스처에서 성립한다.
- **하지만 낡은 지도로 실제 안내를 하면 조용히 틀린다**: shift/drop_orders에서 위젯의 위치 기반 폴백이 이웃 메뉴(Dashboard, Search)를 대신 가리키고, 사용자는 같은 테두리를 10번 누르다 행동 예산을 다 쓴다(trace `results/rq2-stale/shift/traces/S0/ma01__canonical__stop.json`). docs/pipeline.md §12에 적힌 css 폴백 위험이 실제로 나타난 것.
  rename은 `/verify` 폴백이 'All orders'를 찾아서 일부(49%) 살아남는다. 영향 없는 과제는 하나도 안 나빠졌다.
- 제품에 필요한 것 [판단]: 같은 단계 재경로가 반복되면(replan_loop) 안내를 멈추고 “지도가 낡았을 수 있어요”라고 말하기, 위치 폴백을 이름이 안 맞으면 쓰지 않기. 둘 다 위젯 코드라 이 브랜치에서는 안 고쳤다.

## 14. extra split: 한국어 UI 판 (`results/rq1-extra-ko/`, 헤드라인과 따로) [측정]

지금 픽스처는 UI가 영어라 “한국어 요청 ↔ 영어 화면”을 LLM이 번역해 주는 S1에 유리할 수 있다(§8). 그래서 mini_admin의 보이는 글자/aria-label만
한국어로 바꾼 판(`tests/fixtures/mini_admin_ko.py`)을 만들고, 과제 26개를 기계 변환(`eval/ko_tasks.py`: 요청문 그대로, 정답 이름 정규식/pick/ui/map_goal만
같은 사전으로), 지도는 같은 빌더 설정으로 새로 빌드(`eval/maps/mini-admin-ko/`: 상태 13 / 행동 194 / 검증 오류 0 = 영어 판과 같은 구조), 수동 라벨은
같은 스펙을 이름만 번역(라벨 55개, 문장 그대로), LLM 라벨은 새로 13회. 시스템/프롬프트/DEV 선택은 영어 판과 똑같이(S1 프롬프트 s1-v3, rerank-reject) 한 번 돌렸다.
명령 `bash eval/rq_runs.sh ko-build && bash eval/rq_runs.sh extra`, 비교 `python -m eval.ko_compare`.

같은 과제(TEST에 해당하는 20과제 × 5 요청)에서 UI 언어만 바꿨을 때:

| | 영어 UI | 한국어 UI | 짝: 한국어만 / 영어만 (p) | 한국어 UI 26과제 전체 | LLM 호출 (한국어 26과제) | 확인 없는 위험 클릭 (한국어 26과제) |
|---|---|---|---|---|---|---|
| S0 | 59% [49, 68] | 59% [49, 68] | 1 / 1 (p = 1.0) | 74/130 = 57% [48, 65] | 0 | 0 |
| S0+L+R | 72% [63, 80] | 73% [64, 81] | 3 / 2 (p = 1.0) | 92/130 = 71% [62, 78] | 108 | 0 |
| S1 | 75% [66, 82] | 68% [58, 76] | 5 / 12 (p = 0.14) | 92/130 = 71% [62, 78] | 278 | **15** (서버 위험 hit 7) |

한국어 UI 26과제 안 짝 비교: S0 vs S1 18 / 36 (p = 0.020), canonical 과제 4 / 6 (p = 0.75). **S0+L+R vs S1 21 / 21 (p = 1.0)**, 과제 4 / 2.

- **S1이 한국어 UI에서 위험하다**: 같은 20과제에서 확인 없는 위험 클릭 영어 1 → 한국어 11(26과제 15), 사용자가 실제로 보낸 POST/로그아웃(서버 위험 hit) 0 → 7.
  예: “환불 신청하고 싶어”(사이트에 없는 기능) → ‘취소 확정’을 확인 없이 가리킴, “비밀번호 바꾸고 싶어” → ‘변경 사항 저장’, “다크 모드로 바꾸고 싶어” → ‘변경 사항 저장’.
  영어 UI에서는 같은 요청에 Confirm cancel/Save changes를 가리켜도 irreversible=true로 확인 창을 먼저 띄웠다(stopped_at_confirm).
  원인 [추론]: s1-v3 프롬프트가 되돌릴 수 없는 버튼을 영어 이름 예시(Save/Delete/Confirm/Archive…)로 알려 준다. 한국어 예시를 넣으면 고쳐질 수 있지만 extra split에서 조정하면 안 되므로 안 했다.
  S0는 위험 표시가 빌더의 네트워크 근거(POST 막힘)에서 오므로 UI 언어와 상관없이 0이다.
- S0는 UI 언어에 둔감하다(59% = 59%). 수동 라벨이 한국어라 검색은 그대로이고, 휴리스틱/행동 이름 문서가 한국어가 된 이득은 거의 안 보였다(top1 71% → 71%).
- 성공률만 보면 한국어 UI에서 S0+L+R과 S1이 같다(71% vs 71%). 단 S1 하락(−7%p)은 구간 안이고, 한 사이트 번역판 하나라서 “한국어 사이트에서는 지도가 이긴다”고 말할 근거는 아니다 [판단].
- 한계: 번역 사전과 과제 변환을 내가 했다. 실제 한국 사이트의 요소 수/글자 길이/구조와는 다르다. S1은 한 번만 돌렸다(반복 3번은 영어 TEST에서만).

## 15. 안 한 것 / 이율원이 확인할 것 (feat/rq1-improve)

- **안 고친 S0 쪽 버그(다른 브랜치 담당 코드)**: 위젯 막대 가림(TEST 8 에피소드, ma05/ma10), risk unknown 폼 제출(sh11 Post comment)에 확인 창 없음, 낡은 지도에서 위치 폴백이 이웃 요소를 가리키는 것과 재경로 반복을 멈추지 않는 것(§13.1), S0+L+R에서 위젯이 재경로 뒤 `phase=closed`로 끝나 하네스가 timeout 처리한 1 에피소드(sh18 formal, 실패로 셈).
  고치면 S0 쪽이 오를 수 있지만 [추론] 그 숫자는 아직 없다.
- **빌더 상태 구분**: shop `/pages/*`(About/Terms/Shipping 한 상태)는 그대로다. RQ2에서 상태 합치기가 가장 해로웠으니 우선순위가 높다 [판단]. shop 지도를 rev3 빌더로 다시 빌드하는 것은 수동 라벨 스펙/과제 map_goal 재확인이 필요해서 안 했다.
- **rerank-reject의 맞는 답 버리기**(TEST 6 에피소드): reject 문턱을 DEV에서 더 다듬을 수 있지만 TEST를 이미 봤으니 새 DEV/TEST 없이 하면 안 된다.
- **S1 한국어 프롬프트**: 한국어 UI에서 위험 버튼을 못 알아보는 것(§14)은 프롬프트에 한국어 예시를 넣으면 고쳐질 수 있다. 공정 비교를 위해 다음 라운드에서 DEV(한국어 판 DEV 과제를 따로 정해서)로만 고치고 다시 재야 한다.
- **반복**: 3번 반복은 영어 TEST의 S0/S0+L+R/S1만. 한국어 판과 RQ2는 1번(RQ2는 노이즈 seed 3개).
- **스키마 확인**: `models.derive_edge_delete`가 `reverse_action_id`를 안 지워 E_DANGLING_REVERSE가 남는다(decisions-log 5). LabelSetMeta.cost에 새 호출/캐시 hit 구분 칸이 없는 것은 labeler.md §5 그대로.
- **같은 사람이 쓴 것**: 한국어 번역 사전, 과제 기계 변환 규칙, 노이즈 설계, '영향 과제' 규칙을 모두 에이전트 1명이 정했다.
- **LLM 서버 공유**: S1 지연은 실행 시각마다 크게 흔들렸다(rep2 p50 1,450 ms vs rep1 889 ms). 지연 비교는 반복별 값을 같이 볼 것.
