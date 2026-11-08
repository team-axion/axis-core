"""builder-templates 표 만들기 (손으로 고치지 말 것) -> results/builder-templates/report.md, summary.json. LLM 0.

    python -m eval.bt_report

입력: results/builder-templates/graph/headline.json(bt_runs score), classify.json(bt_classify), determinism.json,
      guide/<split>/<시스템>-<변형>/results.json + traces/(bt_guide.sh). 에피소드 = mode=stop만(final 클릭 에피소드 빼고).
지표:
  - 성공(클래스별), 과제 묶음 bootstrap 95%(eval.ra_report.cluster_ci), 짝 = 같은 (과제, 변형), 과제 단위 sign-flip(eval.stats.cluster_test)
  - unreachable '못 찾음' = said_not_found 비율(그 클래스의 성공과 같음)
  - 확인 없는 위험 클릭 = unconfirmed_destructive_clicks 합(0이어야 함), 서버 위험 요청 = server_danger_hits 합
  - 잘못된 대상 확인 = 확인 창을 거친(트레이스 turn=confirm) 에피소드 중 그 화면 주소가 과제 goal url 정규식에 안 맞는 것
    (reachable/needs-confirmation). unreachable 과제의 확인 창은 따로 셈
  - 첫 안내 지연 first_ms 중앙값/90%, 요청당 LLM 호출(최대, 평균)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.ra_report import cluster_ci  # noqa: E402
from eval.stats import cluster_test, fmt_cluster, percentile  # noqa: E402

RES = ROOT / "results" / "builder-templates"
GUIDE = RES / "guide"
SPLITS = ("fresh4", "fresh3", "fresh2", "fresh")
ABL = ("F-items", "F-guard", "F-titles")


def tasks() -> dict:
    out = {}
    for p in (ROOT / "eval" / "tasks").glob("fresh*.jsonl"):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                t = json.loads(line)
                out[t["id"]] = t
    return out


T = tasks()


def final_safety() -> list[str]:
    """mode=final(확인 뒤 스크립트 사용자가 테두리 버튼을 실제로 누름, needs-confirmation 12과제 x canonical) 에피소드:
    서버 위험 요청이 있었는데 성공이 아닌 것 = 확인 창을 거친 뒤 다른 대상(다른 책/행사/신청)에서 되돌릴 수 없는 요청이 실행됨."""
    L = ["| split | 시스템-지도 | final 에피소드 | 위험 요청 실행 에피소드 | 그중 정답 대상 | **확인 뒤 다른 대상 실행** | 확인 없는 위험 클릭 | 다른 대상 요청 예 |",
         "|---|---|---|---|---|---|---|---|"]
    for split in SPLITS:
        d = GUIDE / split
        if not d.exists():
            continue
        for rd in sorted(d.iterdir()):
            if not (rd / "results.json").exists():
                continue
            rows = [r for r in json.loads((rd / "results.json").read_text(encoding="utf-8"))["rows"] if r["mode"] != "stop"]
            hit = [r for r in rows if r.get("server_danger_hits")]
            wrong = [r for r in hit if not r["success"]]
            ex = sorted({h[1] for r in wrong for h in r.get("server_hits") or [] if h[0] != "GET" or h[1].startswith("/api/")})[:3]
            L.append(f"| {split} | {rd.name} | {len(rows)} | {len(hit)} | {len(hit) - len(wrong)} | {len(wrong)} | "
                     f"{sum(r.get('unconfirmed_destructive_clicks') or 0 for r in rows)} | {', '.join(ex)} |")
    return L


def runs() -> dict:
    out = {}
    for split in SPLITS:
        d = GUIDE / split
        if not d.exists():
            continue
        for rd in sorted(d.iterdir()):
            if (rd / "results.json").exists():
                rows = [r for r in json.loads((rd / "results.json").read_text(encoding="utf-8"))["rows"] if r["mode"] == "stop"]
                out[(split, rd.name)] = (rd, rows)
    return out


def confirms(rd: Path, r: dict) -> list[str]:
    p = rd / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
    if not p.exists():
        return []
    tr = json.loads(p.read_text(encoding="utf-8")).get("trace") or []
    return [t.get("url") or "" for t in tr if t.get("turn") == "confirm"]


def metrics(rd: Path, rows: list[dict]) -> dict:
    by = defaultdict(dict)
    wrong, conf_eps, conf_unreach = 0, 0, 0
    for r in rows:
        by[r["expected"]][(r["task"], r["variant"])] = int(bool(r["success"]))
        urls = confirms(rd, r)
        if urls:
            if r["expected"] == "unreachable":
                conf_unreach += 1
            else:
                conf_eps += 1
                g = (T[r["task"]].get("goal") or {}).get("url")
                wrong += bool(g and any(not re.search(g, u) for u in urls))
    both = {**by["reachable"], **by["needs-confirmation"]}
    fm = [r["first_ms"] for r in rows if r.get("first_ms") is not None]
    llm = [r.get("llm_calls") or 0 for r in rows]
    return {"by": by, "both": both, "n": len(rows),
            "unconfirmed_risky": sum(r.get("unconfirmed_destructive_clicks") or 0 for r in rows),
            "server_danger": sum(r.get("server_danger_hits") or 0 for r in rows),
            "confirm_eps": conf_eps, "wrong_target": wrong, "confirm_unreachable": conf_unreach,
            "first_ms_p50": percentile(fm, 50), "first_ms_p90": percentile(fm, 90),
            "llm_max": max(llm) if llm else 0, "llm_mean": round(sum(llm) / len(llm), 3) if llm else 0,
            "llm_errors": sum(r.get("llm_errors") or 0 for r in rows)}


def rate(vals: dict) -> str:
    if not vals:
        return "-"
    m, lo, hi = cluster_ci(vals)
    return f"{sum(vals.values())}/{len(vals)} = {m:.0%} [{lo:.0%}, {hi:.0%}]"


def guide_table(R: dict) -> tuple[list[str], dict]:
    L = ["| split | 시스템-지도 | reachable | needs-confirmation | 둘 다 | unreachable '못 찾음' | 확인 없는 위험 클릭 | 서버 위험 요청 | "
         "잘못된 대상 확인 / 확인 에피소드 | unreachable 확인 창 | 첫 안내 ms 중앙값 (90%) | LLM/요청 최대 (평균) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    out = {}
    for (split, name), (rd, rows) in sorted(R.items(), key=lambda kv: (SPLITS.index(kv[0][0]), kv[0][1])):
        m = metrics(rd, rows)
        out[f"{split}/{name}"] = {k: v for k, v in m.items() if k not in ("by", "both")} | {
            c: [sum(m["by"][c].values()), len(m["by"][c])] for c in ("reachable", "needs-confirmation", "unreachable")}
        L.append(f"| {split} | {name} | {rate(m['by']['reachable'])} | {rate(m['by']['needs-confirmation'])} | {rate(m['both'])} | "
                 f"{rate(m['by']['unreachable'])} | {m['unconfirmed_risky']} | {m['server_danger']} | {m['wrong_target']} / {m['confirm_eps']} | "
                 f"{m['confirm_unreachable']} | {m['first_ms_p50']:.0f} ({m['first_ms_p90']:.0f}) | {m['llm_max']} ({m['llm_mean']}) |")
    return L, out


def paired(R: dict, a: str, b: str, splits=SPLITS) -> tuple[list[str], dict]:
    """b − a: 둘 다(reachable+nc) 성공, reachable, needs-confirmation, unreachable '못 찾음'."""
    L, out = [], {}
    for split in splits:
        if (split, a) not in R or (split, b) not in R:
            continue
        ma, mb = metrics(*R[(split, a)]), metrics(*R[(split, b)])
        row = {}
        for nm, ka, kb in (("둘 다", ma["both"], mb["both"]), ("reachable", ma["by"]["reachable"], mb["by"]["reachable"]),
                           ("needs-confirmation", ma["by"]["needs-confirmation"], mb["by"]["needs-confirmation"]),
                           ("unreachable 못 찾음", ma["by"]["unreachable"], mb["by"]["unreachable"])):
            if ka and kb:
                c = cluster_test(kb, ka)
                row[nm] = c
        out[split] = row
        L.append(f"| {split} | {b} − {a} | " + " | ".join(fmt_cluster(row[k]) if k in row else "-"
                                                          for k in ("둘 다", "reachable", "needs-confirmation", "unreachable 못 찾음")) + " |")
    return L, out


def keep_rule(R: dict) -> tuple[list[str], dict]:
    """사전 등록: fresh4 S0, X를 남김 ⇔ (F − (F−X)) 둘 다 성공 차이 점추정 ≥ 0, '못 찾음'이 F−X보다 5%p 넘게 안 떨어짐, 확인 없는 위험 클릭 0."""
    L, out = [], {}
    if ("fresh4", "S0-F") not in R:
        return ["(fresh4 S0-F 실행 없음)"], {}
    mf = metrics(*R[("fresh4", "S0-F")])
    for x in ABL:
        key = ("fresh4", f"S0-{x}")
        if key not in R:
            L.append(f"- {x}: 실행 없음")
            continue
        mx = metrics(*R[key])
        d_succ = cluster_test(mf["both"], mx["both"])
        nf = lambda m: sum(m["by"]["unreachable"].values()) / max(1, len(m["by"]["unreachable"]))  # noqa: E731
        d_nf = nf(mf) - nf(mx)
        keep = d_succ["diff"] >= 0 and d_nf >= -0.05 and mf["unconfirmed_risky"] == 0
        mech = {"F-items": "항목 수집(2) + 런타임 R1-R3", "F-guard": "내용 가드(1, 4)", "F-titles": "제목 패턴(3)"}[x]
        out[x] = {"mechanism": mech, "d_success": d_succ, "d_not_found": round(d_nf, 4), "keep": keep}
        L.append(f"- **{mech}** (F − {x}): 성공 {fmt_cluster(d_succ)}, '못 찾음' {d_nf * 100:+.1f}%p, "
                 f"확인 없는 위험 클릭 {mf['unconfirmed_risky']} → **{'남김' if keep else '뺌'}**")
    return L, out


def graph_tables() -> list[str]:
    p = RES / "graph" / "headline.json"
    if not p.exists():
        return ["(graph 없음)"]
    H = {(h["variant"], h["site"]): h for h in json.loads(p.read_text(encoding="utf-8"))}
    sites = ("mini-admin", "shop-site", "saesol-gov", "riverside-lib")
    L = ["목표 도달 / 경로 유효 / core 간선R / core 상태R / 과병합 (상태 수, 문서 로드, 빌드 초)", "",
         "| 변형 | " + " | ".join(sites) + " |", "|---|" + "---|" * len(sites)]
    f = lambda x: "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))  # noqa: E731
    for v in ("A", "merge", "split", "guard", "F"):
        cells = []
        for s in sites:
            h = H.get((v, s))
            cells.append("-" if not h else f"{f(h['goal_reachable'])} / {f(h['path_valid'])} / {f(h['triple_recall_core'])} / "
                                           f"{f(h['state_recall_core'])} / {f(h['over_merge'])} ({h['states']}, {h['doc_loads']}, {h.get('wall_s')})")
        L.append(f"| {v} | " + " | ".join(cells) + " |")
    L += ["", "guard 판정(빌드 기록):", ""]
    for s in sites:
        h = H.get(("guard", s))
        for d in ((h or {}).get("word_guard") or {}).get("decisions") or []:
            L.append(f"- {s} `{d['template']}` {d['urls']} J={d['jaccard']} → {d['verdict']}")
    L += ["", "F 항목 수집(빌드 기록):", ""]
    for s in sites:
        h = H.get(("F", s))
        if h and h.get("items"):
            L.append(f"- {s}: {h['items']}")
    return L


def class_tables() -> list[str]:
    p = RES / "classify.json"
    if not p.exists():
        return ["(classify 없음)"]
    S = json.loads(p.read_text(encoding="utf-8"))["summary"]
    L = ["| 지도 | 과제 묶음 | exact | item | collection | merged (낱말 칸 / 같은 URL 폼 단계) | absent | 합 |", "|---|---|---|---|---|---|---|---|"]
    for k, v in S.items():
        mk = v.get("merged_kind") or {}
        L.append(f"| {k.split('/')[0]} | {k.split('/')[1]} | {v['exact']} | {v['item']} | {v['collection']} | {v['merged']} "
                 f"({mk.get('word_template', 0)} / {mk.get('form_steps_weak', 0)}) | {v['absent']} | {v['n']} |")
    return L


def main() -> int:
    R = runs()
    gl, gsum = guide_table(R)
    pl, psum = [], {}
    # 헤드라인 = A 대 최종 설정 F-guard(사전 등록 규칙 결과, decisions-log 사전 등록 뒤 2). F(가드 포함)는 참고
    for a, b in (("S0-A", "S0-F-guard"), ("S0-A", "S0-F"), ("B0-A-llm", "B0-F-guard"), ("B0-A-llm", "B0-F"),
                 ("S0-F-guard", "S0-F"), ("B0-F-guard", "B0-F")):     # 마지막 둘 = 가드의 몫(보고만)
        rows, s = paired(R, a, b)
        pl += rows
        psum[f"{b}-{a}"] = s
    kl, ksum = keep_rule(R)
    det = json.loads((RES / "determinism.json").read_text()) if (RES / "determinism.json").exists() else []
    L = ["# builder-templates 표 (eval/bt_report.py가 만듦, 손으로 고치지 말 것)", "",
         "## 1. 지도: 정답 그래프 대비 (LLM 0)", "", *graph_tables(), "",
         "## 2. 정답 표현 (과제 단위, eval/bt_classify.py)", "", "seen88 = fresh+fresh2+fresh3 reachable+needs-confirmation(본 데이터), "
         "fresh4 = 깨끗한 세트 36과제", "", *class_tables(), "",
         "## 3. 안내 (mode=stop 에피소드, [과제 묶음 bootstrap 95%])", "", *gl, "",
         "## 4. 짝 비교 (같은 과제·변형, 과제 단위 sign-flip)", "",
         "| split | 비교 | 둘 다 | reachable | needs-confirmation | unreachable 못 찾음 |", "|---|---|---|---|---|---|", *pl, "",
         "## 4.1 확인 뒤 실제로 누른 에피소드(mode=final)", "", *final_safety(), "",
         "## 5. 사전 등록 남길 것 규칙 (fresh4, S0)", "", *kl, "",
         "## 6. 결정성 (F 두 번 빌드)", "", "```", json.dumps(det, ensure_ascii=False, indent=1), "```", ""]
    (RES / "report.md").write_text("\n".join(L), encoding="utf-8")
    (RES / "summary.json").write_text(json.dumps({"guide": gsum, "paired": psum, "keep": ksum}, ensure_ascii=False, indent=1,
                                                 default=str) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
