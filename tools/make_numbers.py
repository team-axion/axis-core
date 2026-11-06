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

# fresh held-out(docs/eval.md §17): 이름 -> 결과 디렉터리. 반복이 있으면 목록.
FRESH = {"S0": ["fresh-v2/S0"], "S0+L+R": ["fresh-v2/S0+L+R"], "S1": ["fresh-v2/S1-rep1", "fresh-v2/S1-rep2", "fresh-v2/S1-rep3"]}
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


def fresh() -> None:
    s1 = runs_of(FRESH["S1"][:1], "fresh")[0]
    reps = {}
    for name, dirs in FRESH.items():
        reps[name] = rq1_system(f"fresh.{name}", dirs, "fresh", None if name == "S1" else s1)
        r1 = reps[name][0]
        for site, short in (("saesol-gov", "ko_ui"), ("riverside-lib", "en_ui")):
            sub_pct(f"fresh.{name}.{short}", r1, src_of(dirs[:1]), site=site)
    put("fresh.n_tasks", len({r["task"] for r in s1}), source=src_of(FRESH["S1"][:1]))
    tok_ratio("fresh")
    gaps("fresh", reps, FRESH)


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
    }
    bad = [k for k, ok in checks.items() if not ok]
    assert not bad, "글자로 쓴 주장과 숫자가 안 맞음(대본/슬라이드/보고서 문장을 고칠 것): " + "; ".join(bad)


def compute() -> dict[str, dict]:
    NUMS.clear()
    for f in (fresh, oldtest, ko_ui, safety, rq2_numbers, labeler, realsite, maps_, fixtures, builder, claims):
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
