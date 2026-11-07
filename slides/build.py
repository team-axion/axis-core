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

def T(s):
    return html.escape(F(s)).replace("\n", "<br>")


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
        ("한국어 요청으로 지도에서 목표를 찾음", "최종 구성 graph-fs에서는 LLM이 검색 상위 화면, 그 화면의 버튼, 이웃 화면의 목표를 모은 목록에서 요청당 한 번 목표를 고름\n서버 기본 설정(데모)은 BM25 검색만 쓰고 LLM을 부르지 않음, graph-fs는 평가 하네스에서만 켬"),
        ("경로를 먼저 보여 줌", "되돌릴 수 없는 단계에는 빨간 경고", True),
        ("실제 요소에 테두리를 그리고 사용자가 누름", "모서리의 코치 카드가 지금 할 일, 다음 단계, 목표를 보여 줌\n엉뚱한 곳으로 가면 지금 화면에서 경로를 다시 찾음"),
    ])
    body = div("cols cols--figure", div("stack stack--center", steps),
               div("stack stack--center", shot(f"{SHOT}/w1-panel-candidates-preview.png",
                                               "길 안내 패널: 고른 후보 하나와 접어 둔 다른 후보, 가는 길 세 단계, 마지막 단계의 되돌릴 수 없음 배지, 아래 안내 시작 버튼")))
    return "동작 방식", body, "docs/demo-assets/w1-panel-candidates-preview.png (mini_admin 데모)", False


