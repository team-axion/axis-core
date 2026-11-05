"""경로 단계(PlanStep) -> 위젯이 쓰는 한국어 문구 + locator.

지도 파일에는 한국어 단계 문구 칸이 없다. 순서: 수동 action_hint 라벨(있으면 보조 문장) + 행동 종류/role/이름으로
만든 기본 문장. 사용자 값은 절대 안 넣는다(슬롯은 이름/placeholder/옵션만).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from axis.label.heuristic import short_title

if TYPE_CHECKING:
    from axis.serve.store import SiteMap

ROLE_KO = {"link": "링크", "button": "버튼", "tab": "탭", "menuitem": "메뉴 항목", "checkbox": "체크박스",
           "radio": "선택지", "combobox": "선택 상자", "textbox": "입력칸", "searchbox": "검색칸", "option": "항목",
           "switch": "스위치"}
VALUE_KO = {"search_query": "검색어", "free_text": "내용", "number": "숫자", "email": "이메일 주소", "date": "날짜",
            "password": "비밀번호", "enum": "값", "item": "항목"}

WARN_IRREVERSIBLE = "이 단계는 되돌릴 수 없어요. 누르면 바로 처리되고 취소할 방법이 없을 수 있어요."
WARN_UNKNOWN = "이 버튼을 누르면 어떤 일이 일어나는지 지도에 기록이 없어요. 화면 안내를 잘 읽고 누르세요."


def _josa(word: str, a: str, b: str) -> str:
    """한글 단어 뒤 조사: 받침 있으면 a(을), 없으면 b(를). 영어 이름 뒤에는 조사를 안 붙이게 문장을 짠다."""
    ch = word[-1:] if word else ""
    return a if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else b


def step_text(a, slot_hint: Optional[str]) -> str:
    loc, ps = a.locator, a.param_slot
    role = ROLE_KO.get(loc.role, "항목") if loc else "항목"
    name = loc.name if loc and loc.name else None
    if a.kind == "navigate":
        return f"주소 {a.target_url_template}(으)로 이동하세요"
    if ps and ps.source == "collection_item":
        return f"목록에서 '{slot_hint}' 항목을 고르세요" if slot_hint else "목록에서 원하는 항목을 고르세요"
    if a.kind == "type":
        what = VALUE_KO.get(ps.value_kind, "내용") if ps else "내용"
        return f"'{name}' 칸에 {what}{_josa(what, '을', '를')} 입력하세요"
    if a.kind == "select":
        return f"'{name}'에서 원하는 값을 고르세요"
    if a.kind == "submit":
        return f"'{name}' 버튼을 누르세요"
    if a.kind == "hover":
        return f"'{name}' 메뉴에 마우스를 올려 펼치세요" if name else "표시된 메뉴에 마우스를 올려 펼치세요"
    return f"'{name}' {role}{_josa(role, '을', '를')} 누르세요" if name else f"표시된 {role}{_josa(role, '을', '를')} 누르세요"


def step_payload(sm: "SiteMap", s, i: int) -> dict:
    a = sm.gv.actions[s.action_id]
    ps = a.param_slot
    slot_hint = None
    if ps and ps.source == "collection_item" and a.dst_state:
        slot_hint = short_title(sm.gv.states[a.dst_state].title)
        # 'Order 2021'처럼 빌드 때 본 인스턴스 이름이면 힌트로 안 씀(어떤 행인지는 사용자가 고름)
        if any(ch.isdigit() for ch in slot_hint):
            slot_hint = None
    warn = WARN_IRREVERSIBLE if s.irreversible == "yes" else WARN_UNKNOWN if (s.irreversible == "unknown" and a.dst_state is None) else None
    # 확인 창: 비가역이거나, 위험 이름/POST라서 빌더가 일부러 안 누른 행동(risk unknown이어도, rev3 post_navigation 포함).
    # 예산 때문에 안 누른 링크는 아님
    confirm = s.irreversible == "yes" or (s.irreversible == "unknown"
                                          and a.dst_unknown_reason in ("not_executed_risky", "post_navigation"))
    return {
        "idx": i, "action_id": a.action_id, "kind": a.kind, "src": s.src, "dst": s.dst,
        "irreversible": s.irreversible, "confirm": confirm, "prereq": s.prereq, "in_place": a.in_place,
        "locator": a.locator.model_dump(mode="json") if a.locator else None,
        "slot": ps.model_dump(mode="json", exclude_none=True) if ps else None,
        "slot_hint": slot_hint,
        "text": step_text(a, slot_hint),
        "hint": sm.hints.get(a.action_id),
        "warning": warn,
        "risk_reason": a.risk.reason or None,
        "src_title": short_title(sm.gv.states[s.src].title),
        "dst_title": short_title(sm.gv.states[s.dst].title) if s.dst else None,
    }
