"""rev2: volatile feed test (local fixture only, no external loads).

Loads fixtures/volatile_feed.html N=5 times (fresh navigation each time, Math.random feed) and checks:
  (i)   naive keys of feed items differ across loads, chrome keys don't
  (ii)  stability filter (axisObserve.stability, JS == Python port) keeps only stable elements as concrete and marks
        the feed region volatile
  (iii) skeleton_hash may differ, but region parts outside the volatile region are equal across loads
  (iv)  where_am_i-style comparison ignoring the volatile region -> 'same'; without ignoring -> the feed part differs,
        and the feature Jaccard is reported as measured (it only drops when the feed's role structure changes, see
        ?mixed=1). Cross-checked with midterm/schema/models.py compare_signatures in the schema venv, if present.
Also: ?samename=1 variant (identical 'Save' button per item) to measure the nth artifact, and
      ?mixed=1 variant (card types vary per load) for the Jaccard drop.

Run: python test_volatile.py  -> results/rev2_volatile/volatile_test.json
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import itertools
import json
import subprocess
import sys
import threading
from pathlib import Path

from playwright.async_api import async_playwright

from stability import compare_sig, observe_loads, stability_js, stability_py

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "rev2_volatile"
SCHEMA = Path(__file__).resolve().parents[1] / "schema"
SCHEMA_PY = Path(sys.executable)
FEED = "main>region:Recommended for you"
N = 5


class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def jac(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 4) if (a or b) else 1.0


def keys_in(s, pred):
    return sorted(e["key_src"] for e in s["elements"] if e["vis"]["ax_included"] and pred(e.get("region") or "page"))


def lower_somewhere(no_ignore, ignore):
    return all(w[2] <= c[2] for w, c in zip(no_ignore, ignore)) and any(w[2] < c[2] for w, c in zip(no_ignore, ignore))


def same_up_to_ratio(js, py):
    """JS toFixed(4) vs Python round(.,4) may differ in the last digit; everything else must be identical."""
    a, b = json.loads(json.dumps(js)), json.loads(json.dumps(py))
    for r1, r2 in zip(a["regions"], b["regions"]):
        if abs(r1.pop("ratio") - r2.pop("ratio")) > 1e-4:
            return False
    return a == b


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(HERE / "fixtures")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    res: dict = {"loads": N, "fixture": "fixtures/volatile_feed.html"}
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1280, "height": 900})
        page = await ctx.new_page()
        snaps, waits = await observe_loads(page, f"{base}/volatile_feed.html", N)
        res["wait_for_quiet"] = waits
        # (i) naive keys
        feed_keys = [keys_in(s, lambda r: r == FEED) for s in snaps]
        chrome_keys = [keys_in(s, lambda r: r != FEED) for s in snaps]
        pairs = list(itertools.combinations(range(N), 2))
        res["i_naive_keys"] = {
            "feed_items_per_load": [sum(1 for k in ks if "|link|" in k and "See all" not in k) for ks in feed_keys],
            "feed_key_jaccard_pairs": [jac(feed_keys[x], feed_keys[y]) for x, y in pairs],
            "chrome_key_jaccard_pairs": [jac(chrome_keys[x], chrome_keys[y]) for x, y in pairs],
            "feed_keys_all_loads_equal": all(k == feed_keys[0] for k in feed_keys),
            "example_feed_keys_load0": feed_keys[0][:4],
        }
        # (ii) stability, JS reference vs Python port
        sj = await stability_js(page, snaps)
        sp = stability_py(snaps)
        concrete = [e for e in sj["elements"] if e["decision"] == "concrete"]
        res["ii_stability"] = {
            "js_equals_python": same_up_to_ratio(sj, sp),
            "elements_distinct": len(sj["elements"]),
            "decisions": {d: sum(e["decision"] == d for e in sj["elements"]) for d in ("concrete", "collapse", "drop")},
            "concrete_key_src": sorted(e["key_src"] for e in concrete),
            "concrete_in_feed": sorted(e["key_src"] for e in concrete if e["region"] == FEED),
            "regions": sj["regions"],
            "volatile_regions": sj["volatile_regions"],
        }
        # (iii) skeleton / parts
        parts = [s["signature"]["parts"] for s in snaps]
        non_feed_equal = all({k: v for k, v in pp.items() if k != FEED} == {k: v for k, v in parts[0].items() if k != FEED}
                             for pp in parts)
        res["iii_signature"] = {
            "skeleton_hash_distinct": len({s["signature"]["skeleton_hash"] for s in snaps}),
            "feed_part_distinct": len({pp.get(FEED) for pp in parts}),
            "parts_outside_volatile_equal_all_loads": non_feed_equal,
            "part_keys": sorted(parts[0]),
        }
        # (iv) where_am_i-style
        vol = sj["volatile_regions"]
        with_v = [compare_sig(snaps[0]["signature"], snaps[k]["signature"], vol) for k in range(1, N)]
        without_v = [compare_sig(snaps[0]["signature"], snaps[k]["signature"], ()) for k in range(1, N)]
        res["iv_where_am_i"] = {
            "ignore_volatile": [(c["verdict"], c["by"], c["score"]) for c in with_v],
            "no_ignore": [(c["verdict"], c["by"], c["score"], c["differing_parts"]) for c in without_v],
        }
        # samename variant: identical 'Save' button per item
        snaps2, _ = await observe_loads(page, f"{base}/volatile_feed.html?samename=1", N)
        s2 = await stability_js(page, snaps2)
        save = [e for e in s2["elements"] if "|button|Save|" in e["key_src"]]
        res["samename_variant"] = {
            "save_keys": [(e["key_src"].rsplit("|", 1)[1], e["seen"], e["decision"]) for e in save],
            "items_per_load": [sum(1 for e in s["elements"] if "|button|Save|" in e["key_src"]) for s in snaps2],
            "volatile_regions": s2["volatile_regions"],
        }
        # mixed variant: card types vary per load -> role structure of the feed changes
        snaps3, _ = await observe_loads(page, f"{base}/volatile_feed.html?mixed=1", N)
        s3 = await stability_js(page, snaps3)
        v3 = s3["volatile_regions"]
        res["mixed_variant"] = {
            "volatile_regions": v3,
            "skeleton_hash_distinct": len({s["signature"]["skeleton_hash"] for s in snaps3}),
            "ignore_volatile": [(c["verdict"], c["by"], c["score"]) for c in
                                (compare_sig(snaps3[0]["signature"], snaps3[k]["signature"], v3) for k in range(1, N))],
            "no_ignore": [(c["verdict"], c["by"], c["score"]) for c in
                          (compare_sig(snaps3[0]["signature"], snaps3[k]["signature"], ()) for k in range(1, N))],
            "concrete_in_feed": sorted(e["key_src"] for e in s3["elements"] if e["decision"] == "concrete" and e["region"] == FEED),
        }
        res["integrity_first_load"] = snaps[0]["integrity"]
        await b.close()
    srv.shutdown()
    (OUT / "snapshots.json").write_text(json.dumps({"volatile_regions": sj["volatile_regions"],
                                                    "signatures": [s["signature"] for s in snaps]}), encoding="utf-8")
    # cross-check with the schema implementation (pydantic lives in the schema venv, not here)
    if SCHEMA_PY.exists():
        code = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from models import Signature, compare_signatures
d = json.load(open(sys.argv[2]))
sigs = [Signature(**{k: s[k] for k in ("skeleton_hash", "features", "parts", "part_features")}) for s in d["signatures"]]
out = {"ignore": [], "no_ignore": []}
for s in sigs[1:]:
    a = compare_signatures(sigs[0], s, d["volatile_regions"]); b = compare_signatures(sigs[0], s, ())
    out["ignore"].append([a.verdict, a.by, a.score]); out["no_ignore"].append([b.verdict, b.by, b.score])
print(json.dumps(out))
"""
        r = subprocess.run([str(SCHEMA_PY), "-B", "-c", code, str(SCHEMA), str(OUT / "snapshots.json")],
                           capture_output=True, text=True)
        res["iv_models_compare_signatures"] = json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr[-500:]}
    checks = {
        "i_feed_keys_differ": not res["i_naive_keys"]["feed_keys_all_loads_equal"]
                              and min(res["i_naive_keys"]["chrome_key_jaccard_pairs"]) == 1.0,
        "ii_only_stable_concrete": res["ii_stability"]["js_equals_python"]
                                   and res["ii_stability"]["volatile_regions"] == [FEED]
                                   and res["ii_stability"]["concrete_in_feed"] == [
                                       "page>main>region:Recommended for you|link|See all recommendations|0"],
        "iii_parts_outside_equal": res["iii_signature"]["parts_outside_volatile_equal_all_loads"],
        "iv_same_when_ignored": all(c[0] == "same" for c in res["iv_where_am_i"]["ignore_volatile"])
                                and all(w[3] == [FEED] for w in res["iv_where_am_i"]["no_ignore"]),
        # random feed: per pair the no-ignore Jaccard is <= the ignore Jaccard; require at least one pair strictly lower
        "iv_jaccard_lower_without_ignore_base": lower_somewhere(res["iv_where_am_i"]["no_ignore"],
                                                                res["iv_where_am_i"]["ignore_volatile"]),
        "iv_jaccard_lower_without_ignore_mixed": lower_somewhere(res["mixed_variant"]["no_ignore"],
                                                                 res["mixed_variant"]["ignore_volatile"])
                                                 and all(c[0] == "same" for c in res["mixed_variant"]["ignore_volatile"]),
    }
    if "ignore" in res.get("iv_models_compare_signatures", {}):
        m = res["iv_models_compare_signatures"]
        checks["iv_models_agrees"] = ([x[:3] for x in m["ignore"]] == [list(c) for c in res["iv_where_am_i"]["ignore_volatile"]]
                                      and [x[2] for x in m["no_ignore"]] == [c[2] for c in res["iv_where_am_i"]["no_ignore"]])
    res["checks"] = checks
    (OUT / "volatile_test.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    show = {k: v for k, v in res.items() if k not in ("ii_stability",)}
    show["ii_stability"] = {k: v for k, v in res["ii_stability"].items() if k != "regions"}
    show["ii_regions"] = [(r["region"], r["elements"], r["unstable"], r["ratio"], r["volatile"], r["part_hash_variants"], r["slot"])
                          for r in res["ii_stability"]["regions"]]
    print(json.dumps(show, ensure_ascii=False, indent=1))
    print("CHECKS", checks)
    # the base-fixture Jaccard check is informational: measured result is reported, not forced
    hard = {k: v for k, v in checks.items() if k != "iv_jaccard_lower_without_ignore_base"}
    sys.exit(0 if all(hard.values()) else 1)


if __name__ == "__main__":
    asyncio.run(main())
