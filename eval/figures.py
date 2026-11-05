"""문서용 작은 SVG 그림(외부 의존 없음, matplotlib 없음). 표 보기는 같은 숫자의 summary.md 표.

line_chart: 노이즈 비율 -> 성공(선 + seed 간 sd 막대), bar_ci: 변형별 성공률 + Wilson 95% 구간 가로 막대.
색은 범주 순서 고정(파랑, 주황, 청록, 노랑), 글자는 색 없이 회색 계열, 점마다 <title>(마우스 올리면 값).
"""
from __future__ import annotations

from html import escape
from pathlib import Path

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
INK, MUTED, GRID, SURFACE = "#1f1f1e", "#6b6a64", "#e4e3de", "#ffffff"
FONT = 'font-family="system-ui, -apple-system, sans-serif"'


def _svg(w: int, h: int, body: list[str], title: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{escape(title)}">\n<rect width="{w}" height="{h}" fill="{SURFACE}"/>\n'
            f'<text x="16" y="24" {FONT} font-size="14" font-weight="600" fill="{INK}">{escape(title)}</text>\n'
            + "\n".join(body) + "\n</svg>\n")


def line_chart(series: dict[str, list[tuple[float, float, float]]], path: Path, title: str, xlabel: str, ylabel: str,
               w: int = 720, h: int = 400) -> Path:
    """series: 이름 -> [(x, y 0-1, sd 0-1)]. y축 0-100% 고정."""
    l, r, t, b = 64, 150, 44, 52
    pw, ph = w - l - r, h - t - b
    xmax = max(x for pts in series.values() for x, _, _ in pts) or 1
    X = lambda x: l + pw * x / xmax  # noqa: E731
    Y = lambda y: t + ph * (1 - y)  # noqa: E731
    out = []
    for v in (0, .25, .5, .75, 1):
        out.append(f'<line x1="{l}" x2="{l + pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text x="{l - 8}" y="{Y(v) + 4:.1f}" {FONT} font-size="11" fill="{MUTED}" text-anchor="end">{v:.0%}</text>')
    xs = sorted({x for pts in series.values() for x, _, _ in pts})
    for x in xs:
        out.append(f'<text x="{X(x):.1f}" y="{t + ph + 18}" {FONT} font-size="11" fill="{MUTED}" text-anchor="middle">{x:g}</text>')
    out.append(f'<line x1="{l}" x2="{l + pw}" y1="{t + ph}" y2="{t + ph}" stroke="{MUTED}" stroke-width="1"/>')
    out.append(f'<text x="{l + pw / 2}" y="{h - 12}" {FONT} font-size="12" fill="{MUTED}" text-anchor="middle">{escape(xlabel)}</text>')
    out.append(f'<text transform="translate(16 {t + ph / 2}) rotate(-90)" {FONT} font-size="12" fill="{MUTED}" '
               f'text-anchor="middle">{escape(ylabel)}</text>')
    marks = [(X(x), Y(y)) for pts in series.values() for x, y, _ in pts]
    placed: list[tuple[float, float]] = []
    for i, (name, pts) in enumerate(series.items()):
        c = SERIES[i % len(SERIES)]
        pts = sorted(pts)
        d = " ".join(f"{'M' if j == 0 else 'L'}{X(x):.1f},{Y(y):.1f}" for j, (x, y, _) in enumerate(pts))
        out.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="2"/>')
        for x, y, sd in pts:
            if sd:
                out.append(f'<line x1="{X(x):.1f}" x2="{X(x):.1f}" y1="{Y(min(1, y + sd)):.1f}" y2="{Y(max(0, y - sd)):.1f}" '
                           f'stroke="{c}" stroke-width="1.5"/>')
            out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="4.5" fill="{c}" stroke="{SURFACE}" stroke-width="2">'
                       f'<title>{escape(name)} rate={x:g}: {y:.1%}' + (f' ± {sd:.1%}' if sd else '') + '</title></circle>')
        tx, ty = X(pts[-1][0]) + 10, Y(pts[-1][1]) + 4
        # 직접 라벨이 다른 라벨/점과 겹치면 아래로 비킴
        while any(abs(ty - py) < 14 and abs(tx - px) < 80 for px, py in placed) or \
                any(abs(ty - 4 - my) < 9 and tx - 12 < mx < tx + 80 for mx, my in marks):
            ty += 14
        placed.append((tx, ty))
        out.append(f'<text x="{tx:.1f}" y="{ty:.1f}" {FONT} font-size="12" fill="{INK}">{escape(name)}</text>')
    # 범례(직접 라벨과 같이: 색만으로 구분하지 않게)
    for i, name in enumerate(series):
        y = t + 8 + i * 20
        out.append(f'<rect x="{w - r + 24}" y="{y - 8}" width="14" height="4" rx="2" fill="{SERIES[i % len(SERIES)]}"/>')
        out.append(f'<text x="{w - r + 44}" y="{y}" {FONT} font-size="12" fill="{INK}">{escape(name)}</text>')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_svg(w, h, out, title), encoding="utf-8")
    return path


def bar_ci(rows: list[tuple[str, float, float, float, int]], path: Path, title: str, w: int = 720) -> Path:
    """rows: (이름, p, lo, hi, 색 번호). 가로 막대 + 95% 구간 선, 값은 막대 끝에 글자로."""
    l, r, t, rowh = 150, 90, 44, 30
    h = t + rowh * len(rows) + 36
    pw = w - l - r
    X = lambda v: l + pw * v  # noqa: E731
    out = []
    for v in (0, .25, .5, .75, 1):
        out.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{t - 4}" y2="{t + rowh * len(rows)}" stroke="{GRID}"/>')
        out.append(f'<text x="{X(v):.1f}" y="{t + rowh * len(rows) + 16}" {FONT} font-size="11" fill="{MUTED}" '
                   f'text-anchor="middle">{v:.0%}</text>')
    for i, (name, p, lo, hi, ci) in enumerate(rows):
        y = t + i * rowh + 6
        c = SERIES[ci % len(SERIES)]
        out.append(f'<text x="{l - 10}" y="{y + 13}" {FONT} font-size="12" fill="{INK}" text-anchor="end">{escape(name)}</text>')
        out.append(f'<rect x="{l}" y="{y + 2}" width="{max(0, X(p) - l):.1f}" height="16" rx="4" fill="{c}">'
                   f'<title>{escape(name)}: {p:.1%} [{lo:.1%}, {hi:.1%}]</title></rect>')
        out.append(f'<line x1="{X(lo):.1f}" x2="{X(hi):.1f}" y1="{y + 10}" y2="{y + 10}" stroke="{INK}" stroke-width="1.5"/>')
        for v in (lo, hi):
            out.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{y + 5}" y2="{y + 15}" stroke="{INK}" stroke-width="1.5"/>')
        out.append(f'<text x="{X(hi) + 8:.1f}" y="{y + 14}" {FONT} font-size="12" fill="{INK}">{p:.0%}</text>')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_svg(w, h, out, title), encoding="utf-8")
    return path
