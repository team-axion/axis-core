# 무거운 빌드 때 라벨링 (labeler-v1, 기획자 원안 실험) — 중간 상태

작성 2026-11-06, 브랜치 `feat/labeler-v1`. 표시: [측정] 이 문서의 명령으로 잰 값, [판단] 내 판단, [추론] 근거는 있지만 확인 안 함.

> **상태: 코드와 LLM 없는 측정은 끝, 무거운 라벨 생성(LLM 필요)은 미실행.** 학교 vLLM 서버(localhost:18001)가 이 작업 중에
> 내려가서(소유자 수업 과제, 재개 시각 모름) 무거운 라벨을 한 개도 만들지 못했다. 그래서 **"무거운 라벨이 도움이 되나"라는 질문의 답은 아직 없다.**
> 아래 숫자는 전부 (a) 기존 라벨(휴리스틱 / ls-llm-v0 / 손 라벨)과 (b) LLM 없는 검색 개선(다필드 BM25, 임베딩, RRF)의 측정이다.
> 남은 단계는 `bash tools/run_labeler_v1_llm_stage.sh` 한 번(§8). 판정 규칙은 생성 전에 등록해 뒀다(`docs/decisions-log.md` labeler-v1 1-9).

## 0. 지금까지 결론 (측정된 것만)

- **새 held-out 질의 60개에서도 가벼운 LLM 라벨은 손 라벨보다 낮다** [측정]: top1 llm-v0 0.383 vs manual 0.600, 짝 차이 −0.217 [−0.367, −0.067]
  (dev는 −0.315 [−0.427, −0.191]). 휴리스틱 대비 +0.267 [+0.117, +0.417]. 결론은 docs/labeler.md(dev)와 같다.
- **간접 요청("종이로 뽑아서", "휠체어로 들어갈 수 있어?"류)은 손 라벨도 못 잡는다**: held-out indirect top1 llm-v0 2/10, manual 2/10 (다른 스타일은 manual 7-9/10) [측정].
  무거운 라벨의 doc2query(간접 말투 요청 생성)가 겨냥하는 빈틈이 정확히 여기다 [판단]. 효과는 미측정.
- **실행 LLM 0회 검색 개선 중 held-out에서 구간이 0을 넘은 것은 e5-large 임베딩 + BM25 RRF뿐** [측정]:
  heur+llm-v0 +0.083 [+0.017, +0.167], (+ 다필드) +0.100 [+0.033, +0.183]; heur+manual +0.083 [+0.0, +0.167], (+ 다필드) +0.100 [+0.017, +0.183].
  단 **dev에서는 구간이 0을 포함**(heur+llm-v0 +0.011 [−0.034, +0.056])해서 사전 등록 규칙 9로는 채택되지 않는다. 문턱(0.86)은 dev 규칙으로 골랐고 held-out으로 고르지 않았다.
  MiniLM은 오히려 나쁘다(dense만 −0.167 [−0.317, −0.033]). 다필드 BM25와 negative 거절은 기존 라벨(view 없음)에선 거의 0이다(설계상 무거운 라벨용).
- **실사이트 204 요청 목표 검색**: 오프라인 재계산이 기존 실행의 서버 후보와 **151/151 같다** [측정] → 재생 없이 검색 단계는 재현된다.
  S0+L top1 0.377 [0.304, 0.457], 후보 0개 8/151, 1위 오답 86, 도달 불가 요청에 후보 19/42. e5 RRF를 붙여도 top1 0.371(top3 0.543 → 0.623), 도달 불가 후보 21/42 [측정].
- **실패 25개 손 분류(가벼운 라벨 S0+L)**: label gap 18, retrieval gap 2(둘 다 오타), graph gap 5(정답 화면/버튼이 지도에 없음), widget gap 0 (§6). 무거운 라벨로 고칠 수 있는 몫은 많아야 label gap 18개 쪽이고, graph gap 5개는 라벨로 못 고친다 [판단].
- **fresh 끝에서 끝 새 빈칸**: S0+L(기존 LLM 라벨, 실행 LLM 0회) 69/340 = 20% [16, 25], S0 22%와 차이 −2.1%p [−6.8, +2.9] (과제 68, p = 0.49) [측정]. 가벼운 라벨 이득 0이 fresh에서도 같다.
  같은 라벨에 e5 RRF를 붙인 S0+L+E(탐색용, LLM 0회)는 79/340 = 23% [19, 28], S0+L 대비 +2.9%p [+0.9, +5.6], p = 0.031 — 작지만 구간이 0 밖. 그래도 S0+L+R(34%)보다 −10.3%p [−17.6, −2.9] [측정].
