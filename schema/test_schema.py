"""
스키마 검증 테스트. pytest로 돌려도 되고, pytest가 없으면 `python test_schema.py`로 돈다.
예시 지도 maps/demo-shop/v0 가 (1) 로드되고 (2) 검증을 통과하고 (3) 경로 질의가 기대대로 나오는지,
그리고 검증기가 깨진 지도를 실제로 잡아내는지 본다.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from models import (STEP_EVENTS_DDL, VOLATILE_REGION_RATIO, Action, GraphVersion, GuideSession, LandmarkStep, Latency,
                    Locator, ParamSlot, Signature, Stability, State, StepEvent, UIState, action_id_of, compare_signatures,
                    compare_versions, content_signature, derive_edge_delete, element_key_of, entry_point_coverage,
                    insert_session, insert_step_event, is_stable, load_embeddings, load_version, plan, resolve_active,
                    short_hash, state_id_of, to_dot, to_networkx, validate, where_am_i, write_jsonl)

HERE = Path(__file__).parent
SITE = HERE / "maps" / "demo-shop"
IDS = json.loads((SITE / "ids.v0.json").read_text())
S, A = IDS["states"], IDS["actions"]
inv_a = {v: k for k, v in A.items()}


def names(p):
    return [inv_a[x] for x in p.action_ids]


def _load():
    gv = load_version(resolve_active(SITE))
    return gv, to_networkx(gv)


def test_load_and_validate():
    t0 = time.perf_counter()
    gv, G = _load()
    ms = (time.perf_counter() - t0) * 1000
    rep = validate(gv)
    print(f"  load+graph {ms:.1f} ms, nodes={G.number_of_nodes()} edges={G.number_of_edges()} "
          f"unknown_dst={G.graph['unknown_dst_actions'].__len__()}")
    print(f"  errors={rep.errors} warnings={rep.warnings}")
    print(f"  unknown_dst_rate={rep.metrics['unknown_dst_rate']} by_reason={rep.metrics['unknown_dst_by_reason']} "
          f"reachable={rep.metrics['reachable_states']}/{rep.metrics['states']} is_dag={rep.metrics['is_dag(excl. self-loops)']}")
    assert rep.ok and not rep.warnings
    assert rep.metrics["states"] == 7 and rep.metrics["actions"] == 13   # rev2: +open_recommended (12 -> 13)
    assert rep.metrics["unknown_dst"] == 2 and rep.metrics["reachable_states"] == 7
    assert G.number_of_edges() == 11          # 13 - dst unknown 2
    assert ms < 200


def test_shortest_path_home_to_order():
    gv, G = _load()
    p = plan(gv, G, S["home"], goal_state=S["order"])[0]
    print("  home->order:", names(p), "cost", p.cost)
    assert names(p) == ["orders_from_header", "view_order"]
    assert p.steps[-1].slot == "order_row"     # 마지막 단계는 런타임에 주문 행을 묶어야 함


def test_alternative_path_same_state():
    gv, G = _load()
    ps = plan(gv, G, S["home"], goal_state=S["orders"], k=3)
    print("  home->orders k=3:", [names(p) for p in ps])
    assert [names(p) for p in ps] == [["orders_from_header"], ["account_from_header", "orders_from_sidenav"]]


def test_reroute_after_detour():
    gv, G = _load()
    p = plan(gv, G, S["account"], goal_state=S["order"])[0]   # 사용자가 '내 계정'으로 새버린 경우
    print("  reroute account->order:", names(p))
    assert names(p) == ["orders_from_sidenav", "view_order"]


def test_form_requires_expansion():
    gv, G = _load()
    p = plan(gv, G, S["home"], goal_state=S["product"])[0]
    print("  home->product:", [(inv_a[s.action_id], s.kind, s.slot, s.prereq) for s in p.steps])
    assert names(p) == ["type_query", "submit_search", "open_product"]
    assert p.steps[0].prereq and p.steps[0].slot == "query"


def test_goal_is_irreversible_action():
    gv, G = _load()
    p = plan(gv, G, S["home"], goal_action=A["confirm_cancel"])[0]
    print("  home->confirm_cancel:", names(p), "ends_irreversible", p.ends_irreversible)
    assert names(p) == ["orders_from_header", "view_order", "open_cancel", "confirm_cancel"]
    assert p.ends_irreversible and p.steps[-1].dst is None
    # 비가역 행동은 중간 경유지로 안 쓰인다
    assert all(s.irreversible != "yes" for s in p.steps[:-1])


def test_labels_and_embeddings():
    gv, _ = _load()
    X, ids, meta = load_embeddings(gv, "ls-manual-0")
    assert X.shape == (len(ids), meta.dim) and np.allclose(np.linalg.norm(X, axis=1), 1, atol=1e-5)
    goal_labels = [l for l in gv.labels if l.action_id == A["confirm_cancel"]]
    print("  labels", len(gv.labels), "emb", X.shape, "label->goal action:", [l.text for l in goal_labels])
    assert goal_labels


def test_entry_point_coverage():
    gv, _ = _load()
    cov = entry_point_coverage(gv, ["/sales/order/history/", "/sales/order/view/order_id/000000999",
                                    "/checkout/cart/"])
    print("  entry_point_coverage", round(cov, 3))
    assert abs(cov - 2 / 3) < 1e-9


def _copy_v0(tmp: Path) -> Path:
    dst = tmp / "demo-shop"
    shutil.copytree(SITE, dst)
    return dst / "v0"


def test_validator_catches_broken_maps():
    base = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(dir=base) as td:
        v = _copy_v0(Path(td))
        lines = (v / "actions.jsonl").read_text().splitlines()
        # 1) dst를 없는 상태로 바꾸고 2) 행 하나를 복제
        d = json.loads(lines[4]); d["dst_state"] = "s_doesnotexist"
        lines[4] = json.dumps(d)
        lines.append(lines[0])
        (v / "actions.jsonl").write_text("\n".join(lines) + "\n")
        rep = validate(load_version(v))
        codes = sorted({e.split()[0] for e in rep.errors})
        print("  broken map error codes:", codes)
        assert {"E_DANGLING_DST", "E_DUP_ACTION", "E_CONTENT_HASH", "E_COUNTS"} <= set(codes)
    # 3) 모델 수준 거부: dst null인데 사유 없음 / 입력값 저장 시도
    good = json.loads((SITE / "v0" / "actions.jsonl").read_text().splitlines()[0])
    for bad, why in [({**good, "dst_state": None}, "dst null without reason"),
                     ({**good, "param_slot": {**good["param_slot"], "value": "my secret query"}}, "typed value stored")]:
        try:
            Action.model_validate(bad)
            raise AssertionError(f"accepted: {why}")
        except ValidationError as ex:
            print(f"  rejected ({why}): {ex.errors()[0]['type']}")


def test_noise_derived_version():
    gv, _ = _load()
    base = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(dir=base) as td:
        root = Path(td) / "demo-shop"
        shutil.copytree(SITE, root)
        vdir = derive_edge_delete(gv, root, rate=0.2, seed=7, version_id="v0-noise-ed20-s7")
        gv2 = load_version(vdir)
        rep = validate(gv2)
        print(f"  derived {gv2.manifest.version_id} parent={gv2.manifest.parent_id} "
              f"actions {len(gv.action_list)}->{len(gv2.action_list)} errors={rep.errors} "
              f"warnings={rep.warnings}")
        assert rep.ok and gv2.manifest.parent_id == "v0" and gv2.manifest.builder.method == "noise-injected"


def test_step_event_sqlite_roundtrip():
    conn = sqlite3.connect(":memory:")
    conn.executescript(STEP_EVENTS_DDL)
    now = datetime(2026, 11, 1, tzinfo=timezone.utc)
    insert_session(conn, GuideSession(session_id="sess1", started_at=now, site="demo-shop", version_id="v0",
                                      label_set="ls-manual-0", mode="map", client="simulator",
                                      query="주문 취소하고 싶어", goal_action_id=A["confirm_cancel"]))
    insert_step_event(conn, StepEvent(session_id="sess1", step_idx=0, ts=now, expected_state=S["home"],
                                      observed_state=S["home"], locate_verdict="same", action_id=A["orders_from_header"],
                                      ground_result="exact", ground_via="role_name", tier="green", user_did="followed",
                                      latency=Latency(capture_ms=120, locate_ms=3, llm_ms=900, total_ms=1100),
                                      llm_calls=1, tokens_in=850, tokens_out=40))
    insert_step_event(conn, StepEvent(session_id="sess1", step_idx=1, ts=now, expected_state=S["orders"],
                                      observed_state=S["account"], locate_verdict="different", outcome="replan",
                                      error_class="user", user_did="other"))
    row = conn.execute("SELECT count(*), sum(llm_calls), group_concat(outcome) FROM step_events").fetchone()
    print("  sqlite rows/llm_calls/outcomes:", row)
    assert row == (2, 1, "ok,replan")


def test_dot_export():
    gv, _ = _load()
    dot = to_dot(gv)
    assert dot.startswith("digraph") and "color=red" in dot


# ───────────────────────── rev2: volatile 영역 / stability / ui.selected / 재빌드 안정성 ─────────────────────────
RECO_KEY = "main>region:Recommended for you"
RECO = [LandmarkStep(role="main"), LandmarkStep(role="region", name="Recommended for you")]


def test_volatile_region_in_demo_map():
    gv, G = _load()
    home = gv.states[S["home"]]
    a = gv.actions[A["open_recommended"]]
    rep = validate(gv)
    print(f"  home.volatile_regions={home.volatile_regions} parts={sorted(home.signature.parts)}")
    print(f"  open_recommended region={a.region} slot={a.param_slot.source} stability={a.stability.seen}/{a.stability.loads}"
          f" weight={G[a.src_state][a.dst_state][a.action_id]['weight']} builder.config={gv.manifest.builder.config}")
    assert home.volatile_regions == [RECO_KEY] and RECO_KEY in home.signature.parts
    assert a.region == RECO_KEY and a.param_slot.source == "collection_item"
    assert rep.metrics["states_with_volatile_regions"] == 1 and rep.metrics["actions_with_stability"] >= 5
    assert gv.manifest.builder.config["stability_threshold"] == 0.8 and gv.manifest.builder.config["loads_per_page"] == 5
    assert not rep.warnings


def _observed_home_sig(home_sig: Signature, seed: int) -> Signature:
    """다시 로드한 홈 화면: 추천 영역 골격만 바뀜 (항목에 '세일' 배지 버튼이 생기거나 사라짐)."""
    pf = {k: list(v) for k, v in home_sig.part_features.items()}
    pf[RECO_KEY] = sorted(short_hash(f"{RECO_KEY}/reload{seed}/{i}", 8) for i in range(4))
    feats = sorted({f for fs in pf.values() for f in fs})
    return Signature(skeleton_hash=short_hash("\n".join(feats), 16), features=feats,
                     parts={k: short_hash("\n".join(v), 16) for k, v in pf.items()}, part_features=pf)


def test_where_am_i_ignores_volatile_regions():
    gv, _ = _load()
    home = gv.states[S["home"]]
    obs = _observed_home_sig(home.signature, seed=1)
    with_v = where_am_i(gv, "/", UIState(), obs)[0]
    without_v = where_am_i(gv, "/", UIState(), obs, use_volatile=False)[0]
    print(f"  ignore volatile: {with_v[1].verdict} by={with_v[1].by} jaccard={with_v[1].score} ignored={with_v[1].ignored}")
    print(f"  no ignore     : {without_v[1].verdict} by={without_v[1].by} jaccard={without_v[1].score} "
          f"differing={without_v[1].differing_parts}")
    assert with_v[0] == S["home"] and with_v[1].verdict == "same" and with_v[1].score == 1.0
    assert without_v[1].score < with_v[1].score and without_v[1].differing_parts == [RECO_KEY]
    # chrome(검색창 영역)이 바뀌면 volatile 무시와 상관없이 same이 아니어야 함
    bad = home.signature.model_copy(update={"parts": {**home.signature.parts, "banner>search": "0" * 16}})
    assert compare_signatures(home.signature, bad, home.volatile_regions).by != "parts"


def test_validator_warns_unstable_concrete_in_volatile_region():
    gv, _ = _load()
    def with_extra(stab, slot=None, name="Blue lamp"):
        loc = Locator(role="link", name=None if slot else name, name_match="slot" if slot else "masked", within=RECO,
                      css="section.reco li a")
        ek = element_key_of(loc, slot.name if slot else None)
        a = Action(action_id=action_id_of(S["home"], "click", ek), src_state=S["home"], dst_state=S["product"],
                   kind="click", locator=loc, element_key=ek, param_slot=slot, region=loc.region_key(), stability=stab)
        g = GraphVersion(gv.dir, gv.manifest, gv.state_list, gv.action_list + [a], {}, [], [], [])
        return [w for w in validate(g).warnings if w.startswith("W_VOLATILE_CONCRETE")]
    w_bad = with_extra(Stability(loads=5, seen=2))
    w_ok = with_extra(Stability(loads=5, seen=5), name="See all recommendations")
    w_slot = with_extra(Stability(loads=5, seen=2), slot=ParamSlot(name="x", source="collection_item", value_kind="item"))
    print(f"  seen 2/5 concrete -> {w_bad}\n  seen 5/5 concrete -> {w_ok}\n  collection_item -> {w_slot}")
    assert len(w_bad) == 1 and not w_ok and not w_slot
    try:
        Stability(loads=3, seen=4)
        raise AssertionError("seen > loads accepted")
    except ValidationError as ex:
        print(f"  rejected stability seen>loads: {ex.errors()[0]['type']}")


def test_ui_selected_and_current_rules():
    # 폼 값(체크박스/radio/native select)은 ui에 안 들어가므로 State를 안 바꾼다; aria-current는 ui.current(키 밖)
    a = UIState(selected=["tab:Reviews"])
    b = UIState(selected=["tab:Reviews"], current=["link:Inbox"])
    c = UIState(selected=["tab:Details"])
    print(f"  key(a)={a.key()} key(b)={b.key()} key(c)={c.key()}")
    assert a.key() == b.key() and a.key() != c.key()


# --- 재빌드 안정성 시뮬레이션: 홈 추천 영역이 로드마다 다른 상품 6개(40개 중 무작위)를 보여 준다 ---
POOL = [f"Product {chr(65 + i // 10)}{'xyzwvutsrq'[i % 10]} lamp" for i in range(40)]   # 숫자 없는 이름 (마스킹에 안 접히게)


def _simulate_build(base: GraphVersion, seed: int, collapse: bool, loads: int = 5, threshold: float = 0.8):
    """빌더 흉내. collapse=False: 지금 빌더처럼 한 번 로드해서 보인 추천 항목마다 구체 행동.
    collapse=True: loads번 로드, seen/loads < threshold면 불안정 -> 영역 슬롯 하나로 접음 (schema §2.2 규칙)."""
    import random
    rng = random.Random(seed)
    shown = [rng.sample(POOL, 6) for _ in range(loads if collapse else 1)]
    seen = Counter(n for load in shown for n in load)
    keep = [a for a in base.action_list if a.region != RECO_KEY]
    reco = []
    stable = {n for n, c in seen.items() if is_stable(Stability(loads=len(shown), seen=c), threshold)}
    unstable_ratio = 1 - len(stable) / len(seen)
    for n in sorted(seen):
        if collapse and n not in stable:
            continue
        loc = Locator(role="link", name=n, within=RECO, css="section.reco li a")
        ek = element_key_of(loc)
        reco.append(Action(action_id=action_id_of(S["home"], "click", ek), src_state=S["home"], dst_state=S["product"],
                           kind="click", locator=loc, element_key=ek, region=RECO_KEY,
                           stability=Stability(loads=len(shown), seen=seen[n])))
    if collapse and unstable_ratio > VOLATILE_REGION_RATIO:
        reco.append(base.actions[A["open_recommended"]])      # 영역 슬롯 = v0와 같은 action_id
    acts = keep + reco
    gv = GraphVersion(base.dir.parent / f"sim-{seed}", base.manifest, list(base.state_list), acts, {}, [], [], [])
    return gv, round(unstable_ratio, 3)


def test_compare_versions_rebuild_stability():
    gv, _ = _load()
    same = compare_versions(gv, gv)
    assert same["state_jaccard"] == 1.0 and same["action_jaccard"] == 1.0 and same["dst_agreement"] == 1.0
    naive_a, _ = _simulate_build(gv, 1, collapse=False)
    naive_b, _ = _simulate_build(gv, 2, collapse=False)
    col_a, ra = _simulate_build(gv, 1, collapse=True)
    col_b, rb = _simulate_build(gv, 2, collapse=True)
    n = compare_versions(naive_a, naive_b)
    c = compare_versions(col_a, col_b)
    v0c = compare_versions(gv, col_a)
    print(f"  WITHOUT collapse (1 load/build): actions {len(naive_a.action_list)} vs {len(naive_b.action_list)} -> {n}")
    print(f"  WITH collapse (5 loads, thr 0.8; unstable ratio {ra}/{rb}): actions {len(col_a.action_list)} vs "
          f"{len(col_b.action_list)} -> {c}")
    print(f"  v0 vs collapsed build#1: action_jaccard={v0c['action_jaccard']} dst_agreement={v0c['dst_agreement']}")
    assert n["action_jaccard"] < 0.85 and c["action_jaccard"] == 1.0 and v0c["action_jaccard"] == 1.0
    assert n["state_jaccard"] == c["state_jaccard"] == 1.0 and c["dst_agreement"] == 1.0



# ───────────────────────── rev3: 새 사유/종류/필드, hover where_am_i, 검증 경고, content_signature, 변환 ─────────────────────────
NAV = [LandmarkStep(role="navigation", name="Main")]


def _act(src, kind="click", dst=None, reason=None, role="link", name="Products", slot=None, css=None, **kw):
    loc = Locator(role=role, name=None if slot and kind == "click" else name,
                  name_match="slot" if slot and kind == "click" else "masked", within=NAV, css=css, **kw.pop("loc", {}))
    ek = element_key_of(loc, slot.name if slot else None)
    return Action(action_id=action_id_of(src, kind, ek), src_state=src, dst_state=dst, dst_unknown_reason=reason,
                  kind=kind, locator=loc, element_key=ek, param_slot=slot, **kw)


def _with(gv, actions=(), states=(), **man):
    m = gv.manifest.model_copy(update=man) if man else gv.manifest
    return GraphVersion(gv.dir, m, gv.state_list + list(states), gv.action_list + list(actions), {}, [], [], [])


def test_rev3_old_map_backward_compatible():
    gv, _ = _load()
    rep = validate(gv)
    print(f"  schema_rev={gv.manifest.schema_rev} excl_offsite={rep.metrics['unknown_dst_rate_excl_offsite']} "
          f"coverage_loss={rep.metrics['coverage_loss']}")
    assert gv.manifest.schema_rev is None and rep.ok and not rep.warnings
    assert rep.metrics["coverage_loss"] == {"post_navigation": 0, "robots": 0}
    assert rep.metrics["unknown_dst_rate_excl_offsite"] == round(1 / 12, 4)    # (2 unknown - 1 off_site) / (13 - 1)


def test_rev3_new_fields_roundtrip():
    home = S["home"]
    acts = [_act(home, dst=None, reason=r, name=f"Go {r}", note=f"memo {r}")
            for r in ("inferred_inplace", "click_failed", "new_tab", "post_navigation", "robots")]
    acts.append(_act(home, kind="hover", dst=home, name="Products", note="hover reveal"))
    acts.append(_act(home, dst=home, name="Shadow btn", role="button", css="button.x", loc={"shadow_path": ["my-app", "nav-bar"]}))
    acts.append(_act(home, kind="select", dst=home, role="radio", name="Express",
                     slot=ParamSlot(name="ship", source="option", value_kind="enum", options=["Express"], group="shipping")))
    base = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(dir=base) as td:
        write_jsonl(Path(td) / "a.jsonl", acts)
        back = [Action.model_validate(json.loads(x)) for x in (Path(td) / "a.jsonl").read_text().splitlines()]
    print(f"  {len(back)} actions round-tripped: {[(a.kind, a.dst_unknown_reason) for a in back]}")
    assert back == acts
    assert back[-2].locator.shadow_path == ["my-app", "nav-bar"] and back[-1].param_slot.group == "shipping"
    # shadow_path가 있으면 element_key에 들어간다(최상위 같은 이름 요소와 안 겹치게, 리뷰 반영)
    assert back[-2].element_key == element_key_of(back[-2].locator)
    assert back[-2].element_key != element_key_of(back[-2].locator.model_copy(update={"shadow_path": []}))
    try:
        _act(home, dst=home, note="x" * 301)
        raise AssertionError("note > 300 accepted")
    except ValidationError as ex:
        print(f"  rejected long note: {ex.errors()[0]['type']}")


def test_rev3_where_am_i_hover_state():
    gv, _ = _load()
    home = gv.states[S["home"]]
    hover_ui = UIState(expanded=["hover:link:Products"])
    menu_feats = [short_hash(f"menu/{i}", 8) for i in range(6)]
    hsig = Signature(skeleton_hash=short_hash("hover-sig", 16), features=sorted(home.signature.features + menu_feats))
    hs = State(state_id=state_id_of(home.url_template, hover_ui.key()), url_template=home.url_template, ui=hover_ui,
               title="Home + Products menu", signature=hsig)
    g = _with(gv, states=[hs])
    assert hover_ui.key() != UIState().key() and hover_ui.key_without_hover() == UIState().key()
    obs_hover = where_am_i(g, "/", UIState(), hsig)                 # 런타임은 hover 항목을 안 냄
    obs_base = where_am_i(g, "/", UIState(), home.signature)
    print(f"  menu open -> {[(sid, c.verdict, c.score) for sid, c in obs_hover]}")
    print(f"  menu closed -> {[(sid, c.verdict, c.score) for sid, c in obs_base]}")
    assert {sid for sid, _ in obs_hover} == {hs.state_id, home.state_id}
    assert obs_hover[0][0] == hs.state_id and obs_base[0][0] == home.state_id


def test_rev3_validator_warnings():
    gv, _ = _load()
    home, prod = S["home"], S["product"]
    opt = lambda o, **k: ParamSlot(name="f", source="option", value_kind="enum", options=o, **k)  # noqa: E731
    item = ParamSlot(name="row", source="collection_item", value_kind="item")
    cases = {
        "W_CHECKBOX_SHAPE": ([_act(home, kind="select", dst=home, role="checkbox", name="Agree", slot=opt(["on", "off"]))],
                             [_act(home, kind="select", dst=home, role="switch", name="Agree", slot=opt(["checked", "unchecked"]))]),
        "W_RADIO_SHAPE": ([_act(home, kind="select", dst=home, role="radio", name="Express", slot=opt(["Express", "Standard"]))],
                          [_act(home, kind="select", dst=home, role="radio", name="Express", slot=opt(["Express"], group="ship"))]),
        "W_SLOT_NO_CSS": ([_act(home, slot=item, dst=prod)], [_act(home, slot=item, dst=prod, css="ul.items > li > a")]),
        "W_HOVER_NOT_INPLACE": ([_act(home, kind="hover", dst=S["orders"])], [_act(home, kind="hover", dst=home)]),
    }
    for code, (bad, good) in cases.items():
        wb = [w for w in validate(_with(gv, bad, schema_rev=3)).warnings if w.startswith(code)]
        wg = [w for w in validate(_with(gv, good, schema_rev=3)).warnings if w.startswith(code)]
        print(f"  {code}: bad -> {wb}  good -> {wg}")
        assert len(wb) == 1 and not wg
    # W_SLOT_NO_CSS는 rev3 지도에서만
    assert not [w for w in validate(_with(gv, cases["W_SLOT_NO_CSS"][0])).warnings if w.startswith("W_SLOT_NO_CSS")]
    # 지표: 상태 하나, 행동 3개(off_site / post_navigation / 알려진 hover) -> excl_offsite = 1/2
    tiny = GraphVersion(gv.dir, gv.manifest, [gv.states[home]],
                        [_act(home, reason="off_site", name="Ext"), _act(home, reason="post_navigation", name="Search"),
                         _act(home, kind="hover", dst=home)], {}, [], [], [])
    mt = validate(tiny).metrics
    print(f"  tiny: unknown_dst_rate={mt['unknown_dst_rate']} excl_offsite={mt['unknown_dst_rate_excl_offsite']} "
          f"transition={mt['unknown_dst_rate_transition']} coverage_loss={mt['coverage_loss']}")
    assert mt["unknown_dst_rate_excl_offsite"] == 0.5 and mt["coverage_loss"] == {"post_navigation": 1, "robots": 0}
    assert mt["unknown_dst_rate_transition"] == round(2 / 3, 4)       # hover도 전이 종류
    only_off = GraphVersion(gv.dir, gv.manifest, [gv.states[home]], [_act(home, reason="off_site", name="Ext")], {}, [], [], [])
    assert validate(only_off).metrics["unknown_dst_rate_excl_offsite"] == 0.0


def test_rev3_element_key_frame_shadow():
    """iframe/shadow 안 요소는 최상위 같은 이름 요소와 element_key가 다르고, 경로가 비면 rev2 공식 그대로."""
    import models as M
    base = M.Locator(role="link", name="Home")
    fr = M.Locator(role="link", name="Home", frame_path=["iframe#content"])
    sh = M.Locator(role="link", name="Home", shadow_path=["x-app"])
    keys = {M.element_key_of(base), M.element_key_of(fr), M.element_key_of(sh)}
    assert len(keys) == 3, keys
    assert M.element_key_of(base) == M.short_hash("page|link|Home|0")


def test_rev3_content_signature():
    login = [("textbox", "Email"), ("textbox", "Password")]
    register = [("textbox", "First Name"), ("textbox", "Last Name"), ("textbox", "Email"), ("textbox", "Password")]
    a = content_signature(login)
    print(f"  login={a} register={content_signature(register)} empty={content_signature([])}")
    assert a == content_signature(list(reversed(login)) + login) and len(a) == 6
    assert content_signature([("textbox", "Address line 1")]) == content_signature([("textbox", "Address line 2")])
    assert a != content_signature(register) and a != content_signature([])


def _tree_digest(d: Path) -> str:
    return short_hash("".join(f"{p.relative_to(d)}:{short_hash(p.read_text(encoding='utf-8'), 16)}\n"
                              for p in sorted(d.rglob("*")) if p.is_file()), 16)


def test_rev3_migration_mini_admin():
    from migrate_rev3 import migrate
    src = HERE.parent / "maps" / "mini-admin" / "mini-admin-20261029-d00a70"
    base = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(dir=base) as td:
        old_dir = Path(td) / "mini-admin" / src.name
        shutil.copytree(src, old_dir)
        (old_dir.parent / "ACTIVE").write_text(src.name + "\n")
        before = _tree_digest(old_dir)
        ndir, changes = migrate(old_dir, activate=True, log=lambda *x: None)
        old, new = load_version(old_dir), load_version(ndir)
        rep_old, rep_new = validate(old), validate(new)
        print(f"  {ndir.name}: changes={dict(changes)} errors={rep_new.errors}")
        print(f"  by_reason old={rep_old.metrics['unknown_dst_by_reason']} new={rep_new.metrics['unknown_dst_by_reason']}")
        assert rep_new.ok and rep_new.warnings == rep_old.warnings
        assert set(new.states) == set(old.states) and set(new.actions) == set(old.actions)
        assert len(new.labels) == len(old.labels) and {l.label_id for l in new.labels} == {l.label_id for l in old.labels}
        m = new.manifest
        assert (m.parent_id, m.builder.method, m.schema_rev) == (src.name, "migrate", 3)
        assert not (ndir / "validation").exists() and not (ndir / "build_metrics.json").exists()
        assert _tree_digest(old_dir) == before and old.manifest.content_hash == load_version(old_dir).manifest.content_hash
        assert (old_dir.parent / "ACTIVE").read_text().strip() == ndir.name
        assert changes["off_site->new_tab"] > 0 and changes["not_executed_budget->inferred_inplace"] > 0
        try:
            migrate(old_dir, log=lambda *x: None)
            raise AssertionError("overwrote existing -rev3 dir")
        except FileExistsError:
            pass


def test_rev4_fields_and_backward_hash():
    from models import content_hash
    """rev4: Risk.gate / State.gate / auth_boundary / evidence dst_form·host_list 왕복, 기본값이면 content_hash에서 빠짐."""
    gv = load_version(HERE / "maps" / "demo-shop" / "v0")
    assert validate(gv).ok and content_hash(gv.state_list, gv.action_list) == gv.manifest.content_hash
    s0 = gv.state_list[0]
    s1 = State.model_validate({**s0.model_dump(), "gate": "auth"})
    assert State.model_validate_json(s1.model_dump_json()).gate == "auth"
    a0 = gv.action_list[0]
    a1 = Action.model_validate({**a0.model_dump(), "dst_state": None, "dst_unknown_reason": "auth_boundary",
                                "risk": {"irreversible": "no", "reason": "로그인", "gate": "auth",
                                         "evidence": [{"source": "host_list", "detail": "IdP host accounts.google.com"}]}})
    assert Action.model_validate_json(a1.model_dump_json()).risk.gate == "auth"
    try:
        State.model_validate({**s0.model_dump(), "gate": "login"})
        raise AssertionError("unknown gate accepted")
    except ValueError:
        pass
    # 기본값(gate None)이면 해시가 rev3와 같고, 채우면 달라진다
    assert content_hash([s0], [a0]) != content_hash([s1], [a0])
    # 검증기: 근거 없는 gate는 경고, auth_boundary는 사이트 밖으로 셈
    a2 = Action.model_validate({**a0.model_dump(), "risk": {"irreversible": "no", "gate": "pay", "evidence": []}})
    swap = lambda new: GraphVersion(gv.dir, gv.manifest.model_copy(update={"schema_rev": 4}), gv.state_list,  # noqa: E731
                                    [new if a.action_id == a0.action_id else a for a in gv.action_list], {}, [], [], [])
    rep = validate(swap(a2), check_ids=False)
    assert any(w.startswith("W_GATE_NO_EVIDENCE") for w in rep.warnings), rep.warnings
    rep1 = validate(swap(a1), check_ids=False)
    m = rep1.metrics
    assert m["gate"]["auth"] == 1 and m["unknown_dst_by_reason"].get("auth_boundary") == 1
    n, unk = m["actions"], m["unknown_dst"]
    off = m["unknown_dst_by_reason"].get("off_site", 0) + 1
    assert m["unknown_dst_rate_excl_offsite"] == round((unk - off) / (n - off), 4)


def test_rev4_migration_datago():
    """rev4 변환: 옛 data.go.kr 지도의 SSO(auth.data.go.kr 등) off_site → auth_boundary + gate auth, ID 그대로."""
    from migrate_rev4 import migrate
    src = HERE.parent / "maps" / "datago" / "datago-20261106-8023fa"
    if not src.exists():
        print("  SKIP (maps/datago 없음)")
        return
    base = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    with tempfile.TemporaryDirectory(dir=base) as td:
        old_dir = Path(td) / "datago" / src.name
        shutil.copytree(src, old_dir, ignore=shutil.ignore_patterns("validation"))
        ndir, changes = migrate(old_dir, log=lambda *x: None)
        old, new = load_version(old_dir), load_version(ndir)
        rep_old, rep_new = validate(old), validate(new)
        print(f"  {ndir.name}: changes={dict(changes)} errors={rep_new.errors} gate={rep_new.metrics['gate']}")
        assert rep_new.ok and set(new.states) == set(old.states) and set(new.actions) == set(old.actions)
        assert changes["off_site->auth_boundary"] >= 1 and rep_new.metrics["gate"]["auth"] == changes["off_site->auth_boundary"]
        assert new.manifest.schema_rev == 4 and new.manifest.builder.config["gates"] is False
        assert rep_new.metrics["unknown_dst_rate_excl_offsite"] == rep_old.metrics["unknown_dst_rate_excl_offsite"]


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as ex:  # noqa: BLE001
                fails += 1
                print(f"FAIL {name}: {type(ex).__name__}: {ex}")
    print(f"\n{'ALL PASSED' if not fails else f'{fails} FAILED'}")
    raise SystemExit(1 if fails else 0)
