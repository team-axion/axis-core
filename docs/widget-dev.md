# 위젯 디자인 고치기

모양은 `widget/axis-widget.css`, 동작과 마크업은 `widget/axis-widget.src.js`에서 고친다.
`widget/axis-widget.js`와 `extension/axis-widget.js`는 **만들어진 파일**이라 직접 고치지 않는다(서버와 확장이 읽는 파일이라 커밋은 한다).

```
python tools/build_widget.py            # 한 번 빌드(css 합치기 + extension 사본 갱신)
python tools/build_widget.py --watch    # 저장할 때마다 자동 빌드
python tools/build_widget.py --check    # 최신이 아니면 exit 1 (sync_extension --check에도 포함)
```

## 디자인 작업 순서

1. 서버: `python -m axis.bundle serve --demo-sites`(서버는 `/widget.js`를 `no-store`로 요청 때마다 읽는다).
2. 다른 터미널에서 `python tools/build_widget.py --watch`.
3. `http://127.0.0.1:8000/`을 열고 `axis-widget.css`를 고친 뒤 새로고침.

## CSS 안내

- 맨 위 `:host` 변수가 색·그림자·글꼴이다. 브랜드 색은 `team-axion/AXIS`의 `brand/colors.css` 값(`--point`, `--ring`, `--brand-ink`).
- 쌓임 순서: 테두리 ...644 < 말풍선 ...645 < 버튼·패널·카드 ...646 < 확인 창 ...647.
- 글자 16px 이상(보조 13px 이상), 대비 4.5:1 이상. `tests/test_ui_a11y.py`가 대비를 잰다.
- 런처 로고 SVG는 마크업이라 `axis-widget.src.js`의 `.fab` 버튼 문자열 안에 있다.
- 선언은 한 줄에 하나로 쓴다(빌드가 줄을 합친다). 주석은 `/* */`로 써도 빌드에서 빠진다.
