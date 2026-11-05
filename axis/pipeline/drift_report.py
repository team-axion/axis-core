"""drift-report: axis.db의 drift_events를 버전/지점별로 모아 핫스팟을 보이고, ACTIVE 버전이 기준을 넘으면 재빌드를 권한다.
읽기만 한다(drift_events 표가 없으면 이벤트 0으로 본다. 표를 만들지 않음).

권고 기준 (pipeline.json "drift"):
  의심 지점(suspect) = 같은 (상태, 행동, 종류)가 서로 다른 세션 suspect_min_sessions개 이상에서 남
  재빌드 권고 = ACTIVE 버전에서 의심 지점 수 ≥ rebuild_min_suspects
             또는 (안내 세션 ≥ min_sessions_for_rate 이고) drift 난 세션 / 안내 세션 > rebuild_max_event_rate
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from axis.build._paths import ROOT, models as M
from axis.serve import drift as DRIFT


def report(site: str, active: Optional[str], dcfg: dict, db: Optional[Path] = None,
           gv: Optional[M.GraphVersion] = None) -> dict:
    db = Path(db or dcfg.get("db") or ROOT / "axis.db")
    if not db.exists():
        return {"site": site, "db": str(db), "active": active, "window_days": dcfg.get("window_days"), "versions": {},
                "rebuild_recommended": False,
                "reasons": [f"DB 없음: {db}"]}
    conn = sqlite3.connect(db)
    try:
        agg = DRIFT.aggregate(conn, site, dcfg.get("window_days"))
    finally:
        conn.close()
    for v in agg.values():
        for sp in v["spots"]:
            sp["suspect"] = sp["sessions"] >= dcfg["suspect_min_sessions"]
            if gv is not None and v is agg.get(active):
                s = gv.states.get(sp["state_id"]) if sp["state_id"] else None
                a = gv.actions.get(sp["action_id"]) if sp["action_id"] else None
                sp["url_template"] = s.url_template if s else None
                sp["element"] = f"{a.locator.role}:{a.locator.name}" if a and a.locator else None
        v["suspects"] = sum(sp["suspect"] for sp in v["spots"])
        v["drift_session_rate"] = round(v["drift_sessions"] / v["guide_sessions"], 4) if v["guide_sessions"] else None
    reasons = []
    cur = agg.get(active)
    if cur:
        if cur["suspects"] >= dcfg["rebuild_min_suspects"]:
            reasons.append(f"의심 지점 {cur['suspects']}개 ≥ {dcfg['rebuild_min_suspects']}")
        rate = cur["drift_session_rate"]
        if rate is not None and cur["guide_sessions"] >= dcfg["min_sessions_for_rate"] and rate > dcfg["rebuild_max_event_rate"]:
            reasons.append(f"drift 세션 비율 {rate} > {dcfg['rebuild_max_event_rate']} (안내 세션 {cur['guide_sessions']})")
    return {"site": site, "db": str(db), "active": active, "window_days": dcfg.get("window_days"), "versions": agg,
            "rebuild_recommended": bool(reasons), "reasons": reasons}


def to_markdown(r: dict, top: int = 10) -> str:
    L = [f"# drift-report {r['site']} (ACTIVE `{r['active']}`, 최근 {r.get('window_days')}일, {r['db']})", ""]
    L.append(f"**재빌드 권고: {'예' if r['rebuild_recommended'] else '아니오'}**"
             + (" — " + "; ".join(r["reasons"]) if r["reasons"] else ""))
    L.append("")
    if not r["versions"]:
        L.append("drift 이벤트 없음")
    for vid, v in sorted(r["versions"].items(), key=lambda kv: kv[0] != r["active"]):
        L += [f"## `{vid}`" + (" (ACTIVE)" if vid == r["active"] else ""), "",
              f"이벤트 {v['events']} {v['by_kind']}, drift 난 세션 {v['drift_sessions']} / 안내 세션 {v['guide_sessions']}, "
              f"의심 지점 {v['suspects']}", "",
              "| 상태 | 행동 | 종류 | 이벤트 | 세션 | 복구(/verify) | 의심 |", "|---|---|---|---|---|---|---|"]
        for sp in v["spots"][:top]:
            st = sp.get("url_template") or sp["state_id"]
            el = sp.get("element") or sp["action_id"]
            L.append(f"| {st} | {el} | {sp['kind']} | {sp['events']} | {sp['sessions']} | {sp['recovered']} | "
                     f"{'O' if sp['suspect'] else ''} |")
        L.append("")
    return "\n".join(L)