- **정직한 상한(지금 근거)**: 같은 두 지도에서 손 라벨 held-out top1 0.600-0.617, e5 RRF를 더해도 0.700-0.717 [측정]. 무거운 LLM 라벨이 손 라벨을 넘기는 어렵다고 본다 [추론, 미검증].

## 1. 만든 것

| 파일 | 내용 |
|---|---|
| `axis/label/facts.py` | 화면 사실 뽑기: 상태마다 sample_url HTML에서 제목들(h1-h3), 경로(breadcrumb), 본문 발췌(≤600자, 머리글/메뉴/바닥글/숨은 요소 제외), 폼 칸 이름. 숫자·날짜·이메일·전화 지움, '이름: 값'류 개인정보 문단 버림, 사이트 절반 이상 페이지에 나오는 조각(쿠키 배너 등) 제거. 픽스처는 로컬 서버, 실사이트는 익명 GET(robots, 1.5 s, 403/429/봇 확인이면 멈춤, HTML 캐시 `.cache/facts`) |
| `schema/models.py` (+ schema.md, CHANGELOG) | **추가만**: `Label.kind=negative`, `Label.view`(summary/request/action/en), `FactsMeta`/`PageFacts` = `facts/<set>.jsonl` 사이드카, 검증 `E_DANGLING_FACTS_STATE`, `W_LABEL_COUNT`가 합성 요청문을 안 셈. 지도 해시 밖 → 옛 지도 변환 불필요(백필 = `python -m axis.label.facts`) |
| `axis/label/heavy.py` + `prompts/heavy-{state,action,regen}-v1` | 무거운 라벨러: 입력 확장(facts + 구역별 요소 + 제자리 상태에서 새로 보이는 요소), 관점 (a) 요약 (b) 요청 6-10(말투 6종) (c) 핵심 행동(위험/제출/입력/목록/안 가 본 링크 + hover 펼치기 + 메뉴 항목) 요청 2-3 + 안내 (d) negative 2-3, 인스턴스 숫자 필터, 상태 안 중복 제거(bigram Jaccard ≥ 0.8), 상한(요약 2, 요청 8, en 2, 행동당 3), **자기 검색 검증**(leave-one-out BM25 top-3, 못 찾은 상태 요청은 최대 2번 다시 만들기, 행동 요청은 버림), weak 상태(처음 자기 검색률 < 0.5) 표시 |
| `axis/serve/search.py`, `store.py`, `dense.py`, `app.py` | 검색 옵션(전부 기본 끔, LLM 0회): `fields`(다필드 BM25: view별 색인, 칸별 최고 점수 가중합 `mf-sum`/`mf-req`/`mf-max`), `dense`+`dense_min`(fastembed 임베딩, 코사인 문턱 아래는 후보 아님), `hybrid`(BM25 목표 순위 + 임베딩 목표 순위 RRF k=60), `neg_reject`(1위 화면의 negative 라벨이 긍정 문서보다 더 맞으면 그 화면 후보 제거), `rerank_prompt=rerank-v1`(rerank에 '이 화면에 없는 것' 표시). negative 라벨은 검색 문서에서 항상 뺀다. 임베딩을 켜면 서버 시작 때 한 번 인코딩(warm-up) |
| `eval/label/eval_heavy.py`, `heavy_tables.py` | 라벨/검색 평가(dev + held-out, docs/labeler.md와 같은 지도·코드·지표), 표, 규칙 7/9 선택 |
| `eval/label/eval_realsite.py` | 실사이트 204 요청 목표 검색(오프라인), 기존 실행 후보와 일치 확인 |
| `eval/label/heavy_e2e_report.py`, `heavy_failures.py` | fresh 끝에서 끝 표(cluster_test), 실패 표본 |
| `eval/label/queries_heldout.jsonl`, `make_heldout.py` | held-out 60 + 부정 12 (커밋 a64fb6f1, 무거운 라벨 생성 전) |
| `tools/run_labeler_v1_llm_stage.sh` | LLM 단계 한 번에(재개 가능) |
| `tests/test_label_heavy.py` | 5개(가짜 LLM으로 라벨러 전 경로, 추출 지우기 규칙, 스키마 왕복, 검색 옵션, 라이브 1상태는 서버 꺼지면 SKIP) |

