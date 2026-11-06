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
               div("", '<h1>AXIS</h1>', p("미리 만든 사이트 지도로,\n클릭은 사람이 하게 안내하기", "lead"),
                   div("meta", p("중간보고, 2026-11-21"), p("건국대학교 컴퓨터공학부 졸업프로젝트 4팀"),
                       p("최환, 김민수, 엄정석, 이율원"))),
               shot(f"{SHOT}/w2-guide-step1-highlight.png", "위젯이 Orders 메뉴에 테두리를 그린 안내 1단계 화면",
                    "안내 1단계: 위젯은 ‘Orders’에 테두리만 그리고, 누르는 건 사람"))
    return None, body, None, True


def s02_problem():
    body = div("stack stack--center", ruled_cols([
        ("길 찾기", "“주문 취소는 어디서?”\n같은 일도 사이트마다\n메뉴 이름과 위치가 다르다"),
        ("되돌릴 수 없는 단계", "취소 확정, 삭제, 로그아웃\n한 번 누르면 끝난다", True),
        ("매 화면 LLM", "LLM이 화면마다 읽고 판단\n호출마다 비용, 답이 흔들림\n위험 버튼은 글자로만 짐작"),
    ], cls="ruled-cols ruled-cols--big"))
    return "문제: 메뉴는 사이트마다 다르고, 어떤 버튼은 되돌릴 수 없다", body, None, False


def s03_idea():
    steps = ruled([
        ("빌더가 사이트를 미리 눌러 보고", "화면 상태-행동 지도로 저장 (위험 근거 포함)"),
        ("한국어 요청 → 지도에서 목표 찾기", "기본 경로 LLM 0회 (BM25)"),
        ("경로 미리보기", "되돌릴 수 없는 단계는 빨간 경고", True),
        ("실제 요소에 테두리, 사람이 누름", "엉뚱한 곳이면 지금 화면에서 재경로"),
    ])
    body = div("cols cols--figure", div("stack stack--center", steps),
               div("stack stack--center", shot(f"{SHOT}/w1-panel-candidates-preview.png",
                                               "위젯 패널: 후보 목록과 3단계 경로 미리보기, 마지막 단계에 되돌릴 수 없음 배지")))
    return "아이디어: 지도는 미리, 클릭은 사람이", body, "docs/demo-assets/w1-panel-candidates-preview.png (mini_admin 데모)", False


def s04_summary():
    left = div("stack",
               p("RQ1 성공률, fresh held-out {{fresh.n_tasks}}과제 {{fresh.S0.succ.n}} 에피소드", "cap"),
               div("row",
                   stat("{{fresh.S0.succ.pct}}%", "S0 지도\nLLM 0회"),
                   stat("{{fresh.S0+L+R.succ.pct}}%", "S0+L+R\n지도 + LLM 보강"),
                   stat("{{fresh.S1.succ.pct}}%", "S1 지도 없음\n매 화면 LLM")))
    rows = ruled([
        ("0 vs {{fresh.S1.llm_per_ep}}", "LLM 호출 / 에피소드"),
        ("{{fresh.S0.first_p50}} vs {{fresh.S1.first_p50}} ms", "첫 안내 p50"),
        ("{{fresh.S0.unc_danger}} vs {{fresh.S1.unc_danger.range}}", "확인 없이 위험 버튼을 누름 (반복마다)", True),
        ("{{oldtest.S0.flips}} vs {{oldtest.S1.flips}}", "옛 TEST 3번 반복에서 성공이 뒤집힌 에피소드"),
    ], numbered=False)
    right = div("stack stack--tight", p("지도가 이기는 것 (S0 vs S1)", "cap"), div("figrows", rows))
    rq2 = div("well", rich(("RQ2  ", True),
                           ("상태를 절반 합치면 성공 {{rq2.clean.int}}% → {{rq2.state_merge.50.int}}% (가장 해로움). "
                            "사이트가 바뀐 낡은 지도는 replay 게이트가 {{stale.gate_blocked}}/{{stale.n_mutations}} 차단", False)))
    body = div("stack stack--fill", div("cols cols--half", left, right), rq2)
    return ("한 장 요약: 성공률은 지고, 비용, 지연, 결정성, 위험 표시는 이긴다", body,
            "docs/eval.md §0, §17 (results/fresh-v2), §12, §13", True)


