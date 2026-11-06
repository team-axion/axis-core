# 중간보고 슬라이드 (2026-11-21, 초안 11/16)

`midterm.pptx` 20장(16:9, 한국어) + 발표 대본 `script.md`. 슬라이드는 손으로 고치지 말고 `build.py`(내용·배치)와 `script.md.tmpl`(발표자 노트, `script.md`는 여기서 생성)을 고친 뒤 다시 빌드한다.

## 빌드

```
python tools/make_numbers.py && python tools/render_numbers.py   # results/ -> results/numbers.json -> script.md (프로젝트 venv)
python3 -m venv slides/.venv && slides/.venv/bin/pip install -r slides/requirements.txt   # 한 번 (.venv는 git 무시)
slides/.venv/bin/python slides/build.py     # -> slides/midterm.pptx (노트 = script.md의 '## N.' 절)
slides/.venv/bin/python slides/check.py     # 글자 넘침/슬라이드 밖 검사, 문제 0이어야 함 (아니면 종료 코드 1)
bash slides/render.sh                       # (선택) LibreOffice -> slides/render/midterm.pdf + slide-NN.png (git 무시), DPI=80 으로 크기 조절
```

- 프로젝트 venv(`/Users/neuron.bot/gradproject/AXIS/.venv`)에 python-pptx가 없어서 슬라이드 전용 venv를 따로 둔다(설치는 python-pptx 하나, Pillow/lxml은 그 의존성).
- `check.py`는 실제 글꼴(Apple SD Gothic Neo) 폭으로 줄을 나눠 필요한 높이를 계산한다(PowerPoint 줄 간격 1.2배 근사). 경계에 걸친 상자는 렌더링으로 눈으로도 본다.
- `render.sh`: 이 맥의 headless LibreOffice는 시스템 글꼴을 못 봐서 한글이 통째로 빠진다. 그래서 임시 프로필의 `user/fonts`에 글꼴을 복사해서 변환한다. LibreOffice는 한글/영문 사이에 공백을 조금 더 넣어 그리는데(예: "문제 :") PowerPoint/Keynote에서는 안 생긴다.

## 내용 규칙

- 결과 숫자는 손으로 적지 않는다: `build.py`는 `F("{{키}}")`/`V("키")`, 대본은 `{{키}}`로 `results/numbers.json`(`tools/make_numbers.py`가 `results/`에서 계산, 키마다 출처)을 쓴다. `python -m tests.test_numbers`가 결과 슬라이드와 대본에 키가 아닌 숫자가 있으면 실패한다. 데모 슬라이드(19)는 `docs/demo.md` §2 대본. 슬라이드마다 아래 '출처' 줄은 사람이 읽는 위치 안내.
- 차트는 그림이 아니라 PowerPoint 차트(값을 고칠 수 있음). 그림은 `docs/figures/*.png`, `docs/demo-assets/*.png` 그대로.
- 결론은 정직하게: 성공률은 지도(S0, S0+L+R)가 지도 없는 LLM(S1)에 진다(헤드라인은 fresh held-out, 키 `fresh.*.succ.pct`). 지도가 이기는 축은 비용/지연/결정성/위험 표시.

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
