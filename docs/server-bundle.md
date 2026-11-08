# 서버 + 지도 파이프라인 번들 (데모용 배포 단위, 단단하게)

작성 2026-11-08, 브랜치 `feat/server-bundle`. 코드 `axis/bundle/`(새), `axis/serve/livemaps.py`·`session_store.py`(새), `axis/pipeline/lock.py`(새),
`axis/serve/{app,limits,events,session,guide,runtime}.py`(고침), `Dockerfile`, `.dockerignore`, `compose.yaml`, `requirements-bundle.txt`, `scripts/*.py`.
테스트 `python -m tests.test_server_bundle`(11개, 약 40초), `python -m tests.test_release_config`(7개), 스모크 `python scripts/smoke_deploy.py`.
표시: [측정] 돌려 본 것, [판단] 설계 판단, [추론] 안 재 본 것. LLM 0회(번들 기본), 실사이트 요청 0(이 작업 전체).

## 0. 한눈에

```
python -m axis.bundle serve            (= docker compose up)
 ┌──────────────────────────── 한 프로세스 ────────────────────────────┐
 │ 공개 서버 :8765  /session/* /verify /telemetry/drift /widget.js /demo/ │ ← 위젯, 확장, 데모 사이트
 │   └ LiveMaps: ACTIVE를 2초마다 확인, 바뀌면 바꿔 끼움(세션은 시작한 버전 그대로) │
 │ 관리 리스너 127.0.0.1:8766  /admin/* (기본 꺼짐, 토큰)                 │ ← 운영자 curl
 │ 스케줄러 스레드 2개(시계, 작업자)  ── 자식 프로세스 ──► python -m axis.pipeline run │
 │   (기본 꺼짐, 브라우저는 자식 안에만)        └ 사이트별 run 잠금(cron·손 명령과도 안 겹침) │
 │ 데모 사이트 4곳 :8000-8003 (기본 꺼짐, 픽스처 그대로 + 운영자 태그)       │
 │ 정리: 1분마다 만료 세션, 하루 한 번 보존 기간 지난 기록 지우기            │
 └────────────────────────────────────────────────────────────────────┘
 /data(또는 --data): maps/  axis.db  sessions.db  session.key  axis.db.lock
```

| 과제 항목 | 한 것 | 근거 |
|---|---|---|
| 1 한 덩어리 | 한 프로세스 + 자식 run, 한 명령/한 이미지/compose, 스케줄러, 프로세스 사이 잠금(stale 처리), 허용 목록 | §1 §2, `test_server_bundle lock/sched/e2e` |
| 2 hot swap | 재시작 없이 새 ACTIVE, 세션 버전 고정, rollback 같은 길, drift version_id | §3, `hotswap`, 스모크 |
| 3 관리 API | 꺼짐 기본, 토큰(상수 시간), 속도 제한, 127.0.0.1, CORS 없음, URL 못 줌 | §4, `admin`, `docs/security.md` §11 |
| 4 배포 단단하게 | CORS 목록, 속도 값, XFF right-most-N, Host 허용 목록, /healthz /readyz, 기록 정책 + prune, 인스턴스 하나, 키 파일 + 돌려 쓰기, 확장 test 플래그 검사, LLM 꺼짐 | §5-§8 |
| 5 배포 방법 | 로컬/compose/VM, 백업·복원, 스모크 | §9 |

## 1. 한 덩어리: 한 프로세스로 고른 이유 [판단]

후보는 (a) 서버 프로세스 + 스케줄러 작업자 프로세스 둘, (b) 한 프로세스 안에 스케줄러 스레드. **(b)를 골랐다.**
- 무거운 일(빌드, replay)은 어차피 `python -m axis.pipeline run` 자식 프로세스에서 돈다(파이프라인이 이미 빌더를 하위 프로세스로 부름). 스케줄러 자체는 시계 + 큐라서 스레드 둘이면 된다. 브라우저 메모리는 자식이 끝나면 같이 사라지고 서버 프로세스에는 Playwright가 안 뜬다.
- 관리 API의 `run`이 같은 큐에 넣고, 작업이 끝나면 서버의 지도 묶음을 바로 다시 읽는다(`on_done = LiveMaps.refresh`). 프로세스가 둘이면 이 연결에 IPC가 필요하다.
- 겹침 방지는 프로세스 경계에 의존하지 않는다: 자식이 사이트별 파일 잠금을 잡는다(§2). 그래서 cron이나 손으로 돌린 `axis.pipeline run`과도 안 겹친다.
- 세션은 프로세스 메모리에 있어서 서버는 어차피 하나만 띄운다(§5). 작업자를 여러 대로 늘릴 일이 없는 데모 규모다.
- 대가: 서버가 죽으면 스케줄도 멈춘다(재시작 정책 `restart: unless-stopped`로 덮음). 스케줄러만 따로 돌리고 싶으면 자식 명령이 그대로라 cron에 `axis.pipeline run`을 걸면 된다(`cron-line`은 그대로 있음).

이미지: 브라우저(chromium)는 `WITH_BROWSER=1`일 때만 넣는다. 스케줄러를 켰는데 브라우저가 없으면 시작하지 않는다(`AXIS_SCHEDULER=1인데 Playwright chromium이 없음`, exit 2).

## 2. 스케줄러 (`axis/bundle/scheduler.py`)

