# 중간보고 슬라이드 (2026-11-21, 초안 11/16)

20장(16:9, 한국어) + 발표 대본 `script.md`. 원본은 1920x1080 HTML `deck/index.html` 하나이고, 발표용 `midterm.pdf`와 `midterm.pptx`는 거기서 뽑는다.
슬라이드는 손으로 고치지 말고 `build.py`(내용·배치), `deck/deck.css`·`deck/tokens.css`(모양), `script.md.tmpl`(발표자 노트, `script.md`는 여기서 생성)을 고친 뒤 다시 빌드한다.

## 빌드

```
python tools/make_numbers.py && python tools/render_numbers.py   # results/ -> results/numbers.json -> script.md (프로젝트 venv)
python slides/build.py        # -> slides/deck/index.html (표준 라이브러리만, numbers.json sha256을 meta에)
python slides/export.py       # -> slides/midterm.pdf + slides/render/slide-NN.png(git 무시) + 넘침 검사, 문제 0이어야 함 (프로젝트 venv: playwright)
python3 -m venv slides/.venv && slides/.venv/bin/pip install -r slides/requirements.txt   # 한 번 (.venv는 git 무시)
slides/.venv/bin/python slides/make_pptx.py   # -> slides/midterm.pptx (그림 기반, 노트 = script.md의 '## N.' 절)
python slides/check.py        # (선택) 검사만, 파일은 안 씀
```

- 발표는 `midterm.pdf`(글꼴 내장, 1920x1080 한 쪽 = 한 장)를 전체 화면으로 여는 것이 기본이다. `deck/index.html`은 브라우저에서 바로 봐도 되고(슬라이드가 창 너비에 맞게 줄어듦, 스크립트 없음), 인쇄하면 같은 PDF가 나온다.
- `midterm.pptx`는 **그림 기반**이다(워크트리에 `slides/.venv`가 없으면 main 체크아웃의 `slides/.venv/bin/python`으로 돌려도 된다, python-pptx 1.0.2 같음): 슬라이드마다 렌더 PNG 한 장 + 발표자 노트 + 그림 대체 글자(슬라이드 제목). PowerPoint/Keynote에서 노트를 보며 발표할 수 있지만 글자는 못 고친다(고칠 곳은 `build.py`). 이유는 `docs/decisions-log.md` wave3c.
- 글꼴: 본문과 제목 Pretendard(설치 필요, 이 맥은 `~/Library/Fonts`), 숫자 SF Mono(macOS 기본). 없으면 Apple SD Gothic Neo / Menlo로 대체된다. `export.py`는 Pretendard를 못 찾으면 문제로 센다. `pdffonts slides/midterm.pdf`로 무엇이 들어갔는지 본다.
- `export.py`/`check.py` 검사: 슬라이드 크기(1920x1080), 슬라이드 밖으로 나간 요소, 상자를 넘친 글자, 꼬리 줄(출처, 쪽 번호)과 겹친 본문, 못 읽은 그림, 장 수(20).
- 디자인 린트(Hallmark): `PATH=<node 18+>:$PATH HALLMARK_PUPPETEER=<puppeteer-core가 설치된 폴더> node ~/gradproject/tools-ext/hallmark/skills/hallmark/scripts/sloplint.mjs slides/deck --genre editorial --render`. 렌더 단계에 `puppeteer-core`가 필요해서 저장소 밖 `~/gradproject/tools-ext/hallmark-deps`에 설치해 두었다(프로젝트 의존성 아님). 스크린샷은 `slides/deck/.hallmark/`(git 무시).

## 모양 (Hallmark 테마 Almanac)

- 연한 청회색 종이(`--color-sheet`) 위 남색 잉크, 제목 아래 굵은 선 하나, 나머지는 가는 선. 모서리 0, 그림자 없음, 상자 대신 선과 종이 한 단계(`.well`). 표지·실험 요약·마무리(1, 4, 20)는 잉크 띠(어두운 배경).
- 색 하나(자홍 `--color-accent`)는 **위험/되돌릴 수 없음과 지도·위젯 버그**에만 쓴다. S0/S0+L+R/S1은 색이 아니라 명도와 모양으로 구분: S0 진한 잉크, S0+L+R 회색, S1 외곽선(속 빈 막대/네모).
- 숫자는 SF Mono(tabular), 글은 Pretendard. 크기는 모두 1920 기준 슬라이드 px(`--u` = 슬라이드 너비/1920)라 어떤 화면 너비에서도 같은 비율로 그려진다.
- 차트는 HTML/SVG로 데이터에서 바로 그린다(가로 막대 `hbars`, 꺾은선 `line_chart`). 값은 numbers.json 키로만 받는다.

## 내용 규칙

