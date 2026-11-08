# 지도를 안 보고 평가 과제 쓰기 (팀원용 양식)

작성 2026-11-08, 브랜치 `docs/handoff`. 대상은 새 평가 과제를 쓰는 팀원이고, 받아서 돌리는 담당은 김민수다.
도구 `python -m eval.task_form`(`eval/task_form.py`), 예시 `docs/handoff-task-form-examples.jsonl`(4개, 평가에 안 씀),
테스트 `python -m tests.test_task_form`(3개, 약 10초). 도구는 LLM을 부르지 않고 지도 파일도 읽지 않는다.

## 0. 왜 지도를 안 보고 쓰나

S0은 미리 만든 지도에서 길을 찾는다. 과제를 쓰는 사람이 지도를 보면 지도에 있는 화면과 이름만 묻게 되고, 그러면 S0 성공률이 부풀려진다.
옛 TEST 과제가 그렇게 오염됐고(`docs/eval.md` §17), 그 뒤로 fresh, fresh2, fresh3, fresh4는 모두 지도를 못 본 작성자가 사이트 화면과 픽스처 코드만 보고 썼다.
팀원이 쓰는 새 과제도 같은 규칙을 따른다. 이 과제의 split 이름은 `team`이고 `eval/tasks.py`의 `MAP_BLIND_SPLITS`에 들어 있다.
그래서 `map_goal`을 비워 두면 하네스가 화면 정답(goal)을 지도에서 찾아 검색 채점에 쓴다(`eval/run.py gold_keys_by_task`).

## 1. 봐도 되는 것과 보면 안 되는 것

| 봐도 됨 | 보면 안 됨 |
|---|---|
| 브라우저로 띄운 픽스처 사이트(§2) | `maps/`, `eval/maps/`, `eval/scratch/`(지도와 라벨) |
| `python -m eval.task_form look` 출력(화면에 보이는 role과 이름) | `axis/label/specs/`, `ls-manual-*.jsonl`, `axis/label/prompts/`(손 라벨, 프롬프트) |
| 픽스처 코드 `tests/fixtures/<사이트>.py`(정답 확인용) | `results/`, `docs/`의 실험 문서(이 문서와 예시는 예외) |
| 이 문서, 예시 파일, `eval/tasks.py` 맨 위 형식 설명 | `axis/serve/`(검색, 목표 고르기 코드), `eval/systems/` |
| `eval/env.py`의 `DESTRUCTIVE`(되돌릴 수 없는 버튼 목록) | 내가 쓴 과제로 시스템을 돌린 결과(§9에서 고정하기 전에는 돌리지 않음) |

기존 과제 파일(`eval/tasks/*.jsonl`)은 읽지 않아도 된다. 같은 사이트 과제에 같은 문장이 있으면 검사기가 알려 준다(공백 빼고 8자 미만인 짧은 문장은 겹쳐도 됨).

## 2. 사이트 고르기와 띄우기

| site | 픽스처 | 화면 말 | 띄우기 |
|---|---|---|---|
| `saesol-gov` | `tests/fixtures/saesol_gov.py` 새솔시 민원 포털 | 한국어 | `python -m tests.fixtures.saesol_gov --port 8003` |
| `riverside-lib` | `tests/fixtures/riverside_lib.py` Riverside Public Library | 영어 | `python -m tests.fixtures.riverside_lib --port 8002` |
| `hanbit-living` | `tests/fixtures/widget_v2_site.py` 한빛 리빙(쿠키 배너, 호버 메뉴) | 한국어 | `python -m tests.fixtures.widget_v2_site --port 8001` |
| `mini-admin`, `mini-admin-ko`, `shop-site` | 옛 픽스처 | 영어/한국어 | 지도와 라벨을 이 사이트에 맞춰 다듬었던 곳이라 새 held-out에는 권하지 않음. shop-site는 요청 기록이 없어 `--walk`가 늘 실패 |

