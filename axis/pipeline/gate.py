"""publish 게이트: 새 버전을 ACTIVE로 올려도 되는지. 검사 하나 = {name, ok, detail}. 하나라도 ok=False면 막는다.

검사(설정 maps/<site>/pipeline.json "gate", 기본값 config.DEFAULTS):
  validator      검증기 오류 0 (항상). allow_validator_warnings=False면 경고도 0
  build_status   build_status=ok (require_build_ok). partial = 상한에 걸려 덜 본 지도
  labels         라벨 단계 성공 (require_labels_ok). 수동 스펙의 상태/행동이 새 지도에 없으면 실패
  removed_states / removed_actions / dst_changed   ACTIVE 대비 비율 상한 (ACTIVE가 없으면 건너뜀)
  risky          ACTIVE의 위험(yes) 행동이 하나도 사라지거나 yes가 아닌 것으로 바뀌지 않음 (block_risky_decrease).
                 개수가 아니라 action_id로 본다(다른 곳에 새 위험 행동이 생겨 개수가 같아도 막음)
  replay         상위 N개 경로를 실제 사이트에서 다시 따라가 봄 (min_pass_rate 이상)
  appeared       (정보, 늘 ok) 새 상태를 '갈라진 템플릿'과 '그 밖의 새 상태'로 나눠 보고(builder-templates). 위 문턱은 안 바뀜

replay "상위 N개 경로" 고르는 법: 라벨이 가리키는 목표 상태(행동 목표면 dst를 아는 행동은 dst, 아니면 출발 상태)를
(수동 라벨 수, 라벨 수, 경로 길이) 큰 순으로 N개. 라벨이 없으면 entry에서 갈 수 있는 상태를 경로 길이 큰 순으로.
각 경로 = entry에서 models.plan()한 경로의 마지막 행동을 axis.build.replay.Replayer.replay()로 실행(entry부터 경로 전체를
다시 밟고 도착 상태를 확인). 위험(yes) 행동은 목표여도 누르지 않고 그 출발 상태까지만 가며, 중간에 위험(yes) 행동을 거치는
경로는 뺀다. 지도에 entry 말고 상태가 있는데 고른 경로가 0개면 replay 검사는 실패(보장 없음).
결과는 버전의 validation/<run_id>-path.json(kind=path_replay)과 .details.jsonl로 추가한다(스키마 §5: 추가만).
"""
from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from axis.build._paths import models as M


def check(name: str, ok: bool, detail: str, **extra) -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail, **extra}


def static_checks(gv: M.GraphVersion, rep: M.Report, d: Optional[dict], gcfg: dict,
                  label_errors: list[str] | None = None) -> list[dict]:
    """사이트 접속 없이 할 수 있는 검사. d = diff_versions(ACTIVE, 새 버전) 또는 None(ACTIVE 없음)."""
    out = [check("validator", rep.ok and (gcfg["allow_validator_warnings"] or not rep.warnings),
                 f"errors={len(rep.errors)} warnings={len(rep.warnings)}"
                 + (f" first_error={rep.errors[0][:120]}" if rep.errors else ""))]
    bs = gv.manifest.build_status
    out.append(check("build_status", bs == "ok" or not gcfg["require_build_ok"], f"build_status={bs}"))
    if label_errors is not None:
        out.append(check("labels", not label_errors or not gcfg["require_labels_ok"],
                         "ok" if not label_errors else "; ".join(e[:160] for e in label_errors)))
    if d is None:
        out.append(check("diff", True, "ACTIVE 없음: 첫 버전이라 diff 검사 건너뜀"))
        return out
    fr = d["fractions"]
    for key, lim in (("removed_states", "max_removed_states_frac"), ("removed_actions", "max_removed_actions_frac"),
                     ("dst_changed", "max_dst_changed_frac")):
        out.append(check(key, fr[key] <= gcfg[lim], f"{fr[key]} (상한 {gcfg[lim]})"))
    ap = d.get("appeared")
    if ap is not None:
        out.append(check("appeared", True, f"갈라진 템플릿 {len(ap['split_templates'])}개 → 구체 상태 {ap['split_new_states']}개, "
                                           f"그 밖의 새 상태 {len(ap['new_states'])}개 (정보만, 막지 않음)", info=True))
    r = d["risky"]
    gone = ", ".join(f"{x['src']} {x['role']}:{x['name']}" for x in r["removed"][:5])
    out.append(check("risky", not r["removed"] or not gcfg["block_risky_decrease"],
                     f"위험 행동 {r['a']} → {r['b']}, 사라지거나 yes가 아니게 된 것 {len(r['removed'])}"
                     + (f": {gone}" if r["removed"] else "")))
    return out


