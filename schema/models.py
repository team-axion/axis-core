"""
AXIS 상태-행동 그래프 스키마 v1 (axis-graph/1)

사람이 읽는 명세는 schema.md. 이 파일은 그 명세를 코드로 옮긴 것이고, 둘이 다르면 이 파일이 맞다.

포함
  - pydantic v2 모델: Locator, Evidence, Risk, ParamSlot, UIState, Signature, State, Action,
    LabelSetMeta, Label, EmbeddingMeta, GraphVersionManifest, ValidationRun, GuideSession, StepEvent
    (labeler-v1, 추가만) Label.kind=negative, Label.view, FactsMeta/PageFacts(facts/ 사이드카)
  - ID 규칙: state_id_of / action_id_of / label_id_of / element_key_of
  - 로더: load_version(dir) -> GraphVersion, to_networkx(gv) -> nx.MultiDiGraph
  - 검증기: validate(gv) -> Report (errors / warnings / metrics)
  - 경로: plan(gv, G, src, goal_state=..., goal_action=..., k=...)
  - 노이즈 파생 버전: derive_edge_delete(gv, out_root, rate, seed)
  - SQLite: STEP_EVENTS_DDL, insert_session, insert_step_event
  - (rev2) volatile 영역: State.volatile_regions, Action.region / Action.stability, is_stable,
    compare_signatures(ignore=volatile) / where_am_i, 재빌드 안정성 compare_versions(a, b)
  - (rev3) dst_unknown_reason 5개 추가, kind=hover(+ ui.expanded의 'hover:' 항목), Action.note, Locator.shadow_path,
    ParamSlot.group, manifest.schema_rev, variant용 content_signature, 검증 경고 4개 + 지표 2개. 변환: migrate_rev3.py

의존성: pydantic>=2.6, networkx>=3, numpy (임베딩 읽을 때만)
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar, Iterable, Literal, Optional

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "axis-graph/1"
SCHEMA_REV = 4      # 같은 axis-graph/1 안의 개정 번호. manifest.schema_rev (없으면 rev ≤ 2 지도)

# ───────────────────────── 공통 유틸 (AXIS/axis/normalize/page.py와 같은 규칙) ─────────────────────────
_ws = re.compile(r"\s+")
_num = re.compile(r"\d+(?:[.,:/\-]\d+)*")


def norm_ws(s: Any) -> str:
    return _ws.sub(" ", unicodedata.normalize("NFKC", str(s or ""))).strip()


def mask_text(s: Any) -> str:
    """숫자·날짜·개수를 #로. 'My Cart (3)' -> 'My Cart (#)'. page.py mask_text와 동일."""
    return _num.sub("#", norm_ws(s))


def short_hash(s: str, n: int = 12) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _Base(BaseModel):
    # extra=forbid: 오타 필드와 'value' 같은 금지 필드(프라이버시)를 로드 시점에 거부한다
    model_config = ConfigDict(extra="forbid")


Tri = Literal["yes", "no", "unknown"]

# ───────────────────────── Locator ─────────────────────────


class LandmarkStep(_Base):
    role: str                       # banner / navigation / main / form / dialog / region ...
    name: Optional[str] = None      # 접근성 이름 (있으면)


class Locator(_Base):
    """요소를 다시 찾는 방법. 빌더(Playwright page.evaluate)와 위젯(페이지 안 JS)이 같은 해석 규칙을 쓴다.
    해석 순서: (1) within 랜드마크 경로 안에서 role + name(name_match 규칙) -> 여러 개면 nth
               (2) css  (3) xpath. 2-3으로 찾았으면 grounding 결과는 'fuzzy'로 기록한다.
    slot(rev3 명시): css = 묶음 css(멤버 css에서 달라지는 :nth-of-type만 지운 공통 css, 폴백 아님).
               같은 role + within + frame_path(+shadow_path)의 AX 포함 후보 중 css에 맞는 것에서 k번째/사용자가 고른 것."""
    role: Optional[str] = None                            # ARIA role. None = role 없는 clickable(div[tabindex])
    name: Optional[str] = None                            # 접근성 이름 원문 (slot이면 None)
    name_match: Literal["masked", "exact", "slot"] = "masked"
    within: list[LandmarkStep] = Field(default_factory=list)
    nth: int = 0                                          # 같은 within+role+masked name 안의 순번
    css: Optional[str] = None                             # 폴백 1
    xpath: Optional[str] = None                           # 폴백 2 (가장 약함)
    frame_path: list[str] = Field(default_factory=list)   # LATER: iframe 안 요소
    # rev3: open shadow root 호스트들의 css (문서(frame) 쪽부터 바깥→안). 비어 있지 않으면 css는 가장 안쪽 shadow root
    # 기준이고 xpath는 null. 관측기 element.shadow_path 그대로. element_key에는 안 넣는다(공식 불변)
    shadow_path: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _slot_has_no_name(self):
        if self.name_match == "slot" and self.name is not None:
            raise ValueError("name_match=slot이면 name은 None (인스턴스 값은 런타임에 param_slot으로 묶는다)")
        if self.name_match != "slot" and self.name is None and self.role is not None and not (self.css or self.xpath):
            raise ValueError("name 없는 locator는 css/xpath 폴백이 있어야 함")
        return self

    def ctx(self) -> str:
        """page.py의 ctx 문자열과 같은 형식: page>banner>navigation:Main"""
        out = "page"
        for w in self.within:
            out += f">{w.role}:{mask_text(w.name)}" if w.name else f">{w.role}"
        return out

    def region_key(self) -> str:
        """관측기 element.region / signature.parts 키와 같은 형식 (마스킹한 이름이 40자 넘으면 role만).
        관측기는 같은 키의 형제 랜드마크에 '#2'를 붙이는데, 그 경우는 이 함수가 못 만든다(빌더는 관측기 값을 그대로 쓸 것)."""
        return region_key_of([(w.role, w.name) for w in self.within])


def region_key_of(within: list[tuple[str, Optional[str]]]) -> str:
    toks = [f"{r}:{mask_text(n)}" if n and len(mask_text(n)) <= 40 else r for r, n in within]
    return ">".join(toks) if toks else "page"


def element_key_of(loc: Locator, slot_name: Optional[str] = None) -> str:
    """page.py elements()의 key와 같은 공식: short_hash(f'{ctx}|{role}|{masked name}|{nth}')
    rev3: iframe/open shadow 안 요소는 앞에 'frame:<frame_path>|' / 'shadow:<shadow_path>|'를 붙인다. 안 붙이면 최상위의
    같은 이름 요소와 키가 같아져 한 상태에서 action_id가 겹친다(리뷰에서 확인). 둘 다 비면 공식은 rev2와 같다(옛 ID 불변)."""
    nm = f"<slot:{slot_name}>" if loc.name_match == "slot" else mask_text(loc.name)
    pre = (f"frame:{'>'.join(loc.frame_path)}|" if loc.frame_path else "") + \
          (f"shadow:{'>'.join(loc.shadow_path)}|" if loc.shadow_path else "")
    return short_hash(f"{pre}{loc.ctx()}|{loc.role or 'clickable'}|{nm}|{loc.nth}")

# ───────────────────────── Risk / Evidence ─────────────────────────


class Evidence(_Base):
    # rev4: dst_form = 도착 화면에서 본 폼 사실(비밀번호 칸, 카드 칸, 신청 폼), host_list = 이동 대상 호스트/경로가 SSO·PG 목록에 걸림
    source: Literal["label_regex", "network", "confirm_dialog", "llm", "manual", "reverse_edge", "observed",
                    "dst_form", "host_list"]
    detail: str                                  # 예: 'regex:/cancel|delete|삭제/', 'POST /sales/order/cancel'
    at: Optional[datetime] = None


# rev4: 관문(gate) = 이 행동/화면이 "커밋 화면의 입구"인가. 효과(irreversible)와 다른 축이다(관문 진입 자체는 GET 이동).
#   auth  로그인/SSO (도착 화면에 비밀번호 칸, 또는 이동 대상이 IdP 호스트/인증 경로)
#   apply 신청/제출 폼 (필수 칸 여러 개 + 제출|신청|접수 버튼이 있는 폼)
#   pay   결제 (카드 칸 autocomplete=cc-*, 또는 PG 호스트로 가는 폼/iframe)
Gate = Literal["auth", "apply", "pay"]


