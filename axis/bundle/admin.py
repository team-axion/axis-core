"""관리 API (기본 꺼짐). 공개 API와 다른 리스너(기본 127.0.0.1:8766)에서만 돈다. docs/server-bundle.md §4, docs/security.md §11.

GET  /admin/sites                     사이트별 ACTIVE(디스크)·서버가 쓰는 버전·세션이 고정된 버전, 후보, 마지막 run, 완전성 카드 요약, 스케줄
POST /admin/run?site=S                {} (JSON) 스케줄러 큐에 run 하나. 사이트/URL은 pipeline.json 허용 목록에서만(요청으로 URL 못 줌)
POST /admin/publish                   {site, version, force?, reason?}  게이트 다시 확인(CLI publish와 같은 함수), 바로 hot swap
POST /admin/rollback                  {site, to?, reason?}
GET  /admin/drift?site=S&window_days=14   drift-report(JSON, 서버 DB 기준)

보호: Authorization: Bearer <토큰>(sha256 다이제스트를 compare_digest로 비교: 길이도 안 샘), 같은 IP 인증 실패 5번/60초면 60초 동안 429,
요청 속도 제한(IP별 2/s, 버킷 10), Host 허용 목록(기본 loopback 이름), CORS 없음 + Origin 헤더가 붙은 요청(브라우저)은 403,
POST는 JSON만(415). 리스너 자체를 127.0.0.1에 묶는 것이 첫 번째 벽이다(리버스 프록시가 이 포트를 내보내지 않게).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from axis.pipeline import config as C
from axis.pipeline import lock as LK
from axis.pipeline import registry as R
from axis.serve.limits import HostAllow, Limits

SITE = r"^[a-z0-9][a-z0-9._-]{0,63}$"
VERSION = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
FAIL_MAX, FAIL_WINDOW_S, FAIL_BLOCK_S = 5, 60.0, 60.0


class PublishReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site: str = Field(pattern=SITE)
    version: str = Field(pattern=VERSION)
    force: bool = False
    reason: Optional[str] = Field(None, max_length=200)


class RollbackReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site: str = Field(pattern=SITE)
    to: Optional[str] = Field(None, pattern=VERSION)
    reason: Optional[str] = Field(None, max_length=200)


class FailGate:
    """IP별 인증 실패 세기. 창(60초) 안에 FAIL_MAX번이면 FAIL_BLOCK_S 동안 막음(맞는 토큰도)."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.fails, self.blocked = clock, {}, {}
        self.lock = threading.Lock()

    def is_blocked(self, ip: str) -> bool:
        with self.lock:
            return self.blocked.get(ip, 0) > self.clock()

    def fail(self, ip: str) -> None:
        now = self.clock()
        with self.lock:
            xs = [t for t in self.fails.get(ip, []) if now - t < FAIL_WINDOW_S] + [now]
            self.fails[ip] = xs
            if len(xs) >= FAIL_MAX:
                self.blocked[ip], self.fails[ip] = now + FAIL_BLOCK_S, []
            if len(self.fails) > 10000:
                self.fails.clear()


def token_ok(given: str, token: str) -> bool:
    return hmac.compare_digest(hashlib.sha256(given.encode()).digest(), hashlib.sha256(token.encode()).digest())


