"""지도 정확도: 행동 표본을 entry 상태에서부터 실제로 다시 실행해 본다 (edge replay + state revisit).

    python -m axis.build.replay <version_dir> --site-url <url> --sample N [--seed S]

표본: dst가 알려진 행동 중 위험(yes)이 아닌 것을 (kind, 실행/추론, 슬롯/구체) 층으로 나눠 돌아가며 뽑는다.
행동 하나 = 새로 entry 열기 → models.plan()으로 출발 상태까지 경로(requires 펼침 포함) → 각 단계 실행·도착 확인
→ 그 행동 실행 → 도착 상태가 dst와 같은가(url_template + ui_key + 시그니처가 different가 아님, volatile 영역 제외).
locator는 관측기 resolve(슬롯이면 같은 후보에서 0번째)로 찾는다. get_by_role 안 씀.
결과: validation/<run_id>-edge.json(edge_replay), <run_id>-revisit.json(state_revisit), <run_id>.details.jsonl(사유).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

from ._paths import models
from .browser import Browser
from .risk import RiskRules
from .templates import origin_of, path_query

M = models


def stratified(actions: list, n: int, seed: int) -> list:
    rng = random.Random(seed)
    strata: dict = {}
    for a in sorted(actions, key=lambda a: a.action_id):
        k = (a.kind, "observed" if a.observed_n else "inferred",
             "slot" if a.param_slot and a.param_slot.source == "collection_item" else "concrete")
        strata.setdefault(k, []).append(a)
    for v in strata.values():
        rng.shuffle(v)
    out, keys = [], sorted(strata)
    while len(out) < n and any(strata[k] for k in keys):
        for k in keys:
            if strata[k] and len(out) < n:
                out.append(strata[k].pop())
    return out


class Replayer:
    def __init__(self, br: Browser, gv, site_url: str, quiet_ms: int, max_ms: int, delay_ms: int):
        self.br, self.gv, self.base = br, gv, site_url.rstrip("/")
        self.quiet_ms, self.max_ms, self.delay = quiet_ms, max_ms, delay_ms / 1000
        self.fixtures = gv.manifest.builder.config.get("slot_fixtures", {"query": "test"})
        bc = gv.manifest.builder.config
        self.rules = RiskRules(bc.get("block_regex") or [], bc.get("skip_regex") or [])
        self.revisit: dict[str, list[bool]] = {}

    async def matches(self, sid: str) -> tuple[bool, str]:
        s = self.gv.states[sid]
        obs, _ = await self.br.observe()
        pq = path_query(self.br.page.url)
        ui = M.UIState(overlays=obs["ui"]["overlays"], expanded=obs["ui"]["expanded"], selected=obs["ui"]["selected"])
        if not M.url_matches(pq, s.url_template):
            return False, f"url {pq} !~ {s.url_template}"
        if ui.key() not in (s.ui.key(), s.ui.key_without_hover()):     # rev3: 관측기는 'hover:' 항목을 안 냄
            return False, f"ui {ui.key()} != {s.ui.key()}"
        sig = obs["signature"]
        cmp = M.compare_signatures(s.signature, M.Signature(skeleton_hash=sig["skeleton_hash"], features=sig["features"],
                                                            parts=sig.get("parts") or {}, part_features=sig.get("part_features") or {}),
                                   s.volatile_regions)
        if cmp.verdict == "different":
            return False, f"signature different (jaccard {cmp.score}, parts {cmp.differing_parts[:3]})"
        return True, cmp.verdict

    async def act(self, a) -> str | None:
        """행동 하나 실행. 실패 사유 또는 None."""
        loc = a.locator.model_dump(mode="json", exclude_none=True)
        h, r = await self.br.handle(loc, 0)
        if h is None:
            return f"locator miss ({r.get('via')}, {r.get('candidates')} candidates)"
        el = r.get("el") or {}
        hit = self.rules.match(el.get("name"), el.get("href")) or self.rules.skipped(el.get("name"))
        if hit:   # 슬롯이 위험(또는 --skip-regex) 요소로 해석되면 누르지 않음
            return f"refused: resolved element matches risk pattern ({hit[:80]})"
        await asyncio.sleep(self.delay)
        try:
            if a.kind == "type":
                await h.fill(self.fixtures.get(a.param_slot.name, "test"))
            elif a.kind == "select":
                opts = a.param_slot.options or []
                if a.locator.role in ("checkbox", "switch", "radio"):
                    await h.check(timeout=5000)
                elif opts:
                    await h.select_option(label=opts[0], timeout=5000)
            elif a.kind == "hover":
                await h.hover(timeout=5000)
            else:
                await h.click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            return f"{a.kind} failed: {type(e).__name__}"
        await self.br.settle(self.quiet_ms, self.max_ms)
        await self.br.close_strays()
        if self.br.t.nonget:
            return f"non-GET request fired ({self.br.t.nonget[0][0]}) - blocked"
        return None

    async def replay(self, a, entry) -> tuple[bool, str]:
        self.br.t.reset()
        await self.br.goto(self.base + (entry.sample_urls[0] if entry.sample_urls else "/"), self.quiet_ms, self.max_ms)
        ok, why = await self.matches(entry.state_id)
        self.revisit.setdefault(entry.state_id, []).append(ok)
        if not ok:
            return False, f"entry mismatch: {why}"
        steps = []
        if a.src_state != entry.state_id:
            plans = M.plan(self.gv, self.G, entry.state_id, goal_state=a.src_state)
            if not plans:
                return False, "no path from entry"
            steps = plans[0].action_ids
        for aid in steps + [r for r in a.requires if r not in steps] + [a.action_id]:   # 목표 행동의 requires도 펼침
            step = self.gv.actions[aid]
            err = await self.act(step)
            if err:
                return False, f"{'target' if aid == a.action_id else 'path step ' + aid}: {err}"
            if step.dst_state:
                ok, why = await self.matches(step.dst_state)
                self.revisit.setdefault(step.dst_state, []).append(ok)
                if not ok:
                    return False, f"{'target' if aid == a.action_id else 'path step ' + aid} arrived elsewhere: {why}"
        return True, "ok"


async def areplay(vdir: str | Path, site_url: str, sample: int = 30, seed: int = 0, headless: bool = True,
                  quiet_ms: int = 500, max_ms: int = 8000, delay_ms: int = 0, log=print) -> dict:
    from playwright.async_api import async_playwright

    vdir = Path(vdir)
    gv = M.load_version(vdir)
    entry = next(s for s in gv.state_list if s.entry)
    cands = [a for a in gv.action_list if a.dst_state and a.risk.irreversible != "yes" and a.kind != "navigate"]
    picked = stratified(cands, sample, seed)
    details = []
    async with async_playwright() as pw:
        br = await Browser(pw, headless=headless).start()
        br.origin = origin_of(site_url)        # 다른 출처 문서 이동은 막고, non-GET은 이 출처 기준으로 기록
        rp = Replayer(br, gv, site_url, quiet_ms, max_ms, delay_ms)
        rp.G = M.to_networkx(gv)
        try:
            for a in picked:
                ok, why = await rp.replay(a, entry)
                details.append({"action_id": a.action_id, "kind": a.kind, "observed_n": a.observed_n,
                                "slot": bool(a.param_slot and a.param_slot.source == "collection_item"), "ok": ok, "why": why})
                log(f"  {'PASS' if ok else 'FAIL'} {a.action_id} {a.kind} n={a.observed_n} {why}")
        finally:
            nonget = br.t.nonget
            await br.close()
    now = datetime.now(timezone.utc)
    run_id = f"replay-{now:%Y%m%dT%H%M%SZ}-s{seed}"
    passed = sum(d["ok"] for d in details)
    edge = M.ValidationRun(run_id=run_id + "-edge", run_at=now, kind="edge_replay", sample_n=len(details), passed=passed,
                           pass_rate=round(passed / len(details), 4) if details else 0.0, seed=seed,
                           failed_ids=[d["action_id"] for d in details if not d["ok"]])
    rv = {sid: all(v) for sid, v in rp.revisit.items()}
    revisit = M.ValidationRun(run_id=run_id + "-revisit", run_at=now, kind="state_revisit", sample_n=len(rv),
                              passed=sum(rv.values()), pass_rate=round(sum(rv.values()) / len(rv), 4) if rv else 0.0,
                              seed=seed, failed_ids=sorted(s for s, ok in rv.items() if not ok))
    vd = vdir / "validation"
    M.write_json(vd / f"{run_id}-edge.json", edge)
    M.write_json(vd / f"{run_id}-revisit.json", revisit)
    (vd / f"{run_id}.details.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in details),
                                                encoding="utf-8")
    return {"run_id": run_id, "edge_pass_rate": edge.pass_rate, "edge_passed": passed, "edge_sample": len(details),
            "revisit_pass_rate": revisit.pass_rate, "revisit_states": len(rv), "failed": [d for d in details if not d["ok"]],
            "candidates": len(cands), "nonget_blocked": len(nonget)}


def replay(vdir, site_url, **kw) -> dict:
    return asyncio.run(areplay(vdir, site_url, **kw))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m axis.build.replay")
    ap.add_argument("version_dir")
    ap.add_argument("--site-url", required=True, help="origin to replay against (entry sample_urls are relative)")
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--delay-ms", type=int, default=300)
    ap.add_argument("--quiet-ms", type=int, default=500)
    a = ap.parse_args(argv)
    r = replay(a.version_dir, a.site_url, sample=a.sample, seed=a.seed, headless=not a.headed, delay_ms=a.delay_ms,
               quiet_ms=a.quiet_ms)
    print(f"run {r['run_id']}: edge replay {r['edge_passed']}/{r['edge_sample']} = {r['edge_pass_rate']} "
          f"(candidates {r['candidates']}); state revisit {r['revisit_pass_rate']} over {r['revisit_states']} states")
    for d in r["failed"]:
        print("  FAIL", d["action_id"], d["kind"], d["why"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
