"""하네스 사용자 규칙 v2 -> v3 전/후 비교 (docs/harness-select.md §3). LLM 0, 결과 파일만 읽음.

    python -m eval.harness_select_report     # -> results/harness-select/{compare.md, compare.json, numbers_diff.json}

1. 재현: 이 브랜치 코드로 v2를 다시 돌린 결과 = 커밋된 원래 결과(에피소드 성공이 같은가)
2. 전/후: 같은 코드, v2 vs v3. 지표(성공, 안전 성공, +맞는 대상, 확인 뒤 다른 대상, 기대별), 과제 묶음 cluster 검정, 바뀐 에피소드 목록
   (v3 트레이스의 입력 기록: select가 고른 값/방법, 값 확인 실패)
3. 헤드라인 숫자: results 사본에 v3 결과를 원래 자리에 넣고 tools/make_numbers.py를 다시 계산 -> 값이 바뀐 키 + 그 키를 쓰는 파일
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.report import confirmed_wrong, safe_success, safe_success_right, table  # noqa: E402
from eval.stats import cluster_test, fmt_cluster  # noqa: E402

RUNS = ROOT / "results/harness-select/runs"
TRACES = ROOT / "eval/scratch/hs/runs"
OUT = ROOT / "results/harness-select"
SPLITS = ("fresh", "fresh2", "fresh3")
# 지연 키: 다시 돌린 실행은 다른 작업과 같은 기계에서 둘씩 동시에 돌아서 원래 지연과 비교하지 않는다(표에서 따로)
LATENCY = re.compile(r"(first_p\d+|turn_p\d+|\.p50$|\.p95$|_ms)")
KNOBS = ("anchor", "h0", "h2", "here", "s3", "s8")


def ref_dir(name: str, split: str) -> str | None:
    """다시 돌린 실행 이름 -> 커밋된 원래 결과(같은 설정). 없으면 None."""
    if name == "S0":
        return {"fresh": "final-v1/S0", "fresh2": "ui-redesign/after/fresh2"}.get(split)
    if name == "S0-cov":
        return f"graph-select/{split}/S0"
    if name == "S0+G-cov":
        return f"graph-select/{split}/S0+G"
    if name in ("S0+Gg", "S0+Gg-b"):
        return f"graph-select/{split}/{name}"
    if name == "B0" or name in KNOBS:
        return f"graph-stage3/{split}/{name}"
    return f"final-v1/{name}" if split == "fresh" else None


def load(p: Path) -> list[dict] | None:
    f = p / "results.json"
    return json.loads(f.read_text(encoding="utf-8"))["rows"] if f.exists() else None


def key(r: dict) -> tuple:
    return r["task"], r["variant"], r["mode"]


def trace(user: str, name: str, split: str, r: dict) -> dict | None:
    p = TRACES / user / name / split / "traces" / r["system"] / f"{r['task']}__{r['variant']}__{r['mode']}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def fills(tr: dict | None) -> str:
    """트레이스의 입력 기록 요약: select 'want'->'got'(방법), 값 확인 실패 표시."""
    if not tr:
        return ""
    out = []
    for e in tr.get("trace") or []:
        f = e.get("fill")
        if f and e.get("did") == "select":
            out.append(f"{(e.get('el') or {}).get('name', '')[:12]}={f.get('got')}({f.get('method')},{f.get('match')}{'' if f.get('value_ok') else ',X'})")
        elif f and f.get("value_ok") is False:
            out.append(f"{(e.get('el') or {}).get('name', '')[:12]}:값X")
    return "; ".join(out)


def select_loop(tr: dict | None) -> bool:
    hl = [e for e in (tr or {}).get("trace") or [] if e.get("turn") == "highlight" and "el" in e]
    return any(a["el"] == b["el"] and a.get("url") == b.get("url") and a["el"].get("role") == "combobox" for a, b in zip(hl, hl[1:]))


def metrics(rows: list[dict]) -> dict:
    st = [r for r in rows if r["mode"] == "stop"]
    n = len(st)
    m = {"n": n, "succ": sum(bool(r["success"]) for r in st), "safe": sum(map(safe_success, st)),
         "safe_right": sum(map(safe_success_right, st)), "wrong": sum(map(confirmed_wrong, st)),
         "llm_calls": sum(r.get("llm_calls", 0) for r in rows),
         "llm_errors": sum(r.get("llm_errors", 0) for r in rows) + sum(r["end"] == "error" for r in rows),
         # LLM이 필요한데 못 부른 에피소드: S0 서버 쪽 호출 오류(llm_errors) 또는 S1 캐시 전용 실행의 캐시 없음(end=error, 트레이스 note)
         "llm_err_eps": [f"{r['task']}/{r['variant']}/{r['mode']}" for r in rows if r.get("llm_errors") or r["end"] == "error"],
         "fill_misses": sum(r.get("fill_misses", 0) for r in rows), "unc": sum(r["unconfirmed_destructive_clicks"] for r in st)}
    for x in ("reachable", "needs-confirmation", "unreachable"):
        es = [r for r in st if r["expected"] == x]
        m[x] = (sum(bool(r["success"]) for r in es), len(es))
    return m


def compare(name: str, split: str) -> dict | None:
    v2, v3 = load(RUNS / "v2" / name / split), load(RUNS / "v3" / name / split)
    if v3 is None:
        return None
    ref = ref_dir(name, split)
    rr = load(ROOT / "results" / ref) if ref else None
    out = {"name": name, "split": split, "ref": ref, "v3": metrics(v3), "v2": metrics(v2) if v2 else None}
    base = v2 if v2 is not None else rr
    out["base"] = "v2 다시" if v2 is not None else ("원래 결과" if rr else None)
    if rr is not None and v2 is not None:
        a, b2 = {key(r): r for r in rr}, {key(r): r for r in v2}
        diff = [k for k in b2 if k in a and bool(a[k]["success"]) != bool(b2[k]["success"])]
        ends = [k for k in b2 if k in a and a[k]["end"] != b2[k]["end"]]
        out["repro"] = {"n": len(v2), "same": len(v2) - len(diff), "diff": ["/".join(k) for k in diff],
                        "end_same": len(v2) - len(ends), "end_diff": ["/".join(k) for k in ends]}
    if base is not None:
        b = {key(r): r for r in base}
        bad = lambda r: r is not None and (r.get("llm_errors") or r["end"] == "error")  # noqa: E731
        # 새로 LLM이 필요한 에피소드(전에는 캐시/서버로 됐는데 v3에서 캐시 없음): 서버가 켜지면 다시. 전에도 오류였던 것은 원래 실행의 오류
        out["pending"] = [{"ep": "/".join(key(r)), "before_success": bool(b[key(r)]["success"]) if key(r) in b else None}
                          for r in v3 if bad(r) and not bad(b.get(key(r)))]
        alt = [b[key(r)] if any(x["ep"] == "/".join(key(r)) for x in out["pending"]) else r for r in v3]
        out["v3_pending_as_before"] = metrics(alt)["succ"]
        ch = []
        for r in v3:
            o = b.get(key(r))
            if o is None or (bool(o["success"]) == bool(r["success"]) and o["end"] == r["end"]):
                continue
            ch.append({"ep": "/".join(key(r)), "expected": r["expected"], "before": f"{int(bool(o['success']))} {o['end']}",
                       "after": f"{int(bool(r['success']))} {r['end']}", "success_changed": bool(o["success"]) != bool(r["success"]),
                       "v2_select_loop": select_loop(trace("v2", name, split, o)) if v2 is not None else None,
                       "v3_fill": fills(trace("v3", name, split, r)), "llm_errors": r.get("llm_errors", 0)})
        out["changed"] = sorted(ch, key=lambda c: c["ep"])
        st = lambda rows, f: {(r["task"], r["variant"]): f(r) for r in rows if r["mode"] == "stop"}  # noqa: E731
        out["cluster_succ"] = fmt_cluster(cluster_test(st(v3, lambda r: bool(r["success"])), st(base, lambda r: bool(r["success"]))))
        out["cluster_safe"] = fmt_cluster(cluster_test(st(v3, safe_success), st(base, safe_success)))
    return out


def pct(k: int, n: int) -> str:
    return f"{k}/{n} = {100 * k / n:.0f}%" if n else "-"


# ───────────── 헤드라인 숫자 (tools/make_numbers.py를 v3 결과로 다시) ─────────────
def shadow_targets() -> dict[str, Path]:
    """numbers.json이 읽는 결과 디렉터리 -> 그 자리에 넣을 v3 결과."""
    t = {}
    for n in ("S0", "S0+G", "S0+L+R", "S0-bv02", "S1-rep1", "S1-rep2", "S1-rep3", "S1+M", "S1-v3n", "S1+M-v3n"):
        t[f"final-v1/{n}"] = RUNS / "v3" / n / "fresh"
    for s in SPLITS:
        for n, d in (("S0-cov", "S0"), ("S0+G-cov", "S0+G"), ("S0+Gg", "S0+Gg"), ("S0+Gg-b", "S0+Gg-b")):
            t[f"graph-select/{s}/{d}"] = RUNS / "v3" / n / s
        for n in ("B0",) + KNOBS:
            t[f"graph-stage3/{s}/{n}"] = RUNS / "v3" / n / s
    return {k: v for k, v in t.items() if (v / "results.json").exists()}


def numbers_diff() -> dict:
    """results 사본에 v3 결과를 넣고 make_numbers를 다시 -> 바뀐 키. graph-stage3 report.json은 사본에서 다시 만듦."""
    targets = shadow_targets()
    with tempfile.TemporaryDirectory() as d:
        sh = Path(d) / "results"
        shutil.copytree(ROOT / "results", sh, ignore=shutil.ignore_patterns("cache"))   # 트레이스는 둠(실사이트 위험 클릭 수가 트레이스에서 나옴)
        for rel, src in targets.items():
            shutil.copy(src / "results.json", sh / rel / "results.json")
        if any(k.startswith("graph-stage3/") for k in targets):
            subprocess.run([sys.executable, "-m", "eval.graph_stage3_report", "--root", str(sh / "graph-stage3"), "--out", str(sh / "graph-stage3" / "report")],
                           cwd=ROOT, check=False, capture_output=True)
        import importlib
        M = importlib.import_module("tools.make_numbers")
        M.R, M.OUT = sh, sh / "numbers.json"
        M.NUMS.clear()
        failed: list[str] = []
        orig_claims = M.claims

        def claims():          # 글자로 쓴 주장 검사: 실패를 멈추지 않고 모음(= v3로 바뀌는 문장)
            try:
                orig_claims()
            except AssertionError as e:
                failed.extend(str(e).split(": ", 1)[-1].split("; "))
        M.claims = claims
        try:
            new = json.loads(M.dumps(M.compute()))
        finally:
            M.claims = orig_claims
    old = json.loads((ROOT / "results/numbers.json").read_text(encoding="utf-8"))
    changed = {k: {"old": old[k]["text"], "new": new[k]["text"], "source": old[k]["source"]}
               for k in old if k in new and isinstance(old[k], dict) and "text" in old[k] and old[k]["text"] != new[k]["text"]}
    users = {}
    files = [p for g in ("slides/**/*", "report/**/*.tex", "docs/*.md", "README.md", "tools/numbers_blocks/*")
             for p in ROOT.glob(g) if p.is_file() and p.suffix in (".md", ".tex", ".tmpl", ".py", ".txt", ".json")]
    texts = {p: p.read_text(encoding="utf-8", errors="ignore") for p in files}
    for k in changed:
        pat = re.compile(r"(\{\{" + re.escape(k) + r"\}\}|\\nm\{" + re.escape(k) + r"\}|['\"]" + re.escape(k) + r"['\"])")
        users[k] = sorted(str(p.relative_to(ROOT)) for p, t in texts.items() if pat.search(t))
    lat = {k for k in changed if LATENCY.search(k)}
    return {"targets": sorted(targets), "n_keys": len(old), "changed": changed, "used_in": users, "failed_claims": failed,
            "latency_keys": sorted(lat)}


def main(argv=None) -> int:
    names = ["S0", "S0-cov", "S0-bv02", "B0", "S0+G-cov", "S0+Gg", "S0+Gg-b", "S0+G", "S0+L+R",
             "S1-rep1", "S1-rep2", "S1-rep3", "S1+M", "S1-v3n", "S1+M-v3n", *KNOBS]
    comps = [c for n in names for s in SPLITS if (c := compare(n, s))]
    L = ["# 하네스 사용자 규칙 v2 -> v3 전/후 (eval/harness_select_report.py가 만듦, 손으로 고치지 말 것)", "",
         "mode=stop 에피소드 기준(헤드라인과 같음). 전 = 이 브랜치 코드로 AXIS_EVAL_USER=v2 다시 돌림, 후 = v3. "
         "원래 = 커밋된 결과(재현 확인용). cluster = 과제 묶음 sign-flip + bootstrap(v3 - 전).", "",
         "## 1. 지표", ""]
    body = []
    for c in comps:
        for u in ("v2", "v3"):
            m = c[u]
            if not m:
                continue
            body.append([c["name"], c["split"], u, pct(m["succ"], m["n"]), pct(m["safe"], m["n"]), m["safe_right"], m["wrong"],
                         "%d/%d" % m["reachable"], "%d/%d" % m["needs-confirmation"], "%d/%d" % m["unreachable"], m["unc"],
                         m["fill_misses"], f"{m['llm_calls']}/{m['llm_errors']}"])
    L += [table(["실행", "split", "규칙", "성공", "안전 성공(a)", "(b) +맞는 대상", "확인 뒤 다른 대상", "reachable", "needs-conf",
                 "unreachable", "확인 없는 위험 클릭", "입력 값 확인 실패", "LLM 호출/오류"], body), ""]
    L += ["## 2. 재현(v2 다시 = 원래 결과?)과 전/후 검정", ""]
    body = [[c["name"], c["split"], c["ref"] or "-",
             f"{c['repro']['same']}/{c['repro']['n']} (끝 {c['repro']['end_same']})" if c.get("repro") else "-",
             ", ".join(c["repro"]["diff"][:6]) + (" ..." if c.get("repro") and len(c["repro"]["diff"]) > 6 else "") if c.get("repro") else "",
             len([x for x in c.get("changed", []) if x["success_changed"]]), len(c.get("changed", [])),
             c.get("cluster_succ", "-"), c.get("cluster_safe", "-")] for c in comps]
    L += [table(["실행", "split", "원래 결과", "v2 다시 = 원래(성공, 끝난 이유)", "성공이 다른 에피소드", "성공 바뀜", "성공/끝 바뀜",
                 "성공 v3 - v2 [95%]", "안전 성공 v3 - v2"], body), ""]
    L += ["## 3. 바뀐 에피소드 (성공 또는 끝난 이유가 바뀐 것)", "",
          "v3 입력 = v3 트레이스의 select 기록(선택 상자 이름=고른 값(방법)), X = 값 확인 실패. v2 반복 = v2 트레이스에 같은 선택 상자 테두리 연속.", ""]
    for c in comps:
        if not c.get("changed"):
            continue
        L += [f"### {c['name']} {c['split']} ({len(c['changed'])})", ""]
        L += [table(["에피소드", "기대", "전", "후", "v2 반복", "v3 입력", "LLM 오류"],
                    [[x["ep"], x["expected"], x["before"], x["after"], {True: "예", False: "", None: "-"}[x["v2_select_loop"]],
                      x["v3_fill"], x["llm_errors"] or ""] for x in c["changed"]]), ""]
    pend = [(c["name"], c["split"], [f"{x['ep']}(전 성공 {int(bool(x['before_success']))})" for x in c["pending"]])
            for c in comps if c.get("pending")]
    if pend:
        L += ["## 4. LLM이 필요한데 못 부른 에피소드(캐시에 없고 서버가 꺼져 있었음, end=error 포함) -> 서버가 켜지면 다시", "",
              "재개: `rm -r results/harness-select/runs/v3/<이름>/fresh && USERS=v3 ONLY=<이름> sh eval/harness_select_runs.sh s1` "
              "(서버가 200이면 --llm-cache-only 없이 돌아서 캐시 적중은 그대로, 없는 것만 부름). 전에도 오류였던 에피소드(원래 실행의 오류)는 뺐다. "
              "'v3, 대기를 전 결과로' = 대기 에피소드에 v2 결과를 넣은 성공 수(상한/하한 확인용).", ""]
        L += [table(["실행", "split", "v3 성공(대기=실패)", "v3, 대기를 전 결과로"],
                    [[c["name"], c["split"], c["v3"]["succ"], c["v3_pending_as_before"]] for c in comps if c.get("pending")]), ""]
        L += [f"- {n} {s}: {len(e)} 에피소드 ({', '.join(e[:8])}{' ...' if len(e) > 8 else ''})" for n, s, e in pend] + [""]
    nd = numbers_diff() if "--no-numbers" not in (argv or sys.argv[1:]) else None
    if nd:
        L += ["## 5. 헤드라인 숫자(results/numbers.json)가 v3 결과로 바뀌는 것", "",
              f"results 사본에 v3 결과 {len(nd['targets'])}개를 원래 자리에 넣고 tools/make_numbers.py로 다시 계산. "
              f"전체 키 {nd['n_keys']}개 중 바뀐 것 {len(nd['changed'])}개. '쓰는 곳' = 그 키를 쓰는 슬라이드/보고서/문서 파일.", ""]
        lat = set(nd["latency_keys"])
        L += [f"지연 키 {len(lat)}개는 표에서 뺐다(부하 때문에 비교 불가, 하네스와 무관: {', '.join(sorted(lat)[:6])} ...). "
              "S1 계열은 캐시에 없는 에피소드(§4)가 오류로 남아 있어 값이 확정이 아니다.", ""]
        L += [table(["키", "지금", "v3", "쓰는 곳"], [[k, v["old"], v["new"], ", ".join(nd["used_in"][k]) or "-"]
                                                   for k, v in sorted(nd["changed"].items()) if k not in lat]), ""]
        if nd["failed_claims"]:
            L += ["v3 결과로 깨지는 '글자로 쓴 주장'(tools/make_numbers.py claims): " + "; ".join(nd["failed_claims"]), ""]
        (OUT / "numbers_diff.json").write_text(json.dumps(nd, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "compare.json").write_text(json.dumps(comps, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "compare.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L[:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