class Risk(_Base):
    irreversible: Tri = "unknown"
    reason: str = ""                             # 사람용 한 줄. 위젯 경고 문구 재료
    evidence: list[Evidence] = Field(default_factory=list)
    gate: Optional[Gate] = None                  # rev4. 근거(evidence source dst_form/host_list)가 있을 때만 채움

# ───────────────────────── ParamSlot ─────────────────────────


class ParamSlot(_Base):
    """런타임에 사용자/화면 값으로 묶는 자리. 값 자체는 절대 저장하지 않는다."""
    name: str                                    # 'query', 'order_row', 'qty' ...
    source: Literal["user_text", "collection_item", "option"]
    value_kind: Literal["free_text", "search_query", "number", "email", "date", "password", "enum", "item"]
    required: bool = True
    placeholder: Optional[str] = None            # 입력창 placeholder (UI 문구, 사용자 값 아님)
    options: Optional[list[str]] = None          # select의 옵션 라벨 (UI 문구). user_text에는 금지
    row_pattern: Optional[str] = None            # collection_item: 행 텍스트 패턴(마스킹), 예 'Order # #'. 아직 안 씀
    group: Optional[str] = None                  # rev3: radio 묶음 키 (input name 속성 / radiogroup 이름. DOM 식별자, 사용자 값 아님)

    @model_validator(mode="after")
    def _privacy(self):
        if self.source == "user_text" and self.options:
            raise ValueError("user_text 슬롯에는 options 금지")
        if self.source == "option" and not self.options:
            raise ValueError("option 슬롯은 options 필요")
        return self

# ───────────────────────── State ─────────────────────────


HOVER_PREFIX = "hover:"


class UIState(_Base):
    """selected 정의(rev2): role=tab + aria-selected=true, listbox/combobox의 option + aria-selected=true 만.
    체크된 checkbox/radio, native <select>의 선택 option은 넣지 않는다(폼 값이 바뀌어도 State는 그대로).
    current = aria-current(page/step/location/...)가 붙은 요소. 저장은 하되 ui_key에는 안 넣는다.
    rev3: hover로 펼친 메뉴(aria-expanded 없음)는 빌더가 expanded에 'hover:<role>:<name>'으로 넣는다. key()에 들어가서
    자기 state_id를 갖지만, 런타임 관측기는 hover 항목을 안 내므로 where_am_i는 key_without_hover()로도 맞춰 본다."""
    HOVER_PREFIX: ClassVar[str] = HOVER_PREFIX
    overlays: list[str] = Field(default_factory=list)   # 'alertdialog:Cancel this order?'
    expanded: list[str] = Field(default_factory=list)   # 'button:Categories'
    selected: list[str] = Field(default_factory=list)   # 'tab:Reviews'
    current: list[str] = Field(default_factory=list)    # 'link:Inbox' (aria-current). ui_key 밖, where_am_i 보조 신호

    def key(self) -> str:
        return self._key(self.expanded)

    def key_without_hover(self) -> str:
        return self._key([x for x in self.expanded if not x.startswith(HOVER_PREFIX)])

    def _key(self, expanded: list[str]) -> str:
        f = lambda xs: ",".join(sorted(mask_text(x) for x in xs))
        return f"o={f(self.overlays)};e={f(expanded)};s={f(self.selected)}"


class Signature(_Base):
    skeleton_hash: str                        # 공통 chrome 제외, 컬렉션 항목 접은 역할 골격의 해시
    features: list[str] = Field(default_factory=list)  # 골격 특징 각각의 8자 해시 (Jaccard용, 텍스트 없음)
    # rev2: 영역(랜드마크 경로)별 부분 해시와 특징. 키 = 관측기 signature.parts/regions 키
    # ('banner', 'main', 'main>region:Recommended for you', 랜드마크 밖은 'page'). 영역끼리 겹치지 않는다
    # (중첩 랜드마크의 내용은 안쪽 영역에만 들어감). volatile_regions를 빼고 비교할 때 쓴다.
    parts: dict[str, str] = Field(default_factory=dict)              # 영역 -> 16hex
    part_features: dict[str, list[str]] = Field(default_factory=dict)  # 영역 -> 8hex 특징들


def region_in(region: Optional[str], regions) -> bool:
    """region이 regions 중 하나와 같거나 그 안(중첩 랜드마크)에 있나. 'main>region:X'는 'main>region:X' 안."""
    if not region:
        return False
    return any(region == v or region.startswith(v + ">") for v in regions)


def state_id_of(url_template: str, ui_key: str, variant: str = "") -> str:
    return "s_" + short_hash(f"{url_template}\n{ui_key}\n{variant}", 10)


# rev3 variant 규칙(schema.md §3)의 "내용 서명". 빌더가 관측의 폼 칸에서 고르는 기준:
#   보이고 AX에 포함된 요소, role이 CONTENT_SIG_ROLES 중 하나, iframe 밖, 영역 키 첫 단계가 CHROME_REGIONS가 아님
#   (랜드마크 밖 'page'는 포함). 같은 (url_template, ui_key)에 서명이 2개 이상이면 군집 전부 variant = 서명.
CONTENT_SIG_ROLES = {"textbox", "searchbox", "combobox", "listbox", "checkbox", "radio", "spinbutton", "slider", "switch"}
CHROME_REGIONS = ("banner", "navigation", "contentinfo", "complementary")


def content_signature(fields: Iterable[tuple[str, str]]) -> str:
    """(role, 접근성 이름) 목록 -> 6hex. 순서·중복·숫자(mask_text)에 무관. 칸이 없으면 빈 목록의 해시."""
    return short_hash("\n".join(sorted({f"{role}|{mask_text(name)}" for role, name in fields})), 6)


class State(_Base):
    state_id: str
    url_template: str                        # '/sales/order/view/order_id/*'
    ui: UIState = Field(default_factory=UIState)
    variant: str = ""                        # 같은 url_template+ui에 내용 서명이 다른 화면이 둘 이상일 때만 채움 (rev3 §3)
    title: str
    sample_urls: list[str] = Field(default_factory=list, max_length=5)
    entry: bool = False                      # 세션 시작점(빌더 시드). 검증기의 도달성 기준
    signature: Signature
    observed_n: int = 1                      # 빌드 중 이 상태를 관측한 횟수
    # rev2: 로드할 때마다 내용이 바뀌는 영역(피드, 추천). 지도는 영역 자리만 저장하고 항목 인스턴스는 저장 안 함.
    # where_am_i는 이 영역들을 빼고 signature를 비교한다. 키는 Signature.parts 키와 같다.
    volatile_regions: list[str] = Field(default_factory=list)
    # LATER
    url_reachable: Optional[bool] = None     # URL로 바로 열 수 있나 (WebNavigator can_arrival_directly)
    requires_login: Optional[bool] = None
    depth: Optional[int] = None
    screenshot: Optional[str] = None         # 버전 디렉터리 기준 상대 경로
    # rev4: 이 화면 자체가 관문(로그인 폼, 신청 폼, 결제 폼)인가. 빌더가 화면 DOM 사실로만 채움(ID 밖). auth/pay 화면은
    # 빌더가 더 펼치지 않는다(경계 상태, 나가는 행동 없음)
    gate: Optional[Gate] = None

    def expected_id(self) -> str:
        return state_id_of(self.url_template, self.ui.key(), self.variant)

# ───────────────────────── Action ─────────────────────────

