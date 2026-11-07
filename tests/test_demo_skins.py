#!/usr/bin/env python3
"""데모 스킨이 평가 픽스처의 DOM과 글자를 안 바꿨다는 증명 (feat/ui-redesign, docs/ui-redesign.md §8).

    python -m tests.test_demo_skins            # 약 40초, 로컬 픽스처만, LLM 0

1) 스킨을 끈 HTML(평가·테스트·빌더가 받는 것)이 기준 커밋(--ref, 기본 main)의 픽스처 코드가 내는 HTML과 바이트까지 같다.
2) 스킨을 켠 HTML에서 스킨 블록을 빼면(mini_admin은 기본 테마 블록으로 되돌리면) 스킨을 끈 HTML과 바이트까지 같다.
3) 빌더와 같은 1280x900에서 관측기 결과가 스킨 유무로 같다: skeleton_hash, 요소 key_src 목록(순서 포함), ui,
   보이기 플래그 ax_included, visible. 메뉴 펼침, 대화상자, 쿠키 배너/설문 창이 뜬 화면 포함.
   covered(가운데 점이 다른 층에 가렸나)는 레이아웃에 따라 원래 달라지는 값이라 다른 요소를 적어만 둔다(지도는 스킨 없이 만든다).
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib.util
import random
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.fixtures import mini_admin, riverside_lib, saesol_gov, widget_v2_site  # noqa: E402
from tests.fixtures import skin as SKIN  # noqa: E402

OBSERVER = (ROOT / "observer" / "observer.js").read_text(encoding="utf-8")
VIS = ("ax_included", "visible", "covered")
STRICT = 2   # VIS 앞 두 개(ax_included, visible)만 같아야 함
SEED = 20261107

SITES = {
    "mini_admin": (mini_admin, ["/", "/orders", "/orders/1003", "/orders/2021", "/search", "/search?q=widget",
                                "/search?q=widget&page=2", "/settings", "/help", "/about", "/profile", "/status",
                                "/logout", "/no-such-page"],
                   {"/#menu": ("/", "#acct"), "/#activity": ("/", "#t2"), "/#filters": ("/", "#openf")}),
    "widget_v2_site": (widget_v2_site, ["/", "/furniture/", "/furniture/chairs/", "/furniture/lamps/", "/item/101", "/help/",
                                        "/help/delivery/", "/about/", "/stores/", "/faq/", "/events/", "/events/fall/", "/cart/",
                                        "/login/", "/checkout/", "/story/", "/no-such-page/"], {}),
    "riverside_lib": (riverside_lib, ["/", "/catalog", "/catalog?q=river", "/catalog/new", "/events", "/account", "/rooms",
                                      "/visit/hours", "/visit/contact", "/services/ill", "/lists/staff-picks", "/accessibility",
                                      "/no-such-page"], {"/#menu": ("/", ".mbtn")}),
    "saesol_gov": (saesol_gov, ["/", "/minwon/apply", "/minwon/list", "/minwon/forms", "/life/waste", "/facility/gym",
                                "/facility/reserve", "/news/notice", "/my", "/sitemap", "/search?q=주차", "/about/phone",
                                "/no-such-page"], {"/#menu": ("/", ".mbtn")}),
}
RESULTS: dict = {}


def load_ref(ref: str, name: str):
    """기준 커밋의 픽스처 모듈을 임시 폴더에서 불러온다(mini_admin은 테마 CSS도 같이)."""
    d = Path(tempfile.mkdtemp(prefix="axis-skin-ref-"))
    for f in (f"{name}.py",) + (("mini_admin.css",) if name == "mini_admin" else ()):
        src = subprocess.run(["git", "show", f"{ref}:tests/fixtures/{f}"], cwd=ROOT, check=True, capture_output=True).stdout
        (d / f).write_bytes(src)
    spec = importlib.util.spec_from_file_location(f"{name}_ref", d / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def get(origin: str, path: str, mod) -> tuple[int, bytes]:
    if hasattr(mod, "random"):
        mod.random = random.Random(SEED)   # mini_admin 대시보드 피드는 난수: 요청마다 같은 시드
    host, port = origin.replace("http://", "").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=10)
    c.request("GET", quote(path, safe="/?=&"))
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


def unskin(name: str, html: bytes) -> bytes:
    s = html.decode("utf-8")
    if name == "mini_admin":
        return s.replace(SKIN.block("mini_admin"), mini_admin.THEME, 1).encode("utf-8")
    return SKIN.strip(s).encode("utf-8")


def observe(page, origin: str, mod, route: str, ui: dict) -> dict:
    path, click = ui.get(route, (route, None))
    if hasattr(mod, "random"):
        mod.random = random.Random(SEED)
    page.goto(origin + path)
    page.wait_for_load_state("load")
    page.wait_for_timeout(120)              # 한빛 리빙 쿠키 배너/설문 창은 스크립트가 띄움
    if click:
        page.locator(click).first.click()
        page.wait_for_timeout(150)
    page.add_script_tag(content=OBSERVER)
    o = page.evaluate("() => window.axisObserve({})")
    return {"skel": o["signature"]["skeleton_hash"], "keys": [(e["frame_path"], e["key_src"]) for e in o["elements"]],
            "ui": o["ui"], "vis": [tuple(bool(e["vis"].get(k)) for k in VIS) for e in o["elements"]],
            "names": [e["key_src"] for e in o["elements"]]}


def check_site(name: str, ref: str, browser) -> dict:
    mod, routes, ui = SITES[name]
    old = load_ref(ref, name)
    s_old, o_old = old.serve()
    s_off, o_off = mod.serve()
    s_on, o_on = mod.serve(skin=True)
    out = {"routes": len(routes), "html_ref_same": 0, "html_skin_same": 0, "skin_block_seen": 0, "bad": [], "observer": {}}
    try:
        for r in routes:
            st0, b0 = get(o_old, r, old)
            st1, b1 = get(o_off, r, mod)
            st2, b2 = get(o_on, r, mod)
            if st0 == st1 and b0 == b1:
                out["html_ref_same"] += 1
            else:
                out["bad"].append(f"ref {r}: {hashlib.sha256(b0).hexdigest()[:10]} != {hashlib.sha256(b1).hexdigest()[:10]}")
            out["skin_block_seen"] += SKIN.ID.encode() in b2
            if st1 == st2 and unskin(name, b2) == b1:
                out["html_skin_same"] += 1
            else:
                out["bad"].append(f"skin {r}")
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
        page = ctx.new_page()
        for r in [x for x in routes if x not in ("/logout",)] + list(ui):
            x, y = observe(page, o_off, mod, r, ui), observe(page, o_on, mod, r, ui)
            vd = [f"{k}:{a[:STRICT]}->{b[:STRICT]}" for k, a, b in zip(x["names"], x["vis"], y["vis"]) if a[:STRICT] != b[:STRICT]]
            cov = [f"{k}: {a[2]}->{b[2]}" for k, a, b in zip(x["names"], x["vis"], y["vis"]) if a[2] != b[2]]
            row = {"n": len(x["keys"]), "skel": x["skel"] == y["skel"], "keys": x["keys"] == y["keys"], "ui": x["ui"] == y["ui"],
                   "vis": not vd and len(x["vis"]) == len(y["vis"])}
            out["observer"][r] = row
            if cov:
                out.setdefault("covered_notes", []).append(f"{r}: {', '.join(cov[:6])}{' ...' if len(cov) > 6 else ''}")
            if not all(v for k, v in row.items() if k != "n"):
                out["bad"].append(f"observer {r}: {row} {vd[:4]}")
        ctx.close()
    finally:
        for s in (s_old, s_off, s_on):
            s.shutdown()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="main", help="기준 커밋(스킨 전 픽스처 코드)")
    a = ap.parse_args()
    ok = True
    t0 = time.time()
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name in SITES:
            t = time.time()
            try:
                out = check_site(name, a.ref, b)
                RESULTS[name] = out
                good = not out["bad"] and out["skin_block_seen"] > 0
                obs = out["observer"]
                print(f"{'PASS' if good else 'FAIL'} {name}: HTML 기준과 같음 {out['html_ref_same']}/{out['routes']}, "
                      f"스킨 블록 빼면 같음 {out['html_skin_same']}/{out['routes']} (스킨 블록 있는 응답 {out['skin_block_seen']}), "
                      f"관측기 같음 {sum(all(v for k, v in r.items() if k != 'n') for r in obs.values())}/{len(obs)} "
                      f"(요소 {sum(r['n'] for r in obs.values())}개) ({time.time() - t:.1f}s)")
                for x in out["bad"][:8]:
                    print("    ", x)
                for x in out.get("covered_notes", []):
                    print("     (참고, covered만 다름)", x)
                ok &= good
            except Exception:  # noqa: BLE001
                ok = False
                print(f"FAIL {name}")
                traceback.print_exc()
        b.close()
    print(f"{'ALL PASS' if ok else 'FAILED'} ({time.time() - t0:.0f}s, 기준 {a.ref})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
