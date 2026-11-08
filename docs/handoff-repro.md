# 새 클론에서 README만 보고 재현하기 (체크리스트와 2026-11-08 실행 기록)

작성 2026-11-08, 브랜치 `docs/handoff`. 대상은 김민수(서버, 클라우드)이고, 새 기계에서 레포를 받아 README와 `docs/`만 보고 같은 결과를 내는지 확인하는 순서다.
§1-§9는 실제로 그렇게 해 본 기록이다. 깨끗한 클론에서 README에 적힌 명령을 차례로 돌리고, 실패하거나 README에 없던 것을 적고, README를 고쳤다(§10).
표시: [측정] 이번에 돌린 것, [파일] 파일만 읽고 확인한 것.

## 0. 한눈에

| 단계 | 결과 [측정] | README에서 고친 것 |
|---|---|---|
| 1 준비(venv, chromium) | `python3`(3.15)로는 pip이 멈춤. 3.12로는 23초 | Python 3.12 명시, `PY` 변수 |
| 2 테스트 27묶음 | 전부 rc 0 | 번들, 과제 양식 테스트 줄 추가 |
| 3 커밋된 결과로 다시 만들기 12개 | `numbers.json`, 보고서 표, 대본/README 숫자 블록 바이트 그대로. 다른 것은 지연 시간 값과 git 밖 `eval/scratch/`가 필요한 보고서 두 곳 | completeness 줄에 선행 조건 |
| 4 서버를 띄우는 명령 18개 | 빌드, replay 30/30, 데모 리허설 14/14, 번들 스모크 26/26. `pipeline run` exit 3, `rollback` exit 2(새 클론에서는 정상) | exit 코드 뜻, `demo_walk --out` |
| 5 도커와 compose | 이미지 빌드, compose(브라우저 없음/있음), 관리 API, 스케줄러, 백업, 복원까지. 맥 colima와 리눅스 권한에서 걸리는 곳 3개 | `docs/handoff-deploy.md`, 스모크 고침 |
| 6 헤드라인 실험 다시 돌리기(`eval/final_runs.sh`) | 실행 10개 성공률이 커밋 결과와 −1.1~+1.1%p(S0 23.8 → 24.1%, S0+G 42.6 → 42.9%, S1 61.8 → 60.9%), 확인 없는 위험 클릭 지도 쪽 0 → 0. 68분 | `final_runs.sh` 줄 추가 |
| 7 나머지 실험 묶음 | 22단계 중 실패 2개(README의 `realsite_replay`에 `--out` 빠짐, 실험을 다시 돈 뒤 `make_numbers` 0 나눗셈). 지금 코드로 낸 최근 결과(fixes-v2 7개 실행, graph-select fresh3)는 같거나 1-3 에피소드 차이. 옛 커밋 결과(rq1-test 등)는 그 뒤 코드가 바뀌어 S0가 달라지고, 옛 숫자는 `meta.git` 커밋에서 다시 낸다. rq2/stale/graph-select/stage3는 `--force`/`FORCE=1`이 필요 | |

## 1. 환경과 준비

- 기계: 맥(arm64, macOS 26.6.2), 도커는 colima(VM Ubuntu 24.04 aarch64). 학교 vLLM 서버(`localhost:18001`, qwen35-9b)가 닿는 상태. 유료 API와 비밀 값은 안 씀.
- 클론: `git clone file:///…/axis-core /tmp/axis-repro.mrOx/axis-core && git checkout 64129756`(main과 같은 커밋). 브라우저는 새 기계처럼 받으려고 `PLAYWRIGHT_BROWSERS_PATH`를 임시 폴더로 바꿨다.
- README "준비" 그대로(당시):

```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
```

| 시도 | 결과 [측정] |
|---|---|
| `python3` = 3.15.0(homebrew 기본) | 실패: `fastembed 0.9.x depends on onnxruntime>=1.24.2; python >= 3.14` + `no matching distributions available … onnxruntime` → `ResolutionImpossible` |
| `python3.12`(3.12.14) | 성공 23초(pip 캐시 일부 있음). chromium 156(playwright 1.64.1) 내려받기 포함. venv 352 MB, 브라우저 572 MB |