서버 기본 경로는 그대로 **LLM 0회 + BM25 base + 지도에 있는 라벨 세트 전부** [측정: `SearchConfig().describe()`가 예전과 같음, 기존 테스트 전부 통과].
무거운 라벨은 커밋된 지도(`maps/`, `eval/maps/`)에 쓰지 않는다(평가는 메모리 사본 / `eval/scratch` 사본, decisions-log 4).

### 1.1 라이브 미리보기 1상태 (서버가 잠깐 다시 보인 2026-11-06 밤, 평가 아님) [측정]

`tests.test_label_heavy`의 라이브 1상태(mini-admin 대시보드, dev 지도): 응답 2개(상태 1 + 행동 1), 재요청 0, 입력 899 / 출력 508 토큰, 7.9 s. 라벨 24개
(요약 1, 요청 8, en 2, negative 3, 행동 요청 9, 안내 1). 손으로 읽은 것:
- 좋은 것: 말투가 실제로 섞임("~좀 보여줘", "~하고 싶습니다", "어디야?"), negative가 사이트 밖 상태 페이지·개인정보·새 주문 생성처럼 그럴듯함.
- 나쁜 것: **예시 값 지어냄**('주문 123', 'Bracket', '30 일') → 결정적 필터를 더함(화면 제목/URL 패턴/요소 이름에 없는 2자리 이상 숫자나 따옴표 값이 든 문장은 버림, `heavy._drop_instance`). dev 지도 1상태만 보고 넣은 규칙이다.
  **없는 기능 지어냄**("'배송 중'인 건만 필터", "30일 그래프")은 결정적으로 못 거른다 — 자기 검색 검증이 일부만 거를 것이다 [추론]. negative가 요청이 아니라 서술("~여기서 못 봐")로 나옴(거절 신호로는 문제 없음 [판단]).
- 전체 단계는 소유자/누렁이가 `tools/run_labeler_v1_llm_stage.sh`로 돌리기로 해서(소유자 지시) 이 세션에서는 돌리지 않았다.

## 2. 입력 추출 결과 [측정] (`facts/fs-html-v1`, `python -m axis.label.facts <버전> [--fixture 이름]`)

| 지도 | facts/상태 | 제목 있음 | 경로 있음 | 본문 있음 | 폼 칸 있음 | 본문 평균 글자 | 출처 | 문서 로드 |
|---|---|---|---|---|---|---|---|---|
| mini-admin (d00a70) | 13/13 | 13 | 0 | 8 | 13 | 23 | fixture | 10 |
| govuk-demo (fab69f) | 11/11 | 11 | 7 | 11 | 4 | 562 | live | 0 (+ 같은 날 dry-run 10, HTML 캐시) |
| saesol-gov | 30/30 | 30 | 0 | 22 | 30 | 32 | fixture | 19 |
| riverside-lib | 34/34 | 34 | 0 | 31 | 34 | 58 | fixture | 21 |
| gov.uk | 18/18 | 18 | 15 | 18 | 6 | 577 | live | 9 |
| data.go.kr | 18/18 | 17 | 1 | 18 | 16 | 468 | live | 12 |
| 건국대 | 8/8 | 0 | 0 | 1 | 8 | 62 | live | 4 + 3 |
| sauce-demo | 10/10 | 8 | 0 | 8 | 10 | 207 | live | 10 |

- 라이브 합계 48 로드(robots 로드 포함), 403/429/봇 확인 0. 건국대는 첫 시도에 세션 쿠키 302로 1/8만 → 쿠키 opener로 고쳐 다시(3 로드).
  그래도 제목/본문이 거의 비었다: 본문이 거대한 호버 메뉴(머리글/nav 안)와 숨은 h2(`class="hidden"`)뿐이고 사이트맵은 3 MB 읽기 상한에서 잘림 [측정 + 판단].
- 픽스처 본문은 짧고(23-58자) 목록 항목 이름(예: 'Order - Sprocket', 'The Quiet River')이 섞인다 = 인스턴스 값. 숫자는 지웠지만 이름은 남는다(라벨러 프롬프트가 쓰지 말라고 함, 효과는 미측정).
- 개인정보: riverside `/account`의 'Card ending · Alex Reader'(가짜 데이터)를 처음에 놓쳐서 규칙을 더했다(`card ending|카드 끝자리`). 이름만 있는 문단은 일반 규칙으로 못 거른다 [판단: 로그인 없는 크롤이 기본이라 위험은 낮음].
- 지도 날짜와 facts 날짜가 다르다(실사이트 지도 11-06 낮, facts 11-06 저녁; govuk-demo 지도 10-29). 페이지가 바뀌었을 수 있다.