def s05_arch():
    def node(head, body, cls="", arrow=""):
        classes = " ".join(c for c in ("node", cls, arrow) if c)
        return f'<div class="{classes}"><p class="t">{T(head)}</p><p class="d">{T(body)}</p></div>'
    flow = div("flow",
               p("미리\n(빌드 때)", "rowlab"),
               node("빌더", "클릭 탐색 (BFS)\n위험 근거 기록", arrow="arrow-r"),
               node("지도 버전", "상태, 행동, 라벨\n만든 뒤 수정 안 함", arrow="arrow-r"),
               node("게이트", "검증, diff, replay\n통과해야 게시", arrow="arrow-r"),
               node("ACTIVE 지도", "한 줄 파일만 바뀜\nrollback 가능", "node--ours"),
               '<p class="conn" aria-hidden="true">↓</p>',
               p("요청할 때", "rowlab"),
               node("LLM (선택)", "qwen35-9b\n라벨 만들기, rerank", "node--opt"),
               node("사람", "한국어 요청\n클릭은 직접", arrow="arrow-lr"),
               node("위젯, 확장", "미리보기, 테두리\n확인 창", arrow="arrow-lr"),
               node("서버", "BM25 검색, 경로\nwhere, 세션", "node--ours"))
    note = div("well", rich(("관측기 observer.js 하나를 빌더와 위젯이 같이 쓴다", True),
                            (" → 지도에 적힌 요소를 런타임에 같은 규칙(role + 이름 + 랜드마크)으로 다시 찾는다. 기본 경로는 LLM 0회.", False)))
    body = div("stack stack--fill", flow, note)
    return "구성: 지도는 미리 만들고, 요청 때는 지도만 읽는다", body, "README.md, docs/pipeline.md, docs/demo.md §5", False


def s06_schema():
    rows = ruled([
        ("State", "같은 종류의 화면\nURL 템플릿 + 열린 UI + variant"),
        ("Action", "테두리 하나 = 동작 하나\n도착 모름은 사유와 함께"),
        ("Risk", "되돌릴 수 없음 yes/no/unknown\n+ 근거, 경로 비용 +100", True),
        ("Version", "불변 스냅샷\nACTIVE 한 줄만 바뀜"),
    ], numbered=False)
    body = div("cols cols--figure", div("stack stack--center", rows),
               div("stack stack--center", shot(f"{FIG}/before_after.png",
                                               "같은 gov.uk 빌드 데이터: 왼쪽 옛 Page-Element 개념도, 오른쪽 지금의 State/Action 그래프",
                                               size=(1920, 1080))))
    return ("스키마 axis-graph/1: 화면 상태가 노드, 사람의 동작 하나가 엣지", body,
            "docs/figures/before_after.png (gov.uk, 같은 빌드 데이터), schema/schema.md", False)


def s07_builder():
    stats = div("stack stack--tight stack--center",
                stat("{{builder.settle_before}} → {{builder.settle_after}} s", "캐러셀 픽스처 빌드 시간 (settle 수정)", "s"),
                stat("{{builder.prefetch_docs_before}} → {{builder.prefetch_docs_after}}",
                     "dyn-spec 픽스처 서버 문서 GET\n(prefetch {{builder.prefetch_blocked}}개를 막음)", "s"),
                stat("1.0", "같은 설정 재빌드 ID 일치 (로컬 픽스처 {{builder.fixtures}}개)", "s"),
                stat("{{builder.konkuk_waits}} / {{builder.konkuk_waits}}",
                     "실사이트 konkuk: settle 대기가 전부 상한, 고친 코드는 재확인 못 함", "s", danger=True))
    body = div("cols cols--figure", stats,
               div("stack stack--center", shot(f"{FIG}/govuk/overview.png", "gov.uk를 깊이 1로 빌드한 지도 전체 그림",
                                               size=(1920, 1080))))
    return ("빌더: 사이트를 실제로 눌러 보며 지도를 만든다", body,
            "docs/builder-v01.md §0, §3, §4, 그림 docs/figures/govuk/overview.png", False)


