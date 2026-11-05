"""슬라이드 글자 넘침/밖으로 나감 검사: python slides/check.py [slides/midterm.pptx]

글상자마다 실제 글꼴(Apple SD Gothic Neo) 폭으로 줄을 나눠(공백 단위, 긴 낱말은 글자 단위) 필요한 높이를 계산하고
상자 높이와 비교한다. 표는 칸마다 같은 계산으로 행 높이를 구해 표 전체가 슬라이드 안에 드는지 본다.
모양/그림/차트는 슬라이드 밖으로 나가는지만 본다. 문제 수를 찍고, 0이 아니면 종료 코드 1.
줄 높이 1.2배는 PowerPoint 기본 줄 간격 근사라 경계에 걸친 상자는 렌더링(render.sh)으로 눈으로도 본다.
"""
import sys
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation
from pptx.util import Emu

FONT_FILE = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
REGULAR, BOLD = 0, 6  # ttc 안 번호
EMU_IN = 914400
LINE = 1.2
_fonts = {}


def font(pt, bold):
    key = (round(pt * 4), bold)
    if key not in _fonts:
        # 1pt = 1/72 in, 측정은 1 in = 720 단위로 해서 반올림 오차를 줄임
        _fonts[key] = ImageFont.truetype(FONT_FILE, round(pt * 10), index=BOLD if bold else REGULAR)
    return _fonts[key]


def width_in(text, pt, bold):
    return font(pt, bold).getlength(text) / 720


def para_runs(p, default_pt=18):
    runs = []
    for r in p.runs:
        pt = r.font.size.pt if r.font.size else default_pt
        runs.append((r.text, pt, bool(r.font.bold)))
    return runs


def para_height(p, box_w):
    """문단 하나가 차지하는 높이(in)와 줄 수."""
    runs = para_runs(p)
    if not runs or not "".join(t for t, _, _ in runs):
        size = runs[0][1] if runs else 18
        return size / 72 * LINE, 1
    size = max(pt for _, pt, _ in runs)
    # 글자마다 (글자, pt, bold)로 펼쳐서 공백 단위로 감싸기
    chars = [(c, pt, b) for t, pt, b in runs for c in t]
    lines, cur, cur_w = 1, 0.0, 0.0
    word, word_w = [], 0.0
    def flush_word():
        nonlocal lines, cur_w, word, word_w
        if not word:
            return
        if cur_w + word_w <= box_w or cur_w == 0:
            if word_w > box_w:  # 한 낱말이 상자보다 넓음 -> 글자 단위로 끊김
                w = cur_w
                for c, pt, b in word:
                    cw = width_in(c, pt, b)
                    if w + cw > box_w and w > 0:
                        lines += 1
                        w = 0
                    w += cw
                cur_w = w
            else:
                cur_w += word_w
        else:
            lines += 1
            cur_w = word_w if word_w <= box_w else 0
        word, word_w = [], 0.0
    for c, pt, b in chars:
        if c == "\n" or c == "\v":
            flush_word()
            lines += 1
            cur_w = 0
            continue
        if c == " ":
            flush_word()
            sw = width_in(" ", pt, b)
            if cur_w + sw <= box_w:
                cur_w += sw
            continue
        word.append((c, pt, b))
        word_w += width_in(c, pt, b)
    flush_word()
    space_after = p.space_after.pt / 72 if p.space_after is not None else 0
    return lines * size / 72 * LINE + space_after, lines


def frame_height(tf, box_w):
    total, n_lines = 0.0, []
    for p in tf.paragraphs:
        h, n = para_height(p, box_w)
        total += h
        n_lines.append(n)
    last = tf.paragraphs[-1]
    if last.space_after is not None:
        total -= last.space_after.pt / 72  # 마지막 문단 뒤 간격은 상자 안에서 안 셈
    return total, n_lines


def inset(tf, side, default):
    v = getattr(tf, f"margin_{side}")
    return (v if v is not None else Emu(default)) / EMU_IN


def check(path):
    prs = Presentation(path)
    sw, sh = prs.slide_width / EMU_IN, prs.slide_height / EMU_IN
    problems, n_boxes = [], 0
    for si, slide in enumerate(prs.slides, start=1):
        for shp in slide.shapes:
            x, y = shp.left / EMU_IN, shp.top / EMU_IN
            w, h = shp.width / EMU_IN, shp.height / EMU_IN
            if x < -0.01 or y < -0.01 or x + w > sw + 0.01 or y + h > sh + 0.01:
                problems.append(f"slide {si}: '{shp.name}' 슬라이드 밖 ({x:.2f},{y:.2f},{w:.2f},{h:.2f})")
            if shp.has_text_frame and shp.text_frame.text.strip():
                n_boxes += 1
                tf = shp.text_frame
                bw = w - inset(tf, "left", 91440) - inset(tf, "right", 91440)
                bh = h - inset(tf, "top", 45720) - inset(tf, "bottom", 45720)
                need, lines = frame_height(tf, bw)
                if need > bh + 0.02:
                    problems.append(f"slide {si}: 넘침 {need:.2f} > {bh:.2f} in, 줄 {lines}: {tf.text[:50]!r}")
            if shp.has_table:
                tbl = shp.table
                total = 0.0
                for row in tbl.rows:
                    row_h = row.height / EMU_IN
                    for j, cell in enumerate(row.cells):
                        cw = tbl.columns[j].width / EMU_IN - (cell.margin_left + cell.margin_right) / EMU_IN
                        need, _ = frame_height(cell.text_frame, cw)
                        need += (cell.margin_top + cell.margin_bottom) / EMU_IN
                        if need > row_h + 0.02:
                            problems.append(f"slide {si}: 표 칸이 행 높이를 늘림 {need:.2f} > {row_h:.2f}: {cell.text[:30]!r}")
                        row_h = max(row_h, need)
                    total += row_h
                if y + total > sh - 0.5:
                    problems.append(f"slide {si}: 표가 아래 여백 침범 (끝 {y + total:.2f} in)")
    print(f"{path}: 슬라이드 {len(prs.slides)}장, 글상자 {n_boxes}개 검사, 문제 {len(problems)}개")
    for p in problems:
        print("  " + p)
    return len(problems)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent / "midterm.pptx")
    sys.exit(1 if check(target) else 0)
