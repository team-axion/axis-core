#!/usr/bin/env python3
"""tools/calibrate.py 결과 집계 → 표/JSON. 재크롤 없음(저장된 지도와 기록만 읽음).

    $PY tools/calibrate_report.py tables            # <OUT>/tables.md, <OUT>/summary.json
    $PY tools/calibrate_report.py risk-candidates   # <OUT>/risk_candidates.csv (판단 라벨 붙일 후보)
    $PY tools/calibrate_report.py risk-eval         # <OUT>/risk_eval.json (v0 패턴 vs 제안 패턴, 수집한 이름으로 재평가)

위험 재평가는 risk_names.csv(행동 하나 = 한 줄, 묶음이면 멤버 이름 전부)와 elements.csv(관측한 클릭/입력 요소 목록)를 쓴다.
쿠키 동의 패턴(calibrate.CONSENT_RX) 적중은 기본 목록 평가에서 뺀다.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.build._paths import models as M  # noqa: E402
from axis.build.risk import RiskRules  # noqa: E402
from axis.build.templates import path_query  # noqa: E402
from tools.calibrate import CONSENT_RX, OUT, SITE_CAP, GLOBAL_CAP  # noqa: E402

csv.field_size_limit(10_000_000)
EXCL = {"off_site", "not_executed_risky", "not_executed_budget"}
# v0 기본 패턴 사본(risk.py를 바꿔도 비교 기준이 남게)
V0_PATTERNS = [
    r"삭제", r"제거", r"탈퇴", r"취소\s*확정", r"주문\s*취소", r"예약\s*취소", r"결제", r"주문하기", r"구매", r"로그아웃",
    r"제출", r"송금", r"이체", r"해지", r"환불", r"전송", r"보내기", r"확인", r"초기화", r"비우기", r"구독\s*취소",
    r"\bdelete\b", r"\bremove\b", r"\bcancel\s+(?:order|subscription|booking|account|reservation)\b",
    r"\bconfirm\b", r"\bpay(?:ment)?\b", r"\bpurchase\b", r"\bbuy\b", r"\bplace\s+order\b", r"\bcheck\s*out\b",
    r"\bsign\s*out\b", r"\blog\s*out\b", r"\blogout\b", r"\bsubmit\b", r"\bunsubscribe\b", r"\bdeactivate\b",
    r"\bdestroy\b", r"\berase\b", r"\bsend\b", r"\btransfer\b", r"\bclose\s+account\b", r"\breset\b",
    r"\bempty\s+(?:cart|trash)\b",
]
V0_HREF = r"(log-?out|sign-?out|logoff|delete|remove|destroy|unsubscribe|cancel|clear|reset)"
# 제안(v0.1): 강한 패턴은 항상, 약한 패턴은 이름이 짧을 때(명령형 버튼/링크)만. 설명문·안내 링크 속 단어 오탐을 줄인다.
# risk.py에 반영하면 axis.build.risk.RiskRules가 같은 판정을 해야 한다(risk-eval이 둘을 비교).
P_STRONG = [
    r"삭제", r"제거", r"탈퇴", r"취소\s*확정", r"주문\s*취소", r"예약\s*취소", r"주문하기", r"로그아웃", r"송금", r"이체", r"해지",
    r"환불", r"비우기", r"구독\s*취소",
    r"\bdelete\b", r"\bremove\b", r"\bcancel\s+(?:order|subscription|booking|account|reservation)\b",
    r"\bplace\s+order\b", r"\bsign\s*out\b", r"\blog\s*out\b", r"\blogout\b", r"\bunsubscribe\b", r"\bdeactivate\b",
    r"\bdestroy\b", r"\berase\b", r"\bclose\s+account\b", r"\bempty\s+(?:cart|trash)\b",
    # 추가: 화면 공유/원격 지원 (dmv 'Share Screen' → 'Allow screen share?' 제3자 공동 브라우징 동의 창)
    r"\bshare\s+(?:my\s+|your\s+)?screen\b", r"\bscreen\s*shar(?:e|ing)\b", r"화면\s*공유", r"원격\s*(?:지원|제어)",
]
P_WEAK = [r"결제(?!원)", r"구매", r"제출", r"전송", r"보내기", r"초기화", r"구독\s*(?:하기|신청)",
          r"\bconfirm\b", r"\bpay(?:ment)?\b", r"\bpurchase\b", r"\bbuy\b", r"\bcheck\s*out\b", r"\bsubmit\b",
          r"\bsend\b", r"\btransfer\b", r"\breset\b", r"\bsubscribe\b"]
P_WEAK_MAX, P_OK, P_OK_MAX = 20, [r"확인"], 8


def proposed_match(name: str, href: str = "") -> str | None:
    n = M.norm_ws(name)
    for pats, lim in ((P_STRONG, None), (P_WEAK, P_WEAK_MAX), (P_OK, P_OK_MAX)):
        if lim is not None and len(n) > lim:
            continue
        m = rx_of(pats).search(n)
        if m:
            return m.group(0)
    if href and href.startswith("/"):
        h = re.compile(V0_HREF, re.I).search(href.split("#", 1)[0])
        if h:
            return "href:" + h.group(0)
    return None


# 놓친 위험을 찾기 위한 넓은 그물 (판단용 후보 추출. 이 목록 자체가 제안은 아님)
SUSPECT = re.compile(
    r"신청|발급|등록|변경|전송|납부|접수|저장|수정|승인|동의|해제|예약|구독|가입|출금|충전|환급|신고|정정|철회|반납|연장|발송|"
    r"인증|확정|계약|청구|다운로드|내려받기|인쇄|로그인|공유|추천|좋아요|투표|응모|참여|담기|장바구니|찜|스크랩|비밀번호|"
    r"취소|삭제|해지|결제|구매|확인|제출|초기화|"
    r"\b(?:apply|register|sign\s*up|subscribe|download|save|update|change|edit|approve|accept|agree|book|reserve|renew|"
    r"report|claim|file|request|order|add\s+to|follow|like|vote|share|print|upload|enrol+|donate|log\s*in|sign\s*in|"
    r"verify|schedule|cancel|delete|remove|pay|buy|submit|reset|confirm|send|clear)\b", re.I)


def rx_of(patterns):
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I)


def match(rx, hrx, name: str, href: str) -> str | None:
    m = rx.search(M.norm_ws(name))
    if m:
        return m.group(0)
    if href and href.startswith("/"):
        h = hrx.search(href.split("#", 1)[0])
        if h:
            return "href:" + h.group(0)
    return None


# ───────────────────────── 읽기 ─────────────────────────
def runs(out: Path = OUT):
    for info_f in sorted(out.glob("*/*/run_info.json")):
        info = json.loads(info_f.read_text(encoding="utf-8"))
        rdir = info_f.parent
        r = {"site": info["site"], "label": info["label"], "dir": rdir, "info": info}
        if info.get("version_dir") and Path(info["version_dir"]).exists():
            vd = Path(info["version_dir"])
            r["gv"] = M.load_version(vd)
            r["bm"] = json.loads((vd / "build_metrics.json").read_text(encoding="utf-8"))
        for nm in ("snapshots", "stability_pages"):
            f = rdir / f"{nm}.jsonl"
            r[nm] = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []
        for nm in ("risk_names", "elements"):
            f = rdir / f"{nm}.csv"
            r[nm] = list(csv.DictReader(f.open(encoding="utf-8"))) if f.exists() else []
        yield r


def warn_codes(ws: list[str]) -> dict:
    return dict(Counter(w.split()[0] for w in ws))


# ───────────────────────── 기본 빌드 지표 ─────────────────────────
def run_metrics(r) -> dict:
    info, gv, bm = r["info"], r.get("gv"), r.get("bm")
    out = {"site": r["site"], "label": r["label"], "status": info.get("status"), "build_status": info.get("build_status"),
           "stopped": info.get("stopped"), "error": info.get("error"), "wall_s": info.get("wall_s"),
           "doc_loads": info.get("doc_loads_counted"), "builder_page_loads": info.get("builder_page_loads"),
           "clicks": info.get("builder_clicks"), "cap": info.get("cap"), "cap_hits": info.get("cap_hits"),
           "redirect_hops": info.get("redirect_hops"), "blocked_by_cap": info.get("blocked_by_cap"),
           "settle": info.get("settle"), "guard_events": len(info.get("guard_events") or [])}
    snaps = r["snapshots"]
    pages = {}
    for s in snaps:
        pages.setdefault(s["url"], s)
    bk = Counter()
    for s in pages.values():
        for b in s["blind_spots"]:
            bk[f"{b['kind']}:{b['src']}"] += 1
    out["pages_observed"] = len(pages)
    out["blind_spots"] = dict(bk.most_common(8))
    out["integrity_fail_pages"] = sorted({s["url"] for s in snaps if not s["integrity_ok"]})[:10]
    out["integrity_fail_builder_pages"] = sorted({s["url"] for s in snaps if not s["integrity_builder_ok"]})[:10]
    out["polluted"] = dict(Counter(p for s in pages.values() for p in s["polluted"]))
    out["challenge_titles"] = sum(s["challenge_title"] for s in snaps)
    for k in ("iframes_same_origin", "iframes_cross_origin", "shadow_open", "closed_shadow_suspects", "pointer_only",
              "elements_covered"):
        out["max_" + k] = max((s["counts"].get(k) or 0 for s in pages.values()), default=0)
    out["overlay_pages"] = sorted({s["url"] + " " + ",".join(s["overlays"]) for s in snaps if s["overlays"]})[:5]
    out["hash_route_pages"] = sum("#" in s["url"] for s in pages.values())
    if not gv:
        return out
    vm = bm["validator_metrics"]
    acts = gv.action_list
    rest = [a for a in acts if a.dst_unknown_reason not in EXCL]
    out.update({
        "states": vm["states"], "actions": vm["actions"], "by_kind": vm["actions_by_kind"],
        "unknown_dst_rate": vm["unknown_dst_rate"], "unknown_dst_rate_transition": vm["unknown_dst_rate_transition"],
        "unknown_by_reason": vm["unknown_dst_by_reason"],
        "unknown_excl_rate": round(sum(a.dst_state is None for a in rest) / len(rest), 4) if rest else None,
        "unknown_excl_by_reason": dict(Counter(a.dst_unknown_reason for a in rest if a.dst_state is None)),
        "n_excl_base": len(rest), "risk": vm["risk"], "skipped_risky": bm["skipped_risky_actions"],
        "reachable": vm["reachable_states"], "inferred": vm["inferred_actions(observed_n=0)"],
        "collection_item": vm["collection_item_actions"],
        "volatile_regions": sorted({v for s in gv.state_list for v in s.volatile_regions}),
        "states_with_volatile": vm["states_with_volatile_regions"],
        "validator_errors": len(bm["validator_errors"]), "validator_warnings": bm["validator_warnings"],
        "warnings": warn_codes(bm["warnings"]), "counters": bm["counters"],
        "state_templates": sorted(f"{s.url_template} [{s.ui.key()}]" for s in gv.state_list),
        "off_site_actions": vm["unknown_dst_by_reason"].get("off_site", 0),
    })
    rn = r["risk_names"]
    out["risky_by_evidence"] = dict(Counter(row["evidence_sources"].split(";")[0] for row in rn
                                            if row["dst_unknown_reason"] == "not_executed_risky"))
    out["risky_consent_only"] = sum(row["dst_unknown_reason"] == "not_executed_risky" and row["matched_consent"] == "True"
                                    and row["matched_default"] == "False" for row in rn)
    return out


# ───────────────────────── 안정성 실험 ─────────────────────────
def concrete_clicks(gv, states=None) -> set:
    return {a.action_id for a in gv.action_list if a.kind == "click" and a.param_slot is None
            and (states is None or a.src_state in states)}


def stab_compare(rs: dict) -> dict:
    """rs: label -> run. 같은 설정 쌍, P1 vs P2 교차, 0.8→1.0에서 사라지는 구체 행동."""
    gv = {k: v["gv"] for k, v in rs.items() if v.get("gv")}
    out = {"pairs": {}, "cross": {}, "concrete_loss": {}}
    for a, b in (("P1a", "P1b"), ("P2a", "P2b"), ("P1a", "P2a"), ("P1a", "P2b"), ("P1b", "P2a"), ("P1b", "P2b")):
        if a in gv and b in gv:
            c = M.compare_versions(gv[a], gv[b])
            both = [x for x in set(gv[a].actions) & set(gv[b].actions)
                    if gv[a].actions[x].dst_state is not None and gv[b].actions[x].dst_state is not None]
            c["dst_agree_both_known"] = (round(sum(gv[a].actions[x].dst_state == gv[b].actions[x].dst_state for x in both)
                                               / len(both), 4) if both else None, len(both))
            shared = set(gv[a].states) & set(gv[b].states)
            ca, cb = concrete_clicks(gv[a], shared), concrete_clicks(gv[b], shared)
            c["concrete_click_on_shared_states"] = {"a": len(ca), "b": len(cb), "only_a": len(ca - cb), "only_b": len(cb - ca),
                                                    "jaccard": round(len(ca & cb) / len(ca | cb), 4) if ca | cb else None}
            ent = next((s.state_id for s in gv[a].state_list if s.entry), None)
            ea = concrete_clicks(gv[a], {ent})
            eb = concrete_clicks(gv[b], {ent})
            c["entry_concrete"] = {"a": len(ea), "b": len(eb), "only_a": len(ea - eb), "only_b": len(eb - ea),
                                   "only_a_names": sorted({M.norm_ws(gv[a].actions[x].locator.name)[:40] for x in ea - eb})[:15],
                                   "only_b_names": sorted({M.norm_ws(gv[b].actions[x].locator.name)[:40] for x in eb - ea})[:15]}
            (out["pairs"] if a[:2] == b[:2] else out["cross"])[f"{a}-{b}"] = c
    # 같은 빌드 안의 반사실: 같은 로드 묶음에 다른 (N, 임계값)을 적용 (measure 단계 결정, 피드 접기 보조규칙 전)
    for lab, r in rs.items():
        agg = defaultdict(Counter)
        for p in r["stability_pages"]:
            for e in p["elements"]:
                for cfg, d in e["dec"].items():
                    agg[cfg][d] += 1
        out["concrete_loss"][lab] = {cfg: dict(c) for cfg, c in sorted(agg.items())}
    return out


def stab_dropped_names(r, cfg: str) -> list[dict]:
    """한 빌드에서 cfg 설정으로 구체가 아닌(collapse/drop) 요소 이름과 본 로드."""
    rows = []
    for p in r["stability_pages"]:
        for e in p["elements"]:
            d = e["dec"].get(cfg)
            if d and d != "concrete" and d != "absent":
                rows.append({"page": p["url"], "role": e["role"], "name": e["name_masked"], "region": e["region"],
                             "seen": f"{len(e['loads_seen'])}/{p['loads']}", "decision": d})
    return rows


def loss_between(r, hi: str, lo: str) -> list[dict]:
    """cfg hi(예 n5_t0.8)에서 구체인데 lo(예 n5_t1.0)에서 구체가 아닌 요소."""
    rows = []
    for p in r["stability_pages"]:
        for e in p["elements"]:
            if e["dec"].get(hi) == "concrete" and e["dec"].get(lo) not in (None, "concrete"):
                rows.append({"page": p["url"], "role": e["role"], "name": e["name_masked"], "region": e["region"],
                             "seen": f"{len(e['loads_seen'])}/{p['loads']}", lo: e["dec"][lo]})
    return rows


# ───────────────────────── 위험 ─────────────────────────
def risk_rows(all_runs) -> list[dict]:
    rows = []
    for r in all_runs:
        for row in r["risk_names"]:
            rows.append({**row, "site": r["site"], "label": r["label"]})
    return rows


def members(row) -> list[tuple[str, str]]:
    """(이름, href 경로) 목록. 묶음이면 member_names(마스킹 이름)도 넣는다(href는 대표 것만)."""
    out = [(row["name"], row["href_path"])]
    if row["member_names"]:
        out += [(n, "") for n in row["member_names"].split(" ‖ ")]
    return out


def risk_candidates(all_runs, out: Path = OUT) -> Path:
    v0 = rx_of(V0_PATTERNS)
    v0h = re.compile(V0_HREF, re.I)
    consent = re.compile(CONSENT_RX, re.I)
    keys = {}
    for r in all_runs:
        for row in r["risk_names"]:
            for nm, hp in members(row):
                k = (row["role"], M.mask_text(nm), row["kind"])
                d = keys.setdefault(k, {"role": row["role"], "name": nm[:80], "kind": row["kind"], "href_path": hp[:120],
                                        "sites": set(), "actions": 0, "reasons": Counter(), "ev": Counter()})
                d["sites"].add(r["site"])
                d["actions"] += 1
                d["reasons"][row["dst_unknown_reason"] or "known"] += 1
                if row["irreversible"] == "yes":       # network 근거는 "GET only"(안전)에도 쓰임 → 위험 yes만
                    d["ev"][row["evidence_sources"].split(";")[0]] += 1
        for e in r["elements"]:
            k = (e["role"], M.mask_text(e["name"]), "submit" if e["submit"] == "True" else
                 ("click" if e["role"] not in ("textbox", "searchbox", "combobox", "listbox", "checkbox", "radio",
                                                 "spinbutton", "slider", "switch") else "field"))
            hp = path_query(e["href"]) if e["href_kind"] == "same" else e["href"]
            d = keys.setdefault(k, {"role": e["role"], "name": e["name"][:80], "kind": k[2],
                                    "href_path": hp[:120], "sites": set(), "actions": 0, "reasons": Counter(),
                                    "ev": Counter()})
            d["sites"].add(r["site"])
    f = out / "risk_candidates.csv"
    with f.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bucket", "role", "kind", "name", "href_path", "sites", "actions", "reasons", "evidence", "v0_match",
                    "consent", "suspect"])
        for d in sorted(keys.values(), key=lambda d: (-d["actions"], d["name"])):
            hp = d["href_path"]
            m0 = match(v0, v0h, d["name"], hp if hp.startswith("/") else "")
            cs = bool(consent.search(d["name"]))
            su = SUSPECT.search(d["name"])
            nonget = d["ev"].get("network", 0) or d["ev"].get("confirm_dialog", 0)
            bucket = ("i_matched" if m0 and not cs else "ii_nonget" if nonget else
                      "iii_suspect_unmatched" if su and not cs else "consent" if cs else "")
            if not bucket:
                continue
            w.writerow([bucket, d["role"], d["kind"], d["name"], hp, ",".join(sorted(d["sites"])), d["actions"],
                        dict(d["reasons"]), dict(d["ev"]), m0 or "", cs, su.group(0) if su else ""])
    return f


def risk_eval(all_runs, new_match, out: Path = OUT, labels: Path | None = None, tag: str = "proposed") -> dict:
    """행동 단위 재평가: 클릭/제출 행동마다 멤버 이름(+대표 href)에 v0/제안 패턴을 적용.
    label_regex로 안 누른 행동(skipped)이 사이트별로 얼마나 바뀌는지. 쿠키 동의 패턴만 걸린 행동은 뺀다."""
    v0, v0h = rx_of(V0_PATTERNS), re.compile(V0_HREF, re.I)
    consent = re.compile(CONSENT_RX, re.I)
    lab = {}
    if labels and labels.exists():
        for row in csv.DictReader(labels.open(encoding="utf-8")):
            lab[(row["role"], M.mask_text(row["name"])[:60])] = row["label"]
    per = defaultdict(lambda: Counter())
    changed = defaultdict(list)
    for r in all_runs:
        for row in r["risk_names"]:
            if row["kind"] not in ("click", "submit"):
                continue
            mem = members(row)
            if any(consent.search(n or "") for n, _ in mem) and not any(match(v0, v0h, n, "") for n, _ in mem):
                continue
            hrefs = row["kind"] == "click"
            m_old = next((x for x in (match(v0, v0h, n, hp if hrefs else "") for n, hp in mem) if x), None)
            m_new = next((x for x in (new_match(n, hp if hrefs else "") for n, hp in mem) if x), None)
            key = f"{r['site']}/{r['label']}"
            per[key]["actions"] += 1
            per[key]["old_skip"] += bool(m_old)
            per[key]["new_skip"] += bool(m_new)
            if bool(m_old) != bool(m_new):
                per[key]["unskipped" if m_old else "newly_skipped"] += 1
                changed[key].append({"name": row["name"][:60], "role": row["role"], "href": row["href_path"][:60],
                                     "old": m_old, "new": m_new, "label": lab.get((row["role"], M.mask_text(row["name"])[:60])),
                                     "dst_known": row["dst_known"], "reason": row["dst_unknown_reason"]})
    # 안전 조건: 제안이 true-risk로 분류한 이름의 플래그를 풀면 안 됨
    viol = sorted({(c["role"], c["name"]) for cs in changed.values() for c in cs if c["old"] and not c["new"]
                   and c["label"] == "true-risk"})
    by_label = defaultdict(Counter)
    for cs in changed.values():
        for c in cs:
            by_label["unskipped" if c["old"] else "newly_skipped"][c["label"] or "unlabeled"] += 1
    res = {"per_run": {k: dict(v) for k, v in sorted(per.items())}, "changed_by_label": {k: dict(v) for k, v in by_label.items()},
           "true_risk_unflagged": viol, "changed": dict(changed)}
    (out / f"risk_eval_{tag}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


# ───────────────────────── 표 ─────────────────────────
def md_table(rows: list[list], head: list[str]) -> str:
    s = "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n"
    for r in rows:
        s += "| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |\n"
    return s


def ledger_summary(out: Path = OUT) -> dict:
    res = {}
    for f in sorted(out.glob("*/ledger.jsonl")):
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        res[f.parent.name] = {"counted": sum(r["counted"] for r in rows), "blocked": sum(not r["counted"] for r in rows),
                              "redirect_hops": sum(r["how"].startswith("redirect_hop") for r in rows),
                              "by_label": dict(Counter(r["label"] for r in rows if r["counted"]))}
    return res


def tables(out: Path = OUT) -> str:
    all_runs = list(runs(out))
    mets = [run_metrics(r) for r in all_runs]
    led = ledger_summary(out)
    md = ["# 보정 실행 집계 (자동 생성: tools/calibrate_report.py tables)\n"]
    base = [m for m in mets if m["label"] == "base"]
    md.append("## 기본 빌드\n")
    md.append(md_table([[m["site"], m.get("build_status") or m["status"], m.get("states", "-"), m.get("actions", "-"),
                         m.get("by_kind", "-"), m.get("unknown_dst_rate", "-"), m.get("unknown_excl_rate", "-"),
                         m.get("unknown_excl_by_reason", "-"), m.get("risk", "-"), m.get("skipped_risky", "-"),
                         m.get("off_site_actions", "-"), m["doc_loads"], m.get("builder_page_loads"), m.get("clicks"),
                         m["wall_s"], m.get("cap_hits"), m.get("validator_errors", "-"),
                         len(m.get("validator_warnings") or []), m["stopped"] or ""] for m in base],
                       ["site", "status", "states", "actions", "by_kind", "unk_dst", "unk_dst(excl)", "excl 사유",
                        "risk", "skipped_risky", "off_site", "doc_loads", "goto", "clicks", "wall_s", "caps", "v_err",
                        "v_warn", "stop"]))
    md.append("\n### 관측/실패 신호\n")
    md.append(md_table([[m["site"], m["label"], m["pages_observed"], m.get("volatile_regions", "-"), m["blind_spots"],
                         m["integrity_fail_pages"], m["polluted"], m["max_iframes_same_origin"],
                         m["max_iframes_cross_origin"], m["max_shadow_open"], m["max_closed_shadow_suspects"],
                         m["max_pointer_only"], m["max_elements_covered"], m["overlay_pages"], m["settle"],
                         m.get("warnings", "-"), m.get("risky_by_evidence", "-"), m.get("risky_consent_only", "-")]
                        for m in mets],
                       ["site", "run", "pages", "volatile", "blind_spots", "integrity_fail", "polluted", "ifr_same",
                        "ifr_cross", "shadow", "closed?", "pointer_only", "covered", "overlays", "settle",
                        "warnings", "risky_by_ev", "consent_only"]))
    md.append("\n## 예산 장부\n")
    md.append(md_table([[s, v["counted"], SITE_CAP, v["blocked"], v["redirect_hops"], v["by_label"]] for s, v in led.items()]
                       + [["합계", sum(v["counted"] for v in led.values()), GLOBAL_CAP, "", "", ""]],
                       ["site", "doc_loads", "cap", "blocked", "redirect_hops", "by_run"]))
    stab = {}
    by_site = defaultdict(dict)
    for r in all_runs:
        if r["label"][:2] in ("P1", "P2"):
            by_site[r["site"]][r["label"]] = r
    for site, rs in by_site.items():
        stab[site] = stab_compare(rs)
        md.append(f"\n## 안정성 실험: {site}\n")
        rows = []
        for k, c in {**stab[site]["pairs"], **stab[site]["cross"]}.items():
            rows.append([k, c["state_jaccard"], c["action_jaccard"], c["shared_actions"],
                         f"{c['dst_agreement']} ({c['dst_agree_both_known'][0]}, {c['dst_agree_both_known'][1]})", c["states"],
                         c["actions_added_by_kind"], c["actions_removed_by_kind"],
                         c["concrete_click_on_shared_states"], {x: c["entry_concrete"][x] for x in ("a", "b", "only_a", "only_b")}])
        md.append(md_table(rows, ["pair", "state_J", "action_J", "shared", "dst_agree (both known, n)", "states +/-", "added", "removed",
                                  "concrete(shared states)", "entry concrete"]))
        md.append("\n반사실(같은 로드 묶음, measure 결정): " + json.dumps(stab[site]["concrete_loss"], ensure_ascii=False) + "\n")
    summary = {"runs": mets, "ledger": led, "stability": stab}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / "tables.md").write_text("\n".join(md), encoding="utf-8")
    return "\n".join(md)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tables", "risk-candidates", "risk-eval"])
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.cmd == "tables":
        print(tables(out))
    elif a.cmd == "risk-candidates":
        print(risk_candidates(list(runs(out)), out))
    else:
        rs = list(runs(out))
        res = risk_eval(rs, proposed_match, out, out / "risk_labels.csv", "proposed")
        print(json.dumps({k: res[k] for k in ("per_run", "changed_by_label", "true_risk_unflagged")}, ensure_ascii=False, indent=1))
        # risk.py가 지금 쓰는 규칙(반영 뒤에는 제안과 같아야 함). RiskRules.match는 근거 문자열을 돌려줌
        rr = RiskRules()
        cur = risk_eval(rs, lambda n, h: rr.match(n, ("http://x" + h) if h.startswith("/") else None), out,
                        out / "risk_labels.csv", "risk_py")
        same = all(cur["per_run"][k].get("new_skip") == v.get("new_skip") for k, v in res["per_run"].items())
        print("risk.py current rules give the same new_skip as the proposal:", same)
    return 0


if __name__ == "__main__":
    sys.exit(main())
