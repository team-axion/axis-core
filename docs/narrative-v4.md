# narrative-v4: design-v2 2단계와 fresh5 판정을 보고서, 슬라이드, 대본에 넣기 (2026-11-10)

브랜치 `feat/narrative-v4`(main 1bd1cf8e 위). 결정과 이유는 `docs/decisions-log.md` feat/narrative-v4. 문체 규칙은 `docs/polish-v2.md` 그대로 따랐다.
새 실험은 돌리지 않았다(LLM 0회, 크롤 0, 유료 API 0, vLLM은 켜고 끄지 않음). 숫자는 전부 `results/numbers.json`에서 온다.
바뀐 숫자와 문장의 전체 목록은 `results/narrative-v4/`(아래 §3).

## 1. 무엇을 바꿨나

- **fresh5 한 번 판정을 조건부 주장으로 넣음**(`results/fresh5-judge`, 사전 등록 decisions-log 2026-11-09 eval/fresh5-judge): 결과를 보지 않은 fresh5 60과제(픽스처 3개, 새 픽스처 ongil-bike 24과제)에서 전체 성공률 S0 8%, graph-fs 34%, LMWF 34%, S1 33%, S1+M 36%. LMWF − graph-fs −0.3%p [−3.3, +2.3]: **design-v2 2단계의 fresh4 이득(+9.7%p [+4.0, +16.3])은 재현되지 않았다**고 초록, 결과, 분석, 결론, 슬라이드 4·15, 대본 4·15에 그대로 적음. graph-fs − S1 전체 +1.0 [−10.7, +12.7]. reachable −15.2 [−30.4, −0.8](p = 0.073)은 사후 부분 비교라 'S1 쪽이 높고 구간 위 끝이 0에 가까움'으로만 쓰고 초록·기여 문장에서는 뺌. 확인 과제와 unreachable은 graph-fs 쪽이 높지만 구간이 0을 품음. LMWF − graph-fs 확인 과제 차이(−3.2%p)는 모두 대상을 말하지 않은 과제에서 나왔다(graph-fs의 추측이 성공으로 셈, LMWF의 묻기·멈춤이 실패로 셈, 나머지 확인 과제는 둘 다 24/80).
- **design-v2 2단계(확인 대상 묶기, LMWF)**: 시스템 절에 동작 설명 한 문단, 결과 절 '확인 대상 묶기와 fresh5 판정'(표 `tab:fresh5`), 슬라이드 14. fresh4 값(확인 과제 5 → 30/60, 전체 +9.7%p, 확인 뒤 다른 대상 요청 5 → 0)은 "작업자가 설계 전에 fresh4 실패 기록을 읽은 세트라 판정으로 쓰지 않음"과 같이 씀.
- **design-v2 1단계(닫힌 선택지 대조, opt_check)는 옵션으로만**: fresh4 unreachable +10.8%p [+0.8, +22.5]이지만 이득 13 에피소드가 모두 작업자가 읽은 과제(4과제) 안이라 옵션으로만 둠(보고서 한 문장, 슬라이드 14 오른쪽 아래 상자, 대본 14).
- **지도 표현 설명은 그대로**: 오라클 사다리(23 → 25 → 92%), 정답이 따로 있는 과제 18/88, 템플릿 합치기. fresh5에는 오라클 분석을 하지 않았다는 말을 분석과 한계에 더함.
- **안전 조건**: 확인 없는 위험 클릭 합(`msafe.*`)을 fresh5와 design-v2 변형까지 넓힘(실행 63 → 108개, 0 그대로). 다른 대상 확인(22/180)과 fresh4 확인 뒤 다른 대상 실행(5/12)은 그대로 두고, 서버 대상 대조(LMWF) 뒤 fresh4 5 → 0건, fresh5 1 → 0건을 더함. fresh5에서는 graph-fs도 1건이라 차이를 말하기 어렵다고 씀(그 밖에 graph-fs가 맞는 대상으로 센 5건 중 1건은 대상을 말하지 않은 과제의 추측). S1/S1+M fresh5 확인 없는 위험 에피소드 37 → 11(과제 15 → 6, 사전 기준 통과).
- **새 결과와 어긋나던 문장 고침**(§3의 changes.md에 전/후): "실행 중 LLM은 요청당 한 번 목표 고르기에만"(묶기도 LLM을 씀), "결과를 보지 않은 세트가 남아 있지 않다"(fresh5를 한 번 채점, 이제 fresh5도 본 세트), 결론과 슬라이드 20의 계획(확인 창 대상 불일치 멈춤, 목록 쪽 걷기, 폼 단계는 2단계에서 이미 함 → 남은 일은 S1+M 지도 지정 버그, 넘기기 구성, 묻기 채점 규칙, 새 세트 판정), "스크립트 사용자는 이름을 읽지 않는다"로 끝나던 안전 결론(서버 대조로 바뀐 것을 씀), 슬라이드 18 타당성 위협, 대본의 슬라이드 번호.
- **슬라이드 20장 재구성**: 12장 '목표 고르기에 그래프 쓰기'는 12장(지도 안내가 놓친 과제) 아래 한 줄로, 15장 '비용, 지연, 결정성'은 새 15장 fresh5 표의 비용·지연 열과 대본의 결정성 문장으로 합침. 새 14장 '확인 대상 묶기와 fresh4', 15장 'fresh5 판정: 성공, 비용, 지연'. 순서는 `slides/README.md`.
- **fresh5 채점 빈틈과 블라인드 예외를 밝힘**: 확인 과제 19개 중 5개(대상을 말하지 않은 3 + 정답 주소가 줄을 안 가리키는 같은 이름 줄 2)는 다른 줄이나 추측한 대상도 성공. fresh5 작성자가 과제 커밋 뒤 결정 기록 끝부분을 본 것(docs/fresh5.md §8). 넘기기 R1을 fresh5 기록에 걸면 35%(graph-fs 34%), unreachable 66 → 50%(계산만, 보고서 분석과 슬라이드 20).
- **보고서 8쪽 맞추기**: 본문에서 표 `tab:gsel`, 그림 `fig:route`, 절 '목표 고르기에 그래프 쓰기'를 뺌(graph-fs 고르기 결과와 ablation 숫자는 오라클 절 첫 문장으로, 파일은 그대로), 위젯 그림을 두 단 그림에서 한 단 그림으로(같은 PNG를 `trim`/`clip`, 글자 배율은 거의 같음), 오래된 절(그래프 고르기, 빌더 템플릿, 평가 사용자, RQ2, 관련 연구)을 줄임.

