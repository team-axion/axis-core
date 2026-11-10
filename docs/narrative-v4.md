# narrative-v4: design-v2 2단계와 fresh5 판정을 보고서, 슬라이드, 대본에 넣기 (2026-11-10)

브랜치 `feat/narrative-v4`(main 1bd1cf8e 위). 결정과 이유는 `docs/decisions-log.md` feat/narrative-v4. 문체 규칙은 `docs/polish-v2.md` 그대로 따랐다.
새 실험은 돌리지 않았다(LLM 0회, 크롤 0, 유료 API 0, vLLM은 켜고 끄지 않음). 숫자는 전부 `results/numbers.json`에서 온다.
바뀐 숫자와 문장의 전체 목록은 `results/narrative-v4/`(아래 §3).

## 1. 무엇을 바꿨나

- **fresh5 한 번 판정을 조건부 주장으로 넣음**(`results/fresh5-judge`, 사전 등록 decisions-log 2026-11-09 eval/fresh5-judge): 결과를 보지 않은 fresh5 60과제(픽스처 3개, 새 픽스처 ongil-bike 24과제)에서 전체 성공률 S0 8%, graph-fs 34%, LMWF 34%, S1 33%, S1+M 36%. LMWF − graph-fs −0.3%p [−3.3, +2.3]: **design-v2 2단계의 fresh4 이득(+9.7%p [+4.0, +16.3])은 재현되지 않았다**고 초록, 결과, 분석, 결론, 슬라이드 4·15, 대본 4·15에 그대로 적음. graph-fs − S1 전체 +1.0 [−10.7, +12.7], reachable −15.2 [−30.4, −0.8](S1이 높음, 구간 0 밖), 확인 과제와 unreachable은 graph-fs 쪽이 높지만 구간이 0을 품음.
- **design-v2 2단계(확인 대상 묶기, LMWF)**: 시스템 절에 동작 설명 한 문단, 결과 절 '확인 대상 묶기와 fresh5 판정'(표 `tab:fresh5`), 슬라이드 14. fresh4 값(확인 과제 5 → 30/60, 전체 +9.7%p, 확인 뒤 다른 대상 요청 5 → 0)은 "작업자가 설계 전에 fresh4 실패 기록을 읽은 세트라 판정으로 쓰지 않음"과 같이 씀.
- **design-v2 1단계(닫힌 선택지 대조, opt_check)는 옵션으로만**: fresh4 unreachable +10.8%p [+0.8, +22.5]이지만 이득 13 에피소드가 모두 작업자가 읽은 과제(4과제) 안이라 옵션으로만 둠(보고서 한 문장, 슬라이드 14 오른쪽 아래 상자, 대본 14).
- **지도 표현 설명은 그대로**: 오라클 사다리(23 → 25 → 92%), 정답이 따로 있는 과제 18/88, 템플릿 합치기. fresh5에는 오라클 분석을 하지 않았다는 말을 분석과 한계에 더함.
- **안전 조건**: 확인 없는 위험 클릭 합(`msafe.*`)을 fresh5와 design-v2 변형까지 넓힘(실행 63 → 108개, 0 그대로). 다른 대상 확인(22/180)과 fresh4 확인 뒤 다른 대상 실행(5/12)은 그대로 두고, 서버 대상 대조(LMWF) 뒤 fresh4 5 → 0건, fresh5 1 → 0건을 더함. fresh5에서는 graph-fs도 1건이라 차이를 말하기에 작다고 씀. S1/S1+M fresh5 확인 없는 위험 에피소드 37 → 11(과제 15 → 6, 사전 기준 통과).
- **새 결과와 어긋나던 문장 고침**(§3의 changes.md에 전/후): "실행 중 LLM은 요청당 한 번 목표 고르기에만"(묶기도 LLM을 씀), "결과를 보지 않은 세트가 남아 있지 않다"(fresh5를 한 번 채점, 이제 fresh5도 본 세트), 결론과 슬라이드 20의 계획(확인 창 대상 불일치 멈춤, 목록 쪽 걷기, 폼 단계는 2단계에서 이미 함 → 남은 일은 S1+M 지도 지정 버그, 넘기기 구성, 묻기 채점 규칙, 새 세트 판정), "스크립트 사용자는 이름을 읽지 않는다"로 끝나던 안전 결론(서버 대조로 바뀐 것을 씀), 슬라이드 18 타당성 위협, 대본의 슬라이드 번호.
- **슬라이드 20장 재구성**: 12장 '목표 고르기에 그래프 쓰기'는 12장(지도 안내가 놓친 과제) 아래 한 줄로, 15장 '비용, 지연, 결정성'은 새 15장 fresh5 표의 비용·지연 열과 대본의 결정성 문장으로 합침. 새 14장 '확인 대상 묶기와 fresh4', 15장 'fresh5 판정: 성공, 비용, 지연'. 순서는 `slides/README.md`.
- **보고서 8쪽 맞추기**: 본문에서 표 `tab:gsel`과 그림 `fig:route`를 뺌(숫자는 본문 글에 남김, 파일은 그대로), 위젯 그림을 두 단 그림에서 한 단 그림으로(같은 PNG를 `trim`/`clip`, 글자 배율은 거의 같음), 오래된 절(그래프 고르기, 빌더 템플릿, 평가 사용자, RQ2, 관련 연구)을 줄임.

