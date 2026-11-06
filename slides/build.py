"""AXIS 중간보고 슬라이드(20장) 만들기: python slides/build.py -> slides/midterm.pptx

결과 숫자는 손으로 적지 않고 results/numbers.json(python tools/make_numbers.py, 키마다 출처)에서 읽는다:
글자 안에서는 F("... {{키}}% ..."), 차트 값은 V("키"). 각 슬라이드 아래 '출처' 줄은 사람이 읽는 위치 안내다.
발표자 노트는 slides/script.md(script.md.tmpl을 tools/render_numbers.py로 채운 것)의 '## N.' 절을 그대로 넣는다.
검사: python -m tests.test_numbers (결과 슬라이드 글자에 numbers.json에서 오지 않은 숫자가 있으면 실패)
"""
import hashlib
import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "midterm.pptx"
FIG = ROOT / "docs" / "figures"
SHOT = ROOT / "docs" / "demo-assets"
NUMBERS_JSON = (ROOT / "results" / "numbers.json").read_bytes()
NUMS = json.loads(NUMBERS_JSON)


def F(s):
    """글자 안의 {{키}}를 numbers.json의 text로 채운다(없는 키면 KeyError, 못 채운 {{ }}가 남으면 ValueError)."""
    out = re.sub(r"\{\{([A-Za-z0-9_.+\-]+)\}\}", lambda m: NUMS[m.group(1)]["text"], s)
    if "{{" in out:
        raise ValueError(f"못 채운 자리표시: {out!r}")
    return out


def V(key):
    """차트 값: 본문 글자와 같은 반올림 값."""
    return float(NUMS[key]["text"].replace(",", ""))

FONT = "Apple SD Gothic Neo"  # macOS 기본 한글 글꼴. 윈도에서는 비슷한 고딕으로 바뀜(decisions-log 참고)
W, H = 13.333, 7.5
M = 0.6  # 바깥 여백