## 2. 숫자(numbers.json)

- 기준(1bd1cf8e) 2,202키 → 지금 3,006키. **값이 바뀐 기존 키 4개**(`msafe.runs` 63 → 108, `msafe.eps` 15,396 → 25,797, `msafe.distinct` 988 → 1,307, `msafe.splits` fresh–fresh4 → fresh–fresh5), 출처 글만 바뀐 키 1개(`msafe.unc`, 값 0 그대로), 사라진 키 0개.
- 새 키 804개(리뷰 뒤 `f5.*.nc_ex_clar`, `f5.*.final.guess`, `f5.rowless.*`, `f5.hyb.R1*` 등 추가): `dv1.*` 19(1단계 닫힌 선택지 대조, fresh4 B0s/C), `dv2.*` 360(2단계 묶기, dev·fresh4 × B0/L/LM/LMW/LMWF, `eval.dv2s2_report`의 같은 함수), `f5.*` 425(fresh5 다섯 시스템, 기대 결과별·사이트별, 확인 없는 위험, 다른 대상 확인, final, LLM/토큰/지연, 과제 묶음 짝 비교 8쌍 × 5부분집합).
- 재현 확인: `f5.cl.*`는 `results/fresh5-judge/stats.txt`의 쌍 값과, `dv2.f4.*`·`dv2.dev.*`는 `results/design-v2-step2/report.md`와 같다(직접 대조).
- claims(`tools/make_numbers.py`)에 글자로 쓴 새 주장 검사 16개(fresh5 reachable 구간 위 끝이 0에 가까움, 확인 과제 차이가 대상 없는 과제에서만, R1 fresh5, fresh5가 fresh보다 낮음, graph-fs 추측 실행 포함, 구간이 0을 품는다고 쓴 fresh5 비교 8개, fresh5 reachable 구간 0 밖, fresh4 LMWF 구간 0 밖, LMWF 확인 뒤 다른 대상 0이 fresh4·fresh5 같음, fresh5 지도 쪽 확인 없는 위험 0, S1+M 사전 기준, 1단계 이득이 모두 읽은 과제 안 등)와 msafe 검사 확장.
- `tests/test_numbers.py`: RESULT_SLIDES 함수 이름만 새 장에 맞춤, ALLOW에 "구간이/은 0을 품, 구간이 0 밖, 구간에 0이 들어, 0에 가까"(claims가 확인) 한 줄.
- `slides/export.py`: 상자(`.well`)가 그 밖의 글자를 덮는지 검사를 더함. 리뷰 2가 슬라이드 4의 안전 문장이 S1+M 상자 밑에 가려진 것을 찾았는데 기존 검사(넘침, 꼬리 줄 겹침)는 0이었다. 지금 20장 모두 0.

