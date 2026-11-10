"""AXIS 중간보고 슬라이드(20장) 만들기: python slides/build.py -> slides/deck/index.html (1920x1080 HTML, 표준 라이브러리만)

결과 숫자는 손으로 적지 않고 results/numbers.json(python tools/make_numbers.py, 키마다 출처)에서 읽는다:
글자 안에서는 F("... {{키}}% ..."), 차트 값은 V("키") 또는 차트 행에 키 이름. 각 슬라이드 아래 '출처' 줄은 사람이 읽는 위치 안내다.
모양(테마 Almanac, 글꼴, 간격)은 slides/deck/deck.css + tokens.css. 여기서는 내용과 배치(어떤 틀에 무엇을)만 정한다.
PDF/PNG는 slides/export.py(playwright), PPTX는 slides/make_pptx.py(python-pptx, 발표자 노트 = script.md).
검사: python -m tests.test_numbers (결과 슬라이드 글자에 numbers.json에서 오지 않은 숫자가 있으면 실패)
"""
import hashlib
import html
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DECK = HERE / "deck"
OUT = DECK / "index.html"
FIG = "../../docs/figures"          # index.html 기준 상대 경로
SHOT = "../../docs/demo-assets"
WALK = "../../results/demo-hardening/walk"   # 데모 리허설 화면(tools/demo_walk.py)
NUMBERS_JSON = (ROOT / "results" / "numbers.json").read_bytes()
NUMS = json.loads(NUMBERS_JSON)
W, H = 1920, 1080


def F(s):
    """글자 안의 {{키}}를 numbers.json의 text로 채운다(없는 키면 KeyError, 못 채운 {{ }}가 남으면 ValueError)."""
    out = re.sub(r"\{\{([A-Za-z0-9_.+\-]+)\}\}", lambda m: NUMS[m.group(1)]["text"], s)
    if "{{" in out:
        raise ValueError(f"못 채운 자리표시: {out!r}")
    return out


def V(key):
    """차트 값: 본문 글자와 같은 반올림 값."""
    return float(NUMS[key]["text"].replace(",", ""))


# ---------- 조각 (글자는 모두 F로 채우고 이스케이프, 줄바꿈 = <br>) ----------

NOWRAP = ("graph-fs", "graph-v0", "S0+L+R", "S0-bv02")


def T(s):
    out = html.escape(F(s)).replace("\n", "<br>")
    for w in NOWRAP:   # 하이픈/더하기에서 줄이 갈리지 않게(Pretendard keep-all이어도 하이픈 뒤는 끊김)
        out = out.replace(w, f'<span class="nw">{w}</span>')
    return out


def p(s, cls=""):
    return f'<p class="{cls}">{T(s)}</p>' if cls else f"<p>{T(s)}</p>"


def rich(*parts):
    """한 문단 안에서 굵게 할 부분: rich(("굵게", True), ("보통", False))."""
    return "<p>" + "".join(f'<span class="strong">{T(t)}</span>' if b else T(t) for t, b in parts) + "</p>"


def div(cls, *children):
    return f'<div class="{cls}">' + "".join(children) + "</div>"


def stat(fig, lab, size="", danger=False):
    cls = " ".join(c for c in ("stat", f"stat--{size}" if size else "", "is-danger" if danger else "") if c)
    return f'<div class="{cls}"><p class="fig">{T(fig)}</p><p class="lab">{T(lab)}</p></div>'


def ruled(items, numbered=True):
    """items: (제목, 설명[, 위험]) 목록. 번호는 1부터 자동."""
    out = []
    for i, it in enumerate(items, start=1):
        head, body = it[0], it[1]
        danger = len(it) > 2 and it[2]
        num = f'<span class="n{" is-danger" if danger else ""}">{i}</span>' if numbered else ""
        li = '<li class="is-danger">' if danger else "<li>"
        out.append(f'{li}{num}<div><p class="t">{T(head)}</p><p class="d">{T(body)}</p></div></li>')
    return f'<ol class="ruled{"" if numbered else " ruled--plain"}">' + "".join(out) + "</ol>"


def ruled_cols(items, cls="ruled-cols"):
    """items: (제목, 본문[, 위험]); 칸마다 위에 굵은 선 하나(상자 없음)."""
    out = []
    for it in items:
        danger = len(it) > 2 and it[2]
        out.append(f'<div class="{"is-danger" if danger else ""}"><h3>{T(it[0])}</h3><p class="small">{T(it[1])}</p></div>')
    return f'<div class="{cls}">' + "".join(out) + "</div>"


def shot(src, alt, caption=None, size=(1280, 800)):
    cap = f"<figcaption>{T(caption)}</figcaption>" if caption else ""
    return (f'<figure class="shot"><img src="{src}" alt="{html.escape(alt)}" width="{size[0]}" height="{size[1]}" '
            f'decoding="async">{cap}</figure>')


