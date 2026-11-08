"""위젯이 쓰는 세션 API (/session/*). 상태는 axis.serve.session.Sessions(메모리), 기록은 EventLog.

POST /session           {site, query, current?, client?, k?, lang?} -> 후보 + 경로 미리보기(locator 없음) + token
POST /session/state     {token}                                     -> view (페이지를 옮긴 뒤 이어 가기)
POST /session/choose    {token, i, current?}                        -> 다른 후보로 경로 다시
POST /session/check     {token, snapshot, reason?, did?, filled?, restart?} -> where + decide(+replan) -> view + decision
POST /session/confirm   {token, nonce}                              -> 확인 기록, 이제 locator를 줌
POST /session/pick      {token, pos, action_id, name}               -> 목록에서 고른 항목 이름(이어 가기용)
POST /session/event     {token, step, note?}                        -> StepEvent 한 줄 (예전 /event와 같음)
POST /session/end       {token, event?: {step, note}}               -> (기록하고) 세션 지움
view = {session_id, phase(preview|guide|confirm|lost|done), pos, n, rev, plan(locator 없음), step(지금 단계, phase가
guide일 때만 locator), picked, entry_url, nonce(phase confirm일 때만), nonce_ttl_s,
slot_list(phase confirm이고 묶음 슬롯 단계일 때만: 이름 없는 목록 locator, 항목을 먼저 고르고 확인 창)}
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from axis.serve.session import Guide, Sessions, decide, public_plan, view
from axis.serve.store import check_snapshot, entry_url, locate, make_plan, plan_src


class Snap(BaseModel):
    url: str = Field(max_length=4096)
    ui: dict[str, list[str]] = {}
    signature: dict[str, Any] = {}

    @model_validator(mode="after")
    def _valid(self):
        check_snapshot(self.url, self.signature)
        return self


class NewReq(BaseModel):
    site: str = Field(max_length=100)
    query: str = Field(max_length=500)
    current: Optional[Snap] = None
    client: str = "widget"
    k: int = Field(5, ge=1, le=10)
    lang: str = "ko"


class TokReq(BaseModel):
    token: str = Field(max_length=200)


class ChooseReq(TokReq):
    i: int = Field(ge=0, le=50)
    current: Optional[Snap] = None


class CheckReq(TokReq):
    snapshot: Snap
    reason: str = Field("", max_length=40)
    did: str = Field("none", max_length=20)
    filled: Optional[dict[str, Any]] = None      # {pos, action_id}: 제자리 단계를 마쳤다(테두리 요소를 누름/입력)
    restart: bool = False                        # "길을 모르겠어요": 지금 화면에서 목표까지 다시 찾기


class ConfirmReq(TokReq):
    nonce: str = Field(max_length=100)


class PickReq(TokReq):
    pos: int
    action_id: str = Field(max_length=100)
    name: str = Field(max_length=300)


class EventReq(TokReq):
    step: dict[str, Any] = {}
    note: Optional[dict[str, Any]] = None


class EndEvent(BaseModel):
    step: dict[str, Any] = {}
    note: Optional[dict[str, Any]] = None


class EndReq(TokReq):
    event: Optional[EndEvent] = None


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def brief_where(loc: Optional[dict]) -> dict:
    loc = loc or {"state_id": None, "verdict": "none", "score": None, "tier": "red"}
    return {k: loc.get(k) for k in ("state_id", "verdict", "score", "tier")}


def router(sites: dict, events, sessions: Sessions, run_plan: Callable, log_event: Callable) -> APIRouter:
    r = APIRouter(prefix="/session")

    def auth(token: str) -> Guide:
        g = sessions.get(token)
        if g is None:
            raise HTTPException(401, "unknown or expired session")
        return g

    def replan_from(g: Guide, loc: Optional[dict], goal: dict) -> tuple[Optional[dict], bool]:
        sm = g.sm                                   # 세션이 시작한 지도 버전(그사이 ACTIVE가 바뀌어도 그대로)
        src, from_entry = plan_src(sm, loc)
        return make_plan(sm, src, goal, g.lang), from_entry

    def log_replan(g: Guide, loc: Optional[dict], p: Optional[dict], from_entry: bool, event: str, t: float) -> None:
        latency = {"plan_ms": ms(t), "llm_ms": 0.0, "total_ms": ms(t)}
        events.step(g.sid, {"observed_state": loc and loc["state_id"], "locate_verdict": loc["verdict"] if loc else "none",
                            "locate_score": loc and loc["score"],
                            "action_id": p["steps"][0]["action_id"] if p and p["steps"] else None,
                            "outcome": "replan" if p else "fallback", "latency": latency},
                    {"event": event, "from_entry": from_entry, "n_steps": len(p["steps"]) if p else None})

    @r.post("")
    def new(req: NewReq):
        if req.site not in sites:
            raise HTTPException(404, f"unknown site {req.site}")
        lang = "en" if req.lang == "en" else "ko"
        sm = sites[req.site]                        # 지금 ACTIVE를 한 번 잡아 이 세션에 고정(hot swap 뒤에도 이 버전)
        g, token = sessions.create(site=req.site, query=req.query, lang=lang, result={}, plan=None, sm=sm)
        res = run_plan(req.site, req.query, req.current, req.client, req.k, g.sid, lang, sm=sm)
        with g.lock:
            g.result = {"candidates": res["candidates"], "chosen": res["chosen"], "entry_url": res["entry_url"],
                        "version_id": res["version_id"],
                        **({"options_check": res["options_check"]} if res.get("options_check") else {})}
            g.plan = res["plan"]
            sessions.save(g)
        out = {k: v for k, v in res.items() if k not in ("current", "plan", "session_id")}
        return {**out, "session_id": g.sid, "token": token, "plan": public_plan(g.plan), "rev": g.rev}

    @r.post("/state")
    def state(req: TokReq):
        g = auth(req.token)
        with g.lock:
            return {**view(sessions, g), "query": g.query, "result": g.result, "lang": g.lang}

    @r.post("/choose")
    def choose(req: ChooseReq):
        g = auth(req.token)
        t = time.perf_counter()
        with g.lock:
            cands = g.result["candidates"]
            if req.i >= len(cands) or g.phase != "preview":
                raise HTTPException(409, "cannot choose now")
            sm = g.sm
            loc = locate(sm, req.current.model_dump()) if req.current else None
            p, from_entry = replan_from(g, loc, cands[req.i]["goal"])
            if p:
                g.set_plan(p)
                g.result["chosen"] = req.i
                c = cands[req.i]
                events.update_goal(g.sid, c.get("label_id"), p["goal"].get("state_id"), p["goal"].get("action_id"), req.i + 1)
            log_replan(g, loc, p, from_entry, "choose", t)
            sessions.save(g)
            return {**view(sessions, g), "chosen": g.result["chosen"], "from_entry": from_entry}

    @r.post("/check")
    def check(req: CheckReq):
        g = auth(req.token)
        t = time.perf_counter()
        with g.lock:
            try:
                return _check(g, req, t)
            finally:
                sessions.save(g)

    def _check(g: Guide, req: CheckReq, t: float) -> dict:
        if g.phase == "preview" and req.reason == "start" and g.plan:
            g.phase, g.pos = "guide", 0
        if g.phase not in ("guide", "lost"):
            return {**view(sessions, g), "decision": g.phase, "where": brief_where(None), "expected_state": None}
        g.checks += 1
        sm = g.sm
        st = g.step()
        f = req.filled or {}
        if st and f.get("pos") == g.pos and f.get("action_id") == st["action_id"] and not g.needs_confirm():
            g.filled.add(g.pos)
        expected = st["src"] if st else g.plan["goal_state"]
        tl = time.perf_counter()
        loc = locate(sm, req.snapshot.model_dump(), expected)
        locate_ms = ms(tl)
        out = {"expected_state": expected, "where": brief_where(loc)}
        if g.looped and not req.restart:            # 맴돌다 멈춘 안내는 화면이 바뀌어도 다시 살리지 않는다
            return {**view(sessions, g), **out, "decision": "loop"}
        if req.restart:
            tp = time.perf_counter()
            p, from_entry = replan_from(g, loc, g.plan["goal"])
            log_replan(g, loc, p, from_entry, "restart", tp)
            if not p or from_entry:
                g.phase = "lost"
                return {**view(sessions, g), **out, "decision": "restart_noroute"}
            g.set_plan(p)
            g.reset_loops()
            g.phase = "guide"
            return {**view(sessions, g), **out, "decision": "restart"}
        d = decide(g.plan, g.pos, loc, g.filled)
        kind = d["kind"]
        sid = loc and loc.get("state_id")
        if kind == "goal":
            g.phase = "done"
        elif kind == "lost":
            g.phase = "lost"
        elif kind == "replan":
            if g.loop_after_replan(sid):           # 같은 곳을 돌고 있음: 더 안내하지 않고 '길을 잃었어요'
                g.phase, kind, g.looped = "lost", "loop", True
            else:
                tp = time.perf_counter()
                p, from_entry = replan_from(g, loc, g.plan["goal"])
                log_replan(g, loc, p, from_entry, "replan", tp)
                if not p:
                    g.phase, kind = "lost", "noroute"
                else:
                    g.set_plan(p)
                    g.phase = "guide"
        elif kind == "stay" and g.loop_after_stay(sid, req.did):
            g.phase, kind, g.looped = "lost", "loop", True
        else:
            g.pos, g.phase = d["pos"], "guide"
        if kind != "stay":                         # '그대로'는 연속일 때만 셈(폼 다시 제출, 느린 이동 뒤 정상 진행)
            g.stuck.clear()
        return {**view(sessions, g), **out, "decision": kind,
                "latency_ms": {"locate_ms": locate_ms, "total_ms": ms(t)}, "llm_calls": 0}

    @r.post("/confirm")
    def confirm(req: ConfirmReq):
        g = auth(req.token)
        with g.lock:
            if not sessions.confirm(g, req.nonce):
                raise HTTPException(409, "confirmation nonce missing, expired, used or not for this step")
            sessions.save(g)
            return view(sessions, g)

    @r.post("/pick")
    def pick(req: PickReq):
        g = auth(req.token)
        with g.lock:
            st = g.step()
            if not st or req.pos != g.pos or req.action_id != st["action_id"]:
                raise HTTPException(409, "not the current step")
            old = g.picked.get(str(st["idx"]))
            if old is not None and old != req.name:
                g.confirmed.discard((g.rev, g.pos))   # 확인한 뒤 다른 항목으로 바꾸면 그 항목으로 다시 확인(확인은 고른 항목에 묶임)
            g.picked[str(st["idx"])] = req.name
            sessions.save(g)
            return {"ok": True}

    @r.post("/event")
    def event(req: EventReq):
        g = auth(req.token)
        return {"ok": True, "step_idx": log_event(g.sid, req.step, req.note)}

    @r.post("/end")
    def end(req: EndReq):
        g = auth(req.token)
        ev = req.event
        idx = log_event(g.sid, ev.step, ev.note) if ev and ev.step else None
        sessions.drop(g.sid)
        return {"ok": True, "step_idx": idx}

    return r