## 3. 바뀐 숫자와 문장 목록

- `results/narrative-v4/keys.md`: 파일별로 새로 인용한 키와 더 이상 인용하지 않는 키(각 값), 값이 바뀐 기존 키. `python tools/narrative_changes.py 1bd1cf8e results/narrative-v4`가 만듦(이번에 build.py 표 행처럼 f-string으로 만든 키도 세게 고침).
- `results/narrative-v4/changes.md`: 슬라이드 문자열, 대본 문장, 보고서 문장의 전 → 후(숫자는 각 시점 numbers.json으로 채움).
- `results/narrative-v4/README.md`: 위 두 파일 읽는 법과 요약.

## 4. 어떻게 검토했나

| 단계 | 커밋 | 내용 |
|---|---|---|
| 초안 | 68970691, 0e9885cf, 84599da4 | numbers 새 키, 보고서(8쪽), 슬라이드 20장, 대본, README 블록 |
| 리뷰 1(새 맥락 2명, 읽기 전용: 내용 verifier, 문체 critic) | → 8e409038 | 내용: 틀린 숫자 0. reachable 주장 강도(p = 0.073), 결론 '모든 세트' 범위, fresh5 줄 단위 채점 빈틈과 블라인드 예외 미기재, 1단계 '올렸다'(p = 0.12), 슬라이드 4·16의 본 세트 숫자만 보임, S1+M 지도 지정 무시 표시, 사전 등록 쌍 LMWF − S1+M 슬라이드 누락, 서론의 'LLM 한 번' 낡음. 문체: 초록 '−15.2 … 낮았다' 부호, 한 키로 두 값 쓰기, '손잡이', 슬라이드 20 제목과 불릿 모순, graph-fs 하이픈 줄바꿈, 대본 낭독 문장 |
| 리뷰 2(다른 새 맥락 2명: 내용 critic, 문체 general) | → ee952917, 문체 커밋 | 내용: 확인 과제 차이가 대상 없는 과제(f5r08)에서만 나옴, 초록·결론에 graph-fs fresh5 1건 없음, 슬라이드 14 fresh4 21 → 0의 fresh5 짝(18 → 5) 없음, 넘기기 R1을 fresh5에 걸 수 있음, 슬라이드 4 안전 문장 가려짐, 줄 단위 빈틈은 6이 아니라 5, 1단계는 사용자 v2·fresh5 미적용, 과적합 말고 다른 설명 두 가지. 문체: '넘었다'(절반 이하 기준), '근거 있는 성공/거절' 정의 없음, 결정성 범위, 대본 p 두 번 읽힘, 슬라이드 9·3 줄바꿈, '타당성 위협' → '한계' |