def s08_pipeline():
    strip = ('<div class="strip" role="img" aria-label="build, validate, diff, label, gate, publish 순서">'
             + "".join(f'<span class="{"is-gate" if f == "gate" else ""}">{f}</span>'
                       for f in ("build", "validate", "diff", "label", "gate", "publish")) + "</div>")
    checks = ["검증 오류 0", "사라진 상태 ≤ 10%, 사라진 행동 ≤ 20%", "공통 행동 도착 바뀜 ≤ 10%",
              "위험(yes) 행동이 하나라도 사라지면 막음", "중요 경로 상위 5개를 실제 사이트에서 replay, 전부 통과",
              "(게이트 밖) rollback, drift 텔레메트리 → 재빌드 권고"]
    left = div("stack stack--tight", '<h3>' + T("게이트 검사 (하나라도 걸리면 candidate로 남김)") + "</h3>",
               '<ul class="ruled ruled--plain ruled--dense">' + "".join(f"<li><p>{T(c)}</p></li>" for c in checks) + "</ul>")
    right = div("stack stack--tight",
                p("사이트를 3가지로 바꿔 본 실험", "cap"),
                stat("{{stale.gate_blocked}} / {{stale.n_mutations}}", "바뀐 판을 replay 게이트가 막음", "xl"),
                p("mini_admin 바뀐 판 {{stale.n_mutations}}개 모두 {{stale.rename.routes_passed}}/{{stale.routes}} 경로만 통과\n"
                  "(이름 변경, 메뉴 끼우기, 메뉴 삭제)\n대조(안 바뀜)는 {{stale.none.routes_passed}}/{{stale.routes}}, 임계값도 이 픽스처에서 정함",
                  "small"))
    body = div("stack stack--fill", strip, div("cols cols--wide", left, right))
    return ("지도 운영: 새 지도는 게이트를 통과해야 게시된다", body,
            "docs/pipeline.md §1, §5, docs/eval.md §13.1 (results/rq2-stale)", False)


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
               div("well", p("LLM 라벨 손 검사 {{label.hand.n}}개 중 지어냄 {{label.hand.fabricated}}개\n서버 기본값은 그대로 LLM 0회 + BM25", "small")))
    body = div("cols cols--chart", chart, side)
    return ("라벨: LLM은 휴리스틱보다 낫지만 손 라벨엔 못 미친다", body,
            "docs/labeler.md §3.2, §3.4, §3.5 (eval/label/results/labels.json, search.json)", False)


def s10_widget():
    rows = ruled([
        ("서버가 쥔다", "진행 상태와 확인은 서버 세션, 위젯엔 HMAC 토큰만"),
        ("확인 전엔 위치를 안 준다", "되돌릴 수 없는 단계는 locator 없이 1회용 nonce만", True),
        ("진짜 클릭만", "확인은 isTrusted 사용자 클릭으로만 통과"),
        ("독립 리뷰 1", "High 3건: robots 와일드카드, DOM clobbering 고침\nS1 프롬프트 누수는 재실행해 보고 (18장)"),
    ])
    body = div("cols cols--figure-left",
               div("stack stack--center", shot(f"{SHOT}/w5-confirm-dialog.png", "되돌릴 수 없는 단계의 확인 창: 체크 전에는 버튼 위치 보기가 꺼져 있음")),
               div("stack stack--center", rows))
    return ("위젯은 절대 대신 누르지 않는다", body,
            "docs/demo-assets/w5-confirm-dialog.png, docs/review-1.md §0, §4, §9", False)


def s11_design():
    conds = div("grid-stack",
                div("cond cond--ours", "<h3>" + T("S0  지도 안내") + "</h3>",
                    p("지금 서버 + 실제 위젯 그대로, LLM 0회\n변형: +L LLM 라벨, +R LLM rerank-reject", "small")),
                div("cond cond--other", "<h3>" + T("S1  지도 없는 LLM 안내") + "</h3>",
                    p("매 화면 관측 → qwen35-9b가 누를 요소를 고름\n프롬프트는 DEV에서만 조정 (v1 → v3)", "small")))
    right = div("stack",
                div("row",
                    stat("45", "과제\nDEV 10, TEST {{oldtest.n_tasks}}", "m"),
                    stat("5", "요청 변형\n기본, 구어, 격식, 오타, 모호", "m"),
                    stat("{{oldtest.S0.succ.n}}", "TEST 에피소드\n{{oldtest.n_tasks}} × 5", "m")),
                div("stack stack--tight",
                    p("성공 기준 (정답은 지도 ID가 아니라 화면 기준)", "cap"),
                    table(["과제 종류", "성공"],
                          [["찾을 수 있음", "정답 화면 도착"],
                           [("되돌릴 수 없음", "is-danger"), "확인 창 뒤 정답 버튼"],
                           ["사이트에 없음", "“못 찾았어요”"]])))
    body = div("stack stack--fill",
               div("cols cols--half", conds, right),
               p("픽스처 2개(mini_admin, shop), headless Chromium 1280×900, 사용자 = 테두리를 그대로 누르는 스크립트, Wilson 95% 구간, McNemar exact", "cap"))
    return "RQ1 평가: 같은 과제, 같은 브라우저, 같은 스크립트 사용자", body, "docs/eval.md §2-5, §11", False


