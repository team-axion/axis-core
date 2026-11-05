# 결정 기록 (에이전트가 고른 것, 이율원 확인용)

추가만 한다. 형식: 날짜, 브랜치, 결정, 이유, 확인할 것.

## 2026-11-06 feat/graph-pipeline (지도 파이프라인)

1. **버전 상태는 저장하지 않고 이력에서 계산**: candidate/active/retired를 manifest에 두면 불변 규칙(schema §5, §9-5)과 충돌한다. `ACTIVE` + `activations.jsonl`(추가만)에서 계산한다. 확인: 스키마 §5-3에 이력 형식을 올릴지.
2. **rollback = 스택 pop**: 이력을 publish=push, rollback=pop으로 다시 돌린다. "직전 버전과 맞바꾸기"(토글)보다 rollback을 두 번 했을 때 결과가 예측 가능해서. `--to V`는 예전에 active였던 버전만.
3. **"같은 지도"(no-op)는 content_hash가 아니라 구조 비교**: mini_admin 재빌드 실측에서 Jaccard 1.0인데 content_hash가 달랐다(피드 주문 번호가 /orders/* 상태 title/sample_urls에 들어감). content_hash로 판정하면 매 run이 새 버전이 된다. no-op이면 빌드 결과는 지우고 보고서만 남긴다.
4. **빌더는 하위 프로세스(CLI)로 부름**: feat/builder-v01이 axis/build 내부를 바꾸고 있어서, 파이프라인은 CLI 인자 3개(`--url --site --out`)와 출력 디렉터리 모양에만 기댄다. 대신 빌더 결과는 stdout 꼬리와 build_metrics.json으로만 본다. replay 게이트는 경로 단위 실행 API가 CLI에 없어서 `Replayer`를 라이브러리로 쓴다(gate.areplay_routes 한 곳).
5. **staging 후 이동**: 빌드는 `maps/.staging/<run_id>/`에 쓰고, 검증 통과 + no-op 아님일 때만 `maps/<site>/`로 `os.replace`. 검증 오류 버전은 staging에 남겨 경로만 보고(지도 폴더를 더럽히지 않게).
6. **게이트 기본값**: 사라진 상태 ≤ 10%, 사라진 행동 ≤ 20%, dst 변경 ≤ 10%, 위험 행동 수 감소 금지, replay 상위 5경로 100% 통과, 빌드 partial 금지, 라벨 실패 금지, 검증기 경고는 허용. mini_admin 한 곳에서만 정한 값 [판단]. 확인: 실사이트에서 재빌드 2번 diff로 다시 정하기, 실사이트는 partial이 흔해서 `require_build_ok=false`가 필요할 수 있음.
7. **--force로도 검증기 오류는 못 넘김**: content_hash가 깨진 버전(불변 파일 수정)이나 로드 실패 버전을 올리면 서버가 죽거나 평가 재현성이 깨진다.
8. **drift는 step_events와 다른 표(drift_events)**: step_events는 (session_id, step_idx) PK와 스키마 칸만 있고, drift는 세션 없이 올 수 있고 집계가 다르다. 위젯이 보내는 칸은 ID/열거값/숫자만(pydantic extra=forbid로 사용자 글 거부).
9. **/verify는 비가역·슬롯 행동에 대체 요소를 안 냄**: 이름이 비슷한 다른 위험 버튼을 가리키는 게 최악 실패라서. 점수 가중치(이름 0.5, role 0.25, 위치 0.15, href 0.1)와 임계값(0.6, 이름 0.5, 차이 0.05)은 mini_admin 바뀐 판으로만 정함 [판단].
10. **위젯 변경은 함수 하나 + 호출 3줄**: feat/widget-hardening과 병합하기 쉽게. 재경로 반복은 한 안내에서 3번째일 때 한 번만 보낸다.
11. **정기 재생성은 출력만**: cron/launchd 줄을 출력하고 설치는 사람이. 데몬 없음.
12. **라벨 기본**: `--label`이 없으면 pipeline.json labels(기본 heuristic) + 수동 스펙이 있으면 manual(데모 지도와 같은 구성). 수동 스펙이 새 지도와 안 맞으면(상태/행동이 사라짐) 라벨 실패 → 게이트 `labels`가 막는다. 확인: 지금 `axis/label/specs/mini-admin.json`은 depth 2 지도 기준이라 depth 1 빌드에서는 `/search?page=*&q=*` 상태가 없어 막힌다.
13. **새 의존성 없음**: requirements.txt 그대로. 테스트는 httpx(TestClient)가 없어서 uvicorn 스레드 + urllib로 서버를 부른다.
14. **독립 리뷰(code-reviewer 1회) 반영**: /verify가 위험한 닮은꼴 후보('Cancel'→'Cancel order')를 내던 것 → 후보에도 빌더 위험 패턴 검사, not_executed_risky 행동도 거부. 위젯 늦은 /verify 응답 → 계획 객체/단계/phase/기존 테두리/노드 연결/버전 확인 뒤에만 칠함, 같은 단계는 한 번만 묻기. publish가 run의 라벨 실패를 무시하던 것 → 이어받음. 위험 게이트를 개수 → action_id 기준으로. 빌더 인자 줄임말(--activ, --ou) 거부 + 고정 인자를 뒤에. run 중 ACTIVE가 바뀌면 게시 안 함. rollback 스택이 이력 밖 ACTIVE를 반영. `--no-replay` run은 candidate. replay 경로 0개면 실패. /verify 입력 상한. 안 한 것: 프로세스 사이 잠금, staging 자동 정리.
15. **/verify 요청에 화면 요소 이름이 들어간다**: 대체 요소를 고르려면 이름이 필요하다. 숫자 마스킹 + href 경로만으로 줄였고 서버는 저장하지 않는다. 확인: 실사이트(관리자 화면에 고객 이름)에서 써도 되는지, 서버가 로컬이 아니게 되면 다시 볼 것.
16. **[측정] 기존 위젯 css 폴백 위험은 이 브랜치에서 안 고침**: `shift` 판에서 'Orders' 단계에 'Dashboard' 링크가 초록으로 칠해짐(docs/pipeline.md §12-7). `ground()`는 feat/widget-hardening 담당 영역이라 고치지 않고 보고만.
