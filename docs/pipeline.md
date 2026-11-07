# 지도 파이프라인 (build → validate → label → publish), 버전, 재생성, drift

작성 2026-11-06. 코드: `axis/pipeline/`(CLI), `axis/serve/drift.py`·`axis/serve/verify.py`(서버), `widget/axis-widget.js`의 `drift()` 함수 하나.
테스트: `tests/test_pipeline.py`(픽스처 `tests/fixtures/mini_admin_variants.py`). 최종 보고서의 "지도 운영" 절이 이 문서를 기준으로 한다.

## 1. 한눈에

```
python -m axis.pipeline run --url URL --site SITE [--label heuristic,manual|llm|none] [--out maps] [빌더 옵션...]

 build ──► validate ──► diff(ACTIVE) ──► (같으면 no-op, 끝)
 (하위 프로세스               │
  python -m axis.build)       ▼
                         label (heuristic / 수동 스펙 / llm)
                              ▼
                         gate: validator · build_status · labels · 사라진 상태/행동 비율 · dst 변경 비율
                               · 위험 행동 수 · replay(상위 N 경로)
                         ┌────┴────┐
                     통과 ▼         ▼ 실패 (또는 run 중에 ACTIVE가 바뀜, --no-replay)
                 ACTIVE 갱신     candidate로 남김 + 이유
                 activations.jsonl      (publish가 게이트를 다시 봄. 실패면 --force)
                         ▼
                 보고서 maps/<site>/pipeline/reports/<run_id>.md|.json, runs.jsonl
```

종료 코드: 0 게시/no-op, 3 candidate(게이트 실패), 2 실패(빌드/검증 오류, 설정 오류), 1 사용법, 4 같은 사이트 run이 다른 프로세스에서 도는 중(2026-11-08 추가, 아무것도 안 바꿈).

## 2. 버전 상태

버전 디렉터리(`manifest/states/actions`)는 불변이라 상태 칸을 둘 수 없다. 상태는 `ACTIVE`와 `activations.jsonl` 이력에서 계산한다.

```
                 run: 게이트 통과
   (build) ──► candidate ─────────────────────────► active ──── 다른 버전 publish / rollback ───► retired
                  │   ▲                               ▲                                            │
                  │   └── 게이트 실패 / 수동 빌드      │                                            │
                  └── publish VERSION (게이트 재확인, ─┘◄──────── rollback (--to 또는 스택에서 직전) ──┘
                      실패면 --force 필요)
```

- **candidate**: 한 번도 active가 된 적 없는 버전 (게이트에서 막혔거나 아직 안 올림)
- **active**: 지금 `ACTIVE`에 적힌 버전 (서버가 2초마다 확인해서 재시작 없이 바꿔 끼움, 안내 중 세션은 시작한 버전 그대로 — `docs/server-bundle.md` §3)
- **retired**: 예전에 active였다가 내려온 버전. `rollback`으로 다시 올릴 수 있다
- 같은 지도(no-op)는 버전을 만들지 않는다. 빌드 결과(staging)는 지우고 보고서만 남긴다
- 검증기 오류(content_hash 불일치 = 불변 파일이 바뀜 포함)가 있는 버전은 `--force`로도 못 올린다

## 3. 파일

```
maps/<site>/
  ACTIVE                       활성 version_id 한 줄 (임시 파일 + os.replace로 원자적으로 바꿈)
  activations.jsonl            추가만. {ts, action: bootstrap|publish|rollback, version_id, prev, by, reason, forced[, to_explicit]}
  pipeline.json                설정 (사람이 고침, 아래 §5)
  pipeline/runs.jsonl          run 한 번 = 한 줄 {run_id, version_id, outcome, why, active_before/after, failed_checks, report,
                               extra_files, completeness_would_pass}
  pipeline/reports/<run_id>.md|.json   사람용 보고서 (게이트 표 + 지도 완전성 카드 요약 + ACTIVE 대비 diff)
  <version_id>/                불변 버전 + labels/(추가만) + validation/<run_id>-path.json(kind=path_replay, 추가만)
                               + build_metrics.json, completeness.json(추가 파일, content_hash 밖)
maps/.staging/<run_id>/        run 도중에 생김. 빌드 → 검증 → (no-op이면 지움 / 아니면 maps/<site>/로 os.replace).
                               검증 오류·빌드 실패면 디버깅용으로 남는다(자동 정리 없음, 손으로 지움)
axis.db                        서버 SQLite. sessions/step_events(기존) + drift_events(새 표)
```

