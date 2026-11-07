"""데모용 겉모습(스킨): 평가 픽스처의 DOM과 글자는 그대로 두고 <style> 블록 하나만 더하거나 바꾼다.

- 기본은 끔. 평가(eval/env.py), 테스트, 빌더는 serve() 기본값이라 HTML 바이트가 예전과 같다(tests/test_demo_skins.py가 증명).
- 데모 명령만 --skin으로 켠다(docs/demo.md §1). 스킨 CSS는 tests/fixtures/skins/<이름>.css.
- 글자를 만드는 ::before/::after content는 쓰지 않는다(접근성 이름이 바뀜). 장식은 content:"" + 배경만.
"""
from __future__ import annotations

from pathlib import Path

DIR = Path(__file__).with_name("skins")
ID = "axis-demo-skin"


def block(name: str) -> str:
    return f'<style id="{ID}">{(DIR / f"{name}.css").read_text(encoding="utf-8")}</style>'


def apply(html: str, name: str | None) -> str:
    """name이 있으면 첫 </head> 앞에 스킨 블록을 넣는다. </head>가 없는 응답(맨 404 글자 등)은 그대로."""
    if not name or "</head>" not in html:
        return html
    return html.replace("</head>", block(name) + "</head>", 1)


def strip(html: str) -> str:
    """증명용: 스킨 블록을 뺀다."""
    i = html.find(f'<style id="{ID}">')
    if i < 0:
        return html
    j = html.index("</style>", i) + len("</style>")
    return html[:i] + html[j:]
