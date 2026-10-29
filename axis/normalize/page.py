"""
AXIS 페이지 단위 정규화 (v0.2)

raw AX tree 1장 → 정제 트리, 요소(Element) 목록, 특징 집합, UI 상태 정보, LLM용 텍스트.
사이트 전체를 봐야 결정되는 것(별칭 병합, 공통 요소, 템플릿)은 site.py가 맡는다.

v0.1(legacy/normalize_axtree.py)과 달라진 점
  - URL을 시그니처에서 뺐다. URL은 페이지 식별 키로만 쓰고, 화면 비교는 AX 구조만으로 한다.
  - 특징을 두 종류로 나눴다.
      struct : 상태 동일성 판정용 (이름 포함, 숫자 마스킹, 컬렉션은 템플릿만)
      tmpl   : 템플릿(페이지 유형) 판정용 (링크·제목 이름은 지우고, 버튼·입력창 등 기능 요소 이름만 남김)
      roles  : 이름을 모두 지운 역할 구조 (같은 URL 패턴 안에서 품절·옵션 유무 같은 변형을 묶을 때)
  - 요소마다 다시 찾을 수 있는 안정 키(key)와 Playwright locator를 붙인다.
    ref(e1…)·backendDOMNodeId는 로드할 때마다 바뀌므로 키로 쓰지 않는다.
  - 요소마다 interaction 종류와 펼침 가능 여부(expandable)를 붙인다.
"""
from __future__ import annotations

import hashlib
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

sys.setrecursionlimit(20000)

CONFIG = {
    "repeat_min": 3,      # 같은 모양 형제가 이만큼 이상이면 컬렉션
    "long_name": 40,      # 이보다 긴 이름은 콘텐츠로 보고 <TEXT>
    "text_max": 80,       # 선형화 텍스트에서 StaticText 최대 길이
}

# ───────────────────────── 역할 분류 ─────────────────────────
INTERACTIVE = {
    "button", "link", "textbox", "searchbox", "combobox", "checkbox", "radio",
    "switch", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "option",
    "slider", "spinbutton", "treeitem", "textField", "TextField", "ToggleButton",
    "PopUpButton", "DisclosureTriangle", "SearchBox", "ComboBoxMenuButton",
    "ComboBoxSelect", "ListBoxOption", "MenuListOption", "DateTime", "InputTime",
    "Date", "ColorWell",
}
LEAF_INTERACTIVE = INTERACTIVE - {"combobox", "treeitem", "ComboBoxSelect"}
LANDMARK = {"banner", "navigation", "main", "complementary", "contentinfo", "search",
            "form", "region", "dialog", "alertdialog"}
STRUCTURAL = {
    "list", "listitem", "table", "row", "rowgroup", "cell", "gridcell",
    "columnheader", "rowheader", "grid", "treegrid", "tablist", "tabpanel",
    "menu", "menubar", "listbox", "tree", "toolbar", "article", "feed",
    "radiogroup", "heading", "alert", "status", "log", "timer", "progressbar",
    "meter", "LayoutTable", "DescriptionList",
}
KEEP = LANDMARK | STRUCTURAL | {"RootWebArea", "Iframe", "StaticText", "image", "img"}
DROP = {"InlineTextBox", "LineBreak", "ListMarker"}
COLLECTION = {"list", "feed", "table", "grid", "treegrid", "rowgroup", "listbox", "tree"}
NAV_CONTEXT = {"navigation", "banner", "contentinfo", "menubar", "menu", "tablist", "toolbar"}
STATE_PROPS = {"expanded", "selected", "checked", "pressed", "disabled", "modal",
               "invalid", "busy", "current"}
OVERLAY = {"dialog", "alertdialog", "menu", "listbox"}
SELECTION_PROPS = ("current", "selected", "checked", "pressed")
NAME_IN_STRUCT = INTERACTIVE | LANDMARK | {"heading", "tabpanel", "group", "radiogroup", "clickable"}

