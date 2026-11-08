# 배포 체크리스트 (서버 + 지도 파이프라인 번들)

작성 2026-11-08, 브랜치 `docs/handoff`. 대상은 서버와 클라우드를 맡는 김민수다.
설계와 이유는 `docs/server-bundle.md`에 있고, 이 문서는 그 문서를 실제 파일(`Dockerfile`, `compose.yaml`, `.dockerignore`, `axis/bundle/*.py`,
`scripts/*.py`, `extension/`)과 맞춰 본 뒤 순서대로 따라 할 일만 뽑았다. 맞춰 본 결과와 다른 점은 §9에 있다.
표시: [측정] 이 브랜치에서 돌려 본 것, [파일] 파일을 읽고 확인한 것, [안 해 봄] 문서에만 있고 이번에 못 돌린 것.

## 0. 무엇이 뜨나

`python -m axis.bundle serve` 한 프로세스(도커 이미지의 ENTRYPOINT도 같음)가 다음을 띄운다 [파일 `axis/bundle/unit.py`].

| 무엇 | 포트 | 기본 | 켜는 법 |
|---|---|---|---|
| 공개 서버(위젯, 확장, `/session/*`, `/verify`, `/telemetry/drift`, `/widget.js`, `/demo/`, `/healthz`, `/readyz`) | 8765 | 켜짐 | |
| 관리 API `/admin/*`(토큰) | 8766 | 꺼짐 | `AXIS_ADMIN=1` + 토큰 |
| 스케줄러(지도 다시 빌드, 자식 프로세스) | 없음 | 꺼짐 | `AXIS_SCHEDULER=1`, 브라우저 든 이미지 |
| 데모 사이트 4곳 | 8000-8003 | 꺼짐(compose는 켜짐) | `AXIS_DEMO_SITES=1` 또는 `--demo-sites` |

데이터 디렉터리(로컬 `.bundle-data/`, 도커 `/data`)에 `maps/`(도커만), `axis.db`, `sessions.db`, `session.key`, `axis.db.lock`이 생긴다.
LLM은 기본 0회다. 서버는 인스턴스 하나만 띄운다(같은 데이터 디렉터리로 두 번째를 띄우면 exit 2).

## 1. 배포 전, 레포에서 (매번)

venv 준비는 `docs/handoff-repro.md` §1(Python 3.12). 레포 루트에서:

| # | 명령 | 통과 기준 | 이번 결과 |
|---|---|---|---|
| 1 | `python -m tests.test_server_bundle` | `11/11 passed` | [측정] 11/11, 37 s |
| 2 | `python -m tests.test_release_config` | `7/7 passed` | [측정] 7/7 |
| 3 | `python scripts/smoke_deploy.py` | rc 0, `FAIL` 줄 없음(출력 JSON 맨 위 `"ok": true`) | [측정] 23/23 |
| 4 | `python scripts/smoke_deploy.py --with-run` | rc 0, 스케줄러 run → 게시까지 PASS(chromium 필요) | [측정] 26/26, `/admin/run` → 게시 28.2 s |
| 5 | `python -m axis.bundle check-release` | `release check: OK` | [측정] `release check: OK` |
| 6 | `python scripts/docker_dryrun.py` | 마지막 줄 `docker dry-run: OK`(도커 없이) | [측정] OK, 빌드 문맥 6.44 MB |
| 7 | `python scripts/docker_dryrun.py --build` | 진짜 이미지 빌드 + 컨테이너 `/healthz` 200 | [측정] OK, 이미지 125.6 MB(내용), 컨테이너 healthz/readyz 200 |
| 8 | `git status --short` | 비어 있음(테스트가 추적 파일을 바꿨으면 되돌림) | |

하나라도 실패하면 배포하지 않는다.

## 2. 배포 모양 고르기

