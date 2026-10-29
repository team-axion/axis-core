"""rev2: ui.selected / ui.current definition check (inline page, no network).

selected = role=tab + aria-selected=true, option inside listbox/combobox + aria-selected=true. Nothing else.
current  = aria-current. Form values (checked checkbox/radio, native <select> choice) must never appear in ui.
Toggling form values must leave ui unchanged.

Run: python test_ui_selected.py -> results/rev2_ui_selected.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
SRC = (HERE / "observer.js").read_text(encoding="utf-8")
PAGE = """<!doctype html><html lang="en"><body>
<nav aria-label="Folders"><a href="#inbox" aria-current="page">Inbox</a><a href="#sent">Sent</a></nav>
<main>
 <div role="tablist"><button role="tab" aria-selected="true">Reviews</button><button role="tab" aria-selected="false">Details</button></div>
 <div role="listbox" aria-label="Size"><div role="option" tabindex="0" aria-selected="true">Large</div><div role="option" tabindex="0">Small</div></div>
 <div role="tree"><div role="treeitem" tabindex="0" aria-selected="true">Folder A</div></div>
 <ol aria-label="Steps"><li><a href="#s1">Shipping</a></li><li><a href="#s2" aria-current="step">Payment</a></li></ol>
 <label><input type="checkbox" id="cb" checked> Gift wrap</label>
 <label><input type="radio" name="r" id="r1" checked> Standard</label><label><input type="radio" name="r" id="r2"> Express</label>
 <label>Country <select id="sel"><option>Korea</option><option selected>Japan</option></select></label>
 <div role="option" tabindex="0" aria-selected="true">Orphan option</div>
</main></body></html>"""


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page()
        await pg.set_content(PAGE)
        before = (await pg.evaluate(SRC, {}))["ui"]
        await pg.evaluate("""() => { document.getElementById('cb').checked = false; document.getElementById('r2').checked = true;
                                     document.getElementById('sel').selectedIndex = 0; }""")
        after = (await pg.evaluate(SRC, {}))["ui"]
        await b.close()
    expect_selected = ["option:Large", "tab:Reviews"]
    expect_current = ["link:Inbox", "link:Payment"]
    res = {"ui_before": before, "ui_after_form_changes": after,
           "checks": {"selected_exact": before["selected"] == expect_selected,
                      "current_exact": before["current"] == expect_current,
                      "form_changes_do_not_change_ui": before == after}}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "rev2_ui_selected.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if all(res["checks"].values()) else 1)


if __name__ == "__main__":
    asyncio.run(main())