# 템플릿 특징에서 이름을 남길 역할: 그 이름이 곧 "이 화면에서 할 수 있는 기능"인 것
# (링크·제목·목록 항목의 이름은 인스턴스마다 달라지는 콘텐츠라 지운다)
FUNCTIONAL = (INTERACTIVE | {"clickable"}) - {"link", "option", "ListBoxOption", "MenuListOption", "treeitem"}

# interaction 종류
INTERACTION = {
    "link": "navigate",
    "button": "click", "clickable": "click", "PopUpButton": "click", "DisclosureTriangle": "click",
    "menuitem": "click", "treeitem": "click", "tab": "click",
    "textbox": "type", "searchbox": "type", "textField": "type", "TextField": "type", "SearchBox": "type",
    "combobox": "select", "ComboBoxMenuButton": "select", "ComboBoxSelect": "select",
    "option": "select", "ListBoxOption": "select", "MenuListOption": "select",
    "checkbox": "toggle", "radio": "toggle", "switch": "toggle", "ToggleButton": "toggle",
    "menuitemcheckbox": "toggle", "menuitemradio": "toggle",
    "slider": "set_value", "spinbutton": "set_value", "DateTime": "set_value",
    "InputTime": "set_value", "Date": "set_value", "ColorWell": "set_value",
}
# Chromium 내부 역할 → ARIA 역할 (Playwright getByRole에 쓸 수 있게)
ARIA_ROLE = {
    "PopUpButton": "button", "ToggleButton": "button", "DisclosureTriangle": "button",
    "SearchBox": "searchbox", "textField": "textbox", "TextField": "textbox",
    "ComboBoxMenuButton": "combobox", "ComboBoxSelect": "combobox",
    "ListBoxOption": "option", "MenuListOption": "option",
    # Chromium 156에서 실제로 키에 섞여 나온 내부 role (spike/observer report §10)
    "Date": "textbox", "DateTime": "textbox", "InputTime": "textbox", "ColorWell": "button",
}

# ───────────────────────── 텍스트 ─────────────────────────
_ws = re.compile(r"\s+")
_num = re.compile(r"\d+(?:[.,:/\-]\d+)*")


def norm_ws(s) -> str:
    return _ws.sub(" ", unicodedata.normalize("NFKC", str(s or ""))).strip()


def mask_text(s: str) -> str:
    """숫자·날짜·시각·카운트를 #로 ('My Cart (3)' → 'My Cart (#)')."""
    return _num.sub("#", norm_ws(s))


def short_hash(s: str, n: int = 12) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:n]


# ───────────────────────── 노드 ─────────────────────────
@dataclass
class N:
    role: str
    name: str = ""
    states: dict = field(default_factory=dict)
    focusable: bool = False
    expandable: bool = False      # expanded 속성이 있거나 hasPopup → 펼치는 요소
    url: str = ""
    value: str = ""
    bid: int | None = None
    frame: str | None = None
    kids: list = field(default_factory=list)
    ref: str = ""
    opaque: bool = False          # 다른 출처 iframe
    item: bool = False            # 컬렉션 항목의 루트

    @property
    def interactive(self) -> bool:
        return self.role in INTERACTIVE or self.role == "clickable"


def _prop_val(p):
    v = p.get("value", {})
    return v.get("value") if isinstance(v, dict) else v