## 3. 라벨 품질 [측정] (`python -m eval.label.eval_heavy`, 결과 `eval/label/results/heavy.json`, 표 `heavy_tables.md`)

### 3.1 방법
docs/labeler.md §3.1과 같다: 같은 지도 버전(mini-admin d00a70, govuk-demo fab69f), 같은 `store.search_goals`(BM25 base, 최저 점수 2.0), top1/top3/MRR@5,
질의 단위 부트스트랩 2000회 95%, 짝 비교도 같은 질의 부트스트랩. dev = 기존 바꿔 말하기 89 + 부정 20(이번 재계산이 labeler.md 숫자와 소수 셋째 자리까지 같음:
llm-v0 0.449, manual 0.764, heur+manual 0.775, heuristic 0.112). **held-out = 새 60 + 부정 12**: 스타일 6종(구어, 격식, 오타, 동의어, 영한 섞기, 간접) × 사이트당 5,
무거운 라벨 생성 전에 지도 구조만 보고 써서 커밋(a64fb6f1). 정답은 (url, ui) / (role, name[, url])로 여러 개 허용. 한계: 질의 작성자 = 에이전트 1명, 지도 2개.

### 3.2 라벨 설정 (검색 base)

| 설정 | dev top1 [95%] | dev MRR | held-out top1 [95%] | held-out top3 | held-out MRR | held-out 후보 0 | held-out 부정 오탐 |
|---|---|---|---|---|---|---|---|
| none | 0.101 [0.045, 0.169] | 0.113 | 0.117 [0.033, 0.200] | 0.133 | 0.125 | 50/60 | 0.00 |
| heuristic | 0.112 [0.056, 0.180] | 0.139 | 0.117 [0.033, 0.200] | 0.133 | 0.128 | 46/60 | 0.00 |
| llm-v0 | 0.449 [0.348, 0.551] | 0.529 | 0.383 [0.267, 0.517] | 0.567 | 0.478 | 9/60 | 0.42 |
| heur+llm-v0 | 0.461 [0.360, 0.562] | 0.549 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.42 |
| manual (상한) | 0.764 [0.674, 0.843] | 0.824 | 0.600 [0.483, 0.717] | 0.700 | 0.654 | 8/60 | 0.25 |
| heur+manual | 0.775 [0.685, 0.854] | 0.840 | 0.617 [0.500, 0.733] | 0.717 | 0.668 | 7/60 | 0.25 |
| **heavy, 절제 7종, heur+heavy, heur+manual+heavy** | 미실행: LLM 필요 | | | | | | |

- held-out이 dev보다 다 어렵다(manual 0.764 → 0.600). dev 질의는 labeler v0 때 손 라벨을 아는 사람이 써서 손 라벨 말과 더 가까웠을 것이다 [추론].
- held-out 스타일별 top1 맞은 수(10개 중, llm-v0 / manual): 구어 3 / 7, 격식 5 / 7, 오타 5 / 9, 동의어 4 / 7, 섞기 4 / 4, **간접 2 / 2**.

### 3.3 절제 계획 (전부 미실행: LLM 필요, 생성 1회로 대부분 나옴)
- 입력(1): `heavy-noinputs`(v0 입력만) vs `heavy` — 생성 1회 더.
- 관점(2a-d): `heavy-nosummary / -norequest / -noaction / -noen / -requestonly`는 같은 생성 결과에서 라벨만 빼서 잼(추가 호출 0). (d) negative는 검색 문서가 아니라서 `neg`(LLM 0)와 `rerank-reject-v1`(LLM 1회)로 잰다.
- 검증(3): `heavy-noverify` = 검증 전 라벨(추가 호출 0).

## 4. 검색 설정 [측정] (기존 라벨 위, 임베딩 문턱은 dev에서 고름: decisions-log labeler-v1 7)

