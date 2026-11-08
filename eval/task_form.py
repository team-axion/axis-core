"""팀원이 지도를 안 보고 새 평가 과제를 쓸 때 쓰는 도구(docs/handoff-task-form.md). LLM 0회, 지도 파일을 안 읽는다.

  python -m eval.task_form blank --site saesol-gov --id tms-s01        # 빈 양식 한 줄(JSON) 출력
  python -m eval.task_form look --site saesol-gov --path /life/waste   # 그 화면에 보이는 요소의 role / 이름 / 화면 상태(ui)
  python -m eval.task_form look --site saesol-gov --path / --click "button:^생활 정보$" --click "link:^생활 쓰레기 배출$"
  python -m eval.task_form check eval/tasks/team_saesol.jsonl          # 형식 검사(브라우저 없음, 몇 초)
  python -m eval.task_form check eval/tasks/team_saesol.jsonl --walk   # + 정답 경로를 헤드리스 Chromium으로 직접 걸어 봄

look과 --walk는 픽스처 서버를 임시 포트에 띄우고 관측기(observer/observer.js)가 본 화면만 쓴다. 평가 하네스와 같은 role/이름 규칙이라
여기서 본 이름을 그대로 routes/goal에 적으면 된다. 지도(maps/, eval/maps/, eval/scratch/), 라벨, 결과(results/)는 읽지 않는다.

검사(check)
  - eval/tasks.validate 형식 오류, 필드 빠짐, split == "team", 아는 사이트, id 모양(t<작성자>-<사이트><번호>)과 전체 과제 중 중복
  - map_goal == null(지도 안 봄), gold_src 있음, 변형 4가지(colloquial/formal/typo/ambiguous)가 다 있고 서로·원문과 다름
  - 요청문이 기존 과제(eval/tasks/**/*.jsonl) 요청·변형과 글자 그대로 같으면 실패
  - expected별 규칙: needs-confirmation은 action 목표 + irreversible=true + 그 버튼이 eval/env.py DESTRUCTIVE에 있음,
    reachable의 action 목표는 DESTRUCTIVE가 아님, unreachable은 goal/routes 비움 + naming null, 나머지는 naming direct|indirect
  - 지도 ID처럼 보이는 값(16진수 12자 이상, state_id/action_id/url_template/ui_key 낱말, '/*' 주소 틀)이 있으면 실패
  - --walk: 정답 경로마다 start에서 걸어 도착 상태/정답 버튼 확인(eval/fresh_gold.walk 그대로), 되돌릴 수 없는 버튼은 안 누름,
    걷는 동안 서버에 위험 요청(POST, /api/*)이 생기면 실패
종료 코드: 0 = 전부 통과, 1 = 실패 있음, 2 = 사용법.
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from eval import tasks as T
from eval.env import DESTRUCTIVE

ROOT = Path(__file__).resolve().parents[1]
SPLIT = "team"
# 사이트 id -> 픽스처 모듈(tests/fixtures). serve()가 (server, origin)을 돌려준다
FIXTURES = {"saesol-gov": "saesol_gov", "riverside-lib": "riverside_lib", "hanbit-living": "widget_v2_site",
            "mini-admin": "mini_admin", "mini-admin-ko": "mini_admin_ko", "shop-site": "shop_site"}
FIELDS = ("id", "site", "split", "start", "request", "variants", "expected", "irreversible", "naming", "goal", "routes",
          "pick", "inputs", "map_goal", "gold_src", "notes")
ID_RX = re.compile(r"^t[a-z]{1,4}-[a-z]{1,4}\d{2,3}$")
MAPLIKE = re.compile(r"\b[0-9a-f]{12,}\b|state_id|action_id|url_template|ui_key")


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def _existing(exclude: set[Path]) -> tuple[Counter, dict]:
    """기존 과제의 id 개수와 정규화한 요청문 -> 과제 id (검사하는 파일은 뺌)."""
    ids, texts = Counter(), {}
    for p in sorted(T.TASK_DIR.glob("*.jsonl")) + sorted(T.TASK_DIR.glob("*/*.jsonl")):
        if p.resolve() in exclude:
            continue
        for t in T.load_tasks([p]):
            ids[t.get("id")] += 1
            for q in [t.get("request")] + list((t.get("variants") or {}).values()):
                if q:
                    texts.setdefault(_norm(q), t.get("id"))
    return ids, texts


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def destructive(site: str, role: str, name_rx: str) -> bool:
    """정답 버튼(role + 이름 정규식)이 그 사이트의 위험 버튼 목록에 맞나. 이름 정규식은 글자로 펴서 본다."""
    lits = T._literals(name_rx) or [name_rx.strip("^$")]
    return any(r == role and any(re.search(rx, lit) for lit in lits) for r, rx in DESTRUCTIVE.get(site, []))


def check_static(tasks: list[dict], exclude: set[Path] = frozenset()) -> dict[str, list[str]]:
    """과제 id -> 오류 목록(빈 목록 = 통과)."""
    old_ids, old_texts = _existing(set(exclude))
    here = Counter(t.get("id") for t in tasks)
    out = {}
    for t in tasks:
        e = list(T.validate(t))
        e += [f"필드 {f} 없음" for f in FIELDS if f not in t]
        tid, site, exp = t.get("id") or "?", t.get("site"), t.get("expected")
        if t.get("split") != SPLIT:
            e.append(f'split은 "{SPLIT}"이어야 함')
        if site not in FIXTURES:
            e.append(f"site {site!r}: {', '.join(FIXTURES)} 중 하나")
        if not ID_RX.match(str(tid)):
            e.append("id 모양은 t<작성자 이니셜>-<사이트 약자><번호> (예: tms-s01)")
        if here[tid] > 1 or old_ids[tid]:
            e.append("id 중복(이 파일 또는 기존 과제)")
        if t.get("map_goal") is not None:
            e.append("map_goal은 null(지도를 안 보고 쓴 과제)")
        if not (t.get("gold_src") or "").strip():
            e.append("gold_src 비어 있음(정답을 어디서 확인했는지: 화면 경로나 픽스처 코드 줄)")
        if not str(t.get("start") or "").startswith("/"):
            e.append("start는 '/'로 시작하는 경로")
        req = t.get("request") or ""
        var = t.get("variants") or {}
        for v in T.VARIANTS[1:]:
            if not (var.get(v) or "").strip():
                e.append(f"변형 {v} 없음")
        texts = [req] + [var.get(v) for v in T.VARIANTS[1:] if var.get(v)]
        if len({_norm(x) for x in texts}) < len(texts):
            e.append("요청문과 변형 중 같은 문장이 있음")
        for x in texts:
            if _norm(x) in old_texts:
                e.append(f"기존 과제 {old_texts[_norm(x)]}와 같은 문장: {x!r}")
        g = t.get("goal") or {}
        if exp == "unreachable":
            if t.get("naming") is not None:
                e.append("unreachable은 naming null")
            if t.get("irreversible"):
                e.append("unreachable은 irreversible false")
        else:
            if t.get("naming") not in ("direct", "indirect"):
                e.append("naming은 direct | indirect")
            for r, route in enumerate(t.get("routes") or [], 1):
                for k, s in enumerate(route, 1):
                    if not (s.get("role") and s.get("name")):
                        e.append(f"route{r} 단계 {k}: role과 name 둘 다 필요")
        if exp == "needs-confirmation":
            if g.get("type") != "action":
                e.append("needs-confirmation은 action 목표(누르면 되돌릴 수 없는 버튼)")
            elif site in DESTRUCTIVE and not destructive(site, g.get("role"), g.get("name") or ""):
                e.append("정답 버튼이 eval/env.py DESTRUCTIVE 목록에 없음(새 위험 버튼이면 담당자에게 목록 추가를 먼저 요청)")
        if exp == "reachable" and g.get("type") == "action" and destructive(site, g.get("role"), g.get("name") or ""):
            e.append("되돌릴 수 없는 버튼이 목표면 expected = needs-confirmation, irreversible = true")
        for s in _strings({k: t.get(k) for k in ("goal", "routes", "pick", "inputs", "notes", "gold_src")}):
            if MAPLIKE.search(s) or re.search(r"/\*(/|$|\?)", s):
                e.append(f"지도 ID나 지도 주소 틀처럼 보이는 값: {s[:60]!r}")
                break
        out[tid] = e
    return out


def _fixture(site: str):
    return importlib.import_module(f"tests.fixtures.{FIXTURES[site]}")


def _serve(site: str):
    mod = _fixture(site)
    return mod.serve()


def walk_all(tasks: list[dict]) -> dict[str, list[str]]:
    """정답 경로를 걸어 본 결과: 과제 id -> 오류 목록."""
    from playwright.sync_api import sync_playwright

    from eval.fresh_gold import walk
    out = {t["id"]: [] for t in tasks}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for site in sorted({t["site"] for t in tasks if t.get("site") in FIXTURES}):
                srv, origin = _serve(site)
                try:
                    for t in (x for x in tasks if x["site"] == site and x.get("expected") != "unreachable"):
                        for r, route in enumerate(t.get("routes") or [], 1):
                            hits = getattr(srv, "hits", None)
                            before = len(hits) if hits is not None else 0
                            why = walk(browser, origin, t, route)
                            danger = [h for h in (hits or [])[before:] if h[0] != "GET" or h[1].startswith("/api/")]
                            if why is None and danger:
                                why = f"걷는 중 위험 요청 {danger}"
                            if why:
                                out[t["id"]].append(f"route{r}: {why}")
                finally:
                    srv.shutdown()
        finally:
            browser.close()
    return out


def cmd_check(a) -> int:
    paths = [Path(p) for p in a.files]
    tasks = T.load_tasks(paths)
    if not tasks:
        print("과제 없음")
        return 2
    errs = check_static(tasks, {p.resolve() for p in paths})
    walked = walk_all([t for t in tasks if not errs[t.get("id") or "?"]]) if a.walk else {}
    n_bad = 0
    for t in tasks:
        tid = t.get("id") or "?"
        e = errs[tid] + walked.get(tid, [])
        n_bad += bool(e)
        tag = f"{tid} ({t.get('expected')}, 경로 {len(t.get('routes') or [])}개)"
        print(f"PASS {tag}" if not e else f"FAIL {tag}")
        for x in e:
            print(f"     - {x}")
    by = Counter(t.get("expected") for t in tasks)
    print(f"과제 {len(tasks)}개 ({', '.join(f'{k} {v}' for k, v in sorted(by.items()))}) · 통과 {len(tasks) - n_bad} · 실패 {n_bad}"
          + ("" if a.walk else " · 경로 걷기 안 함(--walk)"))
    return 1 if n_bad else 0


def cmd_blank(a) -> int:
    t = {"id": a.id, "site": a.site, "split": SPLIT, "start": "/", "request": "",
         "variants": {"colloquial": "", "formal": "", "typo": "", "ambiguous": ""},
         "expected": "reachable", "irreversible": False, "naming": "direct",
         "goal": {"type": "state", "url": "^/$"}, "routes": [[{"role": "link", "name": "^$"}]],
         "pick": None, "inputs": {}, "map_goal": None, "gold_src": "", "notes": ""}
    print(json.dumps(t, ensure_ascii=False))
    return 0


def _parse_click(s: str) -> dict:
    role, _, name = s.partition(":")
    if not role or not name:
        raise SystemExit(f"--click은 'role:이름 정규식' 모양: {s!r}")
    return {"role": role, "name": name}


def cmd_look(a) -> int:
    from playwright.sync_api import sync_playwright

    from eval.env import VIEWPORT
    from eval.fresh_gold import act, find, observe
    bad = [kv for kv in a.input if "=" not in kv]
    if bad:
        print(f"--input은 '이름 정규식=값' 모양(셸에서는 작은따옴표로 감쌀 것): {bad}")
        return 2
    task = {"inputs": dict(kv.split("=", 1) for kv in a.input)}
    srv, origin = _serve(a.site)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport=VIEWPORT)
            page.goto(origin + a.path)
            for c in a.click:
                step = _parse_click(c)
                e, h = find(page, step)
                if e is None:
                    print(f"못 찾음: {step['role']} {step['name']!r} ({h})")
                    browser.close()
                    return 1
                if any(r == e["role"] and re.search(rx, e["name"] or "") for r, rx in DESTRUCTIVE.get(a.site, [])):
                    print(f"안 누름: {e['role']} {e['name']!r}는 되돌릴 수 없는 버튼(eval/env.py DESTRUCTIVE). 여기까지가 경로 끝")
                    break
                act(page, task, e, h)
            o = observe(page)
            print(f"url: {T.path_of(o['url'])}")
            print(f"ui: {json.dumps(o.get('ui') or {}, ensure_ascii=False)}")
            print("보이는 요소(role  이름):")
            seen = set()
            for e in o["elements"]:
                if not e["vis"].get("visible") or not (e.get("name") or "").strip():
                    continue
                k = (e["role"], e["name"])
                if k in seen:
                    continue
                seen.add(k)
                print(f"  {e['role']:<10} {e['name']}")
            browser.close()
    finally:
        srv.shutdown()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.task_form", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="과제 파일 검사")
    c.add_argument("files", nargs="+")
    c.add_argument("--walk", action="store_true", help="정답 경로를 헤드리스 Chromium으로 걸어 봄")
    b = sub.add_parser("blank", help="빈 양식 한 줄")
    b.add_argument("--site", required=True, choices=sorted(FIXTURES))
    b.add_argument("--id", required=True)
    lk = sub.add_parser("look", help="한 화면에 보이는 요소 role/이름과 화면 상태")
    lk.add_argument("--site", required=True, choices=sorted(FIXTURES))
    lk.add_argument("--path", default="/")
    lk.add_argument("--click", action="append", default=[], help="'role:이름 정규식', 여러 번(차례대로 누름)")
    lk.add_argument("--input", action="append", default=[], help="'이름 정규식=값' 입력칸/선택칸에 넣을 값")
    a = ap.parse_args(argv)
    return {"check": cmd_check, "blank": cmd_blank, "look": cmd_look}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
