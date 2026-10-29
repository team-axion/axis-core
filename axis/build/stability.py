"""N회 로드 안정성 (스키마 §2.2 rev2). 규칙 자체는 observer/stability.py `stability_py`(= observer.js stability) 그대로.

빌더가 더하는 것 두 가지:
  1. nth 구멍 보조 규칙: volatile 영역 안에서 같은 role+마스킹 이름이 반복되는 요소(nth가 1 이상 나온 묶음)는
     로드마다 nth가 다시 매겨져 "가짜 안정"이 되므로 구체 행동으로 두지 않는다(슬롯 role이면 collapse, 아니면 drop).
  2. URL로 다시 열 수 없는 상태(모달/메뉴/탭)는 한 번만 관측하고, 부모의 volatile 영역과 슬롯 role을 물려받는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ._paths import models, obs_stability

M = models


def ekey(el: dict) -> str:
    """관측기 stability()의 요소 정체성 = frame_path + key_src."""
    return ">".join(el.get("frame_path") or []) + "#" + el["key_src"]


@dataclass
class StabInfo:
    loads: int
    seen: dict[str, int]
    decision: dict[str, str]                       # concrete | collapse | drop
    volatile: list[str]
    slots: dict[str, str | None] = field(default_factory=dict)    # 영역 -> 슬롯 role (None = clickable)
    slot_seen: dict[str, int] = field(default_factory=dict)       # 영역 -> 슬롯 role 요소가 있었던 로드 수
    region_ratio: dict[str, float] = field(default_factory=dict)

    def slot_region(self, region: str | None) -> str | None:
        """요소 영역이 속한 슬롯 영역(자기 영역 우선, 없으면 그것을 품은 volatile 영역)."""
        if region in self.slots:
            return region
        return next((v for v in self.volatile if M.region_in(region, [v]) and v in self.slots), None)


def measure(snaps: list[dict], threshold: float, volatile_ratio: float = M.VOLATILE_REGION_RATIO) -> StabInfo:
    """snaps = 같은 URL을 새로 로드해서 찍은 관측기 출력들."""
    r = obs_stability.stability_py(snaps, threshold, volatile_ratio)
    info = StabInfo(loads=r["loads"], seen={}, decision={}, volatile=list(r["volatile_regions"]))
    for e in r["elements"]:
        k = ">".join(e["frame_path"]) + "#" + e["key_src"]
        info.seen[k], info.decision[k] = e["seen"], e["decision"]
    for reg in r["regions"]:
        info.region_ratio[reg["region"]] = reg["ratio"]
        if reg["slot"]:
            info.slots[reg["region"]] = reg["slot"]["role"]
    # 보조 규칙 1: volatile 영역의 반복 이름 묶음
    repeated = set()
    for s in snaps:
        for el in s["elements"]:
            if el["vis"]["ax_included"] and el["nth"] > 0 and M.region_in(el.get("region"), info.volatile):
                repeated.add((">".join(el["frame_path"]), el["ctx"], el.get("role"), el["name_masked"]))
    for s in snaps:
        for el in s["elements"]:
            k = ekey(el)
            if info.decision.get(k) != "concrete":
                continue
            if (">".join(el["frame_path"]), el["ctx"], el.get("role"), el["name_masked"]) in repeated:
                sr = info.slot_region(el.get("region"))
                info.decision[k] = "collapse" if sr and info.slots[sr] == el.get("role") else "drop"
    for reg, role in info.slots.items():
        info.slot_seen[reg] = sum(any(el["vis"]["ax_included"] and el.get("region") == reg and el.get("role") == role
                                      and info.decision.get(ekey(el)) == "collapse" for el in s["elements"])
                                  for s in snaps)
    return info


def inherit(snap: dict, parent: StabInfo, threshold: float) -> StabInfo:
    """한 번만 본 상태(URL로 못 여는 in-place 상태): 부모의 volatile 영역/슬롯을 물려받는다."""
    info = measure([snap], threshold)
    info.volatile = [v for v in parent.volatile if v in (snap["signature"].get("parts") or {})]
    info.slots = {v: parent.slots[v] for v in info.volatile if v in parent.slots}
    for el in snap["elements"]:
        if el["vis"]["ax_included"] and M.region_in(el.get("region"), info.volatile):
            sr = info.slot_region(el.get("region"))
            info.decision[ekey(el)] = "collapse" if sr and info.slots[sr] == el.get("role") else "drop"
    info.slot_seen = {v: 1 for v in info.slots}
    return info
