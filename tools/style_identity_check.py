"""mini_admin 테마가 DOM을 안 바꿨다는 증명.

    python tools/style_identity_check.py [--ref feat/demo-v0]

1) HTML: 기준 커밋(--ref)의 tests/fixtures/mini_admin.py와 지금 것을 둘 다 띄워 모든 경로를 받는다. 지금 것에서 더한
   <style id="mini-admin-theme"> 블록 하나를 빼면 바이트가 같아야 한다(sha256 비교). 대시보드 피드는 난수라 요청마다
   두 서버에 같은 시드를 넣는다.
2) 관측기: 같은 경로(+ 대시보드 UI 상태: 계정 메뉴 열림 / Activity 탭 / 필터 대화상자)를 빌더와 같은 1280x900에서
   observer.js로 관측해 skeleton_hash, 요소 key_src 목록(순서 포함), ui(overlays/expanded/selected)가 같은지 본다.
   참고로 빌더가 쓰는 보이기 플래그(ax_included, visible, covered)도 비교해 다르면 보여 준다(레이아웃이 바뀌니
   in_viewport/box는 원래 다를 수 있어서 비교 안 함).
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from tests.fixtures import mini_admin as NEW  # noqa: E402

OBSERVER = ROOT / "observer" / "observer.js"
ROUTES = ["/", "/orders", "/orders/1003", "/orders/2021", "/search", "/search?q=widget", "/search?q=widget&page=2",
          "/settings", "/help", "/about", "/profile", "/status", "/logout", "/no-such-page"]
UI = {"/#menu": ("/", "#acct"), "/#activity": ("/", "#t2"), "/#filters": ("/", "#openf")}
SEED = 20261121
VIS = ("ax_included", "visible", "covered")


def load_old(ref: str):
    src = subprocess.run(["git", "show", f"{ref}:tests/fixtures/mini_admin.py"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    path = Path(tempfile.mkdtemp(prefix="axis-style-ref-")) / "mini_admin_ref.py"
    path.write_text(src, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("mini_admin_ref", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def get(origin: str, path: str) -> tuple[int, bytes]:
    host, port = origin.replace("http://", "").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=10)
    c.request("GET", path)
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def observe(page, origin: str, mod, route: str) -> dict:
    path, click = UI.get(route, (route, None))
    mod.random = random.Random(SEED)
    page.goto(origin + path)
    if click:
        page.locator(click).click()
        page.wait_for_timeout(150)
    page.add_script_tag(path=str(OBSERVER))
    o = page.evaluate("() => window.axisObserve({})")
    return {"skel": o["signature"]["skeleton_hash"], "keys": [(e["frame_path"], e["key_src"]) for e in o["elements"]],
            "ui": o["ui"], "vis": [tuple(bool(e["vis"].get(k)) for k in VIS) for e in o["elements"]],
            "names": [e["key_src"] for e in o["elements"]]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="feat/demo-v0")
    a = ap.parse_args()
    old = load_old(a.ref)
    assert "mini-admin-theme" not in Path(old.__file__).read_text(), "기준 커밋에 이미 테마가 있음"
    s_old, o_old = old.serve()
    s_new, o_new = NEW.serve()
    theme = NEW.THEME.encode()
    ok = True
    print(f"[1] HTML 바이트 비교 (기준 {a.ref} vs 지금 - <style id=\"mini-admin-theme\"> {len(theme)} bytes)")
    print(f"    {'route':26} {'status':7} {'before':17} {'after(raw)':17} {'after-style':17} same")
    for r in ROUTES:
        old.random = random.Random(SEED)
        st0, b0 = get(o_old, r)
        NEW.random = random.Random(SEED)
        st1, b1 = get(o_new, r)
        n = b1.count(theme)
        stripped = b1.replace(theme, b"", 1)
        same = st0 == st1 and b0 == stripped and (n == 1 or (n == 0 and b0 == b1 and st0 in (302, 404)))
        ok &= same
        print(f"    {r:26} {st0}/{st1} {sha(b0):17} {sha(b1):17} {sha(stripped):17} {'YES' if same else 'NO'}"
              f"{'' if n == 1 else f'  (style 블록 {n}개: 레이아웃 안 쓰는 응답)'}")

    print("\n[2] 관측기 비교 (1280x900, observer.js, 같은 난수 시드)")
    print(f"    {'route':26} {'skeleton before':17} {'skeleton after':17} {'#el':>4} keys ui  vis-flags")
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
        page = ctx.new_page()
        for r in [x for x in ROUTES if x not in ("/logout", "/no-such-page")] + list(UI):
            x, y = observe(page, o_old, old, r), observe(page, o_new, NEW, r)
            keys, ui, skel = x["keys"] == y["keys"], x["ui"] == y["ui"], x["skel"] == y["skel"]
            vdiff = [f"{k}:{va}->{vb}" for k, va, vb in zip(x["names"], x["vis"], y["vis"]) if va != vb]
            ok &= keys and ui and skel
            print(f"    {r:26} {x['skel']:17} {y['skel']:17} {len(y['keys']):>4} {'=' if keys else 'X':4} {'=' if ui else 'X':3} "
                  f"{'=' if not vdiff else 'diff ' + str(len(vdiff))}")
            for d in vdiff[:6]:
                print(f"        vis {VIS}: {d}")
        b.close()
    s_old.shutdown()
    s_new.shutdown()
    print("\nRESULT:", "IDENTICAL (HTML 바이트 + skeleton_hash + key_src + ui)" if ok else "DIFFERENT")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
