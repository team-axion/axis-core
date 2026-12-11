# 배포 체크리스트 (서버 + 지도 파이프라인 번들)

작성 2026-11-08, 브랜치 `docs/handoff`. 대상은 서버와 클라우드를 맡는 김민수다.
설계와 이유는 `docs/server-bundle.md`에 있다. 이 문서는 그 문서를 실제 파일(`Dockerfile`, `compose.yaml`, `.dockerignore`, `axis/bundle/*.py`,
`scripts/*.py`, `extension/`)과 맞춰 본 뒤 순서대로 따라 할 일만 뽑았다. 맞춰 본 결과와 다른 점은 §9에 있다.
표시: [측정] 이 브랜치에서 돌려 본 것, [파일] 파일을 읽고 확인한 것, [판단] 설계 판단, [안 해 봄] 이번에 못 돌린 것.
새 맥락 리뷰어가 이 문서를 한 번 검토했고, 찾은 오류(`.env`의 Host 목록, 컨테이너 안 파이프라인 경로, 확장 background.js 등)는 고쳐서 반영했다.

## 0. 무엇이 뜨나

`python -m axis.bundle serve` 한 프로세스(도커 이미지의 ENTRYPOINT도 같음)가 다음을 띄운다 [파일 `axis/bundle/unit.py`].

| 무엇 | 포트 | 기본 | 켜는 법 |
|---|---|---|---|
| 공개 서버(위젯, 확장, `/session/*`, `/verify`, `/telemetry/drift`, `/widget.js`, `/demo/`, `/healthz`, `/readyz`) | 8765 | 켜짐 | |
| 관리 API `/admin/*`(토큰) | 8766 | 꺼짐 | `AXIS_ADMIN=1`과 토큰 |
| 스케줄러(지도 다시 빌드, 자식 프로세스) | 없음 | 꺼짐 | `AXIS_SCHEDULER=1`, 브라우저 든 이미지 |
| 데모 사이트 4곳(8000 mini-admin, 8001 한빛 리빙, 8002 리버사이드 도서관, 8003 새솔시) | 8000-8003 | 꺼짐(compose는 켜짐) | `AXIS_DEMO_SITES=1` 또는 `--demo-sites` |

데이터 디렉터리(로컬 `.bundle-data/`, 도커 `/data`)에 `maps/`(도커만), `axis.db`, `sessions.db`, `session.key`, `axis.db.lock`이 생긴다.
LLM은 기본 0회다. 서버는 인스턴스 하나만 띄운다(같은 데이터 디렉터리로 두 번째를 띄우면 exit 2).

## 1. 배포 전, 레포에서 (매번)

venv 준비는 `docs/handoff-repro.md` §1(Python 3.12)에 있다. 레포 루트에서 다음을 돌린다.

| # | 명령 | 통과 기준 | 이번 결과 [측정] |
|---|---|---|---|
| 1 | `python -m tests.test_server_bundle` | `11/11 passed` | 11/11, 37 s |
| 2 | `python -m tests.test_release_config` | `7/7 passed` | 7/7 |
| 3 | `python scripts/smoke_deploy.py` | rc 0, `FAIL` 줄 없음(출력 JSON 맨 위 `"ok": true`) | 23/23 |
| 4 | `python scripts/smoke_deploy.py --with-run` | rc 0, 스케줄러 run부터 게시까지 PASS(chromium 필요) | 26/26, `/admin/run`에서 게시까지 28.2 s |
| 5 | `python -m axis.bundle check-release` | `release check: OK` | OK |
| 6 | `python scripts/docker_dryrun.py` | 마지막 줄 `docker dry-run: OK`(도커 없이) | OK, 빌드 문맥 6.44 MB |
| 7 | `python scripts/docker_dryrun.py --build` | 진짜 이미지 빌드와 컨테이너 `/healthz` 200 | OK, 이미지 125.6 MB(내용), 컨테이너 healthz/readyz 200 |
| 8 | `git status --short` | 비어 있음(테스트가 추적 파일을 바꿨으면 되돌림) | |

하나라도 실패하면 배포하지 않는다. 확장을 공개 서버용으로 바꿨으면 §6도 먼저 한다.

## 2. 배포 모양 고르기

| 모양 | 언제 | 절 |
|---|---|---|
| A 이 맥, 도커 없이 | 데모 당일, 발표장 노트북 | §3 |
| B docker compose(맥 또는 리눅스) | 데모를 이미지로 고정하고 싶을 때 | §4 |
| C 작은 클라우드 VM과 TLS 프록시 | 밖에서 접속해야 할 때 | §5 |
| D 학교 서버(공유 계정, 도커 없음) | VM이 없을 때 | §5.4 |