| 라벨 | 검색 | dev top1 | dev 부정 오탐 | held-out top1 [95%] | held-out top3 | held-out MRR | held-out 후보 0 | held-out 부정 오탐 |
|---|---|---|---|---|---|---|---|---|
| heur+llm-v0 | base | 0.461 | 0.45 | 0.400 [0.283, 0.533] | 0.583 | 0.492 | 9/60 | 0.42 |
| heur+llm-v0 | mf-sum | 0.494 | 0.45 | 0.417 [0.300, 0.533] | 0.600 | 0.512 | 9/60 | 0.42 |
| heur+llm-v0 | neg | 0.461 | 0.45 | 0.400 | 0.583 | 0.492 | 9/60 | 0.42 |
| heur+llm-v0 | dense-minilm@0.7 | 0.360 | 0.30 | 0.233 [0.133, 0.333] | 0.417 | 0.334 | 2/60 | 0.25 |
| heur+llm-v0 | hybrid-minilm@0.7 | 0.461 | 0.70 | 0.417 [0.300, 0.533] | 0.617 | 0.517 | 2/60 | 0.67 |
| heur+llm-v0 | dense-e5-large@0.86 | 0.404 | 0.05 | 0.400 [0.283, 0.533] | 0.483 | 0.442 | 24/60 | 0.00 |
| heur+llm-v0 | **hybrid-e5-large@0.86** | 0.472 | 0.50 | **0.483 [0.367, 0.617]** | 0.650 | 0.571 | 8/60 | 0.42 |
| heur+llm-v0 | hybrid-e5-large@0.86+mf-sum | 0.483 | 0.50 | 0.500 [0.383, 0.633] | 0.667 | 0.585 | 8/60 | 0.42 |
| heur+manual | base | 0.775 | 0.45 | 0.617 [0.500, 0.733] | 0.717 | 0.668 | 7/60 | 0.25 |
| heur+manual | mf-sum | 0.787 | 0.45 | 0.633 [0.517, 0.750] | 0.717 | 0.679 | 7/60 | 0.25 |
| heur+manual | hybrid-e5-large@0.86 | 0.809 | 0.45 | 0.700 [0.583, 0.817] | 0.833 | 0.764 | 4/60 | 0.25 |
| heur+manual | hybrid-e5-large@0.86+mf-sum | 0.831 | 0.45 | 0.717 [0.600, 0.833] | 0.833 | 0.772 | 4/60 | 0.25 |
| heur+heavy (모든 설정), rerank-reject(v0/v1), global | | 미실행: LLM 필요 | | | | | | |

짝 차이(top1, base 대비): heur+llm-v0 dev mf-sum +0.034 [−0.022, +0.090], hybrid-e5 +0.011 [−0.034, +0.056] / held-out mf-sum +0.017 [−0.033, +0.083],
**hybrid-e5 +0.083 [+0.017, +0.167], hybrid-e5+mf-sum +0.100 [+0.033, +0.183]**, dense-minilm −0.167 [−0.317, −0.033].
heur+manual dev hybrid-e5 +0.034 [0.000, +0.079], +mf-sum +0.056 [+0.011, +0.112] / held-out +0.083 [0.000, +0.167], +0.100 [+0.017, +0.183].
전체 표(모든 문턱)는 `eval/label/results/heavy_tables.md`, 행 단위 `heavy_rows.jsonl`.

- 임베딩 지연(CPU, Mac) [측정]: MiniLM 질의 p50 5.9 ms / p95 8.7 ms, e5-large p50 55 ms / p95 98 ms(처음 받기+적재 137 s, 2.2 GB, 문서 500개 인코딩 12.8 s).
  둘 다 1초 기준 안. 평가 서버에서 e5를 켜면 지도 전부를 시작 때 인코딩해서 시작이 약 150 s 걸린다(작업자 1, warm-up 넣기 전에는 첫 요청이 하네스 10 s timeout에 걸려 실행 1번을 버렸다).
- e5 점수는 0.73-0.86에 몰려 있어서 문턱이 민감하다(0.80: 부정 오탐 1.0, 0.86: dev 0.05-0.45). MiniLM은 '차 세금 내야 돼'를 '주문 취소하기'에 0.73으로 붙이는 등 한국어 구어에 약하다 [측정, 손 확인 5문장].
- 판단 [판단]: 다필드와 negative 거절은 view/negative가 있는 무거운 라벨에서만 의미가 있어 지금 0인 게 당연하다. e5 RRF는 held-out에서 유일하게 구간이 0을 넘었지만 dev에서는 아니라서
  "효과 있음"이라고 쓰지 않는다. 오탐을 함께 올리지 않는 문턱(0.86)에서도 heur+llm-v0 dev 부정 오탐은 0.45 → 0.50.

## 5. 끝에서 끝 [측정 + 미실행]

### 5.1 fresh held-out (`results/labeler-v1/fresh/report.md`, `python -m eval.label.heavy_e2e_report`)

