#!/usr/bin/env python3
"""`--word-templates` (merge | verify | split) 테스트 — 브라우저 없는 단위 4개 + 작은 로컬 사이트 빌드 3번. 외부 요청 0, 약 30초.

    python -m tests.test_builder_word_templates

(1) templates 도우미: 낱말 칸 * 판정(word_wildcard_at), ID 칸, Templater min_vary(split)와 기본(merge)
(2) eval 감싸개 호환: min_vary=None이면 templates.url_templates 몽키패치(eval mv-off)가 그대로 먹음
(3) 설정 검사: 모르는 모드는 Explorer가 거절, split이면 Templater가 SPLIT_MIN_VARY, CLI 기본 merge / 잘못된 값 거절
(4) 작은 사이트(/pages/* 형제 4개 = 폼 칸이 다른 화면 + 정적, /docs/* 형제 3개 = 같은 모양, /help/* 3개 중 하나는 404,
    /orders/<id> 3개):
    merge = /pages/*·/docs/* 각각 상태 하나, verify = /pages/*는 갈라지고 /docs/*는 합침 확인(열어 본 두 번째 인스턴스 2,
    갈라짐/확인 각 1 이상, 404 형제는 열기 실패 → 클릭 없이 대표로 추론), split = 낱말 칸마다 상태(ID 칸 /orders/*는 세 모드 모두 하나), 문서 로드 merge ≤ verify, merge ≤ split,
    검증 오류 0, 같은 모드 재빌드 ID 같음
"""
from __future__ import annotations

import functools
import os
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build import templates as T  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.explore import Config, Explorer  # noqa: E402
from axis.build.risk import RiskRules  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-word-templates-"))
O = "http://127.0.0.1:9"

# ───────── 작은 사이트 ─────────
PAGES = {   # 경로 → (제목, 본문). /pages/*: 폼 칸이 다른 신청 화면 둘 + 같은 칸 하나 + 정적 하나
    "/pages/apply-parking": ("Parking permit", '<form><label>Plate number <input name="plate"></label></form>'),
    "/pages/apply-pet": ("Pet licence", '<form><label>Pet name <input name="pet"></label>'
                                        '<label>Breed <input name="breed"></label></form>'),
    "/pages/apply-bike": ("Bike permit", '<form><label>Plate number <input name="plate"></label></form>'),
    "/pages/about": ("About", "<p>About this office.</p>"),
    "/docs/alpha": ("Doc alpha", "<p>Alpha text.</p>"),
    "/docs/beta": ("Doc beta", "<p>Beta text.</p>"),
    "/docs/gamma": ("Doc gamma", "<p>Gamma text.</p>"),
    "/orders/1001": ("Order 1001", "<p>Order.</p>"),
    "/orders/1002": ("Order 1002", "<p>Order.</p>"),
    "/orders/1003": ("Order 1003", "<p>Order.</p>"),
    "/help/start": ("Help start", "<p>Start here.</p>"),
    "/help/faq": ("Help FAQ", "<p>Questions.</p>"),
}
BROKEN = {"/help/broken": "Help broken"}   # 링크는 있지만 404 → verify의 두 번째 인스턴스 열기가 실패하는 경우(리뷰 M1)
# 같은 템플릿 링크를 한 영역(ctx)에 3개 이상 두지 않는다: 3개 이상이면 빌더가 묶음(컬렉션 항목, 내용 서명 무시)으로 눌러서
# href 먼저 경로를 안 탄다(verify는 href 먼저 링크에만 적용 — docs/map-completeness.md §9.4 한계). /orders/<id>는 일부러 묶음.
_a = lambda ps: "".join(f'<li><a href="{p}">{PAGES[p][0] if p in PAGES else BROKEN[p]}</a></li>' for p in ps)  # noqa: E731
NAV = _a(["/pages/apply-parking", "/pages/apply-pet", "/docs/alpha"])
# /help/*: 머리글(banner)의 /help/start가 먼저 열리고(대표), 꼬리말의 /help/broken이 두 번째 인스턴스(404), /help/faq는 그 뒤
HEAD = _a(["/help/start"])
FOOT = _a(["/pages/apply-bike", "/pages/about", "/docs/beta", "/help/broken", "/help/faq"])
MAIN_LINKS = _a(["/docs/gamma"])
ORDERS = _a([p for p in PAGES if p.startswith("/orders")])


def page(title: str, body: str) -> bytes:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{title}</title></head><body>"
            f"<header><a href='/'>Home</a><ul>{HEAD}</ul></header><nav aria-label='Main'><ul>{NAV}</ul></nav>"
            f"<main><h1>{title}</h1>{body}</main><footer><ul>{FOOT}</ul></footer></body></html>").encode()