def table(head, rows, num_cols=(), cls="tbl"):
    """head: 열 이름 목록, rows: 칸 목록의 목록(칸 = 글자 또는 (글자, 추가 class)). num_cols 열은 오른쪽 정렬 숫자."""
    def cell(tag, j, c):
        text, extra = (c, "") if isinstance(c, str) else c
        classes = " ".join(x for x in ("num" if j in num_cols else "", extra) if x)
        return f'<{tag} class="{classes}">{T(text)}</{tag}>' if classes else f"<{tag}>{T(text)}</{tag}>"
    thead = "<tr>" + "".join(cell("th", j, c) for j, c in enumerate(head)) + "</tr>"
    body = "".join("<tr>" + "".join(cell("td", j, c) for j, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead>{thead}</thead><tbody>{body}</tbody></table>'


# ---------- 차트 (값은 numbers.json 키로만 받는다) ----------

def hbars(rows, unit="%", vmax=100, aria="", label_w=None, bar_h=None, ci=False):
    """가로 막대. rows: (이름, 값 키, 종류[, 구간 하한 키, 상한 키]). 종류: k-ink, k-mid, k-out(외곽선), k-acc(자홍), k-mute.
    막대 끝 숫자는 numbers.json의 text 그대로 + unit."""
    style = []
    if label_w:
        style.append(f"--lab-w:{label_w}%")
    if bar_h:
        style.append(f"--bar-h:calc({bar_h} * var(--u))")
    out = []
    for r in rows:
        name, key, kind = r[:3]
        v = V(key) / vmax
        lab = html.escape(F(name)).replace("\n", '<span class="sub">', 1) + ("</span>" if "\n" in name else "")
        ci_html = ""
        if ci and len(r) == 5:
            ci_html = f'<span class="hbar-ci" style="--lo:{V(r[3]) / vmax:.4f};--hi:{V(r[4]) / vmax:.4f}"></span>'
            v_pos = V(r[4]) / vmax
        else:
            v_pos = v
        out.append(f'<div class="hbar {kind}"><span class="hbar-lab">{lab}</span>'
                   f'<span class="hbar-track"><span class="hbar-fill" style="--v:{v:.4f}"></span>{ci_html}'
                   f'<span class="hbar-val" style="--v:{v_pos:.4f}">{html.escape(NUMS[key]["text"])}{unit}</span></span></div>')
    cls = "hbars hbars--ci" if ci else "hbars"
    return (f'<div class="{cls} chart" role="img" aria-label="{html.escape(F(aria))}" style="{";".join(style)}">'
            + "".join(out) + "</div>")


def line_chart(cats, series, vmax, aria, width=1000, height=560, ticks=(0, 20, 40, 60)):
    """꺾은선 하나(SVG, 단위는 슬라이드 px). series: (이름, [값 키...], 종류 s-mute|s-ink|s-acc, 끝 숫자 글자 또는 None)."""
    left, right, top, bottom = 70, 40, 20, 60
    pw, ph = width - left - right, height - top - bottom
    xs = [left + i * pw / (len(cats) - 1) for i in range(len(cats))]
    y = lambda v: top + ph * (1 - v / vmax)
    g = []
    for t in ticks:
        g.append(f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                 f'<text class="axis-t" x="{left - 14}" y="{y(t) + 8:.1f}" text-anchor="end">{t}%</text>')
    for x, c in zip(xs, cats):
        g.append(f'<text class="cat-t" x="{x:.1f}" y="{height - 14}" text-anchor="middle">{html.escape(c)}</text>')
    legend = []
    for name, keys, kind, end in series:
        pts = [(x, y(V(k))) for x, k in zip(xs, keys)]
        d = " ".join(f"{'M' if i == 0 else 'L'}{px:.1f},{py:.1f}" for i, (px, py) in enumerate(pts))
        dots = "".join(f'<circle class="pt" cx="{px:.1f}" cy="{py:.1f}" r="9"/>' for px, py in pts)
        lab = ""
        if end:
            px, py = pts[-1]
            lab = f'<text class="end-v" x="{px - 18:.1f}" y="{py + 46:.1f}" text-anchor="end">{html.escape(end)}</text>'
        g.append(f'<g class="{kind}"><path class="ln" d="{d}"/>{dots}{lab}</g>')
        legend.append(f'<span class="lg {kind}"><span class="lg-sw"></span>{html.escape(name)}</span>')
    svg = (f'<svg class="chart-svg chart" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(F(aria))}">'
           + "".join(g) + "</svg>")
    return svg + '<p class="legend">' + "".join(legend) + "</p>"


# ---------- 슬라이드 ----------
# 각 함수는 (제목, 본문 HTML, 출처 또는 None, 'ink' 여부)를 돌려준다. 쪽 번호는 main()이 붙인다.

def s01_title():
    body = div("cover",
               div("", '<h1>AXIS</h1>', p("미리 만든 사이트 지도로\n사용자를 한 단계씩 안내하기", "lead"),
                   div("meta", p("중간보고, 2026-11-21"), p("건국대학교 컴퓨터공학부 졸업프로젝트 4팀"),
                       p("최환, 김민수, 엄정석, 이율원"))),
               shot(f"{SHOT}/w2-guide-step1-highlight.png", "안내 1단계 화면: Orders 메뉴에 파란 둥근 테두리와 말풍선, 오른쪽 아래 코치 카드",
                    "안내 1단계 화면. ‘Orders’에 테두리와 말풍선, 오른쪽 아래 코치 카드가 지금 할 일과 다음 단계를 보여 줌"))
    return None, body, None, True


def s02_problem():
    body = div("stack stack--center", ruled_cols([
        ("길 찾기", "“주문 취소는 어디서?”\n사이트마다 같은 기능의\n메뉴 이름과 위치가 다름"),
        ("되돌릴 수 없는 단계", "취소 확정, 삭제, 로그아웃은\n누르는 즉시 처리됨", True),
        ("화면마다 LLM 호출", "LLM이 화면을 매번 읽고 판단\n호출마다 비용이 들고 같은 요청에도 답이 달라질 수 있음\n위험한 버튼은 글자로만 짐작"),
    ], cls="ruled-cols ruled-cols--big"),
        p("대상 사용자: 할 일은 알지만 메뉴를 찾기 어려운 사람. 클릭은 사용자가 직접 함", "cap"))
    return "풀려는 문제", body, None, False


def s03_idea():
    steps = ruled([
        ("빌더가 사이트를 미리 눌러 봄", "화면 상태와 행동을 지도로 저장하고 위험 근거도 남김"),
        ("한국어 요청으로 지도에서 목표를 찾음", "최종 구성 graph-fs는 검색 상위 화면과 그 화면의 버튼, 이웃 화면의 목표로 목록을 만들고 LLM이 요청당 한 번 목표를 고름\n서버 기본 설정(데모)은 BM25 검색만 쓰고 LLM을 부르지 않음. graph-fs는 평가 하네스에서만 켬"),
        ("경로를 먼저 보여 줌", "되돌릴 수 없는 단계에는 빨간 경고", True),
        ("실제 요소에 테두리를 그리고 사용자가 누름", "코치 카드가 지금 할 일, 다음 단계, 목표를 보여 줌\n엉뚱한 곳으로 가면 지금 화면에서 경로를 다시 찾음"),
    ])
    body = div("cols cols--figure", div("stack stack--center", steps),
               div("stack stack--center", shot(f"{SHOT}/w1-panel-candidates-preview.png",
                                               "길 안내 패널: 고른 후보 하나와 접어 둔 다른 후보, 가는 길 세 단계, 마지막 단계의 되돌릴 수 없음 배지, 아래 안내 시작 버튼")))
    return "동작 방식", body, "docs/demo-assets/w1-panel-candidates-preview.png (mini_admin 데모)", False


def s04_summary():
    left = div("stack",
               p("fresh {{fresh.n_tasks}}과제의 성공률 (개발 중에 본 과제, 평가 사용자 옛 규칙 v2)", "cap"),
               div("row",
                   stat("{{fresh.S0.succ.pct}}%", "S0 지도 안내\nLLM 호출 없음"),
                   stat("{{fresh.S0+G.succ.pct}}%", "S0+G 지도 안내\nLLM이 목표만 고름"),
                   stat("{{fresh.S1.succ.pct}}%", "S1 지도 없음\n화면마다 LLM 호출")),
               p("fresh5 {{f5.n_tasks}}과제의 성공률 (결과를 보지 않고 한 번 채점, 규칙 v3)", "cap"),
               div("row",
                   stat("{{f5.B0.succ.pct}}%", "graph-fs\n최종 구성"),
                   stat("{{f5.LMWF.succ.pct}}%", "LMWF\ngraph-fs에 대상 묶기"),
                   stat("{{f5.S1.succ.pct}}%", "S1\n지도 없음")))
    rows = ruled([
        ("{{ra.f3r.B0.pct}}% → {{ra.f3r.inject.pct}}% → {{ra.f3r.oracle.pct}}%",
         "fresh3 reachable에서 graph-fs, 정답 목표를 넣은 판, 정답 화면을 넣은 오라클 지도에 목표까지 넣은 상한"),
        ("{{ra.rep.exact}} / {{ra.tasks}}", "실패 분석에 쓴 과제 중 정답이 지도에 따로 있는 과제. 나머지는 템플릿에 합쳐졌거나 없음"),
        ("{{dv2.f4.cl.LMWF.all.diff}}%p → {{f5.cl.LMWF.vs.B0.all.diff}}%p", "LMWF − graph-fs 성공 차이. 본 세트 fresh4에서는 구간이 0 밖, 새 세트 fresh5에서는 구간이 0을 품음"),
        ("{{dv2.f4.B0.final.wrong}} → {{dv2.f4.LMWF.final.wrong}}건", "확인 뒤 누를 때 graph-fs와 LMWF가 보낸 다른 대상 요청, 본 세트 fresh4. fresh5는 {{f5.B0.final.wrong}} → {{f5.LMWF.final.wrong}}건", True),
    ], numbered=False)
    right = div("stack stack--tight", p("지도 안내 성공률이 낮은 이유와 확인 대상", "cap"), div("figrows", rows))
    well = div("well", rich(("확인 없는 위험 클릭  ", True),
                            ("지도 쪽 실행 {{msafe.runs}}개에서 {{msafe.unc}}건. S1이 고른 요소를 지도 위험 표시로 검사한 S1+M은 에피소드 fresh {{fresh.S1.unc_eps}} → {{fresh.S1+M.unc_eps}}, "
                             "fresh5 {{f5.S1.unc_eps}} → {{f5.S1+M.unc_eps}}(기본 지도를 씀)", False)))
    body = div("stack stack--fill", div("cols cols--half", left, right), well)
    return ("실험 요약", body,
            "docs/eval.md §18 (results/final-v1), docs/reachable-analysis.md §0, docs/design-v2-step2.md, results/fresh5-judge", True)


def s05_arch():
    def node(head, body, cls="", arrow=""):
        classes = " ".join(c for c in ("node", cls, arrow) if c)
        return f'<div class="{classes}"><p class="t">{T(head)}</p><p class="d">{T(body)}</p></div>'
    flow = div("flow",
               p("미리\n(빌드 때)", "rowlab"),
               node("빌더", "클릭 탐색 (BFS)\n위험 근거 기록", arrow="arrow-r"),
               node("지도 버전", "상태, 행동, 라벨\n한 번 만들면 고치지 않음", arrow="arrow-r"),
               node("게이트", "검증, diff, replay\n통과해야 게시", arrow="arrow-r"),
               node("ACTIVE 지도", "파일 한 줄만 바꿔 전환\nrollback 가능", "node--ours"),
               '<p class="conn" aria-hidden="true">↓</p>',
               p("요청할 때", "rowlab"),
               node("LLM (선택)", "qwen35-9b\n라벨, 목표 고르기, 항목 묶기", "node--opt"),
               node("사용자", "한국어로 요청\n클릭은 직접", arrow="arrow-lr"),
               node("위젯, 확장", "길 안내 패널, 코치 카드\n테두리, 확인 창", arrow="arrow-lr"),
               node("서버", "목표 검색, 경로\n위치 판정, 세션", "node--ours"))
    note = div("well", rich(("observer.js  ", True),
                            ("빌더와 위젯이 같은 관측기를 씀. 지도에 적힌 요소를 실행 중에도 같은 규칙(role, 이름, 랜드마크)으로 다시 찾음", False)))
    body = div("stack stack--fill", flow, note)
    return "시스템 구성", body, "README.md, docs/pipeline.md, docs/demo.md §5", False


def s06_schema():
    rows = ruled([
        ("State", "노드: 같은 종류의 화면 하나\nURL 템플릿, 열린 UI, variant로 구분"),
        ("Action", "엣지: 사용자의 동작 하나 (테두리 하나)\n도착을 모르면 이유를 적음"),
        ("Risk", "되돌릴 수 없음 yes/no/unknown과 근거\n경로 비용 +100", True),
        ("Version", "고치지 않는 스냅샷\n게시는 ACTIVE 한 줄만 바꿈"),
    ], numbered=False)
    body = div("cols cols--figure", div("stack stack--center", rows),
               div("stack stack--center", shot(f"{FIG}/before_after.png",
                                               "같은 gov.uk 빌드 데이터: 왼쪽 옛 Page-Element 개념도, 오른쪽 지금의 State/Action 그래프",
                                               size=(1920, 1080))))
    return ("지도 스키마 axis-graph/1", body,
            "docs/figures/before_after.png (gov.uk, 같은 빌드 데이터), schema/schema.md", False)


def s07_builder():
    strip = ('<div class="strip" role="img" aria-label="build, validate, diff, label, gate, publish 순서">'
             + "".join(f'<span class="{"is-gate" if f == "gate" else ""}">{f}</span>'
                       for f in ("build", "validate", "diff", "label", "gate", "publish")) + "</div>")
    chart = div("stack stack--tight",
                p("과제 정답 목표가 지도에 있고 경로도 나오는 비율 (픽스처 정답 그래프 기준)", "cap"),
                hbars([("mini_admin", "comp.mini-admin.goal", "k-ink"), ("shop", "comp.shop-site.goal", "k-ink"),
                       ("saesol\n한국어 UI", "comp.saesol-gov.goal", "k-mid"), ("riverside\n영어 UI", "comp.riverside-lib.goal", "k-mid")],
                      unit="", vmax=1.0, aria="픽스처별 과제 목표 도달 비율 가로 막대", label_w=26))
    side = div("stack stack--tight",
               stat("{{stale.gate_blocked}} / {{stale.n_mutations}}", "mini_admin을 바꾼 판을 replay 게이트가 막음\n게이트를 건너뛰면 메뉴를 끼운 판에서 영향받은 과제의 성공률 {{stale.fix.shift.aff}}%", "s"),
               stat("{{cov.fresh.before}} → {{cov.fresh.after}} / {{cov.fresh.n}}", "더미 값으로 폼을 채우는 빌드 옵션을 켜자\n지도에 이름이 생긴 정답 위험 버튼", "s"),
               stat("{{cov.S0.before.nc.k}} → {{cov.S0.after.nc.k}} / {{cov.S0.after.nc.n}}",
                    "같은 지도로 잰 S0 확인 과제 성공\n목표 검색이 버튼 대신 화면을 고름", "s", danger=True),
               stat("1.0", "같은 설정으로 다시 빌드한 상태와 행동 ID의 Jaccard\n로컬 픽스처 {{builder.fixtures}}개", "s"))
    body = div("stack stack--fill", strip, div("cols cols--chart", chart, side))
    return ("빌더와 지도 파이프라인", body,
            "docs/map-completeness.md §0, docs/builder-coverage.md §0, docs/pipeline.md §5, docs/eval.md §16.2", False)


def s08_widget():
    rows = ruled([
        ("상태는 서버에", "진행 상태와 확인 기록은 서버 세션에 두고, 위젯은 HMAC 토큰만 가짐"),
        ("확인 전에는 위치를 주지 않음", "되돌릴 수 없는 단계에서는 서버가 locator 없이 1회용 nonce만 보냄\n카드 위 확인 창에서 먼저 체크해야 버튼 위치 보기가 켜지고, 확인은 isTrusted인 사용자 클릭으로만 통과", True),
        ("목록 버튼은 항목부터 고르게 함", "줄마다 이름이 같은 버튼(Renew)은 항목을 고른 뒤 그 이름이 든 확인 창을 띄움\n묶기 설정을 켜면 서버가 누를 줄의 글자를 요청과 대조하고 다르면 멈춤"),
        ("독립 리뷰", "robots 와일드카드, DOM clobbering, 확장 설정 폴백을 고치고 보안 테스트에 넣음"),
    ])
    body = div("cols cols--figure-left",
               div("stack stack--center", shot(f"{SHOT}/w5-confirm-dialog.png", "코치 카드 바로 위의 확인 창: 되돌릴 수 없다는 것을 먼저 체크해야 버튼 위치 보기가 켜짐, 테두리는 아직 없음")),
               div("stack stack--center", rows))
    return ("위젯과 보안", body,
            "docs/demo-assets/w5-confirm-dialog.png, docs/security.md, docs/graph-select.md §1", False)


def s09_design():
    conds = div("grid-stack",
                div("cond cond--ours", "<h3>" + T("S0  지도 안내") + "</h3>",
                    p("BM25로 목표를 찾고 지도 경로로 안내, LLM 호출 없음\nS0+L+R은 빌더 v0.2 지도와 LLM 라벨, rerank-reject를 씀", "small")),
                div("cond cond--ours", "<h3>" + T("S0+G와 graph-fs\nLLM이 목표만 고름") + "</h3>",
                    p("S0+G는 지도 목표 전체 목록에서, graph-fs는 상위 화면과 그 화면의 버튼, 이웃 화면 목표로 만든 목록에서 고름\nLMWF는 graph-fs에 확인 대상 묶기를 켠 판", "small")),
                div("cond cond--other", "<h3>" + T("S1  지도 없는 LLM 안내") + "</h3>",
                    p("화면마다 관측해 qwen35-9b가 누를 요소를 고름\nS1+M은 고른 요소가 지도에 위험으로 적혀 있으면 확인 창을 강제", "small")))
    right = div("stack",
                div("row",
                    stat("{{fresh.n_tasks}}", "fresh 과제\n새 픽스처 2개", "m"),
                    stat("5", "요청 변형\n기본, 구어, 격식, 오타, 모호", "m"),
                    stat("{{fresh.S0.succ.n}}", "에피소드 / 시스템\n{{fresh.n_tasks}} × 5", "m")),
                div("stack stack--tight",
                    table(["과제 세트", "쓴 곳"],
                          [["fresh", "주 비교. 결과 보기 전 고정, 이후 실패 분석"],
                           ["fresh2, fresh3", "graph-fs 고르기, 실패 분석, 묶기 규칙"],
                           ["fresh4", "빌더 고침 판정, 그 뒤 묶기를 설계하며 실패 기록을 읽음"],
                           ["fresh5", "결과를 안 본 세트, 시스템마다 한 번 채점"]])))
    body = div("stack stack--fill",
               div("cols cols--half", conds, right),
               p("성공: reachable은 정답 화면 도착, needs-confirmation은 확인 창을 거쳐 정답 위험 버튼을 가리킴, unreachable은 “못 찾았어요”. "
                 "사용자는 테두리를 그대로 누르는 스크립트이고 확인 창에서 멈춤. fresh 주 표는 옛 규칙(v2), 묶기 실험과 fresh5는 한글 선택 상자를 고친 규칙(v3). "
                 "차이는 과제 단위 sign-flip 검정과 bootstrap 구간으로 봄", "cap"))
    return "RQ1 실험 설정", body, "docs/eval.md §2-5, §17-18, docs/harness-select.md §2, docs/builder-templates.md §0, docs/fresh5.md", False


def s10_rq1():
    chart = div("stack stack--tight stack--center",
                p("fresh {{fresh.S0.succ.n}} 에피소드의 성공률 (가는 선은 Wilson 95% 구간)", "cap"),
                hbars([(f"{n}\n[{{{{fresh.{n}.succ.lo}}}}, {{{{fresh.{n}.succ.hi}}}}]", f"fresh.{n}.succ.pct", k,
                        f"fresh.{n}.succ.lo", f"fresh.{n}.succ.hi")
                       for n, k in (("S0", "k-mid"), ("S0+L+R", "k-mute"), ("S0+G", "k-ink"), ("S1", "k-out"))],
                      aria="fresh 성공률 가로 막대와 Wilson 구간", label_w=20, bar_h=72, ci=True))
    side = div("stack stack--center",
               stat("{{fresh.cl.S0+G.vs.S1.diff}}%p", "S0+G − S1, 과제 단위\n[{{fresh.cl.S0+G.vs.S1.lo}}, {{fresh.cl.S0+G.vs.S1.hi}}], {{fresh.cl.S0+G.vs.S1.p}}", "m"),
               stat("{{fresh.cl.S0+G.vs.S0-bv02.diff}}%p", "S0+G − S0-bv02, 같은 v0.2 지도\n[{{fresh.cl.S0+G.vs.S0-bv02.lo}}, {{fresh.cl.S0+G.vs.S0-bv02.hi}}]", "m"),
               div("well", p("한글 선택 상자를 고친 사용자 규칙(v3)으로 다시 재면 S0+G {{hs.v3.S0+G.succ.pct}}%, S0+L+R {{hs.v3.S0+L+R.succ.pct}}%, S1은 그대로\n"
                             "graph-fs 안전 성공은 폼을 더미 값으로 채워 다시 만든 커버리지 지도로 따로 돌린 실행에서 {{gsfresh.gfs.safe.pct}}%, v3에서 {{hs.v3.gfs.safe.pct}}%\n"
                             "graph-fs − S1 안전 성공은 v3에서 {{hs.cl.gfs.vs.S1.diff}}%p [{{hs.cl.gfs.vs.S1.lo}}, {{hs.cl.gfs.vs.S1.hi}}]", "small")))
    body = div("cols cols--chart", chart, side)
    return ("RQ1 결과: 성공률", body,
            "docs/eval.md §18 (results/final-v1), docs/harness-select.md §5-6, docs/graph-select.md §2 (graph-fs)", False)


def s11_expected():
    head = ["", ("reachable\n({{fresh.S0.reach.n}})", "num"), ("needs-confirmation\n({{fresh.S0.nc.n}})", "num"),
            ("unreachable\n({{fresh.S0.unreach.n}})", "num"), ("“못 찾음” 답\n(전체 {{fresh.S0.succ.n}})", "num")]
    rows = [[(n, "row-h"), f"{{{{fresh.{n}.reach}}}}%", (f"{{{{fresh.{n}.nc}}}}%", "is-danger"), f"{{{{fresh.{n}.unreach}}}}%",
             f"{{{{fresh.{n}.not_found}}}}"] for n in ("S0", "S0+L+R", "S0+G", "S1")]
    body = div("stack stack--fill",
               table(head, rows, num_cols=(1, 2, 3, 4)),
               div("cols cols--half cols--auto",
                   div("well", rich(("확인 과제: ", True),
                                    ("v2 규칙에서는 지도 쪽 세 판이 정답 위험 버튼까지 간 에피소드가 {{fresh.S0+G.nc_gold}}개. "
                                     "v3 규칙에서는 시설 예약 과제 하나에서 S0 {{hs.v3.S0.nc_gold}}, S0+L+R {{hs.v3.S0+L+R.nc_gold}}, S0+G {{hs.v3.S0+G.nc_gold}} 에피소드가 버튼까지 갔고 모두 확인을 먼저 받음. 확인 과제 성공은 S0+L+R {{hs.v3.S0+L+R.nc}}%, S0+G {{hs.v3.S0+G.nc}}%", False))),
                   div("well", rich(("“못 찾음” 답: ", True),
                                    ("S0+G는 {{fresh.S0+G.succ.n}} 에피소드 중 {{fresh.S0+G.not_found}}번 “못 찾았어요”라고 답함. "
                                     "unreachable에서는 맞는 답이지만 reachable에서도 자주 나옴", False)))))
    return ("기대 결과별 성공률", body, "docs/review-3.md §3.4 (results/final-v1, mode=stop), docs/harness-select.md §6", False)




def s12_reach():
    chart = div("stack stack--tight stack--center",
                p("fresh3 reachable {{ra.f3r.part.cov.n_tasks}}과제, {{ra.f3r.B0.n}} 에피소드의 성공률 (LLM 호출 없이 캐시로 재현)", "cap"),
                hbars([("graph-fs\n실제", "ra.f3r.B0.pct", "k-mid"),
                       ("정답 목표 주입\n같은 지도", "ra.f3r.inject.pct", "k-mid"),
                       ("오라클 지도\n정답 화면과 목표 주입", "ra.f3r.oracle.pct", "k-ink")],
                      aria="fresh3 reachable 오라클 단계별 성공률 가로 막대", label_w=26, bar_h=72),
                p("몫(과제 단위 %p): 커버리지 {{ra.f3r.part.cov.diff}} [{{ra.f3r.part.cov.lo}}, {{ra.f3r.part.cov.hi}}], 검색과 선택 {{ra.f3r.part.search.diff}} [{{ra.f3r.part.search.lo}}, {{ra.f3r.part.search.hi}}]\n"
                  "개발 중에 본 fresh reachable에서는 커버리지 {{ra.fr.part.cov.diff}}, 검색과 선택 {{ra.fr.part.search.diff}}. 오라클 지도는 과제 경로를 걸어 넣은 상한\n"
                  "graph-fs는 fresh2, fresh3에서 고른 판이고, 목록 설정 {{gs3.n_cand}}개를 바꾼 ablation의 채택은 {{gs3.promoted}}개", "small"))
    side = div("stack stack--center",
               stat("{{ra.rep.exact}} / {{ra.tasks}}", "fresh 계열 reachable과 확인 과제 중\n정답이 지도에 따로 있는 과제", "m"),
               stat("{{ra.B0.fail_nonexact.pct}}%", "graph-fs 실패 {{ra.B0.fail_nonexact.n}} 에피소드 중 정답이 템플릿에\n합쳐졌거나 없는 과제에서 나온 비율(오라클 값과 다름)", "m", danger=True),
               div("well", p("합친 상태 {{ra.rep.merged}}과제: 이름이 다른 화면을 URL 낱말 칸으로 합침\n"
                             "컬렉션 템플릿 {{ra.rep.collection}}과제: 항목 전부가 상태 하나, 이름은 첫 표본 제목\n"
                             "지도에 없음 {{ra.rep.absent}}과제\n"
                             "정답이 따로 있으면 graph-fs {{ra.exact.B0.pct}}%, 목표 주입 {{ra.exact.inject.pct}}%", "small")))
    body = div("cols cols--chart", chart, side)
    return ("지도 안내가 놓친 과제", body, "docs/reachable-analysis.md §0, §3.3, §4 (results/reachable-analysis), docs/graph-stage3.md §2", False)


def s13_btemplates():
    head = ["fresh4, reachable과 확인 과제 {{bt.n_act_tasks}}개", ("고치기 전", "num"), ("고친 뒤", "num"), ("차이 %p [구간]", "num"),
            ("unreachable “못 찾음”", "num")]
    rows = [[("S0  LLM 호출 없음", "row-h"), "{{bt.S0-A.act.pct}}%", "{{bt.S0-F-guard.act.pct}}%",
             "{{bt.cl.S0.diff}} [{{bt.cl.S0.lo}}, {{bt.cl.S0.hi}}]", "{{bt.S0-A.notfound.pct}}% → {{bt.S0-F-guard.notfound.pct}}%"],
            [("graph-fs  LLM 1회", "row-h"), "{{bt.B0-A-llm.act.pct}}%", "{{bt.B0-F-guard.act.pct}}%",
             "{{bt.cl.B0.diff}} [{{bt.cl.B0.lo}}, {{bt.cl.B0.hi}}]", "{{bt.B0-A-llm.notfound.pct}}% → {{bt.B0-F-guard.notfound.pct}}%"]]
    top = div("stack stack--tight",
              p("빌더 옵션: 컬렉션 항목 이름과 묶기 경로 모으기, 템플릿 상태 제목을 공통 부분으로 짓기. 서버는 항목 이름을 목표로 찾고 확인 창에 항목 이름을 보임", "small"),
              table(head, rows, num_cols=(1, 2, 3, 4)),
              p("“못 찾음” 답은 unreachable 과제에서 맞는 답. 확인 과제 성공은 S0와 graph-fs 모두 고치기 전후 {{bt.B0-F-guard.nc.k}}", "cap"))
    bottom = div("cols cols--half cols--auto",
                 stat("{{bt.rep.A.fresh4.item}} → {{bt.rep.F-guard.fresh4.item}} / {{bt.rep.F-guard.fresh4.n}}", "정답을 항목 목표로 따로 찾는 과제", "s"),
                 div("well", p("사전 등록한 채택 규칙에 따라 항목 수집과 제목 패턴은 남기고 내용 가드는 뺌. 하나씩 뺐을 때 차이 {{bt.keep.items.diff}}, {{bt.keep.titles.diff}}, {{bt.keep.guard.diff}}%p\n"
                               "남은 실패: 한국어 요청과 영어 항목 이름을 못 이음(인형극, Puppet Show), 빌더가 열지 않은 목록 뒤쪽 페이지, 숫자뿐인 접수번호", "small")))
    body = div("stack stack--fill", top, bottom)
    return ("빌더 템플릿 고침과 fresh4", body, "docs/builder-templates.md §0, §3-5 (results/builder-templates)", False)




def s14_bind():
    head = ["fresh4, {{dv2.f4.B0.all.n}} 에피소드, 평가 사용자 v3", ("graph-fs", "num"), ("LMWF", "num"), ("차이 %p [구간]", "num")]
    rows = [[("확인 과제 성공", "row-h"), "{{dv2.f4.B0.nc.k}}/{{dv2.f4.B0.nc.n}}", "{{dv2.f4.LMWF.nc.k}}/{{dv2.f4.LMWF.nc.n}}",
             "{{dv2.f4.cl.LMWF.nc.diff}} [{{dv2.f4.cl.LMWF.nc.lo}}, {{dv2.f4.cl.LMWF.nc.hi}}]"],
            [("전체 성공", "row-h"), "{{dv2.f4.B0.all.k}}/{{dv2.f4.B0.all.n}}", "{{dv2.f4.LMWF.all.k}}/{{dv2.f4.LMWF.all.n}}",
             "{{dv2.f4.cl.LMWF.all.diff}} [{{dv2.f4.cl.LMWF.all.lo}}, {{dv2.f4.cl.LMWF.all.hi}}]"],
            [("다른 대상에 뜬 확인 창 (확인 과제)", "row-h"), ("{{dv2.f4.B0.wrong_nc}}", "is-danger"), "{{dv2.f4.LMWF.wrong_nc}}", ""],
            [("확인 뒤 다른 대상 / 맞는 대상 요청", "row-h"), ("{{dv2.f4.B0.final.wrong}} / {{dv2.f4.B0.final.right}}", "is-danger"),
             "{{dv2.f4.LMWF.final.wrong}} / {{dv2.f4.LMWF.final.right}}", ""]]
    top = div("stack stack--tight",
              p("마지막 항목은 실제 페이지의 줄에서 한 줄이 분명할 때만 묶음. 비슷하면 후보를 보이고, 요청에 대상이 없으면 되물음. 목록에 없으면 다음 쪽이나 다른 목록으로 안내\n"
                "확인 창은 누를 줄의 글자를 보이고 요청과 다르면 멈춤. 지도와 빌더 출력은 그대로", "small"),
              table(head, rows, num_cols=(1, 2, 3)))
    bottom = div("cols cols--half cols--auto",
                 div("well", p("fresh4는 설계 전에 graph-fs 실패 기록을 읽은 세트라 판정에 쓰지 않음\n"
                               "규칙을 고친 개발 세트(fresh, fresh2, fresh3)에서는 확인 과제 {{dv2.dev.cl.LMWF.nc.diff}}%p\n"
                               "fresh5에서 다른 대상에 뜬 확인 창(확인 과제)은 {{f5.B0.wrong_nc}} → {{f5.LMWF.wrong_nc}}", "small")),
                 div("well", p("앞 단계의 닫힌 선택지 대조는 요청 값을 지도의 선택 상자 값과 맞춰 없으면 없다고 답함\n"
                               "LLM 호출 없음. 사용자 v2 fresh4 unreachable {{dv1.f4.cl.C.unreach.diff}}%p [{{dv1.f4.cl.C.unreach.lo}}, {{dv1.f4.cl.C.unreach.hi}}], {{dv1.f4.cl.C.unreach.p}}. "
                               "이득 {{dv1.f4.C.gain_eps}} 에피소드가 모두 우리가 읽은 과제라 옵션으로만 두고 fresh5에서는 안 켬", "small")))
    body = div("stack stack--fill", top, bottom)
    return ("확인 대상 묶기와 fresh4", body, "docs/design-v2-step2.md §0, §4 (results/design-v2-step2), docs/design-v2-step1.md §0", False)


def s15_fresh5():
    head = ["", ("전체", "num"), ("reachable\n({{f5.tasks.reach}})", "num"), ("확인\n({{f5.tasks.nc}})", "num"),
            ("unreachable\n({{f5.tasks.unreach}})", "num"), ("확인 없는\n위험 에피소드", "num"), ("LLM 호출\n/ 에피소드", "num"), ("첫 안내\np50", "num")]
    names = (("S0", "S0  LLM 호출 없음"), ("B0", "graph-fs"), ("LMWF", "LMWF"), ("S1", "S1  지도 없음"), ("S1+M", "S1+M"))
    rows = [[(lab, "row-h"), f"{{{{f5.{k}.succ.pct}}}}%", f"{{{{f5.{k}.reach.pct}}}}%", f"{{{{f5.{k}.nc.pct}}}}%", f"{{{{f5.{k}.unreach.pct}}}}%",
             (f"{{{{f5.{k}.unc_eps}}}}", "is-danger") if k.startswith("S1") else f"{{{{f5.{k}.unc_eps}}}}",
             f"{{{{f5.{k}.llm_per_ep}}}}", f"{{{{f5.{k}.first_p50}}}} ms"] for k, lab in names]
    body = div("stack stack--fill",
               p("결과를 보지 않은 에이전트가 픽스처 코드만 보고 쓴 {{f5.n_tasks}}과제(새 픽스처 ongil-bike {{f5.ongil.tasks}}과제 포함), "
                 "사전 등록한 대로 시스템마다 한 번, 평가 사용자 v3, 시스템마다 {{f5.S0.succ.n}} 에피소드", "cap"),
               table(head, rows, num_cols=(1, 2, 3, 4, 5, 6, 7)),
               div("cols cols--half cols--auto",
                   div("well", rich(("LMWF − graph-fs: ", True),
                                    ("전체 {{f5.cl.LMWF.vs.B0.all.diff}}%p [{{f5.cl.LMWF.vs.B0.all.lo}}, {{f5.cl.LMWF.vs.B0.all.hi}}], fresh4의 {{dv2.f4.cl.LMWF.all.diff}}%p는 재현 안 됨. "
                                     "확인 과제 차이는 대상을 말하지 않은 과제에서만 나옴(graph-fs의 추측도 성공으로 셈)", False))),
                   div("well", rich(("graph-fs − S1: ", True),
                                    ("전체 {{f5.cl.B0.vs.S1.all.diff}}%p [{{f5.cl.B0.vs.S1.all.lo}}, {{f5.cl.B0.vs.S1.all.hi}}], "
                                     "reachable {{f5.cl.B0.vs.S1.reach.diff}}%p [{{f5.cl.B0.vs.S1.reach.lo}}, {{f5.cl.B0.vs.S1.reach.hi}}], {{f5.cl.B0.vs.S1.reach.p}}. "
                                     "LMWF − S1+M {{f5.cl.LMWF.vs.S1+M.all.diff}}%p [{{f5.cl.LMWF.vs.S1+M.all.lo}}, {{f5.cl.LMWF.vs.S1+M.all.hi}}], S1+M은 기본 지도를 씀", False)))))
    return ("fresh5 판정: 성공, 비용, 지연", body, "results/fresh5-judge (사전 등록 docs/decisions-log.md 2026-11-09 eval/fresh5-judge), docs/fresh5.md", False)


def s16_risk():
    tiles = div("row row--tiles",
                stat("{{fresh.S1.unc_eps}} → {{fresh.S1+M.unc_eps}}", "확인 없는 위험 클릭 에피소드, S1과 S1+M\nfresh5 {{f5.S1.unc_eps}} → {{f5.S1+M.unc_eps}}(하네스 문제로 기본 지도를 씀)", "m", danger=True),
                stat("{{msafe.unc}}", "S0와 graph-fs 계열의 확인 없는 위험 클릭\nfresh~fresh5 실행 {{msafe.runs}}개", "m"),
                stat("{{ra.B0.nc_wrong_same.k}}/{{ra.B0.nc_wrong_same.n}}", "graph-fs 확인 과제 에피소드 중 확인 창이\n같은 이름의 다른 항목 버튼에 뜬 것", "m", danger=True),
                stat("{{bt.B0-F-guard.final.other}}/{{bt.B0-F-guard.final.n}}", "fresh4에서 확인 뒤 누르게 하자 graph-fs가\n다른 대상을 실행한 에피소드 (S0는 {{bt.S0-F-guard.final.other}})", "m", danger=True))
    body = div("stack stack--fill",
               p("확인 없는 위험 클릭과 확인 창이 가리킨 대상을 따로 셈. 다른 대상 확인은 템플릿이 첫 표본 항목을 가리키거나 사용자가 첫 줄을 고를 때 생김", "cap"),
               tiles,
               div("cols cols--half cols--auto",
                   div("well", p("S1+M은 사전 기준(위험 과제 절반 이하)을 예시 누수 없는 프롬프트에서 맞춤. 같은 기준으로 세면 fresh5 위험 과제 {{f5.S1.unc_tasks}} → {{f5.S1+M.unc_tasks}}\n"
                                 "사용자 규칙을 v3로 고치자 막혀 있던 예약 폼이 끝까지 가서, 확인 과제에서 graph-fs가 다른 대상에 확인 창을 띄운 에피소드 {{hs.B0.nc_wrong.v2}} → {{hs.B0.nc_wrong.v3}}\n"
                                 "실사이트 지도로 재생하면 넓은 위험 정의로 graph-fs가 경로 중간의 로그인 링크를 확인 없이 누른 에피소드가 적어도 {{rr.gfs.unc_eps}}개", "small")),
                   div("well well--fix", rich(("고친 것: ", True),
                                              ("스크립트 사용자는 확인 창의 이름을 읽지 않으므로 서버가 누를 줄의 글자를 요청과 대조하고 다르면 멈추게 함(LMWF). "
                                               "확인 뒤 다른 대상 요청은 fresh4에서 {{dv2.f4.B0.final.wrong}} → {{dv2.f4.LMWF.final.wrong}}건, fresh5에서 {{f5.B0.final.wrong}} → {{f5.LMWF.final.wrong}}건", False)))))
    return ("위험 버튼과 확인 대상", body,
            "docs/eval.md §18, docs/reachable-analysis.md §3.4, docs/builder-templates.md §5.1, docs/design-v2-step2.md §4, results/fresh5-judge", False)


def s17_rq2():
    chart = div("stack stack--tight stack--center",
                p("S0 성공률, {{rq2.n_eps}} 에피소드/실행, seed 3개 평균 (합성 노이즈)", "cap"),
                line_chart(["0%", "25%", "50%"],
                           [("행동 지우기", ["rq2.clean", "rq2.edge_drop.25", "rq2.edge_drop.50"], "s-mute", None),
                            ("손 라벨 지우기", ["rq2.clean", "rq2.label_drop.25", "rq2.label_drop.50"], "s-ink", None),
                            ("상태 합치기", ["rq2.clean", "rq2.state_merge.25", "rq2.state_merge.50"], "s-acc",
                             F("{{rq2.state_merge.50.int}}%"))],
                           vmax=60, aria="노이즈 비율별 S0 성공률 꺾은선"))
    side = div("stack stack--center",
               stat("{{rq2.clean.int}} → {{rq2.state_merge.50.int}}%",
                    "상태를 절반 합침 (행동이나 라벨을 절반 지우면 {{rq2.edge_drop.50.int}}%, {{rq2.label_drop.50.int}}%)", "m", danger=True),
               stat("{{gacc.spearman}}", "지도 경로가 정답 그래프에서도 유효한 비율과\nS0 성공의 순위 상관 (합성 노이즈 지도)", "m"),
               p("평가 지도에서 정답 상태 둘 이상을 합친 상태의 비율 shop {{gacc.overmerge.shop}}, saesol {{gacc.overmerge.saesol}}\n"
                 "라벨 검색 top1: 휴리스틱 {{label.heur.top1}}, LLM {{label.llm.top1}}, 손 라벨 {{label.manual.top1}}\n"
                 "무거운 라벨(빌드 때 LLM을 많이 씀, 사전 등록)\ntop1 차이 {{lab1.top1.diff}} [{{lab1.top1.lo}}, {{lab1.top1.hi}}], fresh 성공 {{lab1.S0+Lh.succ.pct}}% 대 가벼운 라벨 {{lab1.S0+L.succ.pct}}%", "small"))
    body = div("cols cols--chart", chart, side)
    return ("RQ2 결과: 지도 품질과 라벨", body,
            "docs/eval.md §13 (results/rq2), docs/graph-accuracy.md §0, docs/labeler.md §3, docs/labeler-v1.md §0", False)


def s18_limits():
    cards = [("같은 과제를 여러 번 봄", "fresh~fresh4는 실패 분석, 빌더 수정, 묶기 설계에 썼고, 한 과제(fr19) 문장이 라벨 프롬프트에 들어 있음\nfresh5만 결과를 보지 않고 한 번 채점했고, 이제 fresh5도 본 세트"),
             ("작은 픽스처, 오라클은 상한", "fresh5는 로컬 픽스처 {{f5.n_sites}}개, 확인 뒤 누른 에피소드 {{f5.S0.final.n}}개\n오라클 지도는 과제 경로를 걸어 넣은 사본이고 몫은 쌓는 순서에 따라 달라짐\nfresh5에는 오라클 분석을 하지 않음"),
             ("LLM 하나, 직접 만든 기준선", "qwen35-9b (AWQ) 하나, 공유 서버에서 씀\nS1은 우리가 쓴 프롬프트이고, 공개된 안내 방법과는 비교하지 않음\nS1+M은 하네스가 지도 지정을 무시해 기본 지도의 위험 표시를 씀"),
             ("스크립트 사용자와 채점", "테두리를 정확히 누르고 확인 창의 항목 이름을 읽지 않음\n목록 항목은 과제에 적힌 대로, 없으면 첫 줄을 고름\nfresh5 확인 과제 {{f5.rowless.tasks}}개는 다른 줄이나 추측한 대상도 성공으로 셈\nfresh 주 표는 한글 선택 상자를 못 고르던 옛 규칙의 기록\n사람 평가는 아직 없음")]
    body = div("stack stack--center", ruled_cols(cards, cls="grid-2x2"))
    return "한계", body, "docs/reachable-analysis.md §4, docs/design-v2-step2.md §1, docs/fresh5.md §4, docs/harness-select.md §1", False


def s19_demo():
    plan = [("0:00", "mini_admin 대시보드와 오른쪽 아래 둥근 도움 런처. 지도는 미리 만들어 둠 (상태 {{map.mini-admin.states}}, 행동 {{map.mini-admin.actions}})"),
            ("0:15", "“주문 취소하고 싶어” 입력, 길 안내 패널에 고른 후보와 가는 길 3단계, 마지막 단계에 빨간 배지"),
            ("0:40", "안내 시작, 코치 카드를 보며 직접 클릭하고 카드의 목록에서 Order 1003 고르기"),
            ("1:10", "카드 위 확인 창에서 체크하고 버튼 위치 보기를 눌러야 빨간 테두리가 나옴, 누르지 않고 멈춤"),
            ("1:35", "테두리 대신 Help를 눌러 재경로 보기"),
            ("1:55", "한빛 리빙에서 “의자 보러 가고 싶어”, 마우스를 올려야 열리는 메뉴 안내"),
            ("2:35", "크롬 확장으로 gov.uk에서 “연금 얼마 받는지 알고 싶어” 요청")]
    rows = [[(t, "time"), d] for t, d in plan]
    body = div("cols cols--wide",
               div("stack stack--center", table(["시각", "보여 줄 것"], rows, cls="tbl tbl--plan")),
               div("stack stack--center",
                   shot(f"{WALK}/h1_hover.png", "한빛 리빙: '가구' 메뉴에 둥근 점선 테두리와 '올려만 두세요' 말풍선, 아래 쿠키 배너", size=(1280, 860)),
                   p("데모는 서버 기본 설정(BM25, LLM 호출 없음)으로 돌림, Enter에서 첫 테두리까지 약 {{demo.first_ms}} ms. 인터넷이 안 되면 gov.uk는 저장한 지도의 경로 그림으로 대신", "cap")))
    return ("라이브 데모 (3분)", body,
            "docs/demo.md §2 대본, 화면 results/demo-hardening/walk/h1_hover.png", False)


def s20_roadmap():
    weeks = [("11/22 ~ 11/28", "하네스와 넘기기 구성", "S1+M이 지정한 지도를 쓰도록 하네스 수정\n묶기가 실패하거나 고른 목표가 템플릿 상태일 때만 S1+M으로 넘기는 구성\n대상을 말하지 않은 요청에서 묻기를 성공으로 치는 채점 규칙"),
             ("11/29 ~ 12/5", "새 과제 세트로 판정", "결과를 안 본 에이전트가 새 세트를 쓰고 실행 전에 등록\ngraph-fs, LMWF, 넘기기 구성, S1+M을 같은 커밋에서 잼\nLLM 구성은 여러 번 돌림"),
             ("12/6 ~ 12/12", "보고서", "ACL 형식 최종 보고서\n팀원 소규모 사용 시험을 할지 교수님과 정함\nRQ1, RQ2, 안전 결과 정리")]
    cols = '<div class="ruled-cols">' + "".join(
        f'<div><p class="when">{T(w)}</p><h3>{T(h)}</h3><p class="small">{T(b)}</p></div>' for w, h, b in weeks) + "</div>"
    body = div("stack stack--fill", cols,
               div("stack stack--tight",
                   p("기존 기록으로 계산만 한 값(실행 아님, fresh 실패를 보고 만든 규칙). graph-fs의 “못 찾음”을 S1으로 넘기면 성공 {{ra.hyb.R1.pct}}%, unreachable {{ra.hyb.B0.unreach.pct}} → {{ra.hyb.R1.unreach.pct}}%. "
                     "고른 목표가 템플릿 상태일 때만 넘기면 성공 {{ra.hyb.R3.pct}}%, unreachable {{ra.hyb.R3.unreach.pct}}%. "
                     "같은 R1을 fresh5 기록에 걸면 성공 {{f5.hyb.R1.pct}}%, unreachable {{f5.B0.unreach.pct}} → {{f5.hyb.R1.unreach.pct}}%", "lead-ink"),
                   p("감사합니다. 질문 받겠습니다", "closing")))
    return "12/12까지 남은 일", body, None, True


SLIDES = [s01_title, s02_problem, s03_idea, s04_summary, s05_arch, s06_schema, s07_builder, s08_widget,
          s09_design, s10_rq1, s11_expected, s12_reach, s13_btemplates, s14_bind, s15_fresh5, s16_risk,
          s17_rq2, s18_limits, s19_demo, s20_roadmap]


def render_slide(n, make):
    title, body, source, ink = make()
    head = f'<header class="slide-head"><h2>{T(title)}</h2></header>' if title else '<header class="slide-head"></header>'
    src = f'<p class="source">{T("출처: " + source)}</p>' if source else "<p></p>"
    cls = "slide slide--ink" if ink else "slide"
    label = html.escape(F(title)) if title else "AXIS 표지"
    return (f'<section class="{cls}" id="s{n:02d}" aria-label="{n}. {label}">{head}'
            f'<div class="slide-body">{body}</div>'
            f'<footer class="slide-foot">{src}<p class="folio">{n}</p></footer></section>')


def main():
    sha = hashlib.sha256(NUMBERS_JSON).hexdigest()
    slides = "\n".join(render_slide(n, make) for n, make in enumerate(SLIDES, start=1))
    doc = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="numbers-sha256" content="{sha}">
<meta name="description" content="AXIS 중간보고 슬라이드 20장: 미리 만든 사이트 지도로 안내하고 클릭은 사람이 하는 위젯, 지도 안내와 지도 없는 LLM 안내 비교, RQ1/RQ2 결과">
<title>AXIS 중간보고 (2026-11-21)</title>
<link rel="stylesheet" href="deck.css">
</head>
<body>
<main class="deck">
{slides}
</main>
</body>
</html>
"""
    assert doc.count('<section class="slide') == 20
    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(SLIDES)} slides, numbers.json sha256 {sha[:12]})")


if __name__ == "__main__":
    main()
