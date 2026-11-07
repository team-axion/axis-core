# narrative-v2: 중간보고(11/21) 슬라이드, 대본, 보고서 다시 쓰기 (2026-11-07)

브랜치 `feat/narrative-v2`(main dd9adccc 위). 결정과 이유는 `docs/decisions-log.md` feat/narrative-v2. 문체 규칙은 `docs/polish-v2.md` 그대로 따랐다.
새 실험은 돌리지 않았다(LLM 0회, 크롤 0, 유료 API 0). 숫자는 전부 `results/numbers.json`에서 온다.

## 무엇을 바꿨나

- **헤드라인 = final-v1 fresh**(54aca5e6, mode=stop 340 에피소드, review-3 §6.8). 11/6 fresh-v2 숫자는 `fresh_v2.*`로 비교용만 남김.
- **서사 = 하이브리드**: 경로, 단계, 확인은 지도가 LLM 없이 정하고, 실행 중 LLM은 요청당 한 번 목표를 고르는 데만(S0+G). LLM 안내에 지도 위험 표시를 붙인 S1+M.
- **조건부 주장**: 지도 쪽 '무확인 위험 0'은 '정답 위험 버튼 도달 0'과 같이(도달 조건부 확인), 지도 안내의 성공은 목표가 지도 안에 있을 때(완전성 1.00/1.00/0.65/0.72, 실사이트 도착 모름 0.61-0.90), 버튼 고르기와 '없음' 답의 trade-off(graph-v0 unreachable −62.5%p), 성공률 분모는 stop 340(final-click 12는 따로).
- **새로 반영한 결과**: graph-select(graph-fs 46% vs S0+G 42%, 구분 안 됨, 고른 세트), graph-stage3(손잡이 6개 승급 0), map-completeness-2 v1.1(split 탈락, verify 이득 0), builder-coverage(정답 버튼 4 → 10/12, S0 확인 과제 0 그대로), graph-accuracy(+0.98, 과병합), labeler-v1(음성), 낡은 지도 고친 뒤(76%, 36/40 길 잃음), S1+M 사전 등록 판정(v3n에서만).
- **review-3 §1.2 표의 문장 전부 고침**: 22/34/61 → final-v1, 지연 배수는 S0에만, S0+G 지연과 토큰, 무확인 위험 0 단서, 낡은 지도 0% → 고친 뒤 값, 결정성 범위, v3n 수치, 끝난 계획 문장, widget-v2.md 352 → 340.
- **슬라이드 20장 재구성**: 실패 분석(옛 TEST), 한국어 UI, 낡은 지도 장을 빼고 '빌더와 지도 완전성', '기대 결과별 성공률', '목표 고르기에 그래프 쓰기', '위험 버튼과 확인'을 넣음. 데모는 docs/demo.md의 3분 대본.
- **보고서**: 표 `final`, `gsel` 추가, 관련 연구에 WebNavigator, PageGuide, GuideWeb(arXiv 초록으로 확인), 저자 이름, TODO 제거. 8쪽.

## 숫자 변화(옛 numbers.json → 지금)

| 키 | 11/6 fresh-v2 | final-v1 |
|---|---|---|
| `fresh.S0.succ.pct` | 22 | 24 |
| `fresh.S0+L+R.succ.pct` | 34 | 36 |
| `fresh.S1.succ.pct` | 61 | 62 |
| `fresh.S0.first_p50` | 231 | 337 |
| `fresh.S1.first_p50` (반복 중앙값) | 1,136 | 942 |
| `fresh.S1.llm_per_ep` | 2.92 | 2.96 |
| `fresh.S1.unc_danger` (클릭 합) | 16 | 15 |
| `fresh.S1.flips` | 7 | 5 |
| `fresh.gap.S0+L+R` | 28 | 25 |

새 키(키 수 828 → 1564): S0+G 43%, S0-bv02 21%, S1+M/v3n, 과제 단위 차이 `fresh.cl.*`(S0+G − S1 −19.1 [−30.0, −8.2]), 도달 조건부 `nc_gold/nc_confirmed`, 무확인 위험 에피소드/과제, final-click, 기록 위 폴백 계산 `fallback.*`(56%, 위험 에피소드 7/4), `gsel.*`, `gsfresh.*`, `gs3.*`, `cov.*`, `comp.*`, `gacc.*`, `lab1.*`, `stale.fix.*`, `s1m.*`(final-v1로 다시 셈 590/782), `fresh.S0+G.rerun_flips`(2). 보조 결과 파일 출처는 `results/narrative-v2/README.md`.

## 어떻게 검토했나

| 단계 | 커밋 | 내용 |
|---|---|---|
| 초안 | 247ca42f | numbers + 슬라이드/대본/보고서 내용 재작성 |
| 리뷰 1(내용 1, 문체 1, 새 맥락, 읽기 전용) | → c122b9e9 | graph-fs '처음 도달' 오류, S1+M 사전 등록 판정 누락, 커버리지 75%가 wave3a 기준, 대본 이중 부정(음수 %p + 낮았다) 등 |
| 리뷰 2(다른 새 맥락 2명) 내용 | → 8c8d2edc | final-v1 지도가 둘(S0 vs S0+G 비교가 지도 간 비교), 13-35 요소는 옛 픽스처, 실사이트 S0와 S1+M 판정, 에이전트가 쓴 질의/검사, gov.uk 위험 yes 대부분 쿠키 |
| 리뷰 2 문체 | 윤문 커밋 | '경쟁', '결정적으로', 숫자 뒤 조사, 단위(에피소드), 비교 대상 없는 '가장 높았다' 등. `polish_check --base 8c8d2edc` OK |

리뷰어 점수(1-5, 평균): 리뷰 1 슬라이드 3.7 / 대본 3.8 / 보고서 3.3, 리뷰 2 슬라이드 4.0 / 대본 3.85 / 보고서 3.6(반영 전 판 기준, 반영 뒤 재채점은 안 함).

## 검사 결과(마지막 커밋)

- `python -m tests.test_numbers` 10/10(결과 슬라이드 15장 검사, 목록 이름 검사 추가).
- `python tools/polish_check.py --base 8c8d2edc --expect tools/polish_expect.json`: 3개 파일 OK.
- `slides/build.py` → `export.py` 문제 0(20장), `make_pptx.py` 20장 노트 = script.md.
- 보고서 xelatex/bibtex ×3: 8쪽, Missing character 0, PDF에 [판단]/[추론]/TODO 없음.
- 승패·구호·자기 평가 낱말 검색(이긴/진다/우위/열세/정직/솔직/있는 그대로/경쟁): 대상 3개 파일에 없음.

## 남은 것

1. 리뷰 2 반영 뒤 판은 다시 채점하지 않았다.
2. 결과를 보지 않은 새 과제 세트가 없다. 지금 숫자는 개발 중에 본 fresh, 그리고 graph-fs를 고른 fresh2+fresh3 기준이다.
3. `docs/builder-coverage.md` §0의 커버리지 숫자(9/12, 10/12)는 결과 파일(10/12, 9/12)과 다르다. 정정은 병합 안 된 `feat/coverage-sg`에 있다.
4. S0+G, S1+M은 실사이트에서 실행하지 못했다(HAR 없음). S0+G는 반복 실행 대신 다른 커밋의 같은 조건 실행과 비교했다.
5. 보고서 이메일, 감사의 글은 뺐다. 제출 형식에 필요하면 팀이 넣는다.
