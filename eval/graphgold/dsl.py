"""정답(gold) 그래프를 손으로 적는 작은 도구. 사이트마다 `eval/graphgold/specs/<site>.py`가 픽스처 코드를 읽고 적은 표를
이 도구로 펼쳐 `eval/graphgold/<site>.json`(axis-graphgold/1)을 쓴다. 지도/빌더 출력은 안 본다.

정답 상태(gold state) = 사람이 보기에 "같은 화면"인 묶음(logical page / bin). 규칙(docs/graph-accuracy.md §2):
  - 같은 서버 처리기(라우트)가 그리고 할 수 있는 일(링크/버튼/폼 칸 종류)이 같으면 같은 상태. 데이터만 다르면(주문 1001 vs 1002,
    검색 결과 1쪽 vs 2쪽) 같은 상태(Yandrapally Nd2 = 같음).
  - 할 수 있는 일이 다르면(다른 폼, 다른 버튼 묶음) 다른 상태(Nd3 / distinct).
  - 제자리 UI(열린 대화상자/메뉴, 펼친 메뉴, 고른 탭)는 따로 상태(스키마 ui_key와 같은 기준). 제자리 UI 두 개를 동시에 연 조합은
    범위 밖(COMBO): 정답에 안 넣고, 지도의 조합 상태는 채점에서 뺀다.

정답 전이(gold transition) = (출발 정답 상태, role, 이름 정규식) → 도착 정답 상태 | OFFSITE | COMBO.
  - collection=True: 같은 모양 항목 여러 개(주문 행, 상품 카드) 중 하나. 지도의 슬롯 행동(이름 없음)도 이것과 맞춘다.
  - irreversible=True: 서버 상태를 바꾸는 것(POST, 로그아웃 GET 등). 도착은 실제로 일어나는 일(대개 같은 화면).
  - newtab=True: 새 탭으로 열림(target=_blank). 도착은 열리는 화면.

펼침 규칙(expand):
  - layout L의 공통 전이는 그 layout을 쓰는 모든 상태(제자리 상태 포함)에 붙는다. 같은 (role, 이름)을 상태가 직접 적으면 그게 이김.
  - 제자리 상태 I(base P)는 P의 본문 전이를 물려받는다(hide에 적은 이름 빼고). 물려받은 전이가 P의 다른 제자리 상태로 가면
    COMBO가 된다(I에서 또 열면 두 개가 열린 조합). P로 가는 전이는 그대로.
  - chrome_inplace(layout, ...): 공통 머리말의 메뉴(예: Account 메뉴)를 그 layout의 모든 기본 상태 P마다 'P+키' 제자리 상태로 만든다
    (tier='chrome'). 제자리 상태 위에서 열면 COMBO.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

OFFSITE, COMBO = "@offsite", "@combo"
FORMAT = "axis-graphgold/1"
KINDS = ("click", "submit", "hover")


def _ui(ui: dict | None) -> dict:
    ui = ui or {}
    bad = set(ui) - {"overlays", "expanded", "selected"}
    if bad:
        raise ValueError(f"ui keys {bad}")
    return {k: sorted(ui.get(k, [])) for k in ("overlays", "expanded", "selected")}


class Gold:
    def __init__(self, site: str, fixture: str, version: str, notes: str = "", out_of_scope: list[str] | None = None):
        self.site, self.fixture, self.version, self.notes = site, fixture, version, notes
        self.out_of_scope = out_of_scope or []
        self.states: dict[str, dict] = {}
        self.own: dict[str, list[dict]] = {}          # 상태가 직접 적은 전이
        self.layouts: dict[str, list[dict]] = {}
        self.chrome: dict[str, list[dict]] = {}

    # ── 상태 ──
    def page(self, sid: str, url: str, examples: list[str], *, ui: dict | None = None, layout: str | None = None,
             entry: bool = False, title: str = "", src: str = "", tier: str = "core"):
        """URL로 열리는 화면. url = 경로(+쿼리) 정규식(전체 일치), examples = 실제 URL 몇 개(첫 번째로 연다)."""
        assert sid not in self.states, sid
        re.compile(url)
        for e in examples:
            if not re.fullmatch(url, e):
                raise ValueError(f"{sid}: example {e} !~ {url}")
        self.states[sid] = {"id": sid, "url": url, "examples": list(examples), "ui": _ui(ui), "layout": layout,
                            "entry": entry, "base": None, "hide": [], "title": title, "src": src, "tier": tier}
        self.own.setdefault(sid, [])
        return sid

    def inplace(self, sid: str, base: str, ui: dict, *, hide: list[str] = (), title: str = "", src: str = "",
                tier: str = "core", layout: str | None = "inherit"):
        """base 화면 위에서 대화상자/메뉴/탭이 바뀐 화면. ui는 그 화면의 ui 전체(base의 고른 탭 포함)."""
        assert sid not in self.states, sid
        b = self.states[base]
        self.states[sid] = {"id": sid, "url": b["url"], "examples": b["examples"], "ui": _ui(ui),
                            "layout": b["layout"] if layout == "inherit" else layout, "entry": False, "base": base,
                            "hide": list(hide), "title": title, "src": src, "tier": tier}
        self.own.setdefault(sid, [])
        return sid

    # ── 전이 ──
    @staticmethod
    def _t(role, name, dst, kind="click", irreversible=False, collection=False, newtab=False, region=None, note="",
           src_ref="", nav=None):
        """nav = 새 문서를 여는가(링크/제출). 기본: role link/menuitem 이거나 kind submit이면 True. 제자리 행동(탭, 대화상자,
        아무 변화 없는 버튼, fetch POST 버튼)은 False. 펼칠 때 제자리 상태 위에서 nav=False 전이는 그 제자리 UI를 그대로 둔다."""
        assert kind in KINDS, kind
        re.compile(name)
        if nav is None:
            nav = role in ("link", "menuitem") or kind == "submit"
        return {"role": role, "name": name, "dst": dst, "kind": kind, "irreversible": irreversible,
                "collection": collection, "newtab": newtab, "region": region, "nav": nav, "note": note,
                "src_ref": src_ref}

    def t(self, src: str | list[str], role: str, name: str, dst: str, **kw):
        for s in [src] if isinstance(src, str) else src:
            self.own[s].append(self._t(role, name, dst, **kw))

    def layout(self, name: str, transitions: list[dict]):
        """transitions = [Gold.L(role, name, dst, ...), ...]"""
        self.layouts[name] = transitions

    L = _t

    def chrome_inplace(self, layout: str, key: str, ui_add: dict, trigger: tuple[str, str], items: list[dict],
                       close: tuple[str, str] | None = None, src: str = ""):
        """layout 공통 머리말의 제자리 메뉴. trigger=(role, 이름 정규식). close=(role, 이름)이면 닫는 전이(→ 기본 상태)."""
        self.chrome.setdefault(layout, []).append({"key": key, "ui_add": _ui(ui_add), "trigger": trigger,
                                                   "items": items, "close": close, "src": src})

    # ── 펼치기 ──
    def expand(self) -> dict:
        states = {k: dict(v) for k, v in self.states.items()}
        trans: dict[str, list[dict]] = {}
        inplace_of: dict[str, set] = {}
        for s in self.states.values():
            if s["base"]:
                inplace_of.setdefault(s["base"], set()).add(s["id"])

        def merge(*lists):
            out, seen = [], set()
            for lst in lists:
                for t in lst:
                    k = (t["role"], t["name"], t.get("region"))
                    if k not in seen:
                        seen.add(k)
                        out.append(dict(t))
            return out

        for sid, s in self.states.items():
            own = [dict(t, origin="own") for t in self.own[sid]]
            inherited = []
            if s["base"]:
                sibs = inplace_of.get(s["base"], set())
                for t in self.own[s["base"]]:
                    if any(re.fullmatch(t["name"], h) for h in s["hide"]):
                        continue
                    d = t["dst"]
                    if not t["nav"] and d == s["base"]:
                        d = sid                       # 제자리 행동이 base에서 self-loop면 여기서도 self-loop
                    elif d in sibs and d != sid:
                        d = COMBO
                    inherited.append(dict(t, dst=d, origin=f"inherit:{s['base']}"))
            lay = [dict(t, origin=f"layout:{s['layout']}") for t in self.layouts.get(s["layout"], [])] if s["layout"] else []
            trans[sid] = merge(own, inherited, lay)

        # 공통 메뉴 제자리 상태
        for lay, menus in self.chrome.items():
            for m in menus:
                for sid, s in list(self.states.items()):
                    if s["layout"] != lay:
                        continue
                    tr = self._t("button", m["trigger"][1], COMBO) | {"role": m["trigger"][0], "origin": f"chrome:{m['key']}"}
                    if s["base"]:
                        trans[sid] = merge([tr], trans[sid])
                        continue
                    nid = f"{sid}+{m['key']}"
                    ui = {k: sorted(set(s["ui"][k]) | set(m["ui_add"][k])) for k in s["ui"]}
                    states[nid] = {**s, "id": nid, "ui": ui, "base": sid, "hide": [], "tier": "chrome", "entry": False,
                                   "title": s["title"] + f" + {m['key']}", "src": m["src"]}
                    trans[sid] = merge([dict(tr, dst=nid)], trans[sid])
                    items = [dict(t, origin=f"chrome:{m['key']}") for t in m["items"]]
                    closing = []
                    if m["close"]:
                        closing = [self._t(m["close"][0], m["close"][1], sid) | {"origin": f"chrome:{m['key']}"}]
                    sibs = inplace_of.get(sid, set())
                    rest = []
                    for t in trans[sid]:
                        if t["role"] == tr["role"] and t["name"] == tr["name"]:
                            continue
                        d = t["dst"]
                        if not t["nav"]:              # 메뉴는 바깥 클릭으로 안 닫힘(닫히는 사이트는 스펙에서 따로 적음)
                            d = nid if d == sid else COMBO if d in sibs else d
                        rest.append(dict(t, dst=d))
                    trans[nid] = merge(closing, items, rest)

        out_t = []
        for sid in sorted(trans):
            for i, t in enumerate(trans[sid]):
                if t["dst"] not in states and t["dst"] not in (OFFSITE, COMBO):
                    raise ValueError(f"{sid}: dst {t['dst']} unknown ({t['role']} {t['name']})")
                out_t.append({"tid": f"{sid}#{i}", "src": sid, **{k: t[k] for k in (
                    "role", "name", "dst", "kind", "irreversible", "collection", "newtab", "region", "nav", "origin",
                    "note", "src_ref")}})
        return {"states": [states[k] for k in sorted(states)], "transitions": out_t}

    def to_json(self, root: Path) -> dict:
        fx = root / self.fixture
        body = self.expand()
        entry = [s["id"] for s in body["states"] if s["entry"]]
        assert len(entry) == 1, entry
        return {"format": FORMAT, "gold_version": self.version, "site": self.site, "fixture": self.fixture,
                "fixture_sha1": hashlib.sha1(fx.read_bytes()).hexdigest()[:12], "notes": self.notes,
                "out_of_scope": self.out_of_scope,
                "counts": {"states": len(body["states"]), "transitions": len(body["transitions"]),
                           "core_states": sum(s["tier"] == "core" for s in body["states"])},
                **body}


def write(gold: dict, path: Path):
    path.write_text(json.dumps(gold, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
