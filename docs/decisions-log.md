# 결정 기록 (추가만)

형식: 날짜, 결정, 이유, 소유자가 다시 볼 것. 브랜치 `feat/builder-v01`(빌더 v0.1 + 스키마 rev3)에서 정한 것부터 적는다.

## 2026-11-06 빌더 v0.1 / 스키마 rev3

1. **호버 메뉴는 새 행동 종류 `hover`로 적는다** (click으로 위장하지 않음). 펼친 상태는 in-place 상태이고, 관측기가 aria-expanded를 못 보는 메뉴는 빌더가 `ui.expanded`에 `hover:<role>:<name>`을 넣어 state_id를 가른다.
   - 이유: 호버는 사람이 하는 동작이 클릭과 다르다(누르면 상위 링크로 이동해 버림). 위젯 문구도 달라야 한다. kind만 늘리면 기존 지도/소비자 코드는 그대로다.
   - 다시 볼 것: 위젯은 아직 hover 단계를 "따라 했는지" 판단하지 못한다(서버 문구만 추가). where_am_i는 hover 항목을 선택 사항으로 맞추지만, 작은 메뉴에서 기본 상태와 signature가 비슷하면 순위가 뒤집힐 수 있다 [추론].
2. **같은 URL의 다른 화면은 "내용 서명 = 보이는 폼 칸 집합"으로 가른다** (variant = 서명 6hex). 컬렉션 항목 템플릿(묶음/슬롯 클릭으로 온 URL)은 서명과 상관없이 하나.
   - 이유: 폼 칸은 화면 템플릿이 그리는 것(인스턴스 데이터가 아님)이라 로드·항목마다 안정적이고, 캐러셀/피드에는 거의 없다. 골격 Jaccard로는 shop `/account/*`, `/pages/*`가 v0에서 조용히 합쳐졌다. 텍스트/링크로 가르면 상품·글마다 State가 생긴다(WebNavigator 문제).
   - 한계: about vs terms처럼 칸 없이 글만 다른 페이지는 여전히 한 State다(같은 종류의 화면으로 본다. 어느 페이지인지는 그리로 가는 링크 행동이 구분). 칸이 랜덤하게 바뀌는 페이지는 서명이 흔들려 URL 도달 판정이 깨질 수 있다 [추론, 실측 없음].
   - ID 영향: 충돌이 없는 화면의 state_id는 그대로(variant ""). 충돌 화면은 rev2 빌드와 ID가 다르다(CHANGELOG에 크게 적음). 옛 지도는 재분할하지 않는다(관측이 저장돼 있지 않음).
3. **POST 이동(post_navigation)은 차단을 유지하고 위험 판정도 그대로 둔다**: 클릭이 최상위 문서 POST를 보내면 사유만 `post_navigation`으로 바꾸고 위험은 기존처럼 network 근거 yes. POST 검색 폼은 기존처럼 위험 unknown + 사유 `post_navigation`.
   - 이유: 안전 규칙을 바꾸지 않는 것이 먼저다. 사유를 나눠야 보고서에서 "읽기 전용인데 못 그린 것"(커버리지 손실)을 셀 수 있다(validator `coverage_loss`).
   - 서버 `steps.py`는 post_navigation도 확인 창 대상(not_executed_risky와 같게).
   - 다시 볼 것: 사이트별 "읽기 POST 허용 목록"(law.go.kr 같은 곳)은 여전히 소유자 결정 사항(보정 F1).
4. **Speculation Rules / prefetch는 페이지 쪽 init script로 무력화**한다(MutationObserver + DOM 삽입 메서드 감싸기 + `HTMLScriptElement.supports`), 남은 link prefetch는 route에서 Sec-Purpose 헤더로 abort.
   - 버린 대안: route에서 문서를 `route.fetch`로 받아 HTML을 고쳐 fulfill. 로컬 실험에서 동작했지만 리다이렉트 hop은 route를 안 거쳐서 고칠 수 없었고(실측), 쿠키/인코딩을 우리가 다시 다뤄야 한다.
   - 남는 구멍: HTTP `Speculation-Rules` 응답 헤더는 못 막는다. 대신 스냅샷마다 `deliveryType`을 보고 prefetch로 받은 문서면 세고 경고(`W_PREFETCH_NAV`)한다.
   - DOM 삽입 메서드를 감싸는 것은 페이지 동작을 아주 조금 바꾼다(삽입마다 script/link 검사). 관측기 integrity 대상에는 없는 메서드라 integrity 결과는 그대로.
5. **문서 요청 수를 실제로 센다**: `manifest.build_cost.page_loads`와 `build_metrics.page_loads`는 이제 "나간 문서 GET 수"(goto + 클릭 이동 + iframe + 새 탭 + 리다이렉트 hop)다. v0의 goto 횟수는 `goto_loads`로 남겼다. `--max-page-loads` 상한도 이 수로 건다(v0는 goto + 클릭 수).
   - 이유: 실사이트 예의 상한은 서버가 받는 수 기준이어야 한다. 픽스처에서 빌더 계수 = 서버 문서 hit(측정, docs/builder-v01.md).
   - 다시 볼 것: 같은 이름의 숫자 뜻이 바뀌었다. v0 지도와 page_loads를 직접 비교하면 안 된다.
