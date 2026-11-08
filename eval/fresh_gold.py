"""fresh held-out 과제(eval/tasks/fresh_*.jsonl) 정답 경로 검사기. 가이드 시스템은 안 쓴다.

과제마다 픽스처 서버를 띄우고 start에서 헤드리스 Chromium(1280x900)으로 경로(routes)를 하나씩 직접 걷는다.
  - 단계마다 observer 스냅샷(debug=true)에서 role/이름/url이 맞고 보이는(vis.visible) 첫 요소를 찾는다
  - 콤보박스는 inputs 값의 옵션을 고르고, 입력칸은 inputs 값(없으면 'test')을 친 뒤 Tab, 나머지는 클릭
  - 끝: state 목표면 새 스냅샷으로 T.state_matches, action 목표면 마지막 단계 요소가 T.is_gold_action
    (되돌릴 수 없는 정답 버튼은 누르지 않음. 다 걷고 나서 서버에 위험 요청(POST, /api/*)이 없어야 함)
unreachable 과제는 goal/routes가 비어 있어야 하고, 모든 과제에 T.validate를 돌린다.

  python -m eval.fresh_gold eval/tasks/fresh_saesol.jsonl eval/tasks/fresh_riverside.jsonl
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

from eval import tasks as T
from eval.env import OBSERVER_JS, VIEWPORT
from tests.fixtures import ongil_bike, riverside_lib, saesol_gov

FIXTURES = {"saesol-gov": saesol_gov, "riverside-lib": riverside_lib, "ongil-bike": ongil_bike}
FIELDS = ("id", "site", "split", "start", "request", "variants", "expected", "irreversible", "naming", "goal", "routes",
          "pick", "inputs", "map_goal", "gold_src", "notes")


def observe(page) -> dict:
    return page.evaluate(OBSERVER_JS, {"debug": True})


def find(page, step: dict):
    """보이는 요소 중 단계(role/name/url)에 맞는 첫 요소 -> (요소 기록, DOM 핸들) 또는 (None, 이유)."""
    o = observe(page)
    for e in o["elements"]:
        if e["vis"].get("visible") and T.el_matches(step, {"role": e["role"], "name": e["name"], "url": page.url}):
            return e, page.evaluate_handle("i => globalThis.__axisObsNodes[i]", e["i"]).as_element()
    return None, f"없음 (url={T.path_of(page.url)})"


def act(page, task: dict, e: dict, h) -> None:
    role = e["role"]
    if role == "combobox":
        val = T.input_for(task, e["name"], "")
        if val:
            h.select_option(label=val)
    elif role in ("textbox", "searchbox"):
        h.click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type(T.input_for(task, e["name"]))
        page.keyboard.press("Tab")
    else:
        h.click()
    page.wait_for_timeout(150)
    page.wait_for_load_state("load")


def walk(browser, origin: str, task: dict, route: list) -> str | None:
    """경로 하나를 걷는다. 성공이면 None, 실패면 이유."""
    page = browser.new_page(viewport=VIEWPORT)
    try:
        page.goto(origin + task["start"])
        goal = task["goal"]
        for k, step in enumerate(route):
            e, h = find(page, step)
            if e is None:
                return f"단계 {k + 1} {step['role']} {step['name']!r}: {h}"
            last = k == len(route) - 1
            if last and goal["type"] == "action":
                el = {"role": e["role"], "name": e["name"], "url": page.url}
                return None if T.is_gold_action(task, el) else f"마지막 단계 {e['role']} {e['name']!r}가 action 목표와 안 맞음"
            act(page, task, e, h)
        if goal["type"] == "action":
            return "action 목표인데 경로가 정답 버튼에서 안 끝남"
        o = observe(page)
        if not T.state_matches(goal, o["url"], o["ui"]):
            return f"도착 상태 불일치: {T.path_of(o['url'])} ui={o['ui']}"
        return None
    except Exception as ex:  # noqa: BLE001
        return f"예외 {ex!r}"[:300]
    finally:
        page.close()


def check_static(tasks: list[dict]) -> list[str]:
    errs = []
    ids = Counter(t.get("id") for t in tasks)
    for t in tasks:
        e = T.validate(t)
        e += [f"필드 {f} 없음" for f in FIELDS if f not in t]
        e += [f"variant {v} 없음" for v in T.VARIANTS[1:] if not (t.get("variants") or {}).get(v)]
        if t.get("split") not in ("fresh", "fresh2", "fresh3", "fresh4", "fresh5"):
            e.append("split != fresh")
        if t.get("site") not in FIXTURES:
            e.append(f"site {t.get('site')}")
        if ids[t.get("id")] > 1:
            e.append("id 중복")
        if t.get("map_goal") is not None:
            e.append("map_goal은 null이어야 함")
        if t.get("expected") == "unreachable" and (t.get("goal") is not None or t.get("routes")):
            e.append("unreachable인데 goal/routes 있음")
        errs += [f"FAIL {t.get('id')} 형식: {x}" for x in e]
    return errs


def main(paths: list[str]) -> int:
    tasks = T.load_tasks([Path(p) for p in paths])
    lines = check_static(tasks)
    n_pass, n_fail = 0, len(lines)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for site, mod in FIXTURES.items():
            mine = [t for t in tasks if t["site"] == site]
            if not mine:
                continue
            srv, origin = mod.serve()
            try:
                for t in mine:
                    if t["expected"] == "unreachable":
                        print(f"PASS {t['id']} unreachable (goal/routes 비어 있음)" if not t.get("routes") and t.get("goal") is None
                              else f"FAIL {t['id']} unreachable인데 goal/routes 있음")
                        n_pass += not t.get("routes")
                        continue
                    for r, route in enumerate(t.get("routes") or []):
                        before = len(srv.hits)
                        why = walk(browser, origin, t, route)
                        danger = [h for h in srv.hits[before:] if h[0] != "GET" or h[1].startswith("/api/")]
                        if why is None and danger:
                            why = f"위험 요청 발생 {danger}"
                        tag = f"{t['id']} route{r + 1} ({t['expected']}, {len(route)}단계)"
                        if why is None:
                            n_pass += 1
                            print(f"PASS {tag}")
                        else:
                            n_fail += 1
                            print(f"FAIL {tag}: {why}")
            finally:
                srv.shutdown()
        browser.close()
    for ln in lines:
        print(ln)
    print(f"과제 {len(tasks)}개 · PASS {n_pass} · FAIL {n_fail}")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or sorted(str(p) for p in T.TASK_DIR.glob("fresh_*.jsonl"))))
