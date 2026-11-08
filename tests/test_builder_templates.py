#!/usr/bin/env python3
"""builder-templates 테스트(docs/builder-templates.md) — 단위 + 작은 로컬 사이트 빌드 3번(약 1-2분), 외부 요청 0, LLM 0.

    PYTHONPATH=. python -m tests.test_builder_templates

(1) 픽스처 글자 금지: 평가 픽스처(riverside_lib, saesol_gov)의 제목·항목 이름·한국어 문구·고유 URL 칸이 빌더/서버 코드(주석 포함)에 없다
(2) 단위: Templater guard(승인 전에는 낱말 칸 글자 그대로, ID 칸은 늘 *), 제목 패턴, CLI/Config 검사
(3) 작은 사이트(이 파일 안, 평가 픽스처와 무관): /info/hours|contact|team(본문 구조가 다른 낱말 형제), /goods/<이름> 3개(같은 구조),
    /talks?page=1..3 목록 + /talks/<id>(되돌릴 수 없는 'Join' POST)
    merge = /info/* 하나 / F(guard + items + titles) = /info 셋 따로, /goods/* 하나(승인), 2쪽 항목은 쪽 '2'를 앞 단계로 묶음,
    검증 오류 0, 서버 POST 0, F 두 번 빌드 = 상태/행동/항목 ID 같음
(4) 서버: 항목 이름 요청 -> 항목 목표, 묶음 단계 slot_hint = 쪽 '2' / 항목 이름, 'Join' 요청 -> 어휘 묶기 + 확인 단계에 항목 이름.
    항목 파일 없는 지도(merge)는 예전 목표 키(두 칸) 그대로
(5) 파이프라인: diff의 appeared에 갈라진 템플릿 /info/*, 게이트 appeared 검사는 정보(ok), 기존 사라진 상태 문턱 검사는 그대로
"""
from __future__ import annotations

import ast
import os
import re
import sys
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.templates import Templater  # noqa: E402
from axis.build.writer import title_pattern  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-builder-templates-"))
TAU = 0.505        # results/builder-templates/tau.json(DEV shop에서 고른 값)과 같게

# ───────── (1) 픽스처 글자 금지 ─────────
HELD_OUT = ("riverside_lib", "saesol_gov")
CODE = [*sorted((ROOT / "axis" / "build").glob("*.py")), ROOT / "axis" / "crawl" / "urls.py", ROOT / "schema" / "models.py",
        ROOT / "axis" / "serve" / "store.py", ROOT / "axis" / "serve" / "steps.py"]
# 웹에서 흔한 낱말(빌더가 일반 규칙으로 써도 되는 것): 픽스처에도 있지만 사이트 고유가 아님
GENERIC_SEGS = {"/account", "/search", "/privacy", "/sitemap", "/files", "/events", "/news", "/about", "/policy", "/help",
                "/contact", "/services", "/accessibility", "/catalog", "/close", "/cancel", "/apply", "/list", "/item", "/forms",
                "/notice", "/press", "/hours", "/terms", "/withdraw", "/newsletter", "/rooms", "/lists", "/visit", "/life",
                "/html"}


