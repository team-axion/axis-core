"""Spike: in-page JS observer (observer.js) vs AXIS CDP AX capture.

For each target page (one load each):
  (a) AXIS baseline: axis.crawl.capture.capture_ax (CDP Accessibility.getFullAXTree + OOPIF + aria-current)
      -> axis.normalize.page.normalize_page -> elements
  (b) observer.js via page.evaluate (plain page JS)
  (c) matching (DOM identity via backendNodeId, and spec heuristic role+name+bbox), agreement metrics,
      categorized disagreements, locator uniqueness, Playwright get_by_role cross-check, timing, payload.
Then pairwise skeleton stability / sensitivity checks.

Run:  python run_compare.py [--local-only] [--only id1,id2]
Writes results/<id>.json, results/raw/<id>.ax.json.gz, results/summary.json
"""
from __future__ import annotations

import argparse
import asyncio
import functools
import gzip
import http.server
import json
import os
import re
import sys
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
AXIS = HERE.parent  # repo root (axis/ and tests/ live there)
sys.path.insert(0, str(AXIS))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from axis.crawl.capture import capture_ax, load_page, new_context  # noqa: E402
from axis.normalize.locate import compare_states  # noqa: E402
from axis.normalize.page import ARIA_ROLE, mask_text, norm_ws, normalize_page  # noqa: E402
from tests.fixtures import shop_site, ui_pages  # noqa: E402

from playwright.async_api import async_playwright  # noqa: E402

SRC = (HERE / "observer.js").read_text(encoding="utf-8")
RES = HERE / "results"
FIX = HERE / "fixtures"

# Chromium-internal roles page.py's ARIA_ROLE does not map (found in this spike)
EXTRA_ARIA = {"Date": "textbox", "DateTime": "textbox", "InputTime": "textbox", "ColorWell": "button",
              "clickable": None}


def aria_of(cdp_role: str):
    if cdp_role in EXTRA_ARIA:
        return EXTRA_ARIA[cdp_role]
    return ARIA_ROLE.get(cdp_role, cdp_role)


def within_str(w):
    return "page" + "".join(f">{x['role']}:{mask_text(x['name'])}" if x.get("name") else f">{x['role']}" for x in w)


def within_roles(w):
    return ">".join(x["role"] for x in w)


# ───────────────────────── servers ─────────────────────────
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def dbg(*a):
    if os.environ.get("SPIKE_DEBUG"):
        print("   ..", *a, flush=True)


def serve_dir(d: Path):
    h = functools.partial(QuietHandler, directory=str(d))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


# ───────────────────────── targets ─────────────────────────
def local_targets(fx, shop):
    T = []
    for f in ["landmarks", "widgets", "hidden", "modal_closed", "modal_open", "modal_native", "modal_popover",
              "products_20", "products_5", "products_1", "cards_20", "cards_5", "cards_1", "frames_shadow"]:
        T.append({"id": f"fx_{f}", "url": f"{fx}/{f}.html", "group": "fixture"})
    for f in ["inbox_a", "inbox_b", "inbox_c", "inbox_empty", "inbox_modal", "inbox_menu", "inbox_checked", "sent",
              "login", "home_a", "home_b", "watch_a", "watch_b"]:
        T.append({"id": f"axui_{f}", "url": f"{fx}/axis_ui/{f}.html", "group": "axis_ui"})
    for name, p in [("home", "/"), ("coll_all", "/collections/all"), ("coll_sale", "/collections/sale"),
                    ("product", "/products/grey-jacket"), ("product_drawer", "/products/grey-jacket?drawer=1"),
                    ("product_soldout", "/products/white-sandals"), ("login", "/account/login"), ("contact", "/pages/contact")]:
        T.append({"id": f"axshop_{name}", "url": f"{shop}{p}", "group": "axis_shop"})
    return T