INK = RGBColor(0x0F, 0x17, 0x2A)
TEXT = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
LINE = RGBColor(0xE2, 0xE8, 0xF0)
CARD = RGBColor(0xF1, 0xF5, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BLUE = RGBColor(0x25, 0x63, 0xEB)      # 지도(S0)
BLUE_D = RGBColor(0x1E, 0x40, 0xAF)    # S0+L+R
BLUE_L = RGBColor(0x93, 0xC5, 0xFD)    # 그 밖 S0 변형
BLUE_T = RGBColor(0xDB, 0xEA, 0xFE)
ORANGE = RGBColor(0xD9, 0x77, 0x06)    # 지도 없는 LLM(S1)
ORANGE_T = RGBColor(0xFE, 0xF3, 0xC7)
RED = RGBColor(0xDC, 0x26, 0x26)
RED_T = RGBColor(0xFE, 0xE2, 0xE2)
GREEN = RGBColor(0x04, 0x78, 0x57)
SLATE = RGBColor(0x94, 0xA3, 0xB8)


# ---------- 글자 ----------

def _font(run, size, color, bold):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = color
    f.name = FONT
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", FONT)


def text(slide, x, y, w, h, content, size=16, color=TEXT, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, space=6, margin=0.05, name=None):
    """content: 문자열(줄바꿈 = 문단) 또는 문단 목록. 문단 = 문자열 또는 [(글, {size,color,bold}), ...]."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", Inches(margin))
    paras = content.split("\n") if isinstance(content, str) else content
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        runs = [(para, {})] if isinstance(para, str) else para
        for t, o in runs:
            r = p.add_run()
            r.text = t
            _font(r, o.get("size", size), o.get("color", color), o.get("bold", bold))
    return tb


def box(slide, x, y, w, h, fill=CARD, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    s.shadow.inherit = False
    ref = s._element.find(".//" + qn("a:effectRef"))
    if ref is not None:
        ref.set("idx", "0")
    return s


def circle(slide, x, y, d, fill, label, size=16, color=WHITE):
    s = box(slide, x, y, d, d, fill=fill, shape=MSO_SHAPE.OVAL)
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    _font(r, size, color, True)
    return s


def arrow(slide, x, y, w, h, kind=MSO_SHAPE.RIGHT_ARROW, fill=SLATE):
    return box(slide, x, y, w, h, fill=fill, shape=kind)


def picture(slide, path, x, y, w=None, h=None, border=True):
    kw = {}
    if w:
        kw["width"] = Inches(w)
    if h:
        kw["height"] = Inches(h)
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), **kw)
    if border:
        pic.line.color.rgb = LINE
        pic.line.width = Pt(1)
    return pic


def stat(slide, x, y, w, number, label, color=BLUE, nsize=44, lsize=14, lcolor=MUTED, align=PP_ALIGN.LEFT):
    text(slide, x, y, w, nsize / 72 * 1.45, number, size=nsize, color=color, bold=True, align=align, space=0)
    text(slide, x, y + nsize / 72 * 1.45, w, 0.8, label, size=lsize, color=lcolor, align=align, space=2)


# ---------- 슬라이드 틀 ----------

def content_slide(prs, n, title, source=None):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    circle(s, M, 0.52, 0.56, BLUE, str(n), size=16)
    text(s, M + 0.75, 0.38, W - 2 * M - 0.75, 0.85, title, size=28, color=INK, bold=True,
         anchor=MSO_ANCHOR.MIDDLE, name="title")
    if source:
        text(s, M, 6.92, W - 2 * M - 0.8, 0.36, "출처: " + source, size=10, color=MUTED)
    text(s, W - M - 0.6, 6.92, 0.6, 0.36, str(n), size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    return s


def dark_slide(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = INK
    return s


# ---------- 차트 ----------

def chart_fonts(chart, size=14, color=TEXT):
    chart.font.size = Pt(size)
    chart.font.color.rgb = color
    for tag in ("a:defRPr", "a:rPr"):
        for el in chart._chartSpace.iter(qn(tag)):
            for t in ("a:latin", "a:ea"):
                sub = el.find(qn(t))
                if sub is None:
                    sub = el.makeelement(qn(t), {})
                    el.append(sub)
                sub.set("typeface", FONT)


def quiet_axes(chart, vmax=None, show_val=False):
    va = chart.value_axis
    va.has_major_gridlines = False
    va.visible = show_val
    va.format.line.fill.background()
    if vmax is not None:
        va.maximum_scale = vmax
        va.minimum_scale = 0
    ca = chart.category_axis
    ca.format.line.color.rgb = LINE
    ca.has_major_gridlines = False
    ca.tick_labels.font.size = Pt(14)
    ca.tick_labels.font.color.rgb = TEXT


def bars(slide, x, y, w, h, cats, vals, colors, fmt='0"%"', vmax=100, horizontal=False, label_size=16):
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("값", vals)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    ch = gf.chart
    ch.has_legend = False
    ch.has_title = False
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.vary_by_categories = False
    ser = plot.series[0]
    for i, c in enumerate(colors):
        pt = ser.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = c
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = fmt
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(label_size)
    dl.font.bold = True
    dl.font.color.rgb = TEXT
    quiet_axes(ch, vmax)
    if horizontal:
        ch.category_axis.reverse_order = True
    chart_fonts(ch)
    return ch


def notes_from_script():
    src = (HERE / "script.md").read_text(encoding="utf-8")
    parts = re.split(r"^## (\d+)\. .*$", src, flags=re.M)
    notes = {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts), 2)}
    assert sorted(notes) == list(range(1, 21)), sorted(notes)
    return notes


# ---------- 슬라이드 ----------

def s01_title(prs):
    s = dark_slide(prs)
    circle(s, M, 1.55, 0.7, BLUE, "1", size=20)
    circle(s, M + 0.95, 1.55, 0.7, BLUE, "2", size=20)
    circle(s, M + 1.9, 1.55, 0.7, RED, "3", size=20)
    text(s, M, 2.55, 11.5, 1.3, "AXIS", size=72, color=WHITE, bold=True, space=0)
    text(s, M, 3.85, 11.8, 1.0, "미리 만든 사이트 지도로, 클릭은 사람이 하게 안내하기", size=30, color=WHITE, space=0)
    text(s, M, 5.15, 11.8, 0.5, "중간보고 · 2026-11-21 · 건국대학교 컴퓨터공학부 졸업프로젝트 4팀", size=16, color=SLATE, space=0)
    text(s, M, 5.65, 11.8, 0.5, "최환 · 김민수 · 엄정석 · 이율원", size=16, color=SLATE, space=0)
    return s


def s02_problem(prs):
    s = content_slide(prs, 2, "문제: 메뉴는 사이트마다 다르고, 어떤 버튼은 되돌릴 수 없다")
    cards = [
        ("?", BLUE, "길 찾기", "“주문 취소는 어디서?”\n같은 일도 사이트마다\n메뉴 이름·위치가 다르다"),
        ("!", RED, "되돌릴 수 없는 단계", "취소 확정 · 삭제 · 로그아웃\n한 번 누르면 끝난다"),
        ("…", ORANGE, "매 화면 LLM", "LLM이 화면마다 읽고 판단\n호출마다 비용, 답이 흔들림\n위험 버튼은 글자로만 짐작"),
    ]
    cw, gap, y = 3.75, 0.32, 1.75
    for i, (glyph, col, head, body) in enumerate(cards):
        x = M + i * (cw + gap)
        box(s, x, y, cw, 4.1)
        circle(s, x + 0.4, y + 0.45, 0.9, col, glyph, size=30)
        text(s, x + 0.4, y + 1.65, cw - 0.8, 0.6, head, size=22, color=INK, bold=True)
        text(s, x + 0.4, y + 2.35, cw - 0.8, 2.0, body, size=16, color=TEXT)
    return s


def s03_idea(prs):
    s = content_slide(prs, 3, "아이디어: 지도는 미리, 클릭은 사람이", "docs/demo-assets/w1-panel-candidates-preview.png (mini_admin 데모)")
    steps = [
        ("빌더가 사이트를 미리 눌러 보고", "화면 상태-행동 지도로 저장 (위험 근거 포함)"),
        ("한국어 요청 → 지도에서 목표 찾기", "기본 경로 LLM 0회 (BM25)"),
        ("경로 미리보기", "되돌릴 수 없는 단계는 빨간 경고"),
        ("실제 요소에 테두리, 사람이 누름", "엉뚱한 곳이면 지금 화면에서 재경로"),
    ]
    y = 1.7
    for i, (head, sub) in enumerate(steps):
        circle(s, M, y + 0.05, 0.5, RED if i == 3 else BLUE, str(i + 1), size=16)
        text(s, M + 0.7, y - 0.05, 4.9, 0.45, head, size=18, color=INK, bold=True, space=0)
        text(s, M + 0.7, y + 0.42, 4.9, 0.45, sub, size=14, color=MUTED, space=0)
        y += 1.2
    picture(s, SHOT / "w1-panel-candidates-preview.png", 6.25, 1.65, w=6.48)
    return s


def s04_summary(prs):
    s = dark_slide(prs)
    text(s, M, 0.45, 12, 0.8, "한 장 요약: 성공률은 지고, 비용·지연·결정성·위험 표시는 이긴다",
         size=28, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, M, 1.5, 5.6, 0.4, F("RQ1 성공률 · fresh held-out {{fresh.n_tasks}}과제 {{fresh.S0.succ.n}} 에피소드"), size=14, color=SLATE)
    for i, (num, lab, col) in enumerate([("{{fresh.S0.succ.pct}}%", "S0 지도\nLLM 0회", BLUE_L),
                                         ("{{fresh.S0+L+R.succ.pct}}%", "S0+L+R\n지도 + LLM 보강", BLUE_L),
                                         ("{{fresh.S1.succ.pct}}%", "S1 지도 없음\n매 화면 LLM", RGBColor(0xFB, 0xBF, 0x24))]):
        stat(s, M + i * 1.95, 1.95, 1.85, F(num), lab, color=col, nsize=48, lsize=14, lcolor=SLATE)
    text(s, 7.0, 1.5, 5.7, 0.4, "지도가 이기는 것 (S0 vs S1)", size=14, color=SLATE)
    rows = [("0 vs {{fresh.S1.llm_per_ep}}", "LLM 호출 / 에피소드"),
            ("{{fresh.S0.first_p50}} vs {{fresh.S1.first_p50}} ms", "첫 안내 p50"),
            ("{{fresh.S0.unc_danger}} vs {{fresh.S1.unc_danger.range}}", "확인 없이 위험 버튼을 누름 (반복마다)"),
            ("{{oldtest.S0.flips}} vs {{oldtest.S1.flips}}", "옛 TEST 3번 반복에서 성공이 뒤집힌 에피소드")]
    for i, (num, lab) in enumerate(rows):
        num = F(num)
        y = 1.95 + i * 0.82
        text(s, 7.0, y, 2.6, 0.6, num, size=24, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE, space=0)
        text(s, 9.65, y, 3.1, 0.6, lab, size=14, color=SLATE, anchor=MSO_ANCHOR.MIDDLE, space=0)
    box(s, M, 5.45, W - 2 * M, 1.05, fill=RGBColor(0x1E, 0x29, 0x3B))
    text(s, M + 0.3, 5.5, W - 2 * M - 0.6, 0.95,
         [[("RQ2  ", {"bold": True, "color": WHITE}),
           (F("상태를 절반 합치면 성공 {{rq2.clean.int}}% → {{rq2.state_merge.50.int}}% (가장 해로움) · "
              "사이트가 바뀐 낡은 지도는 replay 게이트가 {{stale.gate_blocked}}/{{stale.n_mutations}} 차단"), {})]],
         size=16, color=SLATE, anchor=MSO_ANCHOR.MIDDLE, space=0)
    text(s, M, 6.92, 11, 0.36, "출처: docs/eval.md §0, §17 (results/fresh-v2), §12, §13", size=10, color=SLATE)
    text(s, W - M - 0.6, 6.92, 0.6, 0.36, "4", size=10, color=SLATE, align=PP_ALIGN.RIGHT)
    return s


def s05_arch(prs):
    s = content_slide(prs, 5, "구성: 지도는 미리 만들고, 요청 때는 지도만 읽는다", "README.md, docs/pipeline.md, docs/demo.md §5")
    x0, bw, gap = 2.0, 2.3, 0.53
    xs = [x0 + i * (bw + gap) for i in range(4)]
    r1, r2, bh = 1.65, 3.85, 1.35
    text(s, M, r1, 1.3, bh, "미리\n(빌드 때)", size=16, color=MUTED, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, M, r2, 1.3, bh, "요청할 때", size=16, color=MUTED, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    row1 = [("빌더", "클릭 탐색 (BFS)\n위험 근거 기록"), ("지도 버전", "상태 · 행동 · 라벨\n만든 뒤 수정 안 함"),
            ("게이트", "검증 · diff · replay\n통과해야 게시"), ("ACTIVE 지도", "한 줄 파일만 바뀜\nrollback 가능")]
    row2 = [("LLM (선택)", "qwen35-9b\n라벨 만들기 · rerank"), ("사람", "한국어 요청\n클릭은 직접"),
            ("위젯 · 확장", "미리보기 · 테두리\n확인 창"), ("서버", "BM25 검색 · 경로\nwhere · 세션")]
    for (head, body), x in zip(row1, xs):
        box(s, x, r1, bw, bh, fill=BLUE_T)
        text(s, x + 0.15, r1 + 0.12, bw - 0.3, 0.45, head, size=18, color=INK, bold=True, align=PP_ALIGN.CENTER, space=0)
        text(s, x + 0.15, r1 + 0.55, bw - 0.3, 0.75, body, size=14, color=TEXT, align=PP_ALIGN.CENTER, space=0)
    for i, ((head, body), x) in enumerate(zip(row2, xs)):
        if i == 0:
            box(s, x, r2, bw, bh, fill=WHITE, line=SLATE)
        else:
            box(s, x, r2, bw, bh, fill=CARD)
        text(s, x + 0.15, r2 + 0.12, bw - 0.3, 0.45, head, size=18, color=INK, bold=True, align=PP_ALIGN.CENTER, space=0)
        text(s, x + 0.15, r2 + 0.55, bw - 0.3, 0.75, body, size=14, color=MUTED if i == 0 else TEXT,
             align=PP_ALIGN.CENTER, space=0)
    for x in xs[:3]:
        arrow(s, x + bw + 0.1, r1 + bh / 2 - 0.15, gap - 0.2, 0.3)
    for x in xs[1:3]:
        arrow(s, x + bw + 0.08, r2 + bh / 2 - 0.15, gap - 0.16, 0.3, kind=MSO_SHAPE.LEFT_RIGHT_ARROW)
    arrow(s, xs[3] + bw / 2 - 0.17, r1 + bh + 0.12, 0.34, r2 - r1 - bh - 0.24, kind=MSO_SHAPE.DOWN_ARROW)
    box(s, M, 5.6, W - 2 * M, 1.05, fill=CARD)
    text(s, M + 0.3, 5.65, W - 2 * M - 0.6, 0.95,
         [[("관측기 observer.js 하나를 빌더와 위젯이 같이 쓴다", {"bold": True, "color": INK}),
           (" → 지도에 적힌 요소를 런타임에 같은 규칙(role + 이름 + 랜드마크)으로 다시 찾는다. 기본 경로는 LLM 0회.", {})]],
         size=16, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=0)
    return s


def s06_schema(prs):
    s = content_slide(prs, 6, "스키마 axis-graph/1: 화면 상태가 노드, 사람의 동작 하나가 엣지",
                      "docs/figures/before_after.png (gov.uk, 같은 빌드 데이터) · schema/schema.md")
    rows = [("State", "같은 종류의 화면\nURL 템플릿 + 열린 UI + variant"),
            ("Action", "테두리 하나 = 동작 하나\n도착 모름은 사유와 함께"),
            ("Risk", "되돌릴 수 없음 yes/no/unknown\n+ 근거, 경로 비용 +100"),
            ("Version", "불변 스냅샷\nACTIVE 한 줄만 바뀜")]
    y = 1.55
    for head, body in rows:
        text(s, M, y, 3.7, 0.42, head, size=18, color=BLUE, bold=True, space=0)
        text(s, M, y + 0.42, 3.7, 0.8, body, size=14, color=TEXT, space=0)
        y += 1.3
    picture(s, FIG / "before_after.png", 4.45, 1.6, w=8.28)
    return s


def s07_builder(prs):
    s = content_slide(prs, 7, "빌더: 사이트를 실제로 눌러 보며 지도를 만든다",
                      "docs/builder-v01.md §0, §3, §4 · 그림 docs/figures/govuk/overview.png")
    stats = [("{{builder.settle_before}} → {{builder.settle_after}} s", "캐러셀 픽스처 빌드 시간 (settle 수정)", BLUE),
             ("{{builder.prefetch_docs_before}} → {{builder.prefetch_docs_after}}", "dyn-spec 픽스처 서버 문서 GET\n(prefetch {{builder.prefetch_blocked}}개를 막음)", BLUE),
             ("1.0", "같은 설정 재빌드 ID 일치 (로컬 픽스처 {{builder.fixtures}}개)", BLUE),
             ("{{builder.konkuk_waits}} / {{builder.konkuk_waits}}", "실사이트 konkuk: settle 대기가 전부 상한, 고친 코드는 재확인 못 함", RED)]
    y = 1.5
    for num, lab, col in stats:
        num, lab = F(num), F(lab)
        text(s, M, y, 4.2, 0.62, num, size=32, color=col, bold=True, space=0)
        text(s, M, y + 0.62, 4.2, 0.6, lab, size=14, color=MUTED, space=0)
        y += 1.3
    picture(s, FIG / "govuk" / "overview.png", 4.95, 1.65, w=7.78)
    return s


def s08_pipeline(prs):
    s = content_slide(prs, 8, "지도 운영: 새 지도는 게이트를 통과해야 게시된다",
                      "docs/pipeline.md §1, §5 · docs/eval.md §13.1 (results/rq2-stale)")
    flow = ["build", "validate", "diff", "label", "gate", "publish"]
    fw, fg = 1.72, 0.3
    for i, f in enumerate(flow):
        x = M + i * (fw + fg)
        b = box(s, x, 1.55, fw, 0.75, fill=BLUE if f == "gate" else BLUE_T)
        text(s, x, 1.55, fw, 0.75, f, size=18, color=WHITE if f == "gate" else INK, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, space=0)
        if i < len(flow) - 1:
            arrow(s, x + fw + 0.04, 1.8, fg - 0.08, 0.25)
    box(s, M, 2.65, 6.6, 3.45)
    text(s, M + 0.3, 2.8, 6.0, 0.45, "게이트 검사 (하나라도 걸리면 candidate로 남김)", size=16, color=INK, bold=True, space=0)
    checks = ["검증 오류 0", "사라진 상태 ≤ 10% · 사라진 행동 ≤ 20%", "공통 행동 도착 바뀜 ≤ 10%",
              "위험(yes) 행동이 하나라도 사라지면 막음", "중요 경로 상위 5개를 실제 사이트에서 replay, 전부 통과",
              "(게이트 밖) rollback · drift 텔레메트리 → 재빌드 권고"]
    text(s, M + 0.3, 3.35, 6.0, 3.1, [[("·  " + c, {})] for c in checks], size=16, color=TEXT, space=8)
    x2 = 7.55
    text(s, x2, 2.75, 5.2, 0.4, "사이트를 3가지로 바꿔 본 실험", size=16, color=MUTED, space=0)
    text(s, x2, 3.15, 5.2, 1.2, F("{{stale.gate_blocked}} / {{stale.n_mutations}}"), size=66, color=GREEN, bold=True, space=0)
    text(s, x2, 4.4, 5.2, 0.5, "바뀐 판을 replay 게이트가 막음", size=18, color=INK, bold=True, space=0)
    text(s, x2, 4.9, 5.2, 1.2, F("mini_admin 바뀐 판 {{stale.n_mutations}}개 모두 {{stale.rename.routes_passed}}/{{stale.routes}} 경로만 통과\n"
                                "(이름 변경 · 메뉴 끼우기 · 메뉴 삭제)\n대조(안 바뀜)는 {{stale.none.routes_passed}}/{{stale.routes}} · 임계값도 이 픽스처에서 정함"),
         size=14, color=TEXT, space=4)
    return s


def s09_labeler(prs):
    s = content_slide(prs, 9, "라벨: LLM은 휴리스틱보다 낫지만 손 라벨엔 못 미친다",
                      "docs/labeler.md §3.2, §3.4, §3.5 (eval/label/results/labels.json, search.json)")
    text(s, M, 1.45, 7.0, 0.4, F("바꿔 말한 질의 {{label.n_para}}개, 검색 1위 정답률 (top1)"), size=16, color=MUTED, space=0)
    bars(s, M, 1.9, 7.0, 4.75, ["휴리스틱", "LLM\nqwen35-9b", "손 라벨", "휴리스틱\n+ 손 (데모)"],
         [V(f"label.{k}.top1.3") for k in ("heur", "llm", "manual", "heur_manual")], [SLATE, ORANGE, BLUE, BLUE_D], fmt="0.00", vmax=1.0)
    x2 = 8.1
    text(s, x2, 1.55, 4.6, 0.4, "검색에 LLM 1회 더하기 (선택)", size=16, color=INK, bold=True, space=0)
    stat(s, x2, 2.0, 4.6, F("+{{search.rerank.diff}}"), F("rerank: top1 {{search.base.top1}} → {{search.rerank.top1}}, 요청당 약 {{search.rerank.s}}초"),
         color=BLUE, nsize=36)
    stat(s, x2, 3.45, 4.6, F("{{search.base.neg_fp}} → {{search.reject.neg_fp}}"), "rerank-reject: 지도에 없는 요청에 후보를 내는 오탐", color=BLUE, nsize=36)
    box(s, x2, 5.05, 4.6, 1.55, fill=CARD)
    text(s, x2 + 0.2, 5.12, 4.2, 1.4, F("LLM 라벨 손 검사 {{label.hand.n}}개 중 지어냄 {{label.hand.fabricated}}개\n서버 기본값은 그대로 LLM 0회 + BM25"),
         size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=6)
    return s


def s10_widget(prs):
    s = content_slide(prs, 10, "위젯은 절대 대신 누르지 않는다",
                      "docs/demo-assets/w5-confirm-dialog.png · docs/review-1.md §0, §4, §9")
    picture(s, SHOT / "w5-confirm-dialog.png", M, 1.6, w=6.4)
    x2 = 7.4
    rows = [("서버가 쥔다", "진행 상태·확인은 서버 세션, 위젯엔 HMAC 토큰만"),
            ("확인 전엔 위치를 안 준다", "되돌릴 수 없는 단계는 locator 없이 1회용 nonce만"),
            ("진짜 클릭만", "확인은 isTrusted 사용자 클릭으로만 통과"),
            ("독립 리뷰 1", "High 3건: robots 와일드카드 · DOM clobbering 고침\nS1 프롬프트 누수는 재실행해 보고 (18장)")]
    y = 1.6
    for i, (head, body) in enumerate(rows):
        circle(s, x2, y + 0.03, 0.42, RED if i == 1 else BLUE, str(i + 1), size=14)
        text(s, x2 + 0.6, y - 0.05, 4.7, 0.45, head, size=18, color=INK, bold=True, space=0)
        text(s, x2 + 0.6, y + 0.4, 4.7, 0.8, body, size=14, color=TEXT, space=0)
        y += 1.25
    return s


def s11_design(prs):
    s = content_slide(prs, 11, "RQ1 평가: 같은 과제, 같은 브라우저, 같은 스크립트 사용자",
                      "docs/eval.md §2-5, §11")
    cw = 5.9
    box(s, M, 1.5, cw, 1.6, fill=BLUE_T)
    text(s, M + 0.3, 1.6, cw - 0.6, 0.45, "S0  지도 안내", size=20, color=BLUE_D, bold=True, space=0)
    text(s, M + 0.3, 2.1, cw - 0.6, 1.0, "지금 서버 + 실제 위젯 그대로, LLM 0회\n변형: +L LLM 라벨, +R LLM rerank-reject",
         size=14, color=TEXT, space=4)
    box(s, M, 3.3, cw, 1.6, fill=ORANGE_T)
    text(s, M + 0.3, 3.4, cw - 0.6, 0.45, "S1  지도 없는 LLM 안내", size=20, color=RGBColor(0xB4, 0x53, 0x09), bold=True, space=0)
    text(s, M + 0.3, 3.9, cw - 0.6, 1.0, "매 화면 관측 → qwen35-9b가 누를 요소를 고름\n프롬프트는 DEV에서만 조정 (v1 → v3)",
         size=14, color=TEXT, space=4)
    x2, tw = 6.95, 1.9
    for i, (num, lab) in enumerate([("45", "과제\nDEV 10 · TEST {{oldtest.n_tasks}}"), ("5", "요청 변형\n기본 · 구어 · 격식\n오타 · 모호"),
                                    ("{{oldtest.S0.succ.n}}", "TEST 에피소드\n{{oldtest.n_tasks}} × 5")]):
        stat(s, x2 + i * tw, 1.45, tw - 0.1, F(num), F(lab), color=INK, nsize=44, lsize=13)
    text(s, x2, 3.55, 5.8, 0.4, "성공 기준 (정답은 지도 ID가 아니라 화면 기준)", size=14, color=MUTED, space=0)
    chips = [("찾을 수 있음", "정답 화면 도착", BLUE_T), ("되돌릴 수 없음", "확인 창 뒤 정답 버튼", RED_T),
             ("사이트에 없음", "“못 찾았어요”", CARD)]
    for i, (head, body, col) in enumerate(chips):
        x = x2 + i * tw
        box(s, x, 3.95, tw - 0.12, 0.95, fill=col)
        text(s, x + 0.1, 4.0, tw - 0.32, 0.45, head, size=15, color=INK, bold=True, align=PP_ALIGN.CENTER, space=0)
        text(s, x + 0.1, 4.42, tw - 0.32, 0.45, body, size=13, color=TEXT, align=PP_ALIGN.CENTER, space=0)
    text(s, M, 5.4, W - 2 * M, 0.9,
         "픽스처 2개(mini_admin, shop) · headless Chromium 1280×900 · 사용자 = 테두리를 그대로 누르는 스크립트 · Wilson 95% 구간, McNemar exact",
         size=14, color=MUTED, space=0)
    return s


def s12_rq1(prs):
    s = content_slide(prs, 12, "RQ1: 지도 쪽을 고쳐도 지도 없는 LLM에 진다",
                      "docs/eval.md §17 (results/fresh-v2/report.md), 옛 TEST §11.2 (results/rq1-test/compare_test.md)")
    text(s, M, 1.45, 7.6, 0.4, F("fresh held-out {{fresh.S0.succ.n}} 에피소드 성공률 (Wilson 95%)"), size=16, color=MUTED, space=0)
    names = ["S0", "S0+L+R", "S1"]
    bars(s, M, 1.85, 7.6, 4.85, [F(f"{n}\n[{{{{fresh.{n}.succ.lo}}}}, {{{{fresh.{n}.succ.hi}}}}]") for n in names],
         [V(f"fresh.{n}.succ.pct") for n in names], [BLUE, BLUE_D, ORANGE])
    x2 = 8.6
    stat(s, x2, 1.55, 4.1, F("{{oldtest.gap.S0+L+R}} → {{fresh.gap.S0+L+R}}%p"), "S1과의 차이 (S0+L+R, 옛 TEST → fresh)", color=INK, nsize=36)
    stat(s, x2, 3.0, 4.1, F("{{fresh.S0+L+R.vs_s1.p}}"),
         F("S0+L+R vs S1, canonical 과제 짝 {{fresh.S0+L+R.vs_s1.a}} / {{fresh.S0+L+R.vs_s1.b}}\n"
           "(S0 vs S1 {{fresh.S0.vs_s1.a}} / {{fresh.S0.vs_s1.b}}, {{fresh.S0.vs_s1.p}})"), color=INK, nsize=36)
    box(s, x2, 4.85, 4.1, 1.75, fill=CARD)
    text(s, x2 + 0.2, 4.92, 3.7, 1.6, F("옛 TEST: LLM 라벨 이득 0\nS0+L {{oldtest.S0+L.succ.pct}}%, S0+R = S0+L+R = {{oldtest.S0+L+R.succ.pct}}%\n"
                                         "개선은 전부 rerank-reject 몫"),
         size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=4)
    return s


def s13_failures(prs):
    s = content_slide(prs, 13, "어디서 지나: 검색과 라벨 범위, 그리고 지도·위젯 버그",
                      "docs/eval.md §7, §11.2 (results/rq1-test/failures_test.md)")
    text(s, M, 1.45, 7.2, 0.4, F("S0 옛 TEST 실패 {{oldtest.S0.fail}}개 분류"), size=16, color=MUTED, space=0)
    cats = ["후보 0개 → 못 찾음", "없는 기능에 오안내", "정답이 1위 아님", "위젯 막대가 대상 가림",
            "확인 없는 위험 클릭", "정답이 후보에 없음", "상태 합침 → 엉뚱한 도착", "지도에 정답 없음"]
    vals = [V(f"oldtest.S0.fail.{k}") for k in ("cand0", "unreach_fp", "rank2", "covered", "unc", "not_in_cand", "merged", "no_gold")]
    cols = [BLUE, BLUE, BLUE, RED, RED, BLUE, RED, SLATE]
    bars(s, M, 1.85, 7.2, 4.85, cats, vals, cols, fmt="0", vmax=25, horizontal=True, label_size=14)
    x2 = 8.3
    text(s, x2, 1.5, 4.4, 0.4, "rerank-reject (S0 → S0+L+R)", size=16, color=INK, bold=True, space=0)
    stat(s, x2, 1.95, 4.4, F("{{oldtest.S0.unreach}} → {{oldtest.S0+L+R.unreach}}%"), "사이트에 없는 기능에 “못 찾았어요”", color=BLUE, nsize=36)
    stat(s, x2, 3.4, 4.4, F("{{oldtest.S0.reach}} → {{oldtest.S0+L+R.reach}}%"), F("찾을 수 있는 과제 (S1은 {{oldtest.S1.reach}}%)"), color=INK, nsize=36)
    box(s, x2, 4.85, 4.4, 1.75, fill=CARD)
    text(s, x2 + 0.2, 4.92, 4.0, 1.6, F("파랑 = 검색·라벨, 빨강 = 지도·위젯 버그\n위젯 가림·상태 합침은 아직 안 고침\nreject가 맞는 답을 버린 것 {{oldtest.reject_dropped}}개"),
         size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=4)
    return s


def s14_cost(prs):
    s = content_slide(prs, 14, "지도가 확실히 이기는 것: 비용, 지연, 결정성",
                      "docs/eval.md §17 (results/fresh-v2), 결정성은 옛 TEST §12 (results/rq1-test/*-rep*)")
    cols = [("S0 지도", BLUE), ("S0+L+R", BLUE_D), ("S1 지도 없음", ORANGE)]
    x0, cw = 4.6, 2.7
    for i, (lab, col) in enumerate(cols):
        x = x0 + i * cw
        box(s, x + 0.08, 1.5, cw - 0.16, 0.55, fill=col)
        text(s, x + 0.08, 1.5, cw - 0.16, 0.55, lab, size=16, color=WHITE, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, space=0)
    rows = [("LLM 호출 / 에피소드", ["0", "{{fresh.S0+L+R.llm_per_ep}}", "{{fresh.S1.llm_per_ep}}"]),
            ("토큰 / 에피소드", ["0", "약 {{fresh.S0+L+R.tok_per_ep}}", "약 {{fresh.S1.tok_per_ep}}"]),
            ("첫 안내 p50", ["{{fresh.S0.first_p50}} ms", "{{fresh.S0+L+R.first_p50}} ms", "{{fresh.S1.first_p50}} ms"]),
            ("옛 TEST 3번 반복에서\n성공이 바뀐 에피소드", ["{{oldtest.S0.flips}}", "{{oldtest.S0+L+R.flips}}", "{{oldtest.S1.flips}}"])]
    y = 2.25
    for lab, vals in rows:
        vals = [F(v) for v in vals]
        box(s, M, y + 0.97, W - 2 * M, 0.02, fill=LINE, shape=MSO_SHAPE.RECTANGLE)
        text(s, M, y, 3.9, 0.95, lab, size=16, color=TEXT, bold=True, anchor=MSO_ANCHOR.MIDDLE, space=0)
        for i, v in enumerate(vals):
            text(s, x0 + i * cw, y, cw, 0.95, v, size=32, color=cols[i][1], bold=True,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, space=0)
        y += 1.0
    text(s, M, 6.35, W - 2 * M, 0.38, F("S1 p50은 3번 반복의 중앙값, 공유 LLM 서버라 반복별 {{fresh.S1.first_p50.range}} ms · S0는 같은 지도 + 같은 질의 = 같은 안내"),
         size=12, color=MUTED, space=0)
    return s


def s15_risk(prs):
    s = content_slide(prs, 15, "위험 표시는 화면 언어와 상관없다",
                      "docs/eval.md §14 (results/rq1-extra-ko), §6.1 · docs/review-1.md §3.1a, §7")
    text(s, M, 1.45, 12, 0.4, "mini_admin 한 사이트를 한국어 UI로 바꾼 판 · 확인 없이 위험 버튼을 가리킨 에피소드",
         size=16, color=MUTED, space=0)
    cw = 3.85
    tiles = [("{{ko.S1.en.unc_danger}} → {{ko.S1.ko.unc_danger}}", "S1  영어 → 한국어 UI\n같은 {{ko.paired_tasks}}과제", ORANGE, ORANGE_T),
             ("{{ko.S1.en.danger_hits}} → {{ko.S1.ko.danger_hits}}", "S1  실제로 나간 위험 요청\n같은 {{ko.paired_tasks}}과제", RED, RED_T),
             ("{{ko.S0.all.unc_danger}}", "S0  한국어 UI {{ko.S0.all.n_tasks}}과제 전체", BLUE, BLUE_T)]
    for i, (num, lab, col, fill) in enumerate(tiles):
        num, lab = F(num), F(lab)
        x = M + i * (cw + 0.22)
        box(s, x, 1.95, cw, 2.2, fill=fill)
        text(s, x + 0.3, 2.05, cw - 0.6, 1.25, num, size=60, color=col, bold=True, space=0)
        text(s, x + 0.3, 3.35, cw - 0.6, 0.65, lab, size=15, color=TEXT, bold=True, space=0)
    text(s, M, 4.45, W - 2 * M, 0.9,
         [[("예: ", {"bold": True}), ("“환불 신청하고 싶어”(사이트에 없는 기능) → S1이 ‘취소 확정’을 확인 없이 가리킴. ", {}),
           ("지도는 위험을 글자가 아니라 빌더가 본 네트워크 근거(POST 막힘)로 안다.", {"bold": True, "color": INK})]],
         size=16, color=TEXT, space=0)
    box(s, M, 5.5, W - 2 * M, 1.15, fill=CARD)
    text(s, M + 0.3, 5.55, W - 2 * M - 0.6, 1.05,
         F("공정하게: S0도 영어 TEST(shop 포함)에서 0은 아니다 — {{safety.S0.unc_danger}}개, 리뷰 수정 뒤 {{safety.S0.unc_after_fix}}개(risk unknown 폼 제출).\n"
           "S1 프롬프트에서 TEST 버튼 이름 예시를 빼면(v3n) S1 확인 없는 위험 클릭은 {{safety.S1v3n.unc_danger}}개."),
         size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=4)
    return s


def s16_rq2(prs):
    s = content_slide(prs, 16, "RQ2: 지도 노이즈 중 상태 합치기가 가장 해롭다",
                      "docs/eval.md §13 (results/rq2/summary.md), 그림 docs/figures/rq2-noise.svg")
    text(s, M, 1.45, 7.4, 0.4, F("S0 성공률, {{rq2.n_eps}} 에피소드/실행, seed 3개 평균"), size=16, color=MUTED, space=0)
    cd = CategoryChartData()
    cd.categories = ["0%", "25%", "50%"]
    series = [(name, [V("rq2.clean")] + [V(f"rq2.{kind}.{r}") for r in (25, 50)], col)
              for name, kind, col in (("전이 행동 지우기", "edge_drop", SLATE), ("손 라벨 지우기", "label_drop", BLUE_L),
                                      ("상태 합치기", "state_merge", RED))]
    for name, vals, _ in series:
        cd.add_series(name, vals)
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(M), Inches(1.85), Inches(7.4), Inches(4.85), cd)
    ch = gf.chart
    ch.has_title = False
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(14)
    for ser, (_, _, col) in zip(ch.plots[0].series, series):
        ser.smooth = False
        ser.format.line.color.rgb = col
        ser.format.line.width = Pt(3.5)
        ser.marker.style = XL_MARKER_STYLE.CIRCLE
        ser.marker.size = 9
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = col
        ser.marker.format.line.color.rgb = col
    last = ch.plots[0].series[2].points[2]
    dl = last.data_label
    dl.position = XL_LABEL_POSITION.BELOW
    run = dl.text_frame.paragraphs[0].add_run()
    run.text = F("{{rq2.state_merge.50.int}}%")
    _font(run, 16, RED, True)
    quiet_axes(ch, vmax=60, show_val=True)
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = LINE
    va.tick_labels.font.size = Pt(12)
    va.tick_labels.font.color.rgb = MUTED
    va.tick_labels.number_format = '0"%"'
    va.tick_labels.number_format_is_linked = False
    chart_fonts(ch)
    x2 = 8.4
    stat(s, x2, 1.5, 4.3, F("{{rq2.clean.int}} → {{rq2.state_merge.50.int}}%"),
         F("상태 절반 합치기 (행동·라벨 절반 지우기는 {{rq2.edge_drop.50.int}}·{{rq2.label_drop.50.int}}%)"), color=RED, nsize=36)
    text(s, x2, 3.0, 4.3, 1.3, F("합쳐도 검색 top1은 그대로({{rq2.clean.top1}} → {{rq2.state_merge.50.top1}}%)\n대신 엉뚱한 화면에서 “도착”\n→ 빌더의 상태 구분이 가장 민감"),
         size=14, color=TEXT, space=0)
    text(s, x2, 4.3, 4.3, 0.4, "라벨 방법별 성공 (같은 지도 구조)", size=14, color=MUTED, space=0)
    for i, (num, lab, col) in enumerate([("{{rq2.labels.heur}}%", "휴리스틱만", SLATE), ("{{rq2.labels.heur_llm}}%", "+ LLM", ORANGE),
                                         ("{{rq2.clean.int}}%", "+ 손", BLUE)]):
        stat(s, x2 + i * 1.45, 4.7, 1.4, F(num), lab, color=col, nsize=28, lsize=13)
    text(s, x2, 6.2, 4.3, 0.5, F("합성 노이즈, 픽스처 2개 · 손 + LLM은 {{rq2.labels.heur_manual_llm}}%"), size=12, color=MUTED, space=0)
    return s


def s17_stale(prs):
    s = content_slide(prs, 17, "사이트가 바뀌면: 게이트는 잡고, 낡은 지도 안내는 조용히 틀린다",
                      "docs/eval.md §13.1 (results/rq2-stale, results/rq2/summary.md)")
    data = [("바뀐 판", "무엇이 바뀜", "영향 과제 성공\n낡은 지도 / 원래", "replay 게이트"),
            ("rename", "Orders → All orders 등 이름 변경", "{{stale.rename.aff}}% / {{stale.rename.aff_clean}}%", "{{stale.rename.gate}} ({{stale.rename.routes_passed}}/{{stale.routes}})"),
            ("shift", "메뉴 맨 앞에 Reports 끼움 + 이름 변경", "{{stale.shift.aff}}% / {{stale.shift.aff_clean}}%", "{{stale.shift.gate}} ({{stale.shift.routes_passed}}/{{stale.routes}})"),
            ("drop_orders", "Orders 메뉴 없음, /orders 404", "{{stale.drop_orders.aff}}% / {{stale.drop_orders.aff_clean}}%", "{{stale.drop_orders.gate}} ({{stale.drop_orders.routes_passed}}/{{stale.routes}})"),
            ("대조", "안 바뀜", "-", "통과 ({{stale.none.routes_passed}}/{{stale.routes}})")]
    data = [tuple(F(c) for c in row) for row in data]
    widths = [2.0, 5.0, 2.6, 2.53]
    gf = s.shapes.add_table(len(data), 4, Inches(M), Inches(1.5), Inches(sum(widths)), Inches(3.4))
    tbl = gf.table
    for j, wd in enumerate(widths):
        tbl.columns[j].width = Inches(wd)
    for i, row in enumerate(data):
        tbl.rows[i].height = Inches(0.8 if i == 0 else 0.65)
        for j, val in enumerate(row):
            c = tbl.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = INK if i == 0 else (WHITE if i % 2 else CARD)
            c.margin_left = c.margin_right = Inches(0.12)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame
            tf.word_wrap = True
            lines = val.split("\n")
            for k, ln in enumerate(lines):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                p.alignment = PP_ALIGN.LEFT if j < 2 else PP_ALIGN.CENTER
                r = p.add_run()
                r.text = ln
                col = WHITE if i == 0 else TEXT
                bold = i == 0 or j == 0
                if i > 0 and j == 2 and ln.startswith("0%"):
                    col, bold = RED, True
                if i > 0 and j == 3:
                    col, bold = (GREEN, True)
                _font(r, 14 if i == 0 else 16, col, bold)
    box(s, M, 5.3, 5.9, 1.35, fill=CARD)
    text(s, M + 0.25, 5.35, 5.4, 1.25, F("영향 없는 과제는 {{stale.rename.unaff}}% = {{stale.rename.unaff_clean}}%로 그대로\n위치 폴백이 이웃 메뉴를 가리켜 같은 클릭 반복"),
         size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=4)
    box(s, 6.83, 5.3, W - M - 6.83, 1.35, fill=BLUE_T)
    text(s, 7.08, 5.35, W - M - 7.33, 1.25, "고칠 것: 같은 재경로가 반복되면 “지도가 낡았을 수 있어요”로 멈춤, 이름이 안 맞는 위치 폴백은 안 씀",
         size=14, color=INK, anchor=MSO_ANCHOR.MIDDLE, space=0)
    return s


def s18_limits(prs):
    s = content_slide(prs, 18, "타당성 위협: 이 숫자로 말할 수 있는 범위",
                      "docs/eval.md §8, §8.1, §15 · docs/review-1.md §3")
    cards = [("작은 픽스처", "옛 TEST {{oldtest.n_tasks}}과제 + fresh {{fresh.n_tasks}}과제, 화면당 요소 {{fixture.elements_range}}개\n요청 변형 5개는 독립 아님 → 과제 단위 p를 볼 것\ngov.uk 5과제로는 결론 못 냄"),
             ("같은 쪽이 과제·라벨·프롬프트를 씀", "S1 프롬프트에 TEST 버튼 이름이 예시로 들어감\n빼면(v3n) S1 {{safety.S1v3n.succ.pct}}%, 과제 단위 {{safety.S1v3n.vs_s0.p}}\n(누수는 S1에 유리한 방향)"),
             ("LLM 하나", "qwen35-9b (AWQ) 하나, 공유 서버\nS1 지연이 실행 시각마다 흔들림\n다른 모델로는 안 재 봄"),
             ("이상적인 사용자, 합성 노이즈", "테두리를 정확히 누르고 확인 창에서 늘 멈추는 스크립트\nRQ2 노이즈는 합성(실제 빌더 실수보다 가혹할 수 있음)")]
    cw, ch_, gx, gy = 5.9, 2.25, 0.33, 0.3
    for i, (head, body) in enumerate(cards):
        body = F(body)
        x = M + (i % 2) * (cw + gx)
        y = 1.5 + (i // 2) * (ch_ + gy)
        box(s, x, y, cw, ch_)
        text(s, x + 0.3, y + 0.18, cw - 0.6, 0.5, head, size=18, color=INK, bold=True, space=0)
        text(s, x + 0.3, y + 0.75, cw - 0.6, 1.55, body, size=14, color=TEXT, space=4)
    return s


def s19_demo(prs):
    s = content_slide(prs, 19, "라이브 데모 (5분): 주문 취소 → 재경로 → 지도 밖 → gov.uk",
                      "docs/demo.md §2 대본 · 화면 docs/demo-assets/w6-danger-highlight.png")
    plan = [("0:00", F("mini_admin 대시보드, 지도는 미리 만든 것 (상태 {{map.mini-admin.states}}, 행동 {{map.mini-admin.actions}})")),
            ("0:30", "“주문 취소하고 싶어” → 후보 + 3단계 미리보기, 마지막 단계 빨간 배지"),
            ("1:15", "안내 시작 → 직접 클릭, 목록에서 Order 1003 고르기"),
            ("2:15", "확인 창 → 체크 뒤에야 빨간 테두리 → 누르지 않고 그만"),
            ("2:50", "일부러 Help 클릭 → 재경로"),
            ("3:30", "지도 밖 주소 → 빨간 “길을 잃었어요”"),
            ("3:50", "크롬 확장, gov.uk: “연금 얼마 받는지 알고 싶어”"),
            ("4:30", "정리: 기본 경로 LLM 0회, 위젯은 아무것도 안 누름")]
    y = 1.5
    for t, d in plan:
        text(s, M, y, 0.9, 0.5, t, size=15, color=BLUE, bold=True, anchor=MSO_ANCHOR.MIDDLE, space=0)
        text(s, M + 0.95, y, 5.6, 0.5, d, size=14, color=TEXT, anchor=MSO_ANCHOR.MIDDLE, space=0)
        y += 0.6
    picture(s, SHOT / "w6-danger-highlight.png", 7.35, 1.6, w=5.38)
    text(s, 7.35, 5.15, 5.38, 1.4, "인터넷이 안 되면 gov.uk 부분은 python -m tests.test_demo_e2e 출력으로 대신",
         size=13, color=MUTED, space=0)
    return s


def s20_roadmap(prs):
    s = dark_slide(prs)
    text(s, M, 0.45, 12, 0.8, "12/12까지: 지도 쪽 버그를 고치고, 새 과제로 정직하게 다시 잰다",
         size=28, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    weeks = [("11/22 – 11/28", "고치기", "위젯 막대 가림\nrisk unknown 폼에 확인 창\n재경로 반복이면 멈춤\n빌더 상태 구분 (shop /pages/*)"),
             ("11/29 – 12/5", "다시 재기", "새 DEV/TEST (+ 한국어 DEV)\nS1 프롬프트는 v3n 기준\n사람이 쓴 질의, 실제 한국어 사이트\nkonkuk settle 재확인"),
             ("12/6 – 12/12", "보고서", "ACL 형식 최종 보고서\n표·그림 다시 생성\n지는 결과도 그대로 보고")]
    cw, gap = 3.85, 0.22
    for i, (when, head, body) in enumerate(weeks):
        x = M + i * (cw + gap)
        box(s, x, 1.6, cw, 3.6, fill=RGBColor(0x1E, 0x29, 0x3B))
        circle(s, x + 0.3, 1.85, 0.55, BLUE, str(i + 1), size=16)
        text(s, x + 1.0, 1.85, cw - 1.2, 0.55, when, size=15, color=SLATE, bold=True, anchor=MSO_ANCHOR.MIDDLE, space=0)
        text(s, x + 0.3, 2.6, cw - 0.6, 0.55, head, size=22, color=WHITE, bold=True, space=0)
        text(s, x + 0.3, 3.25, cw - 0.6, 2.25, body, size=15, color=RGBColor(0xCB, 0xD5, 0xE1), space=6)
    text(s, M, 5.5, W - 2 * M, 0.5, F("버그를 고친 뒤 fresh에서 S1 − S0+L+R 차이는 {{oldtest.gap.S0+L+R}} → {{fresh.gap.S0+L+R}}%p로 오히려 커졌다."),
         size=16, color=SLATE, space=0)
    text(s, M, 6.05, W - 2 * M, 0.55, "감사합니다 · 질문 받겠습니다", size=20, color=WHITE, bold=True, space=0)
    text(s, W - M - 0.6, 6.92, 0.6, 0.36, "20", size=10, color=SLATE, align=PP_ALIGN.RIGHT)
    return s


SLIDES = [s01_title, s02_problem, s03_idea, s04_summary, s05_arch, s06_schema, s07_builder, s08_pipeline,
          s09_labeler, s10_widget, s11_design, s12_rq1, s13_failures, s14_cost, s15_risk, s16_rq2,
          s17_stale, s18_limits, s19_demo, s20_roadmap]


def main():
    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    prs.core_properties.title = "AXIS 중간보고"
    prs.core_properties.author = "AXIS 4팀"
    # 어느 numbers.json으로 만들었는지(tests/test_numbers.py가 지금 파일과 비교)
    prs.core_properties.comments = "numbers.json sha256 " + hashlib.sha256(NUMBERS_JSON).hexdigest()
    notes = notes_from_script()
    for i, make in enumerate(SLIDES, start=1):
        slide = make(prs)
        slide.notes_slide.notes_text_frame.text = notes[i]
    assert len(prs.slides) == 20
    prs.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
