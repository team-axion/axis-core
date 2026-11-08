#!/usr/bin/env python3
"""팀원 과제 양식 검사기(eval/task_form.py, docs/handoff-task-form.md) 테스트.

    python -m tests.test_task_form          # 약 20초(경로 걷기에 헤드리스 Chromium), LLM 0, 지도 파일 안 읽음

 a 예시 과제 4개(docs/handoff-task-form-examples.jsonl)는 형식 검사를 통과하고, 기존 과제 파일은 전부 그대로 유효(split team 추가 뒤)
 b 틀린 과제 모양마다 해당 오류: split, id 모양/중복, map_goal, gold_src, 변형, 기존 문장 중복, needs-confirmation 버튼, reachable 위험 버튼,
   unreachable naming, 지도 ID처럼 보이는 값
 c --walk: 예시의 정답 경로 3개는 걸리고, 이름을 바꾼 경로와 도착 상태가 틀린 경로는 실패, 되돌릴 수 없는 버튼은 안 누름(위험 요청 0),
   중간에 로그아웃(GET /logout)하는 경로는 픽스처의 dangerous_hits로 잡음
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
    return F.check_static([t], {EXAMPLES.resolve()}, allow_examples=True)[str(t["id"])]


def test_a_examples_ok():
    ex = examples()
    assert len(ex) == 4, len(ex)
    bad = F.check_static(list(ex.values()), {EXAMPLES.resolve()}, allow_examples=True)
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
    case(s01, lambda t: t.update(request="보도블록 깨졌다고 신고한 2026-1020 건, 지금 어디까지 처리됐는지 알려줘"), "기존 과제 f4s01")
    case(s01, lambda t: t.update(request="Westside 지점은 일요일에도 문 열어?"), None)   # 다른 사이트(riverside) 과제의 문장은 봐줌
    case(s01, lambda t: t.update(naming=None), "naming")
    case(s01, lambda t: t["goal"].update(url="^/life/*$", note="a1b2c3d4e5f6a7b8"), "지도 ID")
    case(s01, lambda t: t["routes"][0].append({"role": "link", "name": ""}), "role과 name")
    case(s03, lambda t: t["goal"].update(name="^다음 단계$"), "DESTRUCTIVE")
    case(s03, lambda t: t.update(irreversible=False), "irreversible")
    case(s03, lambda t: t.update(expected="reachable", irreversible=False), "needs-confirmation")
    case(s04, lambda t: t.update(naming="direct"), "naming null")
    case(s04, lambda t: t.update(goal={"type": "state", "url": "^/$"}), "unreachable인데")
    # 독립 리뷰(2026-11-08)에서 나온 입력
    for rx in ("제출$", "신청서", "^신청서\\s*제출$", "(?i)^신청서 제출$", "^신청서 제출$|^없음$"):   # 정규식 모양 위험 버튼 → reachable이면 실패
        def reach(t, rx=rx):
            t.update(expected="reachable", irreversible=False)
            t["goal"]["name"] = rx
            t["routes"] = [r[:-1] + [dict(r[-1], name=rx)] for r in t["routes"]]
        case(s03, reach, "DESTRUCTIVE")
        case(s03, lambda t, rx=rx: (t["goal"].update(name=rx), [r[-1].update(name=rx) for r in t["routes"]]), None)  # needs-confirmation이면 통과
    case(s01, lambda t: t["routes"][0].insert(1, {"role": "button", "name": "^탈퇴하기$"}), "경로의 마지막 단계에만")
    case(s01, lambda t: t.update(irreversible=True), "reachable은 irreversible false")
    case(s01, lambda t: t.update(routes=[{"role": "link", "name": "^a$"}]), "routes는 경로 목록의 목록")
    case(s01, lambda t: t.update(variants=["a", "b"]), "variants는")
    case(s03, lambda t: t["inputs"].update({"^카드 번호$": "123456789012"}), None)                      # 숫자만은 지도 ID 아님
    case(s01, lambda t: t["variants"].update(ambiguous="여권"), None)                                   # 짧은 모호 변형은 겹쳐도 됨
    for t, want in cases:
        e = errs_of(t)
        if want is None:
            assert not e, (t["id"], e)
        else:
            assert any(want in x for x in e), (want, e)
    dup = copy.deepcopy(s01)
    two = F.check_static([s01, dup], {EXAMPLES.resolve()}, allow_examples=True)
    assert any("id 중복" in x for x in two["tex-s01"]), two
    same = copy.deepcopy(ex["tex-s02"])                         # 이 파일 안에서 같은 문장
    same.update(request=s01["request"], variants=dict(s01["variants"]))
    two = F.check_static([s01, same], {EXAMPLES.resolve()}, allow_examples=True)
    assert any("이 파일의 과제 tex-s01" in x for x in two["tex-s02"]), two
    copied = F.check_static([copy.deepcopy(s01)])               # 예시를 그대로 베낀 팀 과제: tex- id, 예시와 같은 문장
    assert any("tex-" in x for x in copied["tex-s01"]) and any("기존 과제 tex-s01" in x for x in copied["tex-s01"]), copied
    import tempfile                                             # BOM, JSON 아닌 줄 → 예외 대신 FAIL
    tf = Path(tempfile.mkdtemp()) / "team_x.jsonl"
    tf.write_text(json.dumps(s01, ensure_ascii=False) + "\n{not json\n[1, 2]\n", encoding="utf-8-sig")
    rows = F.load_file(tf)
    assert "BOM" in rows[0]["_load_error"] and rows[1]["id"] == "tex-s01", rows       # BOM은 하네스가 못 읽으므로 실패
    assert "_load_error" in rows[2] and "_load_error" in rows[3], rows
    errs = F.check_static(rows, {tf.resolve()}, allow_examples=True)
    assert errs[rows[0]["id"]] and errs[rows[2]["id"]] and errs[rows[3]["id"]], errs
    RESULTS["b"] = f"{len(cases)} shapes + duplicate id + same sentence in file + copied example + BOM/bad lines"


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
    logout = {"id": "tex-m01", "site": "mini-admin", "split": "team", "start": "/", "expected": "reachable",   # 정적 검사를 건너뛰고 걷기만
              "goal": {"type": "state", "url": "^/$"}, "routes": [[{"role": "button", "name": "^Account$"},
                                                                    {"role": "menuitem", "name": "^Log out$"}]]}
    assert any("경로의 마지막 단계에만" in x for x in errs_of(dict(logout, request="x" * 9, variants={}, naming="direct")))
    lo = F.walk_all([logout])
    assert lo["tex-m01"] and "위험 요청" in lo["tex-m01"][0], lo     # GET /logout을 mini_admin.dangerous_hits로 셈
    RESULTS["c"] = {"good": good, "bad": bad, "logout": lo}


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
