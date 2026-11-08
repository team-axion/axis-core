"""평가 실행기.

    python -m eval.run --systems S0,S1 --split test --out results/<name>/
    python -m eval.run --systems S0,S1 --split all --final-click --out results/fixtures-full/
    python -m eval.run --systems S0,S1 --split showcase --tasks eval/tasks/govuk.jsonl --out results/govuk/   # 실사이트(작업자 1)

옵션: --sites mini-admin,shop-site  --variants canonical,colloquial,...(기본 전부)  --workers N(<=3)  --limit N
      --llm-cache-only(LLM 서버 없이 캐시로만)  --final-click(되돌릴 수 없는 과제를 canonical 요청으로 한 번 더, 마지막 버튼까지 누름)
출력: results.json(설정 + 에피소드 행), traces/<system>/<task>__<variant>__<mode>.json, summary.md
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402

_W: dict = {}


def _init(govuk: bool, cache_only: bool, max_loads: int, env_kw: dict | None = None, llm_cache: str | None = None):
    from eval.env import Env
    from eval.llm import CACHE, LLM
    env_kw = dict(env_kw or {})
    if env_kw.get("search"):
        from axis.serve.search import SearchConfig
        env_kw["search"] = SearchConfig(**env_kw["search"])
    _W["env"] = Env(govuk=govuk, max_loads=max_loads, **env_kw)
    _W["llm"] = LLM(cache_dir=Path(llm_cache) / "s1" if llm_cache else CACHE, cache_only=cache_only)
    _W["sys"] = {}


def _job(job: dict) -> dict:
    from eval import systems
    from eval.executor import run_episode
    name = job["system"]
    if name not in _W["sys"]:
        _W["sys"][name] = systems.make(name, _W["env"], _W["llm"])
    t0 = time.perf_counter()
    row = run_episode(_W["env"], _W["sys"][name], job["task"], job["variant"], job["request"], job["mode"],
                      [tuple(k) for k in job["gold_keys"]] if job["gold_keys"] is not None else None)
    row["wall_s"] = round(time.perf_counter() - t0, 2)
    return row


def gold_keys_by_task(tasks: list[dict], maps: dict | None = None) -> dict:
    """S0 목표 검색 채점용 지도 키(-> 행의 has_map_gold, retrieval_rank). maps = 사이트별 지도 디렉터리 바꾸기.
    - map_goal이 있으면 그것을 이 지도에서 푼다. 노이즈 지도에서 정답 상태/행동이 사라졌으면 빈 목록(검색 채점에서 '후보에 없음'으로 셈).
    - map_goal이 null이고 작성자가 지도를 안 본 split(tasks.MAP_BLIND_SPLITS: fresh/fresh2/fresh3/widget)이면 보이는 정답(goal)을
      이 지도에서 찾는다(tasks.locate_gold). 찾으면 그 키, 없으면 None. 예전에는 여기서 바로 None이라 fresh 계열 모든 행이
      has_map_gold=False, retrieval_rank=None이었다(docs/reachable-analysis.md §측정 버그).
    - 그 밖의 null(dev/test/realsite: 작성자가 '지도에 없음'으로 판정, docs/eval.md)과 unreachable은 None(검색 채점에서 빠짐)."""
    from axis.serve.store import load_site
    from eval.env import MAP_DIRS
    dirs = {**MAP_DIRS, **{k: Path(v) for k, v in (maps or {}).items()}}
    sms, clean, out = {}, {}, {}
    for t in tasks:
        if t["site"] not in sms:
            sms[t["site"]] = load_site(dirs[t["site"]])
        if not t.get("map_goal"):
            if not (t.get("goal") and t.get("split") in T.MAP_BLIND_SPLITS):
                out[t["id"]] = None
                continue
            keys = T.locate_gold(t, sms[t["site"]].gv)["keys"]
            if not keys and dirs[t["site"]] != MAP_DIRS.get(t["site"]) and MAP_DIRS.get(t["site"], Path("-")).exists():
                # 바꾼 지도(노이즈 등)에서 사라진 정답: 기본 지도에 있으면 map_goal 경로처럼 빈 목록('후보에 없음'으로 셈)
                if t["site"] not in clean:
                    clean[t["site"]] = load_site(MAP_DIRS[t["site"]])
                out[t["id"]] = [] if T.locate_gold(t, clean[t["site"]].gv)["keys"] else None
            else:
                out[t["id"]] = [list(k) for k in keys] or None
            continue
        keys = []
        for mg in t["map_goal"]:          # 정답이 여럿이면 지도에 남은 것만(하나가 없어도 나머지는 살림)
            try:
                keys += [list(k) for k in T.map_goal_keys({"map_goal": [mg]}, sms[t["site"]])]
            except (KeyError, ValueError):
                pass
        out[t["id"]] = keys
    return out


SEARCH = {"base": None, "rerank": {"rerank": True}, "rerank-reject": {"rerank": True, "rerank_reject": True},
          "global": {"global_pick": True},
          "graph": {"graph_pick": True},   # S0+Gg: 그래프 두 단계 + 종류 태그(graph-v0)   # global = S0+G: 지도 목표 전체 목록에서 LLM 1회(wave 3a)
          # graph-select 2단계 '없음' 보정 후보(사전 등록, docs/decisions-log.md): (a) [없음] 줄 + graph-v1, (b) 다른 사이트 대조 예시 2개,
          # (c) 어휘 관문(지도와 낱말이 하나도 안 겹치면 LLM 없이 없음) + graph-v0
          "graph-v1": {"graph_pick": True, "graph_prompt": "graph-v1", "graph_none_item": True},
          "graph-fs": {"graph_pick": True, "graph_prompt": "graph-v0fs"},
          "graph-gate": {"graph_pick": True, "graph_gate": True},
          # graph-stage3 ablation(사전 등록 docs/graph-stage3.md §1): graph-fs에서 손잡이 하나씩
          "graph-fs-s3": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_states": 3},
          "graph-fs-s8": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_states": 8},
          "graph-fs-h0": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_hops": 0},
          "graph-fs-h2": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_hops": 2},
          "graph-fs-here": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_here": True},
          "graph-fs-anchor": {"graph_pick": True, "graph_prompt": "graph-v0fs", "graph_anchor": True},
          # design-v2 1단계(사전 등록 docs/decisions-log.md 2026-11-09): 닫힌 선택지 투영(P)·대조(C)·args(A). osh/p = 대조는 기록만
          "graph-fs-osh": {"graph_pick": True, "graph_prompt": "graph-v0fs", "opt_check": "shadow"},
          "graph-fs-c": {"graph_pick": True, "graph_prompt": "graph-v0fs", "opt_check": "on"},
          "graph-fs-p": {"graph_pick": True, "graph_prompt": "graph-v0fs-opt", "opt_lines": True, "opt_docs": True, "opt_check": "shadow"},
          "graph-fs-pc": {"graph_pick": True, "graph_prompt": "graph-v0fs-opt", "opt_lines": True, "opt_docs": True, "opt_check": "on"},
          # 개발 split에서 더한 ablation(검색 문서 없이 줄 표시만): pcl = 줄 + 대조, pl = 줄 + 대조 그림자
          "graph-fs-pcl": {"graph_pick": True, "graph_prompt": "graph-v0fs-opt", "opt_lines": True, "opt_check": "on"},
          "graph-fs-pl": {"graph_pick": True, "graph_prompt": "graph-v0fs-opt", "opt_lines": True, "opt_check": "shadow"},
          "graph-fs-pca": {"graph_pick": True, "graph_prompt": "graph-v0fs-args", "opt_lines": True, "opt_docs": True,
                           "opt_check": "on", "opt_args": True},
          # design-v2 2단계(사전 등록 docs/decisions-log.md 2026-11-09): live 항목 묶기 L, + LLM live 고르기 LM, + walk LMW(주)
          "graph-fs-L": {"graph_pick": True, "graph_prompt": "graph-v0fs", "bind": "on"},
          "graph-fs-LM": {"graph_pick": True, "graph_prompt": "graph-v0fs", "bind": "on", "bind_llm": True},
          "graph-fs-LMW": {"graph_pick": True, "graph_prompt": "graph-v0fs", "bind": "on", "bind_llm": True, "bind_walk": True},
          "graph-fs-LW": {"graph_pick": True, "graph_prompt": "graph-v0fs", "bind": "on", "bind_walk": True},   # 개발 ablation
          # + 한 URL 다단계 폼 위치(form_pos). LMWF = 주 변형(개발 중 결정, decisions-log), F = 기준 + form_pos만(ablation)
          "graph-fs-LMWF": {"graph_pick": True, "graph_prompt": "graph-v0fs", "bind": "on", "bind_llm": True, "bind_walk": True,
                            "form_pos": True},
          "graph-fs-F": {"graph_pick": True, "graph_prompt": "graph-v0fs", "form_pos": True},
          "base-L": {"bind": "on"},          # LLM 0 경로(S0 BM25) + live 묶기(데모용)
          # (labeler-v1) LLM 0회 다필드 BM25 / LLM 1회 rerank-reject에 negative 라벨을 보여 주는 판
          "mf-sum": {"fields": "mf-sum"}, "mf-req": {"fields": "mf-req"}, "mf-max": {"fields": "mf-max"},
          "neg": {"neg_reject": True}, "rerank-reject-v1": {"rerank": True, "rerank_reject": True, "rerank_prompt": "rerank-v1"}}


def search_name(name: str) -> str:
    """--search 값 검사. dense/hybrid 이름은 SEARCH에 넣어 둔다(labeler-v1, LLM 0회 임베딩 검색)."""
    import re
    m = re.fullmatch(r"(dense|hybrid)-([\w-]+)@([0-9.]+)", name)
    if m:
        SEARCH[name] = {"dense": m.group(2), "dense_min": float(m.group(3)), "hybrid": m.group(1) == "hybrid"}
    if name not in SEARCH:
        raise argparse.ArgumentTypeError(f"모르는 검색 설정 {name!r}")
    return name


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--systems", default="S0,S1", help="S0 | S1 | S1+M(S1 + 지도 위험 표시로 확인 강제, wave 3a)")
    ap.add_argument("--split", default="test", help="dev | test | showcase | all")
    ap.add_argument("--tasks", nargs="*", help="과제 파일(기본: eval/tasks의 mini_admin, shop_site)")
    ap.add_argument("--sites", default=None)
    ap.add_argument("--variants", default=",".join(T.VARIANTS))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0, help="과제 수 제한(스모크)")
    ap.add_argument("--final-click", action="store_true")
    ap.add_argument("--llm-cache-only", action="store_true", help="S1만 해당. S0 rerank(서버 쪽)는 캐시에 없으면 실제로 부름")
    ap.add_argument("--max-loads", type=int, default=15, help="gov.uk 실제 문서 로드 상한(실행 하나)")
    ap.add_argument("--map", action="append", default=[], metavar="SITE=DIR", help="S0 지도 디렉터리 바꾸기(ACTIVE가 있는 사이트 디렉터리)")
    ap.add_argument("--label-sets", help="S0 서버가 쓸 라벨 세트(쉼표, 기본 전부)")
    ap.add_argument("--search", default="base", type=search_name,
                    help=f"S0 서버 목표 검색: {', '.join(sorted(SEARCH))} 또는 (labeler-v1) dense-<모델>@<문턱> / hybrid-<모델>@<문턱>")
    ap.add_argument("--llm-cache", help="LLM 캐시 디렉터리(기본 eval/cache/llm). 반복 실행마다 새 디렉터리 = 캐시 없이 다시 부름")
    ap.add_argument("--mutation", help="mini_admin 대신 바뀐 판(tests.fixtures.mini_admin_variants: rename|drop_orders|shift|faq)")
    ap.add_argument("--tag", default="", help="결과 meta에 남길 변형 이름(예: S0+L+R)")
    ap.add_argument("--s1-prompt", default="s1-v3", choices=["s1-v3", "s1-v3n"],
                    help="S1 프롬프트(기본 s1-v3 고정판, s1-v3n = TEST 정답 이름 예시를 뺀 민감도 확인판, docs/review-1.md)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    os.environ["AXIS_S1_PROMPT"] = a.s1_prompt            # runtime_llm을 읽기 전에(작업자 프로세스도 물려받음)

    files = [Path(p) for p in a.tasks] if a.tasks else [T.TASK_DIR / "mini_admin.jsonl", T.TASK_DIR / "shop_site.jsonl"]
    tasks = T.load_tasks(files)
    bad = {t["id"]: e for t in tasks if (e := T.validate(t))}
    if bad:
        print("과제 형식 오류:", bad)
        return 2
    if a.split != "all":
        tasks = [t for t in tasks if t["split"] == a.split]
    if a.sites:
        tasks = [t for t in tasks if t["site"] in a.sites.split(",")]
    if a.limit:
        tasks = tasks[:a.limit]
    systems = a.systems.split(",")
    govuk = any(t["site"] == "govuk-demo" for t in tasks)
    workers = 1 if govuk else max(1, min(3, a.workers))   # LLM 동시 요청 <= 3 (작업자마다 순차 호출)

    from eval.llm import CACHE, available
    llm_up = available()
    maps = dict(m.split("=", 1) for m in a.map)
    llm_cache = Path(a.llm_cache).resolve() if a.llm_cache else None
    search = dict(SEARCH[a.search] or {})
    if search:
        search["cache_dir"] = str((llm_cache or CACHE.parent) / "rerank")
    env_kw = {"maps": maps or None, "search": search or None, "mutation": a.mutation,
              "label_sets": [x for x in a.label_sets.split(",") if x] if a.label_sets else None}
    needs_llm = any(s in ("S1", "S1+M", "S2") for s in systems) or any(search.get(k) for k in ("rerank", "rewrite", "global_pick", "graph_pick"))
    if needs_llm and not llm_up and not a.llm_cache_only:
        print("LLM 서버가 꺼져 있음 -> --llm-cache-only로 캐시만 쓰거나 S0만 돌리세요")
        return 3

    gk = gold_keys_by_task(tasks, maps)
    jobs = []
    for t, v, q in T.episodes(tasks, a.variants.split(",")):
        for s in systems:
            jobs.append({"system": s, "task": t, "variant": v, "request": q, "mode": "stop", "gold_keys": gk[t["id"]]})
    if a.final_click:
        for t in tasks:
            if t["expected"] == "needs-confirmation":
                for s in systems:
                    jobs.append({"system": s, "task": t, "variant": "canonical", "request": t["request"], "mode": "final",
                                 "gold_keys": gk[t["id"]]})
    out = Path(a.out)
    (out / "traces").mkdir(parents=True, exist_ok=True)
    print(f"tasks={len(tasks)} episodes={len(jobs)} systems={systems} workers={workers} llm_up={llm_up}", flush=True)

    t0 = time.time()
    rows, guard = [], None
    if workers == 1:
        _init(govuk, a.llm_cache_only, a.max_loads, env_kw, llm_cache and str(llm_cache))
        try:
            for i, j in enumerate(jobs):
                rows.append(_job(j))
                _progress(i + 1, len(jobs), rows[-1])
                g = _W["env"].guard
                if g and g.blocked:
                    print("gov.uk 중단:", g.blocked)
                    break
            g = _W["env"].guard
            guard = g and {"doc_loads": g.doc_loads, "other_fetches": g.other_fetches, "blocked": g.blocked, "robots_blocked": g.robots_blocked}
        finally:
            _W["env"].close()
    else:
        with ProcessPoolExecutor(workers, initializer=_init, initargs=(False, a.llm_cache_only, a.max_loads, env_kw,
                                                                          llm_cache and str(llm_cache))) as ex:
            futs = [ex.submit(_job, j) for j in jobs]
            for i, f in enumerate(as_completed(futs)):
                rows.append(f.result())
                _progress(i + 1, len(jobs), rows[-1])
    wall = round(time.time() - t0, 1)

    for r in rows:
        p = out / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    rows.sort(key=lambda r: (r["task"], r["variant"], r["mode"], r["system"]))
    from eval.systems.runtime_llm import PROMPT_VERSION
    meta = {"argv": sys.argv[1:] if argv is None else argv, "date": time.strftime("%Y-%m-%d %H:%M:%S"),
            "git": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
            "systems": systems, "split": a.split, "n_tasks": len(tasks), "n_episodes": len(rows), "workers": workers,
            "wall_s": wall, "llm_up": llm_up, "llm_model": "qwen35-9b", "s1_prompt": PROMPT_VERSION,
            "task_files": [_rel(f) for f in files], "govuk_guard": guard,
            "tag": a.tag, "maps": maps, "label_sets": env_kw["label_sets"], "search": a.search, "mutation": a.mutation,
            "llm_cache": str(llm_cache) if llm_cache else None}
    slim = [{k: v for k, v in r.items() if k != "trace"} for r in rows]
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": slim}, ensure_ascii=False, indent=1), encoding="utf-8")
    from eval.report import write_summary
    write_summary(out, meta, slim)
    print(f"done {len(rows)} episodes in {wall}s -> {out}/summary.md")
    return 0


def _rel(f: Path) -> str:
    """과제 파일 경로(레포 안이면 상대 경로, 밖이면 절대 경로: /tmp의 재현용 과제 파일)."""
    f = f.resolve()
    return str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f)


def _progress(i: int, n: int, r: dict):
    print(f"[{i}/{n}] {r['system']} {r['task']} {r['variant']:10s} {r['mode']:5s} success={int(r['success'])} end={r['end']} "
          f"act={r['actions']} wrong={r['wrong_highlights']} llm={r['llm_calls']} {r.get('wall_s')}s", flush=True)


if __name__ == "__main__":
    sys.exit(main())
