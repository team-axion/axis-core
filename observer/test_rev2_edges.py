"""rev2 edge cases found in code review (inline pages, no network).

1. <slot> inside SVG must not crash observe() (clean realm on and off)
2. part_features per region: two sibling regions with identical structure each get their own features, and a stable
   region's features do not change when only a sibling volatile region changes
3. inspect() on a detached subtree with aria-labelledby does not throw
4. a display:none duplicate landmark does not push the visible one to '#2'

Run: python test_rev2_edges.py -> results/rev2_edges.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
SRC = (HERE / "observer.js").read_text(encoding="utf-8")


def regions_page(new_items: int) -> str:
    items = "".join(f"<li><a href='/n{i}'>New {i}</a>{'<button>x</button>' if i % 2 else ''}</li>" for i in range(new_items))
    return f"""<!doctype html><html><body><main>
<section aria-label="Popular"><h2>Popular</h2><ul><li><a href="/p1">P1</a></li></ul></section>
<section aria-label="New"><h2>New</h2><ul><li><a href="/q">Q</a></li></ul>{'<ol>' + items + '</ol>' if new_items else ''}</section>
</main></body></html>"""


async def main():
    res = {}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page()
        # 1
        await pg.set_content("<main><button>a</button><svg><slot></slot></svg></main>")
        r = {}
        for cr in (True, False):
            try:
                o = await pg.evaluate(SRC, {"cleanRealm": cr})
                r[f"cleanRealm={cr}"] = [e["key_src"] for e in o["elements"]]
            except Exception as e:  # noqa: BLE001
                r[f"cleanRealm={cr}"] = "ERROR " + str(e)[:120]
        res["svg_slot"] = r
        # 2
        sigs = []
        for n in (0, 3):
            await pg.set_content(regions_page(n))
            sigs.append((await pg.evaluate(SRC, {}))["signature"])
        a, c = sigs
        res["regions"] = {
            "part_keys": sorted(a["parts"]),
            "part_features_keys": sorted(a["part_features"]),
            "popular_features_equal_across_change_in_new": a["part_features"].get("main>region:Popular") == c["part_features"].get("main>region:Popular"),
            "new_features_changed": a["part_features"].get("main>region:New") != c["part_features"].get("main>region:New"),
            "popular_part_equal": a["parts"]["main>region:Popular"] == c["parts"]["main>region:Popular"],
        }
        # 3
        # same as rev1: the id is looked up in the owner document (the detached copy of #x is not searchable)
        await pg.set_content("<main><span id='x'>b</span></main>")
        await pg.evaluate(SRC, {})
        try:
            res["inspect_detached"] = await pg.evaluate("""() => { const d = document.createElement('div');
                d.innerHTML = "<span id='x'>b</span><button aria-labelledby='x'>?</button>";
                return axisObserve.inspect(d.querySelector('button')).name; }""")
        except Exception as e:  # noqa: BLE001
            res["inspect_detached"] = "ERROR " + str(e)[:120]
        # 4
        await pg.set_content("""<header><nav aria-label="Main" style="display:none"><a href="/m">M</a></nav>
            <nav aria-label="Main"><a href="/d">D</a></nav></header>""")
        o = await pg.evaluate(SRC, {})
        res["hidden_landmark"] = {"parts": sorted(o["signature"]["parts"]),
                                  "regions": sorted({e["region"] for e in o["elements"]})}
        await b.close()
    checks = {
        "svg_slot_no_crash": all(isinstance(v, list) and any("button|a" in k for k in v) for v in res["svg_slot"].values()),
        "regions_independent": res["regions"]["popular_features_equal_across_change_in_new"]
                               and res["regions"]["new_features_changed"] and res["regions"]["popular_part_equal"]
                               and "main>region:New" in res["regions"]["part_features_keys"],
        "inspect_detached_ok": res["inspect_detached"] == "b",
        "hidden_landmark_numbering": "banner>navigation:Main" in res["hidden_landmark"]["parts"]
                                     and "banner>navigation:Main#hidden" in res["hidden_landmark"]["regions"],
    }
    res["checks"] = checks
    (HERE / "results" / "rev2_edges.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    asyncio.run(main())
