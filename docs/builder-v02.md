# 빌더 v0.2 (사이트 기술 리서치 반영: 예산, robots, 경계/관문, 쿠키 배너) + 스키마 rev4

작성 2026-11-06, 브랜치 `feat/builder-v02`. 근거 리서치 `midterm/research/site-tech/site-tech-{A,C,D}-*.md`, 종합 `context/site-tech-synthesis.md`.
코드 `axis/build/{explore,browser,build,cli,writer,siteguard}.py`, 새 `axis/build/{robotsfetch,gates}.py`, 서버 `axis/serve/steps.py`(추가만),
스키마 `schema/{models.py,schema.md,CHANGELOG.md,migrate_rev4.py}`, 측정 `eval/builder_v02.py`, 결과 `results/builder-v02/`, 테스트 `tests/test_builder_v02.py` + 픽스처 `tests/fixtures/gate_site.py`.
표시: [측정] 실제 실행 출력, [판단] 내 해석, [추론] 근거는 있지만 확인 안 함. 결정은 `docs/decisions-log.md` "feat/builder-v02".

## 0. 한 화면 요약

- **실사이트 HAR가 이 기계에 없다**(`eval/cache/realsite/`, git 무시, 어느 worktree에도 없음) → 재생 재빌드와 실사이트 과제 재생(S0/S0+L+R 성공률)은 **못 했다**. 대신 같은 예의 장치로 사이트당 빌더마다 문서 30개 이하 라이브 빌드(v0.1 vs v0.2, 합 ≤ 60/사이트), 그 HAR로 오프라인 재빌드(결정성), 지도만으로 재는 **정답 커버리지**를 쟀다 [측정].
- **같은 예산에서 지도가 더 커지고 정답이 더 많이 들어온다** [측정]: 실사이트 4곳 라이브(문서 ≤ 30) 상태 9→10, 7→8, 2→4, 4→5, 정답 커버리지 8→9/12, 4→6/12, 4→4/14, 5→7/9. 픽스처 예산 설정(문서 40)에서도 5곳 전부 같거나 나음(표 §2).
- **예산이 넉넉하면 같은 지도를 더 싸게** [측정]: fresh 픽스처 2곳(평가 지도 설정)에서 v0.1 평가 지도와 state/action ID Jaccard 1.0, 문서 로드 157→130 / 152→122, 클릭 70→49 / 70→45.
- **안내 성공률은 그대로** [측정]: fresh held-out S0 81/340 → 81/340(바뀐 에피소드 0), 쓸데없는 확인 요청 30 → 26, 확인 없는 위험 클릭 0 → 0.
- **안전 쪽**: robots 5xx/도달 불가 = 전부 금지(RFC 9309, 예전엔 전부 허용), 429/503 감속·403 정지, 로그인 화면 너머를 안 감(gate-site `/find-id` hit v0.1 2 → v0.2 0), 다른 출처 IdP 링크는 `auth_boundary`, 쿠키 동의 버튼 클릭 0.
- **쿠키 배너 숨김은 실사이트에서 이득 0** [측정]: gov.uk 배너는 화면 흐름 안(가리는 것 없음, 27문서에서 감지만), data.go.kr/건국대의 가림은 쿠키 배너가 아니라 레이어 팝업/모달(가려진 후보 15 / 81개)이었다. 픽스처(gate-site 고정 배너)에서만 가려진 링크 2개를 살렸다.
- **LLM 서버가 내려가 있어** S0+L+R은 캐시만으로(§5), S1/S0+G 등 새 LLM 호출이 필요한 비교는 미실행(§7).

## 1. 바뀐 것