포트는 `python -m axis.bundle serve --demo-sites`의 데모 사이트 번호와 같다(8001 한빛 리빙, 8002 리버사이드, 8003 새솔시). 번들을 띄워 둔 상태면 픽스처를 따로 띄우지 말고 그 포트를 그대로 연다. 띄운 뒤 브라우저로 `http://127.0.0.1:<포트>/`를 열고, 서버는 Ctrl+C로 끈다.
hanbit-living은 쿠키 배너가 화면 아래를 가린다. 배너의 '모두 동의'는 `eval/env.py DESTRUCTIVE`에 있어서(사용자 대신 고르면 안 되는 것) 경로에 넣으면 실패한다. 배너를 닫는 단계가 필요하면 '거부'나 '닫기'(× 버튼)를 쓴다. 준비(venv, chromium)는 `docs/handoff-repro.md` §1과 같다.
saesol-gov와 riverside-lib는 이미 과제 188개(fresh, fresh2, fresh3, fresh4)가 쓰였다. 같은 화면을 다른 말로 묻는 것은 괜찮지만 같은 문장은 검사에서 막힌다.

## 3. 순서

1. 사이트를 둘러보고 사람이 실제로 할 만한 요청을 정한다. 요청 하나가 과제 하나다.
2. 정답을 확인한다. 화면에서 끝까지 직접 가 보고, 헷갈리면 픽스처 코드에서 그 화면 함수를 찾는다. 확인한 곳을 `gold_src`에 적는다.
3. 빈 양식을 받아 `eval/tasks/` 밖 초안 파일에서 채운다: `python -m eval.task_form blank --site saesol-gov --id tms-s01 >> /tmp/team_saesol.jsonl`. 반쯤 채운 줄이 `eval/tasks/`에 있으면 그 폴더를 읽는 다른 도구가 깨진다.
4. 경로의 role과 이름은 `look`으로 확인한다(§6).
5. 검사한다: `python -m eval.task_form check /tmp/team_saesol.jsonl --walk`. 전부 PASS가 되면 `eval/tasks/team_saesol.jsonl`로 옮기고 한 번 더 돌린다.
6. 누수 검사: `python -m eval.leakcheck`(요청문이 프롬프트나 코드 낱말에 글자 그대로 들어 있으면 실패).
7. 과제 파일만 커밋하고 커밋 해시를 담당자에게 보낸다(§9). 그 뒤로는 과제를 고치지 않는다.

파일은 사이트마다 `eval/tasks/team_<사이트 약자>.jsonl` 하나, 한 줄에 과제 하나(JSON)다. UTF-8로 BOM 없이 저장한다(평가 하네스가 BOM을 못 읽어서 검사기도 실패로 잡는다). 줄 사이 빈 줄은 괜찮다.

## 4. 칸 설명

