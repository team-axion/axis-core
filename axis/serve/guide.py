"""위젯이 쓰는 세션 API (/session/*). 상태는 axis.serve.session.Sessions(메모리), 기록은 EventLog.

POST /session           {site, query, current?, client?, k?, lang?} -> 후보 + 경로 미리보기(locator 없음) + token
POST /session/state     {token}                                     -> view (페이지를 옮긴 뒤 이어 가기)
POST /session/choose    {token, i, current?}                        -> 다른 후보로 경로 다시
POST /session/check     {token, snapshot, reason?, did?, filled?, restart?} -> where + decide(+replan) -> view + decision
POST /session/confirm   {token, nonce}                              -> 확인 기록, 이제 locator를 줌
POST /session/pick      {token, pos, action_id, name}               -> 목록에서 고른 항목 이름(이어 가기용)
POST /session/bind      {token, pos, action_id, kind, rows?, fp?, pager?} -> (design-v2 2단계, bind="on"일 때만) live 후보 줄 묶기
                        (kind=item) 또는 확인 단계 대상 지문 대조(kind=target). 줄 글자는 기록하지 않는다(상태·개수만)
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

from axis.serve import bind as B
from axis.serve import live as L
from axis.serve.search import LLMStats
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
    fp: Optional[str] = Field(None, max_length=300)   # (design-v2 2단계) 지금 확인 단계 대상의 live 지문(바뀌면 확인을 지움)
    form: Optional[list[str]] = Field(None, max_length=60)   # (design-v2 2단계 form_pos) 보이는 본문 폼 칸·버튼 이름(값 아님)


class ConfirmReq(TokReq):
    nonce: str = Field(max_length=100)


class PickReq(TokReq):
    pos: int
    action_id: str = Field(max_length=100)
    name: str = Field(max_length=300)


class BindRow(BaseModel):
    i: int = Field(ge=0, le=1000)
    name: str = Field("", max_length=200)
    row: str = Field("", max_length=300)
    label: str = Field("", max_length=300)


class BindReq(TokReq):
    pos: int
    action_id: str = Field(max_length=100)
    kind: str = Field("item", pattern="^(item|target)$")
    rows: list[BindRow] = Field(default_factory=list, max_length=120)
    fp: str = Field("", max_length=300)
    pager: bool = False          # 위젯이 이 목록의 '다음 쪽' 링크를 봄(bind_walk)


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


def router(sites: dict, events, sessions: Sessions, run_plan: Callable, log_event: Callable, search=None) -> APIRouter:
    r = APIRouter(prefix="/session")
    live_on = bool(search is not None and search.bind == "on")

    def auth(token: str) -> Guide:
        g = sessions.get(token)
        if g is None:
            raise HTTPException(401, "unknown or expired session")
        return g

    def replan_from(g: Guide, loc: Optional[dict], goal: dict) -> tuple[Optional[dict], bool]:
        sm = g.sm                                   # 세션이 시작한 지도 버전(그사이 ACTIVE가 바뀌어도 그대로)
        src, from_entry = plan_src(sm, loc)
        p = make_plan(sm, src, goal, g.lang)
        return (L.annotate(sm, p, g.lang) if g.live.get("on") else p), from_entry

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
            if live_on:     # (design-v2 2단계) 항목 단계/확인 대상 표시 + 요청 대상 구절(LLM 0)
                g.live = {"on": True, "walk": bool(search.bind_walk), "want": L.want_for(sm, req.query, g.plan)}
                L.annotate(sm, g.plan, lang)
            if search is not None and search.form_pos:     # (design-v2 2단계) 한 URL 다단계 폼 위치(위젯이 폼 칸 이름을 보냄)
                g.live["form_pos"] = True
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
                if g.live.get("on"):
                    g.live["want"] = L.want_for(sm, g.query, p)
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
        form = [x[:80] for x in req.form] if (g.live.get("form_pos") and req.form is not None) else None
        loc = locate(sm, req.snapshot.model_dump(), expected, form=form)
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
        det = g.live.get("detour") if g.live.get("on") else None
        if kind == "goal" and det and det.get("active"):
            # (design-v2 2단계 walk) 다른 목록 화면에 닿음: 원래 목표로 다시 계획(그 목록에서 다시 묶음)
            det["active"] = False
            tp = time.perf_counter()
            p, from_entry = replan_from(g, loc, det["goal"])
            log_replan(g, loc, p, from_entry, "walk", tp)
            if p:
                g.set_plan(p)
                g.phase = "guide"
                return {**view(sessions, g), **out, "decision": "replan",
                        "latency_ms": {"locate_ms": locate_ms, "total_ms": ms(t)}, "llm_calls": 0}
            kind = "lost"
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
        if g.live.get("on") and req.fp is not None and kind == "stay":
            # (design-v2 2단계, G3) 확인한 대상의 지문이 바뀜(다른 항목 화면으로 옮김) -> 그 확인을 지움(다시 대상 대조 + 확인)
            k, tg = g.live_key(), g.live.get("target") or {}
            if k in tg and B.norm(req.fp)[:120] != tg[k]:
                tg.pop(k, None)
                g.confirmed.discard((g.rev, g.pos))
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
            if g.live.get("on"):    # 사용자가 직접 고른 항목(확인 대상 대조에서 '명시적 선택'으로 통과)
                g.live.setdefault("bound", {})[g.live_key(st["idx"])] = {"text": B.norm(req.name)[:120], "how": "user"}
                g.live.get("target", {}).pop(g.live_key(), None)
            sessions.save(g)
            return {"ok": True}

    @r.post("/bind")
    def bind_ep(req: BindReq):
        if not live_on:
            raise HTTPException(404, "live binding is off")
        g = auth(req.token)
        t = time.perf_counter()
        with g.lock:
            st = g.step()
            if not g.live.get("on") or not st or req.pos != g.pos or req.action_id != st["action_id"]:
                raise HTTPException(409, "not the current step")
            try:
                return _bind(g, st, req, t)
            finally:
                sessions.save(g)

    def _latest_bound(g: Guide, st: dict) -> Optional[dict]:
        """확인 단계 st의 대상으로 볼 묶음: 같은 단계(슬롯 확인) 것이 먼저, 아니면 바로 앞 항목 단계(st.item_step) 것만.
        더 앞의 다른 항목 단계(카테고리 링크 등)에서 묶은 것은 쓰지 않는다(개발 f3s02: '회의실' 링크 묶음이 방 줄 대상으로 쓰임)."""
        bd = g.live.get("bound") or {}
        same = bd.get(g.live_key(st["idx"]))
        if same:
            return {**same, "earlier": False}
        k = st.get("item_step")
        b = bd.get(g.live_key(k)) if k is not None else None
        return {**b, "earlier": True} if b else None

    def _bind(g: Guide, st: dict, req: BindReq, t: float) -> dict:
        w = g.live.get("want") or B.want(g.query)
        stats = LLMStats()
        if req.kind == "target":
            if not st.get("target_check"):
                return {"ok": True, "how": "not_needed", "target": None, "llm_calls": 0}
            bound = _latest_bound(g, st)
            res = B.fp_check(w, req.fp, bound)
            fp = B.norm(req.fp)[:120]
            if res["ok"]:
                g.live.setdefault("target", {})[g.live_key()] = fp
            if res["ok"] and res["how"] == "chain":      # 확인 창에는 앞 단계에서 묶은 줄 글자를 대상으로 보임
                return {**res, "target": bound["text"], "fp": fp, "want": w["text"], "llm_calls": 0,
                        "latency_ms": {"total_ms": ms(t)}}
            events.step(g.sid, {"action_id": st["action_id"], "outcome": "ok" if res["ok"] else "abort",
                                "latency": {"total_ms": ms(t)}},
                        {"event": "target_ok" if res["ok"] else "target_mismatch", "reason": res.get("how") or res.get("reason")})
            return {**res, "target": fp, "want": w["text"], "llm_calls": 0, "latency_ms": {"total_ms": ms(t)}}
        rows = [x.model_dump() for x in req.rows]
        if L.pager_rows(rows):
            res = {"status": "skip", "choice": None, "top": []}
        else:
            res = B.bind_rows(w, rows)
        how = "lexical" if res["status"] == "unique" else None
        if res["status"] in ("cross", "weak", "tie") and search.bind_llm and w["kind"] != "none" and (
                st.get("bind_strict") or res["status"] != "tie"):
            cand = [x for x in rows if x["i"] in res["top"]] if res["status"] == "tie" else rows
            n = L.llm_pick(g.sm, search, g.query, cand, stats)
            if n is not None and n >= 0:
                res, how = {**res, "status": "unique", "choice": n, "top": [n]}, "llm"
            elif n == -1:
                res, how = {**res, "status": "none", "choice": None, "top": []}, "llm"
        if res["status"] == "unique":
            row = next(x for x in rows if x["i"] == res["choice"])
            g.live.setdefault("bound", {})[g.live_key(st["idx"])] = {
                "text": B.norm(row.get("label") or row.get("name") or row.get("row"))[:120], "how": how}
        out = {"status": res["status"], "choice": res["choice"], "top": res["top"], "how": how, "want": w["text"]}
        if res["status"] == "none" and g.live.get("walk") and st.get("bind") == "slot" and st.get("bind_strict"):
            out.update(_walk(g, st, req))
        events.step(g.sid, {"action_id": st["action_id"], "outcome": "ok", "llm_calls": stats.calls,
                            "tokens_in": stats.tokens_in, "tokens_out": stats.tokens_out,
                            "latency": {"total_ms": ms(t), "llm_ms": round(stats.ms, 1)}},
                    {"event": "bind", "decision": res["status"], "reason": how or "", "n_candidates": len(rows),
                     **({"chosen": out.get("walk")} if out.get("walk") else {})})
        return {**out, "llm_calls": stats.calls, "llm": {"tokens_in": stats.tokens_in, "tokens_out": stats.tokens_out,
                                                          "cached": stats.cached, "errors": len(stats.errors), "ms": round(stats.ms, 1)},
                "latency_ms": {"total_ms": ms(t)}}

    def _walk(g: Guide, st: dict, req: BindReq) -> dict:
        """'목록에 없음' 뒤 (a) 다음 쪽 링크(위젯이 봄, 단계마다 WALK_PAGES번까지) (b) 같은 항목 템플릿으로 가는 다른 목록 화면."""
        wk = g.live.setdefault("walked", {})
        k = g.live_key()
        if req.pager and wk.get(k, 0) < L.WALK_PAGES:
            wk[k] = wk.get(k, 0) + 1
            return {"walk": "next"}
        det = g.live.get("detour") or {"goal": g.plan["goal"], "tried": []}
        here = st["src"]
        tried = det["tried"] + [here]
        if len(det["tried"]) >= L.WALK_LISTS:
            return {}
        for alt in L.alt_lists(g.sm, st, here, tried):
            p = make_plan(g.sm, here, {"state_id": alt, "action_id": None}, g.lang)
            if p and p["steps"]:
                det = {"goal": det["goal"], "tried": tried + [alt], "active": True}
                g.live["detour"] = det
                g.set_plan(L.annotate(g.sm, p, g.lang))
                g.phase = "guide"
                return {"walk": "list", "view": view(sessions, g)}
        return {}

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