## 3. A: 이 맥에서 한 명령

```
source .venv/bin/activate
python -m axis.bundle serve --demo-sites
```

- [ ] `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/readyz`가 200이고, `curl -s http://127.0.0.1:8765/readyz`의 `map_errors`가 비어 있다.
- [ ] 브라우저로 `http://127.0.0.1:8765/demo/`와 :8000-8003(§0 표)을 열어 위젯 런처가 뜨는지 본다.
- [ ] 관리 API까지 쓰려면 토큰 파일을 만들어 같이 띄운다(§7.1의 `curl`이 같은 파일을 읽는다. 32자 미만이면 시작 안 함).

```
mkdir -p secrets && python3 -c "import secrets; print(secrets.token_urlsafe(32))" > secrets/admin_token && chmod 600 secrets/admin_token
AXIS_ADMIN=1 AXIS_ADMIN_TOKEN_FILE=secrets/admin_token python -m axis.bundle serve --demo-sites
```

- [ ] 로컬 기본 지도 루트는 레포 `maps/`라서 관리 API publish/rollback이나 스케줄러가 레포 파일(ACTIVE, `activations.jsonl`, 새 버전)을 바꾼다. 시험할 때는 사본을 쓴다. `AXIS_MAPS`는 목록 전체를 바꾸므로 데모 지도 3곳도 같이 적는다.

```
cp -R maps /tmp/x-maps
AXIS_MAPS=/tmp/x-maps,eval/maps/hanbit-living,eval/maps/riverside-lib,eval/maps/saesol-gov python -m axis.bundle serve --demo-sites
```

- [ ] 끄기는 Ctrl+C(SIGINT)이고 정상 종료는 rc 0이다.

[측정] 새 클론에서 `python -m axis.bundle serve --demo-sites`를 띄웠을 때 `/healthz`, `/readyz`, `/demo/`, :8000-8003이 전부 200이었고 `readyz`의 지도는 9곳, `map_errors`는 비어 있었다. 같은 데이터 디렉터리로 두 번째를 띄우면 `시작 안 함: 같은 데이터 디렉터리(DB)로 이미 떠 있는 인스턴스가 있음`, exit 2. SIGTERM으로 끄면 rc 0.

## 4. B: docker compose

### 4.1 처음 한 번

```
mkdir -p secrets && python3 -c "import secrets; print(secrets.token_urlsafe(32))" > secrets/admin_token && chmod 600 secrets/admin_token
```

- [ ] `secrets/`는 `.gitignore`와 `.dockerignore`에 있다 [파일]. `git status`에 안 나와야 한다.
- [ ] 리눅스 호스트에서는 컨테이너 사용자(uid 10001)가 읽도록 `sudo chown 10001 secrets/admin_token`(0600 유지)을 한다. 못 읽으면 `시작 안 함: … Permission denied`로 끝나고 재시작이 반복된다.
- [ ] 맥 colima에서는 compose secret이 호스트 파일을 VM 안으로 바인드한다. 레포가 colima가 공유하지 않는 경로에 있으면 secret이 안 보인다(colima 기본은 `$HOME` 공유, 이 맥의 colima 설정은 `/Users/neuron.bot/open-design-lab/deploy`만 공유). 레포를 공유 경로에 두거나 colima `mounts`에 레포 경로를 더한다. colima 설정은 다른 프로젝트와 같이 쓰므로 바꾸기 전에 확인한다. colima VM은 리눅스라 uid 10001 문제도 그대로 난다.
- [ ] 켤 기능(관리 API, 브라우저, 스케줄러)은 명령줄 대신 레포 루트 `.env`(git 밖)에 적는다. 한 번만 `AXIS_ADMIN=1 docker compose up`처럼 주면 다음 `docker compose up -d`(§8 되돌리기 포함)에서 조용히 꺼진다.

```
# .env 예(데모용 compose)
AXIS_ADMIN=1
AXIS_WITH_BROWSER=1
AXIS_SCHEDULER=1
```

[측정] 레포를 `/tmp` 아래에 두고 `docker compose up`을 하면 `bind source path does not exist: …/secrets/admin_token`으로 컨테이너를 못 만들었다.

### 4.2 띄우기