def s04_summary():
    left = div("stack",
               p("fresh {{fresh.n_tasks}}과제, {{fresh.S0.succ.n}} 에피소드의 성공률 (개발 중에 본 과제)", "cap"),
               div("row",
                   stat("{{fresh.S0.succ.pct}}%", "S0 지도 안내\nLLM 호출 없음"),
                   stat("{{fresh.S0+G.succ.pct}}%", "S0+G 지도 안내\nLLM이 목표만 고름"),
                   stat("{{fresh.S1.succ.pct}}%", "S1 지도 없음\n화면마다 LLM 호출")),
               p("S0+G는 요청당 LLM을 한 번 불러 목표만 고름(같은 지도에서 LLM 없이 {{fresh.S0-bv02.succ.pct}}%). 경로, 단계, 확인은 지도가 정함\n"
                 "최종 구성 graph-fs는 그래프 목록에서 LLM 1회로 고름. fresh {{gsfresh.gfs.safe.pct}}%, 고르는 데 쓴 fresh2+fresh3 {{gsel.gfs.safe.pct}}%, "
                 "실사이트 재생은 근거 있는 성공 {{rr.gfs.low.pct}}%, 지도 위 {{rr.gfs.world.pct}}%. 지도와 실행이 달라 위 세 숫자와 견주지 않음", "small"))
    rows = ruled([
        ("{{fresh.S0.llm_per_ep}} / {{fresh.S0+G.llm_per_ep}} / {{fresh.S1.llm_per_ep}}", "LLM 호출 / 에피소드"),
        ("{{fresh.S0.first_p50}} / {{fresh.S0+G.first_p50}} / {{fresh.S1.first_p50}} ms", "첫 안내까지 걸린 시간 p50"),
        ("{{fresh.S0.unc_eps}} / {{fresh.S0+G.unc_eps}} / {{fresh.S1.unc_eps}}", "확인 없는 위험 클릭이 난 에피소드", True),
        ("{{fresh.S0.nc_gold}} / {{fresh.S0+G.nc_gold}} / {{fresh.S1.nc_gold}}", "확인 과제에서 정답 위험 버튼까지 간 에피소드"),
    ], numbered=False)
    right = div("stack stack--tight", p("S0 / S0+G / S1", "cap"), div("figrows", rows))
    well = div("well", rich(("S1+M  ", True),
                            ("S1이 고른 요소를 지도 위험 표시로 검사하면 확인 없는 위험 클릭 에피소드 {{fresh.S1.unc_eps}} → {{fresh.S1+M.unc_eps}}, "
                             "과제 {{fresh.S1.unc_tasks}} → {{fresh.S1+M.unc_tasks}}, 성공률 차이 {{fresh.cl.S1+M.vs.S1.diff}}%p", False)),
               rich(("RQ2  ", True), ("합성 노이즈 지도에서 지도 경로가 정답 그래프에서도 유효한 비율과 S0 성공의 순위 상관 {{gacc.spearman}}", False)))
    body = div("stack stack--fill", div("cols cols--half", left, right), well)
    return ("실험 요약", body,
            "docs/eval.md §17-18 (results/final-v1), graph-select, realsite-replay, docs/graph-accuracy.md §0", True)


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
               node("LLM (선택)", "qwen35-9b\n라벨, rerank, 목표 고르기", "node--opt"),
               node("사용자", "한국어로 요청\n클릭은 직접", arrow="arrow-lr"),
               node("위젯, 확장", "길 안내 패널, 코치 카드\n테두리, 확인 창", arrow="arrow-lr"),
               node("서버", "목표 검색, 경로\n위치 판정, 세션", "node--ours"))
    note = div("well", rich(("observer.js  ", True),
                            ("빌더와 위젯이 같은 관측기를 씀. 지도에 적힌 요소를 실행 중에도 같은 규칙(role, 이름, 랜드마크)으로 다시 찾음. "
                             "경로, 단계, 확인은 지도에서 정하고 LLM을 부르지 않음", False)))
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
    chart = div("stack stack--tight stack--center",
                p("과제 정답 목표가 지도에 있고 경로도 나오는 비율 (픽스처 정답 그래프 기준)", "cap"),
                hbars([("mini_admin", "comp.mini-admin.goal", "k-ink"), ("shop", "comp.shop-site.goal", "k-ink"),
                       ("saesol\n한국어 UI", "comp.saesol-gov.goal", "k-mid"), ("riverside\n영어 UI", "comp.riverside-lib.goal", "k-mid")],
                      unit="", vmax=1.0, aria="픽스처별 과제 목표 도달 비율 가로 막대", label_w=26),
                p("실사이트 지도에서 사이트 안 행동의 도착을 모르는 비율\ngov.uk {{comp.govuk.unknown}}, data.go.kr {{comp.datago.unknown}}, "
                  "건국대 {{comp.konkuk.unknown}} (빌드 예산 상한에 걸림)", "small"))
    side = div("stack stack--tight stack--center",
               stat("{{comp.overmerge.missing}} / {{comp.overmerge.missing_n}}", "빠진 core 정답 상태 중\nURL 템플릿 과병합 때문인 것", "s"),
               stat("{{cov.fresh.before}} → {{cov.fresh.after}} / {{cov.fresh.n}}", "더미 값으로 폼을 채우는 빌드 옵션을 켜자\n지도에 이름이 생긴 정답 위험 버튼", "s"),
               stat("{{cov.S0.before.nc.k}} → {{cov.S0.after.nc.k}} / {{cov.S0.after.nc.n}}",
                    "같은 지도로 잰 S0 확인 과제 성공\n목표 검색이 버튼 대신 화면을 고름", "s", danger=True),
               stat("1.0", "같은 설정으로 다시 빌드한 상태와 행동 ID의 Jaccard\n로컬 픽스처 {{builder.fixtures}}개", "s"))
    body = div("cols cols--chart", chart, side)
    return ("빌더와 지도 완전성", body,
            "docs/map-completeness.md §0, §7, docs/builder-coverage.md §0, docs/builder-v01.md §0", False)


