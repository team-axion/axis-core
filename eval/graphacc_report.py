"""지도 정확도 결과 표/그림: results/graph-accuracy/runs/<tag>/ → results/graph-accuracy/summary[-<tag>].md, docs/figures/graphacc-*.svg

    python -m eval.graphacc_report [--tag main]
"""
from __future__ import annotations

import argparse
import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import figures as F  # noqa: E402
from eval.graph_accuracy import headline  # noqa: E402
from eval.graphacc_runs import RESULTS, SITES, variants  # noqa: E402

FIG = ROOT / "docs" / "figures"
COLS = [("state_recall_core", "상태R core"), ("purity", "순도"), ("over_merge", "과병합"), ("over_split", "과분할"),
        ("triple_p", "간선P"), ("triple_r_core", "간선R core"), ("discovery", "요소 발견"), ("unknown_gold_known", "모르는 도착"),
        ("risk_guarded_r", "위험R(확인)"), ("path_valid", "경로 유효")]


def load(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def fmt(x) -> str:
    return "-" if x is None else f"{x:.2f}"


def ci_cell(m: dict) -> str:
    if not m or m.get("rate") is None:
        return "-"
    c = m.get("ci95")
    return f"{m['rate']:.2f} [{c[0]:.2f}, {c[1]:.2f}]" if c else f"{m['rate']:.2f}"


def spearman(x: list, y: list) -> float | None:
    import numpy as np
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None

    def rank(v):
        v = np.asarray(v, dtype=float)
        order = v.argsort()
        r = np.empty(len(v))
        r[order] = np.arange(len(v))
        for val in set(v):                   # 같은 값은 평균 순위
            idx = v == val
            r[idx] = r[idx].mean()
        return r
    return round(float(np.corrcoef(rank(x), rank(y))[0, 1]), 3)


def scatter(points: list[tuple[float, float, str, int]], path: Path, title: str, xlabel: str, ylabel: str,
            names: list[str], w: int = 720, h: int = 420) -> Path:
    """points: (x 0-1, y 0-1, 툴팁, 색 번호). 축 0-100%."""
    l, r, t, b = 64, 170, 44, 52
    pw, ph = w - l - r, h - t - b
    X = lambda v: l + pw * v  # noqa: E731
    Y = lambda v: t + ph * (1 - v)  # noqa: E731
    out = []
    for v in (0, .25, .5, .75, 1):
        out.append(f'<line x1="{l}" x2="{l + pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{F.GRID}"/>')
        out.append(f'<text x="{l - 8}" y="{Y(v) + 4:.1f}" {F.FONT} font-size="11" fill="{F.MUTED}" text-anchor="end">{v:.0%}</text>')
        out.append(f'<text x="{X(v):.1f}" y="{t + ph + 18}" {F.FONT} font-size="11" fill="{F.MUTED}" text-anchor="middle">{v:.0%}</text>')
    out.append(f'<text x="{l + pw / 2}" y="{h - 12}" {F.FONT} font-size="12" fill="{F.MUTED}" text-anchor="middle">{escape(xlabel)}</text>')
    out.append(f'<text transform="translate(16 {t + ph / 2}) rotate(-90)" {F.FONT} font-size="12" fill="{F.MUTED}" '
               f'text-anchor="middle">{escape(ylabel)}</text>')
    for x, y, tip, c in points:
        out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="5" fill="{F.SERIES[c % len(F.SERIES)]}" fill-opacity="0.8" '
                   f'stroke="{F.SURFACE}" stroke-width="1.5"><title>{escape(tip)}</title></circle>')
    for i, name in enumerate(names):
        yy = t + 8 + i * 20
        out.append(f'<circle cx="{w - r + 30}" cy="{yy - 4}" r="5" fill="{F.SERIES[i % len(F.SERIES)]}"/>')
        out.append(f'<text x="{w - r + 42}" y="{yy}" {F.FONT} font-size="12" fill="{F.INK}">{escape(name)}</text>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(F._svg(w, h, out, title), encoding="utf-8")
    return path


def table(rows: list[tuple[str, dict]], first: str) -> list[str]:
    L = [f"| {first} | 상태/행동 | 문서 로드 | " + " | ".join(n for _, n in COLS) + " |",
         "|---" * (len(COLS) + 3) + "|"]
    for name, r in rows:
        h = headline(r)
        L.append(f"| {name} | {h['map_states']}/{h['map_actions']} | {r['build_cost'].get('page_loads')} | "
                 + " | ".join(fmt(h.get(k)) for k, _ in COLS) + " |")
    return L


def report(tag: str) -> str:
    runs = RESULTS / "runs" / tag
    L = [f"# 지도 정확도 결과 ({tag})", "",
         "자동 생성(`python -m eval.graphacc_report --tag " + tag + "`). 정의와 해석은 `docs/graph-accuracy.md`. "
         "칸: 상태R core = core 정답 상태 재현율, 순도 = 정답 하나에만 대응하는 지도 상태 비율, 과병합 = 정답 둘 이상을 먹은 지도 상태 비율, "
         "과분할 = 지도 상태 둘 이상으로 갈린 정답 상태 비율, 간선P = (src,요소,dst) 정밀도, 간선R core = core 상태끼리 비가역 아닌 정답 전이 재현율, "
         "요소 발견 = 정답 전이의 요소가 지도에 있는 비율, 모르는 도착 = 정답은 아는데 지도 dst null, 위험R(확인) = 정답 비가역 행동에 위젯이 확인을 거는 비율, "
         "경로 유효 = 과제 목표까지 지도 경로를 정답 그래프에서 걸으면 목표에 닿는 비율.", ""]
    # 1. 평가 지도
    ev = [(s, load(runs / "eval" / f"{s}.json")) for s in SITES]
    ev = [(s, r) for s, r in ev if r]
    if ev:
        L += ["## 1. 평가에 쓴 지도 (eval/env.py MAP_DIRS, 95% 부트스트랩)", "",
              "| 사이트 | 지도 | 상태R core | 순도 | 과병합(지도) | 과분할 | 간선P | 간선R core | 모르는 도착 | 위험R(확인) | 경로 유효 | locator 유효 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for s, r in ev:
            st, e, k = r["states"], r["edges"], r["risk"]
            L.append(f"| {s} | {r['version_id']} | {ci_cell(st['state_recall_core'])} | {ci_cell(st['state_purity'])} | "
                     f"{ci_cell(st['over_merge_map'])} | {ci_cell(st['over_split_gold'])} | {ci_cell(e['triple_precision'])} | "
                     f"{ci_cell(e['triple_recall_core'])} | {ci_cell(e['unknown_rate_gold_known'])} | {ci_cell(k['recall_guarded'])} | "
                     f"{ci_cell(r['paths']['path_valid'])} | {ci_cell(r.get('locators', {}).get('valid'))} |")
        L.append("")
    # 2. 빌더 설정
    curve = {}
    for s in SITES:
        rows = []
        for v in variants(s):
            r = load(runs / "builds" / v / f"{s}.json")
            if r:
                rows.append((v, r))
        if not rows:
            continue
        L += [f"## 2. 빌더 설정 변형: {s} (지금 빌더, 기본 = 평가 지도 설정)", ""] + table(rows, "변형") + [""]
        base = dict(rows)
        if "base" in base and "base-r2" in base:
            h1, h2 = ({k: v for k, v in headline(base[x]).items() if k != "locator_valid"} for x in ("base", "base-r2"))
            from axis.build._paths import models as M
            cv = M.compare_versions(M.load_version(base["base"]["map"]), M.load_version(base["base-r2"]["map"]))
            j = {k: cv.get(k) for k in ("state_jaccard", "action_jaccard", "dst_agreement")}
            L += [f"같은 설정 두 번 빌드(base vs base-r2): 지표 같음 {h1 == h2}, compare_versions {j}", ""]
        loc = base.get("base", {}).get("locators")
        if loc:
            L += [f"base 지도 locator 유효(맞춘 행동 무작위 120개): {ci_cell(loc['valid'])}, 결과 {loc['results']}", ""]
        pts = [(r["build_cost"]["page_loads"], headline(r)) for v, r in rows if v.startswith("pl") or v == "base"]
        if pts:
            curve[s] = sorted(pts, key=lambda p: p[0])
    for metric, label in (("triple_r_core", "간선 재현율(core)"), ("path_valid", "경로 유효"), ("state_recall_core", "상태 재현율(core)")):
        series = {s: [(x, h[metric] or 0.0, 0.0) for x, h in pts] for s, pts in curve.items() if pts}
        if series:
            p = F.line_chart(series, FIG / f"graphacc-budget-{metric}-{tag}.svg",
                             f"문서 로드 예산 vs {label} ({tag})", "빌드 문서 로드(실제 쓴 수, 상한 20/40/80/160 + 기본)", label)
            L += [f"![budget {metric}](../../docs/figures/{p.name})", ""]
    # 3. RQ2
    rq = runs / "rq2"
    if rq.exists():
        L += ["## 3. RQ2 노이즈 지도: 그래프 정확도 vs S0 안내 성공 (results/rq2, 같은 seed 지도)", "",
              "| 변형 | 사이트 | 상태R | 간선P | 간선R core | 경로 도달 | 경로 유효 | S0 성공 |", "|---|---|---|---|---|---|---|---|"]
        pts, xs = [], {}
        for vd in sorted(rq.iterdir()):
            for s in ("mini-admin", "shop-site"):
                r = load(vd / f"{s}.json")
                res = ROOT / "results" / "rq2" / vd.name / "results.json"
                if not r or not res.exists():
                    continue
                ep = [x for x in json.loads(res.read_text(encoding="utf-8"))["rows"] if x["site"] == s and x["system"] == "S0"]
                succ = sum(x["success"] for x in ep) / len(ep)
                h = headline(r)
                pts.append((vd.name, s, h, succ))
                L.append(f"| {vd.name} | {s} | {fmt(r['states']['state_recall']['rate'])} | {fmt(h['triple_p'])} | "
                         f"{fmt(h['triple_r_core'])} | {fmt(h['path_reach'])} | {fmt(h['path_valid'])} | {succ:.2f} |")
        L += ["", "Spearman 순위 상관(지표 vs S0 성공, 변형 점 단위):", "",
              "| 지표 | 전체 | mini-admin | shop-site |", "|---|---|---|---|"]
        for k, name in (("path_valid", "경로 유효"), ("path_reach", "경로 도달"), ("triple_r_core", "간선R core"),
                        ("triple_p", "간선P"), ("pair_r", "쌍R"), ("state_recall", "상태R(전체)"), ("purity", "순도")):
            row = []
            for site in (None, "mini-admin", "shop-site"):
                sel = [p for p in pts if site is None or p[1] == site]
                row.append(spearman([p[2][k] or 0 for p in sel], [p[3] for p in sel]))
            L.append(f"| {name} | " + " | ".join("-" if v is None else f"{v:+.2f}" for v in row) + " |")
        sc = scatter([(p[2]["path_valid"] or 0, p[3], f"{p[0]} {p[1]}: 경로 유효 {p[2]['path_valid']:.2f}, 성공 {p[3]:.2f}",
                       0 if p[1] == "mini-admin" else 1) for p in pts],
                     FIG / f"graphacc-rq2-pathvalid-{tag}.svg", "RQ2 노이즈 지도: 경로 유효 vs S0 성공",
                     "경로 유효(정답 그래프에서 걸어 본 지도 경로)", "S0 안내 성공(225 에피소드 중 사이트 몫)",
                     ["mini-admin", "shop-site"])
        L += ["", f"![rq2 scatter](../../docs/figures/{sc.name})", ""]
    # 4. 실패 원인
    at = load(RESULTS / "attribution.json")
    if at:
        L += ["## 4. S0 실패 중 그래프가 원인인 몫 (과제 경로 검사)", "",
              "| 실행 | 에피소드 | 실패 | 그래프(경로 무효) | 그래프 약함(합침/접힌 슬롯 경유) | 경로 유효(검색/위젯) | 검색 1위 아님 | unreachable 과제 | 범위 밖 | 그래프 몫 하한 / 상한 | 그래프 세부 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, d in at.items():
            c = d["classes"]
            oos = sum(v for k, v in c.items() if k.startswith("unscored"))
            L.append(f"| {name} | {d['episodes']} | {d['failed']} | {c.get('graph', 0)} | "
                     f"{c.get('graph_weak(유효지만 합쳐진 상태/접힌 슬롯 경유)', 0)} | "
                     f"{c.get('not_graph(경로 유효: 검색/위젯/실행)', 0)} | {c.get('retrieval(경로는 유효, 검색 1위 아님)', 0)} | "
                     f"{c.get('unreachable_task(그래프 판정 밖)', 0)} | {oos} | {fmt(d['graph_share_of_reachable_failures'])} / "
                     f"{fmt(d.get('graph_share_upper'))} | "
                     f"{d['graph_detail']} |")
        L.append("")
    # 5. 실사이트
    rs = [(s, load(RESULTS / "realsite" / s / "score.json")) for s in ("govuk", "datago")]
    rs = [(s, r) for s, r in rs if r]
    if rs:
        L += ["## 5. 실사이트 작은 표본 (손 라벨)", "",
              "| 사이트 | 쌍(지도 같음/다름) | 과병합 | 과분할 | 행동 도착 정밀도(dst 앎) | 모르는 도착 | 위험 yes 정밀도 | 사전 표본 clickable 발견 | 자기 일치(쌍 κ / 행동 범주 κ) |",
              "|---|---|---|---|---|---|---|---|---|"]
        for s, r in rs:
            p, a = r["pairs"], r["actions"]
            sa = r.get("self_agreement", {})
            kap = f"{sa.get('pairs_3class', {}).get('kappa')} / {sa.get('action_dst_category', {}).get('kappa')}" if sa else "-"
            L.append(f"| {s} | {p['map_same']}/{p['map_diff']} | {ci_cell(p['over_merge'])} | {ci_cell(p['over_split'])} | "
                     f"{ci_cell(a['dst_precision'])} | {ci_cell(a['unknown_rate'])} | {ci_cell(r['flagged']['precision'])} | "
                     f"{ci_cell(r['clickables']['found'])} | {kap} |")
        L.append("")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tag", default="main")
    a = ap.parse_args(argv)
    md = report(a.tag)
    out = RESULTS / ("summary.md" if a.tag == "main" else f"summary-{a.tag}.md")
    out.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
