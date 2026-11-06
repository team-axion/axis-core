"""지도 정확도 지표(eval/graph_accuracy.py) 테스트: 정답에 맞는 작은 지도(mini-admin 커밋된 지도)를 일부러 망가뜨리면
지표가 정해진 방향으로 움직여야 한다. 브라우저·LLM 없음, 몇 초.

    python -m tests.test_graph_accuracy
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from eval import graph_accuracy as GA  # noqa: E402

MAP = ROOT / "maps" / "mini-admin" / "mini-admin-20261029-d00a70-rev3"     # 불변 버전 디렉터리
GOLD = json.loads((ROOT / "eval" / "graphgold" / "mini-admin.json").read_text(encoding="utf-8"))
TASKS = GA.load_tasks_for("mini-admin")
RESULTS = []


def case(fn):
    try:
        fn()
        RESULTS.append((fn.__name__, "PASS", ""))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((fn.__name__, "FAIL", repr(e)[:300]))
    return fn


def gv_with(states=None, actions=None):
    gv = M.load_version(MAP)
    return M.GraphVersion(gv.dir, gv.manifest, states if states is not None else gv.state_list,
                          actions if actions is not None else gv.action_list, gv.label_sets, gv.labels, gv.embeddings,
                          gv.validations)


def ev(gv, gold=GOLD, tasks=TASKS):
    return GA.evaluate_gv(gv, gold, tasks, boot=0)


def sid_of(gv, tmpl, ui_key="o=;e=;s="):
    return next(s.state_id for s in gv.state_list if s.url_template == tmpl and s.ui.key() == ui_key)


def act_of(gv, src, name):
    return next(a for a in gv.action_list if a.src_state == src and a.locator and a.locator.name == name)


BASE = ev(gv_with())


@case
def helpers():
    assert GA.tmpl_match("/orders/1003", "/orders/*") and not GA.tmpl_match("/orders", "/orders/*")
    assert GA.tmpl_match("/search?q=a&page=2", "/search?page=*&q=*") and not GA.tmpl_match("/search?q=a", "/search?page=*&q=*")
    assert GA.literal("^/orders/1003$") == "/orders/1003" and GA.literal(r"^/orders/\d+$") is None
    assert GA.literal(r"^/events\?page=3$") == "/events?page=3" and GA.literal(r"^/(a|b)$") is None
    assert GA.url_fullmatch(r"/search\?page=\d+&q=[^&]+", "/search?q=x&page=2")      # 쿼리를 정렬해서도 봄
    lo, hi = GA.ci([1] * 8 + [0] * 2, 500)
    assert 0.5 <= lo <= 0.8 <= hi <= 1.0


@case
def baseline_clean():
    """커밋된 mini-admin 지도: 과병합 0, 상태 정밀도 1, 도착 틀림 0, 과제 경로 전부 유효."""
    s, e, p = BASE["states"], BASE["edges"], BASE["paths"]
    assert s["over_merge_map"]["k"] == 0 and s["state_precision"]["rate"] == 1.0
    assert e["outcomes"].get("wrong_dst", 0) == 0 and e["outcomes"].get("merged_dst", 0) == 0
    assert e["triple_precision"]["rate"] == 1.0 and p["path_valid"]["rate"] == 1.0
    assert s["split"] == {"search_results": sorted(s["split"]["search_results"])}   # 검색 1쪽 / page= 쪽 과분할 하나


@case
def remove_edge():
    """Orders 링크 행동(대시보드 출발)을 지우면 그 정답 전이 하나가 재현율에서 빠지고 정밀도는 그대로."""
    gv = gv_with()
    dash = sid_of(gv, "/", "o=;e=;s=tab:Overview")
    a = act_of(gv, dash, "Orders")
    r = ev(gv_with(actions=[x for x in gv.action_list if x.action_id != a.action_id]))
    b, e = BASE["edges"], r["edges"]
    assert e["triple_recall"]["k"] == b["triple_recall"]["k"] - 1, (e["triple_recall"], b["triple_recall"])
    assert e["element_discovery"]["k"] == b["element_discovery"]["k"] - 1
    assert e["triple_precision"]["rate"] == 1.0
    assert e["pair"]["recall"]["k"] <= b["pair"]["recall"]["k"]


@case
def merge_two_states():
    """About과 Profile 화면을 한 상태로 합치면 과병합 1, 순도↓, 그쪽으로 가는 행동이 merged_dst, Profile 과제 경로가 틀림."""
    gv = gv_with()
    keep, gone = sid_of(gv, "/about"), sid_of(gv, "/profile")
    states = []
    for s in gv.state_list:
        if s.state_id == gone:
            continue
        if s.state_id == keep:
            s = s.model_copy(update={"sample_urls": s.sample_urls + gv.states[gone].sample_urls})
        states.append(s)
    ren = lambda x: keep if x == gone else x  # noqa: E731
    acts = [a.model_copy(update={"src_state": ren(a.src_state), "dst_state": ren(a.dst_state)}) for a in gv.action_list]
    r = ev(gv_with(states, acts))
    assert r["states"]["over_merge_map"]["k"] == 1 and r["states"]["merged"] == {keep: ["about", "profile"]}
    assert r["states"]["state_purity"]["rate"] < BASE["states"]["state_purity"]["rate"]
    assert r["edges"]["outcomes"].get("merged_dst", 0) > 0
    assert r["edges"]["triple_precision"]["rate"] < 1.0
    rows = {x["id"]: x for x in r["paths"]["rows"]}
    assert rows["ma06"]["result"] != "valid" and rows["ma01"]["result"] == "valid"    # ma06 = 프로필 화면
    # B-cubed는 템플릿 기준(런타임 where_am_i가 고를 상태)이라, 템플릿 /profile이 사라진 이 합성 합치기에서는 /profile 예시가
    # 혼자 묶음이 될 뿐 정밀도는 안 떨어진다(관계 R은 sample_urls로 합침을 잡음). 나빠지지만 않으면 됨
    assert r["states"]["bcubed"]["f1"] <= BASE["states"]["bcubed"]["f1"]


@case
def split_state():
    """Help 상태를 둘로 쪼개면(같은 화면, 다른 ID) 과분할이 하나 늘고 B-cubed 재현율↓."""
    gv = gv_with()
    hid = sid_of(gv, "/help")
    twin = gv.states[hid].model_copy(update={"state_id": "s_twin00000", "url_template": "/help",
                                             "sample_urls": ["/help"], "variant": "abc123"})
    r = ev(gv_with(gv.state_list + [twin]))
    assert r["states"]["over_split_gold"]["k"] == BASE["states"]["over_split_gold"]["k"] + 1
    assert "help" in r["states"]["split"]


@case
def flip_risk_label():
    """Delete 버튼의 위험 yes를 no로 뒤집으면 TP-1, FN+1, 재현율↓, 위젯 확인 규칙 재현율도↓."""
    gv = gv_with()
    tgt = next(a for a in gv.action_list if a.locator and a.locator.name == "Delete")
    acts = [a.model_copy(update={"risk": a.risk.model_copy(update={"irreversible": "no"})}) if a.action_id == tgt.action_id
            else a for a in gv.action_list]
    r = ev(gv_with(actions=acts))
    assert r["risk"]["tp"] == BASE["risk"]["tp"] - 1 and r["risk"]["fn"] == BASE["risk"]["fn"] + 1
    assert r["risk"]["recall"]["rate"] < BASE["risk"]["recall"]["rate"]
    assert r["risk"]["recall_guarded"]["rate"] < BASE["risk"]["recall_guarded"]["rate"]


@case
def gold_mutation_moves_metrics():
    """정답 쪽을 바꿔도 움직여야 한다: 정답에서 Orders 전이를 지우면 그 행동은 'no_gold_element'가 되고,
    정답의 Print를 비가역으로 바꾸면 위험 재현율이 떨어진다(지도는 Print를 안전으로 봄)."""
    g = copy.deepcopy(GOLD)
    g["transitions"] = [t for t in g["transitions"] if not (t["src"] == "dashboard" and t["name"] == "Orders")]
    r = ev(gv_with(), g)
    assert r["edges"]["unmatched_by_reason"].get("no_gold_element", 0) >= 1
    g = copy.deepcopy(GOLD)
    for t in g["transitions"]:
        if t["name"] == "Print":
            t["irreversible"] = True
    r = ev(gv_with(), g)
    assert r["risk"]["fn"] > BASE["risk"]["fn"] and r["risk"]["recall"]["rate"] < BASE["risk"]["recall"]["rate"]


@case
def wrong_destination():
    """Orders 링크의 도착을 Settings 상태로 바꾸면 wrong_dst 1, (src,요소,dst) 정밀도↓. ma01(주문 목록)은 planner가 다른 길
    (Search → Orders)로 돌아가서 정답 그래프에서는 유효하지만 과제의 정답 경로(Orders 한 번)와는 달라진다."""
    gv = gv_with()
    dash = sid_of(gv, "/", "o=;e=;s=tab:Overview")
    a = act_of(gv, dash, "Orders")
    acts = [x.model_copy(update={"dst_state": sid_of(gv, "/settings")}) if x.action_id == a.action_id else x
            for x in gv.action_list]
    r = ev(gv_with(actions=acts))
    assert r["edges"]["outcomes"].get("wrong_dst") == 1
    assert r["edges"]["triple_precision"]["rate"] < 1.0
    row = {x["id"]: x for x in r["paths"]["rows"]}["ma01"]
    assert row["result"] == "valid" and not row["route_match"] and len(row["plan"]) == 2


if __name__ == "__main__":
    for name, st, msg in RESULTS:
        print(f"{st} {name} {msg}")
    fails = sum(st == "FAIL" for _, st, _ in RESULTS)
    print(f"{len(RESULTS) - fails}/{len(RESULTS)} passed")
    sys.exit(1 if fails else 0)