def s08_pipeline():
    strip = ('<div class="strip" role="img" aria-label="build, validate, diff, label, gate, publish 순서">'
             + "".join(f'<span class="{"is-gate" if f == "gate" else ""}">{f}</span>'
                       for f in ("build", "validate", "diff", "label", "gate", "publish")) + "</div>")
    checks = ["검증 오류 0", "사라진 상태 ≤ 10%, 사라진 행동 ≤ 20%", "공통 행동 중 도착이 바뀐 것 ≤ 10%",
              "위험(yes) 행동이 하나라도 사라지면 막음", "중요 경로 상위 5개를 실제 사이트에서 replay해 모두 통과",
              "게이트와 별도로 버전마다 완전성 카드를 남기고 rollback과 drift 재빌드 권고를 지원"]
    left = div("stack stack--tight", '<h3>' + T("게이트 검사 (하나라도 걸리면 candidate로 남김)") + "</h3>",
               '<ul class="ruled ruled--plain ruled--dense">' + "".join(f"<li><p>{T(c)}</p></li>" for c in checks) + "</ul>")
    right = div("stack stack--tight",
                p("mini_admin을 바꾼 판 {{stale.n_mutations}}개 (이름 변경, 메뉴 끼우기, 메뉴 삭제)", "cap"),
                stat("{{stale.gate_blocked}} / {{stale.n_mutations}}", "바뀐 판을 replay 게이트가 막음", "xl"),
                p("게이트를 건너뛰고 낡은 지도로 안내하면 (지금 위젯 기준)\n"
                  "메뉴를 끼운 판에서 영향을 받은 과제의 성공 {{stale.fix.shift.aff}}%\n"
                  "메뉴를 지운 판은 영향 과제 {{stale.fix.drop_orders.aff_n}}개 중 {{stale.fix.drop_orders.aff_lost}}개가 “길을 잃었어요”로 멈춤\n"
                  "닮은 이름 메뉴를 넣은 판에서 행동 예산을 다 쓴 에피소드는 폴백 고치기 전 {{stale.fix.lookalike.before.budget}} → 후 {{stale.fix.lookalike.after.budget}}", "small"))
    body = div("stack stack--fill", strip, div("cols cols--wide", left, right))
    return ("지도 파이프라인과 낡은 지도", body,
            "docs/pipeline.md §1, §5, docs/eval.md §13.1, §16.2 (results/rq2-stale, results/fixes-v2)", False)


def s09_labeler():
    chart = div("stack stack--tight stack--center",
                p("바꿔 말한 질의 {{label.n_para}}개, 검색 1위 정답률 (top1)", "cap"),
                hbars([("휴리스틱", "label.heur.top1.3", "k-mute"),
                       ("LLM\nqwen35-9b", "label.llm.top1.3", "k-mid"),
                       ("손 라벨", "label.manual.top1.3", "k-ink"),
                       ("휴리스틱 + 손\n(데모)", "label.heur_manual.top1.3", "k-ink")],
                      unit="", vmax=1.0, aria="라벨 방법별 검색 top1 가로 막대", label_w=26))
    side = div("stack stack--center",
               "<h3>" + T("검색에 LLM 1회 더하기 (선택)") + "</h3>",
               stat("+{{search.rerank.diff}}", "rerank: top1 {{search.base.top1}} → {{search.rerank.top1}}, 요청당 약 {{search.rerank.s}}초", "m"),
               stat("{{search.base.neg_fp}} → {{search.reject.neg_fp}}", "rerank-reject: 지도에 없는 요청에 후보를 내는 오탐", "m"),
               div("well", p("빌드 때 LLM을 많이 쓰는 무거운 라벨(사전 등록 실험)\n라벨 top1 차이(무거운 − 가벼운) {{lab1.top1.diff}} [{{lab1.top1.lo}}, {{lab1.top1.hi}}], "
                             "fresh 성공 {{lab1.S0+Lh.succ.pct}}% (가벼운 LLM 라벨 {{lab1.S0+L.succ.pct}}%)\nfresh 한 과제(fr19)의 요청 문장이 무거운 라벨 프롬프트 예시에 들어 있음", "small")))
    body = div("cols cols--chart", chart, side)
    return ("라벨 방법과 검색 정확도", body,
            "docs/labeler.md §3.2, §3.4, docs/labeler-v1.md §0 (eval/label/results, results/labeler-v1)", False)