- 결과 숫자는 손으로 적지 않는다: `build.py`는 `F("{{키}}")`/`V("키")`, 차트 행에는 키 이름, 대본은 `{{키}}`로 `results/numbers.json`(`tools/make_numbers.py`가 `results/`에서 계산, 키마다 출처)을 쓴다. `python -m tests.test_numbers`가 결과 슬라이드와 대본에 키가 아닌 숫자가 있거나, 차트 값 자리에 숫자를 손으로 적었거나, `deck/index.html`·`midterm.pptx`가 지금 numbers.json으로 빌드되지 않았으면 실패한다. 데모 슬라이드(19)는 `docs/demo.md` §2 대본. 슬라이드마다 아래 '출처' 줄은 사람이 읽는 위치 안내.
- 그림은 `docs/figures/*.png`, `docs/demo-assets/*.png` 그대로(`deck/index.html`에서 상대 경로 `../../docs/...`).
- 결과는 측정값 그대로 쓴다. 주 결과는 final-v1 fresh(키 `fresh.*`, stop 340 에피소드): 성공률은 지도 없는 LLM(S1)이 지도 쪽(S0, S0+L+R, S0+G)보다 높고, LLM 호출과 지연은 LLM을 부르지 않는 S0가 작다. 결과를 보지 않은 fresh5 한 번 판정(키 `f5.*`)에서는 graph-fs, LMWF, S1의 전체 성공이 구분되지 않고 reachable은 S1 쪽이 높다(구간 위 끝이 0에 가까움). 지도 쪽의 분명한 차이는 확인 없는 위험 클릭이다. 확인 대상 묶기(키 `dv2.*`)의 fresh4 이득은 본 세트 값으로만 쓰고 fresh5에서 재현되지 않았다고 적는다. 지도 쪽 위험 클릭 0은 정답 위험 버튼 도달(키 `fresh.*.nc_gold`, v3 `hs.v3.*.nc_gold`)과 확인 뒤 다른 대상(`ra.B0.nc_wrong_same`, `bt.*.final.other`)과 같이 적는다. 승패 말(이긴다/진다)과 장마다 붙이는 구호형 제목은 쓰지 않는다(문체 규칙: `docs/polish-v2.md`).
- 대본이 가리키는 자리를 지킨다: 3장 그림은 오른쪽, 8장 확인 창 그림은 왼쪽, 12장 막대는 왼쪽, 14장 닫힌 선택지 상자는 오른쪽 아래, 15장 비용 열은 오른쪽, 16장 고친 것 상자는 오른쪽.

## 슬라이드 순서

2026-11-10 narrative-v4에서 다시 짰다(narrative-v3 구성에 design-v2 2단계 확인 대상 묶기와 fresh5 한 번 판정을 더함. 옛 12장 '목표 고르기에 그래프 쓰기'는 12장 아래 글 한 줄로, 옛 15장 '비용, 지연, 결정성'은 15장 fresh5 표의 비용과 지연 열로 합침). 결정과 이유는 `docs/decisions-log.md` feat/narrative-v4, 바뀐 숫자와 문장은 `docs/narrative-v4.md`와 `results/narrative-v4/`.

| # | 제목 | 주 출처 |
|---|---|---|
| 1 | 표지 | - |
| 2 | 풀려는 문제 | - |
| 3 | 동작 방식 | demo-assets/w1 |
| 4 | 실험 요약 | eval §18 (final-v1), reachable-analysis §0, design-v2-step2 §0, results/fresh5-judge |
| 5 | 시스템 구성 | README, pipeline, demo §5 |
| 6 | 지도 스키마 axis-graph/1 | figures/before_after.png |
| 7 | 빌더와 지도 파이프라인 | map-completeness §0, builder-coverage §0, pipeline §5, eval §16.2 |
| 8 | 위젯과 보안 | security, graph-select §1, design-v2-step2 §3 |
| 9 | RQ1 실험 설정 | eval §2-5, §17-18, harness-select §2, builder-templates §0, fresh5 |
| 10 | RQ1 결과: 성공률 | eval §18 (final-v1), harness-select §5-6 |
| 11 | 기대 결과별 성공률 | review-3 §3.4, harness-select §6 |
| 12 | 지도 안내가 놓친 과제 | reachable-analysis §0, §3.3, §4, graph-stage3 §2 |
| 13 | 빌더 템플릿 고침과 fresh4 | builder-templates §0, §3-5 |
| 14 | 확인 대상 묶기와 fresh4 | design-v2-step2 §0, §4, design-v2-step1 §0 |
| 15 | fresh5 판정: 성공, 비용, 지연 | results/fresh5-judge, decisions-log eval/fresh5-judge, fresh5 |
| 16 | 위험 버튼과 확인 대상 | eval §18, reachable-analysis §3.4, builder-templates §5.1, design-v2-step2 §4, results/fresh5-judge |
| 17 | RQ2 결과: 지도 품질과 라벨 | eval §13, graph-accuracy §0, labeler §3, labeler-v1 §0 |
| 18 | 타당성 위협 | reachable-analysis §4, design-v2-step2 §1, fresh5 §4, harness-select §1 |
| 19 | 라이브 데모 (3분) | demo §2 |
| 20 | 12/12까지 남은 일 | reachable-analysis §6.1, §7, design-v2-step2 §5 |
