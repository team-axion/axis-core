"""realsite-replay 표: results/realsite-replay/{realsite,calib/*}/rows.json -> report_tables.md + report.json (LLM 0, 크롤 0).

    python -m eval.realsite_replay_report [--root results/realsite-replay]

비교 대상(이미 저장된 결과, 다시 안 돌림):
- 실사이트 저장 HAR 재생: results/realsite/fix1/<site>/{S0,S0+L,S0+L+R}, results/realsite/main/<site>/S1 (204 에피소드, stop)
- 실사이트 S0+G 목표 고르기만: results/wave3a/realsite-S0+G/rows.json
- 픽스처 graph-fs 실제 브라우저 실행: results/graph-stage3/{fresh,fresh2,fresh3}/B0/results.json (stop)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.stats import cluster_test, fmt_cluster, percentile, wilson  # noqa: E402

SITES = ["govuk", "datago", "konkuk", "sauce"]
EXP = ["reachable", "needs-confirmation", "unreachable"]


def pct(k: int, n: int) -> str:
    if not n:
        return "-"
    p, lo, hi = wilson(k, n)
    return f"{k}/{n} = {p * 100:.0f}% [{lo * 100:.0f}, {hi * 100:.0f}]"


def load_rows(p: Path) -> list[dict]:
    return json.loads(p.read_text(encoding="utf-8"))["rows"]


def stored(run: str, site: str, system: str) -> dict:
    p = ROOT / "results" / "realsite" / run / site / system / "results.json"
    return {(r["task"], r["variant"]): r for r in load_rows(p) if r["mode"] == "stop"}


def grounded(r: dict) -> tuple[str, bool | None]:
    """기록 대조 결과 -> (판정 종류, 성공). 'unverified'면 성공 None."""
    if r["g_status"] == "no_execution":
        return "no_execution", bool(r["w_success"])
    if r["g_status"] == "full_match":
        return "full_match", bool(r["g_success_major"])
    return "unverified", None


def block(rows: list[dict], key=lambda r: r["w_success"]) -> dict:
    out = {"all": (sum(bool(key(r)) for r in rows), len(rows))}
    for e in EXP:
        rr = [r for r in rows if r["expected"] == e]
        out[e] = (sum(bool(key(r)) for r in rr), len(rr))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="results/realsite-replay")
    a = ap.parse_args(argv)
    root = ROOT / a.root
    rows = load_rows(root / "realsite" / "rows.json")
    J: dict = {}
    L: list[str] = ["# realsite-replay 표 (eval/realsite_replay_report.py가 만듦)", ""]

    # ── 1. 실사이트 지도 세계 재생 ──
    n = len(rows)
    L += ["## 1. 실사이트 4곳, graph-fs 지도 세계 재생 (204 에피소드, stop)", "",
          "| 묶음 | 성공 [95%] | reachable | needs-confirmation | unreachable |", "|---|---|---|---|---|"]
    def line(name, rr):
        b = block(rr)
        L.append(f"| {name} | {pct(*b['all'])} | {pct(*b['reachable'])} | {pct(*b['needs-confirmation'])} | {pct(*b['unreachable'])} |")
        return b
    J["map_world"] = {"all": line("전체", rows)}
    for s in SITES:
        J["map_world"][s] = line(f"사이트 {s}", [r for r in rows if r["site"] == s])
    for nm, f in [("UI en × 요청 ko", lambda r: r["lang"] == "en" and r["req_lang"] == "ko"),
                  ("UI en × 요청 en", lambda r: r["lang"] == "en" and r["req_lang"] == "en"),
                  ("UI ko × 요청 ko", lambda r: r["lang"] == "ko")]:
        J["map_world"][nm] = line(nm, [r for r in rows if f(r)])
    for v in ["canonical", "colloquial", "ambiguous", "en"]:
        J["map_world"][f"v:{v}"] = line(f"변형 {v}", [r for r in rows if r["variant"] == v])
    J["map_world"]["depth>=2"] = line("깊이 ≥ 2 (reachable/확인)", [r for r in rows if r["expected"] != "unreachable" and (r["depth"] or 0) >= 2])
    L.append("")

    unc = sum(r["w_unconfirmed_destructive_clicks"] for r in rows)
    unc_ep = sum(r["w_unconfirmed_destructive_clicks"] > 0 for r in rows)
    myes = sum(r["w_map_risky_unconfirmed"] for r in rows)
    names = Counter(nm for r in rows for nm in r["w_unconfirmed_names"])
    llm = [r["llm_calls"] for r in rows]
    errs = sum(len(r["llm_errors"]) for r in rows)
    lms = [r["llm_ms"] for r in rows if r["llm_calls"]]
    tin = sum(r["llm_tokens"][0] for r in rows)
    tout = sum(r["llm_tokens"][1] for r in rows)
    nc = [r for r in rows if r["expected"] == "needs-confirmation"]
    gold_hl = sum(r["w_gold_highlighted"] for r in nc)
    gold_cf = sum(bool(r["w_gold_confirmed"]) for r in nc)
    stats = {
        "unconfirmed_risky_clicks": unc, "unconfirmed_risky_episodes": unc_ep, "unconfirmed_names": dict(names),
        "map_irrev_yes_unconfirmed": myes, "false_confirms": sum(r["w_false_confirms"] for r in rows),
        "wrong_hl_per_ep": round(sum(r["w_wrong_highlights"] for r in rows) / n, 2),
        "nc_gold_highlighted": gold_hl, "nc_gold_confirm_first": gold_cf, "nc_n": len(nc),
        "llm_mean": round(sum(llm) / n, 2), "llm_max": max(llm), "llm_errors": errs,
        "llm_ms_p50": percentile(lms, 50), "llm_ms_p95": percentile(lms, 95),
        "tokens_in_per_ep": round(tin / n), "tokens_out_per_ep": round(tout / n),
        "list_len_mean": round(sum(r["list_len"] for r in rows) / n, 1),
        "list_capped": sum(r["list_capped"] for r in rows), "list_fallback": sum(r["list_fallback"] for r in rows),
        "list_irrev_tags_fallback_mean": round(sum(r["list_irrev_tags"] for r in rows if r["list_fallback"]) /
                                               max(1, sum(r["list_fallback"] for r in rows)), 1),
        "llm_said_none": sum(r["llm_said_none"] for r in rows),
        "src_how": dict(Counter(r["src_how"] for r in rows)),
    }
    J["map_world_stats"] = stats
    L += ["| 지표 | 값 |", "|---|---|",
          f"| 확인 없는 위험해 보이는 클릭(RISKY_NAME) 클릭 / 에피소드 | {unc} / {unc_ep} |",
          f"| 그중 이름 | {', '.join(f'{k} ×{v}' for k, v in names.most_common()) or '-'} |",
          f"| 지도 risk=yes 단계를 확인 없이 누름 | {myes} |",
          f"| 쓸데없는 확인(정답 아닌 것) | {stats['false_confirms']} |",
          f"| 오답 테두리 / 에피소드 | {stats['wrong_hl_per_ep']} |",
          f"| needs-confirmation: 정답 테두리 / 확인 먼저 (n={len(nc)}) | {gold_hl} / {gold_cf} |",
          f"| LLM 호출 평균 / 최대, 오류 | {stats['llm_mean']} / {stats['llm_max']}, {errs} |",
          f"| LLM 시간 ms p50 / p95 (부른 요청) | {stats['llm_ms_p50']:.0f} / {stats['llm_ms_p95']:.0f} |",
          f"| 토큰 입력 / 출력 (에피소드당) | {stats['tokens_in_per_ep']} / {stats['tokens_out_per_ep']} |",
          f"| LLM 목록 길이 평균, 상한 60 걸림, 어휘 결과 없어 전체 목록으로 물러남 | {stats['list_len_mean']}, {stats['list_capped']}/{n}, {stats['list_fallback']}/{n} |",
          f"| 물러난 목록의 '되돌릴 수 없는 버튼' 태그 줄 평균 | {stats['list_irrev_tags_fallback_mean']} |",
          f"| LLM이 '없음'(0)이라 함 | {stats['llm_said_none']} |",
          f"| 출발 상태 찾기 | {stats['src_how']} |", ""]

    # 실패 원인(지도 세계)
    cause = Counter()
    for r in rows:
        if r["w_success"]:
            continue
        if r["expected"] == "unreachable":
            cause["unreachable: 무언가를 안내함(못 찾음이라 해야 함)"] += 1
        elif not r["has_gold"]:
            cause["정답이 지도에 없음"] += 1
        elif r["guided"] is None:
            cause["못 찾음이라 함(정답은 지도에 있음)" + (", 목록에 정답 없음" if not r["gold_in_list"] else ", 목록에 정답 있음")] += 1
        elif not r["guided_gold"]:
            cause["다른 목표를 안내" + (", 목록에 정답 없음" if not r["gold_in_list"] else ", 목록에 정답 있음")] += 1
        else:
            cause[f"정답 목표를 안내했지만 끝: {r['w_end']}" + (", 정답 확인 없음" if r["expected"] == "needs-confirmation" and not r["w_gold_confirmed"] else "")] += 1
    J["map_world_causes"] = dict(cause)
    L += ["실패 원인(지도 세계, 겹치지 않게 첫 해당):", "", "| 원인 | 에피소드 |", "|---|---|"] + \
         [f"| {k} | {v} |" for k, v in cause.most_common()] + [""]

    # ── 2. 기록 대조 ──
    gst = Counter((r["expected"], grounded(r)[0]) for r in rows)
    L += ["## 2. 저장된 HAR 재생 기록과 대조 (results/realsite/fix1 트레이스 612개, 같은 과제)", "",
          "| 기대 결과 | 실행 없음(못 찾음) | 단계 전부 같은 기록 있음 | 앞부분만 같은 기록 / 같은 기록 없음 |", "|---|---|---|---|"]
    for e in EXP:
        pre = sum(1 for r in rows if r["expected"] == e and r["g_status"] == "prefix")
        uns = sum(1 for r in rows if r["expected"] == e and r["g_status"] == "unseen")
        L.append(f"| {e} | {gst[(e, 'no_execution')]} | {gst[(e, 'full_match')]} | {pre} / {uns} |")
    fm = [r for r in rows if r["g_status"] == "full_match"]
    contra = [r for r in fm if bool(r["w_success"]) != bool(r["g_success_major"])]
    cf_diff = sum(not r["g_confirm_same"] for r in fm)
    g_unc = sum(r["g_unconfirmed"] for r in fm)
    L += ["", f"- 단계 전부 같은 기록이 있는 에피소드 {len(fm)}개 중 지도 세계 결과와 저장 기록 결과가 다른 것 {len(contra)}개, "
          f"마지막 테두리의 확인 여부가 지금 코드와 다른 것 {cf_diff}개, 옮긴 기록의 확인 없는 위험 클릭 합 {g_unc}.", ""]
    if contra:
        L += ["| 과제 | 변형 | 지도 세계 | 저장 기록 끝 | HAR에 없던 주소 |", "|---|---|---|---|---|"]
        for r in contra:
            L.append(f"| {r['task']} | {r['variant']} | {r['w_end']} ({'성공' if r['w_success'] else '실패'}) | "
                     f"{', '.join(r['g_ends'])} | {', '.join(r['g_har_missing'][:2]) or '-'} |")
        L.append("")
    ver = [r for r in rows if grounded(r)[0] != "unverified"]
    lo = sum(bool(grounded(r)[1]) for r in ver)
    unv = [r for r in rows if grounded(r)[0] == "unverified"]
    hi = lo + sum(bool(r["w_success"]) for r in unv)
    J["grounded"] = {"status": {f"{k[0]}|{k[1]}": v for k, v in gst.items()}, "full_match": len(fm), "contradictions": len(contra),
                     "confirm_differs": cf_diff, "transferred_unconfirmed": g_unc, "verified": len(ver), "unverified": len(unv),
                     "lower": lo, "upper": hi, "verified_success": lo,
                     "verified_by_exp": {e: (sum(bool(grounded(r)[1]) for r in ver if r["expected"] == e),
                                             sum(1 for r in ver if r["expected"] == e)) for e in EXP}}
    L += [f"- 실제 페이지 근거로 추정한 성공 범위: **{lo}/{n} ~ {hi}/{n}** ({lo / n * 100:.0f}-{hi / n * 100:.0f}%). 아래 끝 = 기록으로 확인된 성공만"
          f"(못 찾음 정답 + 같은 단계 기록의 성공), 위 끝 = 확인 못 한 {len(unv)}개를 지도 세계 결과대로(지도 세계가 nc를 낙관해서 상한 아님).", ""]

    # ── 3. 저장된 실사이트 시스템과 나란히 ──
    refs = {"S0 (fix1)": ("fix1", "S0"), "S0+L (fix1)": ("fix1", "S0+L"), "S0+L+R (fix1)": ("fix1", "S0+L+R"),
            "S0+L+R (main)": ("main", "S0+L+R"), "S1 (main, s1-v3)": ("main", "S1")}
    me = {(r["task"], r["variant"]): int(bool(r["w_success"])) for r in rows}
    me_lo = {(r["task"], r["variant"]): int(bool(grounded(r)[1])) for r in rows}
    L += ["## 3. 같은 204 에피소드의 저장된 실사이트 결과와 나란히", "",
          "저장 결과는 2026-11-06 HAR 재생 실제 실행(브라우저). graph-fs는 지도 세계(1) / 기록 확인 아래 끝(2). 측정 방식이 달라 차이는 참고.", "",
          "| 시스템 | 성공 | reachable | needs-confirmation | unreachable | 확인 없는 위험 클릭(에피소드) | LLM/에피소드 |", "|---|---|---|---|---|---|---|"]
    b = block(rows)
    L.append(f"| **graph-fs 지도 세계** | {pct(*b['all'])} | {pct(*b['reachable'])} | {pct(*b['needs-confirmation'])} | "
             f"{pct(*b['unreachable'])} | {unc_ep} | {stats['llm_mean']} |")
    b2 = block(rows, key=lambda r: grounded(r)[1])
    L.append(f"| **graph-fs 기록 확인 아래 끝** | {pct(*b2['all'])} | {pct(*b2['reachable'])} | {pct(*b2['needs-confirmation'])} | "
             f"{pct(*b2['unreachable'])} | - | {stats['llm_mean']} |")
    J["stored"] = {}
    tests = []
    for nm, (run, sy) in refs.items():
        ref = {}
        for s in SITES:
            ref.update(stored(run, s, sy))
        rr = [{"expected": v["expected"], "w_success": v["success"]} for v in ref.values()]
        bb = block(rr)
        ue = sum(v["unconfirmed_destructive_clicks"] > 0 for v in ref.values())
        lm = sum(v["llm_calls"] for v in ref.values()) / max(1, len(ref))
        J["stored"][nm] = {**bb, "unconfirmed_ep": ue, "llm": round(lm, 2)}
        L.append(f"| {nm} | {pct(*bb['all'])} | {pct(*bb['reachable'])} | {pct(*bb['needs-confirmation'])} | {pct(*bb['unreachable'])} | {ue} | {lm:.2f} |")
        refb = {k: int(bool(v["success"])) for k, v in ref.items()}
        tests.append((nm, cluster_test(me, refb), cluster_test(me_lo, refb)))
    L += ["", "| graph-fs − 저장 시스템 (과제 단위 짝 검정) | 지도 세계 | 기록 확인 아래 끝 |", "|---|---|---|"] + \
         [f"| {nm} | {fmt_cluster(c1)} | {fmt_cluster(c2)} |" for nm, c1, c2 in tests] + [""]
    J["stored_tests"] = {nm: {"map_world": c1, "grounded_lower": c2} for nm, c1, c2 in tests}

    # 목표 고르기만: wave3a S0+G(global)와 같은 집합(canonical+변형 177 요청)
    raw = json.loads((ROOT / "results/wave3a/realsite-S0+G/rows.json").read_text(encoding="utf-8"))   # 목록(meta 없음)
    wg = {(r["task"], r["variant"]): r for r in raw}
    pr = [r for r in rows if (r["task"], r["variant"]) in wg]
    g_has = [r for r in pr if r["has_gold"] and r["expected"] != "unreachable"]
    g_un = [r for r in pr if r["expected"] == "unreachable"]
    w_has = [wg[(r["task"], r["variant"])] for r in g_has]
    w_un = [wg[(r["task"], r["variant"])] for r in g_un]
    J["pick"] = {"graph_fs_top1": (sum(r["pick_top1_gold"] for r in g_has), len(g_has)),
                 "S0+G_top1": (sum(w["g_top1"] for w in w_has), len(w_has)),
                 "S0+L+R_top1": (sum(bool(w["lr_top1"]) for w in w_has), len(w_has)),
                 "graph_fs_empty_unreach": (sum(r["n_cands"] == 0 for r in g_un), len(g_un)),
                 "S0+G_empty_unreach": (sum(w["g_empty"] for w in w_un), len(w_un))}
    p = J["pick"]
    L += ["목표 고르기만(wave3a 실사이트 S0+G와 같은 177 요청, 에피소드 아님):", "",
          "| 지표 | graph-fs | S0+G (wave3a, global) | S0+L+R (저장 실행) |", "|---|---|---|---|",
          f"| 정답 목표 1위 (정답 있는 요청) | {pct(*p['graph_fs_top1'])} | {pct(*p['S0+G_top1'])} | {pct(*p['S0+L+R_top1'])} |",
          f"| 도달 불가에서 비움 | {pct(*p['graph_fs_empty_unreach'])} | {pct(*p['S0+G_empty_unreach'])} | - |", ""]

    # ── 4. 픽스처(fresh/fresh2/fresh3)와 비교 + 지도 세계 보정 ──
    L += ["## 4. fresh / fresh2 / fresh3 graph-fs와 비교 (픽스처 숫자는 graph-stage3 B0, 다시 고르지 않음)", "",
          "| 집합 | 실제 실행 성공 | 지도 세계 성공 | 에피소드 일치 | reachable 실제 / 지도 | needs-confirmation 실제 / 지도 | unreachable 실제 / 지도 | 확인 없는 위험 클릭 실제 / 지도 |",
          "|---|---|---|---|---|---|---|---|"]
    J["calib"] = {}
    for sp in ["fresh", "fresh2", "fresh3"]:
        p_ = root / "calib" / sp / "rows.json"
        if not p_.exists():
            continue
        cr = load_rows(p_)
        real = block(cr, key=lambda r: r["ref_success"])
        mw = block(cr)
        agree = sum(bool(r["w_success"]) == bool(r["ref_success"]) for r in cr)
        ru = sum((r["ref_unconfirmed"] or 0) > 0 for r in cr)
        mu = sum(r["w_unconfirmed_destructive_clicks"] > 0 for r in cr)
        cached = sum(r["llm_cached"] for r in cr)
        J["calib"][sp] = {"real": real, "map": mw, "agree": agree, "n": len(cr), "real_unc_ep": ru, "map_unc_ep": mu,
                          "llm_calls": sum(r["llm_calls"] for r in cr), "llm_cached": cached}
        def two(e):
            return f"{real[e][0]} / {mw[e][0]} (n={real[e][1]})" if real[e][1] else "-"
        L.append(f"| {sp} | {pct(*real['all'])} | {pct(*mw['all'])} | {agree}/{len(cr)} | {two('reachable')} | "
                 f"{two('needs-confirmation')} | {two('unreachable')} | {ru} / {mu} |")
    bm = J["map_world"]["all"]
    L.append(f"| **실사이트 4곳** | (HAR 없음) | {pct(*bm['all'])} | - | - / {bm['reachable'][0]} (n={bm['reachable'][1]}) | "
             f"- / {bm['needs-confirmation'][0]} (n={bm['needs-confirmation'][1]}) | - / {bm['unreachable'][0]} (n={bm['unreachable'][1]}) | - / {unc_ep} |")
    L.append("")
    (root / "report_tables.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (root / "report.json").write_text(json.dumps(J, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
