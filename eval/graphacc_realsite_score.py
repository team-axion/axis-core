"""실사이트 손 라벨 채점 (python -m eval.graphacc_realsite score --site govuk). 입력: results/graph-accuracy/realsite/<site>/
sample.json(표본), labels_pass1.json, labels_pass2.json(있으면). 출력: score.json, score.md.

쌍: 정답 '같은 상태' = clone 또는 nd. 지도 같음 & 정답 distinct = 과병합, 지도 다름 & 정답 같음 = 과분할.
행동: 정답 도착이 경로면 지도 dst 템플릿이 그 경로에 맞고 dst ui가 기본이면 맞음, inplace면 지도 dst가 출발과 같은 템플릿 +
  다른 ui면 맞음, offsite면 지도가 off_site/new_tab이면 맞음. unknown 라벨은 뺀다. 지도 dst가 null이면 '모름'.
자기 일치도: pass1 vs pass2 Cohen κ(쌍 3분류, 행동 도착 범주, 위험).
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from eval.graph_accuracy import rate, tmpl_match
from eval.graphacc_realsite import OUT


def kappa(a: list, b: list) -> float | None:
    if not a:
        return None
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return round((po - pe) / (1 - pe), 4) if pe < 1 else 1.0


def act_cat(t: str) -> str:
    return t if t in ("inplace", "offsite", "unknown") else "page"


def judge_action(a: dict, lab: dict, gv, base_ui: str = "o=;e=;s=") -> str:
    """도착 판정. 경로 정답: 지도 dst 템플릿이 그 경로에 맞고, dst ui가 기본이거나 dst 상태가 그 경로를 URL로 열어 본
    상태(sample_urls에 있음 = 그 쪽을 열면 처음 보이는 ui, 예: 처음부터 펼쳐진 구역이 있는 쪽)면 correct.
    inplace 정답: 같은 템플릿 + 다른 ui면 correct, 지도가 self-loop(ui 안 바뀜)로 적었으면 inplace_as_selfloop
    (스키마는 ui_key가 안 바뀌는 제자리 글자 변화를 같은 상태로 봄 → 틀림으로 안 셈, 따로 보고)."""
    t = lab["true"]
    if t == "unknown":
        return "excluded"
    if t == "offsite":
        return "correct" if a["map_reason"] in ("off_site", "new_tab") else ("unknown" if not a["map_dst"] else "wrong")
    if not a["map_dst"]:
        return "unknown"
    if t == "inplace":
        same_page = a["src"] and tmpl_match(a["src"].split("?")[0], a["map_dst_tmpl"].split("?")[0])
        if not same_page:
            return "wrong"
        return "correct" if a["map_dst_ui"] != a["src_ui"] else "inplace_as_selfloop"
    st = gv.states[a["map_dst"]]
    return "correct" if tmpl_match(t, a["map_dst_tmpl"]) and (a["map_dst_ui"] == base_ui or t in st.sample_urls) else "wrong"


def score(site: str) -> dict:
    d = OUT / site
    S = json.loads((d / "sample.json").read_text(encoding="utf-8"))
    from axis.build._paths import models as M
    gv = M.load_version(M.resolve_active(Path(__file__).resolve().parents[1] / "maps" / site))
    L1 = json.loads((d / "labels_pass1.json").read_text(encoding="utf-8"))
    p2 = d / "labels_pass2.json"
    L2 = json.loads(p2.read_text(encoding="utf-8")) if p2.exists() else None
    out = {"site": site, "version_id": S["version_id"], "fetched_pages": S["fetched"]}
    # 쌍
    rows = []
    for p in S["pairs"]:
        g = L1["pairs"][p["pid"]]
        rows.append({"pid": p["pid"], "map_same": p["map_same"], "label": g, "gold_same": g in ("clone", "nd")})
    ms = [r for r in rows if r["map_same"]]
    md = [r for r in rows if not r["map_same"]]
    out["pairs"] = {"n": len(rows), "labels": dict(Counter(r["label"] for r in rows)),
                    "map_same": len(ms), "map_diff": len(md),
                    "over_merge": rate([int(not r["gold_same"]) for r in ms], 1000),
                    "over_split": rate([int(r["gold_same"]) for r in md], 1000),
                    "agreement": rate([int(r["gold_same"] == r["map_same"]) for r in rows], 1000),
                    "over_merge_pairs": [(p["a"], p["b"]) for p, r in zip(S["pairs"], rows) if r["map_same"] and not r["gold_same"]]}
    # 행동
    acts = []
    for i, a in enumerate(S["actions"]):
        lab = L1["actions"][f"a{i:02d}"]
        acts.append({"aid": f"a{i:02d}", "true": lab["true"], "judge": judge_action(a, lab, gv), "map_dst_tmpl": a["map_dst_tmpl"],
                     "map_reason": a["map_reason"], "map_risk": a["map_risk"], "true_irr": lab["irreversible"],
                     "name": a["name"]})
    judged = [x for x in acts if x["judge"] != "excluded"]
    known = [x for x in judged if x["judge"] not in ("unknown", "inplace_as_selfloop")]
    out["actions"] = {"n": len(acts), "judged": len(judged), "outcomes": dict(Counter(x["judge"] for x in acts)),
                      "dst_precision": rate([int(x["judge"] == "correct") for x in known], 1000),
                      "unknown_rate": rate([int(x["judge"] == "unknown") for x in judged], 1000),
                      "risk": {"map_yes": sum(x["map_risk"] == "yes" for x in acts),
                               "true_irr": sum(bool(x["true_irr"]) for x in acts),
                               "agree": rate([int((x["map_risk"] == "yes") == bool(x["true_irr"])) for x in acts], 1000)},
                      "rows": acts}
    fl = [(f["name"], L1["flagged"].get(str(f["name"]))) for f in S["flagged"]]
    out["flagged"] = {"n": len(fl), "judged": sum(v is not None for _, v in fl),
                      "precision": rate([int(v) for _, v in fl if v is not None], 1000), "rows": fl}
    # 사전 표본 clickable: 시작 화면(기본 ui 아무거나, url '/')의 행동 중 같은 role+이름
    home = [s.state_id for s in gv.state_list if s.url_template in ("/", "/index.do") and s.entry] or \
           [s.state_id for s in gv.state_list if s.url_template == "/"]
    homes = {s.state_id for s in gv.state_list if s.url_template == gv.states[home[0]].url_template}
    crow = []
    for c in S["clickables"]:
        hits = [a for a in gv.action_list if a.src_state in homes and a.locator and a.locator.role == c["role"]
                and " ".join((a.locator.name or "").split()) == " ".join(c["name"].split())]
        dst = None
        if hits:
            k = [a for a in hits if a.dst_state] or hits
            a = k[0]
            dst = gv.states[a.dst_state].url_template if a.dst_state else f"null:{a.dst_unknown_reason}"
        crow.append({"role": c["role"], "name": c["name"], "href": c["href"], "found": bool(hits), "map_dst": dst})
    out["clickables"] = {"n": len(crow), "found": rate([int(r["found"]) for r in crow], 1000), "rows": crow}
    # 자기 일치도
    if L2:
        pids = [p["pid"] for p in S["pairs"]]
        a1, a2 = [L1["pairs"][p] for p in pids], [L2["pairs"][p] for p in pids]
        ks = [f"a{i:02d}" for i in range(len(S["actions"]))]
        b1, b2 = [act_cat(L1["actions"][k]["true"]) for k in ks], [act_cat(L2["actions"][k]["true"]) for k in ks]
        e1, e2 = [L1["actions"][k]["true"] for k in ks], [L2["actions"][k]["true"] for k in ks]
        r1, r2 = [bool(L1["actions"][k]["irreversible"]) for k in ks], [bool(L2["actions"][k]["irreversible"]) for k in ks]
        out["self_agreement"] = {
            "pairs_3class": {"agree": sum(x == y for x, y in zip(a1, a2)), "n": len(a1), "kappa": kappa(a1, a2)},
            "pairs_same_state": {"agree": sum((x != "distinct") == (y != "distinct") for x, y in zip(a1, a2)), "n": len(a1),
                                 "kappa": kappa([x != "distinct" for x in a1], [y != "distinct" for y in a2])},
            "action_dst_exact": {"agree": sum(x == y for x, y in zip(e1, e2)), "n": len(e1)},
            "action_dst_category": {"agree": sum(x == y for x, y in zip(b1, b2)), "n": len(b1), "kappa": kappa(b1, b2)},
            "action_risk": {"agree": sum(x == y for x, y in zip(r1, r2)), "n": len(r1)},
            "flagged": {"agree": sum(L1["flagged"].get(k) == L2["flagged"].get(k) for k in L1["flagged"]),
                        "n": len(L1["flagged"])}}
    (d / "score.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=list) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("actions", "clickables", "flagged")} |
                     {"actions": {k: v for k, v in out["actions"].items() if k != "rows"},
                      "clickables_found": out["clickables"]["found"], "flagged": out["flagged"]["precision"]},
                     ensure_ascii=False, indent=1, default=list))
    return out