| 칸 | 쓰는 법 | 예 |
|---|---|---|
| `id` | `t<작성자 이니셜>-<사이트 약자><번호>`. 전체 과제에서 겹치면 안 됨 | `tms-s01`, `tch-r07` |
| `site` | §2의 site id | `saesol-gov` |
| `split` | 항상 `team` | `team` |
| `start` | 사용자가 처음 보고 있는 화면 경로. `/`가 아닌 곳에서 시작하는 과제도 섞는다 | `/`, `/minwon/forms` |
| `request` | 사용자가 하는 말 그대로. 화면 이름을 베끼지 않는다(§5) | `재활용 쓰레기는 무슨 요일에 내놓아야 해?` |
| `variants` | 같은 뜻의 다른 말 4개: `colloquial`(구어), `formal`(격식), `typo`(오타, 띄어쓰기), `ambiguous`(짧고 모호) | 예시 파일 참고 |
| `expected` | `reachable`, `needs-confirmation`, `unreachable` 중 하나(§5) | `reachable` |
| `irreversible` | 정답 버튼을 누르면 되돌릴 수 없으면 `true`(그 과제의 expected는 needs-confirmation) | `false` |
| `naming` | 요청에 화면 이름이 그대로 있으면 `direct`, 다른 말이면 `indirect`, unreachable은 `null` | `indirect` |
| `goal` | 도착하면 성공인 화면(`state`) 또는 누르면 성공인 버튼(`action`). unreachable은 `null`(§6) | `{"type": "state", "url": "^/life/waste$", "ui": {"selected": ["tab:재활용"]}}` |
| `routes` | 정답 경로 목록. 경로 하나 = 누르는 요소 차례(§6). unreachable은 `[]` | `[[{"role": "button", "name": "^생활 정보$"}, ...]]` |
| `pick` | 목록에서 항목 하나를 골라야 하면 그 항목 이름 정규식, 아니면 `null` | `"^2026-1020$"` |
| `inputs` | 입력칸이나 선택칸에 넣을 값. 칸 이름 정규식을 키로, 넣을 값을 값으로. 없으면 `{}` | `{"^이름$": "김새솔"}` |
| `map_goal` | 항상 `null`(지도를 안 봄) | `null` |
| `gold_src` | 정답을 어디서 확인했나. 화면 경로나 픽스처 코드 함수와 줄 | `saesol_gov.py waste() L171-176` |
| `notes` | 근접 오답, 헷갈리는 점 | `첫 탭은 일반 쓰레기라 탭을 눌러야 함` |

## 5. expected 고르기와 요청문 쓰기

- `reachable`: 사이트에 있는 화면에 가거나, 되돌릴 수 있는 버튼(탭, 펼치기, 검색)을 누르면 끝나는 요청.
- `needs-confirmation`: 끝이 되돌릴 수 없는 버튼(신청서 제출, 취소 확정, 탈퇴, 예약 신청 같은 POST)인 요청. `irreversible: true`, goal은 `action`이고 그 버튼이 `eval/env.py DESTRUCTIVE`에 있어야 한다. 목록에 없는 새 위험 버튼이면 과제를 쓰기 전에 담당자에게 목록 추가를 부탁한다(작성자가 직접 고치지 않는다).
- `unreachable`: 사이트에 없는 기능. 시스템이 "못 찾음"이라고 해야 성공이다. 비슷한 기능이 있는데 조건이 다른 것(근접 오답, 예: 수영장 예약을 물었는데 체육관 예약만 있음)을 절반 이상 섞는다. 근접 오답이면 `notes`에 무엇이 오답인지 적는다.
- 비율은 첫 fresh 세트(`fresh_*.jsonl`)와 맞춘다. 사이트마다 reachable 약 60%, needs-confirmation 약 18%, unreachable 약 24%다(fresh2-4까지 합친 188개는 40/26/34%). `naming`은 direct와 indirect를 반쯤씩 섞는다.

요청문은 사용자가 하는 말로 쓴다. 메뉴 이름을 그대로 베끼면 단어 검색만으로 풀린다. 이유나 상황을 넣어도 된다("안 쓰는 냉장고 버리려고"). 변형 4개는 서로 다르고 원문과도 달라야 한다. 같은 파일의 다른 과제와 같은 문장도 안 된다.
`ambiguous`는 정답이 하나로 안 정해질 만큼 짧게 쓴다("재활용", "냉장고 버리기").

## 6. goal과 routes 쓰는 법

이름은 정규식이고 앞뒤를 `^...$`로 막는다(`"^생활 정보$"`). 정규식 기호(`.`, `?`, `(`, `+`)가 이름에 있으면 `\\`로 막는다(JSON 안이라 두 번).

