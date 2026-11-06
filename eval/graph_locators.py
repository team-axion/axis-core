"""locator 유효성: 지도 행동의 locator가 replay에서 '맞는 요소'로 풀리는가 (eval/graph_accuracy.py --locators).

행동마다 새로 entry를 열고 → models.plan()으로 출발 상태까지 걸어간 뒤(axis.build.replay.Replayer 그대로) → 그 행동의
locator를 관측기 resolve로 풀기만 하고 누르지 않는다. 풀린 요소의 (role, 이름)이 그 행동에 맞춘 정답 전이의 (role, 이름 정규식)에
맞으면 valid. 슬롯은 0번째 후보가 정답 collection 이름에 맞으면 valid.
결과: valid / wrong_element / miss / src_unreachable. 정답 전이에 못 맞춘 행동은 판정할 수 없어서 뺀다.
"""
from __future__ import annotations

import asyncio
import random
import re
from collections import Counter

from axis.build._paths import models as M


async def _run(m, site: str, sample: int, seed: int, log) -> list[dict]:
    from playwright.async_api import async_playwright

    from axis.build.browser import Browser
    from axis.build.replay import Replayer
    from axis.build.templates import origin_of
    from eval.graphgold.check import fixture_module

    gv = m.gv
    cands = [a for a in gv.action_list if m.act.get(a.action_id) and a.locator is not None]
    cands.sort(key=lambda a: a.action_id)
    if sample and len(cands) > sample:
        cands = random.Random(seed).sample(cands, sample)
    entry = next(s for s in gv.state_list if s.entry)
    srv, origin = fixture_module(site).serve()
    rows = []
    async with async_playwright() as pw:
        br = await Browser(pw).start()
        br.origin = origin_of(origin)
        rp = Replayer(br, gv, origin, 300, 4000, 0)
        rp.G = M.to_networkx(gv)
        try:
            for a in cands:
                t = m.act[a.action_id]
                row = {"action_id": a.action_id, "gold": t["tid"], "name": a.locator.name,
                       "slot": a.locator.name_match == "slot"}
                rows.append(row)
                why = await reach(rp, a.src_state, entry)
                if why:
                    row.update(result="src_unreachable", why=why)
                    continue
                h, r = await br.handle(a.locator.model_dump(mode="json", exclude_none=True), 0)
                if h is None:
                    row.update(result="miss", why=r.get("via"))
                    continue
                el = r.get("el") or {}
                row["resolved"] = [el.get("role"), el.get("name")]
                ok = (el.get("role") or "clickable") == t["role"] and re.fullmatch(t["name"], el.get("name") or "")
                row["result"] = "valid" if ok else "wrong_element"
        finally:
            await br.close()
            srv.shutdown()
    log(f"locators: {dict(Counter(r['result'] for r in rows))}")
    return rows


async def reach(rp, sid: str, entry) -> str | None:
    """entry에서 sid까지 지도 경로대로 걸어감. 실패 사유 또는 None."""
    br, gv = rp.br, rp.gv
    br.t.reset()
    await br.goto(rp.base + (entry.sample_urls[0] if entry.sample_urls else "/"), rp.quiet_ms, rp.max_ms)
    if sid == entry.state_id:
        return None
    plans = M.plan(gv, rp.G, entry.state_id, goal_state=sid)
    if not plans:
        return "no path from entry"
    for aid in plans[0].action_ids:
        err = await rp.act(gv.actions[aid])
        if err:
            return f"path step {aid}: {err}"
        step = gv.actions[aid]
        if step.dst_state:
            ok, why = await rp.matches(step.dst_state)
            if not ok:
                return f"path step {aid} arrived elsewhere: {why}"
    return None


def locator_validity(m, site: str, sample: int = 0, seed: int = 0, boot: int = 1000, log=print) -> dict:
    from eval.graph_accuracy import rate
    rows = asyncio.run(_run(m, site, sample, seed, log))
    judged = [r for r in rows if r["result"] != "src_unreachable"]
    return {"checked": len(rows), "results": dict(Counter(r["result"] for r in rows)),
            "valid": rate([int(r["result"] == "valid") for r in judged], boot),
            "valid_slot": rate([int(r["result"] == "valid") for r in judged if r["slot"]], boot),
            "bad": [r for r in rows if r["result"] not in ("valid",)][:40]}
