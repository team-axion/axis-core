"""관측 한 번 = Snap. 상태 키(url_template, ui_key), 시그니처, 요소 → Locator 변환."""
from __future__ import annotations

from dataclasses import dataclass

from ._paths import models

M = models
# clean_realm=true면 관측기는 깨끗한 realm의 toString만 쓴다(observer.js checkIntegrity). 그래서 페이지가 이걸 바꿔도
# 관측 결과(이름/키)는 영향이 없다. 관측기는 이걸 unprotected로 세서 ok=false를 내므로 빌더 쪽에서만 허용한다.
# 실측: sauce-demo.myshopify.com 첫 페이지 (2026-10-29). 관측기 쪽 분류 수정은 관측기 담당이 결정.
HARMLESS_WHEN_CLEAN = {"Function.prototype.toString (replaced)"}


@dataclass
class Snap:
    url: str
    obs: dict
    extras: dict           # {info: [per element], forms: [...]}
    template: str

    @property
    def ui(self) -> "M.UIState":
        u = self.obs["ui"]
        return M.UIState(overlays=u["overlays"], expanded=u["expanded"], selected=u["selected"], current=u["current"])

    @property
    def key(self) -> tuple[str, str]:
        return (self.template, self.ui.key())

    @property
    def signature(self) -> "M.Signature":
        s = self.obs["signature"]
        return M.Signature(skeleton_hash=s["skeleton_hash"], features=s["features"], parts=s.get("parts") or {},
                           part_features=s.get("part_features") or {})

    @property
    def elements(self) -> list[dict]:
        return self.obs["elements"]

    def extra(self, el: dict) -> dict:
        return self.extras["info"][el["i"]]

    @property
    def integrity_ok(self) -> bool:
        i = self.obs.get("integrity") or {}
        if i.get("ok", True):
            return True
        return bool(i.get("clean_realm")) and set(i.get("unprotected_polluted") or []) <= HARMLESS_WHEN_CLEAN


def locator_of(el: dict) -> "M.Locator":
    return M.Locator(role=el.get("role"), name=el.get("name") or "", name_match="masked",
                     within=[M.LandmarkStep(role=w["role"], name=w.get("name") or None) for w in el["within"]],
                     nth=el["nth"], css=el.get("css"), xpath=el.get("xpath"), frame_path=el.get("frame_path") or [],
                     shadow_path=el.get("shadow_path") or [])


def slot_locator(el: dict) -> "M.Locator":
    """collection_item 슬롯: 같은 within + role, 이름은 런타임에 param_slot으로 묶는다."""
    return M.Locator(role=el.get("role"), name=None, name_match="slot",
                     within=[M.LandmarkStep(role=w["role"], name=w.get("name") or None) for w in el["within"]],
                     nth=0, css=el.get("css"), frame_path=el.get("frame_path") or [], shadow_path=el.get("shadow_path") or [])


def loc_json(loc: "M.Locator") -> dict:
    """관측기 resolve()에 넘기는 형태."""
    return loc.model_dump(mode="json", exclude_none=True)


def content_sig(obs: dict) -> str:
    """rev3 variant 규칙의 내용 서명(schema.md §3): 보이는 폼 칸(role|이름), iframe 밖, chrome 영역(banner/nav/footer/aside) 밖."""
    return M.content_signature((e.get("role"), e.get("name") or "") for e in obs["elements"]
                               if e["vis"].get("ax_included") and e["vis"].get("visible") and not e.get("frame_path")
                               and e.get("role") in M.CONTENT_SIG_ROLES
                               and (e.get("region") or "page").split(">")[0].split(":")[0].split("#")[0] not in M.CHROME_REGIONS)


def flags(el: dict) -> str:
    """요소 정체성에 넣는 상태(펼침/선택/눌림/체크). 같은 키라도 상태가 바뀌면 다른 행동(닫기, 탭 되돌리기)."""
    st = el.get("states") or {}
    return ",".join(f"{k}={st[k]}" for k in ("expanded", "selected", "pressed", "checked") if k in st)