```
docker compose up --build -d          # .env 값대로. 아무것도 안 적으면 서버와 데모 사이트, 브라우저 없는 이미지
docker compose ps                     # STATUS에 (healthy)
```

- [ ] HEALTHCHECK는 `/healthz`를 30초마다 부르고 시작 유예는 20초다. healthy가 안 되면 `docker compose logs --tail 20 axis`.
- [ ] 첫 시작에 `/data/maps`가 없으면 이미지의 `maps/`를 복사한다. 그 뒤 지도는 볼륨(`axis_axis-data`)에 남고, 이미지를 새로 만들어도 덮어쓰지 않는다. 레포의 새 지도를 넣으려면 §7.2 복원처럼 넣거나 볼륨을 새로 만든다.
- [ ] 떠 있는 배포에 스모크를 돌린다(지도를 바꾸므로 시험 배포에만): `python scripts/smoke_deploy.py --url http://127.0.0.1:8765 --admin-url http://127.0.0.1:8766 --token-file secrets/admin_token`. 관리 API를 손으로 틀린 토큰으로 부른 직후라면 1분 기다린다(인증 실패를 60초 동안 센다).
- [ ] 파이프라인 명령은 컨테이너 안에서 `--out /data/maps`를 붙여 돌린다. 안 붙이면 기본값 `/app/maps`(이미지 안 읽기 전용 사본)를 본다 [파일 `axis/pipeline/cli.py`]. 잠금은 같은 커널 안에서만 확실하므로 호스트에서 볼륨 경로에 직접 돌리지 않는다.

```
docker compose exec axis python -m axis.pipeline status --out /data/maps
docker compose exec axis python -m axis.pipeline list --site mini-admin --out /data/maps
docker compose exec axis python -m axis.bundle config
```

[측정] 새 클론을 colima VM(리눅스)에서 돌렸다. 토큰 파일이 0600에 VM 사용자 소유이면 `시작 안 함: [Errno 13] Permission denied: '/run/secrets/axis_admin_token'`로 exit 2 재시작이 반복됐고, `chown 10001` 뒤 8초에 healthy가 됐다. 포트 7개가 200, 관리 API는 토큰이 없으면 401, 있으면 200이었다. 떠 있는 배포에 스모크 21/21(§9의 10번 고친 뒤). `AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1` 이미지는 빌드 74 s, 내용 586 MB(도커 디스크 2.08 GB)이고, 스케줄러 run이 컨테이너 안 데모 사이트를 28 s에 빌드했다(§9의 7번). 이때 `axis.pipeline status`는 `--out` 없이 돌려서 이미지 사본을 봤다.

### 4.3 compose가 컨테이너에 넘기는 환경 변수 [파일 `compose.yaml`, `Dockerfile`, `axis/bundle/config.py`]

`.env`나 셸에 적어도 `compose.yaml`의 `environment:`에 없는 변수는 컨테이너에 안 들어간다.

| 넘김(`.env`로 바꿀 수 있음) | 안 넘김(바꾸려면 `compose.yaml` `environment:`에 줄을 더함) |
|---|---|
| `AXIS_PUBLIC_URL`, `AXIS_ALLOWED_HOSTS`, `AXIS_CORS_ORIGINS`, `AXIS_CORS_LOCAL`, `AXIS_RATE`, `AXIS_BURST`, `AXIS_PROXY_HOPS`, `AXIS_TRUSTED_PROXIES`, `AXIS_STORE_TEXT`, `AXIS_RETENTION_DAYS`, `AXIS_DEMO_SITES`, `AXIS_ADMIN`, `AXIS_SCHEDULER`, `AXIS_SCHEDULE_SITES`, `AXIS_ALLOW_ORIGINS`, `AXIS_LLM_URL`, `TZ`, 빌드 인자 `AXIS_WITH_BROWSER` | `AXIS_PORT`, `AXIS_MAX_BODY`, `AXIS_RELOAD_S`, `AXIS_SESSION_KEY_FILE`, `AXIS_SESSION_STORE`, `AXIS_MAX_RUN_S`, `AXIS_GUARD_CAP`, `AXIS_TICK_S`, `AXIS_DEMO_PORT`, `AXIS_LLM_RERANK`, `AXIS_LLM_REWRITE`, `AXIS_ADMIN_TOKEN`(compose는 secret 파일만 씀) |