| 모양 | 언제 | 절 |
|---|---|---|
| A 이 맥, 도커 없이 | 데모 당일, 발표장 노트북 | §3 |
| B docker compose(맥 또는 리눅스) | 데모를 이미지로 고정하고 싶을 때 | §4 |
| C 작은 클라우드 VM + TLS 프록시 | 밖에서 접속해야 할 때 | §5 |
| D 학교 서버(공유 계정, 도커 없음) | VM이 없을 때 | §5.4 |

## 3. A: 이 맥에서 한 명령

```
source .venv/bin/activate
python -m axis.bundle serve --demo-sites
```

- [ ] `curl -s http://127.0.0.1:8765/readyz`가 200이고 `map_errors`가 비어 있다.
- [ ] 브라우저로 `http://127.0.0.1:8765/demo/`, `http://127.0.0.1:8000/`(mini-admin), `8001`(한빛 리빙), `8002`(리버사이드 도서관), `8003`(새솔시)을 열어 위젯 런처가 뜬다.
- [ ] 관리 API까지 쓰려면 `AXIS_ADMIN=1 AXIS_ADMIN_TOKEN=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))') python -m axis.bundle serve --demo-sites`(토큰 32자 미만이면 시작 안 함).
- [ ] 주의: 로컬 기본 지도 루트는 레포 `maps/`다. 관리 API publish/rollback이나 스케줄러는 레포 파일(ACTIVE, `activations.jsonl`, 새 버전)을 바꾼다. 시험은 `AXIS_MAPS=/tmp/x/maps`(사본)로 한다.
- [ ] 끄기는 Ctrl+C(SIGINT). 정상 종료 rc 0 [측정 SIGTERM, `bundle exit 0`].

[측정] 이번 실행: 새 클론에서 `python -m axis.bundle serve --demo-sites` → `/healthz`, `/readyz`, `/demo/`, :8000-8003 전부 200, `readyz`의 지도 9곳, `map_errors` 비어 있음. 같은 데이터 디렉터리로 두 번째 실행은 `시작 안 함: 같은 데이터 디렉터리(DB)로 이미 떠 있는 인스턴스가 있음`, exit 2.

## 4. B: docker compose

### 4.1 처음 한 번

```
mkdir -p secrets && python3 -c "import secrets; print(secrets.token_urlsafe(32))" > secrets/admin_token && chmod 600 secrets/admin_token
```

- [ ] `secrets/`는 `.gitignore`와 `.dockerignore`에 있다 [파일]. `git status`에 안 나와야 한다.
- [ ] 리눅스 호스트: 컨테이너 사용자(uid 10001)가 읽게 `sudo chown 10001 secrets/admin_token`(0600 유지). 못 읽으면 `시작 안 함: … Permission denied`로 끝난다.
- [ ] 맥 colima: compose secret은 호스트 파일을 VM 안으로 바인드한다. colima가 공유하지 않는 경로(기본은 `$HOME` 공유, 이 맥의 colima 설정은 `/Users/neuron.bot/open-design-lab/deploy`만)에 있는 레포면 secret이 안 보인다. [측정] 레포를 `/tmp` 아래에 두고 `docker compose up`을 하면 `bind source path does not exist: …/secrets/admin_token`으로 컨테이너를 못 만든다. 레포를 colima 공유 경로에 두거나 colima `mounts`에 레포 경로를 더한다(colima 설정은 다른 프로젝트와 같이 쓰므로 바꾸기 전에 확인). colima VM은 리눅스라 아래 uid 10001 문제도 그대로 난다.

### 4.2 띄우기

```
docker compose up --build -d                                                     # 서버 + 데모 사이트, 브라우저 없는 이미지
AXIS_ADMIN=1 docker compose up -d                                                # 관리 API 켜기(토큰 = secrets/admin_token)
AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1 AXIS_ADMIN=1 docker compose up --build -d   # 스케줄러 켬: chromium 든 이미지(수백 MB)
```

