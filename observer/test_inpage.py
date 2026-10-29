"""In-page-only test: observer.js needs nothing beyond normal page JS.

1. static scan of observer.js for CDP / extension / network / eval APIs
2. operator-<script> style: page.add_script_tag(observer.js) + window.axisObserve(), no CDP session, no page.accessibility
3. content-script style: a real MV3 extension (ext/) runs observer.js in Chrome's isolated world;
   result compared with the main-world run. Falls back to a CDP-created isolated world if extensions can't load.
4. hostile page (main world monkeypatches Element.prototype.getAttribute): main-world vs isolated-world result

rev2: also records observer.integrity per page, and on hostile.html runs the main-world observer with
cleanRealm=false to show the detection path (integrity.ok=false + polluted list).

Run: python test_inpage.py [out.json]   -> results/inpage_test.json
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import json
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
SRC = (HERE / "observer.js").read_text(encoding="utf-8")
PAGES = ["landmarks.html", "widgets.html", "frames_shadow.html", "products_20.html", "modal_native.html", "hostile.html"]
FORBIDDEN = [r"chrome\.debugger", r"\bchrome\.", r"\bfetch\s*\(", r"XMLHttpRequest", r"\beval\s*\(", r"new\s+Function",
             r"\bimport\s*\(", r"WebSocket", r"sendBeacon", r"\bdebugger\b", r"__playwright", r"Accessibility\.",
             r"postMessage", r"localStorage", r"document\.cookie"]


class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(HERE / "fixtures")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def summarize(r):
    return {"n": len(r["elements"]),
            "keys": [e["key_src"] + "|" + ("ax" if e["vis"]["ax_included"] else "hid") for e in r["elements"]],
            "skeleton_hash": r["signature"]["skeleton_hash"], "ui": r["ui"],
            "blind_spots": [b["kind"] for b in r["blind_spots"]]}


async def main():
    out = {"static_scan": {}, "operator_script": {}, "content_script": {}, "hostile": {}}
    # 1. static scan (comments stripped so the header text doesn't trigger)
    code = re.sub(r"/\*.*?\*/", "", SRC, flags=re.S)
    code = re.sub(r"(?m)^\s*//.*$", "", code)
    out["static_scan"] = {pat: len(re.findall(pat, code)) for pat in FORBIDDEN}
    out["static_scan_clean"] = all(v == 0 for v in out["static_scan"].values())

    shutil.copy(HERE / "observer.js", HERE / "ext" / "observer.js")   # keep the extension copy in sync
    srv, base = serve()
    async with async_playwright() as p:
        # 2. operator <script>: add_script_tag + plain call; no CDP session is created in this block
        browser = await p.chromium.launch()
        ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
        main_world = {}
        for f in PAGES:
            pg = await ctx.new_page()
            await pg.goto(f"{base}/{f}")
            await pg.wait_for_timeout(300)
            await pg.add_script_tag(path=str(HERE / "observer.js"))
            r_tag = await pg.evaluate("() => window.axisObserve({})")
            r_eval = await pg.evaluate(SRC, {})       # builder path
            a, b = summarize(r_tag), summarize(r_eval)
            out["operator_script"][f] = {"n": a["n"], "same_as_builder_evaluate": a == b,
                                         "timing_ms": r_tag["timing_ms"]["total"],
                                         "integrity": r_tag.get("integrity")}
            if f == "hostile.html":
                r_nr = await pg.evaluate(SRC, {"cleanRealm": False})
                out["hostile_main_world_no_clean_realm"] = {"keys": summarize(r_nr)["keys"],
                                                            "integrity": r_nr.get("integrity")}
            main_world[f] = a
            await pg.close()
        await browser.close()

        # 3. content script in an isolated world (real extension)
        udd = tempfile.mkdtemp(prefix="axis-ext-")
        ext = str(HERE / "ext")
        mode = "extension"
        try:
            bctx = await p.chromium.launch_persistent_context(
                udd, channel="chromium", headless=True, viewport={"width": 1280, "height": 900},
                args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"])
        except Exception as e:
            bctx, mode = None, f"extension launch failed: {e}"[:300]
        results = {}
        if bctx:
            for f in PAGES:
                pg = await bctx.new_page()
                await pg.goto(f"{base}/{f}")
                try:
                    await pg.wait_for_function("document.documentElement.hasAttribute('data-axis-cs')", timeout=8000)
                    cs = json.loads(await pg.evaluate("document.documentElement.getAttribute('data-axis-cs')"))
                except Exception as e:
                    cs = {"ok": False, "error": str(e)[:200]}
                # main world must not see the content script's global
                cs["main_world_sees_axisObserve"] = await pg.evaluate("typeof window.axisObserve")
                results[f] = cs
                await pg.close()
            await bctx.close()
            if not any(r.get("ok") for r in results.values()):
                mode = "extension loaded but content script did not run"
        shutil.rmtree(udd, ignore_errors=True)
        if mode != "extension":
            # fallback: CDP-created isolated world (harness uses CDP only to create the world; observer code is unchanged)
            browser = await p.chromium.launch()
            ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
            for f in PAGES:
                pg = await ctx.new_page()
                await pg.goto(f"{base}/{f}")
                await pg.wait_for_timeout(300)
                cdp = await ctx.new_cdp_session(pg)
                fid = (await cdp.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
                wid = (await cdp.send("Page.createIsolatedWorld", {"frameId": fid, "worldName": "axis"}))["executionContextId"]
                expr = f"({SRC})({{}})"
                r = await cdp.send("Runtime.evaluate", {"expression": expr, "contextId": wid, "returnByValue": True})
                results[f] = {"ok": True, **summarize(r["result"]["value"]), "via": "Page.createIsolatedWorld"}
                await pg.close()
            await browser.close()
        out["content_script"]["mode"] = mode
        for f, cs in results.items():
            mw = main_world.get(f, {})
            row = {k: cs.get(k) for k in ("ok", "n", "elapsed_ms", "page_global_visible", "has_chrome_debugger",
                                          "main_world_sees_axisObserve", "error", "via")}
            row["same_keys_as_main_world"] = cs.get("keys") == mw.get("keys")
            row["same_skeleton_as_main_world"] = cs.get("skeleton_hash") == mw.get("skeleton_hash")
            if not row["same_keys_as_main_world"] and cs.get("keys") and mw.get("keys"):
                row["key_diff_examples"] = {"isolated_only": sorted(set(cs["keys"]) - set(mw["keys"]))[:4],
                                            "main_only": sorted(set(mw["keys"]) - set(cs["keys"]))[:4]}
            out["content_script"][f] = row
    srv.shutdown()
    h = out["content_script"].get("hostile.html", {})
    out["hostile"] = {"note": "main world: Element.prototype.getAttribute patched to return 'PATCHED' for aria-label",
                      "isolated_equals_main": h.get("same_keys_as_main_world"),
                      "main_world_keys": main_world.get("hostile.html", {}).get("keys"),
                      "main_world_integrity": out["operator_script"].get("hostile.html", {}).get("integrity"),
                      "main_world_no_clean_realm": out.get("hostile_main_world_no_clean_realm"),
                      "diff": h.get("key_diff_examples")}
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results" / "inpage_test.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "static_scan"}, ensure_ascii=False, indent=1)[:4000])
    print("static scan clean:", out["static_scan_clean"])
    ok = out["static_scan_clean"] and all(r.get("same_as_builder_evaluate") for r in out["operator_script"].values())
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    asyncio.run(main())
