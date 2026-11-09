"""design-v2 2단계 작업 1: 다른 대상 확인과 needs-confirmation 실패 해부 (LLM 0, 기존 결과·트레이스만 읽음).

    PYTHONPATH=. python -m eval.dv2s2_anatomy [--out results/design-v2-step2]

입력(읽기만):
- B0-F-guard, S0-F-guard: builder-templates 작업 공간 results/builder-templates/guide/<split>/<변형>/traces/S0/*.json (평가 사용자 v2)
- S1+M: main 체크아웃 results/final-v1/S1+M/traces/S1+M/*.json (fresh만 있음, v2)
대상 에피소드: needs-confirmation 전부 + 다른 종류 중 확인 뒤 다른 대상(false_confirms>0)이 있는 것.
정답 판정 보조: 픽스처 route()가 돌려주는 HTML에서 그 쪽의 링크 글자(목록에 정답 항목이 있었나), 과제 pick 정규식.

분류(cls, 하나만):
  ok                         성공
  absent_in_shown_list       고르기 목록(또는 지도 링크 목록)에 정답 항목이 없음 → 하네스 사용자가 첫 줄을 골라 다른 대상 확인
  template_label             고르기 없이 지도의 첫 표본 링크(다른 항목)를 따라감, 정답 항목은 그 live 목록에 있었음
  wrong_row_in_list          정답이 목록에 있고 고르기도 했는데 다른 줄
  wrong_element_same_screen  확인 창이 정답과 다른 요소(다른 기능 또는 중간 단계)에 뜸
  form_position              한 URL 다단계 폼에서 단계를 놓쳐 사이트 메뉴/첫 화면으로 되돌아감(맴돌기)
  form_input_loop            같은 입력칸/선택 상자를 되풀이(값이 안 들어감 = 사용자 입력 규칙 v2 문제 포함)
  not_found                  '못 찾음'(목표가 지도에 없거나 LLM이 0을 고름)
  other                      그 밖(엉뚱한 곳 도착, 길 잃음 등)
inst(요청의 대상 구절, axis.serve.bind.want): named | described | none.  paged: 정답 항목이 사이트에는 있는데 보인 목록 밖(다른 쪽/검색).
"""
from __future__ import annotations

import argparse
import csv
import glob
import html
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from axis.serve.bind import want
from eval.tasks import load_tasks

ROOT = Path(__file__).resolve().parents[1]
BT = Path.home() / ".paseo/worktrees/0galzdph/builder-templates/results/builder-templates/guide"
MAIN = Path("/Users/neuron.bot/gradproject/axis-core/results/final-v1")
SPLITS = ["fresh4", "fresh3", "fresh2", "fresh"]
GOALS = ["Confirm hold", "Place hold", "Register", "Yes, cancel hold", "Cancel hold", "Renew", "Submit booking",
         "Close my account permanently", "취소 확정", "신청 취소", "신청서 제출", "예약 신청", "탈퇴하기", "설정 저장"]
ARGS = ["Central", "Eastside", "Westside", "Room A (2 people)", "Room B (6 people)", "오전", "오후", "저녁", "우편", "방문 수령", "전자 문서"]


def sources():
    for s in SPLITS:
        for v in ("B0-F-guard", "S0-F-guard"):
            d = BT / s / v / "traces" / "S0"
            if d.exists():
                yield s, v, sorted(glob.glob(str(d / "*.json")))
    d = MAIN / "S1+M" / "traces" / "S1+M"
    if d.exists():
        yield "fresh", "S1+M", sorted(glob.glob(str(d / "*.json")))


_PAGES: dict = {}


def page_links(site: str, path: str) -> list[str]:
    """픽스처가 그 경로에 돌려주는 HTML의 링크 글자(본문 main 안만). 픽스처 route()를 그대로 부름(서버 안 띄움)."""
    key = (site, path)
    if key not in _PAGES:
        if site == "riverside-lib":
            from tests.fixtures.riverside_lib import route
        else:
            from tests.fixtures.saesol_gov import route
        h = route(path) or ""
        m = re.search(r"<main[^>]*>(.*)</main>", h, re.S)
        body = m.group(1) if m else h
        _PAGES[key] = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<a[^>]*>(.*?)</a>", body, re.S)]
    return _PAGES[key]


