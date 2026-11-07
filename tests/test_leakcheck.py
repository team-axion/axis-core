#!/usr/bin/env python3
"""깨끗한 과제 문장 → 튜닝 표면 누수 검사(eval/leakcheck.py) 테스트. 브라우저/LLM 없음, 1초 안쪽.

    python -m tests.test_leakcheck
"""
from __future__ import annotations

import json
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import leakcheck as LC  # noqa: E402


def _repo(tasks: list[dict], files: dict[str, str], queries: list[dict] = ()) -> Path:
    root = Path(tempfile.mkdtemp(prefix="leakcheck-"))
    (root / "eval/tasks").mkdir(parents=True)
    (root / "eval/tasks/t.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tasks), "utf-8")
    if queries:
        (root / "eval/label").mkdir(parents=True)
        (root / "eval/label/queries_heldout.jsonl").write_text(
            "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in queries), "utf-8")
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, "utf-8")
    return root


def _task(id_, split, request, **variants):
    return {"id": id_, "split": split, "request": request, "variants": variants}


def test_verbatim_variant_in_prompt_found_despite_spacing_and_punct():
    root = _repo([_task("f1", "fresh", "도서관 휠체어 이용 문의", colloquial="휠체어로 들어갈 수 있어?")],
                 {"axis/label/prompts/p.system.txt": '예시: "휠체어로  들어갈수 있어!" 처럼 써'})
    hits = LC.scan(root)
    assert [(h.item, h.surface) for h in hits] == [("f1", "axis/label/prompts/p.system.txt")], hits


def test_fullwidth_and_case_normalized():
    root = _repo([_task("r1", "realsite", "Check my State Pension")],
                 {"axis/label/prompts/p.txt": "ＣＨＥＣＫ ｍｙ state-pension please"})
    assert len(LC.scan(root)) == 1


def test_tuning_splits_and_short_phrases_ignored():
    root = _repo([_task("d1", "dev", "주문 취소하고 싶어요 지금"),          # dev = 튜닝용
                  _task("x1", "extra", "주문 취소하고 싶어요 지금"),        # extra = dev/test 번역판
                  _task("f2", "fresh", "스터디룸 예약")],                # 정규화 6자 < MIN_CHARS
                 {"axis/label/prompts/p.txt": "주문 취소하고 싶어요 지금 / 스터디룸 예약"})
    assert LC.scan(root) == []


def test_python_constants_counted_but_docstrings_and_comments_not():
    src = ('"""모듈 설명: 휠체어로 들어갈 수 있어? 같은 요청."""\n'
           "# 휠체어로 들어갈 수 있어?\n"
           "def f():\n    '''휠체어로 들어갈 수 있어?'''\n    return 1\n")
    root = _repo([_task("f1", "fresh", "휠체어로 들어갈 수 있어?")], {"axis/serve/a.py": src})
    assert LC.scan(root) == []
    root2 = _repo([_task("f1", "fresh", "휠체어로 들어갈 수 있어?")],
                  {"eval/systems/b.py": 'EXAMPLES = ["카드 분실", "휠체어로 들어갈 수 있어?"]\n'})
    assert [h.surface for h in LC.scan(root2)] == ["eval/systems/b.py"]


def test_python_constants_not_joined_across_strings():
    # 두 상수를 이으면 문장이 되지만 따로따로는 아님 -> 누수 아님
    root = _repo([_task("f1", "fresh", "휠체어로 들어갈 수 있어?")],
                 {"axis/label/x.py": 'A = "휠체어로 들어"\nB = "갈 수 있어?"\n'})
    assert LC.scan(root) == []


def test_manual_labels_and_heldout_queries():
    root = _repo([], {"eval/maps/s/v/labels/ls-manual-ko-v0.jsonl": '{"goals": ["주문을 잘못 넣었는데 없던 걸로 하고 싶어"]}\n'},
                 queries=[{"id": "m/h25", "q": "주문을 잘못 넣었는데 없던 걸로 하고 싶어"}])
    hits = LC.scan(root)
    assert [(h.split, h.item) for h in hits] == [("label-heldout", "m/h25")], hits


def test_judge_new_and_stale():
    hits = [LC.Hit("fresh", "f1", "Wheel chair?", "a.txt"), LC.Hit("fresh", "f2", "y", "b.txt"),
            LC.Hit("fresh", "f1", "another sentence", "a.txt")]                  # 같은 과제·표면, 다른 문장 = 새 누수
    new, stale = LC.judge(hits, {("f1", "wheel  chair", "a.txt"): "known", ("f9", "z", "c.txt"): "fixed already"})
    assert [(h.item, h.text) for h in new] == [("f2", "y"), ("f1", "another sentence")] and stale == [("f9", "z", "c.txt")], \
        (new, stale)


def test_repo_has_no_unknown_leaks_and_known_ones_still_present():
    hits = LC.scan()
    new, stale = LC.judge(hits)
    assert not new, "새 누수(깨끗한 과제 문장이 튜닝 표면에 있음): " + "; ".join(
        f"{h.split}/{h.item} {h.text!r} -> {h.surface}" for h in new)
    assert not stale, f"KNOWN에 있지만 더 이상 안 보임(목록에서 빼기): {stale}"
    assert ("fr19", "휠체어로 들어갈 수 있어?", "axis/label/prompts/heavy-state-v1.system.txt") in {
        (h.item, h.text, h.surface) for h in hits}
    # 깨끗한 세트를 실제로 읽었는지(경로가 바뀌어 0개가 되면 검사가 거저 통과하므로)
    splits = {s for s, _, _ in LC.clean_texts()}
    assert {"fresh", "fresh2", "fresh3", "realsite", "test", "label-heldout"} <= splits, splits
    # 글롭마다 실제 파일이 있는지(하나가 조용히 0개가 되면 그 표면/세트는 검사 안 됨)
    empty = [g for g in LC.SURFACE_GLOBS + LC.TASK_GLOBS if not [p for p in ROOT.glob(g) if p.is_file()]]
    assert not empty, f"파일이 없는 글롭: {empty}"
    assert all((ROOT / f).exists() for f in LC.QUERY_FILES), LC.QUERY_FILES
    short, total = LC.unchecked()
    assert total > 1000 and short / total < 0.35, (short, total)   # 안 보는 몫이 갑자기 커지면(MIN_CHARS 올림 등) 알림


def main() -> int:
    tests = [(k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok    {name}")
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} ok, {failed} fail")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