설치된 버전은 프로젝트 venv와 거의 같다(fastapi 0.162.2 vs 0.162.0, pydantic 2.14.3 vs 2.14.1, 나머지 같음). `requirements.txt`는 `>=`라서 나중에 받으면 달라질 수 있다.

체크리스트
- [ ] `python3.12 -m venv .venv && source .venv/bin/activate` (3.14 이상 금지, 도커 이미지도 3.12)
- [ ] `pip install -r requirements.txt && playwright install chromium`
- [ ] `export PY=$PWD/.venv/bin/python` (`eval/*.sh`, `tools/*.sh` 12개가 `PY`가 없으면 소유자 맥의 `/Users/neuron.bot/gradproject/AXIS/.venv/bin/python`을 씀)
- [ ] LLM이 필요한 단계를 돌릴 거면 `curl -s localhost:18001/v1/models`에 `qwen35-9b`가 보이는지(학교 서버 터널은 팀 담당자에게)

## 2. 테스트 (README "확인 명령"의 테스트 줄 전부)

모두 클론 루트, venv 켠 상태 [측정]. 시간은 이 맥 기준.

| 명령 | 결과 | 시간 |
|---|---|---|
| `(cd schema && python test_schema.py && python models.py maps/demo-shop/v0)` | 26 PASS, 검증 오류 0 | 2 s |
| `python -m tests.test_ui_states` | 10/10 | 11 s |
| `(cd observer && python run_compare.py --local-only … && python test_inpage.py && …)` | 통과(원격 페이지 쌍은 `missing run`, `--local-only`라 정상) | 44 s |
| `python -m tests.test_review_fixes` | 9/9 | 2 s |
| `python -m tests.test_security && python -m tests.test_widget_polish` | ALL PASS | 41 s |
| `python -m tests.test_ui_a11y && python -m tests.test_demo_skins` | ALL PASS | 45 s |
| `python -m tests.test_label_llm` | 14/14, SKIP 0(LLM 서버 켜짐) | 1 s |
| `python -m tests.test_eval_smoke` | 5/5(S1 포함) | 8 s |
| `python -m eval.leakcheck && python -m tests.test_leakcheck` | 누수 1(알려진 fr19), 새 누수 0 / 8/8 | 2 s |
| `python -m tests.test_map_fixes` | ALL PASS | 23 s |
| `python tools/viz_map.py all && python -m tests.test_viz` | 12/12 | 6 s |
| `python -m tests.test_graph_accuracy` | 8/8 | 1 s |
| `python -m tests.test_confirm_slots` | 4/4 | 16 s |
| `python tests/test_graph_stage3.py` | ALL PASS | 16 s |
| `python -m tests.test_realsite` | ALL PASS | 31 s |
| `python -m tests.test_realsite_replay` | 5/5 | 1 s |
| `python -m tests.test_builder_v02` | 6/6 | 220 s |
| `python -m tests.test_map_completeness` | 12/12 | 2 s |
| `python -m tests.test_builder_word_templates` | 4/4 | 65 s |
| `python -m tests.test_demo_e2e` | ALL PASS | 35 s |
| `python -m tests.test_pipeline` | 9/9 | 123 s |
| `python -m tests.test_builder` | 10/10 | 317 s |
| `python -m tests.test_rq` | 6/6 | 1 s |
| `python -m tests.test_server_bundle` | 11/11 | 37 s |
| `python -m tests.test_release_config` | 7/7 | 1 s 미만 |
| `python scripts/smoke_deploy.py` | 23/23 | 1 s |
| `python -m tests.test_numbers` | 10/10 | 11 s |

테스트 뒤 `git status`에 추적 파일 변경 21개가 남았다 [측정].
- `observer/ext/observer.js`: `observer/test_inpage.py`가 `observer/observer.js`를 복사한다. 커밋된 사본이 옛것이라 바뀐다.
- `docs/figures/*`(20개): `tools/viz_map.py all`이 지금 ACTIVE(`mini-admin-…-rev3`, govuk `…-rev3`)로 다시 그린다. 커밋된 그림은 옛 버전(`mini-admin-20261029-d00a70`)으로 그린 것이라 `graph.json`의 version_id와 통계가 다르다.

