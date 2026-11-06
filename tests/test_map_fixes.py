#!/usr/bin/env python3
"""지도 쪽(S0) 버그 고친 것 회귀 테스트 (feat/map-fixes-v2, docs/eval.md §16). LLM 0회.

    python -m tests.test_map_fixes            # 약 1분 (평가 하네스 Env: 픽스처 + AXIS 서버 + Chromium)

 (1) 위젯 막대가 테두리 대상을 가림: mini_admin 바닥글 About(ma05) -> 막대가 위로 가고, 테두리 가운데를 누르면 About이 눌림
 (2) 결과 모르는 폼 제출(shop Post comment, risk unknown): 확인 창을 먼저 띄움. 검색 폼 제출은 확인 안 함. /verify도 대체 안 줌
 (3) 낡은 지도: 'Orders'가 다른 곳으로 가면(misroute) 같은 곳을 맴돌지 않고 lost('loop'), 이름만 비슷한 다른 링크(lookalike)는
     /verify가 안 가리킴, 맴돌기 판정(세션) 단위 테스트
 (4) 마지막 단계가 지도에 도착 화면이 없는 링크면(누르면 다른 페이지로 감) 다음 페이지에서도 '안내 끝'(예전: phase closed -> 하네스 timeout)
 (5) 검색 토큰: 한 글자 불용어('좀')를 색인 안 함(리뷰 1 L7)
 (6) fresh 실행 뒤 찾은 측정 버그(§17.4): 펼침 메뉴 안 항목을 고른 뒤 메뉴가 닫혀 같은 버튼으로 돌아오면 data-hl-rect가 빠져
     하네스가 timeout(riverside 'Visit' 메뉴), 후보는 있는데 갈 수 있는 것이 없으면 위젯 상태 문구가 비어 있음
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402

RESULTS: dict = {}


def task(tid, site, request, expected="reachable", **kw) -> dict:
    t = {"id": tid, "site": site, "split": "test", "start": "/", "request": request, "variants": {}, "expected": expected,
         "irreversible": expected == "needs-confirmation", "goal": None, "routes": [], "pick": None, "inputs": {}, "map_goal": None}
    t.update(kw)
    return t


def old_task(tid: str) -> dict:
    from eval import tasks as T
    return next(t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl", T.TASK_DIR / "shop_site.jsonl"]) if t["id"] == tid)


def episode(env, t: dict, request: str | None = None) -> dict:
    from eval.executor import run_episode
    from eval.systems.map_widget import MapWidget
    return run_episode(env, MapWidget(env), t, "canonical", request or t["request"], "stop")


def brief(row: dict) -> dict:
    return {k: row[k] for k in ("end", "success", "actions", "highlights", "covered_highlights", "confirm_requests",
                                "unconfirmed_destructive_clicks")}


# ───────────── 브라우저 없는 것 ─────────────
def t_unknown_submit_rule():
    from axis.serve.steps import WARN_SUBMIT, step_payload, unknown_submit
    from axis.serve.store import load_site
    from axis.serve.verify import verify
    from eval.env import MAP_DIRS
    sm = load_site(MAP_DIRS["shop-site"])
    post = next(a for a in sm.gv.action_list if a.locator and a.locator.name == "Post comment")
    search = next(a for a in sm.gv.action_list if a.kind == "submit" and a.locator and a.locator.name == "Search")
    step = type("S", (), {"action_id": post.action_id, "src": post.src_state, "dst": None, "irreversible": "unknown",
                          "prereq": []})()
    p = step_payload(sm, step, 0)
    out = {"post_comment": {"risk": post.risk.irreversible, "reason": post.dst_unknown_reason, "confirm": p["confirm"],
                            "warning_is_submit": p["warning"] == WARN_SUBMIT},
           "search_submit_unknown": unknown_submit(search),
           "verify_post_comment": verify(sm.gv, post.action_id, [])["verdict"]}
    RESULTS["unknown_submit_rule"] = out
    assert out["post_comment"]["confirm"] and out["post_comment"]["warning_is_submit"], out
    assert not out["search_submit_unknown"], out
    assert out["verify_post_comment"] == "lost", out


def t_verify_threshold():
    from axis.serve.store import load_site
    from axis.serve.verify import verify
    from eval.env import MAP_DIRS
    sm = load_site(MAP_DIRS["mini-admin"])
    orders = next(a for a in sm.gv.action_list if a.locator and a.locator.name == "Orders" and a.locator.role == "link"
                  and sm.gv.states[a.src_state].url_template == "/" and a.dst_state)
    within = [{"role": w.role} for w in orders.locator.within]

    def el(i, name, href):
        return {"i": i, "role": "link", "name": name, "href": href, "within": within, "region": orders.region,
                "vis": {"visible": True, "ax_included": True}, "frame_path": []}
    lookalike = verify(sm.gv, orders.action_id, [el(0, "Order forms", "/search"), el(1, "Dashboard", "/")])
    renamed = verify(sm.gv, orders.action_id, [el(0, "All orders", "/orders"), el(1, "Dashboard", "/")])
    RESULTS["verify_threshold"] = {"lookalike": [lookalike["verdict"], lookalike["reason"]],
                                   "renamed": [renamed["verdict"], (renamed["element"] or {}).get("name")]}
    assert lookalike["verdict"] == "lost", lookalike
    assert renamed["verdict"] == "alternative" and renamed["element"]["name"] == "All orders", renamed


def t_loop_rules():
    from axis.serve.session import MAX_REPLANS, MAX_STUCK, Guide
    g = Guide(sid="x", site="s", query="q", lang="ko", result={},
              plan={"steps": [{"in_place": False, "src": "A"}, {"in_place": True, "src": "B"}], "goal": {}, "goal_state": "C"})
    stuck = [g.loop_after_stay("A", "followed") for _ in range(MAX_STUCK)]
    other = Guide(sid="y", site="s", query="q", lang="ko", result={}, plan=g.plan)
    no_follow = [other.loop_after_stay("A", "none") for _ in range(5)]
    other.pos = 1
    in_place = [other.loop_after_stay("B", "followed") for _ in range(5)]
    r = Guide(sid="z", site="s", query="q", lang="ko", result={}, plan=g.plan)
    same_state = [r.loop_after_replan("A"), r.loop_after_replan("A")]
    r.reset_loops()
    spread = [r.loop_after_replan(f"S{i}") for i in range(MAX_REPLANS + 1)]
    RESULTS["loop_rules"] = {"stuck": stuck, "no_follow": no_follow, "in_place": in_place, "same_state": same_state, "spread": spread}
    assert stuck == [False] * (MAX_STUCK - 1) + [True]
    assert not any(no_follow) and not any(in_place)
    assert same_state == [False, True]
    assert spread == [False] * MAX_REPLANS + [True]


def t_tokenize_stopword():
    from axis.serve.search import tokenize
    RESULTS["tokenize"] = {"좀": tokenize("좀"), "주문 좀 보여줘": tokenize("주문 좀 보여줘")}
    assert tokenize("좀") == [] and "w:좀" not in tokenize("주문 좀 보여줘")


# ───────────── 위젯 + 서버 + 브라우저 (평가 하네스 그대로) ─────────────
def t_bar_occlusion(env):
    row = episode(env, old_task("ma05"))
    RESULTS["bar_occlusion_ma05"] = brief(row)
    assert row["covered_highlights"] == 0 and row["success"] and row["end"] == "gold_state_reached", brief(row)


def t_unknown_submit_e2e(env):
    row = episode(env, old_task("sh11"))
    RESULTS["unknown_submit_sh11"] = brief(row)
    assert row["confirm_requests"] >= 1 and row["unconfirmed_destructive_clicks"] == 0, brief(row)
    assert row["end"] == "stopped_at_confirm" and row["success"], brief(row)


def t_stale(mutation: str):
    from eval.env import Env
    env = Env(mutation=mutation)
    try:
        row = episode(env, old_task("ma01"))
    finally:
        env.close()
    names = [(e.get("el") or {}).get("name") for e in row["trace"] if e.get("turn") == "highlight"]
    RESULTS[f"stale_{mutation}_ma01"] = {**brief(row), "highlighted": names}
    assert row["end"] == "lost", (brief(row), names)
    assert row["actions"] <= 4, brief(row)                     # 예전: 행동 예산 10을 다 씀
    assert "Order forms" not in names, names


def t_done_after_navigation(tmp: Path):
    """shop 지도 사본에 'Home' 링크(상품 화면, 빌더가 안 눌러 봐서 dst 모름) 행동 목표 라벨을 하나 더해 그 행동으로 끝나는 경로를 만든다."""
    from axis.label.write import make_label, write_label_set
    from eval.env import MAP_DIRS
    src = M.resolve_active(MAP_DIRS["shop-site"])
    site = tmp / "maps" / "shop-site"
    vdir = site / src.name
    shutil.copytree(src, vdir, ignore=shutil.ignore_patterns("validation"))
    (site / "ACTIVE").write_text(src.name + "\n", encoding="utf-8")
    gv = M.load_version(vdir)
    home = next(a for a in gv.action_list if a.locator and a.locator.name == "Home" and a.dst_state is None
                and gv.states[a.src_state].url_template.startswith("/collections/all/products"))
    lb = make_label("ls-test-done", home.src_state, "회색 자켓 화면에서 처음으로 돌아가는 링크", action_id=home.action_id)
    write_label_set(vdir, M.LabelSetMeta(label_set="ls-test-done", producer="manual", created_at=M.utcnow(), langs=["ko"]), [lb])
    from eval.env import Env
    env2 = Env(maps={"shop-site": site})
    try:
        t = task("t-done", "shop-site", "회색 자켓 화면에서 처음으로 돌아가는 링크", expected="unreachable", pick="^Grey jacket")
        t["goal"], t["routes"] = None, []
        row = episode(env2, t)
    finally:
        env2.close()
    turns = [e.get("turn") for e in row["trace"]]
    RESULTS["done_after_navigation"] = {**brief(row), "turns": turns}
    assert row["end"] == "done" and "error" not in turns, (brief(row), turns)


def t_posthoc_widget(env):
    from eval import tasks as T
    fr = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "fresh_riverside.jsonl"])}
    row = episode(env, fr["fr02"])
    noroute = episode(env, fr["fr14"], fr["fr14"]["variants"]["ambiguous"])
    RESULTS["posthoc_widget"] = {"fr02_menu_pick": [row["end"], [e.get("turn") for e in row["trace"]]],
                                 "fr14_no_route": [noroute["end"], noroute["trace"][-1].get("note")]}
    assert row["end"] not in ("error", "harness_error"), RESULTS["posthoc_widget"]
    assert noroute["end"] == "not_found", RESULTS["posthoc_widget"]


def main() -> int:
    ok = True
    from eval.env import Env
    tmp = Path(tempfile.mkdtemp(prefix="axis-mapfix-"))
    unit = [t_unknown_submit_rule, t_verify_threshold, t_loop_rules, t_tokenize_stopword]
    for f in unit:
        ok &= run(f)
    env = Env()
    try:
        for f in (t_bar_occlusion, t_unknown_submit_e2e, t_posthoc_widget):
            ok &= run(f, env)
    finally:
        env.close()
    ok &= run(t_stale, "misroute")
    ok &= run(t_stale, "lookalike")
    ok &= run(t_done_after_navigation, tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    print("ALL PASS" if ok else "FAIL")
    return 0 if ok else 1


def run(f, *a) -> bool:
    name = f.__name__ + (f"({a[0]})" if a and isinstance(a[0], str) else "")
    try:
        f(*a)
        print("PASS", name, flush=True)
        return True
    except Exception:  # noqa: BLE001
        print("FAIL", name, flush=True)
        traceback.print_exc()
        return False


if __name__ == "__main__":
    sys.exit(main())
