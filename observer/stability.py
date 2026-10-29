"""Builder-side helpers for volatile content (rev2, 2026-10-29).

The rule itself lives in observer.js (`axisObserve.stability`) so builder and widget share one implementation.
This module is the Python side:
  - wait_for_quiet(page, quiet_ms=500, max_ms=5000): wait until no DOM mutation for quiet_ms (network idle first)
  - observe_loads(page, url, n): load the same URL n times, observer snapshot after each load
  - stability_js(page, snaps): run axisObserve.stability on the snapshots inside the page (reference implementation)
  - stability_py(snaps): pure-Python port of the same rule (offline use, and a cross-check of the JS)
  - compare_sig(a, b, ignore): where_am_i-style signature comparison on observer dicts, ignoring volatile regions
    (same logic as midterm/schema/models.py compare_signatures; this dir's venv has no pydantic)

Builder rule (schema.md §2.2 rev2): element (frame_path + key_src) seen in seen/loads >= threshold loads -> concrete
Action; otherwise collapsed into ONE collection_item Action per region (if the region has >= 2 unstable elements of the
slot role) or dropped; region volatile when unstable/elements > volatile_ratio.
"""
from __future__ import annotations

import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "observer.js").read_text(encoding="utf-8")
TAU_SAME, TAU_UNCERTAIN = 0.85, 0.60          # = models.py / AXIS locate.STATE_CONFIG

QUIET_JS = """([quietMs, maxMs]) => new Promise((resolve) => {
  const t0 = performance.now();
  let last = performance.now(), n = 0;
  const mo = new MutationObserver((recs) => { n += recs.length; last = performance.now(); });
  mo.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  const tick = () => {
    const now = performance.now();
    if (now - last >= quietMs || now - t0 >= maxMs) {
      mo.disconnect();
      resolve({ waited_ms: Math.round(now - t0), mutations: n, timed_out: now - last < quietMs });
    } else setTimeout(tick, 50);
  };
  setTimeout(tick, 50);
})"""


async def wait_for_quiet(page, quiet_ms: int = 500, max_ms: int = 5000, network_idle_ms: int = 3000) -> dict:
    """Wait-for-stability before a snapshot: network idle (best effort, capped), then no DOM mutation for quiet_ms,
    capped at max_ms. Returns {waited_ms, mutations, timed_out, network_idle}. NOT measured on dynamic sites yet."""
    net = True
    try:
        await page.wait_for_load_state("networkidle", timeout=network_idle_ms)
    except Exception:  # noqa: BLE001 - long-polling pages never reach networkidle; the cap is the point
        net = False
    r = await page.evaluate(QUIET_JS, [quiet_ms, max_ms])
    r["network_idle"] = net
    return r


async def observe_loads(page, url: str, n: int = 5, opts: dict | None = None, quiet_ms: int = 500,
                        max_ms: int = 5000) -> tuple[list[dict], list[dict]]:
    """Load url n times (fresh navigation each time), wait for quiet, snapshot with observer.js."""
    snaps, waits = [], []
    for _ in range(n):
        await page.goto(url)
        waits.append(await wait_for_quiet(page, quiet_ms, max_ms))
        snaps.append(await page.evaluate(SRC, opts or {}))
    return snaps, waits


async def stability_js(page, snaps: list[dict], threshold: float = 0.8, volatile_ratio: float = 0.5) -> dict:
    return await page.evaluate("([s, o]) => (" + SRC + ").stability(s, o)",
                               [snaps, {"threshold": threshold, "volatileRatio": volatile_ratio}])