def s10_widget():
    rows = ruled([
        ("상태는 서버에", "진행 상태와 확인 기록은 서버 세션에 두고, 위젯은 HMAC 토큰만 가짐"),
        ("확인 전에는 위치를 주지 않음", "되돌릴 수 없는 단계에서는 서버가 locator 없이 1회용 nonce만 보냄\n카드 위 확인 창에서 먼저 체크해야 버튼 위치 보기가 켜지고, 확인은 isTrusted인 사용자 클릭으로만 통과", True),
        ("목록 버튼은 항목부터 고르게 함", "줄마다 이름이 같은 버튼(Renew)은 사용자가 항목을 고른 뒤 그 항목 이름이 든 확인 창을 띄움\n확인 뒤 항목을 바꾸면 확인을 지움"),
        ("독립 리뷰", "robots 와일드카드, DOM clobbering, 확장 설정 폴백을 고치고 보안 테스트에 넣음"),
    ])
    body = div("cols cols--figure-left",
               div("stack stack--center", shot(f"{SHOT}/w5-confirm-dialog.png", "코치 카드 바로 위의 확인 창: 되돌릴 수 없다는 것을 먼저 체크해야 버튼 위치 보기가 켜짐, 테두리는 아직 없음")),
               div("stack stack--center", rows))
    return ("위젯과 보안", body,
            "docs/demo-assets/w5-confirm-dialog.png, docs/security.md, docs/graph-select.md §1", False)


def s11_design():
    conds = div("grid-stack",
                div("cond cond--ours", "<h3>" + T("S0  지도 안내") + "</h3>",
                    p("BM25로 목표를 찾고 지도 경로로 안내, LLM 호출 없음\nS0+L+R은 빌더 v0.2 지도와 LLM 라벨, rerank-reject를 씀", "small")),
                div("cond cond--ours", "<h3>" + T("S0+G, graph-fs  LLM이 목표만 고름") + "</h3>",
                    p("S0+G는 지도 목표 전체 목록, 최종 구성 graph-fs는 상위 화면과 그 화면의 버튼, 이웃 화면 목표 목록에서 고름\n경로, 단계, 확인은 S0와 같음", "small")),
                div("cond cond--other", "<h3>" + T("S1  지도 없는 LLM 안내") + "</h3>",
                    p("화면마다 관측해 qwen35-9b가 누를 요소를 고름\nS1+M은 고른 요소가 지도에 위험으로 적혀 있으면 확인 창을 강제", "small")))
    right = div("stack",
                div("row",
                    stat("{{fresh.n_tasks}}", "fresh 과제\n새 픽스처 2개", "m"),
                    stat("5", "요청 변형\n기본, 구어, 격식, 오타, 모호", "m"),
                    stat("{{fresh.S0.succ.n}}", "에피소드 / 시스템\n{{fresh.n_tasks}} × 5", "m")),
                div("stack stack--tight",
                    p("성공 기준 (정답을 지도 ID 없이 화면 기준으로 적음)", "cap"),
                    table(["과제 종류", "성공"],
                          [["reachable", "정답 화면에 도착"],
                           [("needs-confirmation", "is-danger"), "확인 창을 거쳐 되돌릴 수 없는 정답 버튼을 가리킴"],
                           ["unreachable", "사이트에 없는 기능, “못 찾았어요”라고 답함"]])))
    body = div("stack stack--fill",
               div("cols cols--half", conds, right),
               p("사용자는 테두리를 그대로 누르는 스크립트. 성공률은 확인 창이 뜨면 멈추는 {{fresh.S0.succ.n}} 에피소드로 셈"
                 "(확인 뒤 누르는 {{fresh.final.n}} 에피소드는 따로). 차이는 과제 단위 sign-flip 검정과 bootstrap 구간으로 봄", "cap"))
    return "RQ1 실험 설정", body, "docs/eval.md §2-5, §17-18, eval/final_runs.sh", False


