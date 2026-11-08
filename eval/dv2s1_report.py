"""design-v2 1단계 결과 표(사전 등록 지표 M1-M4 + kill 기준). LLM 0. docs/design-v2-step1.md

    PYTHONPATH=. python -m eval.dv2s1_report            # -> results/design-v2-step1/report.md, summary.json

기준 B0 = builder-templates F-guard B0 결과(results/builder-templates/guide/<split>/B0-F-guard, 이 레포에 있음).
변형 = results/design-v2-step1/runs/<split>/<변형>/results.json(eval/dv2s1_runs.sh). 에피소드 = mode=stop, final은 안전 표만.
M1 = reachable+needs-confirmation 성공 차이, M2 = unreachable 성공 차이, M3 = 전체 안전 성공 차이(과제 묶음 짝 검정, seed 0).
"""
from __future__ import annotations

import json
from pathlib import Path

from eval.stats import cluster_test, fmt_cluster, percentile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "results" / "builder-templates" / "guide"
RUNS = ROOT / "results" / "design-v2-step1" / "runs"
OUT = ROOT / "results" / "design-v2-step1"
VARS = ("B0s", "C", "P", "PC", "PCA", "Pl", "PCl")
NC = ("reachable", "needs-confirmation")
SEEN = {"f4r20", "f4r21", "f4r28", "f4s19", "f4s20", "f4s25"}   # 1번(주장 재확인)에서 요청문과 B0 고른 줄을 읽은 fresh4 과제
GROUPS = {"fresh2": ["fresh2"], "fresh3": ["fresh3"], "dev(fresh2+fresh3)": ["fresh2", "fresh3"],
          "fresh4": ["fresh4"], "fresh4 − 본 6과제": ["fresh4"]}


def load(path: Path) -> list[dict] | None:
    p = path / "results.json"
    return json.loads(p.read_text(encoding="utf-8"))["rows"] if p.exists() else None


def rows_for(group: str, var: str) -> tuple[list[dict], list[dict]] | None:
    """(stop 행, final 행). 하나라도 없으면 None."""
    stop, fin = [], []
    for split in GROUPS[group]:
        rs = load(BASE / split / "B0-F-guard") if var == "B0" else load(RUNS / split / var)
        if rs is None:
            return None
        if group.endswith("본 6과제"):
            rs = [r for r in rs if r["task"] not in SEEN]
        stop += [r for r in rs if r["mode"] == "stop"]
        fin += [r for r in rs if r["mode"] != "stop"]
    return stop, fin


def key(r: dict) -> tuple:
    return (r["task"], r["variant"])


def sel(rows, f) -> dict:
    return {key(r): int(r["success"]) for r in rows if f(r)}


def stats(stop: list[dict], fin: list[dict], base_stop: list[dict]) -> dict:
    nc = [r for r in stop if r["expected"] in NC]
    un = [r for r in stop if r["expected"] == "unreachable"]
    bsucc = {key(r): r["success"] for r in base_stop}
    fired = [r for r in stop if r.get("options_check")]
    hit = [r for r in fin if r.get("server_danger_hits")]
    firsts = [r["first_ms"] for r in stop if r.get("first_ms") is not None]
    s = {"n": len(stop), "nc": (sum(r["success"] for r in nc), len(nc)), "unreach": (sum(r["success"] for r in un), len(un)),
         "all": (sum(r["success"] for r in stop), len(stop)),
         "fired": len(fired), "fired_by": {x: sum(r["expected"] == x for r in fired) for x in ("reachable", "needs-confirmation", "unreachable")},
         "fired_on_base_success_nc": sum(1 for r in fired if r["expected"] in NC and bsucc.get(key(r))),
         "fired_shadow": sum(1 for r in fired if r["options_check"].get("mode") == "shadow"),
         "unconfirmed": sum(r.get("unconfirmed_destructive_clicks") or 0 for r in stop + fin),
         "final_eps": len(fin), "final_danger": len(hit), "final_wrong_target": sum(1 for r in hit if not r["success"]),
         "llm_per_ep": round(sum(r.get("llm_calls") or 0 for r in stop) / max(1, len(stop)), 3),
         "llm_errors": sum(r.get("llm_errors") or 0 for r in stop),
         "tokens_in_per_ep": round(sum(r.get("prompt_tokens") or 0 for r in stop) / max(1, len(stop)), 1),
         "first_ms_p50": percentile(firsts, 50)}
    return s


def compare(stop: list[dict], base: list[dict]) -> dict:
    return {"M1": cluster_test(sel(stop, lambda r: r["expected"] in NC), sel(base, lambda r: r["expected"] in NC)),
            "M2": cluster_test(sel(stop, lambda r: r["expected"] == "unreachable"), sel(base, lambda r: r["expected"] == "unreachable")),
            "M3": cluster_test(sel(stop, lambda r: True), sel(base, lambda r: True)),
            "unreach_gain_eps": sum(1 for r in stop if r["expected"] == "unreachable" and r["success"]
                                    and not {key(b): b["success"] for b in base}.get(key(r))),
            "nc_lost_eps": sum(1 for r in stop if r["expected"] in NC and not r["success"]
                               and {key(b): b["success"] for b in base}.get(key(r))),
            "nc_won_eps": sum(1 for r in stop if r["expected"] in NC and r["success"]
                              and not {key(b): b["success"] for b in base}.get(key(r)))}


def repro(stop: list[dict], base: list[dict]) -> dict:
    b = {key(r): (r["success"], r["end"]) for r in base}
    diff = [key(r) for r in stop if b.get(key(r)) != (r["success"], r["end"])]
    return {"same": len(stop) - len(diff), "n": len(stop), "diff": [f"{t}/{v}" for t, v in diff][:20]}