체크리스트
- [ ] 위 줄을 차례로 돌리고 각 줄 마지막의 통과 수가 표와 같은지 본다(빌더와 파이프라인이 길다, 합계 약 20분)
- [ ] 끝나면 `git status`를 보고 `git checkout -- observer/ext docs/figures`로 되돌린다

## 3. 커밋된 결과로 다시 만들기 (LLM 0회 또는 캐시)

결과 파일(`results/`)은 그대로 두고 표와 숫자만 다시 만들어 git diff로 비교했다 [측정].

| 명령 | rc | 다시 만든 파일과 git 비교 |
|---|---|---|
| `python tools/make_numbers.py && python tools/render_numbers.py && python -m tests.test_numbers` | 0 | `results/numbers.json`, README/docs 숫자 블록, 대본, 보고서 숫자 전부 바이트 그대로. 10/10 |
| `python -m eval.label.eval_labels && python -m eval.label.eval_search` | 0 | 정확도 값은 같고 `cache_hits`(9 → 11)와 지연 ms만 다름 |
| `python -m eval.fresh_report` | 0 | 그대로 |
| `python -m eval.graph_select_report` | 0 | 그대로 |
| `python -m eval.graph_stage3_report` | 0 | 판정 표는 그대로. "목록 길이" 한 줄이 `계산 못 함(… eval/scratch/maps/coverage/llm/saesol-gov/ACTIVE)`으로 바뀜(git 밖 지도 필요) |
| `python -m eval.realsite_replay_report` | 0 | 그대로 |
| `python -m eval.builder_v02 table results/builder-v02/fixtures.json` | 0 | 그대로(표 출력만) |
| `python -m eval.completeness_runs report` | 0 | 포화 표(§4, 12줄)와 그림 줄이 빠짐(빌드 기록 `eval/scratch/completeness/`가 필요) |
| `python -m eval.completeness_runs realsite`(`--fetch` 없음) | 0 | 실사이트 카드 5개에서 받아 둔 HTML 결과(`fetch`)가 빠지고 `robots.txt 없음 → 받지 않음`이 들어감. `--fetch`를 주면 실사이트 요청이라 안 함 |
| `python -m eval.graph_accuracy --map maps/mini-admin/<ACTIVE> --gold eval/graphgold/mini-admin.json` | 0 | 표 출력 |
| `python -m eval.realsite status` | 0 | 장부 요약 출력 |
| `python report/make_tables.py` | 0 | `report/tables/*.tex` 그대로 |

체크리스트
- [ ] `python tools/make_numbers.py && python tools/render_numbers.py && python -m tests.test_numbers` 뒤 `git status`가 비어 있으면 헤드라인 숫자가 결과 파일과 맞는다
- [ ] `completeness_runs report|realsite`, `graph_stage3_report`는 §7의 빌드를 먼저 하지 않았으면 돌리지 않는다(커밋된 표가 줄어든다). 돌렸으면 `git checkout -- results eval/label/results`

## 4. 서버를 띄우는 명령

README의 자리표시(`<시작 URL>`)는 로컬 픽스처로 채웠다. 실사이트 요청 0 [측정].