# ───────────────────────── 1. build + clean ─────────────────────────
def build_tree(raw: dict) -> N:
    frames = [f for f in raw.get("frames", []) if f.get("nodes")]
    if not frames:
        raise ValueError("노드가 있는 프레임이 없습니다")
    page_host = urlsplit(raw.get("finalUrl") or raw.get("url", "")).netloc
    by_frame, frame_url = {}, {}
    for f in frames:
        frame_url[f["frameId"]] = f.get("url", "")
        nodes = {n["nodeId"]: n for n in f["nodes"]}
        root = next((n for n in f["nodes"] if "parentId" not in n), f["nodes"][0])
        by_frame[f["frameId"]] = (nodes, root["nodeId"])
    used = set()

    def build_frame(fid):
        used.add(fid)
        nodes, rid = by_frame[fid]
        return build(nodes, rid, fid)

    def build(nodes, nid, fid) -> list[N]:
        n = nodes.get(nid)
        if n is None:
            return []
        kids = []
        for c in n.get("childIds", []):
            kids += build(nodes, c, fid)
        role = n.get("role", {}).get("value", "")
        cf = n.get("childFrameId")
        opaque = False
        if role == "Iframe" and cf in by_frame and cf not in used:
            kids += build_frame(cf)
            fh = urlsplit(frame_url.get(cf, "")).netloc
            opaque = bool(fh) and fh != page_host
        if n.get("ignored"):
            return kids                       # ignored는 버리고 자식만 끌어올림
        if role in DROP:
            return []
        props = {p["name"]: _prop_val(p) for p in n.get("properties", [])}
        if n.get("ariaCurrent"):
            props["current"] = n["ariaCurrent"]
        states = {k: v for k in STATE_PROPS
                  if (v := props.get(k)) not in (None, False, "false", "")}
        hp = props.get("hasPopup")
        return [N(
            role=role,
            name=norm_ws(n.get("name", {}).get("value", "")),
            states=states,
            focusable=bool(props.get("focusable")),
            expandable="expanded" in props or (hp not in (None, False, "false", "")),
            url=props.get("url") or "",
            value=norm_ws(n.get("value", {}).get("value", "")) if n.get("value") else "",
            bid=n.get("backendDOMNodeId"),
            frame=fid,
            kids=kids,
            opaque=opaque,
        )]

    out = build_frame(frames[0]["frameId"])
    root = out[0] if len(out) == 1 and out[0].role == "RootWebArea" else N("RootWebArea", kids=out)
    for fid in by_frame:                      # 연결 정보가 없는 프레임은 루트 끝에
        if fid not in used:
            fh = urlsplit(frame_url.get(fid, "")).netloc
            root.kids.append(N("Iframe", kids=build_frame(fid), frame=fid,
                               opaque=bool(fh) and fh != page_host))
    return root


# ───────────────────────── 2. collapse ─────────────────────────
def collapse(n: N) -> list[N]:
    kids = []
    for k in n.kids:
        kids += collapse(k)
    if n.role == "StaticText":
        return [n] if n.name else []
    if n.role in ("image", "img"):
        return [n] if n.name else []
    if n.role in LEAF_INTERACTIVE:
        n.kids = [k for k in kids if k.interactive]
        return [n]
    if n.focusable and n.name and n.role in ("generic", "none", "group") \
            and not any(k.interactive for k in kids):
        n.role, n.kids = "clickable", []      # div[tabindex] 류 → 인터랙티브로 승격
        return [n]
    keep = n.role in KEEP or n.interactive or (n.role == "group" and n.name)
    if not keep:
        return kids
    n.kids = _tidy_text(kids, n.name)
    if n.role in STRUCTURAL - {"heading", "alert", "status"} and not n.kids and not n.name:
        return []
    if n.role == "heading":
        n.kids = [k for k in n.kids if k.role != "StaticText"]
        if not n.name:
            return n.kids
    if n.role == "Iframe" and not n.kids:
        return []
    return [n]


def _tidy_text(kids, parent_name):
    merged = []
    for k in kids:
        if k.role == "StaticText" and merged and merged[-1].role == "StaticText":
            merged[-1].name = norm_ws(merged[-1].name + " " + k.name)
        else:
            merged.append(k)
    sib = {k.name for k in merged if k.interactive and k.name}
    return [k for k in merged
            if not (k.role == "StaticText" and (k.name == parent_name or k.name in sib))]


# ───────────────────────── 3. 컬렉션 표시 ─────────────────────────
def shape(n: N) -> str:
    """이름을 뺀 구조 모양."""
    st = ",".join(sorted(n.states)) if n.states else ""
    inner = ",".join(shape(k) for k in n.kids if k.role != "StaticText")
    has_text = any(k.role == "StaticText" for k in n.kids)
    return f"{n.role}{'{'+st+'}' if st else ''}{'T' if has_text else ''}{'('+inner+')' if inner else ''}"