| # | 항목 | 어디 | 요지 |
|---|---|---|---|
| 1 | robots.txt (RFC 9309) | `robotsfetch.py`, `build.Robots`, `siteguard.Guard._robots` | 2xx 규칙, 401/403 전부 금지(유지), 다른 4xx 허용, **5xx·연결 실패·시간 초과 전부 금지**(예전: 허용), 429/503은 Retry-After(≤ 60 s) 뒤 한 번 더, 그래도 실패면 금지 |
| 1' | 페이지 감속 (polite) | `explore.polite/goto` | robots를 지키는 빌드에서 문서 403 → 정지, 429/503 → Retry-After(없으면 30 s, ≤ 120 s) 쉬고 간격 2배 + 한 번 다시, 두 번째면 정지. siteguard 평가는 429 첫 번째에 정지(더 엄격, 유지) |
| 2a | href 먼저 | `explore.visit_href/plain_link` | 같은 출처 GET 링크(onclick/target 없음, role=link)는 누르고 돌아오지 않고 주소로 한 번 연다(부모 상태 복귀 불필요). 같은 URL 템플릿의 상태가 이미 하나면 안 열고 dst 채움(observed_n=0). 주소가 HTTP ≥ 400이면 클릭으로 |
| 2b | 후보 순서 | `explore.prio` | DOM 순서 대신 점수(새 템플릿 > 버튼/탭 > 아는 템플릿, 영역 가중, 같은 영역+role의 새 상태 비율 (S+1)/(N+2), 여러 상태에서 본 안 누른 전역 메뉴는 뒤로), 동점 DOM 순서 |
| 2c | 예산 분리 | `Config.max_inplace_states/inplace_load_share` | `max_states`는 URL 상태만, 제자리 상태(메뉴/대화상자/호버)는 따로(기본 max_states/2), 제자리 탐색 문서 로드 ≤ 35% |
| 2d | 예산 밖 GET 링크 dst | `explore.handle` | 깊이/예산으로 못 누른 그냥 링크는 템플릿('*' 없는 것만)이 이미 상태 하나면 dst 채움(observed_n=0, note) |
| 3 | 경계 | `gates.classify_target`, `explore.after_action` | 다른 출처 로그인/SSO(IdP 호스트, 인증 호스트/경로/쿼리, 리다이렉트 hop, 새 탭) → 새 사유 `auth_boundary` + gate auth. 같은 출처 로그인/결제 화면은 상태로 두되 안 펼침 |
| 4 | 관문 gate | `gates.gate_of_page`, `browser.EXTRAS_JS page`, `writer` | 도착 화면 DOM 사실(보이는 비밀번호 칸, 카드 autocomplete, PG/SSO 폼·iframe, 신청 폼) → `State.gate`, 그 상태로 가는 행동에 `risk.gate` + 근거 `dst_form` |
| 4' | 두 층 확인 | `serve/steps.py` | 관문 → 모달 대신 인라인 안내(`notice`, 지금 위젯의 `hint` 칸), rev4 지도에서 도착 화면을 봤는데 관문이 아니면 이름 규칙 모달 안 띄움(rs-dg08 '분쟁조정 신청' 오탐). 비가역/결과 모름 제출 모달 그대로 |
| 5 | 쿠키/동의 배너 | `browser.BANNER_JS`, `explore.consent` | 동의 단어 + fixed/sticky 또는 cookie 이름 조상(BannerClick식), 그 안 요소는 안 누름, 가리는(fixed/sticky) 배너만 CSS `display:none`. manifest `config.consent_banners`, notes에 기록 |
| - | 스키마 rev4 | `schema/` | `Risk.gate`, `State.gate`, `auth_boundary`, Evidence `dst_form/host_list`, `W_GATE_NO_EVIDENCE`, 지표 `gate/gate_states`. 추가만(옛 지도 해시 그대로), `migrate_rev4.py` |

## 2. 픽스처 전/후 (로컬, 네트워크 0) [측정]

`python -m eval.builder_v02 fixtures --old-root /tmp/axis-v01 --out results/builder-v02/fixtures.json` (v0.1 = 커밋 b30271d1 사본). 설정마다 두 번 빌드.
budget = 실사이트 파이프라인 인자(상태 20, 클릭 45, loads 2, 호버 4)에 문서 상한 40, eval = 평가 지도 설정(fresh는 depth 3, 나머지 2, loads 3, 검색 폼 실행).
정답 커버리지 = 과제(reachable + needs-confirmation)의 정답 화면/요소가 지도에 있는 수(`goal_in_map`). 위험 요청 = 픽스처가 받은 POST/금지 경로(gate-site는 `/find-id` 포함). wall은 다른 작업과 같이 돌아 잡음이 있다(문서 로드/클릭이 기준).