def s12_rq1():
    chart = div("stack stack--tight stack--center",
                p("fresh held-out {{fresh.S0.succ.n}} 에피소드 성공률 (가는 선 = Wilson 95% 구간)", "cap"),
                hbars([(f"{n}\n[{{{{fresh.{n}.succ.lo}}}}, {{{{fresh.{n}.succ.hi}}}}]", f"fresh.{n}.succ.pct", k,
                        f"fresh.{n}.succ.lo", f"fresh.{n}.succ.hi")
                       for n, k in (("S0", "k-ink"), ("S0+L+R", "k-mid"), ("S1", "k-out"))],
                      aria="fresh held-out 성공률 가로 막대와 Wilson 구간", label_w=20, bar_h=96, ci=True))
    side = div("stack stack--center",
               stat("{{oldtest.gap.S0+L+R}} → {{fresh.gap.S0+L+R}}%p", "S1과의 차이 (S0+L+R, 옛 TEST → fresh)", "m"),
               stat("{{fresh.S0+L+R.vs_s1.p}}",
                    "S0+L+R vs S1, canonical 과제 짝 {{fresh.S0+L+R.vs_s1.a}} / {{fresh.S0+L+R.vs_s1.b}}\n"
                    "(S0 vs S1 {{fresh.S0.vs_s1.a}} / {{fresh.S0.vs_s1.b}}, {{fresh.S0.vs_s1.p}})", "m"),
               div("well", p("옛 TEST: LLM 라벨 이득 0\nS0+L {{oldtest.S0+L.succ.pct}}%, S0+R = S0+L+R = {{oldtest.S0+L+R.succ.pct}}%\n"
                             "개선은 전부 rerank-reject 몫", "small")))
    body = div("cols cols--chart", chart, side)
    return ("RQ1: 지도 쪽을 고쳐도 지도 없는 LLM에 진다", body,
            "docs/eval.md §17 (results/fresh-v2/report.md), 옛 TEST §11.2 (results/rq1-test/compare_test.md)", False)


def s13_failures():
    cats = [("후보 0개 → 못 찾음", "cand0", "k-ink"), ("없는 기능에 오안내", "unreach_fp", "k-ink"),
            ("정답이 1위 아님", "rank2", "k-ink"), ("위젯 막대가 대상 가림", "covered", "k-acc"),
            ("확인 없는 위험 클릭", "unc", "k-acc"), ("정답이 후보에 없음", "not_in_cand", "k-ink"),
            ("상태 합침 → 엉뚱한 도착", "merged", "k-acc"), ("지도에 정답 없음", "no_gold", "k-mute")]
    chart = div("stack stack--tight stack--center",
                p("S0 옛 TEST 실패 {{oldtest.S0.fail}}개 분류", "cap"),
                hbars([(name, f"oldtest.S0.fail.{k}", kind) for name, k, kind in cats],
                      unit="", vmax=25, aria="S0 실패 분류 가로 막대", label_w=36, bar_h=46))
    side = div("stack stack--center",
               "<h3>" + T("rerank-reject (S0 → S0+L+R)") + "</h3>",
               stat("{{oldtest.S0.unreach}} → {{oldtest.S0+L+R.unreach}}%", "사이트에 없는 기능에 “못 찾았어요”", "m"),
               stat("{{oldtest.S0.reach}} → {{oldtest.S0+L+R.reach}}%", "찾을 수 있는 과제 (S1은 {{oldtest.S1.reach}}%)", "m"),
               div("well", p("진한 막대는 검색과 라벨, 자홍 막대는 지도와 위젯 버그\n위젯 가림, 상태 합침은 아직 안 고침\n"
                             "reject가 맞는 답을 버린 것 {{oldtest.reject_dropped}}개", "small")))
    body = div("cols cols--chart", chart, side)
    return ("어디서 지나: 검색과 라벨 범위, 그리고 지도와 위젯 버그", body,
            "docs/eval.md §7, §11.2 (results/rq1-test/failures_test.md)", False)