- `AXIS_LLM_URL`만 넘겨서는 LLM을 부르지 않는다. 켜는 변수(`AXIS_LLM_RERANK`, `AXIS_LLM_REWRITE`)를 compose가 안 넘기기 때문이다. compose 번들은 늘 LLM 0회다.
- 고정값(compose): `AXIS_ADMIN_BIND=0.0.0.0:8766`, `AXIS_ADMIN_BIND_ANY=1`(컨테이너 안), `AXIS_ADMIN_HOSTS=127.0.0.1,localhost`, `AXIS_ADMIN_TOKEN_FILE=/run/secrets/axis_admin_token`, `AXIS_DEMO_BIND=0.0.0.0`, `HOME=/tmp`.
- 고정값(Dockerfile `ENV`): `AXIS_DATA_DIR=/data`, `AXIS_HOST=0.0.0.0`, `AXIS_MAPS=/data/maps,/app/eval/maps/{hanbit-living,riverside-lib,saesol-gov}`, `AXIS_SEED_MAPS=/app/maps`.
- 호스트 쪽 포트는 전부 `127.0.0.1`에만 열린다(8765, 8766, 8000-8003). 같은 compose 네트워크의 다른 컨테이너는 8766에 닿으므로 이 compose에 다른 서비스를 넣지 않는다.

## 5. C: 클라우드 VM과 TLS

### 5.1 준비

- [ ] 리눅스 x86_64 또는 arm64, 2 vCPU / 2 GB(스케줄러를 켜면 4 GB), 디스크 10 GB 이상(브라우저 이미지가 도커 디스크 2.08 GB [측정]), 도커와 compose 플러그인, 도메인 하나. CPU와 메모리는 `docs/server-bundle.md` §9.3의 추정이고 재 보지 않았다.
- [ ] 레포를 받고 §1 검사를 VM에서 한 번 돌린다(적어도 `test_release_config`, `docker_dryrun.py --build`).
- [ ] §4.1처럼 secret을 만들고 `sudo chown 10001 secrets/admin_token`.

### 5.2 `.env`(git 밖, 레포 루트)

```
AXIS_PUBLIC_URL=https://axis.example.org
AXIS_ALLOWED_HOSTS=axis.example.org,127.0.0.1,localhost
AXIS_CORS_LOCAL=0
AXIS_CORS_ORIGINS=https://shop.example.org
AXIS_PROXY_HOPS=1
AXIS_TRUSTED_PROXIES=172.16.0.0/12
AXIS_DEMO_SITES=0
```

- [ ] `AXIS_ALLOWED_HOSTS`를 적으면 기본 목록(loopback 이름과 PUBLIC_URL 호스트)을 통째로 바꾼다 [파일 `config.py`]. `127.0.0.1`, `localhost`를 빼면 HEALTHCHECK(`Host: 127.0.0.1`)와 VM 안 `curl`, 스모크가 400을 받아 컨테이너가 unhealthy가 된다. 빈 값으로 두면 기본 목록이 PUBLIC_URL 호스트까지 넣어 주므로 이 줄을 아예 빼도 된다. `docs/server-bundle.md` §9.3 예시에는 loopback이 빠져 있다.
- [ ] `AXIS_TRUSTED_PROXIES`는 컨테이너가 본 프록시 주소다. 프록시가 호스트 프로세스면 compose 네트워크 게이트웨이 주소(`docker network inspect axis_default`의 Gateway)를 넣는다. 틀리면 모든 사용자가 한 IP로 보여 속도 제한(초당 20)에 같이 걸린다.
- [ ] `AXIS_CORS_ORIGINS`는 정확한 출처만 받는다(와일드카드, 경로를 넣으면 시작 안 함). 자리표시 `chrome-extension://<확장 id>`는 검사를 통과하므로 그대로 두지 않는다. 확장은 background 워커가 `host_permissions`로 요청하므로 확장 출처를 넣을 필요가 있는지는 확인하지 못했다 [안 해 봄]. `AXIS_ALLOWED_HOSTS`에 `*`를 넣어도 시작 안 함 [파일 `config.py validate`].
- [ ] 그대로 둘 것: `AXIS_STORE_TEXT=0`(요청문을 DB에 안 남김), `AXIS_LLM_URL` 비움, `AXIS_ADMIN`은 필요할 때만.
- [ ] 띄우기 전에 값을 검사한다: `docker compose run --rm --no-deps axis config`(설정 오류면 exit 2와 이유).

### 5.3 프록시와 포트

```
인터넷 ──443──► Caddy/nginx (TLS, 같은 호스트) ──► 127.0.0.1:8765 (axis)
                                                   127.0.0.1:8766 (관리) ← SSH 터널로만: ssh -L 8766:127.0.0.1:8766 vm
```

