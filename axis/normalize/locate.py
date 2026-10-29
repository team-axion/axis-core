"""
실행 중 위치 판정 — 지금 화면 스냅샷이 그래프의 어디인지

locate(site, raw)          : 사이트 정규화 결과 기준으로 Page / 템플릿 / UI 상태 차이를 판정 (안내 단계에서 사용)
compare_states(raw_a, raw_b): 그래프 없이 두 스냅샷이 같은 화면 상태인지 (same / uncertain / different)
"""
from __future__ import annotations

from ..crawl.urls import page_key, url_matches
from .page import normalize_page
from .site import functional, jaccard, overlap, same_type

STATE_CONFIG = {
    "tau_same": 0.85,        # struct Jaccard ≥ 이 값이면 같은 상태
    "tau_uncertain": 0.60,   # 이 값 이상이면 uncertain (LLM 판정 등에 넘길 구간)
}


def ui_diff(a: dict, b: dict) -> list[str]:
    """두 UI 상태의 차이. 비어 있으면 같은 UI 상태."""
    diffs = []
    if a["overlays"] != b["overlays"]:
        diffs.append("overlay: " + ", ".join(sorted(set(a["overlays"]) ^ set(b["overlays"]))))
    ka, kb = a["state_keys"], b["state_keys"]
    ch = sorted(k for k in ka.keys() | kb.keys() if ka.get(k) != kb.get(k))
    if ch:
        diffs.append("state: " + ", ".join(ch[:5]) + (" …" if len(ch) > 5 else ""))
    if a["selection"] != b["selection"]:
        diffs.append("selection: " + ", ".join(sorted(set(a["selection"]) ^ set(b["selection"]))))
    return diffs


def _in_overlay(feat: str) -> bool:
    ctx = feat.split("/", 1)[0]
    return ">dialog" in ctx or ">alertdialog" in ctx


def locate(site: dict, raw: dict) -> dict:
    """지금 화면 스냅샷이 그래프의 어느 Page/템플릿인지, 저장된 상태와 UI가 다른지."""
    cfg = site["config"]
    p = normalize_page(raw)
    chrome_s, chrome_t = set(site["chrome"]["struct"]), set(site["chrome"]["tmpl"])
    # 모달·다이얼로그 안의 특징은 콘텐츠 비교에서 뺀다 (UI 상태 차이는 ui_diff가 따로 보고)
    cs = [f for f in p["struct"] if f not in chrome_s and not _in_overlay(f)]
    ct = [f for f in p["tmpl"] if f not in chrome_t]
    keys = [k for k in (page_key(p["final_url"]), page_key(p["canonical"]) if p["canonical"] else None) if k]
    rep = next((site["alias_map"][k] for k in keys if k in site["alias_map"]), None)
    page = next((x for x in site["pages"] if x["url"] == rep), None) if rep else None
    if page:
        sim = jaccard(cs, [f for f in page["content_struct"] if not _in_overlay(f)])
        diffs = ui_diff(page["ui"], p["ui"])
        return {"match": "page", "page": page["id"], "url": page["url"], "template": page["template"],
                "content_similarity": round(sim, 3),
                "content_changed": sim < cfg["tau_locate"],
                "ui_same": not diffs, "ui_diff": diffs}
    # 그래프에 없는 URL: URL 템플릿이 맞는 템플릿 중 역할 구조가 겹치는 것 → 없으면 tmpl 유사도
    cand = {"url_template": None, "content_roles": [f for f in p["roles"] if f not in set(site["chrome"].get("roles", []))],
            "content_tmpl": ct}
    k0 = keys[0] if keys else ""
    pages_by_id = {x["id"]: x for x in site["pages"]}
    for t in site["templates"]:
        for pid in t["members"]:
            pg = pages_by_id[pid]
            if url_matches(k0, pg["url_template"]):
                cand["url_template"] = pg["url_template"]
                if same_type(cand, pg, cfg):
                    return {"match": "template", "template": t["id"], "label": t["label"], "by": "url+roles",
                            "score": round(overlap(functional(cand["content_roles"]), functional(pg["content_roles"])), 3), "ui_diff": []}
    best, best_j = None, 0.0
    for t in site["templates"]:
        for pid in t["members"]:
            j = jaccard(ct, pages_by_id[pid]["content_tmpl"])
            if j > best_j:
                best, best_j = t, j
    if best and best_j >= cfg["tau_tmpl"]:
        return {"match": "template", "template": best["id"], "label": best["label"], "by": "tmpl",
                "score": round(best_j, 3), "ui_diff": []}
    return {"match": "none", "best_template": best and best["id"], "score": round(best_j, 3)}


def _main_collections(struct) -> set:
    """본문(main) 안 반복 목록의 위치. 목록이 생기거나 사라지면 다른 상태 (빈 메일함 등)."""
    return {f.split("/ITEM[", 1)[0] for f in struct if "/ITEM[" in f and ">main" in f.split("/", 1)[0]}


def compare_states(a: dict, b: dict, cfg: dict | None = None) -> dict:
    """두 스냅샷(raw 또는 normalize_page 결과)이 같은 화면 상태인가.
    판정 순서: UI 상태(오버레이·상태 속성·선택 위치) → 본문 목록 유무 → 구조 유사도.
    URL은 보지 않는다 (같은 템플릿의 다른 인스턴스·페이지 번호 차이는 같은 상태)."""
    cfg = {**STATE_CONFIG, **(cfg or {})}
    na = a if "struct" in a else normalize_page(a)
    nb = b if "struct" in b else normalize_page(b)
    diffs = ui_diff(na["ui"], nb["ui"])
    if diffs:
        return {"verdict": "different", "by": diffs[0].split(":", 1)[0], "detail": diffs}
    ca, cb = _main_collections(na["struct"]), _main_collections(nb["struct"])
    if ca != cb:
        return {"verdict": "different", "by": "main_collection", "detail": sorted(ca ^ cb)}
    j = jaccard(na["struct"], nb["struct"])
    v = "same" if j >= cfg["tau_same"] else "uncertain" if j >= cfg["tau_uncertain"] else "different"
    return {"verdict": v, "by": "jaccard", "score": round(j, 4)}