EXTERNAL = [
    {"id": "sauce_home", "url": "https://sauce-demo.myshopify.com/", "group": "sauce"},
    {"id": "sauce_home_2", "url": "https://sauce-demo.myshopify.com/", "group": "sauce"},
    {"id": "sauce_coll_all", "url": "https://sauce-demo.myshopify.com/collections/all", "group": "sauce"},
    # no /collections/<x> link on the home page except /all (first run, 2026-10-29); 'frontpage' appears in product URLs
    {"id": "sauce_coll_2", "url": "https://sauce-demo.myshopify.com/collections/frontpage", "group": "sauce"},
    {"id": "sauce_product", "url": "DISCOVER:product1", "group": "sauce"},
    {"id": "sauce_product_2", "url": "DISCOVER:product2", "group": "sauce"},
    {"id": "sauce_cart", "url": "https://sauce-demo.myshopify.com/cart", "group": "sauce"},
    {"id": "govuk_home", "url": "https://www.gov.uk/", "group": "govuk"},
    {"id": "govuk_home_2", "url": "https://www.gov.uk/", "group": "govuk"},
    {"id": "govuk_browse_driving", "url": "https://www.gov.uk/browse/driving", "group": "govuk"},
    {"id": "govuk_renew_licence", "url": "https://www.gov.uk/renew-driving-licence", "group": "govuk"},
    {"id": "dmv_portal", "url": "https://www.dmv.ca.gov/portal/", "group": "dmv"},
    {"id": "wiki_main", "url": "https://en.wikipedia.org/wiki/Main_Page", "group": "wikipedia"},
    {"id": "wiki_main_2", "url": "https://en.wikipedia.org/wiki/Main_Page", "group": "wikipedia"},
    {"id": "wiki_article", "url": "https://en.wikipedia.org/wiki/Web_accessibility", "group": "wikipedia"},
]

PAIRS = [
    # (a, b, expectation)  equal = same skeleton intended; differ = must differ
    ("fx_products_20", "fx_products_5", "equal"), ("fx_products_20", "fx_products_1", "equal"),
    ("fx_cards_20", "fx_cards_5", "equal"), ("fx_cards_20", "fx_cards_1", "equal"),
    ("axui_inbox_a", "axui_inbox_b", "equal"), ("axui_inbox_a", "axui_inbox_c", "equal"),
    ("axui_home_a", "axui_home_b", "equal"), ("axui_watch_a", "axui_watch_b", "equal"),
    ("axui_inbox_a", "axui_inbox_checked", "equal"),
    ("fx_modal_closed", "fx_modal_open", "differ"), ("fx_modal_closed", "fx_modal_native", "differ"),
    ("fx_modal_closed", "fx_modal_popover", "differ"),
    ("axui_inbox_a", "axui_inbox_modal", "differ"), ("axui_inbox_a", "axui_inbox_menu", "differ"),
    ("axui_inbox_a", "axui_inbox_empty", "differ"), ("axui_inbox_a", "axui_sent", "differ"),
    ("axshop_product", "axshop_product_drawer", "differ"), ("axshop_coll_all", "axshop_coll_sale", "equal"),
    ("sauce_home", "sauce_home_2", "equal"), ("sauce_coll_all", "sauce_coll_2", "equal"),
    ("sauce_product", "sauce_product_2", "equal"),
    ("govuk_home", "govuk_home_2", "equal"), ("wiki_main", "wiki_main_2", "equal"),
]


# ───────────────────────── CDP helpers ─────────────────────────
async def obs_backend_ids(cdp, n):
    """backendNodeId of every element kept by the debug observer run (globalThis.__axisObsNodes)."""
    r = await cdp.send("Runtime.evaluate", {"expression": "globalThis.__axisObsNodes", "returnByValue": False})
    oid = r["result"].get("objectId")
    if not oid:
        return [None] * n
    props = (await cdp.send("Runtime.getProperties", {"objectId": oid, "ownProperties": True}))["result"]
    out = [None] * n
    for p in props:
        if not p["name"].isdigit():
            continue
        v = p.get("value", {})
        if v.get("objectId"):
            try:
                d = await cdp.send("DOM.describeNode", {"objectId": v["objectId"]})
                out[int(p["name"])] = d["node"]["backendNodeId"]
            except Exception:
                pass
    return out


async def cdp_box(cdp, bid):
    try:
        q = (await cdp.send("DOM.getBoxModel", {"backendNodeId": bid}))["model"]["border"]
        xs, ys = q[0::2], q[1::2]
        return {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}
    except Exception:
        return None


