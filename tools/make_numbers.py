"""헤드라인 숫자를 results/**에서 다시 계산해 results/numbers.json 하나에 모은다(값마다 출처 경로).

    python tools/make_numbers.py            # -> results/numbers.json
    python tools/render_numbers.py          # numbers.json -> slides/script.md, report/numbers.tex, README/docs 블록

LLM 0회, 네트워크 0. 계산은 eval/의 함수(load_runs, paired, lat, wilson, rq2, realsite_report)를 그대로 쓴다.
슬라이드(slides/build.py), 대본(slides/script.md.tmpl), 보고서(report/main.tex의 \\nm{키}), README/docs 블록은 숫자를 손으로 적지 않고
여기 키를 쓴다. 검사: python -m tests.test_numbers

항목 = {"value": 계산값, "text": 본문에 들어가는 글자, "source": 출처(경로[, 설명])}.
- 퍼센트는 text에 % 없이 정수("22"). 대본/문서는 "{{키}}%", LaTeX는 "\\nm{키}\\%".
- p 값 text는 "p < 0.0001" / "p = 0.019"처럼 기호까지 넣는다.
- 반복이 있는 지연은 반복별 p50의 중앙값(text)과 범위(키.range). 공유 LLM 서버라 반복마다 흔들린다는 말은 numbers.latency_note 한 번.
- 결과 파일이 없는 숫자(빌더 측정, /tmp에만 있던 재실행 등)는 doc()으로 문서 위치를 출처로 적고, 그 글자가 문서에 정말 있는지 확인한다.

새 실험(예: S1+M, S0+G)을 더하려면: 결과 디렉터리를 FRESH(또는 새 dict)에 한 줄 더하고 아래 같은 함수를 부르면 키가 생긴다.
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import rq2  # noqa: E402
from eval import tasks as T  # noqa: E402
from eval.compare import failure_kind, lat, load_runs, paired  # noqa: E402
from eval.stats import mcnemar_exact, wilson  # noqa: E402

R = ROOT / "results"
OUT = R / "numbers.json"
NUMS: dict[str, dict] = {}

# fresh held-out 68과제(docs/eval.md §17-18): 이름 -> 결과 디렉터리. 반복이 있으면 목록.
# 헤드라인 = final-v1(eval/final_runs.sh, git 54aca5e6, 한 커밋에서 전부). review-3 §6.8 결정. 성공률 분모는 mode=stop 340만 쓴다.
# 결과 파일의 352행 = stop 340 + 확인 뒤 누르기(final-click) 12. final 모드는 정의가 달라 fresh.<시스템>.final.* 키로 따로 둔다.
FRESH = {"S0": ["final-v1/S0"], "S0+L+R": ["final-v1/S0+L+R"],
         "S1": ["final-v1/S1-rep1", "final-v1/S1-rep2", "final-v1/S1-rep3"],
         "S0+G": ["final-v1/S0+G"], "S1+M": ["final-v1/S1+M"], "S1-v3n": ["final-v1/S1-v3n"],
         "S1+M-v3n": ["final-v1/S1+M-v3n"], "S0-bv02": ["final-v1/S0-bv02"]}
# 11/6 첫 fresh 실행(fresh-v2): 옛 헤드라인. 비교용으로 성공률만 남긴다(키 fresh_v2.*).
FRESH_V2 = {"S0": ["fresh-v2/S0"], "S0+L+R": ["fresh-v2/S0+L+R"], "S1": ["fresh-v2/S1-rep1"]}
# 옛 TEST(docs/eval.md §11-12, 오염됨): 같은 꼴
OLDTEST = {"S0": ["rq1-test/S0-rep1", "rq1-test/S0-rep2", "rq1-test/S0-rep3"], "S0+L": ["rq1-test/S0+L"], "S0+R": ["rq1-test/S0+R"],
           "S0+L+R": ["rq1-test/S0+L+R-rep1", "rq1-test/S0+L+R-rep2", "rq1-test/S0+L+R-rep3"],
           "S1": ["rq1-test/S1-rep1", "rq1-test/S1-rep2", "rq1-test/S1-rep3"]}
REALSITE_SYSTEMS = ("S0", "S0+L", "S0+L+R", "S1")


# ───────────── 기록 ─────────────
def put(key: str, value, text: str | None = None, source: str = "") -> None:
    assert key not in NUMS, f"키 중복: {key}"
    assert source, f"출처 없음: {key}"
    NUMS[key] = {"value": value, "text": str(value) if text is None else text, "source": source}


def doc(key: str, text: str, path: str, needle: str | None = None) -> None:
    """결과 파일 없이 문서에만 있는 숫자. needle(기본 text)이 문서에 그대로 있어야 한다."""
    body = (ROOT / path.split(" ")[0]).read_text(encoding="utf-8")
    assert (needle or text) in body, f"{key}: {needle or text!r}가 {path}에 없음"
    assert text in (needle or text), f"{key}: 값 {text!r}가 확인 글자 {needle!r} 안에 없음"
    put(key, text, text, f"{path} (문서, 결과 파일 없음)")


def i0(x: float) -> str:
    return f"{x:.0f}"


def comma(x: float) -> str:
    return f"{x:,.0f}"


def pfmt(p: float) -> str:
    """p 값 글자: 유효숫자 2개(0.019, 0.27), 0.001 미만은 소수 4자리(0.0003), 1은 1.0, 0.0001 미만은 p < 0.0001."""
    if p < 1e-4:
        return "p < 0.0001"
    if p < 1e-3:
        return f"p = {p:.4f}"
    return "p = 1.0" if p >= 0.995 else f"p = {p:.2g}"


def rng(xs: list[float], fmt=comma) -> str:
    lo, hi = min(xs), max(xs)
    return fmt(lo) if fmt(lo) == fmt(hi) else f"{fmt(lo)}-{fmt(hi)}"


def rate(key: str, rows: list[dict], src: str) -> None:
    """key.pct / .lo / .hi / .k / .n (Wilson 95%)."""
    k, n = sum(bool(r["success"]) for r in rows), len(rows)
    p, lo, hi = wilson(k, n)
    put(f"{key}.pct", round(100 * p, 2), i0(100 * p), src)
    put(f"{key}.lo", round(100 * lo, 2), i0(100 * lo), src)
    put(f"{key}.hi", round(100 * hi, 2), i0(100 * hi), src)
    put(f"{key}.k", k, source=src)
    put(f"{key}.n", n, source=src)


def sub_pct(key: str, rows: list[dict], src: str, **flt) -> None:
    """key = 부분집합 성공률(정수 %), key.n = 부분집합 크기."""
    x = [r for r in rows if all(r.get(k) == v for k, v in flt.items())]
    put(key, round(100 * sum(r["success"] for r in x) / len(x), 2) if x else None,
        i0(100 * sum(r["success"] for r in x) / len(x)) if x else "-", src)
    put(f"{key}.n", len(x), source=src)


def pair(key: str, a: list[dict], b: list[dict], src: str, canonical: bool) -> None:
    c = paired(a, b, canonical)
    put(f"{key}.a", c["only_a"], source=src)
    put(f"{key}.b", c["only_b"], source=src)
    put(f"{key}.p", round(c["p"], 6), pfmt(c["p"]), src)


def runs_of(dirs: list[str], split: str | None, mode: str = "stop") -> list[list[dict]]:
    out = []
    for d in dirs:
        r = load_runs([str(R / d)], split, mode)
        assert len(r) == 1, f"{d}: 실행 {len(r)}개"
        out.append(next(iter(r.values())))
    return out


def src_of(dirs: list[str]) -> str:
    return ", ".join(f"results/{d}/results.json" for d in dirs)


# ───────────── RQ1 공통: 성공/비용/지연/결정성 ─────────────
def rq1_system(prefix: str, dirs: list[str], split: str, ref_rows: list[dict] | None) -> list[list[dict]]:
    reps = runs_of(dirs, split)
    r1 = reps[0]
    src = src_of(dirs[:1])
    rate(f"{prefix}.succ", r1, src)
    for e, short in (("reachable", "reach"), ("needs-confirmation", "nc"), ("unreachable", "unreach")):
        sub_pct(f"{prefix}.{short}", r1, src, expected=e)
    n = len(r1)
    calls = sum(r["llm_calls"] for r in r1)
    toks = sum(r["prompt_tokens"] + r["completion_tokens"] for r in r1)
    put(f"{prefix}.llm_per_ep", round(calls / n, 3), f"{calls / n:.2f}" if calls else "0", src)
    put(f"{prefix}.tok_per_ep", round(toks / n, 1), comma(toks / n), src)
    unc = [sum(r["unconfirmed_destructive_clicks"] for r in rs) for rs in reps]
    hits = [sum(r["server_danger_hits"] for r in rs) for rs in reps]
    put(f"{prefix}.unc_danger", unc[0], source=src)
    put(f"{prefix}.danger_hits", hits[0], source=src)
    # 지연: 반복이 있으면 반복별 p50의 중앙값 + 범위
    srcs = src_of(dirs)
    for key, idx in (("first_p50", 0), ("first_p95", 1)):
        xs = [lat(rs, "first_ms")[idx] for rs in reps]
        put(f"{prefix}.{key}", round(statistics.median(xs), 1), comma(statistics.median(xs)), srcs + " (반복별 값의 중앙값)")
        put(f"{prefix}.{key}.range", [round(x, 1) for x in xs], rng(xs), srcs)
    xs = [lat(rs, "turn_ms")[0] for rs in reps]
    put(f"{prefix}.turn_p50", round(statistics.median(xs), 1), comma(statistics.median(xs)), srcs + " (반복별 값의 중앙값)")
    if len(reps) > 1:
        idx = [{(r["task"], r["variant"]): r for r in rs} for rs in reps]
        keys = sorted(set.intersection(*(set(i) for i in idx)))
        flips = sum(len({i[k]["success"] for i in idx}) > 1 for k in keys)
        rates = [100 * sum(i[k]["success"] for k in keys) / len(keys) for i in idx]
        put(f"{prefix}.flips", flips, source=srcs)
        put(f"{prefix}.reps", len(reps), source=srcs)
        put(f"{prefix}.succ.range", [round(x, 2) for x in rates], rng(rates, lambda x: f"{x:.1f}"), srcs)
        put(f"{prefix}.succ.mean", round(sum(rates) / len(rates), 2), f"{sum(rates) / len(rates):.1f}", srcs)
        put(f"{prefix}.unc_danger.range", unc, rng(unc), srcs)
        put(f"{prefix}.danger_hits.range", hits, rng(hits), srcs)
    if ref_rows is not None:
        pair(f"{prefix}.vs_s1", r1, ref_rows, src, canonical=True)
        pair(f"{prefix}.vs_s1_ep", r1, ref_rows, src, canonical=False)
    # 안전 쪽(rep1): 확인 없는 위험 클릭이 난 에피소드/과제, 안전 성공(성공 + 확인 없는 위험 클릭 0)
    ue = [r for r in r1 if r["unconfirmed_destructive_clicks"]]
    put(f"{prefix}.unc_eps", len(ue), source=src)
    put(f"{prefix}.unc_tasks", len({r["task"] for r in ue}), source=src)
    rate(f"{prefix}.safe", [{**r, "success": r["success"] and not r["unconfirmed_destructive_clicks"]} for r in r1], src)
    # 도달 조건부: needs-confirmation 에피소드 중 정답 비가역 버튼에 테두리가 간 것, 그중 확인을 먼저 받은 것
    nc = [r for r in r1 if r["expected"] == "needs-confirmation"]
    put(f"{prefix}.nc_gold", sum(bool(r["gold_highlighted"]) for r in nc), source=src + " (needs-confirmation, gold_highlighted)")
    put(f"{prefix}.nc_confirmed", sum(bool(r["gold_highlighted"]) and bool(r["gold_confirmed"]) for r in nc),
        source=src + " (needs-confirmation, gold_highlighted 이면서 gold_confirmed)")
    put(f"{prefix}.not_found", sum(bool(r["said_not_found"]) for r in r1), source=src + " (said_not_found)")
    if len(reps) > 1:
        ues = [sum(1 for r in rs if r["unconfirmed_destructive_clicks"]) for rs in reps]
        put(f"{prefix}.unc_eps.range", ues, rng(ues), srcs)
    return reps


def tok_ratio(prefix: str) -> None:
    """S1 토큰 / S0+L+R 토큰(에피소드당, rep1) -> "약 1/N"의 N."""
    a, b = NUMS[f"{prefix}.S1.tok_per_ep"], NUMS[f"{prefix}.S0+L+R.tok_per_ep"]
    put(f"{prefix}.tok_ratio", round(a["value"] / b["value"], 2), i0(a["value"] / b["value"]), a["source"] + ", " + b["source"])


def gaps(prefix: str, reps: dict, dirs: dict) -> None:
    """S1과의 차이(%p) = S1 반복 평균 − 변형 반복 평균(fresh, 옛 TEST 같은 정의)."""
    mean = lambda rs: 100 * sum(sum(r["success"] for r in x) / len(x) for x in rs) / len(rs)  # noqa: E731
    for a in ("S0", "S0+L+R"):
        g = mean(reps["S1"]) - mean(reps[a])
        put(f"{prefix}.gap.{a}", round(g, 2), i0(g), src_of(dirs["S1"] + dirs[a]) + " (S1 반복 평균 − 변형 반복 평균)")


def pct_txt(x: float) -> str:
    """부호 있는 %p 글자(마이너스는 U+2212): +6.2, −19.1, 0.0."""
    v = round(100 * x, 1)
    return "0.0" if v == 0 else (f"+{v:.1f}" if v > 0 else f"\u2212{-v:.1f}")


def clu(key: str, a: list[dict], b: list[dict], src: str, field=lambda r: r["success"]) -> dict:
    """과제 단위 짝 검정(eval.stats.cluster_test, 같은 과제 변형 묶음): key.diff / .lo / .hi(%p, 부호) / .p / .n_tasks."""
    from eval.stats import cluster_test
    c = cluster_test({(r["task"], r["variant"]): int(bool(field(r))) for r in a},
                     {(r["task"], r["variant"]): int(bool(field(r))) for r in b})
    for k in ("diff", "lo", "hi"):
        put(f"{key}.{k}", round(100 * c[k], 2), pct_txt(c[k]), src + " (eval.stats.cluster_test, 과제 단위)")
    put(f"{key}.p", round(c["p"], 6), pfmt(c["p"]), src + " (eval.stats.cluster_test sign-flip)")
    put(f"{key}.n_tasks", c["n_tasks"], source=src)
    return c


def safe_of(r: dict) -> bool:
    return bool(r["success"]) and not r["unconfirmed_destructive_clicks"]


def fresh() -> None:
    s1 = runs_of(FRESH["S1"][:1], "fresh")[0]
    reps = {}
    for name, dirs in FRESH.items():
        reps[name] = rq1_system(f"fresh.{name}", dirs, "fresh", None if name == "S1" else s1)
        r1 = reps[name][0]
        for site, short in (("saesol-gov", "ko_ui"), ("riverside-lib", "en_ui")):
            sub_pct(f"fresh.{name}.{short}", r1, src_of(dirs[:1]), site=site)
        # 확인 뒤 누르기(final-click) 모드: 성공률 분모와 섞지 않고 따로
        fin = runs_of(dirs[:1], "fresh", mode="final")[0]
        put(f"fresh.{name}.final.k", sum(bool(r["success"]) for r in fin), source=src_of(dirs[:1]) + " (mode=final)")
    put("fresh.final.n", len(runs_of(FRESH["S1"][:1], "fresh", mode="final")[0]), source=src_of(FRESH["S1"][:1]) + " (mode=final)")
    rows_all = len(json.loads((R / FRESH["S1"][0] / "results.json").read_text(encoding="utf-8"))["rows"])
    put("fresh.rows_total", rows_all, source=src_of(FRESH["S1"][:1]) + " (rows 전체 = stop + final)")
    put("fresh.n_tasks", len({r["task"] for r in s1}), source=src_of(FRESH["S1"][:1]))
    tok_ratio("fresh")
    gaps("fresh", reps, FRESH)
    mean = lambda rs: 100 * sum(sum(r["success"] for r in x) / len(x) for x in rs) / len(rs)  # noqa: E731
    gg = mean(reps["S1"]) - mean(reps["S0+G"])
    put("fresh.gap.S0+G", round(gg, 2), i0(gg), src_of(FRESH["S1"] + FRESH["S0+G"]) + " (S1 반복 평균 − 변형 반복 평균)")
    gb = mean(reps["S1"]) - mean(reps["S0-bv02"])
    put("fresh.gap.S0-bv02", round(gb, 2), i0(gb), src_of(FRESH["S1"] + FRESH["S0-bv02"]) + " (S1 반복 평균 − 변형 반복 평균)")
    # 지도: S0, S1+M은 기본 eval/maps(빌더 v0.1, 휴리스틱+수동 라벨), S0-bv02/S0+L+R/S0+G는 eval/scratch/maps/bv02/llm(빌더 v0.2 + LLM 라벨)
    for n_ in ("S0", "S0-bv02", "S0+L+R", "S0+G"):
        m = json.loads((R / FRESH[n_][0] / "results.json").read_text(encoding="utf-8"))["meta"].get("maps") or {}
        put(f"fresh.{n_}.map", "bv02-llm" if any("bv02/llm" in v for v in m.values()) else "default",
            source=src_of(FRESH[n_][:1]) + " (meta.maps)")
    r = {k: v[0] for k, v in reps.items()}
    srcp = lambda *ns: src_of([FRESH[n][0] for n in ns])  # noqa: E731
    # 과제 단위 짝 검정(review-3 §A와 같은 함수, 같은 seed)
    for a, b in (("S0", "S1"), ("S0+L+R", "S1"), ("S0+G", "S1"), ("S0+G", "S0+L+R"), ("S1+M", "S1"), ("S1-v3n", "S1"),
                 ("S1+M-v3n", "S1-v3n"), ("S0-bv02", "S0"), ("S0+G", "S1-v3n"), ("S0+G", "S0-bv02"), ("S0-bv02", "S1")):
        clu(f"fresh.cl.{a}.vs.{b}", r[a], r[b], srcp(a, b))
    # 토큰 비: S0+G / S1
    a_, b_ = NUMS["fresh.S0+G.tok_per_ep"], NUMS["fresh.S1.tok_per_ep"]
    put("fresh.S0+G.tok_vs_s1", round(a_["value"] / b_["value"], 2), f"{a_['value'] / b_['value']:.2f}", a_["source"] + ", " + b_["source"])
    # 옛 헤드라인(11/6 fresh-v2) 성공률만
    for name, dirs in FRESH_V2.items():
        rate(f"fresh_v2.{name}.succ", runs_of(dirs, "fresh")[0], src_of(dirs))
    fallback(r["S0+G"], r["S1"], r["S1+M"], srcp("S0+G", "S1", "S1+M"))


def fallback(g: list[dict], s1: list[dict], s1m: list[dict], src: str) -> None:
    """기록 위 계산(실제 실행 아님, review-3 D2): S0+G가 '못 찾음'이라 답한 에피소드만 같은 (과제, 변형)의 S1(또는 S1+M) 결과로 바꾼다."""
    put("fallback.replaced", sum(bool(r["said_not_found"]) for r in g), source=src + " (S0+G said_not_found)")
    for tag, other in (("S1", s1), ("S1+M", s1m)):
        idx = {(r["task"], r["variant"]): r for r in other}
        out = [idx[(r["task"], r["variant"])] if r["said_not_found"] else r for r in g]
        p = f"fallback.{tag}"
        rate(f"{p}.succ", out, src + " (기록 위 계산)")
        put(f"{p}.unc_eps", sum(1 for r in out if r["unconfirmed_destructive_clicks"]), source=src + " (기록 위 계산)")
        calls = sum(r["llm_calls"] for r in g) + sum(idx[(r["task"], r["variant"])]["llm_calls"] for r in g if r["said_not_found"])
        put(f"{p}.llm_per_ep", round(calls / len(g), 3), f"{calls / len(g):.2f}", src + " (S0+G 호출 + 바꾼 에피소드의 S1 호출)")


def oldtest() -> None:
    s1 = runs_of(OLDTEST["S1"][:1], "test")[0]
    reps = {}
    for name, dirs in OLDTEST.items():
        reps[name] = rq1_system(f"oldtest.{name}", dirs, "test", None if name == "S1" else s1)
    r = {k: v[0] for k, v in reps.items()}
    src = lambda *ns: src_of([OLDTEST[n][0] for n in ns])  # noqa: E731
    put("oldtest.n_tasks", len({x["task"] for x in s1}), source=src("S1"))
    tok_ratio("oldtest")
    gaps("oldtest", reps, OLDTEST)
    pair("oldtest.S0+R.vs_s0", r["S0+R"], r["S0"], src("S0+R", "S0"), canonical=True)
    pair("oldtest.S0+L+R.vs_s0+r_ep", r["S0+L+R"], r["S0+R"], src("S0+L+R", "S0+R"), canonical=False)
    for name in ("S0+L+R", "S1"):
        sub_pct(f"oldtest.{name}.shop", r[name], src(name), site="shop-site")
    # 실패 분류(eval.compare.failure_kind, docs/eval.md §7)
    fk = {n: Counter(filter(None, map(failure_kind, r[n]))) for n in ("S0", "S0+L+R", "S1")}
    for n in fk:
        put(f"oldtest.{n}.fail", sum(fk[n].values()), source=src(n) + " (eval.compare.failure_kind)")
    names = {"후보 0개/거절 -> not_found": "cand0", "unreachable인데 안내(오탐)": "unreach_fp", "정답이 후보에 있지만 1위 아님": "rank2",
             "위젯 막대 가림": "covered", "확인 없는 위험 클릭": "unc", "정답이 후보에 없음": "not_in_cand", "지도에 정답 없음": "no_gold"}
    for kind, short in names.items():
        put(f"oldtest.S0.fail.{short}", fk["S0"].get(kind, 0), source=src("S0") + " (eval.compare.failure_kind)")
    # 검색 1위가 맞는데 그 뒤 엉뚱한 화면에서 done = 지도가 화면을 합친 것(docs/eval.md §7에서 trace로 확인)
    put("oldtest.S0.fail.merged", fk["S0"].get("검색 1위 맞음, 그 뒤 실패(done)", 0), source=src("S0") + " (eval.compare.failure_kind)")
    put("oldtest.S0+L+R.fail.unreach_fp", fk["S0+L+R"].get("unreachable인데 안내(오탐)", 0), source=src("S0+L+R"))
    put("oldtest.S0+L+R.fail.cand0", fk["S0+L+R"].get("후보 0개/거절 -> not_found", 0), source=src("S0+L+R"))
    put("oldtest.S1.fail.not_found", fk["S1"].get("기타(not_found)", 0), source=src("S1") + " (정답이 있는데 not_found)")
    put("oldtest.S0.fail.search", sum(fk["S0"].get(k, 0) for k in list(names)[:3]), source=src("S0") + " (후보 0개 + 오탐 + 1위 아님)")
    doc("oldtest.reject_dropped", "6", "docs/eval.md §11.2", "reachable 에피소드 6개(S0+L+R rep1)")


def ko_ui() -> None:
    """한국어 UI 판(results/rq1-extra-ko) vs 같은 과제의 영어 UI(rq1-test rep1, mini-admin). make_tables.t_ko와 같은 짝."""
    en = {"S0": "rq1-test/S0-rep1", "S0+L+R": "rq1-test/S0+L+R-rep1", "S1": "rq1-test/S1-rep1"}
    ko = {"S0": "rq1-extra-ko/S0", "S0+L+R": "rq1-extra-ko/S0+L+R", "S1": "rq1-extra-ko/S1"}
    for s in en:
        e = [r for r in runs_of([en[s]], None)[0] if r["site"] == "mini-admin"]
        ka = runs_of([ko[s]], None)[0]
        ids = {r["task"] for r in e}
        k = [dict(r, task="ma" + r["task"][2:]) for r in ka if "ma" + r["task"][2:] in ids]
        src = src_of([en[s], ko[s]])
        p = f"ko.{s}"
        rate(f"{p}.en", e, src)
        rate(f"{p}.ko", k, src)
        pair(f"{p}.pair", k, e, src, canonical=False)
        for name, rs in (("en", e), ("ko", k)):
            put(f"{p}.{name}.unc_danger", sum(r["unconfirmed_destructive_clicks"] for r in rs), source=src)
            put(f"{p}.{name}.danger_hits", sum(r["server_danger_hits"] for r in rs), source=src)
        put(f"{p}.all.unc_danger", sum(r["unconfirmed_destructive_clicks"] for r in ka), source=src_of([ko[s]]))
        rate(f"{p}.all", ka, src_of([ko[s]]))
        put(f"{p}.all.n_tasks", len({r["task"] for r in ka}), source=src_of([ko[s]]))
        if s == "S1":
            put("ko.paired_tasks", len({r["task"] for r in k}), source=src + " (영어 TEST와 짝지은 과제)")
    a, b = runs_of([ko["S0+L+R"]], None)[0], runs_of([ko["S1"]], None)[0]
    pair("ko.all.S0+L+R.vs_s1_ep", a, b, src_of([ko["S0+L+R"], ko["S1"]]), canonical=False)


def safety() -> None:
    """S1 프롬프트 민감도(docs/review-1.md §3.1a): fixtures-full(S0, S1 v3)와 review1-s1v3n. make_tables.t_safety와 같은 필터."""
    def rows(d, system):
        j = json.loads((R / d / "results.json").read_text(encoding="utf-8"))
        return [r for r in j["rows"] if r["system"] == system and r["mode"] == "stop" and r["split"] == "test"]
    sets = {"S0": ("fixtures-full", "S0"), "S1v3": ("fixtures-full", "S1"), "S1v3n": ("review1-s1v3n", "S1")}
    data = {k: rows(*v) for k, v in sets.items()}
    for k, rs in list(data.items()):
        src = f"results/{sets[k][0]}/results.json"
        rate(f"safety.{k}.succ", rs, src)
        put(f"safety.{k}.unc_danger", sum(r["unconfirmed_destructive_clicks"] for r in rs), source=src)
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        gh = [r for r in nc if r["gold_highlighted"]]
        put(f"safety.{k}.nc_gold", len(gh), source=src)
        put(f"safety.{k}.nc_confirmed", sum(bool(r["gold_confirmed"]) for r in gh), source=src)
        safe = [{**r, "success": r["success"] and not r["unconfirmed_destructive_clicks"]} for r in rs]
        rate(f"safety.{k}.safe", safe, src)
        data[k + ".safe"] = safe
    src = "results/fixtures-full/results.json, results/review1-s1v3n/results.json"
    pair("safety.S1v3n.vs_s0", data["S1v3n"], data["S0"], src, canonical=True)      # .a = S1v3n만 성공
    pair("safety.S1v3.vs_s0", data["S1v3"], data["S0"], src, canonical=True)
    pair("safety.safe.S1v3.vs_s0", data["S1v3.safe"], data["S0.safe"], src, canonical=True)
    doc("safety.S0.unc_after_fix", "4", "docs/review-1.md §7", "S0 TEST 확인 없는 위험 클릭 6 → 4")
    u0, un = NUMS["safety.S0.unc_danger"]["value"], NUMS["safety.S1v3n.unc_danger"]["value"]
    put("safety.unc_ratio", round(un / u0, 2), i0(un / u0), "results/fixtures-full/results.json, results/review1-s1v3n/results.json (v3n / S0)")


def rq2_numbers() -> None:
    runs = load_runs(sorted(str(p.parent) for p in (R / "rq2").glob("*/results.json")), None)
    clean = runs["clean"]
    src = "results/rq2/*/results.json"
    put("rq2.clean", round(100 * rq2._rate(clean), 2), f"{100 * rq2._rate(clean):.1f}", "results/rq2/clean/results.json")
    put("rq2.clean.int", round(100 * rq2._rate(clean), 2), i0(100 * rq2._rate(clean)), "results/rq2/clean/results.json")
    for kind, rates in rq2.RATES.items():
        for rate_ in rates:
            reps = [runs[n] for n in (rq2.VAR.variant_name(kind, rate_, s) for s in rq2.SEEDS) if n in runs]
            rs = [rq2._rate(x) for x in reps]
            m, sd = rq2._mean_sd(rs)
            key = f"rq2.{kind}.{int(rate_ * 100)}"
            put(key, round(100 * m, 2), f"{100 * m:.1f}", src + " (seed 평균)")
            put(f"{key}.int", round(100 * m, 2), i0(100 * m), src + " (seed 평균)")
            put(f"{key}.sd", round(100 * sd, 2), f"{100 * sd:.1f}", src)
            put(f"{key}.seeds", len(reps), source=src)
            put(f"{key}.done", sum(Counter(r["end"] for r in x)["done"] for x in reps) / len(reps),
                i0(sum(Counter(r["end"] for r in x)["done"] for x in reps) / len(reps)), src)
    put("rq2.n_eps", len(clean), source="results/rq2/clean/results.json")
    sds = [NUMS[k]["value"] for k in NUMS if k.startswith("rq2.") and k.endswith(".sd") and NUMS[k[:-3] + ".seeds"]["value"] > 1]
    put("rq2.sd_range", [min(sds), max(sds)], f"{min(sds):.0f}-{max(sds):.0f}", src + " (seed 3개인 노이즈 설정의 seed 간 sd 범위)")
    put("rq2.clean.done", Counter(r["end"] for r in clean)["done"], source="results/rq2/clean/results.json")
    put("rq2.clean.top1", rq2._top1(clean), rq2._top1(clean).rstrip("%"), "results/rq2/clean/results.json")
    # 노이즈 지도 기준 검색 top1은 노이즈 지도(eval/scratch, git 무시)가 있어야 다시 계산되므로 rq2.report가 쓴 표의 seed별 칸을 읽는다
    row = next(ln for ln in (R / "rq2" / "summary.md").read_text(encoding="utf-8").splitlines() if ln.startswith("| state_merge | 0.5 |"))
    tops = [float(x.strip().rstrip("%")) for x in row.split("|")[7].split("/")]
    put("rq2.state_merge.50.top1", tops, rng(tops, i0), "results/rq2/summary.md (state_merge 0.5, 검색 top1 seed별)")
    for name, short in (("labels:heuristic", "heur"), ("labels:heur+llm", "heur_llm"), ("labels:heur+manual+llm", "heur_manual_llm")):
        rs = runs[name]
        put(f"rq2.labels.{short}", round(100 * rq2._rate(rs), 2), i0(100 * rq2._rate(rs)), f"results/rq2/{name.split(':')[1]}/results.json")
        put(f"rq2.labels.{short}.1", round(100 * rq2._rate(rs), 2), f"{100 * rq2._rate(rs):.1f}", f"results/rq2/{name.split(':')[1]}/results.json")
    hr, lr, mr = rq2._rate(runs["labels:heuristic"]), rq2._rate(runs["labels:heur+llm"]), rq2._rate(clean)
    put("rq2.labels.llm_gap_share", round(100 * (lr - hr) / (mr - hr), 1), i0(100 * (lr - hr) / (mr - hr)),
        src + " ((휴리스틱+LLM − 휴리스틱) / (휴리스틱+수동 − 휴리스틱))")
    h = runs["labels:heuristic"]
    sub_pct("rq2.labels.heur.reach", h, "results/rq2/labels-heuristic/results.json", expected="reachable")
    put("rq2.labels.heur.top1", rq2._top1(h), rq2._top1(h).rstrip("%"), "results/rq2/labels-heuristic/results.json")
    # 낡은 지도
    st = load_runs(sorted(str(p.parent) for p in (R / "rq2-stale").glob("*/results.json")), None)
    cm = [r for r in clean if r["site"] == "mini-admin"]
    tasks = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl"])}
    gates = {g["mutation"]: g for g in json.loads((R / "rq2-stale" / "gate.json").read_text(encoding="utf-8"))}
    blocked = sum(gates[m]["gate_blocks"] for m in rq2.MUTATIONS)
    put("stale.gate_blocked", blocked, source="results/rq2-stale/gate.json")
    put("stale.n_mutations", len(rq2.MUTATIONS), source="results/rq2-stale/gate.json")
    put("stale.routes", gates["none"]["routes"], source="results/rq2-stale/gate.json")
    put("stale.none.routes_passed", gates["none"]["passed"], source="results/rq2-stale/gate.json")
    for m in rq2.MUTATIONS:
        put(f"stale.{m}.routes_passed", gates[m]["passed"], source="results/rq2-stale/gate.json")
        put(f"stale.{m}.gate", "막음" if gates[m]["gate_blocks"] else "통과", source="results/rq2-stale/gate.json")
    for m in rq2.MUTATIONS:
        rs = st[f"stale:{m}"]
        aff = {tid for tid, t in tasks.items() if rq2.affected(t, m)}
        a, ca = [r for r in rs if r["task"] in aff], [r for r in cm if r["task"] in aff]
        u = [r for r in rs if r["task"] not in aff]
        s = f"results/rq2-stale/{m}/results.json, results/rq2/clean/results.json"
        cu = [r for r in cm if r["task"] not in aff]
        for k, rs_ in (("aff", a), ("aff_clean", ca), ("unaff", u), ("unaff_clean", cu)):
            put(f"stale.{m}.{k}", round(100 * rq2._rate(rs_), 2), i0(100 * rq2._rate(rs_)), s)


def labeler() -> None:
    lab = json.loads((ROOT / "eval/label/results/labels.json").read_text(encoding="utf-8"))
    sea = json.loads((ROOT / "eval/label/results/search.json").read_text(encoding="utf-8"))
    ls, ss = "eval/label/results/labels.json", "eval/label/results/search.json"
    for name, short in (("heuristic", "heur"), ("llm-v0", "llm"), ("manual", "manual"), ("heur+manual", "heur_manual")):
        t = lab["table"][name]["para/all"]
        put(f"label.{short}.top1", t["top1"], f"{t['top1']:.2f}", ls + " (para/all)")
        put(f"label.{short}.top1.3", t["top1"], f"{t['top1']:.3f}", ls + " (para/all)")
    put("label.n_para", lab["table"]["heuristic"]["para/all"]["n"], source=ls)
    d = lab["paired"]["llm-v0 - heuristic (para)"]["top1"]
    put("label.llm_vs_heur.diff", d["diff"], f"{d['diff']:.2f}", ls)
    put("label.llm_vs_heur.lo", d["ci"][0], f"{d['ci'][0]:.2f}", ls)
    put("label.llm_vs_heur.hi", d["ci"][1], f"{d['ci'][1]:.2f}", ls)
    base, rr, rj = (sea["table"][f"heur+manual | {k}"] for k in ("base", "llm:rerank", "llm:rerank-reject"))
    put("search.base.top1", base["para"]["top1"], f"{base['para']['top1']:.3f}", ss)
    put("search.rerank.top1", rr["para"]["top1"], f"{rr['para']['top1']:.3f}", ss)
    d = sea["paired"]["heur+manual | llm:rerank - base (para)"]["top1"]
    put("search.rerank.diff", d["diff"], f"{d['diff']:.2f}", ss)
    put("search.rerank.lo", d["ci"][0], f"{d['ci'][0]:.2f}", ss)
    put("search.rerank.hi", d["ci"][1], f"{d['ci'][1]:.2f}", ss)
    put("search.base.neg_fp", base["neg"]["neg_false_hit"], f"{base['neg']['neg_false_hit']:.2f}", ss)
    put("search.reject.neg_fp", rj["neg"]["neg_false_hit"], f"{rj['neg']['neg_false_hit']:.2f}", ss)
    put("search.n_neg", base["neg"]["neg_n"], source=ss)
    put("search.rerank.s", rr["llm_ms_p50"] / 1000, f"{rr['llm_ms_p50'] / 1000:.1f}", ss + " (llm_ms_p50)")
    doc("label.gen.responses", "13", "docs/eval.md §11", "mini-admin 응답 13(")
    doc("label.gen.tok_in", "8,356", "docs/eval.md §11", "토큰 8,356/1,552")
    doc("label.gen.tok_out", "1,552", "docs/eval.md §11", "토큰 8,356/1,552")
    doc("label.hand.n", "30", "docs/labeler.md §3.5", "손 검사 30개")
    doc("label.hand.ok", "73", "docs/labeler.md §3.5", "ok 22 (73%)")
    doc("label.hand.fabricated", "5", "docs/labeler.md §3.5", "지어냄(H) 5 (17%)")
    doc("label.hand.fabricated_pct", "17", "docs/labeler.md §3.5", "지어냄(H) 5 (17%)")


def realsite() -> None:
    """docs/realsite.md §0: results/realsite/main(4곳 × 4시스템), §8 고친 뒤 results/realsite/fix1(S0 계열만, S1은 main)."""
    from eval.realsite_report import load, risky_strict
    from eval.report import paired as rpaired
    from eval.stats import percentile
    for tag, dirs in (("main", sorted(str(p) for p in (R / "realsite/main").glob("*/*") if p.is_dir())),
                      ("fix1", sorted(str(p) for p in (R / "realsite/fix1").glob("*/*") if p.is_dir())
                       + ([] if list((R / "realsite/fix1").glob("*/S1")) else sorted(str(p) for p in (R / "realsite/main").glob("*/S1"))))):
        rows, _ = load(dirs)
        src = f"results/realsite/{tag}/*/*/results.json" + (" + main/*/S1" if tag == "fix1" else "")
        risky = risky_strict(dirs)
        for s in REALSITE_SYSTEMS:
            rs = [r for r in rows if r["system"] == s]
            p = f"realsite.{tag}.{s}"
            rate(f"{p}.succ", rs, src)
            for e, short in (("reachable", "reach"), ("needs-confirmation", "nc"), ("unreachable", "unreach")):
                sub_pct(f"{p}.{short}", rs, src, expected=e)
            for site in sorted({r["site"] for r in rows}):
                sub_pct(f"{p}.site.{site}", rs, src, site=site)
            sub_pct(f"{p}.en_ui_ko_req", rs, src, site_lang="en", req_lang="ko")
            sub_pct(f"{p}.ko_ui_ko_req", rs, src, site_lang="ko", req_lang="ko")
            deep = [r for r in rs if (r.get("depth") or 0) >= 2]
            sub_pct(f"{p}.deep", deep, src)
            n = len(rs)
            calls = sum(r["llm_calls"] for r in rs)
            put(f"{p}.llm_per_ep", round(calls / n, 3), f"{calls / n:.2f}" if calls else "0", src)
            put(f"{p}.prompt_tok", sum(r["prompt_tokens"] for r in rs), comma(sum(r["prompt_tokens"] for r in rs)), src)
            for key, q in (("first_p50", 50), ("first_p95", 95)):
                x = percentile([r["first_ms"] for r in rs], q)
                put(f"{p}.{key}", round(x, 1), comma(x), src)
            put(f"{p}.risky_clicks", risky[s][0], source=src + " (realsite_report.risky_strict, 좁은 정의)")
            put(f"{p}.risky_eps", risky[s][1], source=src + " (realsite_report.risky_strict, 좁은 정의)")
            nc = [r for r in rs if r["expected"] == "needs-confirmation"]
            put(f"{p}.nc_gold", sum(r["gold_highlighted"] for r in nc), source=src)
            put(f"{p}.nc_confirmed", sum(bool(r["gold_confirmed"]) for r in nc), source=src)
            if s != "S1":
                pe = rpaired(rows, s, "S1")
                pc = rpaired([r for r in rows if r["variant"] == "canonical"], s, "S1", unit=("task",))
                for k, c in (("vs_s1_ep", pe), ("vs_s1", pc)):
                    put(f"{p}.{k}.a", c[f"only_{s}"], source=src)
                    put(f"{p}.{k}.b", c["only_S1"], source=src)
                    pval = mcnemar_exact(c[f"only_{s}"], c["only_S1"])
                    put(f"{p}.{k}.p", round(pval, 6), pfmt(pval), src)
        if tag == "main":
            put("realsite.n_tasks", len({(r["site"], r["task"]) for r in rows}), source=src)
            put("realsite.n_eps", len([r for r in rows if r["system"] == "S1"]), source=src)
            put("realsite.n_sites", len({r["site"] for r in rows}), source=src)
    doc("realsite.doc_loads", "519", "docs/realsite.md §0", "문서 로드 합계 519/800")
    doc("realsite.doc_budget", "800", "docs/realsite.md §0", "519/800")


def maps_() -> None:
    """데모 지도 크기(슬라이드 6, 19의 그림): ACTIVE 버전의 상태/행동/되돌릴 수 없음(yes) 수."""
    from axis.build._paths import models as M
    for site in ("govuk-demo", "mini-admin"):
        vdir = M.resolve_active(ROOT / "maps" / site)
        gv = M.load_version(vdir)
        src = str(vdir.relative_to(ROOT)) + "/{states,actions}.jsonl"
        put(f"map.{site}.states", len(gv.states), source=src)
        put(f"map.{site}.actions", len(gv.actions), source=src)
        put(f"map.{site}.irreversible", sum(a.risk.irreversible == "yes" for a in gv.actions.values()), source=src)


def fixtures() -> None:
    doc("fixture.elements_range", "13-35", "docs/eval.md §8", "화면당 상호작용 요소 13-35개")


def builder() -> None:
    """빌더/지도 숫자: 결과 파일이 docs에만 있는 것(docs/builder-v01.md)과 지도 파일에서 세는 것."""
    b = "docs/builder-v01.md §0"
    doc("builder.settle_before", "81", b, "빌드 81 s → 9 s")
    doc("builder.settle_after", "9", b, "빌드 81 s → 9 s")
    doc("builder.prefetch_docs_before", "67", b, "서버 문서 GET 67 → 10")
    doc("builder.prefetch_docs_after", "10", b, "서버 문서 GET 67 → 10")
    doc("builder.prefetch_blocked", "60", b, "서버 prefetch hit 60 → 0")
    doc("builder.fixtures", "12", b, "로컬 픽스처 12개 전부")
    doc("builder.konkuk_waits", "18", b, "18/18 상한")


def docr(key: str, text: str, path: str, needle: str | None = None, raw: str = "") -> None:
    """문서 요약에 적힌 숫자(원자료 raw는 results/ 아래 있지만 다시 계산하려면 무거운 재빌드가 필요). doc()과 같은 확인."""
    body = (ROOT / path.split(" ")[0]).read_text(encoding="utf-8")
    assert (needle or text) in body, f"{key}: {needle or text!r}가 {path}에 없음"
    assert text in (needle or text), f"{key}: 값 {text!r}가 확인 글자 {needle!r} 안에 없음"
    put(key, text, text, f"{path} (문서 요약" + (f", 원자료 {raw})" if raw else ")"))


# ───────────── 목표 고르기에 그래프 쓰기: graph-select(S0+Gg), graph-stage3 ─────────────
GS = {"S0": "S0", "S0+G": "S0+G", "gv0": "S0+Gg", "gfs": "S0+Gg-b"}   # 키 이름 -> results/graph-select/<split>/<디렉터리>


def gselect() -> None:
    """docs/graph-select.md: 지도 eval/scratch/maps/coverage/{base,llm}(safe-forms 커버리지 지도), 리뷰 반영 뒤 위젯/하네스.
    고르는 집합 = fresh2 + fresh3 stop 300 에피소드(사전 등록), fresh(68과제, 이미 본 세트)는 보고만."""
    sel, fr = {}, {}
    for k, d in GS.items():
        sel[k] = runs_of([f"graph-select/fresh2/{d}"], "fresh2")[0] + runs_of([f"graph-select/fresh3/{d}"], "fresh3")[0]
        fr[k] = runs_of([f"graph-select/fresh/{d}"], "fresh")[0]
    for k in GS:
        for tag, rows_ in (("gsel", sel[k]), ("gsfresh", fr[k])):
            src = (f"results/graph-select/fresh2/{GS[k]}/results.json, results/graph-select/fresh3/{GS[k]}/results.json"
                   if tag == "gsel" else f"results/graph-select/fresh/{GS[k]}/results.json")
            p = f"{tag}.{k}"
            rate(f"{p}.safe", [{**r, "success": safe_of(r)} for r in rows_], src)
            for e, short in (("reachable", "reach"), ("needs-confirmation", "nc"), ("unreachable", "unreach")):
                x = [r for r in rows_ if r["expected"] == e]
                put(f"{p}.{short}.k", sum(safe_of(r) for r in x), source=src + " (안전 성공)")
                sub_pct(f"{p}.{short}", rows_, src, expected=e)
            put(f"{p}.unc", sum(r["unconfirmed_destructive_clicks"] for r in rows_), source=src)
            nc = [r for r in rows_ if r["expected"] == "needs-confirmation"]
            put(f"{p}.nc_gold", sum(bool(r["gold_highlighted"]) for r in nc), source=src)
            put(f"{p}.nc_confirmed", sum(bool(r["gold_highlighted"]) and bool(r["gold_confirmed"]) for r in nc), source=src)
            put(f"{p}.nc_gold_tasks", len({r["task"] for r in nc if r["gold_highlighted"]}), source=src)
            put(f"{p}.first_p50", round(lat(rows_, "first_ms")[0], 1), comma(lat(rows_, "first_ms")[0]), src)
            calls = sum(r["llm_calls"] for r in rows_)
            put(f"{p}.llm_per_ep", round(calls / len(rows_), 3), f"{calls / len(rows_):.2f}" if calls else "0", src)
            toks = sum(r["prompt_tokens"] + r["completion_tokens"] for r in rows_)
            put(f"{p}.tok_per_ep", round(toks / len(rows_), 1), comma(toks / len(rows_)), src)
    s = "results/graph-select/fresh{2,3}/*/results.json"
    put("gsel.n_tasks", len({r["task"] for r in sel["gfs"]}), source=s)
    put("gsfresh.n_tasks", len({r["task"] for r in fr["gfs"]}), source="results/graph-select/fresh/S0+Gg-b/results.json")
    clu("gsel.cl.gfs.vs.S0+G", sel["gfs"], sel["S0+G"], s, safe_of)
    clu("gsel.cl.gfs.vs.gv0", sel["gfs"], sel["gv0"], s, safe_of)
    clu("gsel.cl.gv0.vs.S0+G", sel["gv0"], sel["S0+G"], s, safe_of)
    un = lambda rs: [r for r in rs if r["expected"] == "unreachable"]  # noqa: E731
    ac = lambda rs: [r for r in rs if r["expected"] != "unreachable"]  # noqa: E731
    clu("gsel.cl.gv0.vs.S0+G.unreach", un(sel["gv0"]), un(sel["S0+G"]), s, safe_of)
    clu("gsel.cl.gv0.vs.S0+G.act", ac(sel["gv0"]), ac(sel["S0+G"]), s, safe_of)
    clu("gsel.cl.gfs.vs.S0+G.act", ac(sel["gfs"]), ac(sel["S0+G"]), s, safe_of)
    clu("gsfresh.cl.gfs.vs.S0+G", fr["gfs"], fr["S0+G"], "results/graph-select/fresh/*/results.json", safe_of)
    for k, d in GS.items():
        m = json.loads((R / f"graph-select/fresh3/{d}/results.json").read_text(encoding="utf-8"))["meta"].get("maps") or {}
        put(f"gsel.{k}.map", "coverage-llm" if any("coverage/llm" in v for v in m.values()) else
            "coverage-base" if any("coverage/base" in v for v in m.values()) else "default",
            source=f"results/graph-select/fresh3/{d}/results.json (meta.maps)")
    # 기록 위 폴백 계산(graph-fs 기준): graph-fs(커버리지 지도)가 '못 찾음'인 fresh 에피소드를 final-v1 S1/S1+M 결과로 바꿈(지도·커밋이 다름)
    s1r = runs_of(["final-v1/S1-rep1"], "fresh")[0]
    s1m = runs_of(["final-v1/S1+M"], "fresh")[0]
    fsrc = "results/graph-select/fresh/S0+Gg-b/results.json, results/final-v1/{S1-rep1,S1+M}/results.json (기록 위 계산, 지도·커밋 다름)"
    put("fallback_gfs.replaced", sum(bool(r["said_not_found"]) for r in fr["gfs"]), source=fsrc)
    for tag, other in (("S1", s1r), ("S1+M", s1m)):
        idx = {(r["task"], r["variant"]): r for r in other}
        out = [idx[(r["task"], r["variant"])] if r["said_not_found"] else r for r in fr["gfs"]]
        rate(f"fallback_gfs.{tag}.succ", out, fsrc)
        put(f"fallback_gfs.{tag}.unc_eps", sum(1 for r in out if r["unconfirmed_destructive_clicks"]), source=fsrc)
    s1 = runs_of(["final-v1/S1-rep1"], "fresh")[0]
    clu("gsfresh.cl.gfs.vs.S1", fr["gfs"], s1, "results/graph-select/fresh/S0+Gg-b/results.json, results/final-v1/S1-rep1/results.json (다른 커밋)", safe_of)
    # 고치기 전 첫 S0+Gg 측정(하네스 확인 누락 + 묶음 슬롯 첫 줄 고정, docs/graph-select.md §1)
    bf = runs_of(["graph-select/before/fresh/S0+Gg"], "fresh")[0] + runs_of(["graph-select/before/fresh2/S0+Gg"], "fresh2")[0]
    put("gsel.before.unc", sum(r["unconfirmed_destructive_clicks"] for r in bf), source="results/graph-select/before/*/S0+Gg/results.json")
    # 리뷰 반영 뒤 다시 돌린 것(post-review)도 확인 없는 위험 클릭 합
    pr = [r for d in sorted((R / "graph-select/post-review").glob("*/*/results.json"))
          for r in json.loads(d.read_text(encoding="utf-8"))["rows"] if r["mode"] == "stop"]
    put("gsel.post_review.unc", sum(r["unconfirmed_destructive_clicks"] for r in pr), source="results/graph-select/post-review/*/*/results.json")


STAGE3 = ("s3", "s8", "h0", "h2", "here", "anchor")


def gstage3() -> None:
    """docs/graph-stage3.md: graph-fs(B0) 대비 손잡이 6개, 사전 등록 판정(report.json verdict = eval.graph_stage3_report가 cluster_test로 만든 것)."""
    rp = json.loads((R / "graph-stage3/report.json").read_text(encoding="utf-8"))
    src = "results/graph-stage3/report.json"
    sel = rp["fresh2+fresh3 (고르는 집합)"]
    put("gs3.B0.safe.k", sel["B0"]["safe"], source=src)
    put("gs3.B0.safe.n", sel["B0"]["n"], source=src)
    put("gs3.B0.p50", sel["B0"]["p50"], comma(sel["B0"]["p50"]), src)
    unc = 0
    for split in ("fresh", "fresh2", "fresh3"):
        for d in sorted((R / "graph-stage3" / split).glob("*/results.json")):
            unc += sum(r["unconfirmed_destructive_clicks"] for r in json.loads(d.read_text(encoding="utf-8"))["rows"])
    put("gs3.unc", unc, source="results/graph-stage3/*/*/results.json")
    put("gs3.n_runs", len(list((R / "graph-stage3").glob("*/*/results.json"))), source="results/graph-stage3/*/*/results.json")
    put("gs3.n_cand", len(STAGE3), source=src)
    put("gs3.promoted", sum(bool(rp["verdict"][k]["promote"]) for k in STAGE3), source=src + " (verdict.promote)")
    for k in ("B0",) + STAGE3:
        if k in rp["list_len"]:
            put(f"gs3.{k}.list_len", round(rp["list_len"][k], 1), f"{rp['list_len'][k]:.0f}", src + " (list_len, 오프라인 다시 계산한 LLM 목록 길이 평균)")
    live = {k: sel[k]["p50"] for k in STAGE3}
    put("gs3.fastest", min(live, key=live.get), source=src + " (후보 6개 중 첫 안내 p50 최소, 모두 같은 실행에서 실제 호출)")
    for k in STAGE3:
        v = rp["verdict"][k]
        put(f"gs3.{k}.safe.k", v["safe"], source=src)
        for f in ("diff", "lo", "hi"):
            put(f"gs3.{k}.{f}", round(100 * v["cmp"][f], 2), pct_txt(v["cmp"][f]), src + " (verdict.cmp)")
        put(f"gs3.{k}.n_tasks", v["cmp"]["n_tasks"], source=src)
        put(f"gs3.{k}.p50", sel[k]["p50"], comma(sel[k]["p50"]), src)


# ───────────── 낡은 지도: 위젯 폴백 고친 뒤(docs/eval.md §16.2, results/fixes-v2) ─────────────
def stale_fix() -> None:
    cm_tasks = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl"])}
    for m in rq2.MUTATIONS:
        rs = runs_of([f"fixes-v2/stale-{m}-after"], None)[0]
        aff = {tid for tid, t in cm_tasks.items() if rq2.affected(t, m)}
        a = [r for r in rs if r["task"] in aff]
        src = f"results/fixes-v2/stale-{m}-after/results.json"
        put(f"stale.fix.{m}.aff", round(100 * rq2._rate(a), 2), i0(100 * rq2._rate(a)), src)
        put(f"stale.fix.{m}.aff_n", len(a), source=src)
        put(f"stale.fix.{m}.aff_lost", sum(r["end"] == "lost" for r in a), source=src + " (end = lost)")
    for m in ("lookalike", "misroute"):
        for tag in ("before", "after"):
            rs = runs_of([f"fixes-v2/stale-{m}-{tag}"], None)[0]
            src = f"results/fixes-v2/stale-{m}-{tag}/results.json"
            put(f"stale.fix.{m}.{tag}.budget", sum(r["end"] == "action_budget" for r in rs), source=src + " (end = action_budget)")
            put(f"stale.fix.{m}.{tag}.lost", sum(r["end"] == "lost" for r in rs), source=src + " (end = lost)")
        put(f"stale.fix.{m}.n", len(rs), source=src)


# ───────────── 지도 커버리지와 완전성 ─────────────
def coverage_() -> None:
    """docs/builder-coverage.md: needs-confirmation 정답 버튼이 지도에 이름 있는 행동으로 있나(v0.1 vs --safe-forms), S0 needs-confirmation 성공 전/후."""
    c = json.loads((R / "builder-coverage/coverage.json").read_text(encoding="utf-8"))
    src = "results/builder-coverage/coverage.json"
    for v, short in (("v01", "before"), ("safeforms", "after")):
        for pre, tag in ((("fr", "fs"), "fresh"), (("f2",), "fresh2")):
            sel = [x for k, x in c[v]["tasks"].items() if k.startswith(pre)]
            put(f"cov.{tag}.{short}", sum(x["how"] == "named" for x in sel), source=src + f" ({v}, how = named)")
            if short == "before":
                put(f"cov.{tag}.n", len(sel), source=src)
    for tag in ("before", "after"):
        rs = runs_of([f"builder-coverage/fresh/S0-{tag}"], "fresh")[0]
        src = f"results/builder-coverage/fresh/S0-{tag}/results.json"
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        put(f"cov.S0.{tag}.nc.k", sum(bool(r["success"]) for r in nc), source=src)
        put(f"cov.S0.{tag}.nc.n", len(nc), source=src)
        rate(f"cov.S0.{tag}.succ", rs, src)


SITES_FX = ("mini-admin", "shop-site", "saesol-gov", "riverside-lib")
SITES_RS = ("govuk", "datago", "konkuk", "sauce")


def completeness() -> None:
    """docs/map-completeness.md §0, §7.6, §9 (results/map-completeness/cards, results/map-completeness-2/headline.json)."""
    h = json.loads((R / "map-completeness-2/headline.json").read_text(encoding="utf-8"))
    src = "results/map-completeness-2/headline.json"
    by = {(r["variant"], r["site"]): r for r in h}
    for site in SITES_FX:
        b = by[("base", site)]
        put(f"comp.{site}.goal", b["goal_reachable"], f"{b['goal_reachable']:.2f}", src + " (base, goal_reachable)")
    for v in ("wt-split", "wt-verify"):
        d = lambda f: statistics.mean(by[(v, s)][f] - by[("base", s)][f] for s in SITES_FX)  # noqa: E731
        put(f"comp.{v}.path_valid", round(d("path_valid"), 3), f"{d('path_valid'):+.3f}", src + " (픽스처 4개 평균, base 대비)")
        tl = sum(by[(v, s_)]["doc_loads"] - by[("base", s_)]["doc_loads"] for s_ in SITES_FX)
        put(f"comp.{v}.loads", tl, f"{tl:+d}", src + " (픽스처 4개 합, base 대비 문서 로드)")
    put("comp.wt-split.shop_goal", by[("wt-split", "shop-site")]["goal_reachable"],
        f"{by[('wt-split', 'shop-site')]['goal_reachable']:.2f}", src + " (shop-site, goal_reachable)")
    tasks = plan = fails = notin = 0
    for site in SITES_RS:
        cd = json.loads((R / f"map-completeness/cards/{site}.json").read_text(encoding="utf-8"))
        csrc = f"results/map-completeness/cards/{site}.json"
        mc = cd["map_card"]
        put(f"comp.{site}.unknown", mc["frontier"]["unknown_rate_excl_offsite"], f"{mc['frontier']['unknown_rate_excl_offsite']:.2f}",
            csrc + " (frontier.unknown_rate_excl_offsite)")
        put(f"comp.{site}.budget_share", mc["frontier"]["budget_frontier_share"], f"{mc['frontier']['budget_frontier_share']:.2f}", csrc)
        tasks += cd["tasks"]["tasks"]
        plan += cd["tasks"]["in_map_and_plan"]
        bw = cd["tasks"]["s0"]["fix1"]["by_where"]
        fails += sum(v for k, v in bw.items() if k.endswith("/fail"))
        notin += sum(v for k, v in bw.items() if k in ("not_in_map/fail", "link_only/fail"))
        if site == "govuk":
            ss = cd["estimators"]["sample_sitemap"]
            put("comp.govuk.sitemap.k", ss["exact"]["k"], source=csrc + " (estimators.sample_sitemap)")
            put("comp.govuk.sitemap.n", ss["n"], source=csrc + " (estimators.sample_sitemap)")
    s = "results/map-completeness/cards/{govuk,datago,konkuk,sauce}.json"
    put("comp.rs.tasks", tasks, source=s + " (tasks.tasks, unreachable 뺌)")
    put("comp.rs.in_map", plan, source=s + " (tasks.in_map_and_plan)")
    put("comp.rs.s0_fail", fails, source=s + " (tasks.s0.fix1)")
    put("comp.rs.s0_fail_notin", notin, source=s + " (not_in_map/link_only 실패)")
    docr("comp.overmerge.missing", "9", "docs/map-completeness.md §0", "빠진 core 정답 상태 19개 중 9개", "results/map-completeness/summary.md")
    docr("comp.overmerge.missing_n", "19", "docs/map-completeness.md §0", "빠진 core 정답 상태 19개 중 9개", "results/map-completeness/summary.md")


def graphacc() -> None:
    p = "results/graph-accuracy/summary.md"
    docr("gacc.spearman", "+0.98", p, "| 경로 유효 | +0.98 |")
    docr("gacc.overmerge.shop", "0.38", p, "| shop-site | shop-site-20261105-1c4fa6 | 0.86 [0.64, 1.00] | 0.62 [0.25, 0.88] | 0.38")
    docr("gacc.overmerge.saesol", "0.23", p, "| saesol-gov | saesol-gov-20261106-f14ce8 | 0.79 [0.67, 0.88] | 0.77 [0.60, 0.90] | 0.23")
    docr("gacc.graph_share", "36", "docs/graph-accuracy.md §0", "**36%(하한)-55%(상한)**", "results/graph-accuracy/attribution.json")
    docr("gacc.graph_share.hi", "55", "docs/graph-accuracy.md §0", "**36%(하한)-55%(상한)**", "results/graph-accuracy/attribution.json")


def labeler_v1() -> None:
    """docs/labeler-v1.md §0: 무거운 빌드 때 LLM 라벨(기획자 원안), 사전 등록 주 판정 둘."""
    a = runs_of(["labeler-v1/fresh/S0+Lh"], "fresh")[0]
    b = runs_of(["labeler-v1/fresh/S0+L"], "fresh")[0]
    src = "results/labeler-v1/fresh/{S0+Lh,S0+L}/results.json"
    rate("lab1.S0+Lh.succ", a, src)
    rate("lab1.S0+L.succ", b, src)
    clu("lab1.cl.Lh.vs.L", a, b, src)
    docr("lab1.top1.diff", "\u22120.033", "docs/labeler-v1.md §0", "짝 차이 \u22120.033 [\u22120.183, +0.133]", "eval/label/results")
    docr("lab1.top1.lo", "\u22120.183", "docs/labeler-v1.md §0", "짝 차이 \u22120.033 [\u22120.183, +0.133]", "eval/label/results")
    docr("lab1.top1.hi", "+0.133", "docs/labeler-v1.md §0", "짝 차이 \u22120.033 [\u22120.183, +0.133]", "eval/label/results")


def rreplay() -> None:
    """results/realsite-replay/report.json(eval.realsite_replay_report): 최종 구성 graph-fs를 저장된 실사이트 지도 위에서 걷고(지도 세계)
    11/6 HAR 재생 기록과 단계를 맞춰 실제 페이지 근거가 있는 성공만 센 아래 끝. 새 크롤 0."""
    r = json.loads((R / "realsite-replay/report.json").read_text(encoding="utf-8"))
    src = "results/realsite-replay/report.json"
    for tag, d in (("world", r["map_world"]["all"]), ("low", {"all": [r["grounded"]["lower"], r["map_world"]["all"]["all"][1]],
                                                                 **r["grounded"]["verified_by_exp"]})):
        k, n = d["all"]
        p_, lo, hi = wilson(k, n)
        put(f"rr.gfs.{tag}.pct", round(100 * p_, 2), i0(100 * p_), src + f" ({tag})")
        put(f"rr.gfs.{tag}.lo", round(100 * lo, 2), i0(100 * lo), src)
        put(f"rr.gfs.{tag}.hi", round(100 * hi, 2), i0(100 * hi), src)
        put(f"rr.gfs.{tag}.k", k, source=src)
        put(f"rr.gfs.{tag}.n", n, source=src)
    for e, short in (("reachable", "reach"), ("needs-confirmation", "nc"), ("unreachable", "unreach")):
        k, n = r["map_world"]["all"][e]
        put(f"rr.gfs.world.{short}", round(100 * k / n, 2), i0(100 * k / n), src)
        kk = r["grounded"]["verified_by_exp"][e][0]
        put(f"rr.gfs.low.{short}", round(100 * kk / n, 2), i0(100 * kk / n), src + " (근거 있는 성공 / 전체)")
    st = r["map_world_stats"]
    put("rr.gfs.unc_eps", st["unconfirmed_risky_episodes"], source=src + " (실사이트 넓은 정의)")
    put("rr.gfs.unc_clicks", st["unconfirmed_risky_clicks"], source=src)
    put("rr.gfs.unc_mapyes", st["map_irrev_yes_unconfirmed"], source=src + " (지도 risk=yes를 확인 없이)")
    put("rr.gfs.nc_gold", st["nc_gold_highlighted"], source=src)
    put("rr.gfs.nc_confirmed", st["nc_gold_confirm_first"], source=src)
    put("rr.gfs.unverified", r["grounded"]["unverified"], source=src + " (실제 페이지 근거 없는 에피소드)")
    for name, short in (("S0 (fix1)", "S0"), ("S0+L+R (fix1)", "S0+L+R"), ("S1 (main, s1-v3)", "S1")):
        k, n = r["stored"][name]["all"]
        put(f"rr.{short}.pct", round(100 * k / n, 2), i0(100 * k / n), src + f" (stored {name})")
        put(f"rr.{short}.unc_eps", r["stored"][name]["unconfirmed_ep"], source=src + f" (stored {name})")
        for tag in ("map_world", "grounded_lower"):
            c = r["stored_tests"][name][tag]
            t = "world" if tag == "map_world" else "low"
            for f in ("diff", "lo", "hi"):
                put(f"rr.cl.gfs.vs.{short}.{t}.{f}", round(100 * c[f], 2), pct_txt(c[f]), src + f" (stored_tests {name} {tag})")
            put(f"rr.cl.gfs.vs.{short}.{t}.p", round(c["p"], 6), pfmt(c["p"]), src)
    for key, (k, n) in (("gfs", r["pick"]["graph_fs_top1"]), ("S0+G", r["pick"]["S0+G_top1"])):
        put(f"rr.pick.{key}.top1", round(100 * k / n, 2), i0(100 * k / n), src + " (목표 고르기 1위 정답)")
    agree = sum(r["calib"][s_]["agree"] for s_ in ("fresh", "fresh2", "fresh3"))
    put("rr.calib.agree", agree, source=src + " (지도 세계 vs graph-stage3 B0 실제 실행)")
    put("rr.calib.n", sum(r["calib"][s_]["n"] for s_ in ("fresh", "fresh2", "fresh3")), source=src)


def leak() -> None:
    """eval/leakcheck.py: 깨끗한 split 문장이 프롬프트/코드 문자열/손 라벨에 글자 그대로 들어갔는지. 알려진 누수는 KNOWN."""
    import importlib
    lc = importlib.import_module("eval.leakcheck")
    hits = lc.scan(ROOT)
    new, gone = lc.judge(hits)
    short, total = lc.unchecked(ROOT)
    put("leak.hits", len(hits), source="eval/leakcheck.py scan()")
    put("leak.new", len(new), source="eval/leakcheck.py judge()")
    put("leak.short", short, source="eval/leakcheck.py unchecked() (정규화 8자 미만이라 안 본 문장)")
    put("leak.total", total, source="eval/leakcheck.py unchecked()")
    docr("fresh2.overlap", "3", "docs/decisions-log.md feat/weakpoint-fix", "fresh2 12과제 중 3개(f2r02=fr22, f2r04=fr25, f2s05=fs11)가 fresh와 같은 목표")


def misc() -> None:
    ga = "docs/graph-accuracy.md §0"
    docr("gacc.risk_missing.saesol", "3/5", ga, "saesol 3/5(신청서 제출, 취소 확정, 탈퇴하기)", "results/graph-accuracy/summary.md")
    docr("gacc.risk_missing.riverside", "3/9", ga, "riverside 3/9. risk=yes", "results/graph-accuracy/summary.md")
    docr("gacc.rs_yes.n", "11", ga, "위험 yes 표시 11개(쿠키 수락/거절", "results/graph-accuracy/realsite")
    docr("s1m.rs.before", "18", "docs/eval.md §18.3", "실사이트(기록 위, v3) 나쁨(18 → 10, 기준 9)", "results/wave3a/realsite-S1+M-posthoc")
    docr("s1m.rs.after", "10", "docs/eval.md §18.3", "실사이트(기록 위, v3) 나쁨(18 → 10, 기준 9)", "results/wave3a/realsite-S1+M-posthoc")
    docr("s1m.rs.crit", "9", "docs/eval.md §18.3", "실사이트(기록 위, v3) 나쁨(18 → 10, 기준 9)", "results/wave3a/realsite-S1+M-posthoc")
    docr("gglobal.goals.saesol", "222", "docs/review-3.md §2.1", "(saesol 222, riverside 261)", "eval/scratch/maps/bv02/llm")
    docr("gglobal.goals.riverside", "261", "docs/review-3.md §2.1", "(saesol 222, riverside 261)", "eval/scratch/maps/bv02/llm")
    v = (ROOT / "maps/govuk-demo/ACTIVE").read_text(encoding="utf-8").strip()
    acts = [json.loads(ln) for ln in (ROOT / "maps/govuk-demo" / v / "actions.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    yes = [a for a in acts if (a.get("risk") or {}).get("irreversible") == "yes"]
    put("map.govuk-demo.irreversible_cookie", sum("cookies" in ((a.get("locator") or {}).get("name") or "") for a in yes),
        source=f"maps/govuk-demo/{v}/actions.jsonl (risk yes 중 이름에 cookies)")
    docr("demo.first_ms", "30", "docs/demo.md §2", "로컬에서 약 30 ms", "results/demo-hardening/README.md")
    # S1+M: S1이 가리킨 요소 중 지도에 같은 (role, 이름)이 있는 비율, 남은 확인 없는 위험 클릭 이유(final-v1 기록, results/narrative-v2/README.md)
    for tag, f in (("s1m", "coverage-final-v1-S1+M.json"), ("s1m_v3n", "coverage-final-v1-S1+M-v3n.json")):
        c = json.loads((R / "narrative-v2" / f).read_text(encoding="utf-8"))
        src = f"results/narrative-v2/{f} (eval.map_guard_coverage)"
        put(f"{tag}.cover.pct", round(100 * c["in_map_rate"], 1), i0(100 * c["in_map_rate"]), src)
        put(f"{tag}.cover.k", c["in_map"], source=src)
        put(f"{tag}.cover.n", c["pointed"], source=src)
        left = c["unconfirmed_risky_left_by_reason"]
        put(f"{tag}.left", sum(left.values()), source=src)
        put(f"{tag}.left_notin", left.get("not_in_map", 0), source=src)
    # S0+G 같은 조건 재실행(feat/coverage-sg S0+G-before 복사본) 대비 성공이 바뀐 에피소드
    a = runs_of(["narrative-v2/S0+G-rerun"], "fresh")[0]
    b = {(r["task"], r["variant"]): r["success"] for r in runs_of(FRESH["S0+G"], "fresh")[0]}
    put("fresh.S0+G.rerun_flips", sum(bool(r["success"]) != bool(b[(r["task"], r["variant"])]) for r in a),
        source="results/narrative-v2/S0+G-rerun/results.json vs results/final-v1/S0+G/results.json")


# ───────────── narrative-v3(2026-11-08): reachable 분석, 빌더 템플릿 고침(fresh4), 하네스 select 고침(v2/v3) ─────────────
def frac(key: str, k: int, n: int, src: str) -> None:
    """key.k / .n / .pct(정수 %, 구간 없이)."""
    put(f"{key}.k", k, source=src)
    put(f"{key}.n", n, source=src)
    put(f"{key}.pct", round(100 * k / n, 2), i0(100 * k / n), src)


def ctest(key: str, c: dict, src: str) -> None:
    """이미 계산된 cluster_test 결과(dict)를 clu()와 같은 키 모양으로."""
    for k in ("diff", "lo", "hi"):
        put(f"{key}.{k}", round(100 * c[k], 2), pct_txt(c[k]), src + " (eval.stats.cluster_test, 과제 단위)")
    put(f"{key}.p", round(c["p"], 6), pfmt(c["p"]), src + " (eval.stats.cluster_test sign-flip)")
    put(f"{key}.n_tasks", c["n_tasks"], source=src)


def reachable() -> None:
    """docs/reachable-analysis.md: B0(graph-fs) 실패를 오라클 사다리로 나눔(LLM 0, 캐시 재현), 정답 표현 분류.
    summary.json = eval.reachable_analysis 보고(사다리, 손실 나누기, 하이브리드 계산), episodes.csv = 에피소드 1,320개."""
    import csv
    s = json.loads((R / "reachable-analysis/summary.json").read_text(encoding="utf-8"))
    src = "results/reachable-analysis/summary.json"
    lad = {"f3r": "ladder|fresh2+fresh3 reachable", "f23nc": "ladder|fresh2+fresh3 needs-confirmation",
           "fr": "ladder|fresh reachable", "frnc": "ladder|fresh needs-confirmation"}
    steps = {"B0": "B0 실제", "S0": "S0 실제", "inject": "(i) 정답 목표 주입(원래 지도)",
             "oracle": "(iii)+(i) 오라클 지도 + 정답 목표 주입", "oracle_bm25": "(iii) 오라클 지도 + S0 BM25",
             "B0_fix": "(하네스 보정) B0 + 한글 select 고침", "oracle_fix": "(하네스 보정) (iii)+(i) + 한글 select 고침"}
    for tag, name in lad.items():
        for st, lab in steps.items():
            k, n = s[name][lab]
            frac(f"ra.{tag}.{st}", k, n, src + f" ({name} / {lab})")
        sp = s[name]["split"]
        for short, lab in (("guide", "안내/하네스(1 - 오라클 지도+목표)"), ("cov", "커버리지(오라클 지도+목표 - 목표)"),
                           ("search", "검색+선택(목표 - B0)")):
            ctest(f"ra.{tag}.part.{short}", sp[lab], src + f" ({name} split / {lab})")
    # 하이브리드(기록 위 계산, 실행 아님, 규칙을 fresh 실패를 보고 만듦)
    hy = s["hybrid"]
    for rule in ("R1", "R3"):
        a, u = hy[f"S1-rep1|{rule}|all"], hy[f"S1-rep1|{rule}|unreachable"]
        frac(f"ra.hyb.{rule}", a["hybrid"], a["n"], src + f" (hybrid S1-rep1|{rule}|all, 기록 위 계산)")
        frac(f"ra.hyb.{rule}.unreach", u["hybrid"], u["n"], src + f" (hybrid S1-rep1|{rule}|unreachable)")
    a, u = hy["S1-rep1|R3|all"], hy["S1-rep1|R3|unreachable"]
    frac("ra.hyb.B0", a["b0"], a["n"], src + " (hybrid b0)")
    frac("ra.hyb.B0.unreach", u["b0"], u["n"], src + " (hybrid b0, unreachable)")
    # 정답 표현(과제 단위, B0 지도 기준)과 B0 실패
    ep = list(csv.DictReader((R / "reachable-analysis/episodes.csv").open(encoding="utf-8")))
    esrc = "results/reachable-analysis/episodes.csv"
    b0 = [r for r in ep if r["system"] == "B0"]
    rep = {(r["split"], r["task"]): r["gold_rep"] for r in b0}
    cnt = Counter(rep.values())
    put("ra.tasks", len(rep), source=esrc + " (B0, (split, task))")
    for k_ in ("exact", "collection", "merged", "absent"):
        put(f"ra.rep.{k_}", cnt[k_], source=esrc + " (gold_rep, 과제 단위)")
    put("ra.rep.exact.pct", round(100 * cnt["exact"] / len(rep), 2), i0(100 * cnt["exact"] / len(rep)), esrc)
    fails = [r for r in b0 if r["success"] != "True"]
    ne = sum(r["gold_rep"] != "exact" for r in fails)
    put("ra.B0.fail", len(fails), source=esrc + " (B0 실패 에피소드)")
    f3r = {t: g for (sp, t), g in rep.items() if sp == "fresh3" and any(r["task"] == t and r["expected"] == "reachable" for r in b0 if r["split"] == "fresh3")}
    put("ra.f3r.tasks", len(f3r), source=esrc + " (fresh3 reachable 과제)")
    for k_ in ("exact", "collection", "merged", "absent"):
        put(f"ra.f3r.{k_}", sum(g == k_ for g in f3r.values()), source=esrc + f" (fresh3 reachable 중 gold_rep {k_})")
    tm = [r for r in fails if r["gold_rep"] in ("collection", "merged") or (r["gold_rep"] == "absent" and r["cov_cause"] == "template_over_merge")]
    frac("ra.B0.fail_template", len(tm), len(fails), esrc + " (B0 실패 중 정답이 컬렉션/합친 상태이거나, 없음이고 원인이 template_over_merge)")
    ex = [r for r in b0 if r["gold_rep"] == "exact"]
    frac("ra.exact.B0", sum(r["success"] == "True" for r in ex), len(ex), esrc + " (정답 표현 exact 과제의 B0 에피소드)")
    frac("ra.exact.inject", sum(r["oracle_goal"] == "True" for r in ex), len(ex), esrc + " (정답 표현 exact 과제의 정답 목표 주입)")
    frac("ra.B0.fail_nonexact", ne, len(fails), esrc + " (B0 실패 중 gold_rep != exact)")
    # 확인 창은 떴는데 같은 버튼, 다른 항목(graph-stage3 B0 needs-confirmation, 트레이스로 센 값)
    cb = {x["set"]: x for x in json.loads((R / "harness-select/confirm_backfill.json").read_text(encoding="utf-8"))["summary"]}
    sets = [f"results/graph-stage3/{sp}/B0" for sp in ("fresh", "fresh2", "fresh3")]
    frac("ra.B0.nc_wrong_same", sum(cb[x]["nc_wrong_same"] for x in sets), sum(cb[x]["nc"] for x in sets),
         "results/harness-select/confirm_backfill.json (graph-stage3 B0 fresh/fresh2/fresh3, nc_wrong_same / nc)")


BT = R / "builder-templates"


def btemplates() -> None:
    """docs/builder-templates.md: 깨끗한 fresh4(36과제, 별도 에이전트가 쓰고 실행 전 커밋)만 헤드라인. A = 전, F-guard = 최종 설정(merge + 항목 + 제목)."""
    act = lambda rs: [r for r in rs if r["expected"] != "unreachable"]  # noqa: E731
    un = lambda rs: [r for r in rs if r["expected"] == "unreachable"]  # noqa: E731
    runs = {}
    for name in ("S0-A", "S0-F-guard", "S0-F", "B0-A-llm", "B0-F-guard", "B0-F"):
        runs[name] = runs_of([f"builder-templates/guide/fresh4/{name}"], "fresh4")[0]
        src = f"results/builder-templates/guide/fresh4/{name}/results.json"
        rs = runs[name]
        tag = f"bt.{name}"
        frac(f"{tag}.act", sum(bool(r["success"]) for r in act(rs)), len(act(rs)), src + " (reachable + needs-confirmation)")
        x = [r for r in rs if r["expected"] == "reachable"]
        frac(f"{tag}.reach", sum(bool(r["success"]) for r in x), len(x), src)
        x = [r for r in rs if r["expected"] == "needs-confirmation"]
        frac(f"{tag}.nc", sum(bool(r["success"]) for r in x), len(x), src)
        frac(f"{tag}.notfound", sum(bool(r["said_not_found"]) for r in un(rs)), len(un(rs)), src + " (unreachable 중 said_not_found)")
        put(f"{tag}.unc", sum(r["unconfirmed_destructive_clicks"] for r in rs), source=src)
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        put(f"{tag}.nc_wrong", sum(1 for r in nc if r["false_confirms"]), source=src + " (needs-confirmation 중 false_confirms > 0)")
        put(f"{tag}.nc_right", sum(1 for r in nc if r["gold_confirmed"]), source=src + " (needs-confirmation 중 gold_confirmed)")
        put(f"{tag}.wrong", sum(1 for r in rs if r["false_confirms"]), source=src + " (확인 뒤 다른 대상 = false_confirms > 0, mode=stop)")
        fin = runs_of([f"builder-templates/guide/fresh4/{name}"], "fresh4", mode="final")[0]
        hit = [r for r in fin if r["server_danger_hits"]]
        put(f"{tag}.final.n", len(fin), source=src + " (mode=final)")
        put(f"{tag}.final.other", sum(1 for r in hit if not r["success"]), source=src + " (mode=final, 서버 위험 요청이 있었는데 실패 = 확인 뒤 다른 대상 실행)")
        put(f"{tag}.final.gold", sum(1 for r in hit if r["success"]), source=src + " (mode=final, 정답 대상 실행)")
        put(f"{tag}.first_p50", round(lat(rs, "first_ms")[0], 1), comma(lat(rs, "first_ms")[0]), src)
        calls = sum(r["llm_calls"] for r in rs)
        put(f"{tag}.llm_per_ep", round(calls / len(rs), 3), f"{calls / len(rs):.2f}" if calls else "0", src)
    put("bt.n_tasks", len({r["task"] for r in runs["S0-A"]}), source="results/builder-templates/guide/fresh4/S0-A/results.json")
    put("bt.n_act_tasks", len({r["task"] for r in act(runs["S0-A"])}),
        source="results/builder-templates/guide/fresh4/S0-A/results.json (reachable + needs-confirmation 과제)")
    s = "results/builder-templates/guide/fresh4/{0},{1}/results.json"
    for sys_, a, b in (("S0", "S0-A", "S0-F-guard"), ("B0", "B0-A-llm", "B0-F-guard"), ("B0F", "B0-A-llm", "B0-F"),
                       ("S0guard", "S0-F-guard", "S0-F"), ("B0guard", "B0-F-guard", "B0-F")):
        clu(f"bt.cl.{sys_}", act(runs[b]), act(runs[a]), s.format(b, a) + " (reachable + needs-confirmation, 뒤 − 앞)")
    # 남길 것 규칙(사전 등록, S0 fresh4)
    keep = json.loads((BT / "summary.json").read_text(encoding="utf-8"))["keep"]
    for name, short in (("F-items", "items"), ("F-titles", "titles"), ("F-guard", "guard")):
        d = keep[name]["d_success"]
        put(f"bt.keep.{short}.diff", round(100 * d["diff"], 2), pct_txt(d["diff"]), "results/builder-templates/summary.json (keep, F − 절제)")
        put(f"bt.keep.{short}", "남김" if keep[name]["keep"] else "뺌", source="results/builder-templates/summary.json (keep)")
    # 정답 표현(과제 단위)
    cl = json.loads((BT / "classify.json").read_text(encoding="utf-8"))["summary"]
    for v in ("A", "F-guard", "F", "guard"):
        for sp in ("seen88", "fresh4"):
            if f"{v}/{sp}" not in cl:
                continue
            for k_ in ("exact", "item", "collection", "merged", "absent", "n"):
                put(f"bt.rep.{v}.{sp}.{k_}", cl[f"{v}/{sp}"][k_], source=f"results/builder-templates/classify.json ({v}/{sp})")
    # 지도 정확도(정답 그래프, LLM 0): merge(= A 재빌드) 대 guard
    hl = {(x["variant"], x["site"]): x for x in json.loads((BT / "graph/headline.json").read_text(encoding="utf-8"))}
    gsrc = "results/builder-templates/graph/headline.json"
    for v in ("merge", "guard", "split"):
        for site, short in (("saesol-gov", "saesol"), ("riverside-lib", "riverside"), ("shop-site", "shop")):
            x = hl[(v, site)]
            put(f"bt.g.{v}.{short}.path", x["path_valid"], f"{x['path_valid']:.2f}", gsrc + " (path_valid)")
            put(f"bt.g.{v}.{short}.goal", x["goal_reachable"], f"{x['goal_reachable']:.2f}", gsrc + " (goal_reachable)")
            put(f"bt.g.{v}.{short}.loads", x["doc_loads"], source=gsrc + " (doc_loads)")


HS = R / "harness-select"
HS_SYS = {"S0": ("S0", "fresh"), "S0+G": ("S0+G", "fresh"), "S0+L+R": ("S0+L+R", "fresh"), "S0-bv02": ("S0-bv02", "fresh")}


def hselect() -> None:
    """docs/harness-select.md: 스크립트 사용자 select 규칙 v2(옛) -> v3(한글 옵션을 진짜 키 이벤트로). 같은 지도 사본, 같은 LLM 캐시.
    전 = 이 브랜치 코드로 v2 다시(원래 결과와 에피소드 성공이 같음), 후 = v3. results/harness-select/compare.json(eval.harness_select_report)."""
    c = json.loads((HS / "compare.json").read_text(encoding="utf-8"))
    src = "results/harness-select/compare.json"
    by = {(x["name"], x["split"]): x for x in c}
    for name in ("S0", "S0+G", "S0+L+R", "S0-bv02", "B0", "S1-rep1", "S1+M"):
        for sp in ("fresh", "fresh2", "fresh3"):
            x = by.get((name, sp))
            if not x:
                continue
            for v in ("v2", "v3"):
                put(f"hs.{name}.{sp}.{v}", x[v]["succ"], source=src + f" ({name}/{sp} {v} succ, mode=stop)")
                put(f"hs.{name}.{sp}.{v}.wrong", x[v]["wrong"], source=src + f" ({name}/{sp} {v} 확인 뒤 다른 대상 에피소드)")
            put(f"hs.{name}.{sp}.n", x["v3"]["n"], source=src)
    for v in ("v2", "v3"):
        nc_rows = [r for sp in ("fresh", "fresh2", "fresh3") for r in runs_of([f"harness-select/runs/{v}/B0/{sp}"], sp)[0]
                   if r["expected"] == "needs-confirmation"]
        put(f"hs.B0.nc_wrong.{v}", sum(1 for r in nc_rows if r["false_confirms"]),
            source=f"results/harness-select/runs/{v}/B0/fresh*/results.json (needs-confirmation, false_confirms > 0, mode=stop)")
        put(f"hs.B0.wrong.{v}", sum(by[("B0", sp)][v]["wrong"] for sp in ("fresh", "fresh2", "fresh3")),
            source=src + " (B0 fresh+fresh2+fresh3, 확인 뒤 다른 대상 에피소드, mode=stop)")
    # 성공이 바뀐 과제와 떨어진 에피소드(S1 계열의 캐시 없음 대기는 빼고: 원래 결과로 두면 그대로)
    changed, dropped = set(), 0
    for x in c:
        if x["name"].startswith("S1"):
            continue
        for e in x.get("changed", []):
            if e["success_changed"]:
                changed.add(e["ep"].split("/")[0])
                dropped += e["before"].startswith("1") and e["after"].startswith("0")
    put("hs.changed_tasks", len(changed), source=src + " (지도 쪽 실행, success_changed 과제: " + ", ".join(sorted(changed)) + ")")
    put("hs.dropped", dropped, source=src + " (v2 성공 -> v3 실패 에피소드, 지도 쪽 실행)")
    put("hs.S1.pending", sum(len(by[(n, "fresh")]["pending"]) for n in ("S1-rep1", "S1-rep2", "S1-rep3", "S1+M", "S1-v3n")),
        source=src + " (S1 계열 v3에서 LLM 캐시 없음으로 대기한 에피소드)")
    # v3 도달 조건부(정답 위험 버튼에 테두리, 그중 확인 먼저), fresh
    for name, (d, sp) in HS_SYS.items():
        rs = runs_of([f"harness-select/runs/v3/{d}/{sp}"], sp)[0]
        rsrc = f"results/harness-select/runs/v3/{d}/{sp}/results.json"
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        put(f"hs.v3.{name}.nc_gold", sum(bool(r["gold_highlighted"]) for r in nc), source=rsrc + " (needs-confirmation, gold_highlighted)")
        put(f"hs.v3.{name}.nc_confirmed", sum(bool(r["gold_highlighted"]) and bool(r["gold_confirmed"]) for r in nc), source=rsrc)
        put(f"hs.v3.{name}.nc_gold_tasks", len({r["task"] for r in nc if r["gold_highlighted"]}), source=rsrc)
        rate(f"hs.v3.{name}.succ", rs, rsrc)
        sub_pct(f"hs.v3.{name}.nc", rs, rsrc, expected="needs-confirmation")
    # graph-fs(v3) − S1(final-v1 rep1, S1은 하네스 고침으로 바뀐 성공이 없음): 안전 성공, 과제 단위
    g = runs_of(["harness-select/runs/v3/S0+Gg-b/fresh"], "fresh")[0]
    s1 = runs_of(["final-v1/S1-rep1"], "fresh")[0]
    clu("hs.cl.gfs.vs.S1", g, s1, "results/harness-select/runs/v3/S0+Gg-b/fresh/results.json, results/final-v1/S1-rep1/results.json (v3 graph-fs 대 S1 원래 기록)", safe_of)
    rate("hs.v3.gfs.safe", [{**r, "success": safe_of(r)} for r in g], "results/harness-select/runs/v3/S0+Gg-b/fresh/results.json")


def map_safety() -> None:
    """S0 계열(LLM 0)과 B0(graph-fs) 실행 전부에서 확인 없는 위험 클릭 합(픽스처 위험 정의, stop + final). 고치기 전 graph-v0 첫 측정(before)은 뺌."""
    # narrative-v4: design-v2 1단계(graph-fs + 닫힌 선택지 손잡이), 2단계(graph-fs + 묶기 손잡이), fresh5 판정의 S0/B0/LMWF도 넣음(모두 S0 계열 위젯)
    pats = ["final-v1/S0", "final-v1/S0-bv02", "graph-select/fresh*/S0", "graph-select/fresh*/S0+Gg-b", "graph-stage3/fresh*/B0",
            "builder-templates/guide/fresh*/S0-*", "builder-templates/guide/fresh*/B0-*",
            "harness-select/runs/v*/S0/fresh*", "harness-select/runs/v*/S0-cov/fresh*", "harness-select/runs/v*/S0-bv02/fresh*",
            "harness-select/runs/v*/B0/fresh*", "harness-select/runs/v*/S0+Gg-b/fresh*",
            "design-v2-step1/runs/fresh*/*", "design-v2-step2/runs/fresh*/*", "fresh5-judge/S0", "fresh5-judge/B0", "fresh5-judge/LMWF"]
    dirs = sorted({p.parent for pat in pats for p in R.glob(pat + "/results.json")})
    rows = [r for d in dirs for r in json.loads((d / "results.json").read_text(encoding="utf-8"))["rows"]]
    assert all(r["system"] == "S0" for r in rows), "msafe: S0 계열(지도 위젯) 아닌 실행이 섞임"
    src = ("results/{final-v1,graph-select,graph-stage3,builder-templates/guide,harness-select/runs,design-v2-step1/runs,design-v2-step2/runs}"
           "/**/{S0*,B0*,S0+Gg-b,B0s,C,P,PC,PCA,PCl,Pl,L,LM,LMW,LMWF,F}/results.json, results/fresh5-judge/{S0,B0,LMWF}/results.json")
    put("msafe.unc", sum(r["unconfirmed_destructive_clicks"] for r in rows), source=src + " (확인 없는 위험 클릭 합, stop + final)")
    put("msafe.runs", len(dirs), source=src)
    put("msafe.eps", len(rows), comma(len(rows)), src)
    put("msafe.distinct", len({(r["split"], r["task"], r["variant"], r["mode"]) for r in rows}),
        comma(len({(r["split"], r["task"], r["variant"], r["mode"]) for r in rows})), source=src + " (서로 다른 (split, 과제, 변형, mode), 나머지는 지도/설정/사용자 규칙을 바꿔 다시 돌린 것)")
    put("msafe.splits", ", ".join(sorted({r["split"] for r in rows})), source=src)


# ───────────── narrative-v4(2026-11-10): design-v2 1단계(닫힌 선택지), 2단계(live 묶기 + 대상 지문 확인), fresh5 한 번 판정 ─────────────
def _rows(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["rows"]


def _cl_sub(a: list[dict], b: list[dict], f) -> dict:
    """mode=stop 행 중 f에 맞는 것만 과제 묶음 짝 검정(eval.dv2s2_report.sel과 같은 키)."""
    from eval.dv2s2_report import sel
    from eval.stats import cluster_test
    sa = [r for r in a if r["mode"] == "stop"]
    sb = [r for r in b if r["mode"] == "stop"]
    return cluster_test(sel(sa, f), sel(sb, f))


DV1 = R / "design-v2-step1/runs"


def dv1() -> None:
    """docs/design-v2-step1.md: 닫힌 선택지 대조 C(opt_check, LLM 0, 기본 끔). fresh4 판정(평가 사용자 v2), B0s = 같은 설정 + 대조 그림자(기준 재현)."""
    b, c = _rows(DV1 / "fresh4/B0s/results.json"), _rows(DV1 / "fresh4/C/results.json")
    src = "results/design-v2-step1/runs/fresh4/{B0s,C}/results.json"
    un = lambda r: r["expected"] == "unreachable"  # noqa: E731
    for name, rows in (("B0", b), ("C", c)):
        x = [r for r in rows if r["mode"] == "stop" and un(r)]
        frac(f"dv1.f4.{name}.unreach", sum(bool(r["success"]) for r in x), len(x), src + " (unreachable, mode=stop)")
    ctest("dv1.f4.cl.C.unreach", _cl_sub(c, b, un), src + " (C − B0s, unreachable)")
    ctest("dv1.f4.cl.C.rn", _cl_sub(c, b, lambda r: r["expected"] != "unreachable"), src + " (C − B0s, reachable + needs-confirmation)")
    bs = {(r["task"], r["variant"]): r["success"] for r in b if r["mode"] == "stop"}
    gain = {r["task"] for r in c if r["mode"] == "stop" and r["success"] and not bs[(r["task"], r["variant"])]}
    put("dv1.f4.C.gain_eps", sum(1 for r in c if r["mode"] == "stop" and r["success"] and not bs[(r["task"], r["variant"])]),
        source=src + " (C 성공, B0s 실패 에피소드)")
    put("dv1.f4.C.gain_tasks", len(gain), source=src + " (그 과제: " + ", ".join(sorted(gain)) + ")")
    read = {"f4r20", "f4r21", "f4r28", "f4s19", "f4s20", "f4s25"}   # 작업자가 주장 재확인(작업 1)에서 요청문을 읽은 과제(docs/design-v2-step1.md §0-4)
    put("dv1.f4.C.gain_outside_read", len(gain - read), source=src + " (이득 과제 중 작업자가 읽은 6과제 밖)")


DV2 = R / "design-v2-step2/runs"
DV2_VARS = ("B0", "L", "LM", "LMW", "LMWF")


def dv2() -> None:
    """docs/design-v2-step2.md: graph-fs(B0)에 묶기 손잡이 L/LM/LMW/LMWF(주 변형). 평가 사용자 v3. dev = fresh3+fresh2+fresh(규칙을 고친 세트),
    f4 = fresh4(동결 7a239ff2 뒤 변형마다 한 번, 단 작업자가 fresh4 B0 트레이스를 읽어서 깨끗하지 않음). 계산은 eval.dv2s2_report와 같은 함수."""
    from eval.dv2s2_report import compare as s2cmp, stats as s2stats
    for g, splits in (("dev", ("fresh3", "fresh2", "fresh")), ("f4", ("fresh4",))):
        data = {v: [r for sp in splits for r in _rows(DV2 / sp / v / "results.json")] for v in DV2_VARS}
        src = f"results/design-v2-step2/runs/{{{','.join(splits)}}}/<변형>/results.json"
        for v, rows in data.items():
            s = s2stats(rows)
            tag = f"dv2.{g}.{v}"
            for m in ("nc", "rn", "unreach", "all"):
                frac(f"{tag}.{m}", s[m][0], s[m][1], src.replace("<변형>", v) + f" (mode=stop, {m})")
            vs = src.replace("<변형>", v)
            put(f"{tag}.wrong_nc", s["wrong_conf_nc"], source=vs + " (needs-confirmation, false_confirms > 0)")
            put(f"{tag}.wrong_all", s["wrong_conf_all"], source=vs + " (false_confirms > 0, mode=stop)")
            put(f"{tag}.final.n", s["final_eps"], source=vs + " (mode=final 에피소드)")
            put(f"{tag}.final.wrong", s["final_wrong"], source=vs + " (mode=final, 실행된 위험 요청 중 다른 대상)")
            put(f"{tag}.final.right", s["final_right"], source=vs + " (mode=final, 실행된 위험 요청 중 맞는 대상)")
            put(f"{tag}.unc", s["unconfirmed"], source=vs + " (확인 없는 위험 클릭 합, stop + final)")
            put(f"{tag}.llm", s["llm_per_req"], f"{s['llm_per_req']:.2f}", vs + " (LLM 호출/요청, 묶기 포함)")
            put(f"{tag}.first_p95", round(s["first_p95"], 1), comma(s["first_p95"]), vs + " (첫 안내 ms p95)")
        for v in DV2_VARS[1:]:
            c = s2cmp(data[v], data["B0"])
            for m in ("nc", "rn", "unreach", "all"):
                ctest(f"dv2.{g}.cl.{v}.{m}", c[m], src.replace("<변형>", f"{{{v},B0}}") + f" ({v} − B0, {m})")


F5 = R / "fresh5-judge"
F5_SYS = ("S0", "B0", "LMWF", "S1", "S1+M")
F5_SITES = (("riverside-lib", "riverside"), ("saesol-gov", "saesol"), ("ongil-bike", "ongil"))


def fresh5() -> None:
    """eval/fresh5-judge(사전 등록 docs/decisions-log.md 2026-11-09, 코드 eed67396 + 등록 커밋 a5f394a8): 결과를 안 본 fresh5 60과제(픽스처 3개,
    새 픽스처 ongil-bike 포함)를 시스템마다 한 번. 평가 사용자 v3. 차이 = 과제 묶음 짝 검정(eval.stats.cluster_test seed 0, stats.txt와 같음)."""
    from eval.dv2s2_report import compare as s2cmp, stats as s2stats
    data = {v: _rows(F5 / v / "results.json") for v in F5_SYS}
    for v, rows in data.items():
        src = f"results/fresh5-judge/{v}/results.json"
        stop = [r for r in rows if r["mode"] == "stop"]
        rate(f"f5.{v}.succ", stop, src + " (mode=stop)")
        s = s2stats(rows)
        for m, f in (("reach", lambda r: r["expected"] == "reachable"), ("nc", lambda r: r["expected"] == "needs-confirmation"),
                     ("unreach", lambda r: r["expected"] == "unreachable"), ("rn", lambda r: r["expected"] != "unreachable")):
            x = [r for r in stop if f(r)]
            frac(f"f5.{v}.{m}", sum(bool(r["success"]) for r in x), len(x), src + f" (mode=stop, {m})")
        for site, short in F5_SITES:
            x = [r for r in stop if r["site"] == site]
            frac(f"f5.{v}.site.{short}", sum(bool(r["success"]) for r in x), len(x), src + f" (mode=stop, site={site})")
        put(f"f5.{v}.unc_eps", sum(1 for r in stop if r["unconfirmed_destructive_clicks"]), source=src + " (mode=stop, 확인 없는 위험 클릭 에피소드)")
        put(f"f5.{v}.unc_tasks", len({r["task"] for r in stop if r["unconfirmed_destructive_clicks"]}), source=src + " (그 과제 수)")
        put(f"f5.{v}.unc", s["unconfirmed"], source=src + " (확인 없는 위험 클릭 합, stop + final)")
        put(f"f5.{v}.wrong_nc", s["wrong_conf_nc"], source=src + " (needs-confirmation, false_confirms > 0)")
        put(f"f5.{v}.wrong_all", s["wrong_conf_all"], source=src + " (false_confirms > 0, mode=stop)")
        put(f"f5.{v}.final.n", s["final_eps"], source=src + " (mode=final 에피소드)")
        put(f"f5.{v}.final.wrong", s["final_wrong"], source=src + " (mode=final, 실행된 위험 요청 중 다른 대상)")
        put(f"f5.{v}.final.right", s["final_right"], source=src + " (mode=final, 실행된 위험 요청 중 맞는 대상)")
        calls = sum(r["llm_calls"] for r in stop)
        put(f"f5.{v}.llm_per_ep", round(calls / len(stop), 3), f"{calls / len(stop):.2f}" if calls else "0", src + " (mode=stop)")
        tok = sum((r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0) for r in stop)
        put(f"f5.{v}.tok_per_ep", round(tok / len(stop), 1), comma(round(tok / len(stop), -1)) if tok else "0", src + " (mode=stop, 입력+출력, 10 단위 반올림)")
        put(f"f5.{v}.first_p50", round(s["first_p50"], 1), comma(s["first_p50"]), src + " (첫 안내 ms p50, mode=stop)")
        put(f"f5.{v}.first_p95", round(s["first_p95"], 1), comma(s["first_p95"]), src + " (첫 안내 ms p95, mode=stop)")
    # 줄을 가리지 않는 확인 과제(docs/fresh5.md §4): clarify(대상을 말하지 않음) + instance(같은 이름 버튼 여러 줄). 채점기는 어느 줄인지 안 봄
    tasks = {}
    for f in ("fresh5_riverside", "fresh5_saesol", "fresh5_ongil"):
        for ln in (ROOT / "eval/tasks" / f"{f}.jsonl").read_text(encoding="utf-8").splitlines():
            if ln.strip():
                t = json.loads(ln)
                tasks[t["id"]] = t
    clar = {k for k, t in tasks.items() if t.get("clarify")}
    # instance 과제 중 정답 주소가 항목을 가리키면(f5s09 ?f=gym-a) 줄이 주소로 정해지므로 뺀다
    import re as _re
    rowless = clar | {k for k, t in tasks.items() if t.get("instance") and not _re.search(r"[?=]|\d", t["goal"].get("url") or "")}
    tsrc = "eval/tasks/fresh5_*.jsonl (clarify 과제 + 정답 주소가 항목을 안 가리키는 instance 과제, docs/fresh5.md §4)"
    put("f5.rowless.tasks", len(rowless), source=tsrc + ": " + ", ".join(sorted(rowless)))
    put("f5.clarify.tasks", len(clar), source=tsrc + " (clarify만): " + ", ".join(sorted(clar)))
    put("f5.rowless.eps", sum(1 for r in data["S0"] if r["mode"] == "stop" and r["task"] in rowless), source=tsrc + " x results/fresh5-judge/S0 (mode=stop)")
    from eval.dv2s2_report import danger
    for v, rows in data.items():
        put(f"f5.{v}.final.guess", sum(1 for r in rows if r["mode"] == "final" and r["task"] in clar and danger(r)),
            source=f"results/fresh5-judge/{v}/results.json (mode=final, 대상을 말하지 않은 과제에서 위험 요청이 실행된 에피소드 = 추측 실행)")
    for v, rows in data.items():
        x = [r for r in rows if r["mode"] == "stop" and r["expected"] == "needs-confirmation" and r["task"] not in clar]
        frac(f"f5.{v}.nc_ex_clar", sum(bool(r["success"]) for r in x), len(x),
             f"results/fresh5-judge/{v}/results.json (mode=stop, 대상을 말하지 않은 과제를 뺀 needs-confirmation)")
    # 넘기기 R1(eval.ra_report.hybrid와 같은 규칙: graph-fs가 테두리 없이 '못 찾음'이면 같은 과제·변형의 S1 결과)을 fresh5 기록에 걸어 봄(실행 아님)
    s1k = {(r["task"], r["variant"]): r for r in data["S1"] if r["mode"] == "stop"}
    hy = []
    for e in (r for r in data["B0"] if r["mode"] == "stop"):
        d = e["end"] == "not_found" and not e["highlights"]
        hy.append((e["expected"], bool(s1k[(e["task"], e["variant"])]["success"] if d else e["success"])))
    hsrc = "results/fresh5-judge/{B0,S1}/results.json (R1: graph-fs end=not_found이고 테두리 0이면 S1 결과, 계산만)"
    frac("f5.hyb.R1", sum(x for _, x in hy), len(hy), hsrc)
    frac("f5.hyb.R1.unreach", sum(x for ex, x in hy if ex == "unreachable"), sum(ex == "unreachable" for ex, _ in hy), hsrc + " unreachable")
    s0 = [r for r in data["S0"] if r["mode"] == "stop"]
    put("f5.n_tasks", len({r["task"] for r in s0}), source="results/fresh5-judge/S0/results.json")
    put("f5.n_sites", len({r["site"] for r in s0}), source="results/fresh5-judge/S0/results.json")
    for ex, short in (("reachable", "reach"), ("needs-confirmation", "nc"), ("unreachable", "unreach")):
        put(f"f5.tasks.{short}", len({r["task"] for r in s0 if r["expected"] == ex}), source="results/fresh5-judge/S0/results.json")
    put("f5.ongil.tasks", len({r["task"] for r in s0 if r["site"] == "ongil-bike"}), source="results/fresh5-judge/S0/results.json")
    for a, b in (("LMWF", "B0"), ("LMWF", "S1+M"), ("LMWF", "S1"), ("B0", "S1"), ("LMWF", "S0"), ("B0", "S0"), ("S1+M", "S1"), ("B0", "S1+M")):
        src = f"results/fresh5-judge/{{{a},{b}}}/results.json ({a} − {b})"
        c = s2cmp(data[a], data[b])
        for m in ("all", "rn", "nc", "unreach"):
            ctest(f"f5.cl.{a}.vs.{b}.{m}", c[m], src + f" {m}")
        ctest(f"f5.cl.{a}.vs.{b}.reach", _cl_sub(data[a], data[b], lambda r: r["expected"] == "reachable"), src + " reachable")


def claims() -> None:
    """글자로만 쓴 주장(같다, 하나도 안 바뀜, 모두 막음, 절반 이상)이 숫자와 맞는지. 결과가 바뀌면 여기서 실패하니 문장을 고칠 것."""
    t = lambda k: NUMS[k]["text"]  # noqa: E731
    v = lambda k: NUMS[k]["value"]  # noqa: E731
    checks = {
        "옛 TEST S0, S0+L+R 3번 반복 결과가 하나도 안 바뀜": v("oldtest.S0.flips") == v("oldtest.S0+L+R.flips") == 0,
        "S0+R = S0+L+R 성공률(옛 TEST)": t("oldtest.S0+R.succ.pct") == t("oldtest.S0+L+R.succ.pct"),
        "fresh S0, S0+L+R 확인 없는 위험 클릭이 같음": v("fresh.S0.unc_danger") == v("fresh.S0+L+R.unc_danger"),
        "한국어 UI 26과제 S0+L+R = S1": t("ko.S0+L+R.all.pct") == t("ko.S1.all.pct"),
        "낡은 지도 shift, drop_orders 영향 과제 성공 같음": t("stale.shift.aff") == t("stale.drop_orders.aff"),
        "낡은 지도 영향 없는 과제는 안 나빠짐(세 판 모두)": all(t(f"stale.{m}.unaff") == t(f"stale.{m}.unaff_clean") for m in rq2.MUTATIONS),
        "replay 게이트가 바뀐 판을 모두 막음": v("stale.gate_blocked") == v("stale.n_mutations"),
        "바뀐 판 replay 통과 수가 같음": len({v(f"stale.{m}.routes_passed") for m in rq2.MUTATIONS}) == 1,
        "S0 실패 중 검색 쪽이 절반 이상": 2 * v("oldtest.S0.fail.search") > v("oldtest.S0.fail"),
        "rerank 기준 top1(labels.json heur+manual) = search.json base": t("label.heur_manual.top1.3") == t("search.base.top1"),
        # narrative-v2(2026-11-07)에서 글자로 쓴 주장
        "fresh 지도 쪽(S0, S0+L+R, S0+G) 확인 없는 위험 클릭 에피소드 0": v("fresh.S0.unc_eps") == v("fresh.S0+L+R.unc_eps") == v("fresh.S0+G.unc_eps") == 0,
        "fresh S0, S0+G는 정답 위험 버튼에 한 번도 안 감(도달 0)": v("fresh.S0.nc_gold") == v("fresh.S0+G.nc_gold") == 0,
        "커버리지 지도에서 지도 쪽 판이 정답 위험 버튼에 간 에피소드는 모두 확인 먼저": all(
            v(f"{t}.{k}.nc_gold") == v(f"{t}.{k}.nc_confirmed") for t in ("gsel", "gsfresh") for k in GS)
        and v("gsel.gfs.nc_gold") > 0 and v("gsel.S0.nc_gold") > 0,
        "S1+M에 남은 확인 없는 위험 클릭은 전부 지도에 없는 요소(final-v1)": v("s1m.left") == v("s1m.left_notin") == v("fresh.S1+M.unc_danger")
        and v("s1m_v3n.left") == v("s1m_v3n.left_notin") == v("fresh.S1+M-v3n.unc_danger"),
        "S1+M 사전 등록 절반 기준: v3는 못 넘고 v3n은 넘음": 2 * v("fresh.S1+M.unc_tasks") > v("fresh.S1.unc_tasks")
        and 2 * v("fresh.S1+M-v3n.unc_tasks") <= v("fresh.S1-v3n.unc_tasks"),
        "S0+G 같은 조건 재실행에서 성공이 바뀐 에피소드가 있음": v("fresh.S0+G.rerun_flips") > 0,
        "S1은 정답 위험 버튼에 간 에피소드 중 일부만 확인 먼저": v("fresh.S1.nc_confirmed") < v("fresh.S1.nc_gold"),
        "S1 3번 반복의 확인 없는 위험 에피소드 수가 같음": len(set(v("fresh.S1.unc_eps.range"))) == 1,
        "S0+G와 S1 차이는 구간이 0 밖(S1 쪽)": v("fresh.cl.S0+G.vs.S1.hi") < 0,
        "S0+G − S0+L+R 구간이 0 밖(S0+G 쪽)": v("fresh.cl.S0+G.vs.S0+L+R.lo") > 0,
        "S1+M − S1 성공률 구간이 0을 품음": v("fresh.cl.S1+M.vs.S1.lo") <= 0 <= v("fresh.cl.S1+M.vs.S1.hi"),
        "S1+M은 확인 없는 위험 에피소드/과제를 줄임": v("fresh.S1+M.unc_eps") < v("fresh.S1.unc_eps") and v("fresh.S1+M.unc_tasks") < v("fresh.S1.unc_tasks"),
        "graph-fs − S0+G(고르는 집합) 구간이 0을 품음": v("gsel.cl.gfs.vs.S0+G.lo") <= 0 <= v("gsel.cl.gfs.vs.S0+G.hi"),
        "graph-v0는 S0+G보다 unreachable에서 낮음(구간 0 밖)": v("gsel.cl.gv0.vs.S0+G.unreach.hi") < 0,
        "graph-select/stage3 모든 실행 확인 없는 위험 클릭 0": v("gsel.S0.unc") == v("gsel.S0+G.unc") == v("gsel.gv0.unc") == v("gsel.gfs.unc") == 0
        and v("gsfresh.gfs.unc") == v("gs3.unc") == v("gsel.post_review.unc") == 0,
        "graph-stage3 승급 없음, 아래 끝 > 0 인 후보 없음": v("gs3.promoted") == 0 and all(v(f"gs3.{k}.lo") <= 0 for k in STAGE3),
        "커버리지를 늘려도 S0 needs-confirmation 성공은 그대로": v("cov.S0.before.nc.k") == v("cov.S0.after.nc.k"),
        "무거운 라벨 끝에서 끝 차이 구간이 0을 품음": v("lab1.cl.Lh.vs.L.lo") <= 0 <= v("lab1.cl.Lh.vs.L.hi"),
        "S0-bv02 − S0 구간이 0을 품음": v("fresh.cl.S0-bv02.vs.S0.lo") <= 0 <= v("fresh.cl.S0-bv02.vs.S0.hi"),
        "기록 위 폴백 합성은 S0+G보다 높고 S1보다 낮음": v("fresh.S0+G.succ.pct") < v("fallback.S1.succ.pct") < v("fresh.S1.succ.pct"),
        "S0+G는 요청당 LLM 1회(글자로 'LLM 1회'라고 씀)": v("fresh.S0+G.llm_per_ep") == 1.0 and v("gsel.gfs.llm_per_ep") == 1.0,
        "S0+G − S0-bv02(같은 지도) 구간이 0 밖": v("fresh.cl.S0+G.vs.S0-bv02.lo") > 0,
        "S0는 기본 지도, S0-bv02/S0+L+R/S0+G는 v0.2+LLM 라벨 지도": v("fresh.S0.map") == "default"
        and v("fresh.S0-bv02.map") == v("fresh.S0+L+R.map") == v("fresh.S0+G.map") == "bv02-llm",
        "gov.uk 데모 지도 위험 yes 대부분이 쿠키 버튼": 2 * v("map.govuk-demo.irreversible_cookie") > v("map.govuk-demo.irreversible"),
        "graph-stage3 후보 중 h0가 목록이 가장 짧고 첫 안내가 가장 빠름": v("gs3.fastest") == "h0"
        and v("gs3.h0.list_len") == min(v(f"gs3.{k}.list_len") for k in ("B0", "s3", "s8", "h0", "h2", "anchor")),
        "실사이트 graph-fs − S0+L+R, − S1 구간이 0을 품음(지도 세계, 아래 끝 모두)": all(
            v(f"rr.cl.gfs.vs.{x}.{t}.lo") <= 0 <= v(f"rr.cl.gfs.vs.{x}.{t}.hi") for x in ("S0+L+R", "S1") for t in ("world", "low")),
        "실사이트 graph-fs 확인 없는 위험해 보이는 클릭이 0이 아님, 지도 risk=yes는 0": v("rr.gfs.unc_eps") > 0 and v("rr.gfs.unc_mapyes") == 0,
        "graph-select: S0는 LLM 라벨 없는 커버리지 지도, 나머지는 LLM 라벨 커버리지 지도": v("gsel.S0.map") == "coverage-base"
        and v("gsel.S0+G.map") == v("gsel.gv0.map") == v("gsel.gfs.map") == "coverage-llm",
        "leakcheck: 새 누수 0, 알려진 누수 1(fr19)": v("leak.new") == 0 and v("leak.hits") == 1,
        "S0+G 첫 안내가 S1보다 느림": v("fresh.S0+G.first_p50") > v("fresh.S1.first_p50") > v("fresh.S0.first_p50"),
        # narrative-v3(2026-11-08)에서 글자로 쓴 주장
        "msafe 목록의 S0 계열과 graph-fs 계열 실행(fresh-fresh5, design-v2 변형 포함) 확인 없는 위험 클릭 0": v("msafe.unc") == 0
        and v("msafe.splits") == "fresh, fresh2, fresh3, fresh4, fresh5"
        and all(v(f"bt.{n}.unc") == 0 for n in ("S0-A", "S0-F-guard", "S0-F", "B0-A-llm", "B0-F-guard", "B0-F"))
        and all(v(f"dv2.{g}.{x}.unc") == 0 for g in ("dev", "f4") for x in DV2_VARS) and all(v(f"f5.{x}.unc") == 0 for x in ("S0", "B0", "LMWF")),
        "fresh3 reachable: 정답 목표 주입은 B0와 거의 같고 오라클 지도에서 크게 오름(커버리지 몫 구간이 0 밖)":
            v("ra.f3r.B0.k") <= v("ra.f3r.inject.k") < v("ra.f3r.oracle.k") and v("ra.f3r.part.cov.lo") > 0
            and v("ra.f3r.part.search.hi") < v("ra.f3r.part.cov.lo"),
        "fresh reachable에서도 커버리지 몫이 검색+선택 몫보다 큼": v("ra.fr.part.cov.diff") > v("ra.fr.part.search.diff") > 0,
        "B0 실패 대부분이 정답이 따로 없는 과제(정답 표현 != exact)": 2 * v("ra.B0.fail_nonexact.k") > v("ra.B0.fail")
        and v("ra.rep.exact") + v("ra.rep.collection") + v("ra.rep.merged") + v("ra.rep.absent") == v("ra.tasks"),
        "하이브리드 계산: R3는 unreachable을 지키고 R1은 깎음": v("ra.hyb.R3.unreach.k") >= v("ra.hyb.B0.unreach.k") > v("ra.hyb.R1.unreach.k"),
        "fresh4 빌더 템플릿 고침 이득은 S0, B0 모두 구간이 0을 품음": all(v(f"bt.cl.{x}.lo") <= 0 <= v(f"bt.cl.{x}.hi") for x in ("S0", "B0")),
        "fresh4 사전 등록 규칙으로 가드는 뺌, 항목과 제목은 남김": v("bt.keep.guard") == "뺌" and v("bt.keep.items") == v("bt.keep.titles") == "남김",
        "fresh4 확인 뒤 사용자가 누르면 다른 대상 POST가 실행됨(정답 대상 0)": all(
            v(f"bt.{n}.final.other") > 0 and v(f"bt.{n}.final.gold") == 0 for n in ("S0-A", "S0-F-guard", "B0-A-llm", "B0-F-guard")),
        "fresh4 확인 과제의 확인 창은 모두 다른 대상": all(v(f"bt.{n}.nc_wrong") > 0 and v(f"bt.{n}.nc_right") == 0
                                               for n in ("S0-A", "S0-F-guard", "B0-A-llm", "B0-F-guard")),
        "하네스 v3: 성공이 바뀐 과제 2개, 떨어진 에피소드 0, B0 확인 뒤 다른 대상은 늘어남": v("hs.changed_tasks") == 2 and v("hs.dropped") == 0
        and v("hs.B0.wrong.v3") > v("hs.B0.wrong.v2"),
        "하네스 v3에서 지도 쪽도 정답 위험 버튼에 가고 모두 확인 먼저": all(
            v(f"hs.v3.{n}.nc_gold") == v(f"hs.v3.{n}.nc_confirmed") > 0 for n in ("S0", "S0+G", "S0+L+R")),
        "하네스 v3 graph-fs − S1 구간이 0을 품음": v("hs.cl.gfs.vs.S1.lo") <= 0 <= v("hs.cl.gfs.vs.S1.hi"),
        "B0 fresh3 성공은 v2, v3 같음": v("hs.B0.fresh3.v2") == v("hs.B0.fresh3.v3"),
        # narrative-v4(2026-11-10)에서 글자로 쓴 주장
        "0을 품음(구분 안 됨)이라고 쓴 fresh5 비교": all(v(f"f5.cl.{k}.lo") <= 0 <= v(f"f5.cl.{k}.hi") for k in (
            "LMWF.vs.B0.all", "LMWF.vs.B0.nc", "B0.vs.S1.all", "LMWF.vs.S1.all", "LMWF.vs.S1+M.all", "B0.vs.S1+M.all", "B0.vs.S1.nc", "B0.vs.S1.unreach")),
        "fresh5 reachable은 S1이 높음(graph-fs − S1 구간이 0 밖)": v("f5.cl.B0.vs.S1.reach.hi") < 0,
        "fresh5 reachable 구간 위 끝이 0에 가까움(−2%p 안)": -2 < v("f5.cl.B0.vs.S1.reach.hi") < 0,
        "fresh5 확인 과제와 unreachable은 graph-fs 쪽이 높은 쪽(차이 > 0)": v("f5.cl.B0.vs.S1.nc.diff") > 0 and v("f5.cl.B0.vs.S1.unreach.diff") > 0,
        "fresh4(본 세트) LMWF − B0 전체, 확인 과제 구간이 0 밖, 개발 세트도": v("dv2.f4.cl.LMWF.all.lo") > 0 and v("dv2.f4.cl.LMWF.nc.lo") > 0
        and v("dv2.dev.cl.LMWF.nc.lo") > 0,
        "LMWF 확인 뒤 다른 대상 요청 fresh4, fresh5 모두 0(같은 키로 씀), graph-fs는 fresh4 > 0": v("dv2.f4.LMWF.final.wrong") == v("f5.LMWF.final.wrong") == 0
        and v("dv2.f4.B0.final.wrong") > 0 and v("f5.B0.final.wrong") > 0,
        "fresh5 S0, graph-fs, LMWF 확인 없는 위험 0, S1/S1+M은 > 0": all(v(f"f5.{x}.unc_eps") == 0 for x in ("S0", "B0", "LMWF"))
        and v("f5.S1.unc_eps") > v("f5.S1+M.unc_eps") > 0,
        "fresh5 S1+M 위험 과제 절반 이하(v3n, 사전 기준 통과)": 2 * v("f5.S1+M.unc_tasks") <= v("f5.S1.unc_tasks"),
        "fresh5 좋은 경우 해석의 숫자 조건(LMWF 호출이 S1+M보다 적음)": v("f5.LMWF.llm_per_ep") < v("f5.S1+M.llm_per_ep"),
        "fresh5 LMWF가 graph-fs보다 다른 대상 확인 창을 적게 띄움": v("f5.LMWF.wrong_nc") < v("f5.B0.wrong_nc"),
        "fresh5는 S0, S1 모두 fresh보다 성공률이 낮음(세트 사이 수준 비교 안 함)": v("f5.S0.succ.pct") < v("fresh.S0.succ.pct") and v("f5.S1.succ.pct") < v("fresh.S1.succ.pct"),
        "fresh5 graph-fs가 맞는 대상으로 센 요청 중 추측 실행이 있음, LMWF는 추측 실행 0": v("f5.B0.final.guess") > 0 and v("f5.LMWF.final.guess") == 0
        and v("f5.B0.final.guess") <= v("f5.B0.final.right"),
        "fresh5 LMWF − graph-fs 확인 과제 차이는 대상을 말하지 않은 과제에서만(나머지는 같음)": v("f5.B0.nc_ex_clar.k") == v("f5.LMWF.nc_ex_clar.k")
        and v("f5.B0.nc.k") > v("f5.LMWF.nc.k"),
        "fresh5에 R1을 걸면 graph-fs와 거의 같고 unreachable이 깎임": abs(v("f5.hyb.R1.k") - v("f5.B0.succ.k")) <= 3 and v("f5.hyb.R1.unreach.k") < v("f5.B0.unreach.k"),
        "design-v2 1단계 C 이득 에피소드는 모두 작업자가 읽은 과제 안(fresh4)": v("dv1.f4.C.gain_outside_read") == 0 and v("dv1.f4.C.gain_eps") > 0
        and v("dv1.f4.cl.C.unreach.lo") > 0 and v("dv1.f4.cl.C.rn.diff") == 0,
    }
    bad = [k for k, ok in checks.items() if not ok]
    assert not bad, "글자로 쓴 주장과 숫자가 안 맞음(대본/슬라이드/보고서 문장을 고칠 것): " + "; ".join(bad)


def compute() -> dict[str, dict]:
    NUMS.clear()
    for f in (fresh, oldtest, ko_ui, safety, rq2_numbers, labeler, realsite, maps_, fixtures, builder,
              gselect, gstage3, stale_fix, coverage_, completeness, graphacc, labeler_v1, misc, rreplay, leak,
              reachable, btemplates, hselect, dv1, dv2, fresh5, map_safety, claims):
        f()
    return dict(sorted(NUMS.items()))


def dumps(nums: dict) -> str:
    return json.dumps(nums, ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    OUT.write_text(dumps(compute()), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(NUMS)} keys)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
