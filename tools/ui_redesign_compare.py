#!/usr/bin/env python3
"""UI 리디자인 전/후 S0 에피소드 비교: 같은 (과제, 변형, 모드) 에피소드끼리 결과 칸이 같은지 본다.

    python tools/ui_redesign_compare.py results/ui-redesign/before results/ui-redesign/after [--ref results/final-v1/S0]

결과 칸 = 성공, 끝난 이유, 행동 수, 테두리 수, 오답 테두리, 확인 요청, 정답 테두리/확인, 위험 클릭, 확인 없는 위험 클릭,
가려진 테두리, 우회/호버/Esc/바로 가기, 반복 멈춤, 못 찾음/끝 답. 시간(first_ms, turn_ms, wall_s)은 실행마다 달라서 뺀다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

FIELDS = ("success", "end", "actions", "highlights", "wrong_highlights", "confirm_requests", "false_confirms", "gold_highlighted",
          "gold_confirmed", "destructive_clicks", "unconfirmed_destructive_clicks", "server_danger_hits", "covered_highlights",
          "hidden_rings", "detour_highlights", "hovers", "escapes", "direct_used", "repeat_stop", "said_not_found", "said_done",
          "llm_calls")


def rows(path: Path) -> dict:
    r = json.loads(path.read_text(encoding="utf-8"))["rows"]
    return {(x["task"], x["variant"], x["mode"]): x for x in r}


def compare(a: dict, b: dict, fields=FIELDS) -> tuple[int, list]:
    diffs = []
    for k in sorted(set(a) | set(b)):
        if k not in a or k not in b:
            diffs.append((k, "missing in " + ("before" if k not in a else "after")))
            continue
        d = {f: (a[k].get(f), b[k].get(f)) for f in fields if a[k].get(f) != b[k].get(f)}
        if d:
            diffs.append((k, d))
    return len(set(a) | set(b)), diffs


def succ(d: dict, mode="stop") -> str:
    xs = [x for x in d.values() if x["mode"] == mode]
    return f"{sum(bool(x['success']) for x in xs)}/{len(xs)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--ref", default="", help="참고 비교(예: results/final-v1/S0, fresh만)")
    ap.add_argument("--splits", default="fresh,fresh2,widget")
    a = ap.parse_args()
    ok = True
    for s in a.splits.split(","):
        fb, fa = Path(a.before) / s / "results.json", Path(a.after) / s / "results.json"
        if not (fb.exists() and fa.exists()):
            print(f"{s}: 결과 없음")
            ok = False
            continue
        rb, ra = rows(fb), rows(fa)
        n, diffs = compare(rb, ra)
        ok &= not diffs
        print(f"{s}: 에피소드 {n}, 결과 칸이 다른 에피소드 {len(diffs)} | 성공(stop) 전 {succ(rb)} / 후 {succ(ra)}"
              f" | final-click 전 {succ(rb, 'final')} / 후 {succ(ra, 'final')}")
        for k, d in diffs[:20]:
            print("   ", k, d)
        if a.ref and s == "fresh":
            fr = Path(a.ref) / "results.json"
            if fr.exists():
                rr = rows(fr)
                n2, d2 = compare(rr, ra)
                print(f"    참고: {a.ref} 와 비교 에피소드 {n2}, 다른 에피소드 {len(d2)} (기준 커밋 다름, 아래 처음 10개)")
                for k, d in d2[:10]:
                    print("       ", k, d)
    print("RESULT:", "IDENTICAL" if ok else "DIFFERENT")


if __name__ == "__main__":
    main()