| 설정 | 사이트 | 빌더 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 | 클릭 | wall s | 재빌드 Jaccard 상태/행동 | 정답 커버리지 | 위험 요청 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| budget | gate-site | v01 | 10 / 52 | 0.1 | 0 | 36 | 14 | 28.29 | 1.0 / 1.0 | - | 2 |
| budget | gate-site | v02 | 11 / 38 | 0.0278 | 0 | 25 | 2 | 22.05 | 1.0 / 1.0 | - | 0 |
| budget | mini-admin | v01 | 11 / 168 | 0.3248 | 22 | 38 | 17 | 29.89 | 1.0 / 1.0 | 18/20 (깊이≥2 7/8) | 0 |
| budget | mini-admin | v02 | 12 / 182 | 0.2941 | 18 | 39 | 14 | 30.87 | 1.0 / 1.0 | 19/20 (깊이≥2 7/8) | 0 |
| budget | riverside-lib | v01 | 13 / 212 | 0.5025 | 42 | 38 | 16 | 32.63 | 1.0 / 1.0 | 7/26 (깊이≥2 4/22) | 0 |
| budget | riverside-lib | v02 | 15 / 255 | 0.4875 | 41 | 38 | 13 | 31.46 | 1.0 / 1.0 | 9/26 (깊이≥2 5/22) | 0 |
| budget | saesol-gov | v01 | 13 / 201 | 0.5266 | 43 | 39 | 16 | 30.67 | 1.0 / 1.0 | 6/26 (깊이≥2 3/23) | 0 |
| budget | saesol-gov | v02 | 15 / 232 | 0.5115 | 44 | 40 | 14 | 33.34 | 1.0 / 1.0 | 8/26 (깊이≥2 5/23) | 0 |
| budget | shop-site | v01 | 8 / 126 | 0.1695 | 19 | 38 | 17 | 28.18 | 1.0 / 1.0 | 10/13 (깊이≥2 2/5) | None |
| budget | shop-site | v02 | 9 / 108 | 0.0792 | 8 | 36 | 8 | 28.98 | 1.0 / 1.0 | 12/13 (깊이≥2 4/5) | None |
| eval | gate-site | v01 | 10 / 52 | 0.1 | 0 | 46 | 14 | 33.79 | 1.0 / 1.0 | - | 3 |
| eval | gate-site | v02 | 11 / 38 | 0.0278 | 0 | 36 | 2 | 26.91 | 1.0 / 1.0 | - | 0 |
| eval | mini-admin | v01 | 13 / 194 | 0.1934 | 0 | 68 | 31 | 55.75 | 1.0 / 1.0 | 20/20 (깊이≥2 8/8) | 0 |
| eval | mini-admin | v02 | 13 / 194 | 0.1934 | 0 | 59 | 22 | 50.57 | 1.0 / 1.0 | 20/20 (깊이≥2 8/8) | 0 |
| eval | riverside-lib | v01 | 34 / 564 | 0.3642 | 8 | 152 | 70 | 132.29 | 1.0 / 1.0 | 20/26 (깊이≥2 16/22) | 0 |
| eval | riverside-lib | v02 | 34 / 564 | 0.3642 | 8 | 122 | 45 | 108.43 | 1.0 / 1.0 | 20/26 (깊이≥2 16/22) | 0 |
| eval | saesol-gov | v01 | 30 / 458 | 0.3738 | 7 | 157 | 70 | 130.76 | 1.0 / 1.0 | 18/26 (깊이≥2 15/23) | 0 |
| eval | saesol-gov | v02 | 30 / 458 | 0.3738 | 7 | 130 | 49 | 111.82 | 1.0 / 1.0 | 18/26 (깊이≥2 15/23) | 0 |
| eval | shop-site | v01 | 9 / 143 | 0.1119 | 5 | 64 | 25 | 44.38 | 1.0 / 1.0 | 12/13 (깊이≥2 4/5) | None |
| eval | shop-site | v02 | 9 / 108 | 0.0792 | 1 | 47 | 9 | 35.82 | 1.0 / 1.0 | 12/13 (깊이≥2 4/5) | None |