FALLBACK_JS = """(els) => { const nodes = globalThis.__axisObsNodes; return els.map((e, i) => {
  try { let doc = document;
    for (const f of e.frame_path) doc = doc.querySelector(f).contentDocument;
    let root = doc;
    for (const h of e.shadow_path) root = root.querySelector(h).shadowRoot;
    const c = root.querySelectorAll(e.css); const cssOk = c.length === 1 && c[0] === nodes[i];
    let xOk = null;
    if (e.xpath) { const r = doc.evaluate(e.xpath, doc, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
      xOk = r.snapshotLength === 1 && r.snapshotItem(0) === nodes[i]; }
    return [cssOk, xOk];
  } catch (err) { return [false, null]; } }); }"""

INSPECT_FN = """function(){ try { const w = this.ownerDocument.defaultView; let o = null;
 try { o = w.top.axisObserve; } catch(e) {} o = o || w.axisObserve || globalThis.axisObserve;
 return o ? o.inspect(this) : {error:'no observer'}; } catch(e) { return {error: String(e)} } }"""


async def cdp_inspect(cdp, bid):
    try:
        return await asyncio.wait_for(_cdp_inspect(cdp, bid), 5)
    except asyncio.TimeoutError:
        dbg("inspect timeout", bid)
        return {"error": "timeout"}


async def _cdp_inspect(cdp, bid):
    try:
        o = (await cdp.send("DOM.resolveNode", {"backendNodeId": bid}))["object"]["objectId"]
        dbg("resolved", bid)
        r = await cdp.send("Runtime.callFunctionOn", {"functionDeclaration": INSPECT_FN, "objectId": o, "returnByValue": True})
        return r["result"].get("value")
    except Exception as e:
        return {"error": str(e)[:120]}


async def cdp_ax_of(cdp, bid):
    """How Chromium's AX tree sees a DOM node (for observer-only elements)."""
    try:
        nodes = (await cdp.send("Accessibility.getPartialAXTree", {"backendNodeId": bid, "fetchRelatives": False}))["nodes"]
        n = nodes[0]
        return {"role": n.get("role", {}).get("value"), "name": n.get("name", {}).get("value"), "ignored": n.get("ignored"),
                "ignoredReasons": [x["name"] for x in n.get("ignoredReasons", [])]}
    except Exception as e:
        return {"error": str(e)[:120]}


def iou(a, b):
    if not a or not b:
        return 0.0
    x1, y1 = max(a["x"], b["x"]), max(a["y"], b["y"])
    x2, y2 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["h"], b["y"] + b["h"])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    u = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / u if u > 0 else (1.0 if (a["x"], a["y"]) == (b["x"], b["y"]) else 0.0)


COMPAT = {("searchbox", "textbox"), ("textbox", "searchbox"), ("combobox", "textbox"), ("textbox", "combobox")}


def role_compat(cdp_aria, obs_role):
    return cdp_aria == obs_role or (cdp_aria, obs_role) in COMPAT


def nname(s):
    return norm_ws(s)


def name_class(c, o):
    """category of a name disagreement for an identity-matched pair"""
    if c == o:
        return "exact"
    if nname(c) == nname(o):
        return "ws_nfkc"
    if re.sub(r"\s+", "", nname(c)) == re.sub(r"\s+", "", nname(o)):
        return "ws_inside"
    if nname(c).casefold() == nname(o).casefold():
        return "case"
    if mask_text(c) == mask_text(o):
        return "digits_only"
    if not c:
        return "cdp_empty"
    if not o:
        return "obs_empty"
    a, b = nname(c), nname(o)
    if a in b or b in a:
        return "substring"
    return "different"