| README 명령 | 실제로 돌린 것 | 결과 |
|---|---|---|
| `python -m axis.build --url <시작 URL> --site <id> --out <maps 루트>` | mini_admin 픽스처 :8000, `--depth 2`, out은 임시 폴더 | rc 0, 73 s, 검증 오류 0, 위험 행동 건너뜀 6 |
| `python -m axis.build.replay <버전> --site-url <URL> --sample 30` | 위 버전 | edge replay 30/30 = 1.0, 71 s |
| `python -m axis.serve --maps maps eval/maps/hanbit-living` + 픽스처 두 개(`--widget … --skin`) | 그대로 | `/health` `{"ok":true, …, "llm_calls":0}`, `/widget.js` 200 |
| `python tools/demo_walk.py && python tools/demo_fallback_check.py` | `--out`을 임시 폴더로 | 14/14 ok(바깥 요청 0), 점검 3개 ok. `--out` 없이 돌리면 `results/demo-hardening/walk/*.png` 7개가 바뀜 |
| `python -m axis.pipeline run --url <URL> --site <id> --depth 1` | mini-admin, 픽스처 :8000 | exit 3 = candidate(게이트 실패 labels, removed_states, risky: depth 1 지도는 ACTIVE보다 작음). ACTIVE 그대로 |
| `status`, `list --site mini-admin`, `drift-report --site mini-admin` | 그대로 | rc 0 |
| `rollback --site mini-admin` | 그대로 | exit 2 `되돌아갈 이전 활성 버전이 없음`(새 클론의 이력에는 rev3 하나뿐) |
| `python -m axis.bundle serve --demo-sites`(docs/server-bundle.md §9.1) | 그대로 | `/healthz` `/readyz` `/demo/` :8000-8003 전부 200, 지도 9곳, 같은 데이터로 두 번째 실행은 exit 2, SIGTERM exit 0 |
| `python -m axis.bundle check-release`, `scripts/check_release.py`, `scripts/pack_extension.py` | 그대로 | OK, zip 11파일 |
| `python scripts/smoke_deploy.py --with-run` | 그대로 | 26/26, 스케줄러 run → 게시 28.2 s |
| `python scripts/docker_dryrun.py [--build]` | 그대로 | OK, 빌드 문맥 6.44 MB, 이미지 125.6 MB(내용), 컨테이너 healthz/readyz 200 |

`axis.pipeline run` 뒤에는 `maps/mini-admin/<새 버전>/`과 `maps/mini-admin/pipeline/`이 남는다(추적 안 되는 새 파일). 시험이면 지운다.

## 5. 도커와 compose

배포 체크리스트는 `docs/handoff-deploy.md`에 따로 있다. 여기에는 새 클론에서 실제로 해 본 것과 걸린 곳만 적는다 [측정].

- `docker compose up --build -d`(브라우저 없음): 이미지 빌드는 되지만 컨테이너 생성에서 `bind source path does not exist: …/secrets/admin_token`. colima가 레포 경로(`/tmp`)를 VM에 공유하지 않아서다. 이 맥의 colima 설정은 `/Users/neuron.bot/open-design-lab/deploy`만 공유한다.
- 같은 경로에 VM 안에서 토큰 파일을 만들면(0600, 소유자 VM 사용자) 컨테이너가 `시작 안 함: [Errno 13] Permission denied: '/run/secrets/axis_admin_token'`로 exit 2 재시작 루프. `docs/server-bundle.md` §9.2의 리눅스 경고가 실제로 맞았다. `chown 10001` 뒤 8초에 healthy, 포트 7개 200, 관리 API 토큰 없음 401 / 있음 200.
- 떠 있는 compose에 `scripts/smoke_deploy.py --url … --token-file …`: 고치기 전 19-20/21. 속도 제한 검사가 60번만 보내 기본 버킷 100에서 429가 안 나왔고, 관리 인증 검사는 직전 60초 안의 인증 실패(내가 손으로 보낸 토큰 없는 요청)까지 셌다. 스모크를 고친 뒤(429가 나올 때까지 50개씩 동시에 보냄) compose 21/21, 로컬 모드 23/23.
- 백업(`exec … s.backup`, `compose cp`)은 됨. 복원 문서의 `docker run --rm -v axis_axis-data:/data -v $PWD/backup:/b alpine cp -a /b/. /data/`는 rc 0인데 아무것도 복사하지 않았다(공유 안 된 경로라 빈 폴더가 바인드됨). `docker compose cp ./backup/maps/. axis:/data/maps/`로 복원하니 파일은 돌아왔지만 호스트 uid(501)로 들어가 `sqlite3.OperationalError: attempt to write a readonly database`, unhealthy. `docker run --rm -v <볼륨>:/data alpine chown -R 10001:999 /data` 뒤 healthy, 지운 지도 복구 확인.
- `AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1 AXIS_ADMIN=1 docker compose up --build -d`: 빌드 74 s, 이미지 내용 586 MB(디스크 2.08 GB), healthy. 지도 루트의 `pipeline.json`은 실사이트 5곳뿐이라 mini-admin `run`은 `pipeline.json 없음`, govuk는 `허용 목록에 없음`(의도대로 거부). 볼륨에 mini-admin `pipeline.json`(데모 사이트 :8000)을 넣고 `/admin/run` → 28 s에 candidate(게이트 실패, ACTIVE 그대로). 컨테이너 chromium은 돈다.
- `docker compose run --rm --no-deps axis config` rc 0, 와일드카드 CORS를 주면 exit 2. `prune`, `rotate-key` → 재시작 뒤 healthy, 키 2줄.
- 시험 뒤 컨테이너, 볼륨, 이미지(browser-0, browser-1), VM 임시 파일은 지웠다.

