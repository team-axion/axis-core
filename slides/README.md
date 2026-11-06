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
- `midterm.pptx`는 **그림 기반**이다: 슬라이드마다 렌더 PNG 한 장 + 발표자 노트 + 그림 대체 글자(슬라이드 제목). PowerPoint/Keynote에서 노트를 보며 발표할 수 있지만 글자는 못 고친다(고칠 곳은 `build.py`). 이유는 `docs/decisions-log.md` wave3c.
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
- 결과는 측정값 그대로 쓴다. 성공률은 지도 없는 LLM(S1)이 지도(S0, S0+L+R)보다 높고(주 결과는 fresh held-out, 키 `fresh.*.succ.pct`), LLM 호출/지연/반복 간 변동/위험 표시는 S0 쪽이 작거나 낫다. 승패 말(이긴다/진다)과 장마다 붙이는 구호형 제목은 쓰지 않는다(문체 규칙: `docs/polish-v2.md`).
- 대본이 가리키는 자리를 지킨다: 3장·7장 그림은 오른쪽, 10장 확인 창 그림은 왼쪽.

## 슬라이드 순서

| # | 제목 | 주 출처 |
|---|---|---|
| 1 | 표지 | - |
| 2 | 문제 | - |
| 3 | 아이디어 (지도는 미리, 클릭은 사람이) | demo-assets/w1 |
| 4 | 한 장 요약 | eval §0, §12-14 |
| 5 | 구성 | README, pipeline, demo §5 |
| 6 | 스키마 axis-graph/1 | figures/before_after.png |
| 7 | 빌더 v0.1 | builder-v01 §0, §3, §4 |
| 8 | 파이프라인/게이트 | pipeline §1, §5, eval §13.1 |
| 9 | 라벨러 + 검색 | labeler §3.2, §3.4, §3.5 |
| 10 | 위젯/보안 | review-1 §0, §4, §9 |
| 11 | RQ1 평가 설계 | eval §2-5, §11 |
| 12 | RQ1 성공률 | eval §11.2 |
| 13 | RQ1 실패 분석 | eval §7, §11.2 |
| 14 | 비용/지연/결정성 | eval §12 |
| 15 | 위험 표시 (한국어 UI) | eval §14, review-1 §3.1a |
| 16 | RQ2 노이즈 | eval §13 |
| 17 | RQ2 낡은 지도 | eval §13.1 |
| 18 | 타당성 위협 | eval §8, §15, review-1 §3 |
| 19 | 라이브 데모 계획 | demo §2 |
| 20 | 12/12까지 | eval §15 |