# ───────────────────────── one page ─────────────────────────
async def analyze(context, t, pw_sample=60):
    page = await context.new_page()
    rec = {"id": t["id"], "url": t["url"], "group": t["group"]}
    try:
        try:
            info = await load_page(page, t["url"])
        except Exception as e:
            rec["error"] = f"load failed: {e}"[:400]
            return rec, None, None, page
        rec["load"] = info
        # (a) CDP baseline
        dbg('loaded')
        t0 = time.perf_counter()
        raw = await capture_ax(context, page)
        t1 = time.perf_counter()
        raw = {**info, **raw}
        try:
            norm = normalize_page(raw)
        except Exception as e:
            rec["error"] = f"normalize_page failed: {e}"
            return rec, None, None, page
        t2 = time.perf_counter()
        # (b) observer, timed (cold = first evaluate incl. parse, warm = second)
        dbg('cdp done')
        t3 = time.perf_counter()
        obs = await page.evaluate(SRC, {})
        t4 = time.perf_counter()
        obs_w = await page.evaluate(SRC, {})
        t5 = time.perf_counter()
        obsd = await page.evaluate(SRC, {"debug": True, "skeletonString": True})
        rec["timing_ms"] = {
            "cdp_capture": round((t1 - t0) * 1000, 1), "cdp_normalize": round((t2 - t1) * 1000, 1),
            "observer_wall_cold": round((t4 - t3) * 1000, 1), "observer_wall_warm": round((t5 - t4) * 1000, 1),
            "observer_inpage": obs["timing_ms"], "observer_inpage_warm": obs_w["timing_ms"],
        }
        rec["payload_bytes"] = {
            "cdp_raw_ax": len(json.dumps(raw, ensure_ascii=False).encode()),
            "cdp_elements": len(json.dumps(norm["elements"], ensure_ascii=False).encode()),
            "observer": len(json.dumps(obs, ensure_ascii=False).encode()),
            "observer_gzip": len(gzip.compress(json.dumps(obs, ensure_ascii=False).encode())),
        }
        rec["stats"] = {"cdp_raw_nodes": norm["stats"]["raw_nodes"], "cdp_elements": len(norm["elements"]),
                        "obs_elements_all": len(obsd["elements"]),
                        "obs_elements_ax": sum(e["vis"]["ax_included"] for e in obsd["elements"]),
                        "obs_elements_visible": sum(e["vis"]["visible"] for e in obsd["elements"]),
                        "obs_covered": sum(bool(e["vis"].get("covered")) for e in obsd["elements"]),
                        "obs_nodes_visited": obsd["counts"]["nodes_visited"],
                        "same_run_consistent": len(obs["elements"]) == len(obsd["elements"])}
        # fallback quality: does css / xpath resolve to exactly this element?
        fb = await page.evaluate(FALLBACK_JS, [{k: e[k] for k in ("css", "xpath", "frame_path", "shadow_path")} for e in obsd["elements"]])
        ax_fb = [f for f, e in zip(fb, obsd["elements"]) if e["vis"]["ax_included"]]
        rec["fallbacks"] = {"css_unique_same": _r(sum(1 for f in ax_fb if f[0]), len(ax_fb)),
                            "xpath_unique_same": _r(sum(1 for f in ax_fb if f[1]), sum(1 for f in ax_fb if f[1] is not None)),
                            "xpath_missing_shadow": sum(1 for f in ax_fb if f[1] is None)}
        # (c) join
        dbg('observer done')
        cdp = await context.new_cdp_session(page)
        await cdp.send("DOM.enable")
        await cdp.send("Accessibility.enable")
        await cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
        ob_bids = await obs_backend_ids(cdp, len(obsd["elements"]))
        dbg('bids done')
        oopif = {f["frameId"] for f in raw["frames"] if f.get("oopif") or str(f.get("frameId", "")).startswith("oopif:")}
        frame_url = {f["frameId"]: f.get("url", "") for f in raw["frames"]}
        page_origin = _origin(page.url)
        bid2obs = {b: i for i, b in enumerate(ob_bids) if b is not None}
        celts = norm["elements"]
        for c in celts:
            c["aria"] = aria_of(c["role"])
            c["oopif"] = c.get("frameId") in oopif
            c["box"] = None if c["oopif"] or not c.get("backendDOMNodeId") else await cdp_box(cdp, c["backendDOMNodeId"])
        dbg('boxes done')
        O = obsd["elements"]
        sx, sy = obsd["viewport"]["sx"], obsd["viewport"]["sy"]
        for e in O:
            e["vbox"] = {"x": e["box"]["x"] - (0 if e["frame_path"] else sx), "y": e["box"]["y"] - (0 if e["frame_path"] else sy),
                         "w": e["box"]["w"], "h": e["box"]["h"]}
        pairs, cdp_only, used = [], [], set()
        for ci, c in enumerate(celts):
            oi = None if c["oopif"] else bid2obs.get(c.get("backendDOMNodeId"))
            if oi is not None and oi not in used:
                used.add(oi)
                pairs.append((ci, oi))
            else:
                cdp_only.append(ci)
        obs_only = [i for i, e in enumerate(O) if e["vis"]["ax_included"] and i not in used]
        obs_hidden_matched = sum(1 for _, oi in pairs if not O[oi]["vis"]["ax_included"])

        # categorize CDP-only
        dis = defaultdict(list)
        for ci in cdp_only:
            c = celts[ci]
            ex = {"cdp": {k: c.get(k) for k in ("role", "name", "context", "states")}}
            if c["oopif"] or _origin(frame_url.get(c.get("frameId"), "")) not in ("", page_origin):
                cat = "cdp_only:cross_origin_iframe" + ("(oopif)" if c["oopif"] else "(same process)")
            elif not c.get("backendDOMNodeId"):
                cat = "cdp_only:no_dom_node"
            else:
                ins = await cdp_inspect(cdp, c["backendDOMNodeId"])
                ex["obs_inspect"] = ins
                if not ins or ins.get("error"):
                    cat = "cdp_only:inspect_failed"
                elif ins.get("ua_shadow"):
                    cat = f"cdp_only:ua_shadow_internal(<{ins.get('host_tag')}> parts)"
                elif ins.get("shadow_closed"):
                    cat = "cdp_only:closed_shadow_root"
                elif ins.get("in_native_select") and c["aria"] == "option":
                    cat = "cdp_only:native_select_option"
                elif ins.get("ax_hidden"):
                    cat = "cdp_only:observer_thinks_hidden"
                elif c["role"] == "clickable":
                    cat = "cdp_only:clickable_rule(focusable generic)"
                elif not ins.get("interactive"):
                    cat = f"cdp_only:role_not_interactive_in_observer({c['role']}->obs {ins.get('role')})"
                else:
                    cat = "cdp_only:other"
            dis[cat].append(ex)
        dbg('cdp-only done')
        # categorize observer-only
        for oi in obs_only:
            e = O[oi]
            ex = {"obs": {k: e.get(k) for k in ("role", "name", "name_src", "ctx", "tag", "frame_path", "shadow_path")},
                  "vis": {k: v for k, v in e["vis"].items() if v}}
            b = ob_bids[oi]
            ax = await cdp_ax_of(cdp, b) if b else {"error": "no backend id"}
            ex["cdp_ax"] = ax
            if ax.get("error"):
                cat = "obs_only:no_cdp_node"
            elif ax.get("ignored"):
                cat = "obs_only:cdp_ignored(" + ",".join(ax.get("ignoredReasons") or ["?"]) + ")"
            elif e.get("native_option"):
                cat = "obs_only:native_select_option"
            elif e["role"] is None:
                cat = f"obs_only:clickable_rule(cdp role {ax.get('role')})"
            elif ax.get("role") in ("generic", "none", "group", "paragraph", "StaticText", "LabelText", "image", "img"):
                cat = f"obs_only:cdp_role_not_interactive({e['role']} vs cdp {ax.get('role')})"
            else:
                cat = f"obs_only:collapsed_by_page.py(cdp {ax.get('role')})"
            dis[cat].append(ex)

        dbg('obs-only done')
        # pair agreement
        role_ok = name_ok = name_norm_ok = within_ok = within_roles_ok = nth_ok = key_ok = 0
        name_classes, role_mis, within_mis = Counter(), Counter(), Counter()
        for ci, oi in pairs:
            c, e = celts[ci], O[oi]
            orole = e["role"]
            if role_compat(c["aria"], orole) and c["aria"] == orole:
                role_ok += 1
            else:
                role_mis[f"{c['role']}(aria {c['aria']}) -> obs {orole}"] += 1
                dis["pair:role_mismatch"].append({"cdp": {"role": c["role"], "name": c["name"]}, "obs": {"role": orole, "name": e["name"], "tag": e["tag"]}})
            nc = name_class(c["name"], e["name"])
            name_classes[nc] += 1
            if nc == "exact":
                name_ok += 1
            if nc in ("exact", "ws_nfkc"):
                name_norm_ok += 1
            else:
                dis[f"pair:name_{nc}"].append({"cdp": c["name"][:160], "obs": e["name"][:160], "obs_src": e["name_src"], "role": orole, "tag": e["tag"]})
            cw = c["locator"]["within"]
            if within_str(cw) == within_str(e["within"]):
                within_ok += 1
            else:
                within_mis[f"{within_str(cw)[:80]}  vs  {within_str(e['within'])[:80]}"] += 1
            if within_roles(cw) == within_roles(e["within"]):
                within_roles_ok += 1
            if c["locator"]["nth"] == e["nth"]:
                nth_ok += 1
            ckey = f"{c['context']}|{c['aria'] or 'clickable'}|{mask_text(c['name'])}|{c['locator']['nth']}"
            if ckey == e["key_src"]:
                key_ok += 1
        P = len(pairs)

        # spec heuristic matching: role-compatible + normalized name equality, tie-break bbox IoU
        cand_by = defaultdict(list)
        for i, e in enumerate(O):
            if e["vis"]["ax_included"]:
                cand_by[nname(e["name"])].append(i)
        h_used, h_match = set(), 0
        for c in celts:
            best, bi = None, -1.0
            for i in cand_by.get(nname(c["name"]), []):
                if i in h_used or not role_compat(c["aria"], O[i]["role"]):
                    continue
                s = iou(c.get("box"), O[i]["vbox"])
                if s > bi:
                    best, bi = i, s
            if best is not None:
                h_used.add(best)
                h_match += 1
        n_obs_ax = rec["stats"]["obs_elements_ax"]
        n_cdp = len(celts)

        # uniqueness / resolver replay (in-page resolver = same code the widget would run)
        ax_idx = [i for i, e in enumerate(O) if e["vis"]["ax_included"]]
        grp = Counter((e["role"], e["name_masked"], within_str(e["within"]), ">".join(e["frame_path"])) for e in (O[i] for i in ax_idx))
        unique_wo_nth = sum(1 for i in ax_idx if grp[(O[i]["role"], O[i]["name_masked"], within_str(O[i]["within"]), ">".join(O[i]["frame_path"]))] == 1)
        empty_name = sum(1 for i in ax_idx if not O[i]["name"])
        locs = [{"role": O[i]["role"], "name": O[i]["name"] or None, "name_match": "masked", "within": O[i]["within"],
                 "nth": O[i]["nth"], "frame_path": O[i]["frame_path"]} for i in ax_idx]
        dbg('before resolveAll')
        res = await page.evaluate("(locs) => globalThis.axisObserve.resolveAll(locs)", locs)
        # observer indices are re-computed in a fresh run; compare by key_src of the resolved element
        fresh = await page.evaluate(SRC, {})
        fresh_keys = [e["key_src"] for e in fresh["elements"]]
        resolved_same = sum(1 for i, r in zip(ax_idx, res) if r["index"] is not None and r["index"] < len(fresh_keys)
                            and fresh_keys[r["index"]] == O[i]["key_src"])
        via = Counter(r["via"] for r in res)
        dbg('resolve done')
        # Playwright get_by_role exact-name count vs observer count (independent in-page role/name engine, top frame only)
        pw_ok = pw_n = 0
        pw_mis = []
        samp = [i for i in ax_idx if O[i]["role"] and O[i]["name"] and not O[i]["frame_path"]]
        step = max(1, len(samp) // pw_sample) if samp else 1
        for i in samp[::step][:pw_sample]:
            e = O[i]
            mine = sum(1 for j in ax_idx if O[j]["role"] == e["role"] and O[j]["name"] == e["name"] and not O[j]["frame_path"])
            try:
                theirs = await page.get_by_role(e["role"], name=e["name"], exact=True).count()
            except Exception as ex:
                theirs = f"err:{str(ex)[:60]}"
            pw_n += 1
            if theirs == mine:
                pw_ok += 1
            else:
                pw_mis.append({"role": e["role"], "name": e["name"][:80], "observer_count": mine, "playwright_count": theirs})
        dbg('pw done')
        await cdp.detach()

        rec["metrics"] = {
            "n_cdp": n_cdp, "n_obs_ax": n_obs_ax, "n_obs_all": len(O),
            "identity_matched": P, "identity_recall": _r(P, n_cdp), "identity_precision": _r(P - obs_hidden_matched, n_obs_ax),
            "identity_matched_but_obs_hidden": obs_hidden_matched,
            "heuristic_matched": h_match, "heuristic_recall": _r(h_match, n_cdp), "heuristic_precision": _r(h_match, n_obs_ax),
            "role_agree": _r(role_ok, P), "name_exact": _r(name_ok, P), "name_norm": _r(name_norm_ok, P),
            "name_classes": dict(name_classes), "within_agree": _r(within_ok, P), "within_roles_agree": _r(within_roles_ok, P),
            "nth_agree": _r(nth_ok, P), "key_agree_schema_formula": _r(key_ok, P),
            "cdp_chromium_role_differs_from_aria": sum(1 for c in celts if c["role"] != (c["aria"] or "clickable")),
            "unique_without_nth": _r(unique_wo_nth, len(ax_idx)), "empty_name": empty_name,
            "resolver_same_element": _r(resolved_same, len(ax_idx)), "resolver_via": dict(via),
            "playwright_role_count_agree": _r(pw_ok, pw_n), "playwright_checked": pw_n,
        }
        rec["role_mismatch_types"] = dict(role_mis.most_common(20))
        rec["within_mismatch_types"] = dict(within_mis.most_common(15))
        rec["disagreements"] = {k: {"count": len(v), "examples": v[:6]} for k, v in sorted(dis.items(), key=lambda kv: -len(kv[1]))}
        rec["playwright_mismatch_examples"] = pw_mis[:8]
        rec["observer_page"] = {k: obsd[k] for k in ("ui", "signature", "counts", "blind_spots", "timing_ms", "title")}
        if "integrity" in obsd:      # rev2 observer
            rec["observer_page"]["integrity"] = obsd["integrity"]
        rec["cdp_page"] = {"ui": norm["ui"], "content_hash": norm["content_hash"], "title": norm["title"]}
        # files
        (RES / "raw").mkdir(parents=True, exist_ok=True)
        with gzip.open(RES / "raw" / f"{t['id']}.ax.json.gz", "wt", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        for c in celts:
            c.pop("aria", None)
        out = {**rec, "observer": obsd, "cdp_elements": celts}
        for e in out["observer"]["elements"]:
            e.pop("vbox", None)
        (RES / f"{t['id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return rec, norm, obsd, page
    except Exception as e:
        import traceback
        rec["error"] = f"{type(e).__name__}: {e}"[:400]
        rec["traceback"] = traceback.format_exc()[-1500:]
        return rec, None, None, page


def _origin(u):
    p = urlparse(u)
    return f"{p.scheme}://{p.netloc}" if p.scheme in ("http", "https") else ""


def _r(a, b):
    return round(a / b, 4) if b else None


def jaccard(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 4) if a | b else 1.0


# ───────────────────────── main ─────────────────────────
async def main(args):
    RES.mkdir(parents=True, exist_ok=True)
    ui_pages.generate(FIX / "axis_ui")
    fsrv, fx = serve_dir(FIX)
    ssrv, shop = shop_site.serve()
    targets = local_targets(fx, shop)
    if not args.local_only:
        targets += EXTERNAL
    if args.only:
        keep = set(args.only.split(","))
        targets = [t for t in targets if t["id"] in keep]
    summary, norms, obss = [], {}, {}
    ext_loads, last_ext = 0, 0.0
    discovered = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await new_context(browser, block=True)
        for t in targets:
            if t["url"].startswith("DISCOVER:"):
                k = t["url"].split(":", 1)[1]
                if k not in discovered:
                    summary.append({"id": t["id"], "url": t["url"], "group": t["group"], "error": "discovery failed (no link found)"})
                    continue
                t = {**t, "url": discovered[k]}
            ext = not urlparse(t["url"]).hostname in ("127.0.0.1", "localhost")
            if ext:
                if ext_loads >= 30:
                    summary.append({"id": t["id"], "error": "skipped: external load budget (30) reached"})
                    continue
                wait = 1.5 - (time.time() - last_ext)
                if wait > 0:
                    await asyncio.sleep(wait)
                ext_loads += 1
                last_ext = time.time()
            print(f"[{t['id']}] {t['url']}", flush=True)
            rec, norm, obs, page = await analyze(ctx, t)
            if ext:
                last_ext = time.time()
            await page.close()
            if "error" in rec:
                print("   ERROR", rec["error"], flush=True)
            else:
                m = rec["metrics"]
                print(f"   cdp={m['n_cdp']} obs_ax={m['n_obs_ax']} idR={m['identity_recall']} idP={m['identity_precision']} "
                      f"role={m['role_agree']} name={m['name_exact']}/{m['name_norm']} within={m['within_agree']} "
                      f"cdp={rec['timing_ms']['cdp_capture']}ms obs={rec['timing_ms']['observer_inpage']['total']}ms", flush=True)
                norms[t["id"]], obss[t["id"]] = norm, obs
                if t["id"] == "sauce_home":
                    hrefs = [e.get("href", "") for e in obs["elements"] if e.get("href")]
                    colls = [h for h in hrefs if re.search(r"/collections/(?!all\b)[\w-]+/?$", urlparse(h).path)]
                    if colls:
                        discovered["collection"] = colls[0]
                if t["id"] == "sauce_coll_all":
                    prods = []
                    for h in (e.get("href", "") for e in obs["elements"] if e.get("href")):
                        h0 = h.split("?")[0].split("#")[0]
                        if "/products/" in h0 and h0 not in prods:
                            prods.append(h0)
                    if prods:
                        discovered["product1"] = prods[0]
                    if len(prods) > 1:
                        discovered["product2"] = prods[1]
            summary.append(rec)
        await browser.close()
    fsrv.shutdown()
    ssrv.shutdown()

    # pairwise skeleton checks
    pair_rows = []
    for a, b, exp in PAIRS:
        if a not in obss or b not in obss:
            pair_rows.append({"a": a, "b": b, "expect": exp, "error": "missing run"})
            continue
        oa, ob = obss[a], obss[b]
        same_skel = oa["signature"]["skeleton_hash"] == ob["signature"]["skeleton_hash"]
        fj = jaccard(oa["signature"]["features"], ob["signature"]["features"])
        same_ui = oa["ui"] == ob["ui"]
        cs = compare_states(norms[a], norms[b])
        parts_a, parts_b = oa["signature"]["parts"], ob["signature"]["parts"]
        diff_parts = sorted(k for k in set(parts_a) | set(parts_b) if parts_a.get(k) != parts_b.get(k))
        obs_verdict_equal = same_skel and same_ui
        pair_rows.append({
            "a": a, "b": b, "expect": exp,
            "obs_skeleton_equal": same_skel, "obs_feature_jaccard": fj, "obs_ui_equal": same_ui,
            "obs_ok": (obs_verdict_equal if exp == "equal" else not obs_verdict_equal),
            "obs_skeleton_ok": (same_skel if exp == "equal" else not same_skel),
            "diff_parts": diff_parts[:8],
            "ui_a": oa["ui"], "ui_b": ob["ui"],
            "cdp_compare_states": cs.get("verdict"), "cdp_by": cs.get("by"),
            "cdp_content_hash_equal": norms[a]["content_hash"] == norms[b]["content_hash"],
            "cdp_ok": (cs.get("verdict") == "same") if exp == "equal" else (cs.get("verdict") == "different"),
        })
    (RES / "summary.json").write_text(json.dumps({"external_page_loads": ext_loads, "pages": summary, "pairs": pair_rows,
                                                  "discovered": discovered}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"external page loads: {ext_loads}")
    for r in pair_rows:
        print("PAIR", r.get("a"), r.get("b"), r.get("expect"), "obs_ok=", r.get("obs_ok"), "skel_eq=", r.get("obs_skeleton_equal"),
              "fj=", r.get("obs_feature_jaccard"), "cdp=", r.get("cdp_compare_states"), r.get("error", ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-only", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="results", help="results directory (relative to this file)")
    a = ap.parse_args()
    RES = HERE / a.out
    asyncio.run(main(a))
