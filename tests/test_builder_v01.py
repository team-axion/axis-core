#!/usr/bin/env python3
"""빌더 v0.1 테스트 — 로컬 픽스처만 (외부 사이트 0). 보정 실패 모드마다 하나씩 (docs/builder-v01.md).

    python -m tests.test_builder_v01            (레포 루트에서, 약 2-3분)

(1) settle: 캐러셀/롱폴링/자동재생 동영상 페이지에서 대기 상한(8 s)에 한 번도 안 걸림, 빌드 시간 상한
(2) prefetch: Speculation Rules/link prefetch 무력화 → 서버 prefetch hit 0, 빌더가 센 문서 요청 = 서버 문서 GET
(3) hover: CSS/JS 호버 메뉴 → in-place 상태(ui.expanded 'hover:…') + kind=hover 행동 + 하위 메뉴 링크의 도착 상태
(4) POST 이동: post_navigation 사유 + coverage_loss 지표, 서버 POST 0
(5) 무한 스크롤: 붙은 항목을 묶음 하나로 접음, 구체 행동 없음
(6) iframe: 같은 출처 iframe 안 링크(target=_top) 도착, iframe 안 이동은 self-loop + note, iframe 안 입력칸은 기록 안 함
(7) shadow: Locator.shadow_path, 관측기 queryCss로 다시 찾기
(8) variant: shop의 /account/* login·register가 다른 상태(variant = 내용 서명), 상품 템플릿은 하나
(9) 결정성: hover/feed/post 두 번 빌드 → state/action Jaccard 1.0, replay(hover 포함) 통과
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.build import build_graph  # noqa: E402
from axis.build._paths import OBSERVER_JS  # noqa: E402
from axis.build._paths import models as M  # noqa: E402
from axis.build.build import summary  # noqa: E402
from axis.build.replay import replay  # noqa: E402
from tests.fixtures import dyn_site, shop_site  # noqa: E402

FAST = dict(delay_ms=0, loads=3, depth=2, explore_search=True, log=lambda *a: None)
TMP = Path(tempfile.mkdtemp(prefix="axis-builder-v01-"))
CTX: dict = {}


def build(scen: str, tag: str = "", **kw):
    before = len(CTX["srv"].hits)
    res = build_graph(CTX["origin"] + f"/{scen}/", f"dyn-{scen}", TMP / f"{scen}{tag}", **{**FAST, **kw})
    print(f"    [{scen}{tag}] " + summary(res).replace("\n", "\n    "))
    assert res.metrics["validator_errors"] == [], res.metrics["validator_errors"]
    return res, M.load_version(res.version_dir), CTX["srv"].hits[before:]


def acts(gv, name=None, kind=None):
    return [a for a in gv.action_list if (name is None or (a.locator and a.locator.name == name))
            and (kind is None or a.kind == kind)]


def doc_gets(hits) -> list:
    return [h for h in hits if h[0] == "GET" and "/api" not in h[1] and h[1] != "/robots.txt"]


def test_1_settle():
    for scen in ("carousel", "poll", "media"):
        res, gv, _ = build(scen)
        c = res.metrics["counters"]
        print(f"    {scen}: wall={res.metrics['wall_s']}s settle calls={c['settle_calls']} timeouts={c.get('settle_timeouts', 0)} "
              f"waited={c['settle_waited_ms']} ms ignored mutations={c.get('settle_ignored_mutations', 0)}")
        assert c.get("settle_timeouts", 0) == 0, c
        assert res.metrics["wall_s"] < 30, res.metrics["wall_s"]   # v0: 81 s (모든 대기가 8 s 상한, before 측정)
        assert len(gv.state_list) == 2


def test_2_prefetch_counted():
    res, gv, hits = build("spec")
    docs = doc_gets(hits)
    pf = [h for h in hits if h[2]]
    c = res.metrics["counters"]
    print(f"    server doc GETs={len(docs)} (prefetch {len(pf)}) builder doc_requests={res.metrics['page_loads']} "
          f"rules neutralized={c.get('prefetch_rules_neutralized', 0)} prefetch requests aborted={c.get('prefetch_requests_blocked', 0)}")
    assert pf == [], pf
    assert len(docs) == res.metrics["page_loads"], (len(docs), res.metrics["page_loads"])
    assert c.get("prefetch_rules_neutralized", 0) > 0 and not c.get("prefetch_navs")


def test_3_hover():
    res, gv, _ = build("hover")
    hs = acts(gv, kind="hover")
    opened = {a.locator.name: gv.states[a.dst_state] for a in hs if a.dst_state and a.observed_n}
    print(f"    hover actions={len(hs)} opened={ {k: v.ui.expanded for k, v in opened.items()} }")
    assert set(opened) == {"Products", "Services"}, opened
    for nm, st in opened.items():
        assert any(x.startswith(M.HOVER_PREFIX) for x in st.ui.expanded) and st.url_reachable is False
    sub = {a.locator.name: a for a in gv.action_list if a.locator and a.locator.name in ("Laptops", "Phones", "Repair", "Install")}
    print(f"    submenu actions: { {k: (gv.states[a.src_state].ui.expanded, a.dst_state is not None) for k, a in sub.items()} }")
    for nm in ("Laptops", "Phones", "Repair", "Install"):    # 호버 상태에서만 보이는 하위 메뉴 링크: 그 상태에서 출발, 도착을 앎
        a = sub[nm]
        assert a.dst_state is not None and any(x.startswith(M.HOVER_PREFIX) for x in gv.states[a.src_state].ui.expanded), a
    # where_am_i: 런타임 관측기는 hover 항목을 안 내도 호버 상태가 후보
    st = opened["Products"]
    cands = [s for s, _ in M.where_am_i(gv, "/hover/", M.UIState(), st.signature)]
    assert st.state_id in cands, cands


def test_4_post_navigation():
    res, gv, hits = build("post")
    vm = res.metrics["validator_metrics"]
    reasons = {(a.locator.name if a.locator else None): a.dst_unknown_reason for a in gv.action_list if a.dst_state is None}
    print(f"    reasons={reasons} coverage_loss={vm['coverage_loss']} server POSTs={sum(h[0] != 'GET' for h in hits)}")
    assert reasons["Law list 1"] == reasons["Recent changes"] == reasons["Find laws"] == "post_navigation", reasons
    a = acts(gv, "Law list 1")[0]
    assert a.risk.irreversible == "yes" and a.risk.evidence[0].source == "network" and "POST /post/list.do" in a.note
    assert vm["coverage_loss"]["post_navigation"] >= 3
    assert all(h[0] == "GET" for h in hits)


def test_5_infinite_scroll():
    res, gv, _ = build("feed")
    feed = gv.state_list[0] if gv.state_list[0].entry else next(s for s in gv.state_list if s.entry)
    out = [a for a in gv.action_list if a.src_state == feed.state_id]
    coll = [a for a in out if a.param_slot and a.param_slot.source == "collection_item"]
    print(f"    scroll_appended={res.metrics['counters'].get('scroll_appended')} entry actions="
          f"{[(a.locator.name, a.param_slot and a.param_slot.name, a.note) for a in out]}")
    assert res.metrics["counters"].get("scroll_appended", 0) >= 20
    assert len(coll) == 1 and "infinite scroll" in (coll[0].note or "") and coll[0].dst_state is not None
    assert not [a for a in out if a.locator and (a.locator.name or "").startswith("Story")]   # 항목은 구체 행동 없음


def test_6_iframe():
    res, gv, _ = build("frame")
    fr = [a for a in gv.action_list if a.locator and a.locator.frame_path]
    print(f"    iframe actions={[(a.kind, a.locator.name, a.dst_state and gv.states[a.dst_state].url_template, a.note) for a in fr]}")
    na = next(a for a in fr if a.locator.name == "Notice A")
    assert na.dst_state and gv.states[na.dst_state].url_template.startswith("/frame/")
    nx = next(a for a in fr if a.locator.name == "Next notices")
    assert nx.dst_state == nx.src_state and "iframe" in nx.note
    assert not [a for a in fr if a.kind in ("type", "select", "submit")]    # iframe은 읽기 전용


def test_7_shadow():
    res, gv, _ = build("shadow")
    sh = [a for a in gv.action_list if a.locator and a.locator.shadow_path]
    print(f"    shadow actions={[(a.locator.name, a.locator.shadow_path, a.locator.css, a.dst_state is not None) for a in sh]}")
    assert sh and all(a.dst_state for a in sh)
    loc = next(a for a in sh if a.locator.name == "Card details").locator.model_dump(mode="json", exclude_none=True)

    async def css_fallback():
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            b = await pw.chromium.launch()
            p = await b.new_page()
            await p.goto(CTX["origin"] + "/shadow/")
            await p.wait_for_timeout(300)
            n = await p.evaluate("([src, loc]) => { const f = eval(src); return f.queryCss(loc).map((e) => e.textContent); }",
                                 [OBSERVER_JS, loc])
            plain = await p.evaluate("(css) => document.querySelectorAll(css).length", loc["css"])
            await b.close()
            return n, plain
    found, plain = asyncio.run(css_fallback())
    print(f"    queryCss(shadow_path) -> {found}; document.querySelectorAll(css) -> {plain}")
    assert found == ["Card details"] and plain == 0


def test_8_variant():
    srv, origin = shop_site.serve()
    try:
        res = build_graph(origin + "/", "shop", TMP / "shop", **FAST)
    finally:
        srv.shutdown()
    gv = M.load_version(res.version_dir)
    acc = [s for s in gv.state_list if s.url_template == "/account/*"]
    prods = [s for s in gv.state_list if s.url_template.endswith("/products/*")]
    print(f"    /account/* states={[(s.variant, s.sample_urls) for s in acc]}; product templates="
          f"{[(s.url_template, s.variant) for s in prods]}; info={ {k: res.metrics[k] for k in ('variant_split_templates', 'collection_templates')} }")
    assert len(acc) == 2 and all(s.variant for s in acc) and {s.sample_urls[0] for s in acc} == {"/account/login", "/account/register"}
    assert len({s.url_template for s in prods}) == len(prods) and all(s.variant == "" for s in prods)
    assert M.validate(gv).ok


def test_9_determinism_and_replay():
    out = []
    for scen in ("hover", "feed", "post"):
        _, a, _ = build(scen, "-r1")
        _, b, _ = build(scen, "-r2")
        r = M.compare_versions(a, b)
        out.append((scen, r["state_jaccard"], r["action_jaccard"], r["dst_agreement"]))
        assert r["state_jaccard"] == 1.0 and r["action_jaccard"] == 1.0, (scen, r)
    print(f"    rebuild Jaccard (state, action, dst agreement): {out}")
    vdir = next((TMP / "hover-r1" / "dyn-hover").iterdir())
    rr = replay(vdir, CTX["origin"], sample=20, seed=0, log=lambda *a: None)
    print(f"    hover map edge replay {rr['edge_passed']}/{rr['edge_sample']} = {rr['edge_pass_rate']}")
    for f in rr["failed"]:
        print("      FAIL", f)
    assert rr["edge_pass_rate"] >= 0.9, rr


TESTS = [test_1_settle, test_2_prefetch_counted, test_3_hover, test_4_post_navigation, test_5_infinite_scroll,
         test_6_iframe, test_7_shadow, test_8_variant, test_9_determinism_and_replay]


def main() -> int:
    srv, origin = dyn_site.serve()
    CTX.update(srv=srv, origin=origin)
    only = sys.argv[1:]
    passed = 0
    run = [t for t in TESTS if not only or any(o in t.__name__ for o in only)]
    for t in run:
        print(f"- {t.__name__}")
        try:
            t()
            passed += 1
            print("    ok")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    srv.shutdown()
    print(f"\n{passed}/{len(run)} passed (tmp maps: {TMP})")
    return 0 if passed == len(run) else 1


if __name__ == "__main__":
    sys.exit(main())