리뷰어 점수(1-5): 리뷰 1 문체 보고서 3.5 / 슬라이드 4 / 대본 3.5, 리뷰 2 문체 보고서 3.6 / 슬라이드 3.3 / 대본 3.7(반영 전 판 기준, 반영 뒤 재채점 안 함). 승패, 구호, 자기 평가 낱말, PDF 주장 태그는 두 리뷰 모두 0건.

안 받은 제안: 큰 숫자의 소수점 간격(슬라이드 10 '−19 . 1%p')은 숫자 글꼴이 고정폭(SF Mono)이라 생긴 것이라 그대로 둠. 보고서 RQ1 첫 문장을 두 문장으로 나누는 제안은 8쪽을 넘겨 한 문장 안에서 주어만 고침. 슬라이드 7 막대 숫자와 오른쪽 칸 간격, 슬라이드 20 '감사합니다' 위치는 레이아웃 손질이라 이번 범위에서 뺌. 리뷰 2 내용의 '사이트별 결과 전부'는 보고서 쪽수 때문에 ongil만 본문에(사이트별 키 `f5.*.site.*`는 numbers.json에 있음).

## 5. 검사 결과 (마지막 커밋)

- `PYTHONPATH=. python -m tests.test_numbers` 10/10.
- 전체 테스트(`tests/test_*.py` 40개 모듈 + `schema/test_schema.py`, 프로젝트 venv, `AXIS_LLM_URL=http://127.0.0.1:9/v1`로 LLM 0회): 리뷰 1 반영 전 커밋에서 41개 모두 rc 0(live LLM 테스트 2개는 서버 꺼짐으로 건너뜀). 그 뒤 바뀐 코드는 `tools/make_numbers.py`, `tools/narrative_changes.py`, `tests/test_numbers.py`, `slides/build.py`, `slides/export.py`, `slides/deck/deck.css`뿐이고 test_numbers를 다시 돌려 10/10.
- `python tools/polish_check.py --base ee952917 --expect tools/polish_expect.json`: 3개 파일 OK(마지막 문체 커밋이 숫자, 자리표시, 인용, 참조를 안 바꿈. 일부러 뺀 식별자 1개는 expect에 이유와 함께).
- 슬라이드 `build.py` → `export.py` problems 0(20장, 상자 겹침 검사 포함), `make_pptx.py` 20장 노트 = script.md(main 체크아웃의 slides/.venv, python-pptx 1.0.2).
- 보고서 xelatex/bibtex ×3: 8쪽, KoPubWorld 바탕체, Missing character 0, 정의 안 된 참조 0, PDF에 [판단]/[추론]/[측정]/TODO 없음. `report/make_tables.py` 다시 돌려 표 바이트 같음.

## 6. 남은 것 / 소유자 확인

1. 헤드라인 표를 fresh5(v3)로 옮길지(지금은 fresh 주 표 + fresh5 별도 표).
2. fresh5의 대상을 말하지 않은 과제 3개, 같은 이름 줄 과제 2개를 줄 단위로 다시 채점할지(사전 등록 하네스 그대로 둠, 재채점하면 사후 분석으로 표시해야 함).
3. S1+M 하네스 지도 지정 버그(fresh5 S1+M은 riverside·saesol 기본 지도)를 고친 뒤 다시 돌릴지(LLM 필요, 이번에는 안 함).
4. 슬라이드 20과 결론의 계획(넘기기 구성, 묻기 채점 규칙, 새 세트 판정)이 팀 계획과 맞는지.
5. 리뷰 2 반영 뒤 판은 다시 채점하지 않았다. 보고서는 8쪽이 꽉 찼다.
