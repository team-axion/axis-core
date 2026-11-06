"""위젯 v2 전/후 표: 같은 에피소드(과제 x 변형 x 모드)끼리 맞춰 비교한다 (docs/widget-v2.md §5).

지표 (S0만, 에피소드 행 + traces에서)
- 성공, 짝 비교(좋아짐/나빠짐, McNemar 정확 검정): 첫 실행이 기준
- 가려진 테두리(hidden_rings: 테두리 가운데 맨 위 요소가 테두리 대상이 아님, 옛 실행은 trace에서 다시 셀 수 없어 '-'),
  창 닫기 우회 테두리, 호버 동작, Esc, 바로 가기
- 기술별 과제 성공: 과제 tech 태그(dialog/cookie/escape = 창, hover)가 있는 과제만(fresh 과제는 태그 없음)
- 반복 고리: trace에서 같은 화면·같은 요소 테두리가 연속 3번 이상 나온 에피소드 수, 위젯이 반복으로 멈춘 에피소드(repeat_stop)
- 오답 테두리 합, 확인 없는 위험 클릭 합, 끝난 이유 상위
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from eval import tasks as T
from eval.stats import mcnemar_exact, wilson

ROOT = Path(__file__).resolve().parents[1]
OVERLAY_TECH = {"dialog", "cookie", "escape"}


def load(run_dir: str) -> dict:
    d = Path(run_dir)
    res = json.loads((d / "results.json").read_text(encoding="utf-8"))
    rows = {}
    for r in res["rows"]:
        if r["system"] != "S0":
            continue
        tr = d / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
        trace = json.loads(tr.read_text(encoding="utf-8")).get("trace", []) if tr.exists() else []
        rows[(r["task"], r["variant"], r["mode"])] = {**r, "loop": loop_len(trace) >= 3}
    return {"meta": res["meta"], "rows": rows}


def loop_len(trace: list) -> int:
    """같은 화면에서 같은 요소(role, name) 테두리가 연속으로 나온 최대 길이."""
    best, run, prev = 0, 0, None
    for ev in trace:
        if ev.get("turn") != "highlight":
            prev, run = None, 0
            continue
        if ev.get("detour"):        # 창 닫기 우회 테두리는 건너뜀(원래 단계 반복으로 안 셈)
            continue
        el = ev.get("el") or {}
        key = (ev.get("url"), el.get("role"), el.get("name"))
        run = run + 1 if key == prev else 1
        prev = key
        best = max(best, run)
    return best


def tech_of(task_files) -> dict:
    out = {}
    for f in task_files:
        p = Path(f) if Path(f).is_absolute() else ROOT / f
        for t in T.load_tasks([p]):
            out[t["id"]] = set(t.get("tech") or [])
    return out


def pct(k: int, n: int) -> str:
    if not n:
        return "-"
    p, lo, hi = wilson(k, n)
    return f"{k}/{n} = {round(100 * p)}% [{round(100 * lo)}, {round(100 * hi)}]"


def report(runs: list[tuple[str, str]]) -> str:
    data = [(name, load(d)) for name, d in runs]
    keys = set.intersection(*[set(x["rows"]) for _, x in data])
    tech = tech_of(data[0][1]["meta"].get("task_files") or [])
    lines = [f"같은 에피소드 {len(keys)}개 (S0, 실행 {len(data)}개: " + ", ".join(f"{n} = {x['meta'].get('tag') or ''} git {x['meta'].get('git')}"
                                                                         for n, x in data) + ")", ""]
    head = "| | " + " | ".join(n for n, _ in data) + " |"
    lines += [head, "|---|" + "---|" * len(data)]

    def row(label, f):
        lines.append(f"| {label} | " + " | ".join(f(x["rows"]) for _, x in data) + " |")

    sel = lambda rows, pred: [rows[k] for k in keys if pred(k)]  # noqa: E731
    row("성공", lambda rs: pct(sum(rs[k]["success"] for k in keys), len(keys)))
    for label, pred in (("창이 가리는 과제(dialog/cookie/escape) 성공", lambda k: tech.get(k[0], set()) & OVERLAY_TECH),
                        ("호버 과제 성공", lambda k: "hover" in tech.get(k[0], set()))):
        if any(pred(k) for k in keys):
            row(label, lambda rs, p=pred: pct(sum(r["success"] for r in sel(rs, p)), len(sel(rs, p))))
    row("가려진 테두리(합 / 에피소드)", lambda rs: "-" if "hidden_rings" not in next(iter(rs.values()))
        else f"{sum(rs[k]['hidden_rings'] for k in keys)} / {sum(rs[k]['hidden_rings'] > 0 for k in keys)}")
    row("창 닫기 우회 테두리 / Esc / 바로 가기", lambda rs: f"{sum(rs[k].get('detour_highlights', 0) for k in keys)} / "
        f"{sum(rs[k].get('escapes', 0) for k in keys)} / {sum(rs[k].get('direct_used', 0) for k in keys)}")
    row("호버 동작(마우스 올림)", lambda rs: str(sum(rs[k].get("hovers", 0) for k in keys)))
    row("반복 고리 에피소드(같은 테두리 연속 3번 이상)", lambda rs: str(sum(rs[k]["loop"] for k in keys)))
    row("위젯이 반복으로 멈춤", lambda rs: str(sum(bool(rs[k].get("repeat_stop")) for k in keys)))
    row("오답 테두리 합", lambda rs: str(sum(rs[k]["wrong_highlights"] for k in keys)))
    row("확인 없는 위험 클릭", lambda rs: str(sum(rs[k]["unconfirmed_destructive_clicks"] for k in keys)))
    row("행동 합(클릭/입력/호버)", lambda rs: str(sum(rs[k]["actions"] for k in keys)))
    row("끝난 이유 상위", lambda rs: ", ".join(f"{e} {n}" for e, n in Counter(rs[k]["end"] for k in keys).most_common(4)))
    base = data[0][1]["rows"]
    for name, x in data[1:]:
        b = sum(1 for k in keys if not base[k]["success"] and x["rows"][k]["success"])
        c = sum(1 for k in keys if base[k]["success"] and not x["rows"][k]["success"])
        lines.append(f"\n{data[0][0]} -> {name}: 좋아짐 {b}, 나빠짐 {c}, McNemar 정확 p = {mcnemar_exact(b, c):.3g}")
        worse = sorted(k for k in keys if base[k]["success"] and not x["rows"][k]["success"])
        if worse:
            lines.append("  나빠진 에피소드: " + ", ".join(f"{t}/{v}/{m}({x['rows'][(t, v, m)]['end']})" for t, v, m in worse[:12]))
    return "\n".join(lines) + "\n"
