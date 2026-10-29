"""클릭 BFS (Adaptive BFS + 멀티그래프).

- 상태(Node) 키 = (url_template, ui_key). 이미 있는 상태로 가는 엣지도 전부 저장한다(트리 아님).
- 요소 정체성(ident) = frame + key_src + 상태 플래그 + href 템플릿. 한 번 누른 정체성은 다른 상태에서 다시 안 누르고
  관측 결과를 복사한 추론 행동(observed_n=0)으로 남긴다(WebNavigator 부모-자식 차이와 같은 효과; 공통 메뉴 링크 규칙).
  단 in-place 결과(모달/메뉴/탭)는 상태마다 다르므로 복사하지 않고 dst=null(not_executed_budget)로 둔다.
- 같은 구조 형제 3개 이상(같은 role+마스킹 이름, 또는 같은 href 템플릿의 링크) → 최대 2개만 눌러 보고 collection_item 행동 하나.
- 불안정 요소(N회 로드 기준)는 영역 슬롯 하나로 접거나 버린다(stability.py).
- 상태 도달: URL로 바로 열 수 있으면 goto, 아니면 부모에서 클릭 재생(관측기 resolve). 도착은 키로 확인.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ..crawl.urls import normalize, page_key
from . import forms as F
from . import risk as R
from ._paths import models, obs_stability
from .snapshot import Snap, flags, loc_json, locator_of, slot_locator
from .stability import StabInfo, ekey, inherit, measure
from .templates import Templater, origin_of, path_query

M = models
CLICK_ROLES = {"link", "button", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "treeitem", None}
Key = tuple  # (url_template, ui_key)


@dataclass
class Config:
    depth: int = 2
    max_states: int = 150
    max_clicks: int = 400
    loads: int = 3
    stability_threshold: float = 0.8
    delay_ms: int = 300
    quiet_ms: int = 500
    max_wait_ms: int = 8000
    max_wall_s: float = 1800
    max_page_loads: int = 1000
    explore_search: bool = False


@dataclass
class Node:
    key: Key
    url: str
    snap: Snap
    stab: StabInfo
    depth: int
    order: int
    entry: bool = False
    url_reachable: bool = False
    via: tuple | None = None          # (부모 키, locator dict, pick) - URL로 못 열 때 재생
    sample_urls: list = field(default_factory=list)
    observed_n: int = 1


@dataclass
class Edge:
    src: Key
    kind: str
    locator: "M.Locator"
    slot: "M.ParamSlot | None"
    dst: Key | None
    reason: str | None
    risk: "M.Risk"
    observed_n: int
    region: str | None
    stability: "M.Stability | None"
    requires: list = field(default_factory=list)     # Edge 인덱스
    dst_consistency: float | None = None


@dataclass
class Outcome:
    kind: str                # nav | inplace | noop | null
    dst: Key | None
    reason: str | None
    risk: "M.Risk"


@dataclass
class Cand:
    kind: str                # el | group | slot
    els: list
    ident: str
    slot_name: str | None = None
    seen: int | None = None  # 슬롯/묶음의 stability.seen


@dataclass
class ClickResult:
    kind: str
    dst: Key | None = None
    reason: str | None = None
    nonget: list = field(default_factory=list)
    dialogs: list = field(default_factory=list)
    refused: str = ""        # 누르기 직전 검사에서 거절한 근거
    note: str = ""


def _slug(s: str) -> str:
    return re.sub(r"[^\w]+", "_", M.mask_text(s).lower()).strip("_#")[:30]


def _group_css(css_list: list[str]) -> str | None:
    """묶음 멤버의 css에서 서로 다른 칸의 :nth-of-type(n)만 지운 공통 css (슬롯 바인딩용)."""
    parts = [c.split(" > ") for c in css_list if c]
    if not parts or len({len(p) for p in parts}) != 1:
        return css_list[0] if css_list else None
    out = []
    for col in zip(*parts):
        out.append(col[0] if len(set(col)) == 1 else re.sub(r":nth-of-type\(\d+\)", "", col[0]))
    return " > ".join(out)


class Explorer:
    def __init__(self, br, cfg: Config, rules: R.RiskRules, robots, start_url: str, log=print):
        self.br, self.cfg, self.rules, self.robots, self.log = br, cfg, rules, robots, log
        self.origin = origin_of(start_url)
        self.tm = Templater(self.origin)
        self.nodes: dict[Key, Node] = {}
        self.edges: list[Edge] = []
        self.outcomes: dict[str, Outcome] = {}
        self.risky_names: set[str] = set()
        self.c = Counter()               # 지표 카운터
        self.cap_hits: set[str] = set()
        self.warnings: list[str] = []
        self.at: Key | None = None
        self.t0 = time.monotonic()

    # ───────── 공통 ─────────
    def warn(self, msg: str):
        self.warnings.append(msg)
        self.log("  ! " + msg)

    def out_of_budget(self) -> str | None:
        if self.c["clicks"] >= self.cfg.max_clicks:
            return "max_clicks"
        if time.monotonic() - self.t0 > self.cfg.max_wall_s:
            return "max_wall_s"
        # 클릭 하나의 최악 비용 = 클릭 이동 1 + 새 상태 로드 max(1, loads-1) + 복귀 1. 클릭도 페이지 로드로 센다(보수적)
        if self.br.page_loads + self.c["clicks"] + max(1, self.cfg.loads - 1) + 2 > self.cfg.max_page_loads:
            return "max_page_loads"
        return None

    async def pause(self):
        if self.cfg.delay_ms:
            await asyncio.sleep(self.cfg.delay_ms / 1000)

    async def goto(self, url: str) -> int | None:
        await self.pause()
        return await self.br.goto(url, self.cfg.quiet_ms, self.cfg.max_wait_ms)

    async def snapshot(self) -> Snap:
        obs, extras = await self.br.observe()
        url = self.br.page.url
        return Snap(url=url, obs=obs, extras=extras, template=self.tm.template(url))

    def curkey(self, node: Node) -> Key:
        """노드의 지금 템플릿 기준 키 (형제 URL을 더 보면 템플릿이 일반화될 수 있음: /products/a → /products/*)."""
        return (self.tm.template(node.url), node.key[1])

    def find(self, key: Key) -> Node | None:
        return self.nodes.get(key) or next((n for n in self.nodes.values() if self.curkey(n) == key), None)

    def href_info(self, el: dict, page_url: str) -> tuple[str, str]:
        """(href 종류, 템플릿): ('', '') 없음 / ('anchor', '#') 같은 페이지 / ('off', 출처) / ('same', 템플릿)."""
        h = el.get("href")
        if not h or not h.startswith(("http://", "https://")):
            return "", ""
        if origin_of(h) != self.origin:
            return "off", origin_of(h)
        if "#" in h and normalize(h) == normalize(page_url):
            return "anchor", "#"
        return "same", self.tm.template(h, add=False)    # 알려진 URL 집합에는 구체 요소의 href만 넣는다(candidates)

    def stab_of(self, node: Node, el: dict) -> "M.Stability":
        return M.Stability(loads=node.stab.loads, seen=min(node.stab.loads, node.stab.seen.get(ekey(el), node.stab.loads)))

    def add_edge(self, node: Node, kind: str, loc, slot, dst, reason, risk, observed_n, el, stab, **kw) -> int:
        self.edges.append(Edge(node.key, kind, loc, slot, dst, None if dst is not None else reason, risk, observed_n,
                               el.get("region"), stab, **kw))
        return len(self.edges) - 1

    # ───────── 상태 등록 / 도달 ─────────
    async def arrive(self, snap: Snap, parent: Node | None, via: tuple | None, entry: bool = False) -> Key | None:
        """지금 페이지(snap)를 상태로. 새 상태면 N회 로드로 안정성 측정 + URL 도달 가능 여부 확인."""
        key = snap.key
        n = self.find(key)
        if n is not None:
            n.observed_n += 1
            pq = path_query(snap.url)
            if pq not in n.sample_urls and len(n.sample_urls) < 5:
                n.sample_urls.append(pq)
            cmp = obs_stability.compare_sig(n.snap.obs["signature"], snap.obs["signature"], n.stab.volatile)
            if cmp["verdict"] == "different":
                self.c["variant_conflicts"] += 1
                self.warn(f"W_VARIANT_CONFLICT {key} differs from first observation "
                          f"(jaccard {cmp['score']}, parts {cmp['differing_parts'][:3]}); v0 keeps variant=''")
            # 같은 상태의 다른 인스턴스(다른 주문, login vs register처럼 합쳐진 화면)면 요소가 다를 수 있다 → 대표 URL로 다시 감
            self.at = n.key if normalize(snap.url) == normalize(n.url) else None
            return n.key
        if len(self.nodes) >= self.cfg.max_states:
            self.cap_hits.add("max_states")
            return None
        snaps = [snap.obs]
        reachable = entry
        need = max(1, self.cfg.loads - 1)
        for i in range(need):
            await self.goto(snap.url)
            s2 = await self.snapshot()
            if s2.key != key:
                break
            reachable = True
            if len(snaps) < self.cfg.loads:
                snaps.append(s2.obs)
        thr = self.cfg.stability_threshold
        stab = measure(snaps, thr) if reachable or parent is None else inherit(snap.obs, parent.stab, thr)
        node = Node(key, snap.url, snap, stab, 0 if parent is None else parent.depth + 1, len(self.nodes), entry,
                    reachable, via, [path_query(snap.url)])
        self.nodes[key] = node
        self.at = key if reachable else None
        if stab.volatile:
            self.c["volatile_regions"] += len(stab.volatile)
        self.log(f"  + state #{node.order} d{node.depth} {key[0]} [{key[1]}] reachable={reachable} "
                 f"loads={len(snaps)} volatile={stab.volatile}")
        return key

    async def reach(self, node: Node, guard: int = 0) -> bool:
        if self.at == node.key:
            return True
        if guard > 8:
            return False
        if node.url_reachable:
            await self.goto(node.url)
            s = await self.snapshot()
            if s.key == self.curkey(node):
                self.at = node.key
                return True
            self.warn(f"W_REACH_MISMATCH goto {path_query(node.url)} gave {s.key}, expected {self.curkey(node)}")
            return False
        if not node.via or not await self.reach(self.nodes[node.via[0]], guard + 1):
            return False
        h, r = await self.br.handle(node.via[1], node.via[2])
        if h is None or self.refuse(r.get("el")):
            self.warn(f"W_REPLAY_MISS {node.key}: locator not resolved or resolved to a refused element")
            return False
        await self.pause()
        try:
            await h.click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            self.warn(f"W_REPLAY_CLICK {node.key}: {type(e).__name__}")
            return False
        await self.br.settle(self.cfg.quiet_ms, self.cfg.max_wait_ms)
        s = await self.snapshot()
        self.at = None
        if s.key != self.curkey(node):
            self.warn(f"W_REPLAY_MISMATCH replay gave {s.key}, expected {self.curkey(node)}")
            return False
        self.at = node.key
        return True

    def refuse(self, el: dict | None) -> tuple[str, str] | None:
        """누르기 직전 검사(실제로 해석된 요소 기준): (사유, 근거) 또는 None. 위험 패턴 / 다른 출처 / robots."""
        if not el:
            return None
        hit = self.rules.match(el.get("name"), el.get("href"))
        if hit:
            return "not_executed_risky", hit
        h = el.get("href") or ""
        if h.startswith(("http://", "https://")) and origin_of(h) != self.origin:
            return "off_site", f"resolved element links off-site ({origin_of(h)})"
        if h and not self.robots.allowed(h):
            return "not_executed_budget", "robots.txt disallow"
        return None

    # ───────── 실행 ─────────
    async def run(self, start_url: str) -> None:
        status = await self.goto(start_url)
        if origin_of(self.br.page.url) != self.origin:      # http→https, apex→www 같은 시작 리다이렉트
            self.warn(f"W_START_REDIRECT {self.origin} -> {origin_of(self.br.page.url)}; using the final origin")
            self.origin = self.tm.origin = origin_of(self.br.page.url)
        self.br.origin = self.origin                        # 이제부터 다른 출처 문서 이동은 브라우저에서 막음
        snap = await self.snapshot()
        if status and status >= 400:
            raise RuntimeError(f"start URL returned HTTP {status}")
        if not snap.integrity_ok:
            raise RuntimeError("observer integrity check failed on start page")
        k = await self.arrive(snap, None, None, entry=True)
        q = deque([k])
        while q:
            node = self.nodes[q.popleft()]
            before = set(self.nodes)
            await self.expand(node, node.depth < self.cfg.depth)
            q.extend(k for k in self.nodes if k not in before)
            self.log(f"[bfs] done {node.key[0]} [{node.key[1]}] states={len(self.nodes)} edges={len(self.edges)} "
                     f"clicks={self.c['clicks']} loads={self.br.page_loads}")

    def candidates(self, node: Node) -> list[Cand]:
        snap, st = node.snap, node.stab
        els = [e for e in snap.elements if F.usable(e) and e.get("role") in CLICK_ROLES and not snap.extra(e)["submit"]]
        concrete, slots = [], {}
        for e in els:     # 템플릿 계산에 쓰는 URL 집합에는 안정(구체) 요소의 href만 (피드 무작위 링크가 템플릿을 흔들지 않게)
            if e.get("href") and st.decision.get(ekey(e), "concrete") == "concrete":
                self.tm.add(e["href"])
        # 다른 출처 링크는 묶지 않는다(묶음/슬롯은 눌러 보므로). 구체 요소면 off_site 행동으로, 불안정하면 버림
        offsite = {id(e) for e in els if self.href_info(e, snap.url)[0] == "off"}
        # volatile 슬롯 멤버와 href 템플릿이 같은 "우연히 안정" 요소(N회 로드에 매번 나온 피드 항목)도 슬롯으로 접는다
        slot_tmpls = {(st.slot_region(e.get("region")), e.get("role"), self.href_info(e, snap.url)[1]) for e in els
                      if st.decision.get(ekey(e)) == "collapse" and e.get("href")}
        for e in els:
            d = st.decision.get(ekey(e), "concrete")
            sr = st.slot_region(e.get("region"))
            if d == "concrete" and sr in st.volatile and e.get("href") and \
                    (sr, e.get("role"), self.href_info(e, snap.url)[1]) in slot_tmpls:
                d = "collapse"
                self.c["feed_like_collapsed"] += 1
            if d == "concrete":
                concrete.append(e)
            elif d == "collapse":
                if sr and id(e) not in offsite:
                    slots.setdefault(sr, []).append(e)
            else:
                self.c["dropped_unstable"] += 1
        out: list[Cand] = []
        taken: set[str] = set()

        def name_for(base: str) -> str:
            base = base.strip("_") or "item"
            n, i = base, 2
            while n in taken:
                n, i = f"{base}_{i}", i + 1
            taken.add(n)
            return n
        for reg, members in slots.items():
            nm = name_for(_slug(reg.split(">")[-1].split(":", 1)[-1]) + "_item")
            out.append(Cand("slot", members, f"slot|{reg}|{members[0].get('role')}|{nm}", nm, st.slot_seen.get(reg)))
        # 같은 구조 형제 3개 이상 묶기
        by_name, by_href = {}, {}
        for e in concrete:
            if id(e) not in offsite:
                by_name.setdefault((e["ctx"], e.get("role"), e["name_masked"]), []).append(e)
        grouped = set()
        for (ctx, role, nm), members in by_name.items():
            if len(members) >= 3:
                kind, tmpl = self.href_info(members[0], snap.url)
                stem = [x for x in tmpl.split("?")[0].split("/") if x and x != "*"] if kind == "same" else []
                slot = name_for((_slug(nm) or (_slug(stem[-1]) if stem else "")) + "_item")
                out.append(Cand("group", members, f"group|{ctx}|{role}|{nm}", slot,
                                max(st.seen.get(ekey(m), st.loads) for m in members)))
                grouped |= {id(m) for m in members}
        for e in concrete:
            kind, tmpl = self.href_info(e, snap.url)
            if id(e) not in grouped and kind == "same" and "*" in tmpl:
                by_href.setdefault((e["ctx"], e.get("role"), tmpl), []).append(e)
        for (ctx, role, tmpl), members in by_href.items():
            if len(members) >= 3:
                stem = [s for s in tmpl.split("?")[0].split("/") if s and s != "*"]
                slot = name_for((_slug(stem[-1]) if stem else "page") + "_item")
                out.append(Cand("group", members, f"group|{ctx}|{role}|href:{tmpl}", slot,
                                max(st.seen.get(ekey(m), st.loads) for m in members)))
                grouped |= {id(m) for m in members}
        for e in concrete:
            if id(e) not in grouped:
                kind, tmpl = self.href_info(e, snap.url)
                out.append(Cand("el", [e], f"el|{ekey(e)}|{flags(e)}|{kind}:{tmpl}"))
        out.sort(key=lambda c: c.els[0]["i"])
        return out

    def cand_locator(self, c: Cand) -> "M.Locator":
        if c.kind == "el":
            return locator_of(c.els[0])
        loc = slot_locator(c.els[0])
        loc.css = _group_css([e.get("css") or "" for e in c.els])
        return loc

    async def expand(self, node: Node, click_ok: bool) -> None:
        """후보 하나가 Playwright 예외를 내도 빌드 전체를 멈추지 않는다(그 후보의 행동만 빠지고 경고)."""
        for c in self.candidates(node):
            try:
                await self.handle(node, c, click_ok)
            except Exception as e:  # noqa: BLE001
                self.c["candidate_errors"] += 1
                self.at = None
                self.warn(f"W_CANDIDATE_ERROR {node.key[0]} {c.ident[:60]}: {type(e).__name__}: {str(e)[:100]}")
        try:
            await self.do_forms(node, click_ok)
        except Exception as e:  # noqa: BLE001
            self.c["candidate_errors"] += 1
            self.at = None
            self.warn(f"W_FORM_ERROR {node.key[0]}: {type(e).__name__}: {str(e)[:100]}")

    async def handle(self, node: Node, c: Cand, click_ok: bool) -> None:
        el = c.els[0]
        loc = self.cand_locator(c)
        slot = (M.ParamSlot(name=c.slot_name, source="collection_item", value_kind="item", required=True)
                if c.kind != "el" else None)
        stab = (self.stab_of(node, el) if c.kind == "el"
                else M.Stability(loads=node.stab.loads, seen=min(node.stab.loads, c.seen or node.stab.loads)))
        add = lambda dst, reason, risk, n, **kw: self.add_edge(node, "click", loc, slot, dst, reason, risk, n, el, stab, **kw)  # noqa: E731
        hit = next((h for h in (self.rules.match(e.get("name"), e.get("href")) for e in c.els) if h), None)
        role_name = f"{el.get('role')}|{el['name_masked']}"
        if hit or role_name in self.risky_names:
            self.c["skipped_risky"] += 1
            r = R.risky(hit) if hit else R.M.Risk(irreversible="yes", reason="같은 role+이름 요소가 non-GET 요청을 보냈음",
                                                    evidence=[R.ev("network", f"same role+name as an element that fired non-GET ({role_name})")])
            add(None, "not_executed_risky", r, 0)
            return
        hkind, _ = self.href_info(el, node.snap.url)
        if hkind == "off" and c.kind == "el":
            add(None, "off_site", M.Risk(irreversible="no", reason="다른 사이트 링크 (따라가지 않음)",
                                         evidence=[R.ev("label_regex", R.NO_MATCH), R.ev("observed", f"off-site href {origin_of(el['href'])}")]), 0)
            self.c["off_site_links"] += 1
            return
        if c.ident in self.outcomes:
            oc = self.outcomes[c.ident]
            self.c["inferred"] += 1
            if oc.kind == "nav" and hkind == "same":
                add(oc.dst, None, oc.risk, 0)
            elif oc.kind == "nav":      # href 없는 이동 버튼(JS "다음" 등): 상태마다 갈 곳이 다를 수 있어 복사 안 함
                self.c["nav_nohref_not_repeated"] += 1
                add(None, "not_executed_budget", oc.risk, 0)
            elif oc.kind == "noop":
                add(node.key, None, oc.risk, 0)
            elif oc.kind == "inplace":
                self.c["inplace_not_repeated"] += 1
                add(None, "not_executed_budget", oc.risk, 0)
            else:
                add(None, oc.reason, oc.risk, 0)
            return
        unk = R.unknown("실행 안 함 (예산/깊이)", R.ev("label_regex", R.NO_MATCH))
        if not click_ok:
            self.c["frontier_unexecuted"] += 1
            add(None, "not_executed_budget", unk, 0)
            return
        cap = self.out_of_budget()
        if cap:
            self.cap_hits.add(cap)
            add(None, "not_executed_budget", unk, 0)
            return
        if hkind == "same" and not self.robots.allowed(el["href"]):
            self.c["robots_skipped"] += 1
            add(None, "not_executed_budget", R.unknown("robots.txt가 막음", R.ev("observed", "robots.txt disallow")), 0)
            return
        results = []
        for k in range(1 if c.kind == "el" else min(2, len(c.els))):
            if not await self.reach(node):
                self.warn(f"W_CANNOT_RESTORE {node.key}; skipping {c.ident[:80]}")
                break
            results.append(await self.click(node, loc_json(loc), k, hkind != "anchor" and hkind != ""))
            if results[-1].nonget or results[-1].dialogs or results[-1].refused:
                self.risky_names.add(role_name)
                break
        if not results:
            add(None, "error", unk, 0)
            return
        first = results[0]
        if first.refused:
            self.c["refused_at_click"] += 1
            rk = R.risky(first.refused) if first.reason == "not_executed_risky" else R.unknown(first.refused, R.ev("observed", first.refused))
        elif first.nonget:
            rk = R.from_network(first.nonget, R.NO_MATCH)
        elif first.dialogs:
            rk = M.Risk(irreversible="yes", reason="누르면 확인 창이 뜸 (빌더가 취소함)",
                        evidence=[R.ev("confirm_dialog", f"{d[0]}: {d[1]}") for d in first.dialogs[:2]] + [R.ev("label_regex", R.NO_MATCH)])
        elif first.reason in ("error", "timeout", "nondeterministic"):
            rk = R.unknown(f"클릭 실패 ({first.reason}) {first.note}".strip(), R.ev("label_regex", R.NO_MATCH))
        else:
            rk = R.safe_observed(first.note or "no non-GET request", R.NO_MATCH)
        same = sum((r.dst, r.reason) == (first.dst, first.reason) for r in results)
        add(first.dst, first.reason, rk, len(results), dst_consistency=round(same / len(results), 4) if len(results) > 1 else None)
        self.outcomes[c.ident] = Outcome(first.kind, first.dst, first.reason, rk)

    async def click(self, node: Node, loc: dict, pick: int, real_href: bool, prefill: list | None = None) -> ClickResult:
        """현재 페이지(node 상태)에서 loc 요소를 누르고 결과를 분류한다. prefill = [(locator dict, 텍스트)] 먼저 입력."""
        t = self.br.t
        t.reset()
        url_before = self.br.page.url
        for floc, text in prefill or []:
            fh, _ = await self.br.handle(floc)
            if fh is None:
                return ClickResult("null", reason="nondeterministic", note="input not resolved")
            await fh.fill(text)
        h, r = await self.br.handle(loc, pick)
        if h is None:
            self.at = node.key
            return ClickResult("null", reason="nondeterministic", note=f"locator not resolved ({r.get('candidates')} candidates)")
        no = self.refuse(r.get("el"))
        if no:
            self.at = node.key
            return ClickResult("null", reason=no[0], refused=no[1], note=no[1])
        self.c["clicks"] += 1
        await self.pause()
        self.at = None
        try:
            await h.click(timeout=5000)
        except Exception as e:  # noqa: BLE001
            return ClickResult("null", reason="timeout" if "Timeout" in type(e).__name__ else "error", note=type(e).__name__)
        await self.br.settle(self.cfg.quiet_ms, self.cfg.max_wait_ms)
        await self.br.close_strays()
        if t.dialogs:
            self.c["dialogs_dismissed"] += len(t.dialogs)
            if any(d[0] in ("confirm", "prompt", "beforeunload") for d in t.dialogs):
                # 확인 창을 dismiss했으니 그 행동의 효과는 실행 안 됨. 확인 창 = 비가역 신호로 본다
                return ClickResult("null", reason="not_executed_risky", dialogs=list(t.dialogs),
                                   note=f"{t.dialogs[0][0]} dialog dismissed")
        if t.nonget:
            self.c["nonget_blocked"] += len(t.nonget)
            return ClickResult("null", reason="not_executed_risky", nonget=list(t.nonget),
                               note=f"{t.nonget[0][0]} {urlparse(t.nonget[0][1]).path}")
        if t.offsite_nav:
            self.c["offsite_nav_blocked"] += 1
            return ClickResult("null", reason="off_site", note=f"navigation to {origin_of(t.offsite_nav[0])} blocked")
        if t.websockets:
            self.c["websockets_blocked"] += len(t.websockets)
        if t.popups:
            self.c["popups_closed"] += len(t.popups)
            return ClickResult("null", reason="off_site", note=f"opened new tab {path_query(t.popups[0]) if origin_of(t.popups[0]) == self.origin else origin_of(t.popups[0])} (closed)")
        url = self.br.page.url
        if origin_of(url) != self.origin:
            return ClickResult("null", reason="off_site", note=f"navigated off-site to {origin_of(url)}")
        if t.main_status and t.main_status >= 400:
            return ClickResult("null", reason="error", note=f"HTTP {t.main_status}")
        snap = await self.snapshot()
        if not snap.integrity_ok:
            return ClickResult("null", reason="error", note="observer integrity not ok")
        moved = page_key(url) != page_key(url_before)
        note = "GET only" if not t.dialogs else f"dialog dismissed: {t.dialogs[0][0]}"
        if snap.key == self.curkey(node):
            self.at = node.key if not moved else None      # 같은 상태의 다른 인스턴스로 이동했으면 복귀 필요
            if not moved and not real_href:
                self.c["self_loops"] += 1
                return ClickResult("noop", node.key, note=note + "; no observable change (self-loop)")
            return ClickResult("nav", node.key, note=note)
        kind = "inplace" if (not moved and snap.key[0] == self.curkey(node)[0]) else "nav"
        via = (node.key, loc, pick) if kind == "inplace" else None
        dst = await self.arrive(snap, node, via)
        if dst is None:
            return ClickResult("null", reason="not_executed_budget", note="max_states reached")
        return ClickResult(kind, dst, note=note)

    # ───────── 폼 ─────────
    async def do_forms(self, node: Node, click_ok: bool) -> None:
        keep = lambda e: node.stab.decision.get(ekey(e), "concrete") == "concrete"  # noqa: E731
        taken: set[str] = set()
        for p in F.plans(node.snap, keep):
            field_idx = []
            for f in p.fields:
                kind, slot = F.field_action(f, taken)
                rk = M.Risk(irreversible="no", reason="입력/선택만 함 (값은 저장 안 함)",
                            evidence=[R.ev("label_regex", f"kind={kind}: field input only")])
                field_idx.append(self.add_edge(node, kind, locator_of(f), slot, node.key, None, rk, 0, f, self.stab_of(node, f)))
                self.c[f"form_{kind}"] += 1
            if p.submit is None:
                continue
            sub = p.submit
            loc = locator_of(sub)
            path = urlparse(p.action).path if p.action else ""
            add = lambda dst, reason, risk, n: self.add_edge(node, "submit", loc, None, dst, reason, risk, n, sub,  # noqa: E731
                                                             self.stab_of(node, sub), requires=field_idx)
            hit = self.rules.match(sub.get("name"))
            qf = p.query_field
            if self.cfg.explore_search and p.method == "get" and p.search and qf is not None and not hit:
                ident = f"submit|{ekey(sub)}|{path}"
                if ident in self.outcomes:
                    oc = self.outcomes[ident]
                    self.c["inferred"] += 1
                    if oc.kind in ("nav", "noop"):
                        add(oc.dst if oc.kind == "nav" else node.key, None, oc.risk, 0)
                    else:   # in-place 결과(결과 오버레이 등)나 실패: 복사 안 함 / 사유 복사
                        add(None, oc.reason or "not_executed_budget", oc.risk, 0)
                    continue
                cap = self.out_of_budget()
                if not click_ok or cap or not await self.reach(node):
                    if cap:
                        self.cap_hits.add(cap)
                    add(None, "not_executed_budget", R.unknown("GET 검색 폼, 실행 안 함 (예산/깊이)", R.ev("observed", f"form method=GET action={path}")), 0)
                    continue
                res = await self.click(node, loc_json(loc), 0, False, prefill=[(loc_json(locator_of(qf)), F.SEARCH_FIXTURE)])
                qi = next(i for i, f in zip(field_idx, p.fields) if f is qf)
                self.edges[qi].observed_n = 1
                if res.nonget:
                    rk = R.from_network(res.nonget, R.NO_MATCH)
                else:
                    rk = M.Risk(irreversible="no", reason="GET 검색 폼 (검색어 'test'로 실행해 봄)",
                                evidence=[R.ev("observed", f"form method=GET action={path}"), R.ev("network", res.note or "GET only")])
                add(res.dst, res.reason, rk, 1)
                self.outcomes[ident] = Outcome(res.kind, res.dst, res.reason, rk)
                self.c["search_submits"] += 1
                continue
            if p.method != "get" or hit:
                self.c["skipped_risky"] += 1
                evs = [R.ev("observed", f"form method={p.method.upper()} action={path} (not submitted)")]
                if hit:
                    evs.append(R.ev("label_regex", hit))
                add(None, "not_executed_risky", M.Risk(irreversible="yes" if hit else "unknown",
                                                       reason="non-GET 폼 제출은 빌더가 실행하지 않음" if not hit else "파괴/비가역 패턴", evidence=evs), 0)
            else:
                self.c["get_forms_not_filled"] += 1
                add(None, "not_executed_budget", R.unknown("GET 폼이지만 v0는 검색 폼만 채움",
                                                            R.ev("observed", f"form method=GET action={path}")), 0)