- 사이트마다 `maps/<site>/pipeline.json`의 `schedule`(cadence hourly/daily/weekly/cron → `axis.pipeline.schedule.cron_expr`, 기존 `cron-line`과 같은 해석)을 30초마다 보고, 지금 분에 맞으면 큐에 넣는다(같은 분 두 번 안 넣음). 표준 5칸 cron(목록, 범위, `*/n`, 요일 0/7 = 일, 일·요일 둘 다 지정이면 OR).
- 작업자는 하나(한 번에 run 하나). 같은 사이트가 큐/실행 중이면 또 안 넣는다. 자식 명령은 `python -m axis.pipeline run --site S --url <검사한 url> --out <maps>`. URL을 검사한 값으로 고정해서 넘긴다(검사와 실행 사이에 파일이 바뀌어도 그 URL).
- **겹침 방지(프로세스 사이 잠금, `axis/pipeline/lock.py`)**: `run`이 `maps/<site>/pipeline/run.lock`을 `flock(LOCK_EX|LOCK_NB)`로 잡는다. 이미 잡혀 있으면 아무것도 안 하고 **exit 4**(새 종료 코드, 겹칠 때만 나옴). 커널이 프로세스가 죽으면(kill -9 포함) 잠금을 풀어서 "죽은 잠금이 영원히 남는" 일이 없다. 파일 안에 잡은 쪽 `{pid, host, started_at, what}`을 남기고 정상 해제 때 비운다 → 다음에 잡는 쪽이 내용이 남아 있는 것을 보면 앞 프로세스가 놓지 않고 죽었다고 알린다(stale 처리, 로그 한 줄). [측정] `test_server_bundle lock`: 자식이 잡은 상태에서 Locked(pid 일치), kill -9 뒤 바로 잡힘 + stale에 그 pid, CLI run은 잠겨 있으면 4, staging/runs.jsonl 안 생김.
  - ACTIVE 쓰기용 `.pipeline.lock`(기존)과 따로다. publish/rollback은 run 중에도 되고, run은 게시 직전 ACTIVE가 바뀌었으면 candidate로 남기는 기존 규칙 그대로.
  - 스케줄러가 큐에 넣기 전 잠금 확인은 진짜 `flock`을 잠깐 잡아 본다(파일 내용만 보면 다른 호스트=옛 컨테이너의 죽은 기록에 영원히 막힘, 리뷰 M2). `run`은 SIGTERM을 받으면 `finally`로 잠금 내용을 비우고 143으로 끝난다.
  - 오래 멈춘 run은 잠금 문제가 아니라 시간 문제라서 스케줄러가 시간 상한(`AXIS_MAX_RUN_S`, 기본 3600초)에서 자식 프로세스 묶음을 SIGKILL 한다(빌더·브라우저까지, `start_new_session` + `killpg`). [측정] 1초 상한 → 1.3초에 `timeout_killed`.
- **허용 목록 + 외부 수집 규칙(`check_site`)**: 사이트는 지도 루트의 `pipeline.json`에 있는 것만, URL은 그 파일 값만(요청으로 URL을 받는 길이 없음).
  - 출처가 loopback(127.0.0.0/8, ::1, localhost) = 로컬 픽스처 → 기본 허용. `--safe-forms`도 여기서만(빌더도 loopback이 아니면 거절).
  - 그 밖의 출처는 `AXIS_ALLOW_ORIGINS`에 정확히 적었을 때만, 그리고 전부 지킬 때만: `--delay-ms ≥ 1000`, `gate.replay.delay_ms ≥ 1000`, `--max-page-loads ≤ AXIS_GUARD_CAP(150)`, robots 무시 안 함, `--safe-forms`·`--explore-search`(폼 채우기) 안 켬, headless, `--account-role anon`, siteguard 장부에 정지(429/403/captcha) 기록 없음. `builder_args`는 **빌더 자신의 argparse(`axis.build.cli.parser()`)로 해석한 값**으로 본다 — 줄임말(`--delay 0`, `--ig`, `--sa`, `--account admin`)과 "마지막 값이 이김"이 빌더와 똑같이 해석되고, 해석이 안 되면(모르는 옵션, 모호한 줄임말) 거부(독립 리뷰 M1).
  - 실사이트 작업은 `AXIS_SITE_GUARD`(live, 이 작업 장부 `pipeline/guard/ledger-sched-<시각>.jsonl`, 상한, 1초 간격, robots)를 켜고 돈다. 빌더와 replay 게이트가 같은 장부를 센다. 한 번 정지되면 사람이 장부를 치울 때까지 다시 안 돈다.
  - `pipeline.json`의 `schedule.command`(임의 셸 명령)는 쓰지 않는다. 자식 환경에서 관리 토큰/세션 키 변수는 뺀다.
  - [측정] `test_server_bundle sched`: 12가지 설정 중 loopback과 규칙을 다 지킨 실사이트(허용 목록에 있을 때)만 통과, 이유 문장 확인.
- 기록: `maps/<site>/pipeline/scheduler.jsonl`(작업 한 줄: trigger cron|admin, outcome published|noop|candidate|failed|locked|timeout_killed|refused|skipped, rc, wall_s, 그 run 요약), 자식 출력은 `scheduler.log`. 실행 기록과 보고서는 기존 그대로(`runs.jsonl`, `reports/`), 이력의 `by`는 `bundle-scheduler:<trigger>`.
- 시각은 프로세스 지역 시간이다. compose는 `TZ=KST-9`(tzdata 없이 되는 POSIX 표기 = 한국 시간). 서버가 꺼져 있던 동안 놓친 시각은 따라잡지 않는다.

## 3. hot swap (`axis/serve/livemaps.py`, `session.py`)