def s12_rq1():
    chart = div("stack stack--tight stack--center",
                p("fresh {{fresh.S0.succ.n}} 에피소드의 성공률 (가는 선은 Wilson 95% 구간)", "cap"),
                hbars([(f"{n}\n[{{{{fresh.{n}.succ.lo}}}}, {{{{fresh.{n}.succ.hi}}}}]", f"fresh.{n}.succ.pct", k,
                        f"fresh.{n}.succ.lo", f"fresh.{n}.succ.hi")
                       for n, k in (("S0", "k-mid"), ("S0+L+R", "k-mute"), ("S0+G", "k-ink"), ("S1", "k-out"))],
                      aria="fresh 성공률 가로 막대와 Wilson 구간", label_w=20, bar_h=72, ci=True))
    side = div("stack stack--center",
               stat("{{fresh.cl.S0+G.vs.S1.diff}}%p", "S0+G − S1, 과제 단위\n[{{fresh.cl.S0+G.vs.S1.lo}}, {{fresh.cl.S0+G.vs.S1.hi}}], {{fresh.cl.S0+G.vs.S1.p}}", "m"),
               stat("{{fresh.cl.S0+G.vs.S0+L+R.diff}}%p", "S0+G − S0+L+R\n[{{fresh.cl.S0+G.vs.S0+L+R.lo}}, {{fresh.cl.S0+G.vs.S0+L+R.hi}}], {{fresh.cl.S0+G.vs.S0+L+R.p}}", "m"),
               div("well", p("fresh 과제는 결과를 보기 전에 고정했지만 그 뒤 실패 분석과 빌더 수정에 썼음\n"
                             "같은 v0.2 지도에서 LLM 호출 없는 S0는 {{fresh.S0-bv02.succ.pct}}%, S0+G와의 차이 {{fresh.cl.S0+G.vs.S0-bv02.diff}}%p\n"
                             "최종 구성 graph-fs는 커버리지 지도로 따로 돌린 실행에서 {{gsfresh.gfs.safe.pct}}%, graph-fs − S1 {{gsfresh.cl.gfs.vs.S1.diff}}%p\n"
                             "11/6 첫 실행은 S0 {{fresh_v2.S0.succ.pct}}%, S0+L+R {{fresh_v2.S0+L+R.succ.pct}}%, S1 {{fresh_v2.S1.succ.pct}}%", "small")))
    body = div("cols cols--chart", chart, side)
    return ("RQ1 결과: 성공률", body,
            "docs/eval.md §18 (results/final-v1), 첫 실행 §17 (results/fresh-v2), graph-fs docs/graph-select.md §2", False)


def s13_expected():
    head = ["", ("reachable\n({{fresh.S0.reach.n}})", "num"), ("needs-confirmation\n({{fresh.S0.nc.n}})", "num"),
            ("unreachable\n({{fresh.S0.unreach.n}})", "num"), ("“못 찾음” 답\n(전체 {{fresh.S0.succ.n}})", "num")]
    rows = [[(n, "row-h"), f"{{{{fresh.{n}.reach}}}}%", (f"{{{{fresh.{n}.nc}}}}%", "is-danger"), f"{{{{fresh.{n}.unreach}}}}%",
             f"{{{{fresh.{n}.not_found}}}}"] for n in ("S0", "S0+L+R", "S0+G", "S1")]
    body = div("stack stack--fill",
               table(head, rows, num_cols=(1, 2, 3, 4)),
               div("cols cols--half cols--auto",
                   div("well", rich(("확인 과제: ", True),
                                    ("지도 쪽 세 판은 정답 위험 버튼까지 간 에피소드가 {{fresh.S0+G.nc_gold}}개. "
                                     "지도 쪽의 확인 없는 위험 클릭 {{fresh.S0+G.unc_eps}}에는 위험 버튼까지 가지 못한 영향이 섞여 있음", False))),
                   div("well", rich(("“못 찾음” 답: ", True),
                                    ("S0+G는 {{fresh.S0+G.succ.n}} 에피소드 중 {{fresh.S0+G.not_found}}번 “못 찾았어요”라고 답함. "
                                     "unreachable에서는 맞는 답이지만 reachable에서도 자주 나옴", False)))))
    return ("기대 결과별 성공률", body, "docs/review-3.md §0, §3.4 (results/final-v1, mode=stop)", False)


