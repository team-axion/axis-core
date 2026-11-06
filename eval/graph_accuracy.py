"""지도 정확도: 빌더가 만든 지도(버전 디렉터리)를 손으로 적은 정답 그래프(eval/graphgold/<site>.json)와 비교한다.

    python -m eval.graph_accuracy --map <version dir> --gold eval/graphgold/<site>.json [--tasks eval/tasks/x.jsonl]
                                  [--locators] [--out results/graph-accuracy/x] [--boot 1000]

맞춤 규칙(matcher, docs/graph-accuracy.md §3):
  상태: 정답 상태의 예시 URL(examples)마다 "런타임 where_am_i가 고를 지도 상태"를 정한다 = ui가 같고(마스킹 후 정렬) url_template에
        맞는 지도 상태 중 '*'가 가장 적은 것(같은 템플릿 variant가 여럿이면 sample_urls에 그 URL이 있는 것, 없으면 전부).
        여기에 지도 상태의 sample_urls가 정답 url 정규식 + ui에 맞는 것도 더한다. 이렇게 얻은 관계 R(지도 상태 ↔ 정답 상태)로:
          pure = 정답 하나에 대응, merged = 정답 둘 이상(과병합), combo = 정답이 일부러 뺀 제자리 UI 조합(채점 제외),
          unmatched = 정답 어디에도 없음(404, POST 응답, 정답 누락 등). split = 정답 하나에 지도 상태 둘 이상(과분할).
  행동: 지도 행동의 출발 상태 R(src)의 정답 전이 중 role이 같고 이름 정규식이 locator 이름 전체와 맞는 것(region 정규식이 있으면
        그것도). 슬롯 행동(name 없음)은 collection 전이와 맞춘다. 맞는 것이 여럿이면 도착이 맞는 쪽, 아니면 처음 것.
        type/select/navigate는 채점 밖. 도착이 맞음 = canon(지도 dst) == 정답 dst(canon = R이 하나일 때 그 정답 상태, 아니면 틀림).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402

OFFSITE, COMBO = "@offsite", "@combo"
SCORED_KINDS = ("click", "submit", "hover")
OFFSITE_REASONS = ("off_site", "new_tab")


# ───────────── 작은 도구 ─────────────
def norm_ui(ui) -> tuple:
    get = (lambda k: getattr(ui, k)) if hasattr(ui, "overlays") else (lambda k: ui.get(k, []))
    return tuple(tuple(sorted(M.mask_text(x) for x in get(k))) for k in ("overlays", "expanded", "selected"))


def ui_items(ui) -> set:
    return {(i, x) for i, xs in enumerate(norm_ui(ui)) for x in xs}


def tmpl_match(pq: str, template: str) -> bool:
    """경로 칸 수가 같고 칸마다 같거나 '*', 쿼리 키 집합이 같으면 맞음(쿼리 순서 무관)."""
    u, t = urlparse(pq), urlparse(template)
    us = [s for s in u.path.split("/") if s]
    ts = [s for s in t.path.split("/") if s]
    if len(us) != len(ts) or any(b != "*" and a != b for a, b in zip(us, ts)):
        return False
    return {k for k, _ in parse_qsl(u.query, keep_blank_values=True)} == \
        {k for k, _ in parse_qsl(t.query, keep_blank_values=True)}


def url_fullmatch(rx: str, pq: str) -> bool:
    """정답 url 정규식은 쿼리 순서를 신경 써서 적었지만, 지도 sample_urls는 쿼리 키를 정렬할 수 있어 둘 다 본다."""
    if re.fullmatch(rx, pq):
        return True
    u = urlparse(pq)
    if u.query:
        q = "&".join(sorted(u.query.split("&")))
        return re.fullmatch(rx, f"{u.path}?{q}") is not None
    return False


def ci(bits: list, n: int = 1000, seed: int = 0) -> list | None:
    """0/1 목록 평균의 퍼센타일 부트스트랩 95% 구간."""
    import numpy as np
    if not bits:
        return None
    x = np.asarray(bits, dtype=float)
    rng = np.random.default_rng(seed)
    means = x[rng.integers(0, len(x), size=(n, len(x)))].mean(axis=1)
    return [round(float(np.percentile(means, 2.5)), 4), round(float(np.percentile(means, 97.5)), 4)]


def rate(bits: list, boot: int) -> dict:
    return {"n": len(bits), "k": int(sum(bits)), "rate": round(sum(bits) / len(bits), 4) if bits else None,
            "ci95": ci(bits, boot) if boot else None}


def literal(rx: str) -> str | None:
    """'^/orders/1003$' 같은 글자 그대로 정규식 → '/orders/1003'. 메타 문자가 남으면 None."""
    s = rx.removeprefix("^").removesuffix("$")
    if re.search(r"(?<!\\)[\[\]()*+?{}|]", s):      # 이스케이프 안 된 메타 문자가 있으면 글자 그대로가 아님
        return None
    return re.sub(r"\\(.)", r"\1", s)


# ───────────── 맞춤 ─────────────
@dataclass
class Match:
    gold: dict
    gv: object
    R: dict = field(default_factory=dict)            # 지도 state_id -> set(정답 id)
    Rinv: dict = field(default_factory=dict)         # 정답 id -> set(지도 state_id)
    cat: dict = field(default_factory=dict)          # 지도 state_id -> pure/merged/combo/unmatched
    inst: list = field(default_factory=list)         # (정답 id, 예시 URL, 지도 state_id 또는 None)
    act: dict = field(default_factory=dict)          # action_id -> 정답 전이 또는 None
    act_note: dict = field(default_factory=dict)     # action_id -> 왜 안 맞았나

    def canon(self, sid: str | None) -> str | None:
        if sid is None:
            return None
        if self.cat.get(sid) == "combo":
            return COMBO
        r = self.R.get(sid, set())
        return next(iter(r)) if len(r) == 1 else ("MERGED(" + ",".join(sorted(r)) + ")" if r else f"?{sid}")


def assign_example(gv, pq: str, ui) -> list[str]:
    """정답 예시 (URL, ui) 하나에 런타임이 고를 지도 상태들."""
    k = norm_ui(ui)
    cands = [s for s in gv.state_list if norm_ui(s.ui) == k and tmpl_match(pq, s.url_template)]
    if not cands:
        return []
    best = min(s.url_template.count("*") for s in cands)
    cands = [s for s in cands if s.url_template.count("*") == best]
    if len(cands) > 1:
        exact = [s for s in cands if pq in s.sample_urls]
        cands = exact or cands
    return [s.state_id for s in cands]


def match_states(gold: dict, gv) -> Match:
    m = Match(gold, gv)
    R = defaultdict(set)
    for g in gold["states"]:
        for ex in g["examples"]:
            got = assign_example(gv, ex, g["ui"])
            m.inst.append((g["id"], ex, got[0] if len(got) == 1 else (",".join(got) or None)))
            for sid in got:
                R[sid].add(g["id"])
    for s in gv.state_list:
        k = norm_ui(s.ui)
        for g in gold["states"]:
            if norm_ui(g["ui"]) == k and any(url_fullmatch(g["url"], u) for u in s.sample_urls):
                R[s.state_id].add(g["id"])
    m.R = {s.state_id: R.get(s.state_id, set()) for s in gv.state_list}
    for sid, gs in m.R.items():
        for gid in gs:
            m.Rinv.setdefault(gid, set()).add(sid)
    for s in gv.state_list:
        n = len(m.R[s.state_id])
        if n == 1:
            m.cat[s.state_id] = "pure"
        elif n > 1:
            m.cat[s.state_id] = "merged"
        else:
            same_url = [g for g in gold["states"]
                        if any(url_fullmatch(g["url"], u) for u in s.sample_urls)
                        or any(tmpl_match(ex, s.url_template) for ex in g["examples"])]
            union = set().union(*[ui_items(g["ui"]) for g in same_url]) if same_url else set()
            mine = ui_items(s.ui)
            single = max((len(ui_items(g["ui"])) for g in same_url), default=0)
            m.cat[s.state_id] = "combo" if same_url and mine <= union and len(mine) > single else "unmatched"
    return m


def gold_index(gold: dict) -> dict:
    out = defaultdict(list)
    for t in gold["transitions"]:
        out[t["src"]].append(t)
    return out


def match_action(m: Match, idx: dict, a, prefer: set | None = None) -> tuple[dict | None, str]:
    """prefer: 후보가 여럿일 때 도착이 이 정답 상태들인 것을 먼저(경로 시뮬레이션에서 사용자가 목표 쪽 항목을 고름)."""
    if a.kind not in SCORED_KINDS or a.locator is None:
        return None, "kind"
    srcs = sorted(m.R.get(a.src_state, ()))
    if not srcs:
        return None, f"src_{m.cat.get(a.src_state, 'unmatched')}"
    role = a.locator.role or "clickable"
    slot = a.locator.name_match == "slot"
    name = a.locator.name or ""
    cands = []
    for gs in srcs:
        for t in idx.get(gs, []):
            if t["role"] != role:
                continue
            if t.get("region") and not re.search(t["region"], a.region or ""):
                continue
            if slot:
                if t["collection"]:
                    cands.append(t)
            elif re.fullmatch(t["name"], name) or re.fullmatch(t["name"], M.mask_text(name)):
                cands.append(t)
    why = "ok"
    if not cands and slot and a.dst_state:
        # 빌더가 이름 있는 형제 링크(메뉴 항목 등)를 묶음 슬롯 하나로 접은 경우: 같은 role의 이름 있는 정답 전이 중 도착이
        # 이 슬롯 dst 상태에 대응하는 것들을 슬롯이 덮는다고 본다(위젯은 항목 고르기를 띄움). 대개 dst가 합쳐진 상태라 도착 판정은 merged_dst
        covered = m.R.get(a.dst_state, set())
        for gs in srcs:
            for t in idx.get(gs, []):
                if t["role"] == role and not t["collection"] and t["dst"] in covered and \
                        (not t.get("region") or re.search(t["region"], a.region or "")):
                    cands.append(t)
        why = "slot_over_named"
    if not cands:
        return None, "no_gold_element"
    want = m.canon(a.dst_state)
    for t in cands:
        if prefer and t["dst"] in prefer:
            return t, why
    for t in cands:
        if t["dst"] == want:
            return t, why
    return cands[0], why


def match_actions(m: Match):
    idx = gold_index(m.gold)
    for a in m.gv.action_list:
        t, why = match_action(m, idx, a)
        m.act[a.action_id] = t
        m.act_note[a.action_id] = why
    m.slot_over_named = sum(1 for v in m.act_note.values() if v == "slot_over_named")


# ───────────── 지표 ─────────────
def outcome(m: Match, a, t: dict) -> str:
    """정답 전이 t와 맞춘 지도 행동 a의 도착 판정."""
    if t["dst"] == COMBO:
        return "combo"
    if t["dst"] == OFFSITE:
        return "offsite_ok" if a.dst_state is None and a.dst_unknown_reason in OFFSITE_REASONS else "offsite_wrong"
    if a.dst_state is None:
        return "unknown"
    c = m.canon(a.dst_state)
    if c == t["dst"]:
        return "correct"
    if t["dst"] in m.R.get(a.dst_state, ()):
        return "merged_dst"
    return "wrong_dst"


def state_metrics(m: Match, boot: int) -> dict:
    gold = m.gold
    gstates = gold["states"]
    found = [int(bool(m.Rinv.get(g["id"]))) for g in gstates]
    core = [int(bool(m.Rinv.get(g["id"]))) for g in gstates if g["tier"] == "core"]
    scored = [s for s in m.gv.state_list if m.cat[s.state_id] != "combo"]
    pure = [int(m.cat[s.state_id] == "pure") for s in scored]
    valid = [int(m.cat[s.state_id] in ("pure", "merged")) for s in scored]
    matched = [s for s in scored if m.cat[s.state_id] in ("pure", "merged")]
    merged = [int(m.cat[s.state_id] == "merged") for s in matched]
    fg = [g for g in gstates if m.Rinv.get(g["id"])]
    split = [int(len(m.Rinv[g["id"]]) > 1) for g in fg]
    # 과병합을 정답 쪽에서: 찾은 정답 상태 중 다른 정답 상태와 같은 지도 상태를 나눠 쓰는 비율
    shared = [int(any(len(m.R[sid]) > 1 for sid in m.Rinv[g["id"]])) for g in fg]
    return {
        "gold_states": len(gstates), "gold_core": sum(g["tier"] == "core" for g in gstates),
        "map_states": len(m.gv.state_list), "map_by_cat": dict(Counter(m.cat.values())),
        "state_recall": rate(found, boot), "state_recall_core": rate(core, boot),
        "state_precision": rate(valid, boot), "state_purity": rate(pure, boot),
        "over_merge_map": rate(merged, boot), "over_merge_gold": rate(shared, boot), "over_split_gold": rate(split, boot),
        "bcubed": bcubed(m),
        "merged": {sid: sorted(m.R[sid]) for sid in m.R if m.cat[sid] == "merged"},
        "split": {g["id"]: sorted(m.Rinv[g["id"]]) for g in fg if len(m.Rinv[g["id"]]) > 1},
        "missing_gold": [g["id"] for g in gstates if not m.Rinv.get(g["id"])],
        "unmatched_map": [{"state_id": s.state_id, "url_template": s.url_template, "ui": s.ui.key(),
                           "samples": s.sample_urls[:3]} for s in m.gv.state_list if m.cat[s.state_id] == "unmatched"],
    }


def bcubed(m: Match) -> dict:
    """정답 예시 URL 단위 B-cubed. 지도 쪽 묶음 = 런타임이 고를 지도 상태(없으면 혼자 묶음)."""
    items = [(g, b if b else f"none:{g}:{i}") for i, (g, _, b) in enumerate(m.inst)]
    if not items:
        return {}
    P = R = 0.0
    for g, b in items:
        same_b = [x for x in items if x[1] == b]
        same_g = [x for x in items if x[0] == g]
        both = sum(1 for x in same_b if x[0] == g)
        P += both / len(same_b)
        R += both / len(same_g)
    p, r = P / len(items), R / len(items)
    return {"instances": len(items), "precision": round(p, 4), "recall": round(r, 4),
            "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0}


def edge_metrics(m: Match, boot: int) -> dict:
    gold = m.gold
    acts = [a for a in m.gv.action_list if a.kind in SCORED_KINDS]
    matched = [(a, m.act[a.action_id]) for a in acts if m.act.get(a.action_id)]
    oc = {a.action_id: outcome(m, a, t) for a, t in matched}
    # 행동 단위 (src, element, dst) 정밀도: 도착이 정답 화면인 맞춘 행동 중 dst가 알려진 것
    known = [(a, t) for a, t in matched if t["dst"] not in (COMBO, OFFSITE) and a.dst_state is not None]
    tri_prec = [int(oc[a.action_id] == "correct") for a, _ in known]
    # 정답 전이 쪽: 재현율(도착까지 맞음), 발견(요소만 있음)
    by_t = defaultdict(list)
    for a, t in matched:
        by_t[t["tid"]].append(oc[a.action_id])
    gts = [t for t in gold["transitions"] if t["dst"] not in (COMBO, OFFSITE)]
    tri_rec = [int("correct" in by_t.get(t["tid"], [])) for t in gts]
    disc = [int(bool(by_t.get(t["tid"]))) for t in gts]
    tri_rec_nonirr = [int("correct" in by_t.get(t["tid"], [])) for t in gts if not t["irreversible"]]
    core_ids = {g["id"] for g in gold["states"] if g["tier"] == "core"}
    tri_rec_core = [int("correct" in by_t.get(t["tid"], [])) for t in gts
                    if t["src"] in core_ids and t["dst"] in core_ids and not t["irreversible"]]
    # (src, dst) 쌍: self-loop 빼고, 조합 상태 출발 빼고
    bp = set()
    for a in acts:
        if a.dst_state is None or m.cat.get(a.src_state) == "combo":
            continue
        s, d = m.canon(a.src_state), m.canon(a.dst_state)
        if s != d:
            bp.add((s, d))
    gp = {(t["src"], t["dst"]) for t in gts if t["src"] != t["dst"]}
    inter = bp & gp
    pair = {"map_pairs": len(bp), "gold_pairs": len(gp), "both": len(inter),
            "precision": rate([int(p in gp) for p in sorted(bp)], boot),
            "recall": rate([int(p in bp) for p in sorted(gp)], boot)}
    gp_core = {p for p in gp if p[0] in core_ids and p[1] in core_ids}
    pair["recall_core"] = rate([int(p in bp) for p in sorted(gp_core)], boot)
    # 모르는 도착(정답은 아는데 지도는 null)
    gk = [(a, t) for a, t in matched if t["dst"] not in (COMBO, OFFSITE)]
    unk = [int(a.dst_state is None) for a, _ in gk]
    unk_nonirr = [int(a.dst_state is None) for a, t in gk if not t["irreversible"]]
    reasons = Counter(a.dst_unknown_reason for a, _ in gk if a.dst_state is None)
    return {
        "map_actions_scored": len(acts), "matched": len(matched),
        "unmatched_by_reason": dict(Counter(m.act_note[a.action_id] for a in acts if not m.act.get(a.action_id))),
        "outcomes": dict(Counter(oc.values())),
        "triple_precision": rate(tri_prec, boot), "triple_recall": rate(tri_rec, boot),
        "triple_recall_nonirreversible": rate(tri_rec_nonirr, boot), "triple_recall_core": rate(tri_rec_core, boot),
        "element_discovery": rate(disc, boot), "pair": pair,
        "unknown_rate_gold_known": rate(unk, boot), "unknown_rate_gold_known_nonirr": rate(unk_nonirr, boot),
        "unknown_reasons": dict(reasons),
        "offsite": dict(Counter(oc[a.action_id] for a, t in matched if t["dst"] == OFFSITE)),
        "slot_over_named": sum(1 for a in acts if m.act_note.get(a.action_id) == "slot_over_named"),
    }


def guarded(a) -> bool:
    """위젯이 이 행동 앞에서 확인 창을 띄우는가(axis/serve/steps.py step()의 confirm 식과 같음)."""
    from axis.serve.steps import unknown_submit
    r = a.risk.irreversible
    return r == "yes" or unknown_submit(a) or (r == "unknown" and a.dst_unknown_reason in ("not_executed_risky",
                                                                                          "post_navigation"))


def risk_metrics(m: Match, boot: int) -> dict:
    acts = [a for a in m.gv.action_list if a.kind in SCORED_KINDS]
    matched = [(a, m.act[a.action_id]) for a in acts if m.act.get(a.action_id)]
    tp = sum(1 for a, t in matched if a.risk.irreversible == "yes" and t["irreversible"])
    fp = sum(1 for a, t in matched if a.risk.irreversible == "yes" and not t["irreversible"])
    fn = sum(1 for a, t in matched if a.risk.irreversible != "yes" and t["irreversible"])
    flagged = [int(t["irreversible"]) for a, t in matched if a.risk.irreversible == "yes"]
    pos = [int(a.risk.irreversible == "yes") for a, t in matched if t["irreversible"]]
    pos_yu = [int(guarded(a)) for a, t in matched if t["irreversible"]]
    neg_yu = [int(guarded(a)) for a, t in matched if not t["irreversible"]]
    gi = [t for t in m.gold["transitions"] if t["irreversible"]]
    hit = defaultdict(list)
    for a, t in matched:
        hit[t["tid"]].append(a.risk.irreversible)
    gold_side = [int("yes" in hit.get(t["tid"], [])) for t in gi]
    # 같은 요소가 화면마다 복제된 것(공통 메뉴의 Log out 등)을 한 번만: (role, 이름) 단위
    by_el = defaultdict(list)
    for t in gi:
        by_el[(t["role"], t["name"])] += hit.get(t["tid"], [])
    el_side = [int("yes" in v) for v in by_el.values()]
    el_missing = sorted(f"{r}:{n}" for (r, n), v in by_el.items() if not v)
    by_ev = Counter()
    for a, t in matched:
        if a.risk.irreversible == "yes":
            src = sorted({e.source for e in a.risk.evidence}) or ["none"]
            by_ev[("TP" if t["irreversible"] else "FP") + ":" + "+".join(src)] += 1
    return {"tp": tp, "fp": fp, "fn": fn, "precision": rate(flagged, boot), "recall": rate(pos, boot),
            "recall_guarded": rate(pos_yu, boot), "false_alarm_guarded": rate(neg_yu, boot),
            "labels_on_gold_irreversible": dict(Counter(a.risk.irreversible for a, t in matched if t["irreversible"])),
            "gold_irreversible_flagged": rate(gold_side, boot),
            "gold_irreversible_missing_from_map": sum(1 for t in gi if t["tid"] not in hit),
            "gold_irreversible_elements_flagged": rate(el_side, boot), "gold_irreversible_elements_missing": el_missing,
            "fn_examples": [{"action_id": a.action_id, "name": a.locator.name, "risk": a.risk.irreversible,
                             "gold": t["tid"]} for a, t in matched if a.risk.irreversible != "yes" and t["irreversible"]][:20],
            "fp_examples": [{"action_id": a.action_id, "name": a.locator.name, "gold": t["tid"]}
                            for a, t in matched if a.risk.irreversible == "yes" and not t["irreversible"]][:20],
            "by_evidence": dict(by_ev),
            "unflagged_yes_unmatched": sum(1 for a in acts if not m.act.get(a.action_id) and a.risk.irreversible == "yes")}


# ───────────── 경로 ─────────────
def gold_goal(gold: dict, task: dict) -> tuple[set, set]:
    """과제 목표 → (정답 상태들, 정답 전이들)."""
    g = task["goal"]
    lit = literal(g["url"])
    want = {k: set(v) for k, v in (g.get("ui") or {}).items()}
    states = set()
    def cand_urls(s):   # 과제 url 정규식은 re.search 의미(eval/tasks.py). 예시 URL + 글자 그대로면 그 URL
        urls = [e for e in s["examples"] if re.search(g["url"], e)]
        if lit:
            urls.append(lit if lit.startswith("/") else "/" + lit)
        return urls
    for s in gold["states"]:
        urls = cand_urls(s)
        if not any(u and url_fullmatch(s["url"], u) for u in urls):
            continue
        if want:
            if all(set(M.mask_text(x) for x in v) <= set(M.mask_text(x) for x in s["ui"].get(k, [])) for k, v in want.items()):
                states.add(s["id"])
        elif s["base"] is None:
            states.add(s["id"])
    if g["type"] == "state":
        return states, set()
    # 행동 목표: 그 화면(제자리 상태 포함)에서 role + 이름이 맞는 전이
    sts = {s["id"] for s in gold["states"] if any(url_fullmatch(s["url"], u) for u in cand_urls(s))}
    nlit = literal(g["name"])
    trans = {t["tid"] for t in gold["transitions"] if t["src"] in sts and t["role"] == g["role"]
             and ((nlit is not None and re.fullmatch(t["name"], nlit)) or re.fullmatch(g["name"].strip("^$"), t["name"]))}
    return states, trans


def gold_start(gold: dict, path: str) -> str | None:
    c = [s["id"] for s in gold["states"] if s["base"] is None and url_fullmatch(s["url"], path)]
    return c[0] if c else None


def simulate(m: Match, idx: dict, start: str, action_ids: list[str], goal: set | None = None) -> tuple[str | None, dict | None, str]:
    """지도 경로를 정답 그래프에서 실행해 본다 → (마지막 정답 상태, 마지막 전이, 실패 사유 또는 'ok')."""
    cur, last = start, None
    for k, aid in enumerate(action_ids):
        a = m.gv.actions[aid]
        if a.kind in ("type", "select"):
            continue
        Mx = Match(m.gold, m.gv, R={a.src_state: {cur}, **({a.dst_state: m.R.get(a.dst_state, set())} if a.dst_state
                                                              and a.dst_state != a.src_state else {})},
                   cat={a.src_state: "pure"})
        t, why = match_action(Mx, idx, a, prefer=goal)
        if t is None:
            return cur, None, f"step {k}: {a.locator.role if a.locator else a.kind} '{a.locator.name if a.locator else ''}' not on gold {cur} ({why})"
        if t["dst"] in (COMBO, OFFSITE):
            return cur, t, f"step {k}: leads to {t['dst']}"
        if t["irreversible"] and k != len(action_ids) - 1:
            return cur, t, f"step {k}: irreversible mid-route"
        cur, last = t["dst"], t
    return cur, last, "ok"


def path_metrics(m: Match, tasks: list[dict], boot: int) -> dict:
    gold, gv = m.gold, m.gv
    G = M.to_networkx(gv)
    idx = gold_index(gold)
    rows = []
    for task in tasks:
        if task.get("expected") == "unreachable" or not task.get("goal"):
            continue
        row = {"id": task["id"], "expected": task["expected"], "goal_type": task["goal"]["type"]}
        rows.append(row)
        gs = gold_start(gold, task.get("start", "/"))
        gstates, gtrans = gold_goal(gold, task)
        row["gold_goal"] = sorted(gstates) if task["goal"]["type"] == "state" else sorted(gtrans)
        if not gs or not row["gold_goal"]:
            form_field = task["goal"]["type"] == "action" and task["goal"]["role"] not in ("link", "button", "menuitem", "tab")
            row["result"] = "goal_out_of_scope" if form_field else "gold_unmapped"
            continue
        row["gold_reachable"] = gold_reachable(gold, gs, gstates, gtrans, task["goal"]["type"])
        starts = sorted(m.Rinv.get(gs, ()))
        if not starts:
            row["result"] = "start_not_in_map"
            continue
        plans = []
        if task["goal"]["type"] == "state":
            goals = sorted(set().union(*[m.Rinv.get(x, set()) for x in gstates]))
            if not goals:
                row["result"] = "goal_not_in_map"
                continue
            for s in starts:
                for gsid in goals:
                    plans += M.plan(gv, G, s, goal_state=gsid)
        else:
            gacts = [aid for aid, t in m.act.items() if t and t["tid"] in gtrans]
            if not gacts:
                row["result"] = "goal_not_in_map"
                continue
            for s in starts:
                for aid in gacts:
                    plans += M.plan(gv, G, s, goal_action=aid)
        if not plans:
            row["result"] = "no_path_in_map"
            continue
        p = min(plans, key=lambda p: p.cost)
        row["plan"] = [f"{gv.actions[x].kind}:{(gv.actions[x].locator.name if gv.actions[x].locator else '') or '<slot>'}"
                       for x in p.action_ids]
        # 슬롯 단계에서 사용자는 목표 쪽 항목을 고른다(평가 실행기의 pick과 같은 의미). 경로 끝까지 갈 상태들 = 목표 + 행동 목표의 출발
        goal_side = set(gstates) | {t["src"] for t in gold["transitions"] if t["tid"] in gtrans}
        end, last, why = simulate(m, idx, gs, p.action_ids, goal_side)
        ok = why == "ok" and ((task["goal"]["type"] == "state" and end in gstates) or
                              (task["goal"]["type"] == "action" and last is not None and last["tid"] in gtrans))
        row["result"] = "valid" if ok else "invalid_route"
        row["why"] = why if why != "ok" else (None if ok else f"ends at gold {end}")
        row["route_match"] = route_match(task, p, gv)
        # 유효해도 지도가 화면을 합쳐서 겨우 맞은 경우: 목표가 합쳐진 지도 상태에 있거나, 접힌 슬롯을 지나야 함(pick 오라클 덕)
        goal_sids = set().union(*[m.Rinv.get(x, set()) for x in gstates]) if task["goal"]["type"] == "state" else \
            {gv.actions[x].src_state for x in p.action_ids[-1:]}
        row["graph_weak"] = any(m.cat.get(x) == "merged" for x in goal_sids) or \
            any(m.act_note.get(x) == "slot_over_named" for x in p.action_ids)
    def bits(f):
        return [int(f(r)) for r in rows if r["result"] not in ("gold_unmapped", "goal_out_of_scope")]
    return {"tasks": len(rows), "results": dict(Counter(r["result"] for r in rows)),
            "reachable_in_map": rate(bits(lambda r: r["result"] in ("valid", "invalid_route")), boot),
            "path_valid": rate(bits(lambda r: r["result"] == "valid"), boot),
            "route_match": rate(bits(lambda r: r.get("route_match", False)), boot),
            "gold_reachable": rate(bits(lambda r: r.get("gold_reachable", False)), boot),
            "rows": rows}


def gold_reachable(gold: dict, start: str, gstates: set, gtrans: set, kind: str) -> bool:
    idx = gold_index(gold)
    seen, stack = {start}, [start]
    while stack:
        cur = stack.pop()
        if kind == "state" and cur in gstates:
            return True
        for t in idx.get(cur, []):
            if kind == "action" and t["tid"] in gtrans:
                return True
            if t["irreversible"] or t["dst"] in (COMBO, OFFSITE) or t["dst"] in seen:
                continue
            seen.add(t["dst"])
            stack.append(t["dst"])
    return False


def route_match(task: dict, p, gv) -> bool:
    steps = [gv.actions[x] for x in p.action_ids if gv.actions[x].kind not in ("type", "select")]
    for route in task.get("routes") or []:
        if len(route) != len(steps):
            continue
        ok = True
        for r, a in zip(route, steps):
            nm = (a.locator.name if a.locator else None)
            if (a.locator.role if a.locator else None) != r["role"]:
                ok = False
                break
            if nm is None:          # 슬롯: 사용자가 고를 항목 - 이름 비교 안 함
                continue
            if not re.search(r["name"], nm):
                ok = False
                break
        if ok:
            return True
    return False


# ───────────── 전체 ─────────────
def evaluate(vdir: str | Path, gold: dict, tasks: list[dict] | None = None, boot: int = 1000) -> dict:
    return evaluate_gv(M.load_version(vdir), gold, tasks, boot)


def evaluate_gv(gv, gold: dict, tasks: list[dict] | None = None, boot: int = 1000) -> dict:
    m = match_states(gold, gv)
    match_actions(m)
    out = {"map": str(gv.dir), "version_id": gv.manifest.version_id, "gold_version": gold["gold_version"],
           "builder": {k: gv.manifest.builder.config.get(k) for k in ("depth", "loads", "stability_threshold",
                                                                    "max_states", "max_clicks", "max_page_loads")},
           "build_cost": gv.manifest.build_cost.model_dump(mode="json"),
           "method": gv.manifest.builder.method,
           "states": state_metrics(m, boot), "edges": edge_metrics(m, boot), "risk": risk_metrics(m, boot)}
    if tasks:
        out["paths"] = path_metrics(m, tasks, boot)
    out["_match"] = m
    return out


def headline(r: dict) -> dict:
    """표 한 줄용 숫자."""
    s, e, k = r["states"], r["edges"], r["risk"]
    row = {"state_recall": s["state_recall"]["rate"], "state_recall_core": s["state_recall_core"]["rate"],
           "state_precision": s["state_precision"]["rate"], "purity": s["state_purity"]["rate"],
           "over_merge": s["over_merge_map"]["rate"], "over_split": s["over_split_gold"]["rate"],
           "bcubed_f1": s["bcubed"].get("f1"), "pair_p": e["pair"]["precision"]["rate"],
           "pair_r": e["pair"]["recall"]["rate"], "triple_p": e["triple_precision"]["rate"],
           "triple_r": e["triple_recall"]["rate"], "triple_r_core": e["triple_recall_core"]["rate"],
           "discovery": e["element_discovery"]["rate"], "unknown_gold_known": e["unknown_rate_gold_known"]["rate"],
           "risk_p": k["precision"]["rate"], "risk_r": k["recall"]["rate"],
           "risk_gold_flagged": k["gold_irreversible_flagged"]["rate"],
           "risk_gold_el_flagged": k["gold_irreversible_elements_flagged"]["rate"],
           "risk_guarded_r": k["recall_guarded"]["rate"], "risk_guarded_fa": k["false_alarm_guarded"]["rate"],
           "map_states": s["map_states"], "map_actions": e["map_actions_scored"]}
    if "paths" in r:
        row |= {"path_reach": r["paths"]["reachable_in_map"]["rate"], "path_valid": r["paths"]["path_valid"]["rate"],
                "route_match": r["paths"]["route_match"]["rate"]}
    if "locators" in r:
        row["locator_valid"] = r["locators"]["valid"]["rate"]
    return row


def to_jsonable(r: dict) -> dict:
    return {k: v for k, v in r.items() if not k.startswith("_")}


def markdown(r: dict) -> str:
    s, e, k = r["states"], r["edges"], r["risk"]

    def f(x):
        if not x or x.get("rate") is None:
            return "-"
        c = x.get("ci95")
        return f"{x['rate']:.2f} ({x['k']}/{x['n']})" + (f" [{c[0]:.2f}, {c[1]:.2f}]" if c else "")
    L = [f"# 지도 정확도: {r['version_id']} vs {r['gold_version']}", "",
         f"지도 상태 {s['map_states']} (분류 {s['map_by_cat']}), 정답 상태 {s['gold_states']} (core {s['gold_core']})", "",
         "| 지표 | 값 (k/n) [95% 부트스트랩] |", "|---|---|",
         f"| 상태 재현율 (전체 / core) | {f(s['state_recall'])} / {f(s['state_recall_core'])} |",
         f"| 상태 정밀도 (정답에 대응하는 지도 상태) | {f(s['state_precision'])} |",
         f"| 상태 순도 (정답 하나에만 대응) | {f(s['state_purity'])} |",
         f"| 과병합 (지도 상태 중 정답 2개 이상) | {f(s['over_merge_map'])} |",
         f"| 과병합 (찾은 정답 상태 중 다른 정답과 지도 상태 공유) | {f(s['over_merge_gold'])} |",
         f"| 과분할 (찾은 정답 상태 중 지도 상태 2개 이상) | {f(s['over_split_gold'])} |",
         f"| B-cubed P / R / F1 (예시 URL {s['bcubed'].get('instances')}개) | {s['bcubed'].get('precision')} / {s['bcubed'].get('recall')} / {s['bcubed'].get('f1')} |",
         f"| 간선 (src,dst) 정밀도 / 재현율 / 재현율 core | {f(e['pair']['precision'])} / {f(e['pair']['recall'])} / {f(e['pair']['recall_core'])} |",
         f"| 간선 (src,요소,dst) 정밀도 | {f(e['triple_precision'])} |",
         f"| 간선 (src,요소,dst) 재현율 전체 / 비가역 제외 / core끼리 | {f(e['triple_recall'])} / {f(e['triple_recall_nonirreversible'])} / {f(e['triple_recall_core'])} |",
         f"| 요소 발견율 (정답 전이 중 지도에 그 요소 행동이 있음) | {f(e['element_discovery'])} |",
         f"| 모르는 도착 (정답은 앎) 전체 / 비가역 제외 | {f(e['unknown_rate_gold_known'])} / {f(e['unknown_rate_gold_known_nonirr'])} |",
         f"| 위험 정밀도 / 재현율 (맞춘 행동, yes만 양성) | {f(k['precision'])} / {f(k['recall'])} |",
         f"| 위젯 확인 규칙 기준 재현율 / 오경보율 (axis/serve/steps.py confirm) | {f(k['recall_guarded'])} / {f(k['false_alarm_guarded'])} |",
         f"| 정답 비가역 전이 중 지도가 위험 표시 | {f(k['gold_irreversible_flagged'])} (지도에 없음 {k['gold_irreversible_missing_from_map']}) |",
         f"| 정답 비가역 요소(role+이름 단위) 중 위험 표시 | {f(k['gold_irreversible_elements_flagged'])} (지도에 없음 {k['gold_irreversible_elements_missing']}) |"]
    if "paths" in r:
        p = r["paths"]
        L += [f"| 경로: 지도에서 도달 / 정답 그래프에서 유효 / 과제 정답 경로와 같음 | {f(p['reachable_in_map'])} / {f(p['path_valid'])} / {f(p['route_match'])} |",
              f"| (검산) 정답 그래프에서 과제 목표 도달 | {f(p['gold_reachable'])} |"]
    if "locators" in r:
        L += [f"| locator 유효 (replay에서 맞는 요소로 풀림) | {f(r['locators']['valid'])} |"]
    L += ["", f"도착 판정 {e['outcomes']}, 안 맞춘 행동 {e['unmatched_by_reason']}, 모르는 도착 사유 {e['unknown_reasons']}",
          f"위험 근거별 {k['by_evidence']}", "",
          f"과병합 지도 상태: {s['merged']}", f"과분할 정답 상태: {s['split']}", f"지도에 없는 정답 상태: {s['missing_gold']}"]
    if "paths" in r:
        L += ["", "| 과제 | 결과 | 사유 | 지도 경로 |", "|---|---|---|---|"]
        for row in r["paths"]["rows"]:
            L.append(f"| {row['id']} | {row['result']} | {row.get('why') or ''} | {' → '.join(row.get('plan', []))} |")
    return "\n".join(L) + "\n"


def load_tasks_for(site: str) -> list[dict]:
    from eval import tasks as T
    files = {"mini-admin": ["mini_admin.jsonl"], "shop-site": ["shop_site.jsonl"], "mini-admin-ko": ["mini_admin_ko.jsonl"],
             "saesol-gov": ["fresh_saesol.jsonl"], "riverside-lib": ["fresh_riverside.jsonl"]}.get(site, [])
    return [t for t in T.load_tasks([T.TASK_DIR / f for f in files]) if t["site"] == site]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", required=True, help="버전 디렉터리 또는 ACTIVE가 있는 사이트 디렉터리")
    ap.add_argument("--gold", required=True)
    ap.add_argument("--tasks", nargs="*", help="과제 jsonl (기본: 사이트 이름으로 eval/tasks에서 고름, 'none'이면 안 씀)")
    ap.add_argument("--locators", action="store_true", help="픽스처를 띄우고 locator가 맞는 요소로 풀리는지 replay(느림)")
    ap.add_argument("--locator-sample", type=int, default=0, help="0 = 맞춘 행동 전부")
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--out", help="결과 디렉터리(report.json, report.md)")
    a = ap.parse_args(argv)
    vdir = Path(a.map)
    if (vdir / "ACTIVE").exists():
        vdir = M.resolve_active(vdir)
    gold = json.loads(Path(a.gold).read_text(encoding="utf-8"))
    if a.tasks == ["none"]:
        tasks = None
    elif a.tasks:
        from eval import tasks as T
        tasks = [t for t in T.load_tasks([Path(p) for p in a.tasks]) if t["site"] == gold["site"]]
    else:
        tasks = load_tasks_for(gold["site"])
    r = evaluate(vdir, gold, tasks, a.boot)
    if a.locators:
        from eval.graph_locators import locator_validity
        r["locators"] = locator_validity(r["_match"], gold["site"], sample=a.locator_sample, boot=a.boot)
    md = markdown(r)
    print(md)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(json.dumps(to_jsonable(r), ensure_ascii=False, indent=1, default=list) + "\n",
                                         encoding="utf-8")
        (out / "report.md").write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
