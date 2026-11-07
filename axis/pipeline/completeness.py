"""지도 완전성 카드(map completeness card): 지도 버전 하나만 보고(LLM 0, 브라우저 0, 네트워크 0) 계산하는 완전성 신호.
docs/map-completeness.md. 파이프라인은 이 카드를 버전 디렉터리에 `completeness.json`으로 따로 남기기만 한다(게이트/게시 동작 안 바뀜).
정답 그래프 대비 숫자(픽스처)와 실사이트 추정치(표본, 포화 곡선)는 eval/completeness_*.py가 같은 카드에 덧붙인다.

카드에 들어가는 것:
  frontier   도착을 모르는 행동을 사유별로(예산/깊이/위험/다른 사이트/제자리 결과 안 복사/JS 실패 …), 출발 상태 깊이별 frontier 크기
  interaction 상호작용(호버/대화상자/펼침/탭) 뒤에만 보이는 상태·행동의 몫, 결과를 한 번도 못 본 여는 요소 몫
  templates  URL 템플릿이 단어 칸을 '*'로 묶은 상태(형제 화면 과병합 노출, 픽스처에서 정답 과병합과 비교해 확인함)
  reach      entry에서 지도 경로로 갈 수 있는 상태 몫, cap(예산 상한) 걸림
  gate_proposal  공개 게이트 문턱 제안값과 이 지도가 넘는지(enforced=false: 지금 게이트는 이 값을 안 씀)
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from axis.build._paths import models as M

CARD_FORMAT = "axis-completeness/1"
TRANSITION_KINDS = ("click", "submit", "hover", "navigate")
_ID_SEG = re.compile(r"^(\d+|[0-9a-f]{8,}|[0-9a-f-]{32,36})$", re.I)

# 도착 모름 사유 → 묶음(보고서 표). 빌더 사유 + note/깊이로 나눈 것
REASON_GROUP = {
    "depth_limit": "unvisited_budget", "budget": "unvisited_budget", "inplace_budget": "unvisited_budget",
    "not_executed_risky": "risky_skipped", "post_navigation": "risky_skipped",
    "off_site": "off_site", "auth_boundary": "requires_login", "new_tab": "off_site",
    "inferred_inplace": "interaction_not_copied", "js_nav_not_repeated": "dynamic_js",
    "click_failed": "dynamic_js", "timeout": "dynamic_js", "nondeterministic": "dynamic_js", "error": "dynamic_js",
    "policy_skip": "policy_skip", "robots": "robots",
}

# 공개 게이트 문턱 제안(docs/map-completeness.md §5). 지금 파이프라인 게이트는 이 값을 쓰지 않는다.
GATE_PROPOSAL = {
    "max_unknown_rate_excl_offsite": 0.60,      # 같은 사이트 행동 중 도착 모름
    "max_budget_frontier_share": 0.15,          # 같은 사이트 전이 중 예산/깊이로 안 연 것(픽스처 상한 40 빌드 0.19-0.24)
    "max_suspect_template_share": 0.25,         # 단어 칸 '*' 상태(과병합 노출) / 페이지 상태
    "max_interaction_unresolved_share": 0.50,   # 결과를 한 번도 못 본 여는 요소(role+이름) / 여는 요소 전체
    "min_reachable_share": 0.90,                # entry에서 지도 경로로 갈 수 있는 상태
}


def ui_kind(s) -> str:
    """상태의 상호작용 종류: page(그냥 문서) | modal | hover | menu(펼침) | tab."""
    if s.ui.overlays:
        return "modal"
    if any(str(x).startswith(M.HOVER_PREFIX) for x in s.ui.expanded):
        return "hover"
    if s.ui.expanded:
        return "menu"
    if s.ui.selected:
        return "tab"
    return "page"


def inplace_ids(gv) -> set:
    """상호작용으로만 도달하는 상태: entry가 아니고, 같은 url_template의 다른 상태에서 오는 행동이 있고, URL 이동(다른 템플릿에서
    오는 행동)으로는 안 오는 상태. 첫 화면에 뜨는 대화상자/기본 선택 탭(data.go.kr 설문, 건국대 탭)처럼 ui만 보고 세면
    '상호작용 뒤'로 잘못 세는 것을 피한다(리뷰)."""
    st = gv.states
    same, other = set(), set()
    for a in gv.action_list:
        d = a.dst_state
        if not d or d == a.src_state or d not in st or a.src_state not in st:
            continue
        (same if st[d].url_template == st[a.src_state].url_template else other).add(d)
    return {s.state_id for s in gv.state_list if not s.entry and s.state_id in same and s.state_id not in other
            and ui_kind(s) != "page"}


def refined_reason(a, src_depth: int | None, max_depth: int | None) -> str | None:
    """빌더 dst_unknown_reason을 조금 더 나눔: not_executed_budget = 깊이 상한 / 예산 / 제자리 몫 / JS 이동 안 반복 / --skip-regex."""
    if a.dst_state is not None:
        return None
    r = a.dst_unknown_reason or "unknown"
    if r != "not_executed_budget":
        return r
    note = (a.note or "").lower()
    if "skip-regex" in note:
        return "policy_skip"
    if "without href" in note:
        return "js_nav_not_repeated"
    if "in-place exploration" in note:
        return "inplace_budget"
    if max_depth is not None and src_depth is not None and src_depth >= max_depth:
        return "depth_limit"
    return "budget"


def word_wildcard(s) -> bool:
    """url_template의 '*' 칸이 단어(ID/숫자/해시가 아님)를 묶었나: 형제 메뉴 화면(About/Terms, 전입/폐기물 신청)을 한 상태로 합친
    모양. 쿼리 값 '*'와 상품 목록 같은 진짜 모음도 걸리므로 '노출' 지표다(과병합 확정 아님)."""
    t = [x for x in s.url_template.split("?")[0].split("/") if x]
    if "*" not in t:
        return False
    for u in s.sample_urls:
        segs = [x for x in u.split("?")[0].split("/") if x]
        if len(segs) != len(t):
            continue
        for tv, uv in zip(t, segs):
            if tv == "*" and not (_ID_SEG.match(uv) or re.search(r"\d{3,}", uv)):
                return True
    return False


def _rate(k: int, n: int) -> float | None:
    return round(k / n, 4) if n else None


def card(gv, metrics: dict | None = None) -> dict:
    """지도만으로 계산하는 카드. metrics = build_metrics.json(없으면 버전 디렉터리에서 읽어 봄)."""
    if metrics is None:
        p = Path(gv.dir) / "build_metrics.json"
        metrics = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    cfg = gv.manifest.builder.config or {}
    max_depth = cfg.get("depth")
    st = {s.state_id: s for s in gv.state_list}
    trans = [a for a in gv.action_list if a.kind in TRANSITION_KINDS]

    # ── frontier: 도착 모름 사유, 깊이별
    reasons = Counter()
    by_depth: dict = defaultdict(lambda: {"states": 0, "transitions": 0, "unknown": Counter()})
    for s in gv.state_list:
        by_depth[s.depth]["states"] += 1
    for a in trans:
        d = st[a.src_state].depth if a.src_state in st else None
        by_depth[d]["transitions"] += 1
        r = refined_reason(a, d, max_depth)
        if r:
            reasons[r] += 1
            by_depth[d]["unknown"][r] += 1
    n_t = len(trans)
    offsite = sum(reasons[r] for r in ("off_site", "new_tab", "auth_boundary"))
    groups = Counter()
    for r, n in reasons.items():
        groups[REASON_GROUP.get(r, "other")] += n
    budget = groups["unvisited_budget"]
    frontier = {
        "transitions": n_t, "unknown": sum(reasons.values()), "unknown_rate": _rate(sum(reasons.values()), n_t),
        "unknown_rate_excl_offsite": _rate(sum(reasons.values()) - offsite, n_t - offsite),
        "by_reason": dict(reasons.most_common()), "by_group": dict(groups.most_common()),
        "budget_frontier_share": _rate(budget, n_t - offsite),
        "by_depth": {str(k): {"states": v["states"], "transitions": v["transitions"],
                              "unknown": sum(v["unknown"].values()), "by_reason": dict(v["unknown"].most_common())}
                     for k, v in sorted(by_depth.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))},
    }

    # ── interaction: 상호작용 뒤에만 보이는 것
    inplace_states = inplace_ids(gv)
    kinds = Counter(ui_kind(s) if s.state_id in inplace_states else "page" for s in gv.state_list)
    in_inplace = [a for a in trans if a.src_state in inplace_states]
    openers = [a for a in trans if (a.dst_state and a.dst_state in inplace_states and a.dst_state != a.src_state
                                    and st[a.dst_state].url_template == st[a.src_state].url_template)
               or a.dst_unknown_reason == "inferred_inplace" or a.kind == "hover"]
    unresolved = [a for a in openers if a.dst_state is None]
    # 같은 여는 요소(role + 마스킹 이름)가 어느 화면에서든 한 번 열렸으면 그 결과는 지도에 있다(빌더는 공통 메뉴 결과를 화면마다 복사 안 함)
    el_of = lambda a: (a.locator.role if a.locator else a.kind, M.mask_text(a.locator.name) if a.locator and a.locator.name else a.action_id)  # noqa: E731
    el_open = defaultdict(bool)
    for a in openers:
        el_open[el_of(a)] |= a.dst_state is not None
    interaction = {
        "states_by_kind": dict(kinds.most_common()), "inplace_state_share": _rate(len(inplace_states), len(gv.state_list)),
        "transitions_only_after_interaction": len(in_inplace),
        "transitions_only_after_interaction_share": _rate(len(in_inplace), n_t),
        "opener_actions": len(openers), "opener_unresolved": len(unresolved),
        "opener_unresolved_share": _rate(len(unresolved), len(openers)),
        "opener_elements": len(el_open), "opener_elements_unresolved": sum(not v for v in el_open.values()),
        "interaction_unresolved_share": _rate(sum(not v for v in el_open.values()), len(el_open)),
        "builder_counters": {k: (metrics.get("counters") or {}).get(k, 0)
                             for k in ("inplace_not_repeated", "inplace_budget_skipped", "scroll_appended", "occluded_candidates")},
    }

    # ── templates: 단어 칸 '*' (형제 화면 과병합 노출)
    pages = [s for s in gv.state_list if s.state_id not in inplace_states]
    suspect = sorted({s.url_template for s in pages if word_wildcard(s)})
    templates = {
        "page_states": len(pages), "url_templates": len({s.url_template for s in gv.state_list}),
        "wildcard_states": sum("*" in s.url_template for s in pages),
        "suspect_word_wildcard_states": sum(word_wildcard(s) for s in pages),
        "suspect_template_share": _rate(sum(word_wildcard(s) for s in pages), len(pages)),
        "suspect_templates": suspect[:20],
        "collection_item_actions": sum(1 for a in trans if a.param_slot is not None),
    }

    # ── reach: entry에서 지도 경로로
    G = M.to_networkx(gv)
    entries = [s.state_id for s in gv.state_list if s.entry]
    reach = set()
    for e in entries:
        reach |= {e} | set(_desc(G, e))
    vm = metrics.get("validator_metrics") or {}
    reach_info = {"states": len(gv.state_list), "reachable_from_entry": len(reach),
                  "reachable_share": _rate(len(reach), len(gv.state_list)),
                  "cap_hits": metrics.get("cap_hits") or [], "build_status": gv.manifest.build_status,
                  "doc_loads": gv.manifest.build_cost.page_loads, "clicks": gv.manifest.build_cost.clicks}
    risk = {"yes": sum(a.risk.irreversible == "yes" for a in trans),
            "unknown": sum(a.risk.irreversible == "unknown" for a in trans),
            "risky_skipped": reasons.get("not_executed_risky", 0) + reasons.get("post_navigation", 0)}
    out = {"format": CARD_FORMAT, "site": gv.manifest.site, "version_id": gv.manifest.version_id,
           "builder": {k: cfg.get(k) for k in ("depth", "max_states", "max_clicks", "max_page_loads", "loads", "safe_forms",
                                               "word_templates")}
           | {"tool_version": gv.manifest.builder.tool_version},
           "frontier": frontier, "interaction": interaction, "templates": templates, "reach": reach_info,
           "risk": risk, "validator_unknown_dst_rate": vm.get("unknown_dst_rate")}
    out["gate_proposal"] = gate_proposal(out)
    return out


def _desc(G, src) -> set:
    import networkx as nx
    H = nx.DiGraph((u, v) for u, v in G.edges() if u != v)
    H.add_nodes_from(G.nodes)
    return nx.descendants(H, src) if src in H else set()


def gate_proposal(c: dict) -> dict:
    """문턱 제안값으로 이 카드를 검사(지금 게이트에는 안 씀). 값이 None(분모 0)이면 통과로 본다."""
    P = GATE_PROPOSAL
    checks = [
        ("unknown_rate_excl_offsite", c["frontier"]["unknown_rate_excl_offsite"], "<=", P["max_unknown_rate_excl_offsite"]),
        ("budget_frontier_share", c["frontier"]["budget_frontier_share"], "<=", P["max_budget_frontier_share"]),
        ("suspect_template_share", c["templates"]["suspect_template_share"], "<=", P["max_suspect_template_share"]),
        ("interaction_unresolved_share", c["interaction"]["interaction_unresolved_share"], "<=",
         P["max_interaction_unresolved_share"]),
        ("reachable_share", c["reach"]["reachable_share"], ">=", P["min_reachable_share"]),
    ]
    rows = []
    for name, v, op, thr in checks:
        ok = v is None or (v <= thr if op == "<=" else v >= thr)
        rows.append({"check": name, "value": v, "op": op, "threshold": thr, "ok": ok})
    return {"enforced": False, "checks": rows, "would_pass": all(r["ok"] for r in rows)}


def write_card(vdir: str | Path) -> Path:
    """버전 디렉터리에 completeness.json(content_hash 밖의 추가 파일, build_metrics.json처럼)."""
    vdir = Path(vdir)
    c = card(M.load_version(vdir))
    p = vdir / "completeness.json"
    p.write_text(json.dumps(c, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return p


def summary(c: dict) -> dict:
    """파이프라인 실행 기록(pipeline/reports/<run_id>.json·.md, runs.jsonl)에 넣는 카드 요약. 게이트는 이 값을 안 본다."""
    gp = c["gate_proposal"]
    return {"format": c["format"], "would_pass_proposal": gp["would_pass"], "enforced": gp["enforced"],
            "failed_proposal_checks": [r["check"] for r in gp["checks"] if not r["ok"]],
            "unknown_rate_excl_offsite": c["frontier"]["unknown_rate_excl_offsite"],
            "budget_frontier_share": c["frontier"]["budget_frontier_share"],
            "suspect_template_share": c["templates"]["suspect_template_share"],
            "interaction_unresolved_share": c["interaction"]["interaction_unresolved_share"],
            "reachable_share": c["reach"]["reachable_share"], "states": c["reach"]["states"],
            "doc_loads": c["reach"]["doc_loads"], "cap_hits": c["reach"]["cap_hits"]}


def extra_file_entry(vdir: str | Path, p: str | Path) -> dict:
    """버전 디렉터리 안 추가 파일 하나의 기록: 사이트 디렉터리 기준 상대 경로 + sha256(content_hash 밖이라 따로 고정)."""
    import hashlib
    vdir, p = Path(vdir), Path(p)
    return {"path": f"{vdir.name}/{p.relative_to(vdir).as_posix()}", "format": CARD_FORMAT,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest()[:16], "in_content_hash": False, "gate_input": False}


def table(cards: list[dict]) -> str:
    """카드 여러 장 → 한 줄씩 마크다운 표."""
    def f(x):
        return "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))
    L = ["| 사이트 | 버전 | 상태 | 문서 로드 | cap | 도착 모름(사이트 안) | 예산 frontier | 위험 건너뜀 | 상호작용 뒤 상태 | 여는 행동 결과 모름 | 단어 '*' 상태 | entry 도달 | 게이트 제안 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cards:
        fr, it, tp, rc = c["frontier"], c["interaction"], c["templates"], c["reach"]
        L.append(f"| {c['site']} | {c['version_id']} | {rc['states']} | {rc['doc_loads']} | {','.join(rc['cap_hits']) or '-'} "
                 f"| {f(fr['unknown_rate_excl_offsite'])} | {f(fr['budget_frontier_share'])} | {c['risk']['risky_skipped']} "
                 f"| {f(it['inplace_state_share'])} | {f(it['interaction_unresolved_share'])} | {f(tp['suspect_template_share'])} "
                 f"| {f(rc['reachable_share'])} | {'통과' if c['gate_proposal']['would_pass'] else '미달: ' + ', '.join(r['check'] for r in c['gate_proposal']['checks'] if not r['ok'])} |")
    return "\n".join(L)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="지도 완전성 카드(지도만)")
    ap.add_argument("vdirs", nargs="+", help="버전 디렉터리 또는 사이트 디렉터리(ACTIVE)")
    ap.add_argument("--write", action="store_true", help="버전 디렉터리에 completeness.json 쓰기")
    a = ap.parse_args(argv)
    cards = []
    for v in a.vdirs:
        p = Path(v)
        if (p / "ACTIVE").exists():
            p = M.resolve_active(p)
        if a.write:
            print(write_card(p))
        cards.append(card(M.load_version(p)))
    print(table(cards))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
