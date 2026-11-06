"""런타임 검증 폴백(R3 최소판): 지도 행동의 locator가 화면에서 안 풀릴 때, 관측기 스냅샷의 요소 중 가장 비슷한 것을 고른다.
LLM 안 씀. 점수 = 이름 0.5 + role 0.25 + 위치(within/영역) 0.15 + href 0.10.

이름 유사도: 마스킹(숫자→#)·소문자 뒤 max(difflib 비율, 옛 이름 낱말이 새 이름에 들어 있는 비율 × 0.9).
  'Archive' → 'Archive order' = 0.9 (낱말 포함), 'Orders' → 'All orders' = 0.9, 'Print' → 'Delete' ≈ 0.18
role: 같으면 1, link/button/menuitem/tab끼리는 0.5, 다르면 0. 위치: 같은 영역 키 1, 랜드마크 role 경로만 같으면 0.5.
href: 지도에 dst가 있고 후보 href 경로가 dst url_template에 맞으면 1.

판정: 최고 점수 ≥ ACCEPT(0.7)이고 이름 유사도 ≥ MIN_NAME(0.75), role 점수 > 0, 2등과 차이 ≥ MARGIN(0.05)이면 alternative, 아니면 lost.
  (2026-11-06 feat/map-fixes-v2: 0.6/0.5에서 올림. 이름 0.5 + 같은 role/영역이면 총점 0.65로 통과해서 'Orders' → 'Order forms'(0.71)
  같은 다른 메뉴를 노란 테두리로 가리켰다. 낱말을 품은 개명('Orders' → 'All orders' 0.9, 'Archive' → 'Archive order' 0.9)은 그대로 통과)
안 내는 경우(lost + 후보만 참고로): 비가역(risk yes) 행동, 빌더가 위험해서 안 누른 행동(not_executed_risky), 슬롯
(collection_item) 행동, 그리고 고른 후보 자체가 빌더 위험 패턴(axis.build.risk.RiskRules: 이름/href)에 걸리는 경우
('Cancel' → 'Cancel order' 같은 위험한 닮은꼴). 입력 크기 상한: 요소 MAX_ELEMENTS개, 이름 MAX_NAME자.
한계: 이름이 완전히 바뀐 요소(번역, 아이콘 버튼), 같은 이름이 여러 개인 표, 다른 화면으로 옮겨 간 요소는 못 찾는다.
"""
from __future__ import annotations

import difflib
import re
from typing import Optional
from urllib.parse import urlparse

from axis.build._paths import models as M
from axis.build.risk import RiskRules
from axis.serve.steps import unknown_submit

ACCEPT, MARGIN, MIN_NAME = 0.7, 0.05, 0.75
MAX_ELEMENTS, MAX_NAME = 3000, 200


def risk_rules(gv: M.GraphVersion) -> RiskRules:
    """빌더/replay와 같은 규칙: 기본 패턴 + 그 지도를 만들 때 준 --block-regex."""
    return RiskRules(gv.manifest.builder.config.get("block_regex") or [])
NAV_ROLES = {"link", "button", "menuitem", "tab"}
_word = re.compile(r"[\w#]+", re.UNICODE)


def _norm(s) -> str:
    return M.mask_text(s if isinstance(s, str) else "")[:MAX_NAME].lower()


def name_sim(old: Optional[str], new: Optional[str]) -> float:
    a, b = _norm(old), _norm(new)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    wa, wb = set(_word.findall(a)), set(_word.findall(b))
    contain = len(wa & wb) / len(wa) if wa else 0.0
    return round(max(ratio, contain * 0.9), 4)


def role_sim(old: Optional[str], new) -> float:
    new = new if isinstance(new, str) else None
    if (old or None) == (new or None):
        return 1.0
    return 0.5 if old in NAV_ROLES and new in NAV_ROLES else 0.0