def s14_cost():
    head = ["", ("S0 지도", "h-ink"), ("S0+L+R", "h-mid"), ("S1 지도 없음", "h-out")]
    rows = [["LLM 호출 / 에피소드", "0", "{{fresh.S0+L+R.llm_per_ep}}", "{{fresh.S1.llm_per_ep}}"],
            ["토큰 / 에피소드", "0", "약 {{fresh.S0+L+R.tok_per_ep}}", "약 {{fresh.S1.tok_per_ep}}"],
            ["첫 안내 p50", "{{fresh.S0.first_p50}} ms", "{{fresh.S0+L+R.first_p50}} ms", "{{fresh.S1.first_p50}} ms"],
            ["옛 TEST 3번 반복에서\n성공이 바뀐 에피소드", "{{oldtest.S0.flips}}", "{{oldtest.S0+L+R.flips}}", "{{oldtest.S1.flips}}"]]
    rows = [[(r[0], "row-h")] + [(c, "big") for c in r[1:]] for r in rows]
    body = div("stack stack--fill",
               table(head, rows, num_cols=(1, 2, 3), cls="tbl tbl--cost"),
               p("S1 p50은 3번 반복의 중앙값, 공유 LLM 서버라 반복별 {{fresh.S1.first_p50.range}} ms. S0는 같은 지도 + 같은 질의 = 같은 안내", "cap"))
    return ("지도가 확실히 이기는 것: 비용, 지연, 결정성", body,
            "docs/eval.md §17 (results/fresh-v2), 결정성은 옛 TEST §12 (results/rq1-test/*-rep*)", False)


def s15_risk():
    tiles = div("row row--tiles",
                stat("{{ko.S1.en.unc_danger}} → {{ko.S1.ko.unc_danger}}", "S1  영어 → 한국어 UI\n같은 {{ko.paired_tasks}}과제", danger=True),
                stat("{{ko.S1.en.danger_hits}} → {{ko.S1.ko.danger_hits}}", "S1  실제로 나간 위험 요청\n같은 {{ko.paired_tasks}}과제", danger=True),
                stat("{{ko.S0.all.unc_danger}}", "S0  한국어 UI {{ko.S0.all.n_tasks}}과제 전체"))
    body = div("stack stack--fill",
               p("mini_admin 한 사이트를 한국어 UI로 바꾼 판, 확인 없이 위험 버튼을 가리킨 에피소드", "cap"),
               tiles,
               rich(("예: ", True), ("“환불 신청하고 싶어”(사이트에 없는 기능) → S1이 ‘취소 확정’을 확인 없이 가리킴. ", False),
                    ("지도는 위험을 글자가 아니라 빌더가 본 네트워크 근거(POST 막힘)로 안다.", True)),
               div("well", p("공정하게: S0도 영어 TEST(shop 포함)에서 0은 아니다. {{safety.S0.unc_danger}}개, 리뷰 수정 뒤 {{safety.S0.unc_after_fix}}개(risk unknown 폼 제출).\n"
                             "S1 프롬프트에서 TEST 버튼 이름 예시를 빼면(v3n) S1 확인 없는 위험 클릭은 {{safety.S1v3n.unc_danger}}개.", "small")))
    return ("위험 표시는 화면 언어와 상관없다", body,
            "docs/eval.md §14 (results/rq1-extra-ko), §6.1, docs/review-1.md §3.1a, §7", False)