- **추가 파일 기록(2026-11-07, docs/map-completeness.md §9)**: 버전 manifest.json은 불변 + content_hash 대상이고 스키마가 `extra="forbid"`라
  거기에 칸을 더하지 않았다. 대신 run 기록(보고서 json/md, runs.jsonl)의 `extra_files.completeness = {path: "<version_id>/completeness.json",
  format: "axis-completeness/1", sha256(앞 16자), in_content_hash: false, gate_input: false}`와 `completeness` 요약(제안 문턱 통과 여부, 미달 검사,
  도착 모름·예산 frontier·단어 '*'·entry 도달·상태·문서 로드·cap)을 남긴다. 게이트/게시는 이 값을 안 본다. 카드 만들기나 기록이 실패하면 로그만 남기고 계속.

- `activations.jsonl`은 `schema/schema.md` §5-3의 L 항목(`{ts, version_id, by, reason}`)에 `action, prev, forced`를 더했다.
- 이력 파일 없이 `ACTIVE`만 있던 사이트(지금 체크인된 mini-admin, govuk-demo)는 첫 publish 때 지금 ACTIVE를 `bootstrap` 줄로 먼저 남긴다(rollback이 돌아갈 곳).
- `rollback`은 이력을 스택으로 다시 돌린다: publish = push, rollback = pop. 그래서 rollback을 두 번 하면 두 단계 전으로 간다. `--to V`는 예전에 active였던 버전만 받는다(candidate는 publish로).

## 4. 명령

| 명령 | 바꾸나 | 하는 일 |
|---|---|---|
| `run --url U --site S [--label ...] [--label-spec P] [--no-replay] [빌더 옵션]` | 예 | §1 전체. 모르는 옵션은 빌더로 넘김(`--depth 1 --loads 2` 등). `--activate/--out/--site/--url`과 그 줄임말은 거부(빌더 argparse가 줄임말을 받아서). `--no-replay`면 replay 검사 실패로 쳐서 candidate로 남김 |
| `status [--site S]` | 아니오 | 사이트별 ACTIVE, 버전/후보 수, 이력 길이, rollback 갈 곳, 마지막 run |
| `list --site S` | 아니오 | 버전 표: 상태(candidate/active/retired), 크기, build_status, 마지막 게이트 결과 |
| `diff A B --site S [--json]` | 아니오 | 사람용 diff(markdown) 또는 JSON |
| `publish V --site S [--force] [--reason R]` | 예 | 게이트 정적 검사를 지금 ACTIVE 기준으로 다시 하고, replay는 V의 `validation/`에 남은 마지막 path_replay 결과를, 라벨은 V의 마지막 run 결과를 씀. 실패면 `--force` 필요(이력에 forced=true) |
| `rollback --site S [--to V]` | 예 | 직전 활성 버전으로(스택 pop) 또는 V로 |
| `drift-report --site S [--db axis.db] [--json]` | 아니오 | drift 핫스팟 + 재빌드 권고(§7) |
| `cron-line --site S [--launchd]` | 아니오 | 정기 재생성 crontab 한 줄 / launchd plist (§8). 번들 스케줄러를 쓰면 필요 없음 |
| `init-config --site S [--url U]` | 예(설정 파일만) | 기본값으로 `pipeline.json` 만들기, 있으면 그대로 |

라벨: `--label`(쉼표 목록)이 없으면 `pipeline.json labels`(기본 `heuristic`)에, 수동 스펙(`--label-spec` > `pipeline.json label_spec` > `axis/label/specs/<site>.json`)이 있으면 `manual`을 더한다. `--label manual`인데 스펙이 없으면, `--label llm`인데 `axis.label.llm` 모듈이 없으면 빌드 전에 오류(exit 2). llm 라벨러 계약: `axis.label.llm.main([version_dir]) -> 0`이고 `labels/`에 새 세트를 추가.

## 5. 게이트 정책 (`maps/<site>/pipeline.json` "gate")