- [ ] 프록시는 `X-Forwarded-For`를 덧붙이게 둔다(nginx `$proxy_add_x_forwarded_for`, Caddy 기본). nginx는 `proxy_set_header Host $host;`도 넣는다(없으면 `Host: 127.0.0.1:8765`로 넘어간다).
- [ ] 8766은 프록시에도 방화벽에도 열지 않는다. 데모 사이트 8000-8003도 공개하지 않는다(`AXIS_DEMO_SITES=0`).
- [ ] 밖에서 `curl -s -o /dev/null -w '%{http_code}\n' https://axis.example.org/healthz`가 200인지 본다.
- [ ] Host 검사는 VM 안에서 axis에 바로 대고 본다(밖에서 보내면 프록시가 먼저 받는다): `curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: evil.example' http://127.0.0.1:8765/healthz`가 400.
- [ ] 허용 안 된 Origin: `curl -si -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' https://axis.example.org/session`에 `access-control-allow-origin` 헤더가 없어야 한다.

### 5.4 D: 학교 서버(도커 없음)

- [ ] venv(Python 3.12)로 `python -m axis.bundle serve`를 띄우고 tmux나 systemd user 서비스로 유지한다. 공유 계정에서 systemd user 서비스는 `loginctl enable-linger`가 필요해 막혀 있을 수 있다.
- [ ] 환경 변수는 §5.2에서 도커 전용 값을 바꾼다. 프록시가 같은 호스트면 `AXIS_TRUSTED_PROXIES`는 기본값(127.0.0.1/32, ::1/128)으로 두고, 프록시가 다른 기계면 `AXIS_HOST=0.0.0.0`과 그 기계 주소를 넣는다. 데이터 디렉터리는 `AXIS_DATA_DIR`로 홈 아래에 둔다(0700으로 만들어짐).
- [ ] 스케줄러(브라우저 작업자)는 `playwright install chromium`이 되는 곳에서만 켠다. chromium이 없으면 `AXIS_SCHEDULER=1인데 Playwright chromium이 없음`으로 exit 2.

## 6. 확장 배포(공개 서버를 쓸 때)

서버 주소가 두 파일에 있다(v0.4부터 `background.js`는 `config.js`를 읽어 쓴다). 하나라도 빠지면 zip은 검사를 통과해도 서버에 닿지 않는다.

- [ ] `extension/config.js`의 `server`를 https 주소로(사이트 목록은 서버 `GET /sites`가 정하므로 `sites`는 빈 목록으로 둔다. 비어 있지 않으면 검사 실패).
- [ ] `extension/manifest.json`의 `host_permissions`를 그 서버 하나로. 사이트별 권한은 `optional_host_permissions`(http/https 전체 두 패턴, 사용자가 팝업에서 사이트마다 허용할 때만 켜짐)이라 사이트를 더해도 manifest를 안 고친다. loopback이 아닌 http, `<all_urls>`, 와일드카드 호스트는 `host_permissions`에서 검사 실패.
- [ ] `config.js`에 `test`라는 낱말을 넣지 않는다. 주석 밖에서 대소문자 상관없이 낱말 `test`가 보이면 실패하므로 `https://test.example.org` 같은 주소도 실패한다 [파일 `axis/bundle/release.py`].
- [ ] `python scripts/pack_extension.py`를 돌리면 `dist/axis-extension-<버전>.zip`이 생긴다. 검사를 통과할 때만 만들고, zip 안 `cs.js`의 test 훅은 꺼진다.
- [ ] 데모처럼 로컬 서버만 쓰면 지금 `extension/`을 그대로 쓴다. `chrome://extensions`에서 개발자 모드를 켜고 '압축해제된 확장 프로그램을 로드합니다'로 `extension/` 폴더를 고른다.

[측정] v0.4(서버 `https://desktop-3u3ct3d.taile2e3e8.ts.net:10000`)로 `scripts/pack_extension.py`가 zip을 만들고 검사를 통과한다(2026-12 팀 서버, `docs/extension.md`).

## 7. 운영

### 7.1 지도 바꾸기

- [ ] 재시작 없이 바뀐다. ACTIVE 파일이 바뀌면 2초 안에 새 세션부터 새 버전을 쓰고, 진행 중 세션은 시작한 버전 그대로 간다.
- [ ] 관리 API(VM이면 SSH 터널 뒤):

