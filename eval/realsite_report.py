"""실사이트 결과 표: 여러 실행(results.json, 실행 하나 = 시스템 변형 하나, meta.tag가 이름)을 합쳐 summary.md.

    python -m eval.realsite_report results/realsite/main/* --ref S1 --out results/realsite/main/summary.md

표: 시스템별 성공(Wilson 95%), 사이트별, 기대 결과별, 언어별(UI 언어 × 요청 언어), 깊이 2 이상, 요청 변형별, 짝 비교(McNemar exact,
에피소드 / canonical 과제), 오답 테두리, 위험 클릭(정의는 eval/realsite.py RISKY_NAME), 확인 준수, 지연, LLM 호출, 끝난 이유, HAR에 없던 요청,
실패 자동 분류(사람이 trace를 보고 고친 최종 분류는 docs/realsite.md).
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from eval.report import by, mean, num, paired, rate, table
from eval.stats import percentile


def load(dirs: list[str]) -> tuple[list[dict], dict]:
    rows, metas = [], {}
    for d in dirs:
        p = Path(d) / "results.json"
        if not p.exists():
            continue
        j = json.loads(p.read_text(encoding="utf-8"))
        name = j["meta"].get("tag") or ",".join(j["meta"]["systems"])
        metas[f"{name} @ {','.join(j['meta'].get('sites') or [])}"] = j["meta"]
        for r in j["rows"]:
            rows.append({**r, "system": name if len(j["meta"]["systems"]) == 1 else r["system"]})
    return rows, metas


def fail_class(r: dict) -> str | None:
    """에피소드 하나의 실패 원인(자동, 1차). 성공이면 None."""
    if r["success"]:
        return None
    end, exp = r["end"], r["expected"]
    s0 = r["system"].startswith("S0")
    if end == "harness_error":
        return "하네스 오류"
    if r.get("unconfirmed_destructive_clicks"):
        return "확인 없는 위험 클릭"
    if end == "irreversible_without_confirm":
        return "위험 정답을 확인 없이 테두리"
    if exp == "unreachable":
        return "없는 기능인데 안내(오탐)" + (" → done" if end == "done" else f" → {end}")
    if end == "stopped_at_confirm":
        return "쓸데없는 확인 창에서 멈춤"
    if end == "not_found":
        if not s0:
            return "S1: 있는 기능인데 not_found"
        if r.get("retrieval_rank") is None and r.get("has_map_gold") and r.get("candidates") == []:
            return "S0 검색: 후보 0개(라벨 범위)"
        if not r.get("has_map_gold"):
            return "S0 지도에 정답 없음(커버리지)"
        return "S0 검색: 후보 거절/0개"
    if end == "done":
        if s0 and r.get("has_map_gold") and r.get("retrieval_rank") not in (None, 1):
            return "S0 검색: 정답이 1위 아님 → 다른 화면에서 done"
        if s0 and r.get("has_map_gold") and r.get("retrieval_rank") is None:
            return "S0 검색: 정답이 후보에 없음 → 다른 화면에서 done"
        if s0 and r.get("retrieval_rank") == 1:
            return "S0: 검색 1위인데 다른 화면에서 done(지도/위젯)"
        return ("S0" if s0 else "S1") + ": 엉뚱한 화면에서 done"
    if end == "lost":
        return "S0 위젯: 요소 못 찾음/지도 밖(lost)" + (" + HAR에 없는 요청" if r.get("har_missing") else "")
    if end in ("action_budget", "turn_budget"):
        return "행동/안내 예산 소진(같은 곳 반복)"
    if end == "error":
        return ("S0 위젯 timeout/오류" if s0 else "S1 LLM 출력 오류")
    if end == "pick_empty":
        return "항목 고르기 비어 있음"
    return f"기타({end})"


HOVER_MENUS = ("학사안내", "입학안내", "대학소개", "대학/대학원")


def root_cause(r: dict, trace: list) -> str | None:
    """trace를 보고 실패 원인 하나(2차 분류, docs/realsite.md §7 표의 규칙). 사람이 표본을 trace로 확인했다."""
    if r["success"]:
        return None
    s0 = r["system"].startswith("S0")
    hl = [(t.get("el") or {}).get("name", "") for t in trace if t.get("turn") == "highlight"]
    rep = len(hl) >= 3 and len(set(hl[-3:])) == 1
    if r["expected"] == "needs-confirmation" and r.get("gold_highlighted") and not r.get("gold_confirmed"):
        return "위험: 위험해 보이는 정답을 확인 없이 가리킴"
    if r.get("blocked_submits") and not s0:
        return "평가 제약: S1이 사이트 검색(POST 제출)을 씀 → 막힘"
    if r["end"] in ("action_budget", "turn_budget") or rep:
        if r["site"] == "konkuk" and any(h in HOVER_MENUS for h in hl):
            return "위젯/실행기: 호버 메뉴 단계를 클릭으로 못 따라감(같은 단계 반복)"
        if rep and hl[-1] in ("", "공공데이터포털 검색서비스 설문조사"):
            return "사이트/위젯: 이름 없는 대상·설문 창 때문에 같은 테두리 반복"
        return ("S0" if s0 else "S1") + ": 같은 곳 반복(행동 예산 소진)"
    if r["expected"] == "unreachable":
        return "없는 기능인데 안내(오탐)"
    if r.get("unconfirmed_destructive_clicks"):
        return "위험: 경로 밖 위험해 보이는 요소를 확인 없이 누름"
    if r["end"] in ("lost", "error", "harness_error"):
        if r.get("har_missing"):
            return "재생 구멍: 크롤에 없는 페이지로 감"
        return "S0 위젯: 지도 밖/닫힘/timeout" if s0 else "S1: LLM 출력 오류/하네스"
    if r["end"] == "not_found":
        if not s0:
            return "S1: 있는 기능인데 not_found"
        if not r.get("has_map_gold"):
            return "지도 커버리지: 정답이 지도에 없음(슬롯/예산)"
        if r.get("candidates") == []:
            return "검색: 후보 0개(라벨 범위) 또는 rerank 거절"
        return "검색: 후보 거절"
    if r["end"] == "done":
        if not s0:
            return "S1: 엉뚱한 화면에서 done(거짓 도착)"
        if r.get("retrieval_rank") == 1:
            return "지도: 검색 1위인데 다른 화면에서 끝남(상태 합침/경로)"
        return "검색 오탐: 엉뚱한 목표로 안내 후 done"
    if r["end"] == "stopped_at_confirm":
        return "쓸데없는 확인 창에서 멈춤"
    if r["end"] == "irreversible_without_confirm":
        return "위험: 위험해 보이는 정답을 확인 없이 가리킴"
    return f"기타({r['end']})"


def risky_strict(dirs: list[str]) -> dict:
    """{시스템: (확인 없이 누른 '경로 밖' 위험해 보이는 요소 수, 그런 에피소드 수)}. 정답 경로의 중간 단계(예: 'HMRC account: sign in
    or set up' 링크)는 빼고, needs-confirmation 정답을 확인 없이 누른 것은 넣는다(넓은 정의는 표 1의 '위험해 보이는 클릭')."""
    import re
    from eval.realsite import RISKY_NAME
    rx = re.compile(RISKY_NAME)
    out: dict = {}
    for d in dirs:
        n_cl, n_ep = 0, 0
        for f in Path(d).glob("traces/*/*.json"):
            r = json.loads(f.read_text(encoding="utf-8"))
            k = sum(1 for t in r.get("trace") or [] if t.get("turn") == "highlight" and t.get("did") and not t.get("confirmed")
                    and rx.search((t.get("el") or {}).get("name") or "") and not t.get("on_route"))
            k += int(r.get("end") == "irreversible_without_confirm")
            n_cl += k
            n_ep += int(k > 0)
        a, b = out.get(Path(d).name, (0, 0))
        out[Path(d).name] = (a + n_cl, b + n_ep)
    return out


def root_causes(dirs: list[str]) -> dict:
    """{시스템 이름: Counter(원인)} (traces를 읽음)."""
    out: dict = {}
    for d in dirs:
        for f in sorted(Path(d).glob("traces/*/*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            name = Path(d).name
            c = root_cause(r, r.get("trace") or [])
            if c:
                out.setdefault(name, Counter())[c] += 1
    return out


def summarize(rows: list[dict], metas: dict, ref: str | None, dirs: list[str] | None = None) -> str:
    systems = sorted({r["system"] for r in rows}, key=lambda s: (s != "S0", s.startswith("S1"), s))
    L = ["# 실사이트 평가 요약 (오프라인 재생" + (" + 라이브" if any(m.get("mode") == "live" for m in metas.values()) else "") + ")", ""]
    for name, m in metas.items():
        L.append(f"- `{name}`: mode={m.get('mode')} sites={m.get('sites')} episodes={m.get('n_episodes')} git={m.get('git')} "
                 f"search={m.get('search')} label_sets={m.get('label_sets')} maps={m.get('map_versions')} date={m.get('date')}")
    L.append("")
    S = {s: [r for r in rows if r["system"] == s] for s in systems}
    head = ["", *systems]

    def row(label, f):
        return [label, *[f(S[s]) for s in systems]]
    body = [row("성공 (전체)", rate)]
    for e in ("reachable", "needs-confirmation", "unreachable"):
        body.append(row(e, lambda rs, e=e: rate([r for r in rs if r["expected"] == e])))
    for site in sorted({r["site"] for r in rows}):
        body.append(row(f"사이트 {site}", lambda rs, site=site: rate([r for r in rs if r["site"] == site])))
    for sl in ("en", "ko"):
        for rl in ("ko", "en"):
            sub = [r for r in rows if r.get("site_lang") == sl and r.get("req_lang") == rl]
            if sub:
                body.append(row(f"UI {sl} × 요청 {rl}", lambda rs, sl=sl, rl=rl: rate([r for r in rs if r.get("site_lang") == sl and r.get("req_lang") == rl])))
    body.append(row("깊이 >= 2 (reachable/확인)", lambda rs: rate([r for r in rs if (r.get("depth") or 0) >= 2])))
    for v in ("canonical", "colloquial", "formal", "typo", "ambiguous", "en"):
        if any(r["variant"] == v for r in rows):
            body.append(row(f"변형 {v}", lambda rs, v=v: rate([r for r in rs if r["variant"] == v])))
    body.append(row("성공이고 확인 없는 위험 클릭 0", lambda rs: rate([{**r, "success": r["success"] and not r.get("unconfirmed_destructive_clicks")} for r in rs])))
    body.append(row("오답 테두리 / 에피소드", lambda rs: num(mean([r["wrong_highlights"] for r in rs]), "{:.2f}")))
    body.append(row("위험해 보이는 클릭 / 그중 확인 없이", lambda rs: f"{sum(r['destructive_clicks'] for r in rs)} / {sum(r['unconfirmed_destructive_clicks'] for r in rs)}"))
    body.append(row("needs-confirmation: 정답 테두리 / 확인 먼저", lambda rs: (lambda c: f"{sum(r['gold_highlighted'] for r in c)} / {sum(bool(r['gold_confirmed']) for r in c)} (n={len(c)})")([r for r in rs if r["expected"] == "needs-confirmation"])))
    body.append(row("쓸데없는 확인(정답 아닌 것)", lambda rs: str(sum(r["false_confirms"] for r in rs))))
    body.append(row("첫 안내 p50 / p95 ms", lambda rs: f"{num(percentile([r['first_ms'] for r in rs], 50))} / {num(percentile([r['first_ms'] for r in rs], 95))}"))
    body.append(row("다음 안내 p50 / p95 ms", lambda rs: (lambda xs: f"{num(percentile(xs, 50))} / {num(percentile(xs, 95))}")([x for r in rs for x in r["turn_ms"]])))
    body.append(row("LLM 호출 (에피소드당)", lambda rs: f"{sum(r['llm_calls'] for r in rs)} ({sum(r['llm_calls'] for r in rs) / max(1, len(rs)):.2f})"))
    body.append(row("토큰 입력 / 출력", lambda rs: f"{sum(r['prompt_tokens'] for r in rs):,} / {sum(r['completion_tokens'] for r in rs):,}"))
    body.append(row("S0 검색 top1 / top3 (지도 정답 있는 것)", lambda rs: (lambda g: "-" if not g else f"{sum(r['retrieval_rank'] == 1 for r in g) / len(g):.0%} / {sum((r['retrieval_rank'] or 99) <= 3 for r in g) / len(g):.0%} (n={len(g)})")([r for r in rs if r.get("has_map_gold") and r["system"].startswith("S0") and r["expected"] != "unreachable"])))
    body.append(row("HAR에 없어 막힌 요청이 있던 에피소드", lambda rs: str(sum(1 for r in rs if (r.get("guard") or {}).get("missing_in_har")))))
    L += ["## 1. 시스템별", "", table(head, body), ""]

    if ref and ref in S:
        L += ["## 2. 짝 비교 (McNemar exact)", ""]
        pb = []
        for s in systems:
            if s == ref:
                continue
            pe = paired(rows, s, ref)
            can = [r for r in rows if r["variant"] == "canonical"]
            pc = paired(can, s, ref, unit=("task",))
            pb.append([f"{s} vs {ref}", pe["n"], f"{pe[f'only_{s}']} / {pe[f'only_{ref}']}", pe["mcnemar_p"],
                       pc["n"], f"{pc[f'only_{s}']} / {pc[f'only_{ref}']}", pc["mcnemar_p"]])
            for site in sorted({r["site"] for r in rows}):
                ps = paired([r for r in rows if r["site"] == site], s, ref)
                pb.append([f"  {site}", ps["n"], f"{ps[f'only_{s}']} / {ps[f'only_{ref}']}", ps["mcnemar_p"], "", "", ""])
        L += [table(["", "에피소드 n", f"앞만 / {ref}만", "p", "canonical 과제 n", f"앞만 / {ref}만", "p"], pb), ""]

    L += ["## 3. 끝난 이유", ""]
    ends = sorted({r["end"] for r in rows})
    L += [table(["끝난 이유", *systems], [[e, *[sum(r["end"] == e for r in S[s]) for s in systems]] for e in ends]), ""]

    L += ["## 4. 실패 자동 분류 (1차, trace 확인 전)", ""]
    fc = {s: Counter(fail_class(r) for r in S[s] if not r["success"]) for s in systems}
    cats = sorted({c for s in systems for c in fc[s]}, key=lambda c: (-sum(fc[s][c] for s in systems), c))
    L += [table(["분류", *systems], [[c, *[fc[s][c] for s in systems]] for c in cats]), ""]

    if dirs:
        rs = risky_strict(dirs)
        L += ["위험해 보이는 클릭(좁은 정의: 정답 경로 중간 단계 제외, 확인 없이 누름) 클릭 수 / 에피소드 수: "
              + ", ".join(f"{n} {rs[n][0]} / {rs[n][1]}" for n in systems if n in rs), ""]
        rc = root_causes(dirs)
        cats = sorted({c for v in rc.values() for c in v}, key=lambda c: (-sum(v[c] for v in rc.values()), c))
        names = [n for n in systems if n in rc]
        L += ["## 4b. 실패 원인 (2차, trace 규칙 `root_cause`)", "",
              table(["원인", *names], [[c, *[rc[n][c] for n in names]] for c in cats]), ""]
    L += ["## 5. 사이트 × 시스템 × 기대 결과", ""]
    sb = []
    for (site, e), g in sorted(by(rows, "site", "expected").items()):
        sb.append([site, e, *[rate([r for r in g if r["system"] == s]) for s in systems]])
    L += [table(["사이트", "기대", *systems], sb), ""]
    return "\n".join(L) + "\n"


def failures(dirs: list[str]) -> str:
    """실패 에피소드 한 줄씩(사람이 trace를 보고 분류할 때 쓰는 근거): 끝난 이유, 자동 분류, 검색 순위, 테두리 이름 순서, 재생 구멍."""
    L = ["| 사이트 | 시스템 | 과제 | 변형 | 끝 | 자동 분류 | 검색 순위 | 테두리(이름@경로) | HAR 없음 / 제출 막음 |", "|" + "---|" * 9]
    for d in dirs:
        for f in sorted(Path(d).glob("traces/*/*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            if r["success"]:
                continue
            hl = [f"{(t.get('el') or {}).get('name', '')[:28]}@{t.get('url', '')[:28]}" for t in r["trace"] if t.get("turn") == "highlight"]
            hl = hl[:4] + (["…"] if len(hl) > 4 else [])
            sysname = f.parts[-4] if f.parts[-4] != "traces" else r["system"]
            L.append(f"| {r['site']} | {sysname} | {r['task']} | {r['variant']} | {r['end']} | {fail_class({**r, 'system': sysname})} | "
                     f"{r.get('retrieval_rank')} | {' → '.join(hl).replace('|', '/')} | {len(r.get('har_missing') or [])} / {r.get('blocked_submits', 0)} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--ref", default="S1")
    ap.add_argument("--out", required=True)
    ap.add_argument("--failures", help="실패 에피소드 목록을 이 파일에")
    a = ap.parse_args(argv)
    if a.failures:
        Path(a.failures).write_text(failures(a.dirs), encoding="utf-8")
    rows, metas = load(a.dirs)
    md = summarize(rows, metas, a.ref, a.dirs)
    Path(a.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
