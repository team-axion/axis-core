# 최종 보고서 초안 (ACL 형식, 한국어)

작성 2026-11-06, 브랜치 `feat/final-report`. 마감 2026-12-12.

## 빌드

```
cd report
/Users/neuron.bot/gradproject/AXIS/.venv/bin/python make_tables.py   # results/*.json -> tables/*.tex (LLM 0회, 몇 초)
(cd .. && python tools/make_numbers.py && python tools/render_numbers.py)   # results/ -> results/numbers.json -> numbers.tex (본문 \nm{키})
xelatex main && bibtex main && xelatex main && xelatex main          # -> main.pdf
```

- 필요: TeX Live의 `xelatex`, `kotex`(xetexko), `fontspec`, `adjustbox`, `booktabs`, `natbib`. 2026-11-06 이 맥(TeX Live 2026)에서 확인.
- 글꼴: 라틴 TeX Gyre Termes, 한글 본문 KoPubWorld 바탕체(Medium/Bold), 한글 산/고정폭 은돋움, 고정폭 Inconsolata.
  KoPubWorld 바탕체만 시스템 설치가 필요하다(저장소에 안 넣음, 이 맥은 `~/Library/Fonts`). 없으면 `\IfFontExistsTF`로 은바탕으로 빌드되니 `pdffonts main.pdf`로 어느 쪽인지 확인.
  다른 글꼴로 바꾸려면 `main.tex`의 `\setmainhangulfont` 부분만 바꾼다.