# hover(rev3): CSS :hover / mouseenter로만 펼치는 메뉴(aria-expanded 없음)를 여는 제자리 행동. dst = 펼친 상태
ActionKind = Literal["click", "type", "select", "submit", "navigate", "hover"]
# rev3 추가 사유 (schema.md §2.2에 한 줄 정의):
#   inferred_inplace  같은 요소를 다른 상태에서 실행해 보니 제자리 상태(메뉴/모달/탭)를 열었음. dst가 상태마다 달라 복사 안 함
#   click_failed      Playwright 클릭 자체가 예외(못 누름/가려짐/시간 초과)
#   new_tab           같은 출처 링크/버튼이 새 탭을 엶(빌더가 닫음). 다른 출처 새 탭은 off_site
#   post_navigation   최상위 non-GET 문서 이동(JS POST 폼 이동, POST 검색 폼)이라 실행 안 함. 커버리지 손실
#   robots            robots.txt가 대상 금지
# rev4:
#   auth_boundary     다른 출처 로그인/SSO로 가는 이동(IdP 호스트 목록, 인증 경로, 리다이렉트 체인으로 판정). 따라가지 않음.
#                     off_site의 한 종류라 unknown_dst_rate_excl_offsite에서 off_site와 같이 뺀다
DstUnknownReason = Literal["not_executed_risky", "not_executed_budget", "off_site", "timeout",
                           "nondeterministic", "error",
                           "inferred_inplace", "click_failed", "new_tab", "post_navigation", "robots",
                           "auth_boundary"]


def action_id_of(src_state: str, kind: str, target_key: str) -> str:
    return "a_" + short_hash(f"{src_state}\n{kind}\n{target_key}", 10)


# 빌더 규칙(rev2): 페이지를 loads_per_page번 로드해서, 요소(key_src)가 나온 로드 수 seen을 센다.
#   seen/loads >= stability_threshold  -> 구체 Action
#   미만 -> 그 영역의 collection_item Action 하나로 접거나(param_slot.source=collection_item), 순수 콘텐츠 링크면 버림
#   영역의 요소 대부분(> VOLATILE_REGION_RATIO)이 불안정하면 그 영역을 State.volatile_regions에 넣는다
# 두 설정값은 manifest.builder.config에 stability_threshold / loads_per_page로 기록한다.
STABILITY_THRESHOLD_DEFAULT = 0.8
LOADS_PER_PAGE_DEFAULT = 5          # 3-5 권장
VOLATILE_REGION_RATIO = 0.5


class Stability(_Base):
    loads: int = Field(ge=1)        # 빌더가 이 페이지를 로드한 횟수
    seen: int = Field(ge=0)         # 그중 이 요소가 나온 횟수

    @model_validator(mode="after")
    def _range(self):
        if self.seen > self.loads:
            raise ValueError(f"stability.seen({self.seen}) > loads({self.loads})")
        return self

    @property
    def ratio(self) -> float:
        return self.seen / self.loads


def is_stable(st: Optional[Stability], threshold: float = STABILITY_THRESHOLD_DEFAULT) -> bool:
    """stability가 없으면(한 번만 로드한 옛 빌더, 손 예시) 안정으로 본다."""
    return st is None or st.ratio >= threshold


class Action(_Base):
    action_id: str
    src_state: str
    dst_state: Optional[str] = None          # None = 도착 상태 모름 (파일에는 항상 명시적 null로 씀)
    dst_unknown_reason: Optional[DstUnknownReason] = None
    kind: ActionKind
    locator: Optional[Locator] = None        # navigate 외 필수
    element_key: Optional[str] = None        # = element_key_of(locator, slot name)
    target_url_template: Optional[str] = None  # navigate 전용
    param_slot: Optional[ParamSlot] = None
    requires: list[str] = Field(default_factory=list)  # 이 행동 전에 같은 상태에서 해야 하는 action_id (순서대로)
    risk: Risk = Field(default_factory=Risk)
    observed_n: int = 0                      # 실제로 실행해 본 횟수. 0 = 추론으로 넣은 엣지 (replay 우선 대상)
    # rev2
    region: Optional[str] = None             # 요소가 있는 영역 키 (Signature.parts 키와 같은 형식). volatile 판정용
    stability: Optional[Stability] = None    # N번 로드 중 이 요소가 보인 횟수 (빌더 규칙은 STABILITY_THRESHOLD_DEFAULT 위 주석)
    # LATER
    dst_consistency: Optional[float] = None  # 같은 dst로 간 비율
    reverse_action_id: Optional[str] = None
    # rev3: 빌더 관측 메모(self-loop, 새 탭 URL, iframe 이동, hover로 펼침, POST 대상 경로). ID 밖, 위험 근거 아님
    note: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _shape(self):
        if (self.dst_state is None) != (self.dst_unknown_reason is not None):
            raise ValueError(f"{self.action_id}: dst_state가 None일 때만, 그리고 반드시 dst_unknown_reason")
        if self.kind == "navigate":
            if self.locator is not None or not self.target_url_template:
                raise ValueError(f"{self.action_id}: navigate는 locator 없이 target_url_template만")
        else:
            if self.locator is None or not self.element_key:
                raise ValueError(f"{self.action_id}: {self.kind}에는 locator와 element_key 필요")
        if self.kind in ("type", "select") and self.param_slot is None:
            raise ValueError(f"{self.action_id}: type/select는 param_slot 필수 (값은 저장하지 않음)")
        if self.locator is not None and self.locator.name_match == "slot" and self.param_slot is None:
            raise ValueError(f"{self.action_id}: slot locator에는 param_slot 필요")
        return self

    @property
    def in_place(self) -> bool:
        return self.dst_state is not None and self.dst_state == self.src_state

    def target_key(self) -> str:
        return self.element_key if self.kind != "navigate" else f"url:{self.target_url_template}"

    def expected_id(self) -> str:
        return action_id_of(self.src_state, self.kind, self.target_key())

# ───────────────────────── Label / Embedding ─────────────────────────


class LabelCost(_Base):
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


class LabelSetMeta(_Base):
    """labels/<label_set>.meta.json. 출처(모델/프롬프트/시각)는 세트 단위로 기록한다."""
    label_set: str
    producer: Literal["llm", "static_ax", "manual"]
    model: Optional[str] = None
    prompt_id: Optional[str] = None
    prompt_sha: Optional[str] = None
    created_at: datetime
    langs: list[Literal["ko", "en"]] = Field(default_factory=lambda: ["ko"])
    cost: LabelCost = Field(default_factory=LabelCost)
    notes: str = ""


def label_id_of(label_set: str, state_id: str, action_id: Optional[str], lang: str, text: str) -> str:
    return "l_" + short_hash(f"{label_set}\n{state_id}\n{action_id or ''}\n{lang}\n{norm_ws(text)}", 10)


class Label(_Base):
    label_id: str
    label_set: str
    state_id: str
    action_id: Optional[str] = None      # 이 문장을 실현하는 행동 (있으면 목표 = 행동)
    kind: Literal["capability", "action_hint", "negative"] = "capability"
    lang: Literal["ko", "en"] = "ko"
    text: str = Field(min_length=2, max_length=80)
    # (labeler-v1, 선택) 라벨이 어느 관점에서 나왔나. 다필드 검색이 칸별 가중치를 줄 때만 쓴다. None = 예전 라벨.
    # kind=negative는 '이 화면이 다루지 않는 요청'(거절 신호 전용, 검색 문서로는 절대 안 씀)
    view: Optional[Literal["summary", "request", "action", "en"]] = None

    def expected_id(self) -> str:
        return label_id_of(self.label_set, self.state_id, self.action_id, self.lang, self.text)


class EmbeddingMeta(_Base):
    """emb/<label_set>__<model_slug>.meta.json. 벡터는 .npy, 행 순서는 ids 파일."""
    label_set: str
    model: str
    dim: int
    normalized: bool = True
    file: str                            # 'emb/ls-manual-0__hash-bow-64.npy'
    ids_file: str                        # 'emb/ls-manual-0__hash-bow-64.ids.json'
    created_at: datetime

class FactsMeta(_Base):
    """(labeler-v1, 선택) facts/<facts_set>.meta.json. 빌드 때(또는 뒤에 백필로) 화면 HTML에서 결정적으로 뽑은 사실.
    라벨러 입력 전용. 지도 그래프(states/actions)와 content_hash에는 안 들어간다(labels/처럼 추가만)."""
    facts_set: str
    producer: Literal["html-extract"] = "html-extract"
    extractor: str                        # 'facts-v1' (추출 규칙 버전)
    source: Literal["fixture", "live", "har"]
    created_at: datetime
    page_loads: int = 0
    notes: str = ""