- [ ] `docker compose ps`에서 `healthy`(HEALTHCHECK가 `/healthz`를 30초마다, 시작 유예 20초).
- [ ] 첫 시작에 `/data/maps`가 없으면 이미지의 `maps/`를 복사한다. 그 뒤 지도는 볼륨(`axis_axis-data`)에 살고, 이미지를 새로 만들어도 덮어쓰지 않는다. 레포의 새 지도를 넣으려면 §7.2 복원처럼 넣거나 볼륨을 새로 만든다.
- [ ] 떠 있는 배포에 스모크(지도를 바꾸므로 시험 배포에만): `python scripts/smoke_deploy.py --url http://127.0.0.1:8765 --admin-url http://127.0.0.1:8766 --token-file secrets/admin_token`
- [ ] 파이프라인 명령은 컨테이너 안에서: `docker compose exec axis python -m axis.pipeline status`(호스트에서 볼륨 경로에 직접 돌리지 않는다, 잠금이 같은 커널 안에서만 확실함).
- [ ] 설정 확인: `docker compose exec axis python -m axis.bundle config`

[측정] 이번 실행: 새 클론, colima VM(리눅스) [측정]. 토큰 파일 0600(VM 사용자 소유)이면 `시작 안 함: [Errno 13] Permission denied: '/run/secrets/axis_admin_token'`로 exit 2 재시작 루프, `chown 10001` 뒤 8초에 healthy. 포트 7개 200, 관리 API 토큰 없음 401 / 있음 200, `docker compose exec axis python -m axis.pipeline status` 됨. 떠 있는 배포에 스모크 21/21(스모크 고친 뒤). `AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1` 이미지는 빌드 74 s, 내용 586 MB(디스크 2.08 GB), 스케줄러 run이 컨테이너 안 데모 사이트를 28 s에 빌드(§9의 7번).

### 4.3 compose가 컨테이너에 넘기는 환경 변수 [파일 `compose.yaml`]

`.env`나 셸에 적어도 `compose.yaml`의 `environment:`에 없는 변수는 컨테이너에 안 들어간다.

| 넘김(`.env`로 바꿀 수 있음) | 안 넘김(바꾸려면 `compose.yaml` `environment:`에 줄을 더함) |
|---|---|
| `AXIS_PUBLIC_URL`, `AXIS_ALLOWED_HOSTS`, `AXIS_CORS_ORIGINS`, `AXIS_CORS_LOCAL`, `AXIS_RATE`, `AXIS_BURST`, `AXIS_PROXY_HOPS`, `AXIS_TRUSTED_PROXIES`, `AXIS_STORE_TEXT`, `AXIS_RETENTION_DAYS`, `AXIS_DEMO_SITES`, `AXIS_ADMIN`, `AXIS_SCHEDULER`, `AXIS_SCHEDULE_SITES`, `AXIS_ALLOW_ORIGINS`, `AXIS_LLM_URL`, `TZ`, 빌드 인자 `AXIS_WITH_BROWSER` | `AXIS_MAX_BODY`, `AXIS_RELOAD_S`, `AXIS_SESSION_KEY_FILE`, `AXIS_SESSION_STORE`, `AXIS_MAX_RUN_S`, `AXIS_GUARD_CAP`, `AXIS_TICK_S`, `AXIS_DEMO_PORT`, `AXIS_LLM_RERANK`, `AXIS_LLM_REWRITE`, `AXIS_ADMIN_TOKEN`(compose는 secret 파일만 씀) |

고정값: `AXIS_ADMIN_BIND=0.0.0.0:8766` + `AXIS_ADMIN_BIND_ANY=1`(컨테이너 안), `AXIS_ADMIN_HOSTS=127.0.0.1,localhost`, `AXIS_DEMO_BIND=0.0.0.0`,
Dockerfile `ENV`의 `AXIS_DATA_DIR=/data`, `AXIS_HOST=0.0.0.0`, `AXIS_MAPS=/data/maps,/app/eval/maps/{hanbit-living,riverside-lib,saesol-gov}`, `AXIS_SEED_MAPS=/app/maps`.
호스트 쪽 포트는 전부 `127.0.0.1`에만 열린다(8765, 8766, 8000-8003). 같은 compose 네트워크의 다른 컨테이너는 8766에 닿으므로 이 compose에 다른 서비스를 넣지 않는다.