| 검사 | 설정 | 기본 | 이유 |
|---|---|---|---|
| validator | `allow_validator_warnings` | 오류 0 필수, 경고 허용 | 오류 = 로더/경로가 깨짐. 경고(W_UNREACHABLE 등)는 실사이트에서 흔해서 기본 허용 |
| build_status | `require_build_ok` | true | partial = 상한에 걸려 덜 본 지도. 실사이트는 상한이 흔하니 사이트별로 false로 둘 수 있음 |
| labels | `require_labels_ok` | true | 수동 스펙의 상태/행동이 새 지도에 없으면 목표가 사라진 것 |
| removed_states | `max_removed_states_frac` | 0.10 | ACTIVE 상태 중 사라진 비율. 페이지 삭제/빌드 실패를 잡음 |
| removed_actions | `max_removed_actions_frac` | 0.20 | 이름 변경은 행동 삭제+추가로 보여서 상태보다 느슨하게 |
| dst_changed | `max_dst_changed_frac` | 0.10 | 공통 행동 중 도착이 바뀐 비율 |
| risky | `block_risky_decrease` | true | ACTIVE의 위험(yes) 행동이 하나라도 사라지거나 yes가 아니게 되면 막음(개수가 아니라 action_id로. 다른 곳에 새 위험 행동이 생겨 개수가 같아도 막음). 위험 표시가 조용히 사라지면 위젯이 확인 창을 안 띄움 |
| replay | `replay.enabled/top_n/min_pass_rate/delay_ms` | true / 5 / 1.0 / 300 | 상위 N 경로를 실제 사이트에서 다시 밟음. 하나라도 실패면 막음. entry 말고 상태가 있는데 고른 경로가 0개여도 막음. `enabled=false`(설정)는 통과, `--no-replay`(그 run만)는 실패 |

"상위 N 경로": 라벨이 가리키는 목표 상태(행동 목표면 dst를 아는 비위험 행동은 dst, 아니면 출발 상태)를 (수동 라벨 수, 라벨 수, 경로 길이) 큰 순으로 N개, entry에서 `models.plan()` 경로의 마지막 행동을 `axis.build.replay.Replayer.replay()`로 실행한다(entry부터 경로 전체를 다시 밟고 단계마다 도착 상태 확인). 위험(yes) 행동은 목표여도 누르지 않고, 중간에 위험(yes) 행동을 거치는 경로는 고르지 않는다(unknown 위험 단계는 지나갈 수 있음 — 빌더 Browser가 non-GET을 전부 막고 Replayer가 위험 패턴 이름을 거부하는 것이 안전망).

게시 직전에 ACTIVE를 다시 읽어서 run 시작 때와 다르면(그사이 누가 rollback/publish) 게시하지 않고 candidate로 남긴다(낡은 기준으로 만든 diff/게이트라서). ~~프로세스 사이 잠금은 없다~~ → **2026-11-08(feat/server-bundle)**: `run`은 사이트별 `maps/<site>/pipeline/run.lock`(flock, `axis/pipeline/lock.py`)을 잡고 돈다. 이미 잡혀 있으면(cron, 번들 스케줄러, 손 명령) 아무것도 안 하고 exit 4. 죽은 프로세스의 잠금은 커널이 풀고, 남은 내용은 다음 run이 stale로 알린다. publish/rollback은 이 잠금을 안 잡는다(run 중에도 되고, run은 위 규칙으로 candidate).

임계값은 mini_admin(상태 11-13개) 한 사이트로만 정한 값이다 [판단]. 실사이트에서 재빌드 2번의 diff를 보고 정해야 한다(§10).

ACTIVE가 없는 첫 run은 diff 검사를 건너뛰고 validator/build_status/labels/replay만 본다.

## 6. diff ("같은 지도" 판정)

비교 단위는 ID다. state_id = url_template + ui_key + variant, action_id = 출발 상태 + 종류 + 요소 키(마스킹한 이름 포함).
- 이름이 바뀐 버튼은 "삭제 1 + 추가 1"로 보인다.
- 같은 ID에서 비교하는 칸: 상태는 `signature.skeleton_hash`, `entry`, `volatile_regions`. 행동은 dst, dst_unknown_reason, risk.irreversible, locator(role/name/name_match/nth/within), requires, param_slot, target_url_template.
- 비교 안 하는 칸: title, sample_urls, observed_n, stability, dst_consistency, risk.evidence 문구.
  **실측**: mini_admin을 같은 설정(depth 1, loads 2)으로 두 번 빌드하면 state/action Jaccard 1.0, dst_agreement 1.0인데 content_hash는 다르다. 차이는 `/orders/*` 상태의 title/sample_urls 하나(대시보드 무작위 피드의 주문 번호). 그래서 no-op 판정을 content_hash로 하면 매번 새 버전이 생긴다 → 구조 비교로 판정.