class PageFacts(_Base):
    """화면 하나(state)의 사실. 숫자/날짜/이메일/전화번호는 추출할 때 지운다(값 저장 금지 원칙과 같음)."""
    state_id: str
    url: str                              # 읽은 sample_url(경로)
    headings: list[str] = Field(default_factory=list, max_length=12)
    breadcrumb: list[str] = Field(default_factory=list, max_length=8)
    text: str = Field(default="", max_length=800)   # 본문 발췌(머리글/메뉴/바닥글 빼고)
    form_labels: list[str] = Field(default_factory=list, max_length=20)

class ItemsMeta(_Base):
    """(builder-templates, 선택) items/<items_set>.meta.json. 빌더가 이미 찍은 관측에서 모은 컬렉션 항목(보이는 링크 이름).
    지도 그래프(states/actions)와 content_hash에는 안 들어간다(labels/·facts/처럼 추가만). docs/builder-templates.md."""
    items_set: str
    producer: Literal["builder-harvest"] = "builder-harvest"
    rule: str                             # 'harvest-v1' (모으는 규칙 버전)
    max_per_action: int
    created_at: datetime
    notes: str = ""


class ItemBind(_Base):
    """항목으로 가는 길의 한 단계: 이 행동을 지난다. 묶음 슬롯 행동이면 value = 목록에서 고를 항목의 보이는 이름(페이지 글자),
    이름 있는 링크 행동이면 None. 사용자 값이 아니라 사이트 글자다."""
    action_id: str
    value: Optional[str] = Field(default=None, max_length=120)


class CollectionItem(_Base):
    """컬렉션 항목 하나(행사 'Tax Help Clinic', 신청 종류 '전입 신고'). 목표 = state_id(항목 화면, 보통 템플릿 상태) + 이 항목.
    routes = 그 항목 화면으로 가는 대안 묶기 경로(최대 3, 각 경로의 행동을 차례로 지남, 마지막 행동의 dst = state_id).
    글자(문자) 2개 미만 이름(쪽 번호, 접수번호)은 항목으로 안 둔다(묶기 값으로만), 이메일/전화 꼴은 버린다."""
    item_id: str
    state_id: str
    text: str = Field(min_length=2, max_length=120)
    url: Optional[str] = None             # 항목 주소(경로 + 쿼리, 도메인 없음)
    routes: list[list[ItemBind]] = Field(min_length=1, max_length=3)


def item_id_of(state_id: str, text: str, url: Optional[str]) -> str:
    return "i_" + short_hash(f"{state_id}\n{norm_ws(text)}\n{url or ''}", 10)

# ───────────────────────── Manifest / Validation ─────────────────────────


class BuilderInfo(_Base):
    method: Literal["click-bfs", "llm-explore", "trajectory", "manual", "noise-injected", "repair", "migrate"]
    config: dict[str, Any] = Field(default_factory=dict)   # 깊이, block list, 노이즈 transform/rate 등
    seed: Optional[int] = None
    git_sha: Optional[str] = None
    git_dirty: Optional[bool] = None
    tool_version: Optional[str] = None


class EnvInfo(_Base):
    fingerprint: str                     # docker image digest / 앱 버전 / 'none'
    browser: Optional[str] = None
    viewport: Optional[str] = None
    locale: Optional[str] = None


class BuildCost(_Base):
    wall_s: float = 0
    clicks: int = 0
    page_loads: int = 0
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    usd: Optional[float] = None


class Counts(_Base):
    states: int
    actions: int


class GraphVersionManifest(_Base):
    schema_version: Literal["axis-graph/1"] = SCHEMA_VERSION
    version_id: str
    site: str
    base_url: str
    parent_id: Optional[str] = None
    created_at: datetime
    builder: BuilderInfo
    env: EnvInfo
    account_role: str                    # 'anonymous' | 'customer' | 'admin' ... 버전당 하나
    build_cost: BuildCost = Field(default_factory=BuildCost)
    build_status: Literal["ok", "partial", "failed"] = "ok"   # 빌드 시점 사실. 활성화 여부는 ACTIVE 파일
    content_hash: str                    # states+actions 정규화 JSON의 sha256 앞 16자
    counts: Counts
    notes: str = ""
    schema_rev: Optional[int] = None     # rev3부터 SCHEMA_REV. None = rev ≤ 2 지도


class ValidationRun(_Base):
    """validation/<run_id>.json. 버전이 만들어진 뒤 replay 게이트 결과를 덧붙인다."""
    run_id: str
    run_at: datetime
    kind: Literal["edge_replay", "path_replay", "state_revisit"]
    sample_n: int
    passed: int
    pass_rate: float
    seed: Optional[int] = None
    failed_ids: list[str] = Field(default_factory=list)

# ───────────────────────── Runtime: GuideSession / StepEvent (SQLite) ─────────────────────────


class GuideSession(_Base):
    session_id: str
    started_at: datetime
    site: str
    version_id: Optional[str] = None     # runtime 베이스라인이면 None
    label_set: Optional[str] = None
    mode: Literal["map", "runtime", "record"]   # 지도 안내 / 지도 없는 안내 / 시연 녹화
    client: Literal["widget", "extension", "simulator"]
    task_id: Optional[str] = None        # 평가 과업이면
    query: str = ""                      # 사용자 자연어 요청 (입력창 값이 아니라 요청문)
    goal_label_id: Optional[str] = None
    goal_state_id: Optional[str] = None
    goal_action_id: Optional[str] = None
    goal_rank: Optional[int] = None      # 검색 top-k 안 순위 (정답 있을 때 평가 하네스가 채움)


class Latency(_Base):
    capture_ms: Optional[float] = None
    locate_ms: Optional[float] = None
    search_ms: Optional[float] = None
    plan_ms: Optional[float] = None
    llm_ms: Optional[float] = None
    ground_ms: Optional[float] = None
    total_ms: Optional[float] = None


class StepEvent(_Base):
    session_id: str
    step_idx: int
    ts: datetime
    expected_state: Optional[str] = None
    observed_state: Optional[str] = None         # where_am_i 최고 후보
    observed_skeleton: Optional[str] = None      # 관측 화면의 skeleton_hash (내용 텍스트 없음)
    locate_verdict: Literal["same", "uncertain", "different", "none"] = "none"
    locate_score: Optional[float] = None
    action_id: Optional[str] = None              # 하이라이트한 행동
    ground_result: Optional[Literal["exact", "fuzzy", "slot_bound", "miss"]] = None
    ground_via: Optional[Literal["role_name", "css", "xpath", "slot", "llm"]] = None
    tier: Optional[Literal["green", "yellow", "red"]] = None
    user_did: Optional[Literal["followed", "other", "none", "reject"]] = None
    outcome: Literal["ok", "replan", "fallback", "abort", "user_reject", "goal_reached"] = "ok"
    error_class: Optional[Literal["goal", "state_id", "path", "grounding", "user"]] = None
    latency: Latency = Field(default_factory=Latency)
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    note: str = ""