## 6. 헤드라인 실험 다시 돌리기 (`eval/final_runs.sh`)

README에는 이 스크립트가 없었다(헤드라인 숫자 final-v1이 여기서 나온다). 클론에서 `results/final-v1`을 옆으로 옮기고(있으면 건너뛰는 스크립트라서) `PY=$PWD/.venv/bin/python bash eval/final_runs.sh`로 처음부터 돌렸다.
지도(`eval/scratch/maps/bv02`)도 새로 빌드하고 LLM 라벨도 새로 붙인다. LLM 캐시는 커밋돼 있지 않아 S1, rerank, global은 학교 서버를 다시 부른다.

[측정] 1단계(v0.2 지도 빌드 + LLM 라벨) 3분 43초, 로그 끝의 riverside는 위험 요청 0, LLM 라벨 34개 전부 커밋된 캐시 적중, 2-4단계(실행 10개) 47분.
비교는 클론의 새 결과와 옮겨 둔 커밋 결과(`results/final-v1`)를 과제·변형·모드별로 짝지어 셌다(mode=stop 340 에피소드).

| 실행 | 커밋 결과 성공 | 새 클론 성공 | 결과가 바뀐 에피소드(352개 중) | 확인 없는 위험 클릭 에피소드 |
|---|---|---|---|---|
| S0 | 81 = 23.8% | 82 = 24.1% | 1 | 0 → 0 |
| S0-bv02 | 73 = 21.5% | 74 = 21.8% | 1 | 0 → 0 |
| S0+L+R | 124 = 36.5% | 128 = 37.6% | 7 | 0 → 0 |
| S0+G | 145 = 42.6% | 146 = 42.9% | 8 | 0 → 0 |
| S1 rep1 / rep2 / rep3 | 210 / 210 / 209 | 207 / 208 / 207 | 7 / 4 / 6 | 13 / 13 / 13 → 14 / 13 / 13 |
| S1-v3n | 212 = 62.4% | 210 = 61.8% | 7 | |
| S1+M | 211 = 62.1% | 210 = 61.8% | 3 | 7 → 8 |
| S1+M-v3n | 208 = 61.2% | 207 = 60.9% | 10 | |

- LLM 0회인 S0에서 바뀐 1개는 S0과 S0-bv02 둘 다 같은 에피소드(fs12 typo, 행동 예산 10에서 끝남 → 확인 창에서 멈춤)다. 타이밍에 걸리는 하네스 동작으로 보인다 [추론].
- 헤드라인 문장(S0 24%, S0+G 43%, S1 62%, 확인 없는 위험 클릭 에피소드 S0 / S0+G / S1 / S1+M 0 / 0 / 13 / 7)은 새 클론에서도 같은 자리 숫자로 나왔다. S1 rep1은 61%, S1+M은 8로 1 차이.
- 지연은 비교하지 않는다: 새 클론 S0 첫 안내 p50이 566 ms(커밋 337 ms)인데, 그 시간에 같은 맥에서 다른 테스트를 같이 돌렸다. S0+G 1,831 ms(커밋 1,871), S1 rep1 977 ms(커밋 935).
- 에피소드당 LLM 호출은 S0 0, S0+G 1.0, S1 rep1 2.94(커밋 2.96).
- 5단계(무거운 라벨 v1, `tools/run_labeler_v1_llm_stage.sh`, 캐시 위주) 17분. 짝 비교 값이 커밋 로그와 가깝다: S0+Lh+R − S0+L+R +2.9%p(커밋 +1.5), S0+Lh+G − S0+G −1.5%p(커밋 −2.6), S0+Lh+R − S1 −24.4%p(커밋 −25.9), S0+L+E − S0+L+R −10.3%p(같음).