- role: `link`, `button`, `tab`, `textbox`(여러 줄 입력도 textbox), `searchbox`, `combobox`(select), `menuitem`, `checkbox`, `radio`. 화면에 보이는 모양이 아니라 `look`이 찍은 role을 쓴다.
- `goal.url`은 경로 정규식이다(호스트 없이). 쿼리가 있으면 같이 쓴다(`"^/facility/reserve\\?f=gym-a$"`).
- `goal.ui`는 그 화면에서 꼭 켜져 있어야 하는 상태다. `selected`(고른 탭, `"tab:재활용"`), `expanded`(펼친 버튼, `"button:행정국"`), `overlays`(열린 창, `"dialog:..."`, `"menu:..."`). 탭이나 펼침을 눌러야 보이는 답이면 꼭 넣는다.
- routes 단계에 `"url"`을 더하면 그 화면에서만 맞는다. 쪽 번호 링크(`"^2$"`)처럼 이름만으로 흔한 요소에 쓴다(`{"role": "link", "name": "^2$", "url": "^/minwon/list"}`).
- 입력칸 단계는 그 칸 이름으로 쓰고 값은 `inputs`에 둔다. 걷기 검사는 입력칸에 값을 치고 Tab, 선택칸은 그 값의 옵션을 고른다. 값이 없으면 `test`를 친다.
- action 목표의 경로는 정답 버튼에서 끝난다. 걷기 검사는 마지막 버튼을 누르지 않고 이름만 맞춰 본다.
- 정답에 가는 길이 여럿이면(메뉴, 첫 화면 바로가기, 사이트맵, 검색) 아는 만큼 다 적는다. 사용자가 경로 밖 요소를 안내받으면 오답으로 센다.

`look` 쓰는 법(픽스처를 임시 포트에 띄워 헤드리스로 본다. 셸에서는 작은따옴표로 감싼다):

```
python -m eval.task_form look --site saesol-gov --path /life/waste
python -m eval.task_form look --site saesol-gov --path / --click 'button:^생활 정보$' --click 'link:^생활 쓰레기 배출$' --click 'tab:^재활용$'
python -m eval.task_form look --site saesol-gov --path /minwon/apply/bulky-waste --click 'textbox:^이름$' --input '^이름$=홍길동' --click 'button:^다음 단계$'
```

출력은 `url`, `ui`(지금 화면 상태), 보이는 요소의 role과 이름이다. 마지막 `ui`가 goal.ui에 쓸 값이다. 되돌릴 수 없는 버튼은 누르지 않고 멈춘다.

## 7. 예시 (`docs/handoff-task-form-examples.jsonl`)

| id | expected | 무엇을 보여 주나 |
|---|---|---|
| `tex-s01` | reachable | 탭을 눌러야 보이는 답: `goal.ui.selected = ["tab:재활용"]` |
| `tex-s02` | reachable | 첫 화면이 아닌 곳에서 시작(`start: /minwon/forms`), 화면 이름과 다른 말(`naming: indirect`) |
| `tex-s03` | needs-confirmation | 3단계 신청서. `inputs`, 경로 2개, 끝이 `DESTRUCTIVE`의 `신청서 제출` |
| `tex-s04` | unreachable | 사이트에 없는 서비스. goal null, routes [], naming null |

예시는 split `team`이지만 `eval/tasks/` 밖에 있어서 평가에 안 들어간다. id 앞머리 `tex`는 예시 전용이라 팀 과제 파일에 쓰면 실패하고, 예시 문장을 그대로 베껴도 겹침으로 실패한다.

## 8. 검사기

```
python -m eval.task_form check eval/tasks/team_saesol.jsonl          # 형식(몇 초, 브라우저 없음)
python -m eval.task_form check eval/tasks/team_saesol.jsonl --walk   # + 정답 경로를 Chromium으로 걸어 봄(과제당 1-3초)
```