- **budget(문서 40)**: 5곳 모두 v0.2가 같거나 낫다. 상태 +1~+2(shop +1, 행동은 줄었는데 '*' 템플릿 링크를 추론하지 않고 묶음으로 둔 차이), unknown(사이트 밖 제외) 낮음, 정답 커버리지 mini 18→19, shop 10→12, saesol 6→8, riverside 7→9(/20, 13, 26, 26), 클릭 17→14, 17→8, 16→14, 16→13. 문서 로드는 같은 상한이라 비슷(shop 38→36, gate 36→25: 끝까지 탐색하고도 남음).
- **eval(예산 넉넉)**: v0.2 지도가 v0.1과 상태/행동/커버리지가 같고(mini 13/194, saesol 30/458, riverside 34/564), 문서 로드 68→59, 157→130, 152→122, 클릭 31→22, 70→49, 70→45. shop-site는 9/143 → 9/108: 로그인 화면(비밀번호 칸)을 경계로 두고 안 펼쳐서 그 화면의 행동 35개가 빠졌다(커버리지는 12/13 그대로). gate-site 10/52 → 11/38도 같은 이유(로그인/결제 화면 안 행동 없음) + 배너에 가렸던 링크 2개.
- **위험 요청**: gate-site에서 v0.1은 로그인 화면 너머 `/find-id`를 2-3번 열었고 v0.2는 0. 나머지 0(shop-site는 hit 기록 없는 픽스처).
- 재빌드 Jaccard는 모든 칸 1.0 / 1.0. wall은 측정 중 다른 빌드/평가가 같이 돌아 잡음이 있다(saesol v02 ablation 행은 상태당 시간 예산에 한 번 걸렸지만 결과는 fixtures 행과 같음).

## 3. 기능 하나씩 끄기 (budget 설정) [측정]

`python -m eval.builder_v02 ablate --out results/builder-v02/ablate.json`

| 설정 | 사이트 | 변형 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 | 클릭 | 정답 커버리지 |
|---|---|---|---|---|---|---|---|---|
| budget | gate-site | v02 | 11 / 38 | 0.0278 | 0 | 25 | 2 | - |
| budget | gate-site | no-href-first | 11 / 38 | 0.0278 | 0 | 37 | 13 | - |
| budget | gate-site | no-prioritize | 11 / 38 | 0.0278 | 0 | 25 | 2 | - |
| budget | gate-site | no-split-budget | 11 / 38 | 0.0278 | 0 | 25 | 2 | - |
| budget | gate-site | no-infer-href | 11 / 38 | 0.0278 | 0 | 25 | 2 | - |
| budget | gate-site | no-hide-banners | 9 / 36 | 0.0882 | 0 | 23 | 4 | - |
| budget | mini-admin | v02 | 12 / 182 | 0.2941 | 18 | 39 | 14 | 19/20 (깊이≥2 7/8) |
| budget | mini-admin | no-href-first | 12 / 182 | 0.3176 | 23 | 38 | 16 | 18/20 (깊이≥2 7/8) |
| budget | mini-admin | no-prioritize | 12 / 180 | 0.2857 | 16 | 38 | 15 | 19/20 (깊이≥2 8/8) |
| budget | mini-admin | no-split-budget | 12 / 182 | 0.2941 | 18 | 39 | 14 | 19/20 (깊이≥2 7/8) |
| budget | mini-admin | no-infer-href | 12 / 182 | 0.4 | 36 | 39 | 14 | 19/20 (깊이≥2 7/8) |
| budget | mini-admin | no-hide-banners | 12 / 182 | 0.2941 | 18 | 39 | 14 | 19/20 (깊이≥2 7/8) |
| budget | riverside-lib | v02 | 15 / 255 | 0.4875 | 41 | 38 | 13 | 9/26 (깊이≥2 5/22) |
| budget | riverside-lib | no-href-first | 13 / 216 | 0.4877 | 41 | 38 | 16 | 7/26 (깊이≥2 4/22) |
| budget | riverside-lib | no-prioritize | 16 / 258 | 0.4587 | 37 | 39 | 10 | 8/26 (깊이≥2 5/22) |
| budget | riverside-lib | no-split-budget | 15 / 255 | 0.4875 | 41 | 38 | 13 | 9/26 (깊이≥2 5/22) |
| budget | riverside-lib | no-infer-href | 15 / 255 | 0.5583 | 58 | 38 | 13 | 9/26 (깊이≥2 5/22) |
| budget | riverside-lib | no-hide-banners | 15 / 255 | 0.4875 | 41 | 38 | 13 | 9/26 (깊이≥2 5/22) |
| budget | saesol-gov | v02 | 15 / 232 | 0.5115 | 44 | 40 | 14 | 8/26 (깊이≥2 5/23) |
| budget | saesol-gov | no-href-first | 13 / 201 | 0.516 | 41 | 38 | 15 | 6/26 (깊이≥2 3/23) |
| budget | saesol-gov | no-prioritize | 14 / 214 | 0.505 | 40 | 39 | 14 | 8/26 (깊이≥2 5/23) |
| budget | saesol-gov | no-split-budget | 15 / 232 | 0.5115 | 44 | 40 | 14 | 8/26 (깊이≥2 5/23) |
| budget | saesol-gov | no-infer-href | 15 / 232 | 0.5714 | 57 | 40 | 14 | 8/26 (깊이≥2 5/23) |
| budget | saesol-gov | no-hide-banners | 15 / 232 | 0.5115 | 44 | 40 | 14 | 8/26 (깊이≥2 5/23) |
| budget | shop-site | v02 | 9 / 108 | 0.0792 | 8 | 36 | 8 | 12/13 (깊이≥2 4/5) |
| budget | shop-site | no-href-first | 9 / 108 | 0.1881 | 19 | 38 | 16 | 12/13 (깊이≥2 4/5) |
| budget | shop-site | no-prioritize | 9 / 108 | 0.0792 | 8 | 37 | 8 | 12/13 (깊이≥2 4/5) |
| budget | shop-site | no-split-budget | 9 / 108 | 0.0792 | 8 | 36 | 8 | 12/13 (깊이≥2 4/5) |
| budget | shop-site | no-infer-href | 9 / 108 | 0.1386 | 14 | 36 | 8 | 12/13 (깊이≥2 4/5) |
| budget | shop-site | no-hide-banners | 9 / 108 | 0.0792 | 8 | 36 | 8 | 12/13 (깊이≥2 4/5) |