```
TOK=$(cat secrets/admin_token)
curl -s -H "Authorization: Bearer $TOK" http://127.0.0.1:8766/admin/sites | python3 -m json.tool
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin","version":"<vid>"}' http://127.0.0.1:8766/admin/publish
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{"site":"mini-admin"}' http://127.0.0.1:8766/admin/rollback
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'content-type: application/json' -d '{}' "http://127.0.0.1:8766/admin/run?site=mini-admin"
```

- [ ] publish가 409면 게이트(정적 검사와 저장된 replay) 실패다. 표를 읽고, 정말 올릴 때만 `"force": true`를 준다(이력에 forced로 남음).
- [ ] run은 스케줄러가 꺼져 있으면 409, 사이트에 `pipeline.json`이 없거나 허용 목록 밖이면 403이다. 기본 지도 루트에서 `pipeline.json`이 있는 곳은 실사이트 5곳뿐이라 mini-admin run은 403(`pipeline.json 없음`)이다. 데모 사이트를 다시 빌드하려면 §9의 7번처럼 `pipeline.json`을 먼저 넣는다.
- [ ] 깨진 새 버전은 적재에 실패해 옛 지도가 유지되고 `/readyz`의 `map_errors`에 사이트 이름이 나온다. 이유는 `/admin/sites`에 있다.

### 7.2 백업과 복원

- [ ] 백업 대상: `/data/maps`(지도 버전, ACTIVE, 이력, run 기록), `/data/axis.db`(기록), `/data/session.key`(잃으면 진행 중 세션만 끊김). `sessions.db`는 안 해도 된다.
- [ ] 백업 폴더는 레포 밖에 날짜별로 새로 만든다(`backup/`은 `.gitignore`에 없고, 같은 폴더에 다시 받으면 `maps/maps`로 겹친다). 돌아가는 중에도 된다.

```
B=~/axis-backup/$(date +%Y%m%d-%H%M) && mkdir -p $B
docker compose exec axis python -c "import sqlite3; s=sqlite3.connect('/data/axis.db'); d=sqlite3.connect('/data/axis-backup.db'); s.backup(d)"
docker compose cp axis:/data/axis-backup.db $B/axis.db
docker compose cp axis:/data/maps $B/maps
docker compose cp axis:/data/session.key $B/session.key && chmod 600 $B/session.key
```

- [ ] 로컬(도커 없이): `sqlite3 .bundle-data/axis.db ".backup $B/axis.db"`. 로컬 기본 지도 루트는 레포 `maps/`라 git이 백업한다.
- [ ] 복원(새 클론 compose에서 해 본 순서 [측정]):

```
docker compose stop
docker compose cp $B/maps/. axis:/data/maps/            # 멈춘 컨테이너에도 된다. 바인드 마운트를 안 써서 colima에서도 된다
docker compose cp $B/axis.db axis:/data/axis.db
docker compose cp $B/session.key axis:/data/session.key
docker run --rm -v axis_axis-data:/data alpine chown -R 10001 /data   # 복사한 파일이 호스트 uid로 들어간다. 안 하면 'attempt to write a readonly database'
docker compose up -d
```

- [ ] 복원 뒤 `docker compose ps`가 healthy인지, `/readyz`의 `versions`와 `/admin/sites`의 ACTIVE가 백업 때와 같은지 본다.
- [ ] `docs/server-bundle.md` §9.4의 `docker run … -v $PWD/backup:/b alpine cp -a /b/. /data/`는 맥 colima에서 레포 경로가 VM에 공유되지 않으면 rc 0인데 아무것도 복사하지 않는다 [측정]. 리눅스 호스트에서도 마지막 chown은 필요하다.
- [ ] 지도만 되돌리는 것은 복원이 아니라 rollback이다.

### 7.3 정기 작업

- [ ] 보존 기간(30일) 지난 기록은 하루 한 번 자동으로 지운다. 손으로는 `docker compose exec axis python -m axis.bundle prune --days 30`.
- [ ] 세션 키 돌려 쓰기는 `python -m axis.bundle rotate-key` 뒤 재시작이다. 30분 지나 한 번 더 하면 가장 옛 키가 빠진다. 키가 샌 것 같으면 `rotate-key --drop-old` 뒤 재시작한다(진행 중 안내 전부 끊김). 도커에서는 `docker compose exec axis python -m axis.bundle rotate-key` 뒤 `docker compose restart`.
- [ ] 스케줄 작업 기록은 `<지도 루트>/<site>/pipeline/scheduler.jsonl`(도커 `/data/maps/<site>/…`)에 남는다. outcome은 published, noop, candidate, failed, locked, timeout_killed, refused, skipped 중 하나이고 자식 출력은 같은 폴더 `scheduler.log`.