def route_targets(gv: M.GraphVersion, n: int) -> list[tuple[str, list[str]]]:
    """(목표 상태, entry→목표 경로 action_ids) 상위 n개. 경로가 비었으면(목표 = entry) 뺀다."""
    entry = next(s.state_id for s in gv.state_list if s.entry)
    G = M.to_networkx(gv)
    manual = Counter()
    total = Counter()
    for lb in gv.labels:
        if lb.kind != "capability":
            continue
        g = lb.state_id
        if lb.action_id:
            a = gv.actions[lb.action_id]
            g = a.dst_state if a.dst_state and a.risk.irreversible != "yes" else a.src_state
        total[g] += 1
        manual[g] += gv.label_sets[lb.label_set].producer == "manual"
    goals = list(total) or list(gv.states)
    out = []
    for g in goals:
        if g == entry:
            continue
        plans = M.plan(gv, G, entry, goal_state=g)
        if plans and plans[0].action_ids and all(s.irreversible != "yes" for s in plans[0].steps):
            out.append((g, plans[0].action_ids))
    out.sort(key=lambda t: (-manual[t[0]], -total[t[0]], -len(t[1]), t[0]))
    return out[:n]


async def areplay_routes(vdir: Path, site_url: str, top_n: int, delay_ms: int = 300, headless: bool = True,
                         log=print) -> dict:
    """빌더 replay의 Replayer로 상위 N개 경로를 다시 밟는다. 의존: axis.build.replay.Replayer(br, gv, url, quiet, max, delay)
    .replay(action, entry_state) -> (ok, why), .G; axis.build.browser.Browser(pw, headless).start()/.close()/.origin."""
    from playwright.async_api import async_playwright

    from axis.build.browser import Browser
    from axis.build.replay import Replayer
    from axis.build.templates import origin_of

    gv = M.load_version(vdir)
    entry = next(s for s in gv.state_list if s.entry)
    routes = route_targets(gv, top_n)
    details = []
    async with async_playwright() as pw:
        br = await Browser(pw, headless=headless).start()
        br.origin = origin_of(site_url)
        rp = Replayer(br, gv, site_url, 500, 8000, delay_ms)
        rp.G = M.to_networkx(gv)
        try:
            for goal, aids in routes:
                ok, why = await rp.replay(gv.actions[aids[-1]], entry)
                details.append({"goal_state": goal, "url_template": gv.states[goal].url_template,
                                "ui_key": gv.states[goal].ui.key(), "steps": len(aids),
                                "last_action": aids[-1], "ok": ok, "why": why})
                log(f"  route {'PASS' if ok else 'FAIL'} -> {gv.states[goal].url_template} [{gv.states[goal].ui.key()}] "
                    f"({len(aids)} steps) {why}")
                details[-1]["nonget_blocked"] = len(br.t.nonget)     # Replayer가 경로마다 t를 비움
        finally:
            await br.close()
    now = datetime.now(timezone.utc)
    run_id = f"pipeline-{now:%Y%m%dT%H%M%S%fZ}-path"
    passed = sum(x["ok"] for x in details)
    vr = M.ValidationRun(run_id=run_id, run_at=now, kind="path_replay", sample_n=len(details), passed=passed,
                         pass_rate=round(passed / len(details), 4) if details else 0.0,
                         failed_ids=[x["last_action"] for x in details if not x["ok"]])
    vd = Path(vdir) / "validation"
    M.write_json(vd / f"{run_id}.json", vr)
    (vd / f"{run_id}.details.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in details),
                                                encoding="utf-8")
    return {"run_id": run_id, "routes": len(details), "passed": passed, "pass_rate": vr.pass_rate,
            "failed": [x for x in details if not x["ok"]], "nonget_blocked": sum(x["nonget_blocked"] for x in details),
            "needs_routes": len(gv.states) > 1}


def replay_routes(vdir: Path, site_url: str, top_n: int, **kw) -> dict:
    return asyncio.run(areplay_routes(vdir, site_url, top_n, **kw))


def replay_check(res: Optional[dict], rcfg: dict, skipped: bool = False) -> dict:
    """skipped = 이번 run에서 --no-replay로 건너뜀 → 실패(후보로 남김). 설정으로 끈 것(enabled=false)만 통과."""
    if skipped:
        return check("replay", False, "--no-replay로 건너뜀 → 후보로 남김 (replay 뒤 publish, 또는 --force)")
    if not rcfg["enabled"]:
        return check("replay", True, "꺼짐 (gate.replay.enabled=false)")
    if res is None:
        return check("replay", False, "replay 결과 없음")
    if res["routes"] == 0 and res.get("needs_routes", True):
        return check("replay", False, "다시 밟을 경로 0개 (라벨 목표가 entry뿐이거나 경로 없음)")
    fails = "; ".join(f"{f['url_template']}: {f['why'][:80]}" for f in res["failed"][:3])
    return check("replay", res["pass_rate"] >= rcfg["min_pass_rate"],
                 f"경로 {res['passed']}/{res['routes']} 통과 = {res['pass_rate']} (하한 {rcfg['min_pass_rate']})"
                 + (f"; 실패: {fails}" if fails else ""), run_id=res.get("run_id"))


def stored_replay(gv: M.GraphVersion) -> Optional[dict]:
    """publish(run 밖)에서 쓰는 마지막 path_replay 결과 (validation/에 남은 것)."""
    runs = sorted((v for v in gv.validations if v.kind == "path_replay"), key=lambda v: v.run_at)
    if not runs:
        return None
    v = runs[-1]
    return {"run_id": v.run_id, "routes": v.sample_n, "passed": v.passed, "pass_rate": v.pass_rate,
            "needs_routes": len(gv.states) > 1,
            "failed": [{"url_template": a, "why": "failed (details.jsonl 참고)"} for a in v.failed_ids]}