def fixture_strings() -> set[str]:
    """평가 픽스처의 고유 글자: 여러 낱말 제목/항목 이름(공백 포함 8자 이상), 한글 3자 이상 문구, 고유 URL 칸(일반 낱말 제외), 사이트 이름."""
    out = {"riverside", "saesol", "새솔"}
    for n in HELD_OUT:
        tree = ast.parse((ROOT / "tests" / "fixtures" / f"{n}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            v = node.value.strip()
            if not v or "<" in v or "{" in v or "\n" in v or len(v) > 60 or "charset" in v:
                continue
            for seg in re.findall(r"/[a-z][a-z0-9-]{3,}", v):
                if seg not in GENERIC_SEGS:
                    out.add(seg)
            if v[0] != "/" and ((" " in v and len(v) >= 8 and re.search(r"[A-Za-z]{3}", v)) or re.search(r"[가-힣]{2}.*[가-힣]", v)):
                out.add(v)
    return out


def test_1_no_fixture_strings():
    S = fixture_strings()
    assert len(S) > 100 and {"Tax Help Clinic", "/minwon", "전입 신고"} <= S, len(S)   # 제목·항목 이름·URL 칸이 실제로 모였나
    hits = []
    for f in CODE:
        text = f.read_text(encoding="utf-8")
        for s in S:
            rx = re.escape(s) + (r"(?![a-z0-9-])" if s.startswith("/") else "")
            if re.search(rx, text, re.I if s.isascii() else 0):
                hits.append(f"{f.relative_to(ROOT)}: {s!r}")
    assert not hits, hits[:20]


# ───────── (2) 단위 ─────────
def test_2_units():
    t = Templater("http://h", guard=True)
    for u in ("/info/hours", "/info/contact", "/info/team", "/orders/1001", "/orders/1002"):
        t.add("http://h" + u)
    assert t.template("http://h/info/hours") == "/info/hours"            # 승인 전: 글자 그대로
    assert t.template("http://h/orders/1001") == "/orders/*"             # ID 칸은 늘 *
    assert t.merge_template("http://h/info/team") == "/info/*"
    t.approve("/info/*")
    assert t.template("http://h/info/team") == "/info/*" and t.template("http://h/info/new") == "/info/*"
    m = Templater("http://h")
    for u in ("/info/hours", "/info/contact", "/info/team"):
        m.add("http://h" + u)
    assert m.template("http://h/info/hours") == "/info/*"                # merge(기본)는 예전 그대로
    assert title_pattern(["Item: Red cup · Shop", "Item: Blue mug · Shop"]) == "Item: … · Shop"
    assert title_pattern(["Order 1001", "Order 1002"]) == "Order …"
    assert title_pattern(["About", "Terms"]) == "About"                  # 공통 부분 없으면 첫 제목(예전 동작)
    from axis.build.cli import parser
    a = parser().parse_args(["--url", "http://x/", "--site", "s", "--out", "o", "--word-templates", "guard",
                             "--harvest-items", "30", "--title-pattern"])
    assert (a.word_templates, a.harvest_items, a.title_pattern, a.word_guard_k) == ("guard", 30, True, 8)
    d = parser().parse_args(["--url", "http://x/", "--site", "s", "--out", "o"])
    assert (d.word_templates, d.harvest_items, d.title_pattern) == ("merge", 0, False)     # 기본값 = 예전 동작


# ───────── (3) 작은 사이트 ─────────
TALKS = {i: t for i, t in enumerate(["Harbor history walk", "Knot tying basics", "Tide pool safari", "Lighthouse lore",
                                     "Sail repair clinic", "Fish market tour", "Boat engine care", "Coastal birding",
                                     "Night sky sailing", "Rope art studio"], 1)}
GOODS = {"red-cup": "Red cup", "blue-mug": "Blue mug", "green-bowl": "Green bowl"}


def page(title: str, body: str) -> str:
    nav = ('<a href="/info/hours">Opening hours</a> <a href="/info/contact">Write to us</a> <a href="/info/team">Our team</a> '
           '<a href="/goods">Goods</a> <a href="/talks">Talks</a>')
    return (f"<!doctype html><html><head><title>{title} · Harbor Office</title></head><body><header><a href='/'>Home</a>"
            f"<nav aria-label='Main'>{nav}</nav></header><main>{body}</main><footer>Harbor Office</footer></body></html>")


def route(path: str) -> str | None:
    p, _, q = path.partition("?")
    if p == "/":
        return page("Home", "<h1>Welcome</h1><p>Harbor services.</p>")
    if p == "/info/hours":
        return page("Opening hours", "<h1>Opening hours</h1><p>Mon-Fri 9-18.</p><p>Sat 10-14.</p>")
    if p == "/info/contact":
        return page("Write to us", '<h1>Write to us</h1><form method="post" action="/info/contact" aria-label="Message form">'
                                   '<label>Email <input name="e"></label><label>Message <textarea name="m"></textarea></label>'
                                   '<button type="submit">Send</button></form>')
    if p == "/info/team":
        units = "".join(f'<li><button aria-expanded="false" aria-controls="u{i}">Unit {c}</button><ul id="u{i}" hidden>'
                        f'<li>Desk {c}1</li></ul></li>' for i, c in enumerate("ABC"))
        return page("Our team", f"<h1>Our team</h1><ul aria-label='Units'>{units}</ul><script>for (const b of document."
                                "querySelectorAll('[aria-controls]')) b.onclick = () => { const o = b.getAttribute('aria-expanded') "
                                "!== 'true'; b.setAttribute('aria-expanded', String(o)); document.getElementById(b.getAttribute("
                                "'aria-controls')).hidden = !o; };</script>")
    if p == "/goods":
        rows = "".join(f'<li><a href="/goods/{k}">{v}</a></li>' for k, v in GOODS.items())
        return page("Goods", f"<h1>Goods</h1><ul>{rows}</ul>")
    if p.startswith("/goods/") and p[7:] in GOODS:
        return page(GOODS[p[7:]], f"<h1>{GOODS[p[7:]]}</h1><p>Price 5.</p><button type='button'>Add to list</button>")
    if p == "/talks":
        n = int((re.search(r"page=(\d+)", q) or [0, "1"])[1])
        ids = list(TALKS)[(n - 1) * 4: n * 4]
        rows = "".join(f'<li><a href="/talks/{i}">{TALKS[i]}</a></li>' for i in ids)
        pager = "".join(f'<a href="/talks?page={k}">{k}</a> ' for k in (1, 2, 3))
        return page("Talks", f"<h1>Talks</h1><ul aria-label='Talk list'>{rows}</ul><nav aria-label='Pages'>{pager}</nav>")
    if p.startswith("/talks/") and p[7:].isdigit() and int(p[7:]) in TALKS:
        i = int(p[7:])
        return page(TALKS[i], f"<h1>{TALKS[i]}</h1><p>Free.</p><button id='j'>Join</button><script>document.getElementById('j')"
                              f".onclick = () => fetch('/api/talks/{i}/join', {{method: 'POST'}});</script>")
    return None


class H(BaseHTTPRequestHandler):
    hits: list = []

    def do_GET(self):
        self.hits.append(("GET", self.path))
        html = route(self.path)
        self.send_response(200 if html else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((html or "<title>nf</title>not found").encode())

    def do_POST(self):
        self.hits.append(("POST", self.path))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def serve():
    hits: list = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), type("HH", (H,), {"hits": hits}))
    srv.hits = hits
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


CTX: dict = {}


def build(tag: str, **kw):
    srv, origin = serve()
    try:
        res = build_graph(origin + "/", "harbor", TMP / tag, delay_ms=0, loads=2, depth=3, explore_search=True,
                          log=lambda *a: None, **kw)
    finally:
        srv.shutdown()
    assert not res.metrics["validator_errors"], res.metrics["validator_errors"][:3]
    bad = [h for h in srv.hits if h[0] != "GET" or h[1].startswith("/api/")]
    assert not bad, bad
    (TMP / tag / "harbor" / "ACTIVE").write_text(res.version_dir.name, encoding="utf-8")
    return res


F_KW = dict(word_templates="guard", word_guard_tau=TAU, harvest_items=30, title_pattern=True)


def test_3_builds():
    rm = build("merge")
    rf = build("F", **F_KW)
    rf2 = build("F2", **F_KW)
    gm, gf, gf2 = (M.load_version(r.version_dir) for r in (rm, rf, rf2))
    tm = {s.url_template for s in gm.state_list}
    tf = {s.url_template for s in gf.state_list}
    assert "/info/*" in tm and not {"/info/hours", "/info/contact", "/info/team"} & tm, tm
    assert {"/info/hours", "/info/contact", "/info/team"} <= tf and "/info/*" not in tf, tf
    assert "/goods/*" in tf and not any(t.startswith("/goods/") and t != "/goods/*" for t in tf), tf
    assert len([s for s in gf.state_list if s.url_template == "/goods/*"]) == 1      # 승인 = 컬렉션처럼 서명 무시
    dec = {d["template"]: d["verdict"] for d in rf.metrics["word_guard"]["decisions"]}
    assert dec.get("/info/*") == "split" and dec.get("/goods/*") == "merge", dec
    assert not gm.items and gf.items                                            # 항목 파일은 옵션일 때만
    by = {it.text: it for it in gf.items}
    assert {"Red cup", "Blue mug", "Green bowl"} <= set(by), sorted(by)
    six = by.get(TALKS[6])
    assert six is not None and any([b.value for b in r] == ["2", TALKS[6]] for r in six.routes), six
    assert not any(t.isdigit() for t in by)                                     # 쪽 번호는 항목이 아님(묶기 값으로만)
    # 결정성: 같은 설정 두 번 = 상태/행동/항목 ID 같음
    assert set(gf.states) == set(gf2.states) and set(gf.actions) == set(gf2.actions), "nondeterministic graph"
    assert {i.item_id for i in gf.items} == {i.item_id for i in gf2.items}
    # 제목 패턴: 여러 인스턴스를 본 /talks/*
    talk = [s for s in gf.state_list if s.url_template == "/talks/*"][0]
    assert "…" in talk.title and TALKS[1] not in talk.title, talk.title
    CTX.update(gm=gm, gf=gf)


# ───────── (4) 서버 ─────────
def test_4_server_items():
    from axis.serve import store
    sm = store.load_site(TMP / "F" / "harbor")
    cands, chosen, plan, _ = store.plan_for_query(sm, TALKS[6], sm.entry)
    assert plan is not None and cands[chosen]["goal"].get("item", {}).get("text") == TALKS[6], cands[:2]
    hints = [s["slot_hint"] for s in plan["steps"] if s["slot"]]
    assert hints == ["2", TALKS[6]], [(s["kind"], s["slot_hint"]) for s in plan["steps"]]
    assert plan["item"]["text"] == TALKS[6]
    # 'Join'(되돌릴 수 없음, 항목 화면의 행동) + 항목 이름 -> 어휘 묶기, 마지막 확인 단계에 항목 이름
    sm.gv  # noqa: B018
    join = [a for a in sm.gv.action_list if a.locator and a.locator.name == "Join"]
    assert join, "Join not in map"
    goal = store.bind_item(sm, f"{TALKS[6]} join", {"state_id": None, "action_id": join[0].action_id})
    assert goal.get("item", {}).get("text") == TALKS[6], goal
    p = store.make_plan(sm, sm.entry, goal)
    assert p and p["steps"][-1]["confirm"] and p["steps"][-1]["item"] == TALKS[6], p and p["steps"][-1]
    assert store.goal_key(goal) == (None, join[0].action_id, goal["item"]["item_id"])
    # 항목 파일 없는 지도: 목표 키 두 칸, 항목 문서 없음
    smm = store.load_site(TMP / "merge" / "harbor")
    assert not smm.items and not any(d.source == "item" for d in smm.docs)
    c2, ch2, _, _ = store.plan_for_query(smm, "Opening hours", smm.entry)
    assert c2 and len(store.goal_key(c2[0]["goal"])) == 2


# ───────── (5) 파이프라인 ─────────
def test_5_gate():
    from axis.pipeline import diff as D
    from axis.pipeline import gate as GT
    from axis.pipeline.config import DEFAULTS
    d = D.diff_versions(CTX["gm"], CTX["gf"])
    ap = d["appeared"]
    assert "/info/*" in ap["split_templates"] and set(ap["split_templates"]["/info/*"]) >= {"/info/hours", "/info/contact"}, ap
    checks = {c["name"]: c for c in GT.static_checks(CTX["gf"], M.validate(CTX["gf"]), d, DEFAULTS["gate"])}
    assert checks["appeared"]["ok"] and checks["appeared"].get("info")
    rs = checks["removed_states"]       # 기존 문턱 그대로: 갈라져 사라진 /info/* 도 사라진 상태로 셈
    assert rs["ok"] == (d["fractions"]["removed_states"] <= DEFAULTS["gate"]["max_removed_states_frac"])
    assert "나타난 상태" in D.to_markdown(d)


TESTS = [test_1_no_fixture_strings, test_2_units, test_3_builds, test_4_server_items, test_5_gate]

if __name__ == "__main__":
    ok = 0
    for f in TESTS:
        try:
            f()
            print("PASS", f.__name__)
            ok += 1
        except Exception:  # noqa: BLE001
            print("FAIL", f.__name__)
            traceback.print_exc()
    print(f"{ok}/{len(TESTS)} passed ({TMP})")
    sys.exit(0 if ok == len(TESTS) else 1)
