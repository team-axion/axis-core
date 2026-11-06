"""정답 그래프 자체 검사: 정답 JSON을 실제 픽스처에서 걸어 본다(지도는 안 씀). 손으로 적은 정답의 실수를 잡는 용도.

    python -m eval.graphgold.check --site mini-admin [--out results/graph-accuracy/goldcheck/mini-admin.json]

상태마다: 첫 예시 URL을 열고(제자리 상태면 정답의 제자리 전이를 따라 열고) 관측기 ui가 정답 ui와 같은지.
전이마다: 출발 상태로 가서 (role, 이름 정규식, region) 요소를 찾고
  - 되돌릴 수 없음 → 누르지 않고 요소가 있는지만(빌더 Browser가 non-GET은 어차피 막음)
  - OFFSITE → href가 다른 출처인지 / newtab → href가 도착 상태 URL 정규식에 맞는지(안 누름)
  - COMBO → 건너뜀
  - 나머지 → 누르고(hover면 올리고, submit이면 같은 폼 글칸에 'test') 도착 (URL, ui)가 정답 dst와 맞는지.
결과: ok / dst_mismatch(관측한 URL·ui·맞는 정답 상태) / missing(요소 없음) / unreachable_src.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections import Counter, deque
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.graphgold.dsl import COMBO, OFFSITE  # noqa: E402
from eval.graphgold.make import gold_path  # noqa: E402

FILL_JS = """(i) => { const b = (globalThis.__axisObsNodes || [])[i]; const f = b && (b.form || b.closest('form'));
  if (!f) return 0; let n = 0;
  for (const x of f.querySelectorAll('input:not([type]),input[type=text],input[type=search]')) {
    if (!x.value) { x.value = 'test'; n++; } }
  return n; }"""


def fixture_module(site: str):
    from tests.fixtures import mini_admin, mini_admin_ko, riverside_lib, saesol_gov, shop_site
    return {"mini-admin": mini_admin, "mini-admin-ko": mini_admin_ko, "shop-site": shop_site,
            "saesol-gov": saesol_gov, "riverside-lib": riverside_lib}[site]


def norm_ui(ui: dict) -> tuple:
    from axis.build._paths import models as M
    return tuple(tuple(sorted(M.mask_text(x) for x in ui.get(k, []))) for k in ("overlays", "expanded", "selected"))


def path_query(url: str) -> str:
    p = urlparse(url)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def states_for(gold: dict, pq: str, ui: dict) -> list[str]:
    """(URL 경로+쿼리, 관측 ui)에 맞는 정답 상태들."""
    k = norm_ui(ui)
    return [s["id"] for s in gold["states"] if re.fullmatch(s["url"], pq) and norm_ui(s["ui"]) == k]


def find_el(obs: dict, t: dict) -> dict | None:
    for e in obs["elements"]:
        if not (e.get("vis") or {}).get("ax_included") or not (e.get("vis") or {}).get("visible"):
            continue
        if (e.get("role") or "clickable") != t["role"] or not re.fullmatch(t["name"], e.get("name") or ""):
            continue
        if t.get("region") and not re.search(t["region"], e.get("region") or ""):
            continue
        return e
    return None


def open_paths(gold: dict) -> dict[str, list[dict]]:
    """제자리 상태마다 그 페이지 상태(base 사슬의 뿌리)에서 nav 아닌 정답 전이로 가는 가장 짧은 길."""
    st = {s["id"]: s for s in gold["states"]}
    out_t: dict[str, list[dict]] = {}
    for t in gold["transitions"]:
        out_t.setdefault(t["src"], []).append(t)
    paths = {}
    for sid, s in st.items():
        root = sid
        while st[root]["base"]:
            root = st[root]["base"]
        q, seen = deque([(root, [])]), {root}
        while q:
            cur, path = q.popleft()
            if cur == sid:
                paths[sid] = path
                break
            for t in out_t.get(cur, []):
                if not t["nav"] and not t["irreversible"] and t["dst"] in st and t["dst"] not in seen:
                    seen.add(t["dst"])
                    q.append((t["dst"], path + [t]))
    return paths


async def run(site: str, gold: dict, log=print) -> dict:
    from playwright.async_api import async_playwright

    from axis.build.browser import NODE_JS, Browser
    srv, origin = fixture_module(site).serve()
    st = {s["id"]: s for s in gold["states"]}
    paths = open_paths(gold)
    rows = []

    async def reach(sid: str) -> tuple[bool, str]:
        s = st[sid]
        while s["base"]:
            s = st[s["base"]]
        await br.goto(origin + s["examples"][0], 300, 4000)
        for t in paths.get(sid, []):
            obs, _ = await br.observe()
            e = find_el(obs, t)
            if e is None:
                return False, f"open path: {t['role']} {t['name']} missing"
            h = await br.page.evaluate_handle(NODE_JS, e["i"])
            await (h.as_element().hover() if t["kind"] == "hover" else h.as_element().click(timeout=5000))
            await br.settle(300, 4000)
        obs, _ = await br.observe()
        got = states_for(gold, path_query(br.page.url), obs["ui"])
        return sid in got, f"at {path_query(br.page.url)} ui={obs['ui']} -> {got}"

    async with async_playwright() as pw:
        br = await Browser(pw).start()
        br.origin = origin
        try:
            for sid in sorted(st):
                if sid not in paths:
                    rows.append({"what": "state", "id": sid, "result": "no_open_path"})
                    continue
                ok, why = await reach(sid)
                rows.append({"what": "state", "id": sid, "result": "ok" if ok else "ui_mismatch", "why": why})
            for t in gold["transitions"]:
                if t["dst"] == COMBO:
                    continue
                r = {"what": "transition", "id": t["tid"], "role": t["role"], "name": t["name"], "dst": t["dst"]}
                rows.append(r)
                if t["src"] not in paths:
                    r["result"] = "unreachable_src"
                    continue
                ok, why = await reach(t["src"])
                if not ok:
                    r.update(result="unreachable_src", why=why)
                    continue
                obs, _ = await br.observe()
                e = find_el(obs, t)
                if e is None:
                    r["result"] = "missing"
                    continue
                href = e.get("href") or ""
                if t["irreversible"]:
                    r["result"] = "ok_exists"
                    continue
                if t["dst"] == OFFSITE:
                    r["result"] = "ok" if href and not href.startswith(origin) else "dst_mismatch"
                    r["why"] = href
                    continue
                if t["newtab"]:
                    r["result"] = "ok" if href.startswith(origin) and re.fullmatch(st[t["dst"]]["url"], path_query(href)) \
                        else "dst_mismatch"
                    r["why"] = href
                    continue
                h = (await br.page.evaluate_handle(NODE_JS, e["i"])).as_element()
                try:
                    if t["kind"] == "submit":
                        await br.page.evaluate(FILL_JS, e["i"])
                    await (h.hover(timeout=5000) if t["kind"] == "hover" else h.click(timeout=5000))
                except Exception as ex:  # noqa: BLE001
                    r.update(result="click_failed", why=type(ex).__name__)
                    continue
                await br.settle(300, 4000)
                obs, _ = await br.observe()
                pq = path_query(br.page.url)
                got = states_for(gold, pq, obs["ui"])
                r["result"] = "ok" if t["dst"] in got else "dst_mismatch"
                if r["result"] != "ok":
                    r["why"] = f"at {pq} ui={obs['ui']} -> {got}"
        finally:
            await br.close()
            srv.shutdown()
    c = Counter(r["result"] for r in rows)
    log(f"{site}: {dict(c)}")
    for r in rows:
        if r["result"] not in ("ok", "ok_exists"):
            log("  ", r)
    return {"site": site, "gold_version": gold["gold_version"], "counts": dict(c), "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--site", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    gold = json.loads(gold_path(a.site).read_text(encoding="utf-8"))
    res = asyncio.run(run(a.site, gold))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    bad = sum(v for k, v in res["counts"].items() if k not in ("ok", "ok_exists"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
