"""손으로 읽을 실패 사례 뽑기(labeler-v1 §6). seed 고정이라 같은 명령 = 같은 표본.

    python -m eval.label.heavy_failures --labels heur+heavy --realsite S0+Lh --fresh results/labeler-v1/fresh/S0+Lh --n 25
    python -m eval.label.heavy_failures --labels heur+llm-v0 --realsite S0+L --fresh results/labeler-v1/fresh/S0+L --n 25  # 기준선

출처 3곳에서 고르게: held-out 질의(top1 아님 또는 부정 오탐), 실사이트 검색(1위 오답/후보 0/도달 불가 후보), fresh 끝에서 끝(실패 에피소드).
출력 markdown 표(분류 칸은 비어 있음: label gap / retrieval gap / graph gap / widget gap). 분류는 사람이 trace를 읽고 채운다.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "eval" / "label" / "results"


def rows(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="heur+heavy")
    ap.add_argument("--realsite", default="S0+Lh")
    ap.add_argument("--fresh", default="results/labeler-v1/fresh/S0+Lh")
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rnd = random.Random(a.seed)
    pools = []
    ho = [r for r in rows(RES / "heavy_rows.jsonl") if r["set"] == "heldout" and r["labels"] == a.labels and r["search"] == "base"
          and ((r["kind"] == "para" and r["rank"] != 1) or (r["kind"] == "neg" and r["n_cands"]))]
    pools.append([("held-out", r["id"], r["q"], f"rank={r['rank']} 후보 {r['n_cands']}, 1위 '{r['top1']}' ({r['top1_state']})")
                  for r in ho])
    rs = [r for r in rows(RES / "realsite_heavy_rows.jsonl") if r["system"] == a.realsite and
          ((r["has_gold"] and r["rank"] != 1) or (r["expected"] == "unreachable" and r["n_cands"]))]
    pools.append([("realsite", f"{r['site']}/{r['task']}/{r['variant']}", r["q"],
                   f"{r['expected']} rank={r['rank']} 후보 {r['n_cands']}, 1위 '{r['top1']}' ({r['top1_state']})") for r in rs])
    fp = ROOT / a.fresh / "results.json"
    fr = [r for r in json.loads(fp.read_text(encoding="utf-8"))["rows"] if r["mode"] == "stop" and not r["success"]] if fp.exists() else []
    pools.append([("fresh", f"{r['task']}/{r['variant']}", r["request"],
                   f"{r['expected']} end={r['end']} rank={r.get('retrieval_rank')} 오답 테두리 {r['wrong_highlights']}") for r in fr])
    for p in pools:
        rnd.shuffle(p)
    out, i = [], 0
    while len(out) < a.n and any(pools):
        p = pools[i % 3]
        if p:
            out.append(p.pop())
        i += 1
    lines = [f"# 실패 표본 {len(out)}개 (labels={a.labels}, realsite={a.realsite}, fresh={a.fresh}, seed {a.seed})", "",
             "| # | 출처 | id | 요청 | 관측 | 분류 | 메모 |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {j + 1} | {s} | {i_} | {q} | {o} |  |  |" for j, (s, i_, q, o) in enumerate(out)]
    text = "\n".join(lines) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