STEP_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, site TEXT NOT NULL, version_id TEXT,
  label_set TEXT, mode TEXT NOT NULL, client TEXT NOT NULL, task_id TEXT, query TEXT,
  goal_label_id TEXT, goal_state_id TEXT, goal_action_id TEXT, goal_rank INTEGER
);
CREATE TABLE IF NOT EXISTS step_events (
  session_id TEXT NOT NULL REFERENCES sessions(session_id), step_idx INTEGER NOT NULL, ts TEXT NOT NULL,
  expected_state TEXT, observed_state TEXT, observed_skeleton TEXT,
  locate_verdict TEXT NOT NULL, locate_score REAL,
  action_id TEXT, ground_result TEXT, ground_via TEXT, tier TEXT, user_did TEXT,
  outcome TEXT NOT NULL, error_class TEXT,
  capture_ms REAL, locate_ms REAL, search_ms REAL, plan_ms REAL, llm_ms REAL, ground_ms REAL, total_ms REAL,
  llm_calls INTEGER NOT NULL DEFAULT 0, tokens_in INTEGER NOT NULL DEFAULT 0, tokens_out INTEGER NOT NULL DEFAULT 0,
  note TEXT,
  PRIMARY KEY (session_id, step_idx)
);
CREATE INDEX IF NOT EXISTS step_events_action ON step_events(action_id);
"""


def insert_session(conn: sqlite3.Connection, s: GuideSession) -> None:
    d = s.model_dump(mode="json")
    conn.execute(f"INSERT INTO sessions ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))


def insert_step_event(conn: sqlite3.Connection, e: StepEvent) -> None:
    d = e.model_dump(mode="json")
    d.update(d.pop("latency"))
    conn.execute(f"INSERT INTO step_events ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))

# ───────────────────────── 버전 디렉터리 입출력 ─────────────────────────


def _hash_state(s: State) -> dict:
    """rev4 필드(gate)는 기본값이면 빼고 해시한다 → 옛 지도의 content_hash 그대로."""
    d = s.model_dump(mode="json")
    if d["gate"] is None:
        del d["gate"]
    return d


def _hash_action(a: Action) -> dict:
    """rev3 필드(note, locator.shadow_path, param_slot.group), rev4 필드(risk.gate)는 기본값이면 빼고 해시한다
    → rev2/rev3 지도의 content_hash 그대로."""
    d = a.model_dump(mode="json")
    if d["risk"]["gate"] is None:
        del d["risk"]["gate"]
    if d["note"] is None:
        del d["note"]
    if d["locator"] is not None and not d["locator"]["shadow_path"]:
        del d["locator"]["shadow_path"]
    if d["param_slot"] is not None and d["param_slot"]["group"] is None:
        del d["param_slot"]["group"]
    return d


def content_hash(states: list[State], actions: list[Action]) -> str:
    """파일 포맷(줄 순서, 공백)과 무관한 내용 해시."""
    payload = {
        "states": sorted((_hash_state(s) for s in states), key=lambda d: d["state_id"]),
        "actions": sorted((_hash_action(a) for a in actions), key=lambda d: d["action_id"]),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


ALWAYS_WRITE = {"dst_state", "parent_id"}   # None이어도 파일에 null로 남길 필드 (unknown/루트 버전을 눈에 보이게)


def _dump(m: BaseModel) -> dict:
    d = m.model_dump(mode="json", exclude_none=True)
    for k in ALWAYS_WRITE & set(type(m).model_fields):
        d.setdefault(k, None)
    return d


def write_jsonl(p: Path, rows: list[BaseModel]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(_dump(r), ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def write_json(p: Path, m: BaseModel) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_dump(m), ensure_ascii=False, indent=2) + "\n",
                 encoding="utf-8")


@dataclass
class GraphVersion:
    dir: Path
    manifest: GraphVersionManifest
    state_list: list[State]
    action_list: list[Action]
    label_sets: dict[str, LabelSetMeta]
    labels: list[Label]
    embeddings: list[EmbeddingMeta]
    validations: list[ValidationRun]
    states: dict[str, State] = field(default_factory=dict)
    actions: dict[str, Action] = field(default_factory=dict)
    facts_sets: dict[str, FactsMeta] = field(default_factory=dict)        # (labeler-v1) facts/
    facts: dict[str, list[PageFacts]] = field(default_factory=dict)
    items_sets: dict[str, ItemsMeta] = field(default_factory=dict)        # (builder-templates) items/
    items: list[CollectionItem] = field(default_factory=list)

    def __post_init__(self):
        self.states = {s.state_id: s for s in self.state_list}
        self.actions = {a.action_id: a for a in self.action_list}


def load_version(vdir: str | Path) -> GraphVersion:
    vdir = Path(vdir)
    man = GraphVersionManifest.model_validate_json((vdir / "manifest.json").read_text(encoding="utf-8"))
    states = [State.model_validate(d) for d in _read_jsonl(vdir / "states.jsonl")]
    actions = [Action.model_validate(d) for d in _read_jsonl(vdir / "actions.jsonl")]
    lsets, labels = {}, []
    for mp in sorted((vdir / "labels").glob("*.meta.json")):
        meta = LabelSetMeta.model_validate_json(mp.read_text(encoding="utf-8"))
        lsets[meta.label_set] = meta
        labels += [Label.model_validate(d) for d in _read_jsonl(mp.with_name(meta.label_set + ".jsonl"))]
    embs = [EmbeddingMeta.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted((vdir / "emb").glob("*.meta.json"))]
    vals = [ValidationRun.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted((vdir / "validation").glob("*.json"))]
    fsets, facts = {}, {}
    for mp in sorted((vdir / "facts").glob("*.meta.json")):
        fm = FactsMeta.model_validate_json(mp.read_text(encoding="utf-8"))
        fsets[fm.facts_set] = fm
        facts[fm.facts_set] = [PageFacts.model_validate(d) for d in _read_jsonl(mp.with_name(fm.facts_set + ".jsonl"))]
    isets, items = {}, []
    for mp in sorted((vdir / "items").glob("*.meta.json")):
        im = ItemsMeta.model_validate_json(mp.read_text(encoding="utf-8"))
        isets[im.items_set] = im
        items += [CollectionItem.model_validate(d) for d in _read_jsonl(mp.with_name(im.items_set + ".jsonl"))]
    return GraphVersion(vdir, man, states, actions, lsets, labels, embs, vals, facts_sets=fsets, facts=facts,
                        items_sets=isets, items=items)


def resolve_active(site_dir: str | Path) -> Path:
    site_dir = Path(site_dir)
    return site_dir / (site_dir / "ACTIVE").read_text(encoding="utf-8").strip()


def load_embeddings(gv: GraphVersion, label_set: str, model: Optional[str] = None):
    import numpy as np
    for e in gv.embeddings:
        if e.label_set == label_set and (model is None or e.model == model):
            X = np.load(gv.dir / e.file)
            ids = json.loads((gv.dir / e.ids_file).read_text(encoding="utf-8"))
            return X, ids, e
    raise KeyError(f"embedding not found: {label_set} {model}")

# ───────────────────────── networkx ─────────────────────────

W_BASE, W_RISK_UNKNOWN, W_RISK_YES, W_NAVIGATE = 1.0, 2.0, 100.0, 3.0
W_VOLATILE = 2.0    # rev2: volatile 영역의 행동(피드 항목 슬롯). 원하는 항목이 그 로드에 있다는 보장이 없어서 덜 쓰게


def edge_weight(a: Action, volatile: bool = False) -> float:
    """경로 비용. 비가역 행동은 경유지로 거의 안 쓰게, 모르는 위험은 조금 피하게, volatile 영역 행동도 조금 피하게."""
    w = W_BASE + (W_NAVIGATE if a.kind == "navigate" else 0) + (W_VOLATILE if volatile else 0)
    if a.risk.irreversible == "yes":
        w += W_RISK_YES
    elif a.risk.irreversible == "unknown":
        w += W_RISK_UNKNOWN
    return w


def to_networkx(gv: GraphVersion) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph(version_id=gv.manifest.version_id, site=gv.manifest.site,
                        unknown_dst_actions=[], entry_states=[])
    for s in gv.state_list:
        G.add_node(s.state_id, title=s.title, url_template=s.url_template, ui_key=s.ui.key(), entry=s.entry)
        if s.entry:
            G.graph["entry_states"].append(s.state_id)
    for a in gv.action_list:
        if a.dst_state is None:
            G.graph["unknown_dst_actions"].append(a.action_id)
            continue
        vol = a.src_state in gv.states and region_in(a.region, gv.states[a.src_state].volatile_regions)
        G.add_edge(a.src_state, a.dst_state, key=a.action_id, kind=a.kind, weight=edge_weight(a, vol),
                   irreversible=a.risk.irreversible, in_place=a.in_place, slot=a.param_slot.name if a.param_slot else None)
    return G


def to_dot(gv: GraphVersion) -> str:
    """Graphviz export (단방향, 시각화 전용)."""
    L = ["digraph G {", '  rankdir=LR; node [shape=box, fontname="Helvetica"];']
    for s in gv.state_list:
        style = ", style=bold" if s.entry else ""
        L.append(f'  "{s.state_id}" [label="{s.title}\\n{s.url_template}"{style}];')
    for a in gv.action_list:
        nm = a.locator.name if a.locator and a.locator.name else (f"<{a.param_slot.name}>" if a.param_slot else a.kind)
        color = {"yes": "red", "unknown": "orange"}.get(a.risk.irreversible, "black")
        dst = a.dst_state or f"?{a.action_id}"
        if a.dst_state is None:
            L.append(f'  "{dst}" [label="?", shape=circle, style=dashed];')
        L.append(f'  "{a.src_state}" -> "{dst}" [label="{a.kind}: {nm}", color={color}];')
    L.append("}")
    return "\n".join(L)

# ───────────────────────── 경로 ─────────────────────────


@dataclass
class PlanStep:
    action_id: str
    kind: str
    src: str
    dst: Optional[str]
    irreversible: str
    slot: Optional[str]
    prereq: bool = False          # requires로 끼워 넣은 단계


@dataclass
class Plan:
    steps: list[PlanStep]
    cost: float

    @property
    def action_ids(self) -> list[str]:
        return [s.action_id for s in self.steps]

    @property
    def ends_irreversible(self) -> bool:
        return bool(self.steps) and self.steps[-1].irreversible == "yes"


def _step(a: Action, prereq=False) -> PlanStep:
    return PlanStep(a.action_id, a.kind, a.src_state, a.dst_state, a.risk.irreversible,
                    a.param_slot.name if a.param_slot else None, prereq)


def _expand(gv: GraphVersion, aid: str, out: list[PlanStep], seen: set):
    a = gv.actions[aid]
    for r in a.requires:
        if r not in seen:
            seen.add(r)
            _expand(gv, r, out, seen)
            out[-1].prereq = True
    out.append(_step(a))


def _projection(G: nx.MultiDiGraph) -> nx.DiGraph:
    """상태 쌍마다 가장 싼 행동 하나만 남긴 DiGraph (self-loop 제외). k-최단 경로용."""
    H = nx.DiGraph()
    H.add_nodes_from(G.nodes)
    for u, v, k, d in G.edges(keys=True, data=True):
        if u == v:
            continue
        if not H.has_edge(u, v) or d["weight"] < H[u][v]["weight"]:
            H.add_edge(u, v, weight=d["weight"], action_id=k)
    return H


def plan(gv: GraphVersion, G: nx.MultiDiGraph, src: str, goal_state: Optional[str] = None,
         goal_action: Optional[str] = None, k: int = 1) -> list[Plan]:
    """src에서 목표(상태 또는 행동)까지 최대 k개의 경로. 목표가 행동이면 그 출발 상태까지 간 뒤 행동을 붙인다.
    requires(폼 채우기 등)는 해당 행동 앞에 펼쳐 넣는다."""
    if (goal_state is None) == (goal_action is None):
        raise ValueError("goal_state와 goal_action 중 정확히 하나")
    target = goal_state if goal_state else gv.actions[goal_action].src_state
    H = _projection(G)
    plans = []
    if src == target:
        paths = [[src]]
    else:
        try:
            paths = []
            for p in nx.shortest_simple_paths(H, src, target, weight="weight"):
                paths.append(p)
                if len(paths) >= k:
                    break
        except nx.NetworkXNoPath:
            return []
    for p in paths:
        steps, seen, cost = [], set(), 0.0
        for u, v in zip(p, p[1:]):
            aid = H[u][v]["action_id"]
            cost += H[u][v]["weight"]
            _expand(gv, aid, steps, seen)
        if goal_action:
            _expand(gv, goal_action, steps, seen)
            cost += edge_weight(gv.actions[goal_action]) - W_RISK_YES * (gv.actions[goal_action].risk.irreversible == "yes")
        plans.append(Plan(steps, cost))
    return plans

# ───────────────────────── 검증기 ─────────────────────────


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def risk_evidence_kind(a: "Action") -> str:
    """irreversible=yes 행동이 무엇 때문에 yes인지 하나로: name_regex(이름 사전) | href_regex(주소 패턴) | network(non-GET 관측)
    | confirm_dialog(확인 창 관측) | other. 이름 사전 '맞지 않음' 근거(빌더가 같이 남김)는 세지 않는다(리뷰 2 B8)."""
    srcs = set()
    for e in a.risk.evidence:
        if e.source == "label_regex":
            if e.detail.startswith("no destructive pattern"):
                continue
            srcs.add("href_regex" if "in href" in e.detail else "name_regex")
        elif e.source in ("network", "confirm_dialog"):
            srcs.add(e.source)
    for k in ("network", "confirm_dialog", "name_regex", "href_regex"):   # 관측 근거가 있으면 그쪽이 먼저
        if k in srcs:
            return k
    return "other"


def risk_yes_by_evidence(gv: "GraphVersion") -> dict[str, int]:
    out = {k: 0 for k in ("name_regex", "href_regex", "network", "confirm_dialog", "other")}
    for a in gv.action_list:
        if a.risk.irreversible == "yes":
            out[risk_evidence_kind(a)] += 1
    return out

def validate(gv: GraphVersion, check_ids: bool = True) -> Report:
    r = Report()
    E, W = r.errors.append, r.warnings.append
    m = gv.manifest
    # 매니페스트
    if gv.dir.name != m.version_id:
        E(f"E_VERSION_DIR dir={gv.dir.name} manifest={m.version_id}")
    ch = content_hash(gv.state_list, gv.action_list)
    if ch != m.content_hash:
        E(f"E_CONTENT_HASH manifest={m.content_hash} actual={ch} (불변 파일이 수정됨)")
    if (m.counts.states, m.counts.actions) != (len(gv.state_list), len(gv.action_list)):
        E(f"E_COUNTS manifest={m.counts} actual=({len(gv.state_list)},{len(gv.action_list)})")
    if m.parent_id and not (gv.dir.parent / m.parent_id).exists():
        W(f"W_PARENT_MISSING {m.parent_id}")
    if m.builder.method == "noise-injected" and not m.parent_id:
        E("E_NOISE_WITHOUT_PARENT")
    thr = float(m.builder.config.get("stability_threshold", STABILITY_THRESHOLD_DEFAULT))
    # 중복
    for kind, ids in (("state", [s.state_id for s in gv.state_list]), ("action", [a.action_id for a in gv.action_list]),
                      ("label", [l.label_id for l in gv.labels])):
        dup = sorted(i for i, c in Counter(ids).items() if c > 1)
        if dup:
            E(f"E_DUP_{kind.upper()} {len(dup)}개: {dup[:10]}")
    # ID 규칙
    if check_ids:
        for s in gv.state_list:
            if s.state_id != s.expected_id():
                E(f"E_STATE_ID {s.state_id} expected {s.expected_id()}")
        for a in gv.action_list:
            if a.locator is not None:
                ek = element_key_of(a.locator, a.param_slot.name if a.param_slot else None)
                if a.element_key != ek:
                    E(f"E_ELEMENT_KEY {a.action_id} {a.element_key} expected {ek}")
            if a.action_id != a.expected_id():
                E(f"E_ACTION_ID {a.action_id} expected {a.expected_id()}")
        for l in gv.labels:
            if l.label_id != l.expected_id():
                E(f"E_LABEL_ID {l.label_id} expected {l.expected_id()}")
    # 참조 무결성
    S, A = gv.states, gv.actions
    for a in gv.action_list:
        if a.src_state not in S:
            E(f"E_DANGLING_SRC {a.action_id} -> {a.src_state}")
        if a.dst_state is not None and a.dst_state not in S:
            E(f"E_DANGLING_DST {a.action_id} -> {a.dst_state}")
        for q in a.requires:
            if q not in A:
                E(f"E_DANGLING_REQUIRES {a.action_id} requires {q}")
            elif A[q].src_state != a.src_state or not A[q].in_place:
                E(f"E_REQUIRES_NOT_IN_PLACE {a.action_id} requires {q} (같은 상태의 in-place 행동이어야 함)")
        if a.reverse_action_id and a.reverse_action_id not in A:
            E(f"E_DANGLING_REVERSE {a.action_id}")
        if a.kind == "submit" and a.risk.irreversible == "no" and not a.risk.evidence:
            W(f"W_SUBMIT_NO_WITHOUT_EVIDENCE {a.action_id}")
        if a.risk.gate and not any(e.source in ("dst_form", "host_list") for e in a.risk.evidence):
            W(f"W_GATE_NO_EVIDENCE {a.action_id} gate={a.risk.gate} (관문은 도착 화면/호스트 근거가 있을 때만)")
        if a.risk.irreversible == "yes" and a.dst_state is not None and a.observed_n > 0:
            W(f"W_IRREVERSIBLE_EXECUTED {a.action_id} (빌드 중 비가역 행동을 실제로 실행함, 리셋 확인)")
        # rev3: checkbox/radio 표현(§2.4), 슬롯 css(§2.3), hover는 제자리
        ps, loc = a.param_slot, a.locator
        if a.kind == "select" and loc and loc.role in ("checkbox", "switch") and (ps.options or []) != ["checked", "unchecked"]:
            W(f"W_CHECKBOX_SHAPE {a.action_id} options={ps.options} (checkbox/switch는 ['checked','unchecked'])")
        if a.kind == "select" and loc and loc.role == "radio" and len(ps.options or []) != 1:
            W(f"W_RADIO_SHAPE {a.action_id} options={ps.options} (radio는 버튼마다 행동 하나, options=[자기 이름])")
        if (m.schema_rev or 0) >= 3 and loc and loc.name_match == "slot" and not loc.css:
            W(f"W_SLOT_NO_CSS {a.action_id} (slot locator는 묶음 css로 후보를 고름)")
        if (a.kind == "hover" and a.dst_state in S and a.src_state in S
                and S[a.dst_state].url_template != S[a.src_state].url_template):
            W(f"W_HOVER_NOT_INPLACE {a.action_id} {S[a.src_state].url_template} -> {S[a.dst_state].url_template}")
        src = S.get(a.src_state)
        if (src is not None and region_in(a.region, src.volatile_regions)
                and not (a.param_slot and a.param_slot.source == "collection_item")
                and a.stability is not None and not is_stable(a.stability, thr)):
            W(f"W_VOLATILE_CONCRETE {a.action_id} region={a.region} seen={a.stability.seen}/{a.stability.loads} "
              f"< {thr} (불안정 요소가 volatile 영역에서 구체 행동으로 남음 → collection_item으로 접거나 버릴 것)")
    for s in gv.state_list:
        if s.signature.parts:
            unknown_regions = [v for v in s.volatile_regions if v not in s.signature.parts]
            if unknown_regions:
                W(f"W_VOLATILE_REGION_UNKNOWN {s.state_id} {unknown_regions} (signature.parts에 없는 영역 키)")
    for it in gv.items:     # (builder-templates) 항목 파일: 지도에 없는 상태/행동을 가리키면 경고(항목은 그래프 밖 추가 파일)
        bad = [x for x in [it.state_id] + [b.action_id for r in it.routes for b in r] if x not in S and x not in gv.actions]
        if bad:
            W(f"W_ITEM_DANGLING {it.item_id} {bad[:3]}")
    for l in gv.labels:
        if l.label_set not in gv.label_sets:
            E(f"E_LABEL_SET_UNDECLARED {l.label_id} {l.label_set}")
        if l.state_id not in S:
            E(f"E_DANGLING_LABEL_STATE {l.label_id} -> {l.state_id}")
        if l.action_id and (l.action_id not in A or A[l.action_id].src_state != l.state_id):
            E(f"E_LABEL_ACTION {l.label_id} -> {l.action_id} (없거나 state_id의 출발 행동이 아님)")
    for fs, rows in gv.facts.items():
        for f in rows:
            if f.state_id not in S:
                E(f"E_DANGLING_FACTS_STATE {fs} -> {f.state_id}")
    for e in gv.embeddings:
        try:
            X, ids, _ = load_embeddings(gv, e.label_set, e.model)
            known = {l.label_id for l in gv.labels if l.label_set == e.label_set}
            if X.shape != (len(ids), e.dim):
                E(f"E_EMB_SHAPE {e.file} {X.shape} vs ({len(ids)},{e.dim})")
            if set(ids) - known:
                E(f"E_EMB_IDS {e.file} 모르는 label_id {len(set(ids) - known)}개")
        except Exception as ex:  # noqa: BLE001
            E(f"E_EMB_LOAD {e.file}: {ex}")
    # 그래프 지표
    G = to_networkx(gv)
    entries = [s.state_id for s in gv.state_list if s.entry]
    if not entries:
        E("E_NO_ENTRY")
    reach = set()
    for s0 in entries:
        reach |= {s0} | nx.descendants(G, s0)
    unreachable = sorted(set(S) - reach)
    if unreachable:
        W(f"W_UNREACHABLE {len(unreachable)} states: {unreachable[:10]}")
    n = len(gv.action_list)
    unk = [a for a in gv.action_list if a.dst_state is None]
    transition_kinds = [a for a in gv.action_list if a.kind in ("click", "submit", "navigate", "hover")]
    unk_tr = [a for a in transition_kinds if a.dst_state is None]
    by_reason: dict[str, int] = {}
    for a in unk:
        by_reason[a.dst_unknown_reason] = by_reason.get(a.dst_unknown_reason, 0) + 1
    by_kind: dict[str, int] = {}
    for a in gv.action_list:
        by_kind[a.kind] = by_kind.get(a.kind, 0) + 1
    n_off = by_reason.get("off_site", 0) + by_reason.get("auth_boundary", 0)     # rev4: auth_boundary = 다른 출처 로그인
    H = _projection(G)
    nontrivial_scc = [c for c in nx.strongly_connected_components(H) if len(c) > 1]
    cap = {sid: 0 for sid in S}
    for l in gv.labels:
        if l.kind == "capability" and l.lang == "ko" and l.view != "request":   # 합성 요청문(labeler-v1)은 세지 않음
            cap[l.state_id] = cap.get(l.state_id, 0) + 1
    if gv.labels:
        bad = sorted(sid for sid, c in cap.items() if not 3 <= c <= 8)
        if bad:
            W(f"W_LABEL_COUNT {len(bad)} states with ko capability labels outside 3-8: {bad[:10]}")
    r.metrics = {
        "states": len(S), "actions": n, "actions_by_kind": by_kind,
        "entry_states": entries, "reachable_states": len(reach), "unreachable_states": len(unreachable),
        "unknown_dst": len(unk), "unknown_dst_rate": round(len(unk) / n, 4) if n else 0.0,
        "unknown_dst_rate_transition": round(len(unk_tr) / len(transition_kinds), 4) if transition_kinds else 0.0,
        "unknown_dst_by_reason": by_reason,
        # rev3: 사이트 밖 링크를 뺀 dst 모름 비율, 그리고 사이트 안인데 안전/규칙 때문에 못 연 것(커버리지 손실)
        "unknown_dst_rate_excl_offsite": round((len(unk) - n_off) / (n - n_off), 4) if n > n_off else 0.0,
        "coverage_loss": {k: by_reason.get(k, 0) for k in ("post_navigation", "robots")},
        # rev4: 관문 표시가 붙은 행동/상태 수
        "gate": {g: sum(a.risk.gate == g for a in gv.action_list) for g in ("auth", "apply", "pay")},
        "gate_states": {g: sum(s.gate == g for s in gv.state_list) for g in ("auth", "apply", "pay")},
        "in_place_actions": sum(a.in_place for a in gv.action_list),
        "inferred_actions(observed_n=0)": sum(a.observed_n == 0 for a in gv.action_list),
        "risk": {t: sum(a.risk.irreversible == t for a in gv.action_list) for t in ("yes", "no", "unknown")},
        "risk_yes_by_evidence": risk_yes_by_evidence(gv),
        "param_slot_actions": sum(a.param_slot is not None for a in gv.action_list),
        "collection_item_actions": sum(bool(a.param_slot and a.param_slot.source == "collection_item")
                                       for a in gv.action_list),
        "states_with_volatile_regions": sum(bool(s.volatile_regions) for s in gv.state_list),
        "actions_with_stability": sum(a.stability is not None for a in gv.action_list),
        "is_dag(excl. self-loops)": nx.is_directed_acyclic_graph(H),
        "nontrivial_scc": len(nontrivial_scc),
        "labels": len(gv.labels), "label_sets": sorted(gv.label_sets),
        "validation_runs": len(gv.validations),
    }
    return r

# ───────────────────────── 평가 보조 ─────────────────────────


def url_matches(path: str, template: str) -> bool:
    """'*'는 경로/쿼리 값 한 칸. 예: '/sales/order/view/order_id/*'"""
    rx = "^" + re.escape(template).replace(r"\*", r"[^/?&#]+") + "/?$"
    return re.match(rx, path) is not None


TAU_SAME, TAU_UNCERTAIN = 0.85, 0.60   # AXIS locate.STATE_CONFIG와 같은 값 (실측으로 다시 맞출 것)


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if (a or b) else 1.0


def signature_features(sig: Signature, ignore=(), use_parts: bool = True) -> set[str]:
    """ignore 영역(과 그 안쪽 영역)의 특징을 뺀 특징 집합. part_features가 없으면(옛 지도) 전체 features.
    part_features 해시는 features와 다른 공간이다(관측기가 영역별로 따로 계산). 그래서 비교할 때는 두 쪽 다
    part_features가 있을 때만 쓴다(compare_signatures)."""
    if not sig.part_features or not use_parts:
        return set(sig.features)
    return {f for k, fs in sig.part_features.items() if not region_in(k, ignore) for f in fs}


@dataclass
class SigCompare:
    verdict: Literal["same", "uncertain", "different"]
    score: float                    # 특징 Jaccard (ignore 영역 제외)
    by: str                         # 'skeleton' | 'parts' | 'jaccard'
    differing_parts: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)


def compare_signatures(a: Signature, b: Signature, ignore=()) -> SigCompare:
    """where_am_i의 골격 비교. ignore = 기대 상태의 volatile_regions.
    1) ignore가 없고 skeleton_hash가 같으면 same
    2) 둘 다 parts가 있으면 ignore 밖 영역의 부분 해시를 비교해서 전부 같으면 same
    3) 아니면 ignore 밖 특징 Jaccard로 same / uncertain / different (TAU_SAME, TAU_UNCERTAIN)"""
    ignore = list(ignore)
    both = bool(a.part_features) and bool(b.part_features)   # 한쪽이 옛 지도면 양쪽 다 전체 features (ignore 무시)
    j = round(_jaccard(signature_features(a, ignore, both), signature_features(b, ignore, both)), 4)
    if not ignore and a.skeleton_hash == b.skeleton_hash:
        return SigCompare("same", j, "skeleton")
    if a.parts and b.parts:
        keys = sorted(k for k in set(a.parts) | set(b.parts) if not region_in(k, ignore))
        diff = [k for k in keys if a.parts.get(k) != b.parts.get(k)]
        ign = sorted(k for k in set(a.parts) | set(b.parts) if region_in(k, ignore))
        if keys and not diff:
            return SigCompare("same", j, "parts", [], ign)
    else:
        diff, ign = [], []
    v = "same" if j >= TAU_SAME else "uncertain" if j >= TAU_UNCERTAIN else "different"
    return SigCompare(v, j, "jaccard", diff, ign)


def where_am_i(gv: GraphVersion, path: str, ui: UIState, sig: Signature,
               use_volatile: bool = True) -> list[tuple[str, SigCompare]]:
    """관측(URL path, ui, signature) → 후보 상태 목록(점수 내림차순).
    url_template 일치 → ui_key 일치 → 각 후보 상태의 volatile_regions를 빼고 signature 비교.
    rev3: 런타임 관측기는 hover 항목을 안 내므로, 상태의 hover 항목을 뺀 키가 같아도 후보(hover 상태와 기본 상태가
    둘 다 후보가 되고 signature로 순위를 정한다)."""
    out = []
    uk = ui.key()
    for s in gv.state_list:
        if not url_matches(path, s.url_template) or uk not in (s.ui.key(), s.ui.key_without_hover()):
            continue
        out.append((s.state_id, compare_signatures(s.signature, sig, s.volatile_regions if use_volatile else ())))
    rank = {"same": 0, "uncertain": 1, "different": 2}
    return sorted(out, key=lambda t: (rank[t[1].verdict], -t[1].score))


def compare_versions(a: GraphVersion, b: GraphVersion) -> dict[str, Any]:
    """같은 사이트 두 버전의 재빌드 안정성(rebuild stability). 순수 함수, 파일 안 읽음.
    state/action ID Jaccard, 공통 행동 중 dst_state가 같은 비율, 종류별 추가/삭제 수."""
    sa, sb = set(a.states), set(b.states)
    aa, ab = set(a.actions), set(b.actions)
    shared = sorted(aa & ab)
    agree = sum(a.actions[x].dst_state == b.actions[x].dst_state for x in shared)

    def by_kind(ids: set, gv: GraphVersion) -> dict[str, int]:
        return dict(Counter(gv.actions[x].kind for x in ids))
    return {
        "state_jaccard": round(_jaccard(sa, sb), 4),
        "action_jaccard": round(_jaccard(aa, ab), 4),
        "shared_actions": len(shared),
        "dst_agreement": round(agree / len(shared), 4) if shared else None,
        "states": {"added": len(sb - sa), "removed": len(sa - sb)},
        "actions_added_by_kind": by_kind(ab - aa, b),
        "actions_removed_by_kind": by_kind(aa - ab, a),
    }


def entry_point_coverage(gv: GraphVersion, gold_paths: list[str]) -> float:
    """정답 기능 진입점(URL path) 중 지도의 어떤 상태 url_template과 맞는 비율."""
    if not gold_paths:
        return 0.0
    hit = sum(any(url_matches(p, s.url_template) for s in gv.state_list) for p in gold_paths)
    return hit / len(gold_paths)


def derive_edge_delete(gv: GraphVersion, out_root: Path, rate: float, seed: int, version_id: str) -> Path:
    """노이즈 파생 버전: 전이 엣지(in-place 제외)를 rate만큼 지운다. requires/label 참조도 같이 정리."""
    rng = random.Random(seed)
    cands = sorted(a.action_id for a in gv.action_list if not a.in_place)
    drop = set(rng.sample(cands, round(len(cands) * rate)))
    actions = [a.model_copy(update={"requires": [q for q in a.requires if q not in drop]})
               for a in gv.action_list if a.action_id not in drop]
    states = list(gv.state_list)
    vdir = out_root / version_id
    write_jsonl(vdir / "states.jsonl", states)
    write_jsonl(vdir / "actions.jsonl", actions)
    for ls, meta in gv.label_sets.items():
        write_json(vdir / "labels" / f"{ls}.meta.json", meta)
        write_jsonl(vdir / "labels" / f"{ls}.jsonl",
                    [l for l in gv.labels if l.label_set == ls and l.action_id not in drop])
    man = gv.manifest.model_copy(update={
        "version_id": version_id, "parent_id": gv.manifest.version_id, "created_at": utcnow(),
        "builder": BuilderInfo(method="noise-injected", seed=seed,
                               config={"transform": "edge_delete", "rate": rate, "dropped": sorted(drop)}),
        "build_cost": BuildCost(), "content_hash": content_hash(states, actions),
        "counts": Counts(states=len(states), actions=len(actions)),
        "notes": f"edge_delete rate={rate} seed={seed} from {gv.manifest.version_id}"})
    write_json(vdir / "manifest.json", man)
    return vdir


if __name__ == "__main__":
    import sys
    t0 = time.perf_counter()
    gv = load_version(sys.argv[1])
    G = to_networkx(gv)
    t1 = time.perf_counter()
    rep = validate(gv)
    print(f"loaded {gv.manifest.site}/{gv.manifest.version_id} in {(t1 - t0) * 1000:.1f} ms; "
          f"nodes={G.number_of_nodes()} edges={G.number_of_edges()}")
    print("errors:", rep.errors)
    print("warnings:", rep.warnings)
    print(json.dumps(rep.metrics, ensure_ascii=False, indent=1))