- `acl.sty`, `acl_natbib.bst`: 공식 [acl-org/acl-style-files](https://github.com/acl-org/acl-style-files) 커밋 `d5adc82`에서 그대로 복사(수정 없음).
  ACL 공식 템플릿 `acl_lualatex.tex`도 "LuaLaTeX와 XeLaTeX 둘 다 된다"고 적혀 있다. 지금은 `[preprint]`(이름 표시 + 쪽 번호). 제출 규칙에 맞게 `[final]`로 바꿀 것.
- 산출물(`main.pdf`, `*.aux`, `*.log` …)은 git에 안 넣는다(`report/.gitignore`).

## 파일

| 파일 | 내용 |
|---|---|
| `main.tex` | 본문. 초록, 서론, 관련 연구, 시스템, 실험 설정, 결과(RQ1 성공률, 확인/도달 불가 과제, 목표 고르기에 그래프, 지도 안내가 놓친 과제(오라클 표 `tab:ladder`, 본문 안 표, 숫자는 `\nm`), 빌더 템플릿 고침과 fresh4, 평가 사용자 고침(v2/v3), 안전과 확인 대상, 확인 대상 묶기와 fresh5 판정(본문 안 표 `tab:fresh5`, 숫자는 `\nm`), 비용/지연/결정성, RQ2, 실사이트), 분석, 결론, 한계, 윤리 (2026-11-08 narrative-v3, 2026-11-10 narrative-v4에서 다시 씀) |
| `make_tables.py` | 표 10개를 결과 파일에서 다시 계산(`eval.compare`, `eval.rq2`, `eval.stats` 함수 그대로). 본문에 넣는 것은 `final`(final-v1 fresh) 하나이고(`gsel`은 2026-11-10 narrative-v4에서 8쪽을 맞추려고 본문에서 뺌, 숫자는 본문 글에 남김), 나머지(`gsel`, `labeler`, 옛 TEST rq1, determinism, safety, ko, rq2_noise, rq2_labels, stale)는 만들기만 한다. 표 숫자는 손으로 안 옮겼다 |
| `tables/*.tex` | 생성된 표(손으로 고치지 말 것) |
| `numbers.tex` | 본문 숫자 매크로 `\nm{키}`(`tools/render_numbers.py`가 `results/numbers.json`에서 생성, 손으로 고치지 말 것) |
| `figures/` | `rq2-noise.pdf`(2026-11-08 narrative-v3에서 본문에서 뺌), `mini-admin-route.pdf`(`docs/figures/*.svg`를 `rsvg-convert -f pdf`로 변환, 2026-11-10 narrative-v4에서 8쪽을 맞추려고 본문에서 뺌, 파일은 남김), 위젯 화면 `w1-…png`, `w6-…png`(`docs/demo-assets/` 복사, 본문은 `trim`/`clip`으로 패널과 버튼 부분만 한 단 그림에 씀) |
| `refs.bib` | 항목 20개, 본문 인용 18개(WebLINX는 2026-11-07, Agent Workflow Memory는 2026-11-08 8쪽을 맞추며 본문에서 뺌). 2026-11-07 WebNavigator, PageGuide, GuideWeb을 arXiv 초록으로 확인해 더함. arXiv 항목은 2026-11-06 arXiv API로 제목/저자 확인. 그 밖(Crawljax, BM25, Wilson, McNemar, WoB)은 잘 알려진 출판 정보 |

## 숫자 출처 규칙

- 본문 결과 숫자는 `\nm{키}`로만 쓴다(2026-11-06 feat/wave3b-numbers). 키와 출처는 `results/numbers.json`, `python -m tests.test_numbers`가 초록과 결과~한계 구간(`% numbers:check-begin/end`)에 손으로 적은 숫자가 있으면 실패한다. 헤드라인은 final-v1 fresh(`fresh.*`, 개발 중에 본 과제, 평가 사용자 규칙 v2), 최종 구성 graph-fs는 `gsel.*`/`gsfresh.*`/`rr.*`(실사이트 재생), 실패 분석은 `ra.*`, 빌더 템플릿 고침(fresh4)은 `bt.*`, 사용자 규칙 v2/v3는 `hs.*`, design-v2 1단계 닫힌 선택지 대조는 `dv1.*`, 2단계 확인 대상 묶기는 `dv2.*`, fresh5 한 번 판정은 `f5.*`, 지도 쪽 확인 없는 위험 클릭 합은 `msafe.*`(2026-11-10부터 fresh5와 design-v2 변형 포함), TEST 절은 `oldtest.*`, 실사이트 HAR 재생은 `realsite.*`.
- gov.uk 쇼케이스(eval.md §6.2)는 robots 해석기 사고 전 실행이라 숫자를 안 썼다(본문 [TODO]).
- 2026-11-06 숫자 감사(feat/numcheck): 본문/표 숫자를 `docs/*`와 `results/`에 다시 맞춤. 표 8개는 `make_tables.py`로 다시 만들어 바이트 단위로 같았다(안전 표 캡션만 고침). 고친 것은 `docs/decisions-log.md` 2026-11-06 feat/numcheck.
- 주장 태그: 본문의 [판단]/[추론](`\judg`/`\infer`)은 제출본에서 꺼져 있다(`\showtagsfalse`, 2026-11-06 feat/polish-v2). 태그가 붙은 문장도 "본다", "추정한다"처럼 확신 정도를 본문 말로 적는다. 초안 검토 때만 `\showtagstrue`로 켠다.

## 팀이 채울 것 (본문에 [TODO]는 없음, 2026-11-07)

1. 연락 이메일, 감사의 글(본문에서 뺐음, 제출 형식에 필요하면 넣을 것). 저자 이름은 채움.
2. 실사이트: 11/6 HAR 재생 결과와 graph-fs 지도 재생 결과(`results/realsite-replay`)를 본문에 넣었다. 브라우저로 다시 재생하려면 HAR를 다시 받아야 한다.
3. Qwen3.5-9B 공식 인용(기술 보고서/모델 카드). 정확한 가중치는 채움: 2026-11-06 서버 `/v1/models`의 root `cyankiwi/Qwen3.5-9B-AWQ-4bit`(vLLM, 최대 문맥 8,192) → 본문 각주. 실험 때 값은 결과 파일에 없어서(서빙 이름 `qwen35-9b`만) 같은 가중치였는지 팀이 확인할 것.
4. 상용 제품 투어/온보딩 도구 관련 연구(확인 가능한 문헌만).
5. 실제 사용자 연구를 할지(한계 절).
6. 주 결과를 S1 프롬프트 v3로 둘지 v3n으로 둘지(review-1 §8-1). 지금 본문은 v3를 주 결과로 두고 v3n을 표와 안전 절에 같이 보고한다.