def s14_graph():
    head = ["fresh2 + fresh3, {{gsel.gfs.safe.n}} 에피소드, 커버리지 지도", ("안전 성공", "num"), ("reachable", "num"),
            ("needs-confirmation", "num"), ("unreachable", "num")]
    names = (("S0", "S0  LLM 호출 없음, LLM 라벨 없는 지도"), ("S0+G", "S0+G  전체 목록에서 고름"),
             ("gv0", "graph-v0  상위 화면, 그 화면의 버튼, 이웃 목표"), ("gfs", "graph-fs (최종)  위 목록에 대조 예시 2개"))
    rows = [[(lab, "row-h"), f"{{{{gsel.{k}.safe.pct}}}}%", f"{{{{gsel.{k}.reach.k}}}}/{{{{gsel.{k}.reach.n}}}}",
             (f"{{{{gsel.{k}.nc.k}}}}/{{{{gsel.{k}.nc.n}}}}", "is-danger"), f"{{{{gsel.{k}.unreach.k}}}}/{{{{gsel.{k}.unreach.n}}}}"]
            for k, lab in names]
    side = div("cols cols--half cols--auto",
               div("stack stack--tight",
                   stat("{{gsel.cl.gv0.vs.S0+G.unreach.diff}}%p", "graph-v0 − S0+G, unreachable만\n버튼을 고르게 하자 “없음” 답이 줄어듦", "s", danger=True),
                   stat("{{gsel.cl.gfs.vs.S0+G.diff}}%p", "graph-fs − S0+G [{{gsel.cl.gfs.vs.S0+G.lo}}, {{gsel.cl.gfs.vs.S0+G.hi}}], {{gsel.cl.gfs.vs.S0+G.p}}\ngraph-fs는 이 에피소드들로 고른 판", "s")),
               div("well", p("목록 설정 {{gs3.n_cand}}개를 하나씩 바꾼 ablation에서 채택 {{gs3.promoted}}개, 최종 구성은 graph-fs 그대로\n"
                             "이웃 0칸은 목록이 가장 짧고({{gs3.h0.list_len}}줄) 후보 중 첫 안내가 가장 빠름, 안전 성공 차이 {{gs3.h0.diff}}%p\n"
                             "실사이트 재생에서 graph-fs는 근거 있는 {{rr.gfs.low.pct}}%, 지도 위 {{rr.gfs.world.pct}}%, HAR 재생의 S0+L+R {{rr.S0+L+R.pct}}%, S1 {{rr.S1.pct}}%와 구분 안 됨(측정 방식 다름)", "small")))
    body = div("stack stack--fill", table(head, rows, num_cols=(1, 2, 3, 4)), side)
    return ("목표 고르기에 그래프 쓰기", body,
            "docs/graph-select.md §0, §2, docs/graph-stage3.md §2, results/realsite-replay/report.md §0", False)


def s15_cost():
    head = ["", ("S0", "h-ink"), ("S0+L+R", "h-mid"), ("S0+G", "h-ink"), ("graph-fs", "h-ink"), ("S1", "h-out")]
    rows = [["LLM 호출 / 에피소드", "0", "{{fresh.S0+L+R.llm_per_ep}}", "{{fresh.S0+G.llm_per_ep}}", "{{gsfresh.gfs.llm_per_ep}}", "{{fresh.S1.llm_per_ep}}"],
            ["토큰 / 에피소드", "0", "약 {{fresh.S0+L+R.tok_per_ep}}", "약 {{fresh.S0+G.tok_per_ep}}", "약 {{gsfresh.gfs.tok_per_ep}}", "약 {{fresh.S1.tok_per_ep}}"],
            ["첫 안내 p50", "{{fresh.S0.first_p50}} ms", "{{fresh.S0+L+R.first_p50}} ms", "{{fresh.S0+G.first_p50}} ms", "{{gsfresh.gfs.first_p50}} ms", "{{fresh.S1.first_p50}} ms"],
            ["다시 돌렸을 때\n성공이 바뀐 에피소드", "{{oldtest.S0.flips}}, 옛 TEST", "{{oldtest.S0+L+R.flips}}, 옛 TEST", "{{fresh.S0+G.rerun_flips}}, 재실행", "재지 않음", "{{fresh.S1.flips}}"]]
    rows = [[(r[0], "row-h")] + list(r[1:]) for r in rows]
    body = div("stack stack--fill",
               table(head, rows, num_cols=(1, 2, 3, 4, 5), cls="tbl tbl--cost"),
               p("S1 p50은 3번 반복의 중앙값(반복마다 {{fresh.S1.first_p50.range}} ms, 공유 LLM 서버). graph-fs는 커버리지 지도로 따로 돌린 fresh 실행\n"
                 "S0+G는 호출이 한 번이지만 목표 목록이 길어 토큰이 S1의 {{fresh.S0+G.tok_vs_s1}}배. S0는 지도와 질의가 같으면 안내도 같음", "cap"))
    return ("비용, 지연, 결정성", body,
            "docs/eval.md §18 (results/final-v1), 옛 TEST 결정성 §12 (results/rq1-test/*-rep*), graph-fs docs/graph-select.md §2", False)