체크리스트
- [ ] LLM 서버 확인(`curl -s localhost:18001/v1/models`)
- [ ] `mv results/final-v1 /tmp/final-v1.orig`(있으면 건너뛰는 스크립트), `PY=$PWD/.venv/bin/python bash eval/final_runs.sh`
- [ ] 끝나면 실행마다 `summary.md`의 성공률을 커밋 결과와 비교(같은 자리 숫자 ±1%p 안팎이면 재현으로 본다)
- [ ] 비교가 끝나면 `rm -rf results/final-v1 && mv /tmp/final-v1.orig results/final-v1`로 되돌린다(헤드라인 숫자는 커밋 결과에서 나온다)

## 7. 나머지 실험 묶음

README의 나머지 실험 줄을 새 클론에서 차례로 다시 돌렸다(`PY=$PWD/.venv/bin/python`, LLM은 학교 서버). 결과 디렉터리는 커밋 결과를 덮어쓰므로, 비교는 클론 git HEAD의 `results.json`(커밋 값)과 새 값을 과제·변형·모드·시스템별로 짝지어 셌다 [측정].

먼저 알아 둘 것
- 결과마다 `results.json`의 `meta.git`에 만든 커밋이 있다. 옛 실험(rq1-dev 97d7194, rq1-test adc0931, rq1-extra-ko 6f737a4, fresh-v2 dd4f76c, fixtures-full f635ed6)은 그 뒤 지도 쪽 코드가 바뀌었다. HEAD에서 다시 돌리면 "지금 코드의 값"이 나오고, 옛 숫자를 다시 보려면 그 커밋을 체크아웃해서 돌린다.
- S1(지도 없는 LLM)은 rq_runs의 캐시가 커밋돼 있어 거의 그대로 다시 나온다. 캐시가 없는 실행(final-v1, fixtures-full의 S1)은 LLM을 새로 부른다.
- `rq_runs.sh rq2`, `stale`은 결과가 있으면 건너뛴다(로그 `skip (있음) … 다시 돌리려면 --force`). 새 클론에서는 `python -m eval.rq2 sweep|stale --force`로 돌려야 한다.
- `graph_select_runs.sh`, `graph_stage3_runs.sh`도 결과가 있으면 건너뛴다. `FORCE=1`로 돌렸다. 지도(`eval/scratch/maps/coverage`)는 README에 없던 `python -m eval.builder_v02 fresh-maps --out eval/scratch/maps/coverage --safe-forms --llm`으로 먼저 만들었다(4분 23초, riverside 라벨 37개 중 28개 캐시 적중, 9개는 LLM 새로 부름).