<!-- 표는 heavy_e2e_report가 results/에서 다시 만든다. 아래는 2026-11-06 측정분 -->
| 시스템 | 성공 (340, Wilson 95%) | reachable / needs-conf / unreachable | LLM 호출/에피소드 | 첫 안내 p50 | 출처 |
|---|---|---|---|---|---|
| S0 | 76 = 22% [18, 27] | 26 / 0 / 30% | 0 | 231 ms | fresh-v2(저장) |
| **S0+L** (ls-llm-v0, 실행 LLM 0) | 69 = 20% [16, 25] | 26 / 0 / 20% | 0 | 228 ms | **이번에 처음** |
| S0+L+E (ls-llm-v0 + e5 RRF@0.86, LLM 0) | 79 = 23% [19, 28] | 32 / 0 / 20% | 0 | 293 ms (작업자 1) | 이번(탐색용, 규칙 9로 채택 안 된 설정) |
| S0+L+R | 114 = 34% [29, 39] | 28 / 0 / 71% | 0.84 | 544 ms | fresh-v2(저장) |
| S0+G | 143 = 42% [37, 47] | 38 / 0 / 82% | 1.00 | 1,701 ms | wave3a(저장) |
| S1 | 207 = 61% [56, 66] | 63 / 27 / 81% | 2.92 | 1,134 ms | fresh-v2 rep1(저장) |
| S0+Lh, S0+Lh+R, S0+Lh+G (+ 규칙 9 설정) | 미실행: LLM 필요 | | | | |

과제 단위 짝(cluster_test, 과제 68): S0+L − S0 −2.1%p [−6.8, +2.9], p = 0.49; **S0+L+E − S0+L +2.9%p [+0.9, +5.6], p = 0.031**; S0+L+E − S0+L+R −10.3%p [−17.6, −2.9], p = 0.01.

- S0+L+E는 reachable만 오른다(26 → 32%), unreachable은 그대로 20%(임베딩이 '없음'을 못 가림). 사전 등록 규칙으로 고른 설정이 아니고 1회 실행이라 "작지만 0보다 큰 이득이 한 번 보였다"까지만 쓴다 [판단].
- 첫 안내 p50 293 ms는 작업자 1(다른 S0 계열은 3)이고 e5 질의 인코딩(약 55 ms)이 들어 있다. 지연 비교는 깨끗하지 않다.
- 첫 실행(작업자 3, warm-up 없음)은 첫 요청 timeout으로 버렸다(decisions-log labeler-v1 11).

fresh 지도에는 손 라벨(ls-manual-ko-v0)이 들어 있어서(fresh-v2와 같음) 위 S0 계열은 '휴리스틱 + 손 라벨 + (LLM 라벨)'이다. 무거운 라벨 단계도 같은 지도 위에 더한다(S0+Lh = 휴리스틱 + 손 + heavy).

### 5.2 실사이트 (재생 불가 → 목표 검색만, `eval/label/results/realsite_heavy.json`)

HAR 재생 캐시(`eval/cache/realsite/*/har`)가 이 기계 어디에도 없다(git 무시 + 원래 작업 트리 삭제, wave 3a §18.2와 같은 사정). 다시 크롤하면 지도가 바뀌어 기존 숫자와 비교가 안 되므로
에피소드는 안 돌리고 **같은 204 요청의 목표 검색**만 잰다. 이 계산의 S0/S0+L 후보 목록은 기존 실행(results/realsite/main)의 서버 후보와 151/151 같다.

| 시스템 | top1 [Wilson] | top3 | MRR | 후보 0 (= 실패 표 '검색: 후보 0개') | 1위 오답 (≥ '검색 오탐') | 도달 불가에 후보 (≥ '없는 기능인데 안내') | LLM 호출 |
|---|---|---|---|---|---|---|---|
| S0 | 0.338 [0.267, 0.416] | 0.430 | 0.385 | 56/151 | 44 | 6/42 | 0 |
| S0+L | 0.377 [0.304, 0.457] | 0.543 | 0.473 | 8/151 | 86 | 19/42 | 0 |
| S0+L / mf-sum | 0.351 [0.279, 0.430] | 0.583 | 0.478 | 8/151 | 90 | 19/42 | 0 |
| S0+L / hybrid-e5-large@0.86 | 0.371 [0.298, 0.450] | 0.623 | 0.510 | 7/151 | 88 | 21/42 | 0 |
| S0+L+R, S0+Lh, S0+Lh(+mf/+e5), S0+Lh+R | 미실행: LLM 필요 | | | | | | |