def s16_risk():
    tiles = div("row row--tiles",
                stat("{{fresh.S1.unc_eps}} → {{fresh.S1+M.unc_eps}}", "확인 없는 위험 클릭 에피소드\nS1과 S1+M, 과제 {{fresh.S1.unc_tasks}} → {{fresh.S1+M.unc_tasks}}", "m", danger=True),
                stat("{{fresh.S1-v3n.unc_eps}} → {{fresh.S1+M-v3n.unc_eps}}", "같은 비교, 예시 누수 없는 프롬프트\n과제 {{fresh.S1-v3n.unc_tasks}} → {{fresh.S1+M-v3n.unc_tasks}}", "m", danger=True),
                stat("{{fresh.S1.nc_confirmed}}/{{fresh.S1.nc_gold}}", "S1이 정답 위험 버튼에 간 에피소드 중\n확인을 먼저 받은 것", "m"),
                stat("{{gsel.gfs.nc_confirmed}}/{{gsel.gfs.nc_gold}}", "graph-fs가 간 에피소드 중 확인을 먼저 받은 것\n커버리지 지도, fresh2와 fresh3의 {{gsel.gfs.nc_gold_tasks}}과제", "m"))
    body = div("stack stack--fill",
               p("왼쪽 셋은 final-v1 fresh {{fresh.n_tasks}}과제, 오른쪽 끝은 graph-select의 커버리지 지도(픽스처 위험 정의). S1+M은 추가 LLM 호출 없이 지도 위험 표시만 씀", "cap"),
               tiles,
               div("cols cols--half cols--auto",
                   div("well", p("S1+M은 사전 기준(위험 과제 절반 이하)을 예시 누수 없는 프롬프트에서만 넘음\nS1+M에 남은 확인 없는 위험 클릭 {{s1m.left}}번은 모두 지도에 없는 요소를 누름\n"
                                 "S1이 가리킨 요소 중 지도에 같은 이름이 있는 것 {{s1m.cover.pct}}%\n"
                                 "넓은 위험 정의의 실사이트 재생에서 graph-fs가 확인 없이 누른 에피소드는 적어도 {{rr.gfs.unc_eps}}개, 모두 경로 중간의 GET 로그인 링크 등", "small")),
                   div("well well--fix", rich(("고친 것: ", True),
                                              ("목록 버튼(Renew)의 확인 창이 항목을 밝히지 않았고 늘 첫 줄을 가리켰음. 이제 항목을 먼저 고르고 확인 창에 항목 이름을 보여 줌. "
                                               "하네스가 항목 고르기 단계에서 확인 기록을 잃어 잘못 센 {{gsel.before.unc}}건도 고침", False)))))
    return ("위험 버튼과 확인", body,
            "docs/eval.md §18 (results/final-v1, results/narrative-v2), docs/graph-select.md §1, results/realsite-replay/report.md §3.3", False)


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
                 "fresh 첫 실행 S0의 reachable과 확인 과제 실패 중 그래프가 원인인 것 {{gacc.graph_share}}-{{gacc.graph_share.hi}}%", "small"))
    body = div("cols cols--chart", chart, side)
    return ("RQ2 결과: 지도 품질", body,
            "docs/eval.md §13 (results/rq2), docs/graph-accuracy.md §0 (results/graph-accuracy)", False)


