"""사이트 지도 적재 + 목표 검색 + 경로 + where_am_i. 지도 파일은 읽기만 한다.

시작할 때 maps/<site>/ACTIVE 버전을 models.load_version으로 읽고 to_networkx 그래프와 projection(상태 쌍마다 가장 싼
행동만 남긴 DiGraph)을 한 번 만들어 둔다. models.plan()은 부를 때마다 projection을 새로 만들기 때문에
models._projection을 그래프 객체 기준 메모로 감싼다(plan 코드는 그대로 씀).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse

from axis.build._paths import models as M
from axis.label.heuristic import short_title
from axis.serve.search import BM25
from axis.serve.steps import step_payload

# ───────────── models.plan()이 쓰는 projection을 그래프마다 한 번만 만든다 ─────────────
# 결과를 그 그래프의 G.graph에 둔다(그래프가 사라지면 같이 사라짐). 지도는 불변이라 무효화할 일이 없다.
_orig_projection = M._projection


def _cached_projection(G):
    H = G.graph.get("_axis_projection")
    if H is None:
        H = G.graph["_axis_projection"] = _orig_projection(G)
    return H


M._projection = _cached_projection


@dataclass
class Doc:
    text: str
    goal_state: Optional[str]
    goal_action: Optional[str]
    source: str                      # label | title | action_name
    label: Optional[M.Label] = None


@dataclass
class SiteMap:
    site: str
    gv: M.GraphVersion
    G: Any
    docs: list[Doc]
    bm25: BM25
    hints: dict[str, str] = field(default_factory=dict)   # action_id -> 한국어 action_hint 라벨
    ko_text: dict[tuple, str] = field(default_factory=dict)  # (state_id, action_id) -> 대표 한국어 라벨

    @property
    def entry(self) -> str:
        return next(s.state_id for s in self.gv.state_list if s.entry)


def _goal_of(gv: M.GraphVersion, action_id: str) -> tuple[Optional[str], Optional[str]]:
    """dst를 아는 행동이 목표면 그 dst 상태를 목표로 본다(같은 검색 폼이 상태마다 있어도 후보 하나로 합침)."""
    a = gv.actions[action_id]
    if a.dst_state is not None and not a.in_place:
        return a.dst_state, None
    return None, action_id


def build_docs(gv: M.GraphVersion) -> tuple[list[Doc], dict, dict]:
    docs, hints, ko = [], {}, {}
    for lb in gv.labels:
        if lb.kind == "action_hint":
            if lb.lang == "ko" and lb.action_id:
                hints[lb.action_id] = lb.text
            continue
        gs, ga = _goal_of(gv, lb.action_id) if lb.action_id else (lb.state_id, None)
        docs.append(Doc(lb.text, gs, ga, "label", lb))
        if lb.lang == "ko":
            key = (gs, ga)
            manual = gv.label_sets[lb.label_set].producer == "manual"
            if key not in ko or manual and not ko[key][1]:
                ko[key] = (lb.text, manual)
    for s in gv.state_list:
        docs.append(Doc(short_title(s.title), s.state_id, None, "title"))
    for a in gv.action_list:
        nm = a.locator.name if a.locator else None
        if not nm or a.kind in ("type", "select") or a.in_place:
            continue
        gs, ga = _goal_of(gv, a.action_id)
        docs.append(Doc(nm, gs, ga, "action_name"))
    return docs, hints, {k: v[0] for k, v in ko.items()}


def load_site(site_dir: Path) -> SiteMap:
    gv = M.load_version(M.resolve_active(site_dir))
    G = M.to_networkx(gv)
    _cached_projection(G)
    docs, hints, ko = build_docs(gv)
    return SiteMap(site_dir.name, gv, G, docs, BM25([d.text for d in docs]), hints, ko)


def load_all(maps_root: Path) -> dict[str, SiteMap]:
    out = {}
    for d in sorted(Path(maps_root).iterdir()):
        if (d / "ACTIVE").exists():
            out[d.name] = load_site(d)
    return out


# ───────────── where_am_i ─────────────
def norm_path(url: str) -> str:
    """관측 URL -> url_template과 비교할 path(+정렬한 쿼리). 빌더 템플릿은 쿼리 키를 정렬해서 쓴다."""
    u = urlparse(url)
    path = u.path or "/"
    q = sorted(parse_qsl(u.query, keep_blank_values=True))
    return path + ("?" + urlencode(q) if q else "")


TIER = {"same": "green", "uncertain": "yellow", "different": "yellow", "none": "red"}


def locate(sm: SiteMap, snapshot: dict, expected: Optional[str] = None) -> dict:
    """관측(url, ui, signature) -> {state_id, verdict, score, tier, by, on_expected, candidates}.
    verdict는 models.where_am_i 최고 후보의 판정. 기대 상태가 후보 안에 same/uncertain으로 있으면 그쪽을 고른다."""
    ui = M.UIState(**{k: snapshot.get("ui", {}).get(k, []) for k in ("overlays", "expanded", "selected", "current")})
    sig = M.Signature(**{k: v for k, v in snapshot.get("signature", {}).items()
                         if k in ("skeleton_hash", "features", "parts", "part_features")})
    path = norm_path(snapshot.get("url", ""))
    cands = M.where_am_i(sm.gv, path, ui, sig)
    pick = cands[0] if cands else None
    if expected and pick:   # 기대 상태는 최고 후보와 판정 등급이 같을 때만 우선(uncertain 기대 < same 다른 상태)
        for sid, cmp in cands:
            if sid == expected and cmp.verdict == pick[1].verdict:
                pick = (sid, cmp)
                break
    if pick is None:
        return {"state_id": None, "verdict": "none", "score": None, "tier": "red", "by": None, "path": path,
                "on_expected": False, "candidates": []}
    sid, cmp = pick
    return {"state_id": sid, "verdict": cmp.verdict, "score": cmp.score, "tier": TIER[cmp.verdict], "by": cmp.by,
            "path": path, "on_expected": sid == expected, "title": sm.gv.states[sid].title,
            "candidates": [{"state_id": s, "verdict": c.verdict, "score": c.score} for s, c in cands[:5]]}


# ───────────── 검색 + 경로 ─────────────
def goal_key(g: dict) -> tuple:
    return (g.get("state_id"), g.get("action_id"))


MIN_SCORE = 2.0   # 이보다 낮으면 후보로 안 냄(요청 낱말 하나 정도만 겹친 것). 데모 지도 두 개로만 정한 값


def search_goals(sm: SiteMap, query: str, k: int = 5) -> list[dict]:
    """BM25 문서 점수 -> 목표(상태/행동)별 최고 점수로 모은다. 표시 문구는 한국어 수동 라벨 우선."""
    best: dict[tuple, tuple[float, Doc]] = {}
    for h in sm.bm25.top(query, k=200):
        if h.score < MIN_SCORE:
            break
        d = sm.docs[h.doc]
        key = (d.goal_state, d.goal_action)
        if key not in best or h.score > best[key][0]:
            best[key] = (h.score, d)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:k]
    out = []
    for (gs, ga), (score, d) in ranked:
        sid = gs or sm.gv.actions[ga].src_state
        out.append({"goal": {"state_id": gs, "action_id": ga}, "score": round(score, 4),
                    "text": sm.ko_text.get((gs, ga), d.text), "matched": d.text, "source": d.source,
                    "label_id": d.label.label_id if d.label else None,
                    "label_set": d.label.label_set if d.label else None,
                    "state_title": short_title(sm.gv.states[sid].title)})
    return out


def make_plan(sm: SiteMap, src: str, goal: dict, lang: str = "ko") -> Optional[dict]:
    plans = M.plan(sm.gv, sm.G, src, goal_state=goal.get("state_id"), goal_action=goal.get("action_id"), k=1)
    if not plans:
        return None
    p = plans[0]
    steps = [step_payload(sm, s, i, lang) for i, s in enumerate(p.steps)]
    return {"src": src, "goal": goal, "cost": p.cost, "ends_irreversible": p.ends_irreversible,
            "goal_state": goal.get("state_id") or (p.steps[-1].dst if p.steps else src), "steps": steps}


def plan_for_query(sm: SiteMap, query: str, src: str, k: int = 5,
                   lang: str = "ko") -> tuple[list[dict], Optional[int], Optional[dict], dict]:
    t0 = time.perf_counter()
    cands = search_goals(sm, query, k)
    t1 = time.perf_counter()
    chosen, plan = None, None
    for i, c in enumerate(cands):
        p = make_plan(sm, src, c["goal"], lang)
        c["reachable"] = p is not None
        c["n_steps"] = len(p["steps"]) if p else None
        c["ends_irreversible"] = bool(p and p["ends_irreversible"])
        if p is not None and plan is None:
            chosen, plan = i, p
    t2 = time.perf_counter()
    return cands, chosen, plan, {"search_ms": round((t1 - t0) * 1000, 2), "plan_ms": round((t2 - t1) * 1000, 2)}


def plan_src(sm: SiteMap, loc: Optional[dict]) -> tuple[str, bool]:
    """현재 상태를 알면 거기서, 모르면(지도 밖/관측 없음) entry에서. 두 번째 값 = entry로 바꿨나."""
    if loc and loc["state_id"] and loc["verdict"] != "different":
        return loc["state_id"], False
    return sm.entry, True


def entry_url(sm: SiteMap) -> str:
    s = sm.gv.states[sm.entry]
    return urljoin(sm.gv.manifest.base_url + "/", (s.sample_urls or [s.url_template])[0])
