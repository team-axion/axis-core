"""런타임 폴백(/verify)과 drift 텔레메트리(/telemetry/drift). 둘 다 위젯 세션 토큰이 있어야 한다(docs/security.md 규칙).

POST /verify            {token, action_id, elements}   지금 세션의 지금 단계(확인이 끝난 단계)만. 비슷한 요소 또는 lost
POST /telemetry/drift   {token, kind, state_id?, action_id?, verdict?, score?, ground_via?, recovered?, replans?}
GET  /telemetry/drift?site=&window_days=   버전/지점별 집계(ID와 숫자만)

- site, version_id, session_id는 서버가 세션에서 정한다(위젯이 보낸 값은 안 믿음). version_id = 세션이 고정된 지도 버전
  (그사이 ACTIVE가 바뀌어도 그 세션이 실제로 쓴 버전, docs/server-bundle.md §3).
- /verify는 세션의 지금 단계가 아니거나, 확인(confirm) 전이거나, guide가 아니면 409. 확인 전 단계는 locator를 안 주는 규칙과
  같은 이유로 대체 요소도 안 준다. 비가역/위험/슬롯 행동은 verify.py가 lost.
- drift 이벤트는 안내를 시작해(phase guide/lost) /session/check를 한 번 이상 보낸 세션만 받는다(미리보기 세션은 409).
- drift 이벤트의 state_id/action_id는 그 세션 경로의 지금 단계까지(0..pos)에 있어야 한다(아무 지도 ID로 보고서를 부풀리지 못하게).
  replan_loop은 위젯 값을 안 믿고 서버 경로 판(rev)이 3 이상일 때만 받으며 ID 없이 replans=rev로 쓴다.
  같은 (세션, 종류, 상태, 행동)은 한 번만 쓴다(중복은 ok + duplicate). 세션당 MAX_DRIFT_PER_SESSION개까지(넘으면 429).
- GET 집계는 기간(window_days, 기본 14, 최대 365)을 반드시 두고, 이벤트 기록 잠금 없이 따로 연 읽기 연결로 계산한다.
"""
from __future__ import annotations

import time
from typing import Any

import sqlite3

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from axis.serve import drift as DRIFT
from axis.serve.drift import DriftReq
from axis.serve.session import Sessions
from axis.serve.verify import verify as verify_action

MAX_DRIFT_PER_SESSION = 50


class VerifyReq(BaseModel):
    token: str = Field(max_length=200)
    action_id: str = Field(max_length=100)
    elements: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)   # verify.py가 3000개까지 봄


def router(sites: dict, events, sessions: Sessions) -> APIRouter:
    r = APIRouter()
    counts: dict[str, int] = {}
    seen: set[tuple] = set()

    def auth(token: str):
        g = sessions.get(token)
        if g is None:
            raise HTTPException(401, "unknown or expired session")
        return g

    @r.post("/verify")
    def verify_ep(req: VerifyReq):
        t = time.perf_counter()
        g = auth(req.token)
        with g.lock:
            st = g.step()
            if g.phase != "guide" or not st or st["action_id"] != req.action_id or g.needs_confirm():
                raise HTTPException(409, "not the current confirmed step of this session")
            sm = g.sm                                  # 세션이 고정된 지도 버전(hot swap 뒤에도)
            res = verify_action(sm.gv, req.action_id, req.elements)
        vid = sm.gv.manifest.version_id
        return {**res, "version_id": vid, "version_match": g.result.get("version_id") == vid,
                "latency_ms": {"total_ms": round((time.perf_counter() - t) * 1000, 2)}, "llm_calls": 0}

    @r.post("/telemetry/drift")
    def drift_ep(req: DriftReq):
        g = auth(req.token)
        sm = g.sm
        fields = req.model_dump(exclude={"token"})
        with g.lock:
            # 토큰은 POST /session으로 공짜로 받으니, 미리보기만 한 세션으로 재빌드 권고를 부풀리지 못하게:
            # 안내를 시작해(guide/lost) 화면을 한 번 이상 보고한 세션만 받는다(리뷰 2 B10)
            if g.phase not in ("guide", "lost") or g.checks < 1:
                raise HTTPException(409, "drift only from a started guide session that has reported a screen")
            if req.kind == "replan_loop":
                if g.rev < 3:
                    raise HTTPException(409, "no replan loop in this session")
                fields.update(state_id=None, action_id=None, replans=g.rev)
            else:
                done = (g.plan or {}).get("steps", [])[: g.pos + 1]
                if req.action_id and req.action_id not in {s["action_id"] for s in done} or \
                        req.state_id and req.state_id not in {s["src"] for s in done}:
                    raise HTTPException(422, "state_id/action_id not on this session's route so far")
        key = (g.sid, fields["kind"], fields["state_id"], fields["action_id"])
        with events.lock:
            if key in seen:
                return {"ok": True, "duplicate": True}
            n = counts.get(g.sid, 0)
            if n >= MAX_DRIFT_PER_SESSION:
                raise HTTPException(429, f"over {MAX_DRIFT_PER_SESSION} drift events for this session")
            counts[g.sid] = n + 1
            seen.add(key)
            if len(counts) > 4 * len(sessions.items) + 100:      # 지워진 세션 것은 버림
                for k in [k for k in counts if k not in sessions.items]:
                    del counts[k]
                seen.difference_update({x for x in seen if x[0] not in sessions.items})
            ev = DRIFT.DriftEvent(site=g.site, version_id=g.result.get("version_id") or sm.gv.manifest.version_id,
                                  session_id=g.sid, **fields)
            with events.conn:
                DRIFT.ensure(events.conn)
                rid = DRIFT.insert(events.conn, ev)
        return {"ok": True, "id": rid}

    @r.get("/telemetry/drift")
    def drift_summary(site: str, window_days: float = Query(14, gt=0, le=365)):
        if site not in sites:
            raise HTTPException(404, f"unknown site {site}")
        conn = sqlite3.connect(f"file:{events.path}?mode=ro", uri=True)   # 기록 잠금을 안 잡음
        try:
            agg = DRIFT.aggregate(conn, site, window_days)
        finally:
            conn.close()
        return {"site": site, "window_days": window_days, "versions": agg}

    return r

