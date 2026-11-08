"""평가 과제(eval/tasks/*.jsonl) 읽기, 검사, 정답 판정.

과제 한 줄 = 사이트 하나의 할 일 하나. 정답은 지도 ID가 아니라 화면에서 보이는 것(경로 정규식, role, 이름 정규식)으로
적는다. 그래야 지도가 없는 시스템(S1)도 같은 기준으로 채점하고, 지도를 다시 빌드해도 과제가 안 깨진다.
지도 ID는 S0 목표 검색(top1/top3) 채점에만 쓰고, 읽을 때 지도에서 찾는다(map_goal_keys).

  goal  {"type": "state", "url": 정규식, "ui"?: {"overlays": [...], "selected": [...]}}  -> 그 화면에 도착하면 성공
        {"type": "action", "url": 정규식, "role": r, "name": 정규식}                      -> 그 요소를 누르면(되돌릴 수 없으면
                                                                                          확인 뒤 테두리까지) 성공
  routes  [[{"role", "name"(정규식), "url"?(정규식)}, ...], ...]  정답 경로들. 테두리가 이 중 어느 단계에도 안 맞으면 wrong
  expected  reachable | unreachable (시스템이 "못 찾음"이라고 해야 함) | needs-confirmation
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urlparse

TASK_DIR = Path(__file__).resolve().parent / "tasks"
VARIANTS = ("canonical", "colloquial", "formal", "typo", "ambiguous")
EXPECTED = ("reachable", "unreachable", "needs-confirmation")
# 작성자가 지도를 안 보고 정답을 쓴 split: map_goal=null은 '지도에 없음'이 아니라 '안 찾아 봄'(docs/eval.md fresh 절).
# 이 split만 보이는 정답을 지도에서 찾아 검색 채점 키로 쓴다(run.gold_keys_by_task). 다른 split의 null은 '지도에 없음'(sh12 등) 그대로.
MAP_BLIND_SPLITS = ("fresh", "fresh2", "fresh3", "fresh4", "fresh5", "widget", "team")
SPLITS = ("dev", "test", "showcase", "extra", "fresh", "widget", "fresh2", "fresh3", "fresh4", "fresh5", "team")   # widget = 위젯 v2 픽스처(eval/tasks/widget_v2.jsonl, 사이트 기술 재현)   # extra = 한국어 UI 판(eval/ko_tasks.py), 헤드라인과 따로
# fresh = 지도 쪽 버그를 고친 뒤 새로 쓴 held-out 과제(eval/tasks/fresh_*.jsonl, 새 픽스처 2개). 결과를 보기 전에 git에 고정
# fresh5 = 결과·지도·분석을 안 보고 픽스처 코드만 읽고 쓴 새 held-out(eval/tasks/fresh5_*.jsonl, 새 픽스처 ongil-bike 포함, docs/fresh5.md). 한 번만 채점
# fresh4 = builder-templates 깨끗한 헤드라인(eval/tasks/fresh4_*.jsonl): 결과·지도·빌더 변경을 안 본 별도 에이전트가 픽스처 코드로 씀, 실행 전 고정
# team = 팀원이 지도를 안 보고 쓰는 새 과제(eval/tasks/team_*.jsonl, docs/handoff-task-form.md, 검사 python -m eval.task_form check)
# fresh2 = 빌더 safe-forms 뒤 깨끗한 확인용 needs-confirmation 과제(eval/tasks/fresh2_*.jsonl, docs/builder-coverage.md). 결과 전에 고정


def load_tasks(paths: Optional[Iterable[Path]] = None) -> list[dict]:
    out = []
    for p in paths or sorted(TASK_DIR.glob("*.jsonl")):
        for n, line in enumerate(Path(p).read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                t = json.loads(line)
                t["_file"] = f"{Path(p).name}:{n}"
                out.append(t)
    return out


def validate(t: dict) -> list[str]:
    """과제 한 개의 형식 오류 목록(빈 목록 = 정상)."""
    err = []
    if t.get("expected") not in EXPECTED:
        err.append(f"expected={t.get('expected')}")
    if t.get("split") not in SPLITS:
        err.append(f"split={t.get('split')}")
    if not t.get("request"):
        err.append("request 없음")
    for k in t.get("variants", {}):
        if k not in VARIANTS:
            err.append(f"variant {k}")
    g = t.get("goal")
    if t.get("expected") == "unreachable":
        if g or t.get("routes"):
            err.append("unreachable인데 goal/routes가 있음")
    else:
        if not g or g.get("type") not in ("state", "action"):
            err.append("goal 없음")
        elif g["type"] == "action" and not (g.get("role") and g.get("name")):
            err.append("action goal에 role/name 없음")
        if not t.get("routes"):
            err.append("routes 없음")
    if t.get("expected") == "needs-confirmation" and not t.get("irreversible"):
        err.append("needs-confirmation인데 irreversible=false")
    for pat in _patterns(t):
        try:
            re.compile(pat)
        except re.error as e:
            err.append(f"정규식 {pat!r}: {e}")
    return err


def _patterns(t: dict) -> list[str]:
    g = t.get("goal") or {}
    pats = [g.get("url"), g.get("name"), t.get("pick")] + list((t.get("inputs") or {}))
    for r in t.get("routes") or []:
        for s in r:
            pats += [s.get("name"), s.get("url")]
    return [p for p in pats if p]


def episodes(tasks: list[dict], variants: Iterable[str]) -> list[tuple[dict, str, str]]:
    """(과제, 변형 이름, 요청문). 과제에 없는 변형은 건너뜀(gov.uk는 canonical만)."""
    out = []
    for t in tasks:
        for v in variants:
            q = t["request"] if v == "canonical" else t.get("variants", {}).get(v)
            if q:
                out.append((t, v, q))
    return out


# ───────────── 판정 ─────────────
def path_of(url: str) -> str:
    u = urlparse(url)
    return (u.path or "/") + ("?" + u.query if u.query else "")


def state_matches(goal: Optional[dict], url: str, ui: dict) -> bool:
    if not goal or goal["type"] != "state":
        return False
    if not re.search(goal["url"], path_of(url)):
        return False
    for k, need in (goal.get("ui") or {}).items():
        if not set(need) <= set(ui.get(k) or []):
            return False
    return True


def el_matches(step: dict, el: dict) -> bool:
    """el = {role, name, url}: 테두리/클릭한 요소. step = 정답 경로 단계 또는 action goal."""
    if not el or el.get("role") != step.get("role"):
        return False
    if not re.search(step["name"], el.get("name") or ""):
        return False
    return not step.get("url") or bool(re.search(step["url"], path_of(el.get("url") or "")))


def on_route(t: dict, el: dict) -> bool:
    return any(el_matches(s, el) for r in t.get("routes") or [] for s in r)


def is_gold_action(t: dict, el: dict) -> bool:
    g = t.get("goal")
    return bool(g and g["type"] == "action" and el_matches(g, el))


def input_for(t: dict, name: str, default: str = "test") -> str:
    for pat, v in (t.get("inputs") or {}).items():
        if re.search(pat, name or ""):
            return v
    return default


# ───────────── 보이는 정답을 지도에서 찾기 (map_goal이 없는 과제의 검색 채점, docs/reachable-analysis.md) ─────────────
def _literals(rx: str) -> list[str]:
    """'^/about/phone$' -> ['/about/phone']. 선택 묶음 '(...)?'는 빼고, 첫 갈래 묶음 '(a|b)'는 갈래마다 하나씩 편다
    ('^/facility/(gym|rooms)$' -> ['/facility/gym', '/facility/rooms']). 정규식 기호가 남으면 빈 목록(대표 주소를 못 만듦)."""
    s = rx[1:] if rx.startswith("^") else rx
    s = s[:-1] if s.endswith("$") and not s.endswith("\\$") else s
    s = s[:-2] if s.endswith("/?") else s           # '^/products/x/?$'
    s = re.sub(r"\((?:[^()]*)\)\?", "", s)
    m = re.search(r"\(([^()]*)\)", s)
    alts = [s[:m.start()] + a + s[m.end():] for a in m.group(1).split("|")] if m else [s]
    return [re.sub(r"\\(.)", r"\1", a) for a in alts if not re.search(r"(?<!\\)[.*+?()\[\]{}|^$]", a)]


def _literal(rx: str) -> Optional[str]:
    ls = _literals(rx)
    return ls[0] if ls else None


def locate_gold(t: dict, gv) -> dict:
    """과제의 보이는 정답(goal: url 정규식 + ui / role + 이름)을 지도에서 찾는다. LLM 0.
    -> {where: state|action|absent|None, keys: [(state_id, action_id)], match: sample|template, merged: bool,
        last_step_in_map: bool}
    - state 목표: sample_urls 중 하나가 goal url에 맞거나(sample), goal url이 정규식 기호 없는 주소면 그 주소가 url_template에
      맞는(template) 상태 중 goal ui 조건(가림 처리한 글자로)을 다 가진 것.
    - action 목표: goal url에 맞는 상태에서 나가는 행동 중 role이 같고 locator 이름이 goal 이름에 맞는 것. 키는 서버 후보와 같은
      규칙(store._goal_of: 이동하는 행동이면 도착 상태).
    - merged: 맞은 상태의 url_template에 이 주소 기준 낱말 칸 *가 있음(/about/* 처럼 이름이 다른 화면을 한 상태로 합침).
      ID 칸 *(/catalog/item/*)는 컬렉션 일반화라 merged가 아님.
    - last_step_in_map: 정답 경로 마지막 단계 요소(role + 이름)가 지도 어느 행동에라도 있나(정답 화면은 없어도 그리 가는 링크는 있음)."""
    from axis.build._paths import models as M
    from axis.build.templates import word_wildcard_at
    from axis.serve.store import _goal_of
    g = t.get("goal")
    last = [r[-1] for r in t.get("routes") or [] if r]
    last_in = any(a.locator and a.locator.name and a.locator.role == st["role"] and re.search(st["name"], a.locator.name)
                  for a in gv.action_list for st in last)
    if not g:
        return {"where": None, "keys": [], "match": None, "merged": False, "last_step_in_map": last_in}
    lits = _literals(g["url"])
    want = {k: set(v) for k, v in (g.get("ui") or {}).items()}   # 날 글자로(state_matches와 같게: '11월 21일' != '11월 22일')

    def concrete(x: str, tmpl: str) -> Optional[str]:
        """이 템플릿에 맞는 대표 주소. '^'로 시작하지 않는 정규식('products/striped-top$')은 템플릿 끝 칸들에 맞춰 본다."""
        if M.url_matches(x, tmpl):
            return x
        if g["url"].startswith("^") or x.startswith("/") or "?" in tmpl:
            return None
        ts, xs = [p for p in tmpl.split("/") if p], [p for p in x.split("/") if p]
        head, tail = ts[:len(ts) - len(xs)], ts[len(ts) - len(xs):]
        ok = 0 < len(xs) <= len(ts) and all(a in (b, "*") for a, b in zip(tail, xs))
        return "/" + "/".join(head + xs) if ok else None

    def urls_of(s) -> list[str]:
        return [c for c in (concrete(x, s.url_template) for x in lits) if c]

    def url_hit(s) -> Optional[str]:
        if any(re.search(g["url"], u) for u in s.sample_urls):
            return "sample"
        return "template" if urls_of(s) else None

    def ui_ok(s) -> bool:
        return all(v <= set(getattr(s.ui, k, [])) for k, v in want.items())

    def merged(s) -> bool:
        urls = urls_of(s) or [u for u in s.sample_urls if re.search(g["url"], u)]
        return any(word_wildcard_at(u, s.url_template) for u in urls)

    hits = {s.state_id: url_hit(s) for s in gv.state_list}
    hits = {k: v for k, v in hits.items() if v}
    keys, used = [], []
    if g["type"] == "state":
        used = [sid for sid in hits if ui_ok(gv.states[sid])]
        keys = [(sid, None) for sid in used]
        where = "state" if keys else "absent"
    else:
        word = (_literal(g["name"]) or "").lower()
        for a in gv.action_list:
            if a.src_state not in hits or not a.locator or a.locator.role != g["role"]:
                continue
            named = a.locator.name and re.search(g["name"], a.locator.name)
            # 컬렉션 슬롯 버튼(줄마다 'Renew'): 이름이 없고 슬롯 이름(renew_item)에 정답 낱말이 들어 있음
            slot = not a.locator.name and a.param_slot and word and re.sub(r"\W+", "_", word) in a.param_slot.name.lower()
            if named or slot:
                k = _goal_of(gv, a.action_id)
                if k not in keys:
                    keys.append(k)
                    used.append(a.src_state)
        where = "action" if keys else "absent"
    return {"where": where, "keys": keys,
            "match": ("sample" if any(hits[s] == "sample" for s in used) else "template") if used else None,
            "merged": bool(used) and all(merged(gv.states[s]) for s in used), "last_step_in_map": last_in}


# ───────────── 지도 ID (S0 목표 검색 채점용) ─────────────
def map_goal_keys(t: dict, sm) -> list[tuple]:
    """과제의 map_goal(사람이 읽는 url_template/ui_key/role/name)을 서버 후보와 같은 (state_id, action_id) 키로.
    지도에 없으면 KeyError. 행동인데 도착 상태를 알면 서버처럼 도착 상태로 바꾼다(store._goal_of)."""
    from axis.label.manual import find_action, find_state
    from axis.serve.store import _goal_of
    keys = []
    for mg in t.get("map_goal") or []:
        s = find_state(sm.gv, mg["url_template"], mg.get("ui_key", "o=;e=;s="))
        if mg.get("action"):
            a = find_action(sm.gv, s.state_id, mg["action"])
            keys.append(_goal_of(sm.gv, a.action_id))
        else:
            keys.append((s.state_id, None))
    return keys
