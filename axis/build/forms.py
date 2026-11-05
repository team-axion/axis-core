"""폼: 입력칸 → type/select 제자리 행동(param_slot, 값은 저장 안 함), 제출 버튼 → submit(requires = 칸들 순서대로).

v0는 값을 넣지 않는다. 예외: --explore-search면 GET 검색 폼에 무해한 검색어(`test`)를 넣고 제출해 본다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ._paths import models
from .snapshot import Snap

M = models

FIELD_ROLES = {"textbox", "searchbox", "combobox", "listbox", "checkbox", "radio", "spinbutton", "slider", "switch"}
VALUE_KINDS = {"free_text", "search_query", "number", "email", "date", "password", "enum", "item"}
SEARCH_FIXTURE = "test"     # manifest.builder.config.slot_fixtures.query 로 기록 (사용자 값이 아님)


@dataclass
class FormPlan:
    method: str = "get"
    action: str = ""
    search: bool = False
    fields: list[dict] = field(default_factory=list)
    submit: dict | None = None

    @property
    def query_field(self) -> dict | None:
        return next((f for f in self.fields if f.get("value_kind") == "search_query" or f.get("role") == "searchbox"), None)


def usable(el: dict, frames: bool = False) -> bool:
    """frames=True: 같은 출처 iframe 안 요소도 (클릭 후보만. 폼 입력/제출은 iframe 밖에서만 = iframe은 읽기 전용)."""
    v = el["vis"]
    return (v.get("ax_included") and v.get("visible") and not v.get("covered") and (frames or not el.get("frame_path"))
            and not (el.get("states") or {}).get("disabled"))


def plans(snap: Snap, keep) -> list[FormPlan]:
    """keep(el) -> bool: 안정성 규칙상 구체 행동으로 둘 요소인가."""
    forms = [FormPlan(f["method"], f["action"] if isinstance(f["action"], str) else "", f["search"])
             for f in snap.extras["forms"]]
    loose: list[FormPlan] = []
    for el in snap.elements:
        if not usable(el) or not keep(el):
            continue
        x = snap.extra(el)
        if el.get("role") in FIELD_ROLES:
            if x["form"] >= 0:
                forms[x["form"]].fields.append(el)
            else:
                loose.append(FormPlan(fields=[el]))   # 폼 밖 입력칸: type/select만
        elif x["submit"] and x["form"] >= 0 and forms[x["form"]].submit is None:
            forms[x["form"]].submit = el
    return [p for p in forms if p.fields or p.submit] + loose


def slot_name(el: dict, taken: set[str]) -> str:
    if el.get("value_kind") == "search_query" or el.get("role") == "searchbox":
        base = "query"
    else:
        base = re.sub(r"[^\w]+", "_", M.mask_text(el.get("name") or "").lower()).strip("_")[:30] or el.get("role") or "field"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    taken.add(name)
    return name


def field_action(el: dict, taken: set[str]) -> tuple[str, "M.ParamSlot"]:
    """(kind, param_slot). 값은 절대 안 넣는다. placeholder/options는 UI 문구라 넣는다."""
    role, st = el.get("role"), el.get("states") or {}
    name = slot_name(el, taken)
    vk = el.get("value_kind") if el.get("value_kind") in VALUE_KINDS else "free_text"
    req = bool(st.get("required")) or vk == "search_query"
    if role in ("checkbox", "switch"):
        return "select", M.ParamSlot(name=name, source="option", value_kind="enum", required=req, options=["checked", "unchecked"])
    if role == "radio":    # rev3 §2.4: 버튼마다 행동 하나, options=[자기 이름], group = 묶음 키
        return "select", M.ParamSlot(name=name, source="option", value_kind="enum", required=req,
                                     options=[M.norm_ws(el.get("name")) or "on"], group=el.get("group") or None)
    if role in ("combobox", "listbox", "slider") and el.get("options"):
        return "select", M.ParamSlot(name=name, source="option", value_kind="enum", required=req, options=el["options"])
    if vk == "enum":
        vk = "free_text"
    return "type", M.ParamSlot(name=name, source="user_text", value_kind=vk, required=req, placeholder=el.get("placeholder"))