## 5. C: 클라우드 VM + TLS

### 5.1 준비

- [ ] 리눅스 x86_64 또는 arm64, 2 vCPU / 2 GB(스케줄러를 켜면 4 GB), 디스크 10 GB 이상(브라우저 이미지가 도커 디스크 2.08 GB [측정]), 도커 + compose 플러그인, 도메인 하나. CPU와 메모리는 `docs/server-bundle.md` §9.3의 추정이고 안 재 봤다.
- [ ] 레포를 받고 §1 검사를 VM에서 한 번 돌린다(적어도 `test_release_config`, `docker_dryrun.py --build`).
- [ ] §4.1처럼 secret을 만들고 `sudo chown 10001 secrets/admin_token`.

### 5.2 `.env`(git 밖, 레포 루트)

```
AXIS_PUBLIC_URL=https://axis.example.org
AXIS_ALLOWED_HOSTS=axis.example.org
AXIS_CORS_LOCAL=0
AXIS_CORS_ORIGINS=https://shop.example.org,chrome-extension://<확장 id>
AXIS_PROXY_HOPS=1
AXIS_TRUSTED_PROXIES=172.16.0.0/12
AXIS_DEMO_SITES=0
```

- [ ] `AXIS_TRUSTED_PROXIES`는 컨테이너가 본 프록시 주소다. 프록시가 호스트 프로세스면 compose 네트워크 게이트웨이 주소(`docker network inspect axis_default`의 Gateway)를 넣는다. 틀리면 모든 사용자가 한 IP로 보여 속도 제한(초당 20)에 같이 걸린다.
- [ ] `AXIS_CORS_ORIGINS`는 정확한 출처만(와일드카드, 경로를 넣으면 시작 안 함). `AXIS_ALLOWED_HOSTS`에 `*`도 시작 안 함 [파일 `config.py validate`].
- [ ] 그대로 둘 것: `AXIS_STORE_TEXT=0`(요청문을 DB에 안 남김), `AXIS_LLM_URL` 비움(LLM 0회), `AXIS_ADMIN`은 필요할 때만.
- [ ] 띄우기 전에 값 검사: `docker compose run --rm --no-deps axis config`(설정 오류면 exit 2와 이유).

### 5.3 프록시와 포트

```
인터넷 ──443──► Caddy/nginx (TLS, 같은 호스트) ──► 127.0.0.1:8765 (axis)
                                                   127.0.0.1:8766 (관리) ← SSH 터널로만: ssh -L 8766:127.0.0.1:8766 vm
```

- [ ] 프록시는 `X-Forwarded-For`를 덧붙이게 둔다(nginx `$proxy_add_x_forwarded_for`, Caddy 기본).
- [ ] 8766은 프록시에도 방화벽에도 열지 않는다. 데모 사이트 8000-8003도 공개하지 않는다(`AXIS_DEMO_SITES=0`).
- [ ] 확인: 밖에서 `curl -s https://axis.example.org/healthz` 200, `curl -s -H 'Host: evil.example' https://…/healthz`는 400, 허용 안 된 Origin으로 `curl -s -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' https://…/session -i`에 `access-control-allow-origin` 헤더가 없음.

### 5.4 D: 학교 서버(도커 없음)

- [ ] venv(Python 3.12)로 `python -m axis.bundle serve`를 띄우고 systemd user 서비스나 tmux로 유지한다. 앞은 학교 리버스 프록시.
- [ ] 환경 변수는 §5.2와 같고, 데이터 디렉터리는 `AXIS_DATA_DIR`로 홈 아래에 둔다(0700으로 만들어짐).
- [ ] 스케줄러(브라우저 작업자)는 `playwright install chromium`이 되는 곳에서만 켠다. chromium이 없으면 `AXIS_SCHEDULER=1인데 Playwright chromium이 없음`으로 exit 2.

## 6. 확장 배포(공개 서버를 쓸 때)

