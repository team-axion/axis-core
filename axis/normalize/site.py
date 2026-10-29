"""
사이트 단위 정규화 — 여러 페이지의 raw AX tree → site.norm.json

페이지 하나만 봐서는 알 수 없는 것을 여기서 결정한다.
  1. 별칭 병합   : rel=canonical이 같으면 같은 페이지. canonical이 없으면 내용·제목이 완전히 같을 때만.
                   사이트맵에 리다이렉트로 기록된 URL도 최종 페이지의 별칭.
  2. 제외        : 4xx·5xx 응답, 다른 사이트로 리다이렉트된 페이지.
  3. 공통 요소   : 페이지의 chrome_df 비율 이상에 나오는 특징·요소 = 사이트 공통(헤더·메뉴·푸터).
  4. URL 템플릿  : 값만 바뀌는 경로 위치를 * 로 (/products/*).
  5. 템플릿 군집 : 같은 URL 템플릿이면 기능 요소 구성으로, 다르면 구조가 사실상 같을 때만 묶는다.
  6. 링크 대상   : 요소 href → URL 정규화 → 별칭 해석 → 대상 Page. 같은 페이지 안이면 in_page.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..crawl.urls import page_key, same_site, site_of, url_templates
from .page import FUNCTIONAL, normalize_page, short_hash

SITE_CONFIG = {
    "chrome_df": 0.6,        # 이 비율 이상의 페이지에 나오면 사이트 공통
    "chrome_min_pages": 3,   # 페이지가 이보다 적으면 공통 판정을 하지 않음
    "tau_roles": 0.7,        # 템플릿 병합(같은 URL 템플릿): 기능 요소 역할 구성의 겹침 계수 ≥ 이 값
    "tau_tmpl": 0.8,         # 위치 판정: 그래프에 없는 페이지를 템플릿으로 판정할 때 tmpl Jaccard 기준
    "tau_tmpl_strict": 0.95, # URL 템플릿이 달라도 tmpl Jaccard가 이 값 이상이면 병합
    "min_tmpl_feats": 3,     # 특징이 이보다 적은 페이지는 URL 템플릿이 같을 때만 묶음
    "template_common": 0.5,  # 템플릿 페이지의 이 비율 이상에 있는 요소 = scope template
    "tau_locate": 0.6,       # 위치 판정: 콘텐츠 유사도가 이 값 미만이면 content_changed
}


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 1.0


def overlap(a, b) -> float:
    """겹침 계수 |A∩B| / min(|A|,|B|) — 한쪽이 다른 쪽의 부분집합이면 1 (옵션이 더 있는 상품 등)."""
    a, b = set(a), set(b)
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def functional(feats) -> set:
    """역할 특징 중 기능 요소(버튼·입력창·선택…, 링크·목록·제목·이미지 제외)만."""
    return {f for f in feats if f.rsplit("/", 1)[-1] in FUNCTIONAL}


def same_type(a: dict, b: dict, cfg: dict) -> bool:
    """두 페이지가 같은 템플릿인가.
    같은 URL 템플릿: 공통 제외 역할 구조 중 '기능 요소'의 구성을 비교한다.
        - 둘 다 기능 요소가 없으면(글·링크만 있는 문서) 같은 유형
        - 한쪽에만 있으면(문서 vs 폼) 다른 유형
        - 둘 다 있으면 겹침 계수 ≥ tau_roles → 옵션 유무·품절 같은 변형은 같은 유형
    다른 URL 템플릿: 이름 포함 tmpl Jaccard ≥ tau_tmpl_strict (구조가 사실상 같을 때만)."""
    if a["url_template"] == b["url_template"]:
        fa, fb = functional(a["content_roles"]), functional(b["content_roles"])
        if not fa or not fb:
            return not fa and not fb
        return overlap(fa, fb) >= cfg["tau_roles"]
    if min(len(a["content_tmpl"]), len(b["content_tmpl"])) < cfg["min_tmpl_feats"]:
        return False
    return jaccard(a["content_tmpl"], b["content_tmpl"]) >= cfg["tau_tmpl_strict"]


class UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


# ───────────────────────── build ─────────────────────────
def build_site(raws: list[dict], sitemap: dict | None = None, cfg: dict | None = None) -> dict:
    cfg = {**SITE_CONFIG, **(cfg or {})}
    # 대상 사이트 = 정상 응답 페이지가 가장 많은 사이트. 다른 사이트로 리다이렉트된 것(로그인 서비스 등)과
    # 4xx·5xx 응답은 그래프에서 뺀다.
    ok = [r for r in raws if (r.get("status") or 200) < 400]
    site = Counter(site_of(r.get("finalUrl") or r.get("url", "")) for r in (ok or raws)).most_common(1)[0][0]
    snaps, skipped = [], []
    seen_keys = set()
    for raw in raws:
        fu = raw.get("finalUrl") or raw.get("url", "")
        st = raw.get("status") or 200
        if st >= 400 or site_of(fu) != site:
            skipped.append({"url": raw.get("url"), "final_url": fu, "status": raw.get("status"),
                            "reason": "status" if st >= 400 else "off_site"})
            continue
        p = normalize_page(raw)
        p["key"] = page_key(p["final_url"]) or p["final_url"]
        if p["key"] in seen_keys:
            continue                         # 같은 URL 중복 스냅샷은 첫 번째만
        seen_keys.add(p["key"])
        ck = page_key(p["canonical"]) if p["canonical"] else None
        p["canonical_key"] = ck if ck and same_site(ck, p["key"]) else None
        snaps.append(p)
    if not snaps:
        raise ValueError("페이지가 없습니다")

    # 1) 별칭 병합
    uf = UF()
    for p in snaps:
        uf.find(p["key"])
        if p["canonical_key"]:
            uf.union(p["canonical_key"], p["key"])
    by_content = defaultdict(list)
    for p in snaps:
        if not p["canonical_key"]:
            by_content[(p["content_hash"], p["title"])].append(p["key"])
    for keys in by_content.values():
        for k in keys[1:]:
            uf.union(keys[0], k)
    groups = defaultdict(list)
    for p in snaps:
        groups[uf.find(p["key"])].append(p)
    alias_of = {}                           # 아무 URL 키 → 대표 키
    pages = []
    for members in groups.values():
        cks = [m["canonical_key"] for m in members if m["canonical_key"]]
        rep_key = Counter(cks).most_common(1)[0][0] if cks else min((m["key"] for m in members), key=len)
        primary = next((m for m in members if m["key"] == rep_key), members[0])
        keys = sorted({m["key"] for m in members} | set(cks))
        for k in keys:
            alias_of[k] = rep_key
        primary["rep_key"] = rep_key
        primary["aliases"] = [k for k in keys if k != rep_key]
        primary["alias_by"] = "canonical" if cks else ("content" if len(members) > 1 else None)
        pages.append(primary)
    pages.sort(key=lambda p: p["rep_key"])
    n = len(pages)
    for p in pages:
        p["id"] = "P_" + short_hash(p["rep_key"], 10)
    id_of = {p["rep_key"]: p["id"] for p in pages}

    # 2) 공통(chrome) 특징·요소
    thr = max(2, math.ceil(cfg["chrome_df"] * n)) if n >= cfg["chrome_min_pages"] else math.inf
    df_s, df_t, df_r, df_e = Counter(), Counter(), Counter(), Counter()
    for p in pages:
        df_s.update(set(p["struct"]))
        df_t.update(set(p["tmpl"]))
        df_r.update(set(p["roles"]))
        df_e.update({e["key"] for e in p["elements"]})
    chrome_s = {f for f, c in df_s.items() if c >= thr}
    chrome_t = {f for f, c in df_t.items() if c >= thr}
    chrome_r = {f for f, c in df_r.items() if c >= thr}
    chrome_e = {k for k, c in df_e.items() if c >= thr}
    for p in pages:
        p["content_struct"] = [f for f in p["struct"] if f not in chrome_s]
        p["content_tmpl"] = [f for f in p["tmpl"] if f not in chrome_t]
        p["content_roles"] = [f for f in p["roles"] if f not in chrome_r]

    # 3) URL 템플릿
    ut = url_templates([p["rep_key"] for p in pages])
    for p in pages:
        p["url_template"] = ut[p["rep_key"]]

    # 4) 템플릿 군집
    tuf = UF()
    first = {}
    for p in pages:
        small = len(p["content_tmpl"]) < cfg["min_tmpl_feats"]
        g = (short_hash("\n".join(p["content_tmpl"])), p["url_template"] if small else "")
        tuf.find(p["id"])
        if g in first:
            tuf.union(first[g], p["id"])
        else:
            first[g] = p["id"]
    reps = [p for p in pages if first.get((short_hash("\n".join(p["content_tmpl"])),
            p["url_template"] if len(p["content_tmpl"]) < cfg["min_tmpl_feats"] else "")) == p["id"]]
    for i, a in enumerate(reps):
        for b in reps[i + 1:]:
            if same_type(a, b, cfg):
                tuf.union(a["id"], b["id"])
    clusters = defaultdict(list)
    for p in pages:
        clusters[tuf.find(p["id"])].append(p)
    templates = []
    for members in sorted(clusters.values(), key=lambda m: (-len(m), m[0]["rep_key"])):
        uts = Counter(m["url_template"] for m in members)
        label_ut = uts.most_common(1)[0][0]
        path = label_ut.split("/", 1)[1] if "/" in label_ut else ""
        # 템플릿 공통 요소: 그 템플릿 페이지의 절반 이상에 있는 요소 (품절 상품엔 Add to Cart가 없어도 유형의 기능)
        cnt = Counter(k for m in members for k in {e["key"] for e in m["elements"]})
        need = max(2, math.ceil(cfg["template_common"] * len(members)))
        common = {k for k, c in cnt.items() if c >= need} - chrome_e if len(members) > 1 else set()
        tid = "T_" + short_hash("|".join(sorted(m["id"] for m in members)), 8)
        templates.append({
            "id": tid,
            "label": "/" + path if path else "/",
            "url_templates": sorted(uts),
            "size": len(members),
            "members": [m["id"] for m in members],
            "common_elements": sorted(common),
            "content_tmpl": sorted(set.intersection(*(set(m["content_tmpl"]) for m in members))),
        })
        for m in members:
            m["template"] = tid
            m["_tmpl_common"] = common

    # 리다이렉트 별칭: 사이트맵에 최종 URL이 다르게 기록된 URL은 그 최종 페이지의 별칭.
    # (크롤러는 리다이렉트된 URL의 AX를 최종 URL로 한 번만 저장하므로, 이게 없으면 그 URL을 가리키는
    #  링크가 '미수집'으로 남는다. 예: /collections/all/products/x → /products/x)
    if sitemap:
        rep_page = {p["rep_key"]: p for p in pages}
        for nd in sitemap.get("nodes", []):
            k = page_key(nd.get("url") or nd.get("id", ""))
            fk = page_key(nd.get("final_url") or "")
            if k and fk and k != fk and k not in alias_of and fk in alias_of and same_site(k, fk):
                alias_of[k] = alias_of[fk]
                pg = rep_page[alias_of[fk]]
                pg["aliases"].append(k)
                pg["alias_by"] = pg["alias_by"] or "redirect"

    # 5) 요소 scope, 링크 대상
    for p in pages:
        for e in p["elements"]:
            e["scope"] = ("global" if e["key"] in chrome_e
                          else "template" if e["key"] in p["_tmpl_common"] else "page")
            href = e.get("href")
            if not href:
                continue
            tk = page_key(href)
            if not tk:
                e["target"] = {"kind": "other", "href": href}       # mailto:, javascript: …
            elif not same_site(tk, p["rep_key"]):
                e["target"] = {"kind": "external", "url": tk}
            else:
                rk = alias_of.get(tk, tk)
                if rk == p["rep_key"]:
                    e["target"] = {"kind": "in_page", "url": href}
                    if e["interaction"] == "navigate":
                        e["interaction"] = "in_page"
                elif rk in id_of:
                    e["target"] = {"kind": "page", "page": id_of[rk], "url": rk}
                else:
                    e["target"] = {"kind": "uncrawled", "url": rk}

    # 사이트맵 정보 (선택)
    sm_info, missing = {}, []
    if sitemap:
        for nd in sitemap.get("nodes", []):
            k = page_key(nd.get("url") or nd.get("id", ""))
            if k:
                sm_info[k] = nd
        covered = set(alias_of)
        missing = sorted(k for k, nd in sm_info.items()
                         if k not in covered and page_key(nd.get("final_url") or "") not in covered
                         and nd.get("visited", True) and 200 <= (nd.get("status") or 0) < 300
                         and site_of(nd.get("final_url") or k) == site)

    out_pages = []
    for p in pages:
        sm = sm_info.get(p["rep_key"]) or next((sm_info[a] for a in p["aliases"] if a in sm_info), {})
        out_pages.append({
            "id": p["id"],
            "url": p["rep_key"],
            "aliases": p["aliases"],
            "alias_by": p["alias_by"],
            "title": p["title"],
            "template": p["template"],
            "url_template": p["url_template"],
            "depth": sm.get("depth"),
            "status": sm.get("status"),
            "stats": p["stats"],
            "ui": p["ui"],
            "content_struct": p["content_struct"],
            "content_tmpl": p["content_tmpl"],
            "content_roles": p["content_roles"],
            "elements": p["elements"],
            "text": p["text"],
        })

    el_all = [e for p in out_pages for e in p["elements"]]
    return {
        "site": site,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "axis-0.2",
        "config": cfg,
        "stats": {
            "snapshots": len(snaps), "skipped": len(skipped), "pages": n, "templates": len(templates),
            "alias_groups": sum(1 for p in out_pages if p["aliases"]),
            "elements": len(el_all),
            "elements_by_scope": dict(Counter(e["scope"] for e in el_all)),
            "elements_by_interaction": dict(Counter(e["interaction"] for e in el_all)),
            "chrome_threshold_pages": None if thr == math.inf else thr,
            "sitemap_pages_missing": len(missing),
        },
        "chrome": {"struct": sorted(chrome_s), "tmpl": sorted(chrome_t), "roles": sorted(chrome_r),
                   "elements": sorted(chrome_e)},
        "templates": templates,
        "pages": out_pages,
        "alias_map": alias_of,
        "missing_from_sitemap": missing,
        "skipped": skipped,
    }


# ───────────────────────── report ─────────────────────────
def report(site: dict) -> str:
    s = site["stats"]
    L = [f"# {site['site']} — {site['version']}",
         f"스냅샷 {s['snapshots']} (제외 {s.get('skipped', 0)}) → 페이지 {s['pages']} (별칭 그룹 {s['alias_groups']}), 템플릿 {s['templates']}",
         f"요소 {s['elements']}  scope {s['elements_by_scope']}",
         f"interaction {s['elements_by_interaction']}",
         f"공통 판정 기준: {s['chrome_threshold_pages']}페이지 이상  "
         f"(공통 특징 struct {len(site['chrome']['struct'])}, 요소 {len(site['chrome']['elements'])})", ""]
    pages = {p["id"]: p for p in site["pages"]}
    L.append("## 템플릿")
    for t in site["templates"]:
        L.append(f"- {t['id']} {t['label']}  ({t['size']}페이지, 템플릿 공통 요소 {len(t['common_elements'])})")
        for pid in t["members"]:
            p = pages[pid]
            al = f"  ← 별칭 {len(p['aliases'])}개({p['alias_by']})" if p["aliases"] else ""
            L.append(f"    · {p['url'].split('://', 1)[-1]}  \"{p['title']}\"{al}")
    if site.get("skipped"):
        L += ["", f"## 제외된 스냅샷 {len(site['skipped'])} (다른 사이트로 이동 / 오류 응답)"]
        L += [f"- {x['status']} {x['url']} → {x['final_url'][:80]}" for x in site["skipped"]]
    if site["missing_from_sitemap"]:
        L += ["", f"## 사이트맵에 있으나 수집 안 된 페이지 {len(site['missing_from_sitemap'])}"]
        L += [f"- {u}" for u in site["missing_from_sitemap"]]
    return "\n".join(L)


# ───────────────────────── 입출력 ─────────────────────────
def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def load_raws(d: Path) -> list[dict]:
    files = sorted(f for f in d.rglob("*.json") if f.name != "index.json" and not f.name.endswith(".norm.json"))
    raws = []
    for f in files:
        r = load_json(f)
        if isinstance(r, dict) and "frames" in r:
            raws.append(r)
    return raws
