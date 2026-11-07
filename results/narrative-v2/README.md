# narrative-v2 보조 결과 (2026-11-07)

`tools/make_numbers.py`가 읽는 파일 두 종류. 새 실행은 없다(LLM 0회, 크롤 0).

- `coverage-final-v1-S1+M.json`, `coverage-final-v1-S1+M-v3n.json`: final-v1 S1+M 기록에서 S1이 가리킨 요소가 지도에 있는 비율과
  남은 확인 없는 위험 클릭의 이유. `python -m eval.map_guard_coverage <final-v1 실행 폴더> --system S1+M`(지도는 `eval/env.py` MAP_DIRS 기본값).
  traces는 git에 없어서 감독자 작업 공간(`~/gradproject/axis-core/results/final-v1/S1+M{,-v3n}`, main 54aca5e6에서 돌린 그 실행)의 traces를 읽기만 했다.
  예전 숫자(docs/eval.md §18.1의 75%, 778개 중 586)는 wave3a 실행 기준이라 final-v1로 다시 셌다.
- `S0+G-rerun/results.json`: `feat/coverage-sg`(a60b2118)의 `results/builder-coverage/fresh/S0+G-before/results.json`을 `git show`로 그대로 복사.
  final-v1/S0+G와 같은 지도·명령·코드 경로로 다시 돌린 실행이라(`feat/coverage-sg` docs/builder-coverage.md §4.1) S0+G 재실행 흔들림을 세는 데 쓴다.
  이 브랜치에 feat/coverage-sg는 병합하지 않았다.