### 7.4 종료 코드

| 명령 | 코드 | 뜻 |
|---|---|---|
| `axis.bundle serve` | 0 | SIGTERM/SIGINT 정상 종료 |
| | 2 | 시작 안 함: 설정 오류, 같은 데이터 디렉터리 인스턴스가 이미 있음, 스케줄러인데 chromium 없음, 토큰 없음이나 짧음, 데모 포트(8000-8003) 사용 중 |
| | 3 | 공개 포트(8765) 사용 중(uvicorn 시작 실패) [측정] |
| `axis.pipeline run` | 3 | candidate(게이트 실패, ACTIVE 그대로) |
| | 4 | 같은 사이트 run이 이미 돌고 있음(겹침, 실패 아님). cron 감시에서 실패로 볼지는 아직 안 정함 |
| | 143 | SIGTERM으로 멈춤(잠금 비우고 끝) |
| `axis.bundle check-release` | 1 | 배포 검사 실패 |

관리 포트(8766)가 이미 쓰이고 있으면 서버는 관리 API 없이 계속 뜨고 로그에 ERROR 한 줄만 남는다 [측정]. 관리 API를 켰으면 시작 뒤 `/admin/sites`가 401(토큰 없이)을 주는지 확인한다.

## 8. 끄기와 되돌리기

- [ ] `docker compose down`은 볼륨을 남긴다. 볼륨까지 지우려면 `docker compose down -v`(지도 이력과 기록이 사라지므로 백업 먼저).
- [ ] 이미지 되돌리기는 이전 커밋으로 `git checkout <커밋>` 뒤 `docker compose up --build -d`. 볼륨의 지도는 이미지를 바꿔도 그대로다. `.env`에 켜 둔 기능도 그대로 적용된다(§4.1).
- [ ] 공개 배포를 멈추려면 프록시에서 8765로 가는 길을 먼저 끊는다.

## 9. 문서와 실제 파일을 맞춰 본 결과

`docs/server-bundle.md`의 주장 중 배포에 걸리는 것을 파일과 실행으로 맞춰 봤다.