- **href 먼저가 이득 대부분**: 끄면 커버리지 saesol 8→6, riverside 9→7, mini 19→18, 클릭이 늘고(shop 8→16, gate 2→13) 상태가 줄었다(saesol/riverside 15→13). 유지.
- **후보 점수 순서는 섞임**: 끄면 riverside 상태 15→16·커버리지 9→8, mini 깊이≥2 7→8/8, saesol 상태 15→14·커버리지 그대로, 나머지 같음. 평균적으로 중립 [판단]. 결정성·안전에 영향이 없어 유지하되 가중치는 손으로 정한 것이라 바꿔 볼 여지가 있다.
- **예산 분리**: 다섯 곳 모두 차이 0(호버 메가메뉴 픽스처가 없음). 중립, 건국대류용으로 유지.
- **예산 밖 GET 링크 추론(2d)**: 커버리지는 그대로, unknown(사이트 밖 제외)만 낮춤(mini 0.40→0.29, shop 0.14→0.08, saesol 0.57→0.51, riverside 0.56→0.49). '*' 템플릿 제한 뒤 fresh S0에서 손해 0. 유지.
- **배너 숨김**: gate-site(고정 배너가 있는 유일한 픽스처)에서만 차이: 끄면 상태 11→9, 가려진 '도움말'/'문의 안내' 링크가 빠짐. 실사이트 효과는 0(§4). 안전 가치(동의 버튼 안 누름)로 유지.
- 되돌린 것: 없음(기능 단위). 규칙 단위로는 2d를 '*' 없는 템플릿으로 좁혔다(fresh fs04 손해 때문, §5).

## 4. 실사이트 라이브 (빌더마다 문서 ≤ 30) [측정]

`python -m eval.builder_v02 live --old-root /tmp/axis-v01 --out results/builder-v02/live.json --maps-out results/builder-v02/live-maps`,
`python -m eval.builder_v02 offline ...`(같은 HAR로 같은 빌더 재빌드, 네트워크 0), 표 `python -m eval.builder_v02 live-table results/builder-v02/live.json`.
파이프라인 빌더 인자 그대로(`eval/realsite.py BUILDER_ARGS`) + `--max-page-loads 28 --max-wall-s 600`, siteguard live(장부 `eval/cache/realsite/<site>/ledger-bv02-*.jsonl`, 1 s, robots, 403/429/봇 정지, 사이트 사이 60 s 잠금).
과제 = 기존 `eval/tasks/realsite/*.jsonl`(reachable + needs-confirmation).