def stability_py(snaps: list[dict], threshold: float = 0.8, volatile_ratio: float = 0.5) -> dict:
    """Port of observer.js stability(). Same output shape."""
    loads, by_key, order = len(snaps), {}, []
    for s in snaps:
        once = set()
        for e in s["elements"]:
            if not e["vis"]["ax_included"]:
                continue
            k = ">".join(e["frame_path"]) + "#" + e["key_src"]
            if k in once:
                continue
            once.add(k)
            if k not in by_key:
                by_key[k] = {"key_src": e["key_src"], "frame_path": e["frame_path"], "region": e.get("region") or "page",
                             "role": e.get("role"), "name_masked": e["name_masked"], "seen": 0, "loads": loads}
                order.append(k)
            by_key[k]["seen"] += 1
    regions: dict[str, dict] = {}
    for k in order:
        e = by_key[k]
        e["stable"] = e["seen"] / loads >= threshold
        r = regions.setdefault(e["region"], {"region": e["region"], "elements": 0, "unstable": 0, "roles": {}})
        r["elements"] += 1
        if not e["stable"]:
            r["unstable"] += 1
            ro = e["role"] or "clickable"
            r["roles"][ro] = r["roles"].get(ro, 0) + 1
    for k, r in regions.items():
        r["ratio"] = math.floor(r["unstable"] / r["elements"] * 10000 + 0.5) / 10000   # half-up like JS toFixed(4)
        r["volatile"] = r["ratio"] > volatile_ratio
        r["part_hash_variants"] = len({(s["signature"].get("parts") or {}).get(k) or "-" for s in snaps})
        best = None
        for ro in sorted(r["roles"]):
            if best is None or r["roles"][ro] > r["roles"][best] or (r["roles"][ro] == r["roles"][best] and ro == "link"):
                best = ro
        r["slot"] = ({"role": None if best == "clickable" else best, "members": r["roles"][best]}
                     if best and r["roles"][best] >= 2 else None)
        del r["roles"]
    els = []
    for k in order:
        e, r = by_key[k], regions[by_key[k]["region"]]
        e["decision"] = "concrete" if e["stable"] else (
            "collapse" if r["slot"] and e["role"] == r["slot"]["role"] else "drop")
        els.append(e)
    regs = [regions[k] for k in sorted(regions)]
    return {"loads": loads, "threshold": threshold, "volatile_ratio": volatile_ratio, "elements": els, "regions": regs,
            "volatile_regions": [r["region"] for r in regs if r["volatile"]]}


def region_in(region: str | None, regions) -> bool:
    return bool(region) and any(region == v or region.startswith(v + ">") for v in regions)


def features_without(sig: dict, ignore=(), use_parts: bool = True) -> set[str]:
    pf = sig.get("part_features") or {}
    if not pf or not use_parts:
        return set(sig.get("features") or [])
    return {f for k, fs in pf.items() if not region_in(k, ignore) for f in fs}


def compare_sig(a: dict, b: dict, ignore=()) -> dict:
    """observer signature dicts -> {verdict, score, by, differing_parts, ignored}. Mirrors models.compare_signatures."""
    ignore = list(ignore)
    both = bool(a.get("part_features")) and bool(b.get("part_features"))   # one side old -> whole features on both
    fa, fb = features_without(a, ignore, both), features_without(b, ignore, both)
    j = round(len(fa & fb) / len(fa | fb), 4) if (fa or fb) else 1.0
    if not ignore and a["skeleton_hash"] == b["skeleton_hash"]:
        return {"verdict": "same", "score": j, "by": "skeleton", "differing_parts": [], "ignored": []}
    pa, pb = a.get("parts") or {}, b.get("parts") or {}
    diff, ign = [], []
    if pa and pb:
        keys = sorted(k for k in set(pa) | set(pb) if not region_in(k, ignore))
        diff = [k for k in keys if pa.get(k) != pb.get(k)]
        ign = sorted(k for k in set(pa) | set(pb) if region_in(k, ignore))
        if keys and not diff:
            return {"verdict": "same", "score": j, "by": "parts", "differing_parts": [], "ignored": ign}
    v = "same" if j >= TAU_SAME else "uncertain" if j >= TAU_UNCERTAIN else "different"
    return {"verdict": v, "score": j, "by": "jaccard", "differing_parts": diff, "ignored": ign}
