# 결정 기록 (에이전트가 고른 것, 이율원 확인용)

추가만 한다. 형식: 날짜, 브랜치, 결정, 이유, 확인할 것.

## 2026-11-06 feat/widget-hardening (위젯/서버 보안)

1. **진행 판정(decide)을 서버로 옮김**: 확인 상태만 서버에 두고 단계 번호는 위젯이 정하는 반쪽 구조보다, 서버 하나가 where + 판정 + 재경로 + 확인 관문을 다 쥐는 게 규칙이 한 곳이라 단순하다. 위젯 `decide`와 같은 규칙(`axis/serve/session.decide`, 단위 테스트 8경우). 요청 수는 예전과 같다(/where 1번 → /session/check 1번), 첫 테두리 p50 27.8 / p95 36.9 ms(20회, 예전 문서 27.2 / 32.7).
2. **토큰 = `v1.<id>.<HMAC>`, 세션은 메모리**: 서명만 있는 무상태 토큰(상태를 토큰에 담기)은 확인 기록을 되돌릴 수 없고 크기가 커진다. 메모리 dict + 30분 유휴 만료 + 최대 2000개. 키는 시작 때 무작위(`AXIS_SESSION_KEY`로 고정 가능). 재시작하면 진행 중 안내가 끊긴다. 확인: 다중 워커/재시작 유지가 필요해지면 SQLite로.
3. **nonce는 view마다 다시 주되 살아 있으면 같은 값**: DOM 변화로 /session/check가 자주 불려도 사용자가 누르는 사이 nonce가 바뀌지 않게. 120초, 1회용, (rev, pos)에 묶음. 만료되면 위젯이 다시 받아 창을 새로 그린다.
4. **옛 API(`/plan`, `/where`, `/replan`, `/event`)는 그대로 둠**: 다른 브랜치(평가 하네스, 파이프라인)가 쓸 수 있어서. 위젯은 `/session/*`만 쓴다. 확인: 정리할지.
5. **폼 제출은 submit 이벤트의 isTrusted를 안 믿음**: `form.requestSubmit()`(스크립트)이 낸 submit도 `isTrusted=true`였다(측정). 진짜 Enter(입력칸)/진짜 찾기 클릭 뒤 1초 안의 제출만 받는다. 같은 이유로 확인 창 체크박스(`checkbox.click()`이 낸 change가 trusted)는 UI일 뿐이고 관문은 버튼의 진짜 클릭 + nonce.
6. **운영자 모드 남은 위험은 막지 않고 측정해서 문서화**: 같은 출처 스크립트는 토큰과 nonce를 읽어 확인을 보낼 수 있다(테스트에서 실제로 됨). 막으려면 cross-origin 확인 iframe + 파티션 쿠키가 필요해서 이번 범위를 넘는다. 확인: 데모/보고서에서 "확장 모드 권장"으로 쓸지.
7. **깨끗한 realm은 위젯 쪽에 작게만**: `addEventListener`/`removeEventListener`/`attachShadow`/`isTrusted` getter 4개. 관측기처럼 전부 감싸면 위젯 파일이 커지고 병합이 어려워진다.
8. **테스트 훅 = `data-axis-test` / `config.test`**: 이 표시가 있을 때만 shadow root open + `__axisWidget.state()` + `data-session`. 기존 e2e는 태그에 이 속성만 붙이고 후보를 `state()`로 읽게 바꿨다(검사 내용은 그대로). 그만하기 테스트는 `/session/check`도 세게 바꿨다(안 그러면 항상 0이라 의미가 없어짐).
9. **CSS는 adoptedStyleSheets, 호스트 스타일은 CSSOM**: 엄격한 CSP(`style-src 'self'`)에서 예전 `<style>`/`setAttribute('style')`가 막혀 위젯이 모양 없이 뜨는 걸 측정했다. 바꾼 뒤 위반 0, 모양 그대로. 안 되는 브라우저는 `<style>`로 돌아감.
10. **요청 제한 기본값 초당 50, 버킷 200, 본문 256 KiB**: 로컬 e2e(초당 수십 요청)가 안 걸리는 값 [판단]. POST는 JSON만(415)으로 CSRF 단순 요청을 막음. 확인: feat/graph-pipeline의 `/verify`는 관측기 요소 전체를 보내서 큰 페이지에서 256 KiB를 넘을 수 있다 [추론, 안 잼] → 병합 때 `--max-body`를 올리거나 경로별 한도.
11. **언어**: `data-lang="en"`이면 위젯 문구 전부 + 서버 단계 문구(`steps.step_text_en`, 경고 2개)를 영어로. 후보 문구와 힌트는 지도의 한국어 수동 라벨이라 그대로(영어 라벨 세트가 생기면 서버가 lang으로 고르면 됨).
12. **"길을 모르겠어요"**: 안내 중(guide/pick) 막대에 항상 보이는 보조 버튼. 서버 `/session/check {restart:true}` = 지금 화면에서 목표까지 다시 짬(rev+1). 지금 화면이 지도에 없으면 lost + "시작 화면으로 가기". 길 잃음 화면의 "여기서 다시 찾기"도 같은 길을 쓴다.
13. **확장 토큰은 탭별 `chrome.storage.session`**: 페이지 sessionStorage와 같은 수명(탭/브라우저 세션). content script가 직접 storage.session을 쓰려면 access level을 풀어야 해서 백그라운드 메시지로 했다. `storage` 권한 1개 추가.
14. **병합 메모(feat/graph-pipeline)**: 그쪽 위젯 훅은 `drift(kind, sn, step, w)` 함수 + 호출 3줄. 이 브랜치 `doCheck`에도 `sn`, `step`, `w`, `post(...)` 이름을 그대로 둬서 호출 3줄은 같은 자리(lost 분기 `render()` 뒤, replan 분기 `post(...'replan')` 뒤, `ev.tier = 'red'` 뒤)에 그대로 붙는다. `S.result.version_id`는 `/session` 응답에도 있다. 차이: lost 분기에 `save();`가 없어졌고, replan 분기가 `d === 'replan' || d === 'restart'`로 합쳐졌다.
15. **독립 보안 리뷰 반영**: 우회는 없었고 7개 지적을 고쳤다(`docs/security.md` §7). 그중 판단이 들어간 것: 깨끗한 realm은 확장 격리 월드에서도 항상 만든다(`window.chrome` 검사는 페이지가 꾸밀 수 있어서, iframe 하나 잠깐 넣는 비용), `python -m axis.serve`는 `proxy_headers=False`(데모는 프록시 없이 띄우므로; 프록시 뒤에 둘 때 다시 정하기), note 4096자 제한(평가용 note가 이보다 크면 늘리기).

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
17. **main(feat/widget-hardening) 병합 (2026-11-06)**: 보안 기능은 그대로 두고 그 위에 얹었다. `/verify`와 `POST /telemetry/drift`는 세션 토큰이 필요하고(없거나 위조면 401), site/version_id/session_id는 서버가 세션에서 정한다(위젯 값은 안 믿음). `/verify`는 세션의 지금 단계이고 확인(confirm)이 끝났고 phase가 guide일 때만 답한다(아니면 409) — 확인 전에는 locator를 안 주는 규칙과 맞추려고. drift 이벤트는 세션당 50개까지(429). 엔드포인트는 `axis/serve/runtime.py` 라우터로 빼서 app.py는 include 한 줄. 위젯 `drift()`는 늦은 응답 판정을 계획 객체 대신 경로 판 `rev` + 단계 + 지금 단계 action_id로 바꿨다(main은 /session/check마다 `S.plan`을 새 객체로 바꿈). 재경로 반복은 페이지마다 S가 새로 시작해서 위젯 카운터 대신 서버 `rev` ≥ 3으로 센다. /verify 본문은 256 KiB 한도 안에 들게 보이고·AX에 포함되고·이름 있고·같은 frame인 요소만, 최대 800개, vis는 두 칸만 보낸다(main 결정 10의 걱정).
18. **병합 뒤 독립 보안 리뷰(security-reviewer 1회) 반영**: main의 보장(확인 전 locator 비공개, 토큰, isTrusted, closed root, 요청 제한)은 그대로라는 결론. 지적 8개 고침: 위젯이 캐시한 /verify 답을 칠하기 전에 그 노드의 지금 이름/role을 다시 확인 + 세션·epoch 확인, drift 보고 토큰은 drift() 들어갈 때 잡음, /verify 위험 검사에 지도의 `--block-regex`도, `GET /telemetry/drift`는 기간 상한(365일)과 기록 잠금 없는 읽기 전용 연결, href는 경로+쿼리(긴 값 `*`), drift ID는 그 세션 경로의 지금 단계까지만 + (세션, 지점)당 한 행, replan_loop은 서버 rev로만, 랜드마크 이름은 안 보냄, 요소 칸 타입이 이상해도 500 안 남. 남은 것: 세션을 여러 개 만들면 drift 보고서를 부풀릴 수 있음(권고만이라 그대로 둠), 노드 재확인 경로는 자동 테스트 없음(타이밍 맞추기 어려움).
