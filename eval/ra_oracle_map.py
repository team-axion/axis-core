"""오라클 지도(iii): 정답이 지도에 '따로' 없는 과제마다 정답 경로를 실제 픽스처에서 한 번 걸어 보고, 그 화면/행동을 지도 사본에 넣는다.
LLM 0. 원본 지도는 그대로(불변), 사본만 eval/scratch/maps/oracle/<site>/ 에 새 버전으로 쓴다.

    python -m eval.ra_oracle_map [--splits fresh fresh2 fresh3] [--src llm] [--out eval/scratch/maps/oracle]

넣는 과제: reachable + needs-confirmation 중 정답이 지도에 정확히 없는 것 = locate_gold가 못 찾음, 또는 찾은 상태(행동 목표면 출발 상태)의
url_template에 '*'가 있음(컬렉션/병합 템플릿 = 이 항목/화면이 따로 없음). 이미 정확히 있는 과제는 안 건드린다.
걷기: 과제 start에서 routes[0] 단계를 스크립트 사용자와 같은 방법(eval.executor.act)으로 하고, 단계 전후를 관측기로 본다.
  - 단계 전 화면 = where_am_i(원본 + 지금까지 넣은 상태)로 'same'인 상태를 쓰되, 그 상태의 템플릿에 이 주소 기준 낱말 칸 *가 있으면
    (합쳐진 화면) 새 상태를 만든다. 마지막(정답) 화면은 '*' 템플릿이면 늘 새 정확 상태(url_template = 실제 주소).
  - 행동: 관측 요소의 locator 그대로(snapshot.locator_of), 종류 = 입력칸 type / 선택 select / 나머지 click. 입력/선택은 제자리 행동이고
    다음 click 행동의 requires에 들어간다. 같은 action_id가 원본에 있으면 도착만 새 상태로 바꾼다(합쳐진 도착을 가름).
  - 행동 목표의 마지막 단계(되돌릴 수 없는 버튼)는 누르지 않고 dst 없음(not_executed_risky), risk yes.
새 상태에는 라벨이 없다(검색 문서 = 제목 + 들어오는 행동 이름). 오라클 목표 주입(ra_oracle goal --map-kind oracle)에서는 상관없다.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from eval import tasks as T  # noqa: E402

SITES = {"riverside-lib": "riverside", "saesol-gov": "saesol"}
SRC = ROOT / "eval" / "scratch" / "maps" / "coverage"
OUT = ROOT / "eval" / "scratch" / "maps" / "oracle"
TYPE_ROLES = ("textbox", "searchbox", "spinbutton")
SELECT_ROLES = ("combobox", "listbox", "radio", "checkbox", "option")


def needs_oracle(t: dict, gv) -> bool:
    loc = T.locate_gold(t, gv)
    if not loc["keys"]:
        return True
    sids = {gs or gv.actions[ga].src_state for gs, ga in loc["keys"]}
    return all("*" in gv.states[s].url_template for s in sids)


class Aug:
    """지도 사본에 상태/행동을 더하는 작업 공간."""

    def __init__(self, gv):
        self.gv = gv
        self.states = {s.state_id: s for s in gv.state_list}
        self.actions = {a.action_id: a for a in gv.action_list}
        self.new_states: set = set()
        self.csig: dict = {}
        self.log: list[dict] = []

    def where(self, obs: dict) -> list:
        class _G:      # where_am_i는 state_list만 본다
            state_list = list(self.states.values())
        ui = M.UIState(**{k: obs["ui"].get(k, []) for k in ("overlays", "expanded", "selected", "current")})
        sig = M.Signature(**{k: v for k, v in obs["signature"].items() if k in ("skeleton_hash", "features", "parts", "part_features")})
        return M.where_am_i(_G, T.path_of(obs["url"]), ui, sig)

    def state_for(self, obs: dict, final: bool) -> str:
        """관측 -> 상태. 원본 상태는 same/uncertain이면 다시 쓰고(서버 locate와 같은 순위), 새로 넣은 상태는 same + 같은 내용 서명일 때만.
        이 주소 기준 낱말 칸 *(합쳐진 화면)는 안 쓰고, 정답 화면(final)은 '*' 템플릿도 안 쓴다. 새 상태는 가장 비슷한 후보(부모)의
        나가는 행동을 물려받는다(머리말/메뉴 등: 다른 과제가 이 화면에서 시작해도 경로가 끊기지 않게)."""
        from axis.build.snapshot import content_sig
        from axis.build.templates import word_wildcard_at
        path, csig = T.path_of(obs["url"]), content_sig(obs)
        cands = self.where(obs)
        for sid, cmp in cands:
            s = self.states[sid]
            if word_wildcard_at(path, s.url_template) or (final and "*" in s.url_template):
                continue
            if sid in self.new_states:
                if cmp.verdict == "same" and self.csig.get(sid) == csig:
                    return sid
                continue
            if cmp.verdict in ("same", "uncertain"):
                return sid
        ui = M.UIState(**{k: obs["ui"].get(k, []) for k in ("overlays", "expanded", "selected", "current")})
        tmpl, variant = path, ""
        if M.state_id_of(tmpl, ui.key()) in self.states:       # 같은 주소·ui의 다른 단계(폼 단계 등): 내용 서명으로 가름
            variant = csig
        sid = M.state_id_of(tmpl, ui.key(), variant)
        if sid not in self.states:
            sig = M.Signature(**{k: v for k, v in obs["signature"].items() if k in ("skeleton_hash", "features", "parts", "part_features")})
            self.states[sid] = M.State(state_id=sid, url_template=tmpl, ui=ui, variant=variant, title=M.norm_ws(obs.get("title")) or tmpl,
                                       sample_urls=[path], signature=sig, observed_n=1, url_reachable=None)
            self.new_states.add(sid)
            self.csig[sid] = csig
            if cands:
                self.inherit(cands[0][0], sid, obs)
        return sid

    def inherit(self, parent: str, sid: str, obs: dict) -> None:
        """부모 상태의 나가는 행동 중 이 화면에 실제로 있는 요소(role + 이름, 슬롯이면 role + 영역)만 물려준다.
        (처음 판은 다 물려줘서 합쳐진 /minwon/apply/* 의 '신청서 제출'이 폼 1단계 상태에도 생겼다 - 독립 리뷰 지적)"""
        here = {(e.get("role"), M.norm_ws(e.get("name"))) for e in obs["elements"]}
        here_slot = {(e.get("role"), e.get("region")) for e in obs["elements"]}
        olds = [a for a in self.actions.values() if a.src_state == parent and a.locator and (
            (a.locator.name and (a.locator.role, M.norm_ws(a.locator.name)) in here) or
            (not a.locator.name and (a.locator.role, a.region) in here_slot))]
        ids = {a.action_id: M.action_id_of(sid, a.kind, a.element_key) for a in olds if a.element_key}
        for a in olds:
            if a.action_id not in ids or ids[a.action_id] in self.actions:
                continue
            dst = sid if a.dst_state == parent else a.dst_state       # 제자리 행동(입력/탭 자기 고리)은 새 상태 자기 고리로
            self.actions[ids[a.action_id]] = a.model_copy(update={"action_id": ids[a.action_id], "src_state": sid, "dst_state": dst,
                                                                  "requires": [ids.get(r, r) for r in a.requires],
                                                                  "reverse_action_id": None})
        self.log.append({"inherit": parent, "to": sid, "n": len(ids)})

    def add_action(self, src: str, el: dict, kind: str, dst: str | None, risky: bool, requires: list[str]) -> str:
        from axis.build.forms import field_action
        from axis.build.snapshot import locator_of
        loc = locator_of(el)
        slot = None
        if kind in ("type", "select"):
            kind, slot = field_action(el, {a.param_slot.name for a in self.actions.values() if a.src_state == src and a.param_slot})
        ek = M.element_key_of(loc)
        aid = M.action_id_of(src, kind, ek)
        risk = M.Risk(irreversible="yes" if risky else "no", reason="오라클 지도: 정답 경로 걷기(ra_oracle_map)",
                      evidence=[M.Evidence(source="manual", detail="oracle map walk")])
        old = self.actions.get(aid)
        if old is not None:
            if dst and old.dst_state != dst and dst in self.new_states:
                self.actions[aid] = old.model_copy(update={"dst_state": dst, "dst_unknown_reason": None,
                                                           "requires": old.requires or requires})
                self.log.append({"rewire": aid, "from": old.dst_state, "to": dst})
            return aid
        a = M.Action(action_id=aid, src_state=src, dst_state=dst, dst_unknown_reason=None if dst else "not_executed_risky",
                     kind=kind, locator=loc, element_key=ek, param_slot=slot, requires=requires, risk=risk, observed_n=1,
                     region=el.get("region"), note="oracle map walk")
        self.actions[aid] = a
        self.log.append({"add": aid, "src": src, "dst": dst, "kind": kind, "name": el.get("name")})
        return aid


def observe(page) -> dict:
    from eval.env import OBSERVER_JS
    return page.evaluate(OBSERVER_JS, {})


def find_el(obs: dict, step: dict, goal_url: str | None = None) -> dict | None:
    """정답 경로 단계에 맞는 요소(보이는 것 먼저). 지금 화면으로 가는 링크(페이지 넘김의 현재 쪽 번호)는 뺀다.
    같은 이름 링크가 여럿이면(saesol '예약하기' 두 개) href가 정답 url에 맞는 것을 먼저(과제 정답 판정도 goal url로만 가름)."""
    if step.get("url") and not re.search(step["url"], T.path_of(obs["url"])):
        return None
    here = T.path_of(obs["url"])
    hits = [e for e in obs["elements"] if e.get("role") == step["role"] and re.search(step["name"], e.get("name") or "")
            and not (e.get("href") and T.path_of(e["href"]) == here) and "current" not in (e.get("states") or {})]
    vis = [e for e in hits if e["vis"].get("visible")]
    cand = vis or hits
    if goal_url and len(cand) > 1:
        cand = sorted(cand, key=lambda e: not (e.get("href") and re.search(goal_url, T.path_of(e["href"]))))
    return (cand or [None])[0]


def walk(aug: Aug, page, origin: str, task: dict, k: int = 0) -> dict:
    """정답 경로 routes[k]를 걸으며 지도 사본에 넣는다. -> {task, ok, steps, why, route}"""
    from eval.executor import act
    page.goto(origin + task.get("start", "/"))
    page.wait_for_timeout(300)
    o0 = observe(page)
    start = {"url": T.path_of(o0["url"]), "ui": o0["ui"], "signature": o0["signature"]}
    route = (task.get("routes") or [[]])[k]
    goal_action = task["goal"]["type"] == "action"
    pending: list[str] = []
    final_sid = None
    i, retries = 0, 0
    while i < len(route):
        step = route[i]
        obs = observe(page)
        el = find_el(obs, step, task["goal"].get("url"))
        if el is None and i > 0 and route[i - 1].get("url") and retries < 4:
            # 페이지 넘김 단계('^([23]|다음)$', url 조건)를 한 번 더(정답 항목이 더 뒤 쪽에 있음): 앞 단계를 다시 한다
            retries += 1
            i -= 1
            continue
        if el is None:
            return {"task": task["id"], "ok": False, "steps": i, "why": f"단계 {i} 요소 없음 {step}", "start": start}
        if el.get("role") in SELECT_ROLES and el.get("css") and el.get("tag") == "select":
            el = {**el, "options": page.evaluate("c => { const s = document.querySelector(c); "
                                                 "return s ? Array.from(s.options).map(o => o.label) : []; }", el["css"])}
        last = i == len(route) - 1
        # 정답 url에 맞는 화면(행동 목표의 출발 화면, 컬렉션 항목 상세 등)은 템플릿 상태를 다시 쓰지 않고 정확한 상태로
        gu = task["goal"]["url"]
        src = aug.state_for(obs, final=bool(re.search(gu, T.path_of(obs["url"]))))
        role = el.get("role")
        kind = "type" if role in TYPE_ROLES or el.get("tag") in ("input", "textarea") and role not in SELECT_ROLES else \
            "select" if role in SELECT_ROLES else "click"
        if last and goal_action:
            aid = aug.add_action(src, el, "click", None, True, pending)
            return {"task": task["id"], "ok": True, "steps": i + 1, "why": None, "start": start, "gold_key": [None, aid]}
        b = el["box"]
        act(page, task, {"role": role, "name": el.get("name"), "tag": el.get("tag"),
                               "x": b["x"] + b["w"] / 2, "y": b["y"] + b["h"] / 2})
        page.wait_for_timeout(200)
        i += 1
        if kind in ("type", "select"):
            pending.append(aug.add_action(src, el, kind, src, False, []))
            continue
        obs2 = observe(page)
        dst = aug.state_for(obs2, final=(last and not goal_action) or bool(re.search(gu, T.path_of(obs2["url"]))))
        final_sid = dst
        aug.add_action(src, el, "click", dst, False, pending)
        pending = []
    if goal_action:
        return {"task": task["id"], "ok": False, "steps": len(route), "why": "행동 목표인데 경로가 정답 버튼 전에 끝남", "start": start}
    return {"task": task["id"], "ok": T.state_matches(task["goal"], page.url, observe(page)["ui"]), "steps": len(route), "why": None,
            "start": start, "gold_key": [final_sid, None] if route else None}


def write_version(aug: Aug, site: str, out_root: Path, note: str) -> Path:
    gv = aug.gv
    if out_root.resolve() == SRC.resolve() or SRC.resolve() in out_root.resolve().parents or out_root.resolve() in gv.dir.resolve().parents:
        raise ValueError(f"오라클 지도를 원본 지도 자리에 쓰면 안 됨: {out_root}")
    vid = gv.manifest.version_id + "-oracle"
    vdir = out_root / site / vid
    if vdir.exists():
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True)
    if (gv.dir / "labels").exists():
        shutil.copytree(gv.dir / "labels", vdir / "labels")
    # 새(정확) 상태를 앞에: where_am_i가 같은 판정·점수면 목록 앞 상태를 고르므로, 정답 화면 자체를 본 새 상태가 템플릿 상태를 이기게
    states = [aug.states[s] for s in aug.states if s in aug.new_states] + [aug.states[s] for s in aug.states if s not in aug.new_states]
    actions = list(aug.actions.values())
    M.write_jsonl(vdir / "states.jsonl", states)
    M.write_jsonl(vdir / "actions.jsonl", actions)
    man = gv.manifest.model_copy(update={"version_id": vid, "parent_id": gv.manifest.version_id,
                                         "created_at": datetime.now(timezone.utc), "content_hash": M.content_hash(states, actions),
                                         "counts": M.Counts(states=len(states), actions=len(actions)), "notes": note})
    M.write_json(vdir / "manifest.json", man)
    (out_root / site / "ACTIVE").write_text(vid + "\n", encoding="utf-8")
    return vdir


def build(splits=("fresh", "fresh2", "fresh3"), src_kind: str = "llm", out_root: Path = OUT) -> dict:
    from playwright.sync_api import sync_playwright

    from eval.env import VIEWPORT
    from tests.fixtures import riverside_lib, saesol_gov
    serve = {"riverside-lib": riverside_lib.serve, "saesol-gov": saesol_gov.serve}
    report = {}
    for site, f in SITES.items():
        gv = M.load_version(M.resolve_active(SRC / src_kind / site))
        tasks = [t for t in T.load_tasks([T.TASK_DIR / f"{sp}_{f}.jsonl" for sp in splits])
                 if t["expected"] != "unreachable" and needs_oracle(t, gv)]
        aug = Aug(gv)
        srv, origin = serve[site]()
        walks = []
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                for t in tasks:
                    for k in range(len(t.get("routes") or [[]])):     # 첫 경로가 안 걸리면 다음 정답 경로
                        ctx = b.new_context(viewport=VIEWPORT, locale="en-GB")
                        page = ctx.new_page()
                        page.on("dialog", lambda d: d.dismiss())
                        try:
                            w = {**walk(aug, page, origin, t, k), "route": k}
                        except Exception as e:  # noqa: BLE001
                            w = {"task": t["id"], "ok": False, "why": repr(e)[:200], "route": k}
                        ctx.close()
                        if w["ok"] or k == len(t.get("routes") or [[]]) - 1:
                            walks.append(w)
                            break
                b.close()
        finally:
            srv.shutdown()
        vdir = write_version(aug, site, out_root, f"oracle map (eval/ra_oracle_map.py): 정답 경로 {len(tasks)}개를 걸어 넣음, 원본 {gv.manifest.version_id}")
        # 검사: 새 지도에서 과제 정답을 찾고 plan()이 start에서 나오나
        from axis.serve.store import load_site, locate, plan_src
        sm = load_site(out_root / site)
        for w in walks:
            t = next(x for x in tasks if x["id"] == w["task"])
            loc = T.locate_gold(t, sm.gv)
            src = plan_src(sm, locate(sm, w.pop("start"))) [0] if w.get("start") else sm.entry
            w["gold_keys_after"] = len(loc["keys"])
            w["plan_after"] = any(M.plan(sm.gv, sm.G, src, goal_state=gs, goal_action=ga, k=1) for gs, ga in loc["keys"])
        report[site] = {"version": vdir.name, "tasks": len(tasks), "new_states": len(aug.new_states),
                        "added_actions": sum("add" in x for x in aug.log), "rewired": sum("rewire" in x for x in aug.log),
                        "walks": walks}
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--splits", nargs="+", default=["fresh", "fresh2", "fresh3"])
    ap.add_argument("--src", default="llm", choices=["llm", "base"])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--report", default=str(ROOT / "results" / "reachable-analysis" / "oracle_map_build.json"))
    a = ap.parse_args(argv)
    rep = build(tuple(a.splits), a.src, Path(a.out))
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    for site, r in rep.items():
        ok = sum(w["ok"] for w in r["walks"])
        pl = sum(bool(w.get("plan_after")) for w in r["walks"])
        print(f"{site}: 과제 {r['tasks']}, 걷기 성공 {ok}, plan 나옴 {pl}, 새 상태 {r['new_states']}, 새 행동 {r['added_actions']}, 도착 바꿈 {r['rewired']}")
        for w in r["walks"]:
            if not w["ok"] or not w.get("plan_after"):
                print("  ", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