- `LiveMaps`는 예전 `sites` dict(site → SiteMap) 자리에 그대로 들어가는 읽기 전용 Mapping이다. `refresh()`가 지도 루트를 다시 훑어 사이트마다 ACTIVE의 (mtime_ns, size, inode)를 보고, 바뀐 사이트만 새 버전을 잠금 밖에서 읽은 뒤 dict 항목 하나를 바꾼다. 새 사이트 폴더도 이때 나타난다. 주기는 `reload_s`(서버 기본 2초, `create_app(reload_s=0)`이면 끔). 관리 API publish/rollback과 스케줄러 작업 끝은 주기를 안 기다리고 바로 부른다.
- **세션 고정**: `/session`이 그 순간의 SiteMap을 잡아 세션(`Guide.sm`)에 넣는다. 그 뒤 `/session/check·choose·state`, `/verify`, `/telemetry/drift`는 전부 `g.sm`을 쓴다. 그래서 안내 중에 ACTIVE가 바뀌어도 그 세션은 끝까지 옛 버전(경로·locator·where가 같은 지도)이고, drift 이벤트와 sessions 행의 version_id는 그 세션이 실제로 쓴 버전이다. 새 세션은 새 ACTIVE.
- **옛 버전 메모리**: 따로 refcount 표를 두지 않았다. 옛 SiteMap은 그 버전에 고정된 세션 객체가 참조하는 동안만 살아 있고, 세션이 끝나거나(`/session/end`) 유휴 만료(30분, 정리 스레드가 1분마다 `sessions.gc()`)되면 파이썬이 치운다. = "세션이 끝나거나 TTL까지". 관리 화면 `pinned_sessions`가 버전별 고정 세션 수를 보인다.
- **rollback**도 ACTIVE 파일이 바뀌는 것이라 같은 길이다. 
- **깨진 새 버전**(지운 디렉터리, 검증 안 되는 파일)은 적재 실패 → 옛 지도 유지, 공개 `/readyz`의 `map_errors`에는 사이트 이름만(이유·경로는 `/admin/sites`), ACTIVE 파일이 다시 바뀔 때까지 다시 안 읽음. ACTIVE가 사라져도 마지막 지도 유지. 시작할 때 없는 지도 루트는 오류(경로 오타로 지도 0개 서버가 뜨지 않게).
- 재시작 뒤(§5 세션 저장소) 세션은 저장한 version_id로 그 버전을 디스크에서 읽어 되살린다(버전 디렉터리는 불변, `LiveMaps.version`).
- [측정] `test_server_bundle hotswap`: 세션 A(rev3) 안내 중 → publish(d00a70) → 0.22초 뒤 서버가 새 버전(주기 0.2초) → 새 세션 B = d00a70, A는 `/session/state`·`/session/check`(stay)가 rev3로 계속, drift 행 A=rev3·B=d00a70, rollback 뒤 세션 C = rev3, B는 d00a70 그대로, B 끝나면 d00a70 고정 0개, 깨진 ACTIVE에 옛 지도 유지 + readyz 오류 표시 후 복구. 지도 한 벌 다시 읽기 6-33 ms(사이트 7곳, mini-admin 6 ms, datago 33 ms).
- 이 변경은 `python -m axis.serve`(기존 데모/평가 서버)에도 들어갔다: ACTIVE를 바꾸면 재시작 없이 바뀐다(`docs/pipeline.md` §12-8 해소). 평가 하네스는 실행 중에 ACTIVE를 안 바꾼다.

## 4. 관리 API (`axis/bundle/admin.py`, 기본 꺼짐)

켜기: `AXIS_ADMIN=1` + `AXIS_ADMIN_TOKEN_FILE`(도커 secret) 또는 `AXIS_ADMIN_TOKEN`(32글자 이상, 짧으면 시작 안 함). 리스너는 공개 포트와 따로 `AXIS_ADMIN_BIND`(기본 `127.0.0.1:8766`). loopback이 아닌 주소에 묶으려면 `AXIS_ADMIN_BIND_ANY=1`이 따로 있어야 시작한다(compose는 컨테이너 안 0.0.0.0이라 이걸 켜고, 호스트 쪽 공개는 `127.0.0.1:8766`만. 같은 compose 네트워크의 다른 컨테이너는 닿으므로 이 compose에 다른 서비스를 넣지 않는다, 리뷰 M3).

| 경로 | 하는 일 |
|---|---|
| `GET /admin/sites` | 지도 루트 사이트마다: 디스크 ACTIVE, 서버가 쓰는 버전(`served`), 버전별 고정 세션 수, 버전 상태(candidate/active/retired), 후보 목록, 이력 길이·rollback 갈 곳, 마지막 run(결과, 이유, 실패 검사, 완전성 제안 통과 여부), ACTIVE의 완전성 카드 요약, 스케줄(허용 여부와 이유, cron, 마지막 작업), run 잠금 잡은 쪽. 그 밖에 읽기 전용 지도(데모 루트), LiveMaps 상태(바꿔 끼운 기록·오류), 스케줄러 상태, 세션 수 |
| `POST /admin/run?site=S` (`{}`) | 스케줄러 큐에 넣기(202). 스케줄러가 꺼져 있으면 409, 허용 안 되는 사이트 403(이유 문장), 이미 큐/실행 중·다른 프로세스 run 중 409 |
| `POST /admin/publish {site, version, force?, reason?}` | CLI `publish`와 같은 함수(`publish_checked`): 게이트 정적 검사 + 저장된 replay. 실패면 409 + 검사 표, `force=true`면 올림(이력 forced). 검증기 오류는 force로도 409. 성공하면 바로 refresh하고 `served`를 돌려줌 |
| `POST /admin/rollback {site, to?, reason?}` | CLI `rollback`과 같음 + 바로 refresh |
| `GET /admin/drift?site=S&window_days=14` | `drift-report --json`과 같은 것(서버 DB, 서버가 쓰는 ACTIVE 기준) |