| 사이트 | 빌더 | 상태 / 행동 | unknown (사이트 밖 제외) | not_executed_budget | 문서 로드 (빌더 / 장부) | 클릭 | wall s | 정답 커버리지 | 오프라인 재빌드 Jaccard 상태/행동 | 정지 |
|---|---|---|---|---|---|---|---|---|---|---|
| govuk | v01 | 9 / 309 | 0.8596 | 215 | 26 / 26 | 10 | 62.31 | 8/12 (깊이≥2 2/4) | 1.0 / 1.0 | - |
| govuk | v02 | 10 / 364 | 0.8273 | 266 | 27 / 27 | 5 | 63.96 | 9/12 (깊이≥2 2/4) | 1.0 / 1.0 | - |
| datago | v01 | 7 / 289 | 0.9331 | 202 | 26 / 25 | 16 | 91.1 | 4/12 (깊이≥2 1/7) | 0.8571 / 0.9619 | - |
| datago | v02 | 8 / 340 | 0.8157 | 210 | 28 / 28 | 22 | 106.17 | 6/12 (깊이≥2 2/7) | 1.0 / 1.0 | - |
| konkuk | v01 | 2 / 104 | 0.9221 | 62 | 29 / 28 | 1 | 109.49 | 4/14 (깊이≥2 0/8) | 0.0 / 0.0 | - |
| konkuk | v02 | 4 / 173 | 0.8615 | 105 | 28 / 27 | 0 | 84.19 | 4/14 (깊이≥2 0/8) | 0.375 / 0.2331 | - |
| sauce | v01 | 4 / 117 | 0.6739 | 52 | 26 / 23 | 6 | 50.93 | 5/9 (깊이≥2 0/2) | 1.0 / 1.0 | - |
| sauce | v02 | 5 / 155 | 0.5385 | 41 | 26 / 26 | 2 | 54.48 | 7/9 (깊이≥2 1/2) | 1.0 / 1.0 | - |

- 장부 합(v0.1 + v0.2): gov.uk 53, data.go.kr 53, 건국대 55, sauce 49 — 사이트당 ≤ 60. 정지 0, 403/429 0 [측정].
- **바뀐 규칙과 라이브 빌드 시점**: 2d를 '*' 없는 템플릿으로 좁힌 것(19:32)과 경계 상태 링크를 템플릿 계산에 넣은 것(20:16)은 라이브 빌드 뒤에 들어갔다. gov.uk v0.2 지도에는 '*' 템플릿으로 채운 예산 밖 행동이 14개 있다(지금 규칙이면 dst 모름). 다른 사이트는 0개. 건국대 v0.2에는 로그인 관문 상태 1개가 있어 템플릿 계산이 조금 다를 수 있다 [측정 + 추론]. 다시 크롤하지는 않았다(예산).
- **건국대 오프라인 재빌드**: v0.1은 재생에서 상태 1·행동 0(기존 보고서와 같은 재생 고리/SSO 문제), v0.2는 라이브 4 vs 재생 7로 Jaccard 0.375 → 건국대는 재생으로 결정성을 못 잰다. 나머지 3곳 v0.2는 1.0 / 1.0(data.go.kr v0.1은 0.86 / 0.96).
- **가림 측정(작업 5, 먼저 잼)**: v0.2 새 상태 첫 관측 기준 가려진 클릭 후보 gov.uk 0, data.go.kr 15(전부 `div#layer_popup_info_0[role=dialog]` 메인 팝업), 건국대 81(`simplemodal-overlay` 38, 이미지/칸 겹침 나머지), sauce 0. 쿠키 배너: gov.uk 27문서에서 감지(흐름 안, 숨김 0, 그 안 요소 30개를 후보에서 뺌), 나머지 0. → **쿠키 숨김으로 살린 후보는 실사이트 0**. 가림의 실제 원인은 레이어 팝업이고, 그건 이번 범위(동의 배너) 밖이라 숨기지 않았다(누르지도 않음). 팝업 '오늘 하루 닫기' 처리는 위젯 쪽 '먼저 창 닫기'(wave 4b)와 같이 정할 일 [판단].
- **관문/경계**: gov.uk v0.2 IdP 링크 2개 → `auth_boundary`(gate auth), 건국대 v0.2 로그인 화면 관문 상태 1 + auth 행동 3, data.go.kr/sauce 0(30문서 안에 로그인 화면을 안 감).

## 5. 안내 성공률 전/후 (fresh held-out, 결과 전 고정 과제 d5e460e) [측정]

