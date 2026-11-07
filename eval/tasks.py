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
SPLITS = ("dev", "test", "showcase", "extra", "fresh", "widget", "fresh2", "fresh3")   # widget = 위젯 v2 픽스처(eval/tasks/widget_v2.jsonl, 사이트 기술 재현)   # extra = 한국어 UI 판(eval/ko_tasks.py), 헤드라인과 따로
# fresh = 지도 쪽 버그를 고친 뒤 새로 쓴 held-out 과제(eval/tasks/fresh_*.jsonl, 새 픽스처 2개). 결과를 보기 전에 git에 고정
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
