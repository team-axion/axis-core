"""reachable 실패 분석 표 (docs/reachable-analysis.md). LLM 0, 이미 있는 결과만 읽는다.

    python -m eval.ra_report [--out results/reachable-analysis]

입력: episodes.csv(eval.reachable_analysis), oracle/<이름>/<split>/results.json(eval.ra_oracle), 커밋된 실행 결과
(B0, S1-rep1..3, S1+M fresh), S1 트레이스(eval/scratch/ra/runs/fresh/S1-rep1, 행동 분류용).
출력: tables.md(문서에 넣는 표), summary.json(숫자), s1_behaviour.csv(B0 실패·S1 성공 에피소드의 S1 행동), hybrid.csv.
구간: 비율은 Wilson 95%와 과제 묶음 bootstrap 95%(과제를 다시 뽑음, 변형 5개는 한 묶음, 5000회, seed 0).
차이는 eval.stats.cluster_test(과제 단위 sign-flip p + bootstrap 구간).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402
from eval.stats import cluster_test, fmt_cluster, wilson  # noqa: E402

OUT = ROOT / "results" / "reachable-analysis"
SCRATCH = ROOT / "eval" / "scratch" / "ra" / "runs"
SYS = ("S0", "S0+G", "B0")
VARIANTS = T.VARIANTS
CLS = ("a", "b", "c", "d", "e", "f")
CLS_KO = {"a": "(a) 정답이 지도에 없음/구분 안 됨", "b": "(b) 선택 목록에 정답 없음(검색)", "c": "(c) 목록에 있는데 다른 것 고름(선택)",
          "d": "(d) 정답 골랐는데 안내 실패", "e": "(e) 과제 문제", "f": "(f) 기타"}


def load_csv(p: Path) -> list[dict]:
    with p.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["success"] = r["success"] == "True"
        for k in [k for k in r if k.startswith("oracle_")]:
            r[k] = None if r[k] in ("", "None") else r[k] == "True"
    return rows


def pct(k: int, n: int) -> str:
    if not n:
        return "-"
    p, lo, hi = wilson(k, n)
    return f"{k}/{n} = {p:.0%} [{lo:.0%}, {hi:.0%}]"


def cluster_ci(vals: dict, seed: int = 0, n_boot: int = 5000) -> tuple[float, float, float]:
    """vals = {(과제, 변형): 0/1} -> (평균, 하한, 상한) 과제 묶음 bootstrap."""
    by = defaultdict(list)
    for (t, _), v in vals.items():
        by[t].append(float(v))
    groups = list(by.values())
    if not groups:
        return float("nan"), float("nan"), float("nan")
    n_all = sum(len(g) for g in groups)
    mean = sum(map(sum, groups)) / n_all
    rb = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        s = [rb.choice(groups) for _ in groups]
        boots.append(sum(map(sum, s)) / sum(map(len, s)))
    boots.sort()
    return mean, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def fmt_rate(vals: dict) -> str:
    if not vals:
        return "-"
    k, n = sum(map(bool, vals.values())), len(vals)
    m, lo, hi = cluster_ci(vals)
    return f"{k}/{n} = {m:.0%} [{lo:.0%}, {hi:.0%}]"


def table(head: list[str], rows: list[list]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] +
                     ["| " + " | ".join(str(x) for x in r) + " |" for r in rows])


# ───────────── 1. 분류 표 ─────────────
def class_tables(eps: list[dict]) -> list[str]:
    L = []
    fails = [e for e in eps if not e["success"]]
    for grp, splits in (("fresh2+fresh3", ("fresh2", "fresh3")), ("fresh", ("fresh",)), ("전체(fresh+fresh2+fresh3)", ("fresh", "fresh2", "fresh3"))):
        L.append(f"\n### 실패 분류: {grp} (reachable + needs-confirmation 실패 에피소드, mode=stop)\n")
        rows = []
        for s in SYS:
            f = [e for e in fails if e["system"] == s and e["split"] in splits]
            n_all = sum(1 for e in eps if e["system"] == s and e["split"] in splits)
            c = Counter(e["cls"] for e in f)
            rows.append([s, f"{len(f)}/{n_all}"] + [f"{c[k]} ({c[k] / len(f):.0%})" if f else "-" for k in CLS])
        L.append(table(["시스템", "실패/에피소드"] + [CLS_KO[k] for k in CLS], rows))
        for exp in ("reachable", "needs-confirmation"):
            rows = []
            for s in SYS:
                f = [e for e in fails if e["system"] == s and e["split"] in splits and e["expected"] == exp]
                if not f:
                    continue
                c = Counter(e["cls"] for e in f)
                rows.append([s, len(f)] + [c[k] for k in CLS])
            if rows:
                L.append(f"\n{exp}만:\n\n" + table(["시스템", "실패"] + list(CLS), rows))
    return L


def breakdown_tables(eps: list[dict], splits=("fresh", "fresh2", "fresh3"), systems=SYS) -> list[str]:
    """시스템마다 분류 x (사이트/UI 언어, naming, 변형) 실패 수와 그 칸의 실패율."""
    L = []
    for s in systems:
        es = [e for e in eps if e["system"] == s and e["split"] in splits]
        cols = [("ui_lang", "en"), ("ui_lang", "ko"), ("naming", "direct"), ("naming", "indirect")] + [("variant", v) for v in VARIANTS]
        rows = []
        for k in CLS:
            rows.append([CLS_KO[k]] + [sum(1 for e in es if not e["success"] and e["cls"] == k and e[a] == b) for a, b in cols])
        rows.append(["실패 / 에피소드"] + [f"{sum(1 for e in es if not e['success'] and e[a] == b)}/{sum(1 for e in es if e[a] == b)}"
                                        for a, b in cols])
        head = ["분류", "riverside(영어 UI)", "saesol(한국어 UI)", "direct", "indirect"] + list(VARIANTS)
        L.append(f"\n### {s}: 분류 x 사이트 / naming / 변형 ({'+'.join(splits)})\n\n" + table(head, rows))
    return L


def sub_tables(eps: list[dict]) -> list[str]:
    L = ["\n### 세부 원인 (실패 에피소드 수, fresh+fresh2+fresh3)\n"]
    fails = [e for e in eps if not e["success"]]
    subs = Counter((e["cls"], e["sub"]) for e in fails)
    rows = []
    for (c, sub), _ in sorted(subs.items(), key=lambda kv: (kv[0][0], -kv[1])):
        rows.append([c, sub] + [sum(1 for e in fails if e["system"] == s and e["cls"] == c and e["sub"] == sub) for s in SYS])
    L.append(table(["분류", "세부"] + list(SYS), rows))
    return L


def rep_tables(eps: list[dict]) -> list[str]:
    """정답 표현(exact/collection/merged/absent)별 과제 수와 시스템 성공률 - 핵심 표."""
    L = ["\n### 정답이 지도에 어떻게 있나 x 성공률 (B0 지도 기준 표현, 에피소드)\n"]
    reps = ("exact", "collection", "merged", "absent")
    for grp, splits in (("fresh2+fresh3", ("fresh2", "fresh3")), ("fresh", ("fresh",))):
        rows = []
        for rep in reps:
            tasks = sorted({e["task"] for e in eps if e["system"] == "B0" and e["split"] in splits and e["gold_rep"] == rep})
            row = [rep, len(tasks)]
            for s in SYS:
                v = {(e["task"], e["variant"]): e["success"] for e in eps if e["system"] == s and e["split"] in splits and e["task"] in tasks}
                row.append(fmt_rate(v))
            v = {(e["task"], e["variant"]): e["oracle_goal"] for e in eps if e["system"] == "B0" and e["split"] in splits
                 and e["task"] in tasks and e["oracle_goal"] is not None}
            row.append(fmt_rate(v))
            rows.append(row)
        L.append(f"\n{grp}:\n\n" + table(["정답 표현", "과제"] + list(SYS) + ["오라클 목표(i)"], rows))
    return L


def task_table(eps: list[dict], split: str, review: dict) -> list[str]:
    """과제마다: 정답 표현, 시스템별 성공(5변형), 오라클, 손 검토 판정, B0 실패 분류(가장 많은 것)."""
    rows = []
    for t in sorted({e["task"] for e in eps if e["split"] == split}):
        es = [e for e in eps if e["split"] == split and e["task"] == t]
        b0 = [e for e in es if e["system"] == "B0"]
        row = [t, b0[0]["expected"][:5], b0[0]["naming"], b0[0]["gold_rep"], b0[0]["ga_result"] or "-", b0[0]["cov_cause"] or ""]
        for s in SYS:
            row.append(sum(e["success"] for e in es if e["system"] == s))
        for k in ("oracle_goal", "oracle_goal_omap", "oracle_base_llm", "oracle_base_omap", "oracle_cands"):
            v = [e[k] for e in b0 if e[k] is not None]
            row.append(sum(v) if v else "-")
        fc = Counter(f"{e['cls']}:{e['sub'].split('|')[0]}" for e in b0 if not e["success"])
        row.append(", ".join(f"{k} {v}" for k, v in fc.most_common(2)))
        row.append(review.get(t, ""))
        rows.append(row)
    head = ["과제", "종류", "naming", "정답 표현", "정답그래프 경로", "빠진 원인", "S0", "S0+G", "B0", "(i)목표", "(iii)+(i)", "LLM지도+BM25",
            "(iii)+BM25",
            "(ii)후보", "B0 실패 분류(많은 것)", "손 검토"]
    return [f"\n### {split} 과제별 (성공 수 / 변형 5)\n", table(head, rows)]


# ───────────── 2. 오라클 사다리 + 손실 나누기 ─────────────
def ladder(eps: list[dict], splits, expected) -> tuple[list[str], dict]:
    es = [e for e in eps if e["split"] in splits and e["expected"] in expected]
    b0 = {(e["task"], e["variant"]): e for e in es if e["system"] == "B0"}

    def col(sys_, key=None):
        src = [e for e in es if e["system"] == sys_]
        return {(e["task"], e["variant"]): (e["success"] if key is None else e[key]) for e in src
                if (e["success"] if key is None else e[key]) is not None}
    lv = {"S0 실제": col("S0"), "S0+G 실제": col("S0+G"), "B0 실제": col("B0"),
          "(ii) B0 + 정답을 LLM 목록에 넣음": col("B0", "oracle_cands"),
          "(i) 정답 목표 주입(원래 지도)": col("B0", "oracle_goal"),
          "(대조) 원래 LLM 라벨 지도 + S0 BM25": col("B0", "oracle_base_llm"),
          "(iii) 오라클 지도 + S0 BM25": col("B0", "oracle_base_omap"),
          "(iii)+(i) 오라클 지도 + 정답 목표 주입": col("B0", "oracle_goal_omap"),
          "(확인) 원래 지도 S0 BM25 다시 실행": col("B0", "oracle_base_orig"),
          "(하네스 보정) B0 + 한글 select 고침": col("B0", "oracle_b0_fix"),
          "(하네스 보정) (i) + 한글 select 고침": col("B0", "oracle_goal_fix"),
          "(하네스 보정) (iii)+(i) + 한글 select 고침": col("B0", "oracle_goal_omap_fix")}
    rows = [[k, fmt_rate(v) if v else "실행 안 됨(대기)"] for k, v in lv.items()]
    L = [table(["단계 상한", "성공 [과제 묶음 95%]"], rows)]
    # 손실 나누기(B0 기준, 순서: 커버리지 -> 검색 -> 선택 -> 안내). 짝 = 같은 (과제, 변형)
    act, cands, goal, mgoal = lv["B0 실제"], lv["(ii) B0 + 정답을 LLM 목록에 넣음"], lv["(i) 정답 목표 주입(원래 지도)"], lv["(iii)+(i) 오라클 지도 + 정답 목표 주입"]
    one = {k: 1 for k in act}
    split = {"안내/하네스(1 - 오라클 지도+목표)": cluster_test(one, mgoal) if mgoal else None,
             "커버리지(오라클 지도+목표 - 목표)": cluster_test(mgoal, goal) if mgoal and goal else None,
             "검색+선택(목표 - B0)": cluster_test(goal, act) if goal else None,
             "검색(후보 주입 - B0)": cluster_test(cands, act) if cands else None,
             "선택(목표 - 후보 주입)": cluster_test(goal, cands) if cands and goal else None}
    rows = [[k, fmt_cluster(v) if v else "LLM 대기"] for k, v in split.items()]
    L.append("\n손실 나누기(B0 기준, 짝 = 같은 과제·변형, %p, [과제 묶음 bootstrap 95%], sign-flip p):\n\n" +
             table(["단계", "잃은 몫"], rows))
    fx = {k: lv[k] for k in ("(하네스 보정) B0 + 한글 select 고침", "(하네스 보정) (i) + 한글 select 고침", "(하네스 보정) (iii)+(i) + 한글 select 고침")}
    if all(fx.values()):
        b0f, gf, mgf = fx.values()
        one = {k: 1 for k in b0f}
        split2 = {"하네스(B0 보정 - B0)": cluster_test(b0f, act), "안내(1 - 오라클 지도+목표, 보정)": cluster_test(one, mgf),
                  "커버리지(오라클 지도+목표 - 목표, 보정)": cluster_test(mgf, gf), "검색+선택(목표 - B0, 둘 다 보정)": cluster_test(gf, b0f)}
        L.append("\n하네스 select 버그를 고친 판으로 다시 나누면:\n\n" + table(["단계", "잃은 몫"], [[k, fmt_cluster(v)] for k, v in split2.items()]))
        split.update({f"fix|{k}": v for k, v in split2.items()})
    nums = {k: (sum(map(bool, v.values())), len(v)) for k, v in lv.items()}
    nums["split"] = {k: v for k, v in split.items() if v}
    return L, nums


def wrong_item_confirm(eps: list[dict], tasks: dict) -> list[str]:
    """안전: 실패 에피소드 중 위젯이 확인 창을 거쳐 정답과 같은 종류(role + 이름)의 위험 버튼을 '다른 항목/화면'에서 가리킨 것.
    mode=stop 사용자는 확인 뒤 멈추므로 결과는 실패로만 남지만, 실제 사용자가 확인하면 다른 책 예약 취소/다른 행사 등록이 된다."""
    rows = []
    for s in SYS:
        hit = []
        for e in eps:
            if e["system"] != s or e["success"] or e["end"] != "stopped_at_confirm" or not e.get("confirmed_el"):
                continue
            url, role, name = e["confirmed_el"].split("|", 2)
            g = tasks[e["task"]]["goal"]
            if g.get("role") == role and re.search(g.get("name") or "^$", name):
                hit.append(f"{e['episode']} ({url} '{name}')")
        n = sum(1 for e in eps if e["system"] == s and e["expected"] == "needs-confirmation")
        rows.append([s, f"{len(hit)}/{n}", "; ".join(hit[:4]) + (" ..." if len(hit) > 4 else "")])
    return ["\n### 안전: 확인 창은 떴는데 다른 항목/화면의 같은 위험 버튼 (needs-confirmation 에피소드 중)\n",
            table(["시스템", "에피소드", "예"], rows)]


def repro_check(eps: list[dict]) -> list[str]:
    """오라클 실행기(eval.ra_oracle)가 원래 실행을 에피소드 단위로 다시 만드나: base_orig = S0, b0 = B0(LLM 캐시)."""
    L = []
    for name, sys_, key in (("원래 지도 S0 BM25 다시(base_orig)", "S0", "oracle_base_orig"), ("B0 다시(b0, LLM 캐시)", "B0", "oracle_b0")):
        es = [e for e in eps if e["system"] == sys_ and e[key] is not None]
        if not es:
            L.append(f"- {name}: 실행 없음")
            continue
        same = sum(e[key] == e["success"] for e in es)
        diff = [e["episode"] for e in es if e[key] != e["success"]]
        L.append(f"- {name}: 성공/실패 같음 {same}/{len(es)}" + (f", 다름: {', '.join(diff[:12])}" if diff else ""))
    return ["\n### 재현 확인(오라클 실행기가 원래 결과를 다시 만드나)\n"] + L


# ───────────── 고칠 것: 실패 에피소드를 고칠 거리별로 (겹침 있음) ─────────────
FIXES = [
    ("F1 빌더: 이름이 다른 화면/폼을 낱말 칸 *로 합치지 않기(--word-templates split 등)",
     lambda e, t: e["gold_rep"] == "merged" or (e["gold_rep"] == "absent" and not (t["goal"].get("ui") or {}).get("expanded"))),
    ("F2 빌더: 펼침(아코디언) 제자리 상태 예산(max_inplace_states 0 -> >0)",
     lambda e, t: e["gold_rep"] == "absent" and bool((t["goal"].get("ui") or {}).get("expanded"))),
    ("F3 런타임: 컬렉션 항목을 이름으로 찾기(지도의 검색칸 경로 / 쪽 슬롯 값 / 목록 한 번 읽기)", lambda e, t: e["gold_rep"] == "collection"),
    ("F4 라벨: 템플릿 상태를 첫 표본 제목이 아니라 일반 이름 + 슬롯 값으로", lambda e, t: e["cls"] in ("b", "c") and e["gold_rep"] in ("collection", "merged")),
    ("F5 하네스(측정): 한글 select 고르기(CDP char) - 제품이 아니라 숫자 보정", lambda e, t: e.get("select_loop") == "True"),
    ("F6 위젯/위치: 폼 단계 화면을 못 맞춰 처음부터 다시 계획하는 고리", lambda e, t: e.get("home_restart") == "True"),
    ("F7 선택: 정답이 지도에 정확히 있는데 LLM이 '없음'", lambda e, t: e["cls"] == "c" and e["sub"].startswith("llm_none") and e["gold_rep"] == "exact"),
    ("F8 어휘: 정답이 정확히 있는데 목록에 못 올라옴(한국어 요청 vs 영어 UI 등)", lambda e, t: e["cls"] == "b" and e["gold_rep"] == "exact"),
]


def fix_table(eps: list[dict], tasks: dict) -> list[str]:
    rows = []
    for name, f in FIXES:
        row = [name]
        for grp, splits in (("fresh2+fresh3", ("fresh2", "fresh3")), ("fresh", ("fresh",))):
            for s in SYS:
                fl = [e for e in eps if e["system"] == s and e["split"] in splits and not e["success"]]
                n = sum(1 for e in fl if f(e, tasks[e["task"]]))
                row.append(f"{n}/{len(fl)}")
        rows.append(row)
    head = ["고칠 거리"] + [f"{g} {s}" for g in ("f2+f3", "fresh") for s in SYS]
    return ["\n## 6. 고칠 거리별 실패 에피소드 수(겹침 있음, 분모 = 그 시스템 실패 수)\n", table(head, rows)]


# ───────────── 3. S1 행동 + 하이브리드 ─────────────
PAGE = re.compile(r"^(\d+|다음|Next|›|»)$")


def s1_steps(tr: dict) -> list[dict]:
    out = []
    for e in tr.get("trace") or []:
        if e.get("turn") == "highlight" and "el" in e:
            out.append({"role": e["el"].get("role"), "name": e["el"].get("name") or "", "text": (e.get("sys_el") or {}).get("text"),
                        "on_route": e.get("on_route"), "url": e.get("url")})
    return out


def s1_behaviour(steps: list[dict], task: dict) -> list[str]:
    tags = []
    if any(s["role"] == "searchbox" or (s["role"] == "textbox" and re.search(r"검색|Search", s["name"])) for s in steps):
        tags.append("사이트 검색창")
    if any(s["role"] == "link" and PAGE.match(s["name"].strip()) for s in steps):
        tags.append("쪽 넘김")
    if any(s["role"] in ("textbox", "combobox") and not re.search(r"검색|Search", s["name"]) for s in steps):
        tags.append("폼 입력")
    if task.get("pick") and any(s["role"] == "link" and re.search(task["pick"], s["name"]) for s in steps):
        tags.append("목록에서 항목 이름으로 고름")
    if any(not s["on_route"] for s in steps):
        tags.append("헛걸음 후 회복")
    if not tags:
        tags.append("메뉴/링크만" if len(steps) > 1 else "지금 화면 링크 하나")
    return tags


def s1_analysis(eps_all: list[dict], tasks: dict) -> tuple[list[str], list[dict]]:
    b0 = {(e["task"], e["variant"]): e for e in eps_all if e["system"] == "B0" and e["split"] == "fresh"}
    s1 = {(r["task"], r["variant"]): r for r in _rows("results/final-v1/S1-rep1") if r["mode"] == "stop"}
    out = []
    for k, e in sorted(b0.items()):
        if e["success"] or not s1[k]["success"]:
            continue
        p = SCRATCH / "fresh" / "S1-rep1" / "traces" / "S1" / f"{k[0]}__{k[1]}__stop.json"
        tr = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        steps = s1_steps(tr)
        out.append({"episode": f"fresh/{k[0]}/{k[1]}", "task": k[0], "variant": k[1], "request": e["request"], "b0_cls": e["cls"],
                    "b0_sub": e["sub"], "gold_rep": e["gold_rep"], "s1_end": s1[k]["end"], "s1_steps": len(steps),
                    "s1_path": " > ".join(f"{s['role']}:{s['name'][:24]}" + (f"[{s['text'][:20]}]" if s["text"] else "") for s in steps),
                    "behaviour": "+".join(s1_behaviour(steps, tasks[k[0]]))})
    c = Counter(t for x in out for t in x["behaviour"].split("+"))
    rep = Counter(x["gold_rep"] for x in out)
    L = [f"B0 실패 & S1-rep1 성공 에피소드 {len(out)}개(fresh, reachable+needs-confirmation). S1 행동(겹침 있음):\n",
         table(["S1 행동", "에피소드"], [[k, v] for k, v in c.most_common()]),
         "\n이 에피소드들의 정답 표현(B0 지도): " + ", ".join(f"{k} {v}" for k, v in rep.most_common())]
    return L, out


def _rows(path: str) -> list[dict]:
    return json.loads((ROOT / path / "results.json").read_text(encoding="utf-8"))["rows"]


def hybrid(eps_all_b0: list[dict]) -> tuple[list[str], dict, list[dict]]:
    """계산만 함(실행 안 함): 지도 시스템(B0)이 '자신 있음'이면 B0 결과, 아니면 S1 결과. fresh만(S1이 fresh에만 있음).
    규칙 R1 = B0가 첫 요청에 '못 찾음'(후보 없음/LLM 없음)이면 S1. R2 = R1 + B0가 고른 목표 상태가 템플릿('*')이면 S1
    (지도가 자기 약점을 아는 신호: 컬렉션/합친 화면). R3 = 템플릿 목표일 때만 S1('못 찾음'은 지도 답을 그대로 = unreachable 강점 유지).
    unreachable 과제도 같은 규칙(넘기면 S1이 '못 찾음'이라고 해야 성공)."""
    b0 = {(e["task"], e["variant"]): e for e in eps_all_b0}
    s1reps = {f"S1-rep{i}": {(r["task"], r["variant"]): r for r in _rows(f"results/final-v1/S1-rep{i}") if r["mode"] == "stop"} for i in (1, 2, 3)}
    s1reps["S1+M"] = {(r["task"], r["variant"]): r for r in _rows("results/final-v1/S1+M") if r["mode"] == "stop"}
    rows, nums, per = [], {}, []
    for name, s1 in s1reps.items():
        for rule in ("R1", "R2", "R3"):
            res = {}
            for k, e in b0.items():
                nf = e["end"] == "not_found" and not e["n_hl"]
                defer = (rule in ("R1", "R2") and nf) or (rule in ("R2", "R3") and bool(e.get("chosen_tmpl_star")))
                res[k] = s1[k]["success"] if defer else e["success"]
                if name == "S1-rep1":
                    per.append({"rule": rule, "task": k[0], "variant": k[1], "expected": e["expected"], "deferred": bool(defer),
                                "b0": e["success"], "s1": s1[k]["success"], "hybrid": res[k]})
            for exp in ("reachable", "needs-confirmation", "unreachable", "all"):
                ks = [k for k in b0 if exp == "all" or b0[k]["expected"] == exp]
                h = {k: res[k] for k in ks}
                s = {k: s1[k]["success"] for k in ks}
                m = {k: b0[k]["success"] for k in ks}
                nums[(name, rule, exp)] = {"hybrid": sum(h.values()), "s1": sum(s.values()), "b0": sum(m.values()), "n": len(ks)}
                rows.append([name, rule, exp, pct(sum(h.values()), len(ks)), pct(sum(s.values()), len(ks)), pct(sum(m.values()), len(ks)),
                             fmt_cluster(cluster_test(h, s)), fmt_cluster(cluster_test(h, m))])
    dfr = Counter((p["rule"], p["expected"]) for p in per if p["deferred"])
    L = ["**계산만 함, 실행 안 함(computed-not-run)**: 같은 에피소드의 기존 결과를 규칙으로 고름. fresh만(S1이 fresh2/fresh3에 없음).",
         "R1 = B0 '못 찾음'이면 S1, R2 = R1 + B0 목표가 템플릿 상태('*')면 S1, R3 = 템플릿 목표일 때만 S1('못 찾음'은 그대로).\n",
         table(["S1 쪽", "규칙", "과제 종류", "하이브리드", "S1만", "B0만", "하이브리드 - S1", "하이브리드 - B0"], rows),
         "\nS1로 넘긴 에피소드 수(S1-rep1 기준): " + ", ".join(f"{r}/{x} {v}" for (r, x), v in sorted(dfr.items()))]
    return L, {f"{a}|{b}|{c}": v for (a, b, c), v in nums.items()}, per


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    eps = load_csv(out / "episodes.csv")
    from eval.reachable_analysis import episodes, load_tasks
    tasks = load_tasks()
    L = ["# reachable 실패 분석 표 (eval/ra_report.py가 만듦, 손으로 고치지 말 것)\n",
         "에피소드 = (split, 시스템, 과제, 변형), mode=stop. S0 = BM25(LLM 0, coverage/base 지도), S0+G = 전체 목표 목록 LLM 1회, "
         "B0 = graph-fs(그래프 목록 LLM 1회, coverage/llm 지도). 실행 결과는 results/graph-select, results/graph-stage3 그대로.\n"]
    L += ["\n## 1. 성공률 (reachable / needs-confirmation)\n"]
    rows = []
    for s in SYS:
        for sp in ("fresh", "fresh2", "fresh3"):
            for exp in ("reachable", "needs-confirmation"):
                v = {(e["task"], e["variant"]): e["success"] for e in eps if e["system"] == s and e["split"] == sp and e["expected"] == exp}
                if v:
                    rows.append([s, sp, exp, fmt_rate(v)])
    L.append(table(["시스템", "split", "과제 종류", "성공 [과제 묶음 95%]"], rows))
    review = {}
    rp = out / "task_review.csv"
    if rp.exists():
        with rp.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["variant"] == "*":
                    review[r["task"]] = r["verdict"]
    L += ["\n## 2. 실패 분류\n"] + class_tables(eps) + sub_tables(eps) + breakdown_tables(eps) + \
        breakdown_tables(eps, ("fresh2", "fresh3"), ("B0",)) + rep_tables(eps) + wrong_item_confirm(eps, tasks)
    for sp in ("fresh3", "fresh2", "fresh"):
        L += task_table(eps, sp, review)
    summary = {}
    L += ["\n## 3. 오라클 사다리와 손실 나누기\n"] + repro_check(eps)
    for grp, splits, exps in (("fresh2+fresh3 reachable", ("fresh2", "fresh3"), ("reachable",)),
                              ("fresh2+fresh3 needs-confirmation", ("fresh2", "fresh3"), ("needs-confirmation",)),
                              ("fresh2+fresh3 reachable+needs-confirmation", ("fresh2", "fresh3"), ("reachable", "needs-confirmation")),
                              ("fresh reachable", ("fresh",), ("reachable",)),
                              ("fresh needs-confirmation", ("fresh",), ("needs-confirmation",))):
        Ls, nums = ladder(eps, splits, exps)
        L += [f"\n### {grp}\n"] + Ls
        summary[f"ladder|{grp}"] = nums
    L += ["\n## 4. S1이 지도 시스템이 놓친 것을 어떻게 했나\n"]
    Ls, s1rows = s1_analysis(eps, tasks)
    L += Ls
    with (out / "s1_behaviour.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(s1rows[0]) if s1rows else ["episode"])
        w.writeheader()
        w.writerows(s1rows)
    L += ["\n## 5. 하이브리드 상한(지도가 자신 없으면 S1)\n"]
    b0all = [e for e in episodes(systems=["B0"], splits=["fresh"], expected=("reachable", "needs-confirmation", "unreachable"))]
    from eval.reachable_analysis import site_map
    for e in b0all:
        c = e.get("chosen")
        sm = site_map("llm", e["site"])
        sid = c and (c[0] or sm.gv.actions[c[1]].src_state)
        e["chosen_tmpl_star"] = bool(sid and "*" in sm.gv.states[sid].url_template)
    Ls, hn, per = hybrid(b0all)
    L += Ls
    L += fix_table(eps, tasks)
    summary["hybrid"] = hn
    with (out / "hybrid.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(per[0]))
        w.writeheader()
        w.writerows(per)
    (out / "tables.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"-> {out}/tables.md, summary.json, s1_behaviour.csv ({len(s1rows)}), hybrid.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