- [ ] `extension/config.js`의 `server`를 https 주소로, `extension/manifest.json`의 `host_permissions`를 그 서버 하나로 바꾼다(loopback이 아닌 http, `<all_urls>`, 와일드카드 호스트는 검사에서 실패).
- [ ] `config.js`에 `test` 칸을 넣지 않는다(주석 밖에 `test` 낱말이 있으면 실패).
- [ ] `python scripts/pack_extension.py` → `dist/axis-extension-<버전>.zip`. 검사를 통과할 때만 zip이 생기고, zip 안 `cs.js`의 test 훅은 꺼진다.
- [ ] 데모처럼 로컬 서버만 쓰면 지금 `extension/`을 그대로 쓴다(`chrome://extensions` → 압축 해제된 확장 로드).

[측정] 지금 레포로 만든 zip: 지금 `extension/`(서버 127.0.0.1) → `dist/axis-extension-0.3.zip`, 11파일. https 서버로 바꾼 판은 안 만들어 봄

## 7. 운영

### 7.1 지도 바꾸기

- [ ] 재시작 없이 바뀐다: ACTIVE 파일이 바뀌면 2초 안에 새 세션부터 새 버전, 진행 중 세션은 시작한 버전 그대로.
- [ ] 관리 API(SSH 터널 뒤):

```
TOK=$(cat secrets/admin_token)
curl -s -H "Authorization: Bearer $TOK" http://127.0.0.1:8766/admin/sites | python3 -m json.tool
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin","version":"<vid>"}' http://127.0.0.1:8766/admin/publish
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin"}' http://127.0.0.1:8766/admin/rollback
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{}' "http://127.0.0.1:8766/admin/run?site=mini-admin"
```

- [ ] publish가 409면 게이트(정적 검사 + 저장된 replay) 실패다. 표를 읽고, 정말 올릴 때만 `"force": true`(이력에 forced로 남음).
- [ ] 깨진 새 버전은 적재 실패로 옛 지도가 유지되고 `/readyz`의 `map_errors`에 사이트 이름이 나온다. 이유는 `/admin/sites`.

### 7.2 백업과 복원

- [ ] 무엇: `/data/maps`(지도 버전, ACTIVE, 이력, run 기록), `/data/axis.db`(기록), `/data/session.key`(잃으면 진행 중 세션만 끊김). `sessions.db`는 안 해도 됨.
- [ ] 백업(돌아가는 중에도 됨):

```
docker compose exec axis python -c "import sqlite3; s=sqlite3.connect('/data/axis.db'); d=sqlite3.connect('/data/axis-backup.db'); s.backup(d)"
docker compose cp axis:/data/axis-backup.db ./backup/axis.db
docker compose cp axis:/data/maps ./backup/maps
```

- [ ] 로컬(도커 없이): `sqlite3 .bundle-data/axis.db ".backup backup/axis.db"`. 로컬 기본 지도 루트는 레포 `maps/`라 git이 백업한다.
- [ ] 백업 폴더는 레포 밖에 둔다(`backup/`은 `.gitignore`에 없어서 `git status`에 지도 사본이 뜬다).
- [ ] 복원(새 클론 compose에서 해 본 순서 [측정]):

```
docker compose stop
docker compose cp ./backup/maps/. axis:/data/maps/            # 멈춘 컨테이너에도 됨. 바인드 마운트를 안 써서 colima에서도 됨
docker compose cp ./backup/axis.db axis:/data/axis.db
docker run --rm -v axis_axis-data:/data alpine chown -R 10001:999 /data   # 복사한 파일이 호스트 uid로 들어감. 안 하면 'attempt to write a readonly database'
docker compose up -d
```

- [ ] 복원 뒤 `docker compose ps`가 healthy, `/readyz`의 `versions`와 `/admin/sites`의 ACTIVE가 백업 때와 같은지 본다.
- [ ] `docs/server-bundle.md` §9.4의 `docker run … -v $PWD/backup:/b alpine cp -a /b/. /data/`는 맥 colima에서 레포 경로가 VM에 공유되지 않으면 rc 0인데 아무것도 복사하지 않는다 [측정]. 리눅스 호스트에서도 마지막 chown은 필요하다.
- [ ] 지도만 되돌리는 것은 복원이 아니라 rollback이다.

