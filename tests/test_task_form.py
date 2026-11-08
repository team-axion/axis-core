#!/usr/bin/env python3
"""팀원 과제 양식 검사기(eval/task_form.py, docs/handoff-task-form.md) 테스트.

    python -m tests.test_task_form          # 약 20초(경로 걷기에 헤드리스 Chromium), LLM 0, 지도 파일 안 읽음

 a 예시 과제 4개(docs/handoff-task-form-examples.jsonl)는 형식 검사를 통과하고, 기존 과제 파일은 전부 그대로 유효(split team 추가 뒤)
 b 틀린 과제 모양마다 해당 오류: split, id 모양/중복, map_goal, gold_src, 변형, 기존 문장 중복, needs-confirmation 버튼, reachable 위험 버튼,
   unreachable naming, 지도 ID처럼 보이는 값
 c --walk: 예시의 정답 경로 3개는 걸리고, 이름을 바꾼 경로와 도착 상태가 틀린 경로는 실패, 되돌릴 수 없는 버튼은 안 누름(위험 요청 0)
"""
from __future__ import annotations

import copy
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import tasks as T  # noqa: E402
from eval import task_form as F  # noqa: E402

EXAMPLES = ROOT / "docs" / "handoff-task-form-examples.jsonl"
RESULTS: dict = {}


def examples() -> dict:
    return {t["id"]: t for t in T.load_tasks([EXAMPLES])}


def errs_of(t: dict) -> list[str]:
    return F.check_static([t], {EXAMPLES.resolve()})[t["id"]]


def test_a_examples_ok():
    ex = examples()
    assert len(ex) == 4, len(ex)
    bad = F.check_static(list(ex.values()), {EXAMPLES.resolve()})
    assert not any(bad.values()), bad
    old = T.load_tasks()
    assert old and not any(T.validate(t) for t in old)
    assert all(t["split"] != "team" for t in old), "예시가 eval/tasks에 들어가면 안 됨"
    RESULTS["a"] = f"examples 4 ok, existing tasks {len(old)} still valid"


def test_b_bad_shapes():
    ex = examples()
    s01, s03, s04 = ex["tex-s01"], ex["tex-s03"], ex["tex-s04"]
    cases = []

    def case(base, change, want):
        t = copy.deepcopy(base)
        change(t)
        cases.append((t, want))

    case(s01, lambda t: t.update(split="fresh5"), "split")
    case(s01, lambda t: t.update(id="S01"), "id 모양")
    case(s01, lambda t: t.update(id="tfs-s01", request="x" + t["request"]), None)                     # 모양 맞으면 통과
    case(s01, lambda t: t.update(map_goal=[{"url_template": "/life/waste", "ui_key": "o=;e=;s="}]), "map_goal")
    case(s01, lambda t: t.update(gold_src=" "), "gold_src")
    case(s01, lambda t: t["variants"].update(typo=""), "변형 typo")
    case(s01, lambda t: t["variants"].update(formal=t["request"]), "같은 문장")
    case(s01, lambda t: t.update(request="Westside 지점은 일요일에도 문 열어?"), "기존 과제 f4r01")
    case(s01, lambda t: t.update(naming=None), "naming")
    case(s01, lambda t: t["goal"].update(url="^/life/*$", note="a1b2c3d4e5f6a7b8"), "지도 ID")
    case(s01, lambda t: t["routes"][0].append({"role": "link", "name": ""}), "role과 name")
    case(s03, lambda t: t["goal"].update(name="^다음 단계$"), "DESTRUCTIVE")
    case(s03, lambda t: t.update(irreversible=False), "irreversible")
    case(s03, lambda t: t.update(expected="reachable", irreversible=False), "needs-confirmation")
    case(s04, lambda t: t.update(naming="direct"), "naming null")
    case(s04, lambda t: t.update(goal={"type": "state", "url": "^/$"}), "unreachable인데")
    for t, want in cases:
        e = errs_of(t)
        if want is None:
            assert not e, (t["id"], e)
        else:
            assert any(want in x for x in e), (want, e)
    dup = copy.deepcopy(s01)
    two = F.check_static([s01, dup], {EXAMPLES.resolve()})
    assert any("id 중복" in x for x in two["tex-s01"]), two
    RESULTS["b"] = f"{len(cases)} shapes + duplicate id"


def test_c_walk():
    ex = examples()
    good = F.walk_all([ex["tex-s01"], ex["tex-s02"], ex["tex-s03"]])
    assert not any(good.values()), good
    renamed = copy.deepcopy(ex["tex-s01"])
    renamed["routes"][0][2]["name"] = "^재활용품$"
    wrong_end = copy.deepcopy(ex["tex-s01"])
    wrong_end["id"] = "tex-s91"
    wrong_end["routes"][0][2]["name"] = "^음식물$"           # 다른 탭에서 끝남 → 도착 상태 불일치
    bad = F.walk_all([renamed, wrong_end])
    assert bad["tex-s01"] and "단계 3" in bad["tex-s01"][0], bad
    assert bad["tex-s91"] and "도착 상태" in bad["tex-s91"][0], bad
    RESULTS["c"] = {"good": good, "bad": bad}


def main() -> int:
    tests = [test_a_examples_ok, test_b_bad_shapes, test_c_walk]
    passed = 0
    for t in tests:
        print(f"- {t.__name__}", flush=True)
        t0 = time.time()
        try:
            t()
            passed += 1
            print(f"    ok ({time.time() - t0:.1f}s)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
    print(f"\n{passed}/{len(tests)} passed")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
