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