보호(위협 모델은 `docs/security.md` §11): 127.0.0.1 리스너, Bearer 토큰(양쪽 sha256을 `compare_digest`: 길이도 안 샘), 같은 IP 인증 실패 5번/60초면 60초 동안 맞는 토큰도 429, IP별 2/s·버킷 10, Host 허용 목록(기본 loopback 이름), CORS 미들웨어 없음 + `Origin` 헤더가 있으면(브라우저) 403, POST는 JSON만(415), 요청 모델은 `extra="forbid"`(모르는 칸 `url` 등은 422), 사이트/버전 이름은 정규식 + 관리 대상 = 파이프라인 지도 루트 바로 아래 폴더만. OpenAPI/docs 페이지 끔.
[측정] `test_server_bundle admin` 19가지 응답 코드 전부 기대대로(토큰 없음/틀림 401, Origin 403, Host 400, CORS 헤더 없음, form POST 415, `../etc` 422, 모르는 버전 404, `url` 칸 422, 게이트 409 → force 200 + 즉시 served, rollback 200, 스케줄러 없음 409, 허용 안 된 실사이트 403, 실패 5번 뒤 429, 버킷 넘으면 429).

```
TOK=$(cat secrets/admin_token)
curl -s -H "Authorization: Bearer $TOK" http://127.0.0.1:8766/admin/sites | python3 -m json.tool
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{}' "http://127.0.0.1:8766/admin/run?site=mini-admin"
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin","version":"<vid>"}' http://127.0.0.1:8766/admin/publish
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin"}' http://127.0.0.1:8766/admin/rollback
```

## 5. 세션: 인스턴스 하나, 키 파일, 재시작 넘기기

- **인스턴스 하나**: 세션(진행 상태, 확인 nonce)이 프로세스 메모리에 있고 토큰 버킷도 프로세스마다라서 서버는 하나만 띄운다. 번들은 시작할 때 `<data>/axis.db.lock`을 잡고, 같은 데이터 디렉터리로 두 번째를 띄우면 `시작 안 함: 같은 데이터 디렉터리(DB)로 이미 떠 있는 인스턴스가 있음`(exit 2)으로 끝난다 [측정]. 여러 대로 늘리려면 세션 저장소를 공유 저장소로 바꾸고 sticky 라우팅이 필요하다(안 함).
- **키 파일**(`AXIS_SESSION_KEY_FILE`, 기본 `<data>/session.key`, 0600, 처음 시작 때 32바이트 무작위로 만듦): 줄마다 hex 키, 첫 줄 = 서명 키, 둘째 줄 = 검증만 하는 옛 키. 
- **세션 저장소**(`AXIS_SESSION_STORE`, 기본 `<data>/sessions.db`, 0600, `off`로 끔): 세션이 바뀔 때마다(시작·고르기·화면 보고·확인·고른 항목) 한 행을 덮어쓰고, 끝/만료면 지운다. 다시 띄우면 살아 있는 행을 되살리는데 저장한 version_id의 지도로 되살린다(그 버전 디렉터리를 지웠으면 그 세션은 버림). 확인 nonce는 안 남긴다(1회용 120초, 되살린 세션은 확인 창을 다시 띄우면 새 nonce). 
  - 키만 파일에 두고 내용이 메모리에만 있으면 재시작 뒤 서명은 맞아도 세션이 없어서 401이다. 그래서 둘 다 둔다.
  - [측정] `test_server_bundle restore`: 안내 중 세션 → 다른 버전 publish → 재시작 → 같은 토큰으로 `/session/state` 200, 같은 pos·phase, 세션은 옛 버전(rev3), ACTIVE는 새 버전, `/session/check` stay.
- **키 돌려 쓰기**: `python -m axis.bundle rotate-key` → 새 키를 맨 위에 넣고 옛 키 하나 남김 → 재시작. 옛 토큰은 옛 키로 계속 맞고 새 토큰은 새 키로 서명된다. 세션 유휴 만료(30분)가 지난 뒤 한 번 더 rotate하면 가장 옛 키가 빠진다. 키가 샌 것 같으면 `rotate-key --drop-old` + 재시작(옛 토큰 전부 401, 진행 중 안내도 끊김). [측정] 둘 다 테스트.
- 정상 종료: SIGTERM/SIGINT → uvicorn 정상 종료 → 스케줄러 자식 프로세스 묶음 SIGTERM → 잠금 해제 → exit 0 [측정 `docker_dryrun`, 스모크].

## 6. 무엇이 저장되나 (기록 정책)

번들 기본 `AXIS_STORE_TEXT=0`(`create_app(store_text=False)`). `python -m axis.serve`(평가/데모 서버)는 예전 그대로 True(평가 하네스가 질의를 기록에서 읽음).

| 어디 | 칸 | store_text=0 (번들 기본) | 지우는 때 |
|---|---|---|---|
| `axis.db sessions` | session_id, started_at, site, version_id, label_set, mode, client, goal_* ID, goal_rank | **query = ""** (요청문 안 남김) | `AXIS_RETENTION_DAYS`(30) 지나면, 하루 한 번 자동 + `python -m axis.bundle prune` |
| `axis.db step_events` | ID·열거값·숫자(스키마 StepEvent) + note | note는 `event, plan_step, n_steps, reason, decision, n_candidates, chosen, from_entry` 중 숫자/참거짓/짧은 토큰(`[a-z0-9_.:-]{0,40}`)만. 위젯/페이지가 넣은 요소 이름, URL, 요청문, LLM 오류 문구는 버림 | 세션과 같이 |
| `axis.db drift_events` | site, version_id, kind, state_id, action_id, session_id, verdict, score, ground_via, recovered, replans (원래 ID·숫자만) | 같음 | ts 기준 보존 기간 |
| `sessions.db live_sessions` | 살아 있는 세션 내용(경로·locator, 단계/확인, 후보, **요청문, 고른 행 이름**) | 위젯이 페이지를 옮긴 뒤 다시 보여 줘야 해서 남김 | 세션 끝/유휴 만료 30분(정리 1분마다) |
| 로그(stdout) | 시작·바꿔 끼움·스케줄 작업·오류 | `plan site=… q=<N chars>`(요청문 대신 길이), uvicorn 접근 로그 끔 | 로그 수집기 정책 |
| `maps/<site>/pipeline/` | runs.jsonl, reports, scheduler.jsonl/log, guard 장부 | 지도 빌드 기록(사용자 데이터 없음) | 손으로 |

