# AXIS

> 건국대학교 2026학년도 2학기 졸업프로젝트 I (3177-003) · 컴퓨터공학부 졸업프로젝트 4팀

## 프로젝트 개요

| 항목 | 내용 |
|---|---|
| 프로젝트명 | **AXIS** |
| 과목 | 건국대학교 2026학년도 2학기 졸업프로젝트 I (3177-003) |
| 개발 기간 | 2026.09 ~ 2026.12 |
| 팀 | 건국대학교 컴퓨터공학부 졸업프로젝트 4팀 |

### 프로젝트 소개

AXIS는 웹사이트를 미리 "화면 상태 → 행동 → 화면 상태" 그래프(사이트 지도)로 만들어 두고, 사용자가 자연어로 하고 싶은 일을 말하면
지도에서 길을 찾아 실제 화면 요소에 테두리를 그려 한 단계씩 안내하는 시스템이다. 예를 들어 "주문 취소하고 싶어"라고 하면
가는 길을 미리 보여 주고, 지금 눌러야 할 메뉴와 버튼을 차례로 표시한다. 클릭은 항상 사용자가 직접 하고,
되돌릴 수 없는 단계(취소 확정, 결제, 탈퇴 등)는 확인을 받은 뒤에만 안내한다.
연구로는 같은 과제에서 지도 기반 안내와 지도 없이 화면마다 LLM이 판단하는 안내를 성공률, 안전, 비용, 지연 면에서 비교한다.

### 주요 기능

- **사이트 지도 자동 생성** (`axis/build`): 브라우저로 사이트를 클릭 탐색해 화면과 행동을 그래프로 저장한다. 삭제·결제 같은 위험 버튼은 누르지 않고 위험 표시만 남긴다.
- **자연어 목표 검색** (`axis/serve`): 요청 문장으로 지도에서 목표 화면이나 버튼 후보를 찾는다. 기본은 LLM 없이 BM25 검색이고, 선택적으로 LLM 재정렬·목표 고르기를 쓴다.
- **단계별 화면 안내 위젯** (`widget/`): 경로 미리보기, 실제 요소의 테두리와 말풍선, 단계 카드로 안내한다. 엉뚱한 곳으로 가면 그 화면에서 길을 다시 찾고, 지도에 없는 화면이면 알려 준다.
- **안전 장치**: 되돌릴 수 없는 단계는 서버가 사용자 확인을 받기 전에는 버튼 위치를 주지 않는다. 위젯은 대신 클릭하지 않는다.
- **쉬운 설치**: 사이트 운영자는 `<script>` 한 줄로 위젯을 넣고, 운영자 태그가 없는 사이트는 크롬 확장(`extension/`)으로 넣는다.
- **지도 파이프라인** (`axis/pipeline`): 새 지도를 검증하고 이전 지도와 비교하는 게이트를 통과해야 서비스 지도로 교체한다. 롤백과 사이트 변경 감지를 지원한다.
- **평가 하네스** (`eval/`): 가짜 사이트와 실사이트 과제로 지도 안내와 지도 없는 LLM 안내를 같은 조건에서 비교한다.

### 참여 팀원

| 이름 | 담당 |
|---|---|
| 최환 | 그래프 스키마, 클릭 탐색기(빌더) |
| 김민수 | 사이트 환경(docker), 서버, 평가 하네스 |
| 엄정석 | 라벨러, 검색, LLM 목표 선택, 지도 없는 베이스라인 |
| 이율원 | 위젯/확장 UI, 시각화, 슬라이드, 데모 |

---

## 레포 안내 (AXIS core: state-action graph + shared observer)

사이트를 미리 상태-행동 그래프로 지도화하고, 자연어 요청에 대해 지도에서 경로를 찾아 화면에 안내한다.
기존 `team-axion/AXIS` 코드는 그대로 두고, 여기는 새 구조(2026-10-29 방향)로 시작한 레포다.

