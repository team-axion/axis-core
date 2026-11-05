"""AXIS 데모 서버 v0 (FastAPI). LLM 호출 0회.

    python -m axis.serve [--maps maps] [--port 8765] [--db axis.db]

GET  /health, /maps, /widget.js, /observer.js, /demo/
POST /plan    {site, query, current?: {url, ui, signature}, session_id?, client?, k?}
POST /where   {site, snapshot: {url, ui, signature}, expected_state?}
POST /replan  {site, current, goal: {state_id | action_id}, session_id?}
POST /event   {session_id, step: {StepEvent 필드}, note?}
POST /telemetry/drift  {site, version_id, kind, state_id?, action_id?, session_id?, verdict?, ...}  (사용자 글 없음, docs/pipeline.md)
GET  /telemetry/drift?site=  버전/지점별 집계
POST /verify  {site, action_id, elements: [관측기 요소]}  locator가 안 풀릴 때 비슷한 요소 또는 lost (LLM 없음)
응답마다 latency_ms(서버 안 시간)와 llm_calls=0.
"""
from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urljoin

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from axis.build._paths import ROOT, models as M
from axis.serve import drift as DRIFT
from axis.serve.events import EventLog
from axis.serve.verify import verify as verify_action
from axis.serve.store import SiteMap, load_all, locate, make_plan, plan_for_query

log = logging.getLogger("axis.serve")
WIDGET = ROOT / "widget" / "axis-widget.js"
OBSERVER = ROOT / "observer" / "observer.js"
DEMO = ROOT / "demo"
# 로컬 페이지(운영자 모드)와 확장(백그라운드 fetch)만 허용
ORIGINS = r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|chrome-extension://[a-p]{32})$"


class Snapshot(BaseModel):
    url: str
    ui: dict[str, list[str]] = {}
    signature: dict[str, Any] = {}


class PlanReq(BaseModel):
    site: str
    query: str
    current: Optional[Snapshot] = None
    session_id: Optional[str] = None
    client: str = "widget"
    k: int = 5


class WhereReq(BaseModel):
    site: str
    snapshot: Snapshot
    expected_state: Optional[str] = None


class ReplanReq(BaseModel):
    site: str
    current: Optional[Snapshot] = None
    goal: dict[str, Optional[str]]
    session_id: Optional[str] = None


class VerifyReq(BaseModel):
    site: str
    action_id: str
    version_id: Optional[str] = None
    elements: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)   # 관측기 요소 (verify.py가 3000개까지 봄)