`/verify` 본문(화면 요소 이름, href 경로)은 점수 계산에만 쓰고 저장 안 함(예전과 같음). [측정] `test_server_bundle notext`: 요청문 "비밀문의 홍길동 01012345678 …", note에 요소 이름/URL/한국어 이름을 넣어도 axis.db 덤프·note·로그 어디에도 안 남음, sessions.query = "", note 칸은 위 목록만, 세션 저장소에는 살아 있는 동안만 있고 `/session/end` 뒤 0행, prune이 30일 지난 행만 지움.

## 7. 설정 (환경 변수, `axis/bundle/config.py`; `python -m axis.bundle config`로 확인)

| 변수 | 기본 | 뜻 |
|---|---|---|
| `AXIS_DATA_DIR` | `.bundle-data/` (도커 `/data`) | DB, 세션 키·저장소, 잠금. 0700으로 만듦 |
| `AXIS_MAPS` | `maps, eval/maps/{hanbit-living,riverside-lib,saesol-gov}` (도커 `/data/maps,…`) | 첫 번째 = 파이프라인 지도 루트(관리/스케줄 대상), 나머지 읽기만 |
| `AXIS_SEED_MAPS` | (도커 `/app/maps`) | 첫 지도 루트가 없으면 복사해서 만듦 |
| `AXIS_HOST` / `AXIS_PORT` | 127.0.0.1 / 8765 | 공개 리스너 |
| `AXIS_PUBLIC_URL` | `http://127.0.0.1:8765` | 브라우저가 보는 주소(데모 사이트 위젯 태그) |
| `AXIS_ALLOWED_HOSTS` | 127.0.0.1, localhost, ::1 + PUBLIC_URL 호스트 | Host 헤더 허용(정확한 이름 또는 `*.example.org`, `*` 금지) |
| `AXIS_CORS_ORIGINS` | 없음 | 정확한 출처 목록(scheme://host[:port], 와일드카드/경로 거부) |
| `AXIS_CORS_LOCAL` | 1 | 127.0.0.1/localhost 아무 포트 + chrome-extension:// 정규식(로컬 데모용). 공개 배포는 0 |
| `AXIS_RATE` / `AXIS_BURST` / `AXIS_MAX_BODY` | 20 / 100 / 262144 | IP별 초당 요청, 버킷, 본문 바이트(e2e 기본 50/200보다 낮춤) |
| `AXIS_PROXY_HOPS` / `AXIS_TRUSTED_PROXIES` | 0 / 127.0.0.1/32, ::1/128 | 리버스 프록시 수와 그 주소. 0이면 X-Forwarded-For 무시 |
| `AXIS_STORE_TEXT` / `AXIS_RETENTION_DAYS` | 0 / 30 | §6 |
| `AXIS_RELOAD_S` | 2 | ACTIVE 확인 주기 |
| `AXIS_SESSION_KEY_FILE` / `AXIS_SESSION_STORE` | `<data>/session.key` / `<data>/sessions.db` (`off`) | §5 |
| `AXIS_ADMIN` / `AXIS_ADMIN_TOKEN(_FILE)` / `AXIS_ADMIN_BIND` / `AXIS_ADMIN_HOSTS` | 0 / 없음 / 127.0.0.1:8766 / loopback | §4 |
| `AXIS_SCHEDULER` / `AXIS_SCHEDULE_SITES` / `AXIS_ALLOW_ORIGINS` | 0 / 자동 / 없음 | §2. 자동 = pipeline.json 있고 허용되는 사이트 전부 |
| `AXIS_MAX_RUN_S` / `AXIS_GUARD_CAP` / `AXIS_TICK_S` | 3600 / 150 / 30 | run 시간 상한, 실사이트 문서 로드 상한, 시계 주기 |
| `AXIS_DEMO_SITES` / `AXIS_DEMO_BIND` / `AXIS_DEMO_PORT` | 0 / 127.0.0.1 / 8000 | 데모 사이트 4곳(8000-8003) |
| `AXIS_LLM_URL` / `AXIS_LLM_RERANK` / `AXIS_LLM_REWRITE` | 없음 / 0 / 없음 | URL 없이 LLM 옵션을 켜면 설정 오류. 기본 LLM 0회 |

legacy API(`/plan` 등)는 번들에서 켤 수 없다.

## 8. 배포 검사 (`scripts/check_release.py`, `scripts/pack_extension.py`, `axis/bundle/release.py`)

- 확장: `config.js`에 (주석 밖) `test` 낱말이 있으면 실패 — `test: true`(위젯 shadow root 열림, 자동 테스트 전용), `'test': …`, `"test": !0`, `.test = …`, `test: false`까지 전부. 이름을 숨기는 길(`\u`/`\x` 이스케이프, `defineProperty`, `Reflect`, `Object.assign`, `eval`, `'te' + 'st'` 같은 계산된 이름)도 금지(리뷰 L1). 그리고 `pack_extension.py`는 zip 안의 `cs.js`에서 `test: c.test === true`를 `test: false`로 고정한다 = 설정과 상관없이 배포본은 테스트 훅이 꺼짐. loopback이 아닌 서버 주소는 https만. manifest: `host_permissions`는 그 서버만(와일드카드 호스트, `<all_urls>` 금지), `permissions ⊆ {storage, activeTab}`, `externally_connectable` 없음, `all_frames: false`. 위젯/관측기 사본 동기화.
- `pack_extension.py`는 이 검사를 통과할 때만 `dist/axis-extension-<버전>.zip`을 만든다 = test 플래그가 든 확장은 이 길로 못 나간다. 자동 테스트는 예전처럼 임시 사본에 `test: true`를 넣는다(`tests/test_demo_e2e.ext_copy`, 레포 파일은 안 바뀜).
- 비밀: git이 추적하는 `*.key`, `*.pem`, `.env`, `secrets/`, `session.key`, `admin_token` 없음, Dockerfile/compose에 `AXIS_ADMIN_TOKEN=값`·`AXIS_SESSION_KEY=값` 없음(`${…}`만), `.dockerignore`가 `.env, *.key, secrets, axis.db, .bundle-data, .venv`를 뺌.
- [측정] `python -m tests.test_release_config` 7/7: 지금 레포 OK + zip(11파일), test 켠 사본 6가지 모양(테스트 도우미 줄, 따옴표 키, `!0`, `.test =`, `['test'] =`, `test: false`) 전부 실패 + zip 안 만듦, 주석 속 `test: true`는 통과, manifest 넓히기 7가지 실패, http 서버 실패/https 통과, 비밀 5가지 실패, 번들 기본값(관리·스케줄러·LLM 꺼짐, 127.0.0.1)과 위험한 설정 6가지 거부.

## 9. deploy: 무엇이 어디서 도나, 띄우는 법

### 9.1 로컬(이 맥, 도커 없이) — 한 명령

```
PY=/Users/neuron.bot/gradproject/AXIS/.venv/bin/python
$PY -m axis.bundle serve --demo-sites                    # 서버 :8765 + 데모 사이트 4곳 :8000-8003, 지도 = 레포 maps/ + eval 데모 지도 3곳
# 열기: http://127.0.0.1:8765/demo/ , http://127.0.0.1:8000/ (mini-admin) 8001 (한빛 리빙) 8002 (리버사이드 도서관) 8003 (새솔시)
```
- docs/demo.md §1의 터미널 세 개(서버, mini_admin, 한빛 리빙)를 한 명령으로 바꾼다(같은 픽스처 코드, 같은 `--skin`, 같은 운영자 태그). 리버사이드 도서관·새솔시는 덤(지도는 `eval/maps`). 데이터는 `.bundle-data/`(git 무시) — 데모 기록을 레포 `axis.db`와 섞지 않는다.
- 관리 API까지: `AXIS_ADMIN=1 AXIS_ADMIN_TOKEN=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))') $PY -m axis.bundle serve --demo-sites`.
- 주의: 로컬 기본 지도 루트는 레포 `maps/`다. 관리 API publish/rollback이나 스케줄러는 레포 `maps/`를 바꾼다(ACTIVE, activations.jsonl, 새 버전). 시험은 `AXIS_MAPS=/tmp/x/maps`(사본)로.
- 데모 당일 대본(docs/demo.md §2)은 그대로 된다(같은 포트 8765/8000/8001). 확장 설정(`extension/config.js`)도 그대로.

### 9.2 compose (같은 맥 또는 리눅스 서버)

```
mkdir -p secrets && python3 -c "import secrets; print(secrets.token_urlsafe(32))" > secrets/admin_token && chmod 600 secrets/admin_token
docker compose up --build -d                              # 서버 + 데모 사이트(브라우저 없는 이미지)
AXIS_ADMIN=1 docker compose up -d                         # 관리 API 켜기(토큰은 secrets/admin_token)
AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1 AXIS_ADMIN=1 docker compose up --build -d   # 작업자(스케줄러) 켬: chromium 든 이미지
python scripts/smoke_deploy.py --url http://127.0.0.1:8765 --admin-url http://127.0.0.1:8766 --token-file secrets/admin_token
```
- 이미지: `python:3.12-slim` + `requirements-bundle.txt`(requirements.txt의 부분집합, fastembed 뺌) + 코드(허용 목록 `.dockerignore`: axis/, schema/models.py, observer/{observer.js,stability.py}, widget/, demo/, tests/fixtures/, maps/, eval 데모 지도 3곳). 비root(uid 10001), `HEALTHCHECK /healthz`, `ENTRYPOINT python -m axis.bundle`, `/data` 볼륨.
- compose: 포트 전부 호스트 127.0.0.1에만(8765, 8766, 8000-8003), 컨테이너 안은 0.0.0.0. 읽기 전용 루트 + tmpfs /tmp, `cap_drop: ALL`, `no-new-privileges`, `init`, `shm_size 256mb`(chromium). 관리 토큰은 compose secret 파일(`/run/secrets/axis_admin_token`, git·이미지 밖). 세션 키는 처음 시작할 때 볼륨에 생김.
- 첫 시작: `/data/maps`가 없으면 이미지의 `maps/`를 복사한다. 그 뒤 지도는 볼륨에 산다(이미지를 새로 만들어도 덮어쓰지 않음 — 레포의 새 지도를 넣으려면 §9.4 복원처럼 넣거나 볼륨을 새로).
- 리눅스 호스트: compose secret 파일은 호스트 소유자·권한 그대로 바인드된다. 컨테이너 사용자(uid 10001)가 읽게 `sudo chown 10001 secrets/admin_token`(0600 유지)로 둔다(못 읽으면 `시작 안 함: … Permission denied`로 끝남). 도커 데스크톱(맥)은 그대로 됨 [추론: 리뷰 지적, 리눅스에서 안 해 봄].
- 잠금은 flock이라 같은 커널 안에서만 확실하다. 파이프라인 명령은 컨테이너 안에서: `docker compose exec axis python -m axis.pipeline status` (호스트에서 볼륨 경로에 직접 돌리지 말 것).
  - 2026-11-08 고침(`docs/handoff-deploy.md` §4.2): 컨테이너 안 `axis.pipeline`은 `--out` 기본값이 이미지 안 `/app/maps`라 `--out /data/maps`를 붙여야 볼륨 지도를 본다 [파일 `axis/pipeline/cli.py`].

### 9.3 작은 클라우드 VM / 학교 서버

필요한 것: 리눅스 x86_64 또는 arm64, 2 vCPU / 2 GB(스케줄러를 켜면 4 GB 권장: chromium + 빌더) [추론: 서버 프로세스 자체는 지도 9개 적재 약 170 ms, 메모리는 안 잼], 디스크 2 GB(브라우저 이미지 포함) [추론], 도커 + compose 플러그인, 도메인 하나와 TLS.
```
인터넷 ──443──► Caddy/nginx (TLS, 같은 호스트) ──► 127.0.0.1:8765 (axis)
                                                   127.0.0.1:8766 (관리) ← SSH 터널로만: ssh -L 8766:127.0.0.1:8766 vm
```
- `.env`(git 밖) 예: `AXIS_PUBLIC_URL=https://axis.example.org`, `AXIS_ALLOWED_HOSTS=axis.example.org`, `AXIS_CORS_LOCAL=0`, `AXIS_CORS_ORIGINS=https://shop.example.org,chrome-extension://<확장 id>`, `AXIS_PROXY_HOPS=1`, `AXIS_TRUSTED_PROXIES=172.16.0.0/12`(도커 브리지에서 본 프록시 주소; 프록시가 호스트 프로세스면 compose 게이트웨이 주소), `AXIS_DEMO_SITES=0`(데모 사이트는 공개하지 않음, 필요하면 프록시에 따로 이름).
  - 2026-11-08 고침(`docs/handoff-deploy.md` §5.2): `AXIS_ALLOWED_HOSTS`를 적으면 기본 목록을 통째로 바꾸므로 `127.0.0.1,localhost`도 넣어야 HEALTHCHECK(`Host: 127.0.0.1`)가 400을 안 받는다(아니면 이 줄을 빼면 기본 목록이 PUBLIC_URL 호스트를 넣어 줌).
- 프록시는 `X-Forwarded-For`를 **덧붙이게**(nginx `$proxy_add_x_forwarded_for`, Caddy 기본) 두고 8766은 절대 내보내지 않는다. 확장의 `config.js` server와 manifest `host_permissions`를 https 주소로 바꾸고 `scripts/pack_extension.py`로 묶는다.
  - 2026-11-08 보충(`docs/handoff-deploy.md` §6): 확장은 `extension/background.js`의 `ALLOWED` 정규식(지금 127.0.0.1/localhost:8765)도 새 서버로 바꿔야 요청이 나간다. `check_release`는 이 파일을 안 본다.
- 학교 서버(공유 리눅스 계정, 도커 없음): `python -m axis.bundle serve`를 venv로 띄우고 systemd user 서비스(또는 tmux)로 유지, 앞은 학교 리버스 프록시. 브라우저 작업자는 `playwright install chromium`이 되는 곳에서만 켠다.

### 9.4 백업 / 복원

- 무엇: `/data/maps`(지도 버전 + ACTIVE + 이력 + run 기록, 불변 버전이라 덧붙기만), `/data/axis.db`(기록), `/data/session.key`(키; 잃으면 진행 중 세션만 끊김), `/data/sessions.db`(살아 있는 세션, 백업 안 해도 됨).
- 백업(돌아가는 중에도 됨: SQLite 온라인 백업 + 파일 복사):
  ```
  docker compose exec axis python -c "import sqlite3; s=sqlite3.connect('/data/axis.db'); d=sqlite3.connect('/data/axis-backup.db'); s.backup(d)"
  docker compose cp axis:/data/axis-backup.db ./backup/axis.db
  docker compose cp axis:/data/maps ./backup/maps
  ```
  로컬(도커 없이): `sqlite3 .bundle-data/axis.db ".backup backup/axis.db"`(또는 위 파이썬 한 줄) + `cp -R .bundle-data/maps`(로컬 기본 지도 루트는 레포 `maps/`라 git이 백업).
- 복원: `docker compose down` → 볼륨에 `maps/`와 `axis.db`를 되돌림(`docker compose cp ./backup/maps axis:/data/` 는 컨테이너가 있어야 하므로, 멈춘 컨테이너에 `docker compose cp`, 또는 `docker run --rm -v axis_axis-data:/data -v $PWD/backup:/b alpine cp -a /b/. /data/`) → `docker compose up -d` → `/readyz`, `/admin/sites`로 ACTIVE 확인. 지도만 되돌리는 것은 복원이 아니라 `rollback`으로.
  - 2026-11-08 새 클론에서 해 본 결과(`docs/handoff-deploy.md` §7.2, §9): 맥 colima에서 레포 경로가 VM에 공유되지 않으면 위 `docker run … -v $PWD/backup:/b` 복사는 rc 0인데 아무것도 안 옮긴다. `docker compose cp`로 넣은 파일은 호스트 uid라 `chown -R 10001:999 /data`를 해야 DB에 쓸 수 있다 [측정].
- 보존 기간 정리는 자동(하루 한 번). 손으로: `docker compose exec axis python -m axis.bundle prune --days 30`.

### 9.5 스모크 테스트 (`scripts/smoke_deploy.py`)

임시 폴더에 진짜 프로세스로 띄우고: health → 안내 한 번 → publish + hot swap(옛 세션 옛 버전, 새 세션 새 버전, drift 버전) → rollback → CORS 거부/허용 → Host 거부 → 관리 인증 실패(없음 401, Origin 403, URL 못 줌, 틀린 토큰, 5번째 실패부터 429) → 속도 제한 429 → SIGTERM rc 0. `--with-run`은 스케줄러 + 데모 사이트를 켜고 `/admin/run`으로 번들 안 mini-admin 데모 사이트를 빌드해 게시까지. 떠 있는 배포에는 `--url/--admin-url/--token-file`(지도를 바꾸므로 시험용에만).

## 10. 측정 [측정]

| 무엇 | 값 | 명령 |
|---|---|---|
| 번들 테스트 | 11/11 (37초) | `python -m tests.test_server_bundle` |
| 배포 검사 테스트 | 7/7 | `python -m tests.test_release_config` |
| 스모크 | 23/23 통과, 0.9초 | `python scripts/smoke_deploy.py` |
| 스모크 + 스케줄러 | 26/26, `/admin/run` → 게시 28.2초, 전체 32.8초 | `python scripts/smoke_deploy.py --with-run` |
| e2e(관리 run → 자식 run → 게시 → 서버가 새 버전) | 27.2초(mini_admin depth 1, 상태 11, replay 2/2) | `test_server_bundle` e2e |
| hot swap 감지 | 0.22초(주기 0.2초) | `test_server_bundle hotswap` |
| 지도 한 벌 적재 | 6-33 ms(사이트 7곳), 번들 시작 때 9곳 173 ms | 손 측정, 시작 로그 |
| 도커 dry-run | 빌드 문맥 291 파일 6.4 MB, 금지 파일 0, import 미해결 0, 시뮬레이션 시작 2.8초, healthz/readyz 200, 데모 태그, 관리 401/200, 첫 시작 지도 복사, 키 0600, SIGTERM rc 0 | `python scripts/docker_dryrun.py` |
| 시간 상한 kill | 1초 상한 → 1.3초 | `test_server_bundle sched` |
| 진짜 도커 빌드(브라우저 없음) | 빌드 22.5초, 이미지 125.6 MB, 컨테이너 healthz/readyz 200 | `python scripts/docker_dryrun.py --build` |
| 기존 테스트 전부 | security, widget_v2, widget_polish, confirm_slots, demo_e2e, pipeline 9/9, ui_a11y, ui_states, numbers, page_globals, viz, builder 10/10·v01 9/9·v02 6/6·coverage 6/6·word_templates 4/4, schema 통과 | 최종 보고 |

## 11. 안 한 것, 한계, 이율원 확인할 것

- **도커 이미지는 `WITH_BROWSER=0`만 실제로 만들어 봤다** [측정]: `python scripts/docker_dryrun.py --build` → 빌드 rc 0(22.5초, 이 맥 도커 29.5.2, 레이어 캐시 있음), 이미지 125.6 MB, `--read-only --tmpfs /tmp --cap-drop ALL`로 띄운 컨테이너의 `/healthz`·`/readyz` 200. `WITH_BROWSER=1` 이미지(`playwright install --with-deps chromium`, 수백 MB)와 compose 전체(`docker compose up`, secret 파일, 포트 8000-8003)는 안 해 봤다 [추론: 같은 Dockerfile, 공식 설치 명령].
  - 2026-11-08 handoff에서 맥 colima(리눅스 VM)로 compose 전체(브라우저 없음/있음), secret 파일 권한, 관리 API, 스케줄러 run, 백업과 복원까지 해 봤다. 결과와 다른 점은 `docs/handoff-deploy.md` §9 [측정].
- 여러 인스턴스/로드 밸런서: 안 함(세션이 메모리 + 파일 SQLite). 인스턴스 하나를 잠금으로 강제.
- 스케줄러는 놓친 시각을 따라잡지 않고, drift-report 권고로 자동 run을 거는 것(`rebuild_recommended`)도 안 했다(권고는 관리 화면 `/admin/drift`에서 사람이 보고 `/admin/run`).
- 실사이트 스케줄은 코드 경로와 규칙만 테스트했고(설정 검사, siteguard 설정 파일) 실제로 실사이트를 빌드하지 않았다(작업 규칙: 실사이트 요청 0).
- 속도 제한 기본값(20/s, 버킷 100)과 관리 리스너(2/s, 버킷 10), 인증 실패 5번/60초는 감으로 정한 값이다. 학교 NAT 뒤 여러 사람이 한 IP면 20/s가 빡빡할 수 있다.
- `/telemetry/drift`의 세션당 중복/개수 표는 메모리에만 있다(재시작하면 비워짐, 세션은 되살아남) → 재시작을 넘긴 세션은 drift를 50개 더 보낼 수 있다[판단: 영향 작음].
- 세션 저장소에는 살아 있는 동안 요청문과 고른 행 이름이 평문으로 있다(0600 파일, 끝/만료면 지움). 암호화는 안 했다.
- **독립 보안 리뷰**(security-reviewer 1회, 2026-11-08): Critical/High 0, Medium 3, Low 6. 전부 고쳤고(위 각 절, `docs/security.md` §11) 회귀 테스트를 더했다(`test_server_bundle sched`: 줄임말 8가지 거부·다른 호스트 죽은 잠금, `restore`: 끝난 세션 안 되살아남, `missing_root`, `test_release_config`: 이름 숨기기 4가지·zip cs.js·관리 bind). 남긴 것: 의존성 버전 고정·취약점 감사(`pip-audit`는 네트워크 필요, `requirements-bundle.txt`는 기존 requirements.txt처럼 `>=`), 리눅스 compose secret 파일 권한(아래 9.2).
- 확인할 것: (1) 번들 기본 `store_text=0`과 `python -m axis.serve` 기본 True를 다르게 둔 것, (2) 공개 배포 시 데모 사이트를 끄는 것(`AXIS_DEMO_SITES=0`)을 기본 권장으로 둘지, (3) exit 4(겹친 run) 새 종료 코드를 cron 감시가 실패로 볼지.