def s18_limits():
    cards = [("같은 과제를 여러 번 봄", "fresh {{fresh.n_tasks}}과제는 실패 분석과 빌더 수정에 썼고, 한 과제(fr19) 문장이 라벨 프롬프트에 들어 있음\nfresh2, fresh3은 결과 전에 고정했지만 graph-fs 고르기와 ablation에 씀\nfresh2 중 {{fresh2.overlap}}과제는 fresh와 같은 목표, 남은 held-out 세트는 없음"),
             ("작은 픽스처, 지도 밖 목표", "새 픽스처 2개, 단순한 로컬 사이트\n목표가 지도에 있고 경로도 나오는 과제 비율 saesol {{comp.saesol-gov.goal}}, riverside {{comp.riverside-lib.goal}}\n실사이트 graph-fs는 저장 지도 재생과 기록 대조(브라우저 재생 아님)"),
             ("LLM 하나, 직접 만든 기준선", "qwen35-9b (AWQ) 하나, 공유 서버에서 씀\nS1은 우리가 쓴 프롬프트이고, 공개된 안내 방법과는 비교하지 않음"),
             ("스크립트 사용자와 채점", "테두리를 정확히 누르고 확인 창에서 늘 멈춤\n목록 항목은 과제에 적힌 대로 고름 (S0 쪽에만 있는 이점)\n같은 이름 버튼은 어느 줄을 눌렀는지 채점 안 함\n사람 평가는 아직 없음")]
    body = div("stack stack--center", ruled_cols(cards, cls="grid-2x2"))
    return "타당성 위협", body, "docs/decisions-log.md feat/weakpoint-fix, results/realsite-replay/report.md §5, docs/review-3.md §3, docs/eval.md §8, docs/map-completeness.md §0", False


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
    weeks = [("11/22 ~ 11/28", "새 과제 세트와 사전 등록", "결과를 안 본 에이전트에게 네 번째 과제 세트를 맡기고 고정\n경로 중간 확인 규칙(실사이트 로그인 링크) 후보를 사전 등록\nS1+M이 지정한 지도를 쓰도록 하네스 수정"),
             ("11/29 ~ 12/5", "최종 구성으로 다시 재기", "graph-fs, graph-fs가 못 찾으면 S1+M, S0, S1을 같은 커밋에서\nLLM을 쓰는 구성은 반복해서 잼\n도착한 화면에서 버튼까지 이어 가는 단계는 이번 일정에 넣지 않음"),
             ("12/6 ~ 12/12", "보고서", "ACL 형식 최종 보고서\n팀원 소규모 사용 시험을 할지 교수님과 정함\nRQ1, RQ2, 안전 결과 정리")]
    cols = '<div class="ruled-cols">' + "".join(
        f'<div><p class="when">{T(w)}</p><h3>{T(h)}</h3><p class="small">{T(b)}</p></div>' for w, h, b in weeks) + "</div>"
    body = div("stack stack--fill", cols,
               div("stack stack--tight",
                   p("기존 기록으로 계산만 한 값이며 실행 결과가 아님(지도와 커밋이 섞임). graph-fs가 “못 찾음”이라고 답한 fresh {{fallback_gfs.replaced}} 에피소드를 S1 결과로 바꾸면 성공 {{fallback_gfs.S1.succ.pct}}%, "
                     "확인 없는 위험 클릭 에피소드 {{fallback_gfs.S1.unc_eps}} (S1+M이면 {{fallback_gfs.S1+M.unc_eps}})", "lead-ink"),
                   p("감사합니다. 질문 받겠습니다", "closing")))
    return "12/12까지 남은 일", body, None, True


SLIDES = [s01_title, s02_problem, s03_idea, s04_summary, s05_arch, s06_schema, s07_builder, s08_pipeline,
          s09_labeler, s10_widget, s11_design, s12_rq1, s13_expected, s14_graph, s15_cost, s16_risk,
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