## 구성
- `schema/` 스키마 axis-graph/1 (rev2): `schema.md`(스펙), `models.py`(pydantic + 로더 + 검증 + 경로 + compare_versions), `maps/demo-shop/v0`(손으로 만든 예제 지도), `CHANGELOG.md`
- `observer/` 위젯과 빌더가 같이 쓰는 페이지 내 JS 관측기 `observer.js`, 안정성 헬퍼 `stability.py`, 스파이크 측정 코드와 결과 `report.md`
- `axis/crawl`, `axis/normalize` 기존 AXIS의 CDP 캡처/정규화(관측기 비교 기준선, `page.py`는 ARIA role 키 패치 반영)
- `axis/build` 빌더 v0(클릭 BFS → axis-graph/1 지도, replay 검증). 설명 `docs/builder.md`
- `tests/` 기존 AXIS 픽스처(합성 쇼핑몰, UI 페이지), 빌더용 `fixtures/mini_admin.py`, `test_ui_states.py`, `test_builder.py`
- `axis/serve` 데모 서버 v0(FastAPI: BM25 목표 검색 + 선택 LLM rerank/rewrite, plan/where/replan, StepEvent SQLite), `axis/label` 휴리스틱/수동/LLM 라벨러(`axis/llmclient.py` 학교 서버 클라이언트), `widget/axis-widget.js` 안내 위젯, `extension/` MV3 주입기, `maps/` 데모 지도(mini-admin, govuk-demo), `demo/` 시작 페이지. 설명 `docs/demo.md`
- `docs/team-brief.md` 중간보고(11/21)까지 방향/역할/일정
- `axis/pipeline` 지도 파이프라인(build → validate → label → diff → 게이트 → publish, rollback, drift-report, cron-line) + 서버 `/telemetry/drift`·`/verify`(런타임 폴백). 설명 `docs/pipeline.md`, 결정 `docs/decisions-log.md`
- `eval/` 평가 하네스(RQ1): 과제 50개(`eval/tasks`), S0 지도 안내 vs S1 지도 없는 LLM 안내, 스크립트 사용자, Wilson/McNemar 요약 -> `results/`. 설명 `docs/eval.md`
- `eval/label/` 라벨/검색 평가(손으로 쓴 질의 109개, 결과 `results/`). 설명 `docs/labeler.md`. 작업 중 결정 `docs/decisions-log.md`
- (labeler-v1, 중간) 무거운 빌드 때 라벨러 `axis/label/heavy.py` + 화면 사실 `axis/label/facts.py` + 선택 검색(다필드/임베딩/RRF). 무거운 라벨 생성은 LLM 서버 대기(`tools/run_labeler_v1_llm_stage.sh`). 설명 `docs/labeler-v1.md`
- `axis/bundle` 서버 + 지도 파이프라인 한 덩어리 배포(`python -m axis.bundle serve`, `Dockerfile`, `compose.yaml`): 재시작 없는 지도 교체(세션은 시작한 버전), 관리 API(127.0.0.1, 토큰), 스케줄러(허용 목록, 프로세스 사이 run 잠금), Host/XFF/CORS/기록 정책, 스모크 `scripts/smoke_deploy.py`. 설명 `docs/server-bundle.md`
- `tools/viz_map.py` 지도 시각화(슬라이드 그림 SVG/PNG, 탐색 순서, 경로 미리보기, `docs/figures/viewer.html` 뷰어). 설명 `docs/viz.md`
- `report/` 최종 보고서 초안(ACL 형식 LaTeX, xelatex + kotex, 표는 `report/make_tables.py`가 `results/`에서 생성). 빌드와 [TODO] 목록 `report/README.md`

## 준비
```
python3.12 -m venv .venv && source .venv/bin/activate   # Python 3.12(도커 이미지와 같음). 3.14 이상은 fastembed의 onnxruntime 휠이 없어 pip이 멈춘다
pip install -r requirements.txt && playwright install chromium
export PY=$PWD/.venv/bin/python                          # eval/*.sh, tools/*.sh는 PY가 없으면 소유자 맥의 venv 경로를 쓴다
```
- LLM이 필요한 것(S1, LLM 라벨, rerank/global 실험, `test_label_llm` 1개, `test_eval_smoke` S1)은 학교 vLLM 서버(OpenAI 호환, 기본 `http://localhost:18001/v1`, 모델 qwen35-9b, 주소는 `AXIS_LLM_URL`)가 닿아야 한다. 터널은 팀 담당자에게 받는다. 없으면 그 테스트는 SKIP, 실험 스크립트는 exit 3.
- 아래 명령 몇 개는 추적 파일을 다시 쓴다: observer 테스트(`observer/ext/observer.js`), `tools/viz_map.py all`(`docs/figures/`), `tools/demo_walk.py` 기본 출력(`results/demo-hardening/walk/`), `axis.pipeline run`(`maps/`), 실험 스크립트(`results/`). 확인만 했으면 `git status`를 보고 `git checkout -- <경로>`로 되돌린다.
- 새 클론에서 README만 따라 돌린 기록과 체크리스트는 `docs/handoff-repro.md`, 배포 체크리스트는 `docs/handoff-deploy.md`, 팀원 과제 양식은 `docs/handoff-task-form.md`.