def within_sim(loc: M.Locator, region: Optional[str], el: dict) -> float:
    if region and el.get("region") == region:
        return 1.0
    a = [w.role for w in loc.within]
    within = el.get("within")
    b = [w.get("role") for w in within if isinstance(w, dict)] if isinstance(within, list) else []
    return 0.5 if a == b else 0.0


def href_sim(gv: M.GraphVersion, a: M.Action, el: dict) -> float:
    if not a.dst_state or not isinstance(el.get("href"), str) or a.dst_state not in gv.states:
        return 0.0
    u = urlparse(el["href"])
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    return 1.0 if M.url_matches(path, gv.states[a.dst_state].url_template) else 0.0


def score(gv: M.GraphVersion, a: M.Action, el: dict) -> dict:
    loc = a.locator
    s = {"name": name_sim(loc.name, el.get("name")), "role": role_sim(loc.role, el.get("role")),
         "within": within_sim(loc, a.region, el), "href": href_sim(gv, a, el)}
    s["total"] = round(0.5 * s["name"] + 0.25 * s["role"] + 0.15 * s["within"] + 0.10 * s["href"], 4)
    return s


def verify(gv: M.GraphVersion, action_id: str, elements: list[dict]) -> dict:
    """elements = 관측기 elements(위젯이 i/role/name/within/region/href/vis/frame_path만 보냄)."""
    a = gv.actions.get(action_id)
    if a is None:
        return {"verdict": "lost", "reason": "action not in map", "element": None, "candidates": []}
    if a.locator is None:
        return {"verdict": "lost", "reason": "navigate action has no element", "element": None, "candidates": []}
    fp = a.locator.frame_path or []
    cands = []
    for el in elements[:MAX_ELEMENTS]:
        if not isinstance(el, dict):
            continue
        vis = el.get("vis") if isinstance(el.get("vis"), dict) else {}
        if vis.get("ax_included") is False or vis.get("visible") is False or (el.get("frame_path") or []) != fp:
            continue
        name = el.get("name") if isinstance(el.get("name"), str) else None
        cands.append({"i": el.get("i") if isinstance(el.get("i"), int) else None,
                      "role": el.get("role") if isinstance(el.get("role"), str) else None, "name": name and name[:MAX_NAME],
                      "href": el.get("href") if isinstance(el.get("href"), str) else None, "score": score(gv, a, el)})
    cands.sort(key=lambda c: -c["score"]["total"])
    top = cands[:3]
    best = top[0] if top else None
    base = {"action_id": action_id, "candidates": top}
    if a.risk.irreversible == "yes":
        return {**base, "verdict": "lost", "reason": "irreversible action: no fuzzy alternative", "element": None}
    if a.dst_unknown_reason in ("not_executed_risky", "post_navigation") or unknown_submit(a):   # rev3 POST 이동, 결과 모르는 폼 제출
        return {**base, "verdict": "lost", "reason": "builder skipped this action as risky: no fuzzy alternative",
                "element": None}
    if a.param_slot and a.param_slot.source == "collection_item":
        return {**base, "verdict": "lost", "reason": "slot action: user picks the item", "element": None}
    if best is None:
        return {**base, "verdict": "lost", "reason": "no visible elements", "element": None}
    b, second = best["score"], top[1]["score"]["total"] if len(top) > 1 else 0.0
    if b["total"] < ACCEPT or b["name"] < MIN_NAME or b["role"] == 0:
        return {**base, "verdict": "lost", "reason": f"too different (best {b['total']})", "element": None}
    if b["total"] - second < MARGIN:
        return {**base, "verdict": "lost", "reason": f"ambiguous (best {b['total']}, 2nd {second})", "element": None}
    hit = risk_rules(gv).match(best["name"], best["href"])
    if hit:
        return {**base, "verdict": "lost", "reason": f"best candidate matches risk pattern ({hit[:60]})", "element": None}
    return {**base, "verdict": "alternative", "reason": f"similarity {b['total']}", "element": best}