def mark_collections(n: N, nav: bool = False):
    """반복 항목(상품 목록, 메일 목록…)의 루트에 item=True. 내비게이션 맥락의 반복은 고정 UI라 제외."""
    nav = nav or n.role in NAV_CONTEXT
    kids = [k for k in n.kids if k.role != "StaticText"]
    shapes = [shape(k) for k in kids]
    counts = {}
    for s in shapes:
        counts[s] = counts.get(s, 0) + 1
    all_items = n.role in COLLECTION and not nav
    for k, s in zip(kids, shapes):
        if (all_items or (not nav and counts[s] >= CONFIG["repeat_min"])) and s != "clickable":
            k.item = True
        mark_collections(k, nav)


# ───────────────────────── 4. 특징·UI 상태 ─────────────────────────
def _ctx_token(n: N) -> str:
    return f"{n.role}:{mask_text(n.name)}" if n.name else n.role


def _struct_name(n: N) -> str:
    if n.role not in NAME_IN_STRUCT:
        return ""
    s = mask_text(n.name)
    if n.role in ("textbox", "searchbox", "combobox"):
        return s
    return "<TEXT>" if len(s) > CONFIG["long_name"] else s


def _tmpl_name(n: N) -> str:
    if n.role not in FUNCTIONAL and n.role not in LANDMARK:
        return ""
    s = mask_text(n.name)
    return "" if len(s) > CONFIG["long_name"] else s


def _states_str(n: N) -> str:
    return "{" + ",".join(f"{k}={n.states[k]}" for k in sorted(n.states)) + "}" if n.states else ""


def features(root: N) -> dict:
    """struct·tmpl 특징 집합과 UI 상태(오버레이·상태 속성·선택 위치)."""
    struct, tmpl, roles = set(), set(), set()
    state_keys, overlays, selection = {}, set(), set()

    def walk(n: N, ctx: str, rctx: str):
        if n.role == "StaticText":
            return
        if n.role in LANDMARK:
            ctx = f"{ctx}>{_ctx_token(n)}"
            rctx = f"{rctx}>{n.role}"
        if n.item:
            s = shape(n)
            struct.add(f"{ctx}/ITEM[{s}]")
            tmpl.add(f"{ctx}/ITEM[{s}]")
            roles.add(f"{rctx}/ITEM[{s}]")
            return                            # 항목 내부는 개수·이름·순서 무시
        if n.role != "RootWebArea":
            sn = _struct_name(n)
            struct.add(f"{ctx}/{n.role}:{sn}{_states_str(n)}")
            tmpl.add(f"{ctx}/{n.role}:{_tmpl_name(n)}")
            roles.add(f"{rctx}/{n.role}")
            if n.states:
                state_keys[f"{ctx}/{n.role}:{sn}"] = _states_str(n)
            if n.role in OVERLAY or n.states.get("modal"):
                overlays.add(f"{n.role}:{sn}")
            if any(n.states.get(k) not in (None, False, "false") for k in SELECTION_PROPS):
                selection.add(f"{ctx}/{n.role}:{sn}")
        if n.role == "Iframe" and n.opaque:
            return
        for k in n.kids:
            walk(k, ctx, rctx)

    walk(root, "page", "page")
    return {"struct": sorted(struct), "tmpl": sorted(tmpl), "roles": sorted(roles),
            "ui": {"overlays": sorted(overlays), "state_keys": state_keys,
                   "selection": sorted(selection)}}