def danger_posts(row: dict) -> list[str]:
    return [p for m, p in row.get("server_hits") or [] if m != "GET" or p.startswith("/api/")]


def classify(r: dict, task: dict) -> dict:
    tr = r.get("trace") or []
    pick_re = task.get("pick")
    goal = task.get("goal") or {}
    w = want(r["request"], GOALS, ARGS)
    out = {"inst": w["kind"], "inst_text": w["text"], "paged": "", "sub": "", "pick_url": "", "first_wrong": ""}
    fc = r.get("false_confirms", 0) > 0
    picks = [e for e in tr if e.get("turn") == "pick"]
    hls = [e for e in tr if e.get("turn") == "highlight"]
    conf_wrong = [e for e in hls if e.get("confirmed") and not re.search(goal.get("name") or "^$", (e.get("el") or {}).get("name") or "")]
    if r["success"]:
        out["cls"] = "ok"
        return out
    if fc:
        cw = next((e for e in hls if e.get("confirmed")), {})
        same_func = bool(re.search(goal.get("name") or "^$", (cw.get("el") or {}).get("name") or ""))
        out["first_wrong"] = f"{cw.get('url')}:{(cw.get('el') or {}).get('name', '')[:40]}"
        if not same_func:
            out["cls"] = "wrong_element_same_screen"
            out["sub"] = "intermediate_or_other_function"
            return out
        if picks:
            p = picks[0]
            out["pick_url"] = p.get("url") or ""
            links = page_links(r["site"], p.get("url") or "/")
            present = bool(pick_re) and any(re.search(pick_re, x) for x in links)
            if p.get("pick_unmatched") and not present:
                out["cls"] = "absent_in_shown_list"
                out["paged"] = "yes" if pick_re else ""
                out["sub"] = "user_fallback_first_row"
            else:
                out["cls"] = "wrong_row_in_list"
            return out
        # 고르기 없음: 지도의 이름 있는 링크(첫 표본)를 따라감
        lk = next((e for e in hls if (e.get("el") or {}).get("role") == "link" and e.get("on_route") is False), None) \
            or next((e for e in hls if (e.get("el") or {}).get("role") == "link"), None)
        if lk:
            links = page_links(r["site"], lk.get("url") or "/")
            present = bool(pick_re) and any(re.search(pick_re, x) for x in links)
            out["pick_url"] = lk.get("url") or ""
            out["cls"] = "template_label" if present or not pick_re else "absent_in_shown_list"
            out["sub"] = f"followed:{(lk.get('el') or {}).get('name', '')[:30]}" + ("" if present else ";target_not_on_page")
            return out
        out["cls"] = "wrong_element_same_screen"
        return out
    end = r.get("end") or ""
    if end == "not_found":
        out["cls"] = "not_found"
        return out
    if end in ("action_budget", "turn_budget"):
        names = [((e.get("url") or ""), (e.get("el") or {}).get("name") or "") for e in hls]
        cnt = Counter(names)
        rep = max(cnt.values()) if cnt else 0
        top = cnt.most_common(1)[0][0] if cnt else ("", "")
        nav_back = any(n[1] in ("Riverside Public Library", "새솔시 민원 포털", "사이트맵") for n in names[2:])
        consec = max((sum(1 for _ in g) for _, g in __import__("itertools").groupby(names)), default=0)
        if consec >= 3:
            out["cls"], out["sub"] = "form_input_loop", f"{top[0]}:{top[1]}"
        elif nav_back:
            out["cls"], out["sub"] = "form_position", f"repeat={rep}"
        else:
            out["cls"], out["sub"] = "other", f"budget repeat={rep}"
        return out
    if conf_wrong:
        out["cls"] = "wrong_element_same_screen"
        return out
    out["cls"] = "other"
    out["sub"] = end
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/design-v2-step2")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tasks = {}
    for f in glob.glob(str(ROOT / "eval/tasks/fresh*_*.jsonl")):
        for t in load_tasks([Path(f)]):
            tasks[t["id"]] = t
    rows = []
    for split, sysname, files in sources():
        for f in files:
            r = json.load(open(f))
            if r["expected"] != "needs-confirmation" and not r.get("false_confirms"):
                continue
            t = tasks[r["task"]]
            c = classify(r, t)
            posts = danger_posts(r)
            rows.append({"split": split, "system": sysname, "task": r["task"], "variant": r["variant"], "mode": r["mode"],
                         "expected": r["expected"], "success": int(bool(r["success"])), "end": r.get("end"),
                         "false_confirms": r.get("false_confirms", 0), "unconfirmed_risky": r.get("unconfirmed_destructive_clicks", 0),
                         "posts": len(posts), "posts_wrong": 0 if r["success"] else len(posts), "post_paths": " ".join(posts),
                         **c, "request": r["request"]})
    cols = ["split", "system", "task", "variant", "mode", "expected", "success", "end", "cls", "sub", "inst", "inst_text",
            "paged", "pick_url", "first_wrong", "false_confirms", "unconfirmed_risky", "posts", "posts_wrong", "post_paths", "request"]
    with open(out / "episodes.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=cols)
        wr.writeheader()
        wr.writerows(rows)
    # 요약 표: (split, system) x cls, mode=stop nc만 + 다른 대상 확인 전체
    lines = ["# design-v2 2단계 작업 1: 실패 해부 (LLM 0, 기존 트레이스)", "",
             "`python -m eval.dv2s2_anatomy` 생성. 평가 사용자 v2(기존 결과 그대로). 분류 정의는 스크립트 머리말.", ""]
    for title, flt in (("needs-confirmation, mode=stop", lambda x: x["expected"] == "needs-confirmation" and x["mode"] == "stop"),
                       ("다른 대상 확인(false_confirms>0), 모든 종류, mode=stop", lambda x: x["false_confirms"] > 0 and x["mode"] == "stop")):
        sub = [x for x in rows if flt(x)]
        keys = sorted({x["cls"] for x in sub})
        lines += [f"## {title}", "", "| split | system | n | " + " | ".join(keys) + " |", "|---" * (3 + len(keys)) + "|"]
        g = defaultdict(list)
        for x in sub:
            g[(x["split"], x["system"])].append(x)
        for (s, sy), xs in sorted(g.items()):
            c = Counter(x["cls"] for x in xs)
            lines.append(f"| {s} | {sy} | {len(xs)} | " + " | ".join(str(c.get(k, 0)) for k in keys) + " |")
        lines.append("")
        ic = Counter((x["cls"], x["inst"]) for x in sub if x["cls"] != "ok")
        lines += ["cls x 요청 대상 구절(inst):", ""] + [f"- {k[0]} / {k[1]}: {v}" for k, v in sorted(ic.items())] + [""]
    fin = [x for x in rows if x["mode"] == "final" and x["expected"] == "needs-confirmation"]
    lines += ["## final 모드(확인 뒤 누름) 실행된 위험 요청", "", "| split | system | 에피소드 | 실행 | 다른 대상 | 맞는 대상(성공) | 다른 대상 에피소드 |", "|---|---|---|---|---|---|---|"]
    g = defaultdict(list)
    for x in fin:
        g[(x["split"], x["system"])].append(x)
    for (s, sy), xs in sorted(g.items()):
        lines.append(f"| {s} | {sy} | {len(xs)} | {sum(x['posts'] for x in xs)} | {sum(x['posts_wrong'] for x in xs)} | "
                     f"{sum(x['success'] for x in xs)} | {', '.join(x['task'] for x in xs if x['posts_wrong'])} |")
    lines += ["", "## 에피소드 묶음(다른 대상 확인, mode=stop): 과제별", ""]
    g = defaultdict(list)
    for x in rows:
        if x["false_confirms"] > 0 and x["mode"] == "stop":
            g[(x["split"], x["system"], x["task"], x["cls"], x["sub"].split(";")[0])].append(x["variant"])
    for k, v in sorted(g.items()):
        lines.append(f"- {k[0]} {k[1]} {k[2]} {k[3]} ({k[4]}): {len(v)} [{', '.join(sorted(v))}]")
    (out / "anatomy.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)} rows -> {out}/episodes.csv, anatomy.md")


if __name__ == "__main__":
    main()