### 7.3 정기 작업

- [ ] 보존 기간(30일) 지난 기록은 하루 한 번 자동으로 지운다. 손으로: `docker compose exec axis python -m axis.bundle prune --days 30`.
- [ ] 세션 키 돌려 쓰기: `python -m axis.bundle rotate-key` → 재시작. 30분 지나 한 번 더 하면 가장 옛 키가 빠진다. 키가 샌 것 같으면 `rotate-key --drop-old` → 재시작(진행 중 안내 전부 끊김). 도커: `docker compose exec axis python -m axis.bundle rotate-key` → `docker compose restart`.
- [ ] 스케줄 작업 기록 `maps/<site>/pipeline/scheduler.jsonl`(outcome published|noop|candidate|failed|locked|timeout_killed|refused|skipped), 자식 출력 `scheduler.log`.

### 7.4 종료 코드

| 명령 | 코드 | 뜻 |
|---|---|---|
| `axis.bundle serve` | 0 | SIGTERM/SIGINT 정상 종료 |
| | 2 | 시작 안 함: 설정 오류, 같은 데이터 디렉터리 인스턴스가 이미 있음, 스케줄러인데 chromium 없음, 토큰 없음/짧음, 포트 사용 중 |
| `axis.pipeline run` | 4 | 같은 사이트 run이 이미 돌고 있음(겹침, 실패 아님). cron 감시에서 실패로 볼지는 아직 안 정함 |
| | 143 | SIGTERM으로 멈춤(잠금 비우고 끝) |
| `axis.bundle check-release` | 1 | 배포 검사 실패 |

## 8. 끄기와 되돌리기

- [ ] `docker compose down`(볼륨은 남음). 볼륨까지 지우려면 `docker compose down -v`(지도 이력, 기록이 사라짐. 백업 먼저).
- [ ] 이미지 되돌리기: 이전 커밋으로 `git checkout <커밋>` → `docker compose up --build -d`. 지도는 볼륨에 있어서 이미지와 따로 간다.
- [ ] 공개 배포를 멈추려면 프록시에서 8765로 가는 길을 먼저 끊는다.

## 9. 문서와 실제 파일을 맞춰 본 결과

`docs/server-bundle.md`의 주장 중 배포에 걸리는 것을 파일과 실행으로 맞춰 봤다.