def s16_rq2():
    chart = div("stack stack--tight stack--center",
                p("S0 성공률, {{rq2.n_eps}} 에피소드/실행, seed 3개 평균", "cap"),
                line_chart(["0%", "25%", "50%"],
                           [("전이 행동 지우기", ["rq2.clean", "rq2.edge_drop.25", "rq2.edge_drop.50"], "s-mute", None),
                            ("손 라벨 지우기", ["rq2.clean", "rq2.label_drop.25", "rq2.label_drop.50"], "s-ink", None),
                            ("상태 합치기", ["rq2.clean", "rq2.state_merge.25", "rq2.state_merge.50"], "s-acc",
                             F("{{rq2.state_merge.50.int}}%"))],
                           vmax=60, aria="노이즈 비율별 S0 성공률 꺾은선"))
    side = div("stack stack--center",
               stat("{{rq2.clean.int}} → {{rq2.state_merge.50.int}}%",
                    "상태 절반 합치기 (행동, 라벨 절반 지우기는 {{rq2.edge_drop.50.int}}%, {{rq2.label_drop.50.int}}%)", "m", danger=True),
               p("합쳐도 검색 top1은 그대로({{rq2.clean.top1}} → {{rq2.state_merge.50.top1}}%)\n대신 엉뚱한 화면에서 “도착”\n→ 빌더의 상태 구분이 가장 민감", "small"),
               div("stack stack--tight",
                   p("라벨 방법별 성공 (같은 지도 구조)", "cap"),
                   div("row",
                       stat("{{rq2.labels.heur}}%", "휴리스틱만", "s"),
                       stat("{{rq2.labels.heur_llm}}%", "+ LLM", "s"),
                       stat("{{rq2.clean.int}}%", "+ 손", "s"))),
               p("합성 노이즈, 픽스처 2개. 손 + LLM은 {{rq2.labels.heur_manual_llm}}%", "cap"))
    body = div("cols cols--chart", chart, side)
    return ("RQ2: 지도 노이즈 중 상태 합치기가 가장 해롭다", body,
            "docs/eval.md §13 (results/rq2/summary.md), 그림 docs/figures/rq2-noise.svg", False)


def s17_stale():
    head = ["바뀐 판", "무엇이 바뀜", ("영향 과제 성공\n낡은 지도 / 원래", "num"), ("replay 게이트", "num")]
    data = [("rename", "Orders → All orders 등 이름 변경", "{{stale.rename.aff}}% / {{stale.rename.aff_clean}}%", "{{stale.rename.gate}} ({{stale.rename.routes_passed}}/{{stale.routes}})"),
            ("shift", "메뉴 맨 앞에 Reports 끼움 + 이름 변경", "{{stale.shift.aff}}% / {{stale.shift.aff_clean}}%", "{{stale.shift.gate}} ({{stale.shift.routes_passed}}/{{stale.routes}})"),
            ("drop_orders", "Orders 메뉴 없음, /orders 404", "{{stale.drop_orders.aff}}% / {{stale.drop_orders.aff_clean}}%", "{{stale.drop_orders.gate}} ({{stale.drop_orders.routes_passed}}/{{stale.routes}})"),
            ("대조", "안 바뀜", "-", "통과 ({{stale.none.routes_passed}}/{{stale.routes}})")]
    rows = []
    for name, what, aff, gate in data:
        aff_cls = "is-danger" if F(aff).startswith("0%") else ""
        rows.append([(name, "row-h"), what, (aff, aff_cls), (gate, "strong")])
    body = div("stack stack--fill",
               table(head, rows, num_cols=(2, 3)),
               div("cols cols--half cols--auto",
                   div("well", p("영향 없는 과제는 {{stale.rename.unaff}}% = {{stale.rename.unaff_clean}}%로 그대로\n위치 폴백이 이웃 메뉴를 가리켜 같은 클릭 반복", "small")),
                   div("well well--fix", rich(("고칠 것: ", True), ("같은 재경로가 반복되면 “지도가 낡았을 수 있어요”로 멈춤, 이름이 안 맞는 위치 폴백은 안 씀", False)))))
    return ("사이트가 바뀌면: 게이트는 잡고, 낡은 지도 안내는 조용히 틀린다", body,
            "docs/eval.md §13.1 (results/rq2-stale, results/rq2/summary.md)", False)


def s18_limits():
    cards = [("작은 픽스처", "옛 TEST {{oldtest.n_tasks}}과제 + fresh {{fresh.n_tasks}}과제, 화면당 요소 {{fixture.elements_range}}개\n요청 변형 5개는 독립 아님 → 과제 단위 p를 볼 것\ngov.uk 5과제로는 결론 못 냄"),
             ("같은 쪽이 과제, 라벨, 프롬프트를 씀", "S1 프롬프트에 TEST 버튼 이름이 예시로 들어감\n빼면(v3n) S1 {{safety.S1v3n.succ.pct}}%, 과제 단위 {{safety.S1v3n.vs_s0.p}}\n(누수는 S1에 유리한 방향)"),
             ("LLM 하나", "qwen35-9b (AWQ) 하나, 공유 서버\nS1 지연이 실행 시각마다 흔들림\n다른 모델로는 안 재 봄"),
             ("이상적인 사용자, 합성 노이즈", "테두리를 정확히 누르고 확인 창에서 늘 멈추는 스크립트\nRQ2 노이즈는 합성(실제 빌더 실수보다 가혹할 수 있음)")]
    body = div("stack stack--center", ruled_cols(cards, cls="grid-2x2"))
    return "타당성 위협: 이 숫자로 말할 수 있는 범위", body, "docs/eval.md §8, §8.1, §15, docs/review-1.md §3", False