## 확인 명령
```
(cd schema && python test_schema.py && python models.py maps/demo-shop/v0)   # 스키마 26개 테스트, 예제 지도 검증
python -m tests.test_ui_states                                               # 10/10
(cd observer && python run_compare.py --local-only --out results/ci && python test_inpage.py && python test_ui_selected.py && python test_rev2_edges.py)
python -m tests.test_builder                                                 # 빌더 10/10 (로컬 픽스처, 약 5분)
python -m axis.build --url <시작 URL> --site <id> --out <maps 루트> [--depth 2 --explore-search]   # 지도 만들기
python -m axis.build.replay <버전 디렉터리> --site-url <URL> --sample 30                          # 지도 정확도(edge replay)
python -m axis.serve --maps maps eval/maps/hanbit-living                     # 데모 서버 :8765 (docs/demo.md, --maps 없으면 maps/만)
python -m tests.fixtures.mini_admin --port 8000 --widget http://127.0.0.1:8765/widget.js --skin   # 위젯 태그가 들어간 데모 사이트(--skin = 데모 겉모습, CSS만)
python -m tests.fixtures.widget_v2_site --port 8001 --widget http://127.0.0.1:8765/widget.js --skin   # 한빛 리빙(호버 메뉴, 쿠키 배너)
python tools/demo_walk.py --out /tmp/axis-walk && python tools/demo_fallback_check.py --out /tmp/axis-fallback.json   # 위 세 서버를 띄운 채로: 데모 리허설 14단계 + 물러나기 점검 3개 (docs/demo.md §2.1)
python -m tests.test_demo_e2e [--govuk]                                      # 데모 e2e 13개 (운영자 모드 + 데모 명령 + 확장 + 선택 gov.uk)
python -m axis.pipeline run --url <시작 URL> --site <id> [--depth 1 ...]   # 빌드 → 게이트 → ACTIVE(exit 0) 또는 candidate(exit 3) (docs/pipeline.md)
python -m axis.pipeline status | list --site <id> | rollback --site <id> | drift-report --site <id>   # rollback은 이전 ACTIVE가 있어야 함(새 클론은 없음, exit 2)
python -m tests.test_pipeline                                                # 파이프라인/drift/verify 9개 (약 3-4분)
python tools/viz_map.py all && python -m tests.test_viz                     # 지도 그림 27장 → docs/figures, 검증 12개 (docs/viz.md)
python -m tests.test_security && python -m tests.test_widget_polish        # 보안 13개 + 위젯 다듬기 3개 (docs/security.md)
python -m tests.test_ui_a11y && python -m tests.test_demo_skins             # 위젯 접근성 6개 + 데모 스킨이 픽스처 DOM을 안 바꿨다는 증명 (docs/ui-redesign.md)
python -m tests.test_label_llm                                               # LLM 라벨러/검색 설정 14개 (LLM 서버 꺼지면 1개 SKIP)
python -m axis.label.llm <버전 디렉터리> --label-set ls-llm-v0                 # LLM 라벨(학교 서버 localhost:18001, docs/labeler.md)
python -m eval.label.eval_labels && python -m eval.label.eval_search         # 라벨/검색 평가(캐시 있으면 LLM 0회)
python -m eval.run --systems S0,S1 --split all --final-click --out results/fixtures-full   # 평가(지도 vs 지도 없음, docs/eval.md)
python -m tests.test_eval_smoke                                             # 평가 스모크 5개 (LLM 꺼져 있으면 S1 SKIP)
bash eval/rq_runs.sh dev|test|rq2|stale|extra && python -m tests.test_rq       # 지도 변형/노이즈/한국어 판 실험 (docs/eval.md §11-14). 새 클론은 먼저 labels(dev, test, fixes, fresh가 쓰는 LLM 라벨 지도), extra 앞에 ko-build. rq2, stale은 결과가 있으면 건너뜀(다시: python -m eval.rq2 sweep|stale --force)
python -m tests.test_review_fixes                                           # 독립 리뷰 1에서 고친 것 회귀 9개, 브라우저 없음 (docs/review-1.md)
python -m eval.leakcheck && python -m tests.test_leakcheck                      # 깨끗한 과제/질의 문장이 프롬프트·코드 낱말·손 라벨에 그대로 들어갔는지(알려진 누수는 KNOWN), 검사 8개
python -m tests.test_map_fixes                                              # 지도 쪽(S0) 버그 고친 것 회귀 10개, 약 1분 (docs/eval.md §16)
bash eval/rq_runs.sh fixes|fresh && python -m eval.fresh_report             # 고친 뒤 옛 TEST 재측정 + fresh held-out (docs/eval.md §16-17)
python -m eval.realsite build|run|status ... && python -m tests.test_realsite   # 실사이트 평가(예의 장치 + HAR 오프라인 재생, docs/realsite.md)
bash eval/final_runs.sh                                                      # 헤드라인 final-v1 실행(fresh 68과제, S0/S0+L+R/S0+G/S1 3번/S1+M), LLM 필요, 약 1시간, 결과 있으면 건너뜀 (docs/eval.md §18)
python tools/make_numbers.py && python tools/render_numbers.py && python -m tests.test_numbers   # 헤드라인 숫자 results/ -> results/numbers.json -> 대본/보고서/README·docs 블록, 검사 10개
python -m eval.graph_accuracy --map <버전 디렉터리> --gold eval/graphgold/<site>.json && python -m tests.test_graph_accuracy   # 지도 정확도(정답 그래프 대비, docs/graph-accuracy.md)
bash eval/graph_select_runs.sh safety|fresh3|cands && python -m eval.graph_select_report && python -m tests.test_confirm_slots   # 그래프로 목표 고르기 S0+Gg, 최종 구성 graph-fs 고르기(docs/graph-select.md). 지도는 먼저 python -m eval.builder_v02 fresh-maps --out eval/scratch/maps/coverage --safe-forms --llm, 결과가 있으면 건너뜀(FORCE=1)
python tests/test_graph_stage3.py && bash eval/graph_stage3_runs.sh B0 s3 s8 h0 h2 here anchor && python -m eval.graph_stage3_report   # graph-fs 목록 손잡이 ablation(docs/graph-stage3.md). 지도는 graph-select와 같음, 결과가 있으면 건너뜀(FORCE=1)
python -m eval.realsite_replay realsite --out results/realsite-replay/realsite && python -m eval.realsite_replay_report && python -m tests.test_realsite_replay   # graph-fs 실사이트 점검: 저장 지도 위 걷기 + HAR 재생 기록 대조(새 크롤 0, results/realsite-replay/report.md)
python -m tests.test_builder_v02 && python -m eval.builder_v02 table results/builder-v02/fixtures.json   # 빌더 v0.2(href 먼저, robots RFC 9309, 관문/경계, 쿠키 배너) 전/후, docs/builder-v02.md
python -m eval.completeness_runs build|fixtures|realsite|report && python -m tests.test_map_completeness   # 지도 완전성(정답 대비 + 실사이트 추정 + 완전성 카드, docs/map-completeness.md). report는 build가 만든 eval/scratch가 있어야 포화 표가 나옴, realsite에 --fetch를 주면 실사이트 요청
python -m eval.completeness2_runs build|score && python -m tests.test_builder_word_templates   # 빌더 --word-templates merge|verify|split 재측정(docs/map-completeness.md §9)
python -m tests.test_server_bundle && python -m tests.test_release_config && python scripts/smoke_deploy.py   # 번들 11개 + 배포 검사 7개 + 스모크 23개 (docs/server-bundle.md, docs/handoff-deploy.md)
python -m tests.test_task_form && python -m eval.task_form check docs/handoff-task-form-examples.jsonl --walk   # 팀원 과제 양식 검사기 3개 + 예시 4개 (docs/handoff-task-form.md)
```
`observer/test_volatile.py`는 난수 피드를 쓰는 불안정 테스트다(5번 로드 + 임계값 0.8이면 우연히 안정 판정되는 요소가 생김). 임계값/로드 횟수는 빌더에서 실사이트로 정한다.