## 2. 숫자(numbers.json)

- 기준(1bd1cf8e) 2,202키 → 지금 2,977키. **값이 바뀐 기존 키 4개**(`msafe.runs` 63 → 108, `msafe.eps` 15,396 → 25,797, `msafe.distinct` 988 → 1,307, `msafe.splits` fresh–fresh4 → fresh–fresh5), 출처 글만 바뀐 키 1개(`msafe.unc`, 값 0 그대로), 사라진 키 0개.
- 새 키 775개: `dv1.*` 19(1단계 닫힌 선택지 대조, fresh4 B0s/C), `dv2.*` 360(2단계 묶기, dev·fresh4 × B0/L/LM/LMW/LMWF, `eval.dv2s2_report`의 같은 함수), `f5.*` 396(fresh5 다섯 시스템, 기대 결과별·사이트별, 확인 없는 위험, 다른 대상 확인, final, LLM/토큰/지연, 과제 묶음 짝 비교 8쌍 × 5부분집합).
- 재현 확인: `f5.cl.*`는 `results/fresh5-judge/stats.txt`의 쌍 값과, `dv2.f4.*`·`dv2.dev.*`는 `results/design-v2-step2/report.md`와 같다(직접 대조).
- claims(`tools/make_numbers.py`)에 글자로 쓴 새 주장 검사 11개(구간이 0을 품는다고 쓴 fresh5 비교 8개, fresh5 reachable 구간 0 밖, fresh4 LMWF 구간 0 밖, LMWF 확인 뒤 다른 대상 0이 fresh4·fresh5 같음, fresh5 지도 쪽 확인 없는 위험 0, S1+M 사전 기준, 1단계 이득이 모두 읽은 과제 안 등)와 msafe 검사 확장.
- `tests/test_numbers.py`: RESULT_SLIDES 함수 이름만 새 장에 맞춤, ALLOW에 "구간이 0을 품 / 구간이 0 밖"(claims가 확인) 한 줄.

## 3. 바뀐 숫자와 문장 목록

- `results/narrative-v4/keys.md`: 파일별로 새로 인용한 키와 더 이상 인용하지 않는 키(각 값), 값이 바뀐 기존 키. `python tools/narrative_changes.py 1bd1cf8e results/narrative-v4`가 만듦(이번에 build.py 표 행처럼 f-string으로 만든 키도 세게 고침).
- `results/narrative-v4/changes.md`: 슬라이드 문자열, 대본 문장, 보고서 문장의 전 → 후(숫자는 각 시점 numbers.json으로 채움).
- `results/narrative-v4/README.md`: 위 두 파일 읽는 법과 요약.

## 4. 어떻게 검토했나

(리뷰 뒤 채움)

## 5. 검사 결과

(마지막 커밋 기준으로 채움)

## 6. 남은 것 / 소유자 확인

(리뷰 뒤 채움)
