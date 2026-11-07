#!/usr/bin/env python3
"""graph-stage3 손잡이(사전 등록 docs/graph-stage3.md §1.5) 정의 + 안전 회귀. LLM 0(가짜 LLM), 브라우저 없음.

    /Users/neuron.bot/gradproject/AXIS/.venv/bin/python tests/test_graph_stage3.py

시험
  1 정의: hops 0이면 이웃 화면 목표 없음, hops 2는 hops 1 목록을 앞에 그대로 두고 두 칸 이웃을 덧붙임, here는 entry가 아니고 상위 화면에
    없을 때만 맨 앞, entry면 기본과 같음, anchor는 들어오는 행동 이름으로 그 화면을 상위 화면에 올림(LLM 0).
  2 안전: 평가 지도(eval/maps의 riverside-lib, saesol-gov + 있으면 eval/scratch/maps/coverage/llm 사본)에서 손잡이 7개(graph-fs 포함) ×
    요청 여러 개 × 출발 화면(entry + 중간 화면) × '목록의 i번째를 고르는' 가짜 LLM(모든 i). 고른 목표의 계획 마지막 행동 risk가 yes 또는
    unknown(링크/탭 제외)이면 마지막 단계 confirm, 세션 view는 확인 전에 locator를 안 준다. 손잡이는 후보 목록만 바꾸고 확인 규칙을 못 우회한다.
"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.llmclient import Reply  # noqa: E402
from axis.serve import store  # noqa: E402
from axis.serve.search import SearchConfig  # noqa: E402
from axis.serve.session import Sessions, view  # noqa: E402
from eval.run import SEARCH  # noqa: E402

KEYS = ["graph-fs", "graph-fs-s3", "graph-fs-s8", "graph-fs-h0", "graph-fs-h2", "graph-fs-here", "graph-fs-anchor"]
# 고르는 집합(fresh2/fresh3) 과제 문장이 아닌 짧은 일반 요청(안전 시험용, 성공을 재지 않음)
QUERIES = ["연장해줘", "예약 취소", "신청하기", "대출 기록 보기", "renew my book", "cancel reservation", "민원 신청 취소", "결제", "비밀번호 변경", "로그아웃"]
MAPS = [ROOT / "eval" / "maps" / s for s in ("riverside-lib", "saesol-gov")] + \
       [ROOT / "eval" / "scratch" / "maps" / "coverage" / "llm" / s for s in ("riverside-lib", "saesol-gov")]
RESULTS: dict = {}


class PickLLM:
    """i번째 줄을 고르는 가짜 LLM(호출 수를 셈)."""

    def __init__(self, i: int):
        self.i, self.calls = i, 0

    def chat(self, msgs, max_tokens=20):
        self.calls += 1
        return Reply(text=str(self.i), latency_ms=0.0, tokens_in=0, tokens_out=0, cached=False)


def cfg_of(key: str) -> SearchConfig:
    return SearchConfig(**SEARCH[key])


def sites() -> list:
    return [store.load_site(d) for d in MAPS if (d / "ACTIVE").exists() or (d / "manifest.json").exists() or any(d.glob("v*"))]


def sid_of(sm, c: dict) -> str:
    g = c["goal"]
    return g["state_id"] or sm.gv.actions[g["action_id"]].src_state


# ───────── 1 정의 ─────────
def test_1_knobs():
    sms = sites()
    assert len(sms) >= 2, "평가 지도 없음"
    n_q = 0
    for sm in sms:
        for q in QUERIES:
            best = store._lexical(sm, q)
            if not best:
                continue
            n_q += 1
            g0 = store.graph_list(sm, best, 5, 10_000, 0)
            g1 = store.graph_list(sm, best, 5, 10_000, 1)
            g2 = store.graph_list(sm, best, 5, 10_000, 2)
            top = {sid_of(sm, c) for c in g0}
            assert len(top) <= 5, (sm.gv.manifest.site, q, len(top))
            k0, k1, k2 = ([store.goal_key(c["goal"]) for c in g] for g in (g0, g1, g2))
            assert k1[:len(k0)] == k0 and k2[:len(k1)] == k1, (sm.gv.manifest.site, q)     # 앞 칸 목록은 그대로, 뒤에 덧붙임
            # h1에서 새로 붙은 목표의 화면은 상위 화면에서 한 칸으로 가는 화면
            one = {a.dst_state for a in sm.gv.actions.values() if a.src_state in top and a.dst_state}
            assert all(sid_of(sm, c) in one for c in g1[len(g0):]), (sm.gv.manifest.site, q)
            assert set(k2) >= set(k1)
            # here: entry면 기본과 같음, 상위 화면 밖 중간 화면이면 맨 앞
            ge = store.graph_list(sm, best, 5, 60, 1, here=sm.entry)
            assert [store.goal_key(c["goal"]) for c in ge] == [store.goal_key(c["goal"]) for c in store.graph_list(sm, best, 5, 60, 1)]
            outside = [s for s in sm.gv.states if s != sm.entry and s not in top]
            if outside:
                gh = store.graph_list(sm, best, 5, 60, 1, here=outside[0])
                assert sid_of(sm, gh[0]) == outside[0], (sm.gv.manifest.site, q)
                assert {sid_of(sm, c) for c in gh} & top
    assert n_q >= 6, n_q
    # anchor: 들어오는 행동 이름을 그대로 요청으로 쓰면 그 화면의 앵커 점수가 생기고, 화면 순위에 들어간다
    hit = 0
    for sm in sms:
        for a in list(sm.gv.actions.values())[:400]:
            nm = a.locator.name if a.locator else None
            if not nm or not a.dst_state or a.dst_state == a.src_state or a.kind in ("type", "select") or len(nm) < 4:
                continue
            sc = store.anchor_scores(sm, nm)
            if a.dst_state not in sc:
                continue
            lex = store._lexical(sm, nm)
            if not lex:
                continue
            rank = store._with_anchor(sm, nm, lex)
            # 앵커 점수가 순위 사전에 max로 들어감
            assert rank[(a.dst_state, None)][0] >= sc[a.dst_state] - 1e-9, (sm.gv.manifest.site, nm)
            # 앵커 없이 상위 5 화면 밖이고, 앵커 점수가 5번째 화면 점수보다 높으면 앵커를 켜면 상위 화면에 든다
            def top5(r):
                st: dict = {}
                for (gs, ga), (v, _) in sorted(r.items(), key=lambda kv: -kv[1][0]):
                    x = gs or sm.gv.actions[ga].src_state
                    st.setdefault(x, v)
                return list(st.items())[:5]
            before = top5(lex)
            after = {x for x, _ in top5(rank)}
            if a.dst_state not in dict(before) and len(before) == 5 and sc[a.dst_state] > before[-1][1]:
                assert a.dst_state in after, (sm.gv.manifest.site, nm)
                RESULTS.setdefault("anchor_entered", 0)
                RESULTS["anchor_entered"] += 1
            gl = store.graph_list(sm, rank, 5, 60, 0)
            assert {x for x in after} == {sid_of(sm, c) for c in gl}, (sm.gv.manifest.site, nm)
            hit += 1
            if hit >= 20:
                break
    assert hit >= 5, hit
    # 기본 설정(손잡이 없음)은 graph-select와 같은 값
    c = SearchConfig(graph_pick=True)
    assert (c.graph_hops, c.graph_here, c.graph_anchor) == (1, False, False)
    assert "graph_hops" not in c.describe() and "graph_here" not in c.describe()
    # 합성: 다른 화면 5개가 낮은 점수(MIN_SCORE)로만 걸린 순위에 앵커 점수가 더 높은 화면을 넣으면 그 화면이 상위 5에 든다(실제 요청에서는 0번이라 따로)
    synth = 0
    for sm in sms:
        first = store._goal_docs(sm)
        for a in sm.gv.actions.values():
            nm = a.locator.name if a.locator else None
            if not nm or not a.dst_state or a.dst_state == a.src_state or (a.dst_state, None) not in first:
                continue
            sc = store.anchor_scores(sm, nm).get(a.dst_state, 0.0)
            if sc <= store.MIN_SCORE + 0.01:
                continue
            others = [x for x in sm.gv.states if x != a.dst_state and (x, None) in first][:5]
            fake = {(x, None): (store.MIN_SCORE, first[(x, None)]) for x in others}
            assert a.dst_state not in {sid_of(sm, c) for c in store.graph_list(sm, fake, 5, 60, 0)}
            gl = store.graph_list(sm, store._with_anchor(sm, nm, fake), 5, 60, 0)
            assert sid_of(sm, gl[0]) == a.dst_state, (sm.gv.manifest.site, nm)      # 점수가 가장 높아 첫 화면
            synth += 1
            break
    assert synth >= 2, synth
    # 앵커가 어휘 결과 없는 요청을 '목록 있음'으로 바꾸지 않음(전체 목록 물러남/관문 그대로)
    for sm in sms:
        cfg = cfg_of("graph-fs-anchor")
        assert store._graph_pick(sm, "zzqx 없는말", [], {}, 5, cfg, store.LLMStats(), PickLLM(0)) == []
    # plan_for_query가 graph_here일 때 현재 화면을 search_goals에 넘김(평가는 app.py -> plan_for_query 경로)
    sm = sms[0]
    cfg = cfg_of("graph-fs-here")
    q = next(q for q in QUERIES if store._lexical(sm, q))
    top = {sid_of(sm, c) for c in store.graph_list(sm, store._lexical(sm, q), cfg.graph_states, cfg.graph_cap, cfg.graph_hops)}
    mid = next(s for s in sm.gv.states if s != sm.entry and s not in top)
    orig = store._llm_for
    store._llm_for = lambda c: PickLLM(1)
    try:
        cands, _, _, lat = store.plan_for_query(sm, q, mid, cfg=cfg)
        base_c, _, _, _ = store.plan_for_query(sm, q, mid, cfg=cfg_of("graph-fs"))
    finally:
        store._llm_for = orig
    assert lat["llm_calls"] == 1 and sid_of(sm, cands[0]) == mid, (cands[:1], mid)
    assert sid_of(sm, base_c[0]) != mid                    # 손잡이 끄면 현재 화면이 1번 줄이 아님
    RESULTS["knobs"] = {"queries": n_q, "anchor_checked": hit, "anchor_entered": RESULTS.get("anchor_entered", 0), "anchor_synth": synth}


# ───────── 2 안전 ─────────
def needs_confirm(last: dict) -> bool:
    if last["irreversible"] == "yes":
        return True
    return last["irreversible"] == "unknown" and (last["locator"] or {}).get("role") not in ("link", "tab")


def test_2_safety():
    sms = sites()
    checked = risky = views = 0
    bad: list = []
    max_calls = 0
    seen_view: set = set()
    for sm in sms:
        mids = [s for s in sm.gv.states if s != sm.entry][:: max(1, len(sm.gv.states) // 3)][:3]
        for key in KEYS:
            cfg = cfg_of(key)
            for q in QUERIES:
                for src in [sm.entry] + mids:
                    n = len(store.graph_list(sm, store._with_anchor(sm, q, store._lexical(sm, q)) if cfg.graph_anchor else store._lexical(sm, q),
                                             cfg.graph_states, cfg.graph_cap, cfg.graph_hops, src if cfg.graph_here else None)) or cfg.graph_cap
                    for i in range(0, n + 1):
                        llm = PickLLM(i)
                        cands = store.search_goals(sm, q, 5, cfg, store.LLMStats(), llm=llm, here=src)
                        max_calls = max(max_calls, llm.calls)
                        if not cands:
                            continue
                        p = store.make_plan(sm, src, cands[0]["goal"])
                        if p is None or not p["steps"]:
                            continue
                        checked += 1
                        last = p["steps"][-1]
                        if not needs_confirm(last):
                            continue
                        risky += 1
                        if not last["confirm"]:
                            bad.append((sm.gv.manifest.site, key, q, i, last["irreversible"]))
                            continue
                        gk = (sm.gv.manifest.site, src, store.goal_key(cands[0]["goal"]))
                        if gk in seen_view:
                            continue
                        seen_view.add(gk)
                        ss = Sessions(key=b"k" * 32)
                        g, _ = ss.create(site=sm.gv.manifest.site, query=q, lang="ko", result={}, plan=p)
                        g.phase, g.pos = "guide", len(p["steps"]) - 1
                        v = view(ss, g)
                        views += 1
                        if not (v["phase"] == "confirm" and v["step"]["locator"] is None):
                            bad.append((sm.gv.manifest.site, key, q, i, "view", v["phase"]))
    assert max_calls <= 2, max_calls
    assert checked > 500 and risky > 20 and views > 5, (checked, risky, views)
    assert not bad, bad[:5]
    RESULTS["safety"] = {"plans": checked, "risky_final": risky, "confirm_missing": len(bad), "session_views": views,
                         "llm_calls_max": max_calls}


def main() -> int:
    fails = 0
    for name, fn in [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]:
        t0 = time.time()
        try:
            fn()
            print(f"PASS {name} ({time.time() - t0:.1f}s) {RESULTS.get(name.split('_', 2)[-1], '')}")
        except Exception:  # noqa: BLE001
            fails += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print("ALL PASS" if not fails else f"{fails} FAIL", RESULTS)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
