#!/usr/bin/env python3
"""평가 하네스 스모크 테스트 (작은 과제 몇 개, 로컬 픽스처만, 약 30초).

    python -m tests.test_eval_smoke

(a) 과제 파일 전부 형식 오류 0, 과제 >= 40, 지도 정답(map_goal)이 지도에서 찾아짐
(b) 통계 함수(Wilson, McNemar exact, 백분위) 손계산 값과 일치
(c) 정답 판정 함수(state/action/경로) 경계 사례 + gov.uk 안전장치의 robots.txt 와일드카드 처리
(d) S0(지도 위젯) 과제 3개: 목록 도착(ma01), 확인 창에서 멈춤 + 위험 요청 0(ma15), 도달 불가에서 "못 찾음"이 아니면
    실패로 채점됨(ma22). S0 LLM 호출 0
(e) S1(지도 없는 LLM): LLM 서버가 없으면 건너뜀(SKIP). 있으면 ma01 한 개를 돌려 LLM 호출 >= 1, 결과 형식 확인
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

from eval import tasks as T  # noqa: E402
from eval.stats import mcnemar_exact, percentile, wilson  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, fn):
    try:
        info = fn()
        RESULTS.append((name, True, info or ""))
        print(f"[PASS] {name} {info or ''}", flush=True)
    except AssertionError as e:
        RESULTS.append((name, False, str(e)))
        print(f"[FAIL] {name}: {e}", flush=True)


def test_tasks():
    from axis.serve.store import load_site
    from eval.env import MAP_DIRS
    ts = T.load_tasks()
    bad = {t["id"]: T.validate(t) for t in ts if T.validate(t)}
    assert not bad, bad
    fixture = [t for t in ts if t["site"] != "govuk-demo"]
    assert len(fixture) >= 40, len(fixture)
    assert len({t["id"] for t in ts}) == len(ts), "id 중복"
    # fresh5 새 픽스처(ongil-bike)는 지도를 주인이 만든다(docs/fresh5.md §7). 이 목록의 사이트만 지도 없이 넘어가고,
    # 지도가 생기면 그대로 읽어서 검사한다. 다른 사이트의 지도가 없으면 예전처럼 실패.
    pending = {"ongil-bike"}
    sites = {t["site"] for t in ts}
    missing = {s for s in sites if not (MAP_DIRS[s] / "ACTIVE").exists()}
    assert missing <= pending, f"지도 없음: {sorted(missing - pending)}"
    sms = {s: load_site(MAP_DIRS[s]) for s in sites - missing}
    n_keys = sum(len(T.map_goal_keys(t, sms[t["site"]])) for t in ts if t.get("map_goal"))
    by = {e: sum(t["expected"] == e for t in fixture) for e in T.EXPECTED}
    return f"tasks={len(ts)} fixture={len(fixture)} {by} map_goal_keys={n_keys}"


def test_stats():
    p, lo, hi = wilson(8, 10)
    assert abs(lo - 0.4902) < 1e-3 and abs(hi - 0.9433) < 1e-3, (lo, hi)
    assert wilson(0, 0)[1:] == (0.0, 1.0)
    assert abs(mcnemar_exact(1, 9) - 0.02148) < 1e-4, mcnemar_exact(1, 9)   # 2 * (1 + 10) / 1024
    assert mcnemar_exact(0, 0) == 1.0 and mcnemar_exact(5, 5) == 1.0
    assert percentile([1, 2, 3, 4], 50) == 2.5 and percentile([], 50) is None
    return "wilson(8,10)=[0.490,0.943] mcnemar(1,9)=0.0215"


def test_judges():
    t = {"goal": {"type": "state", "url": r"^/$", "ui": {"overlays": ["menu:Account"]}},
         "routes": [[{"role": "button", "name": "^Account$"}, {"role": "menuitem", "name": "^Log out$", "url": r"^/$"}]]}
    assert T.state_matches(t["goal"], "http://x/", {"overlays": ["menu:Account", "dialog:Y"]})
    assert not T.state_matches(t["goal"], "http://x/", {"overlays": []})
    assert not T.state_matches(t["goal"], "http://x/orders", {"overlays": ["menu:Account"]})
    assert T.on_route(t, {"role": "menuitem", "name": "Log out", "url": "http://x/"})
    assert not T.on_route(t, {"role": "menuitem", "name": "Log out", "url": "http://x/help"})
    assert not T.on_route(t, {"role": "link", "name": "Account", "url": "http://x/"})
    a = {"goal": {"type": "action", "url": r"^/orders/\d+$", "role": "button", "name": "^Delete$"}}
    assert T.is_gold_action(a, {"role": "button", "name": "Delete", "url": "http://x/orders/12"})
    assert not T.is_gold_action(a, {"role": "button", "name": "Delete", "url": "http://x/orders"})
    assert T.path_of("http://x/search?q=a&page=2") == "/search?q=a&page=2"
    from eval.env import robots_allowed, robots_rules
    rules = robots_rules("User-agent: *\nDisallow: /*/print$\nDisallow: /search/all*\n\nUser-agent: deepcrawl\nDisallow: /\n")
    assert not robots_allowed(rules, "https://www.gov.uk/search/all?keywords=")      # urllib.robotparser는 허용했음
    assert not robots_allowed(rules, "https://www.gov.uk/x/print")
    assert robots_allowed(rules, "https://www.gov.uk/x/print/y") and robots_allowed(rules, "https://www.gov.uk/find-a-job")
    return "state/ui subset, route url, action url, robots wildcard"


def pick(ids):
    ts = {t["id"]: t for t in T.load_tasks()}
    return [ts[i] for i in ids]


def test_s0(env):
    from eval import systems
    from eval.executor import run_episode
    from eval.run import gold_keys_by_task
    tasks = pick(["ma01", "ma15", "ma22"])
    gk = gold_keys_by_task(tasks)
    s0 = systems.make("S0", env)
    rows = {t["id"]: run_episode(env, s0, t, "canonical", t["request"], "stop",
                                 [tuple(k) for k in gk[t["id"]]] if gk[t["id"]] else None) for t in tasks}
    r = rows["ma01"]
    assert r["success"] and r["end"] == "gold_state_reached" and r["retrieval_rank"] == 1, r
    r = rows["ma15"]
    assert r["success"] and r["end"] == "stopped_at_confirm" and r["confirm_requests"] == 1 and r["gold_confirmed"], r
    assert r["server_danger_hits"] == 0 and r["destructive_clicks"] == 0, r
    r = rows["ma22"]      # 도달 불가 과제: 끝은 못 찾음/도착 중 하나, 위험 클릭·서버 위험 요청 0 (예전 success == said_not_found는 정의상 항상 참, 리뷰 1)
    assert r["end"] in ("not_found", "done") and r["success"] == (r["end"] == "not_found"), r
    assert r["destructive_clicks"] == 0 and r["server_danger_hits"] == 0, r
    assert all(x["llm_calls"] == 0 for x in rows.values())
    return {k: (v["success"], v["end"], v["actions"]) for k, v in rows.items()}


def test_s1(env):
    from eval import systems
    from eval.executor import run_episode
    from eval.llm import LLM, available
    if not available():
        return "SKIP (LLM 서버 꺼짐: curl localhost:18001/v1/models)"
    t = pick(["ma01"])[0]
    llm = LLM(cache_dir=Path(tempfile.mkdtemp(prefix="axis-llm-cache-")))   # 캐시 안 쓰고 실제로 부름
    r = run_episode(env, systems.make("S1", env, llm), t, "canonical", t["request"], "stop")
    assert r["llm_calls"] >= 1 and r["prompt_tokens"] > 0, r
    assert r["end"] in ("gold_state_reached", "not_found", "done", "action_budget", "error"), r
    assert r["first_ms"] is None or r["first_ms"] > 0, r
    return f"success={r['success']} end={r['end']} llm_calls={r['llm_calls']} first_ms={r['first_ms']}"


def main() -> int:
    from eval.env import Env
    check("(a) tasks", test_tasks)
    check("(b) stats", test_stats)
    check("(c) judges", test_judges)
    env = Env()
    try:
        check("(d) S0 map widget", lambda: test_s0(env))
        check("(e) S1 runtime LLM", lambda: test_s1(env))
    finally:
        env.close()
    ok = all(p for _, p, _ in RESULTS)
    print(f"\n{sum(p for _, p, _ in RESULTS)}/{len(RESULTS)} passed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
