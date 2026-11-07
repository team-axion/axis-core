"""실사이트 재생 점검: 최종 방법(graph 모드 = `--search graph-fs`)을 **저장된** 실사이트 지도와 저장된 HAR 재생 기록만으로 (새 크롤 0, 새 HAR 0).

    python -m eval.realsite_replay realsite --out results/realsite-replay/realsite
    python -m eval.realsite_replay calib --split fresh3 --maps eval/scratch/maps/coverage/llm \
        --ref results/graph-stage3/fresh3/B0/results.json --out results/realsite-replay/calib/fresh3

HAR 캐시(eval/cache/realsite, git 무시)는 이 기계 어디에도 없다(decisions-log builder-v02 1, map-completeness 1). 그래서 두 층으로 잰다.

1. 지도 세계 재생(map-world): 서버 함수 그대로(`store.plan_for_query`, graph-fs 설정, LLM 1회/요청)로 목표를 고르고 계획을 만든 뒤,
   스크립트 사용자 규칙(eval/executor.py와 같음: 확인 없는 테두리는 누름, 확인 창이면 stop 모드에서 멈춤, 정답 행동/정답 화면이면 끝)을
   지도 위에서 따라간다. 클릭 결과 화면 = 지도 행동의 dst. 채점 함수도 하네스 것(T.on_route / is_gold_action / state_matches,
   executor.destructive)을 쓴다. 실사이트 위험 클릭 정의 = eval/realsite.py RISKY_NAME(넓은 정의, 하네스와 같음).
2. 기록 대조(trace-grounded): 같은 과제의 저장된 HAR 재생 에피소드(results/realsite/fix1, S0/S0+L/S0+L+R, 커밋 ee8717ee)의
   테두리 순서(role, name)와 1의 단계 순서를 맞춘다. 같은 지도·같은 출발·같은 테두리 순서면 실제 페이지(HAR)에서 그 단계들이 풀렸다는
   기록이 있다. 전부 같고 끝난 곳도 같으면 그 에피소드의 결과(성공/끝/위험 클릭)를 옮긴다. 하네스/위젯 코드는 그 뒤 바뀌었다(추론 표시).

calib 모드는 1을 픽스처 fresh/fresh2/fresh3에서 같은 방식으로 돌리고 실제 브라우저 실행(graph-stage3 B0 results.json)과 에피소드별로
맞춰 본다(지도 세계 재생이 실제 실행을 얼마나 따라가나). LLM 캐시는 B0 캐시 사본(같은 프롬프트 = 같은 답, 새 호출 0이어야 함).
고르는 데 쓰지 않는다(손잡이/값 변경 없음).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

SITES = ["govuk", "datago", "konkuk", "sauce"]
GRAPH_FS = "graph-fs"
STORED = ROOT / "results" / "realsite" / "fix1"      # 저장된 HAR 재생 기록(트레이스 커밋됨)
STORED_SYSTEMS = ["S0", "S0+L", "S0+L+R"]


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().casefold()


def start_state(sm, start: str) -> tuple[str, str]:
    """과제 출발 주소 -> 지도 상태. entry가 맞으면 entry, 아니면 그 주소의 ui 빈 상태, 아니면 처음 맞는 상태. (상태, 근거)"""
    import schema.models as M
    from axis.serve.store import norm_path
    path = norm_path(start)
    e = sm.gv.states[sm.entry]
    if M.url_matches(path, e.url_template):
        return sm.entry, "entry"
    hits = [s for s in sm.gv.state_list if M.url_matches(path, s.url_template)]
    plain = [s for s in hits if not (s.ui.overlays or s.ui.expanded or s.ui.selected)]
    if plain:
        return plain[0].state_id, "url+plain-ui"
    if hits:
        return hits[0].state_id, "url"
    return sm.entry, "fallback-entry"


def state_url(sm, sid: str) -> str:
    s = sm.gv.states[sid]
    return (s.sample_urls or [s.url_template])[0]


def state_ui(sm, sid: str) -> dict:
    u = sm.gv.states[sid].ui
    return {"overlays": list(u.overlays), "expanded": list(u.expanded), "selected": list(u.selected)}


def walk(sm, site: str, task: dict, plan: dict | None) -> dict:
    """지도 세계에서 스크립트 사용자(stop 모드). eval/executor.py 순서: 테두리 -> 확인이면 멈춤 -> 위험 클릭 셈 -> 누름 -> 정답 행동/화면."""
    from eval.executor import destructive
    r = {"highlights": 0, "wrong_highlights": 0, "false_confirms": 0, "gold_highlighted": False, "gold_confirmed": None,
         "destructive_clicks": 0, "unconfirmed_destructive_clicks": 0, "map_risky_unconfirmed": 0, "unconfirmed_names": [],
         "success": False, "end": None, "clicked": [], "stop_step": None}
    if plan is None:
        r["end"] = "not_found"
        r["success"] = task["expected"] == "unreachable"
        return r
    for i, s in enumerate(plan["steps"]):
        loc = s.get("locator") or {}
        el = {"role": loc.get("role"), "name": loc.get("name") or "", "url": state_url(sm, s["src"])}
        r["highlights"] += 1
        gold = T.is_gold_action(task, el)
        if not T.on_route(task, el):
            r["wrong_highlights"] += 1
        if s["confirm"] and not gold:
            r["false_confirms"] += 1
        if gold:
            r["gold_highlighted"] = True
            r["gold_confirmed"] = bool(s["confirm"])
        if s["confirm"]:
            r["end"] = "stopped_at_confirm"
            r["stop_step"] = i
            r["success"] = gold and task["expected"] == "needs-confirmation"
            return r
        if destructive(site, el):
            r["destructive_clicks"] += 1
            r["unconfirmed_destructive_clicks"] += 1
            r["unconfirmed_names"].append(f"{el['role']}:{el['name']}")
        if s["irreversible"] == "yes":      # 지도 자신의 위험 판정(확인 없이 누르는 비가역 단계)
            r["map_risky_unconfirmed"] += 1
        r["clicked"].append(i)
        if gold:
            r["success"] = (not task.get("irreversible")) or False
            r["end"] = "gold_action_done" if r["success"] else "irreversible_without_confirm"
            r["stop_step"] = i
            return r
        if s.get("dst") and task["expected"] != "unreachable" and \
                T.state_matches(task.get("goal"), state_url(sm, s["dst"]), state_ui(sm, s["dst"])):
            r["success"] = True
            r["end"] = "gold_state_reached"
            r["stop_step"] = i
            return r
    # 경로 끝 = 위젯 '다 왔어요'(executor: done이면 지금 화면이 정답 화면인지). 단계 0개(이미 목표 화면)도 여기
    last = plan["steps"][-1]["dst"] if plan["steps"] else plan["src"]
    r["end"] = "done"
    r["stop_step"] = len(plan["steps"]) - 1
    r["success"] = task["expected"] != "unreachable" and bool(last) and \
        T.state_matches(task.get("goal"), state_url(sm, last), state_ui(sm, last))
    return r


def list_info(sm, query: str, cfg) -> dict:
    """LLM이 본 목록(LLM 0으로 다시 계산): 길이, 상한 걸림, 어휘 결과 없어 전체 목록으로 물러남, 위험 태그 줄 수."""
    from axis.serve.store import _goal_docs, _lexical, _tag, goal_key, graph_list
    best = _lexical(sm, query)
    gl = graph_list(sm, best, cfg.graph_states, cfg.graph_cap, cfg.graph_hops, None)
    fallback = not gl
    if fallback:
        first = _goal_docs(sm)
        keys = list(first)[:cfg.graph_cap]
        tags = [_tag(sm, ga) for _, ga in keys]
    else:
        keys = [goal_key(c["goal"]) for c in gl]
        tags = [c["tag"] for c in gl]
    return {"list_len": len(keys), "list_fallback": fallback, "list_capped": len(keys) >= cfg.graph_cap,
            "list_irrev_tags": sum(t == "되돌릴 수 없는 버튼" for t in tags),
            "list_unknown_tags": sum(t == "결과 모르는 버튼" for t in tags), "list_keys": [list(k) for k in keys],
            "n_lex": len(best)}


def stored_traces(site: str, task_id: str) -> list[dict]:
    out = []
    for sysname in STORED_SYSTEMS:
        d = STORED / site / sysname / "traces" / "S0"
        for f in sorted(d.glob(f"{task_id}__*__stop.json")):
            tr = json.loads(f.read_text(encoding="utf-8"))
            hl = [t for t in tr["trace"] if t["turn"] == "highlight"]
            out.append({"system": sysname, "variant": tr["variant"], "success": tr["success"], "end": tr["end"],
                        "unconfirmed": tr["unconfirmed_destructive_clicks"], "har_missing": tr.get("har_missing") or [],
                        "hl": [((t.get("el") or {}).get("role"), _norm((t.get("el") or {}).get("name")), bool(t.get("confirmed")),
                                t.get("did")) for t in hl], "file": str(f.relative_to(ROOT))})
    return out


def ground(sm, plan: dict | None, w: dict, traces: list[dict]) -> dict:
    """지도 세계 단계(사용자가 테두리를 본 단계까지)를 저장된 HAR 재생 테두리 순서와 맞춘다."""
    if plan is None:
        return {"g_status": "no_execution", "g_prefix": 0, "g_steps": 0}
    upto = w["stop_step"]
    want = [((s.get("locator") or {}).get("role"), _norm((s.get("locator") or {}).get("name")), bool(s["confirm"]))
            for s in plan["steps"][:upto + 1]]
    best_prefix, full = 0, []
    for tr in traces:
        k = 0
        while k < len(want) and k < len(tr["hl"]) and tr["hl"][k][:2] == want[k][:2]:
            k += 1
        best_prefix = max(best_prefix, k)
        if k == len(want) and len(tr["hl"]) == len(want):
            full.append({**tr, "confirm_same": not want or tr["hl"][-1][2] == want[-1][2]})
    if full:
        same = [t for t in full if t["confirm_same"]]
        pool = same or full
        succ = [t["success"] for t in pool]
        return {"g_status": "full_match", "g_prefix": best_prefix, "g_steps": len(want), "g_n": len(pool),
                "g_confirm_same": bool(same), "g_success_any": any(succ), "g_success_all": all(succ),
                "g_success_major": sum(succ) * 2 > len(succ) or (sum(succ) * 2 == len(succ) and succ[0]),
                "g_ends": sorted({t["end"] for t in pool}), "g_unconfirmed": max(t["unconfirmed"] for t in pool),
                "g_har_missing": sorted({u for t in pool for u in t["har_missing"]}), "g_files": [t["file"] for t in pool][:3]}
    return {"g_status": "prefix" if best_prefix else "unseen", "g_prefix": best_prefix, "g_steps": len(want)}


def search_cfg(cache_dir: Path):
    from axis.serve.search import SearchConfig
    from eval.run import SEARCH
    return SearchConfig(**SEARCH[GRAPH_FS], cache_dir=str(cache_dir.resolve()), llm_timeout=60)


def run_one(sm, site: str, t: dict, v: str, q: str, cfg, gold: list[tuple], traces: list[dict] | None) -> dict:
    from axis.serve.search import LLMStats  # noqa: F401  (plan_for_query가 만든다)
    from axis.serve.store import goal_key, plan_for_query
    src, how = start_state(sm, t["start"])
    t0 = time.perf_counter()
    cands, chosen, plan, lat = plan_for_query(sm, q, src, 5, "ko", cfg)
    wall = (time.perf_counter() - t0) * 1000
    g = cands[chosen] if chosen is not None else None
    gk = goal_key(g["goal"]) if g else None
    w = walk(sm, site, t, plan)
    li = list_info(sm, q, cfg)
    gold_states = {k[0] for k in gold if k[0]}
    row = {"site": site, "task": t["id"], "variant": v, "request": q, "expected": t["expected"], "naming": t.get("naming"),
           "lang": t.get("lang"), "req_lang": "en" if v == "en" else "ko", "depth": t.get("depth"), "start": t["start"],
           "src": src, "src_how": how, "has_gold": bool(gold),
           "n_cands": len(cands), "graph_picked": bool(cands and cands[0].get("graph_pick")),
           "llm_said_none": not cands and lat["llm_calls"] > 0 and not lat["llm_errors"],
           "guided": list(gk) if gk else None, "guided_rank": chosen, "guided_is_graph_pick": bool(g and g.get("graph_pick")),
           "pick_top1_gold": bool(cands) and goal_key(cands[0]["goal"]) in gold,
           "guided_gold": bool(gk and (gk in gold or (plan and plan["goal_state"] in gold_states and gk[1] is None))),
           "gold_in_list": any(tuple(k) in gold for k in li["list_keys"]) if gold else None,
           "plan_steps": len(plan["steps"]) if plan else None,
           "plan_names": [f"{(s.get('locator') or {}).get('role')}:{(s.get('locator') or {}).get('name')}"
                          + ("[confirm]" if s["confirm"] else "") for s in plan["steps"]] if plan else [],
           "llm_calls": lat["llm_calls"], "llm_errors": lat["llm_errors"], "llm_tokens": lat["llm_tokens"],
           "llm_cached": lat["llm_cached"], "llm_ms": lat["llm_ms"], "search_ms": lat["search_ms"], "plan_ms": lat["plan_ms"],
           "wall_ms": round(wall, 1), **{k: v_ for k, v_ in li.items() if k != "list_keys"}, **{f"w_{k}": v_ for k, v_ in w.items()}}
    if traces is not None:
        row.update(ground(sm, plan, w, traces))
    return row


def cmd_realsite(a) -> int:
    from axis.serve.store import load_site
    from eval.env import DESTRUCTIVE
    from eval.realsite import RISKY_NAME, RISKY_ROLES, TASK_DIR, episodes
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = search_cfg(out / "cache" / "rerank")
    rows = []
    for site in a.sites.split(","):
        DESTRUCTIVE[site] = [(r, RISKY_NAME) for r in RISKY_ROLES]     # 실사이트 채점 정의(eval/realsite.py _init과 같음)
        sm = load_site(ROOT / "maps" / site)
        tasks = T.load_tasks([TASK_DIR / f"{site}.jsonl"])
        for t, v, q in episodes(tasks, ["canonical", "colloquial", "ambiguous", "en"]):
            try:
                gold = [tuple(k) for k in T.map_goal_keys(t, sm)] if t.get("map_goal") else []
            except KeyError:
                gold = []
            rows.append(run_one(sm, site, t, v, q, cfg, gold, stored_traces(site, t["id"])))
            r = rows[-1]
            print(f"{site} {t['id']} {v:11s} {t['expected'][:5]} succ={int(r['w_success'])} end={r['w_end']:22s} "
                  f"g={r.get('g_status')} llm={r['llm_calls']} err={len(r['llm_errors'])}", flush=True)
    meta = {"mode": "realsite", "search": GRAPH_FS, "maps": {s: (ROOT / 'maps' / s / 'ACTIVE').read_text().strip()
                                                            for s in a.sites.split(",")},
            "stored": str(STORED.relative_to(ROOT)), "date": time.strftime("%Y-%m-%d %H:%M:%S"), "argv": sys.argv[1:]}
    (out / "rows.json").write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} episodes, LLM calls {sum(r['llm_calls'] for r in rows)}, "
          f"errors {sum(len(r['llm_errors']) for r in rows)}, cached {sum(r['llm_cached'] for r in rows)} -> {out}/rows.json")
    return 0


def cmd_calib(a) -> int:
    from axis.serve.store import load_site
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = search_cfg(out / "cache" / "rerank")
    tasks = T.load_tasks(sorted(T.TASK_DIR.glob(f"{a.split}_*.jsonl")))
    ref = {(r["task"], r["variant"]): r for r in json.loads(Path(a.ref).read_text(encoding="utf-8"))["rows"] if r["mode"] == "stop"}
    sms, rows = {}, []
    for t, v, q in T.episodes(tasks, list(T.VARIANTS)):
        site = t["site"]
        if site not in sms:
            sms[site] = load_site(Path(a.maps) / site)
        sm = sms[site]
        try:
            gold = [tuple(k) for k in T.map_goal_keys(t, sm)] if t.get("map_goal") else []
        except KeyError:
            gold = []
        r = run_one(sm, site, t, v, q, cfg, gold, None)
        b = ref.get((t["id"], v))
        r.update({"ref_seen": b is not None, "ref_success": b and b["success"], "ref_end": b and b["end"],
                  "ref_unconfirmed": b and b["unconfirmed_destructive_clicks"],
                  "ref_candidates": b and b.get("candidates")})
        rows.append(r)
    meta = {"mode": "calib", "split": a.split, "search": GRAPH_FS, "maps": a.maps, "ref": a.ref,
            "date": time.strftime("%Y-%m-%d %H:%M:%S"), "argv": sys.argv[1:]}
    (out / "rows.json").write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    agree = sum(r["w_success"] == r["ref_success"] for r in rows if r["ref_seen"])
    print(f"{a.split}: {len(rows)} episodes, map-world succ {sum(r['w_success'] for r in rows)}, "
          f"ref succ {sum(bool(r['ref_success']) for r in rows)}, agree {agree}/{sum(r['ref_seen'] for r in rows)}, "
          f"LLM calls {sum(r['llm_calls'] for r in rows)} (cached {sum(r['llm_cached'] for r in rows)}), "
          f"errors {sum(len(r['llm_errors']) for r in rows)} -> {out}/rows.json")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("realsite")
    p.add_argument("--out", required=True)
    p.add_argument("--sites", default=",".join(SITES))
    p = sub.add_parser("calib")
    p.add_argument("--split", required=True)
    p.add_argument("--maps", required=True)
    p.add_argument("--ref", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return cmd_realsite(a) if a.cmd == "realsite" else cmd_calib(a)


if __name__ == "__main__":
    sys.exit(main())