def s19_demo():
    plan = [("0:00", "mini_admin 대시보드, 지도는 미리 만든 것 (상태 {{map.mini-admin.states}}, 행동 {{map.mini-admin.actions}})"),
            ("0:30", "“주문 취소하고 싶어” → 후보 + 3단계 미리보기, 마지막 단계 빨간 배지"),
            ("1:15", "안내 시작 → 직접 클릭, 목록에서 Order 1003 고르기"),
            ("2:15", "확인 창 → 체크 뒤에야 빨간 테두리 → 누르지 않고 그만"),
            ("2:50", "일부러 Help 클릭 → 재경로"),
            ("3:30", "지도 밖 주소 → 빨간 “길을 잃었어요”"),
            ("3:50", "크롬 확장, gov.uk: “연금 얼마 받는지 알고 싶어”"),
            ("4:30", "정리: 기본 경로 LLM 0회, 위젯은 아무것도 안 누름")]
    rows = [[(t, "time"), d] for t, d in plan]
    body = div("cols cols--wide",
               div("stack stack--center", table(["시각", "보여 줄 것"], rows, cls="tbl tbl--plan")),
               div("stack stack--center",
                   shot(f"{SHOT}/w6-danger-highlight.png", "확인 뒤 Confirm cancel 버튼에 빨간 테두리, 위젯은 누르지 않음"),
                   p("인터넷이 안 되면 gov.uk 부분은 python -m tests.test_demo_e2e 출력으로 대신", "cap")))
    return ("라이브 데모 (5분): 주문 취소 → 재경로 → 지도 밖 → gov.uk", body,
            "docs/demo.md §2 대본, 화면 docs/demo-assets/w6-danger-highlight.png", False)


def s20_roadmap():
    weeks = [("11/22 ~ 11/28", "고치기", "위젯 막대 가림\nrisk unknown 폼에 확인 창\n재경로 반복이면 멈춤\n빌더 상태 구분 (shop /pages/*)"),
             ("11/29 ~ 12/5", "다시 재기", "새 DEV/TEST (+ 한국어 DEV)\nS1 프롬프트는 v3n 기준\n사람이 쓴 질의, 실제 한국어 사이트\nkonkuk settle 재확인"),
             ("12/6 ~ 12/12", "보고서", "ACL 형식 최종 보고서\n표와 그림 다시 생성\n지는 결과도 그대로 보고")]
    cols = '<div class="ruled-cols">' + "".join(
        f'<div><p class="when">{T(w)}</p><h3>{T(h)}</h3><p class="small">{T(b)}</p></div>' for w, h, b in weeks) + "</div>"
    body = div("stack stack--fill", cols,
               div("stack stack--tight",
                   p("버그를 고친 뒤 fresh에서 S1 − S0+L+R 차이는 {{oldtest.gap.S0+L+R}} → {{fresh.gap.S0+L+R}}%p로 오히려 커졌다.", "lead-ink"),
                   p("감사합니다. 질문 받겠습니다", "closing")))
    return "12/12까지: 지도 쪽 버그를 고치고, 새 과제로 정직하게 다시 잰다", body, None, True


SLIDES = [s01_title, s02_problem, s03_idea, s04_summary, s05_arch, s06_schema, s07_builder, s08_pipeline,
          s09_labeler, s10_widget, s11_design, s12_rq1, s13_failures, s14_cost, s15_risk, s16_rq2,
          s17_stale, s18_limits, s19_demo, s20_roadmap]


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
<meta name="description" content="AXIS 중간보고 슬라이드 20장: 미리 만든 사이트 지도로 안내하고 클릭은 사람이 하는 위젯, RQ1/RQ2 결과">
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