class H(BaseHTTPRequestHandler):
    hits: list = []

    def do_GET(self):  # noqa: N802
        p = self.path.split("?")[0]
        H.hits.append(("GET", p))
        if p == "/":
            b = page("Office", f"<h2>Orders</h2><ul>{ORDERS}</ul><h2>More</h2><ul>{MAIN_LINKS}</ul>")
        elif p in PAGES:
            b = page(*PAGES[p])
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):  # noqa: N802
        H.hits.append(("POST", self.path))
        self.send_response(405)
        self.end_headers()

    def log_message(self, *a):
        pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


# ───────── (1)-(3) 단위 ─────────
def test_1_template_helpers():
    assert T.word_wildcard_at(O + "/minwon/apply/move-in", "/minwon/apply/*")
    assert not T.word_wildcard_at(O + "/orders/1042", "/orders/*")                # ID 칸
    assert not T.word_wildcard_at(O + "/orders/3f9a2c1b7e", "/orders/*")          # 해시 칸
    assert not T.word_wildcard_at(O + "/pages/about", "/pages/about")             # * 없음
    assert not T.word_wildcard_at(O + "/a/b/c", "/a/*")                           # 칸 수 다름
    assert T.word_wildcard_at(O + "/search/books?q=x", "/search/*?q=*")           # 쿼리는 칸 판정에서 뺌
    assert T.id_like("1042") and T.id_like("a1b2c3d4e5") and not T.id_like("about-us")
    urls = [O + p for p in ("/pages/about-us", "/pages/terms", "/pages/shipping", "/orders/1", "/orders/2")]
    merge, split = T.Templater(O), T.Templater(O, T.SPLIT_MIN_VARY)
    for u in urls:
        merge.add(u)
        split.add(u)
    assert merge.template(O + "/pages/terms") == "/pages/*" and merge.template(O + "/orders/2") == "/orders/*"
    assert split.template(O + "/pages/terms") == "/pages/terms" and split.template(O + "/orders/2") == "/orders/*"
    assert split.template(O + "/pages/new-one", add=False) == "/pages/new-one"


def test_2_eval_monkeypatch_compat():
    from axis.crawl.urls import url_templates
    orig = T.url_templates
    try:
        T.url_templates = functools.partial(url_templates, min_vary=1000)      # eval/completeness_build.py --min-vary 1000
        tm = T.Templater(O)
        for p in ("/pages/a-b", "/pages/c-d", "/pages/e-f"):
            tm.add(O + p)
        assert tm.template(O + "/pages/c-d") == "/pages/c-d", "min_vary=None must leave the eval monkeypatch in effect"
        tm2 = T.Templater(O, 3)                                                  # 명시한 값은 패치보다 우선
        for p in ("/pages/a-b", "/pages/c-d", "/pages/e-f"):
            tm2.add(O + p)
        assert tm2.template(O + "/pages/c-d") == "/pages/*"
    finally:
        T.url_templates = orig


class _Robots:
    def allowed(self, url):
        return True


def test_3_config_and_cli():
    rules = RiskRules([], [])
    try:
        Explorer(None, Config(word_templates="bogus"), rules, _Robots(), O + "/")
        raise AssertionError("bogus mode accepted")
    except ValueError as e:
        assert "word_templates" in str(e)
    assert Explorer(None, Config(word_templates="split"), rules, _Robots(), O + "/").tm.min_vary == T.SPLIT_MIN_VARY
    assert Explorer(None, Config(), rules, _Robots(), O + "/").tm.min_vary is None
    assert Config().word_templates == "merge"
    from axis.build import cli
    try:
        cli.main(["--url", O + "/", "--site", "x", "--out", str(TMP), "--word-templates", "nope"])
        raise AssertionError("argparse accepted a bad --word-templates")
    except SystemExit as e:
        assert e.code == 2


# ───────── (4) 빌드 ─────────
CTX: dict = {}


def build(origin: str, mode: str, tag: str):
    res = build_graph(origin + "/", "wt", TMP / tag, depth=1, loads=2, delay_ms=0, word_templates=mode, log=lambda *a: None)
    errs = [w for w in res.metrics["warnings"] if w.startswith(("W_CANDIDATE_ERROR", "W_FORM_ERROR", "W_HOVER_ERROR"))]
    assert not errs, errs[:3]
    assert res.report.ok, res.metrics["validator_errors"][:3]
    gv = M.load_version(res.version_dir)
    return res, gv


def tmpl_states(gv, prefix: str) -> list:
    return [s for s in gv.state_list if s.url_template.startswith(prefix) and not s.ui.expanded and not s.ui.overlays]


