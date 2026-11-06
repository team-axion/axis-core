"""호버 단계 보조 정보(위젯 v2 호버 복합 단계, docs/widget-v2.md §2). 지도만 보고 정한다(LLM 0회, 페이지 값 안 씀).

hover 단계 dict에 "hover": {"parent_click", "child_url"}를 붙인다.
- parent_click: 같은 화면에서 같은 요소(element_key)를 누르는 행동이 지도에 있으면 그 결과. 'navigates'(다른 주소로 감) |
  'same'(같은 주소) | None(지도가 모름). 위젯이 '누르지 말고 올려만 두세요'를 띄울지 정한다.
- child_url: 다음 단계(펼친 메뉴 안 링크)가 확인이 필요 없는 GET 링크이고 도착 주소 틀을 지도가 알면 그 url_template.
  메뉴가 안 열릴 때 위젯이 '바로 가기' 버튼으로 보여 준다(사용자가 눌러야만 이동).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from axis.serve.store import SiteMap


def parent_click(sm: "SiteMap", a) -> Optional[str]:
    gv = sm.gv
    src = gv.states[a.src_state]
    for b in gv.action_list:
        if b.src_state == a.src_state and b.element_key == a.element_key and b.kind == "click" and b.dst_state:
            return "same" if gv.states[b.dst_state].url_template == src.url_template else "navigates"
    return None


def child_url(sm: "SiteMap", nxt: Optional[dict]) -> Optional[str]:
    if not nxt or nxt["kind"] != "click" or nxt["confirm"] or nxt["irreversible"] == "yes" or not nxt["dst"]:
        return None
    if ((nxt.get("locator") or {}).get("role")) != "link":
        return None
    return sm.gv.states[nxt["dst"]].url_template


def annotate_hover(sm: "SiteMap", steps: list[dict]) -> list[dict]:
    for i, st in enumerate(steps):
        if st["kind"] == "hover":
            a = sm.gv.actions[st["action_id"]]
            st["hover"] = {"parent_click": parent_click(sm, a), "child_url": child_url(sm, steps[i + 1] if i + 1 < len(steps) else None)}
    return steps