## 상태 (2026-10-29 시작, 헤드라인은 2026-11-07)
<!-- numbers:readme-status (tools/render_numbers.py가 tools/numbers_blocks/readme-status.md로 채움, 블록 안은 손으로 고치지 말 것) -->
- 지금 헤드라인(2026-11-08 narrative-v3, 2026-11-10 narrative-v4에서 fresh5를 더함, `results/numbers.json`에서 생성, fresh는 평가 사용자 규칙 v2 기록): fresh 새 과제 68개(340 에피소드/시스템, 결과 전 고정 383a9b02, 그 뒤 실패 분석에 씀), final-v1 한 커밋에서 S0 24% [20, 29], S0+L+R 36%, S0+G 43% [38, 48], S1 62% [56, 67]. 확인 없는 위험 클릭 에피소드 S0 / S0+G / S1 / S1+M 0 / 0 / 13 / 7(지도 쪽은 v2 규칙에서 정답 위험 버튼 도달 0, v3에서는 S0+G 4 에피소드가 가서 모두 확인 먼저), 첫 안내 p50 337 / 1,871 / 942 ms(S1은 3번 반복의 중앙값). 최종 구성 graph-fs(커버리지 지도): fresh 49%, 고르는 세트 fresh2+fresh3 46%, 실사이트 지도 위 재생 근거 있는 성공 45%, 지도 위 52%(브라우저 재생 아님, 같은 에피소드 S0+L+R(fix1) 48%, S1 47%와 구분 안 됨, 넓은 정의로 확인 없는 클릭 적어도 7 에피소드). 실사이트 HAR 재생(11/6 main 실행) 4곳 59과제 204 에피소드: S0+L+R 43% vs S1 47%(p = 0.33). `docs/eval.md` §18-21, `docs/realsite.md` §0, `results/realsite-replay/report.md`, 서사 `docs/narrative-v3.md`
- 결과를 보지 않은 fresh5 한 번 판정(`results/fresh5-judge`, 사전 등록 `docs/decisions-log.md` 2026-11-09 eval/fresh5-judge, 평가 사용자 v3, 60과제 300 에피소드/시스템): S0 8%, graph-fs 34%, LMWF 34%, S1 33%, S1+M 36%. LMWF − graph-fs −0.3%p [−3.3, +2.3]로 확인 대상 묶기(`docs/design-v2-step2.md`)의 fresh4 이득 +9.7%p는 재현되지 않음. graph-fs − S1 +1.0%p [−10.7, +12.7], reachable(사후 부분 비교) −15.2%p [−30.4, −0.8], p = 0.073. 확인 없는 위험 클릭 에피소드 S1 37, S1+M 11, S0와 graph-fs, LMWF는 0. 서사 `docs/narrative-v4.md`
- 지도 안내가 낮은 이유(`docs/reachable-analysis.md`): fresh3 reachable에서 graph-fs 23%, 같은 지도에 정답 목표 주입 25%, 정답 화면을 넣은 오라클 지도 92%(상한). 과제 88개 중 정답이 지도에 따로 있는 것 18개. 빌더 템플릿 고침(`docs/builder-templates.md`, 최종 설정 = 항목 수집 + 제목 패턴)은 결과를 보기 전에 고정한 fresh4에서 S0 +3.9%p [−3.3, +12.2], graph-fs +5.0%p [−2.2, +13.9]로 구분 안 됨. 평가 사용자 한글 select 고침(v3, `docs/harness-select.md`): 성공이 바뀐 과제 2개. 안전: S0와 graph-fs 확인 없는 위험 클릭 0(108 실행), 다만 fresh4에서 확인 뒤 누르면 graph-fs 5/12 에피소드가 다른 대상 실행.
<!-- /numbers -->
- 있음: 스키마, 예제 지도, 관측기(CDP 대비 요소 재현율 99.7%, 정밀도 100%, 50페이지 측정), 안정성 헬퍼
- 있음(v0): 빌더 `axis/build` — 로컬 픽스처 3개에서 검증 오류 0, 위험/POST 엔드포인트 hit 0, 같은 픽스처 재빌드 state/action ID Jaccard 1.0, replay 30/30. 실사이트는 sauce-demo 스모크 1회(depth 1, 상태 8, 검증 오류 0, 문서 로드 37)뿐(`docs/builder.md` §7-10에 스키마 구멍, 한계, 정할 것)
- 있음(데모 v0, 2026-10-29): 서버 + BM25 검색(LLM 0회) + 위젯(운영자 `<script>`/확장 둘 다) + 휴리스틱·수동 한국어 라벨. mini_admin에서 "주문 취소하고 싶어" → 미리보기(되돌릴 수 없음 경고) → 단계별 테두리 → 재경로, 위젯이 누른 위험 요청 0, Enter→첫 테두리 p50 27 ms / p95 33 ms(로컬). gov.uk 쇼케이스는 확장으로 통과(`docs/demo.md` §4)
- 있음(2026-11-06): LLM 라벨러(바꿔 말하기 top1 0.45, 휴리스틱 0.11, 손 라벨 0.76), 선택 LLM rerank(+0.11, 약 0.2-0.3초). 서버 기본은 LLM 0회 그대로(`docs/labeler.md`)
- 있음(2026-11-06): 서버 쪽 안내 세션(되돌릴 수 없는 단계 확인을 서버가 쥠, 확인 전 locator 안 줌), isTrusted, closed shadow root, 요청 제한, ko/en, 엄격한 CSP 대응. 위협 모델/남은 위험 `docs/security.md`
- 있음(평가, 2026-11-06): 지도 없는 베이스라인(S1) + 평가 하네스. 픽스처 TEST 175 에피소드에서 S0 50% [42, 57] vs S1 74% [67, 80], S0는 LLM 0회·첫 안내 p50 217 ms, S1은 564 ms (`docs/eval.md`)
- 있음(평가 2차, 2026-11-06): 지도 쪽 개선 변형 — LLM 라벨 + LLM rerank-reject(S0+L+R) TEST 64% [57, 71] vs S1 75% [69, 81](과제 단위로는 구분 안 됨: −11.4%p [−25.1, +1.7], p = 0.14, 리뷰 2 / `results/wave3a/report.md`. LLM 라벨 이득 0), RQ2 노이즈(상태 합치기가 가장 해로움, 낡은 지도는 replay 게이트가 3/3 잡음), 3번 반복 결정성(S0·S0+L+R 0, S1 7 에피소드 뒤집힘), 한국어 UI 판 extra split(S1 확인 없는 위험 클릭 에피소드 1 → 11, 과제 1 → 4). `docs/eval.md` §11-15
- 있음(평가 3차, 2026-11-06): 지도 쪽 버그 고침(막대 가림, 결과 모르는 폼 제출 확인, 맴돌기 감지, `/verify` 문턱, 마지막 링크 뒤 안내 끝) + 새 픽스처 2개·새 과제 68개 fresh held-out(결과 전 고정 383a9b02): S0 22% [18, 27], S0+L+R 34% [29, 39], S1 61% [56, 66], 확인 없는 위험 클릭 0 / 0 / 15-16. 순위는 옛 TEST와 같고 차이는 커짐. `docs/eval.md` §16-17, `results/fresh-v2/summary.md`
- 있음(실사이트, 2026-11-06): 4곳(gov.uk, data.go.kr, 건국대, sauce-demo) 59과제 오프라인 재생 204 에피소드 — S0+L+R 43% vs S1 47%(p = 0.33), 한국어 UI에서는 지도 쪽 성공률이 더 높음, 문서 로드 519/800, dmv는 403 정지(`docs/realsite.md`)
- 있음(지도 정확도, 2026-11-06): 픽스처 5개 정답 그래프(상태 369 / 전이 5,918, 코드에서 손으로) 대비 평가 지도 — 아는 간선 정밀도 0.47-1.00, core 전이 재현율 0.18-0.83, 과병합(URL 템플릿) shop 38%·saesol 23%, locator 0.98-1.00. 템플릿 일반화를 끄면 경로 유효 +0.11~0.17. RQ2 노이즈 지도에서 경로 유효 ↔ S0 성공 순위 상관 0.98, fresh S0 실패의 36-55%가 그래프 탓(`docs/graph-accuracy.md`)
- 있음(2026-11-07): 그래프로 목표 고르기(graph-select, 최종 구성 graph-fs), 목록 설정 ablation(graph-stage3, 채택 없음), 실사이트 재생 점검(realsite-replay), 누수 검사(`eval/leakcheck.py`, 알려진 누수 fr19). 서버 CLI 기본은 BM25(LLM 0회)이고 graph-fs는 평가 하네스 `--search graph-fs`로 켠다
- 없음: 서버 기본 경로의 임베딩 검색(labeler-v1의 선택 옵션만 있음), 음성 입력
- 결정 기록: 관측기는 위젯/빌더 공용 JS 하나. 상세는 `schema/schema.md` §9
