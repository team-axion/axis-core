"""지도 완전성 결과 → results/map-completeness/summary.md, cards/<site>.json, docs/figures/completeness-*.svg (자동 생성, 손으로 고치지 말 것).

    python -m eval.completeness_report

입력: results/map-completeness/fixtures/<variant>/<site>.json (eval.completeness_gold), eval/scratch/completeness/<variant>/<site>.trace.json
(발견 기록), results/map-completeness/realsite/<site>/card.json + stability.json (eval.completeness_realsite).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.pipeline import completeness as PC  # noqa: E402
from eval import figures as F  # noqa: E402
from eval.completeness_runs import BASE_DEPTH, SCRATCH, SITES  # noqa: E402

RES = ROOT / "results" / "map-completeness"
FIG = ROOT / "docs" / "figures"
ORDER = ["eval-map", "base", "base-r2", "d1", "d3", "d4", "loads1", "pl20", "pl40", "pl80", "mv-off", "sf", "sf+mv-off", "rs-budget"]
KIND_COLS = ("link", "nav", "form_step", "modal_opener", "inplace_ui", "collection_item")


def load(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def f2(x) -> str:
    return "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))


def fx(site: str, variant: str) -> dict | None:
    return load(RES / "fixtures" / variant / f"{site}.json")


def rate(d: dict | None, *path) -> float | None:
    for k in path:
        if d is None:
            return None
        d = d.get(k)
    return d


def row_vals(r: dict) -> dict:
    k = r["actions_by_kind"]
    g = r["goals"]["all"]
    return {"loads": r["build_cost"]["page_loads"], "states": r["states"]["map_states"],
            "stateR": rate(r, "states", "recall_core", "rate"), "merge": rate(r, "states", "over_merge_map", "rate"),
            "edgeR": rate(r, "edges", "triple_recall_core", "rate"),
            **{c: rate(k, c, "recall", "rate") for c in KIND_COLS},
            "commit": rate(k, "commit", "element_found", "rate"), "commit_n": rate(k, "commit", "n"),
            "goal_in": rate(g, "goal_in_map", "rate"), "goal_reach": rate(g, "goal_reachable_in_map", "rate"),
            "path_valid": rate(g, "path_valid", "rate"),
            "nc_goal": rate(r["goals"].get("needs-confirmation"), "goal_reachable_in_map", "rate")}


def fixture_tables() -> list[str]:
    L = ["## 1. 픽스처: 정답 대비 완전성, 설정별 [측정]", "",
         "칸: 문서 로드(빌더가 센 문서 요청), 상태R = core 정답 상태 재현율, 과병합 = 지도 상태 중 정답 둘 이상을 먹은 몫, 간선R = core 전이 (src, 요소, dst) 재현율,",
         "종류별 = 출발이 core인 정답 전이 중 도착까지 맞은 몫(commit은 요소 발견), 목표 = 과제 정답 목표가 지도에 있음 / 있고 plan()으로 감 / 그 경로가 정답에서도 맞음,",
         "확인 목표 = needs-confirmation 과제의 목표 도달. `-` = 그 종류 정답 전이 없음.", ""]
    for site in SITES:
        L += [f"### {site}", "",
              "| 설정 | 문서 로드 | 상태 | 상태R | 과병합 | 간선R | link | nav | form_step | modal | inplace | collection | commit 발견 | 목표 있음 | 목표 도달 | 경로 유효 | 확인 목표 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for v in ORDER:
            r = fx(site, v)
            if not r:
                continue
            x = row_vals(r)
            L.append(f"| {v} | {x['loads']} | {x['states']} | {f2(x['stateR'])} | {f2(x['merge'])} | {f2(x['edgeR'])} | "
                     + " | ".join(f2(x[c]) for c in KIND_COLS)
                     + f" | {f2(x['commit'])} ({x['commit_n'] or 0}) | {f2(x['goal_in'])} | {f2(x['goal_reach'])} | {f2(x['path_valid'])} | {f2(x['nc_goal'])} |")
        L.append("")
    return L


def causes_table() -> list[str]:
    L = ["## 2. 빠진 것의 원인 (픽스처, 설정 base / eval-map) [측정 + 규칙 판단]", "",
         "원인 하나씩(우선순위 risky > form_step > over_merge > budget > 나머지, `eval/completeness_gold.py`). 빠진 core 정답 상태는 부모가 빠진 경우 부모 원인을 물려받음(via_upstream).", "",
         "| 사이트 | 설정 | 빠진 core 상태 | 상태 원인 | 못 맞춘 전이(출발 core, commit/off_site 뺌) | 전이 원인 |", "|---|---|---|---|---|---|"]
    tot_s, tot_t = Counter(), Counter()
    for site in SITES:
        for v in ("eval-map", "base", "sf"):
            r = fx(site, v)
            if not r:
                continue
            ms, mt = r["missing_core_states"], r["missing_transitions_core_src"]
            if v == "base":
                tot_s.update(ms["by_cause"])
                tot_t.update(mt["by_cause"])
            L.append(f"| {site} | {v} | {ms['n']} (부모 원인 {ms.get('via_upstream', 0)}) | {ms['by_cause']} | {mt['n']} | {mt['by_cause']} |")
    L += ["", f"base 합계: 상태 {dict(tot_s.most_common())}, 전이 {dict(tot_t.most_common())}", ""]
    return L


def kinds_table() -> list[str]:
    L = ["## 3. 행동 종류별 (base, 4 픽스처 합) [측정]", "", "| 종류 | 정답 전이 | 요소 발견 | 도착까지 맞음 | 못 맞춘 원인 |", "|---|---|---|---|---|"]
    agg: dict = {}
    for site in SITES:
        r = fx(site, "base")
        if not r:
            continue
        for k, v in r["actions_by_kind"].items():
            a = agg.setdefault(k, {"n": 0, "el": 0, "ok": 0, "c": Counter()})
            a["n"] += v["n"]
            a["el"] += v["element_found"]["k"]
            a["ok"] += v["recall"]["k"]
            a["c"].update(v["missing_by_cause"])
    for k, a in sorted(agg.items(), key=lambda kv: -kv[1]["n"]):
        L.append(f"| {k} | {a['n']} | {a['el'] / a['n']:.2f} | {a['ok'] / a['n']:.2f} | {dict(a['c'].most_common(4))} |")
    return L + [""]


def saturation_fixtures() -> list[str]:
    L = ["## 4. 포화: 문서 로드 대비 발견 (픽스처 base 빌드의 발견 기록) [측정]", "",
         "상태 = 그 시점까지 만든 상태 수(끝 템플릿 합치기 전), 본 URL = 후보 요소에서 본 같은 출처 href(방문 안 한 것 포함).",
         "'50% 로드에서' = 전체 문서 로드의 절반을 썼을 때 최종 상태 수의 몇 %를 찾았나. '마지막 20%' = 마지막 20% 로드 동안 새 상태 수.", "",
         "| 사이트 | 설정 | 문서 로드 | 상태 | 25% 로드 | 50% 로드 | 75% 로드 | 마지막 20% 새 상태 | 본 URL(끝) | 마지막 20% 새 URL |", "|---|---|---|---|---|---|---|---|---|---|"]
    series = {}
    for site in SITES:
        for v in ("base", "sf", "rs-budget"):
            t = load(SCRATCH / v / f"{site}.trace.json")
            if not t or not t["events"]:
                continue
            ev = [e for e in t["events"] if e["kind"] == "state"]
            end = t["events"][-1]
            D, S = end["doc"] or 1, end["states"] or 1

            def at(frac):
                return max([e["states"] for e in ev if e["doc"] <= frac * D] or [0]) / S
            last = S - max([e["states"] for e in ev if e["doc"] <= 0.8 * D] or [0])
            seen = t["urls_first_seen"]
            last_u = sum(1 for d, _ in seen if d > 0.8 * D)
            L.append(f"| {site} | {v} | {D} | {S} | {at(.25):.0%} | {at(.5):.0%} | {at(.75):.0%} | {last} | {len(seen)} | {last_u} |")
            if v == "base":
                series[site] = [(round(x / 10, 1), at(x / 10), 0.0) for x in range(0, 11)]
    if series:
        p = F.line_chart(series, FIG / "completeness-saturation-fixtures.svg", "픽스처 base 빌드: 문서 로드 몫 vs 찾은 상태 몫",
                         "쓴 문서 로드 / 전체", "찾은 상태 / 최종 상태")
        L += ["", f"![saturation](../../docs/figures/{p.name})"]
    return L + [""]


def ranking() -> list[str]:
    """base 대비 설정 변경의 목표 도달/간선 재현율 변화와 문서 로드 변화. 4 픽스처 평균."""
    L = ["## 5. 빌더 변경별 완전성 이득 / 추가 문서 로드 (base 대비, 4 픽스처) [측정]", "",
         "Δ = 변형 − base(사이트별 차이의 평균). '100 로드당' = Δ목표 도달 / (Δ문서 로드 합 / 100), 로드가 줄면 '줄인 로드의 값'.", "",
         "| 변형 | Δ문서 로드(합) | Δ목표 도달(평균) | Δ경로 유효 | Δ간선R core | Δcommit 발견 | Δ상태R core | Δ과병합 | 100 로드당 Δ목표 도달 |",
         "|---|---|---|---|---|---|---|---|---|"]
    rows = []
    for v in ORDER:
        if v in ("eval-map", "base"):
            continue
        if v == "d4":
            continue
        ds = []
        for site in SITES:
            vv = f"d{BASE_DEPTH[site] + 1}" if v == "d3" else v      # d3 줄 = 깊이 +1 (mini/shop d3, saesol/riverside d4)
            if vv == "d3" and BASE_DEPTH[site] == 3:
                continue
            a, b = fx(site, "base"), fx(site, vv)
            if a and b:
                ds.append((row_vals(a), row_vals(b)))
        if not ds:
            continue

        def d(k):
            vals = [(y[k] or 0) - (x[k] or 0) for x, y in ds if x[k] is not None or y[k] is not None]
            return sum(vals) / len(vals) if vals else None
        dl = sum((y["loads"] or 0) - (x["loads"] or 0) for x, y in ds)
        g = d("goal_reach")
        per = (g / (dl / 100)) if dl and g is not None else None
        rows.append((v, dl, g, d("path_valid"), d("edgeR"), d("commit"), d("stateR"), d("merge"), per, len(ds)))
    for v, dl, g, pv, e, c, s, mg, per, n in rows:
        v = "depth +1" if v == "d3" else v
        L.append(f"| {v} (n={n}) | {dl:+d} | {g:+.3f} | {pv:+.3f} | {e:+.3f} | {c:+.3f} | {s:+.3f} | {mg:+.3f} | {'-' if per is None else f'{per:+.3f}'} |")
    return L + [""]


def suspect_table() -> list[str]:
    tp = fp = fn = 0
    for site in SITES:
        for v in ("eval-map", "base"):
            r = fx(site, v)
            if r:
                s = r["suspect_vs_gold"]
                tp, fp, fn = tp + s["tp"], fp + s["fp"], fn + s["fn"]
    p = tp / (tp + fp) if tp + fp else None
    rr = tp / (tp + fn) if tp + fn else None
    return ["## 6. 카드의 '단어 칸 *' 표시 vs 정답 과병합 (픽스처 eval-map + base, 페이지 상태) [측정]", "",
            f"TP {tp}, FP {fp}, FN {fn} → 정밀도 {f2(p)}, 재현율 {f2(rr)}. (정답 없는 실사이트에서 과병합 '노출'로만 쓰는 근거)", ""]


def realsite() -> tuple[list[str], dict]:
    cards = {}
    L = ["## 7. 실사이트 추정 (정답 없음) [측정, 추정치는 추론 포함]", ""]
    rs = {}
    for site in ("govuk", "datago", "konkuk", "sauce", "dmv"):
        r = load(RES / "realsite" / site / "card.json")
        if r:
            rs[site] = r
    if not rs:
        return L + ["(실행 안 함)", ""], cards
    L += ["### 7.1 지도 카드 (지도만)", "", PC.table([r["card"] for r in rs.values()]), ""]
    L += ["### 7.2 도착 모름 사유 묶음, 깊이별 frontier (c)", "", "| 사이트 | 사유 묶음 | 깊이별 (상태 / 전이 / 모름) |", "|---|---|---|"]
    for s, r in rs.items():
        fr = r["card"]["frontier"]
        dep = "; ".join(f"d{k}: {v['states']} / {v['transitions']} / {v['unknown']}" for k, v in fr["by_depth"].items())
        L.append(f"| {s} | {fr['by_group']} | {dep} |")
    L += ["", "### 7.3 상호작용 뒤에만 있는 것 (d)", "", "| 사이트 | 상태 종류 | 상호작용 뒤 상태 몫 | 상호작용 뒤 전이 몫 | 여는 행동(결과 모름) | 여는 요소 결과 한 번도 못 봄 |", "|---|---|---|---|---|---|"]
    for s, r in rs.items():
        it = r["card"]["interaction"]
        L.append(f"| {s} | {it['states_by_kind']} | {f2(it['inplace_state_share'])} | {f2(it['transitions_only_after_interaction_share'])} | "
                 f"{it['opener_actions']} ({it['opener_unresolved']}) | {it['opener_elements_unresolved']}/{it['opener_elements']} |")
    L += ["", "### 7.4 HTML 링크 BFS 포화 (a) + 독립 표본 (b)", "",
          "받기: 익명 GET, robots 지킴, 2 s 간격, 사이트당 상한 60(robots.txt·사이트맵·리다이렉트 포함). BFS는 JS 없이 HTML 링크만이라 빌더 크롤과 다르다.",
          "표본 맞춤: 정확 = 지도가 방문한 URL, 템플릿 = 정확 또는 페이지 상태 url_template에 맞음, 좁은 템플릿 = 첫 칸 '*' 템플릿(/*) 빼고.", "",
          "| 사이트 | 요청(상한) | BFS 쪽 | 템플릿(받은 쪽) | 마지막 20% 새 템플릿/쪽 | 발견 URL / 템플릿 | 사이트맵 URL | 사이트맵 표본: 정확 / 템플릿 / 좁은 | 링크 표본: 정확 / 템플릿 / 좁은 | Chapman 템플릿 수(사이트맵) | 지도 몫 |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, r in rs.items():
        fe = r.get("fetch")
        if not isinstance(fe, dict) or "saturation_html_bfs" not in r:
            L.append(f"| {s} | - | {fe if isinstance(fe, str) else (fe or {}).get('note', '-')} | | | | | | | | |")
            continue
        sat = r["saturation_html_bfs"]
        last = sat["curve"][-1] if sat["curve"] else {}

        def cov(c):
            if not c:
                return "-"
            return (f"{c['exact']['k']}/{c['n']} / {c['template']['k']}/{c['n']} {c['template']['ci95']} / "
                    f"{c['template_narrow']['k']}/{c['n']} {c['template_narrow']['ci95']}")
        cr = r.get("capture_recapture_sitemap") or {}
        L.append(f"| {s} | {fe['loads']} ({fe['cap']}){' 정지: ' + fe['stopped'] if fe.get('stopped') else ''} | {sat['pages']} | "
                 f"{last.get('templates_fetched', '-')} | {f2(sat['tail_new_templates_per_page'])} | {last.get('discovered', '-')} / {last.get('templates_discovered', '-')} | "
                 f"{fe['sitemap'].get('urls', 0)} | {cov(r.get('sample_sitemap'))} | {cov(r.get('sample_links'))} | "
                 f"{cr.get('N_hat', '-')} {cr.get('ci95', '')}{' (m=' + str(cr.get('m')) + ', 불안정)' if cr.get('unstable') else ''} | {f2(cr.get('map_share'))} {cr.get('map_share_ci95', '')} |")
    series = {}
    for s, r in rs.items():
        sat = r.get("saturation_html_bfs")
        if sat and sat["curve"]:
            c = sat["curve"]
            T = c[-1]["templates_discovered"] or 1
            series[s] = [(e["fetched"], e["templates_discovered"] / T, 0.0) for e in c[:: max(1, len(c) // 10)]]
    if series:
        p = F.line_chart(series, FIG / "completeness-saturation-realsite.svg", "실사이트 HTML BFS: 받은 쪽 vs 발견 템플릿(끝 대비)",
                         "받은 쪽 수", "발견한 URL 템플릿 / 끝")
        L += ["", f"![realsite saturation](../../docs/figures/{p.name})"]
    st = load(RES / "realsite" / "stability.json") or []
    L += ["", "### 7.5 빌드 사이 안정성 (e)", "", "| 사이트 | 두 빌드 | 상태 수 | 상태 키 Jaccard | 행동 키 Jaccard | 공통 행동 dst 일치 | ID Jaccard 상태/행동 | 한쪽에만 있는 상태(예) |",
          "|---|---|---|---|---|---|---|---|"]
    for x in (load(RES / "fixtures" / "stability-base-r2.json") or []) + st:
        only = (x["states_only_a"][:2] + x["states_only_b"][:2])
        L.append(f"| {x['site']} | {x['note']} | {x['states']} | {x['state_key_jaccard']} | {x['action_key_jaccard']} | "
                 f"{f2(x['dst_agreement_known'])} ({x['dst_known_shared']}) | {x['id_state_jaccard']} / {x['id_action_jaccard']} | {'; '.join(only)[:160]} |")
    L += ["", "### 7.6 실사이트 과제 목표가 지도에 있나 + S0 실패 나누기 (f, LLM 0)", "",
          "목표 위치: state/action = 정답 화면/요소가 지도에 있음, link_only = 정답으로 가는 링크만 있음(도착 모름), not_in_map = 없음. S0 = results/realsite/fix1(마지막 단계 확인 수정 뒤, 휴리스틱 라벨).", "",
          "| 사이트 | 과제(unreachable 뺌) | 목표 위치 | 지도에 있고 plan() 됨 | 작성자 map_goal과 일치 | S0 에피소드: 위치/결과 | S0 실패 끝 모양 |", "|---|---|---|---|---|---|---|"]
    for s, r in rs.items():
        t = r.get("tasks")
        if not t:
            continue
        s0 = t["s0"].get("fix1") or {}
        L.append(f"| {s} | {t['tasks']} | {t['where']} | {t['in_map_and_plan']} | {t['agree_with_author_map_goal']} | {s0.get('by_where')} | {s0.get('fail_ends')} |")
    for s, r in rs.items():
        cards[s] = {"site": s, "kind": "realsite", "map_card": r["card"],
                    "estimators": {k: _slim(r.get(k)) for k in ("fetch", "saturation_html_bfs", "sample_sitemap", "sample_links",
                                                                 "capture_recapture_sitemap", "capture_recapture_links")},
                    "tasks": {k: (r.get("tasks") or {}).get(k) for k in ("tasks", "where", "in_map_and_plan", "s0")},
                    "stability": [x for x in st if x["site"] in (s, f"{s}-demo")]}
    return L + [""], cards


def _slim(x):
    if isinstance(x, dict):
        return {k: v for k, v in x.items() if k not in ("curve",)} | ({"curve_points": len(x["curve"])} if "curve" in x else {})
    return x


def fixture_cards() -> dict:
    out = {}
    for site in SITES:
        r = fx(site, "base")
        if r:
            out[site] = {"site": site, "kind": "fixture", "map_card": r["card"],
                         "gold": {"variant": "base", **{k: v for k, v in row_vals(r).items()},
                                  "missing_core_states": r["missing_core_states"]["by_cause"],
                                  "missing_transitions": r["missing_transitions_core_src"]["by_cause"]}}
    return out


def main() -> int:
    FIG.mkdir(parents=True, exist_ok=True)
    L = ["# 지도 완전성 결과 (자동 생성: python -m eval.completeness_report, 손으로 고치지 말 것)", "",
         "해석과 한계는 docs/map-completeness.md. LLM 호출 0.", ""]
    L += fixture_tables() + causes_table() + kinds_table() + saturation_fixtures() + ranking() + suspect_table()
    rl, rcards = realsite()
    L += rl
    cards = {**fixture_cards(), **rcards}
    (RES / "cards").mkdir(parents=True, exist_ok=True)
    for s, c in cards.items():
        (RES / "cards" / f"{s}.json").write_text(json.dumps(c, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    L += ["## 8. 완전성 카드 한 줄씩 (지도만 부분, 게이트 제안은 적용 안 함)", "", PC.table([c["map_card"] for c in cards.values()]), ""]
    (RES / "summary.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {RES / 'summary.md'} ({len(cards)} cards)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