| # | 문서 | 실제 | 판정 |
|---|---|---|---|
| 1 | 이미지 `python:3.12-slim`, 비root uid 10001, `HEALTHCHECK /healthz`, `ENTRYPOINT python -m axis.bundle`, `/data` 볼륨 | `Dockerfile` 그대로. 컨테이너 안 파일 소유자 10001:999 [측정] | 맞음 |
| 2 | compose: 포트 전부 호스트 127.0.0.1, 읽기 전용 루트, tmpfs /tmp, `cap_drop: ALL`, `no-new-privileges`, `init`, `shm_size 256mb`, `TZ=KST-9` | `compose.yaml` 그대로이고 `docker compose ps`의 포트도 127.0.0.1만 [측정] | 맞음 |
| 3 | `.dockerignore` 허용 목록, 비밀 제외 | 파일 그대로, `check-release` OK, 빌드 문맥 6.44 MB [측정] | 맞음 |
| 4 | §7 설정 표의 변수는 환경 변수로 바꿀 수 있음 | 로컬 실행은 맞다. compose는 `environment:`에 적힌 변수만 넘겨서 11개는 `.env`로 못 바꾼다(§4.3) [파일] | 보충 |
| 5 | 리눅스 호스트에서 secret 파일 `chown 10001` 필요(원문 표시는 추론) | colima 리눅스 VM에서 `Permission denied`로 exit 2 재시작이 반복됐고 chown 뒤 healthy [측정] | 맞음(이제 측정) |
| 6 | §9.4 복원 `docker run … -v $PWD/backup:/b alpine cp -a …` | colima에서 공유 안 된 경로면 rc 0, 복사 0. `compose cp`로 복원하면 호스트 uid로 들어가 DB 쓰기가 실패해서 chown이 필요 [측정] | 고침(§7.2) |
| 7 | `AXIS_WITH_BROWSER=1 AXIS_SCHEDULER=1`로 작업자를 켬 | 이미지와 스케줄러는 돈다. 지도 루트의 `pipeline.json`은 실사이트 5곳(datago, dmv, govuk, konkuk, sauce)뿐이고 허용 목록(`AXIS_ALLOW_ORIGINS`) 밖이라 기본 설정에서는 스케줄할 사이트가 0이다. 데모 사이트를 다시 빌드하려면 `/data/maps/<site>/pipeline.json`(url `http://127.0.0.1:8000/` 등, 예는 `scripts/smoke_deploy.py`의 `mini-admin-live`)을 넣는다 [측정] | 보충 |
| 8 | 브라우저 이미지 "수백 MB", VM 디스크 2 GB | 내용 586 MB, 도커 디스크 사용 2.08 GB(브라우저 없는 이미지 547 MB) [측정]. VM 디스크는 이미지 두 벌과 볼륨을 생각해 10 GB 이상을 권한다 | 고침 |
| 9 | 데이터 디렉터리 0700 | 로컬 `.bundle-data/`는 0700이다. 도커 볼륨 `/data`는 0755이고 `axis.db`는 0644라 시작할 때마다 `데이터 디렉터리 /data를 다른 사용자가 읽을 수 있음` 경고가 난다. 키와 세션 파일은 0600 [측정]. 컨테이너 사용자가 하나뿐이라 실제 노출은 없다고 본다 [판단] | 차이(코드 안 고침) |
| 10 | `scripts/smoke_deploy.py --url`로 떠 있는 배포 검사 | 기본 버킷 100에서 속도 제한 검사가 늘 FAIL이었다(60번 중 429 0). 429가 나올 때까지 50개씩 동시에(최대 1000번, 30초) 보내게 고친 뒤 compose 21/21(100번째 안에 429), 로컬 23/23 [측정] | 고침 |
| 11 | 관리 API 경로와 응답 코드, run 허용 목록 | `/admin/sites` 401/200, 실사이트 run 403 `허용 목록에 없음`, `pipeline.json` 없는 사이트 run은 `pipeline.json 없음` [측정]. 코드는 스케줄러가 켜져 있으면 403, 꺼져 있으면 409 [파일 `axis/bundle/admin.py`] | 맞음 |
| 12 | `prune`, `rotate-key`, `config`, 잘못된 설정 exit 2 | compose 안에서 전부 됐고 와일드카드 CORS는 exit 2 [측정] | 맞음 |
| 13 | §9.3 `.env` 예 `AXIS_ALLOWED_HOSTS=axis.example.org` | loopback 이름이 빠져 HEALTHCHECK가 400을 받는다 [파일 `config.py`, `axis/serve/limits.py`, `Dockerfile`] | 고침(§5.2) |
| 14 | §9.2 `docker compose exec axis python -m axis.pipeline status` | `--out` 기본값이 이미지 안 `/app/maps`라 볼륨 지도가 아니다 [파일 `axis/pipeline/cli.py`] | 고침(§4.2) |
| 15 | §9.3 확장은 `config.js` server와 `host_permissions`만 바꿈 | `background.js`의 `ALLOWED`도 바꿔야 요청이 나간다 [파일] | 고침(§6) |

## 10. 안 해 본 것과 남은 위험

- 진짜 리눅스 서버와 클라우드 VM, TLS 프록시 뒤 배포(§5)는 안 해 봤다. compose는 맥 colima VM에서만 돌렸다. 프록시 뒤 `X-Forwarded-For` 처리와 `AXIS_TRUSTED_PROXIES` 값은 테스트(`test_security`, `test_server_bundle`)로만 확인됐다.
- 학교 서버 모양(D)은 안 해 봤다.
- https 서버로 바꾼 확장 zip은 안 만들어 봤다. `check_release`가 `background.js`의 `ALLOWED`와 `config.js` server가 같은지 보게 하면 §6의 실수를 막을 수 있다(코드는 안 고침).
- 속도 제한 값(초당 20, 버킷 100)과 관리 리스너 값은 재 보지 않고 정했다. 학교 NAT 뒤 여러 사람이 한 IP면 빡빡할 수 있다.
- 의존성 버전이 `>=`라 고정돼 있지 않고 취약점 감사(`pip-audit`)도 안 했다.
- 세션 저장소(`sessions.db`)에는 살아 있는 동안 요청문이 평문으로 있다(0600, 끝나면 지움).
- `docs/server-bundle.md` §11의 확인할 것 세 가지(번들과 `axis.serve`의 `store_text` 기본값 차이, 공개 배포 때 데모 사이트 끄기를 기본으로 할지, exit 4를 cron 감시가 실패로 볼지)는 아직 정하지 않았다.