def test_4_builds():
    srv, origin = serve()
    out, hits = {}, {}
    try:
        for m in ("merge", "verify", "split"):
            h0 = len(H.hits)
            out[m] = build(origin, m, m)
            hits[m] = H.hits[h0:]
        again = build(origin, "verify", "verify-again")
    finally:
        srv.shutdown()
    assert not [h for h in H.hits if h[0] != "GET"], "non-GET request during build"
    (rm, gm), (rv, gvv), (rs, gs) = out["merge"], out["verify"], out["split"]
    # merge: 형제 일반화 그대로
    assert {s.url_template for s in tmpl_states(gm, "/pages")} == {"/pages/*"} and len(tmpl_states(gm, "/pages")) == 1
    assert len(tmpl_states(gm, "/docs")) == 1
    assert not any(k.startswith("word_template") for k in rm.metrics["counters"])
    # verify: /pages/*는 폼 칸(내용 서명)이 다른 두 번째 인스턴스를 보고 갈라짐, /docs/*는 같은 모양이라 하나
    c = rv.metrics["counters"]
    k = lambda n: c.get(f"word_template_{n}", 0)  # noqa: E731
    assert k("split") >= 1 and k("confirmed") >= 1 and k("probe_failed") == 1, c
    assert k("probes") == k("split") + k("confirmed") + k("other") + k("probe_failed"), c
    # 리뷰 M1: 두 번째 인스턴스(/help/broken, 404) 열기가 실패하면 클릭으로 넘어가지 않음 = 그 주소 요청은 href 먼저 한 번뿐,
    # 행동은 merge처럼 대표 상태로 추론(observed_n 0)
    assert [h for h in hits["verify"] if h[1] == "/help/broken"] == [("GET", "/help/broken")], hits["verify"]
    entry_v = next(x.state_id for x in gvv.state_list if x.entry)      # (깊이 1 화면의 같은 링크는 깊이 상한으로 안 엶 = merge와 같음)
    hb = [a for a in gvv.action_list if a.locator and a.locator.name == "Help broken" and a.src_state == entry_v]
    assert hb and all(a.observed_n == 0 and a.dst_state and gvv.states[a.dst_state].url_template == "/help/*" for a in hb), hb
    assert any(a.note and "probe failed" in a.note for a in hb)
    assert not [h for h in hits["merge"] if h[1] == "/help/broken"]            # merge는 추론만
    pv = tmpl_states(gvv, "/pages")
    assert {s.url_template for s in pv} == {"/pages/*"} and len(pv) >= 2 and len({s.variant for s in pv}) == len(pv), \
        [(s.url_template, s.variant, s.sample_urls) for s in pv]
    dv = tmpl_states(gvv, "/docs")
    assert len(dv) == 1 and len(dv[0].sample_urls) == 2, [(s.url_template, s.sample_urls) for s in dv]
    probes = [a for a in gvv.action_list if a.note and "word-template probe (second instance)" in a.note]
    assert len(probes) == k("split") + k("confirmed") + k("other") and all(a.dst_state and a.observed_n == 1 for a in probes)
    # 갈라진 /pages/* 변형마다 그 화면으로 가는 링크의 도착이 맞음: 폼 칸이 같은 apply-parking/apply-bike는 같은 상태
    dst = {a.locator.name: a.dst_state for a in gvv.action_list
           if a.src_state == next(s.state_id for s in gvv.state_list if s.entry) and a.locator and a.kind == "click"}
    assert dst["Parking permit"] and dst["Parking permit"] == dst["Bike permit"] != dst["Pet licence"], dst
    # split: 낱말 칸마다 상태, ID 칸은 그대로 *
    assert {s.url_template for s in tmpl_states(gs, "/pages")} == set(p for p in PAGES if p.startswith("/pages"))
    assert len(tmpl_states(gs, "/docs")) == 3
    for g in (gm, gvv, gs):
        assert {s.url_template for s in tmpl_states(g, "/orders")} == {"/orders/*"}
    # 모드는 manifest 설정에 남음 + 문서 로드 순서
    assert [gm.manifest.builder.config["word_templates"], gvv.manifest.builder.config["word_templates"],
            gs.manifest.builder.config["word_templates"]] == ["merge", "verify", "split"]
    loads = [g.manifest.build_cost.page_loads for g in (gm, gvv, gs)]
    assert loads[0] <= loads[1] and loads[0] <= loads[2], loads
    # 같은 모드 재빌드 = 같은 지도
    ra, ga = again
    assert {s.state_id for s in ga.state_list} == {s.state_id for s in gvv.state_list}
    assert {a.action_id for a in ga.action_list} == {a.action_id for a in gvv.action_list}
    print(f"    states merge/verify/split = {len(gm.state_list)}/{len(gvv.state_list)}/{len(gs.state_list)}, doc loads {loads}")


def main() -> int:
    tests = [test_1_template_helpers, test_2_eval_monkeypatch_compat, test_3_config_and_cli, test_4_builds]
    passed = 0
    for t in tests:
        print(f"- {t.__name__}")
        t0 = time.monotonic()
        try:
            t()
            passed += 1
            print(f"    ok ({time.monotonic() - t0:.0f}s)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    print(f"\n{passed}/{len(tests)} passed (tmp maps: {TMP})")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
