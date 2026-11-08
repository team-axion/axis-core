"""깨끗한 과제/질의 문장이 튜닝 표면(프롬프트, few-shot, 코드 속 낱말 목록, 손 라벨)에 그대로 들어갔는지 찾는다.

깨끗한 세트(CLEAN_SPLITS + 라벨 held-out 질의)의 요청문·변형·영어 요청을 정규화(NFKC, 소문자, 글자/숫자만)해서
튜닝 표면의 정규화 글자에 부분 문자열로 들어 있으면 누수로 본다. 짧은 말(MIN_CHARS 미만, 예: '휠체어', '스터디룸 예약')은
화면 이름과 우연히 겹치므로 안 본다(2026-11-07 기준 깨끗한 문장 1,091개 중 287개, 대부분 ambiguous 변형 — main이 셈을 찍는다). 바꿔 말한 누수(예: '잘못 시킨 거 없던 걸로')는 못 잡는다 — 글자 그대로만.

튜닝 표면:
  - axis/label/prompts/* (LLM 라벨러·고르기·rerank 프롬프트, few-shot JSON)
  - axis/**/*.py, eval/systems/*.py 의 문자열 상수(docstring 제외: 모델에 안 가는 설명)
  - 손 라벨(eval/maps/**, maps/**, schema/maps/** 의 ls-manual-*.jsonl)과 그 원본 axis/label/specs/*.json
이미 알고 문서에 적은 누수는 KNOWN에 (과제 id, 문장, 표면 경로) -> 설명으로 둔다(같은 과제의 다른 문장이 새로 새면 새 누수). 새 누수가 생기거나 KNOWN 항목이 더 이상
안 보이면(고쳤으면 목록에서 빼야 함) 종료 코드 1.

  python -m eval.leakcheck            # 누수 목록 + 판정
"""
from __future__ import annotations

import ast
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_CHARS = 8
# dev/showcase/widget은 튜닝용, extra(mini_admin_ko)는 dev+test 과제의 한국어 판이라 원래 과제를 따른다.
CLEAN_SPLITS = {"test", "fresh", "fresh2", "fresh3", "fresh5", "realsite", "team"}   # team = 팀원이 지도 안 보고 쓴 과제(docs/handoff-task-form.md)
TASK_GLOBS = ("eval/tasks/*.jsonl", "eval/tasks/realsite/*.jsonl")
QUERY_FILES = ("eval/label/queries_heldout.jsonl",)
SURFACE_GLOBS = ("axis/label/prompts/*", "axis/label/specs/*.json", "axis/**/*.py", "eval/systems/*.py",
                 "eval/maps/**/ls-manual-*.jsonl", "maps/**/ls-manual-*.jsonl", "schema/maps/**/ls-manual-*.jsonl")

KNOWN = {
    ("fr19", "휠체어로 들어갈 수 있어?", "axis/label/prompts/heavy-state-v1.system.txt"):
        "fresh 실행(3d065dc4)과 실패 분석(5bd2cd58, docs/eval.md §17.5가 fr19 '휠체어'를 라벨 실패로 적음) 뒤 77273e58에서 말투 예시로 들어감. fr19 colloquial 변형과 글자 그대로 같음. "
        "S0+Lh/S0+Lh+G fresh 숫자는 오염(이득 방향), docs/labeler-v1.md §0·§5.1. 프롬프트를 고치면 캐시와 lab1 숫자가 "
        "바뀌므로 그대로 두고 적어 둠.",
}


@dataclass(frozen=True)
class Hit:
    split: str
    item: str
    text: str
    surface: str


def norm(s: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s).lower())


def _jsonl(path: Path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            yield json.loads(line)


def clean_texts(root: Path = ROOT) -> list[tuple[str, str, str]]:
    """(split, id, 문장): 깨끗한 세트의 요청/변형/영어 요청 + 라벨 held-out 질의."""
    out = []
    for g in TASK_GLOBS:
        for p in sorted(root.glob(g)):
            for t in _jsonl(p):
                if t.get("split") not in CLEAN_SPLITS:
                    continue
                for x in [t.get("request"), t.get("request_en"), *(t.get("variants") or {}).values()]:
                    if x:
                        out.append((t["split"], t["id"], x))
    for f in QUERY_FILES:
        p = root / f
        if p.exists():
            out += [("label-heldout", q["id"], q["q"]) for q in _jsonl(p)]
    return out


def _py_strings(src: str) -> list[str]:
    tree = ast.parse(src)
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docs.add(id(first.value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def surfaces(root: Path = ROOT) -> dict[str, str]:
    """{저장소 상대 경로: 정규화 글자}. 파이썬은 문자열 상수마다 따로 정규화해 상수 사이를 잇지 않는다."""
    out = {}
    for g in SURFACE_GLOBS:
        for p in sorted(root.glob(g)):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            rel = p.relative_to(root).as_posix()
            text = p.read_text(encoding="utf-8")
            out[rel] = "\x00".join(norm(s) for s in _py_strings(text)) if p.suffix == ".py" else norm(text)
    return out


def scan(root: Path = ROOT) -> list[Hit]:
    surf = surfaces(root)
    hits = set()
    for split, item, text in clean_texts(root):
        n = norm(text)
        if len(n) < MIN_CHARS:
            continue
        hits |= {Hit(split, item, text, path) for path, s in surf.items() if n in s}
    return sorted(hits, key=lambda h: (h.item, h.surface, h.text))


def _key(item: str, text: str, surface: str) -> tuple[str, str, str]:
    return item, norm(text), surface


def judge(hits: list[Hit], known: dict = KNOWN) -> tuple[list[Hit], list[tuple[str, str, str]]]:
    """(새 누수, 안 보이는 KNOWN 항목). 문장은 정규화해서 비교."""
    k = {_key(*x): x for x in known}
    seen = {_key(h.item, h.text, h.surface) for h in hits}
    return ([h for h in hits if _key(h.item, h.text, h.surface) not in k],
            sorted(x for kk, x in k.items() if kk not in seen))


def unchecked(root: Path = ROOT) -> tuple[int, int]:
    """(MIN_CHARS 미만이라 안 본 문장 수, 깨끗한 문장 수)."""
    texts = clean_texts(root)
    return sum(len(norm(t)) < MIN_CHARS for _, _, t in texts), len(texts)


def main() -> int:
    hits = scan()
    new, stale = judge(hits)
    known = {_key(*x) for x in KNOWN}
    for h in hits:
        tag = "known" if _key(h.item, h.text, h.surface) in known else "NEW"
        print(f"{tag:5} {h.split}/{h.item} {h.text!r} -> {h.surface}")
    for k in stale:
        print(f"STALE KNOWN {k}: 더 이상 안 보임, KNOWN에서 빼기")
    short, total = unchecked()
    print(f"누수 {len(hits)} (새 {len(new)}), 안 보이는 KNOWN {len(stale)}; 짧아서 안 본 문장 {short}/{total}")
    return 1 if new or stale else 0


if __name__ == "__main__":
    sys.exit(main())
