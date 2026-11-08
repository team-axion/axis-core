"""경로 단계(PlanStep) -> 위젯이 쓰는 한국어 문구 + locator.

지도 파일에는 한국어 단계 문구 칸이 없다. 순서: 수동 action_hint 라벨(있으면 보조 문장) + 행동 종류/role/이름으로
만든 기본 문장. 사용자 값은 절대 안 넣는다(슬롯은 이름/placeholder/옵션만).
"""
from __future__ import annotations

import re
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
WARN_SUBMIT = "이 버튼은 적은 내용을 사이트로 보내요. 보낸 뒤 어떻게 되는지 지도에 기록이 없어서, 한 번 보내면 되돌리지 못할 수 있어요."
# 위젯 data-lang="en"용. 수동 라벨(hint, 후보 문구)은 지도에 한국어로만 있어서 그대로 둔다
ROLE_EN = {"link": "link", "button": "button", "tab": "tab", "menuitem": "menu item", "checkbox": "checkbox",
           "radio": "option", "combobox": "drop-down", "textbox": "text box", "searchbox": "search box",
           "option": "item", "switch": "switch"}
VALUE_EN = {"search_query": "a search term", "free_text": "the text", "number": "a number", "email": "an email address",
            "date": "a date", "password": "a password", "enum": "a value", "item": "an item"}
WARN_COMMIT = "로그인·가입·신청·결제처럼 계정이나 제출로 이어지는 단계예요. 원하는 것이 맞는지 확인하고 누르세요."
# 경로의 마지막 단계 이름이 이렇게 생겼으면 지도 risk와 상관없이 확인 창을 띄운다(실사이트 평가 2026-11-06: 익명 크롤에서는
# 로그인/신청 링크가 GET 이동이라 risk가 yes가 안 되고, 위젯이 확인 없이 테두리를 그렸다). 중간 단계에는 안 쓴다
# (예: gov.uk 'HMRC account: sign in or set up'은 안내 페이지로 가는 링크라 막으면 목표에 못 감).
COMMIT_LOOKING = re.compile(r"\b(sign[\s-]*(?:in|up)|log[\s-]*in|register|apply(?:\s+(?:now|online))?|start\s+now|"
                            r"start\s+(?:your\s+)?application|check[\s-]*out|pay(?:ment)?|book(?:ing)?|submit|subscribe)\b|"
                            r"로그인|회원\s*가입|가입하기|신청|제출|결제|납부|접수|발급|구독", re.I)
WARN_EN = {WARN_IRREVERSIBLE: "This step cannot be undone. It takes effect as soon as you press it, and there may be no way to cancel.",
           WARN_UNKNOWN: "The map has no record of what this button does. Read the page carefully before pressing it.",
           WARN_COMMIT: "This step leads to signing in, registering, applying or paying. Make sure it is what you want before pressing it.",
           WARN_SUBMIT: "This button sends what you typed to the site. The map has no record of what happens next, so it may not be possible to undo."}


# rev4 관문(gate) 안내: 모달이 아니라 단계 문구 옆 한 줄(층 G, site-tech D T6). 관문 진입은 GET 이동이라 되돌릴 수 있다
NOTICE_GATE = {"auth": "누르면 로그인 화면으로 가요. 아이디·비밀번호는 직접 입력하세요(안내는 여기서 멈춰요).",
               "apply": "누르면 신청서 화면으로 가요. 내용을 보내기 전에는 아무 일도 일어나지 않아요.",
               "pay": "누르면 결제 화면으로 가요. 결제 정보는 직접 입력하세요."}
NOTICE_GATE_EN = {"auth": "This opens a sign-in page. Type your ID and password yourself (guidance stops there).",
                  "apply": "This opens an application form. Nothing is sent until you submit it.",
                  "pay": "This opens a payment page. Enter payment details yourself."}


def gate_info(sm: "SiteMap", a) -> tuple[Optional[str], bool]:
    """(관문, 도착 근거 확인됨). 관문 = 행동의 risk.gate(도착 화면 DOM 또는 이동 호스트 근거, 빌더 v0.2).
    도착 근거 확인됨 = 관문을 판정하는 빌더(rev4, config.gates)가 도착 화면을 봤는데 관문이 아니었음 → 이름 규칙을 안 씀."""
    if a.risk.gate:
        return a.risk.gate, True
    m = sm.gv.manifest
    checked = ((m.schema_rev or 0) >= 4 and bool(m.builder.config.get("gates")) and a.dst_state is not None
               and a.dst_state != a.src_state and sm.gv.states[a.dst_state].gate is None)
    return None, checked