class EventReq(BaseModel):
    session_id: str
    step: dict[str, Any] = {}
    note: Optional[dict[str, Any]] = None


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def create_app(maps_root: Path = ROOT / "maps", db_path: Path = ROOT / "axis.db") -> FastAPI:
    t0 = time.perf_counter()
    sites = load_all(maps_root)
    events = EventLog(db_path)
    log.info("loaded %d maps in %.1f ms: %s", len(sites), ms(t0), {k: v.gv.manifest.version_id for k, v in sites.items()})
    app = FastAPI(title="AXIS demo server v0")
    app.add_middleware(CORSMiddleware, allow_origin_regex=ORIGINS, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def timing(request: Request, call_next):
        t = time.perf_counter()
        resp = await call_next(request)
        if request.headers.get("access-control-request-private-network"):
            resp.headers["Access-Control-Allow-Private-Network"] = "true"
        if request.method == "POST":
            log.info("%s %s %.1f ms", request.method, request.url.path, ms(t))
        return resp

    app.state.sites, app.state.events = sites, events

    def site(sid: str) -> SiteMap:
        if sid not in sites:
            raise HTTPException(404, f"unknown site {sid}")
        return sites[sid]

    def where(sm: SiteMap, snap: Optional[Snapshot], expected: Optional[str] = None) -> Optional[dict]:
        return locate(sm, snap.model_dump(), expected) if snap else None

    def plan_src(sm: SiteMap, loc: Optional[dict]) -> tuple[str, bool]:
        """현재 상태를 알면 거기서, 모르면(지도 밖/관측 없음) entry에서. 두 번째 값 = entry로 바꿨나."""
        if loc and loc["state_id"] and loc["verdict"] != "different":
            return loc["state_id"], False
        return sm.entry, True

    def entry_url(sm: SiteMap) -> str:
        s = sm.gv.states[sm.entry]
        return urljoin(sm.gv.manifest.base_url + "/", (s.sample_urls or [s.url_template])[0])

    @app.get("/health")
    def health():
        return {"ok": True, "sites": sorted(sites), "llm_calls": 0}

    @app.get("/maps")
    def maps():
        return {k: {"version_id": v.gv.manifest.version_id, "base_url": v.gv.manifest.base_url,
                    "states": len(v.gv.state_list), "actions": len(v.gv.action_list), "labels": len(v.gv.labels),
                    "label_sets": {n: m.producer for n, m in v.gv.label_sets.items()}, "entry": v.entry,
                    "docs": len(v.docs)} for k, v in sites.items()}

    @app.post("/plan")
    def plan(req: PlanReq):
        t = time.perf_counter()
        sm = site(req.site)
        tl = time.perf_counter()
        loc = where(sm, req.current)
        locate_ms = ms(tl)
        src, from_entry = plan_src(sm, loc)
        cands, chosen, p, lat = plan_for_query(sm, req.query, src, req.k)
        sid = req.session_id or uuid.uuid4().hex[:16]
        c = cands[chosen] if chosen is not None else None
        events.session(M.GuideSession(
            session_id=sid, started_at=M.utcnow(), site=req.site, version_id=sm.gv.manifest.version_id,
            label_set=(c or {}).get("label_set") or "+".join(sorted(sm.gv.label_sets)), mode="map",
            client=req.client if req.client in ("widget", "extension", "simulator") else "widget", query=req.query,
            goal_label_id=(c or {}).get("label_id"), goal_state_id=c["goal"]["state_id"] if c else None,
            goal_action_id=c["goal"]["action_id"] if c else None, goal_rank=chosen + 1 if c else None))
        latency = {"locate_ms": locate_ms, **lat, "llm_ms": 0.0, "total_ms": ms(t)}
        events.step(sid, {"expected_state": None, "observed_state": loc and loc["state_id"],
                          "observed_skeleton": req.current.signature.get("skeleton_hash") if req.current else None,
                          "locate_verdict": loc["verdict"] if loc else "none", "locate_score": loc and loc["score"],
                          "action_id": p["steps"][0]["action_id"] if p and p["steps"] else None,
                          "outcome": "ok" if p else "fallback",
                          "latency": {k: v for k, v in latency.items() if k in M.Latency.model_fields}},
                    {"event": "plan", "query": req.query, "n_candidates": len(cands), "chosen": chosen,
                     "n_steps": len(p["steps"]) if p else None, "from_entry": from_entry})
        log.info("plan site=%s q=%r chosen=%s steps=%s latency=%s", req.site, req.query, chosen,
                 len(p["steps"]) if p else None, latency)
        return {"session_id": sid, "site": req.site, "version_id": sm.gv.manifest.version_id, "current": loc,
                "src": src, "from_entry": from_entry, "entry_url": entry_url(sm), "candidates": cands,
                "chosen": chosen, "plan": p, "latency_ms": latency, "llm_calls": 0}

    @app.post("/where")
    def where_ep(req: WhereReq):
        t = time.perf_counter()
        res = locate(site(req.site), req.snapshot.model_dump(), req.expected_state)
        return {**res, "latency_ms": {"locate_ms": ms(t), "total_ms": ms(t)}, "llm_calls": 0}

    @app.post("/replan")
    def replan(req: ReplanReq):
        t = time.perf_counter()
        sm = site(req.site)
        loc = where(sm, req.current)
        src, from_entry = plan_src(sm, loc)
        tp = time.perf_counter()
        goal = {"state_id": req.goal.get("state_id"), "action_id": req.goal.get("action_id")}
        if (goal["state_id"] is None) == (goal["action_id"] is None):
            raise HTTPException(400, "goal needs exactly one of state_id / action_id")
        if goal["state_id"] and goal["state_id"] not in sm.gv.states or goal["action_id"] and goal["action_id"] not in sm.gv.actions:
            raise HTTPException(400, f"goal not in map {sm.gv.manifest.version_id}: {goal}")
        p = make_plan(sm, src, goal)
        latency = {"plan_ms": ms(tp), "llm_ms": 0.0, "total_ms": ms(t)}
        if req.session_id and events.has_session(req.session_id):
            events.step(req.session_id, {"observed_state": loc and loc["state_id"],
                                         "locate_verdict": loc["verdict"] if loc else "none",
                                         "locate_score": loc and loc["score"],
                                         "action_id": p["steps"][0]["action_id"] if p and p["steps"] else None,
                                         "outcome": "replan" if p else "fallback",
                                         "latency": {k: v for k, v in latency.items() if k in M.Latency.model_fields}},
                        {"event": "replan", "from_entry": from_entry, "n_steps": len(p["steps"]) if p else None})
        return {"current": loc, "src": src, "from_entry": from_entry, "entry_url": entry_url(sm), "plan": p,
                "latency_ms": latency, "llm_calls": 0}

    @app.post("/event")
    def event(req: EventReq):
        if not events.has_session(req.session_id):
            raise HTTPException(404, "unknown session")
        fields = {k: v for k, v in req.step.items() if k in M.StepEvent.model_fields
                  and k not in ("session_id", "step_idx", "ts", "note")}
        try:
            idx = events.step(req.session_id, fields, req.note)
        except Exception as e:  # noqa: BLE001  (잘못된 enum 값 등)
            raise HTTPException(422, str(e)[:300])
        return {"ok": True, "step_idx": idx}

    @app.post("/telemetry/drift")
    def drift_ep(ev: DRIFT.DriftEvent):
        site(ev.site)          # 모르는 사이트는 404 (쓰레기 행 방지)
        with events.lock, events.conn:
            DRIFT.ensure(events.conn)
            rid = DRIFT.insert(events.conn, ev)
        return {"ok": True, "id": rid}

    @app.get("/telemetry/drift")
    def drift_summary(site: str, window_days: Optional[float] = None):
        with events.lock:
            agg = DRIFT.aggregate(events.conn, site, window_days)
        return {"site": site, "versions": agg}

    @app.post("/verify")
    def verify_ep(req: VerifyReq):
        t = time.perf_counter()
        sm = site(req.site)
        res = verify_action(sm.gv, req.action_id, req.elements)
        return {**res, "version_id": sm.gv.manifest.version_id,
                "version_match": req.version_id in (None, sm.gv.manifest.version_id),
                "latency_ms": {"total_ms": ms(t)}, "llm_calls": 0}

    def js(p: Path) -> FileResponse:
        return FileResponse(p, media_type="text/javascript; charset=utf-8", headers={"Cache-Control": "no-store"})

    @app.get("/widget.js")
    def widget_js():
        return js(WIDGET)

    @app.get("/observer.js")
    def observer_js():
        return js(OBSERVER)

    if DEMO.exists():
        app.mount("/demo", StaticFiles(directory=DEMO, html=True), name="demo")
    return app