6. **settle 숫자**: 롱폴링 판정 2.5 s(`LONG_MS`), 폴링 판정 같은 path 4회 초과, "도는 영역" 판정 같은 요소/부모 속성·글자 변이 3회, 후손 300개 넘는 요소는 제외, 상태당 시간 예산 120 s. 픽스처 외에는 konkuk/gov.uk 재확인만 했다. 실사이트에서 너무 일찍 찍는 경우(느린 API를 롱폴링으로 오판)가 있는지는 replay로 더 봐야 한다.
7. **iframe은 "읽기 전용"으로 들어간다**: 같은 출처 iframe 안 링크/버튼은 같은 안전 검사를 거쳐 누르고, 입력칸/제출은 기록·실행하지 않는다. iframe 안에서만 이동하면 최상위 화면은 그대로라 self-loop + note로 둔다. 핸들은 그 프레임 컨텍스트에서 만든다(최상위에서 만든 핸들은 클릭이 TimeoutError, 실측).
8. **무한 스크롤로 붙은 요소는 구체 행동으로 만들지 않는다**: 새로 로드하면 없는 요소라 다시 못 누르기 때문. 처음 요소와 같은 묶음이 되면 묶음에 넣고, 아니면 같은 영역+role 2개 이상이면 슬롯, 나머지는 버림. 스크롤은 URL로 열리는 새 상태에서만, 최대 3번.
9. **데모 지도는 변환한 rev3 버전을 활성화**했다(`maps/*/ACTIVE` → `-rev3`). 옛 디렉터리는 그대로. 라벨/임베딩은 ID가 안 바뀌어서 그대로 복사. 테스트(test_demo_e2e, test_viz)로 확인.
10. **기존 테스트 하나의 기대값을 바꿨다**: `tests/test_builder.py` f의 `Status page`(같은 출처 target=_blank)를 `off_site` → `new_tab`. 약하게 한 게 아니라 rev3 사유로 같은 엄격도. `Docs`(다른 출처)는 그대로 off_site.
11. **실사이트 두 번째 사이트는 konkuk**: 보정에서 가장 큰 실패(F6, 383 s)가 settle이었고 v0.1의 핵심 변경이 그것이라. law.go.kr(POST)은 사유 분리만 바뀌고 커버리지는 그대로라 픽스처로 증명했다.
12. (스키마 담당 하위 작업) `content_hash`는 rev3 필드(note, shadow_path, group)가 기본값이면 해시에서 뺀다. 안 빼면 모든 옛 지도가 `E_CONTENT_HASH`로 깨진다.
13. **독립 리뷰(1회, opus code-reviewer) 반영**: H1 iframe/shadow 요소의 element_key 충돌 → 키에 경로 접두어(스키마 공식 변경, 최상위 요소는 그대로, CHANGELOG "ID 주의 2"). settle 롱폴링/폴링 판정을 (출처, path) + xhr/fetch/other로 좁히고 문서·스크립트·이미지는 같은 path여도 늘 기다림. "도는 영역"은 3회 + 첫 변이와 300 ms 이상 떨어짐(마운트 때 한꺼번에 바뀌는 렌더 제외). 호버 재생은 처음 호버 때 새로 보인 요소가 다시 보일 때만 그 상태로 인정. 스크롤 "붙은 요소"는 같은 로드의 스크롤 전 관측과 비교하고, 위로 돌아온 뒤 관측(가려짐 판정 유지), 붙은 링크 href는 템플릿 계산에 안 넣음. 같은 출처 iframe이 다른 출처로 가는 이동은 막고, 다른 출처로 가는 리다이렉트 hop은 못 막으니 경고(`W_OFFSITE_REDIRECT`). iframe 안 이동 판정은 같은 출처 iframe만 비교. 호버 상태 안에서는 호버 안 함, 호버 상한은 거른 뒤 적용, 호버 뒤 위치 확인 없이 다시 감. off_site/robots 거절은 같은 role+이름 오염에 안 씀. goto 전에 커서를 (0,0)으로. prefetch 가드에 replaceChildren 등 삽입 메서드와 script type setter/속성 변경 감시 추가, prerender는 activationStart로 감지.
   - 안 고친 리뷰 지적: 상태당 시간 예산(120 s)은 사이트 지연에 따라 탐색 집합을 바꿔 결정성을 깰 수 있다(M7). 걸리면 cap `page_budget` → build_status partial로 표시된다. 개수 기반 상한으로 바꿀지는 소유자 결정(지금은 안전 정지 용도). 평평한 템플릿(`/*`)에서 묶음 클릭 하나가 `/*` 전체를 컬렉션으로 만들어 variant 분리를 되돌릴 수 있다(L6). HTTP `Speculation-Rules` 헤더는 여전히 못 막음(감지만). 공개 사이트 재확인(§4 builder-v01.md)은 리뷰 반영 전 코드로 돌린 것이다.