- 보고서 순서: 요약(개수, 비율, compare_versions) → 사라진 상태 → 새 상태 → 바뀐 상태 → 사라진 위험 행동 → 사라진/새/바뀐 행동.

## 7. drift 텔레메트리 (R3 감지 + 재빌드 권고)

`POST /telemetry/drift` (위젯이 보냄, **위젯 세션 토큰 필요** — main의 `/session/*`과 같은 규칙, `axis/serve/runtime.py`)

```json
{"token": "v1.<session>.<hmac>", "kind": "locator_miss | unexpected_state | replan_loop",
 "state_id": "s_..", "action_id": "a_..", "verdict": "...", "score": 0.4, "ground_via": "...", "recovered": true, "replans": 3}
```
- site, version_id, session_id는 **서버가 세션에서 채운다**(위젯이 보내면 422). 토큰이 없으면 422, 위조/만료면 401.
- 칸은 ID·열거값·숫자뿐이다. 모르는 칸(예: `text`)은 422, ID 모양이 아니면 422. 사용자 질의/화면 글/URL은 안 받는다.
- state_id/action_id는 **그 세션 경로의 지금 단계까지(0..pos)**에 있어야 한다(아니면 422). 아무 지도 ID나 보내서 다른 지점을 의심 지점으로 만들 수 없게.
- `replan_loop`은 위젯 값을 안 믿는다: 서버 경로 판(`rev`)이 3 이상일 때만 받고(아니면 409) ID 없이 `replans=rev`로 쓴다.
- 같은 (세션, 종류, 상태, 행동)은 한 번만 쓴다(두 번째부터 `{"ok": true, "duplicate": true}`). 세션당 50행까지(429). 요청 속도/본문 크기는 main의 Limits 미들웨어가 그대로 막는다. 남는 한계: 세션 만들기가 무료라 세션을 여러 개 만들면 보고서를 부풀릴 수는 있다(권고는 출력뿐, 재빌드는 사람이 판단) [판단].
- 종류: `locator_miss` = 단계 요소를 못 찾음(`recovered` = /verify가 대체 요소를 찾았나), `unexpected_state` = 서버 판정이 lost(지도 밖/크게 다름), `replan_loop` = 위 규칙.
- 저장: `axis.db`의 `drift_events` 표(`axis/serve/drift.py DRIFT_DDL`). `GET /telemetry/drift?site=&window_days=`는 집계(ID와 숫자만, 토큰 없음). 기간은 기본 14일, 0 초과 365 이하(아니면 422), 이벤트 기록 잠금을 잡지 않고 따로 연 읽기 전용 연결로 계산.
- 집계 단위: 버전 → 지점(state_id, action_id, kind)별 이벤트 수와 서로 다른 세션 수.

`drift-report` 권고 기준 (`pipeline.json` "drift"):
| 설정 | 기본 | 뜻 |
|---|---|---|
| `window_days` | 14 | 이 기간 이벤트만 |
| `suspect_min_sessions` | 2 | 같은 지점이 서로 다른 세션 2개 이상에서 나면 의심 지점 (제품 리뷰 §4-7 "서로 다른 세션 2회") |
| `rebuild_min_suspects` | 3 | ACTIVE 버전 의심 지점이 3개 이상이면 재빌드 권고 |
| `rebuild_max_event_rate`, `min_sessions_for_rate` | 0.2, 5 | 안내 세션 5개 이상일 때 drift 난 세션 비율이 0.2 넘으면 재빌드 권고 |

권고는 출력뿐이다. 재빌드는 사람이(또는 cron이) `run`을 돌린다. 부분 재탐색(repair)은 없다.

## 8. 정기 재생성 (설정 + cron 한 줄, 또는 번들 스케줄러)

2026-11-08: 번들(`python -m axis.bundle serve`, `AXIS_SCHEDULER=1`)이 같은 `schedule` 설정으로 직접 돌린다(한 번에 하나, 사이트 허용 목록 + 외부 수집 규칙, 시간 상한, `docs/server-bundle.md` §2). 아래 cron-line은 번들 없이 쓸 때.

