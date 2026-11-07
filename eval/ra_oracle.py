"""오라클 실행: 단계마다 상한을 잰다 (docs/reachable-analysis.md §2). 같은 하네스(eval.executor, 스크립트 사용자, 위젯), 같은 지도.

    python -m eval.ra_oracle goal  --split fresh3 [--map-kind llm|oracle] --out results/reachable-analysis/oracle/goal/fresh3
    python -m eval.ra_oracle cands --split fresh3 --out results/reachable-analysis/oracle/cands/fresh3   # LLM 필요
    python -m eval.ra_oracle base  --split fresh3 --map-kind oracle --out ...                            # 오라클 지도 + BM25(LLM 0)

- goal  (i)  목표 검색을 건너뛰고 정답 키(tasks.locate_gold, 이 지도에서)를 후보로 바로 준다 -> plan() + 위젯 + 사용자 = 안내 단계 상한.
             지도에 정답이 없으면 후보 0개(= '못 찾음', 실패).
- cands (ii) graph-fs(B0)와 같은데, LLM이 보는 그래프 목록에 정답 키가 없으면 목록 끝에 붙인다(태그 포함) -> 선택 단계만 남김.
             LLM 1회/요청(캐시: --llm-cache). 서버가 꺼져 있으면 실행 안 함(종료 코드 3).
- base       지도만 바꾼 S0(BM25, LLM 0). --map-kind oracle과 같이 써서 '정답이 지도에 있으면' 검색까지 포함한 효과.
- b0         B0(graph-fs) 그대로 다시(LLM 답은 --llm-cache의 실행 캐시. 서버가 꺼져 있어도 캐시에 있으면 됨, 없으면 llm_errors).
--select-fix (진단, 하네스는 안 고침): 스크립트 사용자의 select 고르기를 CDP 'char' 키 이벤트로 바꾼다. eval/executor.act는
             옵션 이름을 keyboard.type으로 치는데, 한글 글자는 키 이벤트가 아니라 글자 넣기로 들어가서 select 타자 선택이 안 된다
             (saesol '저녁' -> 그대로 '오전', '11월 21일' -> 타자 순환으로 '11월 22일', 2026-11-08 재현). 위젯은 값이 바뀌어야 다음 단계로 가서
             같은 선택 상자를 되풀이하다 행동 예산에 걸린다. 이 옵션은 그 몫을 재려고만 쓴다.
--map-kind: llm = eval/scratch/maps/coverage/llm(B0 지도), oracle = eval/scratch/maps/oracle(eval.ra_oracle_map이 만든 사본).
reachable + needs-confirmation 과제만, 변형 5개 전부, mode=stop. 출력: results.json(eval.run과 같은 모양) + traces/.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

SITES = {"riverside-lib": "riverside", "saesol-gov": "saesol"}
MAP_ROOTS = {"llm": ROOT / "eval" / "scratch" / "maps" / "coverage" / "llm",
             "base": ROOT / "eval" / "scratch" / "maps" / "coverage" / "base",
             "oracle": ROOT / "eval" / "scratch" / "maps" / "oracle"}
_W: dict = {}


WALKED = ROOT / "results" / "reachable-analysis" / "oracle_map_build.json"


def oracle_keys(tasks: list[dict], maps: dict, walked: Path | None = None) -> dict:
    """(site, 요청문) -> 정답 키 목록(이 지도에서 tasks.locate_gold). 같은 요청문이 다른 정답에 쓰이면 오류.
    순서: 오라클 지도면 걷기가 실제로 넣은 정답 키(oracle_map_build.json gold_key) 먼저, 그다음 정확한 상태(템플릿에 '*' 없음),
    그다음 나머지. plan_for_query는 경로가 나오는 첫 후보를 쓴다."""
    from axis.serve.store import load_site
    sms = {s: load_site(Path(d)) for s, d in maps.items()}
    wk: dict = {}
    if walked and walked.exists():
        for site, r in json.loads(walked.read_text(encoding="utf-8")).items():
            for w in r["walks"]:
                if w.get("gold_key"):
                    wk[(site, w["task"])] = tuple(w["gold_key"])
    out: dict = {}
    for t, _, q in T.episodes(tasks, T.VARIANTS):
        gv = sms[t["site"]].gv
        keys = [tuple(k) for k in T.locate_gold(t, gv)["keys"]]
        w = wk.get((t["site"], t["id"]))
        if w and (w[1] in gv.actions if w[1] else w[0] in gv.states) and w not in keys:
            keys.append(w)
        keys = sorted(keys, key=lambda k: (k != w, "*" in gv.states[k[0] or gv.actions[k[1]].src_state].url_template))
        k = (t["site"], q)
        if k in out and out[k] != keys:
            raise ValueError(f"요청문 겹침(정답 다름): {k}")
        out[k] = keys
    return out


def _cands(sm, keys) -> list[dict]:
    from axis.serve import store
    docs = store._goal_docs(sm)
    out = []
    for gs, ga in keys:
        d = docs.get((gs, ga)) or store.Doc(sm.gv.states[gs or sm.gv.actions[ga].src_state].title, gs, ga, "title")
        out.append({**store._cand(sm, gs, ga, 1.0, d), "tag": store._tag(sm, ga)})
    return out


def select_fix() -> None:
    """eval.executor.act의 select 분기만 바꾼다(CDP char 이벤트 = isTrusted change). 나머지 행동은 원래 act 그대로."""
    from eval import executor as X
    orig = X.act

    def act(page, task, el, suggested=None):
        if not (el.get("tag") == "select" or el.get("role") == "combobox"):
            return orig(page, task, el, suggested)
        did = {"role": el.get("role"), "name": el.get("name"), "url": page.url, "kind": "select"}
        h = page.evaluate_handle("([x, y]) => { const e = document.elementFromPoint(x, y); return e && e.closest('select'); }",
                                 [el["x"], el["y"]]).as_element()
        if h:
            val = T.input_for(task, el.get("name"), "")
            opts = h.evaluate("s => Array.from(s.options).map(o => o.label)")
            want = val if val in opts else opts[min(1, len(opts) - 1)]
            h.focus()
            cdp = page.context.new_cdp_session(page)
            for ch in want:
                cdp.send("Input.dispatchKeyEvent", {"type": "char", "text": ch, "unmodifiedText": ch, "key": ch})
            cdp.detach()
            page.keyboard.press("Tab")
            page.wait_for_timeout(X.SETTLE_MS)
        return did
    X.act = act


def patch(mode: str, gold: dict) -> None:
    """작업자 프로세스 안(서버 스레드도 같은 프로세스)에서 store 함수를 바꾼다. 앱은 plan_for_query만 이름으로 들고 있고
    plan_for_query는 search_goals를, search_goals는 _graph_pick을 모듈 전역에서 찾으므로 여기서 바꾸면 먹는다."""
    from axis.serve import store
    if mode == "goal":
        def search_goals(sm, query, k=5, cfg=None, stats=None, llm=None, here=None):
            return _cands(sm, gold.get((sm.site, query), []))[:max(k, 5)]
        store.search_goals = search_goals
    elif mode == "cands":
        orig = store.graph_list
        cur: dict = {}

        def graph_list(sm, best, n_states, cap, hops=1, here=None):
            gl = orig(sm, best, n_states, cap, hops, here)
            if not gl:        # _graph_pick이 쓰는 전체 목록 물러남과 같게 만든 뒤 정답을 붙인다
                first = store._goal_docs(sm)
                gl = [{**store._cand(sm, gs, ga, 0.0, d), "tag": store._tag(sm, ga)} for (gs, ga), d in list(first.items())[:cap]]
            have = {store.goal_key(c["goal"]) for c in gl}
            return gl + [c for c in _cands(sm, cur.get("keys", [])) if store.goal_key(c["goal"]) not in have]

        orig_pick = store._graph_pick

        def _graph_pick(sm, query, lexical, best, k, cfg, st, llm, here=None):
            cur["keys"] = gold.get((sm.site, query), [])
            return orig_pick(sm, query, lexical, best, k, cfg, st, llm, here)
        store.graph_list, store._graph_pick = graph_list, _graph_pick


def _init(mode: str, gold: dict, env_kw: dict, llm_cache: str | None, fix: bool = False):
    from eval.run import _init as run_init
    run_init(False, False, 15, env_kw, llm_cache)
    patch(mode, gold)
    if fix:
        select_fix()


def _job(job: dict) -> dict:
    from eval.run import _job as run_job
    return run_job(job)


def run(mode: str, split: str, map_kind: str, out: Path, workers: int = 3, llm_cache: str | None = None,
        tasks: list[dict] | None = None, variants=T.VARIANTS, fix: bool = False) -> list[dict]:
    from eval.run import SEARCH, gold_keys_by_task
    files = [T.TASK_DIR / f"{split}_{f}.jsonl" for f in SITES.values()]
    tasks = tasks if tasks is not None else [t for t in T.load_tasks(files) if t["expected"] != "unreachable"]
    maps = {s: str(MAP_ROOTS[map_kind] / s) for s in SITES}
    gold = oracle_keys(tasks, maps, WALKED if map_kind == "oracle" else None)
    search = None
    if mode == "cands":
        from eval.llm import available
        if not available():
            raise SystemExit(3)
    if mode in ("cands", "b0"):
        search = {**SEARCH["graph-fs"], "cache_dir": str(Path(llm_cache) / "rerank")}
    if mode == "b0":     # 캐시만: 서버가 살아 있어도 안 부름(캐시에 새 답을 써서 재현 입력을 바꾸지 않게, 독립 리뷰 지적)
        from eval.reachable_analysis import DEAD_LLM
        search["llm_url"] = DEAD_LLM
    env_kw = {"maps": maps, "search": search, "mutation": None, "label_sets": None}
    gk = gold_keys_by_task(tasks, maps)
    jobs = [{"system": "S0", "task": t, "variant": v, "request": q, "mode": "stop", "gold_keys": gk[t["id"]]}
            for t, v, q in T.episodes(tasks, variants)]
    out.mkdir(parents=True, exist_ok=True)
    t0, rows = time.time(), []
    with ProcessPoolExecutor(max(1, min(3, workers)), initializer=_init, initargs=(mode, gold, env_kw, llm_cache, fix)) as ex:
        for i, f in enumerate(as_completed([ex.submit(_job, j) for j in jobs])):
            r = f.result()
            rows.append(r)
            print(f"[{i + 1}/{len(jobs)}] {mode} {r['task']} {r['variant']:10s} success={int(r['success'])} end={r['end']}", flush=True)
    for r in rows:
        p = out / "traces" / f"{r['task']}__{r['variant']}__{r['mode']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    rows.sort(key=lambda r: (r["task"], r["variant"]))
    meta = {"oracle": mode, "split": split, "map_kind": map_kind, "maps": maps, "n_episodes": len(rows), "select_fix": fix,
            "llm_errors": sum(r.get("llm_errors", 0) for r in rows), "llm_calls": sum(r.get("llm_calls", 0) for r in rows),
            "wall_s": round(time.time() - t0, 1), "date": time.strftime("%Y-%m-%d %H:%M:%S"), "llm_cache": llm_cache}
    slim = [{k: v for k, v in r.items() if k != "trace"} for r in rows]
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": slim}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done {len(rows)} in {meta['wall_s']}s: success {sum(r['success'] for r in rows)}/{len(rows)} -> {out}")
    return slim


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["goal", "cands", "base", "b0"])
    ap.add_argument("--select-fix", action="store_true", help="진단: select 고르기를 CDP char 이벤트로(하네스 한글 select 버그 몫 재기)")
    ap.add_argument("--split", required=True, choices=["fresh", "fresh2", "fresh3"])
    ap.add_argument("--map-kind", default="llm", choices=sorted(MAP_ROOTS))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--llm-cache", help="cands: LLM 캐시 디렉터리(rerank/ 아래에 씀)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.mode in ("cands", "b0") and not a.llm_cache:
        ap.error("cands/b0에는 --llm-cache가 필요")
    run(a.mode, a.split, a.map_kind, Path(a.out), a.workers, a.llm_cache, fix=a.select_fix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
