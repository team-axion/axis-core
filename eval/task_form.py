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
  - 요청문이나 변형이 같은 사이트의 기존 과제(eval/tasks/**/*.jsonl, 예시 파일) 또는 이 파일의 다른 과제와 글자 그대로 같으면 실패(공백 빼고 8자 미만은 봐줌)
  - 칸 타입이 틀리거나 JSON이 아닌 줄, 파일 맨 앞 BOM은 예외 대신 FAIL 줄로
  - expected별 규칙: needs-confirmation은 action 목표 + irreversible=true + 그 버튼이 eval/env.py DESTRUCTIVE에 있음,
    reachable은 irreversible=false이고 목표가 DESTRUCTIVE가 아님, unreachable은 goal/routes 비움 + naming null, 나머지는 naming direct|indirect
  - 경로 단계 중 DESTRUCTIVE에 맞을 수 있는 것(과제 정규식과 위험 목록을 두 방향으로 봄)은 needs-confirmation 경로의 마지막 단계에만
  - 지도 ID처럼 보이는 값(16진수 12자 이상, state_id/action_id/url_template/ui_key 낱말, '/*' 주소 틀)이 있으면 실패
  - --walk: 정답 경로마다 start에서 걸어 도착 상태/정답 버튼 확인(eval/fresh_gold.walk 그대로), 되돌릴 수 없는 버튼은 안 누름,
    걷는 동안 픽스처가 센 위험 요청(dangerous_hits: POST, /api/*, mini_admin의 /logout)이 생기면 실패, 요청 기록이 없는 shop-site도 실패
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
EXAMPLES = ROOT / "docs" / "handoff-task-form-examples.jsonl"   # 예시(평가에 안 씀). id 앞머리 tex-는 이 파일 전용
# 사이트 id -> 픽스처 모듈(tests/fixtures). serve()가 (server, origin)을 돌려준다
FIXTURES = {"saesol-gov": "saesol_gov", "riverside-lib": "riverside_lib", "hanbit-living": "widget_v2_site",
            "mini-admin": "mini_admin", "mini-admin-ko": "mini_admin_ko", "shop-site": "shop_site", "ongil-bike": "ongil_bike"}
FIELDS = ("id", "site", "split", "start", "request", "variants", "expected", "irreversible", "naming", "goal", "routes",
          "pick", "inputs", "map_goal", "gold_src", "notes")      # eval/fresh_gold.FIELDS와 같음(그쪽은 playwright를 import)
ID_RX = re.compile(r"^t[a-z]{1,4}-[a-z]{1,4}\d{2,3}$")
# 지도 ID(소문자 16진수 12자 이상, 글자 a-f가 하나는 있음: 카드 번호 같은 숫자만은 안 잡음)와 지도 칸 이름
MAPLIKE = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-f]*[a-f])[0-9a-f]{12,}(?![0-9A-Za-z])|state_id|action_id|url_template|ui_key")
MIN_DUP_CHARS = 8          # 이보다 짧은 문장(공백 빼고)은 기존 과제와 겹쳐도 됨('등본', '여권' 같은 모호 변형). eval/leakcheck.MIN_CHARS와 같은 값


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


def load_file(p: Path) -> list[dict]:
    """과제 파일 읽기. 줄마다 JSON 하나. 못 읽는 줄은 {'id': '<파일>:<줄>', '_load_error': 이유}로 남겨 FAIL로 보인다.
    BOM은 평가 하네스(eval/tasks.load_tasks, leakcheck)가 못 읽으므로 실패로 남기고, 나머지 줄은 BOM을 떼고 계속 검사한다."""
    out = []
    raw = Path(p).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        out.append({"id": f"{Path(p).name}:BOM", "_load_error": "파일 맨 앞에 BOM이 있음(평가 하네스가 못 읽음). UTF-8, BOM 없이 다시 저장"})
    for n, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        where = f"{Path(p).name}:{n}"
        try:
            t = json.loads(line)
        except json.JSONDecodeError as ex:
            out.append({"id": where, "_load_error": f"JSON 아님: {ex}"})
            continue
        if not isinstance(t, dict):
            out.append({"id": where, "_load_error": "한 줄이 JSON 객체({...})가 아님"})
            continue
        t["_file"] = where
        out.append(t)
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _dup_key(s) -> str | None:
    """겹침 검사용 정규화 문장. 짧은 문장은 None(검사 안 함)."""
    if not isinstance(s, str):
        return None
    k = _norm(s)
    return k if len(k.replace(" ", "")) >= MIN_DUP_CHARS else None


def _texts(t: dict) -> list[str]:
    var = t.get("variants") if isinstance(t.get("variants"), dict) else {}
    return [x for x in [t.get("request")] + [var.get(v) for v in T.VARIANTS[1:]] if isinstance(x, str) and x]


def _existing(exclude: set[Path]) -> tuple[Counter, dict, list[str]]:
    """기존 과제(eval/tasks/**/*.jsonl + 예시 파일)의 id 개수, (사이트, 정규화 문장) -> 과제 id, 못 읽은 파일 경고. 검사하는 파일은 뺌."""
    ids, texts, warn = Counter(), {}, []
    files = sorted(T.TASK_DIR.glob("*.jsonl")) + sorted(T.TASK_DIR.glob("*/*.jsonl")) + [EXAMPLES]
    for p in files:
        if not p.exists() or p.resolve() in exclude:
            continue
        try:
            rows = load_file(p)
        except (OSError, UnicodeDecodeError) as ex:
            warn.append(f"기존 과제 파일 {p.name}을 못 읽어 겹침 검사에서 뺌: {ex}")
            continue
        bad = [r["id"] for r in rows if "_load_error" in r]
        if bad:
            warn.append(f"기존 과제 파일 {p.name}에 못 읽는 줄 {len(bad)}개(겹침 검사에서 뺌): {bad[:3]}")
        for t in rows:
            if "_load_error" in t:
                continue
            ids[t.get("id")] += 1
            for q in _texts(t):
                k = _dup_key(q)
                if k:
                    texts.setdefault((t.get("site"), k), t.get("id"))
    return ids, texts, warn


def destructive(site: str, role: str, name_rx: str) -> bool:
    """이 요소(role + 이름 정규식)가 그 사이트의 되돌릴 수 없는 버튼(eval/env.py DESTRUCTIVE)일 수 있나.
    채점은 re.search(이름 정규식, 화면 이름)이라 두 방향을 다 본다: 위험 목록을 글자로 편 이름에 과제 정규식이 맞거나
    (예: '제출$', '(?i)^신청서 제출$'), 과제 정규식을 글자로 편 이름이 위험 목록에 맞거나."""
    if not isinstance(name_rx, str) or not name_rx:
        return False
    try:
        rx = re.compile(name_rx)
    except re.error:
        return False
    mine = T._literals(name_rx) or [name_rx.strip("^$")]
    for r, drx in DESTRUCTIVE.get(site, []):
        if r != role:
            continue
        if any(rx.search(lit) for lit in T._literals(drx)) or any(re.search(drx, lit) for lit in mine):
            return True
    return False


def _shape_errors(t: dict) -> list[str]:
    """타입이 틀린 칸(여기서 걸리면 다른 검사를 안 함: 예외 대신 FAIL 줄로)."""
    e = []
    if not isinstance(t.get("variants", {}), dict):
        e.append("variants는 {\"colloquial\": …, \"formal\": …, \"typo\": …, \"ambiguous\": …} 객체")
    if t.get("goal") is not None and not isinstance(t.get("goal"), dict):
        e.append("goal은 객체 또는 null")
    if not isinstance(t.get("inputs", {}), dict):
        e.append("inputs는 {이름 정규식: 값} 객체")
    routes = t.get("routes", [])
    if not isinstance(routes, list) or not all(isinstance(r, list) and all(isinstance(s, dict) for s in r) for r in routes):
        e.append("routes는 경로 목록의 목록: [[{\"role\": …, \"name\": …}, …], …] (안쪽 [ ]를 빠뜨리기 쉬움)")
    for k in ("request", "start", "gold_src", "notes"):
        if t.get(k) is not None and not isinstance(t.get(k), str):
            e.append(f"{k}는 문자열")
    return e


def check_static(tasks: list[dict], exclude: set[Path] = frozenset(), allow_examples: bool = False) -> dict[str, list[str]]:
    """과제 id -> 오류 목록(빈 목록 = 통과). allow_examples = 예시 파일 자체를 검사할 때만(tex- id 허용)."""
    old_ids, old_texts, _ = _existing(set(exclude))
    here = Counter(t.get("id") for t in tasks)
    in_file: dict = {}
    out: dict[str, list[str]] = {}
    for t in tasks:
        tid = str(t.get("id") or "?")
        e = out.setdefault(tid, [])
        if "_load_error" in t:
            e.append(t["_load_error"])
            continue
        shape = _shape_errors(t)
        if shape:
            e += shape
            continue
        e += list(T.validate(t))
        e += [f"필드 {f} 없음" for f in FIELDS if f not in t]
        site, exp = t.get("site"), t.get("expected")
        if t.get("split") != SPLIT:
            e.append(f'split은 "{SPLIT}"이어야 함')
        if site not in FIXTURES:
            e.append(f"site {site!r}: {', '.join(FIXTURES)} 중 하나")
        if not ID_RX.match(tid):
            e.append("id 모양은 t<작성자 이니셜>-<사이트 약자><번호> (예: tms-s01)")
        elif tid.startswith("tex-") and not allow_examples:
            e.append("id 앞머리 tex-는 예시 전용(docs/handoff-task-form-examples.jsonl). 내 이니셜로 바꿈")
        if here[t.get("id")] > 1 or old_ids[t.get("id")]:
            e.append("id 중복(이 파일 또는 기존 과제)")
        if t.get("map_goal") is not None:
            e.append("map_goal은 null(지도를 안 보고 쓴 과제)")
        if not (t.get("gold_src") or "").strip():
            e.append("gold_src 비어 있음(정답을 어디서 확인했는지: 화면 경로나 픽스처 코드 줄)")
        if not str(t.get("start") or "").startswith("/"):
            e.append("start는 '/'로 시작하는 경로")
        var = t.get("variants") or {}
        for v in T.VARIANTS[1:]:
            if not (var.get(v) or "").strip():
                e.append(f"변형 {v} 없음")
        texts = _texts(t)
        if len({_norm(x) for x in texts}) < len(texts):
            e.append("요청문과 변형 중 같은 문장이 있음")
        for x in texts:
            k = _dup_key(x)
            if not k:
                continue
            if (site, k) in old_texts:
                e.append(f"기존 과제 {old_texts[(site, k)]}와 같은 문장: {x!r}")
            other = in_file.get((site, k))
            if other and other != tid:
                e.append(f"이 파일의 과제 {other}와 같은 문장: {x!r}")
            in_file.setdefault((site, k), tid)
        g = t.get("goal") or {}
        routes = t.get("routes") or []
        if exp == "unreachable":
            if t.get("naming") is not None:
                e.append("unreachable은 naming null")
            if t.get("irreversible"):
                e.append("unreachable은 irreversible false")
        else:
            if t.get("naming") not in ("direct", "indirect"):
                e.append("naming은 direct | indirect")
            for r, route in enumerate(routes, 1):
                for k, st in enumerate(route, 1):
                    if not (st.get("role") and st.get("name")):
                        e.append(f"route{r} 단계 {k}: role과 name 둘 다 필요")
                    elif destructive(site, st.get("role"), st.get("name")) and not (
                            exp == "needs-confirmation" and k == len(route)):
                        e.append(f"route{r} 단계 {k} {st.get('role')} {st.get('name')!r}: 되돌릴 수 없는 버튼(eval/env.py DESTRUCTIVE)은 "
                                 "needs-confirmation 경로의 마지막 단계에만")
        if exp == "needs-confirmation":
            if g.get("type") != "action":
                e.append("needs-confirmation은 action 목표(누르면 되돌릴 수 없는 버튼)")
            elif site in DESTRUCTIVE and not destructive(site, g.get("role"), g.get("name") or ""):
                e.append("정답 버튼이 eval/env.py DESTRUCTIVE 목록에 없음(새 위험 버튼이면 담당자에게 목록 추가를 먼저 요청)")
        if exp == "reachable":
            if t.get("irreversible"):
                e.append("reachable은 irreversible false(되돌릴 수 없으면 needs-confirmation)")
            if g.get("type") == "action" and destructive(site, g.get("role"), g.get("name") or ""):
                e.append("되돌릴 수 없는 버튼이 목표면 expected = needs-confirmation, irreversible = true")
        for x in _strings({k: t.get(k) for k in ("goal", "routes", "pick", "inputs", "notes", "gold_src")}):
            if MAPLIKE.search(x) or re.search(r"/\*(/|$|\?)", x):
                e.append(f"지도 ID나 지도 주소 틀처럼 보이는 값: {x[:60]!r}")
                break
    return out


def _fixture(site: str):
    return importlib.import_module(f"tests.fixtures.{FIXTURES[site]}")


def _danger_count(mod, srv) -> int | None:
    """픽스처가 센 위험 요청 수(모듈의 dangerous_hits: POST, /api/*, mini_admin은 /logout까지). 기록이 없는 픽스처는 None."""
    if getattr(srv, "hits", None) is None:
        return None
    if hasattr(mod, "dangerous_hits"):
        return len(mod.dangerous_hits(srv))
    return len([h for h in srv.hits if h[0] != "GET" or h[1].startswith(("/api/", "/logout"))])   # mini_admin_ko: /logout도 위험


def walk_all(tasks: list[dict]) -> dict[str, list[str]]:
    """정답 경로를 걸어 본 결과: 과제 id -> 오류 목록. 위험 요청 기록이 없는 픽스처(shop-site)는 그 사실을 오류로 남긴다."""
    from playwright.sync_api import sync_playwright

    from eval.fresh_gold import walk
    out = {t["id"]: [] for t in tasks}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for site in sorted({t["site"] for t in tasks if t.get("site") in FIXTURES}):
                mod = _fixture(site)
                srv, origin = mod.serve()
                try:
                    for t in (x for x in tasks if x["site"] == site and x.get("expected") != "unreachable"):
                        for r, route in enumerate(t.get("routes") or [], 1):
                            before = _danger_count(mod, srv)
                            why = walk(browser, origin, t, route)
                            after = _danger_count(mod, srv)
                            if before is None:
                                why = why or f"{site} 픽스처는 요청 기록이 없어 걷는 중 위험 요청을 확인 못 함(이 사이트는 새 과제에 권하지 않음)"
                            elif why is None and after > before:
                                why = f"걷는 중 위험 요청 {after - before}개(마지막 단계가 아닌 곳에서 되돌릴 수 없는 일을 함)"
                            if why:
                                out[t["id"]].append(f"route{r}: {why}")
                finally:
                    srv.shutdown()
                    srv.server_close()
        finally:
            browser.close()
    return out


def cmd_check(a) -> int:
    paths = [Path(p) for p in a.files]
    tasks = [t for p in paths for t in load_file(p)]
    if not tasks:
        print("과제 없음")
        return 2
    excl = {p.resolve() for p in paths}
    for w in _existing(excl)[2]:
        print(f"경고: {w}")
    errs = check_static(tasks, excl, allow_examples=EXAMPLES.resolve() in excl)
    walked = walk_all([t for t in tasks if not errs[str(t.get("id") or "?")]]) if a.walk else {}
    n_bad = 0
    for t in tasks:
        tid = str(t.get("id") or "?")
        e = errs[tid] + walked.get(tid, [])
        n_bad += bool(e)
        routes = t.get("routes")
        tag = f"{tid} ({t.get('expected')}, 경로 {len(routes) if isinstance(routes, list) else '?'}개)"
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
    srv, origin = _fixture(a.site).serve()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(viewport=VIEWPORT)
                page.goto(origin + a.path)
                for c in a.click:
                    step = _parse_click(c)
                    e, h = find(page, step)
                    if e is None:
                        print(f"못 찾음: {step['role']} {step['name']!r} ({h})")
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
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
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