```json
"schedule": {"cadence": "weekly", "cron": "0 4 * * 1", "command": null}
```
`cron-line`이 crontab 한 줄을 출력한다(설치는 사람이). `cadence`가 hourly/daily/weekly면 `cron`의 분/시/요일만 가져다 주기를 맞추고, `cron`이면 그대로. `command`가 없으면 `run --site S --url <pipeline.json url> --out <maps 절대경로>`. `--launchd`는 macOS plist(숫자/`*` 칸만, `1-5`나 `*/2`는 거부).
```
$ python -m axis.pipeline cron-line --site mini-admin
0 4 * * 1 cd /…/axis-core && /…/python -m axis.pipeline run --site mini-admin --url http://127.0.0.1:8000/ --out /…/maps >> /…/maps/mini-admin/pipeline/cron.log 2>&1
```
실사이트에 걸 때는 builder_args에 `--depth 1 --delay-ms 1000 --max-page-loads N`을 넣고 robots를 켠 채로 둔다. drift-report가 권고할 때만 돌리는 방식(`drift-report --json | jq .rebuild_recommended`)이 cron보다 싸다 [판단].

## 9. 런타임 검증 폴백 `/verify` (R3 최소판)

위젯이 단계 요소를 못 찾으면(`resolve` + css + xpath 전부 실패) 관측기 스냅샷의 요소 목록(i, role, name, within, region, href, vis, frame_path)과 행동 ID를 세션 토큰과 함께 `POST /verify`로 보낸다. 서버는 LLM 없이 비슷한 요소를 고른다.
- **세션 보호**: 토큰 없음 422, 위조/만료 401. 그 세션의 **지금 단계**이고, phase가 guide이고, **확인(confirm)이 끝난** 단계일 때만 답한다(아니면 409). 확인 전에는 locator를 안 주는 main의 규칙과 같은 이유로, 확인 전 단계의 대체 요소도 안 준다.