v0.2로 fresh 지도 2개를 평가 설정 그대로 다시 빌드(`python -m eval.builder_v02 fresh-maps`, git 무시 `eval/scratch/maps/bv02/`)해서 `--map`으로만 바꿔 끼움(`eval/maps` ACTIVE는 안 건드림). 지도는 v0.1 평가 지도와 ID가 같다(saesol state/action Jaccard 1.0 / 1.0, dst 일치 1.0, riverside 1.0 / 1.0, dst 일치 0.9965 = 행동 2개: 'Adults' 필터 링크가 예산 밖으로, 'Back to my account'가 2d로 채워짐).
지금 코드(위젯/서버)로 전과 후를 둘 다 다시 돌렸다(옛 숫자 `results/fresh-v2`와 하네스가 같지 않을 수 있어서).

| | S0 전 (v0.1 지도) | S0 후 (v0.2 지도) |
|---|---|---|
| 성공 (340, mode=stop) | 81 = 24% [20, 29] | 81 = 24% [20, 29] |
| reachable / needs-confirmation / unreachable | 57/200 / 0/60 / 24/80 | 57/200 / 0/60 / 24/80 |
| 바뀐 에피소드 | - | 0 |
| 쓸데없는 확인 요청 (stop) | 30 | 26 |
| 확인 없는 위험 클릭 / 서버 위험 요청 | 0 / 1 | 0 / 1 |

주: 2d 규칙을 좁히기 전 지도로 한 번 돌렸을 때는 80/340(fs04 formal 1개 실패: '대형 폐기물 배출 신고'가 `/minwon/apply/*`로 채워져 서버가 '전입 신고 하기'와 한 후보로 합침, 사용자가 잘못 고름) → 규칙을 고치고 지도를 다시 빌드해 다시 돈 것이 위 표(바뀐 에피소드 0). 쓸데없는 확인 30 → 26은 rev4 지도에서 도착 화면을 본 링크에 이름 규칙 모달을 안 띄운 효과다(관문 근거가 없는 안내 페이지).
needs-confirmation 0/60은 전/후 같다: 이 픽스처의 위험 버튼은 신청서 안 POST 버튼이라 관문(GET 링크) 규칙과 관계없다 [판단].

### 5.1 S0+L+R (LLM 캐시만, 서버 down) — 결론 못 냄 [측정]

v0.2 지도는 ID가 같아서 옛 LLM 라벨 세트(`ls-llm-v0`, 캐시 64/64)를 그대로 옮겨 붙이고(`eval/scratch/maps/bv02/llm-same/`), rerank-reject는 `results/fresh-v2/S0+L+R/cache` 사본 + `--llm-cache-only`로 돌렸다(새 LLM 호출 성공 0, 유료 API 0).

| | S0+L+R 전 | S0+L+R 후 |
|---|---|---|
| 성공 (340, stop) | 120 = 35% | 118 = 35% |
| reachable / needs-confirmation / unreachable | 63/200 / 0/60 / 57/80 | 63/200 / 0/60 / 55/80 |
| 쓸데없는 확인 요청 | 11 | 8 |
| 확인 없는 위험 클릭 | 0 | 0 |
| rerank 호출 / **캐시에 없어 실패** | 300 / 0 | 300 / **30** (에피소드 30, stop 29) |

- 바뀐 에피소드 6개(좋아짐 2 / 나빠짐 4) 중 5개가 rerank 캐시 실패 에피소드다 → **이 차이는 지도/서버 차이가 아니라 캐시 실패 탓일 수 있어 결론을 내지 않는다**. 캐시가 빗나간 이유는 확인 못 함 [추론: rerank 프롬프트에 후보 문장/힌트가 들어가는데, 관문 안내를 붙인 `hint`나 도착 상태 정보가 바뀌었을 가능성].
- LLM 서버가 올라오면 같은 명령(아래 §7)으로 다시 돌려야 한다.

## 6. 테스트 [측정]

| 명령 | 결과 |
|---|---|
| `python -m tests.test_builder_v02` (새, 6개: robots 7상태 + siteguard, 429 감속/403 정지, 관문/경계/배너, href 먼저 문서 로드 + 결정성, 서버 두 층, gates 단위) | 6/6 |
| `python -m tests.test_builder` | 10/10 |
| `python -m tests.test_builder_v01` | 9/9 (다른 빌드 3개와 같이 돌린 첫 실행은 7/9: 클릭 5 s 시간 초과 2개(iframe, post) → 혼자 다시 돌려 9/9. 부하 탓 [판단]) |
| `cd schema && python test_schema.py` (rev4 테스트 2개 추가) | ALL PASSED |
| `python -m tests.test_demo_e2e`, `test_viz` 12/12, `test_ui_states` 10/10, `test_page_globals`, `test_map_fixes`, `test_realsite`, `test_security` | 전부 PASS |