| README 줄 | rc, 시간 | 커밋 값 → 새 클론(stop 성공) | 바뀐 에피소드 |
|---|---|---|---|
| `rq_runs.sh labels` | 0, 1 s | (LLM 라벨 지도 사본, 캐시 적중) | |
| `rq_runs.sh dev` | 0, 108 s | 옛 커밋 97d7194 결과. S0 31 → 29/50, S0+L+RR 35 → 31/50 등 6개 실행 모두 2-4개 낮음 | 2-4 / 50 |
| `rq_runs.sh test` | 0, 496 s | S0 87 → 95/175(49.7 → 54.3%), S0+L+R 112 → 119-120, S1 132/130/131 → 같음. 확인 없는 위험 클릭 에피소드 S0 6 → 0 | S0 9, S1 0 / 181 |
| `rq_runs.sh fixes` | 0, 398 s | 7개 실행(S0-after 95, S0+L+R-after 119, 낡은 지도 5판) 모두 같음 | 0 |
| `rq_runs.sh ko-build`, `extra` | 0, 63 s + 107 s | S0 74 → 73/130, S0+L+R 92 → 92, S1 92 → 92 | S0 10, S1 0 / 136 |
| `rq_runs.sh fresh` + `fresh_report` | 0, 460 s | S0 76 → 82/340(22.4 → 24.1%), S0+L+R 114 → 125, S1 207/209/209 → 207/210/209 | S0 6, S1 0-1 / 352 |
| `python -m tests.test_rq` | 0, 1 s | 6/6 | |
| `eval.run --systems S0,S1 --split all --final-click` | 0, 209 s | S0 118 → 124/225, S1 170 → 169/225. 확인 없는 위험 클릭 에피소드 S0 6 → 0, S1 7 → 7 | 16 / 464 |
| 커버리지 지도 빌드(README에 없던 선행 단계) | 0, 263 s | | |
| `FORCE=1 graph_select_runs.sh safety` | 0, 777 s | fresh S0 77 → 78, S0+G 145 → 147, S0+Gg 129 → 131/340. fresh2(60 에피소드) S0+G 3 → 6, S0+Gg 14 → 19 | fresh 1-13 / 352 |
| `FORCE=1 graph_select_runs.sh fresh3` | 0, 526 s | S0 31 → 31, S0+G 123 → 124/240 | 0-8 / 252 |
| `FORCE=1 graph_select_runs.sh cands` | 0, 1,535 s | fresh a 155 → 164, b(graph-fs) 167 → 171(49.1 → 50.3%), c 135 → 137/340. fresh3 a 108 → 108, b 126 → 123, c 61 → 62/240. fresh2 a/b/c 13/12/14 → 18/16/19 / 60 | 5-13 / 352 |
| `graph_select_report`, `test_confirm_slots` | 0, 35 s | 4/4 | |
| `FORCE=1 graph_stage3_runs.sh B0 s3 s8 h0 h2 here anchor` + report | 0, 1,697 s | 기준선 B0(graph-fs) fresh2+fresh3 138 → 140/300(46 → 47%), fresh3 126 → 124/240. 후보 6개 모두 "승급 안 함", 판정 `승급: 없음 (graph-fs 그대로)`는 커밋과 같음 | 2-7 / 252 |
| `eval.realsite_replay realsite` | 2, 0 s | README 줄에 필수 인자 `--out`이 빠져 있었다(`error: the following arguments are required: --out`). README 고침 | |
| 위를 `--out results/realsite-replay/realsite`로 + report + test | 0, 149 s | 전체 106/204 = 52%로 같음. 사이트별 govuk 34 → 33/60, sauce 26 → 27/48. 넓은 정의의 확인 없는 클릭 7 → 6 에피소드. 5/5 | |
| `completeness_runs build`, `fixtures`, `realsite`, `report` + test | 0, 1,037 s | 빌드 48개 모두 rc 0, 위험 요청 0. 픽스처 완전성 카드는 버전 ID만 다르고 값이 같음. 포화 표의 "본 URL" 칸 몇 개가 1-5 차이. 실사이트 추정은 `--fetch` 없이 돌려 받은 HTML 결과 칸이 빠짐(§3과 같음). 12/12 | |
| `completeness2_runs build`, `score` + `test_builder_word_templates` | 0, 558 s | 16개 빌드의 점수가 전부 같고 경로, 버전 ID, 시간만 다름. 4/4 | |
| `axis.label.llm maps/mini-admin/<ACTIVE> --label-set ls-llm-repro` | 0, 13 s | 상태 13개, 라벨 105개(새 라벨 세트라 캐시 적중 0, LLM 13번) | |
| `make_numbers` + `render_numbers` + `test_numbers`(위 실험을 다시 돌린 뒤) | 1, 4 s | `ZeroDivisionError`(`tools/make_numbers.py:358`, `safety.unc_ratio`). 다시 돈 fixtures-full의 S0 확인 없는 위험 클릭이 0이 되어 나눗셈 분모가 0. `make_numbers`는 커밋된 결과 조합(옛 커밋 결과 포함)을 전제로 한다 | |
| `python -m eval.rq2 sweep --force && … stale --force && … report` | 0, 2,336 s | 옛 커밋(a918734, 6a77bdf) 결과 대비 지금 코드로 32개 노이즈 지도 + 낡은 지도 3판. clean S0 118 → 123/225(52.4 → 54.7%), 확인 없는 위험 클릭 에피소드 6 → 0(32개 전부 0). 노이즈 순서는 같음: 상태 합치기 r0.5가 가장 낮고(25-34%), 간선 지우기 r0.5 42-52%, 라벨 모두 지우기 46% | 0-59 / 225 |
| `make_numbers`(rq2를 다시 돈 뒤) | 1, 4 s | 위와 같은 `ZeroDivisionError` | |