# ───────────────────────── 5. 요소 ─────────────────────────
def elements(root: N) -> list[dict]:
    """인터랙티브 요소 목록. key = 랜드마크 경로 + 역할 + (숫자 마스킹한) 이름 + 같은 조합 내 순번.
    같은 페이지를 다시 로드해도, 숫자(장바구니 개수 등)가 바뀌어도 같은 key가 나온다."""
    out, seen, i = [], {}, 0

    def walk(n: N, ctx: str, within: list, in_coll: bool):
        nonlocal i
        if n.role in LANDMARK:
            ctx = f"{ctx}>{_ctx_token(n)}"
            within = within + [{"role": n.role, **({"name": n.name} if n.name else {})}]
        in_coll = in_coll or n.item
        if n.interactive:
            i += 1
            n.ref = f"e{i}"
            # key는 ARIA role로 만든다 (Chromium 내부 role이 키에 섞이면 관측기 key_src·스키마 element_key와 어긋남)
            aria = ARIA_ROLE.get(n.role, n.role)
            base = f"{ctx}|{aria}|{mask_text(n.name)}"
            nth = seen.get(base, 0)
            seen[base] = nth + 1
            interaction = INTERACTION.get(n.role, "click")
            if n.expandable and interaction == "click":
                interaction = "expand"
            out.append({
                "key": short_hash(f"{base}|{nth}"),
                "ref": n.ref,
                "role": n.role,
                "name": n.name,
                "interaction": interaction,
                "states": n.states,
                "context": ctx,
                "in_collection": in_coll,
                "locator": {"role": None if aria == "clickable" else aria,
                            "name": n.name, "within": within, "nth": nth},
                **({"href": n.url} if n.url else {}),
                **({"value": n.value} if n.value else {}),
                "backendDOMNodeId": n.bid,     # 이 스냅샷에서만 유효 (하이라이트용)
                "frameId": n.frame,
            })
        for k in n.kids:
            walk(k, ctx, within, in_coll)

    walk(root, "page", [], False)
    return out


# ───────────────────────── 6. 출력 ─────────────────────────
def to_dict(n: N) -> dict:
    d = {"role": n.role}
    if n.name: d["name"] = n.name
    if n.ref: d["ref"] = n.ref
    if n.states: d["states"] = n.states
    if n.value: d["value"] = n.value
    if n.item: d["item"] = True
    if n.kids: d["children"] = [to_dict(k) for k in n.kids]
    return d


def linearize(n: N, depth: int = 0) -> str:
    """LLM 입력용 들여쓰기 텍스트 (내용 그대로, 마스킹 없음)."""
    lines = []
    if n.role == "StaticText":
        t = n.name if len(n.name) <= CONFIG["text_max"] else n.name[:CONFIG["text_max"]] + "…"
        lines.append("  " * depth + f"\"{t}\"")
    elif n.role != "RootWebArea":
        ref = f"[{n.ref}] " if n.ref else ""
        name = f" \"{n.name}\"" if n.name else ""
        st = (" " + " ".join(k if v is True else f"{k}={v}" for k, v in n.states.items())) if n.states else ""
        val = f" value=\"{n.value}\"" if n.value else ""
        lines.append("  " * depth + f"{ref}{n.role}{name}{st}{val}")
    d = depth + (0 if n.role == "RootWebArea" else 1)
    for k in n.kids:
        lines.append(linearize(k, d))
    return "\n".join(l for l in lines if l)


def _count(n: N) -> int:
    return 1 + sum(_count(k) for k in n.kids)


def normalize_page(raw: dict) -> dict:
    root = build_tree(raw)
    c = collapse(root)
    root = c[0] if len(c) == 1 and c[0].role == "RootWebArea" else N("RootWebArea", kids=c)
    mark_collections(root)
    els = elements(root)
    f = features(root)
    return {
        "url": raw.get("url", ""),
        "final_url": raw.get("finalUrl") or raw.get("url", ""),
        "canonical": raw.get("canonical") or "",
        "title": raw.get("title", ""),
        "stats": {"raw_nodes": raw.get("nodeCount"), "kept_nodes": _count(root), "elements": len(els)},
        "struct": f["struct"],
        "tmpl": f["tmpl"],
        "roles": f["roles"],
        "ui": f["ui"],
        "content_hash": short_hash("\n".join(f["struct"]), 16),
        "elements": els,
        "text": linearize(root),
        "tree": to_dict(root),
    }
