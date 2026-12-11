"""AXIS 데모 서버 v0 (FastAPI). LLM 호출 0회.

    python -m axis.serve [--maps maps] [--port 8765] [--db axis.db]

GET  /health, /healthz(살아 있음), /readyz(지도 적재 + DB 쓰기), /maps, /sites(확장용: 출처 -> 지도), /widget.js, /observer.js, /demo/
POST /plan    {site, query, current?: {url, ui, signature}, session_id?, client?, k?}     (legacy_api=True일 때만)
POST /where   {site, snapshot: {url, ui, signature}, expected_state?}                    (legacy_api=True일 때만)
POST /replan  {site, current, goal: {state_id | action_id}, session_id?}                 (legacy_api=True일 때만)
POST /event   {session_id, step: {StepEvent 필드}, note?}                                (legacy_api=True일 때만)
POST /session, /session/{state,choose,check,confirm,pick,event,end}   위젯 세션 API (axis/serve/guide.py)
POST /verify, /telemetry/drift {token, ...}   런타임 폴백·drift 기록, 세션 토큰 필요 (axis/serve/runtime.py, docs/pipeline.md)
GET  /telemetry/drift?site=   버전/지점별 drift 집계 (ID와 숫자만)
응답마다 latency_ms(서버 안 시간)와 llm_calls. 기본 설정은 LLM 0회(검색 옵션은 axis.serve.search.SearchConfig,
LLM 질의 바꿔 쓰기/다시 고르기는 --llm-rewrite/--llm-rerank로 켤 때만 목표 검색(/plan, /session)에서 부름).
/plan /where /replan /event는 상태 없는 도구용 옛 API(인증 없음, 확인 단계 locator 포함)라 기본으로 끈다(리뷰 2 B9).
--legacy-api(create_app(legacy_api=True))로만 켠다. 위젯은 /session/*만 쓴다(docs/security.md).
입력 검증 실패(422)는 필드 위치와 종류만 돌려준다(입력값/pydantic 링크를 되돌려 주지 않음, 리뷰 2 B12).
모든 요청은 IP별 토큰 버킷 + 본문 크기 제한 + POST는 JSON만(axis/serve/limits.py).
지도는 ACTIVE가 바뀌면 재시작 없이 바꿔 끼운다(livemaps.py, reload_s마다 확인). 세션은 시작할 때의 버전을 끝까지 쓴다.
배포 옵션(번들 axis/bundle이 씀, 기본값은 예전 동작): cors_origins(정확한 출처 목록), allowed_hosts(Host 허용 목록),
proxy_hops/trusted_proxies(X-Forwarded-For), store_text=False(요청문/요소 이름 안 남김). docs/server-bundle.md.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from axis.build._paths import ROOT, models as M
from axis.serve import guide, runtime
from axis.serve.events import EventLog
from axis.serve.limits import LOOPBACK, HostAllow, Limits
from axis.serve.livemaps import LiveMaps
from axis.serve.search import SearchConfig
from axis.serve.session import Sessions
from axis.serve.store import SiteMap, check_snapshot, entry_url, locate, make_plan, plan_for_query, plan_src

log = logging.getLogger("axis.serve")
WIDGET = ROOT / "widget" / "axis-widget.js"
OBSERVER = ROOT / "observer" / "observer.js"
DEMO = ROOT / "demo"
# 기본 CORS: 로컬 페이지(운영자 모드)와 확장(백그라운드 fetch)만. --cors로 바꾼다
MAX_NOTE = 4096   # StepEvent.note JSON 최대 글자 수
ORIGINS = r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|chrome-extension://[a-p]{32})$"


class Snapshot(BaseModel):
    url: str
    ui: dict[str, list[str]] = {}
    signature: dict[str, Any] = {}

    @model_validator(mode="after")
    def _valid(self):
        check_snapshot(self.url, self.signature)
        return self


class PlanReq(BaseModel):
    site: str = Field(max_length=100)
    query: str = Field(max_length=500)
    current: Optional[Snapshot] = None
    session_id: Optional[str] = Field(None, max_length=64)
    client: str = Field("widget", max_length=20)
    k: int = Field(5, ge=1, le=20)


class WhereReq(BaseModel):
    site: str = Field(max_length=100)
    snapshot: Snapshot
    expected_state: Optional[str] = None


class ReplanReq(BaseModel):
    site: str = Field(max_length=100)
    current: Optional[Snapshot] = None
    goal: dict[str, Optional[str]]
    session_id: Optional[str] = Field(None, max_length=64)


class EventReq(BaseModel):
    session_id: str = Field(max_length=64)
    step: dict[str, Any] = {}
    note: Optional[dict[str, Any]] = None


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def create_app(maps_root: Path = ROOT / "maps", db_path: Path = ROOT / "axis.db", *, cors: Optional[str] = ORIGINS,
               rate: float = 50.0, burst: int = 200, max_body: int = 256 * 1024,
               sessions: Optional[Sessions] = None, search: Optional[SearchConfig] = None,
               label_sets: Optional[list[str]] = None, legacy_api: bool = False,
               cors_origins: Optional[list[str]] = None, allowed_hosts: Optional[list[str]] = None,
               proxy_hops: int = 0, trusted_proxies: tuple = LOOPBACK, store_text: bool = True,
               reload_s: float = 2.0, sites: Optional[LiveMaps] = None) -> FastAPI:
    """search: 검색 설정(기본 = LLM 0회 BM25 base). label_sets: 쓸 라벨 세트 이름(None = 지도에 있는 것 전부).
    legacy_api: 옛 상태 없는 API(/plan, /where, /replan, /event)를 켠다(기본 끔).
    cors: 허용 Origin 정규식(None = 정규식 없음), cors_origins: 정확한 출처 목록(둘 다 주면 둘 중 하나만 맞아도 됨).
    allowed_hosts: Host 헤더 허용 목록(None = 검사 안 함). proxy_hops/trusted_proxies: limits.client_ip.
    store_text: False면 요청문/요소 이름/자유 글 note를 DB에 안 남김(events.py). reload_s: ACTIVE 확인 주기(0 = 자동 확인 끔,
    sites.refresh()를 부를 때만). sites: 미리 만든 LiveMaps(번들이 관리 API와 같이 쓰려고)."""
    search = search or SearchConfig()
    t0 = time.perf_counter()

    def warm(sm: SiteMap) -> None:
        if search.dense:     # (labeler-v1, 선택) 임베딩 모델 적재 + 문서 인코딩을 적재 때 한 번(첫 요청이 timeout 나지 않게)
            from axis.serve.store import search_goals
            search_goals(sm, "warmup", cfg=search)
    sites = sites if sites is not None else LiveMaps(maps_root, label_sets, search.lex, warm=warm)
    log.info("search config: %s, label_sets=%s", search.describe(), label_sets or "all")
    events = EventLog(db_path, store_text=store_text)
    sessions = sessions or Sessions()
    log.info("loaded %d maps in %.1f ms: %s", len(sites), ms(t0), {k: v.gv.manifest.version_id for k, v in sites.items()})

    @asynccontextmanager
    async def lifespan(_app):
        sites.start(reload_s)
        try:
            yield
        finally:
            sites.stop()

    app = FastAPI(title="AXIS demo server v0", lifespan=lifespan)
    # 나중에 넣은 미들웨어가 바깥. Limits가 CORS 안쪽이라 429/413/415에도 CORS 헤더가 붙는다. Host 검사는 맨 바깥
    app.add_middleware(Limits, max_body=max_body, rate=rate, burst=burst, proxy_hops=proxy_hops,
                       trusted_proxies=trusted_proxies)
    app.add_middleware(CORSMiddleware, allow_origins=list(cors_origins or []), allow_origin_regex=cors,
                       allow_methods=["GET", "POST"], allow_headers=["content-type"])
    app.add_middleware(HostAllow, allowed=allowed_hosts)

    @app.middleware("http")
    async def timing(request: Request, call_next):
        t = time.perf_counter()
        resp = await call_next(request)
        if request.headers.get("access-control-request-private-network"):
            resp.headers["Access-Control-Allow-Private-Network"] = "true"
        if request.method == "POST":
            log.info("%s %s %.1f ms", request.method, request.url.path, ms(t))
        return resp

    app.state.sites, app.state.events, app.state.sessions = sites, events, sessions
    app.state.ready_checks = []     # 번들이 더함: () -> (이름, ok, 설명)
    ready_cache = {"t": -1e9, "db": False}
    app.state.ready_ttl_s = 5.0

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # 기본 응답은 입력값(input)과 pydantic 문서 링크까지 되돌려 준다. 위치와 종류만
        detail = [{"loc": [str(x) for x in e.get("loc", ())][:6], "type": str(e.get("type", ""))[:60]}
                  for e in exc.errors()[:20]]
        return JSONResponse({"detail": detail}, status_code=422)

    def site(sid: str) -> SiteMap:
        if sid not in sites:
            raise HTTPException(404, f"unknown site {sid}")
        return sites[sid]

    def where(sm: SiteMap, snap: Optional[Snapshot], expected: Optional[str] = None) -> Optional[dict]:
        return locate(sm, snap.model_dump(), expected) if snap else None

    @app.get("/health")
    def health():
        return {"ok": True, "sites": sorted(sites), "llm_calls": 0}

    @app.get("/healthz")
    def healthz():
        """살아 있음(liveness): 프로세스가 요청을 받는다. 아무것도 검사하지 않는다."""
        return {"ok": True}

    @app.get("/readyz")
    def readyz():
        """준비됨(readiness): 지도가 하나 이상 적재됨 + axis.db에 쓸 수 있음 + (번들) 추가 검사. 아니면 503."""
        now = time.monotonic()
        if now - ready_cache["t"] > app.state.ready_ttl_s:   # DB 쓰기 검사는 5초에 한 번(공개 경로라 요청마다 쓰지 않게)
            ready_cache.update(t=now, db=events.writable())
        checks = [("maps", len(sites) > 0, f"{len(sites)} sites"), ("db", ready_cache["db"], "axis.db")]
        checks += [c() for c in app.state.ready_checks]
        ok = all(c[1] for c in checks)
        body = {"ok": ok, "checks": {n: {"ok": o, "detail": d} for n, o, d in checks},
                "versions": {k: v.gv.manifest.version_id for k, v in sites.items()},
                "map_errors": sorted(getattr(sites, "errors", {}))}     # 사이트 이름만(이유·경로는 관리 API에서)
        return JSONResponse(body, status_code=200 if ok else 503)

    @app.get("/maps")
    def maps():
        return {k: {"version_id": v.gv.manifest.version_id, "base_url": v.gv.manifest.base_url,
                    "states": len(v.gv.state_list), "actions": len(v.gv.action_list), "labels": len(v.gv.labels),
                    "label_sets": {n: m.producer for n, m in v.gv.label_sets.items()}, "entry": v.entry,
                    "docs": len(v.docs), "search": search.describe(),
                    "label_sets_used": sorted(set(label_sets) & set(v.gv.label_sets)) if label_sets is not None
                    else sorted(v.gv.label_sets)} for k, v in sites.items()}

    @app.get("/sites")
    def sites_for_extension():
        """범용 확장이 어느 페이지에 도움 버튼을 띄울지 정하는 목록: 지금 ACTIVE 지도의 출처(scheme://host[:port]) -> site id.
        base_url에서 출처를 못 뽑는 지도는 뺀다. 같은 출처 지도가 둘 이상이면 모두 주되 site 이름순(확장은 첫 번째를 씀)."""
        out = []
        for k, v in sorted(sites.items()):
            u = urlsplit(v.gv.manifest.base_url or "")
            if u.scheme in ("http", "https") and u.netloc:
                out.append({"site": k, "origin": f"{u.scheme}://{u.netloc}", "version_id": v.gv.manifest.version_id})
        return {"sites": out}

    def run_plan(site_id: str, query: str, current: Optional[Snapshot], client: str, k: int,
                 session_id: Optional[str], lang: str = "ko", sm: Optional[SiteMap] = None) -> dict:
        """sm: 세션이 고정한 지도(/session). 없으면 지금 ACTIVE."""
        t = time.perf_counter()
        sm = sm or site(site_id)
        tl = time.perf_counter()
        loc = where(sm, current)
        locate_ms = ms(tl)
        src, from_entry = plan_src(sm, loc)
        cands, chosen, p, lat = plan_for_query(sm, query, src, k, lang, cfg=search)
        llm_calls, llm_errors, (tok_in, tok_out) = lat.pop("llm_calls"), lat.pop("llm_errors"), lat.pop("llm_tokens")
        llm_cached = lat.pop("llm_cached")
        opt_check = lat.pop("opt_check", None)      # (design-v2 1단계) 닫힌 선택지 대조 근거(걸렸을 때만)
        sid = session_id or uuid.uuid4().hex[:16]
        c = cands[chosen] if chosen is not None else None
        events.session(M.GuideSession(
            session_id=sid, started_at=M.utcnow(), site=site_id, version_id=sm.gv.manifest.version_id,
            label_set=(c or {}).get("label_set") or "+".join(sorted(sm.gv.label_sets)), mode="map",
            client=client if client in ("widget", "extension", "simulator") else "widget", query=query,
            goal_label_id=(c or {}).get("label_id"), goal_state_id=c["goal"]["state_id"] if c else None,
            goal_action_id=c["goal"]["action_id"] if c else None, goal_rank=chosen + 1 if c else None))
        latency = {"locate_ms": locate_ms, **lat, "total_ms": ms(t)}
        events.step(sid, {"expected_state": None, "observed_state": loc and loc["state_id"],
                          "observed_skeleton": current.signature.get("skeleton_hash") if current else None,
                          "locate_verdict": loc["verdict"] if loc else "none", "locate_score": loc and loc["score"],
                          "action_id": p["steps"][0]["action_id"] if p and p["steps"] else None,
                          "outcome": "ok" if p else "fallback", "llm_calls": llm_calls,
                          "tokens_in": tok_in, "tokens_out": tok_out,
                          "latency": {k: v for k, v in latency.items() if k in M.Latency.model_fields}},
                    {"event": "plan", "query": query, "n_candidates": len(cands), "chosen": chosen,
                     "n_steps": len(p["steps"]) if p else None, "from_entry": from_entry,
                     **({"search": search.describe(), "llm_errors": llm_errors} if search.uses_llm else {}),
                     **({"options_check": {k: opt_check[k] for k in ("mode", "slot", "kind", "options", "goal_state")}}
                        if opt_check else {})})
        log.info("plan site=%s q=%s chosen=%s steps=%s latency=%s llm_calls=%d%s", site_id,
                 repr(query) if store_text else f"<{len(query)} chars>", chosen,
                 len(p["steps"]) if p else None, latency, llm_calls, f" llm_errors={llm_errors}" if llm_errors else "")
        return {"session_id": sid, "site": site_id, "version_id": sm.gv.manifest.version_id, "current": loc,
                "src": src, "from_entry": from_entry, "entry_url": entry_url(sm), "candidates": cands,
                "chosen": chosen, "plan": p, "latency_ms": latency, "llm_calls": llm_calls,
                **({"options_check": opt_check} if opt_check else {}),
                **({"llm": {"tokens_in": tok_in, "tokens_out": tok_out, "cached": llm_cached,
                            "errors": len(llm_errors)}} if search.uses_llm else {})}

    old = APIRouter()   # 옛 상태 없는 API: legacy_api일 때만 붙인다(아니면 경로 자체가 없음 = 404)

    @old.post("/plan")
    def plan(req: PlanReq):
        return run_plan(req.site, req.query, req.current, req.client, req.k, req.session_id)

    @old.post("/where")
    def where_ep(req: WhereReq):
        t = time.perf_counter()
        res = locate(site(req.site), req.snapshot.model_dump(), req.expected_state)
        return {**res, "latency_ms": {"locate_ms": ms(t), "total_ms": ms(t)}, "llm_calls": 0}

    @old.post("/replan")
    def replan(req: ReplanReq):
        t = time.perf_counter()
        sm = site(req.site)
        loc = where(sm, req.current)
        src, from_entry = plan_src(sm, loc)
        tp = time.perf_counter()
        goal = {"state_id": req.goal.get("state_id") or None, "action_id": req.goal.get("action_id") or None}   # ""는 없는 셈(예전 500)
        it = sm.items.get(req.goal.get("item_id") or "")     # 항목 목표 {"item_id": ...}(지도에 있는 항목 id만, 글자는 지도에서)
        if it is not None:
            goal["item"] = {"item_id": it.item_id, "text": it.text}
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

    def log_event(sid: str, step: dict, note: Optional[dict]) -> int:
        if note and len(json.dumps(note, ensure_ascii=False)) > MAX_NOTE:   # DB가 끝없이 커지지 않게
            raise HTTPException(413, f"note over {MAX_NOTE} chars")
        fields = {k: v for k, v in step.items() if k in M.StepEvent.model_fields
                  and k not in ("session_id", "step_idx", "ts", "note")}
        try:
            return events.step(sid, fields, note)
        except Exception as e:  # noqa: BLE001  (잘못된 enum 값 등)
            raise HTTPException(422, str(e)[:300])

    @old.post("/event")
    def event(req: EventReq):
        if not events.has_session(req.session_id):
            raise HTTPException(404, "unknown session")
        return {"ok": True, "step_idx": log_event(req.session_id, req.step, req.note)}

    if legacy_api:
        app.include_router(old)
    app.include_router(guide.router(sites, events, sessions, run_plan, log_event, search))
    app.include_router(runtime.router(sites, events, sessions))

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
