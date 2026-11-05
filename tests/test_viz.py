#!/usr/bin/env python3
"""tools/viz_map.py 검증 — demo-shop, mini-admin을 임시 폴더에 그려서 확인한다.

    python -m tests.test_viz

확인하는 것: 파일이 있고 비어 있지 않음(PNG 1920x1080), 글자 겹침·넘침·캔버스 밖 0, 최소 글자 14px,
SVG의 노드/선/도착 모름 상자 수 = 지도에서 따로 센 묶은 그래프, 위험 선은 빨강(그리고 위험 아닌 선은 빨강 아님),
경로 그림의 단계 = 서버 plan 결과이고 'Confirm cancel'로 끝나며 마지막 단계만 빨강, graph.json 내용.
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from tools import viz_map as V  # noqa: E402

SVGNS = "{http://www.w3.org/2000/svg}"
RED = V.C["red"].lower()
MAPS = {"demo-shop": (ROOT / "schema" / "maps" / "demo-shop" / "v0", "주문 취소"),
        "mini-admin": (M.resolve_active(ROOT / "maps" / "mini-admin"), "주문 취소하고 싶어")}


def expected(gv: M.GraphVersion) -> dict:
    """그림 코드와 별개로 다시 센 기대값."""
    pairs, risk_pairs, n_act, reasons = {}, set(), {}, {}
    for a in gv.action_list:
        n_act[a.src_state] = n_act.get(a.src_state, 0) + 1
        if a.dst_state is None:
            reasons[a.dst_unknown_reason] = reasons.get(a.dst_unknown_reason, 0) + 1
        elif a.dst_state != a.src_state:
            pairs[(a.src_state, a.dst_state)] = pairs.get((a.src_state, a.dst_state), 0) + 1
            if a.risk.irreversible == "yes":
                risk_pairs.add((a.src_state, a.dst_state))
    return {"states": {s.state_id for s in gv.state_list}, "pairs": pairs, "risk_pairs": risk_pairs,
            "n_act": n_act, "reasons": reasons}


def png_size(p: Path) -> tuple[int, int]:
    b = p.read_bytes()[:24]
    assert b[:8] == b"\x89PNG\r\n\x1a\n", p
    return struct.unpack(">II", b[16:24])


def svg_root(p: Path) -> ET.Element:
    return ET.parse(p).getroot()


def by_class(root: ET.Element, tag: str, cls: str) -> list[ET.Element]:
    return [e for e in root.iter(SVGNS + tag) if (e.get("class") or "").split() == [cls]]


def check_files(rep: dict, out: Path):
    for name, f in rep["figures"].items():
        svg, png = Path(f["svg"]), Path(f["png"])
        assert svg.exists() and svg.stat().st_size > 5_000, (name, svg.stat().st_size if svg.exists() else None)
        assert png.exists() and png.stat().st_size > 30_000, (name, png.stat().st_size if png.exists() else None)
        assert png_size(png) == tuple(f["size"]) and f["size"][0] == 1920, (name, png_size(png), f["size"])
        assert f["overlaps"] == 0, (name, f["overlap_pairs"])
        assert f["overflow"] == 0, (name, f["overflow_texts"])
        assert f["out_of_bounds"] == 0, (name, f["oob"])
        assert f["min_font"] >= 14, (name, f["min_font"])
    assert (out / "graph.json").exists()


def check_overview(gv: M.GraphVersion, svg: Path):
    exp = expected(gv)
    root = svg_root(svg)
    nodes = [g for g in root.iter(SVGNS + "g") if g.get("class") == "node"]
    assert {g.get("data-sid") for g in nodes} == exp["states"], "노드 집합"
    assert len(nodes) == len(exp["states"])
    for g in nodes:
        assert int(g.get("data-n")) == exp["n_act"].get(g.get("data-sid"), 0), g.get("data-sid")
    edges = by_class(root, "path", "edge")
    got = {(e.get("data-src"), e.get("data-dst")): int(e.get("data-n")) for e in edges}
    assert len(edges) == len(exp["pairs"]) == len(got), (len(edges), len(exp["pairs"]))
    assert got == exp["pairs"], "선마다 묶인 행동 수"
    red = {(e.get("data-src"), e.get("data-dst")) for e in edges if e.get("stroke").lower() == RED}
    assert red == exp["risk_pairs"], ("빨간 선 = 위험 쌍", red, exp["risk_pairs"])
    for e in edges:
        if int(e.get("data-risk")):
            assert e.get("stroke").lower() == RED and e.get("marker-end") == "url(#ar-red)"
    sinks = [g for g in root.iter(SVGNS + "g") if g.get("class") == "sink"]
    assert {g.get("data-reason"): int(g.get("data-n")) for g in sinks} == exp["reasons"], "도착 모름 상자"
    return {"nodes": len(nodes), "edges": len(edges), "risk_edges": len(red), "sinks": len(sinks)}


def check_route(gv: M.GraphVersion, rep: dict, svg: Path, last_name: str, n_steps: int):
    root = svg_root(svg)
    steps = [g for g in root.iter(SVGNS + "g") if g.get("class") == "route-step"]
    aids = [g.get("data-aid") for g in steps]
    assert aids == rep["route"]["steps"], (aids, rep["route"]["steps"])
    assert len(steps) == n_steps, len(steps)
    assert [g.get("data-idx") for g in steps] == [str(i + 1) for i in range(n_steps)]
    entry = next(s.state_id for s in gv.state_list if s.entry)
    assert steps[0].get("data-src") == entry
    last = gv.actions[aids[-1]]
    assert last.locator and last.locator.name == last_name, last.locator
    assert last.risk.irreversible == "yes" and steps[-1].get("data-irrev") == "yes"
    for i, g in enumerate(steps):
        circ = g.find(SVGNS + "circle")
        fill = circ.get("fill").lower()
        assert (fill == RED) == (i == n_steps - 1), (i, fill)     # 마지막 비가역 단계만 빨강
        txt = [t.text for t in g.iter(SVGNS + "text")]
        assert str(i + 1) in txt, (i, txt)
    # 연결: 단계 i의 도착 = 단계 i+1의 출발 (도착 모름 마지막 단계 제외)
    for a, b in zip(steps, steps[1:]):
        assert a.get("data-dst") == b.get("data-src"), (a.get("data-dst"), b.get("data-src"))
    return {"steps": n_steps, "ends_irreversible": rep["route"]["ends_irreversible"]}


def check_risk_synthetic(R: "V.Chromium"):
    """실제 지도에는 도착을 아는 위험 행동이 없다(빌더가 안 누름 → 도착 모름 상자). 그래서 메모리에서만
    mini-admin의 'Confirm cancel'에 도착 상태를 붙여(파일은 안 건드림) 그 선이 빨강인지 본다."""
    gv = M.load_version(MAPS["mini-admin"][0])
    a = next(x for x in gv.action_list if x.locator and x.locator.name == "Confirm cancel")
    dst = next(x.dst_state for x in gv.action_list if x.locator and x.locator.name == "Orders" and x.dst_state)
    a2 = a.model_copy(update={"dst_state": dst, "dst_unknown_reason": None})
    gv.action_list = [a2 if x is a else x for x in gv.action_list]
    gv.actions[a.action_id] = a2
    info = V.analyze(gv, "synthetic")
    L = V.layout(info, R)
    svg = V.render_overview(info, R, L)
    rep = R.render(svg, L.w, L.h)
    root = ET.fromstring(svg)
    edges = by_class(root, "path", "edge")
    red = {(e.get("data-src"), e.get("data-dst")) for e in edges if e.get("stroke").lower() == RED}
    assert red == {(a.src_state, dst)}, red
    assert rep["overlaps"] == 0, rep["overlap_pairs"]
    return {"red_edges": len(red), "edges": len(edges)}


def check_json(gv: M.GraphVersion, out: Path):
    g = json.loads((out / "graph.json").read_text(encoding="utf-8"))
    exp = expected(gv)
    assert g["format"] == "axis-viz/1" and g["version_id"] == gv.manifest.version_id
    assert {n["id"] for n in g["nodes"]} == exp["states"]
    assert len(g["edges"]) == len(exp["pairs"])
    assert sum(len(v) for v in g["actions"].values()) == len(gv.action_list)
    assert all(e["d"].startswith("M") for e in g["edges"])


def main() -> int:
    results, ok = [], True
    R = V.Chromium()
    try:
        with tempfile.TemporaryDirectory() as td:
            for site, (vdir, query) in MAPS.items():
                out = Path(td) / site
                gv = M.load_version(vdir)
                rep = V.render_map(vdir, site, out, R, query)
                for name, fn in [
                    ("files", lambda: check_files(rep, out)),
                    ("overview counts/colors", lambda: check_overview(gv, Path(rep["figures"]["overview"]["svg"]))),
                    ("route overlay", lambda: check_route(gv, rep, Path(rep["figures"]["route"]["svg"]),
                                                          {"demo-shop": "Yes, cancel", "mini-admin": "Confirm cancel"}[site],
                                                          {"demo-shop": 4, "mini-admin": 3}[site])),
                    ("graph.json", lambda: check_json(gv, out)),
                ]:
                    try:
                        info = fn()
                        print(f"[PASS] {site}: {name}" + (f" {info}" if info else ""))
                        results.append(True)
                    except AssertionError as e:
                        print(f"[FAIL] {site}: {name}: {e}")
                        results.append(False)
                        ok = False
                figs = {k: f"{f['texts']} texts, overlaps {f['overlaps']}" for k, f in rep["figures"].items()}
                print(f"       {site} figures: {figs}" + (f"; {rep['trace_note']}" if rep.get("trace_note") else ""))
                if site == "demo-shop":
                    try:
                        assert "trace" not in rep["figures"] and "manual" in rep["trace_note"]
                        print("[PASS] demo-shop: trace skipped for manual map")
                        results.append(True)
                    except AssertionError:
                        print("[FAIL] demo-shop: trace should be skipped")
                        results.append(False)
                        ok = False
            try:
                info = check_risk_synthetic(R)
                print(f"[PASS] synthetic: risky action with known dst is drawn red {info}")
                results.append(True)
            except AssertionError as e:
                print(f"[FAIL] synthetic risk edge: {e}")
                results.append(False)
                ok = False
            # 독립 계산 함수와 그림 쪽 분석이 같은 숫자를 내는지 (aggregate_independent는 viz_map 쪽 요약)
            for site, (vdir, _) in MAPS.items():
                gv = M.load_version(vdir)
                e = expected(gv)
                s = V.aggregate_independent(gv)
                same = (s["nodes"], s["edges"], s["risk_edges"], s["sinks"]) == (
                    len(e["states"]), len(e["pairs"]), len(e["risk_pairs"]), len(e["reasons"]))
                print(f"[{'PASS' if same else 'FAIL'}] {site}: aggregate_independent == test count {s}")
                results.append(same)
                ok &= same
    finally:
        R.close()
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