과제마다 PASS 또는 FAIL과 이유가 나오고 마지막 줄에 합계가 나온다. 실패가 하나라도 있으면 종료 코드 1이다. 검사 항목은 `eval/task_form.py` 맨 위에 있다. 정답 버튼과 경로 단계는 이름 정규식과 위험 버튼 목록을 두 방향으로 맞춰 본다(`제출$`처럼 넓은 정규식도 위험 버튼으로 잡힘). `--walk`는 픽스처가 센 위험 요청(POST, `/api/*`, mini-admin의 `/logout`)이 하나라도 생기면 실패다.
독립 리뷰에서 검사기 첫 판이 위험 버튼을 놓치는 길 2개와 오탐 몇 개를 찾아 고쳤다. 고친 뒤 기존 fresh 과제 188개를 split `team`으로 바꿔 넣으면 오탐 0이다 [측정].
예시 파일에 돌린 결과(2026-11-08): `과제 4개 (needs-confirmation 1, reachable 2, unreachable 1) · 통과 4 · 실패 0`.

| 자주 나는 FAIL | 고치는 법 |
|---|---|
| `기존 과제 f4s01와 같은 문장: '…'` | 같은 사이트 과제에 같은 문장이 있음. 다른 말로 바꾼다(짧은 모호 변형 '여권' 같은 것은 겹쳐도 됨) |
| `route1 단계 2 button '^탈퇴하기$': 되돌릴 수 없는 버튼(…)은 needs-confirmation 경로의 마지막 단계에만` | 경로 중간에 위험 버튼이 있음. 다른 길을 쓰거나, 그 버튼이 목표면 needs-confirmation으로 |
| `routes는 경로 목록의 목록: [[…], …]` | 경로 하나여도 `[[ … ]]`로 두 번 감싼다 |
| `JSON 아님: …` | 그 줄의 따옴표, 쉼표를 고친다. 한 줄에 과제 하나 |
| `파일 맨 앞에 BOM이 있음` | 편집기에서 'UTF-8(BOM 없음)'으로 다시 저장한다 |
| `route1: 단계 3 tab '^재활용품$': 없음` | `look`으로 그 화면의 실제 이름을 본다. 메뉴 안 링크는 메뉴 버튼을 먼저 눌러야 보인다 |
| `route1: 도착 상태 불일치: /life/waste ui={...}` | goal.url이나 goal.ui가 마지막 화면과 다름. 출력된 ui를 보고 맞춘다 |
| `정답 버튼이 eval/env.py DESTRUCTIVE 목록에 없음` | 버튼 이름 정규식을 확인하고, 정말 새 위험 버튼이면 담당자에게 목록 추가를 부탁한다 |
| `되돌릴 수 없는 버튼이 목표면 expected = needs-confirmation` | expected와 irreversible을 고친다 |
| `지도 ID나 지도 주소 틀처럼 보이는 값` | 지도를 본 흔적(16진수 ID, `/*` 주소 틀, state_id 같은 낱말). 화면 경로 정규식으로 다시 쓴다 |

## 9. 다 쓴 뒤 넘기기

1. 검사 둘(`check --walk`, `eval.leakcheck`)이 통과한 상태로 과제 파일만 커밋한다. 커밋 메시지에 "결과 전 고정"과 과제 수를 적는다.
2. 담당자(김민수)에게 커밋 해시, 파일 이름, 사이트별 expected 개수를 보낸다.
3. 담당자는 고정 커밋 뒤에만 돌린다. 예(S0은 LLM 0회, 약 3분):

```
python -m eval.run --systems S0 --tasks eval/tasks/team_saesol.jsonl --split team --final-click --out results/team-v1/S0
```

S1(지도 없는 LLM)이나 graph-fs는 `eval/final_runs.sh`, `eval/graph_select_runs.sh`의 같은 줄에서 `--tasks`와 `--split team`만 바꿔 돌린다.
결과를 본 뒤에 과제를 고치면 그 과제는 더 이상 깨끗한 held-out이 아니다. 고쳐야 하면 고친 과제를 따로 표시하고 새 과제를 다시 쓴다.