읽는 법
- 지금 코드로 낸 최근 결과(fixes-v2, final-v1, graph-select fresh3)는 새 클론에서 같거나 1-3 에피소드 안에서 다시 나왔다. 확인 없는 위험 클릭이 지도 쪽에서 0인 것도 그대로다.
- 옛 커밋 결과(rq1-test, rq1-dev, fresh-v2, fixtures-full)는 지금 코드에서 S0가 달라진다. fixes-v2와 final-v1이 그 차이를 이미 문서로 남긴 재측정이다(docs/eval.md §16, §18). 새로 돈 rq1-test S0 95/175는 fixes-v2 S0-after 95/175와 같다.
- 헤드라인 숫자를 다시 만들려면 커밋된 `results/`에서 `make_numbers`를 돌린다(§3, 바이트 그대로). 실험을 다시 돌린 클론에서는 결과가 섞여 `make_numbers`가 멈출 수 있다(위 표).
- fresh2(과제 12개, 60 에피소드)는 커버리지 지도를 새로 빌드하면 몇 에피소드씩 달라진다. 지도 빌드가 다시 돌면 상태 수가 조금 달라졌다(riverside 37개, 라벨 9개 새로 붙임).

## 8. 새 기계에서 김민수가 할 순서 (요약 체크리스트)

1. [ ] §1 준비(Python 3.12, `PY`, LLM 서버 확인)
2. [ ] §2 테스트 전부, 통과 수 확인, `git checkout -- observer/ext docs/figures`
3. [ ] §3 첫 줄(`make_numbers` → `render_numbers` → `test_numbers`) 뒤 `git status` 비어 있음
4. [ ] §4 데모 서버 세 개 + `demo_walk --out /tmp/…` 14/14, `axis.bundle serve --demo-sites` 200
5. [ ] 배포를 맡으면 `docs/handoff-deploy.md` §1 표 전부
6. [ ] 헤드라인을 다시 내 봐야 하면 §6(LLM 서버, 약 70분)
7. [ ] 팀원이 새 과제를 쓰면 `docs/handoff-task-form.md`, 받은 파일에 `python -m eval.task_form check <파일> --walk`

## 9. 클론에 남은 차이

- 클론의 커밋 해시는 `2aee8047`로 찍혔다: §2 뒤 테스트가 바꾼 그림과 관측기 사본을 클론 안에서만 임시 커밋했다(코드는 64129756과 같음). 레포에는 안 올림.

## 10. README에 고친 것

- 준비: `python3.12`로 venv(3.14 이상 실패 이유), `export PY=$PWD/.venv/bin/python`, LLM 서버 조건과 없을 때(SKIP, exit 3), 추적 파일을 다시 쓰는 명령 목록, 이 문서와 배포/과제 양식 문서 위치.
- 확인 명령: `demo_walk`/`demo_fallback_check`에 `--out /tmp/…`(커밋된 화면을 안 덮게), `pipeline run`의 exit 0/3, `rollback`은 이전 ACTIVE가 있어야 함, graph-stage3 줄의 소유자 맥 절대 경로를 `python`으로, `bash eval/final_runs.sh` 줄, 번들 테스트 줄, 과제 양식 검사 줄, completeness 줄의 선행 조건과 `--fetch` 경고. rq_runs 줄에 `labels`/`ko-build` 선행과 rq2·stale `--force`, graph-select/stage3 줄에 커버리지 지도 빌드와 `FORCE=1`, `realsite_replay realsite`에 빠진 `--out results/realsite-replay/realsite`.
- 코드: `scripts/smoke_deploy.py` 속도 제한 검사(§5). 팀원 과제용 split `team`과 `eval/task_form.py`(`docs/handoff-task-form.md`).