def create_admin_app(*, token: str, maps_root: Path, live, sessions, db_path: Path, scheduler=None,
                     hosts: tuple = ("127.0.0.1", "localhost", "::1"), refresh: Optional[Callable] = None) -> FastAPI:
    """live: axis.serve.livemaps.LiveMaps(공개 앱과 같은 객체), sessions: 공개 앱 Sessions, scheduler: Scheduler 또는 None."""
    if not token or len(token) < 32:
        raise ValueError("관리 토큰이 없거나 32글자보다 짧음")
    maps_root = Path(maps_root)
    gate = FailGate()
    app = FastAPI(title="AXIS admin", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Limits, max_body=16 * 1024, rate=2.0, burst=10)
    app.add_middleware(HostAllow, allowed=list(hosts))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        detail = [{"loc": [str(x) for x in e.get("loc", ())][:6], "type": str(e.get("type", ""))[:60]}
                  for e in exc.errors()[:20]]
        return JSONResponse({"detail": detail}, status_code=422)

    def auth(request: Request) -> None:
        ip = (request.scope.get("state") or {}).get("client_ip") or (request.client.host if request.client else "?")
        if request.headers.get("origin"):
            raise HTTPException(403, "admin API is not for browsers (Origin header)")
        if gate.is_blocked(ip):
            raise HTTPException(429, "too many failed auth attempts", headers={"Retry-After": str(int(FAIL_BLOCK_S))})
        h = request.headers.get("authorization", "")
        given = h[7:].strip() if h[:7].lower() == "bearer " else ""
        if not given or not token_ok(given, token):
            gate.fail(ip)
            raise HTTPException(401, "bad or missing bearer token", headers={"WWW-Authenticate": "Bearer"})

    def managed(site: str) -> Path:
        """관리 대상 = 파이프라인 지도 루트 바로 아래 사이트 폴더(버전이 있는 것). 다른 루트(읽기 전용 데모 지도)는 404."""
        if not re.match(SITE, site or ""):
            raise HTTPException(422, "bad site")
        sdir = maps_root / site
        if not sdir.is_dir() or not R.versions(sdir):
            raise HTTPException(404, f"unknown or unmanaged site {site}")
        return sdir

    def refresh_now() -> dict:
        changed = live.refresh() if refresh is None else refresh()
        return {"swapped": changed, "served": {s: m.gv.manifest.version_id for s, m in live.items()}}

    def site_card(sdir: Path, pinned: dict) -> dict:
        site = sdir.name
        st = R.statuses(sdir)
        act = R.read_active(sdir)
        runs = R.runs(sdir)
        served = live[site].gv.manifest.version_id if site in live else None
        card = None
        if act and (sdir / act / "completeness.json").exists():
            try:
                from axis.pipeline.completeness import summary
                card = summary(json.loads((sdir / act / "completeness.json").read_text(encoding="utf-8")))
            except Exception as e:  # noqa: BLE001
                card = {"error": f"{type(e).__name__}"}
        last = runs[-1] if runs else None
        sch = None
        if scheduler is not None and (sdir / "pipeline.json").exists():
            chk = scheduler.check(site)
            sch = {"allowed": chk["ok"], "why_not": chk["why"] or None, "cron": chk["cron"], "origin": chk["origin"],
                   "last_job": scheduler.last.get(site)}
        return {"site": site, "active": act, "served": served, "map_error": live.errors.get(site),
                "pinned_sessions": {v: n for (s, v), n in pinned.items() if s == site},
                "versions": st, "candidates": [v for v, x in st.items() if x == "candidate"],
                "history": len(R.history(sdir)), "rollback_to": (R.stack(sdir)[-2:-1] or [None])[0],
                "last_run": {k: last.get(k) for k in ("run_id", "outcome", "why", "version_id", "finished_at",
                                                     "completeness_would_pass", "failed_checks")} if last else None,
                "completeness": card, "scheduler": sch, "run_lock": LK.holder(LK.run_lock_path(sdir))}

    @app.get("/admin/sites", dependencies=[Depends(auth)])
    def sites():
        pinned = sessions.pinned()
        dirs = sorted(d for d in maps_root.iterdir() if d.is_dir() and not d.name.startswith(".") and R.versions(d)) \
            if maps_root.is_dir() else []
        ro = sorted(s for s in live if live.site_dir(s) and live.site_dir(s).parent.resolve() != maps_root.resolve())
        return {"maps_root": str(maps_root), "sites": [site_card(d, pinned) for d in dirs],
                "read_only_sites": {s: live[s].gv.manifest.version_id for s in ro},
                "live": live.status(), "scheduler": scheduler.status() if scheduler else None,
                "sessions": len(sessions.items)}

    @app.post("/admin/run", status_code=202, dependencies=[Depends(auth)])
    def run(site: str = Query(pattern=SITE)):
        if scheduler is None:
            raise HTTPException(409, "scheduler/worker is disabled in this unit (AXIS_SCHEDULER=1)")
        chk = scheduler.check(site)                   # 허용 목록/외부 수집 규칙 밖 = 403(이유 문장)
        if not chk["ok"]:
            raise HTTPException(403, chk["why"])
        ok, why = scheduler.enqueue(site, "admin")
        if not ok:                                    # 이미 큐/실행 중, 다른 프로세스가 run 중
            raise HTTPException(409, why)
        return {"ok": True, "queued": site}

    @app.post("/admin/publish", dependencies=[Depends(auth)])
    def publish(req: PublishReq):
        from axis.pipeline.cli import publish_checked
        sdir = managed(req.site)
        if not (sdir / req.version / "manifest.json").exists():
            raise HTTPException(404, f"unknown version {req.version}")
        try:
            res = publish_checked(sdir, C.load_config(maps_root, req.site), req.version, req.force,
                                  req.reason or None)
        except ValueError as e:                       # 검증기 오류(--force로도 안 됨)
            raise HTTPException(409, str(e)[:300])
        checks = [{k: c[k] for k in ("name", "ok", "detail")} for c in res["checks"]]
        if res["rc"] == 3:
            return JSONResponse({"ok": False, "why": "gate failed (force=true to override)", "checks": checks},
                                status_code=409)
        return {"ok": True, "already_active": res["already"], "row": res["row"], "checks": checks, **refresh_now()}

    @app.post("/admin/rollback", dependencies=[Depends(auth)])
    def rollback(req: RollbackReq):
        sdir = managed(req.site)
        try:
            row = R.rollback(sdir, req.to, req.reason or "admin rollback")
        except (ValueError, FileNotFoundError) as e:
            raise HTTPException(409, str(e)[:300])
        return {"ok": True, "row": row, **refresh_now()}

    @app.get("/admin/drift", dependencies=[Depends(auth)])
    def drift(site: str = Query(pattern=SITE), window_days: float = Query(14, gt=0, le=365)):
        from axis.pipeline import drift_report as D
        if site not in live:
            raise HTTPException(404, f"unknown site {site}")
        cfg = C.load_config(maps_root, site)            # pipeline.json이 없으면 기본 drift 기준
        gv = live[site].gv                              # 서버가 지금 쓰는 ACTIVE
        act = gv.manifest.version_id
        dcfg = {**cfg["drift"], "window_days": window_days}
        return D.report(site, act, dcfg, Path(db_path), gv)

    app.state.fail_gate = gate
    return app