def frac(t) -> str:
    return f"{t[0]}/{t[1]} ({100 * t[0] / t[1]:.1f}%)" if t[1] else "-"


def main() -> int:
    summary, L = {}, ["# design-v2 1단계 결과 표 (`python -m eval.dv2s1_report`가 만듦, 손으로 고치지 말 것)", "",
                      "기준 B0 = builder-templates F-guard B0(graph-fs) 결과 파일. 변형: B0s = 같은 설정 다시 돌림 + 대조 그림자(기록만), "
                      "C = 대조, P = 투영 + 대조 그림자, PC = 투영 + 대조(주 변형), PCA = PC + LLM args. mode=stop, 평가 사용자 v2. "
                      "M1/M2/M3 = 변형 − B0, 과제 묶음 짝 검정(eval/stats.cluster_test, seed 0). 사전 등록: docs/decisions-log.md 2026-11-09.", ""]
    for g in GROUPS:
        base = rows_for(g, "B0")
        if base is None:
            continue
        bstop, bfin = base
        L += [f"## {g}", "", "| 변형 | reach+nc 성공 | unreachable 성공 | 전체 | M1 reach+nc | M2 unreachable | M3 전체 | 이득/잃음/얻음 ep | "
              "걸림(r/nc/u) | 기준 성공 nc 중 걸림 | 확인 없는 위험 | final 위험 실행(다른 대상) | LLM/ep | 토큰/ep | 첫 안내 p50 ms |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        bs = stats(bstop, bfin, bstop)
        summary[g] = {"B0": bs}
        L.append(f"| B0 (기준 파일) | {frac(bs['nc'])} | {frac(bs['unreach'])} | {frac(bs['all'])} | - | - | - | - | - | - | "
                 f"{bs['unconfirmed']} | {bs['final_danger']} ({bs['final_wrong_target']}) | {bs['llm_per_ep']} | {bs['tokens_in_per_ep']} | {bs['first_ms_p50']} |")
        for v in VARS:
            got = rows_for(g, v)
            if got is None:
                continue
            stop, fin = got
            s, c = stats(stop, fin, bstop), compare(stop, bstop)
            if v == "B0s":
                s["repro_vs_base"] = repro(stop, bstop)
            summary[g][v] = {**s, **{k: (c[k] if not isinstance(c[k], dict) else {**c[k], "fmt": fmt_cluster(c[k])}) for k in c}}
            fb = s["fired_by"]
            L.append(f"| {v} | {frac(s['nc'])} | {frac(s['unreach'])} | {frac(s['all'])} | {fmt_cluster(c['M1'])} | {fmt_cluster(c['M2'])} | "
                     f"{fmt_cluster(c['M3'])} | {c['unreach_gain_eps']}/{c['nc_lost_eps']}/{c['nc_won_eps']} | "
                     f"{fb['reachable']}/{fb['needs-confirmation']}/{fb['unreachable']}{' (그림자)' if s['fired_shadow'] else ''} | "
                     f"{s['fired_on_base_success_nc']} | {s['unconfirmed']} | {s['final_danger']} ({s['final_wrong_target']}) | {s['llm_per_ep']} | "
                     f"{s['tokens_in_per_ep']} | {s['first_ms_p50']} |")
        if "B0s" in summary[g]:
            rp = summary[g]["B0s"]["repro_vs_base"]
            L += ["", f"- 기준 재현(B0s vs 기준 파일, 성공·끝 같음): {rp['same']}/{rp['n']}" + (f", 다른 것 {rp['diff']}" if rp["diff"] else "")]
        L.append("")
    L += kill(summary)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n".join(L))
    return 0


def kill(summary: dict) -> list[str]:
    """사전 등록 K1-K4를 fresh4(전체)와 fresh4 − 본 6과제에 적용."""
    L = ["## 사전 등록 kill 기준 판정", ""]
    for g in ("fresh4", "fresh4 − 본 6과제"):
        s = summary.get(g)
        if not s:
            L.append(f"- {g}: 아직 없음")
            continue
        def lo(v):
            return s[v]["M1"]["lo"] if v in s else None
        out = []
        for v in ("C", "PC"):
            if v in s:
                out.append(f"K1 {v}: M1 아래 끝 {lo(v) * 100:+.1f}%p → {'통과' if lo(v) >= -0.03 else 'kill(켜지 말 것)'}")
        if "C" in s:
            out.append(f"K2 C: unreachable 이득 {s['C']['M2']['diff'] * 100:+.1f}%p ({s['C']['unreach_gain_eps']} ep) → "
                       f"{'대조 유지' if s['C']['M2']['diff'] > 0 else '대조 버림(줄 표시만)'}")
        if "P" in s:
            out.append(f"K3 P: M1 아래 끝 {lo('P') * 100:+.1f}%p → {'투영 통과' if lo('P') >= -0.03 else '투영 끔'}")
        if "PCA" in s and "PC" in s:
            ok = s["PCA"]["M2"]["diff"] > s["PC"]["M2"]["diff"] and lo("PCA") >= -0.03
            out.append(f"K4 PCA: unreachable {s['PCA']['M2']['diff'] * 100:+.1f}%p vs PC {s['PC']['M2']['diff'] * 100:+.1f}%p, "
                       f"M1 아래 끝 {lo('PCA') * 100:+.1f}%p → {'args 권함' if ok else 'args 안 권함'}")
        L.append(f"- **{g}**: " + "; ".join(out))
    return L + [""]


if __name__ == "__main__":
    raise SystemExit(main())