- 실사이트에서는 e5 RRF가 top1을 못 올리고(−0.006) top3만 올린다(+0.08). 후보를 더 찾지만 1위를 못 고르는 형태 → rerank(LLM)와 붙여야 의미가 있다 [추론].
- 실패 표(docs/realsite.md §7)의 S0+L 원인 '검색: 후보 0개 8 / 검색 오탐 34 / 없는 기능인데 안내 12'와 비교하면, 검색만 본 상한은 후보 0 8, 1위 오답 86, 도달 불가 후보 19다
  (에피소드 쪽은 1위가 틀려도 다른 원인으로 먼저 실패하거나 위젯이 다음 후보로 넘어가서 수가 더 적다).

## 6. 실패 25개 손 분류 (가벼운 라벨 S0+L, `eval/label/results/failures_light_sample.md`) [측정 + 판단]

표본: held-out(heur+llm-v0, base) / 실사이트(S0+L) / fresh(S0+L 끝에서 끝) 실패에서 seed 7로 번갈아 25개(`python -m eval.label.heavy_failures --labels heur+llm-v0 --realsite S0+L --fresh results/labeler-v1/fresh/S0+L`).
fresh는 trace에 고른 목표가 없어서 같은 지도로 검색을 다시 해 1위와 '정답 화면이 지도에 있나'를 봤다.

| 분류 | 수 | 예 |
|---|---|---|
| label gap (라벨에 그 말/뜻이 없음) | 18 | '종이로 뽑아서'→Print 후보 0, '발전기금'→'기부안내' 후보 0, '휠체어'→/accessibility(본문엔 step-free access), 'Eastside'가 라벨에서 '동부 분관'으로 번역돼 사라짐, 사이트 밖 'Status page' 라벨이 '서비스 소개'/'내 정보 페이지' 1위, '국세청' 동의어 없음 |
| retrieval gap (라벨은 있는데 검색이 못 고름) | 2 | 오타 '설쩡'/'조희'로 bigram이 깨져 정답 2위 이하 |
| graph gap (정답 화면/버튼이 지도에 없음) | 5 | 전입 '신청서 제출', 대출 'Renew', 공지 34번, 회의실 대관, 민원 1018 처리 현황 |
| widget gap | 0 | (이 표본에는 없음. 실사이트 전체에서는 호버 메뉴 단계 16-24 에피소드, docs/realsite.md §7) |

- 무거운 라벨이 겨냥하는 것은 label gap 18 중 간접/동의어/본문 낱말 유형(대략 12개)이다 [판단]. graph gap 5는 라벨로 못 고친다(fresh S0 실패 원인 1위도 지도 합침/없음, docs/eval.md §17).
- **무거운 라벨 쪽 25개 분류는 미실행**: `tools/run_labeler_v1_llm_stage.sh`가 `eval/label/results/failures_heavy_sample.md`(분류 칸 빈 표)를 만든다. 같은 4분류로 사람이 채운다.

## 7. 비용 [측정 + 추정]

- 가벼운 라벨(기존, 참고): fresh 두 지도 ls-llm-v0 응답 64개, 입력 44,090 / 출력 8,006 토큰(캐시 기록) [측정].
- 무거운 라벨(추정, 호출 수만): 상태당 1회 + 핵심 행동이 있는 상태 1회 + 다시 만들기 최대 2회. 지도별 기본 호출(다시 만들기 빼고) [측정: `assign_key_actions`로 셈]:

| 지도 | 상태 | 핵심 행동 있는 상태 | 핵심 행동 | 기본 호출 | 다시 만들기 최대 |
|---|---|---|---|---|---|
| mini-admin (dev) | 13 | 8 | 18 | 21 | 26 |
| govuk-demo (dev) | 11 | 11 | 90 | 22 | 22 |
| saesol-gov | 30 | 12 | 30 | 42 | 60 |
| riverside-lib | 34 | 16 | 41 | 50 | 68 |
| gov.uk | 18 | 18 | 154 | 36 | 36 |
| data.go.kr | 18 | 16 | 138 | 34 | 36 |
| 건국대 | 8 | 8 | 86 | 16 | 16 |
| sauce-demo | 10 | 7 | 36 | 17 | 20 |

  합계 기본 238 + noinputs 절제 43 + 다시 만들기 최대 약 330. 상태 호출은 출력 최대 700 토큰, 행동 호출은 120 + 110 × 행동 수.
  가벼운 라벨(상태당 1회)의 약 1.2-2.5배 호출, 출력 토큰은 더 많다 [추정]. 사이트당 비용(학교 서버라 돈 0, 시간·토큰)은 실행 뒤 `labels/<set>.report.json`/`heavy.json heavy_stats`에 남는다.

## 8. 미실행: LLM 필요 (실행 명령과 예상 호출 수)