def mark_commit_looking(step: dict, lang: str = "ko") -> dict:
    """마지막 단계용: 이름이 로그인/신청/결제류면 confirm=True(이미 confirm이면 그대로). step_payload 결과를 고친다.
    v0.2(rev4 지도): 관문 근거가 있으면 모달 대신 인라인 안내(step_payload가 notice를 이미 넣음), 도착 화면을 봤는데
    관문이 아니면(안내 페이지, 'Payment history' 같은 조회 링크) 이름만으로는 확인 창을 안 띄운다(rs-dg08 오탐)."""
    name = (step.get("locator") or {}).get("name") or ""
    if step.get("gate") or step.get("dst_checked"):
        return step
    if not step["confirm"] and step["kind"] != "navigate" and COMMIT_LOOKING.search(name):
        step["confirm"] = True
        step["commit_looking"] = True
        step["warning"] = step["warning"] or (WARN_EN[WARN_COMMIT] if lang == "en" else WARN_COMMIT)
    return step


def mark_final_risk(step: dict, lang: str = "ko") -> dict:
    """마지막 단계용: 행동 risk가 yes 또는 unknown(링크/탭 빼고)이면 confirm=True(이유와 상관없이). 목표가 행동이든(슬롯 펼친 단계 포함),
    상태 단계를 지나 닿는 행동이든 같은 규칙. graph 모드(S0+Gg)가 [결과 모르는 버튼]을 목표로 고를 수 있게 되면서 넣음
    (예전에는 unknown이면 빌더가 위험 이름/POST로 안 누른 것만 확인, 예산으로 안 누른 것은 경고만, docs/graph-select.md §안전)."""
    role = (step.get("locator") or {}).get("role")
    if step["irreversible"] == "unknown" and role in ("link", "tab"):
        return step          # 링크(GET 이동)와 탭(제자리 패널 바꾸기)은 결과를 몰라도 서버 상태를 안 바꾼다(ARIA 의미). 경고만(step_payload)
    if not step["confirm"] and step["irreversible"] in ("yes", "unknown") and step["kind"] != "hover":
        step["confirm"] = True
        step["final_risk"] = step["irreversible"]
        w = WARN_IRREVERSIBLE if step["irreversible"] == "yes" else WARN_UNKNOWN
        step["warning"] = step["warning"] or (WARN_EN[w] if lang == "en" else w)
    return step


def unknown_submit(a) -> bool:
    """결과를 모르는 폼 제출: 빌더가 안 눌러 본(dst 모름, risk unknown) submit 행동. 검색 폼(role=search 안)은 빼고.
    폼은 서버 상태를 바꿀 수 있으니(댓글 올리기, 가입, 문의 보내기) 되돌릴 수 없다고 보고 확인을 받는다(되돌릴 수 있다는 근거가 생길 때까지).
    리뷰 전 shop 'Post comment'(not_executed_budget)가 확인 없이 테두리로 나와 사용자가 눌러 버렸다(docs/eval.md §7)."""
    loc = a.locator
    in_search = bool(loc and (loc.role == "searchbox" or any(w.role == "search" for w in loc.within)))
    return a.kind == "submit" and a.risk.irreversible == "unknown" and a.dst_state is None and not in_search


def confirm_reason(a) -> Optional[str]:
    """지도 행동 하나가 확인 창을 받아야 하는 이유(위젯 경로 규칙과 같음), 아니면 None.
    irreversible(빌더가 비가역으로 판정) | unknown_submit(결과 모르는 폼 제출) | not_executed_risky / post_navigation
    (위험 이름/POST라서 빌더가 일부러 안 누름). 마지막 단계 이름 규칙(mark_commit_looking)은 경로 위치를 알아야 해서 여기 없음."""
    if a.risk.irreversible == "yes":
        return "irreversible"
    if unknown_submit(a):
        return "unknown_submit"
    if a.risk.irreversible == "unknown" and a.dst_unknown_reason in ("not_executed_risky", "post_navigation"):
        return a.dst_unknown_reason
    return None


def _josa(word: str, a: str, b: str) -> str:
    """한글 단어 뒤 조사: 받침 있으면 a(을), 없으면 b(를). 영어 이름 뒤에는 조사를 안 붙이게 문장을 짠다."""
    ch = word[-1:] if word else ""
    return a if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else b


