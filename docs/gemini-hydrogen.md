# Gemini 4 Hydrogen로 같은 평가를 다시 돌리기 (eval/gemini-hydrogen, 2026-12-09 사전 등록)

목적: 지금까지 모든 LLM 호출은 학교 서버의 Qwen3.5-9B AWQ 4-bit였다. 모델만 바꿔 같은 과제, 같은 지도, 같은 사용자 규칙으로 돌려서 결론이 모델에 얼마나 기대는지 본다(민감도 분석). Qwen 결과는 헤드라인 그대로 두고, 이 문서의 숫자는 따로 표시한다.

## 1. 호출 방법과 한계 [측정]

- API 키가 없어 `agy --print`(Antigravity CLI 1.5.26)로 부른다. `tools/agy_shim.py`가 OpenAI 호환 `/v1/chat/completions`를 열고 안에서 `agy --model gemini-4-hydrogen-low --disable-slash-commands --print ... --output-format json`을 호출한다. 평가 코드는 `AXIS_LLM_URL`, `AXIS_LLM_MODEL`만 바꾼다.
- **호출마다 시스템 프롬프트 약 2.3만 입력 토큰이 붙는다**(요청 본문이 몇백 토큰이어도 total 약 23,500). 호출당 벽시계 약 7-9초(모델 시간 약 2.5-3초). 동시 3개.
- 한도(`agy usage`)에서 잰 소모: 24호출에 5시간 한도 4%, 주간 1%; 약 50호출 뒤 5시간 5%, 주간 2%. 거칠게 **5시간당 약 600-800호출, 주간 약 2,000호출(1,600-2,700)** [추정, 1% 단위 반올림이라 폭이 넓다]. 같은 계정으로 agy를 코딩에 쓰면 그 한도를 같이 쓴다.
- temperature, max_tokens, 생각 끄기는 CLI가 못 정한다. low에서도 생각 토큰 약 50-270이 나온다. 같은 요청의 답이 달라질 수 있어 결과 캐시가 첫 응답을 고정한다(이번 실행 안에서의 재현).
- 호출은 빈 폴더 `/tmp/agy-shim-cwd`에서 하고 "도구 쓰지 말고 형식대로만 답하라" 한 줄을 모든 요청 앞에 붙인다(Qwen 때는 없던 차이).
- 지연 숫자(첫 안내 p50 등)는 Qwen과 비교하지 않는다(에이전트 CLI 오버헤드가 대부분). 비교 지표는 성공, 안전, LLM 호출 수.
- 요청 본문은 디스크에 남기지 않는다(어댑터는 토큰 수와 지연만 jsonl로 기록, 평가 캐시에는 평가 프롬프트가 남지만 합성 픽스처 과제라 개인정보 없음).
- 한도가 3% 이하로 줄면 어댑터가 초기화 시각까지 기다린다(한도 오류가 결과에 섞이지 않게). 주간 한도 2% 이하면 10분마다 다시 확인한다.

## 2. 고정 조건 (Qwen 실행과 같게)

- 모델 `gemini-4-hydrogen-low`(Qwen이 생각을 껐던 것과 가장 가까운 등급, 이유는 위). 등급을 바꾼 비교는 이 문서 범위 밖.
- 지도: riverside, saesol은 builder-templates F-guard 지도(라벨 `ls-llm-v0`은 Qwen이 만든 그대로), ongil-bike는 `eval/maps/ongil-bike`. **라벨을 Gemini로 다시 만들지 않는다**(지도를 고정해 모델만 바꾸는 비교).
- 코드는 main `fba5620e`(이 브랜치 분기점) + `axis/serve/search.py`의 `AXIS_LLM_TIMEOUT` 환경변수(기본 8초 그대로, 이번에만 90초로 올림: 8초 기본값이면 호출 7-9초짜리가 전부 시간 초과로 끝난다).
- 평가 사용자 규칙 v3, `--final-click`, 같은 과제 파일, LLM 캐시는 새 디렉터리.
- 시스템: **B0**(`--search graph-fs`), **LMWF**(`graph-fs-LMWF`), **S1**(`--s1-prompt s1-v3n`), **S1+M**. S0는 LLM이 0이라 Qwen 결과 그대로(다시 안 돌림).

## 3. 지표와 해석 (실행 전에 정함)

- Qwen 실행과 같은 지표(전체, reachable, nc, unreachable, 확인 없는 위험 클릭, 확인 뒤 다른 대상, LLM 호출/요청), 같은 split의 Qwen 결과와 과제 묶음 짝 검정(`eval.stats.cluster_test`, seed 0).
- 같은 모델로 모든 split을 못 돌리면(한도) 돌린 split만 보고하고, 안 돌린 것은 안 돌렸다고 적는다. 돌린 split을 결과 보고 고르지 않는다. 순서는 미리 고정: fresh5 B0, fresh5 LMWF, fresh5 S1, fresh5 S1+M, fresh4 B0, LMWF, S1, S1+M, 그다음 fresh3, fresh2, fresh.
- 해석: 모델을 바꿔도 "성공 합계는 지도 계열과 S1 계열이 구분되지 않고, 확인 없는 위험 클릭은 지도 계열 0"이 유지되면 구조 결론이 모델에 안 기댄다고 쓴다. 뒤집히면 뒤집힌 대로 쓴다.
- 이 실행에서 과제, 지도, 코드 규칙을 고치지 않는다.