```
curl -s localhost:18001/v1/models          # qwen35-9b가 보이면
bash tools/run_labeler_v1_llm_stage.sh     # 재개 가능(끝난 단계 건너뜀, 응답 캐시 eval/label/llm_cache_heavy), 동시 3 이하, 유료 API 없음
```

| 단계 | 명령(스크립트 안) | 예상 LLM 호출 | 산출물 | 문서 반영 |
|---|---|---|---|---|
| 0 | `python -m tests.test_label_heavy` (라이브 1상태) | 1-2 | PASS | - |
| 1 | `python -m eval.label.eval_heavy` (데모 지도 2개 × full/noinputs 생성 + dev/held-out 검색, rerank-reject v0/v1, global) | 생성 약 90 + 다시 만들기 ≤ 100, 검색 약 1,100(출력 20토큰) | `eval/label/results/heavy.json`, `heavy_rows.jsonl`, `heavy_labels/`, `heavy_tables.md` | §3.2, §3.3, §4, §7 |
| 2 | `python -m eval.label.eval_realsite` (실사이트 4곳 생성 + S0+L/S0+Lh rerank-reject) | 생성 약 100 + ≤ 110, rerank 약 400 | `realsite_heavy.json` | §5.2 |
| 3 | `python -m eval.variants heavy-labels --sites saesol-gov,riverside-lib` | 생성 약 92 + ≤ 130 | `eval/scratch/maps/heavy/` | §7 |
| 4 | fresh `S0+Lh`, `S0+Lh+R`, `S0+Lh+G` (+ 규칙 9가 고른 LLM 0회 설정) | 0 / 약 290 / 340 | `results/labeler-v1/fresh/*` | §5.1 |
| 5 | `heavy_e2e_report`, `heavy_failures` | 0 | `report.md`, `failures_heavy_sample.md` | §5.1, §6(분류는 손으로) |

합계 약 2,400-2,800회(대부분 고르기 응답). 공유 서버 70 tok/s, 동시 3 기준 대략 1-2시간 [추정]. 단계 1 직후 규칙 9(`python -m eval.label.heavy_tables --pick-e2e`)가 끝에서 끝용 LLM 0회 검색을 고른다.
반영할 때 판정은 decisions-log labeler-v1 8의 문장 규칙을 따른다(held-out top1 heavy − llm-v0 하한 > 0, fresh S0+Lh − S0+L 하한 > 0).

## 9. 스키마 구멍 / 이율원이 확인할 것

1. **facts는 원래 빌더(관측기) 몫**: 이번엔 axis/build를 안 건드려서 뒤에 HTML로 채웠다(JS로 그리는 내용 없음, 제자리 상태는 지도의 요소 차이로 대신). 빌더 v0.2에 `PageFacts`를 빌드 때 쓰게 하면 재크롤 없이 같아진다.
2. **weak 표시 자리**: manifest가 불변이라 라벨 세트 메타 notes + `labels/<set>.report.json`에 둠. LabelSetMeta에 `quality` 같은 칸을 둘지.
3. **`LabelSetMeta.cost`에 다시 만들기/검증 비용을 나눌 칸 없음**(notes에 적음, labeler.md §5-2와 같은 구멍).
4. **negative 라벨의 쓰임새**: 지금은 거절 신호로만. 위젯에 "이 화면에서는 ○○은 못 해요" 문구로 쓸지는 제품 결정.
5. held-out 질의도 에이전트 1명이 썼다(사람 질의 아님). dev/held-out 차이(손 라벨 0.764 → 0.600)는 작성자 효과일 수 있다. 사람 질의 20-30개로 다시 재기를 권장(labeler.md §5-5와 같음).
6. e5-large는 2.2 GB, 서버 시작 약 150 s. 데모 기본에 넣을 크기는 아니다 [판단].

## 10. 재현 (LLM 없이 되는 것)

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY -m tests.test_label_heavy                                   # 5개(라이브 1개는 서버 꺼지면 SKIP)
$PY -m eval.label.eval_heavy --no-llm                           # 기준선 + 임베딩/다필드(무거운 라벨 캐시가 있으면 그것도), 약 5분(e5 인코딩)
$PY -m eval.label.eval_realsite --no-llm                        # 실사이트 S0/S0+L(+mf, +e5), 약 2분
$PY -m eval.label.heavy_tables > eval/label/results/heavy_tables.md
$PY -m eval.label.heavy_e2e_report                              # fresh 표(저장 결과만)
$PY -m axis.label.facts <버전 디렉터리> --fixture mini-admin --dry-run   # 화면 사실 보기
```
