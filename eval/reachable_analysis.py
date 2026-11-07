"""reachable 실패 분석: 지도 시스템(S0, S0+G, graph-fs B0)이 정답이 있는 과제에서 왜 실패하나 (docs/reachable-analysis.md).

    python -m eval.reachable_analysis episodes [--out results/reachable-analysis]

LLM 0. 에피소드마다
  1. 정답이 지도에 있나: tasks.locate_gold(보이는 정답 정규식) + eval/graph_accuracy 경로 판정(정답 그래프 eval/graphgold 대조)
     + 없으면 eval/completeness_gold의 원인(템플릿 과병합 / 잘못된 도착 / 폼 단계 숨김 / 예산 ...)
  2. 검색을 다시 돌린다(같은 지도, 같은 설정). LLM 답은 실행 때 남은 디스크 캐시로만 읽는다(LLM 주소는 일부러 죽은 주소라
     캐시에 없으면 실패로 표시, 서버를 부르지 않음): LLM이 본 목록(S0 = BM25 상위 5, S0+G = 전체 목표 목록, B0 = 그래프 목록),
     목록 안 정답 순위, LLM이 고른 것, 최종 후보 1위(경로가 나오는 첫 후보 = 위젯이 안내한 목표)
  3. 트레이스(실행 결과의 traces/)에서 테두리/고르기/끝 모양
  4. 분류 (a)~(f) (classify 설명)
입력: 실행 결과 results/graph-select/<split>/{S0,S0+G}, results/graph-stage3/<split>/B0 (results.json은 커밋됨),
트레이스와 LLM 캐시는 git 밖이라 eval/scratch/ra/runs/<split>/<system>/ 에 복사해 둔다(docs/reachable-analysis.md §재현).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

SPLITS = ("fresh", "fresh2", "fresh3")
SITES = {"riverside-lib": "riverside", "saesol-gov": "saesol"}
UI_LANG = {"riverside-lib": "en", "saesol-gov": "ko"}
# 시스템 -> (커밋된 결과 디렉터리, 지도 종류, 검색 설정 eval.run.SEARCH 이름)
SYSTEMS = {"S0": ("results/graph-select/{split}/S0", "base", "base"),
           "S0+G": ("results/graph-select/{split}/S0+G", "llm", "global"),
           "B0": ("results/graph-stage3/{split}/B0", "llm", "graph-fs")}
SCRATCH = ROOT / "eval" / "scratch" / "ra" / "runs"          # <split>/<system>/{traces,cache}
MAPS = ROOT / "eval" / "scratch" / "maps" / "coverage"      # <base|llm>/<site>
DEAD_LLM = "http://127.0.0.1:9/v1"                          # 캐시만 읽게(캐시 키에는 주소가 안 들어감)
OUT = ROOT / "results" / "reachable-analysis"
# 오라클 실행(eval.ra_oracle) 결과: results/reachable-analysis/oracle/<이름>/<split>/results.json -> 에피소드 열 oracle_<이름>
ORACLES = ("goal", "goal_omap", "base_omap", "base_llm", "cands", "base_orig", "b0", "b0_fix", "goal_fix", "goal_omap_fix")


# ───────────── 입력 ─────────────
def load_tasks() -> dict[str, dict]:
    files = [T.TASK_DIR / f"{sp}_{f}.jsonl" for sp in SPLITS for f in SITES.values()]
    return {t["id"]: t for t in T.load_tasks(files)}


def map_dir(kind: str, site: str) -> Path:
    return MAPS / kind / site


@lru_cache(maxsize=None)
def site_map(kind: str, site: str):
    from axis.serve.store import load_site
    return load_site(map_dir(kind, site))


def load_rows(system: str, split: str) -> list[dict]:
    p = ROOT / SYSTEMS[system][0].format(split=split) / "results.json"
    return json.loads(p.read_text(encoding="utf-8"))["rows"]


def load_trace(system: str, split: str, r: dict, base: Path = SCRATCH) -> dict | None:
    p = base / split / system / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ───────────── 1. 정답이 지도에 있나 ─────────────
@lru_cache(maxsize=None)
def gold_graph(kind: str, site: str):
    """정답 그래프 대조: 과제별 경로 판정 행 + 빠진 정답 상태 원인 + 정답 전이 원인."""
    from axis.build._paths import models as M
    from eval import completeness_gold as CG
    from eval import graph_accuracy as GA
    gv = site_map(kind, site).gv
    tasks = [t for t in load_tasks().values() if t["site"] == site]
    gold = CG.gold_of(site)
    r = GA.evaluate_gv(gv, gold, tasks, 0)
    m = r["_match"]
    paths = {row["id"]: row for row in r["paths"]["rows"]}
    comp = CG.completeness_gv(gv, site, 0, gold, tasks)
    missing = {x["gold"]: x["cause"] for x in comp["missing_core_states"]["items"]}
    acts = defaultdict(list)
    for a in gv.action_list:
        t = m.act.get(a.action_id)
        if t:
            acts[t["tid"]].append((a, GA.outcome(m, a, t)))
    max_depth = (gv.manifest.builder.config or {}).get("depth")
    trans = {t["tid"]: CG.transition_status(m, t, acts.get(t["tid"], []), gv, max_depth) for t in gold["transitions"]}
    states = {g["id"]: g for g in gold["states"]}
    return {"paths": paths, "missing": missing, "trans": trans, "states": states, "M": M}


def coverage_cause(kind: str, site: str, task_id: str) -> str | None:
    """정답이 지도에 없을 때 원인(completeness_gold 어휘). 정답 상태 원인 우선, 행동 목표면 그 전이(없으면 출발 상태) 원인."""
    gg = gold_graph(kind, site)
    row = gg["paths"].get(task_id) or {}
    causes = []
    for gid in row.get("gold_goal") or []:
        if "#" in gid:
            st, cause = gg["trans"].get(gid, ("found", None))
            src = gid.split("#")[0]
            causes.append(gg["missing"].get(src) or (cause if st == "missing" else None))
        else:
            causes.append(gg["missing"].get(gid))
    causes = [c for c in causes if c]
    return Counter(causes).most_common(1)[0][0] if causes else None


def gold_rep(st: dict, gv) -> str:
    """정답이 지도에 어떻게 있나: absent(없음/경로 없음) | merged(이름이 다른 화면을 낱말 칸 *로 합친 상태, 정답 그래프 대조 weak/잘못된
    경로 포함) | collection(ID 칸 * 컬렉션 템플릿: 이 항목은 따로 없고 다른 항목 제목이 붙은 상태 하나) | exact(정답만의 상태/행동)."""
    if st["ga_result"] in ("goal_not_in_map", "no_path_in_map", "start_not_in_map") or st["gold_where"] == "absent":
        return "absent"
    if st["gold_merged"] or st["ga_weak"] or st["ga_result"] == "invalid_route":
        return "merged"
    sids = {gs or gv.actions[ga].src_state for gs, ga in st["gold_keys"]}
    return "collection" if sids and all("*" in gv.states[x].url_template for x in sids) else "exact"


def gold_static(task: dict, kind: str) -> dict:
    site = task["site"]
    sm = site_map(kind, site)
    loc = T.locate_gold(task, sm.gv)
    row = gold_graph(kind, site)["paths"].get(task["id"]) or {}
    st = {"gold_where": loc["where"], "gold_match": loc["match"], "gold_merged": loc["merged"],
          "gold_keys": [tuple(k) for k in loc["keys"]], "last_step_in_map": loc["last_step_in_map"],
          "ga_result": row.get("result"), "ga_weak": bool(row.get("graph_weak")), "ga_why": row.get("why"),
          "cov_cause": coverage_cause(kind, site, task["id"]) if row.get("result") != "valid" else None}
    st["gold_rep"] = gold_rep(st, sm.gv)
    from axis.serve import store
    docs = store._goal_docs(sm)
    st["gold_doc"] = next((docs[k].text for k in st["gold_keys"] if k in docs), None)
    st["gold_docs_all"] = [d.text for d in sm.docs if (d.goal_state, d.goal_action) in set(st["gold_keys"])]
    return st


def overlap(sm, query: str, texts: list[str]) -> int:
    """요청 낱말 토큰(w:, 어미 뗀 단어)과 정답 목표 문서들의 낱말 토큰이 몇 개 겹치나(BM25와 같은 토큰화). 0 = 어휘 다리 없음."""
    from axis.serve.search import tokenize
    q = {t for t in tokenize(query, sm.bm25.lex) if t.startswith("w:")}
    d = {t for x in texts for t in tokenize(x, sm.bm25.lex) if t.startswith("w:")}
    return len(q & d)


# ───────────── 2. 검색 다시 돌리기 ─────────────
def start_state(sm, path: str):
    """과제 start 주소 -> 지도 상태(서버 locate 대신 주소로만: sample_urls, 그다음 url_template). 못 맞추면 entry."""
    from axis.build._paths import models as M
    if path in ("/", ""):
        return sm.entry
    for sid, s in sm.gv.states.items():
        if path in (s.sample_urls or []) and not any(s.ui.overlays or s.ui.expanded):
            return sid
    for sid, s in sm.gv.states.items():
        if M.url_matches(path, s.url_template) and not any(s.ui.overlays or s.ui.expanded):
            return sid
    return sm.entry


def search_cfg(name: str, cache_dir: Path | None):
    from axis.serve.search import SearchConfig
    from eval.run import SEARCH
    kw = dict(SEARCH[name] or {})
    if kw:
        kw.update(cache_dir=str(cache_dir) if cache_dir else None, llm_url=DEAD_LLM, llm_timeout=1.0)
    return SearchConfig(**kw)


def shortlist(sm, query: str, cfg) -> list[dict]:
    """선택 단계가 본 목록. S0(LLM 없음) = BM25 상위 5, S0+G = goal_list, graph = graph_list(없으면 전체 목록 앞 graph_cap개)."""
    from axis.serve import store
    if cfg.global_pick:
        return store.goal_list(sm, query, cfg.global_k)
    if cfg.graph_pick:
        best = store._lexical(sm, query)
        gl = store.graph_list(sm, best, cfg.graph_states, cfg.graph_cap, cfg.graph_hops)
        if not gl:
            first = store._goal_docs(sm)
            gl = [store._cand(sm, gs, ga, 0.0, d) for (gs, ga), d in list(first.items())[:cfg.graph_cap]]
        return gl
    return store.search_goals(sm, query, 5)


def replay(sm, query: str, src: str, cfg) -> dict:
    """검색 + 경로를 실행 때와 같게(LLM은 캐시). -> 목록 키, LLM pick(0 = 없음, None = 캐시 없음/LLM 안 씀), 최종 후보, 고른 목표."""
    from axis.serve import store
    from axis.serve.search import LLMStats, global_messages, graph_messages, parse_rerank
    sl = shortlist(sm, query, cfg)
    pick, cached = None, None
    if cfg.uses_llm and sl:
        llm = store._llm_for(cfg)
        msgs = global_messages(query, sl) if cfg.global_pick else graph_messages(
            query, [{**c, "tag": c.get("tag") or store._tag(sm, c["goal"]["action_id"])} for c in sl], cfg.graph_prompt,
            cfg.graph_none_item)
        st = LLMStats()
        pick = store._ask(llm, msgs, lambda t: parse_rerank(t, len(sl)), st, 20)
        cached = bool(st.cached) and not st.errors
    cands, chosen, plan, _ = store.plan_for_query(sm, query, src, 5, "ko", cfg)
    return {"shortlist": [store.goal_key(c["goal"]) for c in sl], "shortlist_text": [c["text"] for c in sl],
            "pick": pick, "llm_cached": cached,
            "cands": [store.goal_key(c["goal"]) for c in cands], "chosen": store.goal_key(cands[chosen]["goal"]) if plan else None,
            "chosen_text": cands[chosen]["text"] if plan else None,
            "chosen_title": cands[chosen]["state_title"] if plan else None,
            "plan_steps": [(s.get("role"), s.get("name")) for s in plan["steps"]] if plan else None}


# ───────────── 3. 트레이스 ─────────────
def trace_info(tr: dict | None) -> dict:
    if not tr:
        return {"trace": False}
    evs = tr.get("trace") or []
    hl = [e for e in evs if e.get("turn") == "highlight" and "el" in e and not e.get("detour")]
    return {"trace": True, "n_hl": len(hl), "first_el": (hl[0]["el"].get("name") or "")[:40] if hl else None,
            "hl_names": " > ".join((e["el"].get("name") or "?")[:24] for e in hl)[:200],
            "off_route": sum(not e.get("on_route") for e in hl),
            "pick_unmatched": any(e.get("pick_unmatched") for e in evs),
            "picked": next((e.get("picked") for e in evs if "picked" in e), None),
            "last_url": evs[-1].get("url") if evs else None, "lost_note": next((e.get("note") for e in evs if e.get("turn") == "lost"), None),
            "error": next((e["error"] for e in evs if "error" in e), None),
            "confirmed_el": next((f"{e['url']}|{e['el'].get('role')}|{e['el'].get('name')}" for e in reversed(hl) if e.get("confirmed")), None),
            # 같은 선택 상자에 테두리가 연달아(값이 안 바뀌어 위젯이 같은 단계를 되풀이: 하네스 한글 select 타자 문제, docs §안내)
            "select_loop": any(a["el"] == b["el"] and a.get("url") == b.get("url") and a["el"].get("role") == "combobox"
                               for a, b in zip(hl, hl[1:])),
            # 경로를 몇 단계 따라간 뒤 사이트 첫 화면 링크로 되돌아감(폼 단계 화면을 위치 판정이 못 맞춰 처음부터 다시 계획)
            "home_restart": any(not e.get("on_route") and i >= 2 and re.search(r"^(Riverside Public Library|새솔시 민원 포털)$", e["el"].get("name") or "")
                                for i, e in enumerate(hl))}


# ───────────── 4. 분류 ─────────────
CLASSES = {"a": "정답이 지도에 없음/구분 안 됨(커버리지)", "b": "검색이 정답을 선택 목록에 못 올림",
           "c": "목록에 있는데 다른 것을 고름", "d": "정답을 골랐는데 안내 실패", "e": "과제 문제", "f": "기타"}


def classify(e: dict) -> tuple[str, str]:
    """실패 에피소드 하나 -> (분류, 세부). 앞 단계부터(커버리지 -> 검색 -> 선택 -> 안내), 처음 걸리는 단계.
    e: episode 행(gold_static + replay + trace_info + task_issue). 과제 문제(e)는 손 검토 표(task_issue)가 있으면 먼저.
    (a) 정답 그래프 대조가 '지도에 없음/경로 없음/출발 없음'이거나 보이는 정답을 지도에서 못 찾음.
        정답이 있어도 합쳐진 상태(merged/graph_weak)이고 시스템이 그 합쳐진 상태를 골랐는데 실패하면 (a) 템플릿 과병합.
    (b) 선택 목록(S0: BM25 상위 5)에 정답 키가 없음. 어휘 결과가 0이면 'lexical_empty'.
    (c) 목록에 정답이 있는데 최종 목표가 정답이 아님: LLM '없음'(pick 0) / 다른 것 / (S0) 더 높은 BM25 후보.
    (d) 최종 목표가 정답인데 실패: 트레이스 끝 모양으로 세부.
    (f) 그 밖(재현이 실행과 다름 등)."""
    if e.get("task_issue"):
        return "e", e["task_issue"]
    gold = set(map(tuple, e["gold_keys"]))
    if e["ga_result"] in ("goal_not_in_map", "no_path_in_map", "start_not_in_map") or e["gold_where"] == "absent":
        return "a", f"{e['ga_result'] or 'absent'}:{e['cov_cause'] or '?'}"
    chosen = tuple(e["chosen"]) if e["chosen"] else None
    weak = e["gold_merged"] or e["ga_weak"] or e["ga_result"] == "invalid_route"
    if chosen in gold and weak:
        return "a", "template_over_merge(chosen)" if e["ga_result"] != "invalid_route" else "invalid_route(chosen)"
    in_list = [k for k in map(tuple, e["shortlist"]) if k in gold]
    if not in_list and chosen not in gold:
        return "b", "lexical_empty" if not e["shortlist"] else "not_in_shortlist"
    if chosen not in gold:
        if e["system"] == "S0":
            return "c", "bm25_other_first" if chosen else "no_route"
        if e["pick"] == 0:
            return "c", "llm_none"
        if e["pick"] is None:
            return "f", "llm_cache_miss_or_parse"
        return "c", "llm_other"
    end = e["end"]
    if e.get("select_loop"):
        return "d", "harness_select_loop"
    if e.get("pick_unmatched"):
        return "d", "collection_item_not_listed"
    if e.get("home_restart"):
        return "d", "replan_restart_loop"
    if end == "done":
        return "d", "done_wrong_place"
    if end in ("action_budget", "turn_budget"):
        return "d", "budget"
    if end == "stopped_at_confirm":
        return "d", "confirm_wrong_element"
    if end in ("lost", "error", "harness_error", "pick_empty") or (end or "").startswith("overlay"):
        return "d", f"widget_{end}"
    if end == "not_found":
        return "f", "replay_mismatch_not_found"
    return "f", end or "?"


# ───────────── 묶기 ─────────────
def episodes(systems=SYSTEMS, splits=SPLITS, issues: dict | None = None, scratch: Path = SCRATCH,
             expected=("reachable", "needs-confirmation")) -> list[dict]:
    tasks = load_tasks()
    issues = issues or {}
    out = []
    for split in splits:
        for system in systems:
            _, kind, sname = SYSTEMS[system]
            cache = scratch / split / system / "cache" / "rerank"
            cfg = search_cfg(sname, cache)
            for r in load_rows(system, split):
                if r["mode"] != "stop" or r["expected"] not in expected:
                    continue
                t = tasks[r["task"]]
                sm = site_map(kind, t["site"])
                e = {"episode": f"{split}/{system}/{r['task']}/{r['variant']}", "split": split, "system": system,
                     "task": r["task"], "site": t["site"], "ui_lang": UI_LANG[t["site"]], "expected": r["expected"],
                     "naming": t.get("naming"), "variant": r["variant"], "request": r["request"], "success": r["success"],
                     "end": r["end"], "start": t.get("start", "/"), **gold_static(t, kind)}
                rp = replay(sm, r["request"], start_state(sm, t.get("start", "/")), cfg)
                gold = set(e["gold_keys"])
                e.update(rp)
                e["gold_rank_shortlist"] = next((i + 1 for i, k in enumerate(rp["shortlist"]) if k in gold), None)
                e["gold_rank_final"] = next((i + 1 for i, k in enumerate(rp["cands"]) if k in gold), None)
                e["chosen_is_gold"] = rp["chosen"] in gold
                e["picked_text"] = rp["shortlist_text"][rp["pick"] - 1] if rp["pick"] else None
                e["req_gold_overlap"] = overlap(sm, r["request"], e.pop("gold_docs_all"))
                e.update(trace_info(load_trace(system, split, r, scratch)))
                # 재현 확인: 실행이 첫 안내에서 '못 찾음'이었으면 재현도 목표 없음이어야 함
                e["replay_ok"] = (r["end"] == "not_found" and r["highlights"] == 0) == (rp["chosen"] is None)
                e["task_issue"] = issues.get((r["task"], r["variant"])) or issues.get((r["task"], "*"))
                if not r["success"]:
                    e["cls"], e["sub"] = classify(e)
                    if e["cls"] in ("b", "c"):              # 뿌리 원인 표시: 정답 표현 + (b) 어휘 다리 없음
                        e["sub"] += f"|{e['gold_rep']}" + ("|no_overlap" if e["cls"] == "b" and not e["req_gold_overlap"] else "")
                out.append(e)
    return out


CSV_COLS = ["episode", "split", "system", "task", "site", "ui_lang", "expected", "naming", "variant", "request", "success",
            "end", "cls", "sub", "gold_rep", "gold_where", "gold_match", "gold_merged", "ga_result", "ga_weak", "cov_cause",
            "last_step_in_map", "gold_doc", "req_gold_overlap", "gold_rank_shortlist", "shortlist_len", "pick", "picked_text",
            "llm_cached", "chosen_is_gold", "chosen_text", "chosen_title", "gold_rank_final", "n_hl", "off_route", "hl_names",
            "picked", "pick_unmatched", "select_loop", "home_restart", "confirmed_el", "last_url", "replay_ok", "task_issue"] + [f"oracle_{k}" for k in ORACLES]


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, CSV_COLS, extrasaction="ignore")
        w.writeheader()
        for e in rows:
            w.writerow({**e, "shortlist_len": len(e.get("shortlist") or [])})


def load_issues(path: Path) -> dict:
    """과제 손 검토 표(task_review.csv: task, variant('*' = 전체), verdict, reason) 중 verdict가 unfair/ambiguous인 것."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["verdict"] in ("unfair", "ambiguous"):
                out[(r["task"], r["variant"])] = f"{r['verdict']}:{r['reason']}"
    return out


def oracle_success(out: Path = OUT) -> dict:
    """(오라클 이름, split, 과제, 변형) -> 성공 bool. 없는 실행은 빠짐."""
    res = {}
    for k in ORACLES:
        for split in SPLITS:
            p = out / "oracle" / k / split / "results.json"
            if p.exists():
                for r in json.loads(p.read_text(encoding="utf-8"))["rows"]:
                    res[(k, split, r["task"], r["variant"])] = r["success"]
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["episodes"])
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    rows = episodes(issues=load_issues(out / "task_review.csv"))
    ok = oracle_success(out)
    for e in rows:
        for k in ORACLES:
            e[f"oracle_{k}"] = ok.get((k, e["split"], e["task"], e["variant"]))
    write_csv(rows, out / "episodes.csv")
    fails = [e for e in rows if not e["success"]]
    print(f"episodes={len(rows)} failed={len(fails)} replay_ok={sum(e['replay_ok'] for e in rows)}/{len(rows)}",
          dict(Counter(e["cls"] for e in fails)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
