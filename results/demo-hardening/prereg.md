# 데모 점검 사전 등록 (feat/demo-hardening, 2026-11-07)

실행 전에 커밋한다. 여기 적은 실행은 결과와 상관없이 전부 보고한다(통과할 때까지 다시 돌리지 않음).

## 이미 한 것 (이 문서보다 먼저, 그대로 적음)
- 기준선: main 07f522cb 상태에서 7개 모듈 한 번씩(test_numbers, test_demo_e2e, test_widget_v2, test_security, test_ui_states, test_viz, test_pipeline). 전부 exit 0.
- 탐색: 서버/픽스처를 문서 명령으로 띄우고 대본을 따라가 봄(.omc 임시 스크립트). 한빛 리빙을 띄울 데모 명령이 없음을 찾음 → ae4067bc에서 고침.
- 확인 실험(탐색용, 숫자는 문서에 근거로만): 서버 재시작 뒤 위젯, vLLM 502 흉내 서버 + `--llm-rerank`, 공개 출처 페이지 + 확장 + 루프백 서버(Local Network Access).

## 이번에 돌릴 것
기준 코드: 이 문서를 넣은 커밋(ae4067bc + tools/demo_walk.py + 이 문서).

A. 반복(흔들림 판단), 각 3번, 순서대로:
   1. `python -m tests.test_demo_e2e` (12개 + 이번에 넣은 데모 명령 검사 1개)
   2. `python -m tests.test_widget_v2` (16개)
   3. `python -m tests.test_security` (13개)
   4. `python tools/demo_walk.py` (14단계, 문서 명령으로 띄운 서버 :8765, mini_admin :8000, 한빛 리빙 :8001에 대고)
   흔들림 = 같은 항목이 어떤 실행에서는 통과, 어떤 실행에서는 실패. 실패는 원인을 찾아 적고, 데모를 깨는 것이면 고친 뒤 고친 코드로 같은 3번을 다시 돌려 둘 다 보고한다.
B. 물러나기 점검 1번(`tools/demo_fallback_check.py`, 이 문서 뒤에 씀. 판정 기준은 여기서 정함):
   1. vLLM이 502만 내는 가짜 서버 + `--llm-rerank`: `/session`이 200, 후보 1위 "주문 취소하기", `note`에 LLM 오류 1 이상, 응답 10초 안.
   2. vLLM 자리에 아무것도 없음(연결 거절) + `--llm-rerank`: 위와 같은 기준.
   3. 안내 중 서버 재시작: 새로 고친 페이지에서 위젯이 오류로 멈추지 않고 닫힌 상태, 다시 물으면 미리보기가 나옴.
   4. 네트워크 없음: demo_walk의 바깥 요청 수 0(mini_admin, 한빛 리빙, 저장 지도 경로, 지도 그림만으로 대본이 됨).
C. main 병합 뒤: 7개 모듈 한 번씩 + `tools/demo_walk.py` 한 번.

## 안 하는 것
- LLM을 부르는 측정은 안 한다. vLLM(localhost:18001)은 `curl /v1/models` 상태 코드만 본다. 켜고 끄지 않는다.
- gov.uk에 새로 접속하지 않는다(`--govuk` 안 돌림). 실사이트는 저장된 지도(maps/govuk-demo)만 쓴다.
- 새 크롤링 없음.
