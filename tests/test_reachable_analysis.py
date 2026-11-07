#!/usr/bin/env python3
"""reachable 실패 분석 도구 테스트 (docs/reachable-analysis.md). LLM 0, 브라우저 0, 커밋된 지도만(eval/scratch 없어도 됨).

    python -m tests.test_reachable_analysis

1. 측정 버그 수정: fresh 계열(map_goal=null, 작성자가 지도를 안 봄)은 예전에 gold_keys_by_task가 전부 None이라
   has_map_gold=False / retrieval_rank=None이었다. 이제 보이는 정답을 지도에서 찾아 키를 준다. dev/test의 null(sh12, '지도에 없음'
   판정)과 unreachable은 그대로 None
2. tasks.locate_gold가 작성자 map_goal과 맞음(map_goal이 있는 과제 전부, 커밋된 지도) + 정규식 대표 주소(_literals)
3. 분류 규칙(classify) 경계 사례
4. 재현(replay): LLM 안 쓰는 BM25(S0)는 서버 plan_for_query와 같은 목표를 고름 + 캐시 없는 LLM 설정은 '캐시 없음'으로 표시(서버 안 부름)
5. 오라클 패치: goal 모드면 search_goals가 정답 키만 돌려주고, cands 모드면 그래프 목록 끝에 정답이 붙음
6. 오라클 지도 보조: 정답 경로 요소 찾기(같은 이름 링크면 href가 정답 url인 것, 지금 쪽 링크는 뺌), 넣을 과제 고르기
7. 표 보조: 과제 묶음 bootstrap 구간, S1 행동 태그, 하이브리드 규칙(R1/R3)
8. 실행기 끝까지: fresh3 한 에피소드를 eval.run으로 돌려 행에 has_map_gold=True, retrieval_rank=1이 찍힘(브라우저 약 10초)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from eval import tasks as T  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, fn):
    try:
        info = fn()
        RESULTS.append((name, True, info or ""))
        print(f"[PASS] {name} {info or ''}", flush=True)
    except Exception as e:  # noqa: BLE001  (다른 예외도 그 검사만 실패로 두고 다음 검사로)
        RESULTS.append((name, False, repr(e)[:300]))
        print(f"[FAIL] {name}: {e}", flush=True)


def _tasks(*files):
    return T.load_tasks([T.TASK_DIR / f for f in files])


def test_gold_keys_fix():
    from eval.run import gold_keys_by_task
    fresh = _tasks("fresh_riverside.jsonl", "fresh_saesol.jsonl", "fresh3_riverside.jsonl")
    gk = gold_keys_by_task(fresh)            # 커밋된 eval/maps 지도
    reach = [t for t in fresh if t["expected"] != "unreachable"]
    found = [t["id"] for t in reach if gk[t["id"]]]
    # 예전 코드: map_goal이 전부 null이라 0개였음
    assert len(found) >= 0.6 * len(reach), (len(found), len(reach))
    assert all(gk[t["id"]] is None for t in fresh if t["expected"] == "unreachable")
    assert gk["fr06"] and gk["f3r07"], (gk["fr06"], gk["f3r07"])            # /catalog/new, /lists/staff-picks 화면
    shop = _tasks("shop_site.jsonl")
    gs = gold_keys_by_task(shop)
    assert gs["sh12"] is None, gs["sh12"]       # test split의 null = 작성자 '지도에 없음' 판정 그대로
    assert all(gs[t["id"]] for t in shop if t.get("map_goal")), "map_goal 있는 과제는 예전처럼 키가 나옴"
    return f"fresh 정답 지도 키 {len(found)}/{len(reach)} (예전 0)"


def test_locate_vs_author():
    from axis.serve.store import load_site
    from eval.env import MAP_DIRS
    ts = [t for t in _tasks("mini_admin.jsonl", "mini_admin_ko.jsonl") if t.get("map_goal")]
    sms, agree = {}, 0
    for t in ts:
        sm = sms.setdefault(t["site"], load_site(MAP_DIRS[t["site"]]))
        loc = T.locate_gold(t, sm.gv)
        agree += bool(set(T.map_goal_keys(t, sm)) & set(loc["keys"]))
    assert agree == len(ts), f"{agree}/{len(ts)}"
    assert T._literals(r"^/about/phone$") == ["/about/phone"]
    assert T._literals(r"^/facility/(gym|rooms)$") == ["/facility/gym", "/facility/rooms"]
    assert T._literals(r"^/minwon/list(\?page=\d+)?$") == ["/minwon/list"]
    assert T._literals(r"^/events/\d+$") == []
    assert T._literals(r"^/facility/reserve\?f=gym-b$") == ["/facility/reserve?f=gym-b"]
    return f"mini-admin(+ko) map_goal 일치 {agree}/{len(ts)}"


def _ep(**kw):
    base = {"system": "B0", "task_issue": None, "gold_keys": [("s1", None)], "ga_result": "valid", "gold_where": "state",
            "gold_merged": False, "ga_weak": False, "cov_cause": None, "chosen": ("s1", None), "shortlist": [("s1", None)],
            "pick": 1, "end": "done", "pick_unmatched": False}
    return {**base, **kw}


def test_classify():
    from eval.reachable_analysis import classify
    assert classify(_ep(task_issue="unfair:x")) == ("e", "unfair:x")
    assert classify(_ep(ga_result="goal_not_in_map", gold_where="absent", cov_cause="wrong_dst"))[0] == "a"
    assert classify(_ep(gold_merged=True)) == ("a", "template_over_merge(chosen)")
    assert classify(_ep(gold_merged=True, chosen=("s9", None), shortlist=[("s9", None)], pick=1))[0] == "b"
    assert classify(_ep(chosen=None, shortlist=[])) == ("b", "lexical_empty")
    assert classify(_ep(chosen=None, pick=0)) == ("c", "llm_none")
    assert classify(_ep(chosen=("s9", None), shortlist=[("s9", None), ("s1", None)], pick=1)) == ("c", "llm_other")
    assert classify(_ep(system="S0", chosen=("s9", None), shortlist=[("s9", None), ("s1", None)], pick=None)) == ("c", "bm25_other_first")
    assert classify(_ep(chosen=("s9", None), shortlist=[("s9", None), ("s1", None)], pick=None)) == ("f", "llm_cache_miss_or_parse")
    assert classify(_ep(pick_unmatched=True)) == ("d", "collection_item_not_listed")
    assert classify(_ep(end="action_budget")) == ("d", "budget")
    assert classify(_ep(end="stopped_at_confirm")) == ("d", "confirm_wrong_element")
    assert classify(_ep(end="action_budget", select_loop=True)) == ("d", "harness_select_loop")
    assert classify(_ep(end="action_budget", home_restart=True)) == ("d", "replan_restart_loop")
    return "13 사례"


def test_replay():
    from axis.serve import store
    from axis.serve.store import load_site
    from eval import reachable_analysis as RA
    from eval.env import MAP_DIRS
    sm = load_site(MAP_DIRS["riverside-lib"])
    t = {x["id"]: x for x in _tasks("fresh3_riverside.jsonl")}["f3r07"]
    src = RA.start_state(sm, t["start"])
    r = RA.replay(sm, t["request"], src, RA.search_cfg("base", None))
    cands, chosen, plan, _ = store.plan_for_query(sm, t["request"], src, 5)
    assert r["chosen"] == store.goal_key(cands[chosen]["goal"]), (r["chosen"], chosen)
    assert r["pick"] is None and r["llm_cached"] is None
    import tempfile
    with tempfile.TemporaryDirectory() as d:     # 빈 캐시 + 죽은 LLM 주소 -> 캐시 없음, 어휘 결과로 물러남(서버 안 부름)
        g = RA.replay(sm, t["request"], src, RA.search_cfg("graph-fs", Path(d)))
        assert g["pick"] is None and g["llm_cached"] is False, g
        assert not any(Path(d).rglob("*.json")), "캐시에 새로 쓰면 안 됨"
    assert RA.start_state(sm, "/catalog/item/103") != sm.entry
    return f"S0 재현 = 서버 ({r['chosen']}), 빈 캐시 graph-fs = 캐시 없음 표시"


def test_oracle_patch():
    from axis.serve import store
    from axis.serve.store import load_site
    from eval import ra_oracle as RO
    from eval.env import MAP_DIRS
    from axis.serve.search import SearchConfig
    sm = load_site(MAP_DIRS["riverside-lib"])
    cfg = SearchConfig(graph_pick=True, graph_prompt="graph-v0fs")
    t = None
    for x in _tasks("fresh_riverside.jsonl", "fresh2_riverside.jsonl", "fresh3_riverside.jsonl"):
        ks = [tuple(k) for k in T.locate_gold(x, sm.gv)["keys"]] if x.get("goal") else []
        if ks:
            gl = store.graph_list(sm, store._lexical(sm, x["request"]), cfg.graph_states, cfg.graph_cap)
            if gl and not {store.goal_key(c["goal"]) for c in gl} & set(ks):
                t, keys = x, ks          # 패치 없는 그래프 목록에 정답이 없는 과제(그래야 '붙임'을 실제로 검사)
                break
    assert t, "정답이 그래프 목록 밖인 과제가 없음"
    gold = {(sm.site, t["request"]): keys}
    saved = (store.search_goals, store.graph_list, store._graph_pick)
    try:
        RO.patch("goal", gold)
        cands, chosen, plan, _ = store.plan_for_query(sm, t["request"], sm.entry, 5)
        assert [store.goal_key(c["goal"]) for c in cands] == keys[:5], cands
        assert store.plan_for_query(sm, "없는 요청", sm.entry, 5)[2] is None
        store.search_goals = saved[0]
        RO.patch("cands", gold)
        seen = {}

        def fake_ask(llm, msgs, parse, st, max_tokens):
            seen["msgs"] = msgs
            return 0
        orig_ask, store._ask = store._ask, fake_ask
        try:
            store.search_goals(sm, t["request"], 5, cfg, llm=object())
        finally:
            store._ask = orig_ask
        last = seen["msgs"][-1]["content"].splitlines()
        gtext = RO._cands(sm, keys)[0]["text"]
        assert any(gtext in ln for ln in last), "정답이 목록에 있어야 함"
    finally:
        store.search_goals, store.graph_list, store._graph_pick = saved
    return f"{t['id']}: goal 키 {len(keys)}개, 원래 그래프 목록 밖 정답이 cands 목록에 붙음"


def test_oracle_map_helpers():
    from axis.serve.store import load_site
    from eval import ra_oracle_map as OM
    from eval.env import MAP_DIRS

    def el(role, name, href=None, vis=True, states=None):
        return {"role": role, "name": name, "href": href, "vis": {"visible": vis}, "states": states or {}}
    obs = {"url": "http://x/facility/gym", "elements": [el("link", "예약하기", "http://x/facility/reserve?f=gym-a"),
                                                         el("link", "예약하기", "http://x/facility/reserve?f=gym-b")]}
    got = OM.find_el(obs, {"role": "link", "name": "^예약하기$"}, r"^/facility/reserve\?f=gym-b$")
    assert got["href"].endswith("gym-b"), got
    assert OM.find_el(obs, {"role": "link", "name": "^예약하기$"})["href"].endswith("gym-a")
    pages = {"url": "http://x/news/notice?page=2", "elements": [el("link", "2", "http://x/news/notice?page=2"),
                                                                el("link", "3", "http://x/news/notice?page=3")]}
    assert OM.find_el(pages, {"role": "link", "name": "^([2-4]|다음)$", "url": "^/news/notice"})["name"] == "3"
    assert OM.find_el(pages, {"role": "link", "name": "^2$", "url": "^/minwon"}) is None      # url 조건 안 맞음
    sm = load_site(MAP_DIRS["saesol-gov"])
    ts = {t["id"]: t for t in _tasks("fresh3_saesol.jsonl")}
    assert OM.needs_oracle(ts["f3s04"], sm.gv)          # 신청 상세는 지도에 없음
    return "find_el 4사례, needs_oracle"


def test_report_helpers():
    from eval import ra_report as RR
    vals = {("t1", v): 1 for v in "abcde"} | {("t2", v): 0 for v in "abcde"}
    m, lo, hi = RR.cluster_ci(vals)
    assert m == 0.5 and lo == 0.0 and hi == 1.0, (m, lo, hi)
    steps = [{"role": "searchbox", "name": "Search books", "text": "x", "on_route": True},
             {"role": "link", "name": "3", "text": None, "on_route": True},
             {"role": "link", "name": "Learning Python", "text": None, "on_route": False}]
    tags = RR.s1_behaviour(steps, {"pick": "^Learning Python$"})
    assert tags == ["사이트 검색창", "쪽 넘김", "목록에서 항목 이름으로 고름", "헛걸음 후 회복"], tags
    import json
    real = {i: json.loads((ROOT / f"results/final-v1/S1-rep{i}/results.json").read_text(encoding="utf-8")) for i in (1, 2, 3)}
    k = next(r for r in real[1]["rows"] if r["mode"] == "stop")
    b0 = [{"task": k["task"], "variant": k["variant"], "expected": k["expected"], "end": "not_found", "n_hl": 0, "success": False,
           "chosen_tmpl_star": False}]
    L, nums, per = RR.hybrid(b0)
    r1 = next(p for p in per if p["rule"] == "R1")
    r3 = next(p for p in per if p["rule"] == "R3")
    assert r1["deferred"] and r1["hybrid"] == k["success"], r1          # R1: '못 찾음'이면 S1 결과
    assert not r3["deferred"] and r3["hybrid"] is False, r3             # R3: 템플릿 목표가 아니면 지도 답 그대로
    return "cluster_ci, S1 태그, 하이브리드 R1/R3"


def test_e2e_has_map_gold():
    """실행기 끝까지: fresh3 f3r07 canonical 한 에피소드(S0, 커밋된 지도, 브라우저 약 10초) -> has_map_gold True, retrieval_rank 1."""
    import json
    import tempfile
    from eval import run as R
    with tempfile.TemporaryDirectory() as d:
        tf = Path(d) / "t.jsonl"
        tf.write_text(json.dumps({k: v for k, v in {x["id"]: x for x in _tasks("fresh3_riverside.jsonl")}["f3r07"].items()
                                  if k != "_file"}, ensure_ascii=False) + "\n", encoding="utf-8")
        assert R.main(["--systems", "S0", "--tasks", str(tf), "--split", "fresh3", "--variants", "canonical", "--workers", "1",
                       "--out", str(Path(d) / "out")]) == 0
        row = json.loads((Path(d) / "out" / "results.json").read_text(encoding="utf-8"))["rows"][0]
    assert row["has_map_gold"] is True and row["retrieval_rank"] == 1, (row["has_map_gold"], row["retrieval_rank"])
    return f"has_map_gold={row['has_map_gold']} retrieval_rank={row['retrieval_rank']} success={row['success']}"


def main() -> int:
    check("1 측정 버그 수정(gold_keys_by_task)", test_gold_keys_fix)
    check("2 locate_gold = 작성자 map_goal", test_locate_vs_author)
    check("3 분류 규칙", test_classify)
    check("4 재현", test_replay)
    check("5 오라클 패치", test_oracle_patch)
    check("6 오라클 지도 보조", test_oracle_map_helpers)
    check("7 표 보조", test_report_helpers)
    check("8 실행기 끝까지(has_map_gold, retrieval_rank)", test_e2e_has_map_gold)
    bad = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 통과" + (f", 실패: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