def step_text_en(a, slot_hint: Optional[str]) -> str:
    loc, ps = a.locator, a.param_slot
    role = ROLE_EN.get(loc.role, "item") if loc else "item"
    name = loc.name if loc and loc.name else None
    if a.kind == "navigate":
        return f"Go to {a.target_url_template}"
    if ps and ps.source == "collection_item":
        if not slot_hint and role == "button":   # 줄마다 같은 버튼(예: 'Renew'): 고른 줄의 버튼
            return "Press the button in the row you picked"
        return f"Pick '{slot_hint}' in the list" if slot_hint else "Pick the item you want in the list"
    if a.kind == "type":
        return f"Type {VALUE_EN.get(ps.value_kind, 'the text') if ps else 'the text'} in '{name}'"
    if a.kind == "select":
        return f"Choose a value in '{name}'"
    if a.kind == "hover":
        return f"Move the mouse over the '{name}' menu to open it" if name else "Move the mouse over the highlighted menu"
    if a.kind == "submit":
        return f"Press the '{name}' button"
    return f"Press the '{name}' {role}" if name else f"Press the highlighted {role}"


def step_text(a, slot_hint: Optional[str], lang: str = "ko") -> str:
    if lang == "en":
        return step_text_en(a, slot_hint)
    loc, ps = a.locator, a.param_slot
    role = ROLE_KO.get(loc.role, "항목") if loc else "항목"
    name = loc.name if loc and loc.name else None
    if a.kind == "navigate":
        return f"주소 {a.target_url_template}(으)로 이동하세요"
    if ps and ps.source == "collection_item":
        if not slot_hint and loc and loc.role == "button":   # 줄마다 같은 버튼(예: 'Renew'): 고른 줄의 버튼
            return "목록에서 고른 줄의 버튼을 누르세요"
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


def step_payload(sm: "SiteMap", s, i: int, lang: str = "ko", slot_value: Optional[str] = None) -> dict:
    """slot_value(builder-templates): 항목 목표가 이 묶음 슬롯 단계에 묶은 항목 이름(페이지 글자). 있으면 slot_hint로 쓴다
    (도착 상태 제목 = 빌드 때 본 첫 표본 대신)."""
    a = sm.gv.actions[s.action_id]
    ps = a.param_slot
    slot_hint = None
    if ps and ps.source == "collection_item" and slot_value:
        slot_hint = slot_value
    elif ps and ps.source == "collection_item" and a.dst_state:
        slot_hint = short_title(sm.gv.states[a.dst_state].title)
        # 'Order 2021'처럼 빌드 때 본 인스턴스 이름이면 힌트로 안 씀(어떤 행인지는 사용자가 고름)
        # 제목 패턴('… · 사이트', builder --title-pattern)이면 특정 항목 이름이 아니라서 힌트로 안 씀(사용자가 목록에서 고름)
        pattern = bool(sm.gv.manifest.builder.config.get("title_pattern"))   # 이 옵션으로 빌드한 지도만(옛 지도의 'Loading...' 제목은 그대로, 리뷰 L1)
        if any(ch.isdigit() for ch in slot_hint) or (pattern and ("…" in slot_hint or "..." in slot_hint)):
            slot_hint = None
    submit_unk = unknown_submit(a)
    warn = (WARN_IRREVERSIBLE if s.irreversible == "yes" else WARN_SUBMIT if submit_unk
            else WARN_UNKNOWN if (s.irreversible == "unknown" and a.dst_state is None) else None)
    # 확인 창: 비가역이거나, 위험 이름/POST라서 빌더가 일부러 안 누른 행동(risk unknown이어도, rev3 post_navigation 포함),
    # 또는 결과를 모르는 폼 제출(unknown_submit). 예산 때문에 안 누른 링크는 아님
    if lang == "en" and warn:
        warn = WARN_EN[warn]
    confirm = s.irreversible == "yes" or confirm_reason(a) is not None
    gate, dst_checked = gate_info(sm, a)
    notice = (NOTICE_GATE_EN if lang == "en" else NOTICE_GATE)[gate] if gate and not confirm else None
    hint = sm.hints.get(a.action_id)
    return {
        "idx": i, "action_id": a.action_id, "kind": a.kind, "src": s.src, "dst": s.dst,
        "irreversible": s.irreversible, "confirm": confirm, "prereq": s.prereq, "in_place": a.in_place,
        "locator": a.locator.model_dump(mode="json") if a.locator else None,
        "slot": ps.model_dump(mode="json", exclude_none=True) if ps else None,
        "slot_hint": slot_hint,
        "text": step_text(a, slot_hint, lang),
        # 관문 안내는 지금 위젯이 단계 문구 옆에 보여 주는 hint 칸에도 붙인다(위젯이 notice를 그리게 되면 빼도 됨)
        "hint": " · ".join(x for x in (hint, notice) if x) or None,
        "gate": gate, "notice": notice, "dst_checked": dst_checked,
        "warning": warn,
        "risk_reason": a.risk.reason or None,
        "src_title": short_title(sm.gv.states[s.src].title),
        "dst_title": short_title(sm.gv.states[s.dst].title) if s.dst else None,
    }
