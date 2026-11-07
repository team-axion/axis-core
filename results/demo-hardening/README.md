# 데모 점검 결과 (feat/demo-hardening, 2026-11-07)

사전 등록: `prereg.md`(a536f83b, 실행 전 커밋). LLM 호출 0, gov.uk 접속 0, 새 크롤링 0. vLLM은 `/v1/models` 상태 코드만 봄(12:05, 12:14 둘 다 200).

## 기준선 (main 07f522cb, 사전 등록 전)
7개 모듈 한 번씩 전부 exit 0: test_numbers 10/10, test_demo_e2e ALL PASS(11), test_widget_v2 16/16, test_security ALL PASS(13), test_ui_states 10/10, test_viz 12/12, test_pipeline 9/9.
같은 코드로 문서 명령대로 띄워 보니 **한빛 리빙은 띄울 명령이 없었다**(서버는 `maps/`만 읽고, 픽스처에 위젯 태그 옵션이 없음). ae4067bc에서 고침. 이 고침의 회귀 검사(`test_demo_e2e`의 데모 명령 검사)는 main 코드에서 실패함을 확인(`git archive main`에 새 테스트만 넣어 실행).

## A. 반복 3번 (a536f83b, `repeat/`)

사전 등록에 test_demo_e2e를 "12개 + 데모 명령 1개"로 적었는데 실제 수는 기존 11개 + 데모 명령 1개 = 12개다(선택 gov.uk 제외). 돌린 내용은 같다.

| 항목 | 1 | 2 | 3 |
|---|---|---|---|
| test_demo_e2e (12개) | ALL PASS | ALL PASS | ALL PASS |
| test_widget_v2 (16개) | 16/16 | 16/16 | 16/16 |
| test_security (13개) | ALL PASS | ALL PASS | ALL PASS |
| tools/demo_walk.py (14단계, 문서 명령으로 띄운 :8765/:8000/:8001) | 14/14, 바깥 요청 0 | 14/14, 0 | 14/14, 0 |

흔들린 항목 없음. Enter→첫 테두리(20회, 위젯 안에서 잼) p50 / p95: 27.2 / 37.5, 25.5 / 34.4, 28.2 / 36.4 ms(기준선 실행 29.0 / 33.4). 서버 처리 p50 1.4-1.5 ms.

## B. 물러나기 점검 (`fallback.json`)
- 첫 실행(`fallback.run1-scriptbug.json`)은 vLLM 두 경우가 FAIL로 찍혔다. 원인은 점검 스크립트가 LLM 오류 수를 `note.llm`에서 읽은 것(실제 응답은 맨 위 `llm.errors`). 서버 동작(후보, 경로, 시간)은 그때도 기준을 만족했다. 스크립트를 고쳐 다시 돌렸다.
- 사전 등록은 "`note`에 LLM 오류 1 이상"이라고 적었다. 고친 스크립트는 같은 값을 응답 맨 위 `llm.errors`에서 본다(StepEvent에는 `note.llm_errors`로 같은 값이 남음). 기준(오류 1 이상)은 그대로다.
- 다시 돌린 결과: 3개 모두 ok.
  1. vLLM 502(가짜 서버) + `--llm-rerank`: 200, 후보 1-3위 주문 취소하기 / 주문 목록 보기 / 주문 상세 보기(LLM 끈 것과 같음), 0.02초, `llm.errors` 1, 가짜 서버 요청 1번(재시도 없음).
  2. vLLM 자리 비어 있음(연결 거절): 같은 결과. 두 경우 모두 응답 `llm_calls`는 1로 찍힌다(시도 수를 셈). 화면에는 영향 없음.
  3. 안내 중 서버 재시작: 새로 고치면 옛 토큰이 401, 위젯은 닫힌 상태, 다시 물으면 미리보기. 진행 중이던 안내는 이어지지 않는다.
  4. 네트워크 없음: A의 리허설 3번 모두 127.0.0.1 밖 요청 0. 위젯/픽스처/지도 그림에 외부 글꼴·스크립트 없음(grep).

## 사전 등록 밖 추가 확인
- 이 맥의 Google Chrome 157(헤드리스, `demo_walk.py --channel chrome`): 14/14, 바깥 요청 0(`walk-chrome157.json`). 운영자 모드는 크롬 157에서도 된다.
- 확장: Google Chrome 157은 명령줄 `--load-extension`을 받지 않아서(서비스 워커가 안 뜸, Playwright Chromium 156은 뜸) 자동으로 확인할 수 없다. 확장은 Chromium 156에서만 확인했다(test_demo_e2e, test_security의 확장 항목, 그리고 공개 출처 가짜 gov.uk 페이지에서 후보가 서버에서 돌아옴). **크롬 157에서 압축해제 로드 + gov.uk는 사람이 리허설 때 본다**(docs/demo.md §2.1).

## C. main 병합 뒤 (d1ff1bcd = 이 브랜치 + main b19e136d, `after-merge/`)
병합 충돌 없음(자동). `tools/sync_extension.py --check` 통과. 데모 프로세스 셋을 병합 코드로 다시 띄운 뒤 한 번씩:

| 항목 | 결과 |
|---|---|
| test_numbers | 10/10 |
| test_demo_e2e | ALL PASS(12) |
| test_widget_v2 | 16/16 |
| test_security | ALL PASS(13) |
| test_ui_states | 10/10 |
| test_viz | 12/12 |
| test_pipeline | 9/9 |
| test_confirm_slots(main에서 새로 옴, 사전 등록 밖) | 4/4 |
| tools/demo_walk.py | 14/14, 바깥 요청 0, 화면 `walk/*.png`(docs/demo.md §2가 가리키는 파일) |
| tools/demo_fallback_check.py | 3/3 ok |

main이 바꾼 확인 창(경고 먼저, 고른 항목 표시)은 대본 화면에서 문장 순서만 바뀌었다. 경고와 손 라벨 문장 사이 띄어쓰기가 빠진 것을 docs/demo.md §10 8번에 적었다(안 고침).
