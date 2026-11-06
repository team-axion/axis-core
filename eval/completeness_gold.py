"""픽스처 정답 그래프 대비 지도 완전성(LLM 0). docs/map-completeness.md §1.

eval/graph_accuracy의 맞춤(상태 관계 R, 행동 ↔ 정답 전이, 경로 시뮬레이션)을 그대로 쓰고 세 가지를 더한다:
  1. 행동 재현율을 종류별로: 정답 전이(출발이 core 상태인 것)를 link / nav / form_step / modal_opener / inplace_ui /
     collection_item / commit(비가역) / off_site / other로 나눠, 요소 발견(지도에 그 요소 행동이 있음)과 도착까지 맞음.
     commit은 누르지 않는 것이 맞으므로 발견 + 위젯 확인(guarded), off_site는 발견만.
  2. 목표 커버리지(reachable-goal coverage): 과제(reachable + needs-confirmation) 중 정답 목표가 지도에 있고 출발 상태에서
     models.plan()으로 경로가 나오는 비율(graph_accuracy path_metrics의 reachable_in_map) + 경로가 정답에서도 맞는 비율.
  3. 빠진 것의 원인: 지도에 없는 정답 상태(core)와 도착까지 못 맞춘 정답 전이를 원인 하나씩으로
     unvisited_budget(깊이/예산) / risky_skipped / template_over_merge / form_step_hidden / requires_state(로그인·POST 뒤,
     UI 링크 없음) / interaction_not_copied / dynamic_js / not_observed / off_site / wrong_dst / upstream_missing.

원인 우선순위(상태 하나에 들어오는 전이가 여럿이면, [판단]): RISKY > FORM_STEP > OVER_MERGE > BUDGET > 나머지.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.build.safeforms import STEP_RX  # noqa: E402
from axis.pipeline import completeness as PC  # noqa: E402
from eval import graph_accuracy as GA  # noqa: E402

GOLD = ROOT / "eval" / "graphgold"
RESULTS = ROOT / "results" / "map-completeness" / "fixtures"
KINDS = ("link", "nav", "form_step", "modal_opener", "inplace_ui", "collection_item", "commit", "off_site", "other")
CAUSE_ORDER = ("risky_skipped", "form_step_hidden", "template_over_merge", "unvisited_budget", "requires_login",
               "interaction_not_copied", "dynamic_js", "not_observed", "wrong_dst", "off_site", "policy_skip", "robots",
               "other", "requires_state", "upstream_missing")
TASK_FILES = {"mini-admin": ["mini_admin.jsonl"], "shop-site": ["shop_site.jsonl"],
              "saesol-gov": ["fresh_saesol.jsonl", "fresh2_saesol.jsonl"],
              "riverside-lib": ["fresh_riverside.jsonl", "fresh2_riverside.jsonl"]}


def load_tasks(site: str) -> list[dict]:
    from eval import tasks as T
    return [t for t in T.load_tasks([T.TASK_DIR / f for f in TASK_FILES[site]]) if t["site"] == site]


def gold_of(site: str) -> dict:
    return json.loads((GOLD / f"{site}.json").read_text(encoding="utf-8"))


def _plain(rx: str) -> str:
    return re.sub(r"\\(.)", r"\1", rx.strip("^$"))


def global_nav(gold: dict) -> set:
    """core 상태의 절반 이상에서 나가는 (role, 이름) = 머리말/꼬리말 같은 전역 메뉴."""
    core = [g["id"] for g in gold["states"] if g["tier"] == "core"]
    seen = defaultdict(set)
    for t in gold["transitions"]:
        if t["src"] in core:
            seen[(t["role"], t["name"])].add(t["src"])
    return {k for k, v in seen.items() if len(v) >= max(2, 0.5 * len(core))}


def gold_kind(t: dict, gs: dict, nav: set) -> str:
    """정답 전이 종류(하나만, 위에서부터)."""
    if t["irreversible"]:
        return "commit"
    if t["dst"] == GA.OFFSITE:
        return "off_site"
    if t["collection"]:
        return "collection_item"
    if t["role"] == "button" and STEP_RX.match(_plain(t["name"])):
        return "form_step"
    src, dst = gs.get(t["src"]), gs.get(t["dst"])
    if src and dst and t["dst"] != t["src"]:
        if set(dst["ui"].get("overlays", [])) - set(src["ui"].get("overlays", [])):
            return "modal_opener"
        if dst["url"] == src["url"] and dst["ui"] != src["ui"]:
            return "inplace_ui"
    if (t["role"], t["name"]) in nav:
        return "nav"
    if t["role"] == "link":
        return "link"
    return "other"


def _src_depth(gv, sid):
    s = gv.states.get(sid)
    return s.depth if s else None


def transition_status(m, t: dict, acts: list, gv, max_depth) -> tuple[str, str | None]:
    """정답 전이 하나 → (상태, 원인). 상태 found | missing. commit/off_site는 요소만 있으면 found."""
    kind_noddst = t["irreversible"] or t["dst"] == GA.OFFSITE
    outs = [o for _, o in acts]
    if acts and (kind_noddst or "correct" in outs):
        return "found", None
    srcs = m.Rinv.get(t["src"], set())
    if not srcs:
        return "missing", "upstream_missing"
    if acts:
        if "merged_dst" in outs:
            return "missing", "template_over_merge"
        if "wrong_dst" in outs:
            return "missing", "wrong_dst"
        unk = [a for a, o in acts if o == "unknown"]
        if unk:
            rs = Counter(PC.REASON_GROUP.get(PC.refined_reason(a, _src_depth(gv, a.src_state), max_depth), "other")
                         for a in unk)
            return "missing", min(rs, key=lambda c: CAUSE_ORDER.index(c) if c in CAUSE_ORDER else 99)
        return "missing", "other"
    if all(m.cat.get(s) == "merged" for s in srcs):
        return "missing", "template_over_merge"
    if t["role"] == "button" and STEP_RX.match(_plain(t["name"])):
        return "missing", "form_step_hidden"
    return "missing", "not_observed"


def is_form_step_state(g: dict, gold: dict) -> bool:
    """같은 (URL 정규식, ui)를 다른 정답 상태와 나눠 쓰는 상태 = 같은 URL 여러 단계 폼의 단계(관측기 ui로 못 가름)."""
    return any(o["id"] != g["id"] and o["url"] == g["url"] and o["ui"] == g["ui"] for o in gold["states"])


def completeness(vdir, site: str, boot: int = 1000) -> dict:
    return completeness_gv(M.load_version(vdir), site, boot)


def completeness_gv(gv, site: str, boot: int = 1000, gold: dict | None = None, tasks: list | None = None) -> dict:
    gold = gold or gold_of(site)
    tasks = load_tasks(site) if tasks is None else tasks
    vdir = gv.dir
    r = GA.evaluate_gv(gv, gold, tasks, boot)
    m = r.pop("_match")
    gs = {g["id"]: g for g in gold["states"]}
    nav = global_nav(gold)
    max_depth = (gv.manifest.builder.config or {}).get("depth")
    acts_by_tid = defaultdict(list)
    for a in gv.action_list:
        t = m.act.get(a.action_id)
        if t:
            acts_by_tid[t["tid"]].append((a, GA.outcome(m, a, t)))
    core = {g["id"] for g in gold["states"] if g["tier"] == "core"}

    # ── 1. 종류별 재현율 (출발 core)
    rows = []
    for t in gold["transitions"]:
        if t["src"] not in core or t["dst"] == GA.COMBO:
            continue
        st, cause = transition_status(m, t, acts_by_tid.get(t["tid"], []), gv, max_depth)
        acts = acts_by_tid.get(t["tid"], [])
        rows.append({"tid": t["tid"], "kind": gold_kind(t, gs, nav), "found": st == "found", "cause": cause,
                     "element": bool(acts), "guarded": any(GA.guarded(a) for a, _ in acts) if t["irreversible"] else None})
    by_kind = {}
    for k in KINDS:
        rk = [x for x in rows if x["kind"] == k]
        if not rk:
            continue
        by_kind[k] = {"n": len(rk), "element_found": GA.rate([int(x["element"]) for x in rk], boot),
                      "recall": GA.rate([int(x["found"]) for x in rk], boot)}
        if k == "commit":
            by_kind[k]["guarded"] = GA.rate([int(bool(x["guarded"])) for x in rk], boot)
        by_kind[k]["missing_by_cause"] = dict(Counter(x["cause"] for x in rk if not x["found"]).most_common())

    # ── 3. 빠진 정답 상태(core)의 원인
    status_of = {x["tid"]: (x["found"], x["cause"]) for x in rows}
    entry = next((g["id"] for g in gold["states"] if g.get("entry")), None)
    missing = []
    for g in gold["states"]:
        if g["tier"] != "core" or m.Rinv.get(g["id"]):
            continue
        if entry and not GA.gold_reachable(gold, entry, {g["id"]}, set(), "state"):
            cause = "requires_state"
        else:
            inc = [t for t in gold["transitions"] if t["dst"] == g["id"] and t["src"] != g["id"]]
            cs = []
            for t in inc:
                if t["irreversible"] and acts_by_tid.get(t["tid"]):
                    cs.append("risky_skipped")          # 들어오는 길이 누르지 않는 비가역 버튼뿐
                elif t["tid"] in status_of:
                    cs.append(status_of[t["tid"]][1])
                else:
                    cs.append(transition_status(m, t, acts_by_tid.get(t["tid"], []), gv, max_depth)[1])
            cs = [c for c in cs if c] or ["upstream_missing"]
            cause = min(cs, key=lambda c: CAUSE_ORDER.index(c) if c in CAUSE_ORDER else 98)
        if cause in ("template_over_merge", "not_observed", "upstream_missing") and is_form_step_state(g, gold):
            cause = "form_step_hidden"
        missing.append({"gold": g["id"], "title": g.get("title"), "cause": cause, "via_upstream": False})
    # upstream_missing(들어오는 전이의 출발도 지도에 없음)은 빠진 부모의 원인을 물려받는다(via_upstream=True)
    by_id = {x["gold"]: x for x in missing}
    for _ in range(len(missing)):
        changed = False
        for x in missing:
            if x["cause"] != "upstream_missing":
                continue
            parents = [by_id[t["src"]] for t in gold["transitions"]
                       if t["dst"] == x["gold"] and t["src"] in by_id and by_id[t["src"]]["cause"] != "upstream_missing"]
            if parents:
                x["cause"] = min((q["cause"] for q in parents), key=lambda c: CAUSE_ORDER.index(c) if c in CAUSE_ORDER else 98)
                x["via_upstream"] = changed = True
        if not changed:
            break

    # ── 2. 목표 커버리지(과제)
    p = r.get("paths") or {}
    prow = [x for x in p.get("rows", []) if x["result"] not in ("gold_unmapped", "goal_out_of_scope")]

    def cov(rr):
        return {"n": len(rr), "goal_in_map": GA.rate([int(x["result"] not in ("goal_not_in_map", "start_not_in_map")) for x in rr], boot),
                "goal_reachable_in_map": GA.rate([int(x["result"] in ("valid", "invalid_route")) for x in rr], boot),
                "path_valid": GA.rate([int(x["result"] == "valid") for x in rr], boot),
                "results": dict(Counter(x["result"] for x in rr))}
    goals = {"all": cov(prow), **{e: cov([x for x in prow if x["expected"] == e]) for e in ("reachable", "needs-confirmation")
                                  if any(x["expected"] == e for x in prow)}}

    trans_missing = Counter(x["cause"] for x in rows if not x["found"] and x["kind"] not in ("commit", "off_site"))
    st = r["states"]
    return {"site": site, "map": str(vdir), "version_id": gv.manifest.version_id, "gold_version": gold["gold_version"],
            "builder": r["builder"], "build_cost": r["build_cost"],
            "states": {"map_states": st["map_states"], "recall": st["state_recall"], "recall_core": st["state_recall_core"],
                       "precision": st["state_precision"], "purity": st["state_purity"], "over_merge_map": st["over_merge_map"]},
            "edges": {"triple_recall_core": r["edges"]["triple_recall_core"], "triple_precision": r["edges"]["triple_precision"]},
            "actions_by_kind": by_kind, "goals": goals,
            "missing_core_states": {"n": len(missing), "by_cause": dict(Counter(x["cause"] for x in missing).most_common()),
                                    "via_upstream": sum(x["via_upstream"] for x in missing),
                                    "items": missing},
            "missing_transitions_core_src": {"n": sum(trans_missing.values()), "by_cause": dict(trans_missing.most_common())},
            "card": PC.card(gv), "suspect_vs_gold": suspect_check(gv, m)}


def suspect_check(gv, m) -> dict:
    """카드의 '단어 칸 *' 표시가 정답 과병합(merged)을 얼마나 맞히나(지도 페이지 상태 단위)."""
    inp = PC.inplace_ids(gv)
    pages = [s for s in gv.state_list if s.state_id not in inp and m.cat.get(s.state_id) in ("pure", "merged")]
    tp = sum(PC.word_wildcard(s) and m.cat[s.state_id] == "merged" for s in pages)
    fp = sum(PC.word_wildcard(s) and m.cat[s.state_id] != "merged" for s in pages)
    fn = sum((not PC.word_wildcard(s)) and m.cat[s.state_id] == "merged" for s in pages)
    return {"pages": len(pages), "tp": tp, "fp": fp, "fn": fn}


def variants_present() -> list[tuple[str, str, Path]]:
    from eval.completeness_runs import SCRATCH, SITES, vdir_of
    out = []
    for site in SITES:
        ev = ROOT / "eval" / "maps" / site
        if (ev / "ACTIVE").exists():
            out.append(("eval-map", site, M.resolve_active(ev)))
        elif site == "mini-admin":
            out.append(("eval-map", site, M.resolve_active(ROOT / "maps" / "mini-admin")))
    for vd in sorted(SCRATCH.iterdir()) if SCRATCH.exists() else []:
        for site in SITES:
            v = vdir_of(vd.name, site)
            if v:
                out.append((vd.name, site, v))
    return out


def run_all(boot: int = 1000) -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    allr = []
    for variant, site, vdir in variants_present():
        r = completeness(vdir, site, boot)
        r["variant"] = variant
        p = RESULTS / variant / f"{site}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        allr.append(headline(r))
        print(json.dumps(allr[-1], ensure_ascii=False), flush=True)
    (RESULTS / "headline.json").write_text(json.dumps(allr, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    # (e) 픽스처 같은 설정 두 번 빌드(base vs base-r2)의 안정성
    from eval.completeness_realsite import stability
    from eval.completeness_runs import SITES, vdir_of
    st = [{"site": s, **stability(vdir_of("base", s), vdir_of("base-r2", s), "픽스처 같은 설정 두 번")}
          for s in SITES if vdir_of("base", s) and vdir_of("base-r2", s)]
    (RESULTS / "stability-base-r2.json").write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def headline(r: dict) -> dict:
    k = r["actions_by_kind"]
    g = r["goals"]["all"]
    return {"variant": r["variant"], "site": r["site"], "states": r["states"]["map_states"],
            "doc_loads": r["build_cost"]["page_loads"], "state_recall_core": r["states"]["recall_core"]["rate"],
            "state_precision": r["states"]["precision"]["rate"], "over_merge": r["states"]["over_merge_map"]["rate"],
            "triple_recall_core": r["edges"]["triple_recall_core"]["rate"],
            **{f"recall_{x}": k[x]["recall"]["rate"] for x in k},
            "commit_element": (k.get("commit") or {}).get("element_found", {}).get("rate"),
            "goal_in_map": g["goal_in_map"]["rate"], "goal_reachable": g["goal_reachable_in_map"]["rate"],
            "path_valid": g["path_valid"]["rate"],
            "missing_core_states": r["missing_core_states"]["by_cause"],
            "missing_transitions": r["missing_transitions_core_src"]["by_cause"]}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--boot", type=int, default=200)
    a = ap.parse_args()
    v = Path(a.map)
    r = completeness(M.resolve_active(v) if (v / "ACTIVE").exists() else v, a.site, a.boot)
    r["variant"] = "cli"
    print(json.dumps(headline(r), ensure_ascii=False, indent=1))
