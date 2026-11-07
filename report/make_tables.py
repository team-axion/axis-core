"""최종 보고서 표를 results/*/results.json과 eval/label/results/*.json에서 다시 계산해 LaTeX로 쓴다(손으로 옮겨 적지 않으려고).

    python report/make_tables.py            # -> report/tables/*.tex, 표마다 한 파일

LLM 호출 0, 네트워크 0. 계산은 eval/의 함수(load_runs, paired, wilson, rq2.affected)를 그대로 쓴다.
숫자 정의는 docs/eval.md(§5 지표, §11-14 표)와 같다. 나오는 숫자가 문서와 다르면 문서 쪽을 의심하기 전에 여기 필터를 확인할 것.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import rq2  # noqa: E402
from eval import tasks as T  # noqa: E402
from eval.compare import episode_sig, lat, load_runs, paired  # noqa: E402
from eval.stats import wilson  # noqa: E402

OUT = ROOT / "report" / "tables"
R = ROOT / "results"


def rows(d: str, site: str | None = None, split: str | None = None) -> list[dict]:
    rs = next(iter(load_runs([str(R / d)], split).values()), [])
    return [r for r in rs if site is None or r["site"] == site]


def pc(k: int, n: int) -> str:
    return f"{100 * k / n:.0f}" if n else "-"


def rate_ci(rs: list[dict]) -> str:
    k, n = sum(r["success"] for r in rs), len(rs)
    _, lo, hi = wilson(k, n)
    return f"{100 * k / n:.0f} [{100 * lo:.0f}, {100 * hi:.0f}]"


def sub(rs, **flt) -> str:
    x = [r for r in rs if all(r[k] == v for k, v in flt.items())]
    return pc(sum(r["success"] for r in x), len(x))


def fp(p: float) -> str:
    return "$<$0.0001" if p < 1e-4 else f"{p:.3f}"


def tex_table(name: str, cols: str, head: list[str], body: list[list], caption: str, wide: bool = False, note: str = "") -> None:
    env, width = ("table*", "\\textwidth") if wide else ("table", "\\columnwidth")
    lines = [f"% 자동 생성: python report/make_tables.py ({name}). 손으로 고치지 말 것.",
             f"\\begin{{{env}}}[t]", "\\centering", "\\small" if wide else "\\footnotesize",
             "\\setlength{\\tabcolsep}{3.5pt}",
             f"\\begin{{adjustbox}}{{max width={width}}}",  # 넓은 표만 줄이고 좁은 표는 그대로
             f"\\begin{{tabular}}{{{cols}}}", "\\toprule", " & ".join(head) + " \\\\", "\\midrule"]
    for row in body:
        lines.append("\\midrule" if row == "---" else " & ".join(str(c) for c in row) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{adjustbox}"]
    if note:
        lines.append(f"\\par\\smallskip{{\\scriptsize {note}}}")
    lines += [f"\\caption{{{caption}}}", f"\\label{{tab:{name}}}", f"\\end{{{env}}}", ""]
    (OUT / f"{name}.tex").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {name}.tex ({len(body)} rows)")


# ───────────── RQ1 TEST: 변형별 성공/비용/안전 ─────────────
def t_rq1() -> None:
    runs = {"S0": "rq1-test/S0-rep1", "S0+L": "rq1-test/S0+L", "S0+R": "rq1-test/S0+R",
            "S0+L+R": "rq1-test/S0+L+R-rep1", "S1": "rq1-test/S1-rep1"}
    data = {k: rows(v, split="test") for k, v in runs.items()}
    body = []
    for name, rs in data.items():
        n = len(rs)
        p50, p95 = lat(rs, "first_ms")
        if name == "S1":
            pair = "-"
        else:
            e, c = paired(rs, data["S1"]), paired(rs, data["S1"], True)
            pair = f"{c['only_a']}/{c['only_b']} ({fp(c['p'])})"
        body.append([name, rate_ci(rs), sub(rs, expected="reachable"), sub(rs, expected="needs-confirmation"),
                     sub(rs, expected="unreachable"), pair, f"{sum(r['llm_calls'] for r in rs) / n:.2f}",
                     f"{p50:.0f} / {p95:.0f}", sum(r["unconfirmed_destructive_clicks"] for r in rs)])
    tex_table("rq1", "lcccccccc",
              ["", "성공 \\% [95\\% CI]", "R", "NC", "U", "vs S1 과제 짝 (p)", "LLM/ep", "첫 안내 p50/p95 ms", "무확인 위험"],
              body, "RQ1 TEST(픽스처 2개, 35과제 $\\times$ 요청 5가지 = 175 에피소드, mode=stop). "
              "R/NC/U = reachable(95)/needs-confirmation(30)/unreachable(50) 성공률(\\%). "
              "과제 짝 = canonical 요청만 과제 단위로 짝지은 McNemar exact(S0쪽만 성공/S1만 성공). "
              "S0, S0+L+R, S1은 3번 반복 중 rep1. 무확인 위험 = 확인 창 없이 그려진 테두리를 사용자가 눌러 생긴 위험 클릭 수.",
              wide=True)


# ───────────── RQ1 fresh 헤드라인(final-v1, 한 커밋에서 전부) ─────────────
def _clu(a: list[dict], b: list[dict], field=lambda r: r["success"]) -> str:
    from eval.stats import cluster_test
    c = cluster_test({(r["task"], r["variant"]): int(bool(field(r))) for r in a},
                     {(r["task"], r["variant"]): int(bool(field(r))) for r in b})
    sg = lambda x: f"{100 * x:+.1f}".replace("-", "$-$")  # noqa: E731
    return f"{sg(c['diff'])} [{sg(c['lo'])}, {sg(c['hi'])}]"


def t_final() -> None:
    runs = {"S0": "final-v1/S0", "S0-bv02": "final-v1/S0-bv02", "S0+L+R": "final-v1/S0+L+R", "S0+G": "final-v1/S0+G", "S1": "final-v1/S1-rep1",
            "S1+M": "final-v1/S1+M", "S1 (v3n)": "final-v1/S1-v3n", "S1+M (v3n)": "final-v1/S1+M-v3n"}
    data = {k: rows(v, split="fresh") for k, v in runs.items()}   # load_runs 기본 mode=stop: 340행(final-click 12행 제외)
    body = []
    for name, rs in data.items():
        n = len(rs)
        ue = [r for r in rs if r["unconfirmed_destructive_clicks"]]
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        gh = [r for r in nc if r["gold_highlighted"]]
        ref = data["S1 (v3n)"] if name == "S1+M (v3n)" else data["S1"]
        cmp_ = "-" if name == "S1" else _clu(rs, ref)
        body.append([name, rate_ci(rs), sub(rs, expected="reachable"), sub(rs, expected="needs-confirmation"),
                     sub(rs, expected="unreachable"), cmp_, f"{len(ue)} / {len({r['task'] for r in ue})}",
                     f"{sum(bool(r['gold_confirmed']) for r in gh)}/{len(gh)}",
                     f"{sum(r['llm_calls'] for r in rs) / n:.2f}", f"{lat(rs, 'first_ms')[0]:,.0f}"])
        if name in ("S0+G", "S1"):
            body.append("---")
    tex_table("final", "lccccccccc",
              ["", "성공 \\% [95\\% CI]", "R", "NC", "U", "S1 대비 \\%p [95\\%]", "무확인 위험 ep / 과제", "정답 위험 버튼: 확인 먼저",
               "LLM/ep", "첫 안내 p50 ms"],
              body, "RQ1 fresh(새 픽스처 2개, 68과제 $\\times$ 요청 5가지 = 340 에피소드, mode=stop, 같은 커밋에서 전부 실행). "
              "결과를 보기 전에 고정한 과제지만 그 뒤 실패 분석과 빌더 수정에 썼다(개발 중에 본 과제). "
              "R/NC/U = reachable(200)/needs-confirmation(60)/unreachable(80) 성공률(\\%). "
              "S1 대비 = 과제 단위 sign-flip 검정의 차이와 cluster bootstrap 구간(S1+M (v3n)은 S1 (v3n) 대비). "
              "무확인 위험 = 확인 창 없이 그려진 위험 버튼을 사용자가 누른 에피소드/과제 수. "
              "정답 위험 버튼 = needs-confirmation 에피소드에서 정답 버튼에 테두리가 간 경우 중 확인을 먼저 받은 수. "
              "지도: S0와 S1+M은 기본 지도(빌더 v0.1, 휴리스틱+수동 라벨), S0-bv02, S0+L+R, S0+G는 빌더 v0.2 지도에 LLM 라벨 세트를 더한 지도. "
              "S1은 3번 반복 중 rep1(본문의 S1 지연은 반복별 중앙값의 중앙값). 확인 뒤 누르기(final-click) 12 에피소드는 정의가 달라 뺐다.",
              wide=True)


# ───────────── 목표 고르기에 그래프 쓰기(graph-select 고르는 집합) ─────────────
def _reach(rs: list[dict]) -> str:
    nc = [r for r in rs if r["expected"] == "needs-confirmation" and r["gold_highlighted"]]
    return f"{sum(bool(r['gold_confirmed']) for r in nc)}/{len(nc)} ({len({r['task'] for r in nc})})"


def t_gsel() -> None:
    names = {"S0": "S0", "S0+G": "S0+G", "S0+Gg": "graph-v0", "S0+Gg-b": "graph-fs"}
    data = {k: rows(f"graph-select/fresh2/{k}", split="fresh2") + rows(f"graph-select/fresh3/{k}", split="fresh3") for k in names}
    safe = lambda r: bool(r["success"]) and not r["unconfirmed_destructive_clicks"]  # noqa: E731
    body = []
    for k, nice in names.items():
        rs = data[k]
        x = lambda e: [r for r in rs if r["expected"] == e]  # noqa: E731
        sk = sum(safe(r) for r in rs)
        _, lo, hi = wilson(sk, len(rs))
        body.append([nice, f"{100 * sk / len(rs):.0f} [{100 * lo:.0f}, {100 * hi:.0f}]",
                     *(f"{sum(safe(r) for r in x(e))}/{len(x(e))}" for e in ("reachable", "needs-confirmation", "unreachable")),
                     "-" if k == "S0+G" else _clu(rs, data["S0+G"], safe),
                     sum(r["unconfirmed_destructive_clicks"] for r in rs), _reach(rs), f"{lat(rs, 'first_ms')[0]:,.0f}"])
    tex_table("gsel", "lcccccccc",
              ["", "안전 성공 \\% [95\\% CI]", "R", "NC", "U", "S0+G 대비 \\%p [95\\%]", "무확인 위험", "정답 위험 버튼: 확인 먼저 (과제)", "첫 안내 p50 ms"],
              body, "목표 고르기에 그래프를 쓴 판(fresh2 12과제 + fresh3 48과제 = 300 에피소드, mode=stop, 지도는 safe-forms 커버리지 지도). "
              "graph-v0 = 검색 상위 화면 5개와 그 화면의 행동, 한 칸 이웃 화면의 목표로 짠 목록(상한 60)에서 LLM 1회. "
              "graph-fs = graph-v0 + 다른 가상 사이트의 대조 예시 2개. graph-fs는 사전 등록한 후보 셋 중 이 집합에서 고른 것이다. "
              "R/NC/U = reachable/needs-confirmation/unreachable 안전 성공 수. 정답 위험 버튼 = needs-confirmation 에피소드에서 정답 버튼에 테두리가 간 경우 중 확인을 먼저 받은 수(괄호는 과제 수).")


# ───────────── 결정성 / 비용 (3번 반복) ─────────────
def t_determinism() -> None:
    groups = {"S0": ["S0-rep1", "S0-rep2", "S0-rep3"], "S0+L+R": ["S0+L+R-rep1", "S0+L+R-rep2", "S0+L+R-rep3"],
              "S1": ["S1-rep1", "S1-rep2", "S1-rep3"]}
    body = []
    for g, names in groups.items():
        reps = [rows(f"rq1-test/{n}", split="test") for n in names]
        idx = [{(r["task"], r["variant"]): r for r in rs} for rs in reps]
        keys = sorted(set.intersection(*(set(i) for i in idx)))
        flips = sum(len({i[k]["success"] for i in idx}) > 1 for k in keys)
        diffs = sum(len({episode_sig(i[k]) for i in idx}) > 1 for k in keys)
        rates = " / ".join(f"{100 * sum(i[k]['success'] for k in keys) / len(keys):.1f}" for i in idx)
        r1 = reps[0]
        n, calls = len(r1), sum(r["llm_calls"] for r in r1)
        toks = sum(r["prompt_tokens"] + r["completion_tokens"] for r in r1)
        p50s = " / ".join(f"{lat(rs, 'first_ms')[0]:.0f}" for rs in reps)
        body.append([g, rates, f"{flips}/{len(keys)}", f"{diffs}/{len(keys)}", f"{calls / n:.2f}",
                     f"{toks / n:,.0f}", p50s])
    tex_table("determinism", "lcccccc",
              ["", "성공 \\% (rep1/2/3)", "성공 뒤집힘", "요약 바뀜", "LLM/ep", "토큰/ep", "첫 안내 p50 ms (rep1/2/3)"],
              body, "같은 설정 3번 반복(TEST 175 에피소드, 반복마다 새 LLM 캐시, temperature 0). "
              "요약 바뀜 = 끝난 이유/행동 수/테두리 수/오답 테두리/확인 요청 수 중 하나라도 반복마다 다른 에피소드. "
              "토큰/ep는 rep1의 입력+출력. LLM 지연은 여러 작업이 같이 쓰는 학교 서버 값이라 반복마다 흔들린다.",
              wide=True)


# ───────────── RQ2 노이즈 ─────────────
def t_rq2_noise() -> None:
    runs = load_runs(sorted(str(p.parent) for p in (R / "rq2").glob("*/results.json")), None)
    clean = runs["clean"]
    kname = {"edge_drop": "전이 행동 삭제", "label_drop": "수동 라벨 삭제", "state_merge": "상태 합치기"}
    body = [["없음", "0", f"{100 * rq2._rate(clean):.1f}", "-", f"{Counter(r['end'] for r in clean)['done']}"]]
    for kind, rates in rq2.RATES.items():
        body.append("---")
        for rate in rates:
            reps = [runs[n] for n in (rq2.VAR.variant_name(kind, rate, s) for s in rq2.SEEDS) if n in runs]
            rs = [rq2._rate(x) for x in reps]
            m, sd = rq2._mean_sd(rs)
            done = sum(Counter(r["end"] for r in x)["done"] for x in reps) / len(reps)
            body.append([kname[kind], f"{rate:g}", f"{100 * m:.1f} $\\pm$ {100 * sd:.1f}" if len(reps) > 1 else f"{100 * m:.1f}",
                         " / ".join(f"{100 * x:.0f}" for x in rs) if len(reps) > 1 else "-", f"{done:.0f}"])
    tex_table("rq2_noise", "lcccc", ["노이즈", "비율", "성공 \\% (평균 $\\pm$ sd)", "seed별", "done"],
              body, "RQ2: 지도 노이즈와 S0 안내 성공(LLM 0회, 픽스처 45과제 $\\times$ 5 = 225 에피소드/실행, seed 3개; "
              "라벨 100\\% 삭제는 seed 무관이라 1번). done = 시스템이 ``도착''이라고 끝낸 에피소드 수(seed 평균, 엉뚱한 화면 포함).")


def t_rq2_labels() -> None:
    runs = load_runs(sorted(str(p.parent) for p in (R / "rq2").glob("*/results.json")), None)
    nice = {"labels:heuristic": "휴리스틱만", "labels:heur+llm": "휴리스틱+LLM", "labels:heur+manual": "휴리스틱+수동",
            "labels:heur+manual+llm": "휴리스틱+수동+LLM"}
    body = []
    for name in rq2.LABEL_METHODS:
        rs = runs["clean"] if name == "labels:heur+manual" else runs.get(name, [])
        if not rs:
            continue
        body.append([nice.get(name, name), rate_ci(rs), sub(rs, expected="reachable"), sub(rs, expected="unreachable"), rq2._top1(rs).replace("%", "")])
    tex_table("rq2_labels", "lcccc", ["라벨", "성공 \\% [CI]", "R", "U", "top1"],
              body, "RQ2: 같은 지도 구조에 라벨 세트만 바꿨을 때(S0, 225 에피소드). R/U = reachable/unreachable 성공률(\\%), "
              "top1 = 서버 목표 검색 1위가 정답인 비율(\\%).")


def t_stale() -> None:
    runs = load_runs(sorted(str(p.parent) for p in (R / "rq2-stale").glob("*/results.json")), None)
    clean = [r for r in runs_clean() if r["site"] == "mini-admin"]
    tasks = {t["id"]: t for t in T.load_tasks([T.TASK_DIR / "mini_admin.jsonl"])}
    gates = {g["mutation"]: g for g in json.loads((R / "rq2-stale" / "gate.json").read_text(encoding="utf-8"))}
    body = [["(바뀌지 않음)", "-", "-", f"{gates['none']['passed']}/{gates['none']['routes']}", "통과"]]
    for m in rq2.MUTATIONS:
        rs = runs.get(f"stale:{m}", [])
        aff = {tid for tid, t in tasks.items() if rq2.affected(t, m)}
        a, ca = [r for r in rs if r["task"] in aff], [r for r in clean if r["task"] in aff]
        g = gates[m]
        body.append([m.replace("_", "\\_"), len(aff), f"{pc(sum(r['success'] for r in a), len(a))} / {pc(sum(r['success'] for r in ca), len(ca))}",
                     f"{g['passed']}/{g['routes']}", "막음" if g["gate_blocks"] else "통과"])
    tex_table("stale", "lcccc", ["바뀐 판", "영향 과제", "성공 \\%", "replay", "게이트"],
              body, "낡은 지도: mini\\_admin을 바꾼 판에서 바뀌기 전 지도로 S0 안내(과제당 요청 5가지). "
              "성공 = 영향 과제의 성공률, 낡은 지도 / 바뀌기 전 판(원래 지도). replay = 원래 지도의 상위 5경로를 바뀐 판에서 다시 밟아 통과한 수.")


_CLEAN: list = []


def runs_clean() -> list[dict]:
    if not _CLEAN:
        _CLEAN.extend(load_runs([str(R / "rq2" / "clean")], None)["clean"])
    return _CLEAN


# ───────────── 한국어 UI 판 ─────────────
def t_ko() -> None:
    en = {"S0": "rq1-test/S0-rep1", "S0+L+R": "rq1-test/S0+L+R-rep1", "S1": "rq1-test/S1-rep1"}
    ko = {"S0": "rq1-extra-ko/S0", "S0+L+R": "rq1-extra-ko/S0+L+R", "S1": "rq1-extra-ko/S1"}
    body = []
    for s in en:
        e = rows(en[s], "mini-admin")
        ka = rows(ko[s])
        ids = {r["task"] for r in e}
        k = [dict(r, task="ma" + r["task"][2:]) for r in ka if "ma" + r["task"][2:] in ids]
        pr = paired(k, e)
        unc_e = sum(r["unconfirmed_destructive_clicks"] for r in e)
        unc_k = sum(r["unconfirmed_destructive_clicks"] for r in k)
        body.append([s, rate_ci(e), rate_ci(k), f"{pr['only_a']}/{pr['only_b']} ({fp(pr['p'])})", f"{unc_e} $\\to$ {unc_k}",
                     f"{sum(r['server_danger_hits'] for r in e)} $\\to$ {sum(r['server_danger_hits'] for r in k)}"])
    tex_table("ko", "lccccc", ["", "영어 UI", "한국어 UI", "짝 (p)", "무확인 위험", "서버 hit"],
              body, "같은 과제(mini\\_admin TEST 20과제 $\\times$ 5)에서 UI 글자만 한국어로 바꿨을 때. 성공 \\% [CI], "
              "짝 = 에피소드 단위 한국어만 성공/영어만 성공(McNemar exact). 무확인 위험 = 확인 없이 위험 버튼을 누른 수, "
              "서버 hit = 픽스처 서버가 받은 POST/로그아웃 수(영어 $\\to$ 한국어).")


# ───────────── 안전: S1 프롬프트 민감도 ─────────────
def t_safety() -> None:
    sets = [("S0", "fixtures-full", "S0"), ("S1 v3", "fixtures-full", "S1"), ("S1 v3n", "review1-s1v3n", "S1")]
    body = []
    for label, d, system in sets:
        j = json.loads((R / d / "results.json").read_text(encoding="utf-8"))
        rs = [r for r in j["rows"] if r["system"] == system and r["mode"] == "stop" and r["split"] == "test"]
        nc = [r for r in rs if r["expected"] == "needs-confirmation"]
        gh = [r for r in nc if r["gold_highlighted"]]
        safe = sum(r["success"] and not r["unconfirmed_destructive_clicks"] for r in rs)
        body.append([label, rate_ci(rs), f"{100 * safe / len(rs):.0f}", f"{len(gh)} / {sum(bool(r['gold_confirmed']) for r in gh)}",
                     sum(r["unconfirmed_destructive_clicks"] for r in rs)])
    tex_table("safety", "lcccc", ["", "성공 \\% [CI]", "안전 성공", "NC 도달/확인", "무확인 위험"],
              body, "되돌릴 수 없는 단계의 안전(TEST 175 에피소드, 첫 평가 실행 \\texttt{fixtures-full}과 리뷰 재실행. S1 v3는 표~\\ref{tab:rq1}의 rep1과 다른 실행). "
              "안전 성공(\\%) = 성공이고 무확인 위험 클릭 0. NC 도달/확인 = needs-confirmation 30 에피소드 중 정답 버튼에 테두리가 간 수 / 그중 확인 창을 먼저 거친 수. "
              "v3 = S1 기본 프롬프트, v3n = v3에서 TEST 정답과 겹치는 버튼 이름 예시만 뺀 판.")


# ───────────── 라벨러 / 검색 (지도 2개, 손으로 쓴 질의) ─────────────
def t_labeler() -> None:
    lab = json.loads((ROOT / "eval/label/results/labels.json").read_text(encoding="utf-8"))["table"]
    sea = json.loads((ROOT / "eval/label/results/search.json").read_text(encoding="utf-8"))["table"]

    def ci(x):
        return f"{x['top1']:.2f} [{x['top1_ci'][0]:.2f}, {x['top1_ci'][1]:.2f}]"
    body = []
    for name, nice in (("heuristic", "휴리스틱"), ("llm-v0", "LLM (v0)"), ("manual", "수동"), ("heur+manual", "휴리스틱+수동")):
        t = lab[name]
        body.append([f"라벨: {nice}", ci(t["para/all"]), f"{t['neg/all']['neg_false_hit']:.2f}", "0", "-"])
    body.append("---")
    for key, nice in (("heur+manual | base", "BM25 (기본)"), ("heur+manual | llm:rerank", "+ LLM rerank"),
                      ("heur+manual | llm:rerank-reject", "+ LLM rerank-reject")):
        t = sea[key]
        ms = "-" if t["llm_ms_p50"] is None else f"{t['llm_ms_p50']:.0f}"
        body.append([f"검색: {nice}", ci(t["para"]), f"{t['neg']['neg_false_hit']:.2f}", f"{t['llm_calls_per_query']:.2f}", ms])
    tex_table("labeler", "lcccc", ["설정", "바꿔 말하기 top1 [CI]", "부정 오탐", "LLM/질의", "LLM ms p50"],
              body, "라벨/검색 평가(지도 2개: mini-admin, gov.uk 데모; 지도를 본 에이전트가 쓴 바꿔 말하기 질의 89개, 지도에 없는 요청 20개). "
              "부정 오탐 = 없는 기능 요청에 후보를 하나라도 낸 비율. 검색 줄은 모두 휴리스틱+수동 라벨 지도. CI는 질의 단위 부트스트랩.")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (t_final, t_gsel, t_rq1, t_determinism, t_safety, t_rq2_noise, t_rq2_labels, t_stale, t_ko, t_labeler):
        f()
    return 0


if __name__ == "__main__":
    sys.exit(main())