- 점수 = 이름 0.5 + role 0.25 + 위치 0.15 + href 0.10
  - 이름: 마스킹(숫자→#)·소문자 뒤 max(difflib 비율, 옛 낱말이 새 이름에 들어 있는 비율 × 0.9). `Orders`→`All orders` 0.9, `Print`→`Delete order` < 0.5
  - role: 같으면 1, link/button/menuitem/tab끼리 0.5, 그 밖 0 / 위치: 같은 영역 키 1, 랜드마크 role 경로만 같으면 0.5 / href: 지도의 dst url_template에 맞으면 1
- 판정: 최고 ≥ 0.6, 이름 ≥ 0.5, role > 0, 2등과 차이 ≥ 0.05면 `alternative`(요소 i를 돌려줌), 아니면 `lost`.
- **대체 요소를 절대 안 내는 경우**(lost, 후보는 참고로만): 비가역(risk yes) 행동, 빌더가 위험해서 안 누른 행동(not_executed_risky), 슬롯(collection_item) 행동, 그리고 **고른 후보 자체가 빌더 위험 패턴(`axis.build.risk.RiskRules`, 이름/href)에 걸릴 때**(예: 'Orders' → 'Delete orders', 'Cancel' → 'Cancel order'는 이름 유사도 0.9라도 거부). 이름이 비슷한 위험 버튼을 칠하는 것이 이 제품의 최악 실패라서.
- 입력 상한: 요소 3000개(요청은 5000개까지 받음), 이름 200자. 모양이 이상한 요소(문자열, 숫자 이름)는 건너뜀.
- 위젯: `alternative`면 그 요소에 테두리 + 노랑 신호("지도와 이름이 조금 달라요… 맞는지 확인하고 누르세요"), `lost`면 기존 빨강 그대로. 어느 쪽이든 drift 이벤트(`locator_miss`, `recovered`)를 남긴다.

한계 (테스트 안 한 것 포함):
- 이름이 완전히 바뀐 요소(번역, 아이콘만 남은 버튼), 같은 이름이 여러 개인 표(2등과 차이가 작아 lost), 다른 화면/다른 영역으로 옮겨 간 요소는 못 찾는다.
- 요소가 남아 있는데 role만 바뀐 경우(link→button)는 0.5점이라 이름이 같으면 찾지만, 다른 role(button→checkbox)은 못 찾는다.
- iframe 안 요소는 frame_path가 같아야 후보가 된다(빌더도 iframe 안은 안 누름).
- 대체 요소로 눌렀을 때 도착 화면이 맞는지는 기존 /where 흐름이 다시 본다(맞지 않으면 재경로/빨강).
- 임계값 0.6/0.5/0.05는 mini_admin 바뀐 판 4가지 경우로만 정했다 [판단]. drift 주입 실험(제품 리뷰 §3)에서 precision/recall로 다시 정해야 한다.

## 10. 위젯 쪽 (최소 변경)

`widget/axis-widget.js`에 `drift(kind, sn, step, w)` 함수 하나와 호출 세 줄(빨강 lost 분기, 재경로 분기(`d === 'replan'`만, '길을 모르겠어요' restart는 뺌), 요소 못 찾음 분기), 문구 한 줄(ko/en)만 더했다. main(feat/widget-hardening)의 세션/isTrusted/closed root 구조는 그대로다. 위젯은 페이지 요소를 누르지 않는다(e2e 정적 검사 통과). 다른 브랜치(feat/widget-hardening)와 병합하기 쉽게 기존 흐름은 안 바꿨다. `extension/axis-widget.js`는 `tools/sync_extension.py`로 맞췄다.
- `/telemetry/drift`로 보내는 것: site, version_id(`/plan` 응답의 것), kind, session_id, state_id(그 단계 출발 상태), action_id, verdict/score/recovered/replans. 질의·화면 글·URL은 안 보냄. 서버에 저장되는 건 이것뿐.
- `/verify`로 보내는 것(저장 안 함, 점수 계산에만 씀): 화면 요소의 role, **숫자를 #로 바꾼 접근성 이름**(200자까지), within/영역, href의 **경로만**(쿼리·조각 뺌), 보임 플래그. 즉 화면에 보이는 버튼/링크 이름은 서버로 간다(주문 번호·전화번호 같은 숫자는 가려짐, 고객 이름 같은 글자는 안 가려짐). 서버는 로컬(127.0.0.1)이라는 전제.
- 보내는 요소는 서버가 후보로 보는 것만: 보이고, AX에 포함되고, 이름이 있고, 단계와 같은 frame인 요소, 최대 800개, vis는 두 칸만. 이름은 숫자 마스킹, 랜드마크(within)는 role만(이름 안 보냄), href는 경로+쿼리(숫자 마스킹, 25자 넘는 쿼리 값은 `*`) — 쿼리를 남긴 이유는 서버 위험 검사가 `?op=delete` 같은 href를 봐야 해서.
- 서버 위험 검사는 빌더와 같은 규칙: 기본 패턴 + 그 지도 manifest의 `--block-regex`.
- 칠하기 직전에 위젯이 지금 화면을 다시 관측해서 그 노드의 이름/role이 서버가 본 것과 같은지 확인한다(같은 노드에 다른 글자가 들어온 SPA 재렌더 대비). 다르면 버리고 다음 검사에서 다시 묻는다. [측정] mini_admin `/` 21개 4.6 KB, `/orders/1001` 16개 3.4 KB, `/search?q=widget` 35개 7.2 KB(요소당 약 200 B). 800개면 약 160 KB로 main의 본문 한도 256 KiB 안 [추론, 큰 실사이트는 안 잼].
- 같은 경로 판(rev)·같은 단계의 locator_miss는 한 번만 /verify를 묻고 이벤트도 한 번만 보낸다(결과 재사용, 검사마다 요청이 쌓이지 않게). navigate 단계(요소 없음)는 보고하지 않는다.
- 늦게 온 /verify 응답은 경로 판(rev)이 바뀌었거나, 단계가 넘어갔거나, 지금 단계 action_id가 다르거나, guide가 아니거나(lost/confirm 등), 그사이 진짜 요소를 찾았거나, 그 노드가 페이지에서 사라졌거나, 서버 지도 버전이 세션 버전과 다르면(`version_match`) 버린다.
- 위젯 문구는 main의 ko/en 표(`STR.similar`)에 넣었다.
- 확장 모드는 백그라운드 fetch(`cfg.transport`)를 그대로 탄다.

## 11. 빌더/스키마에 기대는 것 (feat/builder-v01, schema rev3와의 경계)

- 빌더 CLI: `python -m axis.build --url --site --out [옵션]`이 `<out>/<site>/<version_id>/manifest.json`을 쓴다. 빌더 내부 import 없음(하위 프로세스).
- replay 게이트만 라이브러리: `axis.build.replay.Replayer(br, gv, site_url, quiet_ms, max_ms, delay_ms)`, `.G`, `.replay(action, entry_state) -> (ok, why)`, `axis.build.browser.Browser(pw, headless).start()/.close()/.origin/.t.nonget`, `axis.build.templates.origin_of`. `gate.areplay_routes` 한 함수에만 있다.
- /verify: `axis.build.risk.RiskRules([]).match(name, href)` (빌더 위험 패턴을 그대로 써서 위험한 닮은꼴 후보 거부).
- 라벨러: `axis.label.heuristic.main([vdir])`, `axis.label.manual.main([vdir, spec])`, (있으면) `axis.label.llm.main([vdir])`.
- `schema/models.py`: `load_version, validate, Report, compare_versions, plan, to_networkx, content_hash, GraphVersionManifest, ValidationRun(kind=path_replay), write_json, url_matches, mask_text, utcnow, STEP_EVENTS_DDL(sessions 표를 읽음)`.

## 12. 스키마 구멍 / 이율원 확인 필요

1. **버전 상태(candidate/active/retired) 칸이 없다**: 리뷰안의 manifest.status는 불변 규칙과 충돌해서 스키마가 뺐다(§9-5). 여기서는 `activations.jsonl` 이력에서 계산한다. 이력 형식을 스키마 §5-3에 올릴지.
2. **activations.jsonl 칸**: 스키마 L 항목 `{ts, version_id, by, reason}`에 `action, prev, forced, to_explicit`를 더했다.
3. **drift_events 표가 STEP_EVENTS_DDL 밖이다**: step_events는 세션 PK와 정해진 칸뿐이라 drift(세션 없이 올 수 있음, 지점 집계)를 따로 뒀다. 스키마 §2.9에 넣을지.
4. **ValidationRun에 상세 칸이 없다**(builder.md 구멍 6과 같음): path_replay 경로별 결과는 `<run_id>.details.jsonl`.
5. **"같은 지도" 정의**: content_hash는 title/sample_urls까지 넣어서 재빌드마다 달라진다. 구조 비교 칸 목록(§6)을 스키마 §7 재빌드 안정성 옆에 적을지.
6. **게이트 임계값**(§5)과 drift 권고 기준(§7), /verify 임계값(§9)은 mini_admin 한 곳에서만 정했다.
7. **[고침, 리뷰 1] 위젯 css 폴백이 엉뚱한 요소를 초록으로 칠했다**: 이제 폴백 결과는 관측한 role+이름이 locator와 같을 때만 쓰고, 아니면 /verify로 간다(`docs/review-1.md` M1, `test_security (h)`). 아래는 고치기 전 기록. **[측정] 위젯 css 폴백이 엉뚱한 요소를 초록으로 칠한다 (기존 `ground()`)**: `tests/fixtures/mini_admin_variants.py --mutation shift`(메뉴 맨 앞에 링크 하나 추가 + 'Orders' → 'All orders')에서 "주문 목록 보기" 안내를 시작하면 role+이름 해석은 실패하고, 위치 css `header > nav > a:nth-of-type(2)`가 'Dashboard' 링크 하나에 맞아서 **초록(green) 테두리가 'Dashboard'에** 그려졌다(/verify까지 안 감). 같은 이름 변경이라도 위치가 안 맞으면(`rename` 판) /verify → 노랑 'All orders'로 맞게 간다. 제안: css/xpath 폴백 결과는 tier를 yellow로 내리고, 이름 유사도가 낮으면(/verify 점수 기준) 버리기. feat/widget-hardening 담당과 정할 일.
8. ~~**서버는 ACTIVE를 시작할 때 한 번 읽는다**: publish/rollback 뒤 서버를 다시 띄워야 새 버전을 쓴다(핫 리로드 없음).~~ → 2026-11-08 고침: `axis/serve/livemaps.py`가 재시작 없이 바꿔 끼우고 세션은 시작한 버전에 고정(`docs/server-bundle.md` §3).