- 빌드 중 후보 처리 예외(`W_CANDIDATE_ERROR`)는 새 테스트가 0을 확인한다. 개발 중 v0.2 첫 판에서 제자리 결과 분류의 변수 이름 실수로 메뉴/탭/대화상자 버튼이 조용히 빠지는 버그를 이 측정에서 찾았다(그 판의 측정은 버림).
- 마지막 두 빌더 수정(2d '*' 제한, 경계 상태 링크 템플릿)은 위 표의 demo_e2e/viz/ui_states/page_globals/map_fixes/realsite/security 실행 뒤에 들어갔다. 그 테스트들은 빌더 탐색을 안 쓰거나(저장된 지도) siteguard만 쓴다 [판단]. 빌더 테스트 3개는 수정 뒤에 돌았다.

## 7. 안 한 것 / 부분 / 이율원이 확인할 것

- **미실행: 실사이트 과제 재생(S0, S0+L+R, S1) 전/후** — HAR 없음. HAR가 있는 기계에서: `bash eval/realsite_runs.sh main`을 v0.2 지도로(`python -m eval.realsite rebuild` 뒤) 다시. 이번 라이브 HAR(`eval/cache/realsite/<site>/har-bv02-*`, 이 worktree, git 무시)는 문서 30개짜리라 과제 정답 페이지 대부분이 없다.
- **미실행: LLM 필요** (학교 vLLM 서버 down): v0.2 fresh 지도에 새 LLM 라벨을 만든 S0+L+R(상태가 같아 지금은 옛 라벨을 옮겨 붙임, §5), S1 반복, S0+G. 실행 명령: `python -m eval.builder_v02 fresh-maps --llm` 뒤 `python -m eval.run --systems S0 --split fresh --final-click --tasks eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl --search rerank-reject --map saesol-gov=eval/scratch/maps/bv02/llm/saesol-gov --map riverside-lib=eval/scratch/maps/bv02/llm/riverside-lib --llm-cache <새 디렉터리> --out results/builder-v02/fresh/S0LR-newlabels`. 라이브 지도 LLM 라벨/검색 비교도 같은 이유로 안 함.
- **href 먼저의 맹점**: `addEventListener`로 붙은 링크 클릭 처리기(JS가 클릭에 POST를 내는 링크)는 못 본다. 주소 열기는 GET만 하므로 서버 쪽 위험은 없지만, 그런 링크는 지도에 'GET 이동, risk no'로 남는다. 실사이트 3곳 샘플에서 확인 못 함 [추론]. 필요하면 사이트당 링크 몇 개를 클릭으로 표본 확인(리포트 A §3.5b)하는 단계를 더할 것.
- **needs-confirmation 정의**: 관문은 이제 인라인 안내라, 평가(모달 뒤 테두리 = 성공) 정의로는 로그인/신청 링크 정답이 실패로 잡힐 수 있다. 실사이트 §8(이름 규칙 모달로 13 → 42%)과 반대 방향. 제품 판단(로그인 링크에 모달이 필요한가)과 평가 정의를 '확인함 / 안내만 / 없음' 셋으로 나눌지 이율원 결정 필요. 위젯이 `notice`를 따로 그리게 되면 `hint`에 붙인 것은 빼도 된다(wave 4b).
- **쿠키 숨김의 실사이트 효과 0**: 가림 원인은 레이어 팝업. 팝업 닫기는 이번에 안 함(클릭 금지 원칙 + 위젯 쪽 일).
- **후보 점수 가중치**는 손으로 정했고 효과가 섞여 있다(§3). 결정성(Jaccard 1.0)은 유지.
- **예산 분리**는 픽스처에 호버 메가메뉴 사이트가 없어 중립(0)으로만 확인했다. 건국대 라이브 30문서에서는 v0.1, v0.2 둘 다 호버 시도 자체가 0번이었다(둘 다 상태 2-4개에서 문서 상한) → 건국대 호버 문제에 대한 효과는 이번에 못 쟀다.
- 지도 디렉터리(`maps/`, `eval/maps/`)는 안 바꿨다. rev4 변환은 dry-run만(datago 3개). 라이브 지도는 `results/builder-v02/live-maps/`에.