| # | 문서 | 실제 | 판정 |
|---|---|---|---|
| 1 | 이미지 `python:3.12-slim`, 비root uid 10001, `HEALTHCHECK /healthz`, `ENTRYPOINT python -m axis.bundle`, `/data` 볼륨 | `Dockerfile` 그대로. 컨테이너 안 파일 소유자 10001:999 [측정] | 맞음 |
| 2 | compose: 포트 전부 호스트 127.0.0.1, 읽기 전용 루트, tmpfs /tmp, `cap_drop: ALL`, `no-new-privileges`, `init`, `shm_size 256mb`, `TZ=KST-9` | `compose.yaml` 그대로, `docker compose ps`의 포트도 127.0.0.1만 [측정] | 맞음 |
| 3 | `.dockerignore` 허용 목록, 비밀 제외 | 파일 그대로, `check-release` OK, 빌드 문맥 6.44 MB [측정] | 맞음 |
| 4 | §7 설정 표의 변수는 환경 변수로 바꿀 수 있음 | 로컬 실행은 맞음. compose는 `environment:`에 적힌 변수만 넘겨서 10개는 `.env`로 못 바꿈(§4.3) [파일] | 보충 |
| 5 | 리눅스 호스트에서 secret 파일 `chown 10001` 필요 [추론으로 적혀 있었음] | colima 리눅스 VM에서 `Permission denied` → exit 2 루프, chown 뒤 healthy [측정] | 맞음(이제 측정) |
| 6 | §9.4 복원 `docker run … -v $PWD/backup:/b alpine cp -a …` | colima에서 공유 안 된 경로면 rc 0, 복사 0. `compose cp`로 복원하면 호스트 uid로 들어가 DB 쓰기 실패, chown 필요 [측정] | 고침(§7.2) |
| 7 | `AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1`로 작업자 켬 | 이미지와 스케줄러는 돈다. 다만 지도 루트의 `pipeline.json`은 실사이트 5곳(datago, dmv, govuk, konkuk, sauce)뿐이고 허용 목록(`AXIS_ALLOW_ORIGINS`) 밖이라 기본 설정에서는 스케줄할 사이트가 0이다. 데모 사이트를 다시 빌드하려면 `/data/maps/<site>/pipeline.json`(url `http://127.0.0.1:8000/` 등)을 넣는다 [측정] | 보충 |
| 8 | 브라우저 이미지 "수백 MB", VM 디스크 2 GB | 내용 586 MB, 도커 디스크 사용 2.08 GB(브라우저 없는 이미지 547 MB) [측정]. VM 디스크는 이미지 두 벌과 볼륨을 생각해 10 GB 이상 권장 | 고침 |
| 9 | 데이터 디렉터리 0700 | 로컬 `.bundle-data/`는 0700. 도커 볼륨 `/data`는 0755이고 `axis.db` 0644라 시작할 때마다 `데이터 디렉터리 /data를 다른 사용자가 읽을 수 있음` 경고. 키/세션 파일은 0600 [측정]. 컨테이너 사용자가 하나뿐이라 실제 노출은 없음 [판단] | 차이(코드 안 고침) |
| 10 | `scripts/smoke_deploy.py --url`로 떠 있는 배포 검사 | 기본 버킷 100에서 속도 제한 검사가 늘 FAIL이었음. 고침(429가 나올 때까지 보냄) → compose 21/21, 로컬 23/23 [측정]. 인증 실패 검사는 직전 60초 안의 다른 인증 실패도 세므로 손으로 관리 API를 두드린 직후에는 1분 기다린다 | 고침 |
| 11 | 관리 API 경로와 응답 코드, run 허용 목록 | `/admin/sites` 401/200, 실사이트 run 403 `허용 목록에 없음`, 없는 `pipeline.json` 409 [측정] | 맞음 |
| 12 | `prune`, `rotate-key`, `config`, 잘못된 설정 exit 2 | compose 안에서 전부 됨, 와일드카드 CORS exit 2 [측정] | 맞음 |

## 10. 안 해 본 것과 남은 위험

- 진짜 리눅스 서버와 클라우드 VM, TLS 프록시 뒤 배포(§5)는 안 해 봤다. compose는 맥 colima VM에서만 돌렸다. 프록시 뒤 `X-Forwarded-For` 처리와 `AXIS_TRUSTED_PROXIES` 값은 테스트(`test_security`, `test_server_bundle`)로만 확인됐다.
- 학교 서버 모양(D)은 안 해 봤다.
- https 서버로 바꾼 확장 zip은 안 만들어 봤다(검사 규칙은 `test_release_config`가 확인).
- 속도 제한 값(초당 20, 버킷 100)과 관리 리스너 값은 재 보지 않고 정했다. 학교 NAT 뒤 여러 사람이 한 IP면 빡빡할 수 있다.
- 의존성 버전이 `>=`라 고정돼 있지 않고 취약점 감사(`pip-audit`)도 안 했다.
- 세션 저장소(`sessions.db`)에는 살아 있는 동안 요청문이 평문으로 있다(0600, 끝나면 지움).
- `docs/server-bundle.md` §11의 확인할 것 세 가지(번들과 `axis.serve`의 `store_text` 기본값 차이, 공개 배포 때 데모 사이트 끄기를 기본으로 할지, exit 4를 cron 감시가 실패로 볼지)는 아직 정하지 않았다.
