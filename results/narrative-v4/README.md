# narrative-v4에서 바뀐 숫자와 문장 (기준 main 1bd1cf8e)

다시 만들기: `PYTHONPATH=. python tools/narrative_changes.py 1bd1cf8e results/narrative-v4` (LLM 0, 몇 초). 서사 요약은 `docs/narrative-v4.md`.

| 파일 | 내용 |
|---|---|
| `keys.md` | numbers.json 전체 비교(값이 바뀐 기존 키, 출처 글만 바뀐 키, 새 키 수)와, 보고서·슬라이드·대본이 **새로 인용한 키와 더 이상 인용하지 않는 키**(각 값). 슬라이드는 build.py를 그 시점 numbers.json으로 실제로 불러 F()/V()가 읽은 키까지 셈 |
| `changes.md` | 슬라이드 문자열(장 번호), 대본 문장(절 번호), 보고서 문장의 **전 → 후** 표. 숫자는 각 시점 numbers.json 값으로 채움(99줄: 보고서 39, 슬라이드 29, 대본 31) |

## 값이 바뀐 기존 키 (전부, 4개)

| 키 | 전 | 후 | 이유 |
|---|---|---|---|
| `msafe.runs` | 63 | 108 | 확인 없는 위험 클릭 합의 범위를 design-v2 1·2단계 변형과 fresh5 판정(S0, graph-fs, LMWF)까지 넓힘(`tools/make_numbers.py` map_safety) |
| `msafe.eps` | 15,396 | 25,797 | 같은 이유(행 수) |
| `msafe.distinct` | 988 | 1,307 | 같은 이유(서로 다른 split·과제·변형·모드), 글자에 천 단위 쉼표를 붙임 |
| `msafe.splits` | fresh, fresh2, fresh3, fresh4 | fresh, fresh2, fresh3, fresh4, fresh5 | 같은 이유 |

`msafe.unc`는 값 0 그대로이고 출처 글만 넓어진 범위로 바뀌었다. 사라진 키는 없다. 새 키 804개: `dv1.*` 19, `dv2.*` 360, `f5.*` 425.

## 바뀐 문장 요약 (전체는 changes.md)

- 초록: fresh5 한 번 판정(graph-fs 34%, LMWF 34%, 지도 없는 안내 33%, 구분되지 않음)과 "LMWF − graph-fs fresh4 +9.7%p [+4.0, +16.3] → fresh5 −0.3%p [−3.3, +2.3], 재현되지 않음", 확인 없는 위험 클릭 0건(실행 63 → 108개), 확인 뒤 다른 대상 요청 fresh4 5 → 0건, fresh5 1 → 0건. "실행 중 LLM은 요청당 한 번 목표 고르기에만"을 "목표를 고르거나 목록 항목을 묶는 데만"으로. fresh4 빌더 문장은 본문으로만.
- 서론 기여 (3), 시스템(확인 대상 묶기 문단), 실험 설정(fresh5, LMWF, 사용자 규칙 v3, 묶기 채점 규칙), 결과 '확인 대상 묶기와 fresh5 판정'(표 `tab:fresh5`), 안전 절(범위 fresh~fresh5, fresh5 S1/S1+M), 분석(지도가 맡는 부분, 본 세트와 새 세트, fresh5 R1), 결론, 한계(fresh5만 결과를 안 보고 씀, 작성자의 결정 기록 열람, 줄 단위 채점 안 되는 과제 5개, S1+M 지도 지정 무시, 선택 상자 값 미채점).
- 슬라이드: 4(fresh5 줄, 묶기 줄, 다른 대상 요청), 5·8·9(묶기, fresh5 세트), 12(옛 그래프 고르기 장을 한 줄로 합침), 14(새 장 확인 대상 묶기와 fresh4), 15(새 장 fresh5 판정: 성공, 비용, 지연, 옛 비용 장을 합침), 16(범위, fresh5, 서버 대조), 18(제목 '한계', fresh5 채점 빈틈, S1+M 지도), 20(계획 다시 씀, fresh5 R1).
- 대본: 1, 3, 4, 5, 6, 8, 9, 10, 12, 13, 14(새), 15(새), 16, 17, 18, 20.
