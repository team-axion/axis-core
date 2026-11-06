#!/usr/bin/env python3
"""axis-graph/1 지도(버전 디렉터리) → 슬라이드용 그림(SVG + PNG) + 뷰어용 graph.json.

    python tools/viz_map.py all                                  # 프리셋 전부 → docs/figures/ (한 번에 재현)
    python tools/viz_map.py one <버전 디렉터리> --site NAME [--out DIR] [--query Q] [--log F --log-key K]
    python tools/viz_map.py check <svg> [...]                    # 글자 겹침 검사만 다시

그림 (사이트마다 docs/figures/<site>/):
  overview   A. 상태 = 노드, (출발, 도착) 쌍마다 행동을 묶은 선 하나, 도착 모름은 사유별 점선 상자
  state_card B. 한 상태의 행동 목록 카드 (role, 이름, 종류, 위험, 도착)
  trace      C. 빌더가 상태를 발견한 순서 (빌드 로그가 있으면 로그, 없으면 states.jsonl 순서)
  route      D. 목표 문장 → 서버 plan 로직(axis/serve/store.py) 경로를 overview 위에 번호로
  graph.json E. docs/figures/viewer.html 이 읽는 내보내기 (좌표 포함)
그리고 before_after (옛 Page→Element 모델 vs State/Action 멀티그래프, govuk).

레이아웃은 직접 계산한다(Graphviz 안 씀): networkx로 entry에서 BFS 깊이 → 깊이별 열.
글자 폭은 Chromium canvas로 재고, 겹침 검사와 PNG도 같은 Chromium에서 한다. 규칙 설명은 docs/viz.md.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import networkx as nx  # noqa: E402

from axis.build._paths import models as M  # noqa: E402
from axis.label.heuristic import short_title  # noqa: E402

W, H = 1920, 1080
FONT = "'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic','Nanum Gothic',sans-serif"
MIN_FONT = 14
C = dict(blue="#1D5FD6", blue_soft="#EAF1FD", blue_mid="#8FB0EA", red="#D1302A", red_soft="#FCECEB",
         grey="#8A94A6", grey_line="#AEB6C2", grey_soft="#F1F3F6", ink="#1F2937", muted="#5B6474",
         bg="#FFFFFF", border="#CBD2DC", panel="#F6F7F9")
REASONS = ["off_site", "not_executed_risky", "not_executed_budget", "timeout", "nondeterministic", "error",
           "inferred_inplace", "click_failed", "new_tab", "post_navigation", "robots", "auth_boundary"]
REASON_KO = {"off_site": "외부 사이트로 나감", "not_executed_risky": "위험해서 안 누름",
             "not_executed_budget": "예산·깊이 제한으로 안 누름", "timeout": "시간 초과",
             "nondeterministic": "누를 때마다 결과 다름", "error": "오류",
             "inferred_inplace": "다른 화면에서 연 메뉴/창(복사 안 함)", "click_failed": "누르기 실패",
             "new_tab": "새 탭으로 열림", "post_navigation": "POST 이동이라 막음", "robots": "robots.txt 금지",
             "auth_boundary": "로그인/SSO 경계(안 따라감)"}
KIND_ORDER = ["click", "type", "select", "submit", "navigate", "hover"]
CALIB = Path("/Users/neuron.bot/gradproject/midterm/research/calibration")

# ───────────────────────── Chromium: 글자 폭, 렌더, 겹침 검사 ─────────────────────────

_MEASURE_JS = """() => {
  const c = document.createElement('canvas').getContext('2d');
  window.__w = (t, f) => { c.font = f; return c.measureText(t).width; };
}"""

_CHECK_JS = """() => {
  const ts = [...document.querySelectorAll('svg text')];
  const R = ts.map(t => { const b = t.getBoundingClientRect();
    return {x0: b.left, y0: b.top, x1: b.right, y1: b.bottom, s: t.textContent,
            f: parseFloat(getComputedStyle(t).fontSize), box: t.getAttribute('data-box')}; });
  const svg = document.querySelector('svg').getBoundingClientRect();
  const over = [];
  for (let i = 0; i < R.length; i++) for (let j = i + 1; j < R.length; j++) {
    const a = R[i], b = R[j];
    const w = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0), h = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0);
    if (w > 1 && h > 1) over.push([a.s, b.s, Math.round(w), Math.round(h)]);
  }
  const oob = R.filter(r => r.x0 < svg.left - 1 || r.y0 < svg.top - 1 || r.x1 > svg.right + 1 || r.y1 > svg.bottom + 1)
               .map(r => r.s);
  const overflow = [];
  for (const r of R) { if (!r.box) continue; const el = document.getElementById(r.box); if (!el) continue;
    const b = el.getBoundingClientRect();
    if (r.x0 < b.left - 1 || r.x1 > b.right + 1 || r.y0 < b.top - 1 || r.y1 > b.bottom + 1) overflow.push(r.s); }
  return {texts: R.length, overlaps: over.length, overlap_pairs: over.slice(0, 20), out_of_bounds: oob.length,
          oob: oob.slice(0, 10), overflow: overflow.length, overflow_texts: overflow.slice(0, 10),
          min_font: R.length ? Math.min(...R.map(r => r.f)) : null};
}"""


class Chromium:
    """한 번 띄워서 계속 쓴다. width/fit = 글자 폭(캐시), render = 겹침 검사 + PNG."""

    def __init__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch()
        self.mpage = self.browser.new_page()
        self.mpage.set_content("<html><body></body></html>")
        self.mpage.evaluate(_MEASURE_JS)
        self._cache: dict = {}

    def close(self):
        self.browser.close()
        self._pw.stop()

    @staticmethod
    def font(size: float, weight: int = 400) -> str:
        return f"{weight} {size}px {FONT}"

    def width(self, text: str, size: float, weight: int = 400) -> float:
        k = (text, size, weight)
        if k not in self._cache:
            self._cache[k] = self.mpage.evaluate("([t, f]) => __w(t, f)", [text, self.font(size, weight)])
        return self._cache[k]

    def fit(self, text: str, size: float, weight: int, maxw: float) -> str:
        """maxw 안에 들어가게 뒤를 자르고 …를 붙인다."""
        if self.width(text, size, weight) <= maxw:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.width(text[:mid].rstrip() + "…", size, weight) <= maxw:
                lo = mid
            else:
                hi = mid - 1
        return (text[:lo].rstrip() + "…") if lo else "…"

    def wrap(self, text: str, size: float, weight: int, maxw: float, max_lines: int = 3) -> list[str]:
        words, lines, cur = text.split(" "), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if self.width(t, size, weight) <= maxw or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[:max_lines - 1] + [" ".join(lines[max_lines - 1:])]
        return [self.fit(x, size, weight, maxw) for x in lines]

    def render(self, svg: str, w: int, h: int, png: Optional[Path] = None) -> dict:
        page = self.browser.new_page(viewport={"width": w, "height": h})
        page.set_content(f"<html><body style='margin:0;background:#fff'>{svg}</body></html>")
        page.evaluate("document.fonts.ready.then(() => true)")
        rep = page.evaluate(_CHECK_JS)
        if png is not None:
            page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": w, "height": h})
        page.close()
        return rep


# ───────────────────────── SVG 조각 ─────────────────────────

def f1(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


class Svg:
    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.parts: list[str] = []

    def add(self, s: str):
        self.parts.append(s)

    def text(self, x, y, s, size=16, weight=400, fill=C["ink"], anchor="start", box=None, extra=""):
        if size < MIN_FONT:
            raise ValueError(f"font {size} < {MIN_FONT}: {s!r}")
        b = f' data-box="{box}"' if box else ""
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        wt = f' font-weight="{weight}"' if weight != 400 else ""
        self.add(f'<text x="{f1(x)}" y="{f1(y)}" font-size="{size}"{wt} fill="{fill}"{a}{b}{extra}>{escape(s)}</text>')

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, dash=None, id=None, extra=""):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        i = f' id="{id}"' if id else ""
        self.add(f'<rect{i} x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{sw}"{d}{extra}/>')

    def circle(self, x, y, r, fill, stroke="none", sw=0, extra=""):
        self.add(f'<circle cx="{f1(x)}" cy="{f1(y)}" r="{f1(r)}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def line(self, x0, y0, x1, y1, stroke, sw=1.5, dash=None, marker=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(f'<line x1="{f1(x0)}" y1="{f1(y0)}" x2="{f1(x1)}" y2="{f1(y1)}" stroke="{stroke}" stroke-width="{sw}"{d}{m}/>')

    def render(self) -> str:
        defs = []
        for name, col in (("ar-blue", C["blue"]), ("ar-grey", C["grey_line"]), ("ar-red", C["red"]),
                          ("ar-ink", C["muted"])):
            defs.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="11" '
                        f'markerHeight="11" markerUnits="userSpaceOnUse" orient="auto">'
                        f'<path d="M0,0.5 L10,5 L0,9.5 z" fill="{col}"/></marker>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" font-family="{FONT}">\n<defs>{"".join(defs)}</defs>\n'
                f'<rect width="{self.w}" height="{self.h}" fill="{C["bg"]}"/>\n' + "\n".join(self.parts) + "\n</svg>\n")


class Placer:
    """선택 라벨 자리 잡기: 이미 놓인 상자와 겹치면 안 놓는다(라벨 솎기)."""

    def __init__(self):
        self.boxes: list[tuple] = []

    @staticmethod
    def hit(a, b, pad=2):
        return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad

    def free(self, b) -> bool:
        return not any(self.hit(b, o) for o in self.boxes)

    def add(self, b):
        self.boxes.append(b)

    def take(self, b) -> bool:
        if self.free(b):
            self.add(b)
            return True
        return False


def pill(svg: Svg, R: Chromium, x, cy, text, fg, bg, stroke=None, size=14, weight=600, dash=None, anchor="start"):
    """글자 pill. (x, cy)는 왼쪽(또는 오른쪽 anchor=end) 가운데. 상자 (x0,y0,x1,y1) 반환."""
    tw = R.width(text, size, weight)
    w, h = tw + 14, size + 8
    x0 = x if anchor == "start" else x - w
    svg.rect(x0, cy - h / 2, w, h, fill=bg, stroke=stroke or bg, sw=1.2, rx=h / 2, dash=dash)
    svg.text(x0 + 7, cy + size * 0.36, text, size=size, weight=weight, fill=fg)
    return (x0, cy - h / 2, x0 + w, cy + h / 2)


def cubic(p0, p1, p2, p3, t):
    u = 1 - t
    return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])


def rounded_poly(pts: list[tuple], r: float = 12) -> str:
    """꺾인 선을 모서리만 둥글게."""
    d = f"M{f1(pts[0][0])},{f1(pts[0][1])}"
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1, l2 = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
        rr = min(r, l1 / 2, l2 / 2)
        ax, ay = x1 - (x1 - x0) / (l1 or 1) * rr, y1 - (y1 - y0) / (l1 or 1) * rr
        bx, by = x1 + (x2 - x1) / (l2 or 1) * rr, y1 + (y2 - y1) / (l2 or 1) * rr
        d += f" L{f1(ax)},{f1(ay)} Q{f1(x1)},{f1(y1)} {f1(bx)},{f1(by)}"
    d += f" L{f1(pts[-1][0])},{f1(pts[-1][1])}"
    return d


# ───────────────────────── 분석: 지도 → 묶은 그래프 ─────────────────────────

@dataclass
class Edge:
    src: str
    dst: str
    n: int = 0
    n_obs: int = 0
    n_risk: int = 0
    names: list = field(default_factory=list)
    cls: str = ""          # fwd / back / same / long  (열 차이 기준)
    d: str = ""            # SVG path
    label_at: tuple = (0.0, 0.0)
    pts: tuple = ()        # 경로 하이라이트용 (cubic 4점) 또는 ()

    @property
    def style(self) -> str:
        return "risk" if self.n_risk else ("obs" if self.n_obs else "inf")


@dataclass
class MapInfo:
    gv: M.GraphVersion
    site: str
    entry: str
    order: list
    depth: dict
    label: dict
    n_act: Counter
    inplace: Counter
    unknown: dict
    risky: Counter
    edges: dict
    sinks: Counter
    sink_states: dict
    stats: dict
    metrics: dict


def ui_parts(s: M.State) -> list[str]:
    word = {"menu": "메뉴", "dialog": "대화상자", "alertdialog": "확인 창", "listbox": "목록", "tooltip": "툴팁"}
    out, seen = [], set()
    for kind, items in (("o", s.ui.overlays), ("e", s.ui.expanded), ("s", s.ui.selected)):
        for it in items:
            role, _, name = it.partition(":")
            name = M.norm_ws(name)
            if name and name in seen:
                continue
            seen.add(name)
            if kind == "o":
                out.append(f"{word.get(role, role)} {name}".strip() if name else f"{word.get(role, role)} 열림")
            elif kind == "e":
                out.append(f"펼침 {name or role}")
            else:
                out.append(f"탭 {name or role}")
    return out


def url_tail(t: str) -> str:
    """'/uim/login/login.do?acrValues=*' -> 'login.do' (라벨 구분용 짧은 꼬리)."""
    segs = [x for x in t.split("?")[0].split("/") if x and x != "*"]
    return segs[-1] if segs else t


def state_labels(gv: M.GraphVersion) -> dict[str, str]:
    """사람용 짧은 이름. 제목에서 사이트 꼬리를 떼고, 같은 제목이 여럿이면 대표(먼저 발견)와 다른 점을 붙인다."""
    base = {s.state_id: (short_title(s.title) or s.url_template) for s in gv.state_list}
    groups: dict[str, list[M.State]] = defaultdict(list)
    for s in gv.state_list:
        groups[base[s.state_id]].append(s)
    out = {}
    for b, ss in groups.items():
        if len(ss) == 1:
            out[ss[0].state_id] = b
            continue
        rep = ss[0]
        rep_ui = set(ui_parts(rep))
        for s in ss:
            if s is rep:
                out[s.state_id] = b
                continue
            extra = [url_tail(s.url_template)] if s.url_template != rep.url_template else []
            extra += [p for p in ui_parts(s) if p not in rep_ui]
            out[s.state_id] = b + (" · " + ", ".join(extra) if extra else "")
    seen: Counter = Counter()
    for sid in [s.state_id for s in gv.state_list]:
        seen[out[sid]] += 1
        if seen[out[sid]] > 1:
            out[sid] = f"{out[sid]} #{seen[out[sid]]}"
    return out


def analyze(gv: M.GraphVersion, site: str) -> MapInfo:
    entry = next(s.state_id for s in gv.state_list if s.entry)
    D = nx.DiGraph()
    D.add_nodes_from(gv.states)
    edges: dict[tuple, Edge] = {}
    n_act, inplace, risky = Counter(), Counter(), Counter()
    unknown: dict[str, Counter] = defaultdict(Counter)
    sinks, sink_states = Counter(), defaultdict(set)
    for a in gv.action_list:
        n_act[a.src_state] += 1
        if a.risk.irreversible == "yes":
            risky[a.src_state] += 1
        if a.dst_state is None:
            unknown[a.src_state][a.dst_unknown_reason] += 1
            sinks[a.dst_unknown_reason] += 1
            sink_states[a.dst_unknown_reason].add(a.src_state)
            continue
        if a.dst_state == a.src_state:
            inplace[a.src_state] += 1
            continue
        D.add_edge(a.src_state, a.dst_state)
        e = edges.setdefault((a.src_state, a.dst_state), Edge(a.src_state, a.dst_state))
        e.n += 1
        e.n_obs += a.observed_n > 0
        e.n_risk += a.risk.irreversible == "yes"
        nm = a.locator.name if a.locator and a.locator.name else (f"‹{a.param_slot.name}›" if a.param_slot else a.kind)
        e.names.append(nm)
    depth = dict(nx.single_source_shortest_path_length(D, entry))
    acts = gv.action_list
    kinds = Counter(a.kind for a in acts)
    unk = sum(a.dst_state is None for a in acts)
    off = sinks.get("off_site", 0)
    mp = gv.dir / "build_metrics.json"
    metrics = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    bc = gv.manifest.build_cost
    stats = {
        "states": len(gv.state_list), "actions": len(acts),
        "actions_by_kind": {k: kinds[k] for k in KIND_ORDER if kinds[k]},
        "unknown_dst": unk, "off_site": off,
        "unknown_dst_rate_excl_off_site": round((unk - off) / (len(acts) - off), 4) if len(acts) > off else 0.0,
        "reachable": len(depth), "inferred": sum(a.observed_n == 0 for a in acts),
        "in_place": sum(inplace.values()),
        "risk": dict(Counter(a.risk.irreversible for a in acts)),
        "wall_s": metrics.get("wall_s", bc.wall_s), "clicks": metrics.get("clicks", bc.clicks),
        "page_loads": metrics.get("page_loads", bc.page_loads), "llm_calls": bc.llm_calls,
        "aggregated_edges": len(edges), "builder": gv.manifest.builder.method,
        "build_metrics": mp.exists(),
    }
    return MapInfo(gv, site, entry, [s.state_id for s in gv.state_list], depth, state_labels(gv), n_act, inplace,
                   dict(unknown), risky, edges, sinks, dict(sink_states), stats, metrics)


def aggregate_independent(gv: M.GraphVersion) -> dict:
    """테스트용으로도 쓰는 정의 요약 (그림 코드와 별개로 다시 셈): 노드 수, (src,dst) 쌍 수, 위험 쌍, 사유."""
    pairs, risk_pairs = set(), set()
    for a in gv.action_list:
        if a.dst_state and a.dst_state != a.src_state:
            pairs.add((a.src_state, a.dst_state))
            if a.risk.irreversible == "yes":
                risk_pairs.add((a.src_state, a.dst_state))
    reasons = {a.dst_unknown_reason for a in gv.action_list if a.dst_state is None}
    return {"nodes": len(gv.state_list), "edges": len(pairs), "risk_edges": len(risk_pairs), "sinks": len(reasons)}


# ───────────────────────── 레이아웃 ─────────────────────────

CH = 62             # 카드 높이: 1줄 제목(18px), 2줄 url(14px) + pill
TITLE, SUB = 18, 14


@dataclass
class Node:
    sid: str
    x: float           # 원 중심 = 카드 왼쪽 변
    cy: float
    r: float
    cw: float
    col: int
    title: str = ""
    url: str = ""
    pills: list = field(default_factory=list)

    @property
    def top(self):
        return self.cy - CH / 2

    @property
    def right(self):
        return self.x + self.cw


@dataclass
class Layout:
    nodes: dict
    cols: list
    col_x: list
    col_right: list
    arc_space: list
    sinks: list            # (reason, x, y, w, h)
    area: tuple
    w: int
    h: int
    unreachable_col: Optional[int] = None


def node_pills(info: MapInfo, sid: str) -> list[tuple]:
    s = info.gv.states[sid]
    out = []
    if info.risky[sid]:
        out.append((f"! {info.risky[sid]}", "risk"))
    if info.inplace[sid]:
        out.append((f"↺ {info.inplace[sid]}", "inplace"))
    u = sum(info.unknown.get(sid, Counter()).values())
    if u:
        out.append((f"? {u}", "unknown"))
    if s.volatile_regions:
        out.append(("휘발", "volatile"))
    return out


def pills_width(R: Chromium, pills) -> float:
    return sum(R.width(t, 14, 600) + 14 for t, _ in pills) + 5 * max(0, len(pills) - 1)


def radius(R: Chromium, n: int, nmax: int) -> float:
    r = 13 + 13 * math.sqrt(n / max(1, nmax))
    return max(r, R.width(str(n), 14, 700) / 2 + 5)


def layout(info: MapInfo, R: Chromium, area=(40, 112, 1500, 1044), cap=270, sink_w=262) -> Layout:
    gv = info.gv
    maxd = max(info.depth.values()) if info.depth else 0
    cols = [[sid for sid in info.order if info.depth.get(sid) == d] for d in range(maxd + 1)]
    unreach = [sid for sid in info.order if sid not in info.depth]
    ucol = None
    if unreach:
        ucol = len(cols)
        cols.append(unreach)
    colof = {sid: c for c, ss in enumerate(cols) for sid in ss}
    # 열 안 순서: 앞 열 부모 위치의 평균(barycenter), 같으면 발견 순서
    for c in range(1, len(cols)):
        prev = {sid: i for i, sid in enumerate(cols[c - 1])}

        def bary(sid):
            ps = [prev[e.src] for e in info.edges.values() if e.dst == sid and e.src in prev]
            return sum(ps) / len(ps) if ps else 1e9
        cols[c].sort(key=lambda sid: (bary(sid), info.order.index(sid)))
    for e in info.edges.values():
        dc = colof[e.dst] - colof[e.src]
        e.cls = {1: "fwd", -1: "back", 0: "same"}.get(dc, "long")
    has_long = any(e.cls == "long" for e in info.edges.values())
    nmax = max(info.n_act.values()) if info.n_act else 1
    x0, y0, x1, y1 = area
    lane = 34 if has_long else 0
    tallest = max(len(c) for c in cols)
    need = tallest * CH + (tallest - 1) * 10 + 2 * lane
    fig_h = H
    if need > y1 - y0:                      # 그래도 안 들어가면 그림을 세로로 늘린다(글자는 안 줄임)
        fig_h = int(H + need - (y1 - y0))
        y1 = y0 + need

    def build(cap, gap):
        nodes = {}
        for c, ss in enumerate(cols):
            rs = {sid: radius(R, info.n_act[sid], nmax) for sid in ss}
            rmax = max(rs.values())
            contents = {}
            for sid in ss:
                pills = node_pills(info, sid)
                pw = pills_width(R, pills)
                title = R.fit(info.label[sid], TITLE, 700, cap)
                url = R.fit(gv.states[sid].url_template, SUB, 400, max(60, cap - (pw + 12 if pills else 0)))
                cw = max(R.width(title, TITLE, 700), R.width(url, SUB) + (pw + 12 if pills else 0))
                contents[sid] = (title, url, pills, cw)
            cw = rmax + 12 + max(v[3] for v in contents.values()) + 14
            for sid in ss:
                t, u, p, _ = contents[sid]
                nodes[sid] = Node(sid, 0, 0, rs[sid], cw, c, t, u, p)
        # 세로
        area_h = (y1 - y0) - 2 * lane
        for c, ss in enumerate(cols):
            n = len(ss)
            vg = min(30, (area_h - n * CH) / (n - 1)) if n > 1 else 0
            tot = n * CH + (n - 1) * vg
            top = y0 + lane + (area_h - tot) / 2
            for i, sid in enumerate(ss):
                nodes[sid].cy = top + i * (CH + vg) + CH / 2
        # 같은 열 안 이동은 열 오른쪽 '빗(comb)': 도착 상태마다 세로 버스 하나 → 그 폭
        arc = [0.0] * len(cols)
        for c in range(len(cols)):
            k = len({e.dst for e in info.edges.values() if e.cls == "same" and colof[e.src] == c})
            arc[c] = BUS0 + BUS_GAP * k + 6 if k else 0.0
        xs, rights = [], []
        x = x0
        for c, ss in enumerate(cols):
            rmax = max(nodes[s].r for s in ss)
            cx = x + rmax
            for s in ss:
                nodes[s].x = cx
            xs.append(cx)
            rights.append(cx + nodes[ss[0]].cw)
            x = rights[-1] + arc[c] + gap
        end = rights[-1] + arc[-1]
        return nodes, xs, rights, arc, end

    sinks_n = len(info.sinks)
    for cap_try, gap in [(cap + 90, 170), (cap + 60, 160), (cap + 30, 150), (cap, 140), (cap - 30, 120),
                         (cap - 60, 110), (180, 90)]:
        nodes, xs, rights, arc, end = build(cap_try, gap)
        if end + (60 + sink_w if sinks_n else 0) <= x1:
            break
    # 도착 모름 상자(사유별 하나)
    sinks = []
    if sinks_n:
        sh, sg = 60, 14
        rs = [r for r in REASONS if info.sinks.get(r)] + sorted(r for r in info.sinks if r not in REASONS)
        if end + 70 + sink_w <= x1:          # 오른쪽 세로 줄
            sx = end + 70
            tot = len(rs) * sh + (len(rs) - 1) * sg
            sy = y0 + lane + ((y1 - y0 - 2 * lane) - tot) / 2 + 18
            for i, r in enumerate(rs):
                sinks.append((r, sx, sy + i * (sh + sg), sink_w, sh))
        else:                                # 자리가 없으면 그래프 아래 가로 줄 (필요하면 그림을 세로로 늘림)
            bottom = max(n.top + CH for n in nodes.values()) + lane + 50
            if bottom + sh > y1:
                fig_h += int(bottom + sh - y1)
                y1 = bottom + sh
            for i, r in enumerate(rs):
                sinks.append((r, x0 + i * (sink_w + sg), y1 - sh, sink_w, sh))
    L = Layout(nodes, cols, xs, rights, arc, sinks, (x0, y0, x1, y1), W, fig_h, ucol)
    route_edges(info, L, colof, lane)
    return L


BUS0, BUS_GAP = 18, 10


def route_edges(info: MapInfo, L: Layout, colof: dict, lane: float):
    """선 모양. fwd/back = 이웃 열 곡선(back은 9px 아래로 평행), same = 열 오른쪽 호, long = 위/아래 통로(도착지별로 묶음)."""
    N = L.nodes
    tops = min(n.top for n in N.values())
    bots = max(n.top + CH for n in N.values())
    lane_ids: dict = {}
    mid_y = (tops + bots) / 2
    bus_x: dict = {}
    for c, ss in enumerate(L.cols):     # 같은 열 버스 순서 = 도착 상태의 세로 순서
        dsts = [sid for sid in ss if any(e.cls == "same" and e.dst == sid for e in info.edges.values())]
        for i, sid in enumerate(dsts):
            bus_x[sid] = L.col_right[c] + BUS0 + BUS_GAP * i
    for (s, d), e in sorted(info.edges.items(), key=lambda kv: (info.order.index(kv[0][0]), info.order.index(kv[0][1]))):
        a, b = N[s], N[d]
        if e.cls == "fwd":
            p0 = (a.right, a.cy)
            p3 = (b.x - b.r, b.cy)
            dx = p3[0] - p0[0]
            p1, p2 = (p0[0] + dx * 0.5, p0[1]), (p3[0] - dx * 0.5, p3[1])
            e.pts = (p0, p1, p2, p3)
            e.label_at = cubic(p0, p1, p2, p3, 0.74)
        elif e.cls == "back":
            off = 9
            p0 = (a.x - math.sqrt(max(a.r ** 2 - off ** 2, 1)), a.cy + off)
            p3 = (b.right, b.cy + off)
            dx = p0[0] - p3[0]
            p1, p2 = (p0[0] - dx * 0.5, p0[1]), (p3[0] + dx * 0.5, p3[1])
            e.pts = (p0, p1, p2, p3)
            e.label_at = cubic(p0, p1, p2, p3, 0.3)
        elif e.cls == "same":          # 출발 카드 오른쪽(y-8) → 도착 상태 버스 → 도착 카드 오른쪽(y+8)
            bx = bus_x[d]
            pts = [(a.right, a.cy - 8), (bx, a.cy - 8), (bx, b.cy + 8), (b.right, b.cy + 8)]
            e.d = rounded_poly(pts, 5)
            e.label_at = (bx, a.cy - 8)       # 버스에 붙는 점
            e.pts = ()
            continue
        else:
            # 도착지마다 통로 하나(위 또는 아래, 그 도착지로 가는 출발들 평균 위치로 정함) → 같은 도착지 선은 겹쳐 묶임
            if d not in lane_ids:
                ys = [N[x].cy for (x, y), ee in info.edges.items() if y == d and ee.cls == "long"]
                top = sum(ys) / len(ys) <= mid_y
                lane_ids[d] = (top, sum(1 for v in lane_ids.values() if v[0] == top))
            top, k = lane_ids[d]
            ly = (tops - 14 - 9 * k) if top else (bots + 14 + 9 * k)
            ey = b.top if top else b.top + CH          # 도착 카드 위/아래 변
            alone = len(L.cols[b.col]) == 1
            if a.col > b.col:      # 거꾸로 2칸 이상: 출발 열 왼쪽 틈 → 통로 → (혼자인 열이면 카드 위/아래로, 아니면 오른쪽 틈)
                gx_s = a.x - a.r - 26
                pts = [(a.x - a.r, a.cy + 9), (gx_s, a.cy + 9), (gx_s, ly)]
                if alone:
                    pts += [(b.x + b.cw * 0.6, ly), (b.x + b.cw * 0.6, ey)]
                else:
                    gx_d = L.col_right[b.col] + L.arc_space[b.col] + 22 + 6 * k
                    pts += [(gx_d, ly), (gx_d, b.cy + 9), (b.right, b.cy + 9)]
            else:
                gx_s = L.col_right[a.col] + L.arc_space[a.col] + 22
                pts = [(a.right, a.cy), (gx_s, a.cy), (gx_s, ly)]
                if alone:
                    pts += [(b.x + b.cw * 0.4, ly), (b.x + b.cw * 0.4, ey)]
                else:
                    gx_d = b.x - b.r - 26 - 6 * k
                    pts += [(gx_d, ly), (gx_d, b.cy), (b.x - b.r, b.cy)]
            e.d = rounded_poly(pts)
            e.label_at = ((pts[2][0] + pts[3][0]) / 2, ly)
            e.pts = ()
            continue
        p0, p1, p2, p3 = e.pts
        e.d = f"M{f1(p0[0])},{f1(p0[1])} C{f1(p1[0])},{f1(p1[1])} {f1(p2[0])},{f1(p2[1])} {f1(p3[0])},{f1(p3[1])}"


# ───────────────────────── 그리기: overview / route ─────────────────────────

EDGE_STYLE = {"risk": (C["red"], None, "ar-red"), "obs": (C["blue"], None, "ar-blue"),
              "inf": (C["grey_line"], None, "ar-grey")}


def edge_width(n: int) -> float:
    return min(6.0, 1.7 + 1.3 * math.log2(max(1, n)))


def header(svg: Svg, R: Chromium, title: str, sub: str):
    svg.text(40, 54, R.fit(title, 30, 700, svg.w - 80), size=30, weight=700)
    svg.text(40, 84, R.fit(sub, 16, 400, svg.w - 80), size=16, fill=C["muted"])


def draw_graph(svg: Svg, R: Chromium, info: MapInfo, L: Layout, P: Placer, dim: bool = False,
               highlight: frozenset = frozenset()):
    N = L.nodes
    # 노드 상자를 먼저 장애물로 (라벨이 카드 위에 앉지 않게)
    for n in N.values():
        P.add((n.x - n.r, n.top, n.right, n.top + CH))
    if L.sinks:
        r0 = L.sinks[0]
        P.add((r0[1], r0[2] - 30, r0[1] + r0[3], r0[2]))
    for r, x, y, w, h in L.sinks:
        P.add((x, y, x + w, y + h))
    op = ' opacity="0.35"' if dim else ""
    svg.add(f'<g class="edges"{op}>')
    order = {"inf": 0, "obs": 1, "risk": 2}
    for e in sorted(info.edges.values(), key=lambda e: (order[e.style], e.n)):
        col, dash, mk = EDGE_STYLE[e.style]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        svg.add(f'<path class="edge" data-src="{e.src}" data-dst="{e.dst}" data-n="{e.n}" data-obs="{e.n_obs}" '
                f'data-risk="{e.n_risk}" data-cls="{e.cls}" data-style="{e.style}" d="{e.d}" fill="none" '
                f'stroke="{col}" stroke-width="{f1(edge_width(e.n))}"{da} marker-end="url(#{mk})"/>')
    for e in sorted(info.edges.values(), key=lambda e: order[e.style]):    # 빗: 출발이 버스에 붙는 점
        if e.cls == "same":
            svg.circle(e.label_at[0], e.label_at[1], 3.6, EDGE_STYLE[e.style][0])
    svg.add("</g>")
    # 선 라벨(솎기): 앞으로 가는 선은 행동 2개 이상이거나 위험이면, 되돌아가는/건너뛰는 선은 2개 이상 중 많은 순 6개.
    # 같은 열 빗은 점으로만. 자리가 없으면(다른 라벨·카드와 겹치면) 안 그림
    must = [e for e in info.edges.values() if e.cls == "fwd" and (e.n >= 2 or e.n_risk)]
    opt = sorted([e for e in info.edges.values() if e.cls in ("back", "long") and (e.n >= 2 or e.n_risk)],
                 key=lambda e: (-e.n_risk, -e.n))[:6]
    labs = []
    for e in must + opt:
        txt = f"! {e.n}" if e.n_risk else str(e.n)
        col = C["red"] if e.n_risk else (C["blue"] if e.n_obs else C["muted"])
        w = R.width(txt, 14, 700) + 12
        x, y = e.label_at
        for dx, dy in ((0, 0), (0, -16), (0, 16), (-24, 0), (24, 0)):
            b = (x + dx - w / 2, y + dy - 11, x + dx + w / 2, y + dy + 11)
            if P.take(b):
                labs.append((b, txt, col, e))
                break
    svg.add(f'<g class="edge-labels"{op}>')
    for b, txt, col, e in labs:
        svg.rect(b[0], b[1], b[2] - b[0], b[3] - b[1], fill="#fff", stroke=col, sw=1.2, rx=10)
        svg.text((b[0] + b[2]) / 2, b[3] - 6, txt, size=14, weight=700, fill=col, anchor="middle")
    svg.add("</g>")
    # 노드
    for sid in info.order:
        n = N[sid]
        s = info.gv.states[sid]
        ent = s.entry
        unre = sid not in info.depth
        fill = C["blue_soft"] if ent else "#fff"
        stroke = C["blue"] if ent else C["border"]
        svg.add(f'<g class="node" data-sid="{sid}" data-n="{info.n_act[sid]}" data-entry="{int(ent)}">')
        if sid in highlight:                   # 경로 위 카드: 카드 밖으로 4px 파란 테두리(원보다 먼저 그림)
            svg.rect(n.x - n.r - 5, n.top - 5, n.cw + n.r + 10, CH + 10, fill=C["blue_soft"], stroke=C["blue"], sw=3,
                     rx=14)
        svg.rect(n.x, n.top, n.cw, CH, fill=fill, stroke=stroke, sw=2.4 if ent else 1.3, rx=10,
                 dash="6 4" if unre else None, id=f"card-{sid}")
        svg.circle(n.x, n.cy, n.r, C["blue"] if ent else "#3F6FC9", stroke="#fff", sw=2)
        svg.text(n.x, n.cy + 5, str(info.n_act[sid]), size=14, weight=700, fill="#fff", anchor="middle")
        tx = n.x + max(N[o].r for o in L.cols[n.col]) + 12
        svg.text(tx, n.top + 25, n.title, size=TITLE, weight=700, box=f"card-{sid}")
        svg.text(tx, n.top + 48, n.url, size=SUB, fill=C["muted"], box=f"card-{sid}")
        if n.pills:
            px = n.right - 12 - pills_width(R, n.pills)
            for t, kind in n.pills:
                fg, bg, st, da = {"risk": (C["red"], C["red_soft"], C["red"], None),
                                  "inplace": (C["blue"], C["blue_soft"], C["blue_mid"], None),
                                  "unknown": (C["muted"], C["grey_soft"], C["grey_line"], "3 2"),
                                  "volatile": (C["muted"], "#fff", C["grey"], None)}[kind]
                b = pill(svg, R, px, n.top + 42, t, fg, bg, st, dash=da)
                px = b[2] + 5
        svg.add("</g>")
        if ent:
            b = pill(svg, R, n.x - n.r, n.top - 16, "시작", "#fff", C["blue"], weight=700)
            P.add(b)
    # 도착 모름 상자
    if L.sinks:
        r0 = L.sinks[0]
        svg.text(r0[1], r0[2] - 12, "도착 모름 · 사유별로 묶음", size=15, weight=700, fill=C["muted"])
    for r, x, y, w, h in L.sinks:
        red = r == "not_executed_risky"
        col = C["red"] if red else C["grey"]
        sid = f"sink-{r}"
        svg.add(f'<g class="sink" data-reason="{r}" data-n="{info.sinks[r]}">')
        svg.rect(x, y, w, h, fill=C["red_soft"] if red else C["grey_soft"], stroke=col, sw=1.6, rx=10, dash="6 4",
                 id=sid)
        svg.text(x + 14, y + 25, R.fit(f"? {REASON_KO.get(r, r)}", 16, 700, w - 70), size=16, weight=700,
                 fill=C["red"] if red else C["ink"], box=sid)
        svg.text(x + w - 14, y + 25, str(info.sinks[r]), size=18, weight=700, fill=col, anchor="end", box=sid)
        svg.text(x + 14, y + 47, R.fit(f"{r} · 상태 {len(info.sink_states[r])}곳에서", 14, 400, w - 28),
                 size=14, fill=C["muted"], box=sid)
        svg.add("</g>")


def sidebar_stats(svg: Svg, R: Chromium, info: MapInfo, x: float, y: float, w: float) -> float:
    st = info.stats
    svg.text(x, y, "숫자로 보면", size=18, weight=700)
    y += 14
    rows = [("상태 (도달 가능)", f"{st['states']} ({st['reachable']})"),
            ("행동", f"{st['actions']}"),
            ("묶은 이동 선 (상태 쌍)", f"{st['aggregated_edges']}"),
            ("도착 모름 (외부 제외)",
             f"{st['unknown_dst'] - st['off_site']}/{st['actions'] - st['off_site']} = "
             f"{st['unknown_dst_rate_excl_off_site'] * 100:.1f}%"),
            ("추론만 (observed_n=0)", f"{st['inferred']} ({st['inferred'] / max(1, st['actions']) * 100:.0f}%)"),
            ("비가역 위험 yes", f"{st['risk'].get('yes', 0)}"),
            ("빌드 시간", f"{st['wall_s']:.1f} s" if st["builder"] != "manual" else "손으로 만든 예시"),
            ("클릭 / 페이지 로드", f"{st['clicks']} / {st['page_loads']}"),
            ("LLM 호출", f"{st['llm_calls']}")]
    for k, v in rows:
        y += 30
        svg.text(x, y, k, size=15, fill=C["muted"])
        svg.text(x + w, y, R.fit(v, 16, 700, w * 0.5), size=16, weight=700, anchor="end")
    y += 40
    svg.text(x, y, "행동 종류", size=15, fill=C["muted"])
    kmax = max(st["actions_by_kind"].values())
    for k, v in st["actions_by_kind"].items():
        y += 26
        svg.text(x, y, k, size=15)
        bw = (w - 150) * v / kmax
        svg.rect(x + 80, y - 13, max(2, bw), 14, fill=C["blue_mid"], rx=3)
        svg.text(x + w, y, str(v), size=15, weight=700, anchor="end")
    return y


def sidebar_legend(svg: Svg, R: Chromium, x: float, y: float, w: float) -> float:
    svg.text(x, y, "범례", size=18, weight=700)
    y += 12
    items = [
        ("card", "시작 상태 (entry)"),
        ("circle", "원 크기·숫자 = 그 상태의 행동 수"),
        ("obs", "눌러 본 이동 (숫자 = 묶인 행동 수, 1이면 생략)"),
        ("inf", "추론만 한 이동 (공통 메뉴 복제 등)"),
        ("comb", "같은 열 안 이동: 도착별 세로 버스, 점 = 출발"),
        ("risk", "비가역 위험 행동이 낀 이동"),
        ("sink", "도착 모름 (사유별 상자 하나)"),
        ("pill", "↺ 제자리 · ? 도착 모름 · ! 위험"),
    ]
    for kind, txt in items:
        y += 32
        gx, gy = x, y - 6
        if kind == "card":
            svg.rect(gx, gy - 10, 40, 20, fill=C["blue_soft"], stroke=C["blue"], sw=2, rx=5)
        elif kind == "circle":
            svg.circle(gx + 12, gy, 11, "#3F6FC9")
            svg.circle(gx + 34, gy, 7, "#3F6FC9")
        elif kind in ("obs", "inf", "risk"):
            col, dash, mk = EDGE_STYLE[kind]
            svg.line(gx, gy, gx + 40, gy, col, 3, dash, mk)
        elif kind == "comb":
            svg.add(f'<path d="M{gx},{gy - 6} H{gx + 30} V{gy + 6} H{gx + 4}" fill="none" stroke="{C["grey_line"]}" '
                    f'stroke-width="2" marker-end="url(#ar-grey)"/>')
            svg.circle(gx + 30, gy - 6, 3.6, C["grey_line"])
        elif kind == "sink":
            svg.rect(gx, gy - 10, 40, 20, fill=C["grey_soft"], stroke=C["grey"], sw=1.5, rx=5, dash="5 3")
        else:
            svg.rect(gx, gy - 9, 40, 18, fill=C["blue_soft"], stroke=C["blue_mid"], rx=9)
        svg.text(x + 54, y, R.fit(txt, 15, 400, w - 54), size=15)
    return y


def sidebar_note(svg: Svg, R: Chromium, x: float, y: float, w: float, text: str) -> float:
    for ln in R.wrap(text, 14, 400, w, 6):
        y += 21
        svg.text(x, y, ln, size=14, fill=C["muted"])
    return y


SB_W = 360
HALO = ' stroke="#fff" stroke-width="4" stroke-linejoin="round" paint-order="stroke"'


def render_overview(info: MapInfo, R: Chromium, L: Layout, route: Optional[dict] = None) -> str:
    svg = Svg(L.w, L.h)
    gv = info.gv
    m = gv.manifest
    if route:
        title = f"{info.site} — 경로 미리보기: “{route['query']}”"
    else:
        title = f"{info.site} — 상태·행동 지도 (axis-graph/1)"
    sub = (f"{m.version_id} · {m.base_url} · 빌더 {m.builder.method} · 상태 {info.stats['states']} · "
           f"행동 {info.stats['actions']} · {m.created_at.date().isoformat()}")
    header(svg, R, title, sub)
    P = Placer()
    on = frozenset()
    if route:
        st = route["plan"]["steps"]
        on = frozenset({s["src"] for s in st} | {s["dst"] for s in st if s["dst"]})
    draw_graph(svg, R, info, L, P, dim=bool(route), highlight=on)
    sx = L.w - SB_W - 30
    svg.rect(sx - 20, 104, SB_W + 30, L.h - 104 - 24, fill=C["panel"], rx=14)
    if route:
        draw_route(svg, R, info, L, P, route, sx)
    else:
        y = sidebar_stats(svg, R, info, sx, 140, SB_W - 20)
        y = sidebar_legend(svg, R, sx, y + 46, SB_W - 20)
        sidebar_note(svg, R, sx, y + 18, SB_W - 20,
                     "같은 (출발, 도착) 상태 쌍의 행동은 선 하나로 묶음. 같은 열 안 이동은 열 오른쪽 빗(도착별 버스), "
                     "2칸 이상 건너는 이동은 위/아래 통로로 도착지별로 묶음. 되돌아가는 선은 9px 아래로 평행.")
    return svg.render()


def draw_route(svg: Svg, R: Chromium, info: MapInfo, L: Layout, P: Placer, route: dict, sx: float):
    N = L.nodes
    steps = route["plan"]["steps"]
    inplace_k: Counter = Counter()
    for i, s in enumerate(steps):
        irr = s["irreversible"] == "yes"
        col = C["red"] if irr else C["blue"]
        num = str(i + 1)
        svg.add(f'<g class="route-step" data-idx="{i + 1}" data-aid="{s["action_id"]}" data-irrev="{s["irreversible"]}" '
                f'data-src="{s["src"]}" data-dst="{s["dst"] or ""}">')
        e = info.edges.get((s["src"], s["dst"])) if s["dst"] and s["dst"] != s["src"] else None
        if e is not None:
            svg.add(f'<path class="route-path" d="{e.d}" fill="none" stroke="{col}" stroke-width="6" '
                    f'marker-end="url(#{"ar-red" if irr else "ar-blue"})"/>')
            cx, cy = cubic(*e.pts, 0.45) if e.pts else e.label_at
        else:                                        # 제자리 단계 / 도착 모름 목표 행동: 출발 카드 오른쪽에 깃발
            n = N[s["src"]]
            k = inplace_k[s["src"]]
            inplace_k[s["src"]] += 1
            name = (s.get("locator") or {}).get("name") or (s.get("slot") or {}).get("name") or s["kind"]
            txt = R.fit(f"{s['kind']} '{name}'" + (" · 되돌릴 수 없음" if irr else ""), 15, 700, 300)
            tw = R.width(txt, 15, 700) + 18
            spots = [(n.right + 46, n.cy + k * 34), (n.x + 10, n.top + CH + 30 + k * 34),
                     (n.x + 10, n.top - 30 - k * 34), (n.right + 46, n.cy + 40 + k * 34)]
            fx, fy = spots[0]
            for fx_, fy_ in spots:
                if fx_ + tw < sx - 40 and P.free((fx_ - 40, fy_ - 34, fx_ + tw, fy_ + 14)):
                    fx, fy = fx_, fy_
                    break
            if fy < n.top:                       # 깃발이 카드 위/아래면 그 변에서, 옆이면 오른쪽 변에서 출발
                x0_, y0_, x1_, y1_ = fx + 30, n.top, fx + 30, fy + 14
            elif fy > n.top + CH:
                x0_, y0_, x1_, y1_ = fx + 30, n.top + CH, fx + 30, fy - 14
            else:
                x0_, y0_, x1_, y1_ = n.right, n.cy, fx - 4, fy
            svg.line(x0_, y0_, x1_, y1_, col, 3, None, "ar-red" if irr else "ar-blue")
            svg.rect(fx, fy - 14, tw, 28, fill=C["red_soft"] if irr else C["blue_soft"], stroke=col, sw=2, rx=14,
                     dash="6 3" if s["dst"] is None else None)
            svg.text(fx + 9, fy + 5, txt, size=15, weight=700, fill=col)
            P.add((fx, fy - 14, fx + tw, fy + 14))
            cx, cy = (fx - 22, fy - 18) if n.top <= fy <= n.top + CH else (fx + tw + 20, fy)
        svg.circle(cx, cy, 15, col, stroke="#fff", sw=2.5)
        svg.text(cx, cy + 5, num, size=15, weight=700, fill="#fff", anchor="middle")
        svg.add("</g>")
    # 오른쪽: 단계 목록
    y = 140
    svg.text(sx, y, "목표", size=18, weight=700)
    c = route["candidates"][route["chosen"]]
    for ln in R.wrap(f"“{c['text']}” (후보 {len(route['candidates'])}개 중 {route['chosen'] + 1}위)", 16, 400, SB_W - 20, 2):
        y += 26
        svg.text(sx, y, ln, size=16)
    y += 26
    svg.text(sx, y, R.fit(f"plan 비용 {route['plan']['cost']:.0f} · 단계 {len(steps)} · LLM 0회", 15, 400, SB_W - 20),
             size=15, fill=C["muted"])
    y += 46
    svg.text(sx, y, "단계", size=18, weight=700)
    for i, s in enumerate(steps):
        irr = s["irreversible"] == "yes"
        col = C["red"] if irr else C["blue"]
        y += 40
        svg.circle(sx + 14, y - 6, 14, col)
        svg.text(sx + 14, y - 1, str(i + 1), size=15, weight=700, fill="#fff", anchor="middle")
        lines = R.wrap(s["text"], 16, 400, SB_W - 60, 2)
        for j, ln in enumerate(lines):
            svg.text(sx + 40, y + j * 22, ln, size=16)
        y += 22 * (len(lines) - 1)
        if irr:
            y += 30
            pill(svg, R, sx + 40, y - 6, "되돌릴 수 없음 · 누르기 전에 확인", C["red"], C["red_soft"], C["red"])
    y += 50
    sidebar_note(svg, R, sx, y, SB_W - 20,
                 "경로는 데모 서버와 같은 코드(axis/serve/store.py plan_for_query → models.plan)로 entry에서 구함. "
                 "비가역 행동은 경유지 비용 +100이라 마지막 단계에만 나옴. 흐린 선 = 지도 나머지.")


# ───────────────────────── B. 상태 카드 ─────────────────────────

def action_cat(a: M.Action) -> str:
    if a.risk.irreversible == "yes":
        return "risk"
    if a.dst_state is None:
        return "unk:" + (a.dst_unknown_reason or "")
    if a.param_slot is not None:
        return "slot"
    if a.kind == "submit":
        return "submit"
    if a.in_place:
        return "inplace"
    return "move" if a.observed_n > 0 else "inferred"


def pick_card_state(info: MapInfo) -> str:
    def score(sid):
        cats = {action_cat(a) for a in info.gv.action_list if a.src_state == sid}
        return (len(cats), info.gv.states[sid].entry, info.n_act[sid])
    return max(info.order, key=score)


def pick_rows(acts: list[M.Action], n: int = 12) -> list[M.Action]:
    quota = [("risk", 2), ("slot", 2), ("submit", 1), ("move", 3), ("inplace", 1), ("inferred", 1)]
    by: dict[str, list] = defaultdict(list)
    for a in acts:
        by[action_cat(a)].append(a)
    chosen = []
    for cat, q in quota:
        chosen += by[cat][:q]
    for cat in sorted(c for c in by if c.startswith("unk:")):
        chosen += by[cat][:1]
    for a in acts:
        if len(chosen) >= n:
            break
        if a not in chosen:
            chosen.append(a)
    keep = set(id(a) for a in chosen[:n])
    return [a for a in acts if id(a) in keep]


def render_state_card(info: MapInfo, R: Chromium, sid: Optional[str] = None) -> tuple[str, str]:
    sid = sid or pick_card_state(info)
    gv = info.gv
    s = gv.states[sid]
    acts = [a for a in gv.action_list if a.src_state == sid]
    rows = pick_rows(acts)
    svg = Svg(W, H)
    header(svg, R, f"{info.site} — 상태 하나에 빌더가 적는 것: {info.label[sid]}",
           f"{gv.manifest.version_id} · {sid} · 행동 {len(acts)}개 중 범주별로 {len(rows)}줄 골라 보여 줌")
    # 왼쪽 정보
    x, y, w = 50, 140, 440
    svg.rect(x - 20, 108, w + 40, H - 108 - 30, fill=C["panel"], rx=14)
    for ln in R.wrap(info.label[sid], 24, 700, w, 2):
        y += 8
        svg.text(x, y + 16, ln, size=24, weight=700)
        y += 24
    ui = ui_parts(s) or ["기본 (열린 창·펼침·탭 없음)"]
    kinds = Counter(a.kind for a in acts)
    cats = Counter(action_cat(a) for a in acts)
    unk = Counter(a.dst_unknown_reason for a in acts if a.dst_state is None)
    facts = [("url_template", s.url_template), ("UI 상태", ", ".join(ui)), ("시작 상태", "예" if s.entry else "아니오"),
             ("관측 횟수", str(s.observed_n)), ("휘발 영역", ", ".join(s.volatile_regions) or "없음"),
             ("골격 해시", s.signature.skeleton_hash),
             ("행동 종류", " · ".join(f"{k} {kinds[k]}" for k in KIND_ORDER if kinds[k])),
             ("다른 상태로", f"{sum(1 for a in acts if a.dst_state and not a.in_place)}개 (눌러 봄 "
                         f"{sum(1 for a in acts if a.dst_state and not a.in_place and a.observed_n > 0)})"),
             ("제자리", f"{sum(1 for a in acts if a.in_place)}개"),
             ("도착 모름", f"{sum(unk.values())}개" + (" — " + ", ".join(f"{REASON_KO.get(r, r)} {n}" for r, n in unk.most_common()) if unk else "")),
             ("비가역 위험", f"yes {sum(a.risk.irreversible == 'yes' for a in acts)} · unknown "
                         f"{sum(a.risk.irreversible == 'unknown' for a in acts)}"),
             ("입력 슬롯", f"{sum(a.param_slot is not None for a in acts)}개 (이름만, 값은 저장 안 함)")]
    y += 20
    for k, v in facts:
        y += 30
        svg.text(x, y, k, size=15, fill=C["muted"])
        lines = R.wrap(v, 16, 600, w - 130, 3)
        for j, ln in enumerate(lines):
            svg.text(x + 130, y + j * 22, ln, size=16, weight=600)
        y += 22 * (len(lines) - 1)
    y = max(y + 60, 800)
    svg.text(x, y, "State 한 줄이 저장하는 것", size=16, weight=700, fill=C["muted"])
    for ln in R.wrap("state_id = s_ + sha1(url_template, ui_key, variant). 화면 텍스트는 안 저장, 골격 해시·영역별 해시만. "
                     "행동마다 locator(role+이름+랜드마크+nth), 위험 근거, 도착(또는 모름 사유), observed_n, stability.",
                     14, 400, w, 5):
        y += 22
        svg.text(x, y, ln, size=14, fill=C["muted"])
    # 오른쪽 표
    tx0 = 560
    cols = [("#", 40), ("role", 120), ("이름 (접근성 이름)", 420), ("종류", 96), ("위험", 112), ("도착", 400), ("관측", 110)]
    xs = [tx0]
    for _, cw in cols[:-1]:
        xs.append(xs[-1] + cw)
    tw = sum(c[1] for c in cols)
    ty = 128
    rh = 54
    svg.rect(tx0 - 10, ty, tw + 20, 44, fill=C["ink"], rx=8)
    for (nm, _), cx in zip(cols, xs):
        svg.text(cx, ty + 29, nm, size=15, weight=700, fill="#fff")
    y = ty + 44
    for i, a in enumerate(rows):
        rid = f"row{i}"
        svg.rect(tx0 - 10, y, tw + 20, rh, fill="#fff" if i % 2 == 0 else C["panel"], id=rid)
        cy = y + rh / 2 + 6
        loc = a.locator
        role = (loc.role if loc else None) or ("(navigate)" if a.kind == "navigate" else "(없음)")
        if loc and loc.name:
            name = loc.name
        elif a.param_slot:
            name = f"‹{a.param_slot.name}› {a.param_slot.source}"
        else:
            name = a.target_url_template or "(이름 없음)"
        svg.text(xs[0], cy, str(i + 1), size=15, fill=C["muted"], box=rid)
        svg.text(xs[1], cy, R.fit(role, 15, 400, cols[1][1] - 10), size=15, box=rid)
        svg.text(xs[2], cy, R.fit(name, 16, 600, cols[2][1] - 14), size=16, weight=600, box=rid)
        svg.text(xs[3], cy, a.kind, size=15, box=rid)
        rk = a.risk.irreversible
        rt, fg, bg, st = {"yes": ("비가역", C["red"], C["red_soft"], C["red"]),
                          "unknown": ("모름", C["muted"], C["grey_soft"], C["grey_line"]),
                          "no": ("안전", C["muted"], "#fff", C["border"])}[rk]
        pill(svg, R, xs[4], y + rh / 2, rt, fg, bg, st)
        if a.dst_state is None:
            dt, dc = f"? {REASON_KO.get(a.dst_unknown_reason, a.dst_unknown_reason)}", C["red"] if a.dst_unknown_reason == "not_executed_risky" else C["muted"]
        elif a.in_place:
            dt, dc = "↺ 제자리 (같은 상태)", C["muted"]
        else:
            dt, dc = "→ " + info.label[a.dst_state], C["blue"]
        svg.text(xs[5], cy, R.fit(dt, 16, 600, cols[5][1] - 14), size=16, weight=600, fill=dc, box=rid)
        obs = f"눌러 봄 ×{a.observed_n}" if a.observed_n else "추론"
        svg.text(xs[6], cy, obs, size=15, fill=C["ink"] if a.observed_n else C["muted"], box=rid)
        y += rh
    rest = len(acts) - len(rows)
    y += 36
    rk = Counter(a.kind for a in acts if a not in rows)
    if rest:
        svg.text(tx0, y, R.fit(f"+ {rest}개 더 (" + ", ".join(f"{k} {rk[k]}" for k in KIND_ORDER if rk[k]) + ")",
                               16, 600, tw), size=16, weight=600, fill=C["muted"])
        y += 30
    note = ("줄 고르는 규칙: 비가역 2, 입력 슬롯 2, submit 1, 눌러 본 이동 3, 제자리 1, 추론 1, 도착 모름 사유마다 1, "
            "남으면 파일 순서로 채워 12줄. 줄 순서는 actions.jsonl 순서. 이름은 접근성 이름 원문, "
            "슬롯은 이름만 저장하고 값은 저장하지 않음.")
    for ln in R.wrap(note, 15, 400, tw, 3):
        svg.text(tx0, y, ln, size=15, fill=C["muted"])
        y += 22
    return svg.render(), sid


# ───────────────────────── C. 탐색 순서 ─────────────────────────

_STATE_RE = re.compile(r"^\s*\+ state #(\d+) d(\d+) (\S+) \[(.*?)\] reachable=(\w+) loads=(\d+)")
_BFS_RE = re.compile(r"^\[bfs\] done (\S+) \[(.*?)\] states=(\d+) edges=(\d+) clicks=(\d+) loads=(\d+)")


def parse_build_log(path: Path, key: str) -> Optional[dict]:
    """calibration 빌드 로그에서 `[build] <key>` 부분만: 상태 발견 줄과 BFS 확장 줄."""
    lines = path.read_text(encoding="utf-8").splitlines()
    out, on = None, False
    for ln in lines:
        if ln.startswith("[build] "):
            on = ln.split()[1] == key
            if on:
                out = {"file": path.name, "key": key, "states": [], "bfs": []}
            continue
        if not on:
            continue
        if ln.startswith("[done] "):
            out["done"] = ln
            on = False
            continue
        m = _STATE_RE.match(ln)
        if m:
            out["states"].append({"order": int(m[1]), "depth": int(m[2]), "template": m[3], "ui": m[4],
                                  "reachable": m[5] == "True"})
        m = _BFS_RE.match(ln)
        if m:
            out["bfs"].append({"template": m[1], "ui": m[2], "states": int(m[3]), "edges": int(m[4]),
                               "clicks": int(m[5]), "loads": int(m[6])})
    return out


def discovery(info: MapInfo, log: Optional[dict]) -> tuple[list[dict], str]:
    """발견 순서 [{sid, k, depth, parent, via}] + 출처 문구."""
    gv = info.gv
    order = list(info.order)
    src = "states.jsonl 순서 (writer.py가 발견 순서 node.order로 씀) + State.depth"
    if log and log["states"] and len(log["states"]) == len(order) and not info.metrics.get("merged_states_on_final_templating"):
        src = f"빌드 로그 {log['file']} ('+ state #k' 줄 {len(log['states'])}개, 상태 수와 일치)"
    seen, out = [], []
    for k, sid in enumerate(order):
        s = gv.states[sid]
        d = log["states"][k]["depth"] if src.startswith("빌드") else (s.depth if s.depth is not None else info.depth.get(sid, 0))
        parent, via = None, None
        cands = [a for a in gv.action_list if a.dst_state == sid and a.src_state in seen and a.src_state != sid]
        cands.sort(key=lambda a: (a.observed_n == 0, info.depth.get(a.src_state, 99), order.index(a.src_state)))
        if cands and not s.entry:
            a = cands[0]
            parent = a.src_state
            via = (a.locator.name if a.locator and a.locator.name else
                   (f"‹{a.param_slot.name}›" if a.param_slot else a.kind))
        out.append({"sid": sid, "k": k, "depth": d, "parent": parent, "via": via})
        seen.append(sid)
    return out, src


def render_trace(info: MapInfo, R: Chromium, log: Optional[dict]) -> Optional[str]:
    if info.gv.manifest.builder.method == "manual":
        return None
    seq, src = discovery(info, log)
    gv = info.gv
    svg = Svg(W, H)
    m = gv.manifest
    cfg = m.builder.config
    header(svg, R, f"{info.site} — 빌더가 상태를 찾은 순서 (click-BFS)",
           f"{m.version_id} · depth={cfg.get('depth')} · loads/page={cfg.get('loads', cfg.get('loads_per_page'))} · "
           f"출처: {src}")
    n = len(seq)
    x0, x1 = 90, W - 90
    sw = min(230, (x1 - x0) / max(1, n))
    xs = [x0 + sw * (i + 0.5) + ((x1 - x0) - sw * n) / 2 for i in range(n)]
    maxd = max(s["depth"] for s in seq)
    row_y = [170 + d * 190 for d in range(maxd + 1)]
    pos = {s["sid"]: (xs[s["k"]], row_y[s["depth"]]) for s in seq}
    P = Placer()
    for d, yy in enumerate(row_y):
        svg.text(40, yy + 5, f"d{d}", size=16, weight=700, fill=C["muted"])
    # 부모 → 자식 선 (먼저)
    for s in seq:
        if s["parent"]:
            (ax, ay), (bx, by) = pos[s["parent"]], pos[s["sid"]]
            if by > ay and gv.states[s["parent"]].entry:    # 시작 상태에서: 원 오른쪽에서 나가 자식 원 위로
                d = f"M{f1(ax + 22)},{f1(ay)} C{f1(ax + 22 + (bx - ax) * 0.45)},{f1(ay)} {f1(bx)},{f1(ay + (by - ay) * 0.3)} {f1(bx)},{f1(by - 24)}"
            elif by > ay:           # 중간 상태에서: 바로 아래로 꺾어 이웃 원을 피함 (라벨은 흰 테두리로 위에 그림)
                d = f"M{f1(ax + 16)},{f1(ay + 16)} C{f1(ax + 40)},{f1(ay + (by - ay) * 0.75)} {f1(bx)},{f1(ay + (by - ay) * 0.35)} {f1(bx)},{f1(by - 24)}"
            else:
                d = f"M{f1(ax + 22)},{f1(ay)} C{f1((ax + bx) / 2)},{f1(ay - 60)} {f1((ax + bx) / 2)},{f1(by - 60)} {f1(bx - 4)},{f1(by - 22)}"
            svg.add(f'<path d="{d}" fill="none" stroke="{C["blue_mid"]}" stroke-width="2.2" marker-end="url(#ar-blue)"/>')
    # 원 + 라벨
    for s in seq:
        x, y = pos[s["sid"]]
        st = gv.states[s["sid"]]
        P.add((x - 22, y - 22, x + 22, y + 22))
        svg.circle(x, y, 22, C["blue"] if st.entry else "#3F6FC9", stroke="#fff", sw=2)
        svg.text(x, y + 5, f"{s['k']}", size=16, weight=700, fill="#fff", anchor="middle")
        lw = sw - 12
        lines = R.wrap(info.label[s["sid"]], 15, 700, lw, 2)
        for j, ln in enumerate(lines):
            svg.text(x, y + 44 + j * 20, ln, size=15, weight=700, anchor="middle", extra=HALO)
        uy = y + 44 + len(lines) * 20
        svg.text(x, uy, R.fit(st.url_template, 14, 400, lw), size=14, fill=C["muted"], anchor="middle", extra=HALO)
        P.add((x - lw / 2, y + 28, x + lw / 2, uy + 6))
    # via 라벨 (자리 있을 때만)
    for s in seq:
        if not s["parent"] or not s["via"]:
            continue
        (ax, ay), (bx, by) = pos[s["parent"]], pos[s["sid"]]
        txt = R.fit(f"‘{s['via']}’", 14, 400, sw - 24)
        tw = R.width(txt, 14) + 4
        cx, cy = bx + 9, by - 30            # 들어오는 세로선 오른쪽
        b = (cx, cy - 13, cx + tw, cy + 5)
        if P.take(b):
            svg.text(cx, cy, txt, size=14, fill=C["blue"], extra=HALO)
    # 아래: 상태별 기록한 행동 (눌러 봄 / 추론 / 도착 모름) 쌓은 막대
    by0 = max(row_y) + 170
    bh_max = H - 90 - by0 - 40
    svg.text(40, by0 - 18, "상태마다 기록한 행동 수 (발견 순서대로)", size=16, weight=700, fill=C["ink"])
    lx = 40 + R.width("상태마다 기록한 행동 수 (발견 순서대로)", 16, 700) + 30
    for txt, fill, st, da in (("눌러 봐서 도착 앎", C["blue"], C["blue"], None), ("추론(눌러 보지 않음)", C["grey_line"], C["grey_line"], None),
                              ("도착 모름", "#fff", C["grey"], "4 3")):
        svg.rect(lx, by0 - 32, 18, 18, fill=fill, stroke=st, sw=1.2, dash=da, rx=3)
        svg.text(lx + 26, by0 - 18, txt, size=15, fill=C["muted"])
        lx += 26 + R.width(txt, 15) + 28
    rows = []
    for s in seq:
        acts = [a for a in gv.action_list if a.src_state == s["sid"]]
        obs = sum(1 for a in acts if a.dst_state and a.observed_n > 0)
        inf = sum(1 for a in acts if a.dst_state and a.observed_n == 0)
        unk = sum(1 for a in acts if a.dst_state is None)
        rows.append((obs, inf, unk))
    vmax = max(sum(r) for r in rows) or 1
    bw = min(70, sw * 0.45)
    base = by0 + 20 + bh_max
    for s, (obs, inf, unk) in zip(seq, rows):
        x = xs[s["k"]]
        y = base
        for v, fill, st, da in ((obs, C["blue"], C["blue"], None), (inf, C["grey_line"], C["grey_line"], None),
                                (unk, "#fff", C["grey"], "4 3")):
            if not v:
                continue
            hh = bh_max * v / vmax
            svg.rect(x - bw / 2, y - hh, bw, max(hh - 2, 1), fill=fill, stroke=st, sw=1.2, dash=da, rx=3)
            y -= hh
        svg.text(x, y - 8, str(obs + inf + unk), size=15, weight=700, anchor="middle")
    svg.line(60, base + 2, W - 60, base + 2, C["border"], 1.5)
    if log and log.get("bfs"):
        last = log["bfs"][-1]
        note = (f"로그 기준: 확장 {len(log['bfs'])}번, 끝났을 때 상태 {last['states']} · 기록 행동 {last['edges']} · "
                f"클릭 {last['clicks']} · 페이지 로드 {last['loads']}. "
                + ("클릭은 시작 화면 확장 때만 늘어남(depth=1이라 d1 상태는 요소만 기록)."
                   if len({b['clicks'] for b in log['bfs']}) == 1 else ""))
    else:
        st = info.stats
        note = (f"빌드 로그 없음 → states.jsonl 순서로 그림. 빌드 전체: 클릭 {st['clicks']} · 페이지 로드 {st['page_loads']} · "
                f"{st['wall_s']:.1f} s. 부모 = 먼저 발견된 상태에서 이 상태로 온 (눌러 본) 행동.")
    svg.text(40, H - 28, R.fit(note, 15, 400, W - 80), size=15, fill=C["muted"])
    return svg.render()


# ───────────────────────── 이전 vs 지금 ─────────────────────────

def render_before_after(info: MapInfo, R: Chromium) -> str:
    gv = info.gv
    e0 = info.entry
    es = gv.states[e0]
    acts = [a for a in gv.action_list if a.src_state == e0]
    st = gv.states
    links = [a for a in acts if a.dst_state and not a.in_place and a.observed_n > 0 and a.locator and a.locator.name
             and st[a.dst_state].url_template != es.url_template]
    seen_d, pick_links = set(), []
    for a in sorted(links, key=lambda a: len(a.locator.name or "") if a.locator else 99):
        if a.dst_state not in seen_d and len(pick_links) < 3:
            seen_d.add(a.dst_state)
            pick_links.append(a)
    toggles = [a for a in acts if a.dst_state and not a.in_place and st[a.dst_state].url_template == es.url_template][:2]
    risky = [a for a in acts if a.dst_state is None and a.dst_unknown_reason == "not_executed_risky"]
    obvious = re.compile(r"sign\s*out|log\s*out|delete|remove|cancel|로그아웃|삭제|취소|탈퇴", re.I)
    risky = sorted(risky, key=lambda a: (not obvious.search((a.locator.name or "") if a.locator else ""),
                                         len((a.locator.name or "") if a.locator else "")))[:1]
    pages = sorted({s.url_template for s in gv.state_list})
    same_url = [s for s in gv.state_list if s.url_template == es.url_template]
    unk = Counter(a.dst_unknown_reason for a in gv.action_list if a.dst_state is None)
    known = sum(1 for a in gv.action_list if a.dst_state)

    def nm(a):
        return a.locator.name if a.locator and a.locator.name else a.kind

    svg = Svg(W, H)
    header(svg, R, f"이전 vs 지금 — 같은 사이트({info.site})를 두 모델로",
           f"왼쪽: 2차 계획의 Page→Element 그래프 규칙(URL = 노드, 링크만 따라감)으로 {gv.manifest.version_id} 데이터를 투영한 "
           f"개념도(옛 크롤러 실행 결과 아님) · 오른쪽: 같은 버전의 실제 State/Action 그래프")
    PW = 880
    for i, (ttl, sub) in enumerate((("이전: Page → Element", "URL 하나 = Page 노드 하나. 버튼·폼은 누르지 않음"),
                                    ("지금: State / Action 멀티그래프", "화면 상태 = 노드. 눌러 보고 도착을 기록"))):
        px = 40 + i * (PW + 80)
        svg.rect(px, 108, PW, H - 108 - 110, fill=C["panel"], rx=16)
        svg.text(px + 28, 150, ttl, size=26, weight=700, fill=C["ink"] if i == 0 else C["blue"])
        svg.text(px + 28, 180, sub, size=16, fill=C["muted"])
    home_lbl = info.label[e0]

    def card(x, y, w, h, title, subt, fill="#fff", stroke=C["border"], sw=1.4, dash=None, tcol=C["ink"], bid=None):
        svg.rect(x, y, w, h, fill=fill, stroke=stroke, sw=sw, rx=10, dash=dash, id=bid)
        svg.text(x + 14, y + 26, R.fit(title, 17, 700, w - 28), size=17, weight=700, fill=tcol, box=bid)
        if subt:
            svg.text(x + 14, y + 48, R.fit(subt, 14, 400, w - 28), size=14, fill=C["muted"], box=bid)

    # ── 왼쪽
    lx = 40
    card(lx + 30, 420, 210, 62, f"Page {es.url_template}", home_lbl, bid="b-home")
    rows = [(a, "link") for a in pick_links] + [(a, "toggle") for a in toggles] + [(a, "risky") for a in risky]
    ey0 = 236
    tx = lx + 640
    targets = {}
    for j, a in enumerate(pick_links):
        ty = 250 + j * 120
        targets[a.dst_state] = ty
        card(tx, ty, 210, 62, f"Page {st[a.dst_state].url_template}", info.label[a.dst_state], bid=f"b-p{j}")
    for j, (a, kind) in enumerate(rows):
        y = ey0 + j * 76 + 20
        role = a.locator.role if a.locator else a.kind
        txt = R.fit(f"{role} ‘{nm(a)}’", 15, 600, 230)
        ex = lx + 300
        svg.line(lx + 240, 451, ex - 2, y, C["grey_line"], 1.6)
        svg.rect(ex, y - 17, 250, 34, fill="#fff", stroke=C["border"], rx=17, id=f"b-el{j}")
        svg.text(ex + 12, y + 5, txt, size=15, weight=600, box=f"b-el{j}")
        if kind == "link":
            svg.line(ex + 250, y, tx - 2, targets[a.dst_state] + 31, C["ink"], 2, None, "ar-ink")
        else:
            why = "같은 URL → 노드 안 생김" if kind == "toggle" else "안 누름 → 결과 모름"
            svg.text(ex + 18, y + 38, f"→ ?  {why}", size=14, fill=C["muted"])
    svg.text(lx + 300, 210, "HAS_ELEMENT", size=14, fill=C["muted"])
    svg.text(tx - 160, 210, "NAVIGATES_TO", size=14, fill=C["muted"])
    yb = 820
    for ln in [f"Page {len(pages)}개 (같은 URL의 UI 상태는 하나로 뭉개짐)",
               f"버튼·폼·위험 요소의 결과: 기록 안 됨",
               f"메뉴 펼침·검색창 열림 같은 화면 {len(same_url) - 1}개가 사라짐"]:
        svg.text(lx + 30, yb, "• " + ln, size=17)
        yb += 34
    # ── 오른쪽
    rx0 = 40 + PW + 80
    gy = 230
    svg.rect(rx0 + 24, gy, 300, 100 + 86 * max(0, len(toggles)), fill="none", stroke=C["blue_mid"], sw=1.6, rx=14,
             dash="7 5")
    svg.text(rx0 + 40, gy + 26, R.fit(f"같은 URL {es.url_template} 의 상태들", 15, 700, 270), size=15, weight=700,
             fill=C["blue"])
    card(rx0 + 40, gy + 40, 266, 62, home_lbl, "UI 기본 · 시작", fill=C["blue_soft"], stroke=C["blue"], sw=2.2,
         bid="a-home")
    tog_y = {}
    for j, a in enumerate(toggles):
        y = gy + 40 + 86 * (j + 1)
        tog_y[a.dst_state] = y
        card(rx0 + 40, y, 266, 62, info.label[a.dst_state].replace(home_lbl + " · ", ""), f"‘{nm(a)}’ 눌러서 · 같은 URL",
             bid=f"a-t{j}")
        svg.add(f'<path d="M{rx0 + 40},{gy + 86 + 86 * j} C{rx0 + 4},{gy + 86 + 86 * j} {rx0 + 4},{y + 31} {rx0 + 38},{y + 31}" '
                f'fill="none" stroke="{C["blue"]}" stroke-width="2.4" marker-end="url(#ar-blue)"/>')
    ttx = rx0 + 580
    late = []                                        # 선 위 라벨은 선을 다 그린 뒤에(흰 테두리가 선을 가리게)
    for j, a in enumerate(pick_links):
        ty = 230 + j * 100
        card(ttx, ty, 270, 62, info.label[a.dst_state], st[a.dst_state].url_template, bid=f"a-p{j}")
        svg.add(f'<path d="M{rx0 + 306},{gy + 71} C{rx0 + 450},{gy + 71} {ttx - 140},{ty + 31} {ttx - 2},{ty + 31}" '
                f'fill="none" stroke="{C["blue"]}" stroke-width="2.4" marker-end="url(#ar-blue)"/>')
        late.append((ttx - 12, ty + 20, R.fit(f"‘{nm(a)}’", 14, 600, 200)))
    sy = 560
    sinks = [("not_executed_risky", C["red"]), ("not_executed_budget", C["grey"]), ("off_site", C["grey"])]
    for j, (r, col) in enumerate(sinks):
        if not unk.get(r):
            continue
        y = sy + j * 76
        sub = f"예: ‘{nm(risky[0])}’" if r == "not_executed_risky" and risky else r
        card(ttx, y, 270, 60, f"? {REASON_KO[r]} {unk[r]}", sub, fill=C["red_soft"] if col == C["red"] else C["grey_soft"],
             stroke=col, dash="6 4", tcol=col if col == C["red"] else C["ink"], bid=f"a-s{j}")
        svg.add(f'<path d="M{rx0 + 306},{gy + 80} C{rx0 + 470},{gy + 80} {ttx - 150},{y + 30} {ttx - 2},{y + 30}" '
                f'fill="none" stroke="{col}" stroke-width="2" stroke-dasharray="6 4" marker-end="url(#ar-{"red" if col == C["red"] else "grey"})"/>')
    for x_, y_, t_ in late:
        svg.text(x_, y_, t_, size=14, weight=600, fill=C["blue"], anchor="end", extra=HALO)
    yb = 820
    for ln in [f"State {len(gv.state_list)}개 (URL {len(pages)}개 + 같은 URL의 UI 상태)",
               f"행동 {len(gv.action_list)}개: 도착 기록 {known}, 도착 모름 {sum(unk.values())} (사유별)",
               f"비가역 위험 {sum(a.risk.irreversible == 'yes' for a in gv.action_list)}개 = 빨강, 경로 비용 +100"]:
        svg.text(rx0 + 30, yb, "• " + ln, size=17)
        yb += 34
    svg.text(40, H - 40, R.fit("2차 계획(10/17) 한계: 버튼·폼 결과를 모름 / URL이 같은 화면 상태를 놓침 / 애매한 상태 판정 없음 / "
                               "기능 라벨 없음 → 지금 스키마는 앞의 둘을 State/Action으로, 라벨은 Label 세트로 받음.",
                               15, 400, W - 80), size=15, fill=C["muted"])
    return svg.render()


# ───────────────────────── E. graph.json ─────────────────────────

def export_json(info: MapInfo, L: Layout, route: Optional[dict]) -> dict:
    gv = info.gv
    acts = defaultdict(list)
    for a in gv.action_list:
        acts[a.src_state].append({
            "id": a.action_id, "kind": a.kind, "role": a.locator.role if a.locator else None,
            "name": (a.locator.name if a.locator else None) or (f"‹{a.param_slot.name}›" if a.param_slot else None)
            or a.target_url_template, "risk": a.risk.irreversible, "risk_reason": a.risk.reason,
            "dst": a.dst_state, "dst_label": info.label.get(a.dst_state) if a.dst_state else None,
            "reason": a.dst_unknown_reason, "observed_n": a.observed_n, "in_place": a.in_place,
            "slot": a.param_slot.name if a.param_slot else None, "region": a.region})
    nodes = []
    for sid in info.order:
        n, s = L.nodes[sid], gv.states[sid]
        nodes.append({"id": sid, "label": info.label[sid], "title": s.title, "url": s.url_template,
                      "ui": ui_parts(s), "entry": s.entry, "depth": info.depth.get(sid), "x": round(n.x, 1),
                      "cy": round(n.cy, 1), "w": round(n.cw, 1), "h": CH, "r": round(n.r, 1),
                      "n_actions": info.n_act[sid], "in_place": info.inplace[sid], "risky": info.risky[sid],
                      "unknown": dict(info.unknown.get(sid, {})), "volatile": s.volatile_regions})
    edges = [{"src": e.src, "dst": e.dst, "n": e.n, "n_obs": e.n_obs, "n_risk": e.n_risk, "cls": e.cls,
              "style": e.style, "d": e.d, "names": e.names[:20], "label_at": [round(v, 1) for v in e.label_at]}
             for e in info.edges.values()]
    sinks = [{"reason": r, "ko": REASON_KO.get(r, r), "n": info.sinks[r], "states": len(info.sink_states[r]),
              "x": x, "y": y, "w": w, "h": h} for r, x, y, w, h in L.sinks]
    rt = None
    if route:
        rt = {"query": route["query"], "goal_text": route["candidates"][route["chosen"]]["text"],
              "steps": [{k: s.get(k) for k in ("action_id", "kind", "src", "dst", "irreversible", "text")}
                        for s in route["plan"]["steps"]]}
    m = gv.manifest
    return {"format": "axis-viz/1", "site": info.site, "version_id": m.version_id, "base_url": m.base_url,
            "builder": m.builder.method, "created_at": m.created_at.isoformat(), "stats": info.stats,
            "width": L.w, "height": L.h, "graph_right": max(L.col_right) + max(L.arc_space) + 10,
            "nodes": nodes, "edges": edges, "sinks": sinks, "actions": acts, "route": rt}


# ───────────────────────── 경로 (서버 로직 그대로) ─────────────────────────

def plan_route(gv: M.GraphVersion, site: str, query: str) -> Optional[dict]:
    from axis.serve.search import BM25
    from axis.serve.store import SiteMap, build_docs, plan_for_query
    G = M.to_networkx(gv)
    docs, hints, ko = build_docs(gv)
    sm = SiteMap(site, gv, G, docs, BM25([d.text for d in docs]), hints, ko)
    cands, chosen, p, _ = plan_for_query(sm, query, sm.entry, 5)
    if p is None:
        return None
    return {"query": query, "candidates": cands, "chosen": chosen, "plan": p}


# ───────────────────────── 실행 ─────────────────────────

def write_fig(R: Chromium, svg: str, out: Path, name: str, h: int = H) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.svg").write_text(svg, encoding="utf-8")
    rep = R.render(svg, W, h, out / f"{name}.png")
    rep.update({"svg": str(out / f"{name}.svg"), "png": str(out / f"{name}.png"), "size": [W, h]})
    return rep


def render_map(vdir: Path, site: str, out: Path, R: Chromium, query: Optional[str] = None,
               log: Optional[dict] = None, card_state: Optional[str] = None, before_after: bool = False) -> dict:
    gv = M.load_version(vdir)
    info = analyze(gv, site)
    L = layout(info, R)
    rep: dict = {"site": site, "version_dir": str(vdir), "stats": info.stats, "figures": {}}
    rep["figures"]["overview"] = write_fig(R, render_overview(info, R, L), out, "overview", L.h)
    svg, sid = render_state_card(info, R, card_state)
    rep["figures"]["state_card"] = write_fig(R, svg, out, "state_card")
    rep["card_state"] = sid
    tr = render_trace(info, R, log)
    if tr is None:
        rep["trace_note"] = "builder.method=manual (손으로 만든 예시) → 탐색 순서 없음, 그림 생략"
    else:
        rep["figures"]["trace"] = write_fig(R, tr, out, "trace")
    route = plan_route(gv, site, query) if query else None
    if query and route is None:
        rep["route_note"] = f"'{query}' 경로 없음"
    if route:
        L2 = layout(info, R)
        rep["figures"]["route"] = write_fig(R, render_overview(info, R, L2, route), out, "route", L2.h)
        rep["route"] = {"query": query, "goal": route["candidates"][route["chosen"]]["goal"],
                        "steps": [s["action_id"] for s in route["plan"]["steps"]],
                        "ends_irreversible": route["plan"]["ends_irreversible"]}
    if before_after:
        rep["figures"]["before_after"] = write_fig(R, render_before_after(info, R), out.parent, "before_after")
    (out / "graph.json").write_text(json.dumps(export_json(info, L, route), ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    rep["graph_json"] = str(out / "graph.json")
    return rep


def presets() -> list[dict]:
    P = []
    for site, logf in (("govuk", "log_base1.txt"), ("sauce", "log_sauce.txt"), ("dmv", "log_base2.txt"),
                       ("datago", "log_base2.txt"), ("konkuk", "log_base1.txt")):
        vds = sorted((CALIB / site / "base" / "maps" / site).glob("*/manifest.json"))
        if vds:
            P.append({"site": site, "vdir": vds[0].parent, "log": CALIB / logf, "log_key": f"{site}/base",
                      "before_after": site == "govuk"})
    P.append({"site": "mini-admin", "vdir": M.resolve_active(ROOT / "maps" / "mini-admin"), "query": "주문 취소하고 싶어"})
    P.append({"site": "govuk-demo", "vdir": M.resolve_active(ROOT / "maps" / "govuk-demo"),
              "query": "연금 얼마 받는지 알고 싶어"})
    P.append({"site": "demo-shop", "vdir": ROOT / "schema" / "maps" / "demo-shop" / "v0", "query": "주문 취소"})
    return P


VIEWER_SRC = ROOT / "tools" / "viz_viewer.html"


def run_all(out_root: Path, only: Optional[list[str]] = None) -> dict:
    R = Chromium()
    reports = {}
    try:
        for p in presets():
            if only and p["site"] not in only:
                continue
            log = None
            if p.get("log") and Path(p["log"]).exists():
                log = parse_build_log(Path(p["log"]), p["log_key"])
            reports[p["site"]] = render_map(Path(p["vdir"]), p["site"], out_root / p["site"], R, p.get("query"), log,
                                            before_after=p.get("before_after", False))
            print_report(reports[p["site"]])
    finally:
        R.close()
    bundle = {s: json.loads((out_root / s / "graph.json").read_text(encoding="utf-8")) for s in sorted(
        d.name for d in out_root.iterdir() if (d / "graph.json").exists())}
    (out_root / "graphs.js").write_text("window.AXIS_GRAPHS = " + json.dumps(bundle, ensure_ascii=False) + ";\n",
                                        encoding="utf-8")
    (out_root / "index.json").write_text(json.dumps({"sites": sorted(bundle)}) + "\n", encoding="utf-8")
    shutil.copyfile(VIEWER_SRC, out_root / "viewer.html")
    slim = {s: {"figures": {k: {kk: (Path(vv).relative_to(out_root).as_posix() if kk in ("svg", "png") else vv)
                                for kk, vv in f.items() if kk in ("svg", "png", "size", "texts", "overlaps",
                                                                  "out_of_bounds", "overflow", "min_font")}
                            for k, f in r["figures"].items()},
                "card_state": r.get("card_state"), "route": r.get("route"), "trace_note": r.get("trace_note"),
                "stats": r["stats"]} for s, r in reports.items()}
    if not only:
        (out_root / "report.json").write_text(json.dumps(slim, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return reports


def print_report(r: dict):
    for k, f in r["figures"].items():
        print(f"{r['site']:<11} {k:<12} texts={f['texts']:<4} overlaps={f['overlaps']} oob={f['out_of_bounds']} "
              f"overflow={f['overflow']} min_font={f['min_font']} size={f['size'][0]}x{f['size'][1]}")
        for pr in f.get("overlap_pairs", [])[:5]:
            print("    overlap:", pr)
        for t in f.get("overflow_texts", [])[:5]:
            print("    overflow:", t)
        for t in f.get("oob", [])[:5]:
            print("    out of bounds:", t)
    for k in ("trace_note", "route_note"):
        if r.get(k):
            print(f"{r['site']:<11} {k}: {r[k]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("all", help="프리셋 지도 전부 → docs/figures")
    a.add_argument("--out", default=str(ROOT / "docs" / "figures"))
    a.add_argument("--only", nargs="*")
    o = sub.add_parser("one", help="버전 디렉터리 하나")
    o.add_argument("vdir")
    o.add_argument("--site", required=True)
    o.add_argument("--out")
    o.add_argument("--query")
    o.add_argument("--log")
    o.add_argument("--log-key")
    o.add_argument("--state", help="상태 카드에 쓸 state_id (없으면 자동)")
    c = sub.add_parser("check", help="SVG 겹침 검사")
    c.add_argument("svgs", nargs="+")
    args = ap.parse_args(argv)
    if args.cmd == "all":
        reps = run_all(Path(args.out), args.only)
        bad = sum(f["overlaps"] + f["overflow"] + f["out_of_bounds"] for r in reps.values() for f in r["figures"].values())
        print(f"\n지도 {len(reps)}개, 그림 {sum(len(r['figures']) for r in reps.values())}장, 겹침+넘침+밖 = {bad}")
        return 0 if bad == 0 else 1
    R = Chromium()
    try:
        if args.cmd == "one":
            log = parse_build_log(Path(args.log), args.log_key) if args.log else None
            out = Path(args.out or ROOT / "docs" / "figures" / args.site)
            print_report(render_map(Path(args.vdir), args.site, out, R, args.query, log, args.state))
        else:
            for p in args.svgs:
                s = Path(p).read_text(encoding="utf-8")
                m = re.search(r'width="(\d+)" height="(\d+)"', s)
                rep = R.render(s, int(m[1]), int(m[2]))
                print(p, {k: rep[k] for k in ("texts", "overlaps", "out_of_bounds", "overflow", "min_font")})
    finally:
        R.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
